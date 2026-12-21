import { createColumnOrder } from '#/components/workbench/columnOrder'
import {
  defineFields,
  editorSections,
  headerMenuColumns,
  sheetColumns,
  workbenchColumns,
} from '#/components/workbench/fieldSchema'

export const GROUP_B_VIEW_PREFS_KEY = 'groupBWorkbench.v1'
export const GROUP_B_SHEET_PREFS_KEY = 'groupBSheet.v1'
const INBOUND_PLASMID_SHOWN_KEY = `${GROUP_B_VIEW_PREFS_KEY}:inbound-plasmid-shown`

/** 这一列原先默认隐藏。已经存过列偏好的浏览器只揭开这一次，之后再藏起来就保留。 */
export function revealInboundPlasmidColumn(storage) {
  const store = storage || (typeof localStorage === 'undefined' ? null : localStorage)
  if (!store?.getItem || !store.setItem) return
  try {
    if (store.getItem(INBOUND_PLASMID_SHOWN_KEY)) return
    const raw = store.getItem(GROUP_B_VIEW_PREFS_KEY)
    if (raw) {
      const parsed = JSON.parse(raw)
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        let changed = false
        if (Array.isArray(parsed.hidden) && parsed.hidden.includes('inbound_plasmid_name')) {
          parsed.hidden = parsed.hidden.filter((key) => key !== 'inbound_plasmid_name')
          changed = true
        }
        if (Array.isArray(parsed.order) && parsed.order.includes('inbound_plasmid_name')) {
          const order = parsed.order.filter((key) => key !== 'inbound_plasmid_name')
          const at = order.indexOf('remark')
          order.splice(at >= 0 ? at : order.length, 0, 'inbound_plasmid_name')
          const same = order.length === parsed.order.length && order.every((key, index) => key === parsed.order[index])
          if (!same) {
            parsed.order = order
            changed = true
          }
        }
        if (changed) store.setItem(GROUP_B_VIEW_PREFS_KEY, JSON.stringify(parsed))
      }
    }
    store.setItem(INBOUND_PLASMID_SHOWN_KEY, '1')
  } catch {
    /* 列偏好读不出来就按默认列显示。 */
  }
}

export const PROJECT_LEVEL_OPTIONS = ['普通', '加急']
export const ENG_TYPE_OPTIONS = ['合成', '改造']
export const BUILD_NEED_TYPE_OPTIONS = ['报告细胞系', '稳转细胞系', '瞬转细胞系']
export const NEED_TAG_OPTIONS = ['是', '否']

export const NORMAL_EDITABLE_KEYS = [
  'project_code',
  'project_level',
  'target_name',
  'ordered_by',
  'order_date',
  'eng_type',
  'eng_requirement',
  'plasmid_destination',
  'build_need_type',
  'need_tag',
]

export const MANAGE_EDITABLE_KEYS = [
  'inbound_plasmid_name',
  'remark',
]

export const EDITABLE_KEYS = [...NORMAL_EDITABLE_KEYS, ...MANAGE_EDITABLE_KEYS]

export const KEYWORD_KEYS = [
  'group_b_order_id',
  'project_code',
  'target_name',
  'ordered_by',
  'eng_type',
  'plasmid_destination',
]

const NORMAL_EDITABLE_SET = new Set(NORMAL_EDITABLE_KEYS)
const MANAGE_EDITABLE_SET = new Set(MANAGE_EDITABLE_KEYS)

export function isTerminalStatus(status) {
  return status === '结题' || status === '已完成'
}

export function statusTone(status) {
  if (status === '质粒构建中' || status === '质粒合成中') return 'primary'
  if (status === '结题' || status === '已完成') return 'success'
  return 'info'
}

/** 工作台标签列展示原文；只有是/否着色，空着不显示。 */
export function needTagText(value) {
  return String(value ?? '').trim()
}

export function needTagTone(value) {
  const text = needTagText(value)
  if (text === '是') return 'yes'
  if (text === '否') return 'no'
  return ''
}

export function canEditGroupBField(row, key, permissions) {
  if (!row?.id || isTerminalStatus(row.status)) return false
  if (MANAGE_EDITABLE_SET.has(key)) return Boolean(permissions?.canManage)
  if (NORMAL_EDITABLE_SET.has(key)) return Boolean(permissions?.canEdit)
  return false
}

const COLUMN_KEYS = [
  'group_b_order_id',
  'project_code',
  'project_level',
  'target_name',
  'ordered_by',
  'order_date',
  'eng_type',
  'eng_requirement',
  'plasmid_destination',
  'build_need_type',
  'need_tag',
  'status',
  'start_date',
  'conclude_date',
  'inbound_plasmid_name',
  'remark',
]

const readonly = (hint, size) => ({
  readonly: true,
  ...(typeof size === 'number' ? { width: size } : size),
  lockHint: hint,
})

export const FIELDS = defineFields({
  group_b_order_id: {
    label: '内部工单号',
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 164, tooltip: false },
    sheet: readonly('内部工单号不能修改', { minWidth: 164 }),
  },
  project_code: {
    label: '项目号',
    header: { type: 'text', values: 'recent', top: { query: 'project_code', kind: 'codes', viaHeader: true } },
    max: 64,
    sheet: { minWidth: 124 },
  },
  project_level: {
    label: '项目等级',
    type: 'select',
    options: PROJECT_LEVEL_OPTIONS,
    header: { type: 'enum' },
    list: { show: true, width: 106 },
    sheet: { width: 106 },
  },
  target_name: {
    label: '靶点名称',
    header: { type: 'text', values: 'recent', top: { query: 'target_name', kind: 'contains', viaHeader: true } },
    max: 128,
    list: { show: true, minWidth: 132 },
    sheet: { minWidth: 132 },
  },
  ordered_by: {
    label: '下单人',
    header: { type: 'text', top: { query: 'ordered_by', viaHeader: true } },
    max: 64,
    list: { show: true, minWidth: 98 },
    sheet: { minWidth: 98 },
  },
  order_date: {
    label: '下单日期',
    type: 'date',
    header: { type: 'date' },
    list: { show: true, width: 116 },
    sheet: { width: 124 },
  },
  eng_type: {
    label: '改造类型',
    type: 'select',
    options: ENG_TYPE_OPTIONS,
    list: { show: true, width: 106 },
    sheet: { width: 106 },
  },
  eng_requirement: {
    label: '具体改造要求',
    type: 'textarea',
    max: 1000,
    list: { show: true, minWidth: 180 },
    sheet: { minWidth: 180, wrap: true, edit: 'textarea' },
  },
  plasmid_destination: {
    label: '质粒去向',
    max: 255,
    list: { show: true, minWidth: 160 },
    sheet: { minWidth: 160 },
  },
  build_need_type: {
    label: '质粒构建需求类型',
    type: 'select',
    options: BUILD_NEED_TYPE_OPTIONS,
    sheet: { minWidth: 160 },
  },
  need_tag: {
    label: '标签',
    type: 'select',
    options: NEED_TAG_OPTIONS,
    list: { show: true, width: 110, tooltip: false, className: 'need-tag-column-cell' },
    sheet: { width: 110 },
  },
  status: {
    label: '状态',
    header: { type: 'enum', top: { query: 'status', topOnly: ['进行中', '已完成'] } },
    list: { show: true, minWidth: 120, align: 'center', className: 'status-column-cell', tooltip: false },
    sheet: readonly('状态由开始、完成或结题自动更新，不能手改', { minWidth: 120, align: 'center' }),
  },
  start_date: {
    label: '开始时间',
    type: 'date',
    header: { type: 'date' },
    list: { show: true, width: 112, tooltip: false },
    sheet: readonly('开始时间请点「开始」按钮填写', 112),
  },
  conclude_date: {
    label: '结束时间',
    type: 'date',
    header: { type: 'date' },
    list: { show: true, width: 112, tooltip: false },
    sheet: readonly('结束时间请点「完成」或「结题」按钮填写', 112),
  },
  inbound_plasmid_name: {
    label: '入库质粒名称',
    max: 255,
    list: { show: true, minWidth: 160 },
    sheet: { minWidth: 160 },
  },
  remark: {
    label: '备注',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'recent' },
    list: { show: true, minWidth: 152 },
    sheet: { minWidth: 180, wrap: true, edit: 'textarea' },
  },
})

export const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)
export const SHEET_COLUMNS = sheetColumns(FIELDS, COLUMN_KEYS)
export const SHEET_COLUMN_ORDER = createColumnOrder(GROUP_B_SHEET_PREFS_KEY, SHEET_COLUMNS, {
  pinFirstKey: 'group_b_order_id',
})

const ALL_WORKBENCH_COLUMNS = workbenchColumns(FIELDS, COLUMN_KEYS.filter(key => FIELDS[key].list)).map((column) => (
  column.key === 'actions' ? { ...column, width: 172 } : column
))
const WORKBENCH_DATA_COLUMNS = ALL_WORKBENCH_COLUMNS.filter((column) => column.key !== 'actions')

// 非管理人或当前页没有非终态行时，工作台隐藏操作列；Excel 始终保留统一「详情」入口。
export function groupBTableLayout(showActions) {
  return {
    columns: showActions ? ALL_WORKBENCH_COLUMNS : WORKBENCH_DATA_COLUMNS,
    sheetActionsWidth: showActions ? 248 : 88,
  }
}

export const GROUP_B_DRAWER_SECTIONS = editorSections(FIELDS, [
  {
    title: '工单信息',
    fields: [
      'project_code',
      'project_level',
      { key: 'target_name', wide: true },
      'ordered_by',
      'order_date',
    ],
  },
  {
    title: '构建需求',
    fields: [
      'eng_type',
      'need_tag',
      { key: 'build_need_type', label: '需求类型', wide: true },
      { key: 'eng_requirement', label: '改造要求', detail: true, wide: true },
      { key: 'plasmid_destination', detail: 'auto', wide: true },
    ],
  },
  {
    title: '进度与备注',
    fields: [
      'start_date',
      'conclude_date',
      { key: 'inbound_plasmid_name', detail: 'auto', wide: true },
      { key: 'remark', detail: true, wide: true },
    ],
  },
])
