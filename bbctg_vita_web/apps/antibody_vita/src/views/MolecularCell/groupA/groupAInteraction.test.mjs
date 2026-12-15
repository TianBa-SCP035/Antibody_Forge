import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import workbenchDrawerMixin from '#/components/workbench/workbenchDrawerMixin'
import workbenchHeaderMenuMixin from '#/components/workbench/workbenchHeaderMenu'
import { hasAccessCode } from '#/utils/accessCode'
import { listPageMixin, listRequestMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { canManageModule } from '#/utils/molecularManage'

const filename = 'GroupAList.vue'
const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
const { descriptor, errors } = parse(source, { filename })
assert.deepEqual(errors, [])
const { scriptAst } = compileScript(descriptor, { id: filename })
const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
const script = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
const headers = readFileSync(new URL('../orderListHeaders.js', import.meta.url), 'utf8')
const template = compileTemplate({
  source: descriptor.template.content, filename, id: filename, compilerOptions: { mode: 'function' },
})
assert.deepEqual(template.errors, [])
const render = runInNewContext(`(function () { ${template.code} })()`, {
  Vue: { ...Vue, resolveComponent: name => ({ name }), resolveDirective() {}, withDirectives: node => node },
})
const PAGE = 'molecular.page.group_a'
const EDIT = 'molecular.group_a.edit'
const MANAGE = 'molecular.group_a.manage'

// 运行页面、真实工作台队列和分页；不挂载 Element Plus，不访问接口。
function page(accessCodes = [PAGE, EDIT], api = {}) {
  const options = runInNewContext(`${script}\npage`, {
    ...Object.fromEntries(imports.flatMap(node => node.specifiers.map(item => [item.local.name, {}]))),
    listTableLockMixin, listPageMixin, workbenchDrawerMixin, workbenchHeaderMenuMixin, hasAccessCode, canManageModule,
    orderListHeaders: runInNewContext(`(${headers.slice(headers.indexOf('function orderListHeaders'))})`),
    GROUP_A_PAGE: PAGE, GROUP_A_EDIT: EDIT, useUserStore: () => ({ userInfo: { accessCodes } }),
    document: { activeElement: null }, notifyApiError(error) { throw error },
    ...api,
  })
  const vm = { canOpenSynthesis: false, canOpenTransfection: false }
  for (const part of [listRequestMixin, ...options.mixins, options]) {
    Object.assign(vm, part.data?.())
    for (const [key, method] of Object.entries(part.methods || {})) vm[key] = method.bind(vm)
    for (const [key, getter] of Object.entries(part.computed || {})) {
      if (!(key in vm)) Object.defineProperty(vm, key, { get: getter.bind(vm) })
    }
  }
  listRequestMixin.created.call(vm)
  vm.list = [
    { id: 1, system_order_no: 'A', target_name: '名称', target_codes: ['X', 'Y'], conclude_date: null,
      detection_remark: '第一行\n第二行', strategy_url: 'https://example.test', files: [] },
    { id: 2, system_order_no: 'B' },
  ]
  vm.openDrawer(vm.list[0])
  vm.field = (key) => {
    const drawer = render(vm, []).children.find(node => node.type.name === 'WorkbenchDrawer')
    const field = vm.drawerFieldDefs.find(item => item.key === key)
    return drawer.children.field({ field })[0]
  }
  vm.setupRoute = options.setup
  vm.activate = options.activated.bind(vm)
  vm.deactivate = options.deactivated.bind(vm)
  return vm
}

test('A组普通字段直接用抽屉控件，保留分组层次、长文本纵向缩放、编号和日期的权限及上限', () => {
  const vm = page()
  const drawer = render(vm, []).children.find(node => node.type.name === 'WorkbenchDrawer')
  assert.ok('compact-detail' in drawer.props)
  assert.equal(vm.editorSections[0].title, '工单')
  assert.equal(vm.editorSections[0].queue, true)
  assert.deepEqual([...vm.editorSections].map(item => item.title), ['工单', '项目', '改造与策略'])
  assert.ok(vm.editorSections[0].fields.some(item => item.key === 'conclude_date' && item.wide === true))
  assert.ok(vm.editorSections[0].fields.some(item => item.key === 'batch_label' && item.wide === true && item.maxlength === 255))

  assert.equal(vm.field('system_order_no').type.name, 'WorkbenchDrawerField')
  assert.equal(vm.field('system_order_no').props.field.maxlength, 64)
  for (const [key, max] of [['detection_remark', 1000], ['eng_requirement', 1000], ['eng_parent_seq', 500]]) {
    const { props } = vm.field(key)
    assert.equal(props.kind, 'textarea')
    assert.equal(props.field.resize, 'vertical')
    assert.equal(props.field.wide, true)
    assert.equal(props.field.maxlength, max)
  }
  assert.equal(vm.field('target_codes').props.value, 'X&Y')
  assert.equal(vm.field('conclude_date').type, 'span')
  assert.equal(vm.field('conclude_date').props.class, 'drawer-readonly')
  assert.equal(vm.canEditField(vm.editingRow, 'status'), false)
  const manager = page([MANAGE])
  assert.equal(manager.field('system_order_no').type, 'span')
  assert.equal(manager.field('system_order_no').props.class, 'drawer-readonly')
  assert.equal(manager.field('conclude_date').children[0].props.kind, 'date')
  assert.equal(page([PAGE, MANAGE]).canEdit, true)
})

test('只读值使用 drawer-readonly、空白回退占位且可复制，地址只显示一次，不能越权提交管理日期', async () => {
  const vm = page([PAGE])
  assert.equal(vm.field('detection_remark').props.class, 'drawer-readonly')
  assert.equal(vm.field('detection_remark').children, '第一行\n第二行')
  assert.equal(vm.field('target_codes').children, 'X&Y')
  vm.editingRow.batch_label = '   '
  assert.equal(vm.field('batch_label').children, '—')
  assert.equal(vm.field('strategy_url').children.find(node => node.type === 'a').props.href, 'https://example.test')
  vm.editingRow.strategy_url = 'java\nscript:alert(1)'
  assert.ok(!vm.field('strategy_url').children.some(node => node.type === 'a'))
  vm.editingRow.system_order_no = '不允许'
  assert.equal(await vm.saveRowField(vm.editingRow, 'system_order_no'), null)
  const editor = page()
  assert.equal(editor.canHandoff, false)
  editor.editingRow.conclude_date = '2026-01-01'
  assert.equal(await editor.saveRowField(editor.editingRow, 'conclude_date'), null)
})

test('A组只读态不渲染新建、上传和删除写操作，空附件槽显示占位，保存方法复核权限', () => {
  const template = descriptor.template.content
  assert.match(template, /<ElButton v-if="canEdit"[^>]+@click="createOrder">新建/)
  assert.match(template, /<ElUpload\s+v-if="canEdit"[\s\S]*?class="strategy-upload"/)
  assert.equal(template.match(/<ElUpload[\s\S]*?v-if="canEdit"/g)?.length, 2)
  assert.equal(template.match(/@click="downloadFile\((file|sheet), \$event\)"/g)?.length, 2)
  assert.equal(template.match(/<ElButton v-if="canEdit" link type="danger"/g)?.length, 2)

  const readonly = page([PAGE])
  const drawer = render(readonly, []).children.find(node => node.type.name === 'WorkbenchDrawer')
  const afterHtml = JSON.stringify(drawer.children['after-fields']())
  assert.doesNotMatch(afterHtml, /ElUpload/)
  assert.match(afterHtml, /drawer-readonly/)

  const script = descriptor.script.content
  assert.match(script, /if \(!this\.canEdit \|\| this\.creating\) return/)
  assert.match(script, /if \(!this\.canEdit \|\| !this\.editingRow\?\.id \|\| this\.fileBusy\) return/)
  assert.match(script, /async removeFile\(file\) \{\s+if \(!this\.canEdit\) return/)
})

test('基线不变不发请求，单字段保存附带 _expected（含数组与空值），清空编号、改名称和多行文本各自保存', async () => {
  const calls = []
  const vm = page(undefined, {
    saveGroupAOrder: async payload => {
      calls.push(structuredClone(payload))
      return { ...payload, target_codes: [], target_name: '新名称' }
    },
  })
  await vm.field('system_order_no').props.onBlur()
  vm.field('pm').props.onInput('甲')
  vm.field('target_codes').props.onInput('')
  vm.field('target_name').props.onInput('新名称')
  vm.field('detection_remark').props.onInput('一\n二')
  await vm.shiftEditor(1)
  assert.equal(vm.editingId, 2)
  assert.deepEqual(calls, [
    { id: 1, detection_remark: '一\n二', _expected: { detection_remark: '第一行\n第二行' } },
    { id: 1, pm: '甲', _expected: { pm: null } },
    { id: 1, target_name: '新名称', _expected: { target_name: '名称' } },
    { id: 1, target_codes: '', _expected: { target_codes: ['X', 'Y'] } },
  ])
  assert.deepEqual(vm.list[0].target_codes, [])
})

test('同一条的回包推进 _expected 基线且不盖掉继续键入的值，已切走的控件不写入新记录', async () => {
  const first = Promise.withResolvers()
  const calls = []
  const vm = page(undefined, {
    saveGroupAOrder: payload => {
      calls.push(structuredClone(payload))
      return calls.length === 1 ? first.promise : payload
    },
  })
  const field = vm.field('system_order_no').props
  field.onInput('第一次')
  const pending = field.onBlur()
  await Promise.resolve()
  field.onInput('第二次')
  first.resolve({ id: 1, system_order_no: '第一次' })
  await pending
  assert.equal(vm.editingRow.system_order_no, '第二次')
  assert.equal(vm.rowBaselines.get(1).system_order_no, '第一次')
  await vm.openDrawer(vm.list[1])
  field.onInput('迟到的输入')
  await field.onBlur()
  assert.deepEqual(calls, [
    { id: 1, system_order_no: '第一次', _expected: { system_order_no: 'A' } },
    { id: 1, system_order_no: '第二次', _expected: { system_order_no: '第一次' } },
  ])
  assert.equal(vm.editingRow.system_order_no, 'B')
})

test('保存失败保留输入与基线，不切换、不发起查询、不关闭；重试成功后再翻页', async () => {
  let fail = true
  const pages = []
  const vm = page(undefined, {
    notifyApiError() {},
    saveGroupAOrder: async payload => {
      if (fail) throw Error('保存失败')
      return payload
    },
    fetchGroupAList: async query => {
      pages.push(query.page)
      return { page: query.page, total: 22, items: [{ id: 2 }] }
    },
  })
  vm.onPageLoaded({ page: 1 })
  vm.field('system_order_no').props.onInput('草稿')
  await vm.openDrawer(vm.list[1])
  vm.drawerVisible = false
  assert.equal(await vm.closeDrawer(), false)
  assert.equal(vm.drawerVisible, true)
  vm.listQuery.page = 2
  assert.equal(await vm.getList(), false)
  assert.deepEqual(pages, [])
  assert.equal(vm.listQuery.page, 1)
  assert.equal(vm.editingRow.system_order_no, '草稿')
  assert.equal(vm.rowBaselines.get(1).system_order_no, 'A')
  fail = false
  vm.listQuery.page = 2
  assert.equal(await vm.getList(), true)
  assert.deepEqual(pages, [2])
  assert.equal(vm.editingRow, null)
  assert.equal(vm.drawerVisible, false)
})

test('管理日期可清空并附带 _expected，按服务端重算后的状态筛选关闭已移出结果的记录', async () => {
  const calls = []
  const vm = page([PAGE, MANAGE], {
    saveGroupAOrder: async payload => {
      calls.push(structuredClone(payload))
      return { id: 1, conclude_date: null, status: '待构建' }
    },
    fetchGroupAList: async query => {
      calls.push(query.status)
      return { items: [], total: 0 }
    },
  })
  vm.listQuery.status = '待交接'
  vm.applyOrder({ ...vm.list[0], conclude_date: '2026-01-01' })
  const picker = vm.field('conclude_date').children[0].props
  picker.onInput(null)
  await picker.onChange(null)
  await new Promise(resolve => setImmediate(resolve))
  assert.deepEqual(calls, [{ id: 1, conclude_date: '', _expected: { conclude_date: '2026-01-01' } }, '待交接'])
  assert.equal(vm.editingId, null)
})

test('未完成的失焦保存只发一次，切换到下一条等失败结果，不丢后续输入', async () => {
  const result = Promise.withResolvers()
  let saves = 0
  const vm = page(undefined, {
    saveGroupAOrder() { saves++; return result.promise },
    notifyApiError() {},
  })
  const field = vm.field('target_codes').props
  field.onInput('新编号')
  const pending = field.onBlur()
  await Promise.resolve()
  const switching = vm.shiftEditor(1)
  field.onInput('最后输入')
  result.reject(Error('保存失败'))
  await Promise.all([pending, switching])
  assert.equal(saves, 1)
  assert.equal(vm.editingId, 1)
  assert.equal(vm.field('target_codes').props.value, '最后输入')
  assert.equal(vm.rowBaselines.get(1).target_codes.join('&'), 'X&Y')
})

test('新查询先返回时，旧列表不关新抽屉；迟到的附件回包只更新原单附件', async () => {
  const first = Promise.withResolvers()
  const started = Promise.withResolvers()
  const upload = Promise.withResolvers()
  const uploading = Promise.withResolvers()
  const vm = page(undefined, {
    fetchGroupAList(query) {
      if (query.keyword === 'B') return { items: [{ id: 2, system_order_no: 'B' }], total: 1 }
      started.resolve()
      return first.promise
    },
    uploadGroupAFile() { uploading.resolve(); return upload.promise },
  })
  const pendingFile = vm.uploadKind('', { file: {} })
  await uploading.promise
  const old = vm.getList()
  await started.promise
  vm.listQuery.keyword = 'B'
  await vm.getList()
  await vm.openDrawer(vm.list[0])
  vm.field('system_order_no').props.onInput('B1')
  first.resolve({ items: [{ id: 1, system_order_no: '旧单' }], total: 1 })
  upload.resolve({ id: 1, system_order_no: '旧单', files: [{ id: 3 }] })
  await Promise.all([old, pendingFile])
  assert.equal(vm.list[0].id, 2)
  assert.equal(vm.editingId, 2)
  assert.equal(vm.editingRow.system_order_no, 'B1')
  assert.equal(vm.rowBaselines.get(2).system_order_no, 'B')
})

test('新建请求返回前切到另一条，保留新记录的输入和焦点行', async () => {
  const created = Promise.withResolvers()
  const started = Promise.withResolvers()
  const vm = page(undefined, {
    saveGroupAOrder() { started.resolve(); return created.promise },
    ElMessage: { success() {} },
  })
  const creating = vm.createOrder()
  await started.promise
  await vm.shiftEditor(1)
  vm.field('system_order_no').props.onInput('正在填')
  created.resolve({ id: 3, group_a_order_id: 'AGR-3' })
  await creating
  assert.equal(vm.editingId, 2)
  assert.equal(vm.editingRow.system_order_no, '正在填')
})

test('A组每页50条起锁表头，表头筛选在查询前，固定操作与窄屏抽屉不越界，拖选文字和留白拖动均不误切抽屉', async (t) => {
  const tpl = descriptor.template.content
  assert.match(tpl, /'is-list-table-locked': listTableLocked/)
  assert.match(tpl, /ref="listTableBody" class="list-table-body"/)
  assert.match(tpl, /:height="listTableHeight"/)
  assert.doesNotMatch(tpl, /page-sizes/)
  assert.match(tpl, /<WorkbenchKeywordFilter[\s\S]*?v-bind="quickFilterBind"[\s\S]*?placeholder="工单号 \/ 关键词"[\s\S]*?title="搜索内部工单号、系统订单号、原订单号、项目编号、靶点、PM、小鼠品系、转染单号、来源改造单号"/)
  assert.match(tpl, /<ElTableColumn column-key="target_name" prop="target_name" label="靶点"/)
  assert.match(tpl, /<template #conditions>\s*<WorkbenchHeaderFilterChip v-bind="headerChipBind" \/>\s*<\/template>/)
  assert.match(tpl, /label="操作" width="240" align="center" fixed="right" :resizable="false" class-name="action-column-cell"/)
  assert.match(tpl, /size="min\(560px, 100vw\)"/)

  const vm = page()
  assert.equal(vm.listQuery.limit, 20)
  assert.equal(vm.listTableLocked, false)
  vm.listQuery.limit = 50
  assert.equal(vm.listTableLocked, true)

  const target = {}
  await vm.openDrawer(vm.list[1], {}, {
    target,
    view: { getSelection: () => ({ isCollapsed: false, containsNode: node => node === target }) },
  })
  assert.equal(vm.editingId, 1)

  await vm.openDrawer(vm.list[1], {}, {
    target: { closest: selector => selector.includes('button') },
  })
  assert.equal(vm.editingId, 1)

  class FakeNode {
    constructor(row) { this.row = row }
    closest(selector) { return selector.includes('.el-table__row') ? this.row : null }
  }
  globalThis.Element = FakeNode
  t.after(() => { delete globalThis.Element })

  const tr = { ownerDocument: { getSelection: () => ({ rangeCount: 0, isCollapsed: true }) } }
  const cellBlank = new FakeNode(tr)
  const filterArea = new FakeNode(null)
  vm.$el = { contains: node => node === cellBlank || node === filterArea }

  // 页内居中格留白处按下拖动 > 5px，不产生非空选区也不误切抽屉；页内筛选区按下不关当前抽屉。
  vm.onDocumentPointerDown({ target: cellBlank, button: 0, clientX: 10, clientY: 10 })
  await vm.openDrawer(vm.list[1], {}, { target: cellBlank, detail: 1, clientX: 30, clientY: 10 })
  assert.equal(vm.editingId, 1)
  assert.equal(vm.drawerVisible, true)

  vm.onDocumentPointerDown({ target: filterArea, button: 0, clientX: 10, clientY: 10 })
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.rowPress, null)
  vm.onDocumentPointerDown({ target: new FakeNode(null), button: 0 })
  await Promise.resolve()
  assert.equal(vm.drawerVisible, true)

  vm.onDocumentPointerDown({ target: cellBlank, button: 0, clientX: 10, clientY: 10 })
  await vm.openDrawer(vm.list[1], {}, { target: cellBlank, detail: 1, clientX: 12, clientY: 10 })
  assert.equal(vm.editingId, 2)
})

test('标题摘要展示状态、项目靶点PM与验证单/转染单；拖选文字复制时不误触发跳转、打开外链或下载', async () => {
  const pushed = []
  let downloads = 0
  const warnings = []
  const vm = page([PAGE, EDIT], {
    Blob,
    ElMessage: { warning: msg => warnings.push(msg) },
    downloadGroupAFile: async () => { downloads += 1; return new Blob(['data']) },
    downloadBlob() {},
    rememberSynthesisFocus() {},
  })
  vm.$router = {
    hasRoute: () => true,
    resolve: ({ name }) => ({ path: `/${name}` }),
    push: route => pushed.push(structuredClone(route)),
  }
  vm.canVisitOrderPage = () => true
  vm.canOpenSynthesis = true
  vm.canOpenTransfection = true
  vm.applyOrder({
    ...vm.list[0],
    group_a_order_id: 'A-001',
    status: '构建中',
    project_code: 'PRJ-01',
    target_name: 'CD3',
    pm: '张三',
    verification_order_no: 'VER-09',
    transfection_order_id: 'TF-08',
  })

  assert.equal(vm.drawerMetaText(vm.editingRow), 'PRJ-01 · CD3 · 张三')
  const drawer = render(vm, []).children.find(node => node.type.name === 'WorkbenchDrawer')
  assert.equal(drawer.props.title, 'A-001')
  assert.equal(drawer.children['title-side']()[0].props.value, '构建中')
  assert.equal(drawer.children['title-side']()[0].props.editable, false)
  for (const key of ['group_a_order_id', 'status', 'verification_order_no', 'transfection_order_id']) {
    assert.equal(vm.drawerFieldDefs.some(field => field.key === key), false)
  }
  const metaJson = JSON.stringify(drawer.children.meta())
  assert.match(metaJson, /PRJ-01 · CD3 · 张三/)
  assert.doesNotMatch(metaJson, /WorkbenchStatusEditor/)
  assert.match(metaJson, /drawer-related-orders/)
  assert.match(metaJson, /VER-09/)
  assert.match(metaJson, /TF-08/)

  const node = {}
  let prevented = false
  const selectEvent = {
    target: node,
    preventDefault() { prevented = true },
    view: { getSelection: () => ({ isCollapsed: false, containsNode: item => item === node }) },
  }
  vm.onStrategyLinkClick(selectEvent)
  assert.equal(prevented, true)

  await vm.openSourceSynthesis('VER-09', selectEvent)
  await vm.openTransfection('TF-08', selectEvent)
  await vm.downloadFile({ id: 9, original_name: 'very-long-strategy-sheet-name.xlsx' }, selectEvent)
  assert.deepEqual(pushed, [])
  assert.equal(downloads, 0)

  await vm.openTransfection('TF-08', { target: node, view: { getSelection: () => ({ isCollapsed: true }) } })
  await vm.downloadFile({ id: 9, original_name: 'sheet.xlsx' }, { target: node })
  assert.deepEqual(pushed, [{ name: 'TransfectionList', query: { order: 'TF-08' } }])
  assert.equal(downloads, 1)

  assert.equal(vm.checkSheetFile({ name: '入库单.xlsx' }), true)
  assert.equal(vm.checkSheetFile({ name: '转染单.xls' }), true)
  assert.equal(vm.checkSheetFile({ name: '策略.csv' }), false)
  assert.equal(warnings.length, 1)
})

test('A组缓存页通过组合式守卫等补存，失败留在原页，成功切出清理抽屉', async () => {
  const hooks = {}
  let save = Promise.withResolvers()
  const vm = page(undefined, {
    getCurrentInstance: () => ({ proxy: vm }),
    onBeforeRouteLeave: (guard) => { hooks.leave = guard },
    onBeforeRouteUpdate: (guard) => { hooks.update = guard },
    saveGroupAOrder: () => save.promise,
    notifyApiError() {},
  })
  vm.setupRoute()
  vm.field('detection_remark').props.onInput('末次输入\n第二行')
  const first = hooks.leave()
  save.reject(Error('保存失败'))
  assert.equal(await first, false)
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingRow.detection_remark, '末次输入\n第二行')
  assert.equal(vm.saveFailed, true)

  save = Promise.withResolvers()
  const retry = hooks.update()
  save.resolve({ id: 1, detection_remark: '末次输入\n第二行' })
  assert.equal(await retry, true)
  assert.equal(vm.drawerVisible, true)
  vm.deactivate()
  assert.equal(vm.drawerVisible, false)
  assert.equal(vm.editingRow, null)
  vm.activate()
  assert.equal(vm.drawerVisible, false)

  vm.applyOrder(vm.list[0])
  assert.equal(await hooks.leave(), true)
  vm.field('pm').props.onInput('切页完成前的输入')
  vm.deactivate()
  assert.equal(vm.drawerVisible, false)
  vm.activate()
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingRow.pm, '切页完成前的输入')
})

test('并发冲突（409）：保留可复制草稿、不自动覆盖他人修改，支持放弃修改并刷新到最新值后再编辑或切行', async () => {
  let serverPm = '王五'
  const payloads = []
  const vm = page([PAGE, EDIT], {
    notifyApiError() {},
    saveGroupAOrder: async payload => {
      payloads.push(structuredClone(payload))
      if (payload._expected?.pm !== serverPm) {
        const err = new Error('记录已被其他用户修改，请按最新内容重新填写')
        err.status = 409
        throw err
      }
      serverPm = payload.pm
      return { id: payload.id, pm: payload.pm }
    },
    fetchGroupAList: async () => ({
      page: 1,
      total: 2,
      items: [
        { id: 1, system_order_no: 'A', pm: serverPm, target_codes: ['X', 'Y'], files: [] },
        { id: 2, system_order_no: 'B' },
      ],
    }),
  })

  // 静默刷新不能把他人更新偷偷写进仍在编辑的字段基线
  vm.field('pm').props.onInput('我的草稿')
  vm.list[0] = { ...vm.list[0], pm: '王五' }
  vm.onPageLoaded({ page: 1 })
  assert.equal(vm.editingRow.pm, '我的草稿')
  assert.equal(vm.expectedFieldValue(1, 'pm'), null)

  // 提交触发 409：草稿留在控件中可复制，显示“放弃修改并刷新”，再次关闭也不会静默覆盖
  await vm.field('pm').props.onBlur()
  assert.equal(vm.saveFailed, true)
  assert.equal(vm.editingRow.pm, '我的草稿')
  const drawerBefore = render(vm, []).children.find(node => node.type.name === 'WorkbenchDrawer')
  const actionBtn = drawerBefore.children.actions()[0]
  assert.match(JSON.stringify(actionBtn.children.default()), /放弃修改并刷新/)
  await vm.awaitRowSaves(1)
  assert.equal(await vm.closeDrawer(), false)
  assert.equal(payloads.length, 2)
  assert.deepEqual(payloads[1]._expected, { pm: null })

  // 点击“放弃修改并刷新”：回到服务端最新值并推进基线，不再卡死，可基于新值重填或切行
  await vm.discardDraft()
  assert.equal(vm.saveFailed, false)
  assert.equal(vm.editingRow.pm, '王五')
  assert.equal(vm.expectedFieldValue(1, 'pm'), '王五')

  vm.field('pm').props.onInput('基于王五重填')
  await vm.shiftEditor(1)
  assert.equal(vm.editingId, 2)
  assert.deepEqual(payloads.at(-1), { id: 1, pm: '基于王五重填', _expected: { pm: '王五' } })
})
