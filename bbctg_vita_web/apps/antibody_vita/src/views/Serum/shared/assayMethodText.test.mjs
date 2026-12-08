import assert from 'node:assert/strict'
import test from 'node:test'

import {
  DEFAULT_SPECIES,
  ELISA_SPECIES,
  FACS_SPECIES,
  emptyItems,
  formatAssayMethodText,
  parseAssayMethodText,
  speciesListFor,
  toModel,
} from './assayMethodText.js'

test('FACS 行末尾多一个肿瘤，ELISA 行没有', () => {
  assert.deepEqual(speciesListFor('FACS'), ['人', '猴', '鼠', '狗', '猫', 'CHOS', '293', '肿瘤'])
  assert.deepEqual(FACS_SPECIES, ['人', '猴', '鼠', '狗', '猫', 'CHOS', '293', '肿瘤'])
  assert.deepEqual(speciesListFor('ELISA'), ['人', '猴', '鼠', '狗', '猫', 'CHOS', '293'])
  assert.deepEqual(ELISA_SPECIES, speciesListFor('ELISA'))
  assert.equal(ELISA_SPECIES.includes('肿瘤'), false)
})

test('默认仍是人、猴，不勾肿瘤', () => {
  const items = emptyItems()
  assert.deepEqual(DEFAULT_SPECIES, ['人', '猴'])
  assert.deepEqual(items.FACS.species, ['人', '猴'])
  assert.deepEqual(items.ELISA.species, ['人', '猴'])
  assert.equal(items.FACS.species.includes('肿瘤'), false)
})

test('FACS人肿瘤只在 FACS 上认出肿瘤，拼回去顺序跟人、肿瘤', () => {
  assert.deepEqual(parseAssayMethodText('FACS人肿瘤'), { FACS: ['人', '肿瘤'] })
  const items = emptyItems()
  items.FACS.on = true
  items.FACS.species = ['肿瘤', '人']
  assert.equal(formatAssayMethodText(items), 'FACS人肿瘤')
  assert.equal(toModel(items).assayMethod, 'FACS人肿瘤')
})

test('ELISA 段里的肿瘤两个字不当成选项', () => {
  assert.deepEqual(parseAssayMethodText('ELISA人肿瘤'), { ELISA: ['人'] })
  assert.deepEqual(parseAssayMethodText('ELISA肿瘤人猴'), { ELISA: ['人', '猴'] })
  assert.deepEqual(parseAssayMethodText('FACS人肿瘤 + ELISA人肿瘤'), {
    FACS: ['人', '肿瘤'],
    ELISA: ['人'],
  })
  const items = emptyItems()
  items.ELISA.on = true
  items.ELISA.species = ['人', '肿瘤', '猴']
  assert.equal(formatAssayMethodText(items), 'ELISA人猴')
})

test('旧文案 FACS人猴鼠狗猫CHOS293 仍拆出全部 7 个且顺序不变', () => {
  assert.deepEqual(parseAssayMethodText('FACS人猴鼠狗猫CHOS293'), {
    FACS: ['人', '猴', '鼠', '狗', '猫', 'CHOS', '293'],
  })
  const items = emptyItems()
  items.FACS.on = true
  items.FACS.species = ['293', 'CHOS', '猫', '狗', '鼠', '猴', '人']
  assert.equal(formatAssayMethodText(items), 'FACS人猴鼠狗猫CHOS293')
})

test('ELISA人猴不会多出肿瘤', () => {
  assert.deepEqual(parseAssayMethodText('ELISA人猴'), { ELISA: ['人', '猴'] })
  const items = emptyItems()
  items.ELISA.on = true
  items.ELISA.species = ['人', '猴']
  assert.equal(formatAssayMethodText(items), 'ELISA人猴')
  assert.equal(toModel(items).assayMethod.includes('肿瘤'), false)
})
