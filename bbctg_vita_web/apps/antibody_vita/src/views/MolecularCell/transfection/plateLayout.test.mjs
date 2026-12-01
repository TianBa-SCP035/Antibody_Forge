import assert from 'node:assert/strict'
import test from 'node:test'

import { platesFromItems } from './plateLayout.js'

function names(count) {
  return Array.from({ length: count }, (_, index) => ({
    protein_name: `P${index + 1}`,
    heavy_chain: `H${index + 1}`,
    light_chain: index % 2 ? `L${index + 1}` : '',
  }))
}

test('按列竖向填充，A1 到 H1 之后是 A2', () => {
  const [plate] = platesFromItems(names(9))
  const column1 = plate.rows.map((row) => row.wells[0].name)
  assert.deepEqual(column1, ['P1', 'P2', 'P3', 'P4', 'P5', 'P6', 'P7', 'P8'])
  assert.equal(plate.rows[0].wells[1].name, 'P9')
  assert.equal(plate.rows[1].wells[1].name, '')
  assert.equal(plate.rows[0].wells[0].label, 'A1')
  assert.equal(plate.rows[7].wells[1].label, 'H2')
  assert.equal(plate.rows[0].wells[0].title, 'P1 · H1')
  assert.equal(plate.rows[1].wells[0].title, 'P2 · H2 · L2')
})

test('超过 96 个从下一板的 A1 继续', () => {
  const plates = platesFromItems(names(97))
  assert.equal(plates.length, 2)
  assert.equal(plates[0].rows[7].wells[11].name, 'P96')
  assert.equal(plates[1].no, 2)
  assert.equal(plates[1].rows[0].wells[0].name, 'P97')
  assert.equal(plates[1].rows[1].wells[0].name, '')
})

test('没有蛋白时不排板', () => {
  assert.deepEqual(platesFromItems([]), [])
  assert.deepEqual(platesFromItems(null), [])
})
