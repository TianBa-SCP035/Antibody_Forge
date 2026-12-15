import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

// 用 Vue 编译真实模板，隔离 UI 库、用户状态和请求。
function component(filename, stubs = {}) {
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const { descriptor } = parse(source, { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const bindings = imports.flatMap((node) => node.specifiers.map((item) => [item.local.name, {}]))
  const script = descriptor.script.content.slice(imports.at(-1).end)
  const options = runInNewContext(`${script.replace('export default', 'const page =')}\npage`, {
    ...Object.fromEntries(bindings), orderListHeaders: () => ({}), ...stubs,
  })
  const { code, errors } = compileTemplate({
    source: descriptor.template.content, filename, id: filename, compilerOptions: { mode: 'function' },
  })
  assert.deepEqual(errors, [])
  options.render = runInNewContext(`(function () { ${code} })()`, {
    Vue: { ...Vue, resolveComponent: (name) => ({ name }) },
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

test('文本回车后失焦只保存一次；未改动和 Esc 不回写', () => {
  const view = edit({ modelValue: '' })
  assert.equal(view.editor.type.name, 'ElInput')
  view.input('新值')
  view.key('Enter', { isComposing: true })
  assert.deepEqual(view.events, [])
  view.key('Enter')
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

test('多行保留 Shift+Enter，离开后提交完整内容', () => {
  const view = edit({ multiline: true })
  view.key('Enter', { shiftKey: true })
  assert.equal(view.vm.active, true)
  view.input('甲\n乙')
  view.editor.props.onBlur()
  assert.deepEqual(view.events, [['update:modelValue', '甲\n乙'], ['commit']])
})

test('长文本只在详情明确保存，关闭、只读和已刷新内容不能回写', () => {
  for (const editable of [false, true]) {
    const { vm, render, events } = preview({ detail: true, editable, modelValue: '甲\n乙' })
    render().children[1].props.onClick()
    const dialog = render().children[2]
    assert.equal(dialog.type.name, 'ElDialog')
    const input = dialog.children.default()[0]
    assert.equal(input.props.readonly, !editable)
    assert.equal(input.props.modelValue, '甲\n乙')
    assert.equal(input.props.onBlur, undefined)
    input.props['onUpdate:modelValue']('草稿')
    dialog.props.onClose()
    assert.deepEqual(events, [])
    vm.openDetail()
    vm.draft = '确认'
    vm.finish()
    assert.deepEqual(events, editable ? [['update:modelValue', '确认'], ['commit']] : [])
  }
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
    assert.deepEqual(calls, [{ id: 1, project_level: '加急' }])
    assert.equal(row.project_level, '普通')
    assert.equal(row.remark, '原备注')
  })
}
