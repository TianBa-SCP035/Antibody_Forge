import { strFromU8, unzipSync } from 'fflate'

export const GUTTER_PX = 36
export const HEADER_PX = 22
export const DEFAULT_COL_PX = 72
export const DEFAULT_ROW_PX = 22
const EMU_PER_PX = 9525
const SHOWABLE = {
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  gif: 'image/gif',
  bmp: 'image/bmp',
  webp: 'image/webp',
  svg: 'image/svg+xml',
}

function decodeXml(value) {
  return String(value || '')
    .replaceAll('&lt;', '<')
    .replaceAll('&gt;', '>')
    .replaceAll('&quot;', '"')
    .replaceAll('&apos;', "'")
    .replaceAll('&amp;', '&')
}

function attrs(tag) {
  const found = {}
  const pattern = /([A-Za-z0-9:_-]+)="([^"]*)"/g
  let match = pattern.exec(tag)
  while (match) {
    found[match[1]] = decodeXml(match[2])
    match = pattern.exec(tag)
  }
  return found
}

function localTag(localName) {
  return `(?:[A-Za-z0-9]+:)?${localName}`
}

function tags(xml, localName) {
  const pattern = new RegExp(`<${localTag(localName)}\\b[^>]*\\/?>`, 'g')
  return xml.match(pattern) || []
}

function blocks(xml, localName) {
  const name = localTag(localName)
  const pattern = new RegExp(`<${name}\\b[^>]*>[\\s\\S]*?</${name}>`, 'g')
  return xml.match(pattern) || []
}

function integer(xml, localName) {
  const name = localTag(localName)
  const match = xml.match(new RegExp(`<${name}>(-?\\d+)</${name}>`))
  return match ? Number(match[1]) : 0
}

function normalizePath(path) {
  return String(path || '').replaceAll('\\', '/').replace(/^\/+/, '')
}

function resolveTarget(sourcePart, target) {
  const raw = decodeXml(target).replaceAll('\\', '/')
  if (raw.startsWith('/')) return normalizePath(raw)
  const dir = normalizePath(sourcePart).split('/').slice(0, -1)
  raw.split('/').forEach((part) => {
    if (part === '..') dir.pop()
    else if (part && part !== '.') dir.push(part)
  })
  return dir.join('/')
}

function relationships(xml) {
  const found = {}
  tags(xml, 'Relationship').forEach((tag) => {
    const item = attrs(tag)
    if (item.Id && item.Target) found[item.Id] = item.Target
  })
  return found
}

function mimeOf(path) {
  const ext = normalizePath(path).split('.').pop().toLowerCase()
  return SHOWABLE[ext] || ''
}

function readZip(buffer) {
  const entries = unzipSync(new Uint8Array(buffer))
  const files = new Map()
  Object.entries(entries).forEach(([path, bytes]) => {
    files.set(normalizePath(path), bytes)
  })
  return files
}

function xmlOf(files, path) {
  const bytes = files.get(normalizePath(path))
  return bytes ? strFromU8(bytes) : ''
}

function relsPath(part) {
  return part.replace(/([^/]+)$/, '_rels/$1.rels')
}

function picture(files, sourcePart, rels, embedId) {
  const target = rels[embedId]
  if (!target) return null
  const path = resolveTarget(sourcePart, target)
  const mime = mimeOf(path)
  const bytes = files.get(path)
  if (!mime || !bytes?.length) return null
  return { bytes, mime }
}

function marker(xml) {
  return {
    col: integer(xml, 'col'),
    colOff: integer(xml, 'colOff'),
    row: integer(xml, 'row'),
    rowOff: integer(xml, 'rowOff'),
  }
}

function embedId(chunk) {
  return chunk.match(/\b(?:[A-Za-z0-9]+:)?embed="([^"]+)"/)?.[1] || ''
}

function anchorsOf(xml, files, sourcePart, rels) {
  const anchors = []
  const add = (chunk, to, ext) => {
    const image = picture(files, sourcePart, rels, embedId(chunk))
    if (!image) return
    const fromBlock = chunk.match(/<(?:[A-Za-z0-9]+:)?from\b[^>]*>[\s\S]*?<\/(?:[A-Za-z0-9]+:)?from>/)?.[0] || ''
    const start = marker(fromBlock)
    anchors.push({
      fromCol: start.col,
      fromColOff: start.colOff,
      fromRow: start.row,
      fromRowOff: start.rowOff,
      toCol: to?.col ?? null,
      toColOff: to?.colOff ?? 0,
      toRow: to?.row ?? null,
      toRowOff: to?.rowOff ?? 0,
      extX: ext?.cx || 0,
      extY: ext?.cy || 0,
      bytes: image.bytes,
      mime: image.mime,
    })
  }
  blocks(xml, 'twoCellAnchor').forEach((chunk) => {
    const toBlock = chunk.match(/<(?:[A-Za-z0-9]+:)?to\b[^>]*>[\s\S]*?<\/(?:[A-Za-z0-9]+:)?to>/)?.[0] || ''
    add(chunk, marker(toBlock), null)
  })
  blocks(xml, 'oneCellAnchor').forEach((chunk) => {
    const ext = attrs(tags(chunk, 'ext')[0] || '')
    add(chunk, null, { cx: Number(ext.cx || 0), cy: Number(ext.cy || 0) })
  })
  return anchors
}

function cssLengthToEmu(token) {
  const match = String(token || '').trim().match(/^(-?\d+(?:\.\d+)?)(px|pt|in|cm|mm|emu)?$/i)
  if (!match) return 0
  const amount = Number(match[1])
  const unit = (match[2] || 'pt').toLowerCase()
  if (unit === 'px') return amount * EMU_PER_PX
  if (unit === 'in') return amount * 914400
  if (unit === 'cm') return amount * 360000
  if (unit === 'mm') return amount * 36000
  if (unit === 'emu') return amount
  return amount * 12700
}

function vmlAnchors(xml, files, sourcePart, rels) {
  const anchors = []
  blocks(xml, 'shape').forEach((shape) => {
    const style = attrs(tags(shape, 'shape')[0] || '').style || ''
    const imageTag = tags(shape, 'imagedata')[0]
    if (!imageTag) return
    const item = attrs(imageTag)
    const image = picture(files, sourcePart, rels, item['r:id'] || item['o:relid'] || item.relid || '')
    const found = {}
    style.split(';').forEach((part) => {
      const [key, value] = part.split(':')
      if (key && value) found[key.trim().toLowerCase()] = value.trim()
    })
    const width = cssLengthToEmu(found.width)
    const height = cssLengthToEmu(found.height)
    if (!image || !width || !height) return
    anchors.push({
      fromCol: 0,
      fromColOff: cssLengthToEmu(found['margin-left']),
      fromRow: 0,
      fromRowOff: cssLengthToEmu(found['margin-top']),
      toCol: null,
      toColOff: 0,
      toRow: null,
      toRowOff: 0,
      extX: width,
      extY: height,
      bytes: image.bytes,
      mime: image.mime,
    })
  })
  return anchors
}

function sheetAnchors(files, sheetPath) {
  const rels = relationships(xmlOf(files, relsPath(sheetPath)))
  const anchors = []
  Object.values(rels).forEach((target) => {
    if (/drawings\/[^/]+\.xml$/i.test(target)) {
      const drawing = resolveTarget(sheetPath, target)
      anchors.push(...anchorsOf(xmlOf(files, drawing), files, drawing, relationships(xmlOf(files, relsPath(drawing)))))
      return
    }
    if (/vmlDrawing[^/]*\.vml$/i.test(target)) {
      const drawing = resolveTarget(sheetPath, target)
      anchors.push(...vmlAnchors(xmlOf(files, drawing), files, drawing, relationships(xmlOf(files, relsPath(drawing)))))
    }
  })
  return anchors
}

function elementBlock(xml, localName) {
  const name = localTag(localName)
  const match = String(xml || '').match(new RegExp(`<${name}\\b[^>]*>[\\s\\S]*?</${name}>`))
  return match ? match[0] : ''
}

function richImageList(files) {
  const source = 'xl/richData/richValueRel.xml'
  const rels = relationships(xmlOf(files, 'xl/richData/_rels/richValueRel.xml.rels'))
  return tags(xmlOf(files, source), 'rel').map((tag) => {
    const item = attrs(tag)
    return picture(files, source, rels, item['r:id'] || item.id || '') || null
  })
}

function richValueImages(files) {
  const images = richImageList(files)
  if (!images.length) return []
  const structures = blocks(xmlOf(files, 'xl/richData/rdrichvaluestructure.xml'), 's').map((chunk) => (
    tags(chunk, 'k').map((tag) => attrs(tag).n || '')
  ))
  return blocks(xmlOf(files, 'xl/richData/rdrichvalue.xml'), 'rv').map((chunk) => {
    const values = [...chunk.matchAll(/<(?:[A-Za-z0-9]+:)?v>(-?\d+)<\/(?:[A-Za-z0-9]+:)?v>/g)].map((item) => Number(item[1]))
    const structure = Number(attrs(tags(chunk, 'rv')[0] || '').s || 0)
    const keys = structures[structure] || []
    const at = keys.findIndex((key) => /localimage|rvrel/i.test(key))
    const index = values[at >= 0 ? at : 0]
    return images[index] || null
  })
}

function metadataImages(files) {
  const values = richValueImages(files)
  if (!values.length) return []
  return blocks(elementBlock(xmlOf(files, 'xl/metadata.xml'), 'valueMetadata'), 'bk').map((chunk) => {
    const index = Number(attrs(tags(chunk, 'rc')[0] || '').v)
    return Number.isInteger(index) ? values[index] || null : null
  })
}

function decodeAddress(address) {
  const match = /^([A-Z]+)(\d+)$/i.exec(String(address || ''))
  if (!match) return null
  let col = 0
  for (const char of match[1].toUpperCase()) col = col * 26 + char.charCodeAt(0) - 64
  return { c: col - 1, r: Number(match[2]) - 1 }
}

function sheetCellImages(xml, images) {
  const found = {}
  if (!images.length) return found
  tags(xml, 'c').forEach((tag) => {
    const item = attrs(tag)
    const vm = Number(item.vm || 0)
    const image = vm ? images[vm - 1] : null
    if (item.r && image) found[item.r.toUpperCase()] = image
  })
  return found
}

function cellImagesOf(files) {
  const source = 'xl/cellimages.xml'
  const xml = xmlOf(files, source)
  if (!xml) return {}
  const rels = relationships(xmlOf(files, 'xl/_rels/cellimages.xml.rels'))
  const found = {}
  blocks(xml, 'pic').forEach((chunk) => {
    const name = attrs(tags(chunk, 'cNvPr')[0] || '').name
    const image = name ? picture(files, source, rels, embedId(chunk)) : null
    if (image) found[name] = image
  })
  return found
}

export function readExcelPictures(buffer) {
  const bySheet = {}
  try {
    const files = readZip(buffer)
    const workbook = xmlOf(files, 'xl/workbook.xml')
    const bookRels = relationships(xmlOf(files, 'xl/_rels/workbook.xml.rels'))
    const cellImages = cellImagesOf(files)
    const placedImages = metadataImages(files)
    tags(workbook, 'sheet').forEach((tag) => {
      const item = attrs(tag)
      const target = bookRels[item['r:id'] || item.id || '']
      if (!item.name || !target) return
      const sheetPath = resolveTarget('xl/workbook.xml', target)
      bySheet[item.name] = {
        anchors: sheetAnchors(files, sheetPath),
        cellImages,
        cells: sheetCellImages(xmlOf(files, sheetPath), placedImages),
      }
    })
  } catch {
    return { bySheet: {} }
  }
  return { bySheet }
}

export { decodeAddress }

export function dispimgId(value) {
  const match = String(value || '').match(/DISPIMG\(\s*"([^"]+)"/i)
  return match ? match[1] : ''
}

function along(sizes, origin, index, offsetEmu, fallback) {
  let px = (offsetEmu || 0) / EMU_PER_PX
  for (let cursor = origin; cursor < index; cursor += 1) {
    const at = cursor - origin
    px += at >= 0 && at < sizes.length ? sizes[at] : fallback
  }
  return px
}

export const AFFINITY_SHEET_NAME = '亲和力'
export const PLAN_SHEET_NAME = 'Experimental plan'
export const SAMPLE_INFO_SHEET_NAME = 'Sample information'
export const ANALYTE_HEADER = 'name of analyte'
export const AFFINITY_FONT_PX = 16
export const PREVIEW_FONT_PX = 12
export const AFFINITY_TEXT_SCALE = 1.35
export const AFFINITY_ROW_PX = 40
export const AFFINITY_CHART_ROW_PX = 240
export const AFFINITY_CHART_MIN_PX = 420
export const AFFINITY_CELL_PAD = 2
export const ANALYTE_LINE_PX = 22
export const ANALYTE_MAX_ROW = 199
export const FIT_COL_EXTRA_PX = 8
export const FIT_COL_MAX_PX = 640
const AFFINITY_CELL_CHROME = 3
const AFFINITY_CHART_MAX_PX = 640
const HEADER_SCAN_ROWS = 30
export const AFFINITY_RESULT_HEADER = 'Result'
export const AFFINITY_FIT_START = 'ligand name'
export const AFFINITY_FIT_END = 'kd'
export const SAMPLE_FIT_START = 'serial number'
export const SAMPLE_FIT_END = 'mole'

export function useAffinitySheetLayout(fitSheet, sheetName) {
  return fitSheet === 'affinity' && sheetName === AFFINITY_SHEET_NAME
}

export function previewSheetMode(fitSheet, sheetName) {
  if (fitSheet !== 'affinity') return ''
  const name = String(sheetName || '').trim()
  if (name === AFFINITY_SHEET_NAME) return 'chart'
  if (name.toLowerCase() === PLAN_SHEET_NAME.toLowerCase()) return 'plan'
  if (name.toLowerCase() === SAMPLE_INFO_SHEET_NAME.toLowerCase()) return 'sample'
  return ''
}

export function affinityTextWidth(text, fontPx = AFFINITY_FONT_PX) {
  let px = 0
  String(text || '').split(/\r?\n/).forEach((line) => {
    let linePx = 0
    for (const ch of line) {
      linePx += ch.charCodeAt(0) > 255 ? fontPx : fontPx * 0.62
    }
    px = Math.max(px, linePx)
  })
  return Math.ceil(px + 16)
}

function wrapLineCount(text, inner, fontPx) {
  const chunks = String(text || '').split(/\r?\n/)
  let lines = 0
  chunks.forEach((chunk) => {
    const words = chunk.split(/\s+/).filter(Boolean)
    if (!words.length) {
      lines += 1
      return
    }
    let row = 0
    let used = false
    words.forEach((word) => {
      const wordPx = Math.max(1, affinityTextWidth(word, fontPx) - 16)
      if (wordPx > inner) {
        if (used) lines += 1
        lines += Math.max(1, Math.ceil(wordPx / inner))
        row = 0
        used = false
        return
      }
      const gap = used ? fontPx * 0.32 : 0
      if (used && row + gap + wordPx > inner) {
        lines += 1
        row = wordPx
        return
      }
      row += gap + wordPx
      used = true
    })
    if (used) lines += 1
  })
  return Math.max(1, lines)
}

function analyteHeaderKey(text) {
  return String(text || '').replace(/\s+/g, ' ').trim().toLowerCase().replace(/[:：]\s*$/, '')
}

function previewHeaderKey(text) {
  return String(text || '').replace(/\s+/g, ' ').trim().toLowerCase()
}

function headerMatches(text, want) {
  const key = previewHeaderKey(text)
  if (key === want) return true
  if (want === 'kd') return /^kd(\s*\(.*\))?$/.test(key)
  if (want === 'mole') {
    if (/^mole(\s*\(.*\))?$/.test(key)) return true
    if (key === 'molecular weight' || /^molecular weight(\s*\(.*\))?$/.test(key)) return true
    return key === '分子量' || /^分子量\s*[（(].*[）)]$/.test(key)
  }
  return false
}

function findHeaderRange(texts, originRow, startHeader, endHeader) {
  const list = texts || []
  const limit = originRow + HEADER_SCAN_ROWS
  let start = null
  list.forEach((item) => {
    if (item.row < originRow || item.row >= limit) return
    if (!headerMatches(item.text, startHeader)) return
    if (!start || item.col < start.col) start = item
  })
  if (!start) return null
  let end = null
  list.forEach((item) => {
    if (item.row !== start.row || item.col < start.col) return
    if (!headerMatches(item.text, endHeader)) return
    if (!end || item.col > end.col) end = item
  })
  if (!end) return null
  return { startCol: start.col, endCol: end.col }
}

/** 只加宽起止表头之间的列，按表头和格子原文留足宽度，其它列不动。 */
export function layoutFitHeaderRange(texts, colWidths, originCol, originRow, startHeader, endHeader, fontPx) {
  const widths = colWidths.map((item) => item)
  const range = findHeaderRange(texts, originRow, startHeader, endHeader)
  if (!range) return widths
  const startAt = range.startCol - originCol
  const endAt = range.endCol - originCol
  if (startAt < 0 || endAt >= widths.length || startAt > endAt) return widths
  for (let colAt = startAt; colAt <= endAt; colAt += 1) {
    const col = colAt + originCol
    let need = widths[colAt] + FIT_COL_EXTRA_PX
    ;(texts || []).forEach((item) => {
      if (item.col !== col || !item.text) return
      need = Math.max(need, affinityTextWidth(item.text, fontPx))
    })
    widths[colAt] = Math.max(widths[colAt], Math.min(FIT_COL_MAX_PX, need))
  }
  return widths
}

export function analyteDisplayText(text) {
  return String(text || '').replace(/([、，,;；])[ \t]*/g, '$1\n')
}

export function layoutAnalyteColumn(texts, colWidths, rowHeights, originCol, originRow) {
  const widths = colWidths.map((item) => item)
  const heights = rowHeights.map((item) => item || ANALYTE_LINE_PX)
  const header = (texts || []).find((item) => analyteHeaderKey(item.text) === ANALYTE_HEADER)
  if (!header) return { colWidths: widths, rowHeights: heights, wrapCol: null }
  const colAt = header.col - originCol
  if (colAt < 0 || colAt >= widths.length) return { colWidths: widths, rowHeights: heights, wrapCol: null }
  const font = 12
  let token = 96
  const byRow = new Map()
  ;(texts || []).forEach((item) => {
    if (item.col !== header.col || !item.text) return
    const shown = analyteDisplayText(item.text)
    shown.split(/\r?\n/).forEach((line) => {
      line.split(/\s+/).filter(Boolean).forEach((word) => {
        token = Math.max(token, Math.ceil(affinityTextWidth(word, font) * 1.2))
      })
    })
    byRow.set(item.row, shown)
  })
  widths[colAt] = Math.min(280, Math.max(widths[colAt], token))
  const inner = Math.max(8, widths[colAt] - 18)
  byRow.forEach((text, row) => {
    const rowAt = row - originRow
    if (rowAt < 0 || rowAt >= heights.length) return
    const needed = Math.min(ANALYTE_MAX_ROW, wrapLineCount(text, inner, font) * ANALYTE_LINE_PX + 12)
    heights[rowAt] = Math.min(ANALYTE_MAX_ROW, Math.max(heights[rowAt] || 0, needed))
  })
  return { colWidths: widths, rowHeights: heights, wrapCol: header.col }
}

export function anchorInOneCell(anchor) {
  return anchor?.toCol != null
    && anchor?.toRow != null
    && anchor.fromCol === anchor.toCol
    && anchor.fromRow === anchor.toRow
}

export function affinityChartWidth(anchor) {
  const width = Math.abs((anchor?.toColOff || 0) - (anchor?.fromColOff || 0)) || anchor?.extX || 0
  const height = Math.abs((anchor?.toRowOff || 0) - (anchor?.fromRowOff || 0)) || anchor?.extY || 0
  const inner = Math.max(1, AFFINITY_CHART_ROW_PX - AFFINITY_CELL_CHROME - AFFINITY_CELL_PAD * 2)
  if (!width || !height) return AFFINITY_CHART_MIN_PX
  const fitted = Math.round(inner * (width / height))
  return Math.max(AFFINITY_CHART_MIN_PX, Math.min(AFFINITY_CHART_MAX_PX, fitted))
}

export function layoutAffinityPictures(anchors, colWidths, rowHeights, originCol, originRow) {
  const widths = colWidths.map((item) => item)
  const heights = rowHeights.map(() => AFFINITY_ROW_PX)
  const cellAnchors = []
  const floatAnchors = []
  const chartWidths = new Map()
  const chartRows = new Set()
  ;(anchors || []).forEach((anchor) => {
    if (!anchorInOneCell(anchor)) {
      floatAnchors.push(anchor)
      return
    }
    const colAt = anchor.fromCol - originCol
    const rowAt = anchor.fromRow - originRow
    if (colAt < 0 || rowAt < 0 || colAt >= widths.length || rowAt >= heights.length) {
      floatAnchors.push(anchor)
      return
    }
    const key = `${anchor.fromRow},${anchor.fromCol}`
    if (cellAnchors.some((item) => `${item.row},${item.col}` === key)) {
      floatAnchors.push(anchor)
      return
    }
    chartWidths.set(colAt, Math.max(chartWidths.get(colAt) || 0, affinityChartWidth(anchor)))
    chartRows.add(rowAt)
    cellAnchors.push({ row: anchor.fromRow, col: anchor.fromCol, anchor })
  })
  for (let index = 0; index < widths.length; index += 1) {
    widths[index] = chartWidths.has(index)
      ? chartWidths.get(index)
      : Math.round(widths[index] * AFFINITY_TEXT_SCALE)
  }
  chartRows.forEach((rowAt) => {
    heights[rowAt] = AFFINITY_CHART_ROW_PX
  })
  return { colWidths: widths, rowHeights: heights, cellAnchors, floatAnchors }
}

/** 亲和力结果表只筛 Result 列。picked 为空表示全看，命中用格子里的原文。 */
export function filterAffinityResultRows(rows, resultCol, headerRow, picked) {
  const list = rows || []
  if (resultCol == null || !picked?.length) return list
  const want = new Set(picked)
  return list.filter((row) => {
    if (row.number <= headerRow) return true
    const cell = (row.cells || []).find((item) => item.col === resultCol)
    return want.has(String(cell?.text ?? ''))
  })
}

export function affinityResultChoices(rows, resultCol, headerRow) {
  if (resultCol == null) return []
  const seen = []
  const have = new Set()
  ;(rows || []).forEach((row) => {
    if (row.number <= headerRow) return
    const cell = (row.cells || []).find((item) => item.col === resultCol)
    const text = String(cell?.text ?? '')
    if (have.has(text)) return
    have.add(text)
    seen.push(text)
  })
  return seen
}

export function anchorBox(anchor, colWidths, rowHeights, originCol, originRow) {
  const left = along(colWidths, originCol, anchor.fromCol, anchor.fromColOff, DEFAULT_COL_PX)
  const top = along(rowHeights, originRow, anchor.fromRow, anchor.fromRowOff, DEFAULT_ROW_PX)
  const right = anchor.toCol == null
    ? left + (anchor.extX || 0) / EMU_PER_PX
    : along(colWidths, originCol, anchor.toCol, anchor.toColOff, DEFAULT_COL_PX)
  const bottom = anchor.toRow == null
    ? top + (anchor.extY || 0) / EMU_PER_PX
    : along(rowHeights, originRow, anchor.toRow, anchor.toRowOff, DEFAULT_ROW_PX)
  return {
    left: Math.round(GUTTER_PX + left),
    top: Math.round(HEADER_PX + top),
    width: Math.max(1, Math.round(right - left)),
    height: Math.max(1, Math.round(bottom - top)),
  }
}
