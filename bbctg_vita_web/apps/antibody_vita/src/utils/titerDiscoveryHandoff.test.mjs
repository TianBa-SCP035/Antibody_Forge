import assert from 'node:assert/strict'
import test from 'node:test'

const { discoveryMouseNosLine } = await import('./titerDiscoveryHandoff.ts')

function project({ strain = 'RN', category = 'RNVM' } = {}) {
  return {
    mouse_groups: [{ group_id: 'g1', mouse_strain: strain, mouse_strain_category: category }],
    steps: [{ group_id: 'g1', antigen_id: 'a1' }],
    antigens: [{ antigen_id: 'a1', antigen_type: 'FC' }],
  }
}

test('有小鼠品系时鼠号行写成品系-抗原类型：鼠号', () => {
  assert.equal(discoveryMouseNosLine('g1', ['1', '2'], project()), 'RN-FC：1、2')
})

test('品系空则保持抗原类型：鼠号，不用归类鼠型，也不多横杠', () => {
  assert.equal(discoveryMouseNosLine('g1', ['1', '2'], project({ strain: '' })), 'FC：1、2')
  assert.equal(discoveryMouseNosLine('g1', ['1', '2'], project({ strain: '  ' })), 'FC：1、2')
  assert.equal(discoveryMouseNosLine('g1', ['1', '2'], { ...project(), mouse_groups: [] }), 'FC：1、2')
})
