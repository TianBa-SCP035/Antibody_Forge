export interface ManualPlateRow {
  row: number
  position: string
  protein_name: string
  heavy_chain: string
  light_chain: string
}

export interface ManualPlateRead {
  rows: unknown[][]
}

export const MANUAL_HEADER: readonly string[]

export const MAX_MANUAL_ROWS: number

export function manualRowsFromSheet(rows: unknown): { header: string[]; items: ManualPlateRow[] }

export function manualRowsFromWorkbook<Sheet>(
  book: { SheetNames: string[]; Sheets: Record<string, Sheet> },
  readSheet: (sheet: Sheet) => ManualPlateRead,
): { header: string[]; items: ManualPlateRow[] }
