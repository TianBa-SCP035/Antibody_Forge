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
    return { vm, source, open, close, calls, props }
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

test('选择：点一下只变红，再点取消，空孔和关掉都不写入', async () => {
  const sent = []
  const { vm, source, open, close } = picker({
    applyLibraryPrimerPlate: async (body) => {
      sent.push(body)
      return { items: body.items }
    },
  })
  assert.match(source, /有名字的孔点一下变红，再点取消；点确定才写入。空孔不能点。行满后多出来的点击只变红。/)
  assert.match(source, />确定<\/ElButton>/)
  await open()
  vm.onPick(well)
  assert.equal(vm.picked.value['A-1'], true)
  assert.equal(sent.length, 0)
  vm.onPick(well)
  assert.equal(vm.picked.value['A-1'], undefined)
  vm.onPick({ row: 'C', col: 1, primer_name: '' })
  assert.deepEqual(vm.picked.value, {})
  vm.onPick(well)
  close()
  assert.equal(sent.length, 0)
})

test('选择：确定才按点击顺序写入，取消后重选不占旧位，多出来的孔不进 items', async () => {
  const sent = []
  const alpha = { row: 'A', col: 1, primer_name: 'alpha' }
  const beta = { row: 'A', col: 2, primer_name: 'beta' }
  const gamma = { row: 'B', col: 1, primer_name: 'gamma' }
  const { vm, open, calls, props } = picker({
    applyLibraryPrimerPlate: async (body) => {
      sent.push(body)
      return { items: body.items.map((item) => ({ ...item, catalog_id: 9 })) }
    },
  })
  await open()
  props.rows = [{ id: 11 }, { id: 12 }]
  vm.onPick(alpha)
  vm.onPick(beta)
  vm.onPick(alpha)
  vm.onPick(gamma)
  vm.onPick(alpha)
  assert.deepEqual(Object.keys(vm.picked.value), ['A-2', 'B-1', 'A-1'])
  await vm.onConfirm()
  assert.deepEqual(sent[0].items, [
    { id: 11, field: 'label', primer_name: 'beta' },
    { id: 12, field: 'label', primer_name: 'gamma' },
  ])
  assert.equal(vm.picked.value['A-1'], true)
  assert.deepEqual(calls.map((item) => item[1].primer_name), ['beta', 'gamma'])
})

test('选择：换格子或换板清掉已选，不写入', async () => {
  let writes = 0
  const { vm, open } = picker({
    applyLibraryPrimerPlate: async () => {
      writes += 1
      return { items: [] }
    },
  })
  await open()
  vm.onPick(well)
  vm.resetFill()
  assert.deepEqual(vm.picked.value, {})
  vm.onPick(well)
  await vm.loadPlate()
  assert.deepEqual(vm.picked.value, {})
  assert.equal(writes, 0)
})

test('选择：上次写入不能更改新窗口的勾选、通知或忙碌状态', async () => {
  const first = Promise.withResolvers()
  const second = Promise.withResolvers()
  const writes = [first, second]
  const { vm, open, close, calls } = picker({ applyLibraryPrimerPlate: () => writes.shift().promise })
  await open()
  vm.onPick(well)
  const old = vm.onConfirm()
  close()
  await open()
  vm.onPick(well)
  const current = vm.onConfirm()
  first.resolve({ items: [{ id: 1 }] })
  await old
  assert.deepEqual(calls, [])
  assert.deepEqual(Object.keys(vm.picked.value), ['A-1'])
  assert.ok(vm.busyKey.value)
  second.resolve({ items: [{ id: 2 }] })
  await current
  assert.deepEqual(calls, [['applied', { id: 2 }]])
  assert.equal(vm.busyKey.value, '')
  assert.deepEqual(Object.keys(vm.picked.value), ['A-1'])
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
