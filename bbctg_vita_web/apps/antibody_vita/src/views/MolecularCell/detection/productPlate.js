/** 产物 ELISA 热力表：稀释度、孔标记和结论。嵌入板按对照板固定 A2、A3 的平均再乘 2 判。未嵌入的格子仍用服务端按表头 NC 算的掩码，页面不再打开未嵌入抽屉。 */

export const DEFAULT_DILUTIONS = ['100', '500', '2500', '12500', '62500', '312500', '1562500', '']

/** 嵌入对照板列号上方的固定标记，只标 A 行成对孔。空列留空框，不看 Excel 表头。 */
export const CONTROL_PLATE_MARKS = ['', 'NC', 'NC', '', 'ISO', 'ISO', '', 'PC1', 'PC1', '', 'PC2', 'PC2']

/** 嵌入对照板参与阈值的孔：A2、A3。ISO、PC 不进来。 */
const CONTROL_NC_COLUMNS = [1, 2]

export function displayDilutions(value, fallback = false) {
  const blank = Array(8).fill('')
  if (!Array.isArray(value)) return fallback ? DEFAULT_DILUTIONS.slice() : blank
  const rows = Array.from({ length: 8 }, (_, index) => String(value[index] ?? ''))
  if (fallback && rows.every((item) => !String(item).trim())) return DEFAULT_DILUTIONS.slice()
  return rows
}

export function wellHeaders(parsed) {
  const headers = parsed?.headers
  return Array.from({ length: 12 }, (_, index) => String(headers?.[index] || '').trim())
}

export function conclusionRows({ headers, matrix, positive, dilutions }) {
  const marks = wellHeaders({ headers })
  const dils = displayDilutions(dilutions, true)
  const rows = []
  for (let column = 0; column < 12; column += 1) {
    const mark = marks[column]
    const hasValue = Array.isArray(matrix) && matrix.some((row) => {
      const value = Array.isArray(row) ? row[column] : null
      return value != null && value !== ''
    })
    if (!mark && !hasValue) continue
    let result = ''
    let hasPositive = false
    if (Array.isArray(positive)) {
      for (let rowIndex = 0; rowIndex < 8; rowIndex += 1) {
        if (!positive[rowIndex]?.[column]) continue
        hasPositive = true
        const dil = String(dils[rowIndex] || '').trim()
        if (dil) result = dil
      }
    }
    if (!result && hasPositive) result = '阳性'
    rows.push({
      column: String(column + 1),
      mark: mark || '样品',
      result: result || '阴性',
    })
  }
  return rows
}

function csvCell(value) {
  const text = String(value ?? '')
  if (/[",\n]/.test(text)) return `"${text.replace(/"/g, '""')}"`
  return text
}

export function conclusionCsv(rows) {
  const lines = ['列,标记,结论']
  for (const row of rows || []) lines.push([row.column, row.mark, row.result].map(csvCell).join(','))
  return `\uFEFF${lines.join('\n')}\n`
}

function isNumericWell(value) {
  if (typeof value === 'boolean' || value == null || value === '') return false
  if (typeof value === 'number') return Number.isFinite(value)
  if (typeof value === 'string' && value.trim()) return Number.isFinite(Number(value))
  return false
}

export function controlNcThreshold(matrix) {
  const row = Array.isArray(matrix?.[0]) ? matrix[0] : null
  if (!row) return null
  const values = []
  for (const column of CONTROL_NC_COLUMNS) {
    if (!isNumericWell(row[column])) continue
    values.push(Number(row[column]))
  }
  if (!values.length) return null
  return values.reduce((sum, value) => sum + value, 0) / values.length * 2
}

export function aboveThreshold(value, threshold) {
  if (!Number.isFinite(threshold) || !isNumericWell(value)) return false
  return Number(value) > threshold
}

export function positiveMask(matrix, threshold) {
  if (!Number.isFinite(threshold) || !Array.isArray(matrix)) return null
  return Array.from({ length: 8 }, (_, rowIndex) => (
    Array.from({ length: 12 }, (_, column) => aboveThreshold(matrix[rowIndex]?.[column], threshold))
  ))
}

export function absorbanceCount(matrix) {
  let count = 0
  if (!Array.isArray(matrix)) return 0
  for (const row of matrix.slice(0, 8)) {
    const values = Array.isArray(row) ? row : []
    for (let column = 0; column < 12; column += 1) {
      if (isNumericWell(values[column])) count += 1
    }
  }
  return count
}

export function positiveCount(positive) {
  let count = 0
  if (!Array.isArray(positive)) return 0
  for (const row of positive.slice(0, 8)) {
    const values = Array.isArray(row) ? row : []
    for (let column = 0; column < 12; column += 1) {
      if (values[column]) count += 1
    }
  }
  return count
}

/** 嵌入检测板右上角填的总孔数。空着、0 或不是正整数都按 96。 */
export const DEFAULT_WELL_TOTAL = 96

export function wellTotal(value) {
  const text = String(value ?? '').trim()
  if (!/^\d+$/.test(text)) return DEFAULT_WELL_TOTAL
  const number = Number(text)
  if (!Number.isSafeInteger(number) || number < 1) return DEFAULT_WELL_TOTAL
  return number
}

export function summaryRow(plateNo, plate, { control = false, matrix, positive, wells } = {}) {
  const measured = absorbanceCount(matrix)
  const name = String(plate?.original_name || '').trim()
  const file = name || '未导入'
  // 没有吸光度，或没有按阈值算出的阳性掩码，都不能当成全阴。
  if (control || measured <= 0 || !Array.isArray(positive)) {
    return { plate: plateNo, file, positive: '—', rate: '—' }
  }
  const count = positiveCount(positive)
  const total = wellTotal(wells)
  const rate = `${((count / total) * 100).toFixed(1)}%`
  return { plate: plateNo, file, positive: String(count), rate }
}

function summaryFileLabel(file) {
  const name = String(file ?? '').trim()
  if (!name || name === '未导入') return '未导入'
  const label = name.replace(/\.(xlsx|xls|csv)$/i, '').trim()
  return label || '未导入'
}

/** 嵌入 ELISA 结论横表：第一行是文件名，阳性孔和阳性率在下面。对照板列仍由调用方排在前面。 */
export function summarySheetRows(rows) {
  const plate = ['板号']
  const positive = ['阳性孔']
  const rate = ['阳性率']
  for (const row of rows || []) {
    plate.push(summaryFileLabel(row?.file))
    positive.push(row?.positive ?? '—')
    rate.push(row?.rate ?? '—')
  }
  return [plate, positive, rate]
}

const PLATE_ROW_LABELS = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']
const SPECIES_KEYS = ['human', 'cyno', 'mouse', 'dog']
const POSITIVE_MARK = '√'
const NEGATIVE_MARK = '×'

function speciesKey(name) {
  const folded = String(name || '').toLowerCase()
  let best = null
  for (const word of SPECIES_KEYS) {
    const at = folded.indexOf(word)
    if (at < 0) continue
    if (!best || at < best.at) best = { word, at }
  }
  return best?.word || ''
}

/** 检测信息里含 human、cyno、mouse、dog 的名称。每种只留第一次出现的完整名称。 */
export function speciesHeaders(controls) {
  const seen = new Set()
  const headers = []
  for (const item of controls || []) {
    const name = String(item?.name ?? '').trim()
    const key = speciesKey(name)
    if (!key || seen.has(key)) continue
    seen.add(key)
    headers.push(name)
  }
  return headers
}

function plateList(value) {
  if (!Array.isArray(value)) return []
  return value.map((item) => String(item ?? '').trim()).filter(Boolean)
}

function bcNumbers(text) {
  return [...String(text || '').matchAll(/BC-(\d+)/gi)].map((item) => item[1])
}

/** 文件名里的 BC-数字对上 plate_nos。对不上就用去掉扩展名的文件名。 */
export function matchPlateLabel(fileName, plateNos) {
  const stem = summaryFileLabel(fileName)
  const plates = plateList(plateNos)
  const fileKeys = new Set(bcNumbers(stem))
  const matched = plates.filter((plate) => bcNumbers(plate).some((key) => fileKeys.has(key)))
  if (matched.length === 1) return matched[0]
  if (matched.length > 1) {
    const contained = matched.filter((plate) => stem.toLowerCase().includes(plate.toLowerCase()))
    return (contained.length === 1 ? contained : matched)[0]
  }
  const contained = plates.filter((plate) => stem.toLowerCase().includes(plate.toLowerCase()))
  if (contained.length === 1) return contained[0]
  if (contained.length > 1) return contained.sort((a, b) => b.length - a.length)[0]
  return stem || '未导入'
}

export function plateTailNumber(plateNo) {
  const match = String(plateNo ?? '').match(/(\d+)\s*$/)
  return match ? match[1] : String(plateNo ?? '').trim()
}

export function uploadDayKey(value) {
  const match = String(value ?? '').trim().match(/^(\d{4})-(\d{2})-(\d{2})/)
  return match ? `${match[1]}${match[2]}${match[3]}` : ''
}

function earliestDay(values) {
  const days = (values || []).map(uploadDayKey).filter(Boolean).sort()
  return days[0] || ''
}

function safeFilePart(value) {
  const text = String(value ?? '').trim().replace(/[\\/:*?"<>|]/g, '_')
  return text || '靶点'
}

export function detectionExportFilename(day, target, tails) {
  const joined = (Array.isArray(tails) && tails.length ? tails : ['']).join('-')
  return `【${day || ''}】${safeFilePart(target)}_(${joined})_PCR检测.xlsx`
}

function excelSheetName(name, used) {
  const cleaned = String(name || '板').replace(/[:\\/?*[\]]/g, ' ').trim() || '板'
  const base = cleaned.length > 31 ? cleaned.slice(0, 31) : cleaned
  let candidate = base
  let serial = 2
  while (used.has(candidate)) {
    const suffix = `~${serial}`
    candidate = `${base.slice(0, Math.max(1, 31 - suffix.length))}${suffix}`
    serial += 1
  }
  used.add(candidate)
  return candidate
}

function plateRank(label, plates) {
  const index = plates.indexOf(label)
  return index === -1 ? plates.length : index
}

/** 一块检测板里有吸光度的孔。板号直接拼孔号。标红 √，有数没标红 ×。各种属列同一套标记。 */
export function detectionWellRows(plateNo, matrix, threshold, headers) {
  const positive = positiveMask(matrix, threshold)
  const names = Array.isArray(headers) ? headers : []
  const rows = [['编号', ...names]]
  for (let rowIndex = 0; rowIndex < 8; rowIndex += 1) {
    for (let column = 0; column < 12; column += 1) {
      if (!isNumericWell(matrix?.[rowIndex]?.[column])) continue
      const mark = positive?.[rowIndex]?.[column] ? POSITIVE_MARK : NEGATIVE_MARK
      rows.push([`${plateNo}${PLATE_ROW_LABELS[rowIndex]}${column + 1}`, ...names.map(() => mark)])
    }
  }
  return rows
}

/** 多块检测板合成一个文件。工作表按 plate_nos 的顺序，表名是完整板号。 */
export function detectionResultBook({ plates, plateNos, controls, threshold, target } = {}) {
  const headers = speciesHeaders(controls)
  const known = plateList(plateNos)
  const ordered = (plates || []).map((plate, index) => ({
    plate,
    index,
    label: matchPlateLabel(plate?.original_name, known),
  }))
  ordered.sort((a, b) => plateRank(a.label, known) - plateRank(b.label, known) || a.index - b.index)
  const used = new Set()
  const sheets = ordered.map((item) => ({
    name: excelSheetName(item.label, used),
    rows: detectionWellRows(item.label, item.plate?.matrix, threshold, headers),
  }))
  return {
    filename: detectionExportFilename(
      earliestDay(ordered.map((item) => item.plate?.created_at)),
      target,
      ordered.map((item) => plateTailNumber(item.label)),
    ),
    sheets,
  }
}
