import assert from 'node:assert/strict'
import test from 'node:test'

import { listPageMixin, listRequestMixin } from './listPage.js'

function page() {
  const vm = {
    ...listRequestMixin.methods,
    ...listPageMixin.methods,
    listQuery: { page: 1, limit: 20 },
    loading: false,
    list: [],
    onPageLoaded(data) { this.stats = data.stats },
  }
  listRequestMixin.created.call(vm)
  return vm
}

test('翻页后旧响应不覆盖新行、总数和统计，查询参数是快照', async () => {
  const vm = page()
  const first = Promise.withResolvers()
  let query
  const old = vm.loadListPage((payload) => {
    query = payload
    return first.promise
  }, '旧页')
  vm.listQuery.page = 2
  const data = { items: [2], total: 21, stats: { count: 21 } }
  assert.equal(await vm.loadListPage(async () => data, '新页'), true)
  first.resolve({ items: [1], total: 20 })
  assert.equal(await old, false)
  assert.equal(query.page, 1)
  assert.equal(vm.total, 21)
  assert.deepEqual(vm.list, [2])
  assert.deepEqual(vm.stats, data.stats)
  assert.ok(vm.tabDataFetchedAt > 0)
  assert.equal(vm.loading, false)
})

test('过期失败不弹提示、不提前关闭加载；只有最新请求提示错误', async (t) => {
  const vm = page()
  globalThis.crudCalls = []
  t.after(() => { delete globalThis.crudCalls })
  const first = Promise.withResolvers()
  const second = Promise.withResolvers()
  const old = vm.loadListPage(() => first.promise, '旧页')
  const current = vm.loadListPage(() => second.promise, '新页')
  first.reject(new Error())
  assert.equal(await old, false)
  assert.equal(vm.loading, true)
  assert.deepEqual(globalThis.crudCalls, [])
  second.reject(new Error())
  assert.equal(await current, false)
  assert.equal(vm.loading, false)
  assert.deepEqual(globalThis.crudCalls, [['error', '新页']])
})

test('卸载使静默刷新失效，不回填抽屉和选中项', async () => {
  const vm = page()
  let applied = 0
  const request = vm.loadLatestList(async () => [1], () => { applied++ }, '加载失败', { silent: true })
  assert.equal(vm.loading, false)
  listRequestMixin.beforeUnmount.call(vm)
  assert.equal(await request, false)
  assert.equal(await vm.loadLatestList(() => { applied++ }, () => {}, '迟到的刷新'), false)
  assert.equal(applied, 0)
  assert.deepEqual(vm.list, [])
})

test('恢复页码越界只补查一次，保留原筛选；没有记录不重复请求', async () => {
  const vm = page()
  vm.listQuery = { page: 7, limit: 20, keyword: 'example' }
  const calls = []
  await vm.loadListPage(async (query) => {
    calls.push(query)
    return { items: query.page === 2 ? [21] : [], total: 21 }
  }, '查询失败')
  assert.deepEqual(calls.map(({ page, keyword }) => [page, keyword]), [[7, 'example'], [2, 'example']])
  assert.equal(vm.listQuery.page, 2)
  assert.deepEqual(vm.list, [21])
  await vm.loadListPage(async (query) => {
    calls.push(query)
    return { items: [], total: 0 }
  }, '查询失败')
  assert.equal(calls.length, 3)
  assert.equal(vm.listQuery.page, 1)
  assert.deepEqual(vm.list, [])
})

test('切换筛选后，上个条件的补查不能改变当前页和抽屉数据', async () => {
  const vm = page()
  const lastPage = Promise.withResolvers()
  vm.listQuery.page = 3
  const old = vm.loadListPage(async ({ page }) => (
    page === 3 ? { total: 1, items: [] } : lastPage.promise
  ), '旧页')
  await Promise.resolve()
  vm.listQuery.page = 2
  await vm.loadListPage(async () => ({ total: 22, items: [22], stats: 22 }), '新页')
  lastPage.resolve({ total: 1, items: [1], stats: 1 })
  assert.equal(await old, false)
  assert.equal(vm.listQuery.page, 2)
  assert.deepEqual(vm.list, [22])
  assert.equal(vm.stats, 22)
})

test('分页、查询和刷新保持筛选，存储不可用仍能离开', (t) => {
  const saved = new Map()
  globalThis.sessionStorage = {
    setItem(key, value) { saved.set(key, value) },
    getItem(key) { return saved.get(key) },
  }
  t.after(() => { delete globalThis.sessionStorage })
  const vm = page()
  vm.$options = { listFilterKey: 'example' }
  vm.listQuery.keyword = 'test'
  const queries = []
  vm.getList = () => queries.push(vm.listPayload())
  vm.handleCurrentChange(3)
  vm.handleSizeChange(50)
  vm.handleCurrentChange(2)
  vm.persistListFilters()
  const fresh = page()
  fresh.$options = vm.$options
  fresh.restoreListFilters()
  assert.deepEqual(fresh.listQuery, { page: 2, limit: 50, keyword: 'test' })
  vm.handleFilter()
  assert.deepEqual(queries.map((q) => q.page), [3, 1, 2, 1])
  globalThis.sessionStorage.setItem = () => { throw new Error('quota') }
  assert.doesNotThrow(() => vm.persistListFilters())
})
