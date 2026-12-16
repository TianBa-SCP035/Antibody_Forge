import { createColumnOrder } from '#/components/workbench/columnOrder'
import { defineFields, headerMenuColumns, sheetColumns, workbenchColumns } from '#/components/workbench/fieldSchema'

export const REFERENCE_DRUG_VIEW_PREFS_KEY = 'referenceDrugWorkbench.v1'
export const REFERENCE_DRUG_SHEET_PREFS_KEY = 'referenceDrugSheet.v1'

const readonly = (hint, width) => ({ readonly: true, minWidth: width, lockHint: hint })
const longText = (width) => ({ minWidth: width, wrap: true, edit: 'textarea' })

export const FIELDS = defineFields({
  ref_no: {
    label: '内部编号',
    max: 32,
    header: { label: '内部编号', type: 'text', values: 'recent', top: { query: 'ref_no', kind: 'codes', viaHeader: true } },
    sheet: readonly('内部编号创建后不能改', 164),
  },
  project_level: {
    label: '项目等级',
    type: 'select',
    options: ['普通', '加急'],
    header: { label: '项目等级', type: 'enum' },
    sheet: { width: 106 },
  },
  target_name: {
    label: '靶点',
    max: 128,
    header: { label: '靶点', type: 'text', values: 'recent', top: { query: 'target_name', kind: 'contains', viaHeader: true } },
    sheet: { minWidth: 120 },
  },
  antibody_name: {
    label: '抗体名称',
    type: 'textarea',
    max: 255,
    sheet: longText(140),
  },
  heavy_chain_name: {
    label: '重链名称',
    type: 'textarea',
    max: 255,
    sheet: longText(140),
  },
  heavy_chain_seq: {
    label: '重链序列',
    type: 'textarea',
    max: 20000,
    sheet: longText(180),
  },
  light_chain_name: {
    label: '轻链名称',
    type: 'textarea',
    max: 255,
    sheet: longText(140),
  },
  light_chain_seq: {
    label: '轻链序列',
    type: 'textarea',
    max: 20000,
    sheet: longText(180),
  },
  ordered_by: {
    label: '下单人',
    max: 64,
    header: { label: '下单人', type: 'text', top: { query: 'ordered_by', viaHeader: true } },
    sheet: { width: 98 },
  },
  ordered_at: {
    label: '下单时间',
    header: { label: '下单时间', type: 'date' },
    sheet: readonly('下单时间只在新建和上传时写入', 180),
  },
  synthesis_started_at: {
    label: '合成开始时间',
    header: { label: '合成开始时间', type: 'date' },
    sheet: readonly('合成开始时间请点「开始」', 168),
  },
  synthesis_ended_at: {
    label: '合成结束时间',
    header: { label: '合成结束时间', type: 'date' },
    sheet: readonly('合成结束时间请点「完成」', 168),
  },
  status: {
    label: '状态',
    header: { label: '状态', type: 'enum', top: { query: 'status', viaHeader: true } },
    sheet: readonly('状态随开始和完成变化，不能手改', 120),
  },
  remark: {
    label: '备注',
    type: 'textarea',
    max: 1000,
    header: { label: '备注', type: 'text', values: 'recent' },
    sheet: longText(152),
  },
})

const SHEET_KEYS = [
  'ref_no',
  'project_level',
  'target_name',
  'antibody_name',
  'heavy_chain_name',
  'heavy_chain_seq',
  'light_chain_name',
  'light_chain_seq',
  'ordered_by',
  'ordered_at',
  'synthesis_started_at',
  'synthesis_ended_at',
  'status',
  'remark',
]

const TEXT_DEFS = [
  ['antibody_name', 'auto', 140],
  ['heavy_chain_name', 'auto', 140],
  ['heavy_chain_seq', true, 180],
  ['light_chain_name', 'auto', 140],
  ['light_chain_seq', true, 180],
]

export const TEXT_COLUMNS = TEXT_DEFS.map(([key, detail, width]) => {
  const field = FIELDS[key]
  return { key, label: field.label, width, max: field.max, detail }
})

export const EDITABLE_KEYS = ['project_level', 'target_name', ...TEXT_COLUMNS.map((column) => column.key)]

export const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)
export const WORKBENCH_COLUMNS = workbenchColumns(FIELDS, ['ref_no', 'project_level', 'target_name', 'antibody_name',
  'ordered_by', 'ordered_at', 'synthesis_started_at', 'synthesis_ended_at', 'status', 'remark']).map(column => {
  if (column.key === 'actions') return { ...column, width: 108 }
  const { width, minWidth } = FIELDS[column.key].sheet
  return { ...column, width, minWidth, defaultVisible: true }
})
export const SHEET_COLUMNS = sheetColumns(FIELDS, SHEET_KEYS)
export const SHEET_COLUMN_ORDER = createColumnOrder(REFERENCE_DRUG_SHEET_PREFS_KEY, SHEET_COLUMNS, {
  pinFirstKey: 'ref_no',
})
