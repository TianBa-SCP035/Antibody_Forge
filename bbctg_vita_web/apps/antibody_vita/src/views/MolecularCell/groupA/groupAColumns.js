import { createColumnOrder } from '#/components/workbench/columnOrder'
import {
  defineFields,
  editorSections,
  headerMenuColumns,
  sheetColumns,
  workbenchColumns,
} from '#/components/workbench/fieldSchema'

export const GROUP_A_VIEW_PREFS_KEY = 'groupAWorkbench.v1'
export const GROUP_A_SHEET_ORDER_KEY = 'groupASheet.v1'

const FORBIDDEN_STRATEGY_SCHEME = /^\s*(javascript|data|vbscript)\s*:/i

export function formatTargetCodes(value) {
  return Array.isArray(value) ? value.join('&') : String(value ?? '')
}

export function hasForbiddenStrategyScheme(value) {
  const cleaned = String(value ?? '').replace(/[\u0000-\u001f\u007f]+/g, '')
  return FORBIDDEN_STRATEGY_SCHEME.test(cleaned)
}

const readonly = (lockHint, width) => ({
  readonly: true,
  lockHint,
  minWidth: width,
})

export const FIELDS = defineFields({
  group_a_order_id: {
    label: '内部工单号',
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 152 },
    sheet: readonly('内部工单号自动生成，不能修改', 152),
  },
  system_order_no: {
    label: '系统订单号',
    max: 64,
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 120 },
    sheet: { minWidth: 120 },
  },
  source_order_no: {
    label: '原订单号',
    max: 64,
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 120 },
    sheet: { minWidth: 120 },
  },
  synthesis_code: {
    label: '测转码',
    max: 64,
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 110 },
    sheet: { minWidth: 110 },
  },
  batch_label: {
    label: '工单批次',
    max: 255,
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 120 },
    sheet: { minWidth: 120 },
  },
  detection_remark: {
    label: '检测备注',
    type: 'textarea',
    max: 1000,
    list: { show: true, minWidth: 140 },
    sheet: { minWidth: 160, wrap: true, edit: 'textarea' },
    drawer: { resize: 'vertical', wide: true },
  },
  project_code: {
    label: '项目编号',
    max: 64,
    header: {
      type: 'text',
      values: 'recent',
      top: { query: 'project_code', kind: 'codes', viaHeader: true },
    },
    list: { show: true, minWidth: 110 },
    sheet: { minWidth: 110 },
  },
  target_name: {
    label: '靶点',
    max: 128,
    header: {
      type: 'text',
      values: 'recent',
      top: { query: 'target_name', kind: 'contains', viaHeader: true },
    },
    list: { show: true, minWidth: 100 },
    sheet: { minWidth: 110 },
  },
  target_codes: {
    label: '靶点编号',
    max: 500,
    list: { minWidth: 130, format: formatTargetCodes },
    sheet: { minWidth: 140 },
    drawer: { wide: true },
  },
  mouse_strain: {
    label: '小鼠品系',
    max: 128,
    list: { show: true, width: 100 },
    sheet: { width: 100 },
  },
  pm: {
    label: 'PM',
    max: 64,
    header: { type: 'text', top: { query: 'pm', viaHeader: true } },
    list: { show: true, width: 88 },
    sheet: { width: 88 },
  },
  eng_type: {
    label: '改造类型',
    max: 128,
    list: { minWidth: 110 },
    sheet: { minWidth: 110 },
  },
  eng_method: {
    label: '改造方式',
    max: 128,
    list: { minWidth: 110 },
    sheet: { minWidth: 110 },
  },
  eng_requirement: {
    label: '改造要求',
    type: 'textarea',
    max: 1000,
    list: { minWidth: 160 },
    sheet: { minWidth: 180, wrap: true, edit: 'textarea' },
    drawer: { resize: 'vertical', wide: true },
  },
  eng_parent_seq: {
    label: '母本序列',
    type: 'textarea',
    max: 500,
    list: { minWidth: 160 },
    sheet: { minWidth: 180, wrap: true, edit: 'textarea' },
    drawer: { resize: 'vertical', wide: true },
  },
  strategy_url: {
    label: '策略地址',
    max: 1000,
    sheet: { minWidth: 180 },
    drawer: { wide: true },
  },
  status: {
    label: '状态',
    list: {
      show: true,
      minWidth: 120,
      align: 'center',
      className: 'status-column-cell',
      tooltip: false,
    },
    sheet: {
      ...readonly('请用开始、完成、结题或交接更新状态', 120),
      align: 'center',
      className: 'status-column-cell',
    },
  },
  start_date: {
    label: '开始时间',
    type: 'date',
    header: { type: 'date' },
    list: { show: true, width: 112, tooltip: false },
    sheet: { ...readonly('开始时间请点开始按钮记录', 112), width: 112 },
  },
  conclude_date: {
    label: '结束时间',
    type: 'date',
    header: { type: 'date' },
    list: { show: true, width: 112, tooltip: false },
    sheet: { ...readonly('结束时间请点完成按钮或在详情修改', 112), width: 112 },
    drawer: { label: '结题日期' },
  },
  source_synthesis_no: {
    label: '来源改造单',
    list: { show: true, minWidth: 140, tooltip: false },
    sheet: readonly('来源改造单由交接带入，不能修改', 140),
  },
  verification_order_no: {
    label: '验证单号',
    list: { show: true, minWidth: 140, tooltip: false },
    sheet: readonly('验证单号由上游带入，不能修改', 140),
  },
  transfection_order_id: {
    label: '转染单号',
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 148, tooltip: false },
    sheet: readonly('转染单号由交接生成，不能修改', 148),
  },
})

export const TEXT_KEYS = new Set([
  'system_order_no',
  'source_order_no',
  'synthesis_code',
  'batch_label',
  'detection_remark',
  'project_code',
  'mouse_strain',
  'pm',
  'target_name',
  'target_codes',
  'eng_type',
  'eng_method',
  'eng_requirement',
  'eng_parent_seq',
  'strategy_url',
])

export const WORKBENCH_KEYS = [
  'group_a_order_id',
  'system_order_no',
  'source_order_no',
  'synthesis_code',
  'batch_label',
  'detection_remark',
  'project_code',
  'target_name',
  'target_codes',
  'mouse_strain',
  'pm',
  'eng_type',
  'eng_method',
  'eng_requirement',
  'eng_parent_seq',
  'status',
  'start_date',
  'conclude_date',
  'source_synthesis_no',
  'verification_order_no',
  'transfection_order_id',
]

export const SHEET_KEYS = [
  'group_a_order_id',
  'system_order_no',
  'source_order_no',
  'synthesis_code',
  'batch_label',
  'detection_remark',
  'project_code',
  'target_name',
  'target_codes',
  'mouse_strain',
  'pm',
  'eng_type',
  'eng_method',
  'eng_requirement',
  'eng_parent_seq',
  'strategy_url',
  'status',
  'start_date',
  'conclude_date',
  'source_synthesis_no',
  'verification_order_no',
  'transfection_order_id',
]

export const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)
export const SHEET_COLUMNS = sheetColumns(FIELDS, SHEET_KEYS)
export const SHEET_COLUMN_ORDER = createColumnOrder(GROUP_A_SHEET_ORDER_KEY, SHEET_COLUMNS, {
  pinFirstKey: 'group_a_order_id',
})
export const WORKBENCH_COLUMNS = workbenchColumns(FIELDS, WORKBENCH_KEYS).map((column) => (
  column.key === 'actions' ? { ...column, width: 240 } : column
))

// 管理人工作台保留三按钮操作列，无管理权限时不画操作列；Excel 操作列始终保留「详情」。
export function groupATableLayout(canHandoff) {
  return {
    columns: canHandoff
      ? WORKBENCH_COLUMNS
      : WORKBENCH_COLUMNS.filter((column) => column.key !== 'actions'),
    sheetActionsWidth: canHandoff ? 312 : 88,
  }
}

export const GROUP_A_DRAWER_SECTIONS = editorSections(FIELDS, [
  {
    title: '工单',
    queue: true,
    fields: [
      'system_order_no',
      'source_order_no',
      'synthesis_code',
      'source_synthesis_no',
      { key: 'batch_label', wide: true },
      { key: 'conclude_date', wide: true },
      'detection_remark',
    ],
  },
  {
    title: '项目',
    fields: [
      'project_code',
      'pm',
      'target_name',
      'mouse_strain',
      'target_codes',
    ],
  },
  {
    title: '改造与策略',
    fields: [
      'eng_type',
      'eng_method',
      'eng_requirement',
      'eng_parent_seq',
      'strategy_url',
    ],
  },
])
