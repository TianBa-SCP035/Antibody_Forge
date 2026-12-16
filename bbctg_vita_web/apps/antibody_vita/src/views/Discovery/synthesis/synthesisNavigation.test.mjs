import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { createLatestRequest } from '../../../utils/latestRequest.ts'
import { cancelledMode, flowPageStatusText, flowPageStatusTone, synthesisActionLayout, withCancelledMode } from './synthesisColumns.js'

const filename = 'SynthesisProgress.vue'
const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
const { scriptAst } = compileScript(descriptor, { id: filename })
const methods = scriptAst.find(node => node.type === 'ExportDefaultDeclaration')
  .declaration.properties.find(node => node.key.name === 'methods').value.properties
const navigation = methods.filter(node => [
  'switchRecordView', 'listFilterStorageKey', 'buildQuery', 'toggleQuickFilter', 'resetFilters',
  'rowActionLayout', 'openRecordDetail', 'onSheetKeydownCapture',
  'loadAssayBreakdown', 'assayCount', 'pickAssayBreakdown', 'handleViewGroup',
  'beginFlowCell', 'onFlowCellKeydown', 'commitFlowCell',
  'prepareRouteLeave', 'finishRouteLeave', 'closeResultStage',
].includes(node.key.name))
  .map(node => descriptor.script.content.slice(node.start, node.end)).join(',')
const actions = runInNewContext(`({${navigation}})`, {
  ElMessage: { warning() {} },
  emptyQuery: () => ({ page: 1, limit: 20, sort_dir: '' }),
  cancelledMode, withCancelledMode, synthesisActionLayout, setTimeout, clearTimeout, notifyApiError: assert.fail,
})

const rowFile = 'SynthesisRowActions.vue'
const { descriptor: rowActions } = parse(readFileSync(new URL(rowFile, import.meta.url), 'utf8'), { filename: rowFile })
const rowOptions = compileScript(rowActions, { id: rowFile }).scriptAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
const command = rowOptions.find(node => node.key.name === 'methods').value.properties.find(node => node.key.name === 'onCommand')
const { onCommand } = runInNewContext(`({${rowActions.script.content.slice(command.start, command.end)}})`)

test('待办在工作台、Excel 和抽屉中都能调用状态展示方法', () => {
  const setup = scriptAst.find(node => node.type === 'ExportDefaultDeclaration')
    .declaration.properties.find(node => node.key.name === 'setup')
  const bindings = runInNewContext(`({${descriptor.script.content.slice(setup.start, setup.end)}}).setup()`, {
    useDrawerRouteGuard() {}, useUserStore: () => ({}), DRAFT_ACTION_TITLE: '', Download: {}, Refresh: {}, VHH_STATUS_OPTIONS: [],
    fetchSynthesisRecordedTargets: () => {}, flowPageStatusText, flowPageStatusTone,
  })
  for (const formatter of [flowPageStatusText, flowPageStatusTone]) {
    assert.equal(bindings[formatter.name]('待检测'), formatter('待检测'))
  }
})

test('离开合成页前保留未提交的弹窗，离开后清理预览并使旧请求失效', () => {
  const vm = {
    ...actions, $refs: { resultDialog: { pendingUploads: 1 } },
    cellLineVisible: true, cellLineRow: { text: '原值' }, cellLineField: 'text', cellLineDraft: '原值',
    assayBreakdownRequest: createLatestRequest(), assayBreakdownVisible: true,
    pairingVisible: true, plateLayoutVisible: true, resultVisible: true, resultStage: {},
    affinityPreviewZipId: 7, affinityFileRequest: 10, resultSession: 2,
  }
  assert.equal(vm.prepareRouteLeave(), false)
  vm.$refs.resultDialog.pendingUploads = 0
  vm.cellLineDraft = '未提交'
  assert.equal(vm.prepareRouteLeave(), false)
  assert.equal(vm.cellLineVisible, true)
  vm.cellLineDraft = '原值'
  assert.equal(vm.prepareRouteLeave(), true)
  assert.equal(vm.resultVisible, true)
  vm.finishRouteLeave()
  for (const key of ['cellLineVisible', 'assayBreakdownVisible', 'pairingVisible', 'plateLayoutVisible', 'resultVisible']) {
    assert.equal(vm[key], false)
  }
  assert.equal(vm.affinityPreviewZipId, null)
  assert.equal(vm.resultStage, null)
  assert.equal(vm.affinityFileRequest, 11)
  assert.equal(vm.resultSession, 3)
})

test('首次挂载即显示的预览也会加载；关闭再切单时，旧回包不会覆盖当前行', async () => {
  for (const file of ['SynthesisPairingDialog.vue', 'SynthesisResultDialog.vue', 'SynthesisPlateLayoutDialog.vue']) {
    const { descriptor: dialog } = parse(readFileSync(new URL(file, import.meta.url), 'utf8'), { filename: file })
    const nodes = compileScript(dialog, { id: file }).scriptAst.find(n => n.type === 'ExportDefaultDeclaration').declaration.properties
    const source = nodes.filter(n => ['computed', 'methods', 'watch', 'data'].includes(n.key.name))
      .map(n => dialog.script.content.slice(n.start, n.end)).join(',')
    const old = Promise.withResolvers()
    const load = id => id === 1 ? old.promise : { id, items: [{ id }], files: [{ id }], plates: [{ id }] }
    const options = runInNewContext(`({${source}})`, {
      fetchSynthesisTransfectionPairs: load, listSynthesisFiles: load, fetchSynthesisPlateLayoutPreview: load,
      notifyApiError: assert.fail,
    })
    const vm = { ...options.data(), ...options.methods, modelValue: true, row: { id: 1 }, $emit() {} }
    for (const [key, get] of Object.entries(options.computed)) Object.defineProperty(vm, key, { get })
    const watcher = options.watch.visibleId
    assert.equal(watcher.immediate, true)
    const first = vm[watcher.handler]()
    assert.equal(vm.loading, true)
    vm.modelValue = false
    await vm[watcher.handler]()
    vm.row = { id: 2 }
    vm.modelValue = true
    await vm[watcher.handler]()
    old.resolve({ id: 1, items: [], files: [], plates: [] })
    await first
    assert.equal((vm.items || vm.files || vm.plates)[0]?.id, 2, file)
    assert.equal(vm.loading, false)
  }
})

test('工作台与 Excel 详情事件分开，待办先保存再打开本单抽屉；操作键不交给 Excel 编辑', async () => {
  const row = { id: 1 }
  const vm = { ...actions, canClaim: false, engCoversRow: () => false, showPlateLayout: () => false }
  assert.equal(vm.rowActionLayout(row).detail, 'detail')
  assert.equal(descriptor.template.content.match(/@record="openRecordDetail"/g).length, 2)
  assert.equal(descriptor.template.content.match(/@detail="openSerumProject"/g).length, 3)
  vm.flowPending = true
  assert.deepEqual(vm.rowActionLayout(row), { detail: 'record', claim: false, direct: [], menu: [] })
  assert.deepEqual(vm.rowActionLayout(row, true), { detail: null, claim: false, direct: [], menu: [] })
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

test('抽屉优先直出版布局，最多四键，不留单项菜单；草稿锁定，上下条独立', () => {
  const row = { id: 2, source_one_id: 1, order_kind: '改造', order_no: 'TRF-2', has_drift: true }
  const vm = {
    ...actions, canClaim: true, canCreate: true, canFullEdit: true, canPlaceGroupA: true,
    engCoversRow: () => false, showPlateLayout: record => Boolean(record.id),
  }
  assert.deepEqual(vm.rowActionLayout(row).menu, ['pairing', 'place', 'cancel'])
  assert.deepEqual(vm.rowActionLayout(row, true).direct, ['layout'])
  assert.deepEqual(vm.rowActionLayout(row, true).menu, ['pairing', 'place', 'duplicate', 'adopt', 'cancel'])
  vm.flowPending = true
  assert.deepEqual(vm.rowActionLayout(row, true).direct, ['layout', 'pairing', 'place'])
  assert.deepEqual(vm.rowActionLayout(row, true).menu, ['duplicate', 'adopt'])
  Object.assign(vm, { flowPending: false, canFullEdit: false, canPlaceGroupA: false, canPmEdit: true })
  assert.deepEqual(vm.rowActionLayout(row, true).menu, ['pairing', 'duplicate'])
  assert.deepEqual(vm.rowActionLayout({ id: 8, source_one_id: 1 }, true).direct, ['layout', 'duplicate'])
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

test('抽屉版布局独立在操作组右侧，更多居中，表格仍靠右对齐', () => {
  const grouped = rowOptions.find(node => node.key.name === 'computed').value.properties.find(node => node.key.name === 'groupedDirect')
  const { groupedDirect } = runInNewContext(`({${rowActions.script.content.slice(grouped.start, grouped.end)}})`)
  const layout = { direct: ['layout', 'duplicate'] }
  assert.deepEqual(groupedDirect.call({ drawer: true, layout }), ['duplicate'])
  assert.deepEqual(groupedDirect.call({ drawer: true, layout: { direct: ['layout'] } }), [])
  const [group, standalone] = rowActions.template.content.split('</WorkbenchRowActionGroup>')
  assert.match(group, /v-for="key in groupedDirect"/)
  assert.match(group, /:placement="drawer \? 'bottom' : 'bottom-end'"/)
  assert.match(group, /type="warning"\s+plain\s+:icon="ArrowDown"/)
  assert.match(standalone, /v-if="drawer && layout.direct.includes\('layout'\)"/)
  assert.match(descriptor.template.content, /<SynthesisRowActions\s+:key="editingRow.id"\s+drawer\b/)
})

test('切行或动作变化后丢弃旧菜单命令，禁用项不触发，删除和取消仍交由原确认入口', () => {
  const calls = []
  const row = { id: 3 }
  const vm = {
    row, layout: { direct: [], menu: ['duplicate', 'cancel'] }, canDelete: false,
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
  vm.layout = { direct: ['delete'], menu: [] }
  onCommand.call(vm, { key: 'cancel', id: 3 })
  onCommand.call(vm, { key: 'delete', id: 3 })
  onCommand.call(vm, { key: 'delete', id: 3 }, true)
  vm.canDelete = false
  onCommand.call(vm, { key: 'delete', id: 3 }, true)
  assert.deepEqual(calls, [['duplicate', row], ['delete', row], ['delete', row]])
})

test('高级重置与右键查询共用入口，保留阶段、每页条数和队列模式', () => {
  assert.match(descriptor.template.content, /@contextmenu\.prevent="resetFilters"/)
  assert.match(descriptor.template.content, /@click="resetFilters">重置全部筛选/)
  for (const isQueueSorted of [true, false]) {
    const vm = {
      ...actions, isQueueSorted,
      listQuery: { page: 4, limit: 200, view_group: 'assay', status: 'x', sort_field: 'owner', sort_dir: 'asc' },
      headerFilters: { owner: {} }, clearHeaderFilters() { this.headerFilters = {} },
      getList() { this.queried = true },
    }
    vm.resetFilters()
    assert.deepEqual({ ...vm.listQuery }, {
      page: 1, limit: 200, view_group: 'assay', sort_field: isQueueSorted ? 'sort_order' : '', sort_dir: '',
    })
    assert.deepEqual(vm.headerFilters, {})
    assert.ok(vm.queried)
  }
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

test('二次点击不重置视图，交叉统计只移除状态条件，旧响应不覆盖新计数', async () => {
  const requests = []
  const vm = {
    ...actions, assayBreakdownRequest: createLatestRequest(), flowPending: true,
    listQuery: { page: 3, limit: 20, status: '流-完成', view_group: 'assay', quick_filter: 'unassigned' },
    activeViewGroup: 'assay',
    headerFilterPayload: () => [{ field: 'status', exclude: ['待检测'] }, { field: 'owner', values: ['甲'] }],
    fetchHeaderValues(query) { return new Promise(resolve => requests.push({ query, resolve })) },
    handleFilter: assert.fail,
  }
  vm.handleViewGroup('assay')
  assert.equal(vm.listQuery.status, '流-完成')
  const old = vm.loadAssayBreakdown()
  const next = vm.loadAssayBreakdown()
  assert.deepEqual(structuredClone(requests[1].query), {
    field: 'status_breakdown', view_group: 'assay', flow_pending: true, quick_filter: 'unassigned',
    field_filters: [{ field: 'owner', values: ['甲'] }],
  })
  requests[1].resolve({ items: [{ value: '待检测', count: 2 }, { value: '检测中', count: 1 }] })
  await next
  requests[0].resolve({ items: [] })
  await old
  assert.equal(vm.assayCount(''), 3)
  assert.equal(vm.assayBreakdownLoading, false)
  assert.equal(vm.assayBreakdownSlow, false)
})

test('待办文本先显示原值，单格编辑可撤回，换行和输入法不误提交，失焦重新核权', () => {
  const calls = []
  const row = { id: 7, flow_detect_item: '原值' }
  const key = 'flow_detect_item'
  const vm = {
    ...actions, flowPending: true, flowCell: null, canEdit: false, $nextTick() {},
    canEditField() { return this.canEdit },
    persistRowValue(...args) { calls.push(args) },
  }
  vm.beginFlowCell(row, key)
  assert.equal(vm.flowCell, null)
  vm.canEdit = true
  vm.beginFlowCell(row, key)
  vm.flowCell.text = '新值'
  assert.equal(row[key], '原值')
  const event = { key: 'Enter', target: { tagName: 'TEXTAREA', blur: () => vm.commitFlowCell(row, key) }, preventDefault() {} }
  vm.onFlowCellKeydown(event)
  vm.onFlowCellKeydown({ ...event, ctrlKey: true, isComposing: true })
  vm.onFlowCellKeydown({ key: 'Escape', stopPropagation() {} })
  vm.commitFlowCell(row, key)
  assert.deepEqual(calls, [])
  for (const allowed of [false, true]) {
    vm.canEdit = true
    vm.beginFlowCell(row, key)
    vm.flowCell.text = '两\n行'
    vm.canEdit = allowed
    vm.onFlowCellKeydown({ ...event, ctrlKey: true })
    vm.commitFlowCell(row, key)
    assert.equal(vm.flowCell, null)
  }
  assert.deepEqual(calls, [[row, key, '两\n行']])
})

test('交叉项左键替换、再次取消，右键增减，总合计也会清除同列表头排除条件', () => {
  const vm = {
    ...actions, listQuery: { status: '' }, headerFilters: { status: { exclude: ['待检测'] }, pm: {} },
    get statusTerms() { return [this.listQuery.status].flat().filter(Boolean) },
    dropHeaderFilter(key) { delete this.headerFilters[key] },
    handleFilter() {},
  }
  const a = '亲和力已完成且流-重测'
  const b = '亲和力已完成且流-测中'
  vm.pickAssayBreakdown(a)
  assert.equal(vm.listQuery.status, a)
  vm.pickAssayBreakdown(b, true)
  assert.deepEqual([...vm.listQuery.status], [a, b])
  vm.pickAssayBreakdown(a, true)
  assert.equal(vm.listQuery.status, b)
  vm.pickAssayBreakdown(b)
  assert.equal(vm.listQuery.status, '')
  vm.headerFilters.status = { exclude: ['检测中'] }
  vm.pickAssayBreakdown('')
  assert.deepEqual(vm.headerFilters, { pm: {} })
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
