import assert from 'node:assert/strict'
import test from 'node:test'

import { isoDate, mondayKey, mondayOf, weekRangeLabel } from './calendarWeek.js'

test('周一到周日使用同一周键，跨年不偏移，日期对象保持不变', () => {
  const sunday = new Date(2027, 0, 3, 23, 59)
  assert.equal(isoDate(mondayOf(sunday)), '2026-12-28')
  assert.equal(isoDate(sunday), '2027-01-03')
  assert.equal(mondayKey('2027-01-04'), '2027-01-04')
  assert.equal(weekRangeLabel('2026-12-28'), '12/28-1/3')
  assert.equal(weekRangeLabel('2026-12-28', '.'), '12.28-1.3')
})

test('恢复筛选时拒绝不存在的日期', () => {
  assert.equal(mondayKey('2026-02-29'), '')
  assert.equal(mondayKey('2024-02-29'), '2024-02-26')
  assert.equal(mondayKey(''), '')
})
