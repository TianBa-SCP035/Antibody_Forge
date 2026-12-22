import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileFunction } from 'node:vm'

import { computed, h, reactive, ref } from 'vue'
import { babelParse, compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { clipboardCell, readClipboardGrid } from '#/components/workbench/clipboardGrid'

const filename = 'LibraryInfoUploadDialog.vue'
const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
assert.deepEqual(errors, [])
const { content, bindings } = compileScript(descriptor, { id: filename, genDefaultAs: 'page' })
const source = descriptor.template.content
assert.deepEqual(compileTemplate({ filename, source, id: filename, compilerOptions: { bindingMetadata: bindings } }).errors, [])
const nodes = babelParse(content, { sourceType: 'module' }).program.body
const imports = nodes.filter((node) => node.type === 'ImportDeclaration').flatMap((node) => node.specifiers.map((item) => item.local.name))
const body = nodes.filter((node) => node.type !== 'ImportDeclaration').map((node) => content.slice(node.start, node.end))
const make = compileFunction(`${body.join('\n')}\nreturn page`, imports)

function dialog(api = {}) {
  const calls = []
  const warnings = []
  const mocks = {
    computed,
    h,
    ref,
    onBeforeUnmount() {},
    ElButton: {},
    ElDialog: {},
    ElMessage: {
      warning(message) { warnings.push(message) },
      success(message) { calls.push(['success', message]) },
    },
    ElMessageBox: { alert: async () => {} },
    notifyApiError(error) { calls.push(['error', error]) },
    uploadLibraryOrderInfo: async (payload) => {
      calls.push(['upload', payload])
      return { updated: payload.items.length }
    },
    clipboardCell,
    readClipboardGrid,
    ...api,
  }
  const page = make(...imports.map((name) => mocks[name] ?? {}))
  const props = reactive({ modelValue: true })
  const vm = page.setup(props, { expose() {}, emit: (...args) => calls.push(args) })
  vm.reset()
  return { vm, source, calls, warnings, props }
}

function clipboard(text) {
  return {
    clipboardData: {
      getData(type) { return type === 'text/plain' ? text : '' },
    },
    preventDefault() { this.prevented = true },
    prevented: false,
  }
}

test('批量上传信息表能划选、复制、粘贴和拖拽填充，主列表规则不写进这张表', () => {
  const { source } = dialog()
  assert.match(source, /@copy="onCopy"/)
  assert.match(source, /@paste="onPaste"/)
  assert.match(source, /class="info-fill-handle"/)
  assert.match(source, /data-info-row/)
  assert.match(source, /选中一片格子可以整批复制粘贴/)
  const list = readFileSync(new URL('LibraryConstructionList.vue', import.meta.url), 'utf8')
  assert.match(list, /function libraryCodeSeries\(seed, count\)/)
  assert.match(list, /class="library-code-fill-handle"/)
})

test('选中一片格子能整批复制，不限整列', () => {
  const { vm } = dialog()
  vm.draft.value[0].target_name = 'TSPAN8'
  vm.draft.value[0].library_code = 'C098'
  vm.draft.value[0].rna_location = 'A1'
  vm.draft.value[1].target_name = 'HER3'
  vm.draft.value[1].library_code = 'C099'
  vm.draft.value[1].rna_location = 'A2'
  vm.range.value = { r1: 0, c1: 0, r2: 1, c2: 2 }
  assert.equal(vm.selectionTsv(), 'TSPAN8\tC098\tA1\nHER3\tC099\tA2')
  const event = clipboard('')
  event.clipboardData.setData = (type, value) => { event.copied = value }
  vm.onCopy(event)
  assert.equal(event.prevented, true)
  assert.equal(event.copied, 'TSPAN8\tC098\tA1\nHER3\tC099\tA2')
})

test('从 Excel 贴一片或一列，按选中起点落格，带表头时去掉表头', () => {
  const { vm } = dialog()
  vm.range.value = { r1: 1, c1: 1, r2: 1, c2: 1 }
  vm.active.value = { r: 1, c: 1 }
  const block = clipboard('C098\t盒1\nC099\t盒2')
  vm.onPaste(block)
  assert.equal(block.prevented, true)
  assert.equal(vm.draft.value[1].library_code, 'C098')
  assert.equal(vm.draft.value[1].rna_location, '盒1')
  assert.equal(vm.draft.value[2].library_code, 'C099')
  assert.equal(vm.draft.value[2].rna_location, '盒2')
  assert.equal(vm.draft.value[0].library_code, '')

  vm.reset()
  vm.range.value = { r1: 0, c1: 0, r2: 0, c2: 0 }
  const headed = clipboard('靶点\t建库编号\nTSPAN8\tC100')
  vm.onPaste(headed)
  assert.equal(vm.draft.value[0].target_name, 'TSPAN8')
  assert.equal(vm.draft.value[0].library_code, 'C100')
  assert.equal(vm.draft.value[1].target_name, '')
})

test('往下拖：建库编号按末尾数字加，其它列原样填，没有数字就提示', () => {
  const { vm, warnings } = dialog()
  vm.draft.value[0].library_code = 'C098'
  vm.draft.value[0].rna_location = '盒1'
  vm.range.value = { r1: 0, c1: 1, r2: 0, c2: 2 }
  vm.applyFill(2)
  assert.equal(vm.draft.value[1].library_code, 'C099')
  assert.equal(vm.draft.value[2].library_code, 'C100')
  assert.equal(vm.draft.value[1].rna_location, '盒1')
  assert.equal(vm.draft.value[2].rna_location, '盒1')
  assert.deepEqual(warnings, [])

  vm.reset()
  vm.draft.value[0].library_code = 'ABC'
  vm.draft.value[0].rna_location = '盒1'
  vm.range.value = { r1: 0, c1: 1, r2: 0, c2: 2 }
  vm.applyFill(2)
  assert.equal(vm.draft.value[1].library_code, '')
  assert.equal(vm.draft.value[1].rna_location, '')
  assert.deepEqual(warnings, ['建库编号末尾要有数字才能填充'])

  vm.reset()
  vm.draft.value[0].target_name = 'TSPAN8'
  vm.range.value = { r1: 0, c1: 0, r2: 0, c2: 0 }
  vm.applyFill(2)
  assert.equal(vm.draft.value[1].target_name, 'TSPAN8')
  assert.equal(vm.draft.value[2].target_name, 'TSPAN8')
})

test('点确认才提交已填行，空行跳过', async () => {
  const { vm, calls } = dialog()
  vm.draft.value[0].target_name = 'TSPAN8'
  vm.draft.value[0].library_code = 'C098'
  vm.draft.value[2].rna_location = '盒1'
  await vm.onConfirm()
  const uploaded = calls.find((item) => item[0] === 'upload')
  assert.equal(uploaded[1].items.length, 2)
  assert.equal(uploaded[1].items[0].row, 1)
  assert.equal(uploaded[1].items[0].library_code, 'C098')
  assert.equal(uploaded[1].items[1].row, 3)
  assert.equal(uploaded[1].items[1].rna_location, '盒1')
})
