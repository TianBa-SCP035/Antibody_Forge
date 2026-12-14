import assert from 'node:assert/strict'
import test from 'node:test'

import mixin from './workbenchDrawerMixin.js'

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
