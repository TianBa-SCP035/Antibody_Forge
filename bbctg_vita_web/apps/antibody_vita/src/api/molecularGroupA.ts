import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const GROUP_A_PAGE = 'molecular.page.group_a';
export const GROUP_A_EDIT = 'molecular.group_a.edit';
export const GROUP_A_HANDOFF = 'molecular.group_a.handoff';
export const GROUP_A_PLACE = 'molecular.group_a.place_from_synthesis';

const BASE = '/molecular-cell/group-a';
const SAVE_TIMEOUT = 5000;
const BATCH_SAVE_TIMEOUT = 120_000;
const UPLOAD_TIMEOUT = 120_000;

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchGroupAList(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function saveGroupAOrder(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/save`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function batchSaveGroupAOrders({ items }: { items: Array<Record<string, unknown>> }) {
  return requestClient.post<{ items: Array<Record<string, unknown>> }>(
    `${BASE}/batch_save`,
    { items },
    { timeout: BATCH_SAVE_TIMEOUT, ...skipGlobalErrorHandler },
  );
}

export function handoffGroupAFromSynthesis(synthesisId: number) {
  return requestClient.post(
    `${BASE}/handoff_synthesis`,
    { synthesis_id: synthesisId },
    { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler },
  );
}

export function concludeGroupAOrder(id: number) {
  return requestClient.post(`${BASE}/conclude`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function deleteGroupAOrder(id: number) {
  return requestClient.post(`${BASE}/delete`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function handoffGroupAToTransfection(id: number) {
  return requestClient.post(
    `${BASE}/handoff_transfection`,
    { id },
    { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler },
  );
}

export function uploadGroupAFile(orderId: number, file: File, fileKind = '') {
  const form = new FormData();
  form.append('order_id', String(orderId));
  form.append('file', file);
  if (fileKind) form.append('file_kind', fileKind);
  return requestClient.post(`${BASE}/files/upload`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: UPLOAD_TIMEOUT,
    ...skipGlobalErrorHandler,
  });
}

export function deleteGroupAFile(id: number) {
  return requestClient.post(`${BASE}/files/delete`, { id }, skipGlobalErrorHandler);
}

export function downloadGroupAFile(id: number) {
  return requestClient.download(`${BASE}/files/${id}`, {
    method: 'GET',
    timeout: UPLOAD_TIMEOUT,
    responseReturn: 'body',
  } as Parameters<typeof requestClient.download>[1]);
}
