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

export interface PhageLibrary {
  library_code: string;
  effective_library_size: string;
  library_completed_at: string;
}

export function listPhageRecords() {
  return requestClient.get<{
    items: PhageRecord[];
    libraries: Record<number, PhageLibrary>;
    library_handoffs: Record<number, (PhageLibrary & { id: number; revision: string })[]>;
    upload: PhageUploadRules;
  }>('/discovery/phage/list');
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

export function updatePhageRecord(form: FormData) {
  return requestClient.post<PhageRecord>('/discovery/phage/update', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120_000,
  });
}

export function deletePhageRecord(id: number, data: {
  mode: 'all' | 'selected';
  selected_ids: number[];
  revisions: Record<number, string>;
  library_revisions: Record<number, string>;
}) {
  return requestClient.post<{ removed_ids: number[]; updated: PhageRecord[] }>(`/discovery/phage/${id}/delete`, data);
}

export function savePhageLibrary(data: {
  record_id: number;
  revisions: Record<number, string>;
  library_revisions: Record<number, string>;
  record_ids: number[];
  handoff_id: number | null;
  library_code: string;
  effective_library_size: string;
  library_completed_at: string;
}) {
  return requestClient.post<{
    updated: PhageRecord[];
    handoff: (PhageLibrary & { id: number; revision: string; phage_id: number }) | null;
  }>('/discovery/phage/library/save', data);
}

export function deletePhageLibrary(id: number, data: {
  revisions: Record<number, string>;
  library_revisions: Record<number, string>;
  record_ids: number[];
  handoff_id: number | null;
}) {
  return requestClient.post<{ removed_ids: number[]; updated: PhageRecord[]; handoff_id: number | null }>(
    `/discovery/phage/${id}/library-delete`, data,
  );
}

export function relocatePhageExperiment(id: number, data: {
  revision: string;
  library_code: string;
  effective_library_size: string;
  library_completed_at: string;
}) {
  return requestClient.post<{ updated: PhageRecord[]; created: PhageRecord | null }>(
    `/discovery/phage/${id}/relocate`, data,
  );
}

export function downloadPhageFile(id: number, field: string, index: number, name: string) {
  return downloadFile(`/api/discovery/phage/files/${id}/${field}/${index}`, name);
}
