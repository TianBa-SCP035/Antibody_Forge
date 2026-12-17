import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { h, reactive } from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import { hasAccessCode } from '#/utils/accessCode'

import { BUILD_PHAGE_DISPLAY, BUILD_PLATE, workbenchColumnsForBuild } from './libraryColumns.js'

// 只运行这三个组件的交互方法；请求、确认框均由用例控制。
function component(filename) {
  const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  assert.deepEqual(errors, [])
  assert.deepEqual(compileTemplate({ source: descriptor.template.content, filename, id: filename }).errors, [])
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const options = scriptAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
  return (state, api = {}) => {
    const vm = reactive(state)
    const context = {
      h, inBuildTypeScope: (scope, key) => scope === null || scope.includes(key),
      ElMessage: { success() {}, info() {}, warning() {} }, notifyApiError(error) { throw error },
      ...api,
    }
    for (const key of ['methods', 'computed']) {
      const fields = options.find(node => node.key.name === key).value.properties
      const source = fields.filter(node => node.type === 'ObjectMethod')
        .map(node => descriptor.script.content.slice(node.start, node.end)).join(',\n')
      for (const [name, fn] of Object.entries(runInNewContext(`({${source}})`, context))) {
        if (name in vm) continue
        if (key === 'methods') vm[name] = fn.bind(vm)
        else Object.defineProperty(vm, name, { get: fn.bind(vm) })
      }
    }
    return vm
  }
}

const list = component('LibraryConstructionList.vue')
const detail = component('LibraryConstructionResult.vue')
const handoff = component('LibraryHandoffDialog.vue')

test('文库操作列同一视图保持等宽，库容计算只在相应工单的抽屉里', () => {
  const page = parse(readFileSync(new URL('LibraryConstructionList.vue', import.meta.url), 'utf8')).descriptor.template.content
  const actions = parse(readFileSync(new URL('LibraryRowActions.vue', import.meta.url), 'utf8')).descriptor.template.content
  const [table, drawer] = page.split(/<WorkbenchDrawer\b/)
  const vm = list({ activeType: '', phageNgsSampleOnly: false }, { workbenchColumnsForBuild })
  for (const type of ['', BUILD_PLATE, BUILD_PHAGE_DISPLAY]) {
    vm.activeType = type
    assert.equal(vm.workbenchColumns.find(col => col.key === 'actions').width, 240)
  }
  assert.doesNotMatch(table + actions, /openCapacity|库容计算|hasCapacityAction/)
  assert.equal(actions.match(/<el-button\b/g).length, 4)
  assert.deepEqual(actions.match(/v-if="[^"]+"/g), ['v-if="showDetail"'])
  assert.equal(table.match(/show-detail/g).length, 1)
  assert.match(table, /<WorkbenchSheet\b[^>]*:actions-width="288"[\s\S]*?show-detail[\s\S]*?@detail="openRecordDetail"/)
  assert.match(drawer, /v-if="editingRow\.build_type === BUILD_PHAGE_DISPLAY"[\s\S]*?:disabled="!canEditRow\(editingRow\)"[\s\S]*?@click="openCapacity\(editingRow\)"/)
})

test('Excel 点详情先保存，失败或记录已移出列表时不切行，成功后使用最新行', async () => {
  const opened = []
  const vm = list({ list: [{ id: 1, label: '更新后' }], flushAllEdits: async () => false, openDrawer: row => opened.push(row.label) })
  await vm.openRecordDetail({ id: 1 })
  vm.flushAllEdits = async () => true
  await vm.openRecordDetail({ id: 2 })
  assert.deepEqual(opened, [])
  await vm.openRecordDetail({ id: 1, label: '更新前' })
  assert.deepEqual(opened, ['更新后'])
})

test('噬菌体展示单行交接说明回填记录，取消不提交，成功提示以接口为准', async () => {
  const row = { id: 7, library_code: 'S123', build_type: 'phage_display', source_discovery_id: 'D2' }
  const prompts = []
  const messages = []
  const submitted = []
  const page = list({
    list: [row], canManageRow: () => true, canViewNgs: false,
    flushEditorForAction: async () => true, getList() {},
  }, {
    BUILD_PLATE: 'plate_single_cell',
    checkLibraryHandoff: async () => ({ missing: [], updates_phage: Boolean(row.source_discovery_id) }),
    ElMessageBox: { async confirm(text) {
      prompts.push(text)
      if (prompts.length === 1) throw new Error('取消')
    } },
    ElMessage: { success: text => messages.push(text) },
    async handoffLibraryToNgs(id) {
      submitted.push(id)
      return { ngs_run_id: 'NGS-1', phage_updated: Boolean(row.source_discovery_id) }
    },
  })
  await page.handleDownstreamHandoff(row)
  assert.deepEqual(submitted, [])
  assert.match(prompts[0], /抗体发现 → 噬菌体.*回填.*建库编号、有效库容和建库完成时间/)
  await page.handleDownstreamHandoff(row)
  assert.deepEqual(submitted, [7])
  assert.match(messages[0], /已回填噬菌体记录/)
  row.source_discovery_id = null
  await page.handleDownstreamHandoff(row)
  assert.match(prompts[2], /没有关联噬菌体记录/)
  assert.equal(messages[1], '已交接为测序单 NGS-1')
})

test('单行交接列出工单缺项，取消不写，仍然交接只确认本次缺项', async () => {
  const row = { id: 8, build_type: 'phage_display', library_order_id: 'LIB-DEMO' }
  const prompts = []
  const submitted = []
  const page = list({
    list: [row], canManageRow: () => true, canViewNgs: false,
    flushEditorForAction: async () => true, getList() {},
  }, {
    async checkLibraryHandoff(id) {
      assert.equal(id, row.id)
      return { missing: prompts.length ? ['交接日期（建库完成时间）'] : ['有效库容', '质检人'], updates_phage: true }
    },
    ElMessageBox: { async confirm(text, title, options) {
      prompts.push(text)
      assert.equal(title, '交接信息不完整')
      assert.equal(options.confirmButtonText, '仍然交接')
      if (prompts.length === 1) throw new Error('取消')
    } },
    async handoffLibraryToNgs(id, missing) {
      submitted.push([id, ...missing])
      return { ngs_run_id: 'NGS-2', phage_updated: true }
    },
  })
  await page.handoffToNgs(row)
  assert.match(prompts[0], /LIB-DEMO.*有效库容、质检人/)
  assert.deepEqual(submitted, [])
  await page.handoffToNgs(row)
  assert.match(prompts[1], /交接日期（建库完成时间）/)
  assert.deepEqual(submitted, [[8, '交接日期（建库完成时间）']])
})

test('已有记录按原页面权限和当前路由判断，不能跳转时保留弹窗', () => {
  const calls = []
  const userInfo = { accessCodes: ['molecular.page.library_detail'] }
  const routes = new Set(['LibraryConstructionList'])
  const vm = handoff({
    $router: { hasRoute: name => routes.has(name), push: target => calls.push(structuredClone(target)) },
    $emit: (...args) => calls.push(args),
    loadedDiscoveryId: 42,
  }, { useUserStore: () => ({ userInfo }), hasAccessCode, LIBRARY_PAGE: 'molecular.page.library' })
  vm.openExisting({ id: 7 })
  userInfo.accessCodes.push('molecular.page.library')
  routes.clear()
  vm.openExisting({ id: 7 })
  routes.add('LibraryConstructionList')
  vm.openExisting({})
  assert.equal(vm.loadedDiscoveryId, 42)
  assert.deepEqual(calls, [])
  vm.openExisting({ id: 7 })
  assert.deepEqual(calls, [
    ['update:modelValue', false],
    { path: '/molecular-cell/library-construction', query: { created: 7 } },
  ])
})

test('类型范围未就绪时不开放写入；编辑和管理分别按返回范围判断', () => {
  const order = { id: 1, build_type: 'A' }
  const state = { canEdit: true, buildTypeEditScope: null, buildTypeManageScope: null }
  const page = list({ ...state, canManage: true, scopesReady: false })
  const result = detail({ ...state, order, editScopeReady: false })
  assert.equal(page.canEditRow(order), false)
  assert.equal(page.canManageRow(order), false)
  assert.equal(result.orderTypeEditable, false)
  assert.equal(result.canPersistField('remark'), false)
  page.scopesReady = result.editScopeReady = true
  page.buildTypeManageScope = result.buildTypeManageScope = ['B']
  assert.equal(page.canEditRow(order), true)
  assert.equal(page.canManageRow(order), false)
  assert.equal(result.orderTypeEditable, true)
  assert.equal(result.canPersistField('remark'), false)
  result.canEdit = false
  result.order.build_type = 'B'
  assert.equal(result.canPersistField('remark'), true)
})

test('选项缺少编辑或管理范围时，不用查看范围代替', async () => {
  const options = { build_type_scope: null }
  const api = { fetchLibraryOrderOptions: async () => options, notifyApiError() {} }
  const page = list({ canEdit: true, canManage: true }, api)
  const result = detail({ order: { id: 1, build_type: 'A' } }, api)
  await page.loadOptionLists()
  await result.loadOptions()
  assert.equal(page.scopesReady, false)
  assert.equal(result.orderTypeEditable, false)
  options.build_type_edit_scope = null
  await result.loadOptions()
  assert.equal(result.orderTypeEditable, true)
  assert.equal(result.canPersistField('remark'), false)
})

function batch(confirm) {
  const calls = []
  const rows = [1, 2, 3].map(id => ({ id, library_order_id: `ORDER-${id}`, build_type: String(id) }))
  const vm = list({
    list: rows, selectedRows: [], scopesReady: true, canEdit: true, canNgs: true,
    buildTypeEditScope: ['1', '2'], buildTypeManageScope: ['2'], isExcelMode: false,
    $refs: {}, sheetEl() {}, flushAllEdits: async () => true, getList() {},
  }, {
    ElMessageBox: { confirm },
    inboundLibraryOrders(ids) { calls.push(['inbound', ...ids]); return { inbound: ids } },
    handoffLibraryOrdersToNgs(ids) { calls.push(['ngs', ...ids]); return { handed: ids } },
  })
  return { vm, calls, rows }
}

test('空选、越界、无逐行权限、保存失败都不进入确认', async () => {
  const { vm, rows, calls } = batch(() => assert.fail('不应要求确认'))
  await vm.inboundSelected()
  vm.selectedRows = [rows[0], rows[2]]
  await vm.inboundSelected()
  vm.selectedRows = [rows[0]]
  await vm.handoffSelectedNgs()
  vm.selectedRows = [{ id: 99 }]
  await vm.inboundSelected()
  vm.selectedRows = [rows[0]]
  vm.flushAllEdits = async () => false
  await vm.inboundSelected()
  assert.deepEqual(calls, [])
})

test('确认明确列出当前勾选的工单；连点不重复，选项变化后不提交', async () => {
  const check = Promise.withResolvers()
  const prompts = []
  const { vm, rows, calls } = batch(message => { prompts.push(message); return check.promise })
  vm.selectedRows = [rows[1], rows[0], rows[1]]
  const saving = vm.inboundSelected()
  await vm.handoffSelectedNgs()
  assert.equal(prompts.length, 1)
  assert.match(prompts[0].children[0].children, /2 条/)
  assert.deepEqual(Array.from(prompts[0].children[1].children, item => item.children), ['ORDER-2', 'ORDER-1'])
  assert.equal(calls.length, 0)
  vm.selectedRows = [rows[0]]
  check.resolve()
  await saving
  assert.deepEqual(calls, [])
  await vm.inboundSelected()
  vm.isExcelMode = true
  vm.sheetEl = () => ({ getCheckboxRecords: () => [rows[1]] })
  await vm.handoffSelectedNgs()
  assert.deepEqual(calls, [['inbound', 1], ['ngs', 2]])
})

test('取消确认不提交，不清空原勾选，允许重新操作', async () => {
  const { vm, rows, calls } = batch(() => Promise.reject('cancel'))
  vm.selectedRows = [rows[0]]
  await vm.inboundSelected()
  assert.equal(vm.batchAction, '')
  assert.equal(vm.selectedRows.length, 1)
  assert.deepEqual(calls, [])
})

test('交接换来源清空上次选中，旧响应不解锁，保存期间不能重复提交或跳走', async () => {
  const loads = [Promise.withResolvers(), Promise.withResolvers()]
  const saving = Promise.withResolvers()
  const calls = []
  const vm = handoff({
    loadRequestId: 0, modelValue: true, discoveryRow: { id: 1 }, selectedIds: ['old'],
    selectedPicks: [{ id: 'test' }], needsInstrumentDate: false, showCellGroups: false,
    showPlasmaGroups: false, showWholeCellGroups: false, pickOpen: () => true, rowOf() {},
    $emit() { assert.fail('旧提交不能关闭新窗口') },
  }, {
    fetchLibraryOrdersByDiscovery: ({ discovery_workbench_id: id }) => loads[id - 1].promise,
    handoffLibraryOrders(data) { calls.push(data.discovery_workbench_id); return saving.promise },
  })
  const first = vm.load()
  vm.discoveryRow = { id: 2 }
  const second = vm.load()
  assert.equal(vm.selectedIds.length, 0)
  loads[0].resolve({ build_type_edit_scope: null })
  await first
  assert.equal(vm.canSubmit, false)
  await vm.confirm()
  loads[1].resolve({ build_type_edit_scope: null })
  await second
  assert.equal(vm.canSubmit, true)
  const submit = vm.confirm()
  await vm.confirm()
  vm.close()
  assert.equal(vm.loadedDiscoveryId, 2)
  vm.discoveryRow = { id: 3 }
  saving.resolve({ items: [] })
  await submit
  assert.deepEqual(calls, [2])
})

test('交接强制关窗后重开同一记录，旧响应不能解锁新请求，当前提交成功仍会关闭', async () => {
  const first = Promise.withResolvers()
  const second = Promise.withResolvers()
  const writes = [first, second]
  const calls = []
  const vm = handoff({
    loadRequestId: 0, modelValue: true, discoveryRow: { id: 1 }, canOpenLibrary: false,
    selectedPicks: [{ id: 'test' }], needsInstrumentDate: false, showCellGroups: false,
    showPlasmaGroups: false, showWholeCellGroups: false, pickOpen: () => true, rowOf() {},
    $emit: event => calls.push(event),
  }, {
    fetchLibraryOrdersByDiscovery: async () => ({ build_type_edit_scope: null }),
    handoffLibraryOrders: () => writes.shift().promise,
  })
  await vm.load()
  const old = vm.confirm()
  vm.modelValue = false
  await vm.load()
  vm.modelValue = true
  await vm.load()
  assert.equal(vm.canSubmit, true)
  const current = vm.confirm()
  first.resolve({ items: [] })
  await old
  assert.equal(vm.saving, true)
  assert.deepEqual(calls, [])
  second.resolve({ items: [] })
  await current
  assert.equal(vm.saving, false)
  assert.deepEqual(calls, ['created', 'update:modelValue'])
})
