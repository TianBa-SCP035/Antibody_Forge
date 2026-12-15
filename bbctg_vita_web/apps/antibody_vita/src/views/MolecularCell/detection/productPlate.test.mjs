import assert from 'node:assert/strict'
import test from 'node:test'

import { conclusionCsv, conclusionRows, displayDilutions } from './productPlate.js'

test('文件板没有稀释度时用默认八行，手填空着不补', () => {
  assert.deepEqual(displayDilutions(['', '', '', '', '', '', '', ''], true)[0], '100')
  assert.equal(displayDilutions(['', '', '', '', '', '', '', ''], true)[6], '1562500')
  assert.equal(displayDilutions(['20', ''], false)[0], '20')
  assert.equal(displayDilutions(['', '', '', '', '', '', '', ''], false)[0], '')
})

test('结论按同一阈值的阳性孔取最后一行稀释度，等于阈值不算', () => {
  const positive = Array.from({ length: 8 }, () => Array(12).fill(false))
  positive[0][3] = true
  positive[2][3] = true
  positive[0][7] = true
  const rows = conclusionRows({
    headers: ['', 'NC', 'NC', '', 'ISO', '', '', 'PC1', '', '', 'PC2', ''],
    matrix: [
      [0.05, 0.05, 0.05, 0.11, null, null, null, 2.5, null, null, null, null],
    ],
    positive,
    dilutions: ['100', '500', '2500', '', '', '', '', ''],
  })
  const byColumn = Object.fromEntries(rows.map((row) => [row.column, row]))
  assert.equal(byColumn['2'].mark, 'NC')
  assert.equal(byColumn['2'].result, '阴性')
  assert.equal(byColumn['4'].mark, '样品')
  assert.equal(byColumn['4'].result, '2500')
  assert.equal(byColumn['8'].mark, 'PC1')
  assert.equal(byColumn['8'].result, '100')
  assert.equal(byColumn['5'].mark, 'ISO')
  assert.equal(byColumn['6'], undefined)
  const csv = conclusionCsv(rows)
  assert.match(csv, /^\uFEFF列,标记,结论\n/)
  assert.match(csv, /4,样品,2500/)
})
