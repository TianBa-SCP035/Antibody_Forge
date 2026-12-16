/** 手搓版布局：第一行固定四列，后面每行一个孔。校验孔位和重轻链由后端做。 */

export const MANUAL_HEADER = Object.freeze(['位置', '抗体名称', '重链名称', '轻链名称'])
export const MAX_MANUAL_ROWS = 5000

function text(value) {
  return String(value ?? '').trim().replace(/^\uFEFF/, '')
}

export function manualRowsFromSheet(rows) {
  const lines = Array.isArray(rows) ? rows : []
  const header = (Array.isArray(lines[0]) ? lines[0] : []).slice(0, 4).map(text)
  if (header.length < 4 || header.some((cell, index) => cell !== MANUAL_HEADER[index])) {
    throw new Error('表头必须是第一行：A1 位置、B1 抗体名称、C1 重链名称、D1 轻链名称')
  }
  const items = []
  for (let index = 1; index < lines.length; index += 1) {
    const cells = Array.isArray(lines[index]) ? lines[index] : []
    const position = text(cells[0])
    const protein_name = text(cells[1])
    const heavy_chain = text(cells[2])
    const light_chain = text(cells[3])
    if (!position && !protein_name && !heavy_chain && !light_chain) continue
    items.push({ row: index + 1, position, protein_name, heavy_chain, light_chain })
  }
  if (!items.length) throw new Error('文件里没有抗体')
  if (items.length > MAX_MANUAL_ROWS) throw new Error(`单次最多 ${MAX_MANUAL_ROWS} 行`)
  return { header: [...MANUAL_HEADER], items }
}

/** 只读第一张表。readSheet(sheet) 返回 { rows }。 */
export function manualRowsFromWorkbook(book, readSheet) {
  const name = book?.SheetNames?.[0]
  if (!name) throw new Error('文件里没有表')
  const { rows } = readSheet(book.Sheets[name])
  return manualRowsFromSheet(rows)
}
