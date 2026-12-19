import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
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

test('步骤表五列跟抗原表同一套 LNP 判断', () => {
  const pages = [
    ['../immune/SerumEdit.vue', 'hasLnpAntigen'],
    ['../workbench/SerumWorkbenchScheme.vue', 'showAntigenLnpColumns'],
  ]
  for (const [filename, flag] of pages) {
    const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
    const tables = source.match(/<el-table\s+:data="(?:postForm\.antigens|getStepsForGroup\(group\.group_id\))"[\s\S]*?<\/el-table>/g)
    assert.equal(tables.length, 2, filename)
    const [antigenTable, stepTable] = tables
    for (const name of ['LNP定容体积', '脂质体', '其它添加组分', 'RNA种类', '区段选择']) {
      assert.match(antigenTable, new RegExp(`<el-table-column v-if="${flag}" label="${name}"`))
      assert.match(stepTable, new RegExp(`<el-table-column v-if="${flag}" label="${name}"`))
    }
    assert.match(stepTable, /<el-table-column v-if="(?:hasLnpAntigen|showAntigenLnpColumns)" label="区段选择"[\s\S]*?<span>\{\{ row\.segment_choice \}\}<\/span>/)
    assert.equal(stepTable.includes('v-model="row.segment_choice"'), false, filename)
  }
})
