import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import workbenchHeaderMenuMixin from '#/components/workbench/workbenchHeaderMenu'
import { listPageMixin, listRequestMixin } from '#/utils/listPage'

for (const [name, path, count, width, quickTop, titleTerms] of [
  ['A组', 'groupA/GroupAList.vue', 11, 240, {
    project_code: { query: 'project_code', kind: 'codes', viaHeader: true },
    target_name: { query: 'target_name', kind: 'contains', viaHeader: true },
    pm: { query: 'pm', viaHeader: true },
  }, ['内部工单号', '小鼠品系', '来源改造单号']],
  ['B组', 'groupB/GroupBList.vue', 10, 172, {
    project_code: { query: 'project_code', kind: 'codes', viaHeader: true },
    target_name: { query: 'target_name', kind: 'contains', viaHeader: true },
    ordered_by: { query: 'ordered_by', viaHeader: true },
    status: { query: 'status', topOnly: ['进行中', '已完成'] },
  }, ['内部工单号', '改造类型', '质粒去向']],
  ['对照药', 'referenceDrug/ReferenceDrugList.vue', 9, 108, {
    ref_no: { query: 'ref_no', kind: 'codes', viaHeader: true },
    target_name: { query: 'target_name', kind: 'contains', viaHeader: true },
    ordered_by: { query: 'ordered_by', viaHeader: true },
    status: { query: 'status', viaHeader: true },
  }, ['内部编号', '重链名称', '轻链名称']],
]) {
  test(`${name}：只有登记的管理列显示工作台表头，列键、顶部快捷筛选和初始查询一致`, () => {
    const source = readFileSync(new URL(path, import.meta.url), 'utf8')
    const { descriptor, errors } = parse(source, { filename: path })
    assert.deepEqual(errors, [])
    const { scriptAst } = compileScript(descriptor, { id: path })
    const fields = scriptAst.flatMap((node) => node.declarations || [])
      .find((node) => node.id.name === 'HEADER_COLUMNS').init.properties.map((item) => item.key.name)
    const template = descriptor.template.content
    assert.deepEqual(compileTemplate({ source: template, filename: path, id: path }).errors, [])
    assert.equal(fields.length, count)
    assert.ok(fields.includes('target_name'))
    assert.deepEqual([...template.matchAll(/column-key="(\w+)"/g)].map((match) => match[1]), fields)
    assert.deepEqual([...template.matchAll(/headerMenuStates\.(\w+)/g)].map((match) => match[1]), fields)
    assert.match(template, /@header-click="onTableHeaderClick"/)
    assert.match(template, /WorkbenchHeaderFilterChip v-bind="headerChipBind"/)
    assert.match(template, /WorkbenchHeaderMenu v-bind="headerMenuBind"/)
    const keywordFilter = template.match(/<WorkbenchKeywordFilter\b[\s\S]*?>/)[0]
    assert.match(keywordFilter, /v-bind="quickFilterBind"/)
    assert.match(keywordFilter, /placeholder="[^"]*\/ 关键词"/)
    for (const term of titleTerms) assert.match(keywordFilter, new RegExp(`title="[^"]*${term}`))
    assert.ok(template.includes(`label="操作" width="${width}"`))
    assert.doesNotMatch(template, /mol-round-action|\bround\b/)
    assert.equal([...template.matchAll(/class="list-table-action-btn" plain[^>]+>(开始|完成)</g)].length, 2)

    const vm = listPage(path, {})
    assert.equal(vm.headerMenuColumns.target_name.type, 'text')
    assert.equal(vm.headerMenuColumns.target_name.values, 'recent')
    const tops = Object.fromEntries(
      Object.entries(vm.headerMenuColumns).filter(([, col]) => col.top).map(([key, col]) => [key, col.top]),
    )
    assert.deepEqual(JSON.parse(JSON.stringify(tops)), quickTop)
    assert.deepEqual(
      Object.keys(vm.listQuery),
      name === '对照药'
        ? ['page', 'limit', 'keyword', 'sort_field', 'sort_dir']
        : ['page', 'limit', 'keyword', 'sort_field', 'sort_dir', 'status'],
    )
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
  const vm = {
    $refs: {}, canEdit: true, canEditCells: true, canManage: true,
    detailSession: { afterDetail: (data) => data },
  }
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

test('A组编辑后按 headerFilterState 判断是否重查，顶部条件生效时刷新，无关字段不重查', async () => {
  let queries = 0
  const vm = listPage('groupA/GroupAList.vue', {
    fetchGroupAList: async () => { queries++; return { items: [], total: 0, stats: {} } },
  })
  vm.listQuery.project_code = 'PRJ-1'
  vm.listQuery.target_name = 'HER2'
  vm.listQuery.pm = '甲'
  await vm.refreshAfterSave('mouse_strain')
  assert.equal(queries, 0)
  for (const key of ['project_code', 'target_name', 'pm']) {
    await vm.refreshAfterSave(key)
  }
  assert.equal(queries, 3)
})

for (const [action, field] of [
  ['build_start', 'build_started_on'],
  ['build_finish', 'build_finished_on'],
  ['linear_start', 'linear_started_on'],
  ['linear_finish', 'linear_finished_on'],
]) {
  test(`LNP：${field} 记日期后按空白筛选重查，采用返回的末页和总数并关闭旧详情`, async () => {
    const queries = []
    const vm = listPage('lnp/LnpOrderList.vue', {
      stampLnpOrder: async ({ id }) => ({ id, [field]: '2026-12-14' }),
      fetchLnpOrders: async (query) => {
        queries.push(query)
        return { items: [{ id: 2 }], page: 1, total: 1 }
      },
    })
    vm.list = [{ id: 1 }]
    vm.total = 2
    Object.assign(vm.listQuery, { page: 2, limit: 1, sort_field: 'project_code', sort_dir: 'desc' })
    vm.headerFilters[field] = { values: [''] }
    await vm.openDrawer(vm.list[0])
    assert.equal(vm.drawerVisible, true)
    assert.equal(vm.editingRow.id, 1)
    await vm.stamp(vm.editingRow, action)
    assert.equal(queries.length, 1)
    assert.equal(queries[0].page, 2)
    assert.equal(queries[0].field_filters[0].field, field)
    assert.equal(queries[0].field_filters[0].values[0], '')
    assert.equal(queries[0].sort_field, 'project_code')
    assert.equal(queries[0].sort_dir, 'desc')
    assert.equal(vm.listQuery.page, 1)
    assert.equal(vm.total, 1)
    assert.equal(vm.list[0].id, 2)
    assert.equal(vm.list[0][field], undefined)
    assert.equal(vm.editingRow, null)
    assert.equal(vm.drawerVisible, false)
  })
}

test('LNP：日期更新命中状态筛选、状态排序或日期排序才重查，无关条件只更新本行', async () => {
  const queries = []
  const vm = listPage('lnp/LnpOrderList.vue', {
    stampLnpOrder: async ({ id }) => ({ id, build_started_on: '2026-12-14', status: '构建中' }),
    fetchLnpOrders: async (query) => {
      queries.push(query)
      return { items: [{ id: 2 }], total: 1 }
    },
  })
  for (const sort of ['', 'status', 'build_started_on', 'linear_started_on']) {
    vm.list = [{ id: 1, status: '未开始' }]
    vm.headerFilters = sort ? {} : { status: { values: ['未开始'] } }
    vm.listQuery.sort_field = sort
    vm.listQuery.sort_dir = sort ? 'asc' : ''
    const unrelated = sort === 'linear_started_on'
    vm.listQuery.keyword = unrelated ? 'P1' : ''
    queries.length = 0
    await vm.stamp(vm.list[0], 'build_start')
    assert.equal(queries.length, unrelated ? 0 : 1)
    assert.equal(vm.list[0].id, unrelated ? 1 : 2)
    if (unrelated) assert.equal(vm.list[0].status, '构建中')
  }
})

test('对照药：有关键词时保存无关字段及时间不重查，仍能下载原勾选行', async () => {
  let queries = 0
  let cleared = 0
  let downloaded
  const vm = listPage('referenceDrug/ReferenceDrugList.vue', {
    saveReferenceDrug: async (payload) => ({ ...vm.list[0], ...payload }),
    fetchReferenceDrugList: async () => { queries++; return { items: [], total: 0 } },
    downloadListExcel: (load) => load(),
    excelTimestamp: () => 'T',
    exportReferenceDrugs: ({ ids }) => { downloaded = Array.from(ids) },
  })
  vm.$refs.listTable = { clearSelection() { cleared++ } }
  vm.listQuery.keyword = 'REF'
  vm.list = [{ id: 1, ref_no: 'REF-1' }, { id: 2, ref_no: 'REF-2' }]
  vm.onPageLoaded({})
  vm.onSelectionChange([...vm.list])
  const row = vm.list[0]
  for (const key of ['project_level', 'remark', 'heavy_chain_seq', 'light_chain_seq']) {
    row[key] = '新值'
    await vm.commitCell(row, key)
    assert.equal(queries, 0)
    assert.equal(vm.baselines[1][key], '新值')
  }
  await vm.stampList(row, 'synthesis_started_at')
  assert.equal(queries, 0)
  assert.equal(cleared, 0)
  await vm.downloadList()
  assert.deepEqual(downloaded, [1, 2])
})

test('对照药：修改关键词搜索字段或当前排序字段仍重查并清除勾选', async () => {
  const queries = []
  const vm = listPage('referenceDrug/ReferenceDrugList.vue', {
    saveReferenceDrug: async (payload) => payload,
    fetchReferenceDrugList: async (query) => {
      queries.push(query)
      return { items: [], total: 0 }
    },
  })
  vm.canEditOrder = true
  vm.listQuery.keyword = '旧值'
  for (const key of ['target_name', 'antibody_name', 'heavy_chain_name', 'light_chain_name', 'ordered_by', 'remark']) {
    vm.list = [{ id: 1, [key]: '旧值' }]
    vm.onPageLoaded({})
    vm.onSelectionChange([...vm.list])
    if (key === 'remark') Object.assign(vm.listQuery, { sort_field: key, sort_dir: 'asc' })
    vm.list[0][key] = '新值'
    await vm.commitCell(vm.list[0], key)
    assert.equal(queries.pop().keyword, '旧值')
    assert.equal(vm.selectedRows.length, 0)
  }
})
