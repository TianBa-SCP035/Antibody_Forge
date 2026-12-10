import assert from 'node:assert/strict'
import test from 'node:test'

const { createColumnOrder } = await import('./columnOrder.js')

const COLUMNS = [
  { key: 'plate_no', label: '板号' },
  { key: 'corrected_plate_no', label: '校正板号' },
  { key: 'rna', label: 'RNA' },
]

function keys(columns) {
  return columns.map((column) => column.key)
}

test('cached order without the new column keeps it beside the anchor', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS, {
    placeMissingAfter: { corrected_plate_no: 'plate_no' },
  })
  assert.deepEqual(
    keys(order.merge(['plate_no', 'rna'])),
    ['plate_no', 'corrected_plate_no', 'rna'],
  )
})

test('a saved position of the new column is kept', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS, {
    placeMissingAfter: { corrected_plate_no: 'plate_no' },
  })
  assert.deepEqual(
    keys(order.merge(['plate_no', 'rna', 'corrected_plate_no'])),
    ['plate_no', 'rna', 'corrected_plate_no'],
  )
})

test('empty cache keeps the default order', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS, {
    placeMissingAfter: { corrected_plate_no: 'plate_no' },
  })
  assert.deepEqual(keys(order.merge([])), ['plate_no', 'corrected_plate_no', 'rna'])
})

test('without an anchor, a new column still appends', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS)
  assert.deepEqual(keys(order.merge(['plate_no', 'rna'])), ['plate_no', 'rna', 'corrected_plate_no'])
})

test('saved order moves an existing column to the anchor and keeps the rest', () => {
  const order = createColumnOrder('legacy-columns', [
    { key: 'project_code', label: '项目编号' },
    { key: 'target_name', label: '靶点' },
    { key: 'priority', label: '优先级' },
    { key: 'status', label: '状态' },
    { key: 'owner', label: '负责人' },
  ], {
    placeAfter: { priority: 'target_name' },
  })
  assert.deepEqual(
    keys(order.merge(['project_code', 'owner', 'priority', 'status', 'target_name'])),
    ['project_code', 'owner', 'status', 'target_name', 'priority'],
  )
})

test('synthesis result columns missing from a saved order snap back beside their anchors', () => {
  const columns = [
    { key: 'affinity_date', label: '亲和力日期' },
    { key: 'affinity_result', label: '亲和力结果' },
    { key: 'flow_date', label: '流式日期' },
    { key: 'selection_method', label: '挑选方式' },
    { key: 'owner', label: '负责人' },
    { key: 'remark', label: '检测备注' },
    { key: 'affinity_excel_result', label: '亲和力结果（上传）' },
    { key: 'affinity_positive_rate', label: '亲和力阳性率' },
    { key: 'affinity_raw_data', label: '原始数据' },
    { key: 'flow_result', label: '流式结果' },
    { key: 'flow_positive_rate', label: '流式阳性率' },
    { key: 'func_exp', label: '功能实验' },
    { key: 'protein_affinity', label: '蛋白亲和力' },
  ]
  const placeAfter = {
    affinity_excel_result: 'affinity_date',
    affinity_result: 'affinity_excel_result',
    affinity_positive_rate: 'affinity_result',
    affinity_raw_data: 'affinity_positive_rate',
    flow_result: 'flow_date',
    flow_positive_rate: 'flow_result',
    func_exp: 'owner',
    protein_affinity: 'func_exp',
  }
  const order = createColumnOrder('synthesis-result-columns', columns, { placeAfter })
  assert.deepEqual(
    keys(order.merge(['affinity_date', 'affinity_result', 'flow_date', 'selection_method', 'owner', 'remark'])),
    [
      'affinity_date', 'affinity_excel_result', 'affinity_result', 'affinity_positive_rate', 'affinity_raw_data',
      'flow_date', 'flow_result', 'flow_positive_rate', 'selection_method', 'owner', 'func_exp', 'protein_affinity', 'remark',
    ],
  )
})

test('placeAfter leaves a column that is already beside the anchor', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS, {
    placeAfter: { corrected_plate_no: 'plate_no' },
  })
  assert.deepEqual(
    keys(order.merge(['plate_no', 'corrected_plate_no', 'rna'])),
    ['plate_no', 'corrected_plate_no', 'rna'],
  )
})
