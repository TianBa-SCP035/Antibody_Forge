import { createColumnOrder } from '#/components/workbench/columnOrder'
import {
  defineFields,
  editorSections,
  headerMenuColumns,
  sheetColumns,
  workbenchColumns,
} from '#/components/workbench/fieldSchema'

export const DETECTION_VIEW_PREFS_KEY = 'detectionSynthesisWorkbench.v1'

export const PROGRESS_OPTIONS = ['待检测', '检测中', '检测完成', '已送测', '可合成']

export const EDITABLE_KEYS = ['source_status', 'species', 'synthesis_subtype', 'project_abbr', 'remark', 'sequence_analyst']
export const DATE_STAMP_KEYS = ['test_sent_on', 'synthesis_on']

export function canEditDetectionField(key, permissions) {
  if (!EDITABLE_KEYS.includes(key)) return false
  if (key === 'remark') return permissions.canManage
  if (key === 'source_status') return permissions.canEditStatus
  return permissions.canEdit
}

export function progressTone(status) {
  if (status === '检测中' || status === '已送测') return 'primary'
  if (status === '待检测') return 'warning'
  if (status === '检测完成' || status === '可合成') return 'success'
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
    list: { show: true, minWidth: 164 },
    sheet: readonly('检测单号不能改', 164),
  },
  project_code: {
    label: '项目编号',
    header: { type: 'text', values: 'recent', top: { query: 'project_code', kind: 'codes', viaHeader: true } },
    list: { show: true, minWidth: 132, tooltip: false },
    sheet: readonly('项目编号不能改。点这一格看板号、重链、轻链和数量', 132),
  },
  target_name: {
    label: '靶点',
    header: { type: 'text', values: 'all', top: { query: 'target_name', kind: 'contains', viaHeader: true } },
    list: { show: true, minWidth: 140, tooltip: false },
    sheet: readonly('靶点不能在表格里改。点这一格看产物实验详情', 140),
  },
  source_status: {
    label: '状态',
    header: { type: 'enum', values: 'all', top: { query: 'source_status' } },
    type: 'select',
    options: PROGRESS_OPTIONS,
    required: true,
    list: { show: true, width: 112, tooltip: false },
    sheet: { width: 112 },
  },
  status: {
    label: '结题',
    header: { type: 'enum', values: 'all', top: { query: 'status' } },
    list: { show: true, minWidth: 148, tooltip: false },
    sheet: readonly('结题和交接在操作列', 148),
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
    sheet: readonly('板号、重链、轻链和数量在项目编号里看，不能在表格里改', 140),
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

// 管理人有三个行操作，其他人只保留「详情」。
export function detectionTableLayout(canManage) {
  return {
    columns: canManage ? WORKBENCH_COLUMNS : WORKBENCH_COLUMNS.map((column) => (
      column.key === 'actions' ? { ...column, width: 88 } : column
    )),
    sheetActionsWidth: canManage ? 312 : 88,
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

export function plateDrawerTitle(row) {
  return String(row?.detection_order_id || '').trim()
    || String(row?.project_code || '').trim()
    || '板号与重轻链'
}

export function plateDrawerMeta(row) {
  if (!row) return ''
  const title = plateDrawerTitle(row)
  return ['板号与重轻链', '只读'].filter((item) => item !== title).join(' · ')
}

export function plateDrawerProjectCode(row) {
  const code = String(row?.project_code || '').trim()
  if (!code || code === plateDrawerTitle(row)) return ''
  return code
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
  {
    title: '手填',
    fields: [
      'species',
      'synthesis_subtype',
      { key: 'project_abbr', wide: true },
      'test_sent_on',
      'synthesis_on',
      { key: 'remark', wide: true },
      'sequence_analyst',
    ],
  },
])

// 整屏标题行右侧的进度。文案和选项仍是列表那套状态标签，不另起一套。
export function detectionStatusField() {
  const field = FIELDS.source_status
  return { key: 'source_status', label: field.label, options: field.options }
}

// 整屏来源：转染单号独占一行，其余按顺序流式折行。不放进度。
// 列表侧栏仍用上面的 DETECTION_DRAWER_SECTIONS，进度留在来源分组。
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
