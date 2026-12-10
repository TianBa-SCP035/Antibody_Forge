import assert from 'node:assert/strict'
import test from 'node:test'

import {
  BUILD_PHAGE_DISPLAY,
  BUILD_PHAGE_NGS,
  PHAGE_NGS_SAMPLE_KEYS,
  orderEditorSections,
  sheetColumnsForBuild,
  workbenchColumnsForBuild,
} from './libraryColumns.js'

test('噬菌体 NGS 样品权限只留六列，噬菌体展示仍是全列', () => {
  const ngs = workbenchColumnsForBuild(BUILD_PHAGE_NGS, { sampleOnly: true })
  assert.deepEqual(ngs.map((column) => column.key), [...PHAGE_NGS_SAMPLE_KEYS, 'actions'])
  const sheet = sheetColumnsForBuild(BUILD_PHAGE_NGS, { sampleOnly: true })
  assert.deepEqual(sheet.map((column) => column.key), [...PHAGE_NGS_SAMPLE_KEYS])
  const full = workbenchColumnsForBuild(BUILD_PHAGE_NGS)
  assert.ok(full.length > ngs.length)
  assert.ok(full.some((column) => column.key === 'library_code'))
  const display = workbenchColumnsForBuild(BUILD_PHAGE_DISPLAY, { sampleOnly: true })
  assert.ok(display.some((column) => column.key === 'library_code'))
  assert.ok(display.some((column) => column.key === 'group_name'))
  const sections = orderEditorSections(BUILD_PHAGE_NGS, { build_type: BUILD_PHAGE_NGS }, { sampleOnly: true })
  assert.deepEqual(sections.map((section) => section.title), ['噬菌体样品'])
  assert.deepEqual(sections[0].fields.map((field) => field.key), [...PHAGE_NGS_SAMPLE_KEYS])
  const displaySections = orderEditorSections(
    BUILD_PHAGE_DISPLAY,
    { build_type: BUILD_PHAGE_DISPLAY },
    { sampleOnly: true },
  )
  assert.ok(displaySections.some((section) => section.title === '基本信息'))
  assert.ok(displaySections.some((section) => section.fields.some((field) => field.key === 'library_code')))
})
