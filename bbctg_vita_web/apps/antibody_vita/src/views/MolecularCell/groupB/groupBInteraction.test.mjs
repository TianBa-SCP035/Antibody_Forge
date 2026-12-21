import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { registerHooks } from 'node:module'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import workbenchCrudMixin from '../../../components/workbench/workbenchCrudMixin.js'
import workbenchHeaderMenuMixin from '../../../components/workbench/workbenchHeaderMenu.js'
import * as columns from './groupBColumns.js'

if (typeof globalThis.HTMLElement === 'undefined') globalThis.HTMLElement = class HTMLElement {}
if (typeof globalThis.HTMLInputElement === 'undefined') globalThis.HTMLInputElement = class HTMLInputElement {}
if (typeof globalThis.document === 'undefined') globalThis.document = { activeElement: null }

const mixinMessages = []
const hooks = registerHooks({
  resolve(id, context, next) {
    if (id === './shiftHeld') return { shortCircuit: true, url: 'data:text/javascript,' }
    if (id === 'element-plus') {
      return {
        shortCircuit: true,
        url: 'data:text/javascript,export const ElMessage = { success(m){ globalThis.__groupBMsg?.push(["success", m]) }, warning(m){ globalThis.__groupBMsg?.push(["warning", m]) }, info(m){ globalThis.__groupBMsg?.push(["info", m]) } }; export const ElMessageBox = { async confirm(){ return "confirm" } };',
      }
    }
    if (id === '#/constants/storageKeys' && context.parentURL.endsWith('/viewMode.ts')) {
      return { shortCircuit: true, url: 'data:text/javascript,export const WORKBENCH_VIEW_MODE_PREFIX="test:"' }
    }
    return next(id, context)
  },
})
globalThis.__groupBMsg = mixinMessages
const { default: workbenchExcelMixin } = await import('../../../components/workbench/workbenchExcelMixin.js')
const { default: workbenchDrawerMixin } = await import('../../../components/workbench/workbenchDrawerMixin.js')
hooks.deregister()

function component(filename) {
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const parsed = parse(source, { filename })
  assert.deepEqual(parsed.errors, [])
  const compiled = compileTemplate({
    source: parsed.descriptor.template.content,
    filename,
    id: `group-b-${filename}`,
  })
  assert.deepEqual(compiled.errors, [])
  return parsed.descriptor
}

const page = component('GroupBList.vue')
const actions = component('GroupBRowActions.vue')

function optionsOf(descriptor, services = {}) {
  const { scriptAst } = compileScript(descriptor, { id: descriptor.filename })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const bindings = Object.fromEntries(imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}])))
  const body = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
  return runInNewContext(`${body}\npage`, {
    ...bindings,
    ...columns,
    workbenchCrudMixin,
    workbenchDrawerMixin,
    workbenchExcelMixin,
    workbenchHeaderMenuMixin,
    ElMessage: { success() {}, warning() {}, info() {} },
    ElMessageBox: { async confirm() {} },
    notifyApiError(error) { throw error },
    isUnauthorizedError: () => false,
    ...services,
  })
}

function sampleRow(id, extra = {}) {
  return {
    id,
    group_b_order_id: `BGB-261216-00000${id}`,
    project_code: `P00${id}`,
    project_level: '普通',
    target_name: `CD${id}`,
    ordered_by: '张三',
    order_date: '2026-12-16',
    eng_type: '改造',
    eng_requirement: `需求${id}`,
    plasmid_destination: '细胞系组',
    build_need_type: '稳转细胞系',
    need_tag: '是',
    status: '待开展',
    start_date: null,
    conclude_date: null,
    inbound_plasmid_name: null,
    remark: `原备注${id}`,
    ...extra,
  }
}

function createDetailSession(initialDirty = false) {
  let dirty = initialDirty
  const session = Vue.reactive({
    visible: true,
    rowId: null,
    warnings: 0,
    setDirty(value) { dirty = value },
    canLeave() { return !dirty },
    showRow(row) {
      if (dirty) {
        session.warnings += 1
        return false
      }
      session.rowId = row?.id === session.rowId ? null : row?.id ?? null
      return true
    },
    guardListAction(event) {
      if (!dirty) return
      session.warnings += 1
      event?.preventDefault?.()
      event?.stopPropagation?.()
    },
    async afterDetail(data) {
      return data
    },
  })
  return session
}

function pageVm(services = {}, { canEdit = true, canManage = true, rows, detailSession = createDetailSession() } = {}) {
  mixinMessages.length = 0
  const warnings = []
  const infos = []
  const successes = []
  const errors = []
  const options = optionsOf(page, {
    ElMessage: {
      warning(msg) { warnings.push(msg) },
      info(msg) { infos.push(msg) },
      success(msg) { successes.push(msg) },
    },
    notifyApiError(error) { errors.push(error) },
    ...services,
  })
  const vm = Vue.reactive({
    $options: options,
    $refs: {},
    canEdit,
    canManage,
    detailSession,
    listDisposed: false,
    pendingSheetOps: new Set(),
    sheetKeyboardChain: Promise.resolve(),
    sheetEditOriginal: null,
    sheetEditSource: '',
  })
  const mixins = [workbenchExcelMixin.mixins[0], ...options.mixins]
  for (const mixin of [...mixins, options]) {
    Object.assign(vm, mixin.data?.call(vm), mixin.methods)
    for (const [key, get] of Object.entries(mixin.computed || {})) {
      if (!(key in vm) || key === 'canEditSheet') {
        Object.defineProperty(vm, key, { get, configurable: true })
      }
    }
  }
  const list = rows || [sampleRow(1), sampleRow(2), sampleRow(3, { status: '结题', conclude_date: '2026-12-16' })]
  Object.assign(vm, {
    sheetColumns: columns.SHEET_COLUMNS,
    list,
    sheetUndoStack: [],
    viewMode: 'workbench',
    beginListRequest: () => () => true,
    markListFetched() {},
    persistListFilters() {},
    handleFilter() {},
    async getList() { return true },
    async selectTouchedSheetCells() {},
  })
  vm.acceptListRows()
  return { vm, warnings, infos, successes, errors, detailSession }
}

test('B组切换为真双视图：单表挂载不平铺 OrderListCell，工作台点行开抽屉，Excel 操作列统一详情按钮', () => {
  const template = page.template.content
  const script = page.script.content
  const table = template.split('</WorkbenchTableCard>')[0]

  assert.equal(table.match(/<OrderListCell/g)?.length || 0, 0)
  assert.doesNotMatch(table, /<ElTable\b|<ElTableColumn\b|<ElInput\b|<ElSelect\b|<ElDatePicker\b/)
  assert.match(table, /<WorkbenchDataTable[\s\S]*?v-if="viewMode === 'workbench'"/)
  assert.match(table, /<WorkbenchSheet[\s\S]*?\bv-else\b[\s\S]*?:actions-width="tableLayout\.sheetActionsWidth"/)
  assert.match(table, /<WorkbenchViewToggle[\s\S]*?:model-value="viewMode"[\s\S]*?@toggle="toggleViewMode"[\s\S]*?@reset-columns="resetSheetColumnOrder"/)
  assert.doesNotMatch(table, /column-reset-enabled="false"/)
  assert.match(table, /@row-click="onWorkbenchRowClick"/)
  assert.match(table, /class="sheet-actions"[^>]*>\s*<ElButton[\s\S]*?@click\.stop="openDetail\(row\)"[^>]*>详情<\/ElButton>/)
  assert.match(template, /<AdvancedOpsBar v-model="showAdvancedOps">[\s\S]*?openColumnPicker\(\)[\s\S]*?resetSheetColumnOrder\(\)/)

  // 不重复注册抽屉路由守卫（由 workbenchDrawerMixin 统一激活），且直接导入批量保存接口
  assert.doesNotMatch(script, /useDrawerRouteGuard/)
  assert.match(script, /\bbatchSaveGroupBOrders\b/)
  assert.match(script, /saveBatch:\s*batchSaveGroupBOrders/)
  assert.doesNotMatch(script, /GROUP_B_PAGE/)
  const light = columns.groupBTableLayout(true).columns
  const start = light.findIndex(col => col.key === 'eng_type') + 1
  const [requirement, destination, tag, status] = light.slice(start)
  assert.deepEqual([requirement.key, destination.key, tag.key, status.key],
    ['eng_requirement', 'plasmid_destination', 'need_tag', 'status'])
  assert.ok(requirement.defaultVisible && requirement.showOverflowTooltip)
  assert.equal(requirement.minWidth, 180)
  assert.ok(destination.defaultVisible && destination.showOverflowTooltip)
  assert.equal(destination.minWidth, 160)
  assert.ok(tag.defaultVisible)
  assert.equal(tag.width, 110)
  assert.equal(tag.className, 'need-tag-column-cell')
  assert.equal(tag.showOverflowTooltip, undefined)
  const plasmidAt = light.findIndex((col) => col.key === 'inbound_plasmid_name')
  const remarkAt = light.findIndex((col) => col.key === 'remark')
  assert.equal(remarkAt, plasmidAt + 1)
  assert.ok(light[plasmidAt].defaultVisible)
  assert.equal(light[plasmidAt].minWidth, 160)
  assert.equal(columns.SHEET_COLUMNS.find((col) => col.key === 'inbound_plasmid_name').edit, 'text')
  assert.match(template, /dock-horizontal-bar/)
  assert.match(template, /:place-missing-after="placeMissingAfter"/)
  assert.equal(columns.SHEET_COLUMNS.find(col => col.key === requirement.key).edit, 'textarea')
  for (const key of ['project_code', 'build_need_type']) {
    assert.ok(!light.some(col => col.key === key))
  }
  assert.ok(columns.KEYWORD_KEYS.includes('project_code'))
  for (const key of ['project_code', 'plasmid_destination', 'build_need_type', 'need_tag']) {
    assert.ok(columns.SHEET_COLUMNS.some(col => col.key === key && col.edit !== 'readonly'))
    assert.ok(columns.GROUP_B_DRAWER_SECTIONS.some(section => section.fields.some(field => field.key === key)))
  }
})

test('B组工作台标签列是红否绿且字加大，空格仍空，Excel 和抽屉仍按原来改', () => {
  const source = readFileSync(new URL('GroupBList.vue', import.meta.url), 'utf8')
  const table = page.template.content.split('</WorkbenchTableCard>')[0]
  const workbench = table.split('<WorkbenchSheet')[0]
  const excel = table.split('<WorkbenchSheet')[1] || ''

  assert.match(workbench, /<template #need_tag="\{ row \}">[\s\S]*?needTagText\(row\.need_tag\)[\s\S]*?group-b-need-tag[\s\S]*?needTagTone\(row\.need_tag\)/)
  assert.doesNotMatch(excel, /#need_tag|#cell-need_tag/)
  assert.match(workbench, /<template #status="\{ row \}">[\s\S]*?<WorkbenchStatusEditor[\s\S]*?:type="statusTone\(row\.status\)"/)
  assert.match(source, /\.group-b-need-tag \{[\s\S]*?font-size:\s*18px;[\s\S]*?font-weight:\s*700;/)
  assert.match(source, /\.group-b-need-tag\.is-yes \{[\s\S]*?color:\s*var\(--el-color-danger\);/)
  assert.match(source, /\.group-b-need-tag\.is-no \{[\s\S]*?color:\s*var\(--el-color-success\);/)

  assert.equal(columns.needTagText(null), '')
  assert.equal(columns.needTagText(''), '')
  assert.equal(columns.needTagText('  '), '')
  assert.equal(columns.needTagTone('是'), 'yes')
  assert.equal(columns.needTagTone('否'), 'no')
  assert.equal(columns.needTagTone(null), '')
  assert.equal(columns.needTagTone(''), '')
  assert.equal(columns.statusTone('待开展'), 'info')
  assert.equal(columns.statusTone('质粒构建中'), 'primary')
  assert.equal(columns.statusTone('结题'), 'success')

  const { vm } = pageVm({}, { rows: [sampleRow(1, { need_tag: '是' }), sampleRow(2, { need_tag: '否' }), sampleRow(3, { need_tag: null })] })
  assert.equal(vm.needTagText(vm.list[0].need_tag), '是')
  assert.equal(vm.needTagTone(vm.list[0].need_tag), 'yes')
  assert.equal(vm.needTagText(vm.list[1].need_tag), '否')
  assert.equal(vm.needTagTone(vm.list[1].need_tag), 'no')
  assert.equal(vm.needTagText(vm.list[2].need_tag), '')
  assert.equal(vm.needTagTone(vm.list[2].need_tag), '')
  assert.equal(columns.SHEET_COLUMNS.find((col) => col.key === 'need_tag').edit, 'select')
  assert.ok(columns.GROUP_B_DRAWER_SECTIONS.some((section) => section.fields.some((field) => field.key === 'need_tag')))
  assert.equal(vm.canEditField(vm.list[0], 'need_tag'), true)
})

test('已保存的 B组列偏好只把入库质粒名称揭开一次，并放到备注前面', () => {
  function memory() {
    const data = new Map()
    return {
      getItem: (key) => (data.has(key) ? data.get(key) : null),
      setItem: (key, value) => data.set(key, String(value)),
    }
  }
  const store = memory()
  store.setItem('groupBWorkbench.v1', JSON.stringify({
    order: ['group_b_order_id', 'remark', 'inbound_plasmid_name', 'actions'],
    hidden: ['inbound_plasmid_name', 'other'],
    widths: { remark: 80 },
  }))
  columns.revealInboundPlasmidColumn(store)
  const saved = JSON.parse(store.getItem('groupBWorkbench.v1'))
  assert.deepEqual(saved.order, ['group_b_order_id', 'inbound_plasmid_name', 'remark', 'actions'])
  assert.deepEqual(saved.hidden, ['other'])
  assert.equal(saved.widths.remark, 80)
  saved.hidden = ['inbound_plasmid_name', 'other']
  saved.order = ['group_b_order_id', 'remark', 'inbound_plasmid_name', 'actions']
  store.setItem('groupBWorkbench.v1', JSON.stringify(saved))
  columns.revealInboundPlasmidColumn(store)
  const again = JSON.parse(store.getItem('groupBWorkbench.v1'))
  assert.deepEqual(again.hidden, ['inbound_plasmid_name', 'other'])
  assert.deepEqual(again.order, ['group_b_order_id', 'remark', 'inbound_plasmid_name', 'actions'])

  const empty = memory()
  columns.revealInboundPlasmidColumn(empty)
  assert.equal(empty.getItem('groupBWorkbench.v1'), null)
  assert.equal(empty.getItem('groupBWorkbench.v1:inbound-plasmid-shown'), '1')
})

test('B组保留分权、终态锁、canEditSheet 覆写与只读列约束', () => {
  const active = sampleRow(1, { status: '待开展' })
  const closed = sampleRow(2, { status: '结题' })
  const legacyDone = sampleRow(3, { status: '已完成' })

  const matrix = [
    { canEdit: false, canManage: false, expectedSheet: false },
    { canEdit: true, canManage: false, expectedSheet: true },
    { canEdit: false, canManage: true, expectedSheet: true },
    { canEdit: true, canManage: true, expectedSheet: true },
  ]
  for (const { canEdit, canManage, expectedSheet } of matrix) {
    const { vm } = pageVm({}, { canEdit, canManage, rows: [active, closed, legacyDone] })
    assert.equal(vm.canEditSheet, expectedSheet)

    // 工单号、状态、开始/结束按钮列始终只读
    for (const key of ['group_b_order_id', 'status', 'start_date', 'conclude_date']) {
      assert.ok(vm.sheetCellLockReason(active, key), `${key} 必须锁定`)
      assert.equal(vm.canEditField(active, key), false)
      assert.equal(columns.SHEET_COLUMNS.find((c) => c.key === key).edit, 'readonly')
    }

    // 普通字段仅编辑码可改，管理字段仅管理人可改
    assert.equal(vm.sheetCellLockReason(active, 'project_code') === '', canEdit)
    assert.equal(vm.sheetCellLockReason(active, 'eng_requirement') === '', canEdit)
    assert.equal(vm.sheetCellLockReason(active, 'remark') === '', canManage)
    assert.equal(vm.sheetCellLockReason(active, 'inbound_plasmid_name') === '', canManage)

    // 终态行无论权限全部锁定
    for (const terminal of [closed, legacyDone]) {
      for (const key of columns.EDITABLE_KEYS) {
        assert.equal(vm.sheetCellLockReason(terminal, key), '结题和已完成的工单不能修改')
        assert.equal(vm.canEditField(terminal, key), false)
      }
    }
  }

  // 非管理人或整页终态隐藏工作台操作列，Excel 保留 88px 统一详情列
  assert.equal(columns.groupBTableLayout(false).columns.some((c) => c.key === 'actions'), false)
  assert.equal(columns.groupBTableLayout(false).sheetActionsWidth, 88)
  assert.equal(columns.groupBTableLayout(true).columns.at(-1).width, 172)
  assert.equal(columns.groupBTableLayout(true).sheetActionsWidth, 248)
  assert.equal(actions.template.content.match(/:disabled="!canEdit"/g)?.length, 2)
})

test('Excel 单格保存冲突后读取到同事的值，不把它记成本人的撤回', async () => {
  const batches = []
  const { vm, errors } = pageVm({
    saveGroupBOrder: async () => { throw new Error('409 conflict') },
    fetchGroupBList: async () => ({ items: [sampleRow(1, { project_code: '同事的新值' })], total: 1 }),
    batchSaveGroupBOrders: async payload => { batches.push(payload); return { items: [] } },
  })
  vm.$data = { stats: vm.stats }
  vm.getList = vm.$options.methods.getList.bind(vm)
  vm.viewMode = 'excel'
  const context = { row: vm.list[0], column: { field: 'project_code' } }
  vm.onSheetEditActived(context)
  context.row.project_code = '我的草稿'
  assert.equal(await vm.finishSheetEditWithUndo(context), null)
  assert.deepEqual(errors.map(e => e.message), ['409 conflict'])
  assert.equal(vm.list[0].project_code, '同事的新值')
  assert.equal(vm.sheetUndoStack.length, 0)
  await vm.undoSheetEdit()
  assert.deepEqual(batches, [])
})

test('批量保存成功后重查时已有新修改，撤回只包含仍为本人写入值的格子', async () => {
  const { vm } = pageVm({
    batchSaveGroupBOrders: async ({ items }) => ({
      items: items.map(({ id, project_code }) => sampleRow(id, { project_code })),
    }),
    fetchGroupBList: async () => ({
      items: [sampleRow(1, { project_code: '他人后改' }), sampleRow(2, { project_code: '本人第二行' })],
      total: 2,
    }),
  })
  vm.$data = { stats: vm.stats }
  vm.getList = vm.$options.methods.getList.bind(vm)
  vm.viewMode = 'excel'
  assert.equal(await vm.saveSheetCells([
    { rowIndex: 0, key: 'project_code', text: '本人第一行' },
    { rowIndex: 1, key: 'project_code', text: '本人第二行' },
  ], { action: '批量修改' }), true)
  assert.equal(vm.list[0].project_code, '他人后改')
  assert.deepEqual(vm.sheetUndoStack.at(-1).changes, [
    { rowId: 2, key: 'project_code', before: 'P002', after: '本人第二行' },
  ])
})

test('清空、粘贴或批改等待保存时列表换行，不能把旧选区写到新记录', async () => {
  for (const operation of ['clear', 'paste', 'batch']) {
    const batches = []
    const { vm } = pageVm({
      batchSaveGroupBOrders: async payload => { batches.push(payload); return { items: [] } },
    }, { rows: [sampleRow(1), sampleRow(2), sampleRow(3)] })
    vm.viewMode = 'excel'
    const col = vm.sheetColumnByKey.get('project_code').index
    vm.sheetRange = { r1: 1, r2: 1, c1: col, c2: col }
    vm.pasteAnchor = { rowIndex: 1, colKey: 'project_code' }
    const wait = Promise.withResolvers()
    if (operation === 'batch') vm.awaitRowSaves = () => wait.promise
    else vm.flushPendingSheetEdits = () => wait.promise
    const action = operation === 'clear' ? vm.clearSelectedSheetCells()
      : operation === 'paste' ? vm.onSheetPaste({
        preventDefault() {}, clipboardData: { getData: type => type === 'text/plain' ? '新编号' : '' },
      })
        : vm.saveSheetCells([{ rowIndex: 1, key: 'project_code', text: '新编号' }], { action: '批改' })
    vm.list = vm.list.slice(1)
    wait.resolve(true)
    await action
    assert.deepEqual(batches, [], operation)
    assert.equal(vm.list[1].project_code, 'P003')
    assert.match(mixinMessages.at(-1)?.[1], /列表已刷新/)
  }
})

test('下拉框原值不在可选项时，原样关闭单格和批量编辑均不误报', async () => {
  const { vm } = pageVm()
  const row = vm.list[0]
  row.project_level = '仅供显示'
  const column = { field: 'project_level' }
  vm.onSheetEditActived({ row, column })
  await vm.finishSheetEditWithUndo({ row, column })
  vm.onSheetEditActived({ row, column })
  await vm.finishSheetBatchEdit({ row }, { key: column.field, rowIds: [1, 2] })
  assert.deepEqual(mixinMessages, [])
  assert.equal(vm.sheetUndoStack.length, 0)
})

test('B组多格粘贴、按工单号行定位、逐行 _expected、忽略只读列、拒绝终态与越权，以及清空撤回', async () => {
  const batchCalls = []
  const batchSaveGroupBOrders = async ({ items }) => {
    batchCalls.push(items)
    return {
      items: items.map((item) => ({
        ...sampleRow(item.id),
        ...item,
      })),
    }
  }

  // 1) 仅编辑码：可改普通列、自动跳过状态和日期只读列、支持撤回；改管理列和终态行被拦
  {
    const { vm } = pageVm({ batchSaveGroupBOrders }, { canEdit: true, canManage: false })
    assert.equal(vm.sheetPasteIdentityKey(), 'group_b_order_id')

    const ok = await vm.saveSheetCells([
      { rowIndex: 0, key: 'target_name', text: 'PD-1' },
      { rowIndex: 0, key: 'status', text: '结题' },
      { rowIndex: 0, key: 'start_date', text: '2026-12-20' },
      { rowIndex: 0, key: 'conclude_date', text: '2026-12-21' },
      { rowIndex: 1, key: 'project_level', text: '加急' },
    ], { action: '粘贴' })
    assert.equal(ok, true)
    assert.equal(batchCalls.length, 1)
    assert.deepEqual(batchCalls[0], [
      { id: 1, target_name: 'PD-1', _expected: { target_name: 'CD1' } },
      { id: 2, project_level: '加急', _expected: { project_level: '普通' } },
    ])
    assert.equal(vm.list[0].target_name, 'PD-1')
    assert.equal(vm.list[0].status, '待开展')
    assert.equal(vm.list[0].start_date, null)

    // 撤回恢复旧值且带新 _expected
    await vm.undoSheetEdit()
    assert.equal(batchCalls.length, 2)
    assert.deepEqual(batchCalls[1], [
      { id: 1, target_name: 'CD1', _expected: { target_name: 'PD-1' } },
      { id: 2, project_level: '普通', _expected: { project_level: '加急' } },
    ])

    // 带表头粘贴按内部工单号定位行（光标在第 0 行，仍准确更新 id=2）
    vm.sheetRange = { r1: 0, r2: 0, c1: 0, c2: 0 }
    await vm.onSheetPaste({
      target: { closest: () => null },
      preventDefault() {},
      clipboardData: {
        getData: () => '内部工单号\t项目号\t状态\nBGB-261216-000002\tP202\t结题',
      },
    })
    assert.equal(batchCalls.length, 3)
    assert.deepEqual(batchCalls[2], [
      { id: 2, project_code: 'P202', _expected: { project_code: 'P002' } },
    ])

    // 越权贴管理列被拒绝，不触发提交
    const blockedManage = await vm.saveSheetCells([
      { rowIndex: 0, key: 'remark', text: '偷改备注' },
    ], { action: '粘贴' })
    assert.equal(blockedManage, false)
    assert.equal(batchCalls.length, 3)
    assert.match(mixinMessages.at(-1)[1], /只有管理人可以修改「备注」/)

    // 终态行被拒绝
    const blockedTerminal = await vm.saveSheetCells([
      { rowIndex: 2, key: 'project_code', text: 'P999' },
    ], { action: '粘贴' })
    assert.equal(blockedTerminal, false)
    assert.match(mixinMessages.at(-1)[1], /结题和已完成的工单不能修改/)
  }

  // 2) 仅管理人：canEditSheet 为 true，可粘贴/清空管理列，改普通列被拒
  {
    batchCalls.length = 0
    const { vm } = pageVm({ batchSaveGroupBOrders }, { canEdit: false, canManage: true })
    assert.equal(vm.canEditSheet, true)

    const ok = await vm.saveSheetCells([
      { rowIndex: 0, key: 'remark', text: '管理备注\n第二行' },
      { rowIndex: 0, key: 'inbound_plasmid_name', text: 'PL-001' },
    ], { action: '粘贴' })
    assert.equal(ok, true)
    assert.deepEqual(batchCalls[0], [
      {
        id: 1,
        remark: '管理备注\n第二行',
        inbound_plasmid_name: 'PL-001',
        _expected: { remark: '原备注1', inbound_plasmid_name: null },
      },
    ])

    // 清空只清有权且非终态的格，自动跳过无权普通列和只读列
    vm.sheetRange = { r1: 0, r2: 2, c1: 0, c2: columns.SHEET_COLUMNS.length - 1 }
    await vm.clearSelectedSheetCells()
    assert.equal(batchCalls.length, 2)
    assert.deepEqual(batchCalls[1], [
      {
        id: 1,
        inbound_plasmid_name: null,
        remark: null,
        _expected: { inbound_plasmid_name: 'PL-001', remark: '管理备注\n第二行' },
      },
      {
        id: 2,
        remark: null,
        _expected: { remark: '原备注2' },
      },
    ])

    const blockedNormal = await vm.saveSheetCells([
      { rowIndex: 0, key: 'project_code', text: 'P888' },
    ], { action: '粘贴' })
    assert.equal(blockedNormal, false)
    assert.equal(mixinMessages.at(-1)[0], 'warning')
  }
})

test('B组抽屉 compact-detail 560px 标签92px：单行 _expected、长文草稿失败留原处、切行隔离与守卫', async () => {
  const template = page.template.content
  assert.match(template, /<WorkbenchDrawer[\s\S]*?compact-detail[\s\S]*?size="min\(560px, 100vw\)"[\s\S]*?label-width="92px"/)
  assert.match(template, /:key="`\$\{detailOpenSeq\}-\$\{row\.id\}:\$\{field\.key\}`"/)
  assert.match(template, /:save-detail="\(value\) => saveDrawerDetail\(row, field\.key, value\)"/)

  const sectionFields = columns.GROUP_B_DRAWER_SECTIONS.flatMap((s) => s.fields)
  assert.equal(sectionFields.find((f) => f.key === 'eng_requirement').detail, true)
  assert.equal(sectionFields.find((f) => f.key === 'remark').detail, true)
  assert.equal(sectionFields.find((f) => f.key === 'plasmid_destination').detail, 'auto')
  assert.equal(sectionFields.find((f) => f.key === 'inbound_plasmid_name').detail, 'auto')

  let failNext = true
  const singleCalls = []
  const saveGroupBOrder = async (payload) => {
    singleCalls.push(payload)
    if (failNext) throw new Error('409 conflict')
    return { ...sampleRow(payload.id), ...payload }
  }

  const { vm, errors, detailSession } = pageVm({ saveGroupBOrder }, { canEdit: true, canManage: true })

  // 打开第一条记录
  await vm.openDetail(vm.list[0])
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingId, 1)
  assert.equal(detailSession.rowId, 1)
  const seq1 = vm.detailOpenSeq

  // 长文保存失败：返回 false（OrderListCell 原地保留草稿），不改 editingRow，不关抽屉
  const failed = await vm.saveDrawerDetail(vm.editingRow, 'remark', '未保存的长文草稿\n保留换行')
  assert.equal(failed, false)
  assert.equal(errors.length, 1)
  assert.deepEqual(singleCalls[0], {
    id: 1,
    remark: '未保存的长文草稿\n保留换行',
    _expected: { remark: '原备注1' },
  })
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingId, 1)
  assert.equal(vm.editingRow.remark, '原备注1')

  // 长文草稿未保存时：拦住切行、关抽屉、切视图、离页
  detailSession.setDirty(true)
  await vm.openDetail(vm.list[1])
  assert.equal(vm.editingId, 1)
  await vm.shiftDetail(1)
  assert.equal(vm.editingId, 1)
  assert.equal(await vm.closeDrawer(), false)
  assert.equal(vm.drawerVisible, true)
  await vm.toggleViewMode()
  assert.equal(vm.viewMode, 'workbench')
  assert.equal(await vm.prepareRouteLeave(), false)

  // 重试保存成功：更新行、抽屉副本和基线，返回 true
  failNext = false
  const saved = await vm.saveDrawerDetail(vm.editingRow, 'remark', '未保存的长文草稿\n保留换行')
  assert.equal(saved, true)
  assert.equal(vm.list[0].remark, '未保存的长文草稿\n保留换行')
  assert.equal(vm.editingRow.remark, '未保存的长文草稿\n保留换行')
  assert.equal(vm.rowBaselines.get(1).remark, '未保存的长文草稿\n保留换行')

  // 独立 target_name 不改写为 target_codes
  vm.editingRow.target_name = 'HER2'
  await vm.persistRow(vm.editingRow, 'target_name')
  assert.deepEqual(singleCalls.at(-1), {
    id: 1,
    target_name: 'HER2',
    _expected: { target_name: 'CD1' },
  })

  // 草稿清净后切换行：递增 detailOpenSeq 隔离组件状态并同步 rowId
  detailSession.setDirty(false)
  await vm.shiftDetail(1)
  assert.equal(vm.editingId, 2)
  assert.equal(detailSession.rowId, 2)
  assert.ok(vm.detailOpenSeq > seq1)

  // 切换视图使用 workbenchExcelMixin.viewMode，自动收起抽屉
  await vm.toggleViewMode()
  assert.equal(vm.viewMode, 'excel')
  assert.equal(vm.drawerVisible, false)
  assert.equal(detailSession.rowId, null)
})

test('B组共用筛选分页、表头菜单与状态卡互斥，50条起锁表头沿用500上限', () => {
  const template = page.template.content
  const script = page.script.content
  assert.match(template, /'is-list-table-locked': listTableLocked/)
  assert.match(template, /ref="listTableBody" class="list-table-body"/)
  assert.match(template, /:height="listTableHeight"/)
  assert.doesNotMatch(template, /page-sizes/)
  assert.match(template, /<WorkbenchKeywordFilter[\s\S]*?v-bind="quickFilterBind"[\s\S]*?placeholder="工单号 \/ 关键词"[\s\S]*?title="搜索内部工单号、项目号、靶点名称、下单人、改造类型、质粒去向"/)
  assert.match(template, /<template #conditions>\s*<WorkbenchHeaderFilterChip v-bind="headerChipBind" \/>\s*<\/template>/)
  assert.match(script, /listTableLockMixin/)

  const { vm } = pageVm()
  const { fields } = vm.quickFilterBind
  assert.deepEqual(fields.map((f) => f.label), ['项目号', '靶点名称', '下单人'])
  assert.equal(vm.headerWriteTop('status', { values: ['已完成'] }), false)

  vm.listQuery.limit = 50
  vm.listQuery.keyword = 'BGB'
  vm.listQuery.status = '进行中'
  vm.reset()
  assert.equal(vm.listQuery.keyword, '')
  assert.equal(vm.listQuery.status, '')
  assert.equal(vm.listQuery.limit, 50)
  assert.equal(vm.listQuery.page, 1)
})

test('B组连续保存：前一列命中排序、后一列无关时，等整批保存完只刷新一次', async () => {
  const last = Promise.withResolvers()
  const refreshes = []
  const { vm } = pageVm({
    saveGroupBOrder: (payload) => payload.need_tag === '否' ? last.promise : Promise.resolve(payload),
  })
  vm.getList = (options) => refreshes.push({ ...options })
  vm.listQuery.sort_field = 'project_code'
  const row = vm.list[0]
  row.project_code = 'P009'
  const first = vm.persistRow(row, 'project_code')
  row.need_tag = '否'
  const second = vm.persistRow(row, 'need_tag')
  await first
  assert.equal(refreshes.length, 0)
  last.resolve({ id: row.id, need_tag: '否' })
  await second
  await vm.awaitRowSaves()
  await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(refreshes, [{ flushEditor: false, silent: true }])
  assert.equal(vm.rowBaselines.get(row.id).need_tag, '否')
  row.need_tag = '是'
  await vm.persistRow(row, 'need_tag')
  await vm.awaitRowSaves()
  assert.equal(vm.rowBaselines.get(row.id).need_tag, '是')
  assert.equal(refreshes.length, 1)
})

test('B组连续保存：命中筛选的多笔变更合并刷新，最后一笔未改值也不能漏刷', async () => {
  const { vm } = pageVm({ saveGroupBOrder: async (payload) => payload })
  let refreshed = 0
  vm.getList = () => { refreshed++ }
  vm.listQuery.keyword = 'P001'
  const row = vm.list[0]
  row.project_code = 'P003'
  row.ordered_by = '李四'
  await Promise.all(['project_code', 'ordered_by', 'need_tag'].map(key => vm.persistRow(row, key)))
  await vm.awaitRowSaves()
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(refreshed, 1)
})

test('B组连续保存：最后一格提交失败仍只重查一次，队列保留失败结果', async () => {
  const { vm } = pageVm({
    async saveGroupBOrder(payload) {
      if ('need_tag' in payload) throw new Error('保存失败')
      return payload
    },
  })
  let refreshed = 0
  vm.getList = () => { refreshed++ }
  vm.headerFilters = { project_code: { values: ['P001'] } }
  const row = vm.list[0]
  row.project_code = 'P009'
  row.need_tag = '否'
  vm.persistRow(row, 'project_code')
  vm.persistRow(row, 'need_tag')
  assert.equal(await vm.awaitRowSaves(), false)
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(refreshed, 1)
  assert.equal(row.need_tag, '是')
  assert.equal(vm.rowBaselines.get(row.id).project_code, 'P009')
})

test('B组短字段保存失败阻止切行，筛选/排序命中字段重查保留未保存草稿，按钮操作前先落盘且终态即刻锁定', async () => {
  // 1) 抽屉短字段保存失败：flushAllEdits 返回 false，切行停留在原行且恢复 detailSession.rowId
  {
    const saveGroupBOrder = async () => { throw new Error('409 conflict') }
    const { vm, detailSession } = pageVm({ saveGroupBOrder })
    await vm.openDetail(vm.list[0])
    vm.editingRow.project_code = 'P-STALE'
    await vm.shiftDetail(1)
    assert.equal(vm.editingId, 1)
    assert.equal(detailSession.rowId, 1)
    assert.equal(vm.editingRow.project_code, 'P001')
  }

  // 2) 筛选或排序字段修改后触发静默重查，保留抽屉其他未保存草稿及其旧 _expected 基线
  {
    const listQueries = []
    const saveGroupBOrder = async (payload) => ({ ...sampleRow(payload.id), ...payload })
    const fetchGroupBList = async (query) => {
      listQueries.push(query)
      return {
        items: [
          sampleRow(2),
          sampleRow(1, { project_level: '加急' }),
        ],
        total: 2,
        page: 1,
        stats: { 待开展: 2, 进行中: 0, 已完成: 0 },
      }
    }
    const { vm } = pageVm({ saveGroupBOrder, fetchGroupBList })
    vm.getList = pageVm({ saveGroupBOrder, fetchGroupBList }).vm.$options.methods.getList.bind(vm)
    await vm.openDetail(vm.list[0])
    vm.listQuery.sort_field = 'project_level'
    vm.listQuery.sort_dir = 'asc'
    vm.editingRow.target_name = '未提交靶点'
    vm.editingRow.project_level = '加急'
    await vm.persistRow(vm.editingRow, 'project_level')
    await new Promise((resolve) => setTimeout(resolve, 0))
    assert.equal(listQueries.length, 1)
    assert.equal(listQueries[0].sort_field, 'project_level')
    assert.equal(vm.editingRow.target_name, '未提交靶点')
    assert.equal(vm.rowBaselines.get(1).target_name, 'CD1')
  }

  // 3) 点「开始」前先落盘当前行待保存的改造类型，点「结题」立刻把抽屉和列表锁定为终态
  {
    const calls = []
    const saveGroupBOrder = async (payload) => {
      calls.push(payload)
      if (payload.mark_started) {
        return { ...sampleRow(payload.id), eng_type: '合成', start_date: '2026-12-16', status: '质粒合成中' }
      }
      return { ...sampleRow(payload.id), ...payload }
    }
    const closeGroupBOrder = async (id) => ({
      ...sampleRow(id),
      status: '结题',
      conclude_date: '2026-12-16',
    })
    const { vm } = pageVm({ saveGroupBOrder, closeGroupBOrder })
    await vm.openDetail(vm.list[0])
    vm.editingRow.eng_type = '合成'
    await vm.stampListStart(vm.list[0])
    assert.equal(calls.length, 2)
    assert.deepEqual(calls[0], { id: 1, eng_type: '合成', _expected: { eng_type: '改造' } })
    assert.deepEqual({ ...calls[1] }, { id: 1, mark_started: true })
    assert.equal(vm.editingRow.status, '质粒合成中')
    assert.equal(vm.editingRow.start_date, '2026-12-16')

    await vm.handleClose(vm.list[0])
    assert.equal(vm.list[0].status, '结题')
    assert.equal(vm.editingRow.status, '结题')
    assert.equal(vm.canEditField(vm.editingRow, 'project_code'), false)
    assert.equal(vm.canEditField(vm.editingRow, 'remark'), false)
  }

  // 4) 无效选项/日期/超长粘贴整次拦截，不调用批量保存；右键视图重置在双视图分别复位
  {
    let batchCount = 0
    const batchSaveGroupBOrders = async () => { batchCount += 1; return { items: [] } }
    const { vm } = pageVm({ batchSaveGroupBOrders })
    assert.equal(await vm.saveSheetCells([{ rowIndex: 0, key: 'project_level', text: '特急' }], { action: '粘贴' }), false)
    assert.equal(await vm.saveSheetCells([{ rowIndex: 0, key: 'order_date', text: '不是日期' }], { action: '粘贴' }), false)
    assert.equal(await vm.saveSheetCells([{ rowIndex: 0, key: 'plasmid_destination', text: 'x'.repeat(256) }], { action: '粘贴' }), false)
    assert.equal(batchCount, 0)

    let workbenchReset = 0
    let sheetReset = 0
    vm.$refs.workbenchTable = { resetColumnOrder() { workbenchReset += 1 } }
    vm.resetSheetColumns = () => { sheetReset += 1 }
    vm.viewMode = 'workbench'
    await vm.resetSheetColumnOrder()
    assert.equal(workbenchReset, 1)
    assert.equal(sheetReset, 0)
    vm.viewMode = 'excel'
    await vm.resetSheetColumnOrder()
    assert.equal(sheetReset, 1)
  }
})
