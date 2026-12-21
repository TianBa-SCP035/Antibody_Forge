import { createColumnOrder, defineFields, headerMenuColumns, sheetColumns, workbenchColumns } from '#/components/workbench'

export const MRNA_VIEW_PREFS_KEY = 'mrnaLibraryWorkbench.v1'
export const MRNA_CATEGORIES = ['mRNA', 'mRNA加尾', 'mRNA-3340', 'mRNA加尾-3340', 'CircRNA', 'saRNA']

const readonly = (hint, width) => ({ readonly: true, width, lockHint: hint })

export const FIELDS = defineFields({
  project_code: {
    label: '项目编号',
    header: { type: 'text', values: 'recent', top: { query: 'project_code', kind: 'codes', viaHeader: true } },
    max: 64,
    list: { show: true, minWidth: 128 },
    sheet: { minWidth: 128 },
  },
  library_no: {
    label: '库编号',
    header: { type: 'text', values: 'recent', top: { query: 'library_no', kind: 'codes', viaHeader: true } },
    max: 64,
    list: { show: true, minWidth: 112 },
    sheet: { width: 112 },
  },
  mrna_category: {
    label: 'mRNA分类',
    type: 'select',
    options: MRNA_CATEGORIES,
    header: { type: 'enum', values: 'all' },
    list: { show: true, minWidth: 132 },
    sheet: { width: 140 },
  },
  target_name: {
    label: '靶点名称',
    header: { type: 'text', values: 'all', search: 'target', top: { query: 'target_name', kind: 'contains', viaHeader: true } },
    max: 128,
    list: { show: true, minWidth: 148 },
    sheet: { minWidth: 148 },
  },
  species: {
    label: '种属',
    max: 64,
    list: { show: true, minWidth: 92 },
    sheet: { width: 92 },
  },
  segment: {
    label: '区段',
    max: 64,
    list: { show: true, minWidth: 116 },
    sheet: { minWidth: 116 },
  },
  batch_no: {
    label: '批号',
    header: { type: 'text', values: 'recent', top: { query: 'batch_no', kind: 'codes', viaHeader: true } },
    max: 64,
    list: { show: true, minWidth: 120 },
    sheet: { minWidth: 120 },
  },
  location_text: {
    label: '库存位置',
    list: { show: true, minWidth: 192 },
    sheet: { minWidth: 192 },
  },
  order_qty: {
    label: '下单量',
    max: 64,
    list: { show: true, minWidth: 100 },
    sheet: { width: 100 },
  },
  conc: {
    label: '入库浓度',
    max: 64,
    list: { show: true, minWidth: 104 },
    sheet: { width: 104 },
  },
  tube_mass: {
    label: '单管质量',
    max: 64,
    list: { show: true, minWidth: 104 },
    sheet: { width: 104 },
  },
  tube_volume: {
    label: '单管体积',
    list: { show: true, minWidth: 104 },
    sheet: readonly('单管体积按单管质量和浓度计算', 104),
  },
  tube_count: {
    label: '管数',
    list: { show: true, width: 80 },
    sheet: readonly('填了总体积按总体积除以单管体积，否则按入库总量和单次 mRNA 量', 80),
  },
  total_volume: {
    label: '总体积',
    max: 64,
    list: { show: true, minWidth: 104 },
    sheet: { width: 104 },
  },
  inbound_total: {
    label: '入库总量',
    max: 64,
    list: { show: true, minWidth: 104 },
    sheet: { width: 104 },
  },
  outbound_total: {
    label: '出库总量',
    sheet: readonly('出库总量在审核通过后累加', 104),
  },
  stock_total: {
    label: '库存总量',
    sheet: readonly('库存总量不能手改', 104),
  },
  stock_alert: {
    label: '库存预警',
    sheet: readonly('库存预警不能手改', 96),
  },
  remark: {
    label: '备注',
    type: 'textarea',
    max: 1000,
    list: { show: true, minWidth: 180, align: 'left', tooltip: false },
  },
})

const SHEET_KEYS = [
  'project_code',
  'library_no',
  'mrna_category',
  'target_name',
  'species',
  'segment',
  'batch_no',
  'location_text',
  'order_qty',
  'conc',
  'tube_mass',
  'tube_volume',
  'tube_count',
  'total_volume',
  'inbound_total',
  'outbound_total',
  'stock_total',
  'stock_alert',
]

export const SHEET_EDITABLE = new Set([
  'project_code',
  'library_no',
  'mrna_category',
  'target_name',
  'species',
  'segment',
  'batch_no',
  'location_text',
  'order_qty',
  'conc',
  'tube_mass',
  'inbound_total',
  'total_volume',
])

export const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)
export const SHEET_COLUMNS = sheetColumns(FIELDS, SHEET_KEYS)
export const MRNA_WORKBENCH_REMARK = workbenchColumns(FIELDS, ['remark'])[0]
export const SHEET_COLUMN_ORDER = createColumnOrder('mrnaLibrarySheet.v1', SHEET_COLUMNS, {
  placeMissingAfter: { mrna_category: 'library_no', tube_mass: 'conc', total_volume: 'tube_count' },
})
