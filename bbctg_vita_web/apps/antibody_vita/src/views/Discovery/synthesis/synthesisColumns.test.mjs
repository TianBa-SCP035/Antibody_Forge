import assert from 'node:assert/strict'
import test from 'node:test'

import {
  RESULT_GROUPS,
  RESULT_PLACE_AFTER,
  RESULT_UPLOAD_KINDS,
  SHEET_COLUMNS,
  SHEET_HEADER_ALIASES,
  WORKBENCH_COLUMNS,
  slotShownKinds,
  synthesisListRowClass,
} from './synthesisColumns.js'

const column = (columns, key) => columns.find((item) => item.key === key)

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

test('全阴整行红字，已取消整行蓝字，两个都占用蓝', () => {
  assert.equal(synthesisListRowClass({ id: 1, affinity_result: '全阴', status: '待检测' }), 'is-synthesis-row-red')
  assert.equal(synthesisListRowClass({ id: 2, affinity_result: '正常', status: '已取消' }), 'is-synthesis-row-blue')
  assert.equal(synthesisListRowClass({ id: 3, affinity_result: '全阴', status: '已取消' }), 'is-synthesis-row-blue')
  assert.equal(synthesisListRowClass({ id: 4, affinity_result: ' 全阴 ', status: '检测中' }), 'is-synthesis-row-red')
  assert.equal(synthesisListRowClass({ id: 5, affinity_result: '阳性极少', status: '已完成' }), '')
  assert.equal(synthesisListRowClass({ id: 6, status: '已取消' }, 6), 'is-editing is-synthesis-row-blue')
})
