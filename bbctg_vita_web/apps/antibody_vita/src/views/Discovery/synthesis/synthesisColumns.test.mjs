import assert from 'node:assert/strict'
import test from 'node:test'

import {
  RESULT_GROUPS,
  SHEET_COLUMNS,
  SHEET_HEADER_ALIASES,
  WORKBENCH_COLUMNS,
  synthesisListRowClass,
} from './synthesisColumns.js'

const column = (columns, key) => columns.find((item) => item.key === key)

test('数据列叫亲和力总结，上传列仍叫亲和力结果', () => {
  assert.equal(column(WORKBENCH_COLUMNS, 'affinity_result').label, '亲和力总结')
  assert.equal(column(SHEET_COLUMNS, 'affinity_result').label, '亲和力总结')
  assert.equal(RESULT_GROUPS.find((group) => group.key === 'affinity_excel_result').label, '亲和力结果')
  assert.equal(SHEET_HEADER_ALIASES['亲和力结果'], 'affinity_result')
})

test('全阴整行红字，已取消整行蓝字，两个都占用蓝', () => {
  assert.equal(synthesisListRowClass({ id: 1, affinity_result: '全阴', status: '待检测' }), 'is-synthesis-row-red')
  assert.equal(synthesisListRowClass({ id: 2, affinity_result: '正常', status: '已取消' }), 'is-synthesis-row-blue')
  assert.equal(synthesisListRowClass({ id: 3, affinity_result: '全阴', status: '已取消' }), 'is-synthesis-row-blue')
  assert.equal(synthesisListRowClass({ id: 4, affinity_result: ' 全阴 ', status: '检测中' }), 'is-synthesis-row-red')
  assert.equal(synthesisListRowClass({ id: 5, affinity_result: '阳性极少', status: '已完成' }), '')
  assert.equal(synthesisListRowClass({ id: 6, status: '已取消' }, 6), 'is-editing is-synthesis-row-blue')
})
