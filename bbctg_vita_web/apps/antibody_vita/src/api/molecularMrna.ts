import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const MRNA_PAGE = 'molecular.page.mrna_library';
export const MRNA_EDIT = 'molecular.mrna_library.edit';
export { MRNA_REVIEW } from '#/utils/molecularManage';

const BASE = '/molecular-cell/mrna-library';
const SAVE_TIMEOUT = 5000;
const UPLOAD_TIMEOUT = 120_000;

const downloadConfig = {
  responseReturn: 'body',
} as Parameters<typeof requestClient.download>[1];

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchMrnaStocks(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function saveMrnaStock(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/save`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function deleteMrnaStock(id: number) {
  return requestClient.post(`${BASE}/delete`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function saveMrnaStockBatch(data: { items: Record<string, unknown>[] }) {
  return requestClient.post(`${BASE}/save-batch`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function downloadMrnaStockTemplate() {
  return requestClient.download(`${BASE}/import/template`, {
    method: 'GET',
    timeout: UPLOAD_TIMEOUT,
    ...downloadConfig,
  });
}

export function importMrnaStocks(file: File) {
  const form = new FormData();
  form.append('file', file);
  return requestClient.post(`${BASE}/import`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: UPLOAD_TIMEOUT,
    ...skipGlobalErrorHandler,
  });
}

export function downloadMrnaCheckoutTemplate() {
  return requestClient.download(`${BASE}/checkout/template`, {
    method: 'GET',
    timeout: UPLOAD_TIMEOUT,
    ...downloadConfig,
  });
}

export function importMrnaCheckouts(file: File) {
  const form = new FormData();
  form.append('file', file);
  return requestClient.post(`${BASE}/checkout/import`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: UPLOAD_TIMEOUT,
    ...skipGlobalErrorHandler,
  });
}

export function fetchMrnaCheckouts(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/checkout/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function submitMrnaCheckout(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/checkout/submit`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function reviewMrnaCheckout(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/checkout/review`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function exportMrnaStocks(data: Record<string, unknown>) {
  return requestClient.download(`${BASE}/stock/export`, {
    data,
    method: 'POST',
    timeout: UPLOAD_TIMEOUT,
    ...downloadConfig,
  });
}

export function exportMrnaCheckouts(data: Record<string, unknown>) {
  return requestClient.download(`${BASE}/export`, {
    data,
    method: 'POST',
    timeout: UPLOAD_TIMEOUT,
    ...downloadConfig,
  });
}

export function fetchMrnaQc(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/qc/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function uploadMrnaQc(file: File, rowText: string, imageKind = 'mRNA转染流式结果') {
  const form = new FormData();
  form.append('file', file);
  form.append('row_text', rowText);
  form.append('image_kind', imageKind);
  return requestClient.post(`${BASE}/qc/upload`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: UPLOAD_TIMEOUT,
    ...skipGlobalErrorHandler,
  });
}

export function assignMrnaQc(id: number, stockId: number) {
  return requestClient.post(`${BASE}/qc/assign`, { id, stock_id: stockId }, skipGlobalErrorHandler);
}

export function mrnaQcFileUrl(fileId: number) {
  return `/api/molecular-cell/mrna-library/qc/${fileId}`;
}
