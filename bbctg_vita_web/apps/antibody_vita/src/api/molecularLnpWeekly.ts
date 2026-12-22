import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const LNP_WEEKLY_PAGE = 'molecular.page.lnp_weekly';
export const LNP_WEEKLY_EDIT = 'molecular.lnp_weekly.edit';
export const LNP_WEEKLY_CONFIRM = 'molecular.lnp_weekly.confirm';
export const LNP_WEEKLY_REJECT = 'molecular.lnp_weekly.reject';
export const LNP_WEEKLY_MANAGE = 'molecular.lnp_weekly.manage';

const BASE = '/molecular-cell/lnp-weekly';
const SAVE_TIMEOUT = 20000;
const FILE_TIMEOUT = 120_000;

const downloadConfig = {
  responseReturn: 'body',
} as Parameters<typeof requestClient.download>[1];

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchLnpWeekly(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function generateLnpWeekly(data: Record<string, unknown> = {}) {
  return requestClient.post(`${BASE}/generate`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function exportLnpWeekly(data: Record<string, unknown>) {
  return requestClient.download(`${BASE}/export`, {
    data,
    method: 'POST',
    timeout: FILE_TIMEOUT,
    ...downloadConfig,
  });
}

export function importLnpWeeklyQc(file: File, weekStart: string) {
  const form = new FormData();
  form.append('file', file);
  form.append('week_start', weekStart);
  return requestClient.post(`${BASE}/qc/import`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: FILE_TIMEOUT,
    ...skipGlobalErrorHandler,
  });
}

export function saveLnpWeeklyRemark(data: { id: number; remark: string | null }) {
  return requestClient.post(`${BASE}/remark`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function confirmLnpWeekly(id: number) {
  return requestClient.post(`${BASE}/confirm`, { id }, { timeout: 5000, ...skipGlobalErrorHandler });
}

export function deleteLnpWeekly(id: number) {
  return requestClient.post(`${BASE}/delete`, { id }, { timeout: 5000, ...skipGlobalErrorHandler });
}

export function rejectLnpWeekly(id: number) {
  return requestClient.post(`${BASE}/reject`, { id }, { timeout: 5000, ...skipGlobalErrorHandler });
}

export function fetchLnpWeeklyConfirmPreview(data: { week_start: string }) {
  return requestClient.post(`${BASE}/confirm-preview`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function confirmLnpWeeklyBatch(data: { ids: number[]; preview_token: string; week_start: string }) {
  return requestClient.post(`${BASE}/confirm-batch`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function fetchLnpYieldFormulas(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/yield/formulas`, data, { ...skipGlobalErrorHandler });
}

export function calculateLnpYield(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/yield/calculate`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function checkoutLnpYield(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/yield/checkout`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function checkoutLnpWeeklySelected(data: { ids: number[]; week_start: string }) {
  return requestClient.post(`${BASE}/checkout`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function fetchLnpWeeklyReturns(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/return/list`, data, { ...skipGlobalErrorHandler });
}

export function confirmLnpWeeklyReturn(id: number) {
  return requestClient.post(`${BASE}/return/confirm`, { id }, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}

export function confirmLnpWeeklyReturnBatch(data: Record<string, unknown> = {}) {
  return requestClient.post(`${BASE}/return/confirm-batch`, data, { timeout: SAVE_TIMEOUT, ...skipGlobalErrorHandler });
}
