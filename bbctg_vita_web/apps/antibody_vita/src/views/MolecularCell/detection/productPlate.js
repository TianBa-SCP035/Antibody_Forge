/** 产物 ELISA 热力表：稀释度、孔标记和结论。阈值在服务端按对照板 NC 平均的两倍算。 */

export const DEFAULT_DILUTIONS = ['100', '500', '2500', '12500', '62500', '312500', '1562500', '']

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
    if (Array.isArray(positive)) {
      for (let rowIndex = 0; rowIndex < 8; rowIndex += 1) {
        if (!positive[rowIndex]?.[column]) continue
        result = String(dils[rowIndex] || '').trim() || '阳性'
      }
    }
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
