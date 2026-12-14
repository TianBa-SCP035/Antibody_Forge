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

test('细胞切页清空勾选与粘贴对象，导出只取当前页；切状态失败不显示旧行', async () => {
  const items = Array.from({ length: 51 }, (_, id) => ({ id: id + 1, status: '待审核' }))
  const exports = []
  const vm = checkout('CellCheckoutReviewPage.vue', {
    fetchCellCheckoutRequests: async (status) => {
      if (status === '已通过') throw new Error()
      return { items }
    },
    exportCellCheckoutRequests: ({ ids }) => exports.push(ids),
  })
  await vm.load()
  assert.equal(vm.pageRequests.length, 50)
  assert.equal(vm.actionWidth, 108)
  vm.canReview = true
  assert.equal(vm.actionWidth, 240)
  const first = vm.pageRequests[0]
  vm.onSelectionChange([first])
  vm.pasteRequestId = first.id
  vm.changePage(2)
  assert.equal(vm.selectedRequests.length, 0)
  assert.equal(vm.pasteRequestId, null)
  assert.deepEqual(vm.expandedRowKeys, [51])
  vm.onSelectionChange([first, vm.pageRequests[0]])
  vm.exportSelected()
  assert.deepEqual(exports, [[51]])
  await vm.setStatus('已通过')
  assert.equal(vm.listQuery.page, 1)
  assert.equal(vm.loaded, false)
  assert.equal(vm.pageRequests.length, 0)
  assert.equal(vm.selectedRequests.length, 0)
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
