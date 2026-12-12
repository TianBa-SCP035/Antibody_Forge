<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { fetchFileBlob } from '#/utils/file-resource'

import PptSlidePreview from './PptSlidePreview.vue'
import { readPptSlides } from './pptSlides.js'
import {
  AFFINITY_FONT_PX,
  AFFINITY_RESULT_HEADER,
  DEFAULT_COL_PX,
  DEFAULT_ROW_PX,
  GUTTER_PX,
  affinityResultChoices,
  anchorBox,
  decodeAddress,
  dispimgId,
  filterAffinityResultRows,
  layoutAffinityPictures,
  readExcelPictures,
  useAffinitySheetLayout,
} from './excelPictures.js'

const props = defineProps({
  sourceUrl: { type: String, default: '' },
  fileName: { type: String, default: '' },
  mimeType: { type: String, default: '' },
  height: { type: String, default: '100%' },
  maxRows: { type: Number, default: 200 },
  maxCols: { type: Number, default: 24 },
  fitSheet: { type: String, default: '' },
})

const emit = defineEmits(['loading-change'])

const loading = ref(false)
const errorMessage = ref('')
const objectUrl = ref('')
const playbackError = ref(false)
const textContent = ref('')
const tableRows = ref([])
const excelBook = ref(null)
const activeExcel = ref(0)
const resultPicked = ref([])
const resultMenuOpen = ref(false)
const pptDeck = ref(null)
const previewNote = ref('')
let requestVersion = 0
let controller = null
let excelUrls = []

function revokeExcelUrls() {
  excelUrls.forEach((url) => URL.revokeObjectURL(url))
  excelUrls = []
}

function excelObjectUrl(bytes, mime, bucket) {
  const url = URL.createObjectURL(new Blob([bytes], { type: mime }))
  bucket.push(url)
  return url
}

const extension = computed(() => {
  const name = String(props.fileName || '').toLowerCase()
  return name.includes('.') ? name.split('.').pop() : ''
})

const kind = computed(() => {
  const ext = extension.value
  if (['jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp'].includes(ext)
    || String(props.mimeType || '').startsWith('image/')) return 'image'
  if (['seq', 'txt', 'fa', 'fasta', 'md', 'log'].includes(ext)) return 'text'
  if (['xls', 'xlsx', 'csv'].includes(ext)) return 'sheet'
  if (ext === 'pdf') return 'pdf'
  if (ext === 'docx') return 'docx'
  if (['ppt', 'pptx'].includes(ext)) return 'ppt'
  if (['mp4', 'webm', 'ogg', 'ogv', 'mov'].includes(ext)
    || String(props.mimeType || '').startsWith('video/')) return 'video'
  return 'unsupported'
})

const videoType = computed(() => {
  const types = {
    mp4: 'video/mp4',
    webm: 'video/webm',
    ogg: 'video/ogg',
    ogv: 'video/ogg',
    mov: 'video/quicktime',
  }
  return types[extension.value] || (String(props.mimeType || '').startsWith('video/') ? props.mimeType : '')
})

function clearObjectUrl() {
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value)
  objectUrl.value = ''
}

function resetPreview() {
  revokeExcelUrls()
  clearObjectUrl()
  playbackError.value = false
  errorMessage.value = ''
  textContent.value = ''
  tableRows.value = []
  excelBook.value = null
  activeExcel.value = 0
  pptDeck.value = null
  previewNote.value = ''
}

function columnLetter(index) {
  let n = index + 1
  let text = ''
  while (n > 0) {
    const rem = (n - 1) % 26
    text = String.fromCharCode(65 + rem) + text
    n = Math.floor((n - 1) / 26)
  }
  return text
}

function cellText(cell) {
  if (!cell) return ''
  if (cell.w != null && String(cell.w) !== '') return String(cell.w)
  const value = cell.v
  if (value == null || typeof value === 'object') return ''
  return String(value)
}

function cssColor(color) {
  const rgb = String(color?.rgb || '')
  if (/^[0-9A-Fa-f]{8}$/.test(rgb)) return `#${rgb.slice(2)}`
  if (/^[0-9A-Fa-f]{6}$/.test(rgb)) return `#${rgb}`
  return ''
}

function affinityTextStyle(style) {
  return {
    ...(style || {}),
    fontSize: `${AFFINITY_FONT_PX}px`,
    textAlign: 'center',
    verticalAlign: 'middle',
  }
}

function cellCss(cell) {
  const style = cell?.s
  if (!style || typeof style !== 'object') return null
  const css = {}
  const font = style.font || {}
  if (font.bold) css.fontWeight = '700'
  if (font.italic) css.fontStyle = 'italic'
  if (font.sz) css.fontSize = `${font.sz}pt`
  if (font.name) css.fontFamily = font.name
  const fontColor = cssColor(font.color)
  if (fontColor) css.color = fontColor
  const fill = cssColor(style.fill?.fgColor)
  if (fill && style.fill?.patternType && style.fill.patternType !== 'none') css.background = fill
  const align = style.alignment || {}
  if (align.horizontal) css.textAlign = align.horizontal
  if (align.vertical) css.verticalAlign = align.vertical === 'center' ? 'middle' : align.vertical
  if (align.wrapText) css.whiteSpace = 'pre-wrap'
  return Object.keys(css).length ? css : null
}

function sheetBounds(XLSX, sheet, points) {
  const maxRows = 5000
  const maxCols = 200
  const addresses = Object.keys(sheet).filter((key) => !key.startsWith('!'))
  if (!sheet['!ref'] && !addresses.length && !points.length) return null
  let range = sheet['!ref'] ? XLSX.utils.decode_range(sheet['!ref']) : null
  if (!range || range.e.r - range.s.r > maxRows || range.e.c - range.s.c > maxCols) {
    let minR = Infinity
    let maxR = 0
    let minC = Infinity
    let maxC = 0
    addresses.forEach((key) => {
      const addr = XLSX.utils.decode_cell(key)
      minR = Math.min(minR, addr.r)
      maxR = Math.max(maxR, addr.r)
      minC = Math.min(minC, addr.c)
      maxC = Math.max(maxC, addr.c)
    })
    points.forEach((point) => {
      minR = Math.min(minR, point.r)
      maxR = Math.max(maxR, point.r)
      minC = Math.min(minC, point.c)
      maxC = Math.max(maxC, point.c)
    })
    if (!Number.isFinite(minR)) return null
    range = {
      s: { r: minR, c: minC },
      e: { r: Math.min(maxR, minR + maxRows), c: Math.min(maxC, minC + maxCols) },
    }
  }
  points.forEach((point) => {
    range.s.r = Math.min(range.s.r, point.r)
    range.s.c = Math.min(range.s.c, point.c)
    range.e.r = Math.max(range.e.r, point.r)
    range.e.c = Math.max(range.e.c, point.c)
  })
  range.e.r = Math.min(range.e.r, range.s.r + maxRows)
  range.e.c = Math.min(range.e.c, range.s.c + maxCols)
  return range
}

function buildSheetGrid(XLSX, sheet, sheetPictures, bucket, fitAffinity = false) {
  const anchors = sheetPictures?.anchors || []
  const cellImages = sheetPictures?.cellImages || {}
  const placed = sheetPictures?.cells || {}
  const points = []
  Object.keys(placed).forEach((address) => {
    const point = decodeAddress(address)
    if (point) points.push(point)
  })
  anchors.forEach((anchor) => {
    points.push({ r: anchor.fromRow, c: anchor.fromCol })
    if (anchor.toRow != null) points.push({ r: anchor.toRow, c: anchor.toCol })
  })
  const range = sheetBounds(XLSX, sheet, points)
  if (!range) return { letters: [], colWidths: [], rows: [], images: [], width: GUTTER_PX, affinity: false, resultCol: null, resultHeaderRow: null }
  const span = new Map()
  const skip = new Set()
  ;(sheet['!merges'] || []).forEach((merge) => {
    const r1 = Math.max(merge.s.r, range.s.r)
    const c1 = Math.max(merge.s.c, range.s.c)
    const r2 = Math.min(merge.e.r, range.e.r)
    const c2 = Math.min(merge.e.c, range.e.c)
    if (r1 > r2 || c1 > c2) return
    span.set(`${r1},${c1}`, { rowspan: r2 - r1 + 1, colspan: c2 - c1 + 1 })
    for (let row = r1; row <= r2; row += 1) {
      for (let col = c1; col <= c2; col += 1) {
        if (row !== r1 || col !== c1) skip.add(`${row},${col}`)
      }
    }
  })
  const letters = []
  const colWidths = []
  for (let col = range.s.c; col <= range.e.c; col += 1) {
    letters.push(columnLetter(col))
    const meta = sheet['!cols']?.[col]
    colWidths.push(meta?.wpx || (meta?.wch ? Math.round(meta.wch * 8 + 12) : DEFAULT_COL_PX))
  }
  const baseHeights = []
  for (let row = range.s.r; row <= range.e.r; row += 1) {
    const meta = sheet['!rows']?.[row]
    baseHeights.push(meta?.hpx || (meta?.hpt ? Math.round(meta.hpt * 96 / 72) : DEFAULT_ROW_PX))
  }
  let usedHeights = baseHeights
  let floatAnchors = anchors
  const pictureAt = new Map()
  if (fitAffinity) {
    const laid = layoutAffinityPictures(anchors, colWidths, baseHeights, range.s.c, range.s.r)
    colWidths.splice(0, colWidths.length, ...laid.colWidths)
    usedHeights = laid.rowHeights
    floatAnchors = laid.floatAnchors
    laid.cellAnchors.forEach((item) => {
      pictureAt.set(`${item.row},${item.col}`, item.anchor)
    })
  }
  const rows = []
  let resultCol = null
  let resultHeaderRow = null
  for (let row = range.s.r; row <= range.e.r; row += 1) {
    const meta = sheet['!rows']?.[row]
    let height = fitAffinity
      ? usedHeights[row - range.s.r]
      : (meta?.hpx || (meta?.hpt ? Math.round(meta.hpt * 96 / 72) : null))
    const cells = []
    let hasCellImage = false
    for (let col = range.s.c; col <= range.e.c; col += 1) {
      if (skip.has(`${row},${col}`)) continue
      const cell = sheet[XLSX.utils.encode_cell({ r: row, c: col })]
      const merged = span.get(`${row},${col}`)
      const address = XLSX.utils.encode_cell({ r: row, c: col })
      const imageId = dispimgId(cell?.f) || dispimgId(cell?.v) || dispimgId(cell?.w)
      const embedded = (imageId ? cellImages[imageId] : null) || placed[address]
      const text = cellText(cell)
      const anchored = pictureAt.get(`${row},${col}`)
      const shown = fitAffinity
        ? (text ? null : (embedded || anchored))
        : (embedded || anchored)
      const image = shown ? excelObjectUrl(shown.bytes, shown.mime, bucket) : ''
      if (image) hasCellImage = true
      const style = cellCss(cell)
      const shownText = image ? '' : text
      const resultHeader = fitAffinity
        && resultCol == null
        && !image
        && String(shownText || '').trim() === AFFINITY_RESULT_HEADER
      if (resultHeader) {
        resultCol = col
        resultHeaderRow = row + 1
      }
      cells.push({
        text: shownText,
        image,
        col,
        resultHeader,
        style: fitAffinity ? affinityTextStyle(style) : style,
        rowspan: merged?.rowspan || 1,
        colspan: merged?.colspan || 1,
      })
    }
    if (hasCellImage && !fitAffinity) height = Math.max(height || DEFAULT_ROW_PX, 96)
    rows.push({ number: row + 1, height, cells })
  }
  const rowHeights = rows.map((row) => row.height || DEFAULT_ROW_PX)
  const images = floatAnchors.map((anchor) => ({
    url: excelObjectUrl(anchor.bytes, anchor.mime, bucket),
    ...anchorBox(anchor, colWidths, rowHeights, range.s.c, range.s.r),
  }))
  const width = GUTTER_PX + colWidths.reduce((sum, item) => sum + item, 0)
  return { letters, colWidths, rows, images, width, affinity: fitAffinity, resultCol, resultHeaderRow }
}

const activeExcelSheet = computed(() => excelBook.value?.sheets?.[activeExcel.value] || null)

const shownExcelRows = computed(() => {
  const sheet = activeExcelSheet.value
  if (!sheet?.rows) return []
  return filterAffinityResultRows(sheet.rows, sheet.resultCol, sheet.resultHeaderRow, resultPicked.value)
})

const resultChoices = computed(() => {
  const sheet = activeExcelSheet.value
  if (!sheet?.affinity) return []
  return affinityResultChoices(sheet.rows, sheet.resultCol, sheet.resultHeaderRow)
})

function toggleResultChoice(text) {
  const next = new Set(resultPicked.value)
  if (next.has(text)) next.delete(text)
  else next.add(text)
  resultPicked.value = [...next]
}

function onResultMenuOutside(event) {
  if (!resultMenuOpen.value) return
  if (event.target?.closest?.('.preview-excel-result-head')) return
  resultMenuOpen.value = false
}

watch([activeExcel, excelBook], () => {
  resultPicked.value = []
  resultMenuOpen.value = false
})

onMounted(() => {
  document.addEventListener('click', onResultMenuOutside)
})

async function loadPreview() {
  const version = ++requestVersion
  controller?.abort()
  controller = new AbortController()
  resetPreview()
  if (!props.sourceUrl || kind.value === 'unsupported') {
    loading.value = false
    emit('loading-change', false)
    return
  }

  loading.value = true
  emit('loading-change', true)
  try {
    const blob = await fetchFileBlob(props.sourceUrl, {
      signal: controller.signal,
    })
    if (version !== requestVersion) return

    if (kind.value === 'image' || kind.value === 'pdf') {
      objectUrl.value = URL.createObjectURL(blob)
      return
    }
    if (kind.value === 'video') {
      const type = blob.type?.startsWith('video/') ? blob.type : videoType.value
      objectUrl.value = URL.createObjectURL(type ? new Blob([blob], { type }) : blob)
      return
    }
    if (kind.value === 'text') {
      const text = await blob.text()
      if (version !== requestVersion) return
      const limit = 200_000
      textContent.value = text.length > limit
        ? `${text.slice(0, limit)}\n\n……内容过长，仅显示前 ${limit.toLocaleString()} 个字符`
        : text
      return
    }
    const arrayBuffer = await blob.arrayBuffer()
    if (version !== requestVersion) return
    if (kind.value === 'sheet') {
      const XLSX = await import('xlsx')
      if (version !== requestVersion) return
      const pictures = readExcelPictures(arrayBuffer)
      const workbook = XLSX.read(arrayBuffer, { type: 'array', cellDates: true, cellNF: true, cellStyles: true })
      const names = workbook.SheetNames || []
      const bucket = []
      let book = null
      try {
        book = {
          names,
          sheets: names.map((name) => buildSheetGrid(
            XLSX,
            workbook.Sheets[name] || {},
            pictures.bySheet[name],
            bucket,
            useAffinitySheetLayout(props.fitSheet, name),
          )),
        }
        if (version !== requestVersion) return
        excelUrls = bucket
        excelBook.value = book
      } finally {
        if (excelUrls !== bucket) bucket.forEach((url) => URL.revokeObjectURL(url))
      }
      if (!book || version !== requestVersion) return
      activeExcel.value = 0
      return
    }
    if (kind.value === 'docx') {
      const mammoth = await import('mammoth/mammoth.browser.js')
      if (version !== requestVersion) return
      const result = await mammoth.extractRawText({ arrayBuffer })
      if (version !== requestVersion) return
      const text = result.value || ''
      const limit = 200_000
      textContent.value = text.length > limit
        ? `${text.slice(0, limit)}\n\n……内容过长，仅显示前 ${limit.toLocaleString()} 个字符`
        : text
      previewNote.value = text.length > limit
        ? 'DOCX 文本预览，复杂排版已简化；内容已截断'
        : 'DOCX 文本预览，复杂排版已简化'
      return
    }
    if (kind.value === 'ppt') pptDeck.value = readPptSlides(arrayBuffer)
  } catch (error) {
    if (error?.name === 'AbortError' || version !== requestVersion) return
    errorMessage.value = error?.message || '文件预览失败'
  } finally {
    if (version === requestVersion) {
      loading.value = false
      emit('loading-change', false)
    }
  }
}

watch(
  () => [props.sourceUrl, props.fileName, props.mimeType, props.fitSheet],
  loadPreview,
  { immediate: true },
)

onBeforeUnmount(() => {
  requestVersion += 1
  controller?.abort()
  document.removeEventListener('click', onResultMenuOutside)
  clearObjectUrl()
  revokeExcelUrls()
})
</script>

<template>
  <section v-loading="loading" class="file-previewer" :style="{ height }">
    <p v-if="errorMessage" class="preview-state is-error">{{ errorMessage }}</p>
    <p v-else-if="kind === 'unsupported'" class="preview-state">
      该格式暂不支持直接预览，可以下载查看。
    </p>
    <img
      v-else-if="kind === 'image' && objectUrl"
      class="preview-image"
      :src="objectUrl"
      :alt="fileName"
    />
    <video
      v-else-if="kind === 'video' && objectUrl && !playbackError"
      class="preview-video"
      :src="objectUrl"
      controls
      preload="metadata"
      @error="playbackError = true"
    />
    <p v-else-if="kind === 'video' && playbackError" class="preview-state">
      这个视频当前浏览器无法播放，可以下载查看。
    </p>
    <iframe
      v-else-if="kind === 'pdf' && objectUrl"
      class="preview-pdf"
      :src="objectUrl"
      :title="fileName"
    />
    <div v-else-if="kind === 'sheet' && excelBook" class="preview-excel">
      <div class="preview-excel-grid">
        <div v-if="activeExcelSheet" class="preview-excel-canvas">
        <table :style="{ width: `${activeExcelSheet.width}px` }">
          <colgroup>
            <col class="preview-excel-gutter" :style="{ width: `${GUTTER_PX}px` }" />
            <col v-for="(width, index) in activeExcelSheet.colWidths" :key="index" :style="{ width: `${width}px` }" />
          </colgroup>
          <thead>
            <tr>
              <th class="preview-excel-corner" />
              <th v-for="letter in activeExcelSheet.letters" :key="letter">{{ letter }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in shownExcelRows" :key="row.number" :style="row.height ? { height: `${row.height}px` } : null">
              <th>{{ row.number }}</th>
              <td
                v-for="(cell, index) in row.cells"
                :key="`${row.number}-${index}`"
                :rowspan="cell.rowspan"
                :colspan="cell.colspan"
                :style="{ ...cell.style, height: `${row.height || DEFAULT_ROW_PX}px` }"
              >
                <div
                  class="preview-excel-cell"
                  :class="{ 'is-fit': activeExcelSheet.affinity }"
                  :style="{ height: `${Math.max(1, (row.height || DEFAULT_ROW_PX) - 3)}px` }"
                >
                  <div v-if="cell.resultHeader" class="preview-excel-result-head">
                    <button
                      type="button"
                      class="preview-excel-result-filter"
                      :class="{ 'is-on': resultPicked.length }"
                      @click.stop="resultMenuOpen = !resultMenuOpen"
                    >
                      <span>{{ cell.text }}</span>
                      <i class="preview-excel-result-caret" />
                    </button>
                    <div v-if="resultMenuOpen" class="preview-excel-result-menu" @click.stop>
                      <button type="button" class="preview-excel-result-all" @click="resultPicked = []">全部</button>
                      <label v-for="(choice, choiceIndex) in resultChoices" :key="`${choiceIndex}:${choice}`">
                        <input
                          type="checkbox"
                          :checked="resultPicked.includes(choice)"
                          @change="toggleResultChoice(choice)"
                        />
                        <span>{{ choice || '（空白）' }}</span>
                      </label>
                    </div>
                  </div>
                  <img v-else-if="cell.image" class="preview-excel-cell-image" :src="cell.image" alt="" />
                  <template v-else>{{ cell.text }}</template>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        <img
          v-for="(image, index) in activeExcelSheet.images"
          :key="index"
          class="preview-excel-float"
          :src="image.url"
          alt=""
          :style="{ left: `${image.left}px`, top: `${image.top}px`, width: `${image.width}px`, height: `${image.height}px` }"
        />
        </div>
        <p v-else class="preview-state">这个工作表是空的。</p>
      </div>
      <div v-if="excelBook.names.length" class="preview-excel-tabs">
        <button
          v-for="(name, index) in excelBook.names"
          :key="`${name}-${index}`"
          type="button"
          :class="{ 'is-active': index === activeExcel }"
          @click="activeExcel = index"
        >{{ name }}</button>
      </div>
    </div>
    <div v-else-if="['text', 'docx'].includes(kind) && textContent" class="preview-text">
      <small v-if="previewNote">{{ previewNote }}</small>
      <pre>{{ textContent }}</pre>
    </div>
    <PptSlidePreview v-else-if="kind === 'ppt' && pptDeck" :deck="pptDeck" />
    <p v-else-if="kind === 'ppt' && !loading" class="preview-state">
      该格式暂不支持直接预览，可以下载查看。
    </p>
    <p v-else-if="!loading" class="preview-state">这个文件读不出可预览内容。</p>
  </section>
</template>

<style scoped>
.file-previewer {
  display: flex;
  flex: 1;
  align-items: stretch;
  justify-content: center;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: var(--el-bg-color);
}

.preview-state {
  align-self: center;
  margin: 0;
  padding: 20px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  text-align: center;
}

.preview-state.is-error {
  color: var(--el-color-danger);
}

.preview-image,
.preview-video {
  max-width: 100%;
  max-height: 100%;
  margin: auto;
}

.preview-image {
  object-fit: contain;
}

.preview-video {
  background: #111;
}

.preview-pdf {
  width: 100%;
  height: 100%;
  border: 0;
}

.preview-text,
.preview-sheet {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: auto;
}

.preview-text small,
.preview-sheet small {
  display: block;
  padding: 7px 12px;
  color: var(--el-text-color-secondary);
  font-size: 11px;
  background: var(--el-fill-color-light);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.preview-text pre {
  min-height: 100%;
  margin: 0;
  padding: 16px;
  color: var(--el-text-color-primary);
  font-family: Consolas, 'Courier New', monospace;
  font-size: 13px;
  line-height: 1.7;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.preview-sheet table {
  min-width: 100%;
  border-collapse: collapse;
  background: var(--el-bg-color);
}

.preview-sheet td {
  max-width: 260px;
  padding: 7px 10px;
  overflow: hidden;
  color: var(--el-text-color-regular);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
  border: 1px solid var(--el-border-color-lighter);
}

.preview-excel {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--el-bg-color);
}

.preview-excel-grid {
  flex: 1;
  min-height: 0;
  overflow: auto;
}

.preview-excel-canvas {
  position: relative;
  width: max-content;
}

.preview-excel-float {
  position: absolute;
  z-index: 1;
  object-fit: fill;
  pointer-events: none;
}

.preview-excel-cell {
  box-sizing: border-box;
  overflow: hidden;
}

.preview-excel-cell-image {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.preview-excel td:has(.preview-excel-cell.is-fit) {
  padding: 0;
}

.preview-excel-cell.is-fit {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 0;
  padding: 2px;
  overflow: hidden;
  font-size: 16px;
  line-height: 1.25;
  text-align: center;
}

.preview-excel td:has(.preview-excel-result-head),
.preview-excel-cell:has(.preview-excel-result-head) {
  overflow: visible;
}

.preview-excel-result-head {
  position: relative;
  display: inline-flex;
  max-width: 100%;
}

.preview-excel-result-filter {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  max-width: 100%;
  padding: 0;
  color: inherit;
  font: inherit;
  cursor: pointer;
  background: transparent;
  border: 0;
}

.preview-excel-result-filter.is-on {
  color: var(--el-color-primary);
  font-weight: 650;
}

.preview-excel-result-caret {
  width: 0;
  height: 0;
  border-top: 5px solid currentcolor;
  border-right: 4px solid transparent;
  border-left: 4px solid transparent;
}

.preview-excel-result-menu {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  z-index: 6;
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 140px;
  max-height: 240px;
  padding: 8px;
  overflow: auto;
  text-align: left;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  box-shadow: var(--el-box-shadow-light);
}

.preview-excel-result-menu label,
.preview-excel-result-all {
  display: flex;
  gap: 6px;
  align-items: center;
  padding: 0;
  color: inherit;
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
}

.preview-excel-cell.is-fit .preview-excel-cell-image {
  width: 100%;
  height: 100%;
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  object-position: center;
}

.preview-excel table {
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
  font-family: Calibri, 'Segoe UI', sans-serif;
  font-size: 12px;
}

.preview-excel th,
.preview-excel td {
  box-sizing: border-box;
  height: 22px;
  padding: 1px 6px;
  overflow: hidden;
  color: var(--el-text-color-primary);
  white-space: pre;
  border-right: 1px solid var(--el-border-color);
  border-bottom: 1px solid var(--el-border-color);
}

.preview-excel th {
  position: sticky;
  top: 0;
  z-index: 1;
  color: var(--el-text-color-regular);
  font-weight: 400;
  text-align: center;
  background: var(--el-fill-color-light);
}

.preview-excel tbody th {
  left: 0;
  z-index: 2;
  width: 36px;
  min-width: 36px;
}

.preview-excel thead th {
  z-index: 3;
}

.preview-excel-corner {
  left: 0;
  z-index: 4;
}

.preview-excel td {
  background: var(--el-bg-color);
}

.preview-excel-tabs {
  display: flex;
  flex: none;
  overflow: auto;
  background: var(--el-fill-color-light);
  border-top: 1px solid var(--el-border-color);
}

.preview-excel-tabs button {
  flex: none;
  max-width: 180px;
  padding: 6px 14px;
  overflow: hidden;
  color: var(--el-text-color-primary);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-right: 1px solid var(--el-border-color-light);
}

.preview-excel-tabs button.is-active {
  font-weight: 600;
  background: var(--el-bg-color);
}
</style>
