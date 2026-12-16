/** 产物 ELISA 热力表：稀释度、孔标记和结论。嵌入板按对照板固定 A2、A3 的平均再乘 2 判，点靶点抽屉仍用服务端按表头 NC 算的掩码。 */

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

export function summaryRow(plateNo, plate, { control = false, matrix, positive } = {}) {
  const total = absorbanceCount(matrix)
  const name = String(plate?.original_name || '').trim()
  const file = name || '未导入'
  // 没有吸光度，或没有按阈值算出的阳性掩码，都不能当成全阴。
  if (control || total <= 0 || !Array.isArray(positive)) {
    return { plate: plateNo, file, positive: '—', rate: '—' }
  }
  const count = positiveCount(positive)
  const rate = `${((count / total) * 100).toFixed(1)}%`
  return { plate: plateNo, file, positive: String(count), rate }
}

function summaryFileLabel(file) {
  const name = String(file ?? '').trim()
  if (!name) return '未导入'
  return name.replace(/\.xlsx$/i, '')
}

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
