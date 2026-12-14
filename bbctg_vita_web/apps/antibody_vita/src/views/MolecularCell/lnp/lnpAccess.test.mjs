import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compile, createSSRApp, h } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

import { hasAccessCode } from '../../../utils/accessCode.ts'
import * as calendar from '../../../utils/calendarWeek.js'
import { canHold, canManageModule } from '../../../utils/molecularManage.ts'

const source = (file) => readFileSync(new URL(file, import.meta.url), 'utf8')
const manage = 'molecular.lnp.manage'
const confirm = 'molecular.lnp_weekly.confirm'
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
      ...bindings, ...calendar, hasAccessCode, canHold, canManageModule, workbenchExcelMixin,
      useUserStore: () => ({ userInfo }), orderListHeaders: () => ({}), showPrepVolume: String,
      SHEET_EDITABLE: new Set(['library_no']), ElMessage: { success() {} },
      notifyApiError(error) { throw error },
      ...services,
    })
    const vm = {
      $options: page, render, listQuery: {}, viewMode: 'workbench', ...page.data(),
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
      if (name === 'ElButton') buttons.push(children[0].children.trim())
      return [
        children, slots.actions?.({ row }), slots.footer?.(), slots.reference?.(), slots['after-fields']?.(),
        ...(props.sections || []).flatMap(({ fields }) => fields.map((field) => slots.field({ field }))),
      ]
    })
  }
  app.directive('loading', {})
  return { html: await renderToString(app), buttons, controls }
}

test('普通编辑须本页查看码加本页编辑码或模块管理；独立权限不相互授予', () => {
  for (const { view, edit, create } of [order, stock, weekly]) {
    const otherEdits = [order.edit, stock.edit, weekly.edit].filter((code) => code !== edit)
    for (const codes of [[], [view], [edit], [manage], [view, ...otherEdits], [view, confirm, 'molecular.lnp_weekly.manage', 'molecular.mrna.checkout.review']]) {
      assert.equal(create(codes).canEdit, false, `${view}: ${codes}`)
    }
    assert.equal(create([view, manage]).canEdit, true)
    assert.equal(create([view, edit]).canEdit, true)
    assert.equal(create([view, edit]).canManage, false)
    const admin = create([view, edit, manage], {}, { isSuperuser: true })
    assert.equal(admin.canEdit, true)
    assert.equal(admin.canManage, false)
  }
  assert.equal(weekly.create([weekly.view, 'molecular.lnp_weekly.manage']).canManage, true)
  assert.equal(weekly.create([weekly.view, weekly.edit]).canConfirm, false)
  assert.equal(weekly.create([weekly.view, weekly.edit]).canReject, false)
})

test('下单只读显示日期、类型和状态；有权时保留可复制的键盘触发器及日期操作', async () => {
  const row = { id: 1, mrna_type: '示例类型', build_started_on: '2026-01-01' }
  const vm = order.create()
  const read = await display(vm, row)
  assert.deepEqual(read.buttons, [])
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
  const editor = order.create([order.view, order.edit], {
    stampLnpOrder: ({ id }) => ({ id, build_finished_on: '2026-01-02' }),
  })
  const write = await display(editor, row)
  assert.match(write.html, /role="button" tabindex="0"/)
  assert.deepEqual(write.controls.ElPopover['trigger-keys'], ['Enter', 'NumpadEnter', 'Space'])
  assert.equal(write.controls.WorkbenchStatusEditor.editable, true)
  assert.equal(write.buttons.filter((label) => label === '构建结束').length, 2)
  assert.ok(write.buttons.includes('手动新建') && !write.buttons.includes('删除'))
  editor.refreshAfterSave = (...keys) => keys
  assert.deepEqual(await editor.stamp(row, 'build_finish'), ['build_finished_on', 'status'])
  assert.equal(editor.editingRow.build_finished_on, '2026-01-02')
})

test('库存只读保留模板、详情及图片；单格、批量、入库、上传和出库均不发送', async () => {
  const row = { id: 1, library_no: '示例' }
  const vm = stock.create()
  vm.detailQc = [{ id: 2, kind: vm.qcKinds[0], objectUrl: 'blob:demo' }]
  const read = await display(vm, row)
  assert.deepEqual(read.buttons, ['入库模板', '出库模板'])
  assert.equal(read.controls.ElImage.src, 'blob:demo')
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
  assert.ok((await display(editor, row)).buttons.includes('申请出库'))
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
    vm.list = [{ id: 1, status: '已确认' }, { id: 2, status: '已确认', exported_on: '2026-01-05' }]
    vm.checkedIds = [1, 2]
    await vm.exportSheet()
    assert.equal(vm.exporting, false)
  }
  assert.equal(sent.length, 1)
  assert.equal(sent[0].copy_only, true)
  assert.deepEqual([...sent[0].ids], [1])
  cancelled = false
  await editor.exportSheet()
  assert.equal(sent.length, 2)
  assert.equal(sent[1].copy_only, false)
})

test('每周只读可看公式和回库预览，不提交计算；确认单独检查权限和负责人', async () => {
  const row = { id: 1, weekly_id: 1, owner_name: '甲' }
  const vm = weekly.create([weekly.view], {
    ElMessageBox: { confirm: async () => {} },
    fetchLnpYieldFormulas: () => ({ items: [] }),
    calculateLnpYield: () => assert.fail('查看公式不应写入计算结果'),
    fetchLnpWeeklyReturns: () => ({ items: [row] }),
  })
  vm.weekStart = '2026-01-05'
  await vm.openYield()
  await vm.runYield()
  await vm.openReturn()
  assert.equal(vm.yieldReady, false)
  assert.equal(vm.pendingReturnRows.length, 1)
  const read = await display(vm, row)
  assert.deepEqual(read.buttons, ['下载副本', '查看公式', '回库预览'])
  assert.match(read.html, /未回库/)
  await vm.uploadSheet({})
  await vm.generate()
  await vm.runCheckout()
  await vm.confirmReturnRow(row)
  await vm.confirmReturnBatch()
  const editor = weekly.create([weekly.view, weekly.edit], { calculateLnpYield: () => ({ calculated: 1 }) })
  editor.weekStart = vm.weekStart
  await editor.runYield()
  assert.equal(editor.yieldReady, true)
  const write = await display(editor, row)
  assert.ok(write.buttons.includes('一键出库') && write.buttons.includes('批量上传'))
  assert.ok(!write.buttons.includes('删除') && !write.buttons.includes('驳回'))
  const reviewer = weekly.create([weekly.view, confirm], {}, { realName: '乙' })
  assert.equal(reviewer.canEdit, false)
  const review = await display(reviewer, row)
  assert.ok(review.buttons.includes('确认') && review.buttons.includes('批量确认'))
  assert.equal(reviewer.ownsEditing, false)
  await reviewer.confirmRow()
  const owner = weekly.create([weekly.view, confirm], { confirmLnpWeekly: () => ({ ...row, status: '已确认' }) }, { realName: '甲' })
  owner.editingRow = row
  await owner.confirmRow()
  assert.equal(owner.editingRow.status, '已确认')
})
