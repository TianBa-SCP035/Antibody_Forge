<template>
  <ElDialog
    v-model="visible"
    title="批量上传信息"
    width="min(1180px, 96vw)"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!busy"
    :show-close="!busy"
    @open="reset"
  >
    <p class="info-lead">
      从表格粘贴到下面。选中一片格子可以整批复制粘贴，也可以往下拖着填。只有靶点和建库编号必填，去掉首尾空格后要和已有工单整段一致。空着的格子不覆盖，点确认才写入。
    </p>
    <p class="info-lead">
      建库编号往下拖按末尾数字加，末尾没有数字就不能填。其它列把这一格原样填下去。建库批次填在库批次号。H、K、L 浓度只写入混管 H/K/L。不写工单备注，也不新建工单。
    </p>
    <div
      ref="scrollRef"
      class="info-scroll"
      tabindex="-1"
      @copy="onCopy"
      @paste="onPaste"
    >
      <table class="info-table">
        <thead>
          <tr>
            <th class="info-no">#</th>
            <th v-for="col in columns" :key="col.key" :style="{ minWidth: col.width }">{{ col.label }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, rowIndex) in draft" :key="rowIndex">
            <td class="info-no">{{ rowIndex + 1 }}</td>
            <td v-for="(col, colIndex) in columns" :key="col.key">
              <div
                class="info-cell-wrap"
                :class="cellClass(rowIndex, colIndex)"
                :data-info-row="rowIndex"
                :data-info-col="colIndex"
                @mousedown="onCellMouseDown($event, rowIndex, colIndex)"
              >
                <input
                  class="info-cell"
                  :value="row[col.key]"
                  :disabled="busy"
                  @input="setCell(rowIndex, col.key, $event.target.value)"
                  @focus="onCellFocus(rowIndex, colIndex)"
                />
                <button
                  v-if="!busy && isFillHandle(rowIndex, colIndex)"
                  type="button"
                  class="info-fill-handle"
                  title="往下拖填充"
                  aria-label="往下拖填充"
                  @mousedown.stop.prevent="onFillStart"
                />
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <template #footer>
      <ElButton :disabled="busy" @click="addRow">加一行</ElButton>
      <ElButton :disabled="busy" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="busy" @click="onConfirm">确认</ElButton>
    </template>
  </ElDialog>
</template>

<script setup>
import { computed, h, onBeforeUnmount, ref } from 'vue'

import { ElButton, ElDialog, ElMessage, ElMessageBox } from 'element-plus'

import { notifyApiError } from '#/api/errors'
import { uploadLibraryOrderInfo } from '#/api/molecularLibrary'
import { clipboardCell, readClipboardGrid } from '#/components/workbench/clipboardGrid'

const columns = [
  { key: 'target_name', label: '靶点', width: '120px' },
  { key: 'library_code', label: '建库编号', width: '120px' },
  { key: 'rna_location', label: 'RNA位置', width: '120px' },
  { key: 'cdna_location', label: 'cDNA位置', width: '120px' },
  { key: 'cdna_concentration', label: 'cDNA浓度', width: '96px' },
  { key: 'fragment_size_bp', label: '片段大小', width: '88px' },
  { key: 'h_primer_concentration', label: 'H浓度', width: '80px' },
  { key: 'k_primer_concentration', label: 'K浓度', width: '80px' },
  { key: 'l_primer_concentration', label: 'L浓度', width: '80px' },
  { key: 'library_concentration', label: '文库浓度', width: '96px' },
  { key: 'library_batch_no', label: '库批次号', width: '110px' },
  { key: 'build_remark', label: '建库备注', width: '160px' },
]
const COL_KEYS = columns.map((col) => col.key)
const LIBRARY_CODE_INDEX = COL_KEYS.indexOf('library_code')
const LIBRARY_CODE_MAX = 64
const MAX_ROWS = 500
const MIN_ROWS = 8

const props = defineProps({
  modelValue: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'applied'])

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value),
})
const scrollRef = ref(null)
const draft = ref([])
const active = ref({ r: 0, c: 0 })
const anchor = ref({ r: 0, c: 0 })
const range = ref({ r1: 0, c1: 0, r2: 0, c2: 0 })
const fillTo = ref(null)
const busy = ref(false)

let dragMode = null

function blankRow() {
  return Object.fromEntries(columns.map((col) => [col.key, '']))
}

function reset() {
  draft.value = Array.from({ length: MIN_ROWS }, blankRow)
  active.value = { r: 0, c: 0 }
  anchor.value = { r: 0, c: 0 }
  range.value = { r1: 0, c1: 0, r2: 0, c2: 0 }
  fillTo.value = null
  busy.value = false
  stopDrag()
}

function isBlank(row) {
  return columns.every((col) => !String(row[col.key] || '').trim())
}

function setCell(rowIndex, key, value) {
  const row = draft.value[rowIndex]
  if (row) row[key] = value
}

function addRow() {
  if (draft.value.length >= MAX_ROWS) {
    ElMessage.warning(`一次最多 ${MAX_ROWS} 行`)
    return
  }
  draft.value.push(blankRow())
}

function selectionBox() {
  if (!range.value) return null
  const { r1, c1, r2, c2 } = range.value
  return {
    r1: Math.min(r1, r2),
    c1: Math.min(c1, c2),
    r2: Math.max(r1, r2),
    c2: Math.max(c1, c2),
  }
}

function inBox(rowIndex, colIndex, box) {
  return !!box && rowIndex >= box.r1 && rowIndex <= box.r2 && colIndex >= box.c1 && colIndex <= box.c2
}

function inFillPreview(rowIndex, colIndex) {
  const box = selectionBox()
  const end = fillTo.value
  if (!box || end == null || end <= box.r2) return false
  return colIndex >= box.c1 && colIndex <= box.c2 && rowIndex > box.r2 && rowIndex <= end
}

function cellClass(rowIndex, colIndex) {
  return {
    'is-selected': inBox(rowIndex, colIndex, selectionBox()),
    'is-filling': inFillPreview(rowIndex, colIndex),
  }
}

function isFillHandle(rowIndex, colIndex) {
  const box = selectionBox()
  return !!box && rowIndex === box.r2 && colIndex === box.c2
}

function cellFromPoint(x, y) {
  const hit = document.elementFromPoint(x, y)?.closest?.('[data-info-row]')
  if (!(hit instanceof HTMLElement) || !scrollRef.value?.contains(hit)) return null
  const r = Number(hit.dataset.infoRow)
  const c = Number(hit.dataset.infoCol)
  if (!Number.isInteger(r) || !Number.isInteger(c)) return null
  return { r, c }
}

function rowAtPointer(event) {
  const hit = cellFromPoint(event.clientX, event.clientY)
  if (hit) return hit.r
  const body = scrollRef.value
  if (!(body instanceof HTMLElement) || !draft.value.length) return null
  const rect = body.getBoundingClientRect()
  if (event.clientX < rect.left || event.clientX > rect.right) return null
  const rows = body.querySelectorAll('.info-table tbody tr')
  const firstRow = rows[0]
  const lastRow = rows[rows.length - 1]
  const first = firstRow instanceof HTMLElement ? firstRow.getBoundingClientRect() : null
  const last = lastRow instanceof HTMLElement ? lastRow.getBoundingClientRect() : null
  if (!first || !last) return null
  const height = first.height || 32
  if (event.clientY > last.bottom) {
    return draft.value.length - 1 + Math.max(1, Math.ceil((event.clientY - last.bottom) / height))
  }
  if (event.clientY < first.top) return 0
  return null
}

function stopDrag() {
  dragMode = null
  fillTo.value = null
  if (typeof window === 'undefined') return
  window.removeEventListener('mousemove', onPointerMove)
  window.removeEventListener('mouseup', onPointerUp)
}

function onPointerMove(event) {
  if (dragMode === 'select' && anchor.value) {
    const hit = cellFromPoint(event.clientX, event.clientY)
    if (!hit) return
    if (hit.r !== anchor.value.r || hit.c !== anchor.value.c) {
      event.preventDefault()
      window.getSelection()?.removeAllRanges()
    }
    range.value = { r1: anchor.value.r, c1: anchor.value.c, r2: hit.r, c2: hit.c }
    active.value = { r: hit.r, c: hit.c }
    return
  }
  if (dragMode === 'fill') {
    fillTo.value = rowAtPointer(event)
  }
}

function onPointerUp() {
  const mode = dragMode
  const target = fillTo.value
  stopDrag()
  if (mode === 'fill') applyFill(target)
}

function onCellMouseDown(event, rowIndex, colIndex) {
  if (event.button !== 0 || busy.value) return
  if (event.target?.closest?.('.info-fill-handle')) return
  active.value = { r: rowIndex, c: colIndex }
  if (event.shiftKey && anchor.value) {
    range.value = { r1: anchor.value.r, c1: anchor.value.c, r2: rowIndex, c2: colIndex }
    return
  }
  anchor.value = { r: rowIndex, c: colIndex }
  range.value = { r1: rowIndex, c1: colIndex, r2: rowIndex, c2: colIndex }
  dragMode = 'select'
  if (typeof window === 'undefined') return
  window.addEventListener('mousemove', onPointerMove)
  window.addEventListener('mouseup', onPointerUp)
}

function onCellFocus(rowIndex, colIndex) {
  active.value = { r: rowIndex, c: colIndex }
  if (dragMode === 'select') return
  if (!anchor.value) anchor.value = { r: rowIndex, c: colIndex }
  const box = selectionBox()
  if (box && inBox(rowIndex, colIndex, box) && (box.r1 !== box.r2 || box.c1 !== box.c2)) return
  range.value = { r1: rowIndex, c1: colIndex, r2: rowIndex, c2: colIndex }
  anchor.value = { r: rowIndex, c: colIndex }
}

function onFillStart() {
  if (busy.value || !selectionBox()) return
  dragMode = 'fill'
  fillTo.value = null
  if (typeof window === 'undefined') return
  window.addEventListener('mousemove', onPointerMove)
  window.addEventListener('mouseup', onPointerUp)
}

function singleCellSelected() {
  const box = selectionBox()
  return !!box && box.r1 === box.r2 && box.c1 === box.c2
}

function hasPartialTextSelection() {
  if (typeof document === 'undefined') return false
  const el = document.activeElement
  if (!(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) return false
  return (el.selectionEnd ?? 0) > (el.selectionStart ?? 0)
}

function selectionTsv() {
  const box = selectionBox()
  if (!box) return ''
  const lines = []
  for (let rowIndex = box.r1; rowIndex <= box.r2; rowIndex += 1) {
    const row = draft.value[rowIndex]
    if (!row) continue
    const cells = []
    for (let colIndex = box.c1; colIndex <= box.c2; colIndex += 1) {
      const key = COL_KEYS[colIndex]
      if (!key) continue
      cells.push(clipboardCell(row[key] ?? ''))
    }
    lines.push(cells.join('\t'))
  }
  return lines.join('\n')
}

function onCopy(event) {
  if (busy.value) return
  if (singleCellSelected() && hasPartialTextSelection()) return
  const text = selectionTsv()
  if (!text) return
  event.preventDefault()
  event.clipboardData?.setData('text/plain', text)
}

function dropHeader(grid, startCol) {
  if (startCol !== 0 || !grid.length) return grid
  const head = grid[0] || []
  if (String(head[0] || '').trim() === '靶点' && String(head[1] || '').trim() === '建库编号') {
    return grid.slice(1)
  }
  return grid
}

function pasteOrigin() {
  const box = selectionBox()
  if (box) return { r: box.r1, c: box.c1 }
  return active.value || { r: 0, c: 0 }
}

function onPaste(event) {
  if (busy.value) return
  const start = pasteOrigin()
  const grid = dropHeader(readClipboardGrid(event.clipboardData), start.c || 0)
  if (!grid.length) return
  const multi = grid.length > 1 || (grid[0] && grid[0].length > 1)
  if (!multi) return
  event.preventDefault()
  const endR = start.r + grid.length - 1
  if (endR >= MAX_ROWS) {
    ElMessage.warning(`一次最多 ${MAX_ROWS} 行，多出来的没有贴上`)
  }
  const next = draft.value.map((row) => ({ ...row }))
  while (next.length <= Math.min(endR, MAX_ROWS - 1)) next.push(blankRow())
  let maxCol = start.c
  for (let rowOffset = 0; rowOffset < grid.length; rowOffset += 1) {
    const rowIndex = start.r + rowOffset
    const row = next[rowIndex]
    const cells = grid[rowOffset]
    if (!row || !cells || rowIndex >= MAX_ROWS) continue
    for (let colOffset = 0; colOffset < cells.length; colOffset += 1) {
      const colIndex = start.c + colOffset
      const col = columns[colIndex]
      if (!col) break
      row[col.key] = cells[colOffset] ?? ''
      maxCol = Math.max(maxCol, colIndex)
    }
  }
  draft.value = next
  const lastR = Math.min(endR, MAX_ROWS - 1)
  active.value = { r: start.r, c: start.c }
  anchor.value = { r: start.r, c: start.c }
  range.value = { r1: start.r, c1: start.c, r2: lastR, c2: maxCol }
}

function libraryCodeSeries(seed, count) {
  const text = String(seed || '').trim().toUpperCase()
  const matched = text.match(/^(.*?)(\d+)$/)
  if (!matched || count < 1) return null
  const prefix = matched[1]
  const width = matched[2].length
  const start = Number(matched[2])
  if (!Number.isSafeInteger(start)) return null
  const codes = []
  for (let step = 1; step <= count; step += 1) {
    const next = start + step
    if (!Number.isSafeInteger(next) || next < 0) return null
    const code = `${prefix}${String(next).padStart(width, '0')}`
    if (code.length > LIBRARY_CODE_MAX) return null
    codes.push(code)
  }
  return codes
}

function applyFill(target) {
  const box = selectionBox()
  if (busy.value || !box || target == null || target <= box.r2) return
  let end = target
  if (end >= MAX_ROWS) {
    ElMessage.warning(`一次最多 ${MAX_ROWS} 行`)
    end = MAX_ROWS - 1
    if (end <= box.r2) return
  }
  const count = end - box.r2
  const seedRow = draft.value[box.r2]
  if (!seedRow) return
  const fillsLibrary = LIBRARY_CODE_INDEX >= box.c1 && LIBRARY_CODE_INDEX <= box.c2
  const codes = fillsLibrary ? libraryCodeSeries(seedRow.library_code, count) : null
  if (fillsLibrary && !codes) {
    ElMessage.warning('建库编号末尾要有数字才能填充')
    return
  }
  const next = draft.value.map((row) => ({ ...row }))
  while (next.length <= end) next.push(blankRow())
  for (let step = 1; step <= count; step += 1) {
    const row = next[box.r2 + step]
    if (!row) continue
    for (let colIndex = box.c1; colIndex <= box.c2; colIndex += 1) {
      const col = columns[colIndex]
      if (!col) continue
      row[col.key] = col.key === 'library_code' ? codes[step - 1] : (seedRow[col.key] ?? '')
    }
  }
  draft.value = next
  range.value = { r1: box.r1, c1: box.c1, r2: end, c2: box.c2 }
  active.value = { r: box.r1, c: box.c1 }
  anchor.value = { r: box.r1, c: box.c1 }
}

function resultLines(result) {
  const lines = [`写入 ${result?.updated || 0} 行。`]
  for (const item of [...(result?.skipped || []), ...(result?.notices || [])]) {
    const target = item.target_name || '（空）'
    const code = item.library_code || '（空）'
    lines.push(`第${item.row}行 靶点 ${target}、建库编号 ${code}：${item.reason}`)
  }
  return lines
}

async function onConfirm() {
  if (busy.value) return
  const items = []
  draft.value.forEach((row, index) => {
    if (isBlank(row)) return
    const item = { row: index + 1 }
    columns.forEach((col) => {
      item[col.key] = row[col.key] ?? ''
    })
    items.push(item)
  })
  if (!items.length) {
    ElMessage.warning('没有要写入的内容')
    return
  }
  busy.value = true
  try {
    const result = await uploadLibraryOrderInfo({ items })
    const lines = resultLines(result)
    if (result?.updated) emit('applied')
    if (result?.skipped?.length || result?.notices?.length) {
      await ElMessageBox.alert(h('div', {
        style: { maxHeight: '40vh', overflow: 'auto', overflowWrap: 'anywhere' },
      }, lines.map((line) => h('div', line))), '批量上传信息', { confirmButtonText: '知道了' })
    } else {
      ElMessage.success(lines[0])
    }
    if (!result?.skipped?.length) visible.value = false
  } catch (error) {
    if (error === 'cancel' || error === 'close') return
    notifyApiError(error, { messages: { default: '批量上传信息失败' } })
  } finally {
    busy.value = false
  }
}

onBeforeUnmount(() => {
  stopDrag()
})
</script>

<style scoped>
.info-lead {
  margin: 0 0 8px;
  color: var(--el-text-color-regular);
  font-size: 13px;
  line-height: 1.5;
}
.info-scroll {
  overflow: auto;
  max-height: min(52vh, 460px);
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  outline: none;
}
.info-table {
  border-collapse: collapse;
  min-width: 100%;
  font-size: 12px;
}
.info-table th,
.info-table td {
  border: 1px solid var(--el-border-color-lighter);
  padding: 0;
  background: var(--el-bg-color);
}
.info-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 6px 8px;
  background: var(--el-fill-color-light);
  font-weight: 600;
  white-space: nowrap;
  text-align: left;
}
.info-no {
  width: 42px;
  min-width: 42px;
  color: var(--el-text-color-secondary);
  text-align: center !important;
}
.info-cell-wrap {
  position: relative;
  width: 100%;
}
.info-cell {
  display: block;
  width: 100%;
  min-width: 72px;
  box-sizing: border-box;
  border: 0;
  padding: 6px 8px;
  background: transparent;
  color: inherit;
  font: inherit;
  outline: none;
}
.info-cell:focus,
.info-cell-wrap.is-selected .info-cell,
.info-cell-wrap.is-filling .info-cell {
  background: var(--el-color-primary-light-9);
}
.info-cell-wrap.is-selected {
  box-shadow: inset 0 0 0 1px var(--el-color-primary);
}
.info-fill-handle {
  position: absolute;
  right: 2px;
  bottom: 2px;
  z-index: 3;
  width: 8px;
  height: 8px;
  padding: 0;
  cursor: crosshair;
  background: var(--el-color-primary);
  border: 1px solid var(--el-bg-color);
}
</style>
