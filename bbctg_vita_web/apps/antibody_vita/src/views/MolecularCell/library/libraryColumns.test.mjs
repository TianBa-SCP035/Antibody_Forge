import assert from 'node:assert/strict'
import test from 'node:test'

import {
  BUILD_PHAGE_DISPLAY,
  BUILD_PHAGE_NGS,
  BUILD_PLASMA_NGS,
  BUILD_PLATE,
  BUILD_POOLED_BARCODE,
  FIELDS,
  HANDOFF_METHOD_ROWS,
  PHAGE_NGS_SAMPLE_KEYS,
  libraryFieldOptions,
  orderEditorSections,
  pickNeedsInstrumentDate,
  sheetColumnsForBuild,
  workbenchColumnsForBuild,
} from './libraryColumns.js'

test('噬菌体 NGS 样品权限只留样品列，噬菌体展示仍是全列', () => {
  const ngs = workbenchColumnsForBuild(BUILD_PHAGE_NGS, { sampleOnly: true })
  assert.deepEqual(ngs.map((column) => column.key), [...PHAGE_NGS_SAMPLE_KEYS, 'actions'])
  assert.equal(ngs.find((column) => column.key === 'received_on').label, '质粒交接日期')
  assert.equal(ngs.find((column) => column.key === 'sample_qc').label, '质控结论')
  assert.equal(ngs.find((column) => column.key === 'plasmid_handoff_person').label, '质粒交接人')
  assert.equal(ngs.some((column) => column.key === 'library_location'), false)
  assert.equal(ngs.some((column) => column.key === 'fragment_size_bp'), false)
  assert.equal(ngs.some((column) => column.key === 'library_concentration'), false)
  assert.equal(ngs.some((column) => column.key === 'source_experiment_type'), false)
  assert.equal(ngs.some((column) => column.key === 'sample_type'), false)
  const sheet = sheetColumnsForBuild(BUILD_PHAGE_NGS, { sampleOnly: true })
  assert.deepEqual(sheet.map((column) => column.key), [...PHAGE_NGS_SAMPLE_KEYS])
  assert.equal(sheet.find((column) => column.key === 'received_on').label, '质粒交接日期')
  assert.equal(sheet.find((column) => column.key === 'sample_qc').label, '质控结论')
  const full = workbenchColumnsForBuild(BUILD_PHAGE_NGS)
  assert.ok(full.length > ngs.length)
  assert.equal(full.find((column) => column.key === 'received_on').label, '交接日期')
  assert.equal(full.find((column) => column.key === 'sample_qc').label, '质控')
  assert.ok(full.some((column) => column.key === 'plasmid_handoff_person'))
  assert.ok(full.some((column) => column.key === 'library_code'))
  const display = workbenchColumnsForBuild(BUILD_PHAGE_DISPLAY, { sampleOnly: true })
  assert.ok(display.some((column) => column.key === 'library_code'))
  assert.ok(display.some((column) => column.key === 'group_name'))
  assert.equal(display.some((column) => column.key === 'plasmid_handoff_person'), false)
  assert.equal(workbenchColumnsForBuild(BUILD_PLATE).some((column) => column.key === 'plasmid_handoff_person'), false)
  const sections = orderEditorSections(BUILD_PHAGE_NGS, { build_type: BUILD_PHAGE_NGS }, { sampleOnly: true })
  assert.deepEqual(sections.map((section) => section.title), ['噬菌体样品'])
  assert.deepEqual(
    sections[0].fields.map((field) => field.key),
    PHAGE_NGS_SAMPLE_KEYS.map((key) => (key === 'target_name' ? 'target' : key)),
  )
  assert.equal(sections[0].fields.find((field) => field.key === 'target').type, 'target')
  assert.equal(sections[0].fields.find((field) => field.key === 'received_on').label, '质粒交接日期')
  assert.equal(sections[0].fields.find((field) => field.key === 'sample_qc').label, '质控结论')
  assert.equal(sections[0].fields.some((field) => field.key === 'source_experiment_type'), false)
  assert.equal(sections[0].fields.some((field) => field.key === 'sample_type'), false)
  const fullSections = orderEditorSections(BUILD_PHAGE_NGS, { build_type: BUILD_PHAGE_NGS })
  const queue = fullSections.find((section) => section.title === '工单安排')
  const ownerIndex = queue.fields.findIndex((field) => field.key === 'owner')
  assert.equal(queue.fields[ownerIndex + 1].key, 'plasmid_handoff_person')
  const displaySections = orderEditorSections(
    BUILD_PHAGE_DISPLAY,
    { build_type: BUILD_PHAGE_DISPLAY },
    { sampleOnly: true },
  )
  assert.ok(displaySections.some((section) => section.title === '基本信息'))
  assert.ok(displaySections.some((section) => section.fields.some((field) => field.key === 'library_code')))
  assert.equal(
    displaySections.find((section) => section.title === '工单安排').fields.some((field) => field.key === 'plasmid_handoff_person'),
    false,
  )
  assert.equal(libraryFieldOptions(FIELDS.sample_type, { build_type: BUILD_PHAGE_NGS }), null)
  assert.ok(FIELDS.sample_type.options.some((item) => item.value === 'phage_plasmid' && item.label === '噬菌体质粒'))
  assert.deepEqual(
    libraryFieldOptions(FIELDS.sample_type, { build_type: BUILD_PLASMA_NGS }).map((item) => item.value),
    ['nano', 'lite'],
  )
  assert.equal(
    libraryFieldOptions(FIELDS.sample_type, { build_type: BUILD_PLATE }).some((item) => item.value === 'phage_plasmid'),
    false,
  )
  assert.equal(
    libraryFieldOptions(FIELDS.sample_type, { build_type: BUILD_PHAGE_DISPLAY }).some((item) => item.value === 'phage_plasmid'),
    false,
  )
})

test('发现台 NGS 行在浆细胞直测后面有全细胞直测和外来样品', () => {
  const ngs = HANDOFF_METHOD_ROWS.find((row) => row.method === 'NGS')
  assert.deepEqual(
    ngs.picks.map((pick) => pick.id),
    ['blood-retro', 'blood-other', 'plasma-nano', 'plasma-lite', 'plasma-direct', 'whole-cell-direct', 'external-sample'],
  )
  assert.equal(ngs.picks.find((pick) => pick.id === 'whole-cell-direct').source, 'whole_cell_direct')
  assert.equal(ngs.picks.find((pick) => pick.id === 'external-sample').buildType, BUILD_POOLED_BARCODE)
  assert.equal(pickNeedsInstrumentDate({ buildType: BUILD_POOLED_BARCODE, source: 'dapu_tube' }), true)
  assert.equal(pickNeedsInstrumentDate({ buildType: BUILD_POOLED_BARCODE, source: 'plasma_direct' }), true)
  assert.equal(pickNeedsInstrumentDate({ buildType: BUILD_POOLED_BARCODE, source: 'whole_cell_direct' }), true)
  assert.equal(pickNeedsInstrumentDate({ buildType: BUILD_POOLED_BARCODE, source: 'external_sample' }), false)
})

test('噬菌体展示库容计算校验 0 < 连接率 <= 1 且非数字初始库容回到重算入口', async () => {
  const { effectiveLibrarySize, hasInitialLibrarySize, initialLibrarySize } = await import('./phageDisplay.js')
  assert.equal(hasInitialLibrarySize(''), false)
  assert.equal(hasInitialLibrarySize('待定'), false)
  assert.equal(hasInitialLibrarySize('1.71E+08'), true)
  assert.deepEqual(initialLibrarySize('5', '100', '200'), { text: '2.05E+08' })
  assert.deepEqual(effectiveLibrarySize('2.05E+08', '0.8'), { text: '1.64E+08' })
  assert.deepEqual(effectiveLibrarySize('2.05E+08', '1'), { text: '2.05E+08' })
  assert.ok(effectiveLibrarySize('2.05E+08', '0').error)
  assert.ok(effectiveLibrarySize('2.05E+08', '80').error)
})
