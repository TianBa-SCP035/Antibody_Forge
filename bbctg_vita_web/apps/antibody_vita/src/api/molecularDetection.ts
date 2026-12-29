import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const DETECTION_PAGE = 'molecular.page.detection_synthesis';
export const DETECTION_EDIT = 'molecular.detection_synthesis.edit';
export const DETECTION_STATUS_EDIT = 'molecular.detection_synthesis.status_edit';
export const DETECTION_HANDOFF = 'molecular.detection_synthesis.handoff';
export const DETECTION_MANAGE = 'molecular.detection_synthesis.manage';

const BASE = '/molecular-cell/detection-synthesis';
const SAVE_TIMEOUT = 5000;
const BATCH_SAVE_TIMEOUT = 120_000;
const UPLOAD_TIMEOUT = 120_000;
const PRODUCT_TIMEOUT = 120_000;

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchDetectionList(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function fetchDetectionColumnValues(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/column_values`, data, skipGlobalErrorHandler);
}

export function fetchDetectionOrder(id: number) {
  return requestClient.post(`${BASE}/order`, { id }, skipGlobalErrorHandler);
}

export function saveDetectionOrder(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/save`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function saveDetectionOrdersBatch(items: Array<Record<string, unknown>>) {
  return requestClient.post<{ items: Array<Record<string, unknown>> }>(
    `${BASE}/batch_save`,
    { items },
    { timeout: BATCH_SAVE_TIMEOUT, ...skipGlobalErrorHandler },
  );
}

export function stampDetectionDate(id: number, field: 'test_sent_on' | 'synthesis_on') {
  return requestClient.post(`${BASE}/stamp`, { id, field }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function concludeDetectionOrder(id: number, fromWorkbench = false) {
  return requestClient.post(
    `${BASE}/conclude`,
    { id, from_workbench: fromWorkbench },
    { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler },
  );
}

export function deleteDetectionOrder(id: number) {
  return requestClient.post(`${BASE}/delete`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function handoffDetectionPlasmid(
  id: number,
  data: { synthesis_code?: string; synthetic_count?: number; batch_label?: string; from_workbench?: boolean } = {},
) {
  return requestClient.post(
    `${BASE}/handoff_plasmid`,
    { id, ...data },
    { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler },
  );
}

export function uploadDetectionFile(orderId: number, file: File, placement?: 'product', task?: { id: string; archiveId?: number; signal: AbortSignal; onProgress: (event: { loaded: number; total?: number }) => void }) {
  const form = new FormData();
  form.append('order_id', String(orderId));
  form.append('file', file);
  if (placement) form.append('placement', placement);
  if (task) form.append('task_id', task.id);
  if (task?.archiveId) form.append('archive_id', String(task.archiveId));
  return requestClient.post(`${BASE}/files/upload`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: task ? 900_000 : UPLOAD_TIMEOUT,
    signal: task?.signal,
    onUploadProgress: task?.onProgress,
    ...skipGlobalErrorHandler,
  });
}

export function sequenceTask(id: string, action?: 'cancel' | 'retry-sync') {
  const url = `${BASE}/files/tasks/${id}`;
  return action
    ? requestClient.post(`${url}/${action}`, {}, skipGlobalErrorHandler)
    : requestClient.get(url, skipGlobalErrorHandler);
}

export function sequencePaths(id: number) {
  return requestClient.get(`${BASE}/files/${id}/paths`, skipGlobalErrorHandler);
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

export function detectionFilePreviewUrl(id: number) {
  return `/api${BASE}/files/${id}`;
}

export function fetchDetectionProduct(id: number) {
  return requestClient.post(`${BASE}/product`, { id }, { timeout: PRODUCT_TIMEOUT, ...skipGlobalErrorHandler });
}

export function saveDetectionProduct(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/product/save`, data, { timeout: PRODUCT_TIMEOUT, ...skipGlobalErrorHandler });
}

export function saveDetectionWellOverrides(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/product/well-overrides`, data, { timeout: PRODUCT_TIMEOUT, ...skipGlobalErrorHandler });
}

export function saveDetectionWellTotal(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/product/well-total`, data, { timeout: PRODUCT_TIMEOUT, ...skipGlobalErrorHandler });
}

export function saveDetectionDetectTarget(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/product/detect-target`, data, { timeout: PRODUCT_TIMEOUT, ...skipGlobalErrorHandler });
}

export function uploadDetectionElisa(plateId: number, file: File, version?: string) {
  const form = new FormData();
  form.append('plate_id', String(plateId));
  if (version) form.append('content_version', version);
  form.append('file', file);
  return requestClient.post(`${BASE}/product/elisa/upload`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: UPLOAD_TIMEOUT,
    ...skipGlobalErrorHandler,
  });
}

export function clearDetectionElisa(id: number, version?: string) {
  return requestClient.post(`${BASE}/product/elisa/clear`, { id, content_version: version || undefined }, skipGlobalErrorHandler);
}

export function downloadDetectionElisa(id: number) {
  return requestClient.download(`${BASE}/product/elisa/${id}/file`, {
    method: 'GET',
    timeout: UPLOAD_TIMEOUT,
    responseReturn: 'body',
  } as Parameters<typeof requestClient.download>[1]);
}

export function uploadDetectionFacs(orderId: number, file: File, version?: string) {
  const form = new FormData();
  form.append('order_id', String(orderId));
  if (version) form.append('content_version', version);
  form.append('file', file);
  return requestClient.post(`${BASE}/product/facs/upload`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: UPLOAD_TIMEOUT,
    ...skipGlobalErrorHandler,
  });
}

export function deleteDetectionFacs(id: number, version?: string) {
  return requestClient.post(`${BASE}/product/facs/delete`, { id, content_version: version || undefined }, skipGlobalErrorHandler);
}

export function downloadDetectionFacs(id: number, preview = false) {
  return requestClient.download(`${BASE}/product/facs/${id}`, {
    headers: preview ? { 'X-Vita-Preview': '1' } : {},
    method: 'GET',
    timeout: UPLOAD_TIMEOUT,
    responseReturn: 'body',
  } as Parameters<typeof requestClient.download>[1]);
}
