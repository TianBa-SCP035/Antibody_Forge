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
      从表格粘贴到下面。只有靶点和建库编号必填，去掉首尾空格后要和已有工单整段一致。空着的格子不覆盖，点确认才写入。
    </p>
    <p class="info-lead">
      建库批次填在库批次号。H、K、L 浓度只写入混管 H/K/L。不写工单备注，也不新建工单。
    </p>
    <div class="info-scroll" @paste="onPaste">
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
              <input
                class="info-cell"
                :value="row[col.key]"
                :disabled="busy"
                @input="setCell(rowIndex, col.key, $event.target.value)"
                @focus="active = { r: rowIndex, c: colIndex }"
              />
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
import { computed, h, ref } from 'vue'

import { ElButton, ElDialog, ElMessage, ElMessageBox } from 'element-plus'

import { notifyApiError } from '#/api/errors'
import { uploadLibraryOrderInfo } from '#/api/molecularLibrary'
import { readClipboardGrid } from '#/components/workbench/clipboardGrid'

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
const draft = ref([])
const active = ref({ r: 0, c: 0 })
const busy = ref(false)

function blankRow() {
  return Object.fromEntries(columns.map((col) => [col.key, '']))
}

function reset() {
  draft.value = Array.from({ length: MIN_ROWS }, blankRow)
  active.value = { r: 0, c: 0 }
  busy.value = false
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

function dropHeader(grid, startCol) {
  if (startCol !== 0 || !grid.length) return grid
  const head = grid[0] || []
  if (String(head[0] || '').trim() === '靶点' && String(head[1] || '').trim() === '建库编号') {
    return grid.slice(1)
  }
  return grid
}

function onPaste(event) {
  if (busy.value) return
  const grid = dropHeader(readClipboardGrid(event.clipboardData), active.value?.c || 0)
  if (!grid.length) return
  const multi = grid.length > 1 || (grid[0] && grid[0].length > 1)
  if (!multi) return
  event.preventDefault()
  const start = active.value || { r: 0, c: 0 }
  const endR = start.r + grid.length - 1
  if (endR >= MAX_ROWS) {
    ElMessage.warning(`一次最多 ${MAX_ROWS} 行，多出来的没有贴上`)
  }
  const next = draft.value.map((row) => ({ ...row }))
  while (next.length <= Math.min(endR, MAX_ROWS - 1)) next.push(blankRow())
  for (let rowOffset = 0; rowOffset < grid.length; rowOffset += 1) {
    const rowIndex = start.r + rowOffset
    const row = next[rowIndex]
    const cells = grid[rowOffset]
    if (!row || !cells || rowIndex >= MAX_ROWS) continue
    for (let colOffset = 0; colOffset < cells.length; colOffset += 1) {
      const col = columns[start.c + colOffset]
      if (!col) break
      row[col.key] = cells[colOffset] ?? ''
    }
  }
  draft.value = next
  active.value = { r: start.r, c: start.c }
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
.info-cell:focus {
  background: var(--el-color-primary-light-9);
}
</style>
