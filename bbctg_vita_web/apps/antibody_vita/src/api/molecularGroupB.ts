import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const GROUP_B_PAGE = 'molecular.page.group_b';
export const GROUP_B_EDIT = 'molecular.group_b.edit';

const BASE = '/molecular-cell/group-b';
const SAVE_TIMEOUT = 5000;
const BATCH_SAVE_TIMEOUT = 120_000;

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchGroupBList(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function saveGroupBOrder(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/save`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function batchSaveGroupBOrders(data: { items: Array<Record<string, unknown>> }) {
  return requestClient.post<{ items: Array<Record<string, unknown>> }>(
    `${BASE}/batch_save`,
    data,
    { timeout: BATCH_SAVE_TIMEOUT, ...skipGlobalErrorHandler },
  );
}

export function concludeGroupBOrder(id: number) {
  return requestClient.post(`${BASE}/conclude`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function closeGroupBOrder(id: number) {
  return requestClient.post(`${BASE}/close`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function deleteGroupBOrder(id: number) {
  return requestClient.post(`${BASE}/delete`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}
