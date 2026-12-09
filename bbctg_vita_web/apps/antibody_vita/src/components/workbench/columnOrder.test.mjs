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
