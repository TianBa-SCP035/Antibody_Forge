import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

function source(file) {
  return readFileSync(new URL(file, import.meta.url), 'utf8')
}

function declarations(descriptor) {
  const { scriptAst } = compileScript(descriptor, { id: descriptor.filename })
  return Object.fromEntries(scriptAst.flatMap((node) => (node.declaration || node).declarations || [])
    .map(({ id, init }) => [id.name, init]))
}

function checkPage(filename, path, keys) {
  const { descriptor, errors } = parse(source(filename), { filename })
  assert.deepEqual(errors, [])
  const template = descriptor.template.content
  assert.deepEqual(compileTemplate({ source: template, filename, id: filename }).errors, [])
  assert.deepEqual([...template.matchAll(/column-key="(\w+)"/g)].map((match) => match[1]), keys)
  assert.deepEqual([...template.matchAll(/headerMenuStates\.(\w+)/g)].map((match) => match[1]), keys)
  assert.match(template, /@header-click="onTableHeaderClick"/)
  assert.match(template, /WorkbenchHeaderFilterChip v-bind="headerChipBind"/)
  assert.match(template, /WorkbenchHeaderMenu v-bind="headerMenuBind"/)
  assert.ok(descriptor.script.content.includes(`orderListHeaders('${path}',`))
  return descriptor
}

test('下单管理列与四个日期分别绑定表头', () => {
  const keys = ['lnp_order_id', 'order_kind', 'project_code', 'project_level', 'owner_name', 'status',
    'build_started_on', 'build_finished_on', 'linear_started_on', 'linear_finished_on']
  const page = checkPage('LnpOrderList.vue', 'lnp-order', keys)
  const config = declarations(page).HEADER_COLUMNS.properties
  assert.deepEqual(config.map((field) => field.key.name), keys)
  for (const field of config.slice(-4)) {
    assert.equal(field.value.properties.find((prop) => prop.key.name === 'type').value.value, 'date')
  }
})

test('库存工作台和 Excel 共用同一组管理列', () => {
  const keys = ['project_code', 'library_no', 'batch_no']
  const page = checkPage('MrnaLibrary.vue', 'mrna-library', keys)
  assert.match(page.template.content, /<WorkbenchSheet v-else/)
  assert.match(page.script.content, /orderListHeaders\('mrna-library', HEADER_MENU_COLUMNS\)/)
  const { descriptor } = parse(`<script>${source('mrnaColumns.js')}</script>`)
  const { FIELDS, SHEET_KEYS, HEADER_MENU_COLUMNS } = declarations(descriptor)
  const headers = FIELDS.arguments[0].properties.filter((field) =>
    field.value.properties.some((prop) => prop.key.name === 'header'))
  assert.equal(HEADER_MENU_COLUMNS.callee.name, 'headerMenuColumns')
  assert.deepEqual(headers.map((field) => field.key.name), keys)
  assert.deepEqual(SHEET_KEYS.elements.map((item) => item.value).filter((key) => keys.includes(key)), keys)
})
