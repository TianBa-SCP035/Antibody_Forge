import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { defineComponent, h } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'

test('行内日期只读时显示文本，保留原因和行点击；可编辑时才有日期入口', () => {
  const filename = 'WorkbenchDataTable.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const init = scriptAst.find((node) => node.declaration?.declarations?.[0]?.id.name === 'WorkbenchInlineDatePicker')
    .declaration.declarations[0].init
  const picker = runInNewContext(descriptor.script.content.slice(init.start, init.end), { defineComponent, h, ElIcon: {} })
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
