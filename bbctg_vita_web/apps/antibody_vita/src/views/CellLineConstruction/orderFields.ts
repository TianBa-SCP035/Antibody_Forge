import type { CellLineOrderDraft, CellLineOrderSort } from '#/api/cellLineOrders';

interface OrderField {
  key: keyof CellLineOrderDraft;
  label: string;
  width: number;
  hint?: string;
  type?: 'date' | 'textarea';
  max?: number;
  required?: boolean;
}

export const orderFields: OrderField[] = [
  { key: 'target', label: '靶点', width: 128, max: 255 },
  { key: 'registration_date', label: '登记日期', width: 128, type: 'date' },
  {
    key: 'project_no', label: '项目编号', width: 156, max: 128,
    required: true, hint: '请大家务必填写',
  },
  { key: 'ordered_by', label: '下单人', width: 108, max: 128 },
  { key: 'category', label: '类别', width: 110, max: 128 },
  {
    key: 'required_date', label: '需求日期', width: 142, type: 'date',
    required: true,
    hint: '不写日期不做，每天截止到4点，之后填的第二天做，着急的说一下，填写完后有变动记得及时说',
  },
  { key: 'cell_name', label: '细胞名称', width: 160, max: 255 },
  { key: 'quantity', label: '需求量', width: 112, max: 128 },
  { key: 'plasmid_name', label: '质粒名称', width: 160, max: 255 },
  {
    key: 'test_requirements', label: '检测需求', width: 200, type: 'textarea',
    max: 2000, required: true, hint: '无指定PC要求，一般为标签',
  },
  { key: 'plasmid_status', label: '质粒状态', width: 120, max: 128 },
  { key: 'system_1', label: '转感染系统1', width: 142, max: 255 },
  { key: 'system_2', label: '转感染系统2', width: 142, max: 255 },
  { key: 'system_3', label: '转感染系统3', width: 142, max: 255 },
  { key: 'infection_date', label: '感染日期', width: 128, type: 'date' },
  { key: 'remarks', label: '备注', width: 200, type: 'textarea', max: 2000 },
];

export function nextOrderSort(
  key: OrderField['key'],
  current: CellLineOrderSort | null,
): CellLineOrderSort | null {
  if (key === 'remarks') return current;
  if (current?.sort_field !== key) return { sort_field: key, sort_dir: 'asc' };
  if (current.sort_dir === 'asc') return { sort_field: key, sort_dir: 'desc' };
  return null;
}
