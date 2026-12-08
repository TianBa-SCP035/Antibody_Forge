import assert from 'node:assert/strict'
import test from 'node:test'

import { showGroupAPlaceButton } from './groupAPlace.js'

test('改造单有下单权限才显示按钮', () => {
  const row = { id: 7, order_kind: '改造' }
  assert.equal(showGroupAPlaceButton(row, true), true)
  assert.equal(showGroupAPlaceButton({ id: 7, order_kind: ' 改造 ' }, true), true)
})

test('非改造单没有这个按钮', () => {
  assert.equal(showGroupAPlaceButton({ id: 7, order_kind: '常规合成', supply_mode: '内部转染' }, true), false)
  assert.equal(showGroupAPlaceButton({ id: 8, order_kind: '常规合成', supply_mode: '改亚型' }, true), false)
  assert.equal(showGroupAPlaceButton({ id: 9, order_kind: '' }, true), false)
  assert.equal(showGroupAPlaceButton({ id: 10 }, true), false)
})

test('没有下单权限看不到按钮', () => {
  assert.equal(showGroupAPlaceButton({ id: 7, order_kind: '改造' }, false), false)
  assert.equal(showGroupAPlaceButton({ id: 7, order_kind: '改造' }, undefined), false)
})

test('还没保存的改造草稿不显示按钮', () => {
  assert.equal(showGroupAPlaceButton({ order_kind: '改造' }, true), false)
  assert.equal(showGroupAPlaceButton(null, true), false)
})
