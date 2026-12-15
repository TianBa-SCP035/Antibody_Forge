import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileFunction } from 'node:vm'

import { computed, reactive, ref } from 'vue'
import { babelParse, compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { createLatestRequest } from '#/utils/latestRequest'

function dialog(filename) {
  const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  assert.deepEqual(errors, [])
  const { content, bindings } = compileScript(descriptor, { id: filename, genDefaultAs: 'page' })
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ filename, source, id: filename, compilerOptions: { bindingMetadata: bindings } }).errors, [])
  const nodes = babelParse(content, { sourceType: 'module' }).program.body
  const imports = nodes.filter(node => node.type === 'ImportDeclaration').flatMap(node => node.specifiers.map(s => s.local.name))
  const body = nodes.filter(node => node.type !== 'ImportDeclaration').map(node => content.slice(node.start, node.end))
  const make = compileFunction(`${body.join('\n')}\nreturn page`, imports)
  return (api = {}) => {
    const calls = []
    const mocks = {
      computed, ref, createLatestRequest, onBeforeUnmount() {},
      PRIMER_PLATE_SLOTS: { test: [{ field: 'label' }] },
      fetchPrimerPlates: async () => ({ items: [{ id: 1 }] }),
      fetchPrimerPlate: async id => ({ id, wells: [] }),
      loadPrimerCatalog: async () => [],
      notifyApiError: error => calls.push(error),
      ...api,
    }
    const page = make(...imports.map(name => mocks[name] ?? {}))
    const props = reactive({ modelValue: true, canEdit: true, rows: [{ id: 1 }], buildType: 'test' })
    const vm = page.setup(props, { expose() {}, emit: (...args) => calls.push(args) })
    const open = () => {
      props.modelValue = true
      return vm[source.match(/@open="(\w+)"/)[1]]()
    }
    const close = () => {
      props.modelValue = false
      vm[source.match(/@close="(\w+)"/)[1]]()
    }
    return { vm, source, open, close, calls }
  }
}

const picker = dialog('LibraryPrimerPlateDialog.vue')
const catalog = dialog('../primer/PrimerPlateDialog.vue')
const well = { row: 'A', col: 1, primer_name: 'test' }

test('编辑窗口点击遮罩不关闭，写入中屏蔽关闭按钮、Esc 和取消', () => {
  for (const setup of [picker, catalog]) {
    const { source } = setup()
    for (const tag of source.match(/<ElDialog\b[^>]*>/g)) {
      assert.match(tag, /:close-on-click-modal="false"/)
      assert.match(tag, /:close-on-press-escape="!/)
      assert.match(tag, /:show-close="!/)
    }
  }
  assert.match(catalog().source, /<ElButton [^>]*:disabled="savingWell"[^>]*>取消/)
})

for (const [label, setup] of [['选择', picker], ['目录', catalog]]) {
  test(`${label}：重开后忽略旧列表及同一 ID 的旧详情`, async () => {
    const list = Promise.withResolvers()
    const detail = Promise.withResolvers()
    const started = Promise.withResolvers()
    let lists = 0
    let details = 0
    const { vm, open, close, calls } = setup({
      fetchPrimerPlates: () => (++lists === 1 ? list.promise : { items: [{ id: 1 }] }),
      fetchPrimerPlate: id => {
        started.resolve()
        return ++details === 1 ? detail.promise : { id, name: 'new' }
      },
    })
    const oldList = open()
    close()
    const oldDetail = open()
    await started.promise
    close()
    await open()
    detail.resolve({ id: 1, name: 'old' })
    await oldDetail
    assert.equal(vm.detail.value.name, 'new')
    list.resolve({ items: [{ id: 2 }] })
    await oldList
    assert.equal(vm.plates.value[0].id, 1)
    assert.deepEqual(calls, [])
  })
}

test('选择：上次写入不能更改新窗口的计数、勾选、通知或忙碌状态', async () => {
  const first = Promise.withResolvers()
  const second = Promise.withResolvers()
  const writes = [first, second]
  const { vm, open, close, calls } = picker({ applyLibraryPrimerPlate: () => writes.shift().promise })
  await open()
  const old = vm.onPick(well)
  close()
  await open()
  const current = vm.onPick(well)
  first.resolve({ items: [{ id: 1 }] })
  await old
  assert.deepEqual(calls, [])
  assert.equal(vm.filled.value, 0)
  assert.equal(Object.keys(vm.picked.value).length, 0)
  assert.ok(vm.busyKey.value)
  second.resolve({ items: [{ id: 2 }] })
  await current
  assert.equal(vm.filled.value, 1)
  assert.deepEqual(calls, [['applied', { id: 2 }]])
  assert.equal(vm.busyKey.value, '')
})

test('目录：重开向缓存工具重新取值，旧保存和迟到错误不关闭新编辑框', async () => {
  let name = 'old'
  const first = Promise.withResolvers()
  const second = Promise.withResolvers()
  const writes = [first, second]
  const { vm, open, close, calls } = catalog({
    loadPrimerCatalog: async () => [{ id: 1, name }],
    savePrimerPlateWells: () => writes.shift().promise,
  })
  await open()
  assert.equal(vm.primerOptions.value[0].name, 'old')
  vm.onEditWell(well)
  const old = vm.saveWell()
  assert.equal(vm.busy.value, true)
  close()
  name = 'new'
  await open()
  assert.equal(vm.primers.value[0].name, 'new')
  assert.equal(vm.primerOptions.value[0].name, 'new')
  assert.equal(vm.wellVisible.value, false)
  vm.onEditWell(well)
  const current = vm.saveWell()
  first.resolve({ id: 1, name: 'stale', wells: [] })
  await old
  assert.equal(vm.wellVisible.value, true)
  assert.equal(vm.savingWell.value, true)
  assert.notEqual(vm.detail.value.name, 'stale')
  close()
  await open()
  second.reject(new Error('stale'))
  await current
  assert.equal(vm.savingWell.value, false)
  assert.deepEqual(calls, [])
})

test('目录：读取选项失败不沿用旧选项，仍可查看已加载的列表', async () => {
  const error = new Error('failed')
  let loads = 0
  const { vm, open, close, calls } = catalog({
    loadPrimerCatalog: async () => {
      if (loads++) throw error
      return [{ id: 1, name: 'old' }]
    },
  })
  await open()
  close()
  await open()
  assert.equal(vm.primerOptions.value.length, 0)
  assert.equal(vm.plates.value[0].id, 1)
  assert.deepEqual(calls, [error])
})

test('目录：迟到的新建响应不清空新输入或切换当前选择', async () => {
  const pending = Promise.withResolvers()
  const { vm, open, close, calls } = catalog({ savePrimerPlate: () => pending.promise })
  await open()
  vm.newName.value = 'old'
  const old = vm.createPlate()
  assert.equal(vm.busy.value, true)
  close()
  await open()
  vm.newName.value = 'current'
  pending.resolve({ id: 2 })
  await old
  assert.equal(vm.currentId.value, 1)
  assert.equal(vm.newName.value, 'current')
  assert.equal(vm.busy.value, false)
  assert.deepEqual(calls, [])
})
