import assert from 'node:assert/strict'
import test from 'node:test'

import { CONTROL_PLATE_MARKS, aboveThreshold, absorbanceCount, conclusionCsv, conclusionRows, controlNcThreshold, displayDilutions, positiveMask, summaryRow, summarySheetRows } from './productPlate.js'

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

test('嵌入板按固定 A2、A3 平均的两倍判阳，ISO 和等于阈值都不算', () => {
  const matrix = [[0.05, 0.05, 0.05, 0.1, 0.01, 9, null, 2.5, null, null, null, null]]
  assert.equal(controlNcThreshold(matrix), 0.1)
  assert.equal(controlNcThreshold([[null, '', 0.2, 0.01]]), 0.4)
  assert.equal(controlNcThreshold([[0.01, null, null]]), null)
  assert.equal(controlNcThreshold(null), null)
  const mask = positiveMask(matrix, controlNcThreshold(matrix))
  assert.equal(mask[0][0], false)
  assert.equal(mask[0][1], false)
  assert.equal(mask[0][3], false)
  assert.equal(mask[0][4], false)
  assert.equal(aboveThreshold(0.1, 0.1), false)
  assert.equal(mask[0][5], true)
  assert.equal(mask[0][7], true)
  assert.equal(positiveMask(matrix, null), null)
  const detected = summaryRow('板1', { original_name: 'IFNA-H-BC-6.xlsx' }, { matrix, positive: mask })
  assert.equal(detected.positive, '2')
  const control = summaryRow('对照板', { original_name: 'IFNA-H-对照板.xlsx' }, {
    control: true,
    matrix,
    positive: mask,
  })
  assert.equal(control.positive, '—')
  assert.equal(control.rate, '—')
  const noNc = summaryRow('板1', { original_name: 'IFNA-H-BC-6.xlsx' }, {
    matrix,
    positive: positiveMask(matrix, controlNcThreshold([[0.2, null, null]])),
  })
  assert.equal(noNc.positive, '—')
  assert.equal(noNc.rate, '—')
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
  assert.deepEqual(summarySheetRows([control, detected, missing]), [
    ['板号', 'IFNA-H-对照板', 'IFNA-H-BC-6', '未导入'],
    ['阳性孔', '—', '1', '—'],
    ['阳性率', '—', '25.0%', '—'],
  ])
  assert.deepEqual(summarySheetRows([namedEmpty])[0], ['板号', 'IFNA-H-BC-7'])
  assert.equal(summarySheetRows([{ file: 'IFNA-H-BC-6.XLSX', positive: '2', rate: '10.0%' }])[0][1], 'IFNA-H-BC-6')
  assert.equal(summarySheetRows([detected])[0].includes('文件'), false)
  assert.equal(JSON.stringify(summarySheetRows([detected])).includes('0.50'), false)
})

test('后续空白稀释度行也是阳性时保留前序最高稀释度，全无稀释度文本才回退为阳性', () => {
  const positive = Array.from({ length: 8 }, () => Array(12).fill(false))
  positive[6][3] = true
  positive[7][3] = true
  positive[7][4] = true
  const rows = conclusionRows({
    headers: ['', 'NC', 'NC', '', '样品2', '', '', '', '', '', '', ''],
    matrix: [
      [0.05, 0.05, 0.05, 1.8, 1.5, null, null, null, null, null, null, null],
    ],
    positive,
    dilutions: ['100', '500', '2500', '12500', '62500', '312500', '1562500', ''],
  })
  const byColumn = Object.fromEntries(rows.map((row) => [row.column, row]))
  assert.equal(byColumn['4'].result, '1562500')
  assert.equal(byColumn['5'].result, '阳性')
})
