import type { CellLineOrderDraft, CellLineOrderSort } from '#/api/cellLineOrders';

interface OrderField {
  key: keyof CellLineOrderDraft;
  label: string;
  width: number;
  hint?: string;
  type?: 'date' | 'textarea' | 'select';
  max?: number;
  required?: boolean;
  options?: string[];
}

export const ORDER_STATUS_EMPTY_LABEL = '——';
export const PLASMID_STATUS_OPTIONS = ['质粒大提中', '质粒大提完成'];
export const PLASMID_STATUS_SELECT_OPTIONS = [...PLASMID_STATUS_OPTIONS, ORDER_STATUS_EMPTY_LABEL];
export const BASAL_CELL_OPTIONS = ['CHO-S', 'CHO-K1', 'KOP293'];
export const EXPERIMENT_STATUS_OPTIONS = ['实验开始', '实验中止', '实验完成'];
export const EXPERIMENT_STATUS_SELECT_OPTIONS = [...EXPERIMENT_STATUS_OPTIONS, ORDER_STATUS_EMPTY_LABEL];

export const ORDER_SELECT_OPTIONS: Record<string, string[]> = {
  plasmid_status: PLASMID_STATUS_OPTIONS,
  basal_cell: BASAL_CELL_OPTIONS,
  experiment_status: EXPERIMENT_STATUS_OPTIONS,
};

export function orderStatusStoredValue(value: unknown) {
  const text = String(value ?? '').trim();
  return text === ORDER_STATUS_EMPTY_LABEL ? '' : text;
}

export const ORDER_CREATE_KEYS = [
  'target', 'registration_date', 'project_no', 'ordered_by',
  'cell_name', 'quantity', 'plasmid_name', 'test_requirements',
] as const;

export const ORDER_EDIT_KEYS = [
  'plasmid_status', 'infection_date', 'basal_cell', 'experiment_status', 'remarks',
] as const;

export const orderFields: OrderField[] = [
  { key: 'target', label: '靶点', width: 128, max: 255, required: true },
  { key: 'registration_date', label: '登记日期', width: 128, type: 'date' },
  { key: 'project_no', label: '项目编号', width: 156, max: 128 },
  { key: 'ordered_by', label: '下单人', width: 108, max: 128, required: true },
  { key: 'cell_name', label: '细胞名称', width: 160, max: 255, required: true },
  { key: 'quantity', label: '需求量', width: 112, max: 128, required: true },
  { key: 'plasmid_name', label: '质粒名称', width: 160, max: 255, required: true },
  {
    key: 'test_requirements', label: '检测需求', width: 200, type: 'textarea',
    max: 2000, hint: '无指定PC要求，一般为标签',
  },
  { key: 'plasmid_status', label: '质粒状态', width: 120, max: 128, type: 'select', options: PLASMID_STATUS_SELECT_OPTIONS },
  { key: 'infection_date', label: '感染日期', width: 128, type: 'date' },
  { key: 'basal_cell', label: '基底细胞', width: 140, max: 255, type: 'select', options: BASAL_CELL_OPTIONS },
  { key: 'experiment_status', label: '实验状态', width: 120, max: 128, type: 'select', options: EXPERIMENT_STATUS_SELECT_OPTIONS },
  { key: 'remarks', label: '备注', width: 200, type: 'textarea', max: 2000 },
];

const orderFieldByKey = Object.fromEntries(orderFields.map((field) => [field.key, field]));

function fieldsOf(keys: readonly string[]): OrderField[] {
  return keys.map((key) => {
    const field = orderFieldByKey[key];
    if (!field) throw new Error(`未知订单列 ${key}`);
    return field;
  });
}

export const orderCreateFields = fieldsOf(ORDER_CREATE_KEYS);
export const orderEditFields = fieldsOf(ORDER_EDIT_KEYS);

export function nextOrderSort(
  key: OrderField['key'],
  current: CellLineOrderSort | null,
): CellLineOrderSort | null {
  if (key === 'remarks') return current;
  if (current?.sort_field !== key) return { sort_field: key, sort_dir: 'asc' };
  if (current.sort_dir === 'asc') return { sort_field: key, sort_dir: 'desc' };
  return null;
}

const QUICK_TOP: Record<string, { kind?: string; query: string; viaHeader: true }> = {
  project_no: { query: 'project_no', kind: 'codes', viaHeader: true },
  target: { query: 'target', kind: 'contains', viaHeader: true },
  ordered_by: { query: 'ordered_by', viaHeader: true },
  plasmid_status: { query: 'plasmid_status', viaHeader: true },
  basal_cell: { query: 'basal_cell', viaHeader: true },
  experiment_status: { query: 'experiment_status', viaHeader: true },
};

export const ORDER_HEADER_COLUMNS = Object.fromEntries(
  orderFields
    .filter((field) => field.key !== 'remarks')
    .map((field) => [
      field.key,
      {
        label: field.label,
        type: field.type === 'date' ? 'date' : 'text',
        values: 'recent',
        ...(field.options?.includes(ORDER_STATUS_EMPTY_LABEL) ? { blankLabel: ORDER_STATUS_EMPTY_LABEL } : {}),
        ...(QUICK_TOP[field.key] ? { top: { ...QUICK_TOP[field.key], options: field.options } } : {}),
      },
    ]),
);

const fieldByKey = Object.fromEntries(orderFields.map((field) => [field.key, field]));

export function orderExportRows(rows: Array<Record<string, unknown>>) {
  return [
    orderFields.map((field) => field.label),
    ...rows.map((row) => orderFields.map((field) => {
      const value = row[field.key];
      return value == null ? '' : String(value);
    })),
  ];
}

export const ORDER_DRAWER_SECTIONS = [
  {
    key: 'overview',
    title: '订单概况',
    fields: ['project_no', 'target', 'ordered_by', 'registration_date']
      .map((key) => fieldByKey[key]),
  },
  {
    key: 'materials',
    title: '细胞与质粒',
    fields: ['cell_name', 'quantity', 'plasmid_name', 'plasmid_status', 'test_requirements']
      .map((key) => fieldByKey[key]),
  },
  {
    key: 'experiment',
    title: '实验与备注',
    fields: ['infection_date', 'basal_cell', 'experiment_status', 'remarks']
      .map((key) => fieldByKey[key]),
  },
];
