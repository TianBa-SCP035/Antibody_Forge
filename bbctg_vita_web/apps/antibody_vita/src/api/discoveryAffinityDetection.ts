import { requestClient, skipGlobalErrorHandler } from '#/api/request';
import { downloadFile } from '#/utils/file-resource';

const BASE = '/discovery/affinity-detection';
export const AFFINITY_CREATE = 'discovery.affinity_detection.create';
export const AFFINITY_SCHEDULE = 'discovery.affinity_detection.schedule';
export const AFFINITY_RESULT = 'discovery.affinity_detection.result';

export const affinityResultExtensions = [
  '.zip', '.xls', '.xlsx', '.xlsm', '.xlsb', '.doc', '.docx', '.docm',
];
export const affinityExtensions = [
  ...affinityResultExtensions, '.rar', '.7z', '.tar', '.gz', '.tgz', '.bz2', '.xz',
  '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.tif', '.tiff', '.heic', '.avif',
];

export function validateAffinityFiles(files: File[], extensions = affinityExtensions) {
  if (files.length > 20) return '最多选择 20 个文件';
  for (const file of files) {
    const name = file?.name ?? '';
    if (name.length > 255 || !extensions.some(ext => name.length > ext.length && name.toLowerCase().endsWith(ext))) {
      return `文件名过长或格式不支持：${name}`;
    }
    if (!file.size || file.size > 50 * 1024 * 1024) {
      return `文件为空或超过 50 MB：${name}`;
    }
  }
  return '';
}

export function listAffinityOrders(query: Record<string, unknown>) {
  return requestClient.post(`${BASE}/list`, query, skipGlobalErrorHandler);
}

export function getAffinityMonthlyStats(query: Record<string, unknown>) {
  return requestClient.post(`${BASE}/monthly-stats`, query, skipGlobalErrorHandler);
}

function submitFiles(endpoint: string, body: FormData, files: File[]) {
  for (const file of files) body.append('files', file, file.name);
  return requestClient.post(`${BASE}/${endpoint}`, body, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300_000,
    ...skipGlobalErrorHandler,
  });
}

export function createAffinityOrder(data: Record<string, unknown>, files: File[]) {
  const body = new FormData();
  body.append('data', JSON.stringify(data));
  return submitFiles('create', body, files);
}

export function saveAffinitySchedule(data: Record<string, unknown>) {
  return requestClient.post(`${BASE}/schedule`, data, skipGlobalErrorHandler);
}

export function saveAffinityResults(
  row: { id: number; version: number }, files: File[], removeIds: number[], rawFiles: File[],
) {
  const body = new FormData();
  body.append('id', String(row.id));
  body.append('version', String(row.version));
  for (const id of removeIds) body.append('remove_ids', String(id));
  for (const file of rawFiles) body.append('raw_files', file, file.name);
  return submitFiles('results', body, files);
}

export function downloadAffinityFile(file: { id: number; name: string }) {
  return downloadFile(`/api${BASE}/files/${file.id}`, file.name);
}
