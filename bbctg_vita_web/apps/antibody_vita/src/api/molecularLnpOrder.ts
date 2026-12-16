import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const LNP_ORDER_PAGE = 'molecular.page.lnp_order';
export const LNP_ORDER_EDIT = 'molecular.lnp_order.edit';

const BASE = '/molecular-cell/lnp-order';
const SAVE_TIMEOUT = 5000;
const BATCH_SAVE_TIMEOUT = 120_000;

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchLnpOrders(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function saveLnpOrder(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/save`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function batchSaveLnpOrders({ items }: { items: Array<Record<string, unknown>> }) {
  return requestClient.post<{ items: Array<Record<string, unknown>> }>(
    `${BASE}/batch_save`,
    { items },
    { timeout: BATCH_SAVE_TIMEOUT, ...skipGlobalErrorHandler },
  );
}

export function pullLnpOrders() {
  return requestClient.post(`${BASE}/pull`, {}, { timeout: 20000, ...skipGlobalErrorHandler });
}

export function stampLnpOrder(data: { id: number; action: string }) {
  return requestClient.post(`${BASE}/stamp`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function deleteLnpOrder(id: number) {
  return requestClient.post(`${BASE}/delete`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}
