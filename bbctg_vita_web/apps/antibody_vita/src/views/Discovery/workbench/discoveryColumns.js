import { createColumnOrder } from '#/components/workbench/columnOrder'
import {
  defineFields,
  editorSections,
  headerMenuColumns,
  PRIORITY_FIELD,
  sheetColumns,
  SORT_FIELD,
  TARGET_DRAWER_FIELD,
  workbenchColumns,
} from '#/components/workbench/fieldSchema'
import { SERUM_MOUSE_STRAIN_CATEGORY_OPTIONS, SERUM_MOUSE_STRAIN_OPTIONS } from '#/utils/serumMouseOptions'
import { WORKBENCH_STUDY_TYPE_OPTIONS } from '#/utils/workbenchStudyTypes'

export const PLAN_STATUS_OPTIONS = ['规划中', '待冲击', '待剖鼠', '待建库', '待噬菌体', '待测序', '待检测', '检测中', '检测完成', '结题', '已完成', '已取消', '单细胞']
export const SCREENING_METHOD_TONES = Object.freeze({
  达普: 'primary',
  噬菌体: 'warning',
  Beacon: 'success',
  NGS: 'purple',
})

export const FIELDS = defineFields({
  sort_order: SORT_FIELD,
  priority: PRIORITY_FIELD,
  status: {
    label: '状态',
    type: 'multi',
    options: PLAN_STATUS_OPTIONS,
    required: true,
    header: { type: 'csv', values: 'all', top: { query: 'status' } },
    list: { show: true, minWidth: 180, className: 'status-column-cell', tooltip: false },
    sheet: { width: 180 },
  },
  pm: {
    label: 'PM',
    type: 'user',
    max: 64,
    header: { type: 'enum', values: 'all', top: { query: 'pm' } },
    list: { show: true, minWidth: 90 },
    sheet: { width: 90 },
  },
  project_code: {
    label: '项目编号',
    type: 'text',
    max: 64,
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 120 },
    sheet: { minWidth: 120 },
  },
  target_name: {
    label: '靶点名称',
    type: 'target',
    max: 128,
    header: { type: 'text', values: 'all', search: 'target', top: { query: 'target_name' } },
    list: { show: true, minWidth: 100 },
  },
  mouse_strain: {
    label: '小鼠品系',
    type: 'tags',
    options: SERUM_MOUSE_STRAIN_OPTIONS,
    max: 128,
    header: { type: 'csv', values: 'all', top: { query: 'mouse_strain' } },
    list: { show: true, minWidth: 120 },
    sheet: { minWidth: 140 },
  },
  mouse_count: {
    label: '只数',
    type: 'int',
    header: { type: 'number', values: 'all' },
    list: { show: true, minWidth: 80 },
    sheet: { width: 80 },
  },
  screening_methods: {
    label: '筛选方式',
    type: 'multi',
    options: ['达普', '噬菌体', 'Beacon', 'NGS'],
    header: { type: 'csv', values: 'all', top: { query: 'screening_methods' } },
    list: { show: true, minWidth: 150, tooltip: false },
    sheet: { minWidth: 160 },
    drawer: { wide: true },
  },
  screening_antigen: {
    label: '筛选抗原',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search', top: { query: 'screening_antigen', kind: 'contains' } },
    list: { show: true, minWidth: 120 },
    sheet: { minWidth: 140 },
    drawer: { wide: true, nowrap: true },
  },
  prior_screening: {
    label: '既往筛选',
    type: 'textarea',
    max: 2000,
    header: { type: 'text', values: 'search', top: { query: 'prior_screening', kind: 'contains' } },
    list: { show: true, minWidth: 220, tooltip: false, className: 'prior-screening-cell' },
    sheet: { minWidth: 220, readonly: true, wrap: true },
    drawer: { wide: true },
  },
  target_batch_no: {
    label: '靶点批号',
    type: 'textarea',
    max: 128,
    list: { show: true, minWidth: 140, className: 'target-batch-cell' },
    sheet: { minWidth: 140, wrap: true, edit: 'textarea' },
  },
  boost_antigen: {
    label: '冲击免抗原',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search', top: { query: 'boost_antigen', kind: 'contains' } },
    list: { show: true, minWidth: 120 },
    sheet: { minWidth: 140 },
    drawer: { type: 'lines', wide: true },
  },
  harvest_date: {
    label: '剖鼠日期',
    type: 'date',
    header: { type: 'date', values: 'all', top: { range: 'harvestRange' } },
    list: { show: true, minWidth: 135, className: 'date-column-cell', tooltip: false },
    sheet: { width: 120 },
  },
  boost_date: {
    label: '冲击日期',
    type: 'date',
    header: { type: 'date', values: 'all', top: { range: 'boostRange' } },
    list: { show: true, minWidth: 135, className: 'date-column-cell', tooltip: false },
    sheet: { width: 120 },
  },
  remark: {
    label: '备注',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search', top: { query: 'remark', kind: 'contains' } },
    list: { minWidth: 140 },
    sheet: { minWidth: 180 },
    drawer: { wide: true },
  },
  owner: {
    label: '负责人',
    type: 'user',
    max: 64,
    header: { type: 'enum', values: 'all', top: { query: 'owner' } },
    list: { minWidth: 90 },
    sheet: { width: 90 },
  },
  immune_owner: {
    label: '免疫负责人',
    type: 'user',
    max: 64,
    header: { type: 'enum', values: 'all', top: { query: 'immune_owner' } },
    list: { minWidth: 110 },
    sheet: { width: 110 },
  },
  cell_collector: {
    label: '细胞收集人',
    type: 'user',
    max: 64,
    header: { type: 'enum', values: 'all', top: { query: 'cell_collector' } },
    list: { minWidth: 110 },
    sheet: { width: 110 },
  },
  experiment_id: {
    label: '实验号',
    type: 'text',
    max: 64,
    header: { type: 'text', values: 'recent' },
    list: { minWidth: 130 },
    sheet: { minWidth: 130 },
  },
  target_codes: {
    label: '靶点编号',
    type: 'target_codes',
    header: { type: 'csv', values: 'all' },
    list: { minWidth: 140 },
    sheet: { minWidth: 140 },
    drawer: { wide: true },
  },
  study_type: {
    label: '课题类型',
    type: 'select',
    options: WORKBENCH_STUDY_TYPE_OPTIONS,
    header: { type: 'enum', values: 'all', top: { query: 'study_type' } },
    list: { minWidth: 110 },
  },
  mouse_strain_category: {
    label: '归类鼠型',
    type: 'tags',
    options: SERUM_MOUSE_STRAIN_CATEGORY_OPTIONS,
    max: 128,
    header: { type: 'csv', values: 'all', top: { query: 'mouse_strain_category' } },
    list: { minWidth: 100 },
    sheet: { minWidth: 140 },
  },
  cage_position: {
    label: '笼位',
    type: 'text',
    max: 64,
    header: { type: 'text', values: 'recent', top: { query: 'cage_position', kind: 'contains' } },
    list: { minWidth: 100 },
    sheet: { minWidth: 100 },
  },
  mouse_nos: {
    label: '鼠号',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search', top: { query: 'mouse_nos', kind: 'contains' } },
    list: { minWidth: 140 },
    sheet: { minWidth: 180 },
    drawer: { wide: true },
  },
  serum_titer: {
    label: '血清效价',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search' },
    list: { minWidth: 110 },
    sheet: { minWidth: 180 },
    drawer: { sync: true },
  },
  immune_antigen: {
    label: '免疫抗原',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search', top: { query: 'immune_antigen', kind: 'contains' } },
    list: { minWidth: 140 },
    sheet: { minWidth: 140 },
    drawer: { wide: true, nowrap: true },
  },
  boost_cells: {
    label: '冲击免细胞',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search' },
    list: { minWidth: 140 },
    sheet: { minWidth: 140 },
    drawer: { wide: true, nowrap: true },
  },
  positive_cell_count: {
    label: '阳性细胞数',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'recent' },
    // tooltip 关掉才不会套上单行省略号；换行由单元格样式按原文展开。
    list: { show: true, minWidth: 160, tooltip: false, className: 'positive-cell-count-cell' },
    sheet: { minWidth: 110 },
    drawer: { sync: true },
  },
  plate_nos: {
    label: '板号',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search', top: { query: 'plate_nos', kind: 'contains' } },
    list: { show: true, minWidth: 200, tooltip: false, className: 'plate-nos-cell' },
    sheet: { minWidth: 180, wrap: true },
    drawer: { wide: true, nowrap: true },
  },
})

export const WORKBENCH_COLUMNS = workbenchColumns(FIELDS, [
  'sort_order', 'priority', 'status', 'pm', 'project_code', 'target_name', 'mouse_strain', 'mouse_count',
  'screening_methods', 'screening_antigen', 'prior_screening', 'target_batch_no', 'positive_cell_count', 'plate_nos',
  'boost_antigen', 'harvest_date', 'boost_date', 'remark', 'owner',
  'immune_owner', 'cell_collector', 'experiment_id', 'target_codes', 'study_type', 'mouse_strain_category',
  'cage_position', 'mouse_nos', 'serum_titer', 'immune_antigen', 'boost_cells',
])

export const SHEET_COLUMNS = sheetColumns(FIELDS, [
  'sort_order', 'priority', 'target_codes', 'project_code', 'target_name', 'pm', 'study_type', 'mouse_strain',
  'screening_methods', 'harvest_date', 'mouse_count', 'mouse_nos', 'serum_titer', 'immune_antigen', 'boost_date',
  'boost_antigen', 'boost_cells', 'screening_antigen', 'prior_screening', 'target_batch_no', 'positive_cell_count', 'plate_nos', 'owner', 'immune_owner',
  'cell_collector', 'mouse_strain_category', 'cage_position', 'remark', 'experiment_id', 'status',
])

// 详情不展示状态、优先级、负责人、排序。列表和 Excel 仍保留这四列；保存其它字段时请求体不带它们，不会清空。
export const EDITOR_SECTIONS = editorSections(FIELDS, [
  { title: '项目', fields: ['project_code', 'experiment_id', 'pm', 'study_type', TARGET_DRAWER_FIELD, 'target_codes'] },
  { title: '小鼠', fields: ['mouse_strain_category', 'mouse_strain', 'cage_position', 'mouse_count', 'mouse_nos'] },
  {
    title: '筛选',
    fields: ['screening_methods', 'immune_antigen', 'screening_antigen', 'prior_screening', 'serum_titer', 'positive_cell_count', 'target_batch_no', 'plate_nos'],
  },
  {
    title: '日程',
    fields: ['harvest_date', 'boost_date', 'immune_owner', 'cell_collector', 'boost_antigen', 'boost_cells', 'remark'],
  },
])

export const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)

// 本地存储键已发布，不要改值
export const VIEW_PREFS_KEY = 'discoveryWorkbenchViewPrefs.v4'
// 浏览器旧列序没有靶点批号时，插在既往筛选右边；没有阳性细胞数、板号时，挨着靶点批号后面插，不要甩到末尾。
// 列表和 Excel 共用这个对象。已在旧列序里的列不会被挪走。
export const PLACE_MISSING_AFTER = Object.freeze({
  target_batch_no: 'prior_screening',
  positive_cell_count: 'target_batch_no',
  plate_nos: 'positive_cell_count',
})

export const SHEET_COLUMN_ORDER = createColumnOrder(
  'discoveryWorkbenchSheetColumnOrder.v4',
  SHEET_COLUMNS,
  { pinFirstKey: 'sort_order', placeMissingAfter: PLACE_MISSING_AFTER },
)

export const SHEET_HEADER_ALIASES = Object.freeze({
  序号: 'sort_order',
  剖鼠: 'harvest_date',
  剖鼠日: 'harvest_date',
  冲击免: 'boost_date',
  冲击免日: 'boost_date',
  冲击免日期: 'boost_date',
  冲击抗原: 'boost_antigen',
  小鼠只数: 'mouse_count',
  品系: 'mouse_strain',
})

const PLATE_VIEW_SKIP = new Set(['', '/', '板号从1开始'])
const PLATE_DATE_PREFIX = /^[0-9]+-/
const PLATE_TAIL_LETTER = /-([A-Za-z][0-9]+)$/
const PLATE_TAIL_DIGITS = /-([0-9]+)$/
const PLATE_SHORT_TAIL = /^([A-Za-z][0-9]+|[0-9]+)$/

function compactPlateLine(line) {
  return String(line || '').replace(/ /g, '').replace(/，/g, ',').replace(/、/g, ',').replace(/\./g, ',')
}

function splitDatedPlate(token) {
  const date = (String(token).match(PLATE_DATE_PREFIX) || [''])[0]
  const bare = date ? token.slice(date.length) : token
  const tail = bare.match(PLATE_TAIL_LETTER) || bare.match(PLATE_TAIL_DIGITS)
  if (!tail) return null
  const plateTail = tail[1]
  const prefix = bare.slice(0, bare.length - plateTail.length)
  if (!prefix.endsWith('-') || prefix === '-') return null
  return {
    date,
    prefix,
    text: `${date}${prefix}${plateTail}`,
    plate: `${prefix}${plateTail}`,
  }
}

function expandPlateLine(line) {
  const tokens = compactPlateLine(line).split(',').filter(Boolean)
  if (!tokens.length) return []
  const first = splitDatedPlate(tokens[0])
  if (!first) return []
  const blocks = [{ text: first.text, plate: first.plate }]
  for (const token of tokens.slice(1)) {
    if (PLATE_SHORT_TAIL.test(token)) {
      blocks.push({ text: `${first.date}${first.prefix}${token}`, plate: `${first.prefix}${token}` })
      continue
    }
    const next = splitDatedPlate(token)
    if (next) blocks.push({ text: next.text, plate: next.plate })
  }
  return blocks
}

/** 对检测单时把一行里的逗号续号拆开。列表格子不画这些块，只画 plate_nos 原文。 */
export function plateViewBlocks(value) {
  const blocks = []
  for (const raw of String(value ?? '').replace(/\r/g, '').split('\n')) {
    const line = raw.trim()
    if (!line) continue
    if (PLATE_VIEW_SKIP.has(compactPlateLine(line))) {
      blocks.push({ text: line, plate: '' })
      continue
    }
    const expanded = expandPlateLine(line)
    blocks.push(...(expanded.length ? expanded : [{ text: line, plate: '' }]))
  }
  return blocks
}

/** 列表板号格按库里原文显示，换行也按原文，不把续号拆开展开。 */
export function plateCellText(value) {
  if (value == null) return ''
  return String(value)
}

/** 这一格里拿去对检测单的板号，同一块只留一次。没有可对的板号就不出现查看按钮。 */
export function plateViewKeys(value) {
  const keys = []
  const seen = new Set()
  for (const block of plateViewBlocks(value)) {
    if (!block.plate || seen.has(block.plate)) continue
    seen.add(block.plate)
    keys.push(block.plate)
  }
  return keys
}
