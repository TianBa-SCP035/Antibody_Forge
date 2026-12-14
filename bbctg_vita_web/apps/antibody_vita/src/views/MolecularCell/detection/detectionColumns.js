import { createColumnOrder } from '#/components/workbench/columnOrder'
import {
  defineFields,
  headerMenuColumns,
  sheetColumns,
  workbenchColumns,
} from '#/components/workbench/fieldSchema'

export const DETECTION_VIEW_PREFS_KEY = 'detectionSynthesisWorkbench.v1'

export const PROGRESS_OPTIONS = ['待检测', '检测中', '检测完成', '已送测', '可合成']

export const EDITABLE_KEYS = ['source_status', 'species', 'synthesis_subtype', 'project_abbr', 'remark', 'sequence_analyst']
export const DATE_STAMP_KEYS = ['test_sent_on', 'synthesis_on']

const COLUMN_KEYS = [
  'detection_order_id',
  'project_code',
  'target_name',
  'source_status',
  'status',
  'pm',
  'mouse_strain',
  'plate_nos',
  'source_discovery_id',
  'species',
  'synthesis_subtype',
  'project_abbr',
  'test_sent_on',
  'synthesis_on',
  'remark',
  'sequence_analyst',
]

const readonly = (hint, width) => ({ readonly: true, minWidth: width, lockHint: hint })

export const FIELDS = defineFields({
  detection_order_id: {
    label: '检测单号',
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 156 },
    sheet: readonly('检测单号不能改', 156),
  },
  project_code: {
    label: '项目编号',
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 120, tooltip: false },
    sheet: readonly('项目编号不能改。点这一格看板号、重链、轻链和数量', 120),
  },
  target_name: {
    label: '靶点',
    header: { type: 'text', values: 'all' },
    list: { show: true, minWidth: 110, tooltip: false },
    sheet: readonly('靶点不能在表格里改。点这一格看产物实验详情', 140),
  },
  source_status: {
    label: '状态',
    header: { type: 'enum', values: 'all', top: { query: 'source_status' } },
    type: 'select',
    options: PROGRESS_OPTIONS,
    required: true,
    list: { show: true, width: 108, tooltip: false },
    sheet: { width: 110 },
  },
  status: {
    label: '结题',
    header: { type: 'enum', values: 'all', top: { query: 'status' } },
    list: { show: true, minWidth: 140, tooltip: false },
    sheet: readonly('结题和交接在操作列', 140),
  },
  pm: {
    label: 'PM',
    header: { type: 'text', values: 'all' },
    list: { show: true, width: 88 },
    sheet: readonly('PM 不能在这里改', 88),
  },
  mouse_strain: {
    label: '鼠型',
    header: { type: 'text', values: 'all' },
    list: { show: true, width: 96 },
    sheet: readonly('鼠型不能在这里改', 96),
  },
  plate_nos: {
    label: '板号',
    header: { type: 'csv', values: 'all' },
    list: { show: true, minWidth: 120 },
    sheet: readonly('板号、重链、轻链和数量在项目编号里看，不能在表格里改', 140),
  },
  source_discovery_id: {
    label: '来源发现 ID',
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 156, tooltip: false },
    sheet: readonly('来源发现 ID 不能在这里改', 156),
  },
  species: {
    label: '种属',
    header: { type: 'text', values: 'all' },
    max: 64,
    list: { show: true, width: 88 },
    sheet: { width: 88 },
  },
  synthesis_subtype: {
    label: '合成亚型',
    header: { type: 'text', values: 'all' },
    max: 64,
    list: { show: true, minWidth: 110 },
    sheet: { minWidth: 110 },
  },
  project_abbr: {
    label: '项目缩写',
    header: { type: 'text', values: 'recent' },
    max: 64,
    list: { show: true, minWidth: 110 },
    sheet: { minWidth: 110 },
  },
  test_sent_on: {
    label: '送测日期',
    header: { type: 'date', values: 'all' },
    type: 'date',
    list: { show: true, width: 168, tooltip: false },
    sheet: readonly('点开始写成当天', 168),
  },
  synthesis_on: {
    label: '合成日期',
    header: { type: 'date', values: 'all' },
    type: 'date',
    list: { show: true, width: 168, tooltip: false },
    sheet: readonly('点开始写成当天', 168),
  },
  remark: {
    label: '备注',
    header: { type: 'text', values: 'search' },
    type: 'textarea',
    max: 1000,
    list: { show: true, minWidth: 180, tooltip: false },
    sheet: { minWidth: 180, wrap: true },
  },
  sequence_analyst: {
    label: '序列分析人',
    header: { type: 'text', values: 'all' },
    max: 64,
    list: { show: true, minWidth: 120 },
    sheet: { minWidth: 120 },
  },
})

// 列序键不换。旧缓存没有序列分析人时贴在备注右边。
export const PLACE_MISSING_AFTER = Object.freeze({
  sequence_analyst: 'remark',
})

export const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)
export const SHEET_COLUMNS = sheetColumns(FIELDS, COLUMN_KEYS)
export const SHEET_COLUMN_ORDER = createColumnOrder('detectionSynthesisSheet.v1', SHEET_COLUMNS, {
  pinFirstKey: 'detection_order_id',
  placeMissingAfter: PLACE_MISSING_AFTER,
})
export const WORKBENCH_COLUMNS = workbenchColumns(FIELDS, COLUMN_KEYS)

// 工作台默认容纳三个操作，Excel 还要放「详情」。
export function detectionTableLayout(canDelete) {
  return {
    columns: canDelete ? WORKBENCH_COLUMNS : WORKBENCH_COLUMNS.map((column) => (
      column.key === 'actions' ? { ...column, width: 172 } : column
    )),
    sheetActionsWidth: canDelete ? 312 : 240,
  }
}

export const DETECTION_DRAWER_SECTIONS = [
  {
    title: '来源',
    fields: [
      { key: 'detection_order_id', label: '检测单号' },
      { key: 'source_transfection_order_id', label: '转染单号' },
      { key: 'project_code', label: '项目编号' },
      { key: 'target_name', label: '靶点' },
      { key: 'target_codes', label: '靶点编号', wide: true },
      { key: 'transfection_type', label: '转染类型' },
      { key: 'instrument_on', label: '上机日期' },
      { key: 'source_status', label: '状态' },
      { key: 'pm', label: 'PM' },
      { key: 'mouse_strain', label: '鼠型' },
      { key: 'plate_nos', label: '板号', wide: true },
      { key: 'source_discovery_id', label: '来源发现 ID', wide: true },
    ],
  },
  {
    title: '手填',
    fields: [
      { key: 'species', label: '种属' },
      { key: 'synthesis_subtype', label: '合成亚型' },
      { key: 'project_abbr', label: '项目缩写' },
      { key: 'test_sent_on', label: '送测日期' },
      { key: 'synthesis_on', label: '合成日期' },
      { key: 'remark', label: '备注', wide: true },
      { key: 'sequence_analyst', label: '序列分析人' },
    ],
  },
]
