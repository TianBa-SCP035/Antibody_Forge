import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

import { CELL_LINE_EDIT_FIELD_KEYS, RESULT_GROUPS, slotShownKinds } from './synthesis/synthesisColumns.js'

function sfc(path) {
  const { descriptor, errors } = parse(readFileSync(new URL(path, import.meta.url), 'utf8'), { filename: path })
  assert.deepEqual(errors, [])
  return descriptor
}

function options(sfc, name, keys, bindings) {
  const { scriptAst } = compileScript(sfc, { id: sfc.filename })
  const group = scriptAst.find((node) => node.type === 'ExportDefaultDeclaration')
    .declaration.properties.find((node) => node.key.name === name).value.properties
  const code = group.filter((node) => keys.includes(node.key.name))
    .map((node) => sfc.script.content.slice(node.start, node.end)).join(',')
  return runInNewContext(`({${code}})`, bindings)
}

function render(source, data, options = {}) {
  const { code, errors } = compileTemplate({
    source, filename: 'readOnlyUi.vue', id: 'readonly', compilerOptions: { mode: 'function' },
  })
  assert.deepEqual(errors, [])
  return renderToString(Vue.createSSRApp({
    data: () => data,
    ...options,
    render: new Function('Vue', code)(Vue),
    components: {
      ElDialog: { render() { return Vue.h('section', [this.$slots.default?.(), this.$slots.footer?.()]) } },
      ElInput: {
        props: { modelValue: String, readonly: Boolean, disabled: Boolean },
        render() { return Vue.h('textarea', { readonly: this.readonly, disabled: this.disabled }, this.modelValue) },
      },
      ElButton: { render() { return Vue.h('button', this.$slots.default?.()) } },
      ElIcon: { render() { return Vue.h('i') } },
      ElImage: { render() { return Vue.h('img') } },
      ElUpload: { render() { return Vue.h('div', this.$slots.default?.()) } },
      Cloudy: { render() { return Vue.h('i') } },
      Sunny: { render() { return Vue.h('i') } },
      FilePreviewer: { render() { return Vue.h('div', { class: 'file-preview' }) } },
    },
    directives: { loading: {} },
  }))
}

function topLevel(sfc, tag, model) {
  return sfc.template.ast.children.find((node) => node.tag).children.find((node) =>
    node.tag === tag && node.props.some((prop) => prop.name === 'model' && prop.exp?.content === model),
  )
}

const synthesis = sfc('./synthesis/SynthesisProgress.vue')
const workbench = sfc('./workbench/DiscoveryWorkbench.vue')

test('细胞系弹层按行和字段决定只读或可编辑，详情不拦查看', async () => {
  const methods = options(synthesis, 'methods', ['openCellLineDialog', 'drawerLockReason'], { CELL_LINE_EDIT_FIELD_KEYS })
  const computed = options(synthesis, 'computed', ['canEditCellLineDialog'])
  const dialog = topLevel(synthesis, 'el-dialog', 'cellLineVisible').loc.source
  const drawer = topLevel(synthesis, 'WorkbenchDrawer', 'drawerVisible')
  assert.equal(drawer.props.find((prop) => prop.arg?.content === 'disabled')?.exp.content, 'draftSaving')

  const row = { id: 1, transient_cell_line: '第一行\n第二行' }
  const field = 'transient_cell_line'
  for (const canEdit of [false, true]) {
    const data = { editingRow: row, canEditField: (r, k) => r.id === row.id && k === field && canEdit }
    methods.openCellLineDialog.call(data, row, field)
    assert.equal(data.cellLineVisible, true)
    assert.equal(methods.drawerLockReason.call(data, { key: field }), '')
    const html = await render(dialog, data, { computed, methods: { submitCellLineDialog() {} } })
    assert.equal(/<textarea[^>]* readonly/.test(html), !canEdit)
    assert.match(html, /第一行\n第二行/)
    assert.equal(html.includes('确定'), canEdit)
    assert.equal(html.includes('关闭'), !canEdit)
  }
})

test('附件按钮区分无文件、查看、上传，状态图标仍显示', async () => {
  const buttons = sfc('./synthesis/SynthesisResultButtons.vue')
  const computed = options(buttons, 'computed', ['dateText', 'hasFile'])
  const methods = options(buttons, 'methods', ['fileOf', 'onSplit', 'onToggle', 'onWeather'])
  const { canUploadGroup } = options(synthesis, 'methods', ['canUploadGroup'])
  const bindings = [...synthesis.template.content.matchAll(/<SynthesisResultButtons[\s\S]*?\/>/g)]
  assert.equal(bindings.length, 5)
  assert.ok(bindings.every(([tag]) => tag.includes(':can-manage="canUploadGroup(')))
  const source = buttons.template.content
  for (const group of RESULT_GROUPS.filter((entry) => entry.view)) {
    const data = { group, row: {}, withDate: true, date: '2026-12-01', weather: 'sun', canChangeWeather: false }
    const manage = (grants = {}) => canUploadGroup.call({
      canFullEdit: false, canAffinityEdit: false, canFlowEdit: false, ...grants,
    }, group)
    assert.equal(manage({ canAffinityEdit: true }), group.manage === 'affinity')
    assert.equal(manage({ canFlowEdit: true }), group.manage === 'flow')
    const view = await render(source, { ...data, canManage: manage() }, { computed, methods })
    assert.match(view, /<button[^>]* disabled[^>]*>无文件<\/button>/)
    assert.match(view, /<button[^>]*flow-weather[^>]* disabled/)
    assert.match(view, /2026-12-01/)
    for (const { kind } of group.slots) {
      const row = { [`${kind}_file`]: { id: 1 } }
      const existing = await render(source, { ...data, row, canManage: false }, { computed, methods })
      assert.match(existing, /<button(?:(?! disabled)[^>])*?>查看<\/button>/)
    }
    const canManage = manage({ canFullEdit: true })
    const edit = await render(source, { ...data, canManage, canChangeWeather: true }, { computed, methods })
    assert.match(edit, /<button(?:(?! disabled)[^>])*?>待上传<\/button>/)
  }
})

test('只读附件弹窗保留预览和下载，不展示上传或删除', async () => {
  const dialog = sfc('./synthesis/SynthesisResultDialog.vue')
  const file = { id: 1, file_kind: 'affinity_small', original_name: '旧附件.txt' }
  const group = RESULT_GROUPS.find((entry) => entry.key === 'protein_affinity')
  const methods = options(dialog, 'methods', ['filesOf'], { slotShownKinds })
  const html = await render(dialog.template.content, {
    slots: group.slots, files: [file], previewFile: file, canManage: false, modelValue: true,
    headline: '', row: { id: 1 }, title: group.label, loading: false,
  }, { methods: { ...methods, previewUrl: () => '/local-preview', onDirectory() {}, open() {} } })
  assert.match(html, /旧附件\.txt/)
  assert.match(html, /file-preview/)
  assert.match(html, /下载/)
  assert.doesNotMatch(html, /上传文件|删除/)
})

test('详情里的既往筛选按钮不被禁用，只读文本保留换行与图片', async () => {
  const drawer = topLevel(workbench, 'WorkbenchDrawer', 'drawerVisible')
  assert.ok(!drawer.props.some((prop) => prop.arg?.content === 'disabled' || prop.name === 'disabled'))
  const prior = sfc('./workbench/DiscoveryPriorScreeningCell.vue')
  for (const canEdit of [false, true]) {
    const html = await render(prior.template.content, {
      canEdit, open: true, text: '第一行\n第二行', draft: '第一行\n第二行',
      images: [{ file: 'image', name: '旧图片' }], thumbs: { image: 'blob:example' }, previewList: ['blob:example'],
    }, { methods: { previewIndex: () => 0, onOpen() {}, onClosed() {}, commitText() {}, upload() {} } })
    assert.match(html, /<button(?:(?! disabled)[^>])*class="prior-open"/)
    assert.match(html, /<textarea[^>]*>第一行\n第二行/)
    assert.equal(/<textarea[^>]* readonly/.test(html), !canEdit)
    assert.match(html, /<img[^>]*src="blob:example"/)
    assert.equal(html.includes('type="file"'), canEdit)
    assert.equal(html.includes('prior-remove'), canEdit)
  }
})
