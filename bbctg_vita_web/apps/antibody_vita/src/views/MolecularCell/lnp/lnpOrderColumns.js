import { createColumnOrder } from '#/components/workbench/columnOrder'
import { defineFields, sheetColumns, workbenchColumns } from '#/components/workbench/fieldSchema'

const readonly = (hint, width) => ({ readonly: true, width, lockHint: hint })
const text = (max, width) => ({ max, sheet: { minWidth: width } })
const shown = (extra) => ({ show: true, ...extra })

export const LNP_ORDER_LEVELS = ['普通', '加急']
export const LNP_ORDER_KINDS = ['常规', '冲击']
export const LNP_MRNA_TYPES = ['mRNA', 'mRNA加尾', 'mRNA-3340', 'mRNA加尾-3340', 'CircRNA', 'saRNA']
export const LNP_LIPID_PRESETS = ['ALC', 'SM102', 'Z1', 'Z2']
export const LNP_ORDER_STATUSES = [
  '未开始',
  '策略构建中',
  '策略构建完成',
  '构建中',
  '构建完成',
  '有质粒',
  '线性中',
  '线性完成',
  'mRNA部分制备完成',
  'mRNA制备完成',
]

export const FIELDS = defineFields({
  lnp_order_id: {
    label: '下单号',
    max: 32,
    list: shown({ minWidth: 156 }),
    sheet: readonly('下单号不能手改', 156),
  },
  library_no: {
    label: '库编号',
    max: 64,
    list: shown({ width: 110 }),
    sheet: readonly('库编号按创建顺序自动编，不能手改', 110),
  },
  order_kind: {
    label: '类型',
    type: 'select',
    options: LNP_ORDER_KINDS,
    required: true,
    max: 16,
    list: shown({ width: 88 }),
    sheet: { width: 88 },
  },
  project_code: { label: '项目编号', ...text(64, 124), list: shown({ minWidth: 124 }) },
  project_level: {
    label: '项目等级',
    type: 'select',
    options: LNP_ORDER_LEVELS,
    max: 16,
    list: shown({ width: 112 }),
    sheet: { width: 112 },
  },
  target_name: { label: '靶点', ...text(128, 136), list: shown({ minWidth: 136, align: 'left' }) },
  species: { label: '种属', ...text(64, 88), list: shown({ width: 88 }) },
  mrna_type: {
    label: 'mRNA类型',
    type: 'select',
    options: LNP_MRNA_TYPES,
    allowCreate: true,
    max: 32,
    list: shown({ minWidth: 160, align: 'left', tooltip: false }),
    sheet: { minWidth: 160 },
  },
  single_amount: { label: '单次LNP需求量', ...text(64, 132), list: shown({ width: 132, align: 'right', className: 'num-col-cell' }) },
  immune_times: {
    label: '免疫次数',
    type: 'int',
    list: shown({ width: 92, align: 'right', className: 'num-col-cell' }),
    sheet: { width: 92 },
  },
  mrna_total: {
    label: 'mRNA需求总量',
    list: shown({ width: 128, align: 'right', className: 'num-col-cell' }),
    sheet: readonly('mRNA需求总量按单次量和免疫次数计算', 128),
  },
  cage_position: {
    label: '笼位',
    type: 'textarea',
    max: 255,
    list: shown({ minWidth: 120, align: 'left' }),
    sheet: { minWidth: 120, wrap: true },
  },
  owner_name: {
    label: '项目负责人',
    list: shown({ minWidth: 132, align: 'left' }),
    sheet: readonly('项目负责人不在下单里修改', 132),
  },
  adjuvant_name: {
    label: '佐剂',
    list: shown({ minWidth: 100, align: 'left' }),
    sheet: readonly('佐剂来自方案，不能写入下单', 100),
  },
  lnp_prep_volume: {
    label: 'LNP定容体积',
    list: shown({ minWidth: 120, align: 'left', tooltip: false }),
    sheet: readonly('LNP定容体积只改显示，不能写入下单', 120),
  },
  lipid: {
    label: '脂质体',
    type: 'select',
    options: LNP_LIPID_PRESETS,
    allowCreate: true,
    max: 64,
    list: shown({ minWidth: 110, align: 'left' }),
    sheet: { minWidth: 110 },
  },
  other_component: {
    label: '其它添加组分',
    type: 'textarea',
    max: 64,
    list: shown({ minWidth: 130, align: 'left' }),
    sheet: { minWidth: 130, wrap: true },
  },
  status: {
    label: '状态',
    type: 'select',
    options: LNP_ORDER_STATUSES,
    required: true,
    max: 32,
    list: shown({ minWidth: 188, tooltip: false, className: 'status-column-cell' }),
    sheet: { minWidth: 188 },
  },
  build_started_on: {
    label: '构建开始',
    list: shown({ width: 116, align: 'left', tooltip: false }),
    sheet: readonly('构建开始只能点按钮记录，不能粘贴', 116),
  },
  build_finished_on: {
    label: '构建结束',
    list: shown({ width: 116, align: 'left', tooltip: false }),
    sheet: readonly('构建结束只能点按钮记录，不能粘贴', 116),
  },
  linear_started_on: {
    label: '线性开始',
    list: shown({ width: 116, align: 'left', tooltip: false }),
    sheet: readonly('线性开始只能点按钮记录，不能粘贴', 116),
  },
  linear_finished_on: {
    label: '线性结束',
    list: shown({ width: 116, align: 'left', tooltip: false }),
    sheet: readonly('线性结束只能点按钮记录，不能粘贴', 116),
  },
  antigen_name: {
    label: '抗原',
    type: 'textarea',
    max: 255,
    sheet: { minWidth: 160, wrap: true },
  },
  gap_note: {
    label: '说明',
    type: 'textarea',
    max: 255,
    sheet: { minWidth: 180, wrap: true },
  },
  remark: {
    label: '备注',
    type: 'textarea',
    max: 1000,
    list: shown({ minWidth: 180, align: 'left', tooltip: false }),
  },
})

const SHEET_KEYS = [
  'lnp_order_id',
  'library_no',
  'order_kind',
  'project_code',
  'project_level',
  'target_name',
  'species',
  'mrna_type',
  'single_amount',
  'immune_times',
  'mrna_total',
  'cage_position',
  'owner_name',
  'adjuvant_name',
  'lnp_prep_volume',
  'lipid',
  'other_component',
  'status',
  'build_started_on',
  'build_finished_on',
  'linear_started_on',
  'linear_finished_on',
  'antigen_name',
  'gap_note',
]

export const SHEET_EDITABLE = new Set([
  'order_kind',
  'project_code',
  'project_level',
  'target_name',
  'species',
  'mrna_type',
  'single_amount',
  'immune_times',
  'cage_position',
  'lipid',
  'other_component',
  'status',
  'antigen_name',
  'gap_note',
])

export const LNP_ORDER_VIEW_PREFS_KEY = 'lnpOrderWorkbench.v1'

const WORKBENCH_KEYS = [
  'lnp_order_id',
  'library_no',
  'order_kind',
  'project_code',
  'project_level',
  'target_name',
  'species',
  'mrna_type',
  'single_amount',
  'immune_times',
  'mrna_total',
  'cage_position',
  'owner_name',
  'adjuvant_name',
  'lnp_prep_volume',
  'lipid',
  'other_component',
  'status',
  'build_started_on',
  'build_finished_on',
  'linear_started_on',
  'linear_finished_on',
  'remark',
]

export const SHEET_COLUMNS = sheetColumns(FIELDS, SHEET_KEYS)
export const SHEET_COLUMN_ORDER = createColumnOrder('lnpOrderSheet.v1', SHEET_COLUMNS, {
  pinFirstKey: 'lnp_order_id',
})
export const WORKBENCH_COLUMNS = workbenchColumns(FIELDS, WORKBENCH_KEYS).map((column) => (
  column.key === 'actions' ? { ...column, width: 96 } : column
))
