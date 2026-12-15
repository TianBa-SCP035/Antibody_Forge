import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { cancelledMode, flowPageStatusText, flowPageStatusTone, synthesisActionLayout, withCancelledMode } from './synthesisColumns.js'

const filename = 'SynthesisProgress.vue'
const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
const { scriptAst } = compileScript(descriptor, { id: filename })
const methods = scriptAst.find(node => node.type === 'ExportDefaultDeclaration')
  .declaration.properties.find(node => node.key.name === 'methods').value.properties
const navigation = methods.filter(node => [
  'switchRecordView', 'listFilterStorageKey', 'buildQuery', 'toggleQuickFilter',
  'rowActionLayout', 'openRecordDetail', 'onSheetKeydownCapture',
].includes(node.key.name))
  .map(node => descriptor.script.content.slice(node.start, node.end)).join(',')
const actions = runInNewContext(`({${navigation}})`, { cancelledMode, withCancelledMode, synthesisActionLayout })

const rowFile = 'SynthesisRowActions.vue'
const { descriptor: rowActions } = parse(readFileSync(new URL(rowFile, import.meta.url), 'utf8'), { filename: rowFile })
const rowOptions = compileScript(rowActions, { id: rowFile }).scriptAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
const command = rowOptions.find(node => node.key.name === 'methods').value.properties.find(node => node.key.name === 'onCommand')
const { onCommand } = runInNewContext(`({${rowActions.script.content.slice(command.start, command.end)}})`)

test('待办在工作台、Excel 和抽屉中都能调用状态展示方法', () => {
  const setup = scriptAst.find(node => node.type === 'ExportDefaultDeclaration')
    .declaration.properties.find(node => node.key.name === 'setup')
  const bindings = runInNewContext(`({${descriptor.script.content.slice(setup.start, setup.end)}}).setup()`, {
    useUserStore: () => ({}), DRAFT_ACTION_TITLE: '', Download: {}, Refresh: {}, VHH_STATUS_OPTIONS: [],
    fetchSynthesisRecordedTargets: () => {}, flowPageStatusText, flowPageStatusTone,
  })
  for (const formatter of [flowPageStatusText, flowPageStatusTone]) {
    assert.equal(bindings[formatter.name]('待检测'), formatter('待检测'))
  }
})

test('工作台与 Excel 详情事件分开，待办先保存再打开本单抽屉；操作键不交给 Excel 编辑', async () => {
  const row = { id: 1 }
  const vm = { ...actions, canClaim: false, engCoversRow: () => false, showPlateLayout: () => false }
  assert.equal(vm.rowActionLayout(row).detail, 'detail')
  assert.equal(descriptor.template.content.match(/@record="openRecordDetail"/g).length, 2)
  assert.equal(descriptor.template.content.match(/@detail="openSerumProject"/g).length, 3)
  vm.flowPending = true
  assert.deepEqual(vm.rowActionLayout(row), { detail: 'record', claim: false, menu: [] })
  assert.deepEqual(vm.rowActionLayout(row, true), { detail: null, claim: false, menu: [] })
  const opened = []
  vm.openDrawer = record => opened.push(record)
  for (const saved of [false, true]) {
    vm.flushAllEdits = async () => saved
    await vm.openRecordDetail(row)
    assert.equal(opened.length, Number(saved))
  }
  assert.equal(opened[0], row)
  vm.onSheetKeydownCapture({ key: ' ', target: { closest: selector => selector === '.synthesis-row-actions' } })
})

test('同一点击菜单按抽屉和权限补项，草稿锁定，上一条下一条仍独立', () => {
  const row = { id: 2, source_one_id: 1, order_kind: '改造', order_no: 'TRF-2', has_drift: true }
  const vm = {
    ...actions, canClaim: true, canCreate: true, canFullEdit: true, canPlaceGroupA: true,
    engCoversRow: () => false, showPlateLayout: record => Boolean(record.id),
  }
  assert.deepEqual(vm.rowActionLayout(row).menu, ['pairing', 'place', 'cancel'])
  assert.deepEqual(vm.rowActionLayout(row, true).menu, ['pairing', 'place', 'layout', 'duplicate', 'adopt', 'cancel'])
  vm.flowPending = true
  assert.deepEqual(vm.rowActionLayout(row, true).menu, ['pairing', 'place', 'layout', 'duplicate', 'adopt'])
  Object.assign(vm, { flowPending: false, canFullEdit: false, canPlaceGroupA: false, canPmEdit: true })
  assert.deepEqual(vm.rowActionLayout(row, true).menu, ['pairing', 'layout', 'duplicate'])
  vm.canAssayMainEdit = true
  assert.deepEqual(vm.rowActionLayout(row).menu, ['pairing', 'cancel'])
  const template = rowActions.template.content
  assert.deepEqual(compileTemplate({ source: template, filename: rowFile, id: rowFile }).errors, [])
  assert.equal(template.match(/<el-dropdown\s/g).length, 1)
  assert.match(template, /v-if="layout.menu.length"\s+trigger="click"/)
  assert.match(template, /<el-dropdown-menu @mousedown.stop @click.stop>/)
  assert.match(template, /:divided="index > 0 && items\[key\].destructive"/)
  assert.match(descriptor.template.content, /@shift="shiftEditor"/)
  assert.match(descriptor.template.content, /:key="editingRow.id"[^>]+:disabled="!editingRow.id"/)
  onCommand.call({ row: {}, layout: vm.rowActionLayout({}, true), disabled: true, $emit: assert.fail }, { key: 'duplicate' })
})

test('切行或动作变化后丢弃旧菜单命令，禁用项不触发，删除和取消仍交由原确认入口', () => {
  const calls = []
  const row = { id: 3 }
  const vm = {
    row, layout: { menu: ['duplicate', 'cancel'] }, canDelete: false,
    items: { duplicate: {}, cancel: { destructive: true }, delete: { destructive: true } },
    $emit: (name, record) => calls.push([name, record]),
  }
  onCommand.call(vm, { key: 'duplicate', id: 2 })
  onCommand.call(vm, { key: 'place', id: 3 })
  onCommand.call(vm, { key: 'cancel', id: 3 })
  assert.deepEqual(calls, [])
  onCommand.call(vm, { key: 'duplicate', id: 3 })
  vm.canDelete = true
  onCommand.call(vm, { key: 'cancel', id: 3 })
  vm.layout.menu = ['delete']
  onCommand.call(vm, { key: 'cancel', id: 3 })
  onCommand.call(vm, { key: 'delete', id: 3 })
  assert.deepEqual(calls, [['duplicate', row], ['delete', row], ['delete', row]])
})

test('主列表与导出使用服务端默认分组，点击表头、切队列和流式视图不被覆盖', () => {
  const vm = {
    ...actions, listQuery: { page: 2, limit: 20, sort_field: '', sort_dir: '' },
    headerFilterPayload: () => [{ field: 'status', include: ['已取消'] }],
  }
  const payload = vm.buildQuery()
  assert.ok(!('sort_field' in payload) && !('sort_dir' in payload))
  assert.equal(payload.page, 2)
  assert.deepEqual(payload.field_filters, vm.headerFilterPayload())
  for (const [field, dir] of [['synthetic_date', 'desc'], ['target_name', 'asc'], ['sort_order', '']]) {
    Object.assign(vm.listQuery, { sort_field: field, sort_dir: dir })
    assert.equal(vm.buildQuery().sort_field, field)
    assert.equal(vm.buildQuery().sort_dir, dir || undefined)
  }
  vm.flowPending = true
  vm.listQuery = {}
  assert.equal(vm.buildQuery().flow_pending, true)
  assert.ok(!('sort_field' in vm.buildQuery()))
})

test('取消单只用原状态筛选，点待认领时保留其他状态和筛选', () => {
  assert.doesNotMatch(descriptor.template.content, /已取消工单筛选|不含已取消|只看已取消/)
  assert.match(descriptor.template.content, /v-model="listQuery.status"/)
  const vm = {
    ...actions, listQuery: { status: ['待下单', '已取消'], target_name: 'A' },
    statusFilter: { values: ['待下单', '已取消'] }, headerFilters: {}, loads: 0,
    dropHeaderFilter(key) { delete this.headerFilters[key] },
    headerWriteTop(key, filter) { this.listQuery[key] = filter.values[0]; return true },
    handleFilter() { this.loads += 1 },
  }
  vm.toggleQuickFilter('unassigned')
  assert.equal(vm.loads, 1)
  assert.deepEqual(vm.listQuery, { status: '待下单', target_name: 'A', quick_filter: 'unassigned' })
})

test('切换记录视图先保存编辑，再按离开页保存筛选，两个方向的筛选键独立', async () => {
  for (const [flowPending, key, target] of [
    [false, 'synthesisProgress', 'DiscoveryFlowPending'],
    [true, 'synthesisFlowPending', 'DiscoverySynthesisProgress'],
  ]) {
    const calls = []
    const page = {
      ...actions, flowPending,
      async flushAllEdits() { calls.push('save'); return true },
      persistListFilters() { calls.push(this.listFilterStorageKey()) },
      $router: { push: route => calls.push(route.name) },
    }
    await page.switchRecordView()
    assert.deepEqual(calls, ['save', key, target])
  }
})

test('有草稿、正在提交或保存失败时停留在当前视图', async () => {
  for (const state of [{ isDraftEditing: true }, { draftSaving: true }, {}]) {
    const page = {
      ...actions, ...state,
      async flushAllEdits() { assert.deepEqual(state, {}); return false },
      persistListFilters: assert.fail,
      $router: { push: assert.fail },
    }
    await page.switchRecordView()
  }
})
