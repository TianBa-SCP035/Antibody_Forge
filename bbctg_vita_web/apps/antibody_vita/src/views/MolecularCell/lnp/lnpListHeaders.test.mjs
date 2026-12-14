import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compile } from 'vue'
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

test('下单类型按需展开编辑，不触发行详情；操作按钮沿用全局尺寸', () => {
  const template = parse(source('LnpOrderList.vue')).descriptor.template.content
  const cell = template.match(/<ElTableColumn label="mRNA类型"[^>]*>([\s\S]*?)<\/ElTableColumn>/)[1]
  assert.match(cell, /@click\.stop>\s*<ElPopover[^>]*trigger="click"[^>]*:persistent="false"/)
  assert.match(cell, /#reference>[\s\S]*listMrnaCustom\(row\) \|\| listMrnaChoice\(row\)/)
  assert.match(cell, /pickListMrna\(row, value\)[\s\S]*@blur="saveListCustomMrna\(row\)"[\s\S]*<\/ElPopover>/)
  assert.match(cell, /<\/ElPopover>\s*<span v-if="row.type_mismatch"/)
  assert.doesNotMatch(template, /<ElButton[^>]*class="list-table-action-btn"[^>]*\bsize=/)
})

test('库存工作台和 Excel 默认展示列、顺序及表头筛选一致', () => {
  const keys = ['project_code', 'library_no', 'batch_no']
  const page = checkPage('MrnaLibrary.vue', 'mrna-library', keys)
  assert.match(page.template.content, /<WorkbenchSheet v-else/)
  assert.match(page.script.content, /orderListHeaders\('mrna-library', HEADER_MENU_COLUMNS\)/)
  const { descriptor } = parse(`<script>${source('mrnaColumns.js')}</script>`)
  const { FIELDS, SHEET_KEYS, HEADER_MENU_COLUMNS } = declarations(descriptor)
  const fields = FIELDS.arguments[0].properties
  const headers = fields.filter((field) =>
    field.value.properties.some((prop) => prop.key.name === 'header'))
  const labels = Object.fromEntries(fields.map((field) => [
    field.key.name, field.value.properties.find((prop) => prop.key.name === 'label').value.value,
  ]))
  const workbenchLabels = [...page.template.content.matchAll(/<ElTableColumn\b[^>]* label="([^"]+)"/g)]
    .map((match) => match[1]).filter((label) => label !== '操作')
  assert.deepEqual(workbenchLabels, SHEET_KEYS.elements.map((item) => labels[item.value]))
  assert.equal(HEADER_MENU_COLUMNS.callee.name, 'headerMenuColumns')
  assert.deepEqual(headers.map((field) => field.key.name), keys)
  assert.deepEqual(SHEET_KEYS.elements.map((item) => item.value).filter((key) => keys.includes(key)), keys)
})

test('库存工作台点行打开抽屉，Excel 只点详情打开，删除仅管理人可见', () => {
  const template = parse(source('MrnaLibrary.vue')).descriptor.template.content
  assert.match(template, /<ElTable\s[^>]*@row-click="openDrawer"/)
  const sheet = template.match(/<WorkbenchSheet[\s\S]*?<\/WorkbenchSheet>/)[0]
  assert.doesNotMatch(sheet, /@(row|cell)-(click|dblclick)/)
  const slot = sheet.match(/<template #actions="\{ row \}">([\s\S]*?)<\/template>/)[1]
  const render = compile(slot, { isCustomElement: () => true, prefixIdentifiers: true })
  for (const canManage of [false, true]) {
    const row = { id: 1 }
    const events = []
    const group = render({
      canManage, row, openDrawer: (item) => events.push(['详情', item]), deleteRow: (item) => events.push(['删除', item]),
    }, [])
    const buttons = group.children.filter((node) => node.type === 'ElButton')
    const labels = canManage ? ['详情', '删除'] : ['详情']
    assert.deepEqual(buttons.map((button) => button.children.trim()), labels)
    let stopped = 0
    const event = { stopPropagation: () => { stopped += 1 } }
    group.props.onMousedown(event)
    assert.deepEqual(events, [])
    for (const button of buttons) button.props.onClick(event)
    assert.equal(stopped, 1 + buttons.length)
    assert.deepEqual(events, labels.map((label) => [label, row]))
  }
})

test('仅库存工作台关闭列重置提示和右键处理，通用切换按钮默认行为不变', () => {
  assert.match(source('MrnaLibrary.vue'), /:column-reset-enabled="isExcelMode"/)
  const { descriptor } = parse(source('../../../components/workbench/WorkbenchViewToggle.vue'))
  const toggle = runInNewContext(`(${descriptor.script.content.split('export default ')[1]})`, {
    ElButton: {}, ElIcon: {}, ViewIcon: {}, WORKBENCH_VIEW: 'workbench', EXCEL_VIEW: 'excel',
  })
  assert.equal(toggle.props.columnResetEnabled.default, true)
  for (const [isExcel, columnResetEnabled] of [[false, false], [true, true], [false, true]]) {
    const calls = []
    const vm = { isExcel, columnResetEnabled, $emit: (event) => calls.push(event) }
    const title = toggle.computed.title.call(vm)
    assert.match(title, /点击切换/)
    assert.equal(/Shift|右键/.test(title), columnResetEnabled)
    toggle.methods.onContextMenu.call(vm, { preventDefault: () => calls.push('prevent') })
    assert.deepEqual(calls, columnResetEnabled ? ['prevent', 'reset-columns'] : [])
  }
})
