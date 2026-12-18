import assert from 'node:assert/strict'
import test from 'node:test'

import { createColumnOrder } from '#/components/workbench/columnOrder.js'

import {
  EDITOR_SECTIONS,
  PLACE_MISSING_AFTER,
  PLAN_STATUS_OPTIONS,
  SHEET_COLUMNS,
  VIEW_PREFS_KEY,
  WORKBENCH_COLUMNS,
  plateCellText,
  plateViewBlocks,
  plateViewKeys,
} from './discoveryColumns.js'

function keys(columns) {
  return columns.map((column) => column.key)
}

test('状态下拉可多选，待检测三态排在待测序和已完成之间', () => {
  assert.deepEqual(PLAN_STATUS_OPTIONS, [
    '规划中',
    '待冲击',
    '待剖鼠',
    '待建库',
    '待噬菌体',
    '待测序',
    '待检测',
    '检测中',
    '检测完成',
    '结题',
    '已完成',
    '已取消',
    '单细胞',
  ])
})

test('工作台视图在靶点批号后默认显示阳性细胞数和板号，多行不走单行省略', () => {
  const order = keys(WORKBENCH_COLUMNS)
  const at = order.indexOf('target_batch_no')
  assert.deepEqual(order.slice(at, at + 3), ['target_batch_no', 'positive_cell_count', 'plate_nos'])
  for (const key of ['positive_cell_count', 'plate_nos']) {
    const column = WORKBENCH_COLUMNS.find((item) => item.key === key)
    assert.equal(column.defaultVisible, true)
    assert.equal(column.keepLineBreaks, undefined)
    assert.equal(column.showOverflowTooltip, undefined)
  }
  assert.equal(WORKBENCH_COLUMNS.find((item) => item.key === 'positive_cell_count').className, 'positive-cell-count-cell')
  assert.equal(WORKBENCH_COLUMNS.find((item) => item.key === 'plate_nos').className, 'plate-nos-cell')
})

test('旧列序没有这两列时插在靶点批号后面，已经排过的位置保持不动', () => {
  assert.equal(VIEW_PREFS_KEY, 'discoveryWorkbenchViewPrefs.v4')
  assert.deepEqual(PLACE_MISSING_AFTER, {
    target_batch_no: 'prior_screening',
    positive_cell_count: 'target_batch_no',
    plate_nos: 'positive_cell_count',
  })
  const order = createColumnOrder('discovery-workbench-columns', WORKBENCH_COLUMNS, {
    pinFirstKey: 'sort_order',
    pinLastKey: 'actions',
    placeMissingAfter: PLACE_MISSING_AFTER,
  })
  assert.deepEqual(keys(order.merge([])), keys(WORKBENCH_COLUMNS))
  const cached = keys(WORKBENCH_COLUMNS).filter((key) => key !== 'positive_cell_count' && key !== 'plate_nos')
  const merged = keys(order.merge(cached))
  const at = merged.indexOf('target_batch_no')
  assert.deepEqual(merged.slice(at, at + 4), ['target_batch_no', 'positive_cell_count', 'plate_nos', 'boost_antigen'])
  const kept = keys(order.merge([...cached.slice(0, -1), 'positive_cell_count', 'plate_nos', 'actions']))
  assert.deepEqual(kept.slice(-4), ['boost_cells', 'positive_cell_count', 'plate_nos', 'actions'])
})

test('Excel 仍是既往筛选、靶点批号、阳性细胞数、板号，详情字段顺序不动', () => {
  const sheet = keys(SHEET_COLUMNS)
  const at = sheet.indexOf('prior_screening')
  assert.deepEqual(sheet.slice(at, at + 4), ['prior_screening', 'target_batch_no', 'positive_cell_count', 'plate_nos'])
  const sheetOrder = createColumnOrder('discovery-sheet-columns', SHEET_COLUMNS, {
    pinFirstKey: 'sort_order',
    placeMissingAfter: PLACE_MISSING_AFTER,
  })
  assert.deepEqual(keys(sheetOrder.merge([])), sheet)
  const screening = EDITOR_SECTIONS.find((section) => section.title === '筛选')
  assert.deepEqual(screening.fields.map((field) => field.key), [
    'screening_methods',
    'immune_antigen',
    'screening_antigen',
    'prior_screening',
    'serum_titer',
    'positive_cell_count',
    'target_batch_no',
    'plate_nos',
  ])
})

test('板号格按原文显示，对检测单时才把续号拆开', () => {
  assert.equal(plateCellText('20261119-C1q-BC-1,2,3,4,5'), '20261119-C1q-BC-1,2,3,4,5')
  assert.equal(plateCellText('20231208-CD3-B4,B3\n/\n板号从1开始'), '20231208-CD3-B4,B3\n/\n板号从1开始')
  assert.equal(plateCellText(null), '')
  assert.deepEqual(plateViewBlocks('20261119-C1q-BC-1,2,3,4,5'), [
    { text: '20261119-C1q-BC-1', plate: 'C1q-BC-1' },
    { text: '20261119-C1q-BC-2', plate: 'C1q-BC-2' },
    { text: '20261119-C1q-BC-3', plate: 'C1q-BC-3' },
    { text: '20261119-C1q-BC-4', plate: 'C1q-BC-4' },
    { text: '20261119-C1q-BC-5', plate: 'C1q-BC-5' },
  ])
  assert.deepEqual(plateViewKeys('20261119-C1q-BC-1,2,3,4,5'), [
    'C1q-BC-1',
    'C1q-BC-2',
    'C1q-BC-3',
    'C1q-BC-4',
    'C1q-BC-5',
  ])
  assert.deepEqual(plateViewBlocks('20261123-ACVR2A&ACVR2B-D-32,33'), [
    { text: '20261123-ACVR2A&ACVR2B-D-32', plate: 'ACVR2A&ACVR2B-D-32' },
    { text: '20261123-ACVR2A&ACVR2B-D-33', plate: 'ACVR2A&ACVR2B-D-33' },
  ])
  assert.deepEqual(plateViewBlocks('20261122-IL36R-BC-20'), [
    { text: '20261122-IL36R-BC-20', plate: 'IL36R-BC-20' },
  ])
  assert.deepEqual(plateViewBlocks('20231208-CD3-B4,B3\n/\n板号从1开始'), [
    { text: '20231208-CD3-B4', plate: 'CD3-B4' },
    { text: '20231208-CD3-B3', plate: 'CD3-B3' },
    { text: '/', plate: '' },
    { text: '板号从1开始', plate: '' },
  ])
  assert.deepEqual(plateViewBlocks('20200101-Xen-PL1'), [{ text: '20200101-Xen-PL1', plate: '' }])
  assert.deepEqual(plateViewBlocks(''), [])
  assert.deepEqual(plateViewKeys('20261123-ACVR2A&ACVR2B-D-32,33'), [
    'ACVR2A&ACVR2B-D-32',
    'ACVR2A&ACVR2B-D-33',
  ])
  assert.deepEqual(plateViewKeys('20231208-CD3-B4,B3\n/\n板号从1开始'), ['CD3-B4', 'CD3-B3'])
  assert.deepEqual(plateViewKeys(''), [])
  assert.deepEqual(plateViewKeys('/'), [])
})
