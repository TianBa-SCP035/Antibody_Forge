import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileFunction } from 'node:vm'

import { computed, reactive, ref } from 'vue'
import { babelParse, compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { createLatestRequest } from '../../../utils/latestRequest.ts'

function component(mocks = {}) {
  const filename = 'LibraryInbound.vue'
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

function makeGroup(index, extra = {}) {
  return {
    inbound_on: index < 2 ? '2026-12-15' : `2026-12-${String(14 - index).padStart(2, '0')}`,
    batch_key: `IB-261215-${String(index).padStart(6, '0')}`,
    legacy: false,
    images: [],
    batch_uploads: [],
    items: [
      { inbound_id: index * 10 + 1, library_code: `LIB-${index}-A`, library_batch_no: `LB-${index}` },
      { inbound_id: index * 10 + 2, library_code: `LIB-${index}-B`, library_batch_no: `OTHER-${index}` },
    ],
    ...extra,
  }
}

function inbound(groupsRef) {
  const { page, source } = component({
    computed,
    reactive,
    ref,
    createLatestRequest,
    useUserStore: () => ({}),
    canManageModule: () => true,
    fetchLibraryInboundRecords: async () => ({ groups: groupsRef.value }),
    notifyApiError: assert.fail,
  })
  return { vm: page.setup({}, { expose() {} }), source }
}

test('入库页先显示批次摘要，只从明确入口展开单组明细', async () => {
  const groupsRef = ref(Array.from({ length: 11 }, (_, index) => makeGroup(index)))
  const { vm, source } = inbound(groupsRef)
  await vm.load()

  assert.equal(vm.query.limit, 10)
  assert.equal(vm.pageGroups.value.length, 10)
  assert.equal(vm.expandedGroup.value, undefined)
  assert.equal(vm.pageGroups.value.filter((group) => group.inbound_on === '2026-12-15').length, 2)

  vm.toggleDetails(vm.pageGroups.value[0])
  assert.equal(vm.expandedGroup.value.batch_key, groupsRef.value[0].batch_key)
  vm.toggleDetails(vm.pageGroups.value[1])
  assert.equal(vm.expandedGroup.value.batch_key, groupsRef.value[1].batch_key)
  vm.toggleDetails(vm.pageGroups.value[1])
  assert.equal(vm.expandedGroup.value, undefined)

  assert.match(source, /<WorkbenchPageHeader\b[^>]*subtitle="[^"]*入库批次[^"]*明细[^"]*附件[^"]*"/)
  assert.match(source, /<WorkbenchTableCard[\s\S]*total-unit="组"[\s\S]*show-jumper/)
  for (const label of ['入库日期', '入库批次', '条数', '附件数', '历史标记']) {
    assert.match(source, new RegExp(`label="${label}"`))
  }
  assert.match(source, />\s*{{ expandedGroupKey === groupKey\(row\) \? '收起' : '明细' }}\s*</)
  assert.match(source, /:expand-row-keys="expandedGroup \? \[expandedGroupKey\] : \[\]"/)
  assert.match(source, /type="expand"[\s\S]*<section v-if="expandedGroup && groupKey\(row\) === expandedGroupKey"/)
  assert.equal(vm.groupKey(vm.pageGroups.value[0]) === vm.groupKey(vm.pageGroups.value[1]), false)
  assert.doesNotMatch(source, /@row-click/)
})

test('编号命中保留完整批次并标明命中行，换页收起明细', async () => {
  const groupsRef = ref(Array.from({ length: 11 }, (_, index) => makeGroup(index)))
  const { vm, source } = inbound(groupsRef)
  await vm.load()

  vm.toggleDetails(vm.pageGroups.value[0])
  vm.keyword.value = ' lib-7-b '
  vm.search()
  assert.equal(vm.query.page, 1)
  assert.equal(vm.filteredGroups.value.length, 1)
  assert.equal(vm.pageGroups.value[0].items.length, 2)
  assert.equal(vm.rowMatches(vm.pageGroups.value[0].items[0]), false)
  assert.equal(vm.rowMatches(vm.pageGroups.value[0].items[1]), true)
  assert.equal(vm.expandedGroup.value, undefined)

  vm.toggleDetails(vm.pageGroups.value[0])
  vm.changePage(1, 20)
  assert.equal(vm.expandedGroup.value, undefined)
  assert.match(source, /v-if="rowMatches\(row\)" class="match-tag">命中/)
  assert.match(source, /:row-class-name="detailRowClassName"/)
})

test('历史组保持只读，附件迟到刷新后保留当前展开组且去重计数', async () => {
  const current = makeGroup(0)
  const legacy = makeGroup(1, {
    batch_key: null,
    legacy: true,
    images: [],
    batch_uploads: [],
  })
  const groupsRef = ref([current, legacy])
  const { vm, source } = inbound(groupsRef)
  await vm.load()

  assert.equal(vm.removeBatch(legacy), undefined)
  vm.toggleDetails(current)
  groupsRef.value = [
    makeGroup(0, {
      images: [{ id: 1, original_name: 'late.png' }],
      batch_uploads: [{
        batch_key: 'LB#1',
        library_batch_no: 'LB-0',
        images: [{ id: 1, original_name: 'late.png' }, { id: 2, original_name: 'second.png' }],
      }],
    }),
    legacy,
  ]
  await vm.load()
  assert.equal(vm.expandedGroup.value.batch_key, current.batch_key)
  assert.equal(vm.attachmentCount(vm.expandedGroup.value), 2)

  vm.toggleDetails(legacy)
  assert.equal(vm.removeRow(legacy.items[0]), undefined)
  assert.match(source, /v-if="canEdit && !expandedGroup\.legacy"[\s\S]*删除整批/)
  assert.match(source, /v-if="canEdit && !expandedGroup\.legacy" label="操作" width="108"/)
  assert.match(source, /原有位置是只读历史组，不提供上传、整批删除或行删除/)
  assert.match(source, /<header class="detail-head">[\s\S]*removeBatch\(expandedGroup\)[\s\S]*<\/header>[\s\S]*removeRow\(row\)/)
})

test('日期区间与库批次号通过 #conditions 组合查找，编号批号须同行命中且处理历史无日期与同日多组', async () => {
  const sameDayA = makeGroup(0)
  const sameDayB = makeGroup(1)
  const otherDay = makeGroup(2, {
    inbound_on: '2026-12-10',
    items: [
      { inbound_id: 21, library_code: 'LIB-CROSS-A', library_batch_no: 'LB-ALPHA' },
      { inbound_id: 22, library_code: 'LIB-CROSS-B', library_batch_no: 'LB-BETA' },
    ],
  })
  const undatedLegacy = makeGroup(3, {
    inbound_on: '',
    batch_key: null,
    legacy: true,
    items: [{ order_id: 31, library_code: 'LIB-OLD-1', library_batch_no: 'LB-ALPHA' }],
  })
  const groupsRef = ref([sameDayA, sameDayB, otherDay, undatedLegacy])
  const { vm, source } = inbound(groupsRef)
  await vm.load()

  assert.match(source, /<WorkbenchKeywordFilter[\s\S]*<template #conditions>[\s\S]*<ElDatePicker[\s\S]*type="daterange"[\s\S]*value-format="YYYY-MM-DD"[\s\S]*<ElInput[\s\S]*placeholder="库批次号"/)

  // 同日多组全部命中，历史无日期在日期区间内排除，仅日期筛选不误标子行
  vm.dateRange.value = ['2026-12-15', '2026-12-15']
  vm.search()
  assert.deepEqual(vm.filteredGroups.value.map((group) => group.batch_key), [sameDayA.batch_key, sameDayB.batch_key])
  assert.equal(vm.rowMatches(sameDayA.items[0], sameDayA), false)

  // 清空日期区间（模拟 ElDatePicker 清除为 null）恢复含历史无日期在内的全部组
  vm.dateRange.value = null
  vm.search()
  assert.equal(vm.filteredGroups.value.length, 4)

  // 编号与库批次号跨行分别命中时，整组不匹配
  vm.keyword.value = 'lib-cross-a'
  vm.batchNo.value = 'lb-beta'
  vm.search()
  assert.equal(vm.filteredGroups.value.length, 0)

  // 编号与库批次号同一行命中时，展示全组并仅标明命中子行
  vm.keyword.value = 'lib-cross-a'
  vm.batchNo.value = 'lb-alpha'
  vm.search()
  assert.deepEqual(vm.filteredGroups.value.map((group) => group.batch_key), [otherDay.batch_key])
  assert.equal(vm.pageGroups.value[0].items.length, 2)
  assert.equal(vm.rowMatches(otherDay.items[0], otherDay), true)
  assert.equal(vm.rowMatches(otherDay.items[1], otherDay), false)

  // 关键词命中入库批次号 + 库批次号条件：展示该组并只标明匹配库批次号的子行
  vm.keyword.value = sameDayA.batch_key
  vm.batchNo.value = 'lb-0'
  vm.search()
  assert.deepEqual(vm.filteredGroups.value.map((group) => group.batch_key), [sameDayA.batch_key])
  vm.toggleDetails(vm.pageGroups.value[0])
  assert.equal(vm.rowMatches(sameDayA.items[0]), true)
  assert.equal(vm.rowMatches(sameDayA.items[1]), false)

  // 日期区间 + 编号 + 库批次号三条件组合
  vm.dateRange.value = ['2026-12-10', '2026-12-10']
  vm.keyword.value = 'lib-cross'
  vm.batchNo.value = 'lb-beta'
  vm.search()
  assert.deepEqual(vm.filteredGroups.value.map((group) => group.batch_key), [otherDay.batch_key])
  assert.equal(vm.rowMatches(otherDay.items[0], otherDay), false)
  assert.equal(vm.rowMatches(otherDay.items[1], otherDay), true)
})

test('中文输入组字不误查，重置清空全部条件，刷新与组分页范围合理', async () => {
  const groupsRef = ref([
    ...Array.from({ length: 12 }, (_, index) => makeGroup(index)),
    makeGroup(12, { inbound_on: '', batch_key: null, legacy: true }),
  ])
  const { vm, source } = inbound(groupsRef)
  await vm.load()

  assert.match(source, /@compositionstart="batchComposing = true"[\s\S]*@compositionend="batchComposing = false"[\s\S]*@keydown\.enter="onBatchEnter"/)

  // 中文输入法 composition 阶段回车不触发查询
  vm.batchNo.value = 'lb-3'
  vm.batchComposing.value = true
  vm.onBatchEnter({ isComposing: false, keyCode: 13 })
  assert.equal(vm.batchFilter.value, '')
  vm.batchComposing.value = false
  vm.onBatchEnter({ isComposing: true, keyCode: 13 })
  assert.equal(vm.batchFilter.value, '')
  vm.onBatchEnter({ isComposing: false, keyCode: 229 })
  assert.equal(vm.batchFilter.value, '')
  // 正常回车触发查询
  vm.onBatchEnter({ isComposing: false, keyCode: 13 })
  assert.equal(vm.batchFilter.value, 'lb-3')
  assert.equal(vm.filteredGroups.value.length, 1)

  // 重置清空所有条件并恢复全部组（含无日期历史组）
  vm.keyword.value = 'lib-3'
  vm.dateRange.value = ['2026-12-01', '2026-12-15']
  vm.search()
  vm.toggleDetails(vm.pageGroups.value[0])
  vm.search(true)
  assert.equal(vm.keyword.value, '')
  assert.deepEqual(vm.dateRange.value, [])
  assert.equal(vm.batchNo.value, '')
  assert.equal(vm.filter.value, '')
  assert.deepEqual(vm.dateFilter.value, ['', ''])
  assert.equal(vm.batchFilter.value, '')
  assert.equal(vm.expandedGroup.value, undefined)
  assert.equal(vm.query.page, 1)
  assert.equal(vm.filteredGroups.value.length, 13)

  // 组分页边界约束，以及筛选后刷新保留条件并收敛越界页码
  vm.changePage(0)
  assert.equal(vm.query.page, 1)
  vm.changePage(99)
  assert.equal(vm.query.page, 2)

  vm.dateRange.value = ['2026-12-01', '2026-12-15']
  vm.search()
  assert.equal(vm.filteredGroups.value.length, 12)
  vm.changePage(2)
  assert.equal(vm.query.page, 2)
  assert.equal(vm.pageGroups.value.length, 2)

  groupsRef.value = Array.from({ length: 4 }, (_, index) => makeGroup(index))
  await vm.load()
  assert.deepEqual(vm.dateFilter.value, ['2026-12-01', '2026-12-15'])
  assert.equal(vm.query.page, 1)
  assert.equal(vm.pageGroups.value.length, 4)
})

test('图片名旁有×，确认只删这一张，取消不删，原有位置不加', async () => {
  const vue = readFileSync(new URL('LibraryInbound.vue', import.meta.url), 'utf8')
  assert.match(vue, /删除这张图片？/)
  assert.doesNotMatch(vue, /删除这张图片？[\s\S]{0,80}回到待入库/)

  const current = makeGroup(0, {
    images: [{ id: 11, original_name: 'day.png' }],
    batch_uploads: [{
      batch_key: 'LB#DEL',
      library_batch_no: 'LB-0',
      images: [
        { id: 21, original_name: 'keep.png' },
        { id: 22, original_name: 'drop.png' },
      ],
    }],
  })
  const legacy = makeGroup(1, { batch_key: null, legacy: true, images: [], batch_uploads: [] })
  const groupsRef = ref([current, legacy])
  const prompts = []
  const deleted = []
  let confirmNext = true
  const { page, source } = component({
    computed,
    reactive,
    ref,
    createLatestRequest,
    useUserStore: () => ({}),
    canManageModule: () => true,
    fetchLibraryInboundRecords: async () => ({ groups: groupsRef.value }),
    fetchFileBlob: async () => { throw new Error('点×不应预览') },
    ElMessage: { success() {} },
    ElMessageBox: {
      confirm: async (text) => {
        prompts.push(text)
        if (!confirmNext) throw new Error('cancel')
      },
    },
    deleteLibraryInboundImage: async (id) => {
      deleted.push(id)
      const group = groupsRef.value[0]
      group.images = group.images.filter((image) => image.id !== id)
      group.batch_uploads[0].images = group.batch_uploads[0].images.filter((image) => image.id !== id)
    },
    notifyApiError: assert.fail,
  })
  assert.match(source, /本次入库附件[\s\S]*class="image-remove"[\s\S]*@click\.stop="removeImage\(image\)"[\s\S]*>×</)
  assert.match(source, /batchLabel\(batch\)[\s\S]*class="image-remove"[\s\S]*@click\.stop="removeImage\(image\)"[\s\S]*>×</)
  assert.match(source, /v-if="canEdit"[\s\S]*class="image-remove"/)
  assert.match(source, /v-if="expandedGroup\.legacy" class="history-note"/)
  assert.doesNotMatch(source, /legacy[\s\S]{0,200}image-remove/)

  const vm = page.setup({}, { expose() {} })
  await vm.load()
  vm.toggleDetails(vm.pageGroups.value[0])
  confirmNext = false
  await vm.removeImage({ id: 22, original_name: 'drop.png' })
  assert.deepEqual(prompts, ['删除这张图片？'])
  assert.deepEqual(deleted, [])
  assert.equal(vm.previewUrl.value, '')

  confirmNext = true
  await vm.removeImage({ id: 22, original_name: 'drop.png' })
  assert.deepEqual(deleted, [22])
  assert.deepEqual(vm.expandedGroup.value.batch_uploads[0].images.map((image) => image.id), [21])
  assert.equal(vm.expandedGroup.value.images[0].id, 11)

  vm.toggleDetails(legacy)
  assert.equal(await vm.removeImage({ id: 99, original_name: 'old.png' }), undefined)
  assert.deepEqual(deleted, [22])
})
