import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const PACKAGE_STATS_PAGE = 'discovery.page.package_stats';

const BASE = '/discovery/package-stats';

export const PACKAGE_STATS_EDIT = 'discovery.package_stats.edit';

export const PACKAGE_STATS_FEEDBACK = 'discovery.package_stats.feedback';

export function fetchPackageStats(data: Record<string, unknown> = {}) {
  return requestClient.post(`${BASE}/list`, data, skipGlobalErrorHandler);
}

export function fetchPackageRuns(ids: number[]) {
  return requestClient.post(`${BASE}/one-runs`, { ids }, skipGlobalErrorHandler);
}

export function savePackageStats(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/save`, data, skipGlobalErrorHandler);
}

export function refreshPackageStats(id: number) {
  return requestClient.post(`${BASE}/refresh`, { id }, { timeout: 360_000, ...skipGlobalErrorHandler });
}
