import assert from 'node:assert/strict'
import test from 'node:test'

import { compareMouseId, mouseSampleCode } from './titerMouseSelect.js'

test('排机样本号带上归类鼠型，已有前缀不再重复', () => {
  assert.equal(mouseSampleCode('RM', '12'), 'RM-12')
  assert.equal(mouseSampleCode('RM-KO', '3'), 'RM-KO-3')
  assert.equal(mouseSampleCode('RM', 'RM-12'), 'RM-12')
  assert.equal(mouseSampleCode('小鼠', '12'), '12')
  assert.equal(mouseSampleCode('', '12'), '12')
})

test('小鼠ID按数值从小到大，区间号不拆开', () => {
  const ids = ['A10', '2', 'A2', '10', '2956-2960', ''];
  ids.sort(compareMouseId);
  assert.deepEqual(ids, ['2', '10', '2956-2960', 'A2', 'A10', '']);
})
