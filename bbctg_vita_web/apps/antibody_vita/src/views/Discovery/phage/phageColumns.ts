interface PhageColumn {
  label: string;
  field: string;
  width: number;
  maxLength?: number;
  options?: string[];
  date?: boolean;
  datetime?: boolean;
  attachment?: boolean;
  hint?: string;
}

const projectCodeLabel = '来源';

export const phageColumns: PhageColumn[] = [
  { label: projectCodeLabel, field: 'project_code', width: 146, maxLength: 64 },
  { label: '噬菌体实验号', field: 'phage_code', width: 146 },
  { label: '实验类型', field: 'experiment_type', width: 120, hint: '需要手动填写具体信息' },
  { label: '目标', field: 'objective', width: 100, hint: '需要手动填写具体信息' },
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
    label: '单克隆测序质控',
    field: 'sequencing_qc',
    width: 170,
    attachment: true,
    hint: 'SPF、TXT、FASTA、CLC 及常见压缩包',
  },
  { label: 'NGS送测淘洗轮数', field: 'ngs_round', width: 170 },
  { label: 'NGS样品批次', field: 'ngs_batch', width: 144 },
  { label: 'NGS样品浓度（ng/uL）', field: 'ngs_concentration', width: 204 },
  { label: 'NGS交接日期', field: 'ngs_date', width: 144, date: true },
  {
    label: 'NGS质控结论',
    field: 'ngs_qc',
    width: 156,
    attachment: true,
    hint: 'FASTA、胶图、PDF、Excel、图片及常见压缩包',
  },
  {
    label: '项目运行状态', field: 'project_status', width: 166,
    options: ['未开始', '进行中', '项目结题-送测单克隆', '项目结题-送测NGS', '项目结题'],
  },
];

function recordFields(...keys: string[]) {
  return keys.map(key => ({
    key, label: phageColumns.find(column => column.field === key)!.label,
  }));
}

export function phageDetailSections(sections: { title: string; fields: { key: string; label: string }[] }[]) {
  const workbenchFields = (title: string) => (sections.find(section => section.title === title)?.fields ?? [])
    .map(field => ({
      ...field, workbench: true, label: field.key === 'project_code' ? projectCodeLabel : field.label,
    }));
  return [
    { title: '基本信息', fields: [...workbenchFields('项目'), ...recordFields('target_type')] },
    {
      title: '小鼠信息',
      fields: [...workbenchFields('小鼠'), ...recordFields('harvest_date', 'experiment_type', 'objective', 'project_level')],
    },
    { title: '建库信息', fields: recordFields('library_code', 'effective_library_size', 'library_completed_at') },
    {
      title: '淘洗信息',
      fields: recordFields('panning_antigen', 'panning_time', 'panning_io', 'positive_rate', 'detection_qc', 'project_status'),
    },
  ];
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

function matches(text: string, filter: HeaderFilter) {
  if (filter.values && !filter.values.includes(text)) return false;
  if (filter.exclude?.includes(text)) return false;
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
  const rows = records.filter(row => filters.every(item => matches(row[item.field] ?? '', item)));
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
    const value = row[query.field] ?? '';
    if (value.toLowerCase().includes(keyword)) counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  const items = Array.from(counts, ([value, count]) => ({ value, count }));
  const direction = query.value_order === 'value_desc' ? -1 : 1;
  items.sort((a, b) => direction * a.value.localeCompare(b.value, 'zh-CN', { numeric: true }));
  return { items, truncated: false };
}
