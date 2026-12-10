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

test('placeAfter leaves a column that is already beside the anchor', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS, {
    placeAfter: { corrected_plate_no: 'plate_no' },
  })
  assert.deepEqual(
    keys(order.merge(['plate_no', 'corrected_plate_no', 'rna'])),
    ['plate_no', 'corrected_plate_no', 'rna'],
  )
})
