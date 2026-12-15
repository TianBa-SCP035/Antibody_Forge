import { requestClient } from '#/api/request';

export interface CellLineOrder {
  id: number;
  target: null | string;
  registration_date: string;
  project_no: string;
  ordered_by: string;
  category: null | string;
  required_date: string;
  cell_name: null | string;
  quantity: null | string;
  plasmid_name: null | string;
  test_requirements: string;
  plasmid_status: null | string;
  system_1: null | string;
  system_2: null | string;
  system_3: null | string;
  infection_date: null | string;
  remarks: null | string;
}

export type CellLineOrderDraft = Partial<Omit<CellLineOrder, 'id'>>;

export interface CellLineOrderSort {
  sort_field: Exclude<keyof CellLineOrderDraft, 'remarks'>;
  sort_dir: 'asc' | 'desc';
}

const path = '/cell-line-construction/orders';

export function fetchCellLineOrders(page: number, limit: number, sort: CellLineOrderSort | null = null) {
  return requestClient.get<{ items: CellLineOrder[]; total: number }>(path, {
    params: { page, limit, ...sort },
  });
}

export function createCellLineOrder(data: CellLineOrderDraft) {
  return requestClient.post<CellLineOrder>(path, data);
}
