import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, parse } from 'vue/compiler-sfc'

import { cancelledMode, withCancelledMode } from './synthesisColumns.js'

const filename = 'SynthesisProgress.vue'
const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
const { scriptAst } = compileScript(descriptor, { id: filename })
const methods = scriptAst.find(node => node.type === 'ExportDefaultDeclaration')
  .declaration.properties.find(node => node.key.name === 'methods').value.properties
const navigation = methods.filter(node => ['switchRecordView', 'listFilterStorageKey', 'buildQuery', 'toggleQuickFilter'].includes(node.key.name))
  .map(node => descriptor.script.content.slice(node.start, node.end)).join(',')
const actions = runInNewContext(`({${navigation}})`, { cancelledMode, withCancelledMode })

test('主列表与导出使用服务端默认分组，点击表头、切队列和流式视图不被覆盖', () => {
  const vm = {
    ...actions, listQuery: { page: 2, limit: 20, sort_field: '', sort_dir: '' },
    headerFilterPayload: () => [{ field: 'status', include: ['已取消'] }],
  }
  const payload = vm.buildQuery()
  assert.ok(!('sort_field' in payload) && !('sort_dir' in payload))
  assert.equal(payload.page, 2)
  assert.deepEqual(payload.field_filters, vm.headerFilterPayload())
  for (const [field, dir] of [['synthetic_date', 'desc'], ['target_name', 'asc'], ['sort_order', '']]) {
    Object.assign(vm.listQuery, { sort_field: field, sort_dir: dir })
    assert.equal(vm.buildQuery().sort_field, field)
    assert.equal(vm.buildQuery().sort_dir, dir || undefined)
  }
  vm.flowPending = true
  vm.listQuery = {}
  assert.equal(vm.buildQuery().flow_pending, true)
  assert.ok(!('sort_field' in vm.buildQuery()))
})

test('取消单只用原状态筛选，点待认领时保留其他状态和筛选', () => {
  assert.doesNotMatch(descriptor.template.content, /已取消工单筛选|不含已取消|只看已取消/)
  assert.match(descriptor.template.content, /v-model="listQuery.status"/)
  const vm = {
    ...actions, listQuery: { status: ['待下单', '已取消'], target_name: 'A' },
    statusFilter: { values: ['待下单', '已取消'] }, headerFilters: {}, loads: 0,
    dropHeaderFilter(key) { delete this.headerFilters[key] },
    headerWriteTop(key, filter) { this.listQuery[key] = filter.values[0]; return true },
    handleFilter() { this.loads += 1 },
  }
  vm.toggleQuickFilter('unassigned')
  assert.equal(vm.loads, 1)
  assert.deepEqual(vm.listQuery, { status: '待下单', target_name: 'A', quick_filter: 'unassigned' })
})

test('切换记录视图先保存编辑，再按离开页保存筛选，两个方向的筛选键独立', async () => {
  for (const [flowPending, key, target] of [
    [false, 'synthesisProgress', 'DiscoveryFlowPending'],
    [true, 'synthesisFlowPending', 'DiscoverySynthesisProgress'],
  ]) {
    const calls = []
    const page = {
      ...actions, flowPending,
      async flushAllEdits() { calls.push('save'); return true },
      persistListFilters() { calls.push(this.listFilterStorageKey()) },
      $router: { push: route => calls.push(route.name) },
    }
    await page.switchRecordView()
    assert.deepEqual(calls, ['save', key, target])
  }
})

test('有草稿、正在提交或保存失败时停留在当前视图', async () => {
  for (const state of [{ isDraftEditing: true }, { draftSaving: true }, {}]) {
    const page = {
      ...actions, ...state,
      async flushAllEdits() { assert.deepEqual(state, {}); return false },
      persistListFilters: assert.fail,
      $router: { push: assert.fail },
    }
    await page.switchRecordView()
  }
})
