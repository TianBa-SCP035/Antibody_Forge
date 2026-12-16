import assert from 'node:assert/strict'
import test from 'node:test'

import { CONTROL_PLATE_MARKS, absorbanceCount, conclusionCsv, conclusionRows, displayDilutions, summaryRow, summarySheetRows } from './productPlate.js'

test('嵌入对照板列号上方固定标 NC、ISO、PC1、PC2', () => {
  assert.deepEqual(CONTROL_PLATE_MARKS, ['', 'NC', 'NC', '', 'ISO', 'ISO', '', 'PC1', 'PC1', '', 'PC2', 'PC2'])
})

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

test('汇总表对照板不写阳性，检测板按有数字的孔算阳性率，没导入写未导入', () => {
  const matrix = [
    [0.05, 0.2, null, 1.2],
    [null, null, '', 0.4],
  ]
  const positive = [
    [false, false, false, true],
    [false, false, false, false],
  ]
  const control = summaryRow('对照板', { original_name: 'IFNA-H-对照板.xlsx' }, {
    control: true,
    matrix,
    positive,
  })
  assert.deepEqual(control, { plate: '对照板', file: 'IFNA-H-对照板.xlsx', positive: '—', rate: '—' })
  const detected = summaryRow('板1', { original_name: 'IFNA-H-BC-6.xlsx' }, { matrix, positive })
  assert.equal(absorbanceCount(matrix), 4)
  assert.equal(detected.positive, '1')
  assert.equal(detected.rate, '25.0%')
  const missing = summaryRow('板2', null, {})
  assert.deepEqual(missing, { plate: '板2', file: '未导入', positive: '—', rate: '—' })
  const namedEmpty = summaryRow('板2', { original_name: 'IFNA-H-BC-7.xlsx' }, { matrix: [[null]], positive: null })
  assert.equal(namedEmpty.file, 'IFNA-H-BC-7.xlsx')
  assert.equal(namedEmpty.positive, '—')
  assert.equal(namedEmpty.rate, '—')
  const noMask = summaryRow('板1', { original_name: 'IFNA-H-BC-6.xlsx' }, {
    matrix: [[0.2, null, 1.2]],
    positive: null,
  })
  assert.equal(noMask.positive, '—')
  assert.equal(noMask.rate, '—')
  assert.deepEqual(summarySheetRows([control, detected, missing])[0], ['板号', '文件', '阳性孔', '阳性率'])
  assert.equal(JSON.stringify(summarySheetRows([detected])).includes('0.50'), false)
})
