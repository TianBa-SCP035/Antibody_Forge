import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import workbenchHeaderMenuMixin from '#/components/workbench/workbenchHeaderMenu'
import { listPageMixin, listRequestMixin } from '#/utils/listPage'

for (const [name, path, count, width] of [
  ['A组', 'groupA/GroupAList.vue', 10, 240],
  ['B组', 'groupB/GroupBList.vue', 9, 172],
  ['对照药', 'referenceDrug/ReferenceDrugList.vue', 8, 108],
]) {
  test(`${name}：只有登记的管理列显示工作台表头，列键和筛选状态一一对应`, () => {
    const source = readFileSync(new URL(path, import.meta.url), 'utf8')
    const { descriptor, errors } = parse(source, { filename: path })
    assert.deepEqual(errors, [])
    const { scriptAst } = compileScript(descriptor, { id: path })
    const fields = scriptAst.flatMap((node) => node.declarations || [])
      .find((node) => node.id.name === 'HEADER_COLUMNS').init.properties.map((item) => item.key.name)
    const template = descriptor.template.content
    assert.deepEqual(compileTemplate({ source: template, filename: path, id: path }).errors, [])
    assert.equal(fields.length, count)
    assert.deepEqual([...template.matchAll(/column-key="(\w+)"/g)].map((match) => match[1]), fields)
    assert.deepEqual([...template.matchAll(/headerMenuStates\.(\w+)/g)].map((match) => match[1]), fields)
    assert.match(template, /@header-click="onTableHeaderClick"/)
    assert.match(template, /WorkbenchHeaderFilterChip v-bind="headerChipBind"/)
    assert.match(template, /WorkbenchHeaderMenu v-bind="headerMenuBind"/)
    assert.ok(template.includes(`label="操作" width="${width}"`))
    assert.doesNotMatch(template, /mol-round-action|\bround\b/)
    assert.equal([...template.matchAll(/class="list-table-action-btn" plain[^>]+>(开始|完成)</g)].length, 2)
  })
}

// 隔离组件和网络依赖，运行页面自身的保存、分页和 onPageLoaded 方法。
function listPage(path, api) {
  const source = readFileSync(new URL(path, import.meta.url), 'utf8')
  const { descriptor } = parse(source, { filename: path })
  const { scriptAst } = compileScript(descriptor, { id: path })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const bindings = imports.flatMap((node) => node.specifiers.map((item) => [item.local.name, {}]))
  const headers = readFileSync(new URL('orderListHeaders.js', import.meta.url), 'utf8')
  const script = descriptor.script.content.slice(imports.at(-1).end)
  const page = runInNewContext(`${script.replace('export default', 'const page =')}\npage`, {
    ...Object.fromEntries(bindings),
    listPageMixin,
    workbenchHeaderMenuMixin,
    orderListHeaders: runInNewContext(`(${headers.slice(headers.indexOf('function orderListHeaders'))})`),
    notifyApiError(error) { throw error },
    ...api,
  })
  const vm = { $refs: {}, canEditCells: true, canManage: true }
  for (const part of [listRequestMixin, ...page.mixins, page]) {
    Object.assign(vm, part.data?.(), part.methods)
  }
  listRequestMixin.created.call(vm)
  return vm
}

for (const [name, path, save, fetch] of [
  ['B组', 'groupB/GroupBList.vue', 'saveGroupBOrder', 'fetchGroupBList'],
  ['对照药', 'referenceDrug/ReferenceDrugList.vue', 'saveReferenceDrug', 'fetchReferenceDrugList'],
]) {
  test(`${name}：普通改为加急后按原筛选和排序重查，更新统计、末页与勾选`, async () => {
    const queries = []
    const vm = listPage(path, {
      [save]: async (payload) => ({ ...payload }),
      [fetch]: async (query) => {
        queries.push(query)
        return { items: [{ id: 2, project_level: '普通' }], total: 1, page: 1, stats: { 待开展: 1 } }
      },
    })
    vm.list = [{ id: 1, project_level: '普通' }]
    vm.onPageLoaded({ page: 2, stats: { 待开展: 2 } })
    vm.headerFilters.project_level = { values: ['普通'] }
    vm.listQuery.sort_field = 'ordered_by'
    vm.listQuery.sort_dir = 'desc'
    if (vm.selectedRows) vm.onSelectionChange([...vm.list])
    vm.list[0].project_level = '加急'
    await vm.commitCell(vm.list[0], 'project_level')
    assert.equal(queries.length, 1)
    assert.equal(queries[0].page, 2)
    assert.equal(queries[0].field_filters[0].values[0], '普通')
    assert.equal(queries[0].sort_field, 'ordered_by')
    assert.equal(queries[0].sort_dir, 'desc')
    assert.equal(vm.listQuery.page, 1)
    assert.equal(vm.list[0].id, 2)
    assert.equal(vm.total, 1)
    if (name === 'B组') assert.equal(vm.stats.待开展, 1)
    else assert.equal(vm.selectedRows.length, 0)
  })
}

test('只按项目等级排序也会重查，保留其他格子尚未保存的输入', async () => {
  const vm = listPage('groupB/GroupBList.vue', {
    saveGroupBOrder: async (payload) => payload,
    fetchGroupBList: async () => ({
      items: [{ id: 2 }, { id: 1, project_level: '加急' }], total: 2,
    }),
  })
  vm.list = [{ id: 1, project_level: '普通' }, { id: 2 }]
  vm.onPageLoaded({})
  vm.listQuery.sort_field = 'project_level'
  vm.listQuery.sort_dir = 'asc'
  vm.list[0].project_level = '加急'
  vm.list[1].remark = '未保存'
  await vm.commitCell(vm.list[0], 'project_level')
  assert.equal(vm.list[0].id, 2)
  assert.equal(vm.list[0].remark, '未保存')
  assert.equal(vm.baselines[2].remark, '')
})

test('A组无筛选时点击开始也会重新取状态卡计数', async () => {
  const vm = listPage('groupA/GroupAList.vue', {
    saveGroupAOrder: async (payload) => ({ ...payload, status: '构建中' }),
    fetchGroupAList: async () => ({ items: [{ id: 1, status: '构建中' }], total: 1, stats: { 构建中: 1 } }),
  })
  vm.list = [{ id: 1, status: '待构建' }]
  await vm.stampList(vm.list[0], 'start_date')
  assert.equal(vm.stats.构建中, 1)
})
