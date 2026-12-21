import { requestClient, skipGlobalErrorHandler } from '#/api/request';

const BASE = '/serum/lnp-handoff';

export function fetchSerumLnpHandoff(data: Record<string, unknown> = {}) {
  return requestClient.post(`${BASE}/list`, data, skipGlobalErrorHandler);
}

export function confirmSerumLnpHandoff(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/confirm`, data, skipGlobalErrorHandler);
}

export function deleteSerumLnpHandoff(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/delete`, data, skipGlobalErrorHandler);
}

export function restoreSerumLnpHandoff(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/restore`, data, skipGlobalErrorHandler);
}

export function addSerumLnpHandoff(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/manual`, data, skipGlobalErrorHandler);
}

export function saveSerumLnpHandoffRemark(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/remark`, data, skipGlobalErrorHandler);
}

export function exportSerumLnpHandoff(data: Record<string, unknown>) {
  return requestClient.download(`${BASE}/export`, {
    data,
    method: 'POST',
    timeout: 120_000,
    responseReturn: 'body',
  } as Parameters<typeof requestClient.download>[1]);
}
