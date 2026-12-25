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

export interface PhageSource extends PhageLibrary {
  id: number;
  revision: string;
  display_handoff_status: 'done' | 'expanded' | 'pending';
  project_code: string;
  target_name: string;
  target_type: string;
  pm: string;
  mouse_strain: string;
  harvest_date: string;
}

export interface PhageLibraryRow extends PhageLibrary {
  id: number;
  source_id: number;
  revision: string;
}

export function listPhageRecords() {
  return requestClient.get<{
    sources: PhageSource[];
    libraries: PhageLibraryRow[];
    items: PhageRecord[];
    order_views: Record<number, PhageLibrary>;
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
  revision: string;
  library_revisions: Record<number, string>;
  experiment_revisions: Record<number, string>;
}) {
  return requestClient.post<{ removed_ids: number[]; updated: PhageRecord[] }>(`/discovery/phage/${id}/delete`, data);
}

export function savePhageLibrary(data: {
  record_id: number;
  revision: string;
  library_revisions: Record<number, string>;
  library_id: number;
  library_code: string;
  effective_library_size: string;
  library_completed_at: string;
}) {
  return requestClient.post<{ library: PhageLibraryRow; source: PhageSource }>(
    '/discovery/phage/library/save', data,
  );
}

export function deletePhageLibrary(id: number, data: {
  revision: string;
  library_revisions: Record<number, string>;
  library_id: number;
}) {
  return requestClient.post<{ removed_ids: number[]; updated: PhageRecord[] }>(
    `/discovery/phage/${id}/library-delete`, data,
  );
}

export function relocatePhageExperiment(id: number, data: {
  revision: string;
  library_id: number | null;
}) {
  return requestClient.post<{ updated: PhageRecord[]; created: PhageRecord | null }>(
    `/discovery/phage/${id}/relocate`, data,
  );
}

export function downloadPhageFile(id: number, field: string, index: number, name: string) {
  return downloadFile(`/api/discovery/phage/files/${id}/${field}/${index}`, name);
}
