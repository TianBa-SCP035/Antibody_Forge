import assert from 'node:assert/strict'
import test from 'node:test'

import { antigenRowIsLnp, schemeHasLnpAntigen } from './antigenLnpColumns.js'

test('区段选择只在抗原类型严格等于 LNP 时出现', () => {
  assert.equal(antigenRowIsLnp({ antigen_type: 'LNP' }), true)
  assert.equal(antigenRowIsLnp({ antigen_type: '蛋白' }), false)
  assert.equal(antigenRowIsLnp({ antigen_type: 'lnp' }), false)
  assert.equal(antigenRowIsLnp({ antigen_type: ' LNP' }), false)
  assert.equal(schemeHasLnpAntigen([{ antigen_type: '蛋白' }, { antigen_type: 'LNP' }]), true)
  assert.equal(schemeHasLnpAntigen([{ antigen_type: '蛋白' }]), false)
  assert.equal(schemeHasLnpAntigen([]), false)
})
