import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compile, createSSRApp, h } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

import { hasAccessCode } from '../../../utils/accessCode.ts'
import workbenchHeaderMenuMixin from '../../../components/workbench/workbenchHeaderMenu.js'
import * as calendar from '../../../utils/calendarWeek.js'
import { listPageMixin, listRequestMixin } from '../../../utils/listPage.js'
import { canHold, canManageModule } from '../../../utils/molecularManage.ts'
import { WORKBENCH_COLUMNS } from './lnpOrderColumns.js'

const source = (file) => readFileSync(new URL(file, import.meta.url), 'utf8')
const totalAdmin = 'molecular.total_admin'
const confirm = 'molecular.lnp_weekly.confirm'
const reject = 'molecular.lnp_weekly.reject'
// 只加载 Excel 方法，隔离浏览器样式、生命周期和网络依赖。
const excel = source('../../../components/workbench/workbenchExcelMixin.js')
const workbenchExcelMixin = runInNewContext(`({${excel.slice(excel.indexOf('  methods: {'))})`)

function loadPage(filename, key) {
  const { descriptor, errors } = parse(source(filename), { filename })
  assert.deepEqual(errors, [])
  const render = compile(descriptor.template.content, { prefixIdentifiers: true })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const bindings = Object.fromEntries(imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}])))
  const api = imports.find((node) => node.source.value.startsWith('#/api/molecular'))
  const constants = source(`${api.source.value.replace('#/', '../../../')}.ts`)
  for (const [, name, value] of constants.matchAll(/export const (\w+) = '([^']+)'/g)) bindings[name] = value
  const body = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
  const view = `molecular.page.${key}`
  const edit = `molecular.${key}.edit`
  function create(accessCodes = [view], services = {}, info = {}) {
    const userInfo = { accessCodes, ...info }
    const page = runInNewContext(`${body}\npage`, {
      ...bindings, ...calendar, hasAccessCode, canHold, canManageModule, workbenchExcelMixin, WORKBENCH_COLUMNS,
      useUserStore: () => ({ userInfo }), orderListHeaders: (_, headerMenuColumns) => ({ headerMenuColumns }), showPrepVolume: String,
      SHEET_EDITABLE: new Set(['library_no']), ElMessage: { success() {} },
      notifyApiError(error) { throw error },
      ...services,
    })
    const vm = {
      $options: page, render, listQuery: {}, viewMode: 'workbench', ...page.data(),
      headerMenuColumns: page.mixins.at(-1).headerMenuColumns, headerFilters: {}, ...workbenchHeaderMenuMixin.methods,
      ...workbenchExcelMixin.methods, ...page.methods, getList() {},
    }
    for (const [name, get] of Object.entries(page.computed)) Object.defineProperty(vm, name, { get })
    return vm
  }
  return { view, edit, create }
}

const order = loadPage('LnpOrderList.vue', 'lnp_order')
const stock = loadPage('MrnaLibrary.vue', 'mrna_library')
const weekly = loadPage('LnpWeekly.vue', 'lnp_weekly')

// 展开列表、抽屉、弹窗的真实插槽，记录组件实际拿到的按钮、编辑属性和预览内容。
async function display(vm, row) {
  vm.editingRow = row
  vm.list = [row]
  const buttons = []
  const controls = {}
  const app = createSSRApp({ render: () => vm.render(vm, []) })
  for (const name of Object.keys(vm.$options.components)) {
    app.component(name, (props, { slots }) => {
      controls[name] = props
      const children = slots.default?.({ row })
      if (name === 'ElTable') return h('div', children)
      if (name === 'WorkbenchDataTable') return h('div', props.columns.flatMap(col => slots[col.key]?.({ row }) || []))
      if (name === 'ElButton') buttons.push(children[0].children.trim())
      return [
        children, slots.actions?.({ row }), slots.footer?.(), slots.reference?.(), slots['after-fields']?.(),
        ...(props.sections || []).flatMap(({ fields }) => fields.map((field) => slots.field({ field }))),
        ...Object.entries(slots).filter(([slotName]) => slotName.startsWith('cell-')).flatMap(([, slot]) => slot({ row }) || []),
      ]
    })
  }
  app.directive('loading', {})
  return { html: await renderToString(app), buttons, controls }
}

test('普通编辑须本页查看码加本页编辑码或本页管理码；独立权限不相互授予', () => {
  for (const { view, edit, manageCode, create } of [
    { ...order, manageCode: 'molecular.lnp_order.manage' },
    { ...stock, manageCode: 'molecular.mrna_library.manage' },
    { ...weekly, manageCode: 'molecular.lnp_weekly.manage' },
  ]) {
    const otherEdits = [order.edit, stock.edit, weekly.edit].filter((code) => code !== edit)
    const otherManages = ['molecular.lnp_order.manage', 'molecular.mrna_library.manage', 'molecular.lnp_weekly.manage'].filter((code) => code !== manageCode)
    for (const codes of [[], [view], [edit], [manageCode], [view, ...otherEdits], [view, confirm, ...otherManages, 'molecular.mrna.checkout.review']]) {
      assert.equal(create(codes).canEdit, false, `${view}: ${codes}`)
    }
    assert.equal(create([view, manageCode]).canEdit, true)
    assert.equal(create([view, totalAdmin]).canEdit, true)
    assert.equal(create([view, edit]).canEdit, true)
    assert.equal(create([view, edit]).canManage, false)
    const admin = create([view, edit, manageCode, totalAdmin], {}, { isSuperuser: true })
    assert.equal(admin.canEdit, true)
    assert.equal(admin.canManage, false)
  }
  assert.equal(weekly.create([weekly.view, 'molecular.lnp_weekly.manage']).canManage, true)
  assert.equal(weekly.create([weekly.view, weekly.edit]).canConfirm, false)
  assert.equal(weekly.create([weekly.view, weekly.edit]).canReject, false)
  assert.equal(weekly.create([weekly.view, reject]).canReject, true)
  assert.equal(weekly.create([weekly.view, 'molecular.lnp_weekly.manage']).canReject, true)
  assert.equal(weekly.create([weekly.view, totalAdmin]).canReject, true)
  assert.equal(weekly.create([weekly.view, reject, totalAdmin], {}, { isSuperuser: true }).canReject, false)
  const orderOnly = order.create([order.view, 'molecular.lnp_order.manage'])
  assert.equal(orderOnly.canEdit, true)
  assert.equal(orderOnly.canManage, true)
  assert.equal(orderOnly.canRecord, true)
  assert.equal(order.create([order.view, totalAdmin]).canRecord, true)
  assert.equal(order.create([order.view], {}, { jobNo: 'BJ1404' }).canRecord, false)
  assert.equal(order.create([order.view, 'molecular.lnp_order.manage'], {}, { isSuperuser: true }).canRecord, false)
  const stockOnly = stock.create([stock.view, 'molecular.mrna_library.manage'])
  assert.equal(stockOnly.canEdit, true)
  assert.equal(stockOnly.canManage, true)
  assert.equal(stockOnly.canManageRemark, true)
  assert.equal(stock.create([stock.view, stock.edit]).canManage, false)
})

test('下单只读显示日期、类型和状态；编辑可改类型和状态，带出和四个日期只给管理人', async () => {
  const row = { id: 1, mrna_type: '示例类型', build_started_on: '2026-01-01' }
  const gated = ['构建开始', '构建结束', '线性开始', '线性结束', '从免疫方案带出', '删除']
  const vm = order.create()
  const read = await display(vm, row)
  assert.deepEqual(read.buttons, ['显示字段', '恢复默认列序和显示字段'])
  assert.match(read.html, /示例类型/)
  assert.match(read.html, /构建开始 2026-01-01/)
  assert.equal(read.controls.WorkbenchStatusEditor.editable, false)
  assert.ok(!read.controls.ElPopover && !read.controls.ElInput && !read.controls.ElSelect)
  await vm.createOrder()
  await vm.pullOrders()
  await vm.stamp(row, 'build_finish')
  await vm.saveStatus(row, '完成')
  await vm.saveManual('mrna_type')
  vm.pickListMrna(row, '其他')
  vm.enqueueMrnaSave(row, '新类型')
  assert.equal(Object.keys(vm.mrnaQueued).length, 0)
  assert.equal(row.mrna_type, '示例类型')
  const calls = []
  const services = {
    stampLnpOrder: ({ id }) => { calls.push('stamp'); return { id, build_finished_on: '2026-01-02' } },
    pullLnpOrders: () => { calls.push('pull'); return { created: 0, updated: 0 } },
  }
  const editor = order.create([order.view, order.edit], services)
  const write = await display(editor, row)
  assert.match(write.html, /role="button" tabindex="0"/)
  assert.deepEqual(write.controls.ElPopover['trigger-keys'], ['Enter', 'NumpadEnter', 'Space'])
  assert.equal(write.controls.WorkbenchStatusEditor.editable, true)
  assert.ok(write.buttons.includes('手动新建'))
  for (const label of gated) assert.equal(write.buttons.includes(label), false, label)
  editor.viewMode = 'excel'
  const editorSheet = await display(editor, row)
  for (const label of gated) assert.equal(editorSheet.buttons.includes(label), false, `编辑 Excel ${label}`)
  await editor.pullOrders()
  await editor.stamp(row, 'build_finish')
  assert.deepEqual(calls, [])

  for (const [name, codes, info, editable] of [
    ['order-manage', [order.view, 'molecular.lnp_order.manage'], {}, true],
    ['total-admin', [order.view, totalAdmin], {}, true],
  ]) {
    const allowed = order.create(codes, services, info)
    const shown = await display(allowed, row)
    assert.equal(shown.buttons.filter((label) => label === '构建结束').length, 2, name)
    assert.ok(shown.buttons.includes('线性开始') && shown.buttons.includes('线性结束'), name)
    assert.ok(shown.buttons.includes('从免疫方案带出') && shown.buttons.includes('删除'), name)
    assert.equal(shown.buttons.includes('手动新建'), editable, name)
    assert.equal(shown.controls.WorkbenchStatusEditor.editable, editable, name)
    if (!editable) assert.equal(shown.controls.OrderListCell.editable, false, name)
    allowed.viewMode = 'excel'
    const sheet = await display(allowed, row)
    assert.equal(sheet.buttons.filter((label) => label === '构建结束').length, 2, `${name} Excel`)
    assert.ok(sheet.buttons.includes('从免疫方案带出'), name)
  }

  const superuser = order.create(
    [order.view, order.edit, totalAdmin, 'molecular.lnp_order.manage'],
    services,
    { isSuperuser: true, jobNo: 'BJ0001' },
  )
  const superView = await display(superuser, row)
  for (const label of gated) assert.equal(superView.buttons.includes(label), false, `超管 ${label}`)
  assert.equal(superView.controls.WorkbenchStatusEditor.editable, true)
  assert.ok(superView.buttons.includes('手动新建'))
  await superuser.pullOrders()
  await superuser.stamp(row, 'build_finish')
  assert.deepEqual(calls, [])

  const manager = order.create([order.view, totalAdmin], services)
  manager.applyOrder(row)
  manager.refreshAfterSave = (...keys) => keys
  assert.deepEqual(await manager.stamp(row, 'build_finish'), ['build_finished_on', 'status'])
  assert.equal(manager.editingRow.build_finished_on, '2026-01-02')
  await manager.pullOrders()
  assert.deepEqual(calls, ['stamp', 'pull'])

  calls.length = 0
  const fresh = { id: 2, mrna_type: '示例类型', build_started_on: '2026-01-01' }
  const recorder = order.create([order.view, 'molecular.lnp_order.manage'], services)
  recorder.applyOrder(fresh)
  recorder.refreshAfterSave = (...keys) => keys
  assert.deepEqual(await recorder.stamp(fresh, 'build_finish'), ['build_finished_on', 'status'])
  assert.equal(recorder.editingRow.build_finished_on, '2026-01-02')
  await recorder.pullOrders()
  assert.deepEqual(calls, ['stamp', 'pull'])
})

test('库存只读保留模板、详情及图片；单格、批量、入库、上传和出库均不发送', async () => {
  const row = { id: 1, library_no: '示例' }
  const vm = stock.create()
  vm.detailQc = [{ id: 2, kind: vm.qcKinds[0], objectUrl: 'blob:demo' }]
  const read = await display(vm, row)
  assert.match(read.controls.WorkbenchPageHeader.subtitle, /库存位置.*余量.*质控图/)
  assert.equal(read.controls.AdvancedOpsBar.modelValue, false)
  assert.deepEqual(read.buttons, ['入库模板', '出库模板', '出入库模板', '导出所选', '预览'])
  assert.ok(!read.controls.ElImageViewer)
  await vm.previewQc(vm.detailQc[0])
  assert.equal((await display(vm, row)).controls.ElImageViewer['url-list'][0], 'blob:demo')
  assert.ok(!read.controls.ElUpload && !read.controls.ElInput && !read.controls.ElDialog)
  vm.viewMode = 'excel'
  assert.ok((await display(vm, row)).buttons.includes('详情'))
  const cell = { row, column: { field: 'library_no' } }
  assert.equal(vm.sheetBeforeEdit(cell), false)
  assert.equal(await vm.persistRow(row, 'library_no'), null)
  assert.equal(await vm.saveSheetPasteItems([{ payload: row }]), null)
  assert.equal(await vm.prepareSheetPaste({}), null)
  await vm.createStock()
  await vm.saveManual('library_no')
  await vm.askCheckout()
  await vm.uploadStockSheet({})
  await vm.uploadCheckoutSheet({})
  vm.qcKind = vm.qcKinds[0]
  vm.qcBatchFiles = [{ raw: {} }]
  await vm.submitQcBatch()
  const editor = stock.create([stock.view, stock.edit], { saveMrnaStockBatch: (data) => data })
  assert.equal(editor.sheetBeforeEdit(cell), true)
  assert.equal((await editor.saveSheetPasteItems([{ payload: row }])).items[0], row)
  const write = await display(editor, row)
  for (const action of ['批量出入库', '批量入库', '批量出库', '批量上传质控图', '入库', '申请出库']) {
    assert.ok(write.buttons.includes(action), action)
  }
})

test('库存只查文件清单，按需打开单张；同图去重、失败可重试，切换后不再串图', async () => {
  const calls = []
  const revoked = []
  const slow = Promise.withResolvers()
  let fail = true
  const vm = stock.create([stock.view], {
    URL: { createObjectURL: (blob) => `blob:${blob}`, revokeObjectURL: (url) => revoked.push(url) },
    mrnaQcFileUrl: String,
    fetchMrnaQc: ({ stock_id }) => ({ items: [{ id: stock_id }, { id: 3 }] }),
    fetchFileBlob(id) {
      calls.push(id)
      if (id === '1') return slow.promise
      if (fail) throw new Error('暂不可用')
      return id
    },
    notifyApiError() {},
  })
  await vm.loadDetailQc(1)
  assert.deepEqual(calls, [])
  const first = vm.previewQc(vm.detailQc[0])
  await vm.previewQc(vm.detailQc[0])
  await vm.previewQc(vm.detailQc[1])
  assert.equal(vm.detailQc[1].failed, true)
  fail = false
  await vm.previewQc(vm.detailQc[1])
  assert.equal(vm.qcPreview.urls[0], 'blob:3')
  await vm.previewQc(vm.detailQc[1])
  assert.deepEqual(calls, ['1', '3', '3'])
  await vm.loadDetailQc(2)
  slow.resolve('1')
  await first
  assert.equal(vm.qcPreview, null)
  assert.deepEqual(revoked, ['blob:3'])
  assert.equal(vm.detailQc[0].objectUrl, '')
})

test('每周长说明独占正文；重复确认只发一次，切行后旧回包不覆盖新记录', async () => {
  const pending = Promise.withResolvers()
  let calls = 0
  const vm = weekly.create([weekly.view, confirm], {
    confirmLnpWeekly() { calls++; return pending.promise },
  }, { realName: '甲' })
  vm.list = [{ id: 1, owner_name: '甲', gap_note: '说明'.repeat(200) }, { id: 2, owner_name: '甲' }]
  vm.openDrawer(vm.list[0])
  assert.equal(vm.editorSections[0].fields.find(f => f.key === 'gap_note').wide, true)
  const first = vm.confirmRow()
  await vm.confirmRow()
  vm.weekStart = '2026-12-14'
  await vm.confirmBatch()
  assert.equal(vm.previewVisible, false)
  assert.equal(calls, 1)
  vm.shiftEditor(1)
  pending.resolve({ id: 1, status: '已确认' })
  await first
  assert.equal(vm.editingRow.id, 2)
  assert.equal(vm.editorSections[0].fields.some(f => f.key === 'gap_note'), false)
  vm.setDrawerVisible(false)
  assert.equal(vm.editingRow, null)
})

test('三个紧凑详情以记录标识为标题，摘要不重复编号，长值独占一行', async () => {
  const row = { id: 1, lnp_order_id: 'L1', library_no: 'M1', project_code: 'P1', gap_note: '说明\n'.repeat(20) }
  const cases = [
    [order, 'L1', ['antigen_name', 'cage_position', 'gap_note']],
    [stock, 'M1', ['locations']],
    [weekly, 'P1', ['antigen_name', 'gap_note', 'stock_location']],
  ]
  for (const [factory, title, wideKeys] of cases) {
    const { controls } = await display(factory.create(), row)
    const drawer = controls.WorkbenchDrawer
    const fields = drawer.sections.flatMap((section) => section.fields)
    assert.ok('compact-detail' in drawer)
    assert.equal(drawer.title, title)
    assert.doesNotMatch(drawer.meta || '', /P1|M1|L1/)
    for (const key of wideKeys) assert.equal(fields.find((field) => field.key === key)?.wide, true)
    if (factory === weekly) assert.ok(!fields.some((field) => field.key === 'project_code'))
  }
})

test('只读下载副本，正式导出需确认且取消不发送请求', async () => {
  const sent = []
  let cancelled = true
  const services = {
    ElMessageBox: { confirm: async () => { if (cancelled) throw new Error('取消') } },
    downloadListExcel: (request) => request(),
    exportLnpWeekly: (payload) => sent.push(payload),
  }
  const viewer = weekly.create([weekly.view], services)
  const editor = weekly.create([weekly.view, weekly.edit], services)
  for (const vm of [viewer, editor]) {
    vm.weekStart = '2026-01-05'
    vm.list = [{ id: 1, status: '已确认' }, { id: 2, status: '已确认', exported_on: '2026-01-05' }]
    vm.checkedIds = [1, 2]
    await vm.exportSheet()
    assert.equal(vm.exporting, false)
  }
  assert.equal(sent.length, 1)
  assert.equal(sent[0].copy_only, true)
  assert.deepEqual([...sent[0].ids], [1, 2])
  cancelled = false
  await editor.exportSheet()
  assert.equal(sent.length, 2)
  assert.equal(sent[1].copy_only, false)
  assert.deepEqual([...sent[1].ids], [1, 2])
})

test('已导出行：查看者和编辑者都能单独下载当前副本，取消、重复点击及切周不误发', async () => {
  const row = { id: 8, status: '已确认', exported_on: '2026-01-06', project_code: 'P8' }
  for (const codes of [[weekly.view], [weekly.view, weekly.edit]]) {
    const sent = []
    const names = []
    let dialog = Promise.withResolvers()
    const vm = weekly.create(codes, {
      ElMessageBox: { confirm: (text) => {
        assert.match(text, /当前数据.*不是历史文件.*2026-01-06/)
        return dialog.promise
      } },
      downloadListExcel: (request, name) => { names.push(name); return request() },
      exportLnpWeekly: (payload) => sent.push(payload),
    })
    vm.weekStart = '2026-01-05'
    const { buttons, html } = await display(vm, row)
    assert.match(html, /已导出/)
    assert.equal(buttons.filter((text) => text === '下载副本').length, vm.canEdit ? 1 : 2)
    vm.checkedIds = [5]
    const cancelled = vm.exportSheet(row)
    dialog.reject(new Error('取消'))
    await cancelled
    assert.equal(sent.length, 0)
    dialog = Promise.withResolvers()
    const stale = vm.exportSheet(row)
    vm.clearWeek()
    vm.weekStart = '2026-01-05'
    vm.list = [row]
    dialog.resolve()
    await stale
    assert.equal(sent.length, 0)
    dialog = Promise.withResolvers()
    vm.checkedIds = [5]
    const download = vm.exportSheet(row)
    await vm.exportSheet(row)
    assert.equal(vm.exporting, true)
    dialog.resolve()
    await download
    assert.equal(sent.length, 1)
    assert.deepEqual([...sent[0].ids], [8])
    assert.equal(sent[0].copy_only, true)
    assert.equal(sent[0].week_start, vm.weekStart)
    assert.match(names[0], /-当前数据副本\.xlsx$/)
    assert.deepEqual(vm.checkedIds, [5])
    assert.equal(vm.exporting, false)
  }
})

test('每周批量确认先只读预览，提交仅含预览范围；回车连点不重复提交', async () => {
  const week = '2026-01-05'
  const pending = Promise.withResolvers()
  const submitted = Promise.withResolvers()
  const calls = []
  const services = {
    fetchLnpWeeklyConfirmPreview: (data) => { calls.push(data); return pending.promise },
    confirmLnpWeeklyBatch: (data) => { calls.push(data); return submitted.promise },
  }
  const editor = weekly.create([weekly.view, weekly.edit], services)
  editor.weekStart = week
  await editor.confirmBatch()
  assert.equal(calls.length, 0)
  const vm = weekly.create([weekly.view, confirm], services)
  vm.weekStart = week
  vm.checkedIds = [99]
  vm.listQuery.keyword = '其他项目'
  await vm.submitPreview()
  const opening = vm.confirmBatch()
  await vm.confirmBatch()
  await vm.submitPreview()
  assert.equal(calls.length, 1)
  assert.deepEqual({ ...calls[0] }, { week_start: week })
  pending.resolve({ week_start: week, items: [{ id: 2 }, { id: 5 }], preview_token: 'proof' })
  await opening
  assert.equal(vm.canSubmitPreview, true)
  const { html } = await display(vm, { id: 99, status: '已确认' })
  assert.match(html, /仅确认你负责的下列待确认行/)
  assert.match(html, /确认以上 2 行/)
  const saving = vm.submitPreview()
  await vm.submitPreview()
  assert.equal(calls.length, 2)
  assert.deepEqual({ ...calls[1], ids: [...calls[1].ids] }, { week_start: week, ids: [2, 5], preview_token: 'proof' })
  submitted.resolve({ week_start: week, confirmed: 2 })
  await saving
  assert.equal(vm.confirming, false)
  assert.equal(vm.previewVisible, false)
  await vm.submitPreview()
  assert.equal(calls.length, 2)
})

test('切周后再切回，迟到预览和提交结果都不覆盖新周；空范围、异常、取消均不能盲确认', async () => {
  const week = '2026-01-05'
  const stale = Promise.withResolvers()
  const saving = Promise.withResolvers()
  const valid = { week_start: week, items: [{ id: 7 }], preview_token: 'proof' }
  const previews = [
    stale.promise, { ...valid, items: [] }, { ...valid, week_start: '2026-01-12' },
    { ...valid, preview_token: null }, { ...valid, items: [{ id: 7 }, { id: 7 }] }, valid, valid,
  ]
  let writes = 0
  const notices = []
  const vm = weekly.create([weekly.view, confirm], {
    fetchLnpWeeklyConfirmPreview: () => previews.shift(),
    confirmLnpWeeklyBatch: () => { writes++; return saving.promise },
    ElMessage: { success: (message) => notices.push(message), warning() {} },
  })
  vm.weekStart = week
  vm.handleFilter = () => {}
  const old = vm.confirmBatch()
  vm.onWeekChange()
  vm.weekStart = week
  for (let i = 0; i < 4; i++) {
    await vm.confirmBatch()
    assert.equal(vm.canSubmitPreview, false)
    await vm.submitPreview()
    vm.closePreview()
  }
  await vm.confirmBatch()
  stale.resolve({ ...valid, items: [{ id: 10 }] })
  await old
  assert.equal(vm.previewRows[0].id, 7)
  vm.closePreview()
  await vm.submitPreview()
  assert.equal(writes, 0)
  await vm.confirmBatch()
  const request = vm.submitPreview()
  vm.onWeekChange()
  vm.weekStart = '2026-01-12'
  vm.getList = () => assert.fail('旧周提交不能触发新周刷新')
  saving.resolve({ confirmed: 1 })
  await request
  assert.equal(writes, 1)
  assert.deepEqual(notices, [])
  assert.equal(vm.confirming, false)
})

test('预览加载失败及范围冲突均废弃预览，重试要重新获取', async () => {
  const errors = []
  let attempts = 0
  let writes = 0
  const vm = weekly.create([weekly.view, confirm], {
    fetchLnpWeeklyConfirmPreview({ week_start }) {
      if (!attempts++) throw new Error('预览失败')
      return { week_start, items: [{ id: 12 }], preview_token: 'proof' }
    },
    confirmLnpWeeklyBatch() { writes++; throw new Error('范围已变化') },
    notifyApiError(error) { errors.push(error.message) },
  })
  vm.weekStart = '2026-01-05'
  await vm.confirmBatch()
  await vm.submitPreview()
  assert.equal(writes, 0)
  await vm.confirmBatch()
  await vm.submitPreview()
  await vm.submitPreview()
  assert.equal(writes, 1)
  assert.equal(vm.previewVisible, false)
  assert.deepEqual(errors, ['预览失败', '范围已变化'])
})

test('每周检索沿用服务端分页，重置保留所选周，迟到响应不扩大当前页勾选', async () => {
  const requests = []
  const old = Promise.withResolvers()
  const week = '2026-01-05'
  const vm = weekly.create([weekly.view], {
    fetchLnpWeekly(payload) {
      requests.push(payload)
      if (requests.length === 1) return old.promise
      if (requests.length === 3) return { week_start: week, total: 0, items: [] }
      return { week_start: payload.week_start, total: 201, items: [
        { id: 201, status: '已确认' }, { id: 202, status: '已确认', exported_on: week },
      ] }
    },
  })
  Object.assign(vm, listRequestMixin.methods, listPageMixin.methods, vm.$options.methods, {
    listPayload: vm.buildQuery,
  })
  listRequestMixin.created.call(vm)
  vm.pickedWeek = week
  vm.listQuery.keyword = '甲'
  vm.listQuery.export_status = '未导出'
  const stale = vm.getList()
  vm.listQuery.page = 2
  await vm.getList()
  assert.deepEqual({ ...requests[1] }, { week_start: week, page: 2, limit: 100, keyword: '甲', export_status: '未导出' })
  old.resolve({ week_start: week, total: 1, items: [{ id: 1, status: '已确认' }] })
  await stale
  assert.deepEqual([...vm.checkedIds], [201, 202])
  assert.equal(vm.total, 201)
  vm.toggleExportRow(vm.list[0], false)
  assert.deepEqual([...vm.checkedIds], [202])
  await vm.getList()
  assert.equal(vm.list.length, 0)
  assert.equal(vm.checkedIds.length, 0)
  let reset
  vm.getList = () => { reset = vm.$options.methods.getList.call(vm) }
  vm.resetFilters()
  await reset
  assert.deepEqual({ ...requests[3] }, { week_start: week, page: 1, limit: 100, keyword: '', export_status: '' })
  assert.deepEqual([...vm.checkedIds], [202], '清空筛选不能重新勾上手动取消的行')
  vm.toggleExportAll(true)
  assert.deepEqual([...vm.checkedIds], [201, 202])
  vm.toggleExportAll(false)
  assert.equal(vm.checkedIds.length, 0)
  vm.pickedWeek = '2026-01-12'
  vm.onWeekChange()
  assert.equal(vm.uncheckedIds.size, 0)
  await reset
  assert.equal(vm.weekStart, '2026-01-12')
})

test('改年月后周落在所选月份，查询使用同一周', () => {
  const vm = weekly.create()
  vm.handleFilter = () => { vm.sent = vm.buildQuery().week_start }
  const preferred = (() => {
    const today = new Date()
    const monday = calendar.mondayOf(today)
    const dow = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getDay()
    if (dow === 0 || dow === 6) monday.setDate(monday.getDate() + 7)
    return calendar.isoDate(monday)
  })()
  const expectWeek = (year, month) => {
    const owned = vm.weekOptions.map((item) => item.start).filter((start) => {
      const [weekYear, weekMonth] = start.split('-').map(Number)
      return weekYear === year && weekMonth === month
    })
    return owned.includes(preferred) ? preferred : owned[0]
  }
  vm.year = 2032
  vm.month = 3
  vm.onMonthChange()
  assert.equal(vm.pickedWeek, expectWeek(2032, 3))
  assert.equal(vm.pickedWeek.split('-')[1], '03')
  assert.equal(vm.sent, vm.pickedWeek)
  vm.year = Number(preferred.slice(0, 4))
  vm.month = Number(preferred.slice(5, 7))
  vm.onMonthChange()
  assert.equal(vm.pickedWeek, preferred)
  assert.equal(vm.sent, preferred)
  for (const key of ['month', 'year']) {
    vm.year = 2032
    vm.month = 3
    vm[key] = null
    vm.onMonthChange()
    assert.equal(vm.pickedWeek, preferred)
    assert.equal(vm.sent, preferred)
    assert.equal(vm.year, Number(preferred.slice(0, 4)))
    assert.equal(vm.month, Number(preferred.slice(5, 7)))
  }
  vm.weekStart = preferred
  vm.uncheckedIds.add(7)
  vm.onMonthChange()
  assert.ok(vm.uncheckedIds.has(7))
  vm.pickedWeek = '2026-01-12'
  vm.year = 2026
  vm.month = 1
  vm.onWeekChange()
  assert.equal(vm.pickedWeek, '2026-01-12')
  assert.equal(vm.sent, '2026-01-12')
  assert.equal(vm.uncheckedIds.size, 0)
})

test('每周页头得率回库和批量上传只给管理人和杨静工号，确认仍单独检查', async () => {
  const row = { id: 1, weekly_id: 1, owner_name: '甲' }
  const hidden = ['得率计算', '回库', '批量上传', '查看公式', '回库预览', '一键出库']
  const services = {
    ElMessageBox: { confirm: async () => {} },
    fetchLnpYieldFormulas: () => ({ items: [] }),
    calculateLnpYield: () => assert.fail('没有页头权限不应写入计算结果'),
    fetchLnpWeeklyReturns: () => ({ items: [row] }),
  }
  const vm = weekly.create([weekly.view], services)
  vm.weekStart = '2026-01-05'
  await vm.openYield()
  await vm.runYield()
  await vm.openReturn()
  assert.equal(vm.yieldReady, false)
  assert.equal(vm.returnVisible, true)
  const read = await display(vm, row)
  for (const label of hidden) assert.equal(read.buttons.includes(label), false, label)
  assert.deepEqual(read.buttons, ['下载副本'])
  assert.doesNotMatch(read.html, /查看公式|回库预览|批量上传/)
  await vm.uploadSheet({})
  await vm.generate()
  await vm.runCheckout()
  await vm.confirmReturnRow(row)
  await vm.confirmReturnBatch()

  const editor = weekly.create([weekly.view, weekly.edit], { calculateLnpYield: () => ({ calculated: 1 }) }, { realName: '杨静', display_name: '杨静' })
  editor.weekStart = vm.weekStart
  await editor.runYield()
  assert.equal(editor.yieldReady, true)
  const write = await display(editor, row)
  for (const label of hidden) assert.equal(write.buttons.includes(label), false, label)
  assert.ok(write.buttons.includes('导出') && write.buttons.includes('生成这周清单'))
  assert.ok(!write.buttons.includes('删除') && !write.buttons.includes('驳回'))

  const superuser = weekly.create(
    [weekly.view, weekly.edit, totalAdmin, 'molecular.lnp_weekly.manage'],
    {},
    { isSuperuser: true, jobNo: 'BJ0001' },
  )
  const superView = await display(superuser, row)
  for (const label of hidden) assert.equal(superView.buttons.includes(label), false, `超管 ${label}`)

  const calls = []
  const opener = {
    calculateLnpYield: () => { calls.push('计算'); return { calculated: 1 } },
    fetchLnpYieldFormulas: () => ({ items: [{ lipid: 'SM102', formula: 'mRNA*0.05', in_week: true }] }),
    fetchLnpWeeklyReturns: () => ({ items: [row] }),
  }
  for (const [name, codes, info] of [
    ['lnp_weekly.manage', [weekly.view, 'molecular.lnp_weekly.manage'], { jobNo: 'BJ9999' }],
    ['total_admin', [weekly.view, totalAdmin], { realName: '别人' }],
  ]) {
    const allowed = weekly.create(codes, opener, info)
    allowed.weekStart = vm.weekStart
    const shown = await display(allowed, row)
    for (const label of ['得率计算', '回库', '批量上传', '一键出库', '计算']) {
      assert.ok(shown.buttons.includes(label), `${name} ${label}`)
    }
    assert.ok(!shown.buttons.includes('查看公式') && !shown.buttons.includes('回库预览'), name)
    assert.match(shown.html, /批量上传按「日期 \+ 项目编号 \+ 靶点 \+ 种属」唯一匹配回填质控，空单元格不覆盖/)
    await allowed.runYield()
  }
  assert.equal(calls.length, 2)

  const reviewer = weekly.create([weekly.view, confirm], {}, { realName: '乙' })
  assert.equal(reviewer.canEdit, false)
  const review = await display(reviewer, row)
  assert.ok(!review.buttons.includes('确认') && review.buttons.includes('批量确认'))
  assert.equal(reviewer.ownsEditing, false)
  await reviewer.confirmRow()
  const owner = weekly.create([weekly.view, confirm], { confirmLnpWeekly: () => ({ ...row, status: '已确认' }) }, { realName: '甲' })
  owner.editingRow = row
  await owner.confirmRow()
  assert.equal(owner.editingRow.status, '已确认')
})
