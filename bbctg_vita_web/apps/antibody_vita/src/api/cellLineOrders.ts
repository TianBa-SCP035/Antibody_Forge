import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const CELL_LINE_ORDER_PAGE = 'cell_line.page.order';
export const CELL_LINE_ORDER_CREATE = 'cell_line.order.create';
export const CELL_LINE_ORDER_DELETE = 'cell_line.order.delete';
export const CELL_LINE_ORDER_EDIT = 'cell_line.order.edit';

export interface CellLineOrder {
  id: number;
  target: null | string;
  registration_date: string;
  project_no: null | string;
  ordered_by: string;
  category: null | string;
  required_date: null | string;
  cell_name: null | string;
  quantity: null | string;
  plasmid_name: null | string;
  test_requirements: null | string;
  plasmid_status: null | string;
  system_1: null | string;
  system_2: null | string;
  system_3: null | string;
  infection_date: null | string;
  basal_cell: null | string;
  experiment_status: null | string;
  remarks: null | string;
}

export type CellLineOrderDraft = Partial<Omit<CellLineOrder, 'id'>>;

export interface CellLineOrderSort {
  sort_field: Exclude<keyof CellLineOrderDraft, 'remarks'>;
  sort_dir: 'asc' | 'desc';
}

export interface CellLineOrderListResponse {
  items: CellLineOrder[];
  total: number;
  page?: number;
}

const path = '/cell-line-construction/orders';

export function fetchCellLineOrders(page: number, limit: number, sort: CellLineOrderSort | null = null) {
  return requestClient.get<CellLineOrderListResponse>(path, {
    params: { page, limit, ...sort },
    ...skipGlobalErrorHandler,
  });
}

export function queryCellLineOrders(payload: Record<string, unknown>) {
  return requestClient.post<CellLineOrderListResponse>(`${path}/list`, payload, skipGlobalErrorHandler);
}

export function fetchCellLineOrderColumnValues(payload: Record<string, unknown>) {
  return requestClient.post<{ items: Array<{ label?: string; value: string }>; truncated?: boolean }>(
    `${path}/column_values`,
    payload,
    skipGlobalErrorHandler,
  );
}

export function createCellLineOrder(data: CellLineOrderDraft) {
  return requestClient.post<CellLineOrder>(path, data, skipGlobalErrorHandler);
}

export function updateCellLineOrder(id: number, data: CellLineOrderDraft) {
  return requestClient.post<CellLineOrder>(`${path}/${id}/update`, data, skipGlobalErrorHandler);
}

export function deleteCellLineOrder(id: number) {
  return requestClient.post<{ id: number }>(`${path}/${id}/delete`, {}, skipGlobalErrorHandler);
}
