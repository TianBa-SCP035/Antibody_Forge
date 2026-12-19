import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

import { RESULT_GROUPS, slotShownKinds } from './synthesisColumns.js'

const filename = 'SynthesisResultDialog.vue'
const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
assert.deepEqual(errors, [])
assert.deepEqual(compileTemplate({ source: descriptor.template.content, filename, id: filename }).errors, [])
const { scriptAst } = compileScript(descriptor, { id: filename })
const optionNodes = scriptAst.find((node) => node.type === 'ExportDefaultDeclaration').declaration.properties
const methodsSource = optionNodes.find((node) => node.key.name === 'methods').value.properties
  .filter((node) => node.type === 'ObjectMethod')
  .map((node) => descriptor.script.content.slice(node.start, node.end))
  .join(',')

function methods(api = {}) {
  return runInNewContext(`({${methodsSource}})`, {
    slotShownKinds,
    notifyApiError(error) { throw error },
    ElMessage: { warning() {} },
    ElMessageBox: { confirm: async () => {} },
    uploadSynthesisFile: async () => ({ files: [] }),
    ...api,
  })
}

function render(data, extraMethods = {}) {
  const { code, errors: templateErrors } = compileTemplate({
    source: descriptor.template.content, filename, id: filename, compilerOptions: { mode: 'function' },
  })
  assert.deepEqual(templateErrors, [])
  return renderToString(Vue.createSSRApp({
    data: () => data,
    methods: { filesOf: methods().filesOf, previewUrl: () => '/local-preview', ...extraMethods },
    render: new Function('Vue', code)(Vue),
    components: {
      ElDialog: { render() { return Vue.h('section', this.$slots.default?.()) } },
      ElButton: { render() { return Vue.h('button', this.$slots.default?.()) } },
      ElIcon: { render() { return Vue.h('i', this.$slots.default?.()) } },
      ElUpload: { render() { return Vue.h('div', this.$slots.default?.()) } },
      UploadFilled: { render() { return Vue.h('i') } },
      FilePreviewer: { render() { return Vue.h('div', { class: 'file-preview' }) } },
    },
    directives: { loading: {} },
  }))
}

const bulk = RESULT_GROUPS.find((item) => item.key === 'protein_affinity')
const func = RESULT_GROUPS.find((item) => item.key === 'func_exp')

test('蛋白亲和力大小表可拖拽或点击上传，功能实验仍是上传文件按钮', async () => {
  const template = descriptor.template.content
  const styles = descriptor.styles.map((item) => item.content).join('\n')
  assert.match(template, /entry\.kind === 'affinity_bulk'/)
  assert.match(template, /拖拽或点击上传/)
  assert.match(template, /格式不限，多份都留着/)
  assert.match(template, /上传文件/)
  assert.match(template, /上传文件夹/)
  assert.match(template, /v-if="canManage && entry.kind !== 'affinity_bulk'"/)
  assert.match(styles, /\.synthesis-result-drop-wrap\.is-empty \{[\s\S]*?justify-content: center/)
  assert.match(styles, /\.synthesis-result-drop strong \{[\s\S]*?font-size: 18px/)
  assert.match(styles, /\.synthesis-result-drop span \{[\s\S]*?font-size: 14px/)
  assert.match(styles, /\.synthesis-result-drop-icon \{[\s\S]*?font-size: 28px/)
  assert.equal(bulk.slots[0].accept, '')
  assert.equal(bulk.slots[0].hint, '格式不限。再传一份会一起留着，不覆盖旧文件。')

  const emptyBulk = await render({
    modelValue: true, title: bulk.label, slots: bulk.slots, canManage: true, bulkDrop: true,
    row: { id: 1 }, files: [], previewFile: null, headline: '', loading: false,
    uploading: false, removing: false, dropOver: false,
  })
  assert.match(emptyBulk, /拖拽或点击上传/)
  assert.match(emptyBulk, /格式不限，多份都留着/)
  assert.match(emptyBulk, /synthesis-result-drop-wrap is-empty/)
  assert.doesNotMatch(emptyBulk, /上传文件/)

  const withFile = await render({
    modelValue: true, title: bulk.label, slots: bulk.slots, canManage: true, bulkDrop: true,
    row: { id: 1 }, previewFile: null, headline: '', loading: false,
    uploading: false, removing: false, dropOver: false,
    files: [{ id: 9, file_kind: 'affinity_bulk', original_name: '大小表.xlsx' }],
  })
  assert.match(withFile, /大小表\.xlsx/)
  assert.match(withFile, /下载/)
  assert.match(withFile, /删除/)
  assert.match(withFile, /拖拽或点击上传/)
  assert.doesNotMatch(withFile, /synthesis-result-drop-wrap is-empty/)

  const funcHtml = await render({
    modelValue: true, title: func.label, slots: func.slots, canManage: true, bulkDrop: false,
    row: { id: 1 }, files: [], previewFile: null, headline: '', loading: false,
    uploading: false, removing: false, dropOver: false,
  })
  assert.match(funcHtml, /上传文件/)
  assert.match(funcHtml, /上传文件夹/)
  assert.doesNotMatch(funcHtml, /拖拽或点击上传/)
})

test('大小表点框选文件和拖入多份都按 affinity_bulk 另传，不覆盖旧文件', async () => {
  const uploaded = []
  const clicks = { bulk: 0 }
  const api = methods({
    uploadSynthesisFile: async (_id, file, kind) => {
      uploaded.push({ name: file.name, kind })
      return {
        files: [
          { id: 1, file_kind: 'affinity_small', original_name: '旧小表.txt' },
          ...uploaded.map((item, index) => ({ id: index + 2, file_kind: item.kind, original_name: item.name })),
        ],
      }
    },
  })
  const vm = {
    ...api,
    canManage: true,
    loading: false,
    removing: false,
    uploading: false,
    pendingUploads: 0,
    viewSeq: 1,
    row: { id: 7 },
    slots: bulk.slots,
    files: [{ id: 1, file_kind: 'affinity_small', original_name: '旧小表.txt' }],
    previewFile: null,
    bulkKind: '',
    dropOver: false,
    dropDepth: 0,
    uploadChain: Promise.resolve(),
    $emit() {},
    $refs: { bulkInput: { value: 'old', click() { clicks.bulk += 1 } } },
  }
  vm.pickBulkFile('affinity_bulk')
  assert.equal(clicks.bulk, 1)
  assert.equal(vm.$refs.bulkInput.value, '')
  vm.onBulkPicked({ target: { files: [{ name: '新表.csv', size: 4 }], value: 'picked' } })
  await vm.uploadChain
  vm.onBulkDrop({
    dataTransfer: { files: [{ name: '附图.png', size: 8 }, { name: '说明.pdf', size: 9 }] },
  }, bulk.slots[0])
  await vm.uploadChain
  assert.deepEqual(uploaded, [
    { name: '新表.csv', kind: 'affinity_bulk' },
    { name: '附图.png', kind: 'affinity_bulk' },
    { name: '说明.pdf', kind: 'affinity_bulk' },
  ])
  assert.equal(vm.files[0].original_name, '旧小表.txt')
  assert.equal(vm.files.length, 4)
})
