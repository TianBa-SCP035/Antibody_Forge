import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const PRIMER_EDIT = 'molecular.primer.edit';

const BASE = '/molecular-cell/library-orders/catalog';
const downloadConfig = {
  skipErrorHandler: true,
} as Parameters<typeof requestClient.download>[1];

export interface PrimerItem {
  id: number;
  name: string;
  family: string;
  direction: null | string;
  version: null | string;
  short_sequence: string;
  homology_arm_1: null | string;
  homology_arm_2: null | string;
  note: null | string;
  active: boolean;
  updated_at?: null | string;
}

export interface PrimerListQuery {
  name?: string;
  sequence?: string;
  check_keyword?: string;
  note?: string;
  family?: string | string[];
  direction?: string | string[];
  active?: boolean;
  field_filters?: Array<Record<string, unknown>>;
  sort_field?: string;
  sort_dir?: string;
  page?: number;
  limit?: number;
}

export interface PrimerColumnValuesQuery extends PrimerListQuery {
  field: string;
  value_keyword?: string;
  value_limit?: number;
  value_order?: string;
}

export type PrimerSavePayload = Omit<
  PrimerItem,
  'id' | 'updated_at' | 'version' | 'homology_arm_1' | 'homology_arm_2'
> & { id?: number };

export interface PrimerListResult {
  items: PrimerItem[];
  total: number;
  page: number;
  limit: number;
  stats: {
    total: number;
    families: { name: string; count: number }[];
  };
}

export function fetchPrimerCatalog(data: PrimerListQuery = {}) {
  return requestClient.post<PrimerListResult>(`${BASE}/list`, data);
}

export function savePrimer(data: PrimerSavePayload) {
  return requestClient.post<PrimerItem>(`${BASE}/save`, data, {
    timeout: 5000,
    ...skipGlobalErrorHandler,
  });
}

export function fetchPrimerColumnValues(data: PrimerColumnValuesQuery) {
  return requestClient.post<{ items: Array<{ count: number; label?: string; value: string }>; truncated: boolean }>(
    `${BASE}/column_values`,
    data,
    skipGlobalErrorHandler,
  );
}

export function fetchPrimerIds(data: PrimerListQuery = {}) {
  return requestClient.post<{ ids: number[] }>(`${BASE}/ids`, data);
}

export function batchUpdatePrimers(data: {
  ids: number[];
  active?: boolean;
  family?: string;
  direction?: string;
}) {
  return requestClient.post<{ total: number }>(`${BASE}/batch_update`, data, {
    timeout: 30_000,
    ...skipGlobalErrorHandler,
  });
}

export function batchDeletePrimers(ids: number[]) {
  return requestClient.post<{ deleted: number; skipped: string[] }>(`${BASE}/batch_delete`, { ids }, {
    timeout: 30_000,
    ...skipGlobalErrorHandler,
  });
}

export function deletePrimer(id: number) {
  return requestClient.post<{ id: number }>(`${BASE}/delete`, { id }, {
    timeout: 5000,
    ...skipGlobalErrorHandler,
  });
}

export function batchSavePrimers(items: PrimerSavePayload[]) {
  return requestClient.post<{ created: number; total: number; updated: number }>(
    `${BASE}/batch_save`,
    { items },
    { timeout: 120_000, ...skipGlobalErrorHandler },
  );
}

export interface PrimerPlateSummary {
  id: number;
  name: string;
  filled: number;
}

export interface PrimerPlateWell {
  row: string;
  col: number;
  primer_id: null | number;
  primer_name: null | string;
}

export interface PrimerPlateDetail {
  id: number;
  name: string;
  wells: PrimerPlateWell[];
}

export function fetchPrimerPlates() {
  return requestClient.get<{ items: PrimerPlateSummary[] }>(`${BASE}/plates`);
}

export function fetchPrimerPlate(id: number) {
  return requestClient.get<PrimerPlateDetail>(`${BASE}/plates/${id}`);
}

export function savePrimerPlate(data: { id?: number; name: string }) {
  return requestClient.post<{ id: number; name: string }>(`${BASE}/plates/save`, data, {
    timeout: 5000,
    ...skipGlobalErrorHandler,
  });
}

export function deletePrimerPlate(id: number) {
  return requestClient.post<{ id: number }>(`${BASE}/plates/delete`, { id }, {
    timeout: 5000,
    ...skipGlobalErrorHandler,
  });
}

export function savePrimerPlateWells(data: {
  id: number;
  wells: Array<{ row: string; col: number; primer_name?: null | string }>;
}) {
  return requestClient.post<PrimerPlateDetail>(`${BASE}/plates/wells`, data, {
    timeout: 15000,
    ...skipGlobalErrorHandler,
  });
}

export function importPrimerPlates(rows: Array<Array<string | number | null>>) {
  return requestClient.post<{
    created: number;
    updated: number;
    items: Array<{ id: number; name: string }>;
  }>(`${BASE}/plates/import`, { rows }, {
    timeout: 120_000,
    ...skipGlobalErrorHandler,
  });
}

export function exportPrimerCatalog(data: PrimerListQuery) {
  return requestClient.download(`${BASE}/export`, {
    data,
    method: 'POST',
    timeout: 360_000,
    ...downloadConfig,
  });
}
