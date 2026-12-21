import assert from 'node:assert/strict'
import test from 'node:test'

import { handoffPickOpen } from './handoffPick.js'

const ROWS = [
  ['达普', ['dapu-plate', 'dapu-tube', 'dapu-tube-barcode']],
  ['Beacon', ['beacon-plate', 'both-plate']],
  ['噬菌体', ['phage-display', 'phage-ngs']],
  ['NGS', ['blood-retro', 'blood-other', 'plasma-nano', 'plasma-lite', 'plasma-direct', 'whole-cell-direct', 'external-sample']],
]

test('只有 NGS 时达普三个按钮都不可选', () => {
  for (const id of ['dapu-plate', 'dapu-tube', 'dapu-tube-barcode']) {
    assert.equal(handoffPickOpen(['NGS'], '达普', id), false, id)
  }
  for (const id of ROWS[3][1]) {
    assert.equal(handoffPickOpen(['NGS'], 'NGS', id), true, id)
  }
  assert.equal(handoffPickOpen(['NGS'], 'Beacon', 'beacon-plate'), false)
  assert.equal(handoffPickOpen(['NGS'], '噬菌体', 'phage-display'), false)
})

test('含达普时打管和打管加 Barcode 可选', () => {
  assert.equal(handoffPickOpen(['达普'], '达普', 'dapu-tube'), true)
  assert.equal(handoffPickOpen(['达普'], '达普', 'dapu-tube-barcode'), true)
  assert.equal(handoffPickOpen(['达普', 'NGS'], '达普', 'dapu-plate'), true)
  assert.equal(handoffPickOpen(['达普', 'NGS'], '达普', 'dapu-tube-barcode'), true)
  assert.equal(handoffPickOpen(['达普'], 'NGS', 'plasma-nano'), false)
})

test('筛选方式为空时四行都可选', () => {
  for (const [method, ids] of ROWS) {
    for (const id of ids) {
      assert.equal(handoffPickOpen([], method, id), true, `${method} ${id}`)
    }
  }
})

test('both-plate 仍要达普加 Beacon', () => {
  assert.equal(handoffPickOpen(['Beacon'], 'Beacon', 'both-plate'), false)
  assert.equal(handoffPickOpen(['达普'], 'Beacon', 'both-plate'), false)
  assert.equal(handoffPickOpen(['达普'], '达普', 'both-plate'), false)
  assert.equal(handoffPickOpen(['达普', 'Beacon'], 'Beacon', 'both-plate'), true)
  assert.equal(handoffPickOpen(['Beacon', '达普', 'NGS'], 'Beacon', 'both-plate'), true)
  assert.equal(handoffPickOpen(['Beacon'], 'Beacon', 'beacon-plate'), true)
})
