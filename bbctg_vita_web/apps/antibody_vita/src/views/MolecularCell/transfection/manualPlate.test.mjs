import assert from 'node:assert/strict'
import test from 'node:test'

import { manualRowsFromSheet, manualRowsFromWorkbook } from './manualPlate.js'

test('第一行固定四列，空行跳过，行号按表内行号', () => {
  const rows = [
    ['位置', '抗体名称', '重链名称', '轻链名称', '备注'],
    ['H1-A1', 'Ab1', 'H1', 'L1'],
    ['', '', '', ''],
    ['H2-B3', 'Ab2', '', ''],
  ]
  assert.deepEqual(manualRowsFromSheet(rows), {
    header: ['位置', '抗体名称', '重链名称', '轻链名称'],
    items: [
      { row: 2, position: 'H1-A1', protein_name: 'Ab1', heavy_chain: 'H1', light_chain: 'L1' },
      { row: 4, position: 'H2-B3', protein_name: 'Ab2', heavy_chain: '', light_chain: '' },
    ],
  })
})

test('表头不在第一行或列名不对就拒绝', () => {
  assert.throws(
    () => manualRowsFromSheet([['说明'], ['位置', '抗体名称', '重链名称', '轻链名称'], ['H1-A1', 'Ab1', 'H', 'L']]),
    /表头必须是第一行/,
  )
  assert.throws(() => manualRowsFromSheet([['位置', '蛋白名称', '重链名称', '轻链名称']]), /表头必须是第一行/)
})

test('没有抗体行就拒绝，只读第一张表', () => {
  assert.throws(() => manualRowsFromSheet([['位置', '抗体名称', '重链名称', '轻链名称'], []]), /文件里没有抗体/)
  const book = {
    SheetNames: ['空', '有'],
    Sheets: {
      空: {},
      有: {},
    },
  }
  assert.throws(
    () => manualRowsFromWorkbook(book, () => ({ rows: [['位置', '抗体名称', '重链名称', '轻链名称']] })),
    /文件里没有抗体/,
  )
})
