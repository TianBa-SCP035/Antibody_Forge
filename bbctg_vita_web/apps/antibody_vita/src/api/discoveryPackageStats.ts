import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export const PACKAGE_STATS_PAGE = 'discovery.page.package_stats';

const BASE = '/discovery/package-stats';

export const PACKAGE_STATS_EDIT = 'discovery.package_stats.edit';

export const PACKAGE_STATS_FEEDBACK = 'discovery.package_stats.feedback';

export const PACKAGE_STATS_MATERIAL = 'discovery.package_stats.material';

const UPLOAD_TIMEOUT = 120_000;

export function fetchPackageStats(data: Record<string, unknown> = {}) {
  return requestClient.post(`${BASE}/list`, data, skipGlobalErrorHandler);
}

export function fetchPackageStatsColumnValues(data: Record<string, unknown> = {}) {
  return requestClient.post(`${BASE}/column_values`, data, skipGlobalErrorHandler);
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

export function uploadPackageMaterial(id: number, file: File) {
  const form = new FormData();
  form.append('id', String(id));
  form.append('file', file);
  return requestClient.post(`${BASE}/files/upload`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: UPLOAD_TIMEOUT,
    ...skipGlobalErrorHandler,
  });
}

export function deletePackageMaterial(id: number) {
  return requestClient.post(`${BASE}/files/delete`, { id }, skipGlobalErrorHandler);
}

export function downloadPackageMaterial(id: number) {
  return requestClient.download(`${BASE}/files/${id}`, {
    method: 'GET',
    timeout: UPLOAD_TIMEOUT,
    responseReturn: 'body',
  } as Parameters<typeof requestClient.download>[1]);
}
