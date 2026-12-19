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
    const data = { editingRow: row, cellLineSaving: false, canEditField: (r, k) => r.id === row.id && k === field && canEdit }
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
  const computed = options(buttons, 'computed', ['dateText', 'hasFile', 'weatherTitle'])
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
    assert.equal(manage({ canAffinityEdit: true }), group.manage === 'affinity' || group.manage === 'shared')
    assert.equal(manage({ canFlowEdit: true }), group.manage === 'flow' || group.manage === 'shared')
    const view = await render(source, { ...data, canManage: manage() }, { computed, methods })
    assert.match(view, /<button[^>]* disabled[^>]*>无文件<\/button>/)
    assert.match(view, /<button[^>]*flow-weather[^>]* disabled/)
    assert.match(view, /aria-label="当前仅可查看"/)
    assert.match(view, /2026-12-01/)
    for (const { kind } of group.slots) {
      const row = { [`${kind}_file`]: { id: 1 } }
      const existing = await render(source, { ...data, row, canManage: false }, { computed, methods })
      assert.match(existing, /<button(?:(?! disabled)[^>])*?>查看<\/button>/)
    }
    const canManage = manage({ canFullEdit: true })
    const edit = await render(source, { ...data, canManage, canChangeWeather: true }, { computed, methods })
    assert.match(edit, /<button(?:(?! disabled)[^>])*?>待上传<\/button>/)
    assert.match(edit, /aria-label="重新检测"/)
  }
})

test('只读附件弹窗保留预览和下载，不展示上传或删除', async () => {
  const dialog = sfc('./synthesis/SynthesisResultDialog.vue')
  const file = { id: 1, file_kind: 'affinity_small', original_name: '旧附件.txt' }
  const group = RESULT_GROUPS.find((entry) => entry.key === 'protein_affinity')
  const methods = options(dialog, 'methods', ['filesOf'], { slotShownKinds })
  const html = await render(dialog.template.content, {
    slots: group.slots, files: [file], previewFile: file, canManage: false, modelValue: true,
    headline: '', row: { id: 1 }, title: group.label, loading: false, bulkDrop: false,
  }, { methods: { ...methods, previewUrl: () => '/local-preview', onDirectory() {}, open() {} } })
  assert.match(html, /旧附件\.txt/)
  assert.match(html, /file-preview/)
  assert.match(html, /下载/)
  assert.doesNotMatch(html, /上传文件|拖拽或点击上传|删除/)
})

test('附件切单、同单重开时旧请求和旧删除确认不得改写新详情', async () => {
  const dialog = sfc('./synthesis/SynthesisResultDialog.vue')
  const pending = Promise.withResolvers()
  const second = Promise.withResolvers()
  const confirm = Promise.withResolvers()
  const applied = []
  const vm = {
    row: { id: 1 }, modelValue: true, viewSeq: 0, canManage: true,
    $emit: (_event, data) => applied.push(data.files),
    ...options(dialog, 'methods', ['open', 'remove', 'applyFiles', 'resetBulkDrop'], {
      listSynthesisFiles: (id) => id === 1 ? pending.promise : second.promise,
      ElMessageBox: { confirm: () => confirm.promise },
      deleteSynthesisFile: () => assert.fail('已切单，不能继续删除'),
      notifyApiError: (error) => { throw error },
    }),
  }
  Object.defineProperty(vm, 'visibleId', { get: options(dialog, 'computed', ['visibleId']).visibleId })
  const firstOpen = vm.open()
  vm.row = { id: 2 }
  const secondOpen = vm.open()
  pending.resolve([{ id: 12 }])
  await firstOpen
  assert.equal(vm.loading, true)
  assert.equal(vm.files.length, 0)
  second.resolve([{ id: 21 }])
  await secondOpen
  assert.deepEqual(applied, [[{ id: 21 }]])
  const remove = vm.remove({ id: 21, original_name: '演示.txt' })
  await vm.open()
  confirm.resolve()
  await remove
  assert.equal(vm.files[0].id, 21)
})

test('发现工作台和 Excel 共用板号原文与查看入口，迟到的多选查询不盖住最后选中的单', async () => {
  assert.equal(workbench.template.content.match(/<DiscoveryPlateCell :value="row.plate_nos" @view="openPlateOrders\(row\)"/g)?.length, 2)
  const pending = Promise.withResolvers()
  const vm = {
    ...options(workbench, 'methods', ['openPlateOrders', 'openDetectionDetail'], {
      plateViewKeys: (value) => [value],
      fetchDiscoveryPlateDetections: ([value]) => value === '旧' ? pending.promise : { items: [{ id: 3 }] },
    }),
  }
  const previous = vm.openPlateOrders({ plate_nos: '旧' })
  await vm.openPlateOrders({ plate_nos: '新' })
  pending.resolve({ items: [{ id: 1 }, { id: 2 }] })
  await previous
  assert.equal(vm.detectionOrderId, 3)
  assert.equal(vm.detectionDetailVisible, true)
  assert.ok(!vm.plateChoiceVisible)
})

test('导入预览切换记录后作废，无法向新记录确认旧选择', async () => {
  const dialog = sfc('./workbench/DiscoveryCellBankDialog.vue')
  const pending = Promise.withResolvers()
  const vm = {
    ...options(dialog, 'methods', ['onImportFile', 'confirmImport'], {
      previewDiscoveryCellBank: () => pending.promise,
      importDiscoveryCellBank: () => assert.fail('不能把来源不一致的行写入当前记录'),
      notifyApiError: (error) => { throw error },
    }),
    modelValue: true, canEdit: true, row: { id: 1 }, requestSeq: 1, previewVisible: false,
  }
  const reading = vm.onImportFile({ target: { files: [{}] } })
  vm.row.id = 2
  pending.resolve({ rows: [{ index: 1 }] })
  await reading
  assert.equal(vm.previewVisible, false)
  Object.assign(vm, { previewVisible: true, previewOwner: 1, pendingFile: {}, previewSelected: [{ index: 1 }] })
  await vm.confirmImport()
  assert.ok(!vm.confirming)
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
