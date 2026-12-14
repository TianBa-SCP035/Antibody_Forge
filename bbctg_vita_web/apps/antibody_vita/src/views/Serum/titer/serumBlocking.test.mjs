import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compile, createSSRApp, h, markRaw } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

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
function listPage(fetchBlockingList, fetchTiterOrderMeta, services = {}) {
  const stubs = imports.flatMap(node => node.specifiers.map(({ local }) => [local.name, {}]))
  const page = runInNewContext(`${body}\npage`, {
    ...Object.fromEntries(stubs), markRaw, mergeTiterSerumStatusOptions, fetchBlockingList, fetchTiterOrderMeta,
    ...services,
  })
  const vm = { ...page.data(), ...listRequestMixin.methods, ...listPageMixin.methods, ...page.methods }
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
  const controls = {}
  const app = createSSRApp({ render: () => render(vm, []) })
  const stubs = {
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

test('候选项来自共用接口，不限当前页；候选项失败可单独重试', async () => {
  let attempts = 0
  const vm = listPage(undefined, async () => {
    if (++attempts === 1) throw new Error()
    return { owners: ['其他页负责人'], assay_methods: ['示例'], serum_statuses: ['历史状态'] }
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
