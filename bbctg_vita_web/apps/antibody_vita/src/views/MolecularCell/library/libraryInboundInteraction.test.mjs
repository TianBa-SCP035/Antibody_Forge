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
