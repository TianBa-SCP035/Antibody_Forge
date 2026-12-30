import assert from 'node:assert/strict'
import test from 'node:test'

import { createColumnOrder } from '#/components/workbench/columnOrder'

import {
  affinityAssayBadgeText,
  cancelledMode,
  cellLinePreview,
  flowAssayBadgeText,
  flowDateWeather,
  flowPlanDateCellClass,
  flowPlanDateDisabled,
  flowPlanDateDisplay,
  flowPlanDateLocked,
  flowPlanDateText,
  flowPlanDateToneClass,
  flowPlanNextMode,
  synthesisPlanFlowStatus,
  targetNameTone,
  FLOW_PENDING_SHEET_COLUMNS,
  normalizeCellLineText,
  restoreCancelledFilters,
  syncCancelledScope,
  synthesisActionLayout,
  synthesisActionWidth,
  STATUS_FILTER_GROUPS,
  RESULT_GROUPS,
  RESULT_PLACE_AFTER,
  RESULT_UPLOAD_KINDS,
  SHEET_COLUMN_ORDER,
  SHEET_COLUMNS,
  SYNTHESIS_SHEET_COLUMNS,
  withSynthesisPlanDate,
  SHEET_HEADER_ALIASES,
  WORKBENCH_COLUMNS,
  withAssayCellLineColumn,
  withCancelledMode,
  FLOW_PAGE_LIST_EXTRAS,
  EDITOR_SECTIONS,
  HEADER_MENU_COLUMNS,
  FLOW_PAGE_STATUS_OPTIONS,
  flowPageStatusText,
  flowPageStatusTone,
  flowPendingPlaceAfter,
  flowPositiveRateText,
  slotShownKinds,
  synthesisListRowClass,
  withFlowPageColumns,
  withoutFlowPendingHidden,
} from './synthesisColumns.js'

const column = (columns, key) => columns.find((item) => item.key === key)

test('高级筛选与状态表头共用显式选值，排除其他状态不会勾回已取消', () => {
  assert.ok(STATUS_FILTER_GROUPS[0].options.includes('已取消'))
  assert.deepEqual(HEADER_MENU_COLUMNS.status.defaultUnchecked, ['已取消'])
  assert.equal(cancelledMode(), 'hide')
  const all = withCancelledMode(null, 'include')
  assert.deepEqual(all, { include: ['已取消'] })
  assert.equal(cancelledMode(all), 'include')
  const only = withCancelledMode(all, 'only')
  assert.deepEqual(only, { values: ['已取消'] })
  assert.equal(cancelledMode(only), 'only')
  assert.deepEqual(withCancelledMode(only, 'include'), all)
  assert.equal(withCancelledMode(only, 'hide'), null)
  const legacy = { exclude: ['已完成'] }
  assert.equal(cancelledMode(legacy), 'hide')
  const included = withCancelledMode(legacy, 'include')
  assert.deepEqual(included, { exclude: ['已完成'], include: ['已取消'] })
  assert.equal(cancelledMode(included), 'include')
  const hidden = withCancelledMode(included, 'hide')
  assert.deepEqual(hidden, { exclude: ['已完成', '已取消'] })
  assert.equal(cancelledMode(hidden), 'hide')
  const selected = { values: ['合成中', '待下单'] }
  const mixed = withCancelledMode(selected, 'include')
  assert.deepEqual(mixed, { values: ['合成中', '待下单', '已取消'] })
  assert.equal(cancelledMode(mixed), 'include')
  assert.deepEqual(withCancelledMode(mixed, 'hide'), selected)
})

test('已完成阶段再选已取消：高级筛选和状态表头都在查询前退出冲突范围', () => {
  for (const filter of [
    { values: ['已取消'] },
    { values: ['已完成', '已取消'] },
    { include: ['已取消'], exclude: ['合成中'] },
    withCancelledMode(null, 'only'),
    withCancelledMode(null, 'include'),
  ]) {
    for (const view_group of ['completed', 'assay', 'wait_order', 'synthesizing']) {
      const query = { view_group, quick_filter: 'unassigned', page: 4, order_no: 'ORD-1' }
      syncCancelledScope(query, filter)
      assert.deepEqual(query, { view_group: '', quick_filter: '', page: 1, order_no: 'ORD-1' })
      query.page = 2
      syncCancelledScope(query, filter)
      assert.equal(query.page, 2)
    }
  }
})

test('恢复取消历史条件时兼容旧视图、顶部选值和表头，保留其他列', () => {
  for (const saved of [
    { view_group: 'cancelled', status: '' },
    { view_group: 'completed', status: '已取消' },
    { view_group: 'completed', status: ['已取消', '合成中'] },
  ]) {
    const query = { ...saved, quick_filter: 'unassigned', page: 3 }
    const headers = { status: { exclude: ['已取消'] }, owner: { values: ['甲'] } }
    restoreCancelledFilters(query, headers)
    assert.deepEqual(headers, { owner: { values: ['甲'] } })
    assert.deepEqual(query.status, saved.status || '已取消')
    syncCancelledScope(query, { values: [query.status].flat() })
    assert.equal(query.view_group, '')
    assert.equal(query.quick_filter, '')
    assert.equal(query.page, 1)
  }
  const query = { view_group: 'completed', quick_filter: 'has_drift', page: 3 }
  const headers = { status: { include: ['已取消'], exclude: ['合成中'] } }
  restoreCancelledFilters(query, headers)
  syncCancelledScope(query, headers.status)
  assert.deepEqual(query, { view_group: '', quick_filter: 'has_drift', page: 1 })
  assert.deepEqual(headers.status.exclude, ['合成中'])
})

test('默认、纯排除和切回普通状态不清阶段；取消条件不解除改造及流式范围', () => {
  const original = { view_group: 'completed', quick_filter: 'unassigned', page: 3 }
  const query = { ...original }
  const headers = { status: { exclude: ['合成中'] } }
  restoreCancelledFilters(query, headers)
  assert.deepEqual(headers.status.exclude, ['合成中', '已取消'])
  for (const filter of [undefined, headers.status, withCancelledMode({ values: ['已完成', '已取消'] }, 'hide')]) {
    syncCancelledScope(query, filter)
    assert.deepEqual(query, original)
  }
  const locked = { view_group: 'engineering', quick_filter: 'has_drift', flow_pending: true, page: 2 }
  syncCancelledScope(locked, withCancelledMode(null, 'only'))
  assert.deepEqual(locked, { view_group: 'engineering', quick_filter: 'has_drift', flow_pending: true, page: 2 })
})

test('亲和力结果和流式结果收进日期格，总结仍单独一列', () => {
  assert.equal(column(WORKBENCH_COLUMNS, 'affinity_result').label, '亲和力总结')
  assert.equal(column(SHEET_COLUMNS, 'affinity_result').label, '亲和力总结')
  assert.equal(column(WORKBENCH_COLUMNS, 'affinity_date').label, '亲和力日期')
  assert.equal(column(SHEET_COLUMNS, 'flow_date').label, '流式日期')
  assert.equal(column(WORKBENCH_COLUMNS, 'affinity_excel_result'), undefined)
  assert.equal(column(WORKBENCH_COLUMNS, 'flow_result'), undefined)
  assert.equal(column(SHEET_COLUMNS, 'affinity_excel_result'), undefined)
  assert.equal(column(SHEET_COLUMNS, 'flow_result'), undefined)
  assert.equal(RESULT_GROUPS.find((group) => group.key === 'affinity_excel_result').embed, 'affinity_date')
  assert.equal(RESULT_GROUPS.find((group) => group.key === 'flow_result').embed, 'flow_date')
  assert.equal(RESULT_GROUPS.find((group) => group.key === 'affinity_excel_result').label, '亲和力结果')
  assert.equal(RESULT_PLACE_AFTER.affinity_result, 'affinity_date')
  assert.equal(RESULT_PLACE_AFTER.flow_positive_rate, 'flow_date')
  assert.equal(RESULT_PLACE_AFTER.affinity_excel_result, undefined)
  assert.equal(RESULT_PLACE_AFTER.flow_result, undefined)
  assert.ok(column(WORKBENCH_COLUMNS, 'affinity_positive_rate'))
  assert.ok(column(WORKBENCH_COLUMNS, 'affinity_raw_data'))
  assert.ok(column(WORKBENCH_COLUMNS, 'flow_positive_rate'))
  assert.ok(column(WORKBENCH_COLUMNS, 'func_exp'))
  assert.ok(column(WORKBENCH_COLUMNS, 'protein_affinity'))
  assert.equal(SHEET_HEADER_ALIASES['亲和力结果'], 'affinity_result')
})

test('蛋白亲和力只留一个大小表，旧的两种文件仍算这一口', () => {
  const col = column(WORKBENCH_COLUMNS, 'protein_affinity')
  assert.equal(col.label, '蛋白亲和力')
  assert.equal(RESULT_PLACE_AFTER.protein_affinity, 'func_exp')
  const group = RESULT_GROUPS.find((item) => item.key === 'protein_affinity')
  assert.equal(group.slots.length, 1)
  const slot = group.slots[0]
  assert.equal(slot.label, '大小表')
  assert.equal(slot.kind, 'affinity_bulk')
  assert.equal(slot.accept, '')
  assert.deepEqual(slotShownKinds(slot), ['affinity_bulk', 'affinity_small'])
  assert.ok(RESULT_UPLOAD_KINDS.has('affinity_bulk'))
  assert.ok(RESULT_UPLOAD_KINDS.has('affinity_small'))
  assert.equal(RESULT_GROUPS.find((item) => item.key === 'flow_result').slots.length, 2)
  assert.equal(RESULT_GROUPS.find((item) => item.key === 'func_exp').slots.length, 1)
})

test('操作列按单行可见槽位留宽，配对、下单、删除共用更多，最多 232px', () => {
  const pairing = { id: 1, order_no: 'trf-1' }
  const extra = { id: 2, order_kind: '改造' }
  const both = { ...extra, ...pairing }
  const layout = options => row => synthesisActionLayout(row, options)
  const readOnly = layout({ canClaim: false })
  const full = layout({ canClaim: true, canPlace: true, showDelete: true })
  const pending = layout({ flowPending: true, canClaim: true, canPlace: true, showDelete: true })
  assert.deepEqual(readOnly(extra), { detail: 'detail', claim: false, direct: [], menu: [] })
  assert.deepEqual(readOnly(pairing).direct, ['pairing'])
  assert.deepEqual(full({ id: 1, source_one_id: 9 }), { detail: 'detail', claim: true, direct: ['cancel'], menu: [] })
  assert.deepEqual(full({ id: 2 }).direct, ['delete'])
  assert.deepEqual(full(both), { detail: 'detail', claim: true, direct: [], menu: ['pairing', 'place', 'delete'] })
  assert.deepEqual(pending(both), { detail: 'record', claim: false, direct: [], menu: ['pairing', 'place'] })
  assert.equal(synthesisActionWidth([], pending), 100)
  assert.equal(synthesisActionWidth([extra], readOnly), 100)
  assert.equal(synthesisActionWidth([extra, pairing], readOnly), 166)
  assert.equal(synthesisActionWidth([extra, pairing], row => synthesisActionLayout(row, { canClaim: row === extra })), 166)
  assert.equal(synthesisActionWidth([both], full), 232)
  assert.equal(synthesisActionWidth([both], pending), 166)
})

test('日期与可读附件按钮同格，两种视图保留足够空间', () => {
  for (const key of ['affinity_date', 'flow_date']) {
    assert.equal(column(WORKBENCH_COLUMNS, key).enforceMinWidth, true)
    assert.equal(column(SHEET_COLUMNS, key).enforceMinWidth, true)
  }
  assert.equal(column(WORKBENCH_COLUMNS, 'flow_date').minWidth, 204)
  assert.equal(column(SHEET_COLUMNS, 'flow_date').width, 204)
  assert.equal(column(SHEET_COLUMNS, 'affinity_date').width, 174)
  assert.equal(column(WORKBENCH_COLUMNS, 'func_exp').width, 88)
  assert.equal(column(WORKBENCH_COLUMNS, 'protein_affinity').width, 120)
  assert.equal(column(WORKBENCH_COLUMNS, 'affinity_raw_data').width, 88)
  const pending = withoutFlowPendingHidden(WORKBENCH_COLUMNS)
  for (const key of ['affinity_date', 'affinity_result', 'affinity_owner', 'affinity_positive_rate', 'affinity_raw_data', 'protein_affinity', 'owner']) {
    assert.equal(column(pending, key), undefined)
  }
  assert.ok(column(pending, 'flow_date'))
  assert.ok(column(pending, 'flow_positive_rate'))
  assert.ok(column(pending, 'func_exp'))
  assert.equal(column(FLOW_PENDING_SHEET_COLUMNS, 'owner'), undefined)
  assert.ok(column(FLOW_PENDING_SHEET_COLUMNS, 'flow_date'))
  assert.equal(flowPendingPlaceAfter(RESULT_PLACE_AFTER).func_exp, 'is_rechoose')
  assert.equal(flowPendingPlaceAfter(RESULT_PLACE_AFTER).flow_positive_rate, 'flow_date')
  assert.equal(flowPendingPlaceAfter(RESULT_PLACE_AFTER).protein_affinity, undefined)
  const lined = withFlowPageColumns(pending, FLOW_PAGE_LIST_EXTRAS)
  const keys = lined.map((item) => item.key)
  const shared = ['flow_plan_date', 'target_name', 'target_type', 'mouse_strain', 'synthesis_code', 'batch_label', 'synthetic_count', 'synthetic_date', 'arrival_date', 'flow_date']
  const at = shared.map((key) => keys.indexOf(key))
  assert.ok(at.every((index) => index >= 0))
  assert.deepEqual(at, [...at].sort((a, b) => a - b))
  for (const key of ['target_name', 'target_type', 'mouse_strain', 'synthesis_code', 'batch_label', 'synthetic_count', 'synthetic_date', 'arrival_date', 'flow_date']) {
    assert.equal(column(lined, key).label, column(WORKBENCH_COLUMNS, key).label)
    assert.equal(column(lined, key).minWidth, column(WORKBENCH_COLUMNS, key).minWidth)
    assert.equal(column(lined, key).width, column(WORKBENCH_COLUMNS, key).width)
    assert.equal(column(lined, key).prop, column(WORKBENCH_COLUMNS, key).prop)
  }
  assert.equal(column(lined, 'batch_label').prop, 'batch_label')
  assert.equal(column(lined, 'arrival_date').prop, 'arrival_date')
  assert.equal(column(FLOW_PAGE_LIST_EXTRAS, 'flow_detect_item').prop, 'flow_detect_item')
  assert.equal(column(FLOW_PAGE_LIST_EXTRAS, 'flow_plan_date').width, 180)
  assert.equal(column(FLOW_PAGE_LIST_EXTRAS, 'flow_plan_date').minWidth, 180)
  assert.equal(column(FLOW_PENDING_SHEET_COLUMNS, 'flow_detect_item').wrap, true)
  assert.deepEqual(FLOW_PAGE_STATUS_OPTIONS, ['未检测', '待检测', '检测中', '需重检', '待做PPT', '已完成'])
  assert.equal(flowPageStatusTone('待检测'), 'flow-wait')
  assert.equal(flowPositiveRateText('3/10（30.0%）'), '3/10（30.0%）')
  assert.equal(flowPositiveRateText('DS'), '')
  assert.equal(flowPositiveRateText(''), '')
})

test('细胞系列插在检测备注后面，旧列偏好也贴在备注右边', () => {
  const columns = withAssayCellLineColumn(WORKBENCH_COLUMNS)
  const keys = columns.map((item) => item.key)
  assert.equal(keys[keys.indexOf('remark') + 1], 'assay_cell_lines')
  assert.equal(column(columns, 'assay_cell_lines').defaultVisible, true)
  const saved = WORKBENCH_COLUMNS.map((item) => item.key)
  const merged = createColumnOrder('cell-line-pref', columns, {
    placeMissingAfter: { assay_cell_lines: 'remark' },
  }).merge(saved).map((item) => item.key)
  assert.equal(merged[merged.indexOf('remark') + 1], 'assay_cell_lines')

  const sheetKeys = SHEET_COLUMNS.map((item) => item.key)
  assert.equal(sheetKeys[sheetKeys.indexOf('remark') + 1], 'transient_cell_line')
  assert.equal(sheetKeys[sheetKeys.indexOf('transient_cell_line') + 1], 'tumor_cell_line')
  assert.equal(column(FLOW_PENDING_SHEET_COLUMNS, 'transient_cell_line').label, '瞬转细胞系')
  assert.equal(column(FLOW_PENDING_SHEET_COLUMNS, 'tumor_cell_line').label, '肿瘤细胞系')
  assert.equal(HEADER_MENU_COLUMNS.transient_cell_line.type, 'text')
  assert.equal(HEADER_MENU_COLUMNS.tumor_cell_line.type, 'text')
  assert.equal(HEADER_MENU_COLUMNS.flow_plan_date.type, 'date')
  assert.equal(column(FLOW_PENDING_SHEET_COLUMNS, 'flow_tumor_line').label, '肿瘤细胞系')
  const oldSheet = sheetKeys.filter((key) => key !== 'transient_cell_line' && key !== 'tumor_cell_line')
  const sheetMerged = SHEET_COLUMN_ORDER.merge(oldSheet).map((item) => item.key)
  assert.equal(sheetMerged[sheetMerged.indexOf('remark') + 1], 'transient_cell_line')
  assert.equal(sheetMerged[sheetMerged.indexOf('transient_cell_line') + 1], 'tumor_cell_line')
  assert.equal(sheetMerged[sheetMerged.indexOf('tumor_cell_line') + 1], 'flow_plan_date')
  const synthesisSheet = SYNTHESIS_SHEET_COLUMNS.map((item) => item.key)
  assert.equal(synthesisSheet[synthesisSheet.indexOf('tumor_cell_line') + 1], 'flow_plan_date')
  const planned = withSynthesisPlanDate(withAssayCellLineColumn(WORKBENCH_COLUMNS), 'assay_cell_lines')
  const plannedKeys = planned.map((item) => item.key)
  assert.equal(plannedKeys[plannedKeys.indexOf('assay_cell_lines') + 1], 'flow_plan_date')
  assert.ok(column(planned, 'flow_plan_date').minWidth >= 180)
  assert.equal(column(FLOW_PENDING_SHEET_COLUMNS, 'flow_plan_date').label, '计划检测日期')
  assert.equal(plannedKeys.filter((key) => key === 'flow_plan_date').length, 1)
})

test('计划检测日期待做PPT淡绿可改，完成淡蓝锁住', () => {
  assert.equal(flowPlanDateToneClass({ flow_status: '待做PPT', status: '已完成' }), 'is-plan-ppt')
  assert.equal(flowPlanDateLocked({ flow_status: '待做PPT', status: '已完成', target_type: 'I型跨膜' }), false)
  assert.equal(flowPlanDateCellClass({ flow_status: '待做PPT', status: '已完成' }), 'flow-plan-column is-plan-ppt')
  assert.equal(flowPlanDateToneClass({ flow_status: '流式已完成', status: '检测中' }), 'is-plan-done')
  assert.equal(flowPlanDateLocked({ flow_status: '流式已完成', status: '检测中' }), true)
  assert.equal(flowPlanDateToneClass({ flow_status: '未检测', status: '已完成', target_type: '分泌型' }), 'is-plan-done')
  assert.equal(flowPlanDateLocked({ flow_status: '未检测', status: '已完成', target_type: '分泌型' }), true)
  assert.equal(flowPlanDateToneClass({ flow_status: '需重检', status: '已完成' }), '')
  assert.equal(flowPlanDateLocked({ flow_status: '需重检', status: '已完成', flow_date: '2026-01-01' }), false)
  assert.equal(flowPlanDateToneClass({ flow_status: '已完成', status: '检测中' }), '')
  assert.equal(flowPlanDateToneClass({ flow_status: '检测中', status: '检测中' }), '')
  assert.equal(flowPlanDateLocked({ flow_status: '检测中', status: '检测中', flow_date: '2026-01-01' }), true)
  assert.equal(flowPlanDateLocked({ flow_status: '检测中', status: '待检测' }), false)
  assert.equal(flowPlanDateCellClass({ flow_status: '检测中' }, { colored: false }), 'flow-plan-column')
  for (const flow of ['', '未检测', '待检测', '流式待检测', '检测中', '已完成', '需重检']) {
    assert.equal(flowPlanDateToneClass({ flow_status: flow, status: '检测中' }), '')
  }
  assert.equal(column(WORKBENCH_COLUMNS, 'actions').width, 180)
  assert.equal(flowPlanDateText('2026-12-20'), '2026-12-20')
  assert.equal(flowPlanDateText('2026-12-20T00:00:00'), '2026-12-20')
  assert.equal(flowPlanDateText(new Date(2026, 11, 20)), '2026-12-20')
  assert.equal(flowPlanDateText(''), '')
  assert.equal(flowPlanDateText(null), '')
  assert.equal(flowPlanDateText('2020-01-01'), '2020-01-01')
  const cloud = { flow_redetect: true, flow_date: '', flow_status: '流式待检测', flow_plan_date: '2026-06-02' }
  assert.equal(flowPlanNextMode(cloud), true)
  assert.equal(flowPlanDateDisplay(cloud), '2026-06-02')
  assert.equal(flowPlanDateDisplay({ ...cloud, flow_plan_date_next: '2099-06-20' }), '2026-06-02 / 2099-06-20')
  assert.equal(flowPlanNextMode({ ...cloud, flow_date: '2026-08-01' }), false)
  assert.equal(flowPlanNextMode({ ...cloud, flow_status: '需重检' }), false)
  const today = new Date(2026, 11, 13)
  assert.equal(flowPlanDateDisabled(new Date(2026, 11, 12, 23, 59), today), true)
  assert.equal(flowPlanDateDisabled(new Date(2026, 11, 13), today), false)
  assert.equal(flowPlanDateDisabled(new Date(2026, 11, 13, 18, 2), today), false)
  assert.equal(flowPlanDateDisabled(new Date(2026, 11, 14), today), false)
})

test('合成与验证流式标签用五句连字符，不适用仍是流·不做', () => {
  for (const status of ['未检测', '流式待检测', '待检测']) {
    assert.equal(flowAssayBadgeText(status), '流-待测')
    assert.equal(flowAssayBadgeText(status, true), '流-待测')
  }
  assert.equal(flowAssayBadgeText('检测中'), '流-测中')
  assert.equal(flowAssayBadgeText('检测中', true), '流-测中')
  assert.equal(flowAssayBadgeText('待做PPT'), '流-PPTing')
  assert.equal(flowAssayBadgeText('待做PPT', true), '流-PPTing')
  assert.equal(flowAssayBadgeText('需重检'), '流-重测')
  assert.equal(affinityAssayBadgeText('亲和力已完成', false, '需重检'), '亲和力完成')
  assert.equal(affinityAssayBadgeText('亲和力已完成', true, '需重检'), '亲和力完成')
  assert.equal(affinityAssayBadgeText('亲和力已完成'), '亲·完成')
  assert.equal(affinityAssayBadgeText('亲和力已完成', true), '亲和力·完成')
  assert.equal(flowPageStatusText('需重检'), '流-重测')
  assert.equal(flowPageStatusTone('需重检'), 'flow-need')
  assert.equal(flowAssayBadgeText('未检测（重检）', true), '流-重测')
  assert.equal(flowAssayBadgeText('已完成'), '流-完成')
  assert.equal(flowAssayBadgeText('流式已完成', true), '流-完成')
  assert.equal(flowAssayBadgeText('流式不适用'), '流·不做')
  assert.equal(flowAssayBadgeText('流式不适用', true), '流式·不做')
  assert.equal(flowAssayBadgeText(''), '')
  const flowFilter = STATUS_FILTER_GROUPS.find((group) => group.label === '流式').options
  assert.deepEqual(flowFilter, ['流-待测', '流-测中', '流-PPTing', '流-重测', '流-完成', '流·不做'])
  assert.equal(flowFilter.includes('流式待检测'), false)
  assert.equal(flowFilter.includes('流式不适用'), false)
  assert.equal(flowDateWeather({ flow_date: '2026-01-01' }), 'sun')
  assert.equal(flowDateWeather({ flow_redetect: true, flow_date: '2026-01-01' }), 'sun')
  assert.equal(flowDateWeather({ flow_redetect: true, flow_date: '' }), 'cloud')
  assert.equal(flowDateWeather({ status: '已完成', target_type: 'I型跨膜' }), 'sun')
  assert.equal(flowDateWeather({ status: '已完成', target_type: '分泌型' }), '')
  assert.equal(flowDateWeather({ status: '已完成', target_type: '分泌型', flow_date: '2026-01-01' }), 'sun')
  assert.equal(flowDateWeather({ status: '已完成', target_type: 'I型跨膜', flow_redetect: true, flow_date: '' }), 'cloud')
  assert.equal(flowDateWeather({ status: '检测中', target_type: 'I型跨膜' }), 'sun')
  assert.equal(flowDateWeather({ target_type: '' }), 'sun')
  assert.equal(flowDateWeather({ target_type: ' 分泌型 ' }), '')
  assert.equal(flowDateWeather({ target_type: '分泌型', flow_redetect: true, flow_date: '' }), 'cloud')
  assert.equal(flowDateWeather({ flow_status: '流式待检测', flow_date: '' }), 'sun')
  assert.equal(flowDateWeather({ flow_status: '检测中' }), 'sun')
  assert.equal(flowDateWeather({ flow_recheck: true }), 'sun')
  assert.equal(synthesisPlanFlowStatus('2099-01-01', '2026-12-11'), '检测中')
  assert.equal(synthesisPlanFlowStatus('2026-12-11', '2026-12-11'), '检测中')
  assert.equal(synthesisPlanFlowStatus('2020-01-01', '2026-12-11'), '待做PPT')
  assert.equal(synthesisPlanFlowStatus('  ', '2026-12-11'), '')
  assert.equal(targetNameTone({ tumor_cell_line: ' Raji ', target_color: 'red' }), 'yellow')
  assert.equal(targetNameTone({ tumor_cell_line: ' Raji ', target_color: 'red', target_tb_cell: true }), 'yellow')
  assert.equal(targetNameTone({ tumor_cell_line: ' \n ', transient_cell_line: 'CHO', target_color: 'red' }), 'red')
  assert.equal(targetNameTone({ target_color: 'red', target_tb_cell: true }), 'red')
  assert.equal(targetNameTone({ target_color: 'orange', target_tb_cell: true }), 'orange')
  assert.equal(targetNameTone({ target_color: 'yellow', target_tb_cell: true }), 'yellow')
  assert.equal(targetNameTone({ target_tb_cell: true }), '')
  assert.equal(targetNameTone({ target_tb_cell: false }), '')
  assert.equal(targetNameTone({ transient_cell_line: 'CHO' }), '')
  assert.equal(normalizeCellLineText(' A \n\n B \r\n  '), 'A\nB')
  assert.equal(normalizeCellLineText('   '), '')
  assert.equal(cellLinePreview('41BB_RM_C_W_S1_202610\nCHO'), '41BB_RM_C_W_S1_202610\nCHO')
  assert.equal(cellLinePreview('A\n\nB\nC\nD'), 'A\nB\nC\nD')
})

test('详情合成订单里工单批次下面是合成备注，列表和筛选不加', () => {
  const order = EDITOR_SECTIONS.find((section) => section.title === '合成订单')
  const keys = order.fields.map((field) => field.key)
  assert.equal(keys[keys.indexOf('batch_label') + 1], 'synthesis_remark')
  const field = order.fields.find((item) => item.key === 'synthesis_remark')
  assert.equal(field.label, '合成备注')
  assert.equal(field.type, 'textarea')
  assert.equal(field.maxlength, 1000)
  assert.equal(field.wide, true)
  const arrival = EDITOR_SECTIONS.find((section) => section.title === '到货与验证')
  assert.equal(arrival.fields[0].key, 'arrival_count')
  assert.equal(WORKBENCH_COLUMNS.some((column) => column.key === 'synthesis_remark'), false)
  assert.equal(SHEET_COLUMNS.some((column) => column.key === 'synthesis_remark'), false)
  assert.equal(Boolean(HEADER_MENU_COLUMNS.synthesis_remark), false)
})

test('全阴整行红字，已取消整行蓝字，两个都占用蓝', () => {
  assert.equal(synthesisListRowClass({ id: 1, affinity_result: '全阴', status: '待检测' }), 'is-synthesis-row-red')
  assert.equal(synthesisListRowClass({ id: 2, affinity_result: '正常', status: '已取消' }), 'is-synthesis-row-blue')
  assert.equal(synthesisListRowClass({ id: 3, affinity_result: '全阴', status: '已取消' }), 'is-synthesis-row-blue')
  assert.equal(synthesisListRowClass({ id: 4, affinity_result: ' 全阴 ', status: '检测中' }), 'is-synthesis-row-red')
  assert.equal(synthesisListRowClass({ id: 5, affinity_result: '阳性极少', status: '已完成' }), '')
  assert.equal(synthesisListRowClass({ id: 6, status: '已取消' }, 6), 'is-editing is-synthesis-row-blue')
})

test('发货日期后展示快递单号，Excel 中只读', () => {
  for (const columns of [WORKBENCH_COLUMNS, SHEET_COLUMNS]) {
    const index = columns.findIndex(item => item.key === 'arrival_date')
    assert.equal(columns[index + 1].key, 'tracking_number')
  }
  assert.equal(SHEET_COLUMNS.find(item => item.key === 'tracking_number').edit, 'readonly')
})

test('重检日期在完成后仍按轮次显示，重复日期只显示一次', () => {
  const row = { flow_status: '已完成', flow_date: '2026-12-30', flow_plan_date: '2026-12-18',
    flow_plan_history: ['2026-12-18', '2026-12-23'], flow_plan_date_next: '2026-12-30' }
  assert.equal(flowPlanDateDisplay(row), '2026-12-18 / 2026-12-23 / 2026-12-30')
  assert.equal(flowPlanNextMode(row), false)
  assert.equal(flowPlanNextMode({ ...row, flow_date: '', flow_status: '未检测（重检）' }), true)
})
