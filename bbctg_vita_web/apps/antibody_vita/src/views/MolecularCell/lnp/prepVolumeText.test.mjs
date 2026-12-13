import assert from 'node:assert/strict'
import test from 'node:test'

import { showPrepVolume } from './prepVolumeText.js'

test('空和横线仍显示空', () => {
  assert.equal(showPrepVolume(null), '—')
  assert.equal(showPrepVolume(undefined), '—')
  assert.equal(showPrepVolume(''), '—')
  assert.equal(showPrepVolume('   '), '—')
  assert.equal(showPrepVolume('-'), '—')
  assert.equal(showPrepVolume('—'), '—')
  assert.equal(showPrepVolume(' - '), '—')
})

test('数字/数字补 ug 和 ul，已带单位的保持', () => {
  assert.equal(showPrepVolume('20/50'), '20ug/50ul')
  assert.equal(showPrepVolume('20 / 50'), '20ug/50ul')
  assert.equal(showPrepVolume('  20/ 50 '), '20ug/50ul')
  assert.equal(showPrepVolume('2.5/50'), '2.5ug/50ul')
  assert.equal(showPrepVolume('20/100'), '20ug/100ul')
  assert.equal(showPrepVolume('20ug/50ul'), '20ug/50ul')
  assert.equal(showPrepVolume('2.5ug/50ul'), '2.5ug/50ul')
  assert.equal(showPrepVolume('20ug/100ul'), '20ug/100ul')
})

test('对不上两段数字的保持原文', () => {
  assert.equal(showPrepVolume('300/29ug'), '300/29ug')
  assert.equal(showPrepVolume('20UG/50UL'), '20UG/50UL')
  assert.equal(showPrepVolume('200ul'), '200ul')
  assert.equal(showPrepVolume('20/50/1'), '20/50/1')
  assert.equal(showPrepVolume('20 ug/50 ul'), '20 ug/50 ul')
})
