import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compile, createSSRApp, h, markRaw, reactive, watch } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

import workbenchHeaderMenuMixin from '../../../components/workbench/workbenchHeaderMenu.js'
import { listPageMixin, listRequestMixin } from '../../../utils/listPage.js'
import {
  getSerumTiterStatusTagType, getTiterPriorityTone, mergeTiterSerumStatusOptions,
} from '../../../utils/serumProjectStatus.ts'

function readPage(filename) {
  const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  assert.deepEqual(errors, [])
  const render = compile(descriptor.template.content, { prefixIdentifiers: true })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const imports = scriptAst.filter(node => node.type === 'ImportDeclaration')
  const body = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
  const stubs = imports.flatMap(node => node.specifiers.map(({ local }) => [local.name, {}]))
  return services => runInNewContext(`${body}\nObject.assign(page, { render })`, {
    ...Object.fromEntries(stubs), render, markRaw,
    getSerumTiterStatusTagType, getTiterPriorityTone, mergeTiterSerumStatusOptions, workbenchHeaderMenuMixin,
    useUserStore: () => ({ userInfo: {} }), hasAccessCode: () => false, window: { scrollY: 0, history: {} }, FormData,
    requestAnimationFrame: fn => fn(), ...services,
  })
}

const loadList = readPage('SerumBlocking.vue')
const loadDetail = readPage('SerumBlockingDetail.vue')

function prepare(page, vm, computed) {
  vm.$options = page
  vm.$route = { name: page.name, query: {} }
  vm.$refs = {}
  vm.$nextTick = async () => {}
  vm.components = page.components
  for (const [name, get] of Object.entries(computed)) Object.defineProperty(vm, name, { get })
  for (const key of Object.keys(vm)) {
    if (typeof vm[key] === 'function') vm[key] = vm[key].bind(vm)
  }
  return vm
}

// 直接运行页面方法和服务替身，不调用真实业务接口或访问浏览器。
function listPage(fetchBlockingList, fetchBlockingMeta, services = {}) {
  const page = loadList({ fetchBlockingList, fetchBlockingMeta, ...services })
  assert.ok(page.mixins.includes(workbenchHeaderMenuMixin))
  const vm = prepare(page, {
    ...page.setup(), ...page.data(), ...workbenchHeaderMenuMixin.data(),
    ...listRequestMixin.methods, ...listPageMixin.methods, ...workbenchHeaderMenuMixin.methods, ...page.methods,
  }, { ...workbenchHeaderMenuMixin.computed, ...page.computed })
  listRequestMixin.created.call(vm)
  const getList = vm.getList
  vm.getList = () => (vm.pending = getList())
  return vm
}

function detailPage(services = {}) {
  const page = loadDetail({
    canEditTiterOrderRecord: user => !!user.edit,
    canManageSerumTiterFiles: user => !!user.upload,
    ElMessage: { success() {}, warning() {} }, notifyApiError() {},
    ...services,
  })
  const vm = prepare(page, { ...page.setup(), ...page.data(), ...page.methods }, page.computed)
  const watcher = page.watch.orderId
  assert.equal(watcher.immediate, true)
  vm.open = (id, name = page.name) => {
    vm.$route = { name, query: { id } }
    return vm[watcher.handler](vm.orderId)
  }
  return vm
}

async function display(vm, row = {}) {
  const columns = []
  const controls = { selects: {}, headers: {} }
  function collectButtons(node) {
    if (node?.type === 'button') {
      const label = Array.isArray(node.children) ? node.children[0]?.children : node.children
      if (typeof label === 'string') controls[label.trim()] = node.props
    }
    if (Array.isArray(node?.children)) node.children.forEach(collectButtons)
  }
  const app = createSSRApp({ render() {
    const root = vm.$options.render(vm, [])
    collectButtons(root)
    const actions = root.children[1]?.children?.find?.(node => node.props?.class?.includes('filter-actions'))
    controls.toggle = actions?.children[0].props
    return root
  } })
  const stubs = {
    WorkbenchPageHeader: props => h('header', props.subtitle),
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
    ElUpload(props, { slots }) { controls.upload = props; return h('div', slots.default()) },
    ElCheckbox(props) { controls.checkbox = props; return h('input') },
    ElSelect(props) { controls.select = props; return h('select') },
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
  assert.equal(controls.pager['show-jumper'], '')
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

test('表头菜单跨页查候选、排除和排序；详情返回重建列表，保留页码、展开状态、条件和滚动位置', async t => {
  const storage = new Map()
  globalThis.sessionStorage = { setItem: (key, value) => storage.set(key, value), getItem: key => storage.get(key) }
  t.after(() => { delete globalThis.sessionStorage })
  const calls = []
  let candidateQuery
  const load = async query => {
    calls.push(structuredClone(query))
    return { items: [{ id: query.page, project_code: '本页' }], total: 120 }
  }
  const vm = listPage(load, undefined, {
    window: { scrollY: 127 },
    fetchBlockingColumnValues: async query => {
      candidateQuery = structuredClone(query)
      return { items: [{ value: '其他页', count: 2 }], truncated: false }
    },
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
  vm.$refs.listTableBody = { querySelector: () => ({ scrollTop: 42, scrollLeft: 65 }) }
  vm.$router = { push() {} }
  vm.openDetail({ id: 1 })
  vm.$refs.listTableBody = null
  listPageMixin.deactivated.call(vm)
  const wrap = {}
  let pageTop
  const next = listPage(load, undefined, { window: { scrollTo: (_, top) => { pageTop = top } } })
  next.$refs.listTableBody = { isConnected: true, classList: { contains: () => false }, querySelector: () => wrap }
  next.restoreListFilters()
  await next.getList()
  assert.deepEqual(wrap, { scrollTop: 42, scrollLeft: 65 })
  assert.equal(pageTop, 127)
  const sorted = { limit: 20, ...filters, sort_field: 'blood_collection_date', sort_dir: 'desc' }
  assert.deepEqual(calls.slice(1), [{ ...sorted, page: 1 }, { ...sorted, page: 3 }, { ...sorted, page: 3 }])
  const restored = (await display(next)).controls
  assert.equal(restored.toggle['aria-expanded'], true)
  assert.equal(restored.headers.blood_collection_date.sortDir, 'desc')
  assert.equal(restored.chip.count, 1)
  restored.chip.onClear()
  await next.pending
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

test('整行不跳转，项目编号和详情按钮进入各自路由，测序按钮只打开原操作', async () => {
  const vm = listPage(undefined, undefined, { hasAccessCode: () => true })
  const row = { id: 11, project_code: 'DEMO', project_id: 9, experiment_id: 'CODE' }
  const calls = []
  vm.$router = { push: target => calls.push(structuredClone(target)) }
  const { controls, columns, html } = await display(vm, row)
  assert.equal(controls.table.onRowClick, undefined)
  assert.doesNotMatch(html, /点击行|返回列表|上传原始数据/)
  assert.equal(columns[0].fixed, 'left')
  assert.equal(columns.at(-1).fixed, 'right')
  assert.equal(controls.code.type, 'button')
  let stopped = 0
  for (const control of [controls.code.props, controls.详情, controls.测序]) {
    control.onClick({ stopPropagation() { stopped++ } })
  }
  assert.equal(stopped, 3)
  assert.deepEqual(calls, [
    { path: '/serum/detail', query: { id: 9 } },
    { path: '/serum/blocking/detail', query: { id: 11 } },
  ])
  assert.equal(vm.sequencingOrder, row)
  assert.equal(vm.discoveryWizardVisible, true)
  assert.equal((await display(listPage(), row)).controls.测序.disabled, true)
  assert.equal((await display(vm, { ...row, experiment_id: '' })).controls.测序.disabled, true)
  assert.equal((await display(vm, { project_code: 'DEMO' })).controls.code.type, 'span')
})

test('结论和实验材料默认展示文字，分别进入编辑并可取消恢复', async () => {
  const vm = detailPage()
  vm.detail = { id: 8 }
  vm.beginConclusionsEdit()
  vm.beginMaterialsEdit()
  assert.equal(vm.conclusionsEditing, false)
  assert.equal(vm.materialsEditing, false)
  vm.userStore.userInfo.edit = true
  vm.conclusionRows = [{ mouse_id: 'M-01', concentration: '示例浓度', judged: true }]
  vm.materials.antigens = [vm.blankMaterialRow(vm.materialTables[0], { material_name: '示例抗原' })]
  const row = { mouse_id: 'M-01', concentration: '示例浓度', judged: true, material_name: '示例抗原' }
  const initial = await display(vm, row)
  assert.equal(initial.controls.table, undefined)
  assert.equal(initial.controls.inputs, undefined)
  assert.match(initial.html, /M-01/)
  assert.match(initial.html, /示例浓度/)
  assert.match(initial.html, /data-label="阻断判定"[^>]*><span class="judge-pill is-yes">是<\/span>/)
  assert.match(initial.html, /抗原\/细胞 1/)
  assert.doesNotMatch(initial.html, /示例抗原|原始数据/)
  initial.controls.编辑结论.onClick()
  vm.conclusionRows[0].concentration = '未保存修改'
  vm.addRow()
  const editingConclusion = await display(vm, row)
  assert.match(editingConclusion.html, /草稿未保存/)
  editingConclusion.controls.取消.onClick()
  assert.equal(vm.conclusionsEditing, false)
  assert.equal(vm.conclusionRows.length, 1)
  assert.equal(vm.conclusionRows[0].mouse_id, 'M-01')
  assert.equal(vm.conclusionRows[0].concentration, '示例浓度')
  assert.equal(vm.conclusionRows[0].judged, true)

  initial.controls.实验材料.onClick()
  const expanded = await display(vm, row)
  assert.match(expanded.html, /示例抗原/)
  assert.equal(expanded.controls.inputs, undefined)
  expanded.controls.编辑材料.onClick()
  vm.materials.antigens[0].material_name = '未保存材料'
  vm.addMaterialRow('antigens')
  ;(await display(vm, row)).controls.取消.onClick()
  assert.equal(vm.materialsEditing, false)
  assert.equal(vm.materials.antigens.length, 1)
  assert.equal(vm.materials.antigens[0].material_name, '示例抗原')
})

test('无结论保持空态，进入编辑时仍按小鼠批量生成；保存失败保留输入', async () => {
  let attempts = 0
  const payloads = []
  const vm = detailPage({
    ElMessage: { success() {} },
    notifyApiError() {},
    async saveBlockingConclusions(payload) {
      payloads.push(structuredClone(payload))
      if (++attempts === 1) throw new Error('示例失败')
      return { items: payload.rows }
    },
  })
  vm.detail = { id: 9 }
  vm.userStore.userInfo.edit = true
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
  const vm = detailPage({
    notifyApiError() {},
    async saveBlockingMaterials() {
      throw new Error('示例失败')
    },
  })
  vm.detail = { id: 10 }
  vm.userStore.userInfo.edit = true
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
  const vm = detailPage({
    ElMessageBox: { confirm: async () => { throw new Error('继续编辑') } },
    saveBlockingConclusions() { submissions++; return save.promise },
    fetchBlockingDetail: async (id) => ({ order: { id }, conclusions: [], materials: {} }),
  })
  vm.userStore.userInfo.edit = true
  await vm.open('1')
  vm.beginConclusionsEdit()
  assert.equal(await vm.guardRoute({}, vm.$route), false)
  assert.equal(await vm.guardRoute({ name: vm.$route.name, query: { id: '2' } }, vm.$route), false)
  assert.equal(await vm.guardRoute({ name: vm.$route.name, query: { id: '1' } }, vm.$route), true)
  assert.equal(vm.conclusionsEditing, true)
  const pending = vm.saveConclusions()
  assert.equal((await display(vm)).controls.返回列表.disabled, true)
  assert.equal(vm.guardRoute({}, vm.$route), false)
  assert.equal(vm.guardRoute({ name: vm.$route.name, query: { id: '2' } }, vm.$route), false)
  await vm.saveConclusions()
  assert.equal(submissions, 1)
  await vm.open('2')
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
  const vm = detailPage({
    fetchBlockingDetail(id) {
      return id === 1 ? first.promise : second.promise
    },
    notifyApiError() {},
  })
  const openingFirst = vm.open('1')
  const openingSecond = vm.open('2')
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

test('详情直达、刷新和返回：非法编号不请求，失败可重试，来自列表时后退，否则替换为列表', async () => {
  const calls = []
  const history = { state: { back: '/home' } }
  const vm = detailPage({
    window: { history },
    fetchBlockingDetail: async id => {
      calls.push(id)
      if (calls.length === 1) throw new Error('示例失败')
      return { order: { id, project_code: '编号-A', experiment_id: '记录-B', titer_owners: ['甲', '乙'] } }
    },
  })
  vm.$router = { back: () => calls.push('back'), replace: path => calls.push(path) }
  for (const bad of [undefined, '0', '-1', '2.5', '3x', ['3', '4']]) {
    await vm.open(bad)
    assert.match((await display(vm)).html, /缺少有效/)
  }
  assert.deepEqual(calls, [])
  await vm.open('9')
  const failed = await display(vm)
  assert.match(failed.html, /加载失败/)
  await failed.controls.重新加载.onClick()
  const loaded = await display(vm)
  assert.match(loaded.html, /编号-A.*记录-B.*甲、乙.*还没有结论/s)
  loaded.controls.返回列表.onClick()
  history.state.back = '/serum/blocking'
  loaded.controls.返回列表.onClick()
  await vm.open('9', 'SerumDataDetail')
  assert.equal(vm.detail, null)
  await vm.open('9')
  assert.deepEqual(calls, [9, 9, '/serum/blocking', 'back', 9])
})

test('只读详情首屏没有上传和宽表，展开后可以查看和下载，不出现禁用的编辑控件', async () => {
  const downloads = []
  const vm = detailPage({
    fetchBlockingDetail: async id => ({
      order: { id, serum_status: '已检测', priority: '吉吉国王' },
      files: [{ id: 7, file_name: '示例.xlsx', source: 'mega', created_time: '2026-12-01 09:00:00', upload_user: '实验员甲' }],
      board: { facs: true, facs_plates: [{ file_ids: [7] }] },
      plate: {
        columns: [{ dilution: '1:10倍' }],
        rows: [{ label: '1', wells: [{ name: 'PC', dilution: '1:10倍' }] }],
      },
    }),
    downloadFile: (...args) => downloads.push(args),
  })
  await vm.open('12')
  const first = await display(vm)
  assert.match(first.html, /只读/)
  assert.match(first.html, /tone-warning[^>]*>已检测/)
  assert.match(first.html, /tone-king[^>]*>吉吉国王/)
  assert.doesNotMatch(first.html, /上传|示例\.xlsx|<table|编辑/)
  assert.equal(first.controls.原始数据['aria-expanded'], false)
  assert.match(first.html, /1 个文件/)
  first.controls.原始数据.onClick()
  const files = await display(vm)
  assert.equal(files.controls.原始数据['aria-expanded'], true)
  assert.match(files.html, /is-excel[^>]*>XLSX/)
  assert.match(files.html, /镁伽 · 2026-12-01 · 实验员甲/)
  await files.controls['示例.xlsx'].onClick()
  assert.deepEqual(downloads, [['/api/serum/titer/blocking/file/download?order_id=12&id=7', '示例.xlsx']])
  files.controls.阻断实验板管理.onClick()
  files.controls.实验材料.onClick()
  const expanded = await display(vm)
  assert.match(expanded.html, /plate-scroll.*blocking-plate.*is-pc/s)
  assert.match(expanded.html, /material-grid/)
  assert.doesNotMatch(expanded.html, /<input|<select|上传|编辑|加一行|加 FACS 板|删除/)
  assert.equal(expanded.controls.upload, undefined)
})

test('上传权限与记录编辑权限独立，切换记录后旧上传成功或失败都不污染当前详情', async () => {
  const success = Promise.withResolvers()
  const failure = Promise.withResolvers()
  const messages = []
  const vm = detailPage({
    useUserStore: () => ({ userInfo: { realName: '甲' } }),
    canManageSerumTiterFiles: (user, scope) => user.realName === scope.owner,
    fetchBlockingDetail: async id => ({ order: { id, immune_owner: id === 1 ? '甲' : '乙', experiment_id: `E${id}` } }),
    saveIndexFile: form => {
      assert.equal(form.get('experiment_id'), 'E1')
      return form.get('file') === 'one' ? success.promise : failure.promise
    },
    ElMessage: { success: text => messages.push(text) },
    notifyApiError: err => messages.push(err),
  })
  await vm.open('1')
  const first = await display(vm)
  assert.equal(first.controls.upload, undefined)
  assert.equal(first.controls.编辑结论, undefined)
  first.controls.原始数据.onClick()
  const upload = (await display(vm)).controls.upload['http-request']
  const uploads = [upload({ file: 'one' }), upload({ file: 'two' })]
  assert.equal(vm.uploading, 2)
  assert.equal(vm.busy, true)
  await vm.open('2')
  success.resolve({ id: 55, file_name: '旧文件' })
  failure.reject(new Error('旧错误'))
  await Promise.all(uploads)
  assert.equal(vm.uploading, 0)
  assert.deepEqual(messages, [])
  assert.equal(vm.fileList.length, 0)
  assert.doesNotMatch((await display(vm)).html, /原始数据|旧文件/)
})

test('详情删除先确认，取消或确认期间切单均不会提交', async () => {
  let pending = Promise.withResolvers()
  const calls = []
  const vm = detailPage({
    fetchBlockingDetail: async id => ({ order: { id }, board: { facs: true, facs_plates: [{ file_ids: [7] }] } }),
    ElMessageBox: { confirm: () => pending.promise },
    saveBlockingBoard: async payload => { calls.push(payload.id); return payload },
  })
  vm.userStore.userInfo.edit = true
  await vm.open('1')
  const cancel = vm.removePlate('facs', 0)
  pending.reject('cancel')
  await cancel
  assert.equal(vm.board.facs_plates.length, 1)
  pending = Promise.withResolvers()
  const stale = vm.removePlate('facs', 0)
  await vm.open('2')
  pending.resolve()
  await stale
  assert.deepEqual(calls, [])
  assert.equal(vm.board.facs_plates.length, 1)
  await vm.removePlate('facs', 0)
  assert.deepEqual(calls, [2])
})

test('编辑或保存时刷新提示；折叠编辑区仍拦截导航，放弃后由新路由清空草稿', async () => {
  const prompts = []
  const pending = Promise.withResolvers()
  const listeners = new Map()
  const vm = detailPage({
    window: {
      addEventListener: (event, listener) => listeners.set(event, listener),
      removeEventListener: event => listeners.delete(event),
    },
    fetchBlockingDetail: async id => ({ order: { id } }),
    ElMessageBox: { confirm(message) { prompts.push(message); return pending.promise } },
  })
  vm.$router = { beforeEach(fn) {
    listeners.set('guard', fn)
    return () => listeners.delete('guard')
  } }
  vm.$options.mounted.call(vm)
  vm.userStore.userInfo.edit = true
  await vm.open('1')
  let prevented = 0
  const refresh = () => listeners.get('beforeunload')({ preventDefault() { prevented++ } })
  refresh()
  assert.equal(prevented, 0)
  ;(await display(vm)).controls.实验材料.onClick()
  ;(await display(vm)).controls.编辑材料.onClick()
  vm.addMaterialRow('antigens')
  ;(await display(vm)).controls['实验材料（编辑中）'].onClick()
  assert.equal(vm.materialsOpen, false)
  refresh()
  assert.equal(prevented, 1)
  const guard = listeners.get('guard')
  assert.equal(guard({}, { name: 'SerumBlocking' }), true)
  const leave = guard({}, vm.$route)
  const update = guard({ name: vm.$route.name, query: { id: '2' } }, vm.$route)
  assert.equal(prompts.length, 1)
  pending.resolve()
  assert.equal(await leave, true)
  assert.equal(await update, true)
  await vm.open('2')
  assert.equal(vm.materialsEditing, false)
  assert.equal(vm.materials.antigens.length, 0)
  for (const key of ['savingMaterials', 'savingBoard']) {
    vm[key] = true
    refresh()
    assert.equal(guard({}, vm.$route), false)
    vm[key] = false
  }
  assert.equal(prevented, 3)
  vm.$options.beforeUnmount.call(vm)
  assert.equal(listeners.size, 0)
})
