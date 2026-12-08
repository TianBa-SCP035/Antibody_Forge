import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const DETECTION_PAGE = 'molecular.page.detection_synthesis';
export const DETECTION_EDIT = 'molecular.detection_synthesis.edit';

const BASE = '/molecular-cell/detection-synthesis';
const SAVE_TIMEOUT = 5000;
const UPLOAD_TIMEOUT = 120_000;

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchDetectionList(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function saveDetectionOrder(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/save`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function concludeDetectionOrder(id: number) {
  return requestClient.post(`${BASE}/conclude`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function handoffDetectionPlasmid(id: number) {
  return requestClient.post(`${BASE}/handoff_plasmid`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function uploadDetectionFile(orderId: number, fileKind: string, file: File) {
  const form = new FormData();
  form.append('order_id', String(orderId));
  form.append('file_kind', fileKind);
  form.append('file', file);
  return requestClient.post(`${BASE}/files/upload`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: UPLOAD_TIMEOUT,
    ...skipGlobalErrorHandler,
  });
}

export function deleteDetectionFile(id: number) {
  return requestClient.post(`${BASE}/files/delete`, { id }, skipGlobalErrorHandler);
}

export function downloadDetectionFile(id: number) {
  return requestClient.download(`${BASE}/files/${id}`, {
    method: 'GET',
    timeout: UPLOAD_TIMEOUT,
    responseReturn: 'body',
  } as Parameters<typeof requestClient.download>[1]);
}
