import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const LEGACY_WORKBENCH_PAGE = 'discovery.page.legacy_workbench';
export const LEGACY_WORKBENCH_EDIT = 'discovery.legacy_workbench.edit';

const BASE = '/discovery/legacy-workbench';

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchLegacyWorkbenchList(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}

export function saveLegacyWorkbench(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/save`, data, { ...skipGlobalErrorHandler, ...config });
}

export function batchSaveLegacyWorkbench(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/batch_save`, data, { ...skipGlobalErrorHandler, ...config });
}
