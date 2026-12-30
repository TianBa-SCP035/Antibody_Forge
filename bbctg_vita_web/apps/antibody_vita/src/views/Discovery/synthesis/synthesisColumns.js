import { createColumnOrder } from '#/components/workbench/columnOrder';
import {
  defineFields,
  editorSections,
  headerMenuColumns,
  PRIORITY_FIELD,
  sheetColumns,
  SORT_FIELD,
  TARGET_DRAWER_FIELD,
  workbenchColumns,
} from '#/components/workbench/fieldSchema';
import { SERUM_MOUSE_STRAIN_OPTIONS } from '#/utils/serumMouseOptions';
import { WORKBENCH_STUDY_TYPE_OPTIONS } from '#/utils/workbenchStudyTypes';
import { showGroupAPlaceButton } from './groupAPlace.js';

/** 工作台列表的列顺序、显隐和列宽。默认列变了就升版本，已保存的浏览器才会换成新默认。Excel 列序键不要跟着改。 */
export const SYNTHESIS_VIEW_PREFS_KEY = 'discoverySynthesisViewPrefs.v9';

export const STATUS_OPTIONS = [
  '待下单',
  '待构建',
  '构建中',
  '构建完成',
  '待转染',
  '转染中',
  '合成中',
  '待检测',
  '检测中',
  '已完成',
  '已取消',
];
/** VHH序列改造工单的状态下拉。不替换上面的全局主状态列表，筛选项仍用全量。 */
export const VHH_STATUS_OPTIONS = ['待检测', '流式', '亲和力不适用'];
const VHH_ENG_MARK = 'VHH序列改造';
const VHH_ENG_SPLIT = /[、,，;；]/;

/** 改造类型按顿号、逗号、分号拆开，有一项包含「VHH序列改造」。 */
export function isVhhSequenceEng(value) {
  return String(value ?? '')
    .split(VHH_ENG_SPLIT)
    .some((part) => part.trim().includes(VHH_ENG_MARK));
}

/**
 * 格子上的状态文字。对得上三项才换成「流式」或「亲和力不适用」，否则仍是主状态原文。
 * 亲和力、流式都停在待检测，是进入检测时的默认值，不把这种旧单显示成「流式」。
 */
export function vhhStatusText(row) {
  const status = String(row?.status || '').trim();
  const affinity = String(row?.affinity_status || '').trim();
  const flow = String(row?.flow_status || '').trim();
  const inAssay = status === '待检测' || status === '检测中';
  if (inAssay && affinity === '亲和力不适用') return '亲和力不适用';
  if (
    inAssay
    && flow === '流式待检测'
    && affinity !== '亲和力待检测'
    && affinity !== '亲和力检测中'
  ) {
    return '流式';
  }
  return status;
}
export const AFFINITY_STATUS_OPTIONS = [
  '亲和力待检测',
  '亲和力检测中',
  '亲和力已完成',
  '亲和力不适用',
];
export const FLOW_STATUS_OPTIONS = [
  '流式待检测',
  '流式已完成',
  '流式不适用',
];
/** 状态筛选的组合项「亲和力X且流式Y」：两项都满足，与后端 _assay_combo_term 一致。 */
export const assayComboTerm = (affinity, flow) => `${affinity}且${flow}`;
/** 表头和顶部状态筛选的流式项。只改筛选项文字，点标签写回仍用 FLOW_STATUS_OPTIONS。 */
export const FLOW_FILTER_OPTIONS = [
  '流-待测',
  '流-测中',
  '流-PPTing',
  '流-重测',
  '流-完成',
  '流·不做',
];
// 旧收藏条件仍按旧值精确匹配。新统计交叉项使用与表头相同的显示分组。
const ASSAY_COMBO_TERMS = AFFINITY_STATUS_OPTIONS.flatMap((affinity) =>
  [...FLOW_FILTER_OPTIONS, ...FLOW_STATUS_OPTIONS].map((flow) => assayComboTerm(affinity, flow)),
);
export const STATUS_FILTER_GROUPS = [
  { label: '主状态', options: STATUS_OPTIONS },
  { label: '亲和力', options: AFFINITY_STATUS_OPTIONS },
  { label: '流式', options: FLOW_FILTER_OPTIONS },
];

/** 快捷入口和状态菜单共用一份选值，旧的纯排除条件不代表勾回已取消。 */
export function cancelledMode(filter) {
  if (filter?.exclude?.includes('已取消')) return 'hide';
  if (filter?.values) {
    if (!filter.values.includes('已取消')) return 'hide';
    return filter.values.length === 1 ? 'only' : 'include';
  }
  return filter?.include?.includes('已取消') ? 'include' : 'hide';
}

export function withCancelledMode(filter, mode) {
  if (mode === 'only') return { values: ['已取消'] };
  const values = filter?.values?.filter((value) => value !== '已取消') || [];
  if (values.length) return { values: mode === 'include' ? [...values, '已取消'] : values };
  const exclude = filter?.exclude?.filter((value) => value !== '已取消') || [];
  if (mode === 'include') return exclude.length ? { exclude, include: ['已取消'] } : { include: ['已取消'] };
  return exclude.length ? { exclude: [...exclude, '已取消'] } : null;
}

export function restoreCancelledFilters(query, headers) {
  if (query.view_group === 'cancelled') {
    query.view_group = '';
    query.status = '已取消';
  }
  // 旧缓存可能同时留下顶部选值和表头排除，按页面显示的顶部选值恢复。
  const terms = Array.isArray(query.status) ? query.status : [query.status];
  const filter = headers.status;
  if (terms.includes('已取消') || (terms.some(Boolean) && cancelledMode(filter) !== 'hide')) {
    delete headers.status;
    return;
  }
  if (Array.isArray(filter?.exclude) && !filter.values && !filter.include?.includes('已取消') && !filter.exclude.includes('已取消')) {
    filter.exclude = [...filter.exclude, '已取消'];
  }
}

export function syncCancelledScope(query, filter) {
  if (cancelledMode(filter) === 'hide') return;
  const conflictingStage = ['wait_order', 'synthesizing', 'assay', 'completed'].includes(query.view_group);
  if (!conflictingStage && query.quick_filter !== 'unassigned') return;
  if (conflictingStage) query.view_group = '';
  if (query.quick_filter === 'unassigned') query.quick_filter = '';
  query.page = 1;
}

const TARGET_TYPE_OPTIONS = [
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
];
const SELECTION_METHOD_OPTIONS = [
  'EYE',
  'DS',
  'DS_JX',
  'DS_RH',
  'JX_P',
  'JX_C',
  'RH_P',
  'RH_C',
  'D',
  'D_JX',
  'D_RH',
  'D模型',
  'D模型-3轮',
  'P',
];
const ENG_TYPE_OPTIONS = [
  '亲和力',
  '人源化',
  '去PTM',
  'Tm',
  'PI',
  '亲水性',
  '稳定性',
  'CIC',
  'HIC',
  'Tagg',
  '糖基化',
  '氧化风险',
  '脱酰胺风险',
  '同家族交叉',
  'VHH序列改造',
  '改亚型',
  '其他',
];
const ENG_METHOD_OPTIONS = [
  'AI',
  'NGS姐妹克隆',
  '理性设计',
  '饱和突变',
  '其他',
];

export const QUEUE_TERMINAL_STATUSES = ['已完成', '已取消'];

export const CLAIM_RETURN_DAYS = 7;

export const STATUS_VIEWS = [
  {
    key: '',
    label: '全部批次',
    hint: '全部合成与验证记录',
    valueKey: 'all',
    tone: 'all',
    step: '00',
  },
  {
    key: 'synthesizing',
    label: '合成中',
    hint: '已下合成订单，等待到货',
    valueKey: 'synthesizing',
    tone: 'ongoing',
    step: '01',
  },
  {
    key: 'assay',
    label: '待测 / 检测中',
    hint: '已到货待检或流式/亲和力验证中',
    valueKey: 'assay',
    tone: 'ongoing',
    step: '02',
  },
  {
    key: 'completed',
    label: '已完成',
    hint: '已完成挑选序列实验验证',
    valueKey: 'completed',
    tone: 'completed',
    step: '03',
  },
  {
    key: 'engineering',
    label: '序列改造',
    hint: '亲和力、人源化与理化改造批次',
    valueKey: 'engineering',
    tone: 'planned',
    step: '04',
  },
];

export const PM_EDIT_FIELD_KEYS = new Set([
  'priority',
  'sort_order',
  'order_kind',
  'supply_mode',
  'owner',
  'project_code',
  'study_type',
  'target',
  'target_name',
  'target_codes',
  'mouse_strain',
  'eng_type',
  'eng_method',
  'eng_parent_seq',
  'eng_requirement',
  'strategy_url',
  'remark',
  'transient_cell_line',
  'tumor_cell_line',
]);

export const AFFINITY_EDIT_FIELD_KEYS = new Set([
  'affinity_status',
  'affinity_owner',
  'affinity_result',
  'affinity_date',
  'report_reason',
]);

export const FLOW_EDIT_FIELD_KEYS = new Set([
  'flow_status',
  'flow_date',
  'flow_note',
  'flow_recheck',
  'flow_recheck_note',
  'flow_detect_item',
  'flow_tumor_line',
  'flow_has_cell',
  'flow_plan_date',
  'flow_plan_date_next',
]);

export const CELL_LINE_EDIT_FIELD_KEYS = new Set([
  'transient_cell_line',
  'tumor_cell_line',
]);

export const FLOW_PAGE_ONLY_KEYS = new Set([
  'flow_recheck',
  'flow_recheck_note',
  'flow_detect_item',
  'flow_tumor_line',
  'flow_has_cell',
  'flow_plan_date',
]);

/** 改造实验员只管改造 / 内部转染 / 改亚型的工单，下列字段之外都能改。 */
export const ENG_LOCKED_FIELD_KEYS = new Set([
  'owner',
  'target_color',
  'synthesis_order_id',
  'order_sender',
  ...AFFINITY_EDIT_FIELD_KEYS,
  ...FLOW_EDIT_FIELD_KEYS,
]);
const ENG_SUPPLY_MODES = new Set(['内部转染', '改亚型']);
export const ENG_ROW_MESSAGE = '改造实验员只能操作改造、内部转染或改亚型的工单';

export function isEngineeringRow(row) {
  return row?.order_kind === '改造' || ENG_SUPPLY_MODES.has(row?.supply_mode);
}

/** 转染与表达交接生成的合成单，订单号是转染工单号，只由交接写入。 */
const TRANSFECTION_ORDER_PREFIX = 'TRF-';
export const TRANSFECTION_ORDER_NO_MESSAGE = '订单号是转染与表达交接时写入的转染工单号，不能修改';

export function isTransfectionOrderNo(value) {
  return String(value ?? '').trim().toUpperCase().startsWith(TRANSFECTION_ORDER_PREFIX);
}

/** 新建时先在页面上填，下列字段齐了才真正保存；target 指靶点名称或编号任填其一。 */
export const CREATE_REQUIRED_FIELDS = [
  ['order_kind', '订单性质'],
  ['supply_mode', '供应方式'],
  ['mouse_strain', '小鼠品系'],
  ['pm', 'PM'],
  ['target', '靶点'],
];

export const ENGINEERING_REQUIRED_FIELDS = [
  ['eng_type', '改造类型'],
  ['eng_method', '改造方式'],
  ['eng_parent_seq', '母本序列'],
  ['eng_requirement', '改造要求'],
];

/** 工单保存前不能填的字段：检测进度、状态和排序都要等工单存在后再改。 */
export const DRAFT_LOCKED_FIELD_KEYS = new Set([
  'status',
  'sort_order',
  'synthesis_order_id',
  'order_sender',
  ...AFFINITY_EDIT_FIELD_KEYS,
  ...FLOW_EDIT_FIELD_KEYS,
]);

export const FIELDS = defineFields({
  sort_order: SORT_FIELD,
  priority: PRIORITY_FIELD,
  status: {
    label: '状态',
    type: 'select',
    options: STATUS_OPTIONS,
    required: true,
    header: {
      type: 'enum',
      values: 'all',
      defaultUnchecked: ['已取消'],
      top: { query: 'status', topOnly: ASSAY_COMBO_TERMS },
    },
    list: { show: true, minWidth: 116, className: 'status-column-cell', tooltip: false },
    sheet: { width: 126 },
  },
  target_name: {
    label: '靶点名称',
    type: 'target',
    max: 128,
    header: { type: 'text', label: '靶点', values: 'all', search: 'target', color: true, top: { query: 'target_name' } },
    list: { label: '靶点', show: true, minWidth: 110 },
    sheet: { minWidth: 120 },
  },
  target_type: {
    label: '靶点类型',
    type: 'select',
    options: TARGET_TYPE_OPTIONS,
    allowCreate: true,
    max: 64,
    header: { type: 'enum', values: 'all', top: { query: 'target_type', topOnly: ['非分泌型'] } },
    list: { show: true, minWidth: 105, className: 'status-column-cell', tooltip: false },
    sheet: { width: 108 },
  },
  mouse_strain: {
    label: '小鼠品系',
    type: 'tags',
    options: SERUM_MOUSE_STRAIN_OPTIONS,
    max: 128,
    header: { type: 'csv', values: 'all', top: { query: 'mouse_strain' } },
    list: { show: true, minWidth: 100 },
    sheet: { minWidth: 115 },
  },
  synthesis_code: {
    label: '送测转码',
    type: 'text',
    max: 64,
    header: { type: 'text', values: 'recent', top: { query: 'synthesis_code', kind: 'codes' } },
    list: { show: true, minWidth: 136 },
    sheet: { minWidth: 136 },
    drawer: { solo: true },
  },
  order_no: {
    label: '订单号',
    type: 'text',
    max: 64,
    header: { type: 'text', values: 'recent', top: { query: 'order_no', kind: 'codes' } },
    list: { minWidth: 150 },
    sheet: { minWidth: 150 },
  },
  synthetic_count: {
    label: '合成个数',
    type: 'int',
    header: { type: 'number', values: 'all' },
    list: { show: true, minWidth: 90 },
    sheet: { width: 92 },
  },
  synthetic_date: {
    label: '合成日期',
    type: 'date',
    header: { type: 'date', values: 'all', top: { range: 'syntheticDateRange' } },
    list: { show: true, minWidth: 110 },
    sheet: { width: 120 },
  },
  arrival_count: {
    label: '发货个数',
    type: 'int',
    header: { type: 'number', values: 'all' },
    list: { minWidth: 90 },
    sheet: { width: 92 },
  },
  tracking_number: {
    label: '快递单号',
    type: 'text',
    header: { type: 'enum', values: 'all' },
    list: { show: true, minWidth: 155 },
    sheet: { width: 165, readonly: true, lockHint: '由合成公司发送' },
  },
  arrival_date: {
    label: '发货日期',
    type: 'date',
    header: { type: 'date', values: 'all', top: { range: 'arrivalDateRange' } },
    list: { show: true, minWidth: 110 },
    sheet: { width: 120 },
  },
  affinity_date: {
    label: '亲和力日期',
    type: 'date',
    header: { type: 'date', values: 'all', top: { range: 'affinityDateRange' } },
    list: { show: true, minWidth: 174, enforceMinWidth: true, tooltip: false, className: 'date-result-column' },
    sheet: { width: 174, enforceMinWidth: true },
  },
  affinity_owner: {
    label: '亲和力人员',
    type: 'users',
    max: 64,
    header: { type: 'csv', values: 'all', top: { query: 'affinity_owner' } },
    list: { minWidth: 105 },
    sheet: { width: 105 },
  },
  flow_date: {
    label: '流式日期',
    type: 'date',
    header: { type: 'date', values: 'all', top: { range: 'flowDateRange' } },
    list: { show: true, minWidth: 204, enforceMinWidth: true, tooltip: false, className: 'date-result-column' },
    sheet: { width: 204, enforceMinWidth: true },
  },
  owner: {
    label: '负责人',
    type: 'user',
    max: 64,
    header: { type: 'enum', values: 'all', top: { query: 'owner' } },
    list: { minWidth: 96, className: 'status-column-cell', tooltip: false },
    sheet: { width: 100 },
  },
  selection_method: {
    label: '挑选方式',
    type: 'tags',
    options: SELECTION_METHOD_OPTIONS,
    max: 128,
    header: { type: 'csv', values: 'all', top: { query: 'selection_method' } },
    list: { show: true, minWidth: 96 },
    sheet: { minWidth: 96 },
  },
  is_rechoose: {
    label: '是否补挑',
    type: 'select',
    options: ['是', '否'],
    header: { type: 'enum', values: 'all', top: { query: 'is_rechoose' } },
    list: { show: true, minWidth: 92, tooltip: false },
    sheet: { width: 92 },
  },
  batch_label: {
    label: '工单批次',
    type: 'text',
    max: 255,
    header: { type: 'text', values: 'recent', top: { query: 'batch_label', kind: 'codes' } },
    list: { show: true, minWidth: 156 },
    sheet: { minWidth: 156 },
    drawer: { wide: true },
  },
  synthesis_remark: {
    label: '合成备注',
    type: 'textarea',
    max: 1000,
    drawer: { wide: true },
  },
  remark: {
    label: '检测备注',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search', top: { query: 'remark', kind: 'contains' } },
    list: { minWidth: 160 },
    sheet: { minWidth: 160 },
    drawer: { wide: true },
  },
  transient_cell_line: {
    label: '瞬转细胞系',
    type: 'textarea',
    max: 200,
    header: { type: 'text', values: 'search', label: '瞬转细胞系' },
    sheet: { minWidth: 140, readonly: true },
  },
  tumor_cell_line: {
    label: '肿瘤细胞系',
    type: 'textarea',
    max: 200,
    header: { type: 'text', values: 'search', label: '肿瘤细胞系' },
    sheet: { minWidth: 140, readonly: true },
  },
  affinity_result: {
    label: '亲和力总结',
    type: 'select',
    options: ['正常', '阳性极少', '全阴'],
    header: { type: 'enum', values: 'all', top: { query: 'affinity_result' } },
    list: { show: true, minWidth: 108 },
    sheet: { width: 108 },
  },
  report_reason: {
    label: '未出原因',
    type: 'textarea',
    max: 500,
    header: { type: 'text', values: 'search', top: { query: 'report_reason', kind: 'contains' } },
    list: { minWidth: 170 },
    sheet: { minWidth: 170 },
    drawer: { wide: true },
  },
  flow_note: {
    label: '流式说明',
    type: 'textarea',
    max: 500,
    header: { type: 'text', values: 'search', top: { query: 'flow_note', kind: 'contains' } },
    list: { minWidth: 170 },
    sheet: { minWidth: 170 },
    drawer: { wide: true },
  },
  flow_recheck: {
    label: '重检',
    type: 'text',
    list: { show: true, width: 72, minWidth: 72, align: 'center', tooltip: false },
    sheet: { width: 72, readonly: true },
  },
  flow_recheck_note: {
    label: '备注',
    type: 'textarea',
    max: 500,
    list: { show: true, minWidth: 160 },
    sheet: { minWidth: 160 },
  },
  flow_detect_item: {
    label: '检测项目',
    type: 'text',
    max: 200,
    header: { type: 'text', values: 'search', top: { query: 'flow_detect_item', kind: 'contains' } },
    list: { minWidth: 140 },
    sheet: { minWidth: 140 },
  },
  flow_tumor_line: {
    label: '肿瘤细胞系',
    type: 'text',
    max: 200,
    header: { type: 'text', values: 'search', top: { query: 'flow_tumor_line', kind: 'contains' } },
    list: { minWidth: 140 },
    sheet: { minWidth: 140 },
  },
  flow_has_cell: {
    label: '是否有细胞',
    type: 'select',
    options: [
      { label: '有', value: true },
      { label: '无', value: false },
    ],
    header: { type: 'enum', values: 'all' },
    list: { width: 110, minWidth: 110, align: 'center', tooltip: false },
    sheet: { width: 110, readonly: true },
  },
  flow_plan_date: {
    label: '计划检测日期',
    type: 'date',
    header: { type: 'date', values: 'all' },
    list: { minWidth: 150 },
    sheet: { width: 140 },
  },
  synthetic_corp: {
    label: '合成公司',
    type: 'select',
    options: ['君跻', '擎科', '金斯瑞', '内部'],
    allowCreate: true,
    max: 64,
    header: { type: 'enum', values: 'all', top: { query: 'synthetic_corp' } },
    list: { minWidth: 92 },
    sheet: { width: 100 },
  },
  order_sender: {
    label: '下单人',
    type: 'text',
    header: { type: 'enum', values: 'all', top: { query: 'order_sender' } },
    list: { minWidth: 130 },
    sheet: { readonly: true, lockHint: '下单人由 One 同步，不能修改', minWidth: 130 },
  },
  order_kind: {
    label: '订单性质',
    type: 'select',
    options: ['常规合成', '改造'],
    required: true,
    header: { type: 'enum', values: 'all', top: { query: 'order_kind' } },
    list: { minWidth: 96 },
    sheet: { width: 100 },
  },
  supply_mode: {
    label: '供应方式',
    type: 'select',
    options: ['合成到货', '内部转染', '改亚型'],
    required: true,
    header: { type: 'enum', values: 'all', top: { query: 'supply_mode' } },
    list: { minWidth: 96 },
    sheet: { width: 100 },
  },
  target_codes: {
    label: '靶点编号',
    type: 'target_codes',
    header: { type: 'csv', values: 'all' },
    list: { minWidth: 110 },
    sheet: { minWidth: 115 },
    drawer: { wide: true },
  },
  project_code: {
    label: '项目编号',
    type: 'text',
    max: 64,
    header: { type: 'text', values: 'recent', top: { query: 'project_code', kind: 'codes' } },
    list: { minWidth: 120 },
    sheet: { minWidth: 120 },
  },
  pm: {
    label: 'PM',
    type: 'user',
    max: 64,
    header: { type: 'enum', values: 'all', top: { query: 'pm' } },
    list: { minWidth: 90 },
    sheet: { width: 95 },
  },
  study_type: {
    label: '课题类型',
    type: 'select',
    options: WORKBENCH_STUDY_TYPE_OPTIONS,
    header: { type: 'enum', values: 'all', top: { query: 'study_type' } },
    list: { minWidth: 110 },
    sheet: { width: 110 },
  },
  eng_type: {
    label: '改造类型',
    type: 'tags',
    options: ENG_TYPE_OPTIONS,
    max: 128,
    header: { type: 'csv', values: 'all', top: { query: 'eng_type' } },
    list: { minWidth: 120 },
    sheet: { minWidth: 130 },
  },
  eng_method: {
    label: '改造方式',
    type: 'tags',
    options: ENG_METHOD_OPTIONS,
    max: 128,
    header: { type: 'csv', values: 'all', top: { query: 'eng_method' } },
    list: { minWidth: 120 },
    sheet: { minWidth: 125 },
  },
  eng_parent_seq: {
    label: '改造序列或母本',
    type: 'textarea',
    max: 500,
    header: { type: 'text', values: 'search' },
    list: { minWidth: 170 },
    sheet: { minWidth: 170 },
    drawer: { label: '母本序列', wide: true },
  },
  eng_requirement: {
    label: '改造要求',
    type: 'textarea',
    max: 1000,
    header: { type: 'text', values: 'search' },
    list: { minWidth: 170 },
    sheet: { minWidth: 170 },
    drawer: { wide: true },
  },
  eng_result: {
    label: '改造结果',
    type: 'textarea',
    max: 500,
    header: { type: 'text', values: 'search' },
    list: { minWidth: 160 },
    sheet: { minWidth: 160 },
    drawer: { wide: true },
  },
  strategy_url: {
    label: '策略地址',
    type: 'text',
    max: 1000,
    list: { minWidth: 180 },
    drawer: { wide: true },
  },
});

/** 列表上的结果分组，不是数据列。亲和力结果、流式结果收进对应日期格，不再单列。原始数据贴在亲和力阳性率后，功能实验贴在负责人后，蛋白亲和力紧跟功能实验。 */
export const RESULT_GROUPS = Object.freeze([
  {
    key: 'affinity_excel_result',
    label: '亲和力结果',
    embed: 'affinity_date',
    after: 'affinity_date',
    width: 88,
    manage: 'affinity',
    view: 'toggle',
    slots: [
      {
        kind: 'affinity_excel',
        label: '亲和力结果',
        accept: '.xls,.xlsx',
        browse: 'all',
        hint: '只收 xls、xlsx。再传一份会一起留着，不覆盖旧文件。',
      },
    ],
  },
  {
    key: 'flow_result',
    label: '流式结果',
    embed: 'flow_date',
    after: 'flow_date',
    width: 88,
    manage: 'flow',
    view: 'split',
    slots: [
      {
        kind: 'flow_ppt',
        label: 'PPT',
        accept: '.ppt,.pptx',
        browse: 'all',
        hint: '只收 ppt、pptx。再传一份会一起留着，不覆盖旧文件。',
      },
      {
        kind: 'flow_excel',
        label: '判表 Excel',
        accept: '.xls,.xlsx',
        browse: 'all',
        hint: '只收 xls、xlsx。再传一份会一起留着，不覆盖旧文件。',
      },
    ],
  },
  {
    key: 'func_exp',
    label: '功能实验',
    after: 'owner',
    width: 88,
    manage: 'shared',
    view: 'toggle',
    slots: [
      {
        kind: 'func_exp',
        label: '功能实验',
        accept: '',
        directory: true,
        browse: 'all',
        hint: '可以传文件夹，也可以传 ppt、excel 和其他文件。再传一份会一起留着，不覆盖旧文件。',
      },
    ],
  },
  {
    key: 'protein_affinity',
    label: '蛋白亲和力',
    after: 'func_exp',
    width: 120,
    manage: 'shared',
    slots: [
      {
        kind: 'affinity_bulk',
        label: '大小表',
        accept: '',
        hint: '格式不限。再传一份会一起留着，不覆盖旧文件。',
        // 新上传仍记 affinity_bulk。show 把旧的小体积一起列出来，不改库。
        show: ['affinity_bulk', 'affinity_small'],
      },
    ],
  },
  {
    key: 'affinity_raw_data',
    label: '原始数据',
    after: 'affinity_positive_rate',
    width: 88,
    manage: 'affinity',
    view: 'toggle',
    slots: [
      {
        kind: 'affinity_raw',
        label: '原始数据',
        accept: '',
        directory: true,
        hint: '可以传好几个文件夹，格式不限。每个文件夹另留，不覆盖。查看时一个文件夹一行，一次下载成压缩包。',
      },
    ],
  },
])
/** 这一口要列出来的 file_kind。没写 show 时就是上传用的 kind。 */
export function slotShownKinds(slot) {
  if (!slot) return []
  if (Array.isArray(slot.show) && slot.show.length) return slot.show
  return slot.kind ? [slot.kind] : []
}

export const RESULT_UPLOAD_KINDS = new Set(
  RESULT_GROUPS.flatMap((group) => group.slots.flatMap((slot) => slotShownKinds(slot))),
)

/** 只读阳性率，挂在对应结果右边。值由列表接口现算，不是数据列。 */
export const RESULT_RATES = Object.freeze([
  {
    key: 'affinity_positive_rate',
    label: '亲和力阳性率',
    after: 'affinity_result',
    width: 124,
  },
  {
    key: 'flow_positive_rate',
    label: '流式阳性率',
    after: 'flow_result',
    width: 124,
  },
])

function resultListColumn(item, className) {
  return {
    key: item.key,
    label: item.label,
    ...(item.pickerLabel ? { pickerLabel: item.pickerLabel } : {}),
    defaultVisible: true,
    width: item.width,
    className,
    align: 'center',
    anchored: true,
    resizable: false,
    showOverflowTooltip: false,
  }
}

/** 工作台「显示字段」里的结果列。亲和力结果、流式结果不单列，跟对应日期一起出现。 */
export const RESULT_LIST_COLUMNS = Object.freeze([
  ...RESULT_GROUPS.filter((group) => !group.embed).map((group) => resultListColumn(group, 'result-upload-column')),
  ...RESULT_RATES.map((rate) => resultListColumn(rate, 'result-rate-column')),
])

/**
 * 每次加载都按这个顺序贴回原位。先贴锚点，再贴靠它的列。
 * 不升偏好键：旧顺序里没有的列会补进来，并且默认显示。
 * 亲和力总结贴在亲和力日期右边。上传按钮不占列。
 */
export const RESULT_PLACE_AFTER = Object.freeze({
  affinity_result: 'affinity_date',
  affinity_positive_rate: 'affinity_result',
  affinity_raw_data: 'affinity_positive_rate',
  flow_positive_rate: 'flow_date',
  func_exp: 'owner',
  protein_affinity: 'func_exp',
})

export function showPairingButton(row) {
  return String(row?.order_no || '').trim().toUpperCase().startsWith('TRF-');
}

export function synthesisActionLayout(row, {
  flowPending, canClaim, canPlace, showDelete, drawer, showLayout, canCreate, canFullEdit,
}) {
  const detail = flowPending ? (drawer ? null : 'record') : 'detail';
  const claim = !flowPending && Boolean(canClaim);
  const extra = [];
  if (drawer && showLayout) extra.push('layout');
  if (showPairingButton(row)) extra.push('pairing');
  if (showGroupAPlaceButton(row, canPlace)) extra.push('place');
  if (drawer && canCreate) extra.push('duplicate');
  if (drawer && row.has_drift && canFullEdit) extra.push('adopt');
  if (!flowPending && showDelete) extra.push(row.source_one_id ? 'cancel' : 'delete');

  // 列表只有一个附加按钮位；抽屉最多四个按钮，版布局优先，导航独立。
  const slots = drawer ? 4 - Number(Boolean(detail)) - Number(claim) : 1;
  const count = extra.length <= slots ? extra.length : slots - 1;
  return { detail, claim, direct: extra.slice(0, count), menu: extra.slice(count) };
}

export function synthesisActionWidth(rows, layoutFor) {
  // 详情固定一格，单个操作和「更多」共用一个位置。
  const extra = rows.reduce((max, row) => {
    const { claim, direct, menu } = layoutFor(row);
    return Math.max(max, Number(claim) + direct.length + Number(menu.length > 0));
  }, 0);
  // large 单元格左右各 16px，另留外框与缩放取整余量。
  return 34 + (1 + extra) * 66;
}

const SYNTHESIS_WORKBENCH_COLUMNS = workbenchColumns(FIELDS, [
  'sort_order', 'priority', 'status', 'target_name', 'target_type', 'mouse_strain', 'synthesis_code', 'batch_label',
  'synthetic_count', 'synthetic_date', 'arrival_date', 'tracking_number', 'affinity_date', 'affinity_result', 'flow_date', 'selection_method', 'is_rechoose',
  'order_no', 'arrival_count', 'affinity_owner', 'owner', 'remark', 'report_reason', 'flow_note',
  'synthetic_corp', 'order_sender', 'order_kind', 'supply_mode', 'target_codes', 'project_code', 'pm', 'study_type',
  'eng_type', 'eng_method', 'eng_parent_seq', 'eng_requirement', 'eng_result',
]);

const synthesisActions = Object.freeze({
  ...SYNTHESIS_WORKBENCH_COLUMNS[SYNTHESIS_WORKBENCH_COLUMNS.length - 1],
  width: 180,
})
export const WORKBENCH_COLUMNS = [
  ...SYNTHESIS_WORKBENCH_COLUMNS.slice(0, -1),
  ...RESULT_LIST_COLUMNS,
  synthesisActions,
]

/** 合成与验证列表：检测备注右边一列，格子里左边瞬转、右边肿瘤。流式页不加。 */
export const ASSAY_CELL_LINE_COLUMN = Object.freeze({
  key: 'assay_cell_lines',
  label: '瞬转/肿瘤细胞系',
  defaultVisible: true,
  minWidth: 220,
  className: 'assay-cell-line-column',
  showOverflowTooltip: false,
})

export function withAssayCellLineColumn(columns) {
  const list = columns || []
  if (list.some((column) => column.key === ASSAY_CELL_LINE_COLUMN.key)) return list
  const at = list.findIndex((column) => column.key === 'remark')
  if (at < 0) return [...list, ASSAY_CELL_LINE_COLUMN]
  return [...list.slice(0, at + 1), ASSAY_CELL_LINE_COLUMN, ...list.slice(at + 1)]
}

function synthesisPlanDateColumn(sheet) {
  const source = sheet
    ? sheetColumns(FIELDS, ['flow_plan_date'])[0]
    : workbenchColumns(FIELDS, ['flow_plan_date']).find((column) => column.key === 'flow_plan_date')
  return {
    ...source,
    label: '计划检测日期',
    defaultVisible: true,
    className: 'flow-plan-column',
    showOverflowTooltip: false,
    width: 220,
    minWidth: 220,
  }
}

/** 合成与验证把已有的计划检测日期接到细胞系后面。流式页自己的那列不从这里加。 */
export function withSynthesisPlanDate(columns, afterKey) {
  const list = columns || []
  if (list.some((column) => column.key === 'flow_plan_date')) return list
  const column = synthesisPlanDateColumn(afterKey === 'tumor_cell_line')
  const at = list.findIndex((item) => item.key === afterKey)
  if (at < 0) return [...list, column]
  return [...list.slice(0, at + 1), column, ...list.slice(at + 1)]
}

export const SHEET_COLUMNS = sheetColumns(FIELDS, [
  'sort_order', 'priority', 'status', 'target_codes', 'project_code', 'target_name', 'target_type', 'mouse_strain',
  'order_no', 'synthesis_code', 'batch_label', 'synthetic_count', 'synthetic_date', 'arrival_count', 'arrival_date', 'tracking_number',
  'affinity_date', 'affinity_result', 'flow_date', 'remark', 'transient_cell_line', 'tumor_cell_line', 'flow_note', 'report_reason', 'selection_method',
  'is_rechoose', 'affinity_owner', 'owner', 'synthetic_corp', 'order_sender', 'order_kind', 'supply_mode', 'pm',
  'study_type', 'eng_type', 'eng_method', 'eng_parent_seq', 'eng_requirement', 'eng_result',
]);

export const SYNTHESIS_SHEET_COLUMNS = withSynthesisPlanDate(SHEET_COLUMNS, 'tumor_cell_line')
export const SHEET_COLUMN_ORDER = createColumnOrder(
  'discoverySynthesisSheetColumnOrder.v13',
  SYNTHESIS_SHEET_COLUMNS,
  {
    pinFirstKey: 'sort_order',
    placeMissingAfter: {
      transient_cell_line: 'remark',
      tumor_cell_line: 'transient_cell_line',
      flow_plan_date: 'tumor_cell_line',
    },
  },
);

/** 流式待检测页拿掉的列。亲和力结果按钮嵌在亲和力日期里，跟着日期一起消失。 */
export const FLOW_PENDING_HIDDEN_KEYS = new Set([
  'affinity_date',
  'affinity_owner',
  'affinity_result',
  'affinity_positive_rate',
  'affinity_raw_data',
  'protein_affinity',
  'owner',
  'assay_cell_lines',
]);

export const FLOW_PENDING_DRAWER_HIDDEN_KEYS = new Set([
  ...FLOW_PENDING_HIDDEN_KEYS,
  'affinity_files',
]);

export function withoutFlowPendingHidden(columns) {
  return (columns || []).filter((column) => !FLOW_PENDING_HIDDEN_KEYS.has(column.key));
}

export const FLOW_PAGE_STATUS_OPTIONS = Object.freeze(['未检测', '待检测', '检测中', '需重检', '待做PPT', '已完成']);

export const FLOW_PAGE_LIST_EXTRAS = Object.freeze([
  {
    key: 'flow_recheck',
    prop: 'flow_recheck',
    label: '重检',
    defaultVisible: true,
    width: 72,
    minWidth: 72,
    align: 'center',
    showOverflowTooltip: false,
  },
  {
    key: 'flow_recheck_note',
    prop: 'flow_recheck_note',
    label: '备注',
    defaultVisible: true,
    width: 160,
    minWidth: 160,
    showOverflowTooltip: false,
  },
  {
    key: 'flow_detect_item',
    prop: 'flow_detect_item',
    label: '检测项目',
    defaultVisible: true,
    width: 140,
    minWidth: 140,
    className: 'flow-detect-column',
    showOverflowTooltip: false,
  },
  {
    key: 'flow_tumor_line',
    prop: 'flow_tumor_line',
    label: '肿瘤细胞系',
    defaultVisible: true,
    width: 140,
    minWidth: 140,
    showOverflowTooltip: false,
  },
  {
    key: 'flow_has_cell',
    prop: 'flow_has_cell',
    label: '是否有细胞',
    defaultVisible: true,
    width: 110,
    minWidth: 110,
    align: 'center',
    showOverflowTooltip: false,
  },
  {
    key: 'flow_plan_date',
    prop: 'flow_plan_date',
    label: '计划检测日期',
    defaultVisible: true,
    width: 180,
    minWidth: 180,
    className: 'flow-plan-column',
    showOverflowTooltip: false,
  },
]);

export const FLOW_PAGE_SHEET_EXTRAS = Object.freeze([
  { key: 'flow_recheck', label: '重检', edit: 'readonly', width: 72 },
  { key: 'flow_recheck_note', label: '备注', edit: 'text', minWidth: 160 },
  { key: 'flow_detect_item', label: '检测项目', edit: 'text', minWidth: 140, wrap: true },
  { key: 'flow_tumor_line', label: '肿瘤细胞系', edit: 'text', minWidth: 140 },
  { key: 'flow_has_cell', label: '是否有细胞', edit: 'readonly', width: 110 },
  { key: 'flow_plan_date', label: '计划检测日期', edit: 'date', width: 180 },
]);

export const FLOW_ASSAY_CELL_LINE_COLUMNS = Object.freeze([
  {
    key: 'transient_cell_line',
    label: '瞬转细胞系',
    defaultVisible: true,
    minWidth: 140,
    showOverflowTooltip: false,
    keepLineBreaks: true,
  },
  {
    key: 'tumor_cell_line',
    label: '肿瘤细胞系',
    defaultVisible: true,
    minWidth: 140,
    showOverflowTooltip: false,
    keepLineBreaks: true,
  },
]);

/** 流式待检测把瞬转、肿瘤细胞系分成两列，表头各自筛选。合并列仍只在合成与验证。 */
export function withFlowAssayCellLines(columns) {
  const list = columns || [];
  if (list.some((column) => column.key === 'transient_cell_line')) return list;
  const at = list.findIndex((column) => column.key === 'remark');
  if (at < 0) return [...list, ...FLOW_ASSAY_CELL_LINE_COLUMNS];
  return [...list.slice(0, at + 1), ...FLOW_ASSAY_CELL_LINE_COLUMNS, ...list.slice(at + 1)];
}

export function withFlowPageColumns(columns, extras) {
  const statusAt = (columns || []).findIndex((column) => column.key === 'status');
  const extra = extras || [];
  if (statusAt < 0) return [...(columns || []), ...extra];
  return [
    ...columns.slice(0, statusAt + 1),
    ...extra,
    ...columns.slice(statusAt + 1),
  ];
}

/** 合成与验证状态列流式那颗的显示文字。存库值不动，连字符整句，不换成中间点。 */
const FLOW_ASSAY_BADGE_TEXT = Object.freeze({
  未检测: '流-待测',
  流式待检测: '流-待测',
  待检测: '流-待测',
  检测中: '流-测中',
  待做PPT: '流-PPTing',
  需重检: '流-重测',
  '未检测（重检）': '流-重测',
  已完成: '流-完成',
  流式已完成: '流-完成',
});

export function flowAssayBadgeText(status, solo = false) {
  const text = String(status || '').trim();
  if (text === '流式不适用') return solo ? '流式·不做' : '流·不做';
  return FLOW_ASSAY_BADGE_TEXT[text] || '';
}

const AFFINITY_ASSAY_BADGE_LABEL = Object.freeze({
  亲和力待检测: '待测',
  亲和力检测中: '测中',
  亲和力已完成: '完成',
  亲和力不适用: '不做',
});

/** 合成与验证亲和力那颗。需重检且亲和力已完成时写全「亲和力完成」，不缩成「亲·完成」。 */
export function affinityAssayBadgeText(status, solo = false, flowStatus = '') {
  const full = String(status || '').trim();
  const label = AFFINITY_ASSAY_BADGE_LABEL[full];
  if (!label) return '';
  if (String(flowStatus || '').trim() === '需重检' && full === '亲和力已完成') return '亲和力完成';
  return `${solo ? '亲和力·' : '亲·'}${label}`;
}

/** 待做PPT 淡绿。完成淡蓝：流式已完成，或主状态已完成且流式不是待做PPT、也不是需重检。其它状态不上色。 */
export function flowPlanDateToneClass(row) {
  const flow = String(row?.flow_status ?? '').trim();
  if (flow === '待做PPT') return 'is-plan-ppt';
  if (flow === '需重检') return '';
  if (flow === '流式已完成' || String(row?.status ?? '').trim() === '已完成') return 'is-plan-done';
  return '';
}

/** 列类。colored 为假时只留列类，流式待检测页不用底色。 */
export function flowPlanDateCellClass(row, { colored = true } = {}) {
  const tone = colored ? flowPlanDateToneClass(row) : '';
  return tone ? `flow-plan-column ${tone}` : 'flow-plan-column';
}

/** 待做PPT、需重检可改。完成不能改。其它状态有流式日期也不能改。 */
export function flowPlanDateLocked(row) {
  const flow = String(row?.flow_status ?? '').trim();
  if (flow === '需重检' || flow === '待做PPT') return false;
  if (flow === '流式已完成') return true;
  if (String(row?.status ?? '').trim() === '已完成') return true;
  return Boolean(String(row?.flow_date ?? '').trim());
}

/** 计划检测日期不能选今天以前。今天可以。不改已经写上的值。 */
export function flowPlanDateDisabled(date, today = new Date()) {
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) return false;
  const day = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
  return day < start;
}

const CLOUD_NEXT_STATUSES = new Set(['流式待检测', '待做PPT', '检测中']);

/** 重检时，日期控件只编辑本轮日期。 */
export function flowPlanNextMode(row) {
  const history = row?.flow_plan_history?.length
  if (history && ['未检测（重检）', '需重检', '未检测'].includes(row.flow_status)) return !flowPlanDateLocked(row)
  if (!(row?.flow_redetect || history || row?.flow_plan_date_next) || String(row?.flow_date ?? '').trim()) return false;
  return CLOUD_NEXT_STATUSES.has(String(row?.flow_status ?? '').trim());
}

/** 新日期空着只显示原来的。两个都有就一起显示，不互相替换。 */
export function flowPlanDateDisplay(row) {
  const dates = [...(row?.flow_plan_history || []), row?.flow_plan_date, row?.flow_plan_date_next]
  return [...new Set(dates.map(flowPlanDateText).filter(Boolean))].join(' / ')
}

/** 计划检测日期统一成 YYYY-MM-DD。空值返回空串，格子才显示占位。 */
export function flowPlanDateText(value) {
  if (value instanceof Date && !Number.isNaN(value.getTime())) {
    const month = String(value.getMonth() + 1).padStart(2, '0');
    const day = String(value.getDate()).padStart(2, '0');
    return `${value.getFullYear()}-${month}-${day}`;
  }
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value ?? '').trim());
  return match ? `${match[1]}-${match[2]}-${match[3]}` : '';
}

/** 有流式日期是太阳。点过并记了 flow_redetect、日期又空着，是乌云。
 *  没日期、也不是乌云时，靶点类型去掉首尾空格后不是分泌型就画太阳，不看主状态。
 *  空的靶点类型也画。分泌型没有日期不画。
 */
export function flowDateWeather(row) {
  const date = String(row?.flow_date ?? '').trim();
  if (row?.flow_redetect && !date) return 'cloud';
  if (date) return 'sun';
  const targetType = String(row?.target_type ?? '').trim();
  if (targetType !== '分泌型') return 'sun';
  return '';
}

export function synthesisPlanFlowStatus(value, today = '') {
  const text = String(value || '').trim().slice(0, 10);
  if (!text) return '';
  const stamp = today || localTodayStamp();
  return text < stamp ? '待做PPT' : '检测中';
}

function localTodayStamp() {
  const today = new Date();
  const month = String(today.getMonth() + 1).padStart(2, '0');
  const day = String(today.getDate()).padStart(2, '0');
  return `${today.getFullYear()}-${month}-${day}`;
}

/** 靶点名称这一格的底色。肿瘤细胞系优先铺黄，其次手标颜色。 */
export function targetNameTone(row) {
  if (normalizeCellLineText(row?.tumor_cell_line)) return 'yellow';
  const marked = String(row?.target_color || '').trim();
  if (marked) return marked;
  return '';
}

export const CELL_LINE_MAX_LENGTH = 200;

/** 一行一个细胞系。空行丢掉，换行拼起来，不截断。 */
export function normalizeCellLineText(value) {
  return String(value ?? '')
    .replace(/\u00A0/g, ' ')
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .join('\n');
}

export function cellLinePreview(value) {
  return normalizeCellLineText(value);
}

export function flowPageStatusText(status) {
  const text = String(status || '').trim();
  if (text === '流式待检测') return '未检测';
  if (text === '流式已完成') return '已完成';
  if (text === '需重检') return '流-重测';
  return text;
}

/** 流式阳性率只认算出来的「分子/分母」。别的字（例如挑选方式 DS）不进这一格。 */
export function flowPositiveRateText(value) {
  const text = String(value ?? '').trim();
  return /^\d+\/\d+/.test(text) ? text : '';
}

export function flowPageStatusTone(status) {
  const raw = String(status || '').trim();
  if (raw === '需重检') return 'flow-need';
  const text = flowPageStatusText(status);
  if (text === '未检测（重检）') return 'flow-recheck';
  if (text === '未检测' || text === '待检测') return 'flow-wait';
  if (text === '检测中') return 'flow-run';
  if (text === '需重检') return 'flow-need';
  if (text === '待做PPT') return 'flow-ppt';
  if (text === '已完成') return 'flow-done';
  return 'info';
}

/** 负责人被拿掉后，功能实验改贴在是否补挑右边。 */
export function flowPendingPlaceAfter(placeAfter) {
  const place = {};
  for (const [key, anchor] of Object.entries(placeAfter || {})) {
    if (FLOW_PENDING_HIDDEN_KEYS.has(key)) continue;
    place[key] = FLOW_PENDING_HIDDEN_KEYS.has(anchor) ? 'is_rechoose' : anchor;
  }
  return place;
}

export const FLOW_PENDING_VIEW_PREFS_KEY = 'discoveryFlowPendingViewPrefs.v1';
export const FLOW_PENDING_SHEET_COLUMNS = withFlowPageColumns(
  withoutFlowPendingHidden(SHEET_COLUMNS).map((column) => (
    column.key === 'status' ? { ...column, edit: 'readonly' } : column
  )),
  FLOW_PAGE_SHEET_EXTRAS,
);
export const FLOW_PENDING_SHEET_COLUMN_ORDER = createColumnOrder(
  'discoveryFlowPendingSheetColumnOrder.v1',
  FLOW_PENDING_SHEET_COLUMNS,
  {
    pinFirstKey: 'sort_order',
    placeMissingAfter: {
      transient_cell_line: 'remark',
      tumor_cell_line: 'transient_cell_line',
      flow_detect_item: 'flow_recheck_note',
      flow_tumor_line: 'flow_detect_item',
      flow_has_cell: 'flow_tumor_line',
      flow_plan_date: 'flow_has_cell',
    },
  },
);

const [QUEUE_SECTION, ...DETAIL_SECTIONS] = editorSections(FIELDS, [
  {
    title: '状态 / 归属',
    queue: true,
    fields: ['status', 'priority', 'owner', 'sort_order', 'order_kind', 'supply_mode'],
  },
  {
    title: '项目信息',
    fields: ['project_code', 'mouse_strain', 'pm', 'study_type', TARGET_DRAWER_FIELD, 'target_codes', 'remark', 'transient_cell_line', 'tumor_cell_line'],
  },
  {
    title: '合成订单',
    fields: [
      'selection_method', 'is_rechoose', 'order_sender', 'synthesis_code', 'order_no', 'synthetic_corp',
      'synthetic_count', 'synthetic_date', 'batch_label', 'synthesis_remark',
    ],
  },
  {
    title: '到货与验证',
    fields: [
      'arrival_count', 'arrival_date', 'affinity_owner', 'affinity_result', 'affinity_date',
      { key: 'affinity_files', label: '验证文件' },
      'report_reason',
      'flow_date', 'flow_note',
      'flow_detect_item', 'flow_tumor_line', 'flow_has_cell', 'flow_plan_date',
    ],
  },
]);
const [ENGINEERING_SECTION] = editorSections(FIELDS, [
  {
    title: '改造信息',
    accent: true,
    fields: ['eng_type', 'eng_method', 'eng_parent_seq', 'eng_requirement', 'eng_result', 'strategy_url'],
  },
]);
export const EDITOR_SECTIONS = [QUEUE_SECTION, ...DETAIL_SECTIONS];
/** 改造类工单：改造信息紧跟在状态分组后面。 */
export const ENGINEERING_EDITOR_SECTIONS = [QUEUE_SECTION, ENGINEERING_SECTION, ...DETAIL_SECTIONS];

export const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS);

/** 列表整行字体。已取消用蓝字，盖过全阴红字。看的是状态和亲和力总结，不是上传列。 */
export function synthesisListRowClass(row, editingId) {
  const classes = []
  if (editingId != null && row?.id === editingId) classes.push('is-editing')
  if (String(row?.status || '').trim() === '已取消') classes.push('is-synthesis-row-blue')
  else if (String(row?.affinity_result || '').trim() === '全阴') classes.push('is-synthesis-row-red')
  return classes.join(' ')
}

export const SHEET_HEADER_ALIASES = Object.freeze({
  序号: 'sort_order',
  靶点: 'target_name',
  鼠型: 'mouse_strain',
  补挑: 'is_rechoose',
  送合成转码: 'synthesis_code',
  合成批号: 'synthesis_code',
  合成公司订单号: 'order_no',
  合成订单号: 'order_no',
  条数: 'synthetic_count',
  合成时间: 'synthetic_date',
  送合成日期: 'synthetic_date',
  上清交付数: 'arrival_count',
  上清交付数目: 'arrival_count',
  到货个数: 'arrival_count',
  上清到货日期: 'arrival_date',
  上清发货日期: 'arrival_date',
  发货日期: 'arrival_date',
  亲和力是否全阴: 'affinity_result',
  亲和力结果: 'affinity_result',
  项目负责人: 'owner',
  流式检测说明: 'flow_note',
  流式备注: 'flow_note',
  检测说明: 'flow_note',
  未出报告原因: 'report_reason',
  亲和力未出报告原因: 'report_reason',
  工单: 'batch_label',
  工单批次说明: 'batch_label',
  序列: 'eng_parent_seq',
  母本序列: 'eng_parent_seq',
  要求: 'eng_requirement',
  改造进度: 'eng_result',
  备注: 'remark',
});
