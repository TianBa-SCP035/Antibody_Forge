import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const LEGACY_WORKBENCH_PAGE = 'discovery.page.legacy_workbench';

const BASE = '/discovery/legacy-workbench';

type PostConfig = Parameters<typeof requestClient.post>[2];

export function fetchLegacyWorkbenchList(data: Record<string, unknown>, config?: PostConfig) {
  return requestClient.post(`${BASE}/list`, data, { ...skipGlobalErrorHandler, ...config });
}
