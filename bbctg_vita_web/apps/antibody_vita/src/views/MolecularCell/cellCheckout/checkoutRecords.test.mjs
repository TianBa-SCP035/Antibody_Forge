import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileFunction } from 'node:vm'

import { computed, reactive, ref } from 'vue'
import { babelParse, compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { createLatestRequest } from '../../../utils/latestRequest.ts'
import { listPageMixin, listRequestMixin } from '../../../utils/listPage.js'

// 编译实际页面，给导入项注入测试替身；仅执行列表方法，不发请求、不挂载表格。
function component(filename, mocks = {}) {
  const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  assert.deepEqual(errors, [])
  const { content, bindings } = compileScript(descriptor, { id: filename, genDefaultAs: 'page' })
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ id: filename, filename, source, compilerOptions: { bindingMetadata: bindings } }).errors, [])
  const body = babelParse(content, { sourceType: 'module' }).program.body
  const args = {}
  const code = []
  for (const node of body) {
    if (node.type !== 'ImportDeclaration') code.push(content.slice(node.start, node.end))
    else for (const { local } of node.specifiers) args[local.name] = mocks[local.name] ?? (() => {})
  }
  const page = compileFunction(`${code.join('\n')}\nreturn page`, Object.keys(args))(...Object.values(args))
  return { page, source }
}

function checkout(filename, mocks) {
  const { page, source } = component(filename, {
    downloadListExcel: async (load) => load(),
    listPageMixin, listRequestMixin, ...mocks,
  })
  assert.doesNotMatch(source, /reserve-selection/)
  assert.match(source, /<WorkbenchRowActionGroup/)
  const vm = reactive({
    ...listRequestMixin.methods, ...listPageMixin.methods, ...page.methods, ...page.data(), canReview: false,
  })
  listRequestMixin.created.call(vm)
  for (const [key, getter] of Object.entries(page.computed)) {
    if (key !== 'canReview') Object.defineProperty(vm, key, { get: getter })
  }
  return vm
}

test('细胞按服务端分页超过 200 单，切页清空勾选与粘贴对象，导出只取当前页', async () => {
  const items = Array.from({ length: 201 }, (_, id) => ({ id: id + 1, status: '待审核' }))
  const queries = []
  const exports = []
  const vm = checkout('CellCheckoutReviewPage.vue', {
    fetchCellCheckoutRequests: async (status, { page, limit }) => {
      queries.push([status, page, limit])
      if (status === '已通过') throw new Error()
      page = Math.min(page, Math.ceil(items.length / limit))
      return { items: items.slice((page - 1) * limit, page * limit), total: items.length, page, limit }
    },
    exportCellCheckoutRequests: ({ ids }) => exports.push(ids),
  })
  await vm.load()
  assert.equal(vm.pageRequests.length, 50)
  assert.equal(vm.total, 201)
  assert.equal(vm.actionWidth, 108)
  vm.canReview = true
  assert.equal(vm.actionWidth, 240)
  const first = vm.pageRequests[0]
  vm.onSelectionChange([first])
  vm.pasteRequestId = first.id
  await vm.changePage(5)
  assert.equal(vm.selectedRequests.length, 0)
  assert.equal(vm.pasteRequestId, null)
  assert.deepEqual(vm.expandedRowKeys, [201])
  vm.onSelectionChange([first, vm.pageRequests[0]])
  vm.exportSelected()
  assert.deepEqual(exports, [[201]])
  items.pop()
  await vm.load()
  assert.equal(vm.listQuery.page, 4)
  assert.equal(vm.pageRequests[0].id, 151)
  await vm.setStatus('已通过')
  assert.deepEqual(queries, [['待审核', 1, 50], ['待审核', 5, 50], ['待审核', 5, 50], ['已通过', 1, 50]])
  assert.equal(vm.listQuery.page, 1)
  assert.equal(vm.loaded, false)
  assert.equal(vm.pageRequests.length, 0)
  assert.equal(vm.selectedRequests.length, 0)
})

test('细胞翻页过期响应不能覆盖新页；同一单的审核提交防重入', async () => {
  const calls = []
  let complete
  const vm = checkout('CellCheckoutReviewPage.vue', {
    ElMessage: { success() {} },
    fetchCellCheckoutRequests: async (_, { page }) => {
      if (page === 2) await new Promise((resolve) => { complete = resolve })
      return { items: [{ id: page, status: '待审核' }], total: 150, page }
    },
    reviewCellCheckout: async (data) => calls.push(data),
  })
  const old = vm.changePage(2)
  await vm.changePage(3)
  complete()
  await old
  const row = vm.pageRequests[0]
  assert.equal(row.id, 3)
  assert.equal(vm.listQuery.page, 3)
  await vm.submitReview(row, false)
  assert.equal(calls.length, 0)
  vm.canReview = true
  await Promise.all([vm.submitReview(row, true), vm.submitReview(row, false)])
  assert.deepEqual(calls, [{ id: 3, approve: true, note: '' }])
})

test('明细只读不能编辑；选择、清空、取消和无变更不写入，保存时一次提交', async () => {
  const calls = []
  let fail = true
  const vm = checkout('CellCheckoutReviewPage.vue', {
    ElMessage: { success() {} },
    notifyApiError() {},
    async saveCellCheckoutItemQc(id, data) {
      if (fail) throw new Error('未保存')
      calls.push([id, data])
      return data
    },
  })
  const item = { id: 7, qc_result: '合格', qc_note: '原值' }
  vm.editQc(item)
  assert.equal(vm.qcDraft, null)
  vm.canReview = true
  vm.editQc(item)
  vm.qcDraft.result = ''
  vm.qcDraft.note = '取消这个更改'
  vm.cancelQc()
  assert.equal(item.qc_result, '合格')
  assert.equal(item.qc_note, '原值')
  vm.editQc(item)
  await vm.saveQc()
  assert.equal(vm.qcDraft, null)
  vm.editQc(item)
  vm.qcDraft.result = ''
  vm.qcDraft.note = ' 新值 '
  await vm.saveQc()
  assert.equal(vm.qcDraft.note, ' 新值 ')
  assert.equal(item.qc_note, '原值')
  fail = false
  vm.canReview = false
  await vm.saveQc()
  assert.equal(calls.length, 0)
  vm.canReview = true
  await Promise.all([vm.saveQc(), vm.saveQc()])
  assert.deepEqual(calls, [[7, { qc_result: null, qc_note: '新值' }]])
  assert.equal(vm.qcDraft, null)
  assert.equal(item.qc_note, '新值')
  assert.equal(item.qc_result, null)
})

test('mRNA 请求不串页；仅当前页有待审核且可审核时显示操作列', async () => {
  const exports = []
  const queries = []
  const vm = checkout('MrnaCheckoutReviewSection.vue', {
    fetchMrnaCheckouts: async (query) => {
      queries.push(query)
      return { total: 51, items: [{ id: query.page, status: query.page === 1 ? '待审核' : '已通过' }] }
    },
    exportMrnaCheckouts: ({ ids }) => exports.push(ids),
  })
  await vm.getList()
  assert.equal(vm.showActions, false)
  vm.canReview = true
  assert.equal(vm.showActions, true)
  const first = vm.list[0]
  vm.onSelectionChange([first])
  vm.listQuery.page = 2
  await vm.getList()
  assert.equal(vm.showActions, false)
  assert.equal(vm.selected.length, 0)
  vm.onSelectionChange([first, vm.list[0]])
  vm.exportSheet()
  assert.deepEqual(exports, [[2]])
  vm.setStatus('待审核')
  assert.deepEqual(queries.at(-1), { page: 1, limit: 50, status: '待审核' })
  assert.equal(vm.selected.length, 0)
})

test('出库分区复用状态筛选、导出选中、失败和刷新入口', () => {
  const { source } = component('CheckoutSection.vue')
  assert.match(source, /@change="\$emit\('filter', \$event\)"/)
  assert.match(source, /导出选中/)
  assert.match(source, /!loading && !loaded/)
  assert.match(source, /@click="\$emit\('refresh'\)"/)
})

test('入库查询匹配整组，重置回第一页；刷新越界回退、加载失败清空旧分组', async () => {
  let groups = Array.from({ length: 11 }, (_, index) => ({
    inbound_on: `2026-01-${index + 10}`, items: [{ library_code: `A-${index}` }, { library_batch_no: `B-${index}` }],
  }))
  const { page, source } = component('../library/LibraryInbound.vue', {
    computed, reactive, ref, createLatestRequest, useUserStore: () => ({}),
    fetchLibraryInboundRecords: async () => {
      if (!groups) throw new Error()
      return { groups }
    },
  })
  assert.match(source, /v-if="canEdit && !group.legacy" label="操作"/)
  const vm = page.setup({}, { expose() {} })
  await vm.load()
  vm.changePage(2)
  assert.equal(vm.pageGroups.value.length, 1)
  for (const keyword of [' a-10 ', 'B-10', '2026-01-20']) {
    vm.keyword.value = keyword
    vm.search()
    assert.equal(vm.query.page, 1)
    assert.equal(vm.filteredGroups.value.length, 1)
    assert.equal(vm.pageGroups.value[0].items.length, 2)
  }
  vm.search(true)
  assert.equal(vm.pageGroups.value.length, 10)
  vm.changePage(2)
  groups = groups.slice(0, 10)
  await vm.load()
  assert.equal(vm.query.page, 1)
  groups = null
  await vm.load()
  assert.equal(vm.loadFailed.value, true)
  assert.equal(vm.pageGroups.value.length, 0)
  groups = []
  await vm.load()
  assert.equal(vm.loadFailed.value, false)
})

test('同日入库可按批次定位，确认显示批次和整组条数，重复点击只删一次', async () => {
  const groups = ['IB-261215-AAAAAA', 'IB-261215-BBBBBB'].map((batch_key) => ({
    inbound_on: '2026-12-15', batch_key, items: [{}, {}],
  }))
  const prompts = []
  const calls = []
  const { page, source } = component('../library/LibraryInbound.vue', {
    computed, reactive, ref, createLatestRequest, useUserStore: () => ({}), canManageModule: () => true,
    fetchLibraryInboundRecords: async () => ({ groups }),
    ElMessageBox: { confirm: async (text) => prompts.push(text), alert: async () => { throw new Error('close') } },
    deleteLibraryInbound: async (data) => {
      calls.push(data)
      return { deleted: [1], skipped: [{ reason: '跳过' }] }
    },
    notifyApiError: assert.fail,
  })
  assert.match(source, /入库批次 {{ group.batch_key }}/)
  const vm = page.setup({}, { expose() {} })
  await vm.load()
  vm.keyword.value = 'ib-261215-bbb'
  vm.search()
  assert.equal(vm.pageGroups.value.length, 1)
  const group = vm.pageGroups.value[0]
  await Promise.all([vm.removeBatch(group), vm.removeBatch(group)])
  assert.equal(prompts.length, 1)
  assert.match(prompts[0], /2026-12-15.*IB-261215-BBBBBB.*2 条/)
  assert.deepEqual(calls, [{ batch_key: groups[1].batch_key }])
  assert.equal(vm.deleting.value, false)
})
