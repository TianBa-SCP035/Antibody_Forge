import type { PhageLibrary, PhageRecord } from '#/api/discoveryPhage';

interface PhageColumn {
  label: string;
  field: string;
  width: number;
  maxLength?: number;
  options?: string[];
  multiple?: boolean;
  date?: boolean;
  datetime?: boolean;
  number?: boolean;
  attachment?: boolean;
  hint?: string;
}

const projectCodeLabel = '来源';

export const phageColumns: PhageColumn[] = [
  { label: projectCodeLabel, field: 'project_code', width: 146, maxLength: 64 },
  { label: '噬菌体实验号', field: 'phage_code', width: 146 },
  { label: '实验类型', field: 'experiment_type', width: 120 },
  { label: '目标', field: 'objective', width: 100 },
  { label: '靶点', field: 'target_name', width: 130 },
  { label: '靶点类型', field: 'target_type', width: 112 },
  { label: '项目等级', field: 'project_level', width: 112 },
  { label: 'PM', field: 'pm', width: 100 },
  { label: '小鼠品系', field: 'mouse_strain', width: 128 },
  { label: '剖鼠日期', field: 'harvest_date', width: 130, date: true },
  { label: '负责人', field: 'owner', width: 110 },
  { label: '建库编号', field: 'library_code', width: 146, maxLength: 64 },
  { label: '有效库容', field: 'effective_library_size', width: 128, maxLength: 64 },
  { label: '建库完成时间', field: 'library_completed_at', width: 180, datetime: true },
  { label: '淘洗时间', field: 'panning_time', width: 180, datetime: true },
  { label: '淘洗抗原', field: 'panning_antigen', width: 128 },
  { label: '淘洗投入产出', field: 'panning_io', width: 146 },
  { label: '检测阳性率', field: 'positive_rate', width: 128 },
  { label: '检测质控', field: 'detection_qc', width: 160, attachment: true, hint: 'Excel、PDF、图片及常见压缩包' },
  {
    label: '质控',
    field: 'sequencing_qc',
    width: 170,
    attachment: true,
    hint: 'SPF、TXT、FASTA、CLC 及常见压缩包',
  },
  { label: '送测样品名称', field: 'submit_sample_name', width: 160, maxLength: 255 },
  { label: '送测日期', field: 'submit_date', width: 130, date: true },
  { label: '备注', field: 'remark', width: 160, maxLength: 1000 },
  { label: 'NGS样品批次', field: 'ngs_batch', width: 144 },
  { label: 'NGS样品浓度（ng/ul）', field: 'ngs_concentration', width: 204, number: true },
  { label: '交接日期', field: 'ngs_date', width: 144, date: true },
  {
    label: '项目运行状态', field: 'project_status', width: 166,
    options: ['未开始', '进行中', '项目结题-送测单克隆', '项目结题-送测NGS', '项目结题'],
  },
];

export const sourceColumns = phageColumns.filter(({ field }) =>
  ['project_code', 'target_name', 'target_type', 'pm', 'mouse_strain', 'harvest_date'].includes(field));
export const libraryColumns = phageColumns.filter(({ field }) =>
  ['library_code', 'effective_library_size', 'library_completed_at'].includes(field));
export const experimentColumns = phageColumns
  .filter(column => !sourceColumns.includes(column) && !libraryColumns.includes(column));
export const listColumns = [
  phageColumns.find(({ field }) => field === 'phage_code')!,
  ...sourceColumns.filter(({ field }) => field !== 'project_code'),
];

const experimentViewFields = [
  'phage_code', 'experiment_type', 'objective', 'project_level', 'owner', 'panning_time',
  'panning_antigen', 'panning_io', 'positive_rate', 'detection_qc', 'project_status',
  'sequencing_qc', 'remark',
];

const submitGroupFields = ['submit_sample_name', 'submit_date'];
const ngsGroupFields = ['ngs_batch', 'ngs_concentration', 'ngs_date'];

function groupExperimentColumns(columns: PhageColumn[]) {
  const submit = new Set(submitGroupFields);
  const ngs = new Set(ngsGroupFields);
  return [
    { key: 'other', label: '基础数据', columns: columns.filter(column => !submit.has(column.field) && !ngs.has(column.field)) },
    { key: 'ngs', label: 'NGS', columns: columns.filter(column => ngs.has(column.field)) },
    { key: 'submit', label: '送测', columns: columns.filter(column => submit.has(column.field)) },
  ].filter(group => group.columns.length)
    .sort((left, right) => right.columns.length - left.columns.length);
}

export function experimentViewColumns(status: unknown) {
  const tokens = splitProjectStatus(status);
  const fields = [...experimentViewFields];
  if (tokens.includes('项目结题-送测单克隆')) fields.push('submit_sample_name', 'submit_date');
  if (tokens.includes('项目结题-送测NGS')) fields.push('ngs_batch', 'ngs_concentration', 'ngs_date');
  return fields.map(field => experimentColumns.find(column => column.field === field)!);
}

export function experimentViewGroups(status: unknown) {
  return groupExperimentColumns(experimentViewColumns(status));
}

export function experimentEditGroups() {
  return groupExperimentColumns(experimentColumns);
}

export function hasExperiment(row: {
  files?: Record<string, unknown[] | undefined>;
  [key: string]: unknown;
}) {
  return experimentColumns.some(({ field }) => row[field] || row.files?.[field]?.length);
}

interface PhageSourceRow extends PhageRecord {
  id: number;
  revision: string;
}

interface PhageLibraryRow extends PhageLibrary {
  id: number;
  source_id: number;
  revision: string;
}

interface PhageBuildGroup extends PhageLibraryRow {
  key: string;
  records: PhageRecord[];
  readOnly?: boolean;
}

export function phageGroups(
  sources: PhageSourceRow[],
  libraries: PhageLibraryRow[] = [],
  experiments: PhageRecord[] = [],
  orderViews: Record<number, PhageLibrary> = {},
) {
  return sources.map(source => {
    const builds: PhageBuildGroup[] = libraries
      .filter(library => library.source_id === source.id)
      .sort((left, right) => left.id - right.id)
      .map(library => ({
        ...library,
        key: String(library.id),
        records: experiments
          .filter(row => Number(row.library_id) === library.id)
          .sort((left, right) => left.id - right.id),
      }));
    const view = orderViews[source.id];
    if (view && !builds.some(build => build.library_code && build.library_code === view.library_code)) {
      builds.push({
        id: 0, source_id: source.id, revision: '', key: `order:${source.id}`, readOnly: true,
        library_code: view.library_code || '', effective_library_size: view.effective_library_size || '',
        library_completed_at: view.library_completed_at || '', records: [],
      });
    }
    const unassigned = experiments
      .filter(row => Number(row.source_id) === source.id && !row.library_id)
      .sort((left, right) => left.id - right.id);
    const records = [...builds.flatMap(build => build.records), ...unassigned];
    const entries = builds.map(build => ({ ...build, records: build.records.filter(hasExperiment) }));
    if (unassigned.length) {
      entries.push({
        id: 0, source_id: source.id, key: 'unassigned', revision: '', library_code: '',
        effective_library_size: '', library_completed_at: '', records: unassigned.filter(hasExperiment),
      });
    }
    return {
      key: String(source.id),
      source,
      records,
      unassigned,
      builds,
      entries,
      experiments: entries.flatMap(entry => entry.records),
      phage_code: records.map(row => String(row.phage_code ?? '').trim()).find(Boolean) ?? '',
      libraryRevisions: Object.fromEntries(builds.filter(build => build.id).map(build => [build.id, build.revision])),
      experimentRevisions: Object.fromEntries(records.map(row => [row.id, row.revision])),
    };
  });
}

function recordFields(...keys: string[]) {
  return keys.map(key => ({
    key, label: phageColumns.find(column => column.field === key)!.label,
  }));
}

export function phageDetailSections(
  sections: { title: string; fields: { key: string; label: string }[] }[],
  group?: ReturnType<typeof phageGroups>[number],
) {
  const workbenchFields = (title: string) => (sections.find(section => section.title === title)?.fields ?? [])
    .map(field => ({
      ...field, workbench: true, label: field.key === 'project_code' ? projectCodeLabel : field.label,
    }));
  const buildFields = recordFields('library_code', 'effective_library_size', 'library_completed_at');
  const panningFields = recordFields('phage_code', 'panning_antigen', 'panning_time', 'panning_io', 'positive_rate', 'detection_qc', 'project_status');
  const panningSections = (records: PhageRecord[], prefix: string) => records
    .filter(row => row.phage_code || panningFields.some(field => phageDetailValue(row, field.key) !== '—'))
    .map((row, index) => ({
      title: `${prefix}${index + 1}${row.phage_code ? ` · ${row.phage_code}` : ''}`,
      mark: false, fields: panningFields, data: row,
    }));
  const buildSections = (group?.builds ?? []).flatMap((build, index) => {
    const number = index + 1;
    const children = panningSections(build.records, `淘洗信息 ${number}.`);
    return [
      { title: `建库信息 ${number}`, fields: buildFields, data: build, emptyPanning: !children.length },
      ...children,
    ];
  });
  const screeningFields = workbenchFields('筛选');
  const scheduleFields = workbenchFields('日程');
  return [
    { title: '基本信息', fields: [...workbenchFields('项目'), ...recordFields('target_type')] },
    {
      title: '小鼠信息',
      fields: [...workbenchFields('小鼠'), ...recordFields('harvest_date', 'experiment_type', 'objective', 'project_level')],
    },
    ...(screeningFields.length ? [{ title: '筛选信息', fields: screeningFields }] : []),
    ...(scheduleFields.length ? [{ title: '日程信息', fields: scheduleFields }] : []),
    ...buildSections,
    ...panningSections(group?.unassigned ?? [], '未关联建库的淘洗信息 '),
  ];
}

export function splitProjectStatus(value: unknown) {
  return String(value ?? '').split(/[,，、]/).map(item => item.trim()).filter(Boolean)
    .filter((item, index, list) => list.indexOf(item) === index);
}

function hasClosedProjectStatus(value: unknown) {
  return splitProjectStatus(value).some(status => status.includes('项目结题'));
}

export function phageStatusView(group: { experiments?: { project_status?: unknown }[] }) {
  const experiments = group.experiments ?? [];
  if (!experiments.length) return 'planned';
  if (experiments.every(row => hasClosedProjectStatus(row.project_status))) {
    return 'closed';
  }
  if (experiments.every(row => {
    const tokens = splitProjectStatus(row.project_status);
    return tokens.length > 0 && tokens.every(token => token === '未开始');
  })) {
    return 'planned';
  }
  return 'ongoing';
}

export function phageStatusStats(groups: { experiments?: { project_status?: unknown }[] }[]) {
  const stats = { all: groups.length, planned: 0, ongoing: 0, closed: 0 };
  for (const group of groups) stats[phageStatusView(group)] += 1;
  return stats;
}

export function phageDetailValue(data: Record<string, unknown>, key: string) {
  const value = data[key === 'target' ? 'target_name' : key];
  const text = Array.isArray(value) ? value.join('、') : String(value ?? '');
  return text || '—';
}

export type PhageDraft = Record<string, string>;

export function phageDraft(values: Record<string, unknown> = {}): PhageDraft {
  return Object.fromEntries(phageColumns.map(({ field }) => [field, String(values[field] ?? '').trim()]));
}

// 已保存附件用负数标记原始位置，同名文件也可以单独移除。
export function phageFileDraft(files: Record<string, string[]> = {}) {
  return Object.fromEntries(phageColumns.filter(column => column.attachment).map(({ field }) => [
    field, (files[field] ?? []).map((name, index) => ({ name, uid: -index - 1, status: 'success' as const })),
  ]));
}

export function removedFileIndices(original: string[], current: { uid?: number }[]) {
  const retained = new Set(current.map(file => file.uid));
  return original.map((_, index) => index).filter(index => !retained.has(-index - 1));
}

export function phagePayload(values: PhageDraft) {
  const fields = phageDraft(values);
  for (const column of phageColumns) {
    if (column.attachment) delete fields[column.field];
  }
  return fields;
}

export function phageRow(record: { files: Record<string, string[]> }) {
  const names = Object.entries(record.files).map(([key, files]) => [key, files.join('、')]);
  return { ...record, ...Object.fromEntries(names) };
}

const quickFilters: Record<string, { query: string; viaHeader: boolean; kind?: string }> = {
  target_name: { query: 'target_name', viaHeader: true, kind: 'contains' },
  mouse_strain: { query: 'mouse_strain', viaHeader: true },
  project_status: { query: 'project_status', viaHeader: true },
};

export const phageHeaderColumns = Object.fromEntries(
  phageColumns.map(({ label, field, date }) => [
    field, { label, type: date ? 'date' : 'text', values: 'all', top: quickFilters[field] },
  ]),
);

interface HeaderFilter {
  field: string;
  values?: string[];
  exclude?: string[];
  condition?: { op: string; value?: string; value2?: string };
}

interface ListQuery {
  field_filters?: HeaderFilter[];
  sort_field?: string;
  sort_dir?: string;
}

function statusTerms(field: string | undefined, text: string) {
  return field === 'project_status' ? splitProjectStatus(text) : [text];
}

function matches(text: string, filter: HeaderFilter, field?: string) {
  const terms = statusTerms(field, text);
  if (filter.values && !terms.some(term => filter.values?.includes(term))) return false;
  if (filter.exclude?.some(term => terms.includes(term))) return false;
  const { op, value = '', value2 = '' } = filter.condition ?? {};
  const actual = text.toLowerCase();
  const term = value.trim().toLowerCase();
  switch (op) {
    case 'blank': return !text;
    case 'not_blank': return !!text;
    case 'contains': return actual.includes(term);
    case 'not_contains': return !actual.includes(term);
    case 'starts': return actual.startsWith(term);
    case 'ends': return actual.endsWith(term);
    case 'eq': return actual === term;
    case 'neq': return actual !== term;
    case 'gte': return !!text && text >= term;
    case 'lte': return !!text && text <= term;
    case 'between': return !!text && (!term || text >= term) && (!value2 || text <= value2);
    default: return true;
  }
}

export function phageCodeConflict(
  code: string,
  records: { id?: number; source_id?: unknown; phage_code?: unknown }[],
  currentId?: number,
  sourceId?: number,
) {
  const value = code.trim();
  const source = Number(sourceId);
  const sameSource = records.filter(row => Number(row.source_id) === source && row.id !== currentId);
  if (sameSource.some(row => String(row.phage_code ?? '').trim() !== value)) {
    return '同一主表下的噬菌体实验号必须一致';
  }
  if (value && records.some(row => (
    Number(row.source_id) !== source && String(row.phage_code ?? '').trim() === value && row.id !== currentId
  ))) {
    return `噬菌体实验号 ${value} 已在其他主表使用，不能重复`;
  }
  return '';
}

export function phageCodeAlertTitle(message: string) {
  return message.includes('必须一致') ? '噬菌体实验号不一致' : '噬菌体实验号重复';
}

export function phageRows(records: PhageDraft[], query: ListQuery, exceptField?: string) {
  const filters = (query.field_filters ?? []).filter(item => item.field !== exceptField);
  const rows = records.filter(row => filters.every(item => matches(row[item.field] ?? '', item, item.field)));
  const field = query.sort_field;
  if (field && !exceptField) {
    const direction = query.sort_dir === 'desc' ? -1 : 1;
    rows.sort((a, b) => {
      const left = a[field] ?? '';
      const right = b[field] ?? '';
      if (!left || !right) return Number(!left) - Number(!right);
      return direction * left.localeCompare(right, 'zh-CN', { numeric: true });
    });
  }
  return rows;
}

export function phageColumnValues(
  records: PhageDraft[],
  query: ListQuery & { field: string; value_keyword?: string; value_order?: string },
) {
  const keyword = query.value_keyword?.trim().toLowerCase() ?? '';
  const counts = new Map<string, number>();
  for (const row of phageRows(records, query, query.field)) {
    const raw = row[query.field] ?? '';
    const values = query.field === 'project_status' && raw ? splitProjectStatus(raw) : [raw];
    for (const value of values) {
      if (value.toLowerCase().includes(keyword)) counts.set(value, (counts.get(value) ?? 0) + 1);
    }
  }
  const items = Array.from(counts, ([value, count]) => ({ value, count }));
  const direction = query.value_order === 'value_desc' ? -1 : 1;
  items.sort((a, b) => direction * a.value.localeCompare(b.value, 'zh-CN', { numeric: true }));
  return { items, truncated: false };
}
