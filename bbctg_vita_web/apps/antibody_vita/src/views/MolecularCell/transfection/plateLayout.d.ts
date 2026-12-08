export const PLATE_ROWS: string[];
export const PLATE_COLUMNS: number;
export const WELLS_PER_PLATE: number;

export function platesFromItems(
  items: Array<{
    protein_name?: unknown;
    heavy_chain?: unknown;
    light_chain?: unknown;
  }>,
): Array<{
  no: number;
  plate_no?: string;
  rows: Array<{
    letter: string;
    wells: Array<{
      label: string;
      name: string;
      title: string;
    }>;
  }>;
}>;
