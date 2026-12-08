import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const LNP_WEEKLY_PAGE = 'molecular.page.lnp_weekly';
export const LNP_WEEKLY_CONFIRM = 'molecular.lnp_weekly.confirm';

const BASE = '/molecular-cell/lnp-weekly';
const SAVE_TIMEOUT = 20000;

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchLnpWeekly(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function generateLnpWeekly(data: Record<string, unknown> = {}) {
  return requestClient.post(`${BASE}/generate`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function confirmLnpWeekly(id: number) {
  return requestClient.post(`${BASE}/confirm`, { id }, { timeout: 5000, ...skipGlobalErrorHandler });
}
