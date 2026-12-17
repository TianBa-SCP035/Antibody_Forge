import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compile, h } from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

import { workbenchRowClickMixin } from '../../../components/workbench/workbenchDrawerMixin.js'
import workbenchHeaderMenuMixin from '../../../components/workbench/workbenchHeaderMenu.js'
import { SHEET_COLUMNS, WORKBENCH_COLUMNS } from './lnpOrderColumns.js'

function source(file) {
  return readFileSync(new URL(file, import.meta.url), 'utf8')
}

function declarations(descriptor) {
  const { scriptAst } = compileScript(descriptor, { id: descriptor.filename })
  return Object.fromEntries(scriptAst.flatMap((node) => (node.declaration || node).declarations || [])
    .map(({ id, init }) => [id.name, init]))
}

function pageMethods(filename, bindings = {}) {
  const { descriptor } = parse(source(filename), { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const page = scriptAst.find((node) => node.type === 'ExportDefaultDeclaration').declaration
  const methods = page.properties.find((prop) => prop.key.name === 'methods').value
  return runInNewContext(`(${descriptor.script.content.slice(methods.start, methods.end)})`, { showPrepVolume: String, ...bindings })
}

function orderEditor(saveLnpOrder) {
  const EDITABLE = ['project_code', 'status', 'mrna_type', 'lipid']
  const vm = {
    ...pageMethods('LnpOrderList.vue', { EDITABLE, saveLnpOrder, notifyApiError() {} }),
    canEdit: true, editableKeys: new Set(EDITABLE), listQuery: { page: 3 },
    list: [{ id: 1, project_code: '原值', status: '甲' }, { id: 2, project_code: '下一行' }],
    pendingSaves: new Map(), listMrnaUi: {}, lipidPresets: [], mrnaQueued: {}, navigationSeq: 0,
    refreshAfterSave(...keys) { this.refreshed = keys },
    drawerVisible: true,
  }
  vm.applyOrder(vm.list[0])
  return vm
}

test('下单连续修改时只使用确认后的基线，切行等保存，翻页关闭离开列表的详情', async () => {
  const calls = []
  const vm = orderEditor(async ({ id, project_code, _expected }) => {
    calls.push([project_code, _expected.project_code])
    return { id, project_code, status: '甲' }
  })
  vm.editingRow.project_code = '第一版'
  const first = vm.saveManual('project_code')
  vm.editingRow.project_code = '最终版'
  const next = vm.openDrawer(vm.list[1])
  assert.equal(vm.editingRow.id, 1)
  await Promise.all([first, next])
  assert.deepEqual(calls, [['第一版', '原值'], ['最终版', '第一版']])
  assert.deepEqual(vm.refreshed, ['project_code'])
  assert.equal(vm.editingRow.id, 2)
  vm.list = []
  vm.onPageLoaded({ page: 1 })
  assert.equal(vm.listQuery.page, 1)
  assert.equal(vm.drawerVisible, false)
  assert.equal(vm.editingRow, null)
})

test('下单保存失败不丢草稿、不切行、不把旧值写进新行', async () => {
  const vm = orderEditor(async () => { throw new Error('冲突') })
  vm.editingRow.project_code = '草稿'
  await vm.openDrawer(vm.list[1])
  assert.equal(vm.editingRow.project_code, '草稿')
  assert.equal(vm.manualSnapshot.project_code, '原值')
  assert.equal(vm.list[1].project_code, '下一行')
  assert.equal(vm.saveFailed, true)
})

test('下单自定义框仅选择其他不清空原值；切行前补存未失焦的输入，迟到的回包不盖新值', async () => {
  const calls = []
  const vm = orderEditor(async ({ id, lipid, _expected }) => {
    calls.push([lipid, _expected.lipid])
    return { id, lipid }
  })
  vm.lipidPresets = ['默认']
  vm.applyOrder({ ...vm.list[0], lipid: '默认' })
  vm.pickLipid('其他')
  await vm.saveCustomLipid()
  assert.equal(vm.editingRow.lipid, '默认')
  assert.equal(calls.length, 0)
  vm.setCustomLipid('第一版')
  const first = vm.saveCustomLipid()
  vm.setCustomLipid('  第二版  ')
  await first
  assert.equal(vm.lipidCustom, '  第二版  ')
  await vm.openDrawer(vm.list[1])
  assert.deepEqual(calls, [['第一版', '默认'], ['第二版', '第一版']])
  assert.equal(vm.editingRow.id, 2)
  assert.equal(vm.lipidCustom, '')
  vm.syncEditingOrder({ id: 2, lipid: '来自刷新' })
  assert.equal(vm.lipidCustom, '来自刷新')
})

test('下单连续改两格时首笔失败不二次发送、不关闭，第二格照常保存', async () => {
  const calls = []
  const vm = orderEditor(async ({ id, project_code, status }) => {
    calls.push(project_code || status)
    if (project_code) throw new Error('冲突')
    return { id, status }
  })
  vm.editingRow.project_code = '修改'
  vm.saveManual('project_code')
  vm.saveStatus(vm.list[0], '乙')
  await vm.closeOrder(() => assert.fail('不能关闭'))
  assert.deepEqual(calls, ['修改', '乙'])
  assert.equal(vm.editingRow.project_code, '修改')
  assert.equal(vm.list[0].status, '乙')
})

test('列表快捷修改同步当前详情，并按状态重查', async () => {
  const vm = orderEditor(async ({ id, status }) => ({ id, status }))
  await vm.saveStatus(vm.list[0], '乙')
  assert.equal(vm.editingRow.status, '乙')
  assert.equal(vm.manualSnapshot.status, '乙')
  assert.deepEqual(vm.refreshed, ['status'])
})

test('三张普通表拖选当前格不打开详情；其他选区、单击和直接查看不受影响', () => {
  for (const file of ['LnpWeekly.vue', 'MrnaLibrary.vue', 'LnpOrderList.vue']) {
    const row = { id: 1 }
    const target = {}
    const vm = {
      ...workbenchRowClickMixin.methods,
      ...pageMethods(file),
      applyOrder(item) { this.editingRow = item },
      applyStock(item) { this.editingRow = item },
      loadDetailQc() {},
    }
    const selection = { isCollapsed: false, containsNode: (node, partial) => node === target && partial }
    const view = { getSelection: () => selection }
    const tr = {}
    const padding = { closest: selector => selector.includes('.el-table__row') ? tr : null }
    vm.rememberRowPress({ target: padding, button: 0, clientX: 5, clientY: 8 })
    vm.openDrawer(row, {}, { target: padding, view, detail: 1, clientX: 18, clientY: 8 })
    assert.equal(vm.editingRow, undefined, file)
    vm.openDrawer(row, {}, { target, view })
    assert.equal(vm.editingRow, undefined, file)
    for (const event of [{ target: {}, view }, { target, view }, undefined]) {
      vm.drawerVisible = false
      if (event?.target === target) selection.isCollapsed = true
      vm.openDrawer(row, {}, event)
      assert.equal(vm.drawerVisible, true, file)
      assert.equal(vm.editingRow.id, row.id, file)
    }
  }
})

function checkPage(filename, path, keys) {
  const { descriptor, errors } = parse(source(filename), { filename })
  assert.deepEqual(errors, [])
  const template = descriptor.template.content
  assert.deepEqual(compileTemplate({ source: template, filename, id: filename }).errors, [])
  if (path === 'lnp-order') {
    for (const columns of [WORKBENCH_COLUMNS, SHEET_COLUMNS]) {
      assert.deepEqual(columns.map(column => column.key).filter(key => keys.includes(key)), keys)
    }
    assert.match(template, /:header-menu-states="headerMenuStates"/)
    assert.match(template, /@header-menu="openHeaderMenu"/)
  } else {
    assert.deepEqual([...template.matchAll(/column-key="(\w+)"/g)].map((match) => match[1]), keys)
    assert.deepEqual([...template.matchAll(/headerMenuStates\.(\w+)/g)].map((match) => match[1]), keys)
    assert.match(template, /@header-click="onTableHeaderClick"/)
  }
  assert.match(template, /WorkbenchHeaderFilterChip v-bind="headerChipBind"/)
  assert.match(template, /WorkbenchHeaderMenu v-bind="headerMenuBind"/)
  assert.ok(descriptor.script.content.includes(`orderListHeaders('${path}',`))
  return descriptor
}

function topProps(node) {
  const top = node.properties.find((prop) => prop.key.name === 'top')
  if (!top) return null
  return Object.fromEntries(top.value.properties.map((prop) => [prop.key.name, prop.value.value]))
}

test('每周表头按当前周、关键词、导出状态与其他列联合查询，候选不含分页限制', () => {
  const keys = ['dose_date', 'project_code', 'target_name', 'species', 'owner_name']
  const page = checkPage('LnpWeekly.vue', 'lnp-weekly', keys)
  assert.match(page.template.content, /v-bind="quickFilterBind"/)
  assert.match(page.template.content, /placeholder="项目编号 \/ 关键词"/)
  assert.match(page.template.content, /title="搜索项目编号、靶点、种属、负责人、mRNA类型"/)
  const config = declarations(page).HEADER_COLUMNS.properties
  assert.deepEqual(config.map((field) => [field.key.name, topProps(field.value)]), [
    ['dose_date', null],
    ['project_code', null],
    ['target_name', null],
    ['species', null],
    ['owner_name', { query: 'owner_name', viaHeader: true }],
  ])
  const listQuery = { page: 3, limit: 50, keyword: '甲', export_status: '已导出', sort_field: 'project_code', sort_dir: 'desc', owner_name: '甲' }
  const filters = [{ field: 'owner_name', values: ['甲'] }]
  const vm = {
    ...workbenchHeaderMenuMixin.methods,
    ...pageMethods('LnpWeekly.vue'), pickedWeek: '2026-12-07', weekStart: '2026-12-14',
    listQuery: { ...listQuery },
    headerMenuColumns: { owner_name: { top: { query: 'owner_name', viaHeader: true } } },
    headerFilters: {},
    fetchHeaderValues: query => query,
  }
  const query = vm.buildQuery()
  const { owner_name: _owner, ...rest } = listQuery
  assert.deepEqual({ ...query }, { ...rest, week_start: vm.pickedWeek, field_filters: filters })
  assert.equal(query.export_status, '已导出')
  assert.equal(query.owner_name, undefined)
  assert.equal(vm.listQuery.field_filters, undefined)
  assert.equal(vm.listQuery.owner_name, '甲')
  vm.headerFilters.project_code = { values: ['X1'] }
  const choices = vm.loadHeaderMenuValues('owner_name')
  assert.deepEqual(choices.field_filters, [{ field: 'project_code', values: ['X1'] }])
  assert.equal(choices.week_start, vm.pickedWeek)
  assert.equal(choices.page, undefined)
  assert.equal(choices.limit, undefined)
  assert.equal(choices.export_status, '已导出')
  vm.clearHeaderFilters()
  vm.changeQuickFilter('owner_name', '')
  vm.pickedWeek = ''
  const open = vm.buildQuery()
  assert.equal(open.field_filters, undefined)
  assert.equal(open.week_start, vm.weekStart)
  assert.equal(open.export_status, '已导出')
})

test('每周重置清掉负责人条件，不换周', () => {
  const vm = {
    ...workbenchHeaderMenuMixin.methods,
    ...pageMethods('LnpWeekly.vue'),
    pickedWeek: '2026-12-07',
    listQuery: { page: 4, limit: 100, keyword: '甲', export_status: '已导出', owner_name: '乙', sort_field: 'project_code', sort_dir: 'asc' },
    headerMenuColumns: { owner_name: { top: { query: 'owner_name', viaHeader: true } } },
    headerFilters: { project_code: { values: ['X1'] } },
    handleFilter() { this.sent = this.buildQuery() },
  }
  vm.resetFilters()
  assert.equal(vm.listQuery.keyword, '')
  assert.equal(vm.listQuery.export_status, '')
  assert.equal(vm.listQuery.owner_name, '')
  assert.equal(vm.pickedWeek, '2026-12-07')
  assert.equal(vm.sent.week_start, '2026-12-07')
  assert.equal(vm.sent.owner_name, undefined)
  assert.equal(vm.sent.field_filters, undefined)
})

test('下单管理列与四个日期分别绑定表头', () => {
  const keys = ['lnp_order_id', 'order_kind', 'project_code', 'project_level', 'target_name', 'owner_name', 'status',
    'build_started_on', 'build_finished_on', 'linear_started_on', 'linear_finished_on']
  const page = checkPage('LnpOrderList.vue', 'lnp-order', keys)
  assert.match(page.template.content, /v-bind="quickFilterBind"/)
  assert.match(page.template.content, /placeholder="下单号 \/ 关键词"/)
  assert.match(page.template.content, /title="搜索下单号、项目、靶点、种属、笼位"/)
  const config = declarations(page).HEADER_COLUMNS.properties
  assert.deepEqual(config.map((field) => field.key.name), keys)
  assert.deepEqual(config.map((field) => topProps(field.value)), [
    null, null,
    { query: 'project_code', kind: 'codes', viaHeader: true },
    null,
    { query: 'target_name', kind: 'contains', viaHeader: true },
    { query: 'owner_name', viaHeader: true },
    { query: 'record_status', viaHeader: true },
    null, null, null, null,
  ])
  for (const field of config.slice(-4)) {
    assert.equal(field.value.properties.find((prop) => prop.key.name === 'type').value.value, 'date')
  }
})

test('下单类型按需展开编辑，不触发行详情；操作按钮沿用全局尺寸', () => {
  const template = parse(source('LnpOrderList.vue')).descriptor.template.content
  const cell = template.split('<template #mrna_type=')[1].split('<template #status=')[0]
  assert.match(cell, /@click\.capture="hasCellSelection\(\$event\).*stopPropagation\(\)"/)
  assert.match(cell, /@click\.stop>\s*<ElPopover v-if="canEdit && row.id"[^>]*trigger="click"[^>]*:persistent="false"/)
  assert.match(cell, /<span role="button" tabindex="0"/)
  assert.match(cell, /#reference>[\s\S]*listMrnaCustom\(row\) \|\| listMrnaChoice\(row\)/)
  assert.match(cell, /pickListMrna\(row, value\)[\s\S]*@blur="saveListCustomMrna\(row\)"[\s\S]*<\/ElPopover>/)
  assert.match(cell, /<\/ElPopover>\s*<span v-else>{{ row.mrna_type .*<\/span>\s*<span v-if="row.type_mismatch"/)
  assert.doesNotMatch(template, /<ElButton[^>]*class="list-table-action-btn"[^>]*\bsize=/)
})

test('库存抽屉只读时保留位置文字，有权限也不编辑只读字段', async () => {
  const template = parse(source('MrnaLibrary.vue')).descriptor.template.content
  const slot = template.match(/<template #field="\{ field \}">([\s\S]*?)<\/template>/)[1]
  const render = compile(slot, { prefixIdentifiers: true })
  const { display, stockInputValue } = pageMethods('MrnaLibrary.vue')
  const field = (key, canEdit) => renderToString(h({
    components: { ElInput: () => h('input'), WorkbenchDrawerField: () => h('input') },
    methods: { display, stockInputValue },
    data: () => ({
      canEdit, field: { key }, readonlyKeys: new Set(['stock_total']),
      editingRow: { id: 1, locations: '甲、乙', stock_total: 0 },
    }),
    render,
  }))
  assert.equal(await field('locations', false), '<span class="drawer-readonly">甲、乙</span>')
  assert.match(await field('locations', true), /^<input/)
  assert.equal(await field('stock_total', true), '<span class="drawer-readonly">0</span>')
})

test('库存工作台和 Excel 默认展示列、顺序及表头筛选一致', () => {
  const keys = ['project_code', 'library_no', 'mrna_category', 'target_name', 'batch_no']
  const page = checkPage('MrnaLibrary.vue', 'mrna-library', keys)
  assert.match(page.template.content, /v-bind="quickFilterBind"/)
  assert.match(page.template.content, /placeholder="种属、区段 \/ 关键词"/)
  assert.match(page.template.content, /title="搜索项目编号、库编号、mRNA分类、靶点、种属、区段、批号"/)
  assert.match(page.script.content, /headerFilterState\(key\)/)
  assert.doesNotMatch(page.script.content, /headerFilters\[key\]/)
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
  assert.deepEqual(workbenchLabels, [...SHEET_KEYS.elements.map((item) => labels[item.value]), '备注'])
  assert.equal(SHEET_KEYS.elements.some((item) => item.value === 'remark'), false)
  assert.equal(HEADER_MENU_COLUMNS.callee.name, 'headerMenuColumns')
  assert.deepEqual(headers.map((field) => field.key.name), keys)
  assert.deepEqual(headers.map((field) => topProps(field.value.properties.find((prop) => prop.key.name === 'header').value)), [
    { query: 'project_code', kind: 'codes', viaHeader: true },
    { query: 'library_no', kind: 'codes', viaHeader: true },
    null,
    { query: 'target_name', kind: 'contains', viaHeader: true },
    { query: 'batch_no', kind: 'codes', viaHeader: true },
  ])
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
