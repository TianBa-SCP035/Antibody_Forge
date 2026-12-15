import assert from 'node:assert/strict'
import test from 'node:test'

import { nextOrderSort, orderFields } from './orderFields.ts'

test('细胞下单表格和表单按登记表的 16 列排列，各列独立取值', () => {
  assert.deepEqual(orderFields.map((field) => field.label), [
    '靶点', '登记日期', '项目编号', '下单人', '类别', '需求日期',
    '细胞名称', '需求量', '质粒名称', '检测需求', '质粒状态',
    '转感染系统1', '转感染系统2', '转感染系统3', '感染日期', '备注',
  ])
  assert.equal(new Set(orderFields.map((field) => field.key)).size, 16)
})

test('细胞下单的必填项和日期控件与其他文本列分开', () => {
  const required = orderFields.filter((field) => field.required)
  assert.deepEqual(required.map((field) => field.key), ['project_no', 'required_date', 'test_requirements'])
  assert.ok(required.every((field) => field.hint))
  const dates = orderFields.filter((field) => field.type === 'date')
  assert.deepEqual(dates.map((field) => field.key), ['registration_date', 'required_date', 'infection_date'])
})

test('除备注外的表头依次升序、降序、取消排序，切列从升序开始', () => {
  for (const { key } of orderFields) {
    if (key === 'remarks') continue
    const asc = nextOrderSort(key, null)
    assert.deepEqual(asc, { sort_field: key, sort_dir: 'asc' })
    const desc = nextOrderSort(key, asc)
    assert.deepEqual(desc, { sort_field: key, sort_dir: 'desc' })
    assert.equal(nextOrderSort(key, desc), null)
  }
  const current = nextOrderSort('project_no', null)
  assert.deepEqual(nextOrderSort('required_date', current), { sort_field: 'required_date', sort_dir: 'asc' })
  assert.equal(nextOrderSort('remarks', current), current)
  assert.equal(nextOrderSort('remarks', null), null)
})
