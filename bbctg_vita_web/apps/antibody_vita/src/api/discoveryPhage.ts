import { requestClient } from '#/api/request';
import { downloadFile } from '#/utils/file-resource';

export const PHAGE_PAGE = 'discovery.page.phage';
export const PHAGE_CREATE = 'discovery.phage.create';
export const PHAGE_EDIT = 'discovery.phage.edit';
export const PHAGE_HANDOFF = 'discovery.phage.handoff';
export const PHAGE_DELETE = 'discovery.phage.delete';

export interface PhageUploadRules {
  extensions: Record<string, string[]>;
  max_bytes: number;
  max_files: number;
}

export interface PhageRecord {
  [key: string]: unknown;
  id: number;
  revision: string;
  display_handoff_status: 'done' | 'expanded' | 'pending';
  files: Record<string, string[]>;
}

export function listPhageRecords() {
  return requestClient.get<{ items: PhageRecord[]; upload: PhageUploadRules }>('/discovery/phage/list');
}

export function fetchPhageWorkbench(id: number) {
  return requestClient.get<{ item: Record<string, unknown> | null; message?: string }>(
    `/discovery/phage/${id}/workbench`,
  );
}

export function handoffPhageDisplay(id: number, revision: string) {
  return requestClient.post<{ created: boolean; library_order_id: string; record: PhageRecord }>(
    `/discovery/phage/${id}/handoff-display`, { revision },
  );
}

export function handoffPhageNgs(id: number, revision: string, sample: Record<string, string | string[]>) {
  return requestClient.post<{ id: number }>(`/discovery/phage/${id}/handoff-ngs`, { revision, sample });
}

export function handoffPhageDetection(id: number, revision: string, data: Record<string, string>) {
  return requestClient.post<{ detection_order_id: string; id: number }>(
    `/discovery/phage/${id}/handoff-detection`, { revision, data }, { timeout: 120_000 },
  );
}

export function createPhageRecord(form: FormData) {
  return requestClient.post<PhageRecord>('/discovery/phage/create', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120_000,
  });
}

export function expandPhageRecord(form: FormData) {
  return requestClient.post<PhageRecord>('/discovery/phage/expand', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120_000,
  });
}

export function updatePhageRecord(form: FormData) {
  return requestClient.post<PhageRecord>('/discovery/phage/update', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120_000,
  });
}

export function deletePhageRecord(id: number, revision: string) {
  return requestClient.post<{ id: number }>(`/discovery/phage/${id}/delete`, { revision });
}

export function downloadPhageFile(id: number, field: string, index: number, name: string) {
  return downloadFile(`/api/discovery/phage/files/${id}/${field}/${index}`, name);
}
