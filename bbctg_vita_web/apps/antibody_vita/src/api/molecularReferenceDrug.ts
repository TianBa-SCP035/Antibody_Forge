import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const REFERENCE_DRUG_PAGE = 'molecular.page.reference_drug';
export const REFERENCE_DRUG_EDIT = 'molecular.reference_drug.edit';

const BASE = '/molecular-cell/reference-drug';
const SAVE_TIMEOUT = 5000;
const BATCH_SAVE_TIMEOUT = 120_000;
const FILE_TIMEOUT = 120_000;
const downloadConfig = {
  skipErrorHandler: true,
} as Parameters<typeof requestClient.download>[1];

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchReferenceDrugList(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function saveReferenceDrug(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/save`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function batchSaveReferenceDrugs(data: { items: Array<Record<string, unknown>> }) {
  return requestClient.post<{ items: Array<Record<string, unknown>> }>(
    `${BASE}/batch_save`,
    data,
    { timeout: BATCH_SAVE_TIMEOUT, ...skipGlobalErrorHandler },
  );
}

export function deleteReferenceDrug(id: number) {
  return requestClient.post(`${BASE}/delete`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function importReferenceDrugs(file: File) {
  const form = new FormData();
  form.append('file', file);
  return requestClient.post(`${BASE}/import`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: FILE_TIMEOUT,
    ...skipGlobalErrorHandler,
  });
}

export function downloadReferenceDrugTemplate() {
  return requestClient.download(`${BASE}/template`, {
    method: 'GET',
    timeout: FILE_TIMEOUT,
    responseReturn: 'body',
    ...downloadConfig,
  });
}

export function exportReferenceDrugs(data: Record<string, unknown>) {
  return requestClient.download(`${BASE}/export`, {
    data,
    method: 'POST',
    timeout: FILE_TIMEOUT,
    responseReturn: 'body',
    ...downloadConfig,
  });
}
