import {
  createColumnOrder,
  defineFields,
  editorSections,
  headerMenuColumns,
  PRIORITY_FIELD,
  sheetColumns,
  TARGET_DRAWER_FIELD,
  workbenchColumns,
} from '#/components/workbench'
import { SERUM_MOUSE_STRAIN_OPTIONS } from '#/utils/serumMouseOptions'
import { WORKBENCH_STUDY_TYPE_OPTIONS } from '#/utils/workbenchStudyTypes'
import { plateNumbersText } from '../library/libraryColumns'

/** 列顺序、列宽等视图偏好的本地存储键，已发布不要改值 */
export const TRANSFECTION_VIEW_PREFS_KEY = 'transfectionWorkbench.v1'
/** 已保存列序里也把优先级贴到靶点右边，不改存储键，其余列序保留。 */
export const PRIORITY_PLACE_AFTER = Object.freeze({ priority: 'target_name' })
const SCHEDULE_DATE_KEY_LIST = ['transfected_on', 'finished_on']
export const SCHEDULE_DATE_KEYS = new Set(SCHEDULE_DATE_KEY_LIST)
/** 转染日期、完成日期、操作只给这两个显示名。登录态里的 realName 就是账号 display_name。 */
export const SCHEDULE_OPERATORS = new Set(['杨静', '杨征'])

export function isScheduleOperator(userInfo) {
  const info = userInfo || {}
  const name = String(info.realName || info.display_name || info.displayName || '').trim()
  return SCHEDULE_OPERATORS.has(name)
}

export const TYPE_PCR = 'PCR转染'
export const TYPE_PLASMID = '质粒转染'
export const TYPE_OPTIONS = [TYPE_PCR, TYPE_PLASMID]
export const TYPE_HINTS = {
  [TYPE_PCR]: '文库构建单细胞孔板的下一步，转染表达后做 PCR 检测',
  [TYPE_PLASMID]: '不经上游，直接转染已有质粒验证结果',
}
/** 列表统计块只用这四项。 */
export const STATUS_OPTIONS = ['待转染', '转染中', '已完成', '已取消']
/** 待出库、已出库、结题只能手选。交接会把状态改成已完成。 */
export const PLASMID_STATUS_OPTIONS = ['待转染', '转染中', '已完成', '待出库', '已出库', '结题', '已取消']
/** PCR 行内下拉。已完成只由交接写入，旧行仍显示原状态。不含检测流程和出库两项。 */
export const PCR_STATUS_OPTIONS = ['待转染', '转染中', '待交接', '结题', '已取消']
/** 表头筛选合集：两种类型加在一起，并留着旧的检测状态，方便旧单还能筛到。行内下拉仍按类型分开。 */
export const STATUS_FIELD_OPTIONS = [
  '待转染',
  '转染中',
  '待交接',
  '待检测',
  '检测中',
  '检测完成',
  '已送测',
  '已完成',
  '待出库',
  '已出库',
  '结题',
  '已取消',
]
export const STATUS_DONE = '已完成'
export const STATUS_CONCLUDED = '结题'

export function statusOptionsFor(type) {
  return type === TYPE_PCR ? PCR_STATUS_OPTIONS : PLASMID_STATUS_OPTIONS
}
export const SUPPLY_MODE_OPTIONS = ['合成到货', '内部转染', '改亚型']
export const TARGET_TYPE_OPTIONS = [
  '分泌型',
  'I型跨膜',
  'II型跨膜',
  'III型跨膜',
  'IV型跨膜',
  '单次跨膜',
  '多次穿膜',
  'GPI锚定',
  '细胞膜蛋白',
  '外周膜蛋白',
  '脂锚定蛋白',
  '胞内蛋白',
  '其他',
]
/** 交接到合成与验证后不能再改的字段，和后端 HANDOFF_LOCKED_FIELDS 一致。 */
export const HANDOFF_LOCKED_KEYS = ['transfection_type', 'status', 'transfected_on', 'finished_on']

export function statusTone(status) {
  if (status === '已完成' || status === '检测完成' || status === '结题') return 'success'
  if (status === '已取消') return 'danger'
  if (status === '转染中' || status === '检测中') return 'primary'
  if (status === '待交接' || status === '待检测' || status === '已送测' || status === '待出库') return 'warning'
  return 'info'
}

const recent = (top) => ({ type: 'text', values: 'recent', ...(top ? { top } : {}) })
const allValues = (type, top) => ({ type, values: 'all', ...(top ? { top } : {}) })
const dateField = (label, range) => ({
  label,
  type: 'date',
  header: allValues('date', range ? { range } : undefined),
  list: { show: true, minWidth: 130, className: 'date-column-cell', tooltip: false },
  sheet: { minWidth: 130 },
})

export const FIELDS = defineFields({
  transfection_order_id: {
    label: '系统工单号',
    header: recent({ query: 'transfection_order_id', kind: 'codes' }),
    list: { minWidth: 170 },
    sheet: { readonly: true, minWidth: 170 },
  },
  transfection_type: {
    label: '转染类型',
    type: 'select',
    options: TYPE_OPTIONS,
    required: true,
    header: allValues('enum', { query: 'transfection_type' }),
    list: { show: true, minWidth: 110 },
    sheet: { minWidth: 110 },
  },
  source_library_order_id: {
    label: '来源文库工单',
    header: recent({ query: 'source_library_order_id', kind: 'codes' }),
    list: { minWidth: 170 },
    sheet: { readonly: true, minWidth: 170 },
  },
  source_discovery_id: {
    label: '来源发现 ID',
    drawer: { type: 'source-link' },
  },
  project_code: {
    label: '项目编号',
    max: 64,
    header: recent({ query: 'project_code', kind: 'codes' }),
    list: { show: true, minWidth: 130 },
    sheet: { minWidth: 120 },
  },
  study_type: {
    label: '课题类型',
    type: 'select',
    options: [...WORKBENCH_STUDY_TYPE_OPTIONS],
    max: 64,
    header: allValues('enum', { query: 'study_type', kind: 'contains' }),
    list: { minWidth: 120 },
    sheet: { minWidth: 120 },
  },
  target_name: {
    label: '靶点',
    type: 'target',
    max: 128,
    header: { type: 'text', values: 'all', search: 'target', top: { query: 'target_name' } },
    list: { show: true, minWidth: 150 },
    sheet: { minWidth: 120 },
  },
  target_codes: {
    label: '靶点编号',
    type: 'target_codes',
    header: { type: 'csv', values: 'all' },
    list: { minWidth: 140 },
    sheet: { minWidth: 140 },
  },
  target_type: {
    label: '靶点类型',
    type: 'select',
    options: TARGET_TYPE_OPTIONS,
    allowCreate: true,
    max: 64,
    header: allValues('enum'),
    list: { minWidth: 110 },
    sheet: { minWidth: 110 },
  },
  pm: {
    label: 'PM',
    type: 'user',
    max: 64,
    header: allValues('enum', { query: 'pm', kind: 'contains' }),
    list: { minWidth: 100 },
    sheet: { minWidth: 100 },
  },
  mouse_strain: {
    label: '小鼠品系',
    type: 'tags',
    options: [...SERUM_MOUSE_STRAIN_OPTIONS],
    max: 128,
    header: allValues('csv', { query: 'mouse_strain' }),
    list: { minWidth: 110 },
    sheet: { minWidth: 120 },
  },
  source_order_no: {
    label: '原订单编号',
    max: 64,
    header: recent(),
    list: { minWidth: 150 },
    sheet: { minWidth: 150 },
  },
  synthesis_code: {
    label: '送测转码',
    max: 64,
    header: recent(),
    list: { show: true, minWidth: 140 },
    sheet: { minWidth: 140 },
    drawer: { wide: true },
  },
  batch_label: {
    label: '工单批次',
    max: 255,
    header: recent(),
    list: { minWidth: 160 },
    sheet: { minWidth: 160 },
    drawer: { wide: true },
  },
  order_sender: {
    label: '下单人',
    type: 'user',
    max: 128,
    header: allValues('enum'),
    list: { minWidth: 100 },
    sheet: { minWidth: 110 },
  },
  synthetic_count: {
    label: '合成个数',
    type: 'int',
    header: { type: 'number', values: 'all' },
    list: { minWidth: 96, align: 'center' },
    sheet: { minWidth: 96, align: 'center' },
  },
  synthetic_date: {
    label: '合成日期',
    type: 'date',
    header: allValues('date'),
    list: { minWidth: 130, className: 'date-column-cell', tooltip: false },
    sheet: { minWidth: 130 },
  },
  arrival_date: {
    label: '发货日期',
    type: 'date',
    header: allValues('date'),
    list: { minWidth: 130, className: 'date-column-cell', tooltip: false },
    sheet: { minWidth: 130 },
  },
  supply_mode: {
    label: '供应方式',
    type: 'select',
    options: SUPPLY_MODE_OPTIONS,
    required: true,
    header: allValues('enum'),
    list: { minWidth: 100 },
    sheet: { minWidth: 100 },
  },
  plate_nos: {
    label: '板号',
    header: allValues('csv'),
    list: { minWidth: 150, keepLineBreaks: true, format: plateNumbersText },
    sheet: { minWidth: 150 },
    drawer: { type: 'plate-list', wide: true },
  },
  protein_count: {
    label: '蛋白数',
    type: 'int',
    list: { show: true, minWidth: 90, align: 'center' },
    sheet: { readonly: true, minWidth: 90, align: 'center', lockHint: '蛋白清单在详情里导入' },
  },
  status: {
    label: '状态',
    type: 'select',
    options: STATUS_FIELD_OPTIONS,
    required: true,
    header: allValues('enum', { query: 'status' }),
    list: { show: true, minWidth: 110, className: 'status-column-cell', tooltip: false },
    sheet: { minWidth: 110 },
  },
  priority: PRIORITY_FIELD,
  owner: {
    label: '负责人',
    type: 'user',
    max: 64,
    header: allValues('enum', { query: 'owner' }),
    list: { show: true, minWidth: 100 },
    sheet: { minWidth: 110 },
  },
  instrument_on: {
    label: '上机日期',
    type: 'date',
    list: { show: true, minWidth: 130, className: 'date-column-cell' },
    sheet: { readonly: true, minWidth: 130, lockHint: '上机日期从文库构建带入，不能修改' },
  },
  transfected_on: dateField('转染日期', 'transfectedRange'),
  finished_on: dateField('完成日期', 'finishedRange'),
  synthesis_order_id: {
    label: '合成与验证单',
    list: { minWidth: 170 },
    sheet: { readonly: true, minWidth: 170, lockHint: '交接到合成与验证后自动带出' },
  },
  remark: {
    label: '备注',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search', top: { query: 'remark', kind: 'contains' } },
    list: { minWidth: 180 },
    sheet: { minWidth: 180 },
    drawer: { wide: true },
  },
  detection_remark: {
    label: '检测备注',
    type: 'textarea',
    max: 1000,
    drawer: { wide: true },
  },
})

export const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)

export const ORDER_EDITOR_SECTIONS = editorSections(FIELDS, [
  {
    title: '工单安排',
    queue: true,
    fields: ['status', 'priority', 'owner', 'instrument_on', 'source_discovery_id', 'transfected_on', 'finished_on', 'remark', 'detection_remark'],
  },
  {
    title: '基本信息',
    fields: [
      'transfection_type',
      'source_library_order_id',
      'project_code',
      'study_type',
      'pm',
      'mouse_strain',
      TARGET_DRAWER_FIELD,
      'target_codes',
      'target_type',
      'plate_nos',
    ],
  },
  {
    title: '合成与交接信息',
    fields: [
      'source_order_no',
      'synthesis_code',
      'order_sender',
      'synthetic_count',
      'synthetic_date',
      'arrival_date',
      'supply_mode',
      'batch_label',
    ],
  },
])

export const SHEET_COLUMNS = sheetColumns(FIELDS, [
  'transfection_order_id',
  'source_library_order_id',
  'project_code',
  'target_name',
  'priority',
  'target_codes',
  'target_type',
  'study_type',
  'pm',
  'mouse_strain',
  'source_order_no',
  'synthesis_code',
  'batch_label',
  'order_sender',
  'transfection_type',
  'supply_mode',
  'plate_nos',
  'protein_count',
  'synthetic_count',
  'synthetic_date',
  'arrival_date',
  'owner',
  'status',
  'instrument_on',
  'transfected_on',
  'finished_on',
  'synthesis_order_id',
  'remark',
])
export const SHEET_COLUMN_ORDER = createColumnOrder('transfectionSheetColumnOrder.v1', SHEET_COLUMNS, {
  placeAfter: PRIORITY_PLACE_AFTER,
})

export const WORKBENCH_COLUMNS = workbenchColumns(FIELDS, [
  'project_code',
  'target_name',
  'priority',
  'synthesis_code',
  'source_order_no',
  'transfection_type',
  'protein_count',
  'owner',
  'status',
  'instrument_on',
  'transfected_on',
  'finished_on',
  'mouse_strain',
  'pm',
  'order_sender',
  'batch_label',
  'target_type',
  'synthetic_count',
  'synthetic_date',
  'arrival_date',
  'supply_mode',
  'study_type',
  'target_codes',
  'source_library_order_id',
  'plate_nos',
  'transfection_order_id',
  'synthesis_order_id',
  'remark',
])
