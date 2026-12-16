import assert from 'node:assert/strict'
import test from 'node:test'

import mixin from './workbenchDrawerMixin.js'

test('普通行单击开抽屉，当前行拖选、勾选和操作列留白都不跳转', () => {
  const opened = []
  const vm = { ...mixin.methods, openDrawer: row => opened.push(row.id) }
  let selectedRow
  const selection = {
    rangeCount: 1, isCollapsed: false,
    getRangeAt: () => ({ intersectsNode: node => node === selectedRow }),
  }
  const tr = { ownerDocument: { getSelection: () => selection } }
  function click(id, element, detail = 1) {
    const target = {
      closest: selector => selector.split(', ').includes(element) ? {} : selector.includes('.el-table__row') ? tr : null,
    }
    vm.onWorkbenchRowClick({ id }, {}, { target, detail, clientX: 50, clientY: 10 })
  }
  selectedRow = tr
  click(1)
  selectedRow = {}
  click(2)
  selectedRow = tr
  selection.isCollapsed = true
  click(3)
  for (const element of ['a', 'button', 'input', '.el-table-column--selection', '.action-column-cell',
    '.wb-expand-trigger-col', '.wb-row-expand', '.el-dropdown', '.el-table__expanded-cell']) click(4, element)
  vm.rowPress = { row: tr, x: 12, y: 10 }
  click(5)
  vm.rowPress = { row: tr, x: 48, y: 10 }
  click(6)
  vm.rowPress = { row: tr, x: 12, y: 10 }
  click(7, undefined, 0)
  assert.deepEqual(opened, [2, 3, 6, 7])
  assert.equal(vm.workbenchRowClickIgnored(), false)
})

function page() {
  const row = { id: 1, title: '旧标题', labels: ['旧值'], note: '原文', extra: '旧附注' }
  const vm = {
    ...mixin.data(),
    ...mixin.methods,
    editingId: row.id,
    editingRow: structuredClone(row),
    drawerFieldDefs: [{ key: 'title' }, { key: 'labels' }, { key: 'note' }],
    drawerValueKeys(key) { return key === 'note' ? ['note', 'extra'] : [key] },
    patchExistingListRow() {},
    synced: 0,
    onDrawerRowSynced() { this.synced += 1 },
  }
  vm.updateRowBaseline(row)
  return vm
}

test('保存与刷新共用抽屉回填，保护未存字段及关联键，回填数组不共享引用', () => {
  for (const refresh of [false, true]) {
    const vm = page()
    vm.editingRow.note = '还在输入'
    const saved = { id: 1, title: '新标题', labels: ['新值'], note: '服务端', extra: '新附注' }
    if (refresh) {
      vm.list = [saved]
      vm.acceptListRows()
    } else {
      vm.applySavedFields(saved, ['labels', 'note', 'extra', 'absent'])
    }
    assert.deepEqual(vm.editingRow, {
      id: 1, title: refresh ? '新标题' : '旧标题', labels: ['新值'], note: '还在输入', extra: '旧附注',
    })
    vm.editingRow.labels.push('新增')
    assert.deepEqual(saved.labels, ['新值'])
    assert.deepEqual(vm.rowBaselines.get(1), saved)
    assert.equal(vm.synced, 1)
  }
})

test('等待切行时追加的保存也要完成；同一队列后面的成功不掩盖失败，重试可以通过', async () => {
  const vm = page()
  const row = vm.editingRow
  let finish
  vm.saveRowField = (_row, key) => key === 'title' ? null : new Promise(resolve => { finish = resolve })
  vm.persistRow(row, 'title')
  const later = vm.persistRow(row, 'note')
  const waiting = vm.awaitRowSaves(row.id)
  await new Promise(resolve => setImmediate(resolve))
  finish({ id: 1, note: '已保存' })
  assert.deepEqual(await later, { id: 1, note: '已保存' })
  assert.equal(await waiting, false)
  assert.equal(vm.rowSaveChains.size, 0)

  vm.saveRowField = () => ({ id: 1 })
  vm.persistRow(row, 'title')
  const retry = vm.awaitRowSaves()
  vm.saveRowField = (_row, key) => key === 'note' ? null : { id: 1 }
  vm.persistRow(row, 'note')
  assert.equal(await retry, false)
  vm.persistRow(row, 'title')
  assert.equal(await vm.awaitRowSaves(row.id), true)
})

test('关闭抽屉补存：独立名称不改写为不存在的编号，关联字段仍合并一次', async t => {
  globalThis.HTMLElement = class {}
  globalThis.document = { activeElement: null }
  t.after(() => {
    delete globalThis.document
    delete globalThis.HTMLElement
  })
  for (const paired of [false, true]) {
    const vm = page()
    const saved = []
    if (paired) vm.drawerValueKeys = mixin.methods.drawerValueKeys
    vm.takeTypedDrawerDate = () => {}
    vm.drawerDirtyFields = () => paired ? ['target_codes', 'target_name'] : ['target_name']
    vm.persistRow = (_, key) => saved.push(key)
    await vm.flushDrawer()
    assert.deepEqual(saved, [paired ? 'target_codes' : 'target_name'])
  }
})

test('展开区输入只失焦一次，抽屉开关两种状态均等待保存', async (t) => {
  class Input {
    blurs = 0
    closest(selector) { return selector.includes('.wb-row-expand') ? this : null }
    blur() { this.blurs += 1 }
  }
  globalThis.HTMLElement = Input
  globalThis.document = {}
  t.after(() => {
    delete globalThis.document
    delete globalThis.HTMLElement
  })
  for (const open of [true, false]) {
    const vm = page()
    if (!open) vm.editingRow = null
    const input = new Input()
    document.activeElement = input
    vm.awaitRowSaves = async (id) => {
      assert.equal(id, open ? 1 : undefined)
      assert.equal(input.blurs, 1)
      return false
    }
    assert.equal(await vm.flushDrawer(), false)
  }
})

test('mixin 在 KeepAlive 激活与停用生命周期自动幂等接管路由离开守卫', async () => {
  globalThis.document = { addEventListener() {}, removeEventListener() {} }
  const guards = []
  const router = {
    beforeResolve(fn) {
      guards.push(fn)
      return () => {
        const index = guards.indexOf(fn)
        if (index >= 0) guards.splice(index, 1)
      }
    },
  }
  let finished = 0
  const vm = {
    $options: { name: 'TestPage' },
    $router: router,
    editorSections: [],
    saveRowField() {},
    prepareRouteLeave: () => 'checked',
    finishRouteLeave: () => { finished += 1 },
    closeDrawer() {},
    onDocumentPointerDown() {},
  }
  try {
    mixin.mounted.call(vm)
    mixin.activated.call(vm)
    assert.equal(guards.length, 1)
    assert.equal(guards[0]({ path: '/b', fullPath: '/b', meta: {} }, { path: '/a', fullPath: '/a', meta: {} }), 'checked')
    assert.equal(guards[0]({ path: '/a', fullPath: '/a', meta: {} }, { path: '/a', fullPath: '/a', meta: {} }), undefined)
    mixin.deactivated.call(vm)
    assert.equal(guards.length, 0)
    assert.equal(finished, 1)
    mixin.activated.call(vm)
    assert.equal(guards.length, 1)
    mixin.beforeUnmount.call(vm)
    assert.equal(guards.length, 0)
    assert.equal(finished, 2)
  } finally {
    delete globalThis.document
  }
})
