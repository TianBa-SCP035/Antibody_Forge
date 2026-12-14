import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { compile, createSSRApp, h } from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

function templateOf(filename) {
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const { descriptor, errors } = parse(source, { filename })
  assert.deepEqual(errors, [])
  compileScript(descriptor, { id: filename })
  const template = descriptor.template.content
  assert.deepEqual(compileTemplate({ filename, id: filename, source: template }).errors, [])
  return template
}

test('工作台和 Excel 独立渲染，与抽屉共用操作组', () => {
  const template = templateOf('SerumWorkbench.vue')
  assert.match(template, /<WorkbenchDataTable\s+v-if="viewMode === 'workbench'"/)
  assert.match(template, /<WorkbenchSheet v-else/)
  for (const tag of ['WorkbenchDataTable', 'WorkbenchSheet', 'WorkbenchDrawer']) {
    const slot = template.slice(template.indexOf(`<${tag}`), template.indexOf(`</${tag}>`))
    assert.match(slot, /<WorkbenchRowActions\s/)
  }
})

test('两种行状态均只有第一个操作为主色，只有删除使用危险色', async () => {
  const render = compile(templateOf('WorkbenchRowActions.vue'))
  for (const locked of [false, true]) {
    const buttons = []
    const app = createSSRApp({
      render,
      data: () => ({
        row: { aligned_locked: locked }, canCopy: true, canUnlist: true, canDelete: true,
        Bottom: {}, CopyDocument: {}, Delete: {}, Document: {}, ViewIcon: {}, onDetailContextMenu() {},
      }),
      components: {
        WorkbenchRowActionGroup: (_, { slots }) => h('div', slots.default()),
        ElButton: (props, { slots }) => {
          buttons.push([slots.default()[0].children.trim(), props.type || 'default'])
          return h('button')
        },
      },
    })
    await renderToString(app)
    assert.deepEqual(buttons, [
      [locked ? '详情' : '方案', 'primary'],
      ['复制', 'default'],
      locked ? ['下架', 'default'] : ['删除', 'danger'],
    ])
  }
})
