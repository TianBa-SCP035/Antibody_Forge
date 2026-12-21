import { createColumnOrder } from '#/components/workbench/columnOrder'
import {
  defineFields,
  editorSections,
  headerMenuColumns,
  sheetColumns,
  TARGET_DRAWER_FIELD,
  workbenchColumns,
} from '#/components/workbench/fieldSchema'
import { SERUM_MOUSE_STRAIN_OPTIONS } from '#/utils/serumMouseOptions'
import { WORKBENCH_STUDY_TYPE_OPTIONS } from '#/utils/workbenchStudyTypes'

export const NGS_VIEW_PREFS_KEY = 'ngsWorkbench.v1'

export const SAMPLE_LIBRARIES = ['Nano', 'Lite', '达普库', '噬菌体库', '测序库', '外周血库', '研发库', '外来带样']
export const NANO_LITE_LIBRARIES = ['Nano', 'Lite']
export const ALIAS_TO_REAL = {
  library_location_dup: 'library_location',
  instrument_no_dup: 'instrument_no',
  sequencing_date_dup: 'sequencing_date',
}

export function realFieldKey(key) {
  return ALIAS_TO_REAL[key] || key
}

export function aliasKeysOf(key) {
  const real = realFieldKey(key)
  return [real, ...Object.keys(ALIAS_TO_REAL).filter((alias) => ALIAS_TO_REAL[alias] === real)]
}

export function syncAliasFields(row) {
  if (!row) return row
  Object.entries(ALIAS_TO_REAL).forEach(([alias, real]) => {
    row[alias] = row[real]
  })
  return row
}
export const PROJECT_LEVELS = ['公司内部研发', '客户关注', '客户付钱', 'PCC过会', '数据包', '公司重点']
export const STATUS_OPTIONS = ['待上机', '已上机', '待生信', '已送合成', '已完成', '已取消']
const BEFORE_HANDOFF = STATUS_OPTIONS.filter(status => status !== '已送合成')
const AFTER_HANDOFF = ['已完成', '已取消']

export function editableStatuses(row) {
  return row?.synthesis_order_id ? AFTER_HANDOFF : BEFORE_HANDOFF
}
export const HANDOFF_LOCKED_KEYS = [
  'sample_library',
  'synthesis_code',
  'target_name',
  'target_codes',
  'mouse_strain',
  'pm',
  'project_code',
  'study_type',
]

export function statusTone(status) {
  if (status === '已完成' || status === '已送合成') return 'success'
  if (status === '已取消') return 'danger'
  if (status === '待生信') return 'warning'
  if (status === '已上机') return 'primary'
  return 'info'
}

const recent = (top) => ({ type: 'text', values: 'recent', ...(top ? { top } : {}) })
const allValues = (type, top) => ({ type, values: 'all', ...(top ? { top } : {}) })
const dateField = (label, range) => ({
  label,
  type: 'date',
  header: allValues('date', range ? { range } : undefined),
  list: { minWidth: 130, className: 'date-column-cell', tooltip: false },
  sheet: { minWidth: 130 },
})
const textField = (label, extra = {}) => ({
  label,
  max: extra.max || 64,
  header: extra.header || recent(),
  list: { minWidth: extra.minWidth || 120 },
  sheet: { minWidth: extra.minWidth || 120 },
  ...(extra.drawer ? { drawer: extra.drawer } : {}),
})

export const FIELDS = defineFields({
  ngs_run_id: {
    label: '测序单号',
    header: recent({ query: 'ngs_run_id', kind: 'codes' }),
    list: { minWidth: 170 },
    sheet: { readonly: true, minWidth: 170 },
  },
  sample_library: {
    label: '样品库',
    type: 'select',
    options: SAMPLE_LIBRARIES,
    required: true,
    header: allValues('enum', { query: 'sample_library' }),
    list: { show: true, minWidth: 100 },
    sheet: { minWidth: 100 },
  },
  status: {
    label: '状态',
    type: 'select',
    options: STATUS_OPTIONS,
    required: true,
    header: allValues('enum', { query: 'status' }),
    list: { show: true, minWidth: 110, className: 'status-column-cell', tooltip: false },
    sheet: { minWidth: 110 },
  },
  source_library_order_id: {
    label: '来源文库工单',
    header: recent({ query: 'source_library_order_id', kind: 'codes' }),
    list: { minWidth: 170 },
    sheet: { readonly: true, minWidth: 170 },
  },
  library_code: {
    label: '建库编号',
    max: 64,
    header: recent({ query: 'library_code', kind: 'codes' }),
    list: { show: true, minWidth: 140 },
    sheet: { minWidth: 140 },
  },
  screening_library_code: {
    label: '筛选库建库编号',
    max: 64,
    header: recent({ query: 'screening_library_code', kind: 'codes' }),
    list: { minWidth: 150 },
    sheet: { minWidth: 150 },
  },
  harvest_date: {
    ...dateField('剖鼠日期'),
    header: undefined,
    sheet: { readonly: true, minWidth: 130 },
  },
  fridge_location: {
    label: '库存位置',
    max: 64,
    list: { minWidth: 120 },
    sheet: { readonly: true, minWidth: 120, lockHint: '从来源文库库位置带出' },
  },
  row_uid: {
    label: '行唯一标识列',
    list: { minWidth: 140 },
    sheet: { readonly: true, minWidth: 140 },
  },
  group_name: {
    label: '分组名',
    max: 1000,
    header: recent({ query: 'group_name' }),
    list: { show: true, minWidth: 120 },
    sheet: { readonly: true, minWidth: 120, lockHint: '交接时从文库分组带出' },
  },
  project_code: {
    label: '项目编号',
    max: 64,
    header: recent({ query: 'project_code', kind: 'codes' }),
    list: { minWidth: 130 },
    sheet: { minWidth: 120 },
  },
  project_level: {
    label: '项目级别',
    type: 'select',
    options: PROJECT_LEVELS,
    max: 64,
    header: allValues('enum', { query: 'project_level' }),
    list: { minWidth: 120 },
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
    list: { show: true, minWidth: 140 },
    sheet: { minWidth: 120 },
  },
  target_codes: { label: '靶点编号', type: 'target_codes', list: { minWidth: 140 }, sheet: { minWidth: 140 } },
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
  antigen_tag: textField('标签形式', { minWidth: 100 }),
  immunogen: {
    label: '具体免疫原',
    type: 'textarea',
    max: 1000,
    list: { minWidth: 160 },
    sheet: { minWidth: 160 },
    drawer: { wide: true },
  },
  cell_count: textField('细胞数量', { minWidth: 100 }),
  library_checked: textField('建库测序核对', { max: 128, minWidth: 140 }),
  sequencing_library_checked: textField('测序库核对', { max: 128, minWidth: 140 }),
  load_note: {
    label: '上库备注',
    type: 'textarea',
    max: 255,
    list: { minWidth: 160 },
    sheet: { minWidth: 160 },
    drawer: { wide: true },
  },
  library_instrument_on: dateField('建库上机日期'),
  sequencing_date: {
    ...dateField('测序上机日期', 'sequencingRange'),
    list: { show: true, minWidth: 140, className: 'date-column-cell', tooltip: false },
  },
  instrument_no: {
    ...textField('仪器号', { header: recent({ query: 'instrument_no', kind: 'codes' }) }),
    list: { show: true, minWidth: 100 },
  },
  dissociation_buffer: textField('解离液', { max: 255, minWidth: 140 }),
  screening_antigen: {
    label: '筛选抗原',
    type: 'textarea',
    max: 1000,
    list: { minWidth: 160 },
    sheet: { minWidth: 160 },
    drawer: { wide: true },
  },
  batch_name: textField('批次号', { max: 128, minWidth: 120 }),
  synthesis_code: {
    label: '送合成转码',
    max: 64,
    header: recent({ query: 'synthesis_code', kind: 'codes' }),
    list: { show: true, minWidth: 150 },
    sheet: { minWidth: 150 },
  },
  synthesis_order_id: {
    label: '合成与验证单',
    list: { minWidth: 170 },
    sheet: { readonly: true, minWidth: 170, lockHint: '送合成后自动带出' },
  },
  rna_location: textField('RNA冻存位置', { max: 255, minWidth: 140 }),
  cdna_location: textField('cDNA冻存位置', { max: 255, minWidth: 140 }),
  library_location: textField('库冻存位置', { max: 255, minWidth: 140 }),
  sample_source: textField('样品来源', { max: 32, minWidth: 120 }),
  screening_goal: {
    label: '筛选目标',
    type: 'textarea',
    max: 1000,
    list: { minWidth: 160 },
    sheet: { minWidth: 160 },
    drawer: { wide: true },
  },
  fragment_size: textField('片段大小', { max: 32, minWidth: 100 }),
  barcode: textField('barcode', { minWidth: 120 }),
  i7_name: textField('i7 名称', { max: 128, minWidth: 120 }),
  i7_sequence: textField('i7 序列', { max: 64, minWidth: 120 }),
  i5_name: textField('i5 名称', { max: 128, minWidth: 120 }),
  i5_sequence: textField('i5 序列', { max: 64, minWidth: 120 }),
  library_location_dup: { ...textField('库冻存位置', { max: 255, minWidth: 140 }), header: undefined },
  instrument_no_dup: {
    ...textField('仪器号'),
    header: undefined,
    list: { minWidth: 100 },
  },
  sequencing_date_dup: {
    ...dateField('测序日期'),
    header: undefined,
    list: { minWidth: 140, className: 'date-column-cell', tooltip: false },
  },
  sequenced: textField('是否已测序', { max: 16, minWidth: 110 }),
  owner: {
    label: '负责人',
    type: 'user',
    max: 64,
    header: allValues('enum', { query: 'owner' }),
    list: { show: true, minWidth: 100 },
    sheet: { minWidth: 100 },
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
})

export const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)

export const EDITOR_SECTIONS = editorSections(FIELDS, [
  {
    title: '上机',
    fields: ['status', 'owner', 'sequencing_date', 'instrument_no', 'dissociation_buffer', 'library_checked', 'load_note', 'remark'],
  },
  {
    title: '样品',
    fields: [
      'sample_library',
      'source_library_order_id',
      'group_name',
      'library_code',
      'screening_library_code',
      'project_code',
      'project_level',
      'study_type',
      'pm',
      'mouse_strain',
      TARGET_DRAWER_FIELD,
      'antigen_tag',
      'immunogen',
      'cell_count',
      'harvest_date',
      'fridge_location',
      'library_instrument_on',
    ],
  },
  {
    title: '筛选与送合成',
    fields: [
      'sequencing_library_checked',
      'screening_antigen',
      'batch_name',
      'synthesis_code',
      'synthesis_order_id',
      'rna_location',
      'cdna_location',
      'library_location',
    ],
  },
  {
    title: '噬菌体',
    fields: [
      'sample_source',
      'screening_goal',
      'fragment_size',
      'barcode',
      'i7_name',
      'i7_sequence',
      'i5_name',
      'i5_sequence',
      'sequenced',
    ],
  },
])

const SHEET_KEYS = [
  'ngs_run_id',
  'sample_library',
  'library_code',
  'group_name',
  'target_name',
  'target_codes',
  'project_code',
  'project_level',
  'mouse_strain',
  'pm',
  'sequencing_date',
  'instrument_no',
  'synthesis_code',
  'synthesis_order_id',
  'status',
  'owner',
  'screening_antigen',
  'remark',
]

export const SHEET_COLUMNS = sheetColumns(FIELDS, SHEET_KEYS)
export const SHEET_COLUMN_ORDER = createColumnOrder('ngsSheetColumnOrder.v1', SHEET_COLUMNS)

export const WORKBENCH_COLUMNS = workbenchColumns(FIELDS, [
  'library_code',
  'group_name',
  'target_name',
  'sample_library',
  'sequencing_date',
  'instrument_no',
  'synthesis_code',
  'owner',
  'status',
  'project_code',
  'project_level',
  'mouse_strain',
  'pm',
  'study_type',
  'target_codes',
  'source_library_order_id',
  'ngs_run_id',
  'synthesis_order_id',
  'batch_name',
  'screening_antigen',
  'remark',
])

const NANO_LITE_HEADERS = [
  ['target_name', '靶点'],
  ['project_level', '项目级别'],
  ['harvest_date', '剖鼠日期'],
  ['mouse_strain', '鼠型'],
  ['antigen_tag', '抗原标签'],
  ['immunogen', '免疫抗原'],
  ['cell_count', '细胞数量'],
  ['library_code', '建库编号'],
  ['library_checked', '筛选库核对'],
  ['sequencing_date', '测序上机日期'],
  ['instrument_no', '仪器号'],
  ['load_note', '上库备注'],
  ['dissociation_buffer', '解离液'],
  ['screening_antigen', '筛选抗原'],
  ['batch_name', '下机批号'],
  ['synthesis_code', '送合成转码'],
  ['rna_location', 'RNA冻存位置'],
  ['cdna_location', 'CDNA冻存位置'],
  ['library_location', '库冻存位置'],
  ['project_code', '项目编号'],
  ['row_uid', '行唯一标识列'],
  ['status', '状态'],
]

const OTHER_LIBRARY_HEADERS = [
  ['target_name', '靶点'],
  ['project_level', '项目级别'],
  ['harvest_date', '剖鼠日期'],
  ['mouse_strain', '鼠型'],
  ['sample_source', '样品来源'],
  ['library_code', '建库编号'],
  ['sequencing_library_checked', '测序库核对'],
  ['fragment_size', '大小bp'],
  ['fridge_location', '库存位置'],
  ['i7_name', 'i7 名称'],
  ['i7_sequence', 'i7 序列'],
  ['i5_name', 'i5 名称'],
  ['i5_sequence', 'i5 序列'],
  ['sequencing_date', '测序上机日期'],
  ['instrument_no', '仪器号'],
  ['rna_location', 'RNA冻存位置'],
  ['cdna_location', 'CDNA冻存位置'],
  ['library_location', '库冻存位置'],
  ['project_code', '项目编号'],
  ['screening_library_code', '筛选库建库编号'],
  ['library_checked', '筛选库核对'],
  ['library_location_dup', '库冻存位置'],
  ['screening_antigen', '筛选抗原'],
  ['sequencing_date_dup', '测序日期'],
  ['instrument_no_dup', '仪器号'],
  ['status', '状态'],
]

function libraryHeaders(library) {
  if (NANO_LITE_LIBRARIES.includes(library)) return NANO_LITE_HEADERS
  if (SAMPLE_LIBRARIES.includes(library)) return OTHER_LIBRARY_HEADERS
  return null
}

function labeledListColumn(key, label) {
  const [column] = workbenchColumns(FIELDS, [key])
  return { ...column, label, defaultVisible: true }
}

function labeledSheetColumn(key, label) {
  const [column] = sheetColumns(FIELDS, [key])
  return { ...column, label }
}

export function workbenchColumnsForLibrary(library) {
  const headers = libraryHeaders(library)
  if (!headers) return WORKBENCH_COLUMNS
  return [...headers.map(([key, label]) => labeledListColumn(key, label)), workbenchColumns(FIELDS, []).at(-1)]
}

export function sheetColumnsForLibrary(library) {
  const headers = libraryHeaders(library)
  if (!headers) return SHEET_COLUMNS
  return [
    labeledSheetColumn('ngs_run_id', '测序单号'),
    ...headers.map(([key, label]) => labeledSheetColumn(key, label)),
  ]
}

const ALL_SHEET_COLUMNS = (() => {
  const seen = new Set()
  const columns = []
  const push = (column) => {
    if (!column?.key || seen.has(column.key)) return
    seen.add(column.key)
    columns.push(column)
  }
  SHEET_COLUMNS.forEach(push)
  NANO_LITE_HEADERS.forEach(([key, label]) => push(labeledSheetColumn(key, label)))
  OTHER_LIBRARY_HEADERS.forEach(([key, label]) => push(labeledSheetColumn(key, label)))
  return columns
})()

export { ALL_SHEET_COLUMNS }
export const SHEET_PASTE_ALIASES = {
  鼠型: 'mouse_strain',
  抗原标签: 'antigen_tag',
  免疫抗原: 'immunogen',
  筛选库核对: 'library_checked',
  下机批号: 'batch_name',
  大小bp: 'fragment_size',
  测序日期: 'sequencing_date_dup',
  CDNA冻存位置: 'cdna_location',
}
const SHEET_COLUMN_ORDERS = new Map()

/** 每种样品库单独记 Excel 列序和列宽。没点卡、看全部时仍用原来的总列序。 */
export function sheetColumnOrderForLibrary(library) {
  if (!SAMPLE_LIBRARIES.includes(library)) return SHEET_COLUMN_ORDER
  if (!SHEET_COLUMN_ORDERS.has(library)) {
    SHEET_COLUMN_ORDERS.set(
      library,
      createColumnOrder(`ngsSheetColumnOrder.v2.${library}`, sheetColumnsForLibrary(library)),
    )
  }
  return SHEET_COLUMN_ORDERS.get(library)
}
