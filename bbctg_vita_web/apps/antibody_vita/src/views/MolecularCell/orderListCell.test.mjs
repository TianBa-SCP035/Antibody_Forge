import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import * as groupB from './groupB/groupBColumns.js'
import * as referenceDrug from './referenceDrug/referenceDrugColumns.js'

// 用 Vue 编译真实模板，隔离 UI 库、用户状态和请求。
function component(filename, stubs = {}) {
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const { descriptor } = parse(source, { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const bindings = imports.flatMap((node) => node.specifiers.map((item) => [item.local.name, {}]))
  const script = descriptor.script.content.slice(imports.at(-1).end).replace('export function ', 'function ')
  const options = runInNewContext(`${script.replace('export default', 'const page =')}\n
    if (typeof useOrderListDetailSession === 'function') page.detailHook = useOrderListDetailSession
    page`, {
    ...Object.fromEntries(bindings), orderListHeaders: () => ({}),
    ...(filename.startsWith('groupB/') ? groupB : referenceDrug), ...stubs,
  })
  const { code, errors } = compileTemplate({
    source: descriptor.template.content, filename, id: filename, compilerOptions: { mode: 'function' },
  })
  assert.deepEqual(errors, [])
  options.render = runInNewContext(`(function () { ${code} })()`, {
    Vue: { ...Vue, resolveComponent: (name) => ({ name }), resolveDirective() {}, withDirectives: node => node },
  })
  return options
}

const cell = component('OrderListCell.vue')
function preview(props = {}) {
  const events = []
  const vm = {
    ...cell.data(), modelValue: '原值', label: '字段', editable: true, ...props,
    $refs: {}, $nextTick: Vue.nextTick, $emit: (...args) => events.push(args),
  }
  for (const [name, method] of Object.entries(cell.methods)) vm[name] = method.bind(vm)
  return { vm, events, render: () => cell.render(vm, []) }
}

function edit(props) {
  const view = preview(props)
  const trigger = view.render()
  assert.equal(trigger.type, 'button')
  assert.equal(trigger.props.type, 'button')
  let stopped = false
  trigger.props.onClick({ stopPropagation() { stopped = true } })
  assert.ok(stopped)
  const wrapper = view.render()
  const editor = wrapper.children[0]
  const key = (key, extra) => wrapper.props.onKeydownCapture({
    key, preventDefault() {}, stopPropagation() {}, ...extra,
  })
  return { ...view, editor, key, input: editor.props['onUpdate:modelValue'] }
}

test('无权限只渲染文字；编辑途中失去权限不提交', () => {
  const locked = preview({ editable: false })
  assert.equal(locked.render().type, 'span')
  assert.equal(locked.render().props.onClick, undefined)
  const view = edit()
  view.input('未提交')
  view.vm.editable = false
  cell.watch.editable.call(view.vm, false)
  view.editor.props.onBlur()
  assert.equal(view.render().type, 'span')
  assert.deepEqual(view.events, [])
})

test('拖选单元格中的文本不进入编辑，键盘仍能激活', () => {
  const view = preview({ multiline: true })
  const trigger = view.render()
  const currentTarget = {}
  const selection = { isCollapsed: false, containsNode: (node) => node === currentTarget }
  const event = { currentTarget, view: { getSelection: () => selection }, stopPropagation() {} }
  trigger.props.onClick({ ...event, detail: 1 })
  assert.equal(view.vm.active, false)
  assert.deepEqual(view.events, [])
  trigger.props.onClick({ ...event, detail: 0 })
  assert.equal(view.vm.active, true)
})

test('文本回车后失焦只保存一次；中文 IME 组字回车不误提交；未改动和 Esc 不回写', () => {
  const view = edit({ modelValue: '' })
  assert.equal(view.editor.type.name, 'ElInput')
  view.input('新值')
  view.editor.props.onCompositionstart()
  view.key('Enter', { isComposing: false, keyCode: 13 })
  assert.equal(view.vm.active, true)
  assert.deepEqual(view.events, [])
  view.editor.props.onCompositionend()
  view.key('Enter', { isComposing: true, keyCode: 13 })
  view.key('Enter', { isComposing: false, keyCode: 229 })
  assert.equal(view.vm.active, true)
  assert.deepEqual(view.events, [])
  view.key('Enter', { isComposing: false, keyCode: 13 })
  view.editor.props.onBlur()
  assert.deepEqual(view.events, [['update:modelValue', '新值'], ['commit']])
  assert.equal(view.render().type, 'button')
  const same = edit()
  same.editor.props.onBlur()
  assert.deepEqual(same.events, [])
  const cancelled = edit()
  cancelled.input('草稿')
  cancelled.key('Escape')
  cancelled.editor.props.onBlur()
  assert.deepEqual(cancelled.events, [])
  assert.equal(cancelled.render().children, '原值')
})

test('短文本编辑激活后外部变更不静默覆盖，保留用户草稿与 Esc / 按钮取消路径', () => {
  const warnings = []
  const fresh = component('OrderListCell.vue', { ElMessage: { warning: (msg) => warnings.push(msg) } })
  for (const mode of ['escape', 'button']) {
    const events = []
    const vm = {
      ...fresh.data(), modelValue: '原值', label: '靶点名称', editable: true,
      $refs: {}, $nextTick: Vue.nextTick, $emit: (...args) => events.push(args),
    }
    for (const [name, method] of Object.entries(fresh.methods)) vm[name] = method.bind(vm)
    const render = () => fresh.render(vm, [])

    render().props.onClick({ stopPropagation() {} })
    const initialWrapper = render()
    initialWrapper.children[0].props['onUpdate:modelValue']('我的草稿')
    vm.modelValue = '外部新值'

    const conflictWrapper = render()
    assert.equal(vm.draft, '我的草稿')
    conflictWrapper.props.onKeydownCapture({
      key: 'Enter', isComposing: false, keyCode: 13, preventDefault() {}, stopPropagation() {},
    })
    conflictWrapper.children[0].props.onBlur()
    assert.equal(vm.active, true)
    assert.equal(vm.draft, '我的草稿')
    assert.deepEqual(events, [])
    assert.ok(warnings.length >= 1)

    const cancelBtn = conflictWrapper.children[1]
    assert.equal(cancelBtn.type.name, 'ElButton')
    if (mode === 'escape') {
      conflictWrapper.props.onKeydownCapture({
        key: 'Escape', isComposing: false, keyCode: 27, preventDefault() {}, stopPropagation() {},
      })
    } else {
      cancelBtn.props.onClick()
    }
    assert.equal(vm.active, false)
    assert.deepEqual(events, [])
    assert.equal(render().children, '外部新值')
  }
})

test('多行保留 Shift+Enter，离开后提交完整内容', () => {
  const view = edit({ multiline: true })
  view.key('Enter', { shiftKey: true })
  assert.equal(view.vm.active, true)
  view.input('甲\n乙')
  view.editor.props.onBlur()
  assert.deepEqual(view.events, [['update:modelValue', '甲\n乙'], ['commit']])
})

test('长文本只在详情明确保存，只读弹窗不伪装编辑框且可换行复制，空值无查看按钮', async () => {
  for (const empty of ['', '   ']) {
    for (const detail of [true, 'auto']) {
      const readonlyEmpty = preview({ detail, editable: false, modelValue: empty })
      const vnode = readonlyEmpty.render()
      assert.equal(vnode.type, 'span')
      assert.equal(vnode.children, '—')
    }
  }

  const copied = []
  const withClipboard = component('OrderListCell.vue', {
    copyToClipboard: async (text) => { copied.push(text); return true },
    ElMessage: { success() {}, warning() {} },
  })
  const make = (props) => {
    const events = []
    const vm = {
      ...withClipboard.data(), modelValue: '甲\n乙', label: '备注', editable: true, detail: true, ...props,
      $refs: {}, $nextTick: Vue.nextTick, $emit: (...args) => events.push(args),
    }
    for (const [name, method] of Object.entries(withClipboard.methods)) vm[name] = method.bind(vm)
    return { vm, events, render: () => withClipboard.render(vm, []) }
  }

  const readonlyView = make({ editable: false, detailContext: '内部工单号 B-001' })
  readonlyView.render().children[1].props.onClick()
  const roDialog = readonlyView.render().children[2]
  assert.equal(roDialog.type.name, 'ElDialog')
  const header = roDialog.children.header({ titleId: 'title-1' })
  assert.equal(header[0].props.id, 'title-1')
  assert.equal(header[0].children, '备注')
  assert.equal(header[1].children, '内部工单号 B-001')
  const roBody = roDialog.children.default()[0]
  assert.equal(roBody.type, 'div')
  assert.match(roBody.props.class, /cell-detail-readonly/)
  assert.equal(roBody.children, '甲\n乙')
  const roCopyBtn = roDialog.children.footer()[0]
  await roCopyBtn.props.onClick()
  assert.deepEqual(copied, ['甲\n乙'])
  roDialog.props['before-close'](() => {})
  assert.deepEqual(readonlyView.events, [])

  const editableView = make({ editable: true })
  editableView.render().children[1].props.onClick()
  const edDialog = editableView.render().children[2]
  const input = edDialog.children.default()[0]
  assert.equal(input.type.name, 'ElInput')
  assert.equal(input.props.readonly, false)
  assert.equal(input.props.modelValue, '甲\n乙')
  assert.equal(input.props.onBlur, undefined)
  input.props['onUpdate:modelValue']('草稿\n第二行')
  await edDialog.children.footer()[0].props.onClick()
  assert.equal(copied.at(-1), '草稿\n第二行')
  edDialog.props['before-close'](() => {})
  assert.deepEqual(editableView.events, [])
  editableView.vm.openDetail()
  editableView.vm.draft = '确认'
  editableView.vm.finish()
  assert.deepEqual(editableView.events, [['update:modelValue', '确认'], ['commit']])

  const messages = []
  const fresh = component('OrderListCell.vue', { ElMessage: { warning: (message) => messages.push(message) } })
  const { vm, events } = preview({ detail: true })
  vm.openDetail()
  vm.draft = '草稿'
  vm.modelValue = '另一版本'
  fresh.methods.finish.call(vm)
  assert.equal(vm.active, true)
  assert.equal(messages.length, 1)
  assert.deepEqual(events, [])
})

test('抽屉内长文原位展开，保存前不丢草稿，取消后可切行和关闭抽屉', async () => {
  const options = component('OrderListCell.vue', {
    reactive: Vue.reactive,
    onActivated() {}, onDeactivated() {},
    ElMessage: { warning() {} },
  })
  const session = options.detailHook()
  session.showRow({ id: 1 })
  const { vm, render } = preview({ drawer: true, detail: true, detailSession: session, saveDetail: async () => false })
  assert.equal(render().children[0].type, 'div')
  vm.openDetail()
  assert.equal(render().children[0].type.name, 'ElInput')
  vm.draft = '未保存的输入'
  await vm.submitDetail()
  assert.equal(session.canLeave(), false)
  const blocked = []
  const action = { preventDefault: () => blocked.push('prevent'), stopPropagation: () => blocked.push('stop') }
  session.guardListAction(action)
  assert.deepEqual(blocked, ['prevent', 'stop'])
  assert.equal(session.showRow({ id: 2 }), false)
  assert.equal(session.showRow(null), false)
  assert.equal(session.rowId, 1)
  assert.equal(vm.draft, '未保存的输入')
  vm.closeDetail()
  assert.equal(session.canLeave(), true)
  vm.openDetail()
  session.guardListAction(action)
  assert.equal(vm.active, false)
  assert.equal(blocked.length, 2)
  session.showRow({ id: 1 })
  assert.equal(session.rowId, null)
  session.showRow({ id: 2 }, { detail: 1, view: { getSelection: () => ({ isCollapsed: false, containsNode: () => true }) } })
  assert.equal(session.rowId, null)
  session.showRow({ id: 2 })
  assert.equal(session.rowId, 2)
  assert.equal(session.showRow(null), true)
  assert.equal(session.rowId, null)
})

test('页级守卫保留待保存和失败长文；切走隐藏干净弹层，挂起的列表回包不移除草稿', async () => {
  const hooks = {}
  const warnings = []
  const fresh = component('OrderListCell.vue', {
    reactive: Vue.reactive,
    onActivated: (fn) => { hooks.activate = fn },
    onDeactivated: (fn) => { hooks.deactivate = fn },
    ElMessage: { warning: (message) => warnings.push(message) },
  })
  const detailSession = fresh.detailHook()
  const first = Promise.withResolvers()
  const submissions = []
  const { vm, render, events } = preview({
    detail: 'auto', detailSession, modelValue: '旧值\n第二行',
    saveDetail: (value) => {
      submissions.push(value)
      return submissions.length === 1 ? first.promise : true
    },
  })
  assert.notEqual(render().children[2].type.name, 'ElDialog')
  vm.openDetail()
  vm.draft = '待保存\n第二行'
  assert.equal(detailSession.canLeave(), false)
  assert.equal(warnings.length, 1)

  let applied = false
  const received = detailSession.afterDetail({ items: [] }).then(() => { applied = true })
  const saving = vm.submitDetail()
  vm.closeDetail()
  assert.equal(vm.active, true)
  assert.equal(vm.detailSaving, true)
  await Promise.resolve()
  assert.equal(applied, false)
  first.resolve(false)
  await saving
  assert.equal(vm.draft, '待保存\n第二行')
  assert.equal(vm.detailSaving, false)
  assert.equal(detailSession.canLeave(), false)
  assert.equal(applied, false)

  // 缓存页被暂时隐藏时，弹层不留在别页，回来仍可重试。
  hooks.deactivate()
  assert.notEqual(render().children[2].type.name, 'ElDialog')
  hooks.activate()
  assert.equal(render().children[2].type.name, 'ElDialog')
  await vm.submitDetail()
  await received
  assert.deepEqual(submissions, ['待保存\n第二行', '待保存\n第二行'])
  assert.deepEqual(events, [])
  assert.equal(detailSession.canLeave(), true)
  vm.openDetail()
  hooks.deactivate()
  hooks.activate()
  assert.equal(vm.active, false)
})

test('按需详情 detail="auto"：短名称单击内联编辑无按钮，长值或换行显示详情弹窗', () => {
  const shortEdit = edit({ detail: 'auto', modelValue: 'CHO-K1' })
  assert.equal(shortEdit.editor.type.name, 'ElInput')
  shortEdit.input('CHO-S')
  shortEdit.key('Enter', { isComposing: false, keyCode: 13 })
  assert.deepEqual(shortEdit.events, [['update:modelValue', 'CHO-S'], ['commit']])

  const shortReadonly = preview({ detail: 'auto', editable: false, modelValue: 'Trastuzumab' })
  assert.equal(shortReadonly.render().type, 'span')

  for (const value of ['pCDNA3.4-Human-HER2-ECD-His-Avi', '细胞部A管\n蛋白部B管']) {
    for (const editable of [false, true]) {
      const longView = preview({ detail: 'auto', editable, modelValue: value })
      const box = longView.render()
      assert.equal(box.props.class, 'cell-detail')
      assert.equal(box.children[1].type.name, 'ElButton')
      box.children[1].props.onClick()
      const dialog = longView.render().children[2]
      assert.equal(dialog.type.name, 'ElDialog')
      const body = dialog.children.default()[0]
      assert.equal(editable ? body.type.name : body.type, editable ? 'ElInput' : 'div')
    }
  }
})

test('日期输入失焦时等待日期控件同步有效值', async () => {
  const view = edit({ date: true, modelValue: '' })
  view.editor.props.onBlur()
  view.input('2026-01-02')
  await Vue.nextTick()
  view.editor.props.onChange()
  assert.deepEqual(view.events, [['update:modelValue', '2026-01-02'], ['commit']])
})

for (const [name, props] of [['ElSelect', { options: ['普通', '加急'] }], ['ElDatePicker', { date: true }]]) {
  test(`${name} 清空、关闭、失焦合并为一次提交；Esc 放弃`, async () => {
    for (const cancel of [false, true]) {
      const view = edit(props)
      assert.equal(view.editor.type.name, name)
      view.input(undefined)
      if (cancel) view.key('Escape')
      view.editor.props.onChange()
      view.editor.props.onVisibleChange(false)
      view.editor.props.onBlur()
      await Vue.nextTick()
      assert.deepEqual(view.events, cancel ? [] : [['update:modelValue', ''], ['commit']])
    }
  })
}

for (const [page, save] of [
  ['groupB/GroupBList.vue', 'saveGroupBOrder'],
  ['referenceDrug/ReferenceDrugList.vue', 'saveReferenceDrug'],
]) {
  test(`${page} 保存失败不改变分页，连续翻页只执行最后一次`, async () => {
    const options = component(page)
    const loads = []
    let saved = false
    const vm = {
      ...options.data(), ...options.methods,
      listQuery: { page: 3, limit: 50 },
      detailSession: { canLeave: () => true },
      flushAllEdits: async () => saved,
      flushViewEdits: async () => saved,
      getList({ flushEditor }) { loads.push([this.listQuery.page, this.listQuery.limit, flushEditor]) },
    }
    await vm.changePage(1, 100)
    assert.deepEqual(vm.listQuery, { page: 3, limit: 50 })
    saved = true
    await Promise.all([vm.changePage(2), vm.changePage(4)])
    assert.deepEqual(loads, [[4, 50, false]])
  })

  test(`${page} 工作台与 Excel 只挂一张表，拖选不进抽屉，Excel 从详情进入`, async () => {
    const options = component(page)
    const row = { id: 1, status: '待开展' }
    const detailSession = { rowId: null, canLeave: () => true, guardListAction() {}, showRow(item) { this.rowId = item?.id ?? null; return true } }
    const vm = {
      ...options.data(), list: [row], listQuery: {}, detailSession, headerMenuStates: {},
      viewMode: 'workbench', canEdit: true, canEditCells: true, canManage: true, canEditOrder: false, remarkMax: 1000,
      get isExcelMode() { return this.viewMode === 'excel' },
      flushAllEdits: async () => true, flushPendingSheetEdits: async () => true,
      openDrawer(item) { this.editingRow = item; this.editingId = item.id },
      workbenchRowClickIgnored: event => event?.ignored,
    }
    for (const [key, method] of Object.entries(options.methods)) vm[key] = method.bind(vm)
    for (const [key, get] of Object.entries(options.computed)) {
      if (!(key in vm) && !['userInfo', 'canEditOrder'].includes(key)) Object.defineProperty(vm, key, { get })
    }
    function table() {
      const panel = options.render(vm, []).children.find(node => node.type.name === 'WorkbenchTableCard')
      const tables = panel.children.default().find(node => node.type === 'div').children
        .filter(node => ['WorkbenchDataTable', 'WorkbenchSheet'].includes(node.type.name))
      assert.equal(tables.length, 1)
      return tables[0]
    }
    const light = table()
    assert.equal(light.type.name, 'WorkbenchDataTable')
    await light.props.onRowClick(row, {}, { ignored: true })
    if (page.includes('referenceDrug')) await light.props.onRowClick(row, { type: 'selection' })
    assert.equal(detailSession.rowId, null)
    vm.viewMode = 'excel'
    const grid = table()
    assert.equal(grid.type.name, 'WorkbenchSheet')
    assert.equal(grid.props.onRowClick, undefined)
    const [actions] = grid.children.actions({ row })
    await actions.children[0].props.onClick({ stopPropagation() {} })
    assert.equal(vm.editingRow, row)
  })

  // B 组改用抽屉副本和逐行保存队列，失败、重试及终态锁在 groupBInteraction 中验证。
  if (page.includes('groupB')) continue

  test(`${page} 保存失败回到原值，保留其他字段`, async () => {
    const calls = []
    const options = component(page, {
      [save]: async (payload) => { calls.push({ ...payload }); throw new Error('模拟保存失败') },
      notifyApiError() {},
    })
    const vm = {
      ...options.data(), ...options.methods, listQuery: {}, canEditCells: true,
      list: [{ id: 1, project_level: '普通', remark: '原备注' }],
    }
    vm.onPageLoaded({})
    const row = vm.list[0]
    row.project_level = '加急'
    await vm.commitCell(row, 'project_level')
    assert.deepEqual(structuredClone(calls), [{ id: 1, project_level: '加急', _expected: { project_level: '普通' } }])
    assert.equal(row.project_level, '普通')
    assert.equal(row.remark, '原备注')
  })

  test(`${page} 长文草稿不先写回列表，保存失败可重试`, async () => {
    const calls = []
    let refreshes = 0
    const options = component(page, {
      [save]: async (payload) => {
        calls.push({ ...payload })
        if (calls.length === 1) throw Error('模拟保存失败')
        return payload
      },
      notifyApiError() {},
    })
    const vm = {
      ...options.data(), ...options.methods, listQuery: {}, canEditRemark: true, canManage: true,
      list: [{ id: 1, remark: '原备注' }],
      refreshAfterSave() { refreshes++ },
    }
    vm.onPageLoaded({})
    const row = vm.list[0]
    assert.equal(await vm.commitCell(row, 'remark', ''), false)
    assert.equal(row.remark, '原备注')
    assert.equal(await vm.commitCell(row, 'remark', ''), true)
    assert.equal(row.remark, '')
    assert.equal(refreshes, 1)
    assert.deepEqual(structuredClone(calls), Array(2).fill({ id: 1, remark: '', _expected: { remark: '原备注' } }))
  })
}
