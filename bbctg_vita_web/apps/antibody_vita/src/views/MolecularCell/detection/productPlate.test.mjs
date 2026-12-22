import assert from 'node:assert/strict'
import test from 'node:test'

import { CONTROL_PLATE_MARKS, ELISA_CONTROL_PLATE_MARKS, FACS_POSITIVE_THRESHOLD, aboveThreshold, absorbanceCount, conclusionCsv, conclusionRows, controlMarkStyle, controlNcRow, controlNcThreshold, detectionResultBook, detectionWellRows, displayDilutions, facsCellHeader, facsSpeciesHeaders, matchPlateLabel, mergeWellOverrides, plateGridBox, platePairKey, positiveMask, resolvedMask, speciesHeaders, summaryRow, summarySheetRows, storedWellTotal, wellTotal } from './productPlate.js'

test('FACS 对照板列号上方固定标 NC、ISO、PC1 与 Tag、PC2', () => {
  assert.deepEqual(CONTROL_PLATE_MARKS, [
    { text: '', span: 1 },
    { text: 'NC', span: 1 },
    { text: 'NC', span: 1 },
    { text: '', span: 1 },
    { text: 'ISO', span: 1 },
    { text: 'ISO', span: 1 },
    { text: '', span: 1 },
    { text: 'PC1', tag: 'Tag', span: 1 },
    { text: 'PC1', tag: 'Tag', span: 1 },
    { text: '', span: 1 },
    { text: 'PC2', span: 1 },
    { text: 'PC2', span: 1 },
  ])
  assert.equal(CONTROL_PLATE_MARKS.reduce((sum, mark) => sum + mark.span, 0), 12)
  assert.equal(CONTROL_PLATE_MARKS.filter((mark) => mark.tag).length, 2)
  assert.deepEqual(CONTROL_PLATE_MARKS[7], { text: 'PC1', tag: 'Tag', span: 1 })
  assert.deepEqual(CONTROL_PLATE_MARKS[8], { text: 'PC1', tag: 'Tag', span: 1 })
})

test('ELISA 对照板第8、9列只标 PC1，不带 Tag', () => {
  assert.deepEqual(ELISA_CONTROL_PLATE_MARKS, [
    { text: '', span: 1 },
    { text: 'NC', span: 1 },
    { text: 'NC', span: 1 },
    { text: '', span: 1 },
    { text: 'ISO', span: 1 },
    { text: 'ISO', span: 1 },
    { text: '', span: 1 },
    { text: 'PC1', span: 1 },
    { text: 'PC1', span: 1 },
    { text: '', span: 1 },
    { text: 'PC2', span: 1 },
    { text: 'PC2', span: 1 },
  ])
  assert.equal(ELISA_CONTROL_PLATE_MARKS.reduce((sum, mark) => sum + mark.span, 0), 12)
  assert.equal(ELISA_CONTROL_PLATE_MARKS.filter((mark) => mark.tag).length, 0)
  assert.deepEqual(ELISA_CONTROL_PLATE_MARKS[7], { text: 'PC1', span: 1 })
  assert.deepEqual(ELISA_CONTROL_PLATE_MARKS[8], { text: 'PC1', span: 1 })
  assert.equal(ELISA_CONTROL_PLATE_MARKS[7].tag, undefined)
  assert.equal(ELISA_CONTROL_PLATE_MARKS[8].tag, undefined)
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

test('嵌入板按检测靶标选对照板 NC 孔，平均的两倍判阳，ISO 和等于阈值都不算', () => {
  const matrix = [[0.05, 0.05, 0.05, 0.1, 0.01, 9, null, 2.5, null, null, null, null]]
  assert.equal(controlNcThreshold(matrix), 0.1)
  assert.equal(controlNcThreshold([[null, '', 0.2, 0.01]]), 0.4)
  assert.equal(controlNcThreshold([[0.01, null, null]]), null)
  assert.equal(controlNcThreshold(null), null)
  const species = Array.from({ length: 8 }, () => Array(12).fill(null))
  species[0][1] = 0.05
  species[0][2] = 0.05
  species[2][1] = 0.2
  species[2][2] = 0.2
  species[4][1] = 0.3
  species[4][2] = 0.3
  species[6][1] = 0.4
  species[6][2] = 0.4
  species[0][4] = 9
  species[0][7] = 8
  assert.equal(controlNcRow('HumanNBTR2-his'), 0)
  assert.equal(controlNcRow('CynoNBTR2-his'), 2)
  assert.equal(controlNcRow('mouseNBTR2-his'), 4)
  assert.equal(controlNcRow('DOG-his'), 6)
  assert.equal(controlNcRow('catNBTR2-his'), 0)
  assert.equal(controlNcRow('猫NBTR2-his'), 0)
  assert.equal(controlNcRow(''), 0)
  assert.equal(controlNcRow('CynoNBTR2-his', 'RABBIT'), 0)
  assert.equal(controlNcThreshold(species, 'HumanNBTR2-his'), 0.1)
  assert.equal(controlNcThreshold(species, 'CynoNBTR2-his'), 0.4)
  assert.equal(controlNcThreshold(species, 'MouseNBTR2-his'), 0.6)
  assert.equal(controlNcThreshold(species, 'dogNBTR2-his'), 0.8)
  assert.equal(controlNcThreshold(species, 'CAT-his'), 0.1)
  assert.equal(controlNcThreshold(species, '猫-his'), 0.1)
  assert.equal(controlNcThreshold(species, ''), 0.1)
  assert.equal(controlNcThreshold(species, 'CynoNBTR2-his', 'RABBIT'), 0.1)
  assert.equal(controlNcThreshold(species, 'CynoNBTR2-his', 'Trianni Tac'), 0.4)
  species[2][2] = null
  assert.equal(controlNcThreshold(species, 'CynoNBTR2-his'), 0.4)
  species[2][1] = null
  assert.equal(controlNcThreshold(species, 'CynoNBTR2-his'), null)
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

test('汇总表对照板不写阳性，检测板阳性率默认除以 96，没导入写未导入', () => {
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
  assert.equal(detected.rate, '1.0%')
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
    ['阳性率', '—', '1.0%', '—'],
  ])
  assert.deepEqual(summarySheetRows([namedEmpty])[0], ['板号', 'IFNA-H-BC-7'])
  assert.equal(summarySheetRows([{ file: 'IFNA-H-BC-6.XLSX', positive: '2', rate: '10.0%' }])[0][1], 'IFNA-H-BC-6')
  assert.equal(summarySheetRows([{ file: 'B.xls', positive: '—', rate: '—' }])[0][1], 'B')
  assert.equal(summarySheetRows([{ file: 'C.csv', positive: '—', rate: '—' }])[0][1], 'C')
  assert.equal(summarySheetRows([{ file: '', positive: '—', rate: '—' }])[0][1], '未导入')
  assert.equal(JSON.stringify(summarySheetRows([detected])).includes('0.50'), false)
  assert.equal(JSON.stringify(summarySheetRows([control, detected, namedEmpty])).includes('.xlsx'), false)
  assert.equal(summarySheetRows([detected])[0].includes('文件'), false)
})

test('检测板阳性率用填入的总孔数做分母，对照板仍是横线', () => {
  const positive = Array.from({ length: 8 }, () => Array(12).fill(false))
  for (let index = 0; index < 39; index += 1) positive[Math.floor(index / 12)][index % 12] = true
  const matrix = Array.from({ length: 8 }, () => Array(12).fill(0.2))
  const plate = { original_name: 'IFNA-H-BC-6.xlsx' }
  const detected = summaryRow('板1', plate, { matrix, positive, wells: 96 })
  assert.equal(detected.positive, '39')
  assert.equal(detected.rate, '40.6%')
  assert.equal(summaryRow('板1', plate, { matrix, positive, wells: '80' }).rate, '48.8%')
  assert.equal(summaryRow('板1', plate, { matrix, positive }).rate, '40.6%')
  assert.equal(summaryRow('板1', plate, { matrix, positive, wells: '' }).rate, '40.6%')
  assert.equal(summaryRow('板1', plate, { matrix, positive, wells: '0' }).rate, '40.6%')
  assert.equal(summaryRow('板1', plate, { matrix, positive, wells: '1.5' }).rate, '40.6%')
  assert.equal(wellTotal('48'), 48)
  assert.equal(wellTotal(''), 96)
  assert.equal(wellTotal('abc'), 96)
  assert.equal(storedWellTotal('48'), 48)
  assert.equal(storedWellTotal('96'), 96)
  assert.equal(storedWellTotal(''), null)
  assert.equal(storedWellTotal('0'), null)
  assert.equal(storedWellTotal('abc'), null)
  assert.equal(storedWellTotal('1.5'), null)
  assert.equal(storedWellTotal(null), null)
  const control = summaryRow('对照板', { original_name: 'IFNA-H-对照板.xlsx' }, {
    control: true,
    matrix,
    positive,
    wells: 40,
  })
  assert.equal(control.positive, '—')
  assert.equal(control.rate, '—')
  assert.deepEqual(summarySheetRows([control, detected]), [
    ['板号', 'IFNA-H-对照板', 'IFNA-H-BC-6'],
    ['阳性孔', '—', '39'],
    ['阳性率', '—', '40.6%'],
  ])
})

test('导出按板号拼孔号，只写有数的孔，种属列跟当前名称走', () => {
  assert.deepEqual(speciesHeaders([
    { name: 'Human IFNA' },
    { name: 'CHO-S-hTFR1-' },
    { name: 'PC' },
    { name: 'ISO' },
  ]), ['Human IFNA'])
  assert.deepEqual(facsSpeciesHeaders([
    { name: 'CHO-S-hTFR1-' },
    { name: 'PC' },
    { name: 'ISO' },
  ]), ['hTFR1'])
  assert.deepEqual(facsSpeciesHeaders([
    { name: 'CHO-S-fTFR1-hCD71-' },
    { name: 'CHO-S-hPD1-' },
    { name: 'mPD1' },
    { name: 'prefix-dIL6-tail' },
    { name: 'FHER2' },
    { name: 'Human CD71' },
    { name: 'PC' },
  ]), ['fTFR1', 'hCD71', 'mPD1', 'dIL6'])
  assert.deepEqual(facsSpeciesHeaders([{ name: 'CHO-S-HTFR1-' }]), ['HTFR1'])
  assert.deepEqual(facsSpeciesHeaders([{ name: 'CHO-S-hTFR1(T)-V5(P)' }]), ['hTFR1'])
  assert.deepEqual(facsSpeciesHeaders([{ name: 'CHO-hGPR158-Flag' }]), ['hGPR158'])
  assert.deepEqual(facsSpeciesHeaders([{ name: 'CHO-S-dPD1(T)' }]), ['dPD1'])
  assert.deepEqual(facsSpeciesHeaders([{ name: 'CHO-S' }, { name: '293' }]), ['CHO-S', '293'])
  assert.deepEqual(facsSpeciesHeaders([{ name: 'CHOS' }, { name: 'HEK293' }]), ['CHO-S', '293'])
  assert.deepEqual(facsSpeciesHeaders([{ name: 'CHO-S-hTFR1-' }, { name: 'CHO-S' }]), ['hTFR1', 'CHO-S'])
  assert.deepEqual(facsSpeciesHeaders([{ name: 'Human IFNA' }], [{ detect_target: '293' }]), ['293'])
  assert.equal(facsCellHeader('CHO-S-hTFR1'), '')
  assert.equal(facsCellHeader('肿瘤'), '')
  assert.equal(facsCellHeader('猫'), '')
  assert.deepEqual(facsSpeciesHeaders([{ name: 'Human IFNA' }, { name: 'Mouse IgG' }]), [])
  assert.deepEqual(speciesHeaders([
    { name: 'cyno IFNA' },
    { name: 'Human IFNB' },
    { name: 'HUMAN IFNA' },
    { name: 'Mouse IgG' },
    { name: 'dog Fc' },
  ]), ['cyno IFNA', 'Human IFNB', 'Mouse IgG', 'dog Fc'])
  assert.equal(matchPlateLabel('IFNA-H-BC-6.xlsx', ['IFNA-BC-6', 'IFNA-BC-7']), 'IFNA-BC-6')
  assert.equal(matchPlateLabel('IFNA-H-BC-7.xlsx', ['IFNA-BC-6', 'IFNA-BC-7']), 'IFNA-BC-7')
  assert.equal(matchPlateLabel('IFNA-H-BC-60.xlsx', ['IFNA-BC-6', 'IFNA-BC-60']), 'IFNA-BC-60')
  assert.equal(matchPlateLabel('IFNA-H-BC-6.xlsx', ['IFNA-BC-6', 'IFNA-BC-60']), 'IFNA-BC-6')
  assert.equal(matchPlateLabel('自定义板.csv', ['IFNA-BC-6']), '自定义板')
  assert.equal(matchPlateLabel('NBTR2-H-1.xlsx', ['NBTR2-BC-1', 'NBTR2-BC-2']), 'NBTR2-BC-1')
  assert.equal(matchPlateLabel('NBTR2-F-1.xlsx', ['NBTR2-BC-1', 'NBTR2-BC-2']), 'NBTR2-BC-1')
  assert.equal(matchPlateLabel('热图_TFR1-H-BC-60_261210.csv', ['TFR1-BC-60', 'TFR1-BC-61']), 'TFR1-BC-60')

  const matrix = Array.from({ length: 8 }, () => Array(12).fill(null))
  matrix[0][0] = 0.2
  matrix[0][1] = 0.1
  matrix[0][11] = 0.05
  matrix[1][0] = 0.11
  const rows = detectionWellRows('IFNA-BC-6', matrix, 0.1, ['Human IFNA', 'cyno IFNA'])
  assert.deepEqual(rows, [
    ['编号', 'Human IFNA', 'cyno IFNA'],
    ['IFNA-BC-6A1', '√', '√'],
    ['IFNA-BC-6A2', '×', '×'],
    ['IFNA-BC-6A12', '×', '×'],
    ['IFNA-BC-6B1', '√', '√'],
  ])
  assert.equal(JSON.stringify(rows).includes('✅'), false)
  assert.equal(rows.some((line) => line[0] === 'IFNA-BC-6A3'), false)

  const later = Array.from({ length: 8 }, () => Array(12).fill(null))
  later[5][7] = 0.3
  const splitSample = Array.from({ length: 8 }, () => Array(12).fill(null))
  splitSample[0][0] = 0.15
  const split = detectionResultBook({
    plates: [
      { original_name: 'NBTR2-H-1.xlsx', matrix: splitSample, created_at: '2026-12-16 09:00:00', threshold: 0.1 },
      { original_name: 'NBTR2-F-1.xlsx', matrix: splitSample, created_at: '2026-12-16 09:01:00', threshold: 0.4 },
    ],
    plateNos: ['NBTR2-BC-1'],
    controls: [{ name: 'Human NBTR2' }, { name: 'cyno NBTR2' }],
    target: 'NBTR2',
  })
  assert.equal(split.sheets.length, 1)
  assert.equal(split.sheets[0].name, 'NBTR2-BC-1')
  assert.deepEqual(split.sheets[0].rows[0], ['编号', 'Human NBTR2', 'cyno NBTR2'])
  assert.equal(split.sheets[0].rows.find((line) => line[0] === 'NBTR2-BC-1A1')[1], '√')
  assert.equal(split.sheets[0].rows.find((line) => line[0] === 'NBTR2-BC-1A1')[2], '×')
  assert.equal(split.filename, '【20261216】NBTR2_(1)_PCR检测.xlsx')
  const book = detectionResultBook({
    plates: [
      { original_name: 'IFNA-H-BC-7.xlsx', matrix: later, created_at: '2026-12-16 09:07:34' },
      { original_name: 'IFNA-H-BC-6.xlsx', matrix, created_at: '2026-12-15 08:00:00' },
    ],
    plateNos: ['IFNA-BC-6', 'IFNA-BC-7'],
    controls: [{ name: 'Human IFNA' }, { name: 'CHO-S-hTFR1-' }, { name: 'PC' }, { name: 'ISO' }],
    threshold: 0.1,
    target: 'IFNA',
  })
  assert.equal(book.filename, '【20261215】IFNA_(6-7)_PCR检测.xlsx')
  assert.deepEqual(book.sheets.map((sheet) => sheet.name), ['IFNA-BC-6', 'IFNA-BC-7'])
  assert.equal(book.sheets[0].rows[1][0], 'IFNA-BC-6A1')
  assert.deepEqual(book.sheets[0].rows[0], ['编号', 'Human IFNA'])
  assert.equal(book.sheets[1].rows[1][0], 'IFNA-BC-7F8')
  assert.equal(book.sheets[1].rows.length, 2)
  assert.equal(book.sheets[0].rows[1].length, 2)

  const sample = detectionResultBook({
    plates: [
      { original_name: 'KLK7-H-BC-18.xlsx', matrix: later, created_at: '2026-11-14 10:00:00' },
      { original_name: 'KLK7-H-BC-17.xlsx', matrix, created_at: '2026-11-14 09:00:00' },
    ],
    plateNos: ['KLK7-BC-17', 'KLK7-BC-18'],
    controls: [{ name: 'Human IFNA' }],
    threshold: 0.1,
    target: 'KLK7',
  })
  assert.equal(sample.filename, '【20261114】KLK7_(17-18)_PCR检测.xlsx')
  assert.deepEqual(sample.sheets.map((sheet) => sheet.name), ['KLK7-BC-17', 'KLK7-BC-18'])
  assert.equal(sample.sheets[0].rows[1][0], 'KLK7-BC-17A1')

  const longLabel = `${'N'.repeat(36)}-BC-3`
  const longBook = detectionResultBook({
    plates: [{ original_name: 'x-BC-3.xlsx', matrix, created_at: '2026-12-16 00:00:00' }],
    plateNos: [longLabel],
    controls: [],
    threshold: 0.1,
    target: 'IFNA',
  })
  assert.equal(longBook.sheets[0].name.length, 31)
  assert.equal(longBook.sheets[0].rows[1].length, 1)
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

test('没手改的孔仍按阈值，手改只盖住点过的孔，清空后回到阈值', () => {
  const matrix = Array.from({ length: 8 }, () => Array(12).fill(null))
  matrix[0][1] = 0.05
  matrix[0][2] = 0.05
  matrix[0][0] = 0.05
  matrix[0][3] = 0.11
  const threshold = controlNcThreshold(matrix)
  const rule = positiveMask(matrix, threshold)
  assert.equal(rule[0][0], false)
  assert.equal(rule[0][3], true)
  const once = resolvedMask(rule, { A1: true })
  assert.equal(once[0][0], true)
  assert.equal(once[0][3], true)
  assert.equal(once[1][0], false)
  const merged = mergeWellOverrides(rule, { A1: true }, 0, 3, 0, 3, false)
  assert.deepEqual(merged, { A1: true, A4: false })
  const cleared = resolvedMask(rule, null)
  assert.equal(cleared[0][0], false)
  assert.equal(cleared[0][3], true)
  const rows = detectionWellRows('P', matrix, threshold, ['Human'], { A1: true, A4: false })
  const byId = Object.fromEntries(rows.slice(1).map((line) => [line[0], line[1]]))
  assert.equal(byId.PA1, '√')
  assert.equal(byId.PA4, '×')
  const counted = summaryRow('板1', { original_name: 'a.xlsx' }, { matrix, positive: once, wells: 96 })
  assert.equal(counted.positive, '2')
  const control = summaryRow('对照板', { original_name: '对照板.xlsx' }, { control: true, matrix, positive: once })
  assert.equal(control.positive, '—')
})

test('FACS 结论和导出跟热图掩码与手改走，不用吸光度阈值', () => {
  assert.equal(FACS_POSITIVE_THRESHOLD, 15)
  const matrix = Array.from({ length: 8 }, () => Array(12).fill(null))
  matrix[0][0] = 15
  matrix[0][1] = 15.1
  matrix[0][2] = 10
  const rule = positiveMask(matrix, FACS_POSITIVE_THRESHOLD)
  assert.equal(rule[0][0], false)
  assert.equal(rule[0][1], true)
  assert.equal(rule[0][2], false)
  const judged = resolvedMask(rule, { A1: true, A2: false })
  assert.equal(judged[0][0], true)
  assert.equal(judged[0][1], false)
  const plate = { original_name: '热图_TFR1-H-BC-60_261210.csv' }
  const detected = summaryRow('板1', plate, { matrix, positive: judged, wells: 48 })
  assert.equal(detected.positive, '1')
  assert.equal(detected.rate, '2.1%')
  assert.equal(summaryRow('板1', plate, { matrix, positive: judged, wells: null }).rate, '1.0%')
  assert.equal(summaryRow('板1', plate, { matrix, positive: judged }).rate, '1.0%')
  const control = summaryRow('对照板', { original_name: '热图_TFR1-H-对照板.csv' }, {
    control: true,
    matrix,
    positive: judged,
    wells: 40,
  })
  assert.equal(control.positive, '—')
  assert.equal(control.rate, '—')
  assert.deepEqual(summarySheetRows([control, detected]), [
    ['板号', '热图_TFR1-H-对照板', '热图_TFR1-H-BC-60_261210'],
    ['阳性孔', '—', '1'],
    ['阳性率', '—', '2.1%'],
  ])
  const rows = detectionWellRows('TFR1-BC-60', matrix, 0.01, ['Human CD71'], { A1: true, A2: false }, rule)
  const byId = Object.fromEntries(rows.slice(1).map((line) => [line[0], line[1]]))
  assert.equal(byId['TFR1-BC-60A1'], '√')
  assert.equal(byId['TFR1-BC-60A2'], '×')
  assert.equal(byId['TFR1-BC-60A3'], '×')
  const bare = detectionWellRows('TFR1-BC-60', matrix, FACS_POSITIVE_THRESHOLD, ['Human CD71'])
  const bareId = Object.fromEntries(bare.slice(1).map((line) => [line[0], line[1]]))
  assert.equal(bareId['TFR1-BC-60A1'], '×')
  assert.equal(bareId['TFR1-BC-60A2'], '√')
  const book = detectionResultBook({
    plates: [
      {
        original_name: '热图_TFR1-H-BC-61_261210.csv',
        matrix,
        created_at: '2026-12-16 15:20:08',
        positive: rule,
        positive_overrides: { A1: true, A2: false },
      },
      {
        original_name: '热图_TFR1-H-BC-60_261210.csv',
        matrix,
        created_at: '2026-12-16 15:20:03',
        positive: rule,
      },
    ],
    plateNos: ['TFR1-BC-60', 'TFR1-BC-61'],
    controls: [{ name: 'CHO-S-hTFR1-' }, { name: 'PC' }, { name: 'ISO' }],
    threshold: 0.01,
    target: 'CD71',
    facs: true,
  })
  assert.equal(book.filename, '【20261216】CD71_(60-61)_PCR检测.xlsx')
  assert.deepEqual(book.sheets.map((sheet) => sheet.name), ['TFR1-BC-60', 'TFR1-BC-61'])
  assert.deepEqual(book.sheets[0].rows[0], ['编号', 'hTFR1'])
  assert.equal(book.sheets[0].rows[1][0], 'TFR1-BC-60A1')
  assert.equal(book.sheets[0].rows[1][1], '×')
  assert.equal(book.sheets[1].rows[1][1], '√')
  assert.equal(book.sheets[1].rows[2][1], '×')
  assert.equal(JSON.stringify(book).includes('两个 NC'), false)
  const facsHuman = Array.from({ length: 8 }, () => Array(12).fill(null))
  const facsCyno = Array.from({ length: 8 }, () => Array(12).fill(null))
  facsHuman[0][0] = 20
  facsCyno[0][0] = 10
  facsCyno[0][1] = 18
  const mergedFacs = detectionResultBook({
    plates: [
      {
        original_name: '热图_TFR1-H-BC-60_261210.csv',
        matrix: facsHuman,
        created_at: '2026-12-16 15:20:03',
        positive: positiveMask(facsHuman, FACS_POSITIVE_THRESHOLD),
        detect_target: 'CHO-S-hTFR1(T)-V5(P)',
      },
      {
        original_name: '热图_TFR1-F-BC-60_261210.csv',
        matrix: facsCyno,
        created_at: '2026-12-16 15:20:04',
        positive: positiveMask(facsCyno, FACS_POSITIVE_THRESHOLD),
        positive_overrides: { A2: false },
        detect_target: 'CHO-S-fTFR1-',
      },
    ],
    plateNos: ['TFR1-BC-60'],
    controls: [{ name: 'CHO-S-hTFR1-' }, { name: 'CHO-S-fTFR1-' }],
    threshold: FACS_POSITIVE_THRESHOLD,
    target: 'CD71',
    facs: true,
  })
  assert.equal(mergedFacs.sheets.length, 1)
  assert.equal(mergedFacs.sheets[0].name, 'TFR1-BC-60')
  assert.deepEqual(mergedFacs.sheets[0].rows[0], ['编号', 'hTFR1', 'fTFR1'])
  assert.deepEqual(mergedFacs.sheets[0].rows.find((line) => line[0] === 'TFR1-BC-60A1'), ['TFR1-BC-60A1', '√', '×'])
  assert.deepEqual(mergedFacs.sheets[0].rows.find((line) => line[0] === 'TFR1-BC-60A2'), ['TFR1-BC-60A2', '', '×'])
  const onlyHuman = detectionResultBook({
    plates: [{
      original_name: '热图_TFR1-H-BC-60_261210.csv',
      matrix: facsHuman,
      created_at: '2026-12-16 15:20:03',
      positive: positiveMask(facsHuman, FACS_POSITIVE_THRESHOLD),
      detect_target: 'CHO-S-hTFR1(T)-V5(P)',
    }],
    plateNos: ['TFR1-BC-60'],
    controls: [{ name: 'CHO-S-hTFR1(T)-V5(P)' }],
    threshold: FACS_POSITIVE_THRESHOLD,
    target: 'CD71',
    facs: true,
  })
  assert.deepEqual(onlyHuman.sheets[0].rows[0], ['编号', 'hTFR1'])
  const choBook = detectionResultBook({
    plates: [{
      original_name: '热图_TFR1-H-BC-60_261210.csv',
      matrix: facsHuman,
      created_at: '2026-12-16 15:20:03',
      positive: positiveMask(facsHuman, FACS_POSITIVE_THRESHOLD),
    }],
    plateNos: ['TFR1-BC-60'],
    controls: [{ name: 'CHO-S-hTFR1-' }, { name: 'CHO-S' }, { name: 'HEK293' }],
    threshold: FACS_POSITIVE_THRESHOLD,
    target: 'CD71',
    facs: true,
  })
  assert.deepEqual(choBook.sheets[0].rows[0], ['编号', 'hTFR1', 'CHO-S', '293'])
  assert.deepEqual(choBook.sheets[0].rows.find((line) => line[0] === 'TFR1-BC-60A1'), ['TFR1-BC-60A1', '√', '', ''])
  const choMatrix = Array.from({ length: 8 }, () => Array(12).fill(null))
  const hekMatrix = Array.from({ length: 8 }, () => Array(12).fill(null))
  choMatrix[0][0] = 8
  hekMatrix[0][0] = 9
  const choFilled = detectionResultBook({
    plates: [
      {
        original_name: '热图_TFR1-H-BC-60_261210.csv',
        matrix: facsHuman,
        created_at: '2026-12-16 15:20:03',
        positive: positiveMask(facsHuman, FACS_POSITIVE_THRESHOLD),
        detect_target: 'CHO-S-hTFR1-',
      },
      {
        original_name: '热图_CHO-S-60_261210.csv',
        matrix: choMatrix,
        created_at: '2026-12-16 15:20:05',
        positive: positiveMask(choMatrix, FACS_POSITIVE_THRESHOLD),
        detect_target: 'CHO-S',
      },
      {
        original_name: '热图_HEK293-60_261210.csv',
        matrix: hekMatrix,
        created_at: '2026-12-16 15:20:06',
        positive: positiveMask(hekMatrix, FACS_POSITIVE_THRESHOLD),
        detect_target: 'HEK293',
      },
    ],
    plateNos: ['TFR1-BC-60'],
    controls: [{ name: 'CHO-S-hTFR1-' }, { name: 'CHO-S' }, { name: 'HEK293' }],
    threshold: FACS_POSITIVE_THRESHOLD,
    target: 'CD71',
    facs: true,
  })
  assert.deepEqual(choFilled.sheets.map((sheet) => sheet.name), ['TFR1-BC-60'])
  const choSheet = choFilled.sheets[0]
  assert.deepEqual(choSheet.rows[0], ['编号', 'hTFR1', 'CHO-S', '293'])
  assert.deepEqual(choSheet.rows.find((line) => line[0] === 'TFR1-BC-60A1'), ['TFR1-BC-60A1', '√', '×', '×'])
  assert.equal(choFilled.filename, '【20261216】CD71_(60)_PCR检测.xlsx')
  const dualTarget = detectionResultBook({
    plates: [
      { original_name: 'KLK5-H-BC-44.xlsx', matrix, created_at: '2026-12-16 09:00:00', threshold: 0.1 },
      { original_name: 'KLK7-H-BC-44.xlsx', matrix, created_at: '2026-12-16 09:01:00', threshold: 0.1 },
    ],
    plateNos: ['KLK5-BC-44', 'KLK7-BC-44'],
    controls: [{ name: 'Human KLK5' }],
    target: 'KLK5',
  })
  assert.deepEqual(dualTarget.sheets.map((sheet) => sheet.name), ['KLK5-BC-44', 'KLK7-BC-44'])
  const unmarked = detectionResultBook({
    plates: [{
      original_name: '热图_TFR1-H-BC-60_261210.csv',
      matrix,
      created_at: '2026-12-16 15:20:03',
      positive: null,
      positive_overrides: { A1: true },
    }],
    plateNos: ['TFR1-BC-60'],
    controls: [{ name: 'CHO-S-hTFR1-' }],
    threshold: 0.01,
    target: 'CD71',
    facs: true,
  })
  const unmarkedId = Object.fromEntries(unmarked.sheets[0].rows.slice(1).map((line) => [line[0], line[1]]))
  assert.equal(unmarkedId['TFR1-BC-60A1'], '√')
  assert.equal(unmarkedId['TFR1-BC-60A2'], '×')
  assert.equal(unmarkedId['TFR1-BC-60A3'], '×')
  const pageHuman = Array.from({ length: 8 }, () => Array(12).fill(null))
  const pageCyno = Array.from({ length: 8 }, () => Array(12).fill(null))
  pageHuman[0][0] = 20
  pageCyno[0][0] = 10
  const pageHumanMask = Array.from({ length: 8 }, () => Array(12).fill(false))
  const pageCynoMask = Array.from({ length: 8 }, () => Array(12).fill(false))
  pageCynoMask[0][0] = true
  const pageTicks = detectionResultBook({
    plates: [
      {
        original_name: '热图_TFR1-H-BC-60_261210.csv',
        matrix: pageHuman,
        created_at: '2026-12-16 15:20:03',
        positive: pageHumanMask,
        detect_target: 'CHO-S-hTFR1-',
      },
      {
        original_name: '热图_TFR1-F-BC-60_261210.csv',
        matrix: pageCyno,
        created_at: '2026-12-16 15:20:04',
        positive: pageCynoMask,
        positive_overrides: { A1: true },
        detect_target: 'CHO-S-fTFR1-',
      },
    ],
    plateNos: ['TFR1-BC-60'],
    controls: [{ name: 'CHO-S-hTFR1-' }, { name: 'CHO-S-fTFR1-' }],
    threshold: 0.01,
    target: 'CD71',
    facs: true,
  })
  assert.deepEqual(pageTicks.sheets[0].rows.find((line) => line[0] === 'TFR1-BC-60A1'), ['TFR1-BC-60A1', '×', '√'])
})

test('可视化图和热图去掉前缀和扩展名后相同才配对', () => {
  assert.equal(platePairKey('可视化图_TFR1-H-BC-60_261210.png'), 'TFR1-H-BC-60_261210')
  assert.equal(platePairKey('热图_TFR1-H-BC-60_261210.csv'), platePairKey('可视化图_TFR1-H-BC-60_261210.png'))
  assert.equal(platePairKey('TFR1-H-对照板.png'), 'TFR1-H-对照板')
  assert.equal(platePairKey('热图_TFR1-H-对照板.csv'), platePairKey('TFR1-H-对照板.png'))
  assert.notEqual(platePairKey('热图_TFR1-H-BC-62_261210.csv'), platePairKey('可视化图_TFR1-H-BC-60_261210.png'))
})

function rasterPlate({ width, height, labelCol, labelRow, originX, originY, cell }) {
  const data = new Uint8ClampedArray(width * height * 4)
  data.fill(255)
  const set = (x, y, red, green, blue) => {
    if (x < 0 || y < 0 || x >= width || y >= height) return
    const offset = (y * width + x) * 4
    data[offset] = red
    data[offset + 1] = green
    data[offset + 2] = blue
    data[offset + 3] = 255
  }
  const wellX = originX + labelCol
  const wellY = originY + labelRow
  const xLines = Array.from({ length: 13 }, (_, index) => wellX + index * cell)
  const yLines = Array.from({ length: 9 }, (_, index) => wellY + index * cell)
  if (labelCol) xLines.unshift(originX)
  if (labelRow) yLines.unshift(originY)
  for (const y of yLines) {
    for (let x = xLines[0]; x <= xLines[xLines.length - 1]; x += 1) set(x, y, 0, 0, 0)
  }
  for (const x of xLines) {
    for (let y = yLines[0]; y <= yLines[yLines.length - 1]; y += 1) set(x, y, 0, 0, 0)
  }
  if (labelRow) {
    for (let column = 0; column < 12; column += 1) {
      const x = wellX + column * cell + Math.floor(cell / 2)
      const y = originY + Math.floor(labelRow / 2)
      for (let dy = -2; dy <= 2; dy += 1) {
        for (let dx = -1; dx <= 1; dx += 1) set(x + dx, y + dy, 0, 0, 0)
      }
    }
  }
  if (labelCol) {
    for (let row = 0; row < 8; row += 1) {
      const x = originX + Math.floor(labelCol / 2)
      const y = wellY + row * cell + Math.floor(cell / 2)
      for (let dy = -2; dy <= 2; dy += 1) {
        for (let dx = -1; dx <= 1; dx += 1) set(x + dx, y + dy, 0, 0, 0)
      }
    }
  }
  const plotX = wellX + 7 * cell + 8
  const plotY = wellY + 8
  for (let dy = 0; dy < 16; dy += 1) {
    for (let dx = 0; dx < 12; dx += 1) set(plotX + dx, plotY + dy, 40, 80, 220)
  }
  return { data, wellX, wellY, right: wellX + 12 * cell, bottom: wellY + 8 * cell }
}

test('国产流式图的孔格丢掉列号行和行号列', () => {
  const width = 640
  const height = 480
  const plate = rasterPlate({ width, height, labelCol: 28, labelRow: 22, originX: 40, originY: 48, cell: 44 })
  const debug = {}
  const box = plateGridBox(width, height, plate.data, debug)
  assert.equal(debug.reason, 'ok')
  assert.ok(box)
  assert.ok(Math.abs(box.left - (plate.wellX / width) * 100) < 1.2)
  assert.ok(Math.abs(box.top - (plate.wellY / height) * 100) < 1.2)
  assert.ok(Math.abs(box.left + box.width - (plate.right / width) * 100) < 1.2)
  assert.ok(Math.abs(box.top + box.height - (plate.bottom / height) * 100) < 1.2)
  assert.ok(box.left > (40 / width) * 100 + 2)
  assert.ok(box.top > (48 / height) * 100 + 2)
  assert.ok(Math.abs(box.headerTop - (48 / height) * 100) < 1.2)

  const equal = rasterPlate({ width: 720, height: 520, labelCol: 46, labelRow: 46, originX: 36, originY: 40, cell: 46 })
  const equalDebug = {}
  const equalBox = plateGridBox(720, 520, equal.data, equalDebug)
  assert.equal(equalDebug.reason, 'ok')
  assert.ok(equalBox)
  assert.ok(Math.abs(equalBox.left - (equal.wellX / 720) * 100) < 1.2)
  assert.ok(Math.abs(equalBox.top - (equal.wellY / 520) * 100) < 1.2)
  assert.ok(Math.abs(equalBox.headerTop - (40 / 520) * 100) < 1.2)

  const plain = rasterPlate({ width, height, labelCol: 0, labelRow: 0, originX: 48, originY: 56, cell: 44 })
  const plainDebug = {}
  const plainBox = plateGridBox(width, height, plain.data, plainDebug)
  assert.equal(plainDebug.reason, 'ok')
  assert.ok(plainBox)
  assert.ok(Math.abs(plainBox.left - (plain.wellX / width) * 100) < 1.2)
  assert.ok(Math.abs(plainBox.top - (plain.wellY / height) * 100) < 1.2)
  assert.equal(plainBox.headerTop, null)
  assert.equal(plateGridBox(40, 40, new Uint8ClampedArray(16)), null)
})

test('流式对照标记贴在列号上方，对齐 12 列，不盖住孔', () => {
  const style = controlMarkStyle({ top: 7.91, left: 4.36, width: 93.56, height: 87.34, headerTop: 4.2 })
  assert.ok(style)
  assert.equal(style.left, '4.36%')
  assert.equal(style.width, '93.56%')
  const top = Number.parseFloat(style.top)
  const height = Number.parseFloat(style.height)
  assert.ok(top >= 0)
  assert.ok(top + height <= 4.2)
  assert.ok(height >= 0.6)
  const fallback = controlMarkStyle({ top: 7.91, left: 4.36, width: 93.56, height: 87.34, headerTop: null })
  assert.ok(fallback)
  assert.ok(Number.parseFloat(fallback.top) + Number.parseFloat(fallback.height) < 7.91)
  assert.equal(controlMarkStyle(null), null)
})

test('空孔里贯通整格的网格线不把 8×12 窗口丢掉', () => {
  const width = 640
  const height = 480
  const cell = 44
  const plate = rasterPlate({ width, height, labelCol: 28, labelRow: 22, originX: 40, originY: 48, cell })
  const setInk = (x, y) => {
    if (x < 0 || y < 0 || x >= width || y >= height) return
    const offset = (y * width + x) * 4
    plate.data[offset] = 0
    plate.data[offset + 1] = 0
    plate.data[offset + 2] = 0
    plate.data[offset + 3] = 255
  }
  for (let y = plate.wellY; y <= plate.bottom; y += 1) {
    for (let inset = 1; inset <= 3; inset += 1) {
      setInk(plate.wellX + inset, y)
      setInk(plate.wellX + cell - inset, y)
    }
  }
  const debug = {}
  const box = plateGridBox(width, height, plate.data, debug)
  assert.equal(debug.reason, 'ok')
  assert.ok(box)
  assert.ok(Math.abs(box.left - (plate.wellX / width) * 100) < 1.2)
  assert.ok(Math.abs(box.top - (plate.wellY / height) * 100) < 1.2)
  assert.ok(Math.abs(box.left + box.width - (plate.right / width) * 100) < 1.2)
  assert.ok(Math.abs(box.top + box.height - (plate.bottom / height) * 100) < 1.2)
  assert.ok(box.left > (40 / width) * 100 + 2)
})
