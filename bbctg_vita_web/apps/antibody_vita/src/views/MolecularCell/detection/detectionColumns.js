import { createColumnOrder } from '#/components/workbench/columnOrder'
import {
  defineFields,
  editorSections,
  headerMenuColumns,
  sheetColumns,
  workbenchColumns,
} from '#/components/workbench/fieldSchema'
import { canHold, canManageModule, canReviewAsHolder } from '#/utils/molecularManage'

export const DETECTION_VIEW_PREFS_KEY = 'detectionSynthesisWorkbench.v1'
const DETECTION_STATUS_EDIT = 'molecular.detection_synthesis.status_edit'
const DETECTION_HANDOFF = 'molecular.detection_synthesis.handoff'
const DETECTION_MANAGE = 'molecular.detection_synthesis.manage'

// 检测单手选这三档。检测与合成的结题、送测中、可合成、已合成、已完成由按钮、日期和测序文件带出。
export const MANUAL_PROGRESS_OPTIONS = ['待检测', '检测中', '检测完成']
export const DISPLAY_STATUS_OPTIONS = ['待检测', '检测中', '结题', '检测完成', '送测中', '可合成', '已合成', '已完成']
export const PROGRESS_OPTIONS = MANUAL_PROGRESS_OPTIONS
export const SCREEN_PROGRESS_OPTIONS = MANUAL_PROGRESS_OPTIONS

export function isDetectionScreenOperator(userInfo) {
  return canReviewAsHolder(userInfo, DETECTION_STATUS_EDIT)
}

export function isDetectionListHandoff(userInfo) {
  return canHold(userInfo, DETECTION_HANDOFF, DETECTION_MANAGE)
}

export function isDetectionListDelete(userInfo) {
  return canManageModule(userInfo, DETECTION_MANAGE)
}

export function displayedStatus(row) {
  const shown = String(row?.display_status || '').trim()
  if (DISPLAY_STATUS_OPTIONS.includes(shown)) return shown
  if (String(row?.status || '').trim() === '已合成' || String(row?.synthesis_order_id || '').trim()) return '已完成'
  if (String(row?.source_status || '').trim() === '检测完成' || String(row?.conclusion || '').trim() === '检测完成') {
    return '检测完成'
  }
  const progress = String(row?.source_status || '').trim()
  if (progress === '已送测') return '送测中'
  if (progress === '可合成') return '可合成'
  return progress === '检测中' ? '检测中' : '待检测'
}

function screenLocked(row) {
  const status = String(row?.status || '').trim()
  return ['结题', '已结题', '已合成'].includes(status)
    || Boolean(String(row?.synthesis_order_id || '').trim())
    || String(row?.conclusion || '').trim() === '检测完成'
}

export function screenStatus(row) {
  if (screenLocked(row)) return '检测完成'
  const stored = String(row?.screen_status || '').trim()
  if (SCREEN_PROGRESS_OPTIONS.includes(stored)) return stored
  const progress = String(row?.source_status || '').trim()
  if (progress === '检测中' || progress === '检测完成') return progress
  if (['已送测', '可合成', '已合成', '已完成'].includes(progress)) return '检测完成'
  return '待检测'
}

export function canEditDisplayedStatus(row, permissions) {
  if (!permissions?.canEditStatus || screenLocked(row)) return false
  const shown = displayedStatus(row)
  return shown === '待检测' || shown === '检测中' || shown === '检测完成'
}

export const EDITABLE_KEYS = ['source_status', 'species', 'synthesis_subtype', 'project_abbr', 'remark', 'sequence_analyst']
export const DATE_STAMP_KEYS = ['test_sent_on', 'synthesis_on']

export function canEditDetectionField(key, permissions) {
  if (!EDITABLE_KEYS.includes(key)) return false
  if (key === 'remark') return permissions.canManage
  if (key === 'source_status') return permissions.canEditStatus
  return permissions.canEdit
}

export function progressTone(status) {
  if (status === '检测中' || status === '送测中') return 'primary'
  if (status === '待检测' || status === '已合成') return 'warning'
  if (status === '结题' || status === '检测完成' || status === '可合成' || status === '已完成') return 'success'
  return 'info'
}

export function detectionText(value) {
  if (Array.isArray(value)) return value.join('、') || '—'
  return value == null || value === '' ? '—' : value
}

const COLUMN_KEYS = [
  'detection_order_id',
  'project_code',
  'target_name',
  'source_status',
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
  'result_excel',
]

const readonly = (hint, width) => ({ readonly: true, minWidth: width, lockHint: hint })

export const FIELDS = defineFields({
  detection_order_id: {
    label: '检测单号',
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 164 },
    sheet: readonly('检测单号不能改', 164),
  },
  project_code: {
    label: '项目编号',
    header: { type: 'text', values: 'recent', top: { query: 'project_code', kind: 'codes', viaHeader: true } },
    list: { show: true, minWidth: 132 },
    sheet: readonly('项目编号不能改', 132),
  },
  target_name: {
    label: '靶点',
    header: { type: 'text', values: 'all', top: { query: 'target_name', kind: 'contains', viaHeader: true } },
    list: { show: true, minWidth: 140 },
    sheet: readonly('靶点不能在表格里改', 140),
  },
  source_status: {
    label: '状态',
    header: { type: 'enum', values: 'all' },
    type: 'select',
    options: MANUAL_PROGRESS_OPTIONS,
    required: true,
    list: { show: true, width: 112, tooltip: false },
    sheet: { width: 112 },
  },
  pm: {
    label: 'PM',
    header: { type: 'text', values: 'all', top: { query: 'pm', viaHeader: true } },
    list: { show: true, width: 92 },
    sheet: readonly('PM 不能在这里改', 92),
  },
  mouse_strain: {
    label: '鼠型',
    header: { type: 'text', values: 'all' },
    list: { show: true, width: 104 },
    sheet: readonly('鼠型不能在这里改', 104),
  },
  plate_nos: {
    label: '板号',
    header: { type: 'csv', values: 'all' },
    list: { show: true, minWidth: 136 },
    sheet: readonly('板号不能在表格里改', 140),
  },
  source_discovery_id: {
    label: '来源发现 ID',
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 160, tooltip: false },
    sheet: readonly('来源发现 ID 不能在这里改', 160),
  },
  species: {
    label: '种属',
    header: { type: 'text', values: 'all' },
    max: 64,
    list: { show: true, width: 92 },
    sheet: { width: 92 },
  },
  synthesis_subtype: {
    label: '合成亚型',
    header: { type: 'text', values: 'all' },
    max: 64,
    list: { show: true, minWidth: 116 },
    sheet: { minWidth: 116 },
  },
  project_abbr: {
    label: '项目缩写',
    header: { type: 'text', values: 'recent' },
    max: 64,
    list: { show: true, minWidth: 116 },
    sheet: { minWidth: 116 },
  },
  test_sent_on: {
    label: '送测日期',
    header: { type: 'date', values: 'all' },
    type: 'date',
    list: { show: true, width: 164, tooltip: false },
    sheet: readonly('点开始写成当天', 164),
  },
  synthesis_on: {
    label: '合成日期',
    header: { type: 'date', values: 'all' },
    type: 'date',
    list: { show: true, width: 164, tooltip: false },
    sheet: readonly('点开始写成当天', 164),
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
    list: { show: true, minWidth: 116 },
    sheet: { minWidth: 116 },
  },
  result_excel: {
    label: '检测结果excel',
    list: { show: true, minWidth: 168, tooltip: false },
    sheet: readonly('检测结果excel不能改', 168),
  },
})

// 列序键不换。旧缓存没有序列分析人时贴在备注右边。
export const PLACE_MISSING_AFTER = Object.freeze({
  sequence_analyst: 'remark',
  source_status: 'target_name',
  result_excel: 'sequence_analyst',
})

export const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)
export const SHEET_COLUMNS = sheetColumns(FIELDS, COLUMN_KEYS)
export const SHEET_COLUMN_ORDER = createColumnOrder('detectionSynthesisSheet.v1', SHEET_COLUMNS, {
  pinFirstKey: 'detection_order_id',
  placeMissingAfter: PLACE_MISSING_AFTER,
})
// 工作台和 Excel 都是这一列状态，不再另放结题列。
export const WORKBENCH_COLUMNS = workbenchColumns(FIELDS, COLUMN_KEYS)

// 有结题、交接或删除时加宽操作列，其他人只保留「详情」。
export function detectionTableLayout(showActions) {
  return {
    columns: showActions ? WORKBENCH_COLUMNS : WORKBENCH_COLUMNS.map((column) => (
      column.key === 'actions' ? { ...column, width: 88 } : column
    )),
    sheetActionsWidth: showActions ? 312 : 88,
  }
}

export function detectionOrderTitle(row, fallback = '检测与合成') {
  return String(row?.detection_order_id || '').trim() || fallback
}

export function detectionOrderMeta(row, title = '') {
  if (!row) return ''
  const seen = new Set(title ? [String(title).trim()] : [])
  return [row.status, row.conclusion, row.synthesis_order_id]
    .map((item) => String(item ?? '').trim())
    .filter((item) => {
      if (!item || seen.has(item)) return false
      seen.add(item)
      return true
    })
    .join(' · ')
}

export function productDrawerTitle(row) {
  return String(row?.detection_order_id || '').trim() || '产物实验详情'
}

export function productDrawerMeta(row) {
  if (!row) return ''
  return productDrawerTitle(row) === '产物实验详情' ? '' : '产物实验详情'
}

export const DETECTION_DRAWER_SECTIONS = editorSections(FIELDS, [
  {
    title: '来源',
    fields: [
      { key: 'source_transfection_order_id', label: '转染单号' },
      'project_code',
      { key: 'target_name', wide: true },
      { key: 'target_codes', label: '靶点编号', wide: true },
      { key: 'transfection_type', label: '转染类型' },
      { key: 'instrument_on', label: '上机日期' },
      'source_status',
      'pm',
      'mouse_strain',
      { key: 'plate_nos', wide: true },
      { key: 'source_discovery_id', wide: true },
    ],
  },
])

// 只给检测与合成列表侧栏。整屏详情不带这一组。
const LIST_HAND_FILL_SECTION = editorSections(FIELDS, [
  {
    title: '手填',
    fields: [
      'species',
      'synthesis_subtype',
      'project_abbr',
      { key: 'remark', wide: true },
      'sequence_analyst',
      'test_sent_on',
      'synthesis_on',
    ],
  },
])

export function detectionListSections() {
  return [...DETECTION_DRAWER_SECTIONS, ...LIST_HAND_FILL_SECTION]
}

// 整屏来源：转染单号独占一行，其余按顺序流式折行。不放进度，也不带手填。
// 列表侧栏用 detectionListSections，进度留在来源分组，手填另成一组。
const ORDER_SOURCE_FLOW_KEYS = [
  'project_code',
  'target_name',
  'target_codes',
  'transfection_type',
  'instrument_on',
  'pm',
  'mouse_strain',
  'plate_nos',
  'source_discovery_id',
]

export function detectionOrderSections() {
  return DETECTION_DRAWER_SECTIONS.map((section) => {
    if (section.title !== '来源') return section
    const byKey = new Map(section.fields.map((field) => [field.key, field]))
    const transfection = byKey.get('source_transfection_order_id')
    return {
      ...section,
      fields: [
        { ...transfection, wide: true },
        ...ORDER_SOURCE_FLOW_KEYS.map((key) => {
          const field = { ...byKey.get(key) }
          delete field.wide
          return field
        }),
      ],
    }
  })
}
