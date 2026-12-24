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

export function hasExperiment(row: PhageRecord) {
  return experimentColumns.some(({ field }) => row[field] || row.files?.[field]?.length);
}

// 工单值仅用于展示和筛选，编辑仍使用原记录，不能将工单日期当成表单日期时间提交。
export function phageViewRows(records: PhageRecord[], libraries: Record<number, PhageLibrary> = {}) {
  return records.map(row => {
    const order = libraries[row.id];
    if (!order) return row;
    const sameLibrary = !order.library_code || !row.library_code || order.library_code === row.library_code;
    return {
      ...row,
      library_code: order.library_code || row.library_code,
      effective_library_size: order.effective_library_size || (sameLibrary ? row.effective_library_size : ''),
      library_completed_at: order.library_completed_at || (sameLibrary ? row.library_completed_at : ''),
    };
  });
}

interface LibraryGroup extends PhageLibrary {
  key: string;
  handoffSourceId?: number;
  handoffId?: number;
  handoffRevision?: string;
  records: PhageRecord[];
}

export function phageGroups(
  rows: PhageRecord[],
  libraries: Record<number, PhageLibrary> = {},
  handoffs: Record<number, (PhageLibrary & { id: number; revision: string })[]> = {},
) {
  const groups = new Map<string, { source: PhageRecord; byLibrary: Map<string, LibraryGroup> }>();
  for (const row of rows) {
    // 来源为空时不能把无关记录合并；同一项目的不同小鼠批次也要分开。
    const key = row.project_code
      ? JSON.stringify(sourceColumns.map(({ field }) => row[field] ?? ''))
      : `row:${row.id}`;
    let group = groups.get(key);
    if (!group) {
      group = { source: row, byLibrary: new Map() };
      groups.set(key, group);
    }
    const code = String(row.library_code ?? '').trim();
    const libraryKey = code ? `code:${code}` : `row:${row.id}`;
    let library = group.byLibrary.get(libraryKey);
    if (!library) {
      library = { key: libraryKey, library_code: code, effective_library_size: '', library_completed_at: '', records: [] };
      group.byLibrary.set(libraryKey, library);
    }
    const linked = libraries[row.id];
    library.effective_library_size = linked?.effective_library_size || library.effective_library_size || String(row.effective_library_size ?? '');
    library.library_completed_at = linked?.library_completed_at || library.library_completed_at || String(row.library_completed_at ?? '');
    library.records.push(row);
  }
  return Array.from(groups, ([key, { source, byLibrary }]) => {
    // 同一文库下按记录先后排，新增在末尾；删除后后面的记录按序前移。
    for (const library of byLibrary.values()) {
      library.records.sort((left, right) => left.id - right.id);
    }
    const entries = Array.from(byLibrary.values());
    const records = entries.flatMap(item => item.records);
    const builds = new Map<string, LibraryGroup>();
    const unassigned: PhageRecord[] = [];
    for (const item of entries) {
      if (item.library_code || item.effective_library_size || item.library_completed_at || item.records.some(row => libraries[row.id])) {
        builds.set(item.key, item);
      } else {
        unassigned.push(...item.records);
      }
    }
    // 交接只增加文库明细，不把交接工单当成新的噬菌体实验。
    for (const row of records) {
      for (const detail of handoffs[row.id] ?? []) {
        const code = detail.library_code.trim();
        const buildKey = code ? `code:${code}` : `handoff:${detail.id}`;
        builds.set(buildKey, {
          ...detail, key: buildKey, handoffSourceId: row.id, handoffId: detail.id, handoffRevision: detail.revision,
          records: byLibrary.get(buildKey)?.records ?? [],
        });
      }
    }
    // 来源行或文库行可以没有产生数据，不计入条数，也不提供勾选。
    const experimentEntries = Array.from(builds.values(), build => ({
      ...build, records: build.records.filter(hasExperiment),
    }));
    const others = unassigned.filter(hasExperiment);
    if (others.length) {
      experimentEntries.push({
        key: 'unassigned', library_code: '', effective_library_size: '', library_completed_at: '', records: others,
      });
    }
    return {
      key, source, records, unassigned, builds: Array.from(builds.values()),
      entries: experimentEntries, experiments: experimentEntries.flatMap(entry => entry.records),
      libraryRevisions: Object.fromEntries(records.flatMap(row =>
        (handoffs[row.id] ?? []).map(detail => [detail.id, detail.revision]))),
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
