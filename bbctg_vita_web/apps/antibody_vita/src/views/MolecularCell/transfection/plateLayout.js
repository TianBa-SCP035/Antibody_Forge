/** 转染清单排成 96 孔板：按行序竖向填充，A1→H1，再 A2→H2。 */

export const PLATE_ROWS = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']
export const PLATE_COLUMNS = 12
export const WELLS_PER_PLATE = PLATE_ROWS.length * PLATE_COLUMNS

export function platesFromItems(items) {
  const source = Array.isArray(items) ? items : []
  const plates = []
  for (let start = 0; start < source.length; start += WELLS_PER_PLATE) {
    const slice = source.slice(start, start + WELLS_PER_PLATE)
    plates.push({
      no: plates.length + 1,
      rows: PLATE_ROWS.map((letter, rowIndex) => ({
        letter,
        wells: Array.from({ length: PLATE_COLUMNS }, (_, columnIndex) => {
          const item = slice[columnIndex * PLATE_ROWS.length + rowIndex] || null
          const name = item?.protein_name || ''
          return {
            label: `${letter}${columnIndex + 1}`,
            name,
            title: item
              ? [name, item.heavy_chain, item.light_chain].filter(Boolean).join(' · ')
              : '',
          }
        }),
      })),
    })
  }
  return plates
}
