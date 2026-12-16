import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'

test('行内日期只读时显示文本，保留原因和行点击；可编辑时才有日期入口', () => {
  const filename = 'WorkbenchDataTable.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const init = scriptAst.find((node) => node.declaration?.declarations?.[0]?.id.name === 'WorkbenchInlineDatePicker')
    .declaration.declarations[0].init
  const picker = runInNewContext(descriptor.script.content.slice(init.start, init.end), { defineComponent: Vue.defineComponent, h: Vue.h, ElIcon: {} })
  const vm = { ...picker.methods, modelValue: '2026-12-14', disabled: true, active: true, title: '只读' }
  const date = picker.render.call(vm)
  assert.equal(date.type, 'span')
  assert.equal(date.children, vm.modelValue)
  assert.equal(date.props.title, '只读')
  assert.equal(date.props.onClick, undefined)
  assert.equal(picker.render.call({ ...vm, modelValue: '' }).children, '—')
  const trigger = picker.render.call({ ...vm, disabled: false, active: false })
  assert.equal(trigger.props.role, 'button')
  assert.equal(trigger.props.onClick, vm.open)
  assert.equal(trigger.props.tabindex, 0)
})

test('受保护列恢复窄缓存和连续拖窄都保留下限，不改变普通列和操作列', () => {
  const filename = 'WorkbenchDataTable.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const options = scriptAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
  const methods = options.find(node => node.key.name === 'methods').value
  const date = { key: 'date', minWidth: 204, enforceMinWidth: true }
  const saved = []
  const vm = {
    ...runInNewContext(`(${descriptor.script.content.slice(methods.start, methods.end)})`, { columnTextClass() {} }),
    columns: [date], columnWidths: { date: 72, name: 60, actions: 50 }, anchoredKeys: new Set(),
    columnOrder: () => ({ saveWidth: (key, width) => saved.push([key, width]) }),
  }
  assert.equal(vm.columnWidth(date), 204)
  assert.equal(vm.columnWidth({ key: 'name', minWidth: 120 }), 60)
  assert.equal(vm.columnWidth({ key: 'actions', width: 288 }), 288)
  for (const width of [72, 48, 255]) {
    const column = { columnKey: 'date', width, realWidth: width }
    vm.onHeaderDragEnd(width, 204, column)
    assert.equal(column.width, Math.max(width, 204))
    assert.equal(column.realWidth, column.width)
    assert.equal(vm.columnWidth(date), column.width)
  }
  assert.deepEqual(saved, [['date', 204], ['date', 204], ['date', 255]])
})

test('Excel 窄屏保留勾选和操作列并解除固定，加宽恢复；日期窄缓存不能裁掉按钮', () => {
  const filename = 'WorkbenchSheet.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const { content } = compileScript(descriptor, { id: filename, inlineTemplate: true, genDefaultAs: 'sheet' })
  const host = {
    sheetCheckbox: true, sheetColumns: [{ key: 'date', width: 204, enforceMinWidth: true }],
    sheetColumnWidth: () => 72, sheetColumnTitle: col => col.key, isSheetCustomColumn: () => false,
    isSheetChoiceColumn: () => false, sheetEditRender() {}, sheetFormatter() {},
  }
  let resize
  const sheet = runInNewContext(`${content.replace(/^import .*$/gm, '')}; sheet`, {
    ...Object.fromEntries(Object.entries(Vue).map(([name, value]) => [`_${name}`, value])),
    ref: Vue.ref, inject: () => host, useSlots: () => ({}), onMounted() {}, onBeforeUnmount() {},
    useResizeObserver: (_, handler) => { resize = handler },
    VxeTable: {}, VxeColumn: {}, _resolveDirective() {}, _withDirectives: node => node,
    _renderSlot: (_, name, props, fallback) => fallback?.(),
  })
  const render = sheet.setup({ actionsWidth: 288, size: 'small' })
  for (const width of [800, 480, 300, 481]) {
    resize([{ contentRect: { width } }])
    const root = render({ $slots: { actions() {} }, $attrs: {} }, [])
    const table = root.children[0].children[0]
    const [[checkbox, columns], actions] = table.children.default()
    assert.equal(checkbox.props.fixed, width <= 480 ? undefined : 'left')
    assert.equal(actions.props.fixed, width <= 480 ? undefined : 'right')
    assert.equal(actions.props.width, 288)
    assert.equal(columns.children[0].children[0].props.width, 204)
  }
})
