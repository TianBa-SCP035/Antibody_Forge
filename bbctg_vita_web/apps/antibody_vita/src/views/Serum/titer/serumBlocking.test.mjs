import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compile, createSSRApp, h, markRaw, reactive, watch } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

import workbenchHeaderMenuMixin from '../../../components/workbench/workbenchHeaderMenu.js'
import { listPageMixin, listRequestMixin } from '../../../utils/listPage.js'
import { mergeTiterSerumStatusOptions } from '../../../utils/serumProjectStatus.ts'

const filename = 'SerumBlocking.vue'
const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
assert.deepEqual(errors, [])
const render = compile(descriptor.template.content, { prefixIdentifiers: true })
const { scriptAst } = compileScript(descriptor, { id: filename })
const imports = scriptAst.filter(node => node.type === 'ImportDeclaration')
const body = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')

// 直接运行页面方法和服务替身，不调用真实业务接口或访问浏览器。
function listPage(fetchBlockingList, fetchBlockingMeta, services = {}) {
  const stubs = imports.flatMap(node => node.specifiers.map(({ local }) => [local.name, {}]))
  const page = runInNewContext(`${body}\npage`, {
    ...Object.fromEntries(stubs), markRaw, mergeTiterSerumStatusOptions, fetchBlockingList, fetchBlockingMeta,
    workbenchHeaderMenuMixin, useUserStore: () => ({}),
    ...services,
  })
  assert.ok(page.mixins.includes(workbenchHeaderMenuMixin))
  const vm = {
    ...page.setup(), ...page.data(), ...workbenchHeaderMenuMixin.data(),
    ...listRequestMixin.methods, ...listPageMixin.methods, ...workbenchHeaderMenuMixin.methods, ...page.methods,
  }
  for (const [name, get] of Object.entries({ ...workbenchHeaderMenuMixin.computed, ...page.computed })) {
    if (!['canEdit', 'canUploadFiles'].includes(name)) Object.defineProperty(vm, name, { get })
  }
  listRequestMixin.created.call(vm)
  for (const key of Object.keys(vm)) {
    if (typeof vm[key] === 'function') vm[key] = vm[key].bind(vm)
  }
  const getList = vm.getList
  vm.getList = () => (vm.pending = getList())
  vm.components = page.components
  return vm
}

async function display(vm, row = {}) {
  const columns = []
  const controls = { selects: {}, headers: {} }
  const app = createSSRApp({ render() {
    const root = render(vm, [])
    const actions = root.children[1]?.children?.find?.(node => node.props?.class?.includes('filter-actions'))
    controls.toggle = actions?.children[0].props
    return root
  } })
  const stubs = {
    WorkbenchPageHeader: (_, { slots }) => h('header', slots.default()),
    WorkbenchHeaderMenu(props) { controls.menu = props; return null },
    WorkbenchHeaderFilterChip(props) { controls.chip = props; return null },
    WorkbenchTargetFilter(props) { controls.target = props; return null },
    ListFilterSelect(props) { controls.selects[props.placeholder] = props; return null },
    WorkbenchTableCard(props, { slots }) {
      controls.pager = props
      return h('section', slots.default())
    },
    ElTable(props, { slots }) {
      controls.table = props
      return h('div', slots.default())
    },
    ElTableColumn(props, { slots }) {
      columns.push(props)
      if (slots.header) controls.headers[props['column-key']] = slots.header()[0].props
      const children = slots.default?.({ row })
      if (props.prop === 'project_code') controls.code = children[0]
      return children
    },
    WorkbenchRowActionGroup: (_, { slots }) => h('div', slots.default()),
    ElButton(props, { slots }) {
      const text = slots.default()[0].children.trim()
      controls[text] = props
      return h('button', text)
    },
    ElInput(props) {
      ;(controls.inputs ||= []).push(props)
      return h('input')
    },
  }
  for (const name of Object.keys(vm.components)) app.component(name, stubs[name] || (() => null))
  app.directive('loading', {})
  return { html: await renderToString(app), columns, controls }
}

test('多编号和组合条件提交给阻断接口，翻页保留条件，重置保留每页条数', async () => {
  const calls = []
  const vm = listPage(async query => {
    calls.push(structuredClone(query))
    return { items: [{ id: query.page }], total: 302 }
  })
  const { controls } = await display(vm)
  assert.deepEqual(controls.pager['page-sizes'], [20, 50, 100, 200, 500])
  Object.assign(vm.listQuery, {
    page: 5, project_code: ' A，B、C D ', target_name: 'DEMO', assay_method: '示例',
    titer_owner: ['甲', '乙'], serum_status: '已检测', bloodCollectionRange: ['2026-01-01', '2026-01-31'],
  })
  controls.查询.onClick()
  await vm.pending
  controls.pager.onCurrentChange(3)
  await vm.pending
  assert.equal(vm.total, 302)
  assert.equal(vm.list[0].id, 3)
  controls.pager.onSizeChange(100)
  await vm.pending
  controls.重置.onClick()
  await vm.pending
  const filters = {
    project_codes: ['A', 'B', 'C', 'D'], target_name: 'DEMO', assay_method: '示例',
    titer_owner: ['甲', '乙'], serum_status: '已检测', blood_collection_start: '2026-01-01', blood_collection_end: '2026-01-31',
  }
  assert.deepEqual(calls, [
    { page: 1, limit: 20, ...filters }, { page: 3, limit: 20, ...filters },
    { page: 1, limit: 100, ...filters }, { page: 1, limit: 100 },
  ])
})

test('空列表、未命中与失败分别展示；旧请求失败不覆盖重试结果', async () => {
  const old = Promise.withResolvers()
  const vm = listPage(async query => {
    if (query.project_code === '旧') return old.promise
    if (query.project_code === '失败') throw new Error()
    return { items: [], total: 0 }
  })
  await vm.getList()
  assert.match((await display(vm)).controls.table['empty-text'], /还没有/)
  vm.listQuery.project_code = '旧'
  const stale = vm.getList()
  vm.listQuery.project_code = ' 失败 '
  await vm.getList()
  const failed = await display(vm)
  assert.match(failed.html, /列表加载失败/)
  assert.match(failed.html, /display:\s*none/)
  vm.listQuery.project_code = '未命中'
  await failed.controls.重新加载.onClick()
  old.reject(new Error())
  await stale
  assert.equal(vm.listFailed, false)
  assert.match((await display(vm)).controls.table['empty-text'], /没有符合筛选条件/)
})

test('候选项来自阻断接口，不限当前页；候选项失败可单独重试', async () => {
  let attempts = 0
  const vm = listPage(undefined, async () => {
    if (++attempts === 1) throw new Error()
    return {
      owners: ['其他页负责人'], assay_methods: ['示例'], serum_statuses: ['历史状态'],
      immune_owners: ['免疫甲'], priorities: ['正常'],
    }
  })
  await vm.loadOptions()
  const failed = await display(vm)
  assert.match(failed.html, /部分筛选选项加载失败/)
  assert.equal(vm.listFailed, false)
  await failed.controls.重试.onClick()
  assert.equal(vm.optionsFailed, false)
  assert.deepEqual(vm.ownerOptions, ['其他页负责人'])
  assert.deepEqual(vm.assayMethods, ['示例'])
  assert.ok(vm.serumStatusOptions.includes('历史状态'))
  assert.deepEqual(vm.immuneOwnerOptions, ['免疫甲'])
  assert.deepEqual(vm.priorityOptions, ['正常'])
})

test('更多条件展开后可操作，折叠保留条件和标记，右键查询清空全部并保留页容量', async () => {
  const calls = []
  const vm = listPage(async query => {
    calls.push(structuredClone(query))
    return { items: [], total: 0 }
  }, undefined, { fetchBlockingRecordedTargets: async keyword => [keyword] })
  const { controls } = await display(vm)
  assert.equal(controls.toggle['aria-expanded'], false)
  assert.deepEqual(Object.keys(controls.selects), ['效价负责人'])
  assert.deepEqual(await controls.target.search('其他页'), ['其他页'])
  controls.toggle.onClick()
  const expanded = (await display(vm)).controls
  assert.equal(expanded.toggle['aria-expanded'], true)
  assert.match(expanded.toggle.title, /收起/)
  assert.deepEqual(Object.keys(expanded.selects), ['效价负责人', '检测方法', '免疫负责人', '血清状态', '优先级'])
  Object.assign(vm.listQuery, { page: 4, limit: 50, immune_owner: '甲', assay_method: '__facs__' })
  expanded.selects.优先级['onUpdate:modelValue']('加急')
  expanded.selects.优先级.onChange()
  await vm.pending
  assert.deepEqual(calls[0], { page: 1, limit: 50, immune_owner: '甲', assay_method: '__facs__', priority: '加急' })
  expanded.toggle.onClick()
  const folded = (await display(vm)).controls
  assert.equal(folded.toggle['aria-expanded'], false)
  assert.match(folded.toggle.title, /已选 3 项/)
  assert.equal(folded.headers.priority.filtered, true)
  assert.equal(vm.headerExternalHint('assay_method'), 'FACS')
  assert.equal(calls.length, 1)
  vm.headerFilters = { remark: { condition: { op: 'blank' } } }
  Object.assign(vm.listQuery, { sort_field: 'priority', sort_dir: 'asc' })
  let prevented = false
  folded.查询.onContextmenu({ preventDefault() { prevented = true } })
  await vm.pending
  assert.equal(prevented, true)
  assert.deepEqual(calls[1], { page: 1, limit: 50 })
  assert.equal(vm.headerFiltering, false)
  assert.equal(vm.advancedFilterCount, 0)
})

test('表头菜单跨页查候选、排除和排序；详情返回保留页码、展开状态和条件', async () => {
  const calls = []
  let candidateQuery
  const vm = listPage(async query => {
    calls.push(structuredClone(query))
    return { items: [{ id: query.page, project_code: '本页' }], total: 120 }
  }, undefined, {
    fetchBlockingColumnValues: async query => {
      candidateQuery = structuredClone(query)
      return { items: [{ value: '其他页', count: 2 }], truncated: false }
    },
    fetchBlockingDetail: async id => ({ order: { id } }),
  })
  Object.assign(vm.listQuery, { page: 5, project_code: 'A、B', titer_owner: '甲', bloodCollectionRange: ['2026-01-01', '2026-01-31'] })
  vm.showAdvancedFilters = true
  const { controls } = await display(vm)
  const anchor = { classList: { add() {}, remove() {} } }
  const open = key => controls.table.onHeaderClick({ columnKey: key }, { target: { closest: () => anchor } })
  open('cage_position')
  assert.equal(vm.headerMenuBind.visible, false)
  open('project_code')
  const menu = (await display(vm)).controls.menu
  assert.equal(menu.visible, true)
  assert.deepEqual(structuredClone(menu.filter), { values: ['A', 'B'] })
  const remote = await menu.loadValues('project_code', { keyword: '其他', order: 'recent' })
  assert.equal(remote.items[0].value, '其他页')
  const scope = { titer_owner: '甲', blood_collection_start: '2026-01-01', blood_collection_end: '2026-01-31' }
  assert.deepEqual(candidateQuery, {
    ...scope, field: 'project_code', value_keyword: '其他', value_limit: 200, value_order: 'recent',
  })
  menu.onApply({ exclude: ['其他页'] })
  await vm.pending
  const filters = { ...scope, field_filters: [{ field: 'project_code', exclude: ['其他页'] }] }
  assert.deepEqual(calls[0], { page: 1, limit: 20, ...filters })
  assert.equal(vm.listQuery.project_code, '')
  open('blood_collection_date')
  assert.equal(vm.headerMenuBind.column.sortOnly, true)
  vm.headerMenuBind.onSort('desc')
  await vm.pending
  controls.pager.onCurrentChange(3)
  await vm.pending
  await vm.openDetail({ id: 3 })
  const detail = await display(vm)
  assert.equal(detail.controls.menu, undefined)
  await detail.controls.返回列表.onClick()
  await vm.pending
  const sorted = { limit: 20, ...filters, sort_field: 'blood_collection_date', sort_dir: 'desc' }
  assert.deepEqual(calls.slice(1), [{ ...sorted, page: 1 }, { ...sorted, page: 3 }, { ...sorted, page: 3 }])
  const restored = (await display(vm)).controls
  assert.equal(restored.toggle['aria-expanded'], true)
  assert.equal(restored.headers.blood_collection_date.sortDir, 'desc')
  assert.equal(restored.chip.count, 1)
  restored.chip.onClear()
  await vm.pending
  assert.equal(calls.at(-1).field_filters, undefined)
  assert.equal(calls.at(-1).sort_dir, 'desc')
})

test('同列顶部与表头双向覆盖，负责人候选不带自身条件，单独排序不制造无匹配空态', async () => {
  let last
  const vm = listPage(async query => {
    last = query
    return { items: [], total: 0 }
  }, undefined, { fetchBlockingColumnValues: async query => query })
  vm.listQuery = reactive(vm.listQuery)
  vm.$watch = watch
  workbenchHeaderMenuMixin.created.call(vm)
  vm.headerMenu.key = 'titer_owners'
  vm.headerMenuBind.onApply({ values: ['甲', '乙'] })
  await vm.pending
  assert.deepEqual(last.titer_owner, ['甲', '乙'])
  assert.equal(last.field_filters, undefined)
  const candidates = await vm.loadHeaderMenuValues('titer_owners')
  assert.equal(candidates.titer_owner, undefined)
  vm.headerMenu.key = 'titer_owners'
  vm.headerMenuBind.onApply({ condition: { op: 'blank' } })
  await vm.pending
  assert.equal(last.titer_owner, undefined)
  assert.deepEqual(last.field_filters, [{ field: 'titer_owners', condition: { op: 'blank' } }])
  const select = (await display(vm)).controls.selects['表头：仅空白']
  select['onUpdate:modelValue']('丙')
  select.onChange()
  await vm.pending
  assert.equal(last.titer_owner, '丙')
  assert.equal(last.field_filters, undefined)
  select['onUpdate:modelValue']('')
  vm.headerMenu.key = 'priority'
  vm.headerMenuBind.onSort('asc')
  await vm.pending
  assert.match((await display(vm)).controls.table['empty-text'], /还没有/)
})

test('项目编号固定在左、无关联时不可点击，右侧按钮各自传入当前行并阻止冒泡', async () => {
  const vm = listPage()
  const row = { project_code: 'DEMO', project_id: 9 }
  const calls = []
  for (const name of ['openProject', 'openDetail', 'goSequencing']) vm[name] = item => calls.push([name, item])
  const { controls, columns } = await display(vm, row)
  assert.equal(columns[0].fixed, 'left')
  assert.equal(columns.at(-1).fixed, 'right')
  assert.equal(controls.code.type, 'button')
  let stopped = 0
  for (const control of [controls.code.props, controls.详情, controls.测序]) {
    control.onClick({ stopPropagation() { stopped++ } })
  }
  assert.equal(stopped, 3)
  assert.deepEqual(calls, [['openProject', row], ['openDetail', row], ['goSequencing', row]])
  assert.equal((await display(vm, { project_code: 'DEMO' })).controls.code.type, 'span')
})

test('结论和实验材料默认展示文字，分别进入编辑并可取消恢复', async () => {
  const vm = listPage()
  vm.detail = { id: 8 }
  vm.canEdit = false
  vm.beginConclusionsEdit()
  vm.beginMaterialsEdit()
  assert.equal(vm.conclusionsEditing, false)
  assert.equal(vm.materialsEditing, false)
  vm.canEdit = true
  vm.conclusionRows = [{ mouse_id: 'M-01', concentration: '示例浓度', judged: true }]
  vm.materials.antigens = [vm.blankMaterialRow(vm.materialTables[0], { material_name: '示例抗原' })]
  const row = { mouse_id: 'M-01', concentration: '示例浓度', judged: true, material_name: '示例抗原' }
  const readonly = await display(vm, row)
  assert.equal(readonly.controls.inputs, undefined)
  assert.match(readonly.html, /M-01/)
  assert.match(readonly.html, /示例浓度/)
  assert.match(readonly.html, /示例抗原/)

  vm.beginConclusionsEdit()
  vm.conclusionRows[0].concentration = '未保存修改'
  vm.addRow()
  vm.cancelConclusionsEdit()
  assert.equal(vm.conclusionsEditing, false)
  assert.equal(vm.conclusionRows.length, 1)
  assert.equal(vm.conclusionRows[0].mouse_id, 'M-01')
  assert.equal(vm.conclusionRows[0].concentration, '示例浓度')
  assert.equal(vm.conclusionRows[0].judged, true)

  vm.beginMaterialsEdit()
  vm.materials.antigens[0].material_name = '未保存材料'
  vm.addMaterialRow('antigens')
  vm.cancelMaterialsEdit()
  assert.equal(vm.materialsEditing, false)
  assert.equal(vm.materials.antigens.length, 1)
  assert.equal(vm.materials.antigens[0].material_name, '示例抗原')
})

test('无结论保持空态，进入编辑时仍按小鼠批量生成；保存失败保留输入', async () => {
  let attempts = 0
  const payloads = []
  const vm = listPage(undefined, undefined, {
    ElMessage: { success() {} },
    notifyApiError() {},
    async saveBlockingConclusions(payload) {
      payloads.push(structuredClone(payload))
      if (++attempts === 1) throw new Error('示例失败')
      return { items: payload.rows }
    },
  })
  vm.detail = { id: 9 }
  vm.canEdit = true
  vm.mouseIds = ['M-02', 'M-01']
  assert.equal(vm.conclusionRows.length, 0)
  vm.beginConclusionsEdit()
  assert.equal(vm.conclusionRows.map(row => row.mouse_id).join(','), 'M-02,M-01')
  vm.conclusionRows[0].concentration = '待保存'
  await vm.saveConclusions()
  assert.equal(vm.conclusionsEditing, true)
  assert.equal(vm.conclusionRows[0].concentration, '待保存')
  await vm.saveConclusions()
  assert.equal(vm.conclusionsEditing, false)
  assert.equal(vm.conclusionRows[0].concentration, '待保存')
  assert.equal(payloads.length, 2)
})

test('实验材料保存失败时保留编辑态和当前输入', async () => {
  const vm = listPage(undefined, undefined, {
    notifyApiError() {},
    async saveBlockingMaterials() {
      throw new Error('示例失败')
    },
  })
  vm.detail = { id: 10 }
  vm.canEdit = true
  vm.beginMaterialsEdit()
  vm.addMaterialRow('antigens')
  vm.materials.antigens[0].material_name = '待保存材料'
  await vm.saveMaterials()
  assert.equal(vm.materialsEditing, true)
  assert.equal(vm.materials.antigens[0].material_name, '待保存材料')
})

test('返回可继续编辑，保存不重入，迟到的保存结果不覆盖新记录', async () => {
  const save = Promise.withResolvers()
  let submissions = 0
  const vm = listPage(undefined, undefined, {
    ElMessageBox: { confirm: async () => { throw new Error('继续编辑') } },
    saveBlockingConclusions() { submissions++; return save.promise },
    fetchBlockingDetail: async (id) => ({ order: { id }, conclusions: [], materials: {} }),
  })
  vm.canEdit = true
  await vm.openDetail({ id: 1 })
  vm.beginConclusionsEdit()
  await vm.closeDetail()
  assert.equal(vm.conclusionsEditing, true)
  const pending = vm.saveConclusions()
  await vm.saveConclusions()
  assert.equal(submissions, 1)
  await vm.openDetail({ id: 2 })
  vm.beginConclusionsEdit()
  vm.conclusionRows[0].concentration = '当前草稿'
  save.resolve({ items: [] })
  await pending
  assert.equal(vm.conclusionsEditing, true)
  assert.equal(vm.conclusionRows[0].concentration, '当前草稿')
})

test('快速切换详情时忽略旧响应，不把前一条记录写入后一条', async () => {
  const first = Promise.withResolvers()
  const second = Promise.withResolvers()
  const vm = listPage(undefined, undefined, {
    fetchBlockingDetail(id) {
      return id === 1 ? first.promise : second.promise
    },
    notifyApiError() {},
  })
  const openingFirst = vm.openDetail({ id: 1 })
  const openingSecond = vm.openDetail({ id: 2 })
  second.resolve({
    order: { id: 2 },
    mouse_ids: ['M-02'],
    conclusions: [],
    materials: {},
  })
  await openingSecond
  assert.equal(vm.detail.id, 2)
  assert.equal(vm.conclusionRows.length, 0)
  first.resolve({
    order: { id: 1 },
    mouse_ids: ['M-01'],
    conclusions: [{ mouse_id: 'M-01', concentration: '旧记录', judged: true }],
    materials: {},
  })
  await openingFirst
  assert.equal(vm.detail.id, 2)
  assert.equal(vm.conclusionRows.length, 0)
})
