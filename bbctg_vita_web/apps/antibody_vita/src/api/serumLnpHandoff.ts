import { requestClient, skipGlobalErrorHandler } from '#/api/request';

const BASE = '/serum/lnp-handoff';

export function fetchSerumLnpHandoff(data: Record<string, unknown> = {}) {
  return requestClient.post(`${BASE}/list`, data, skipGlobalErrorHandler);
}

export function confirmSerumLnpHandoff(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/confirm`, data, skipGlobalErrorHandler);
}

export function addSerumLnpHandoff(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/manual`, data, skipGlobalErrorHandler);
}
