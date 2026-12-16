import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { registerHooks } from 'node:module'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import workbenchHeaderMenuMixin from '#/components/workbench/workbenchHeaderMenu'
import { hasAccessCode } from '#/utils/accessCode'
import { isUnauthorizedError } from '#/utils/auth-session'
import { listPageMixin, listRequestMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { canManageModule } from '#/utils/molecularManage'

import * as groupAColumns from './groupAColumns.js'

if (typeof globalThis.window === 'undefined') {
  globalThis.window = { addEventListener() {}, removeEventListener() {} }
}
if (typeof globalThis.requestAnimationFrame === 'undefined') {
  globalThis.requestAnimationFrame = () => 0
}
if (typeof globalThis.cancelAnimationFrame === 'undefined') {
  globalThis.cancelAnimationFrame = () => {}
}
if (typeof globalThis.document === 'undefined') {
  globalThis.document = { activeElement: null, addEventListener() {}, removeEventListener() {} }
}
if (typeof globalThis.HTMLElement === 'undefined') globalThis.HTMLElement = class HTMLElement {}
if (typeof globalThis.HTMLInputElement === 'undefined') globalThis.HTMLInputElement = class HTMLInputElement {}

const hooks = registerHooks({
  resolve(id, context, next) {
    if (id === './shiftHeld') return { shortCircuit: true, url: 'data:text/javascript,' }
    if (id === 'element-plus') {
      return {
        shortCircuit: true,
        url: 'data:text/javascript,export const ElMessage = { success(){}, warning(){}, info(){}, error(){} }; export const ElMessageBox = { async confirm(){ return "confirm" } };',
      }
    }
    if (id === '#/constants/storageKeys' && context.parentURL.endsWith('/viewMode.ts')) {
      return { shortCircuit: true, url: 'data:text/javascript,export const WORKBENCH_VIEW_MODE_PREFIX="test:"' }
    }
    return next(id, context)
  },
})
const { EXCEL_VIEW, WORKBENCH_VIEW } = await import('../../../components/workbench/viewMode.ts')
const { default: workbenchExcelMixin } = await import('../../../components/workbench/workbenchExcelMixin.js')
const { default: workbenchDrawerMixin } = await import('../../../components/workbench/workbenchDrawerMixin.js')
const sheetSelectionMixin = workbenchExcelMixin.mixins[0]
hooks.deregister()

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

function flattenMixins(mixins = []) {
  const out = []
  for (const item of mixins) {
    if (!item) continue
    if (item.mixins?.length) out.push(...flattenMixins(item.mixins))
    out.push(item)
  }
  return out
}

// 运行页面、真实工作台队列、真 Excel 混入和分页；不挂载 Element Plus / VXE，不访问接口。
function page(accessCodes = [PAGE, EDIT], api = {}) {
  const options = runInNewContext(`${script}\npage`, {
    ...Object.fromEntries(imports.flatMap(node => node.specifiers.map(item => [item.local.name, {}]))),
    ...groupAColumns,
    EXCEL_VIEW,
    WORKBENCH_VIEW,
    listTableLockMixin,
    listPageMixin,
    workbenchExcelMixin,
    workbenchDrawerMixin,
    workbenchHeaderMenuMixin,
    hasAccessCode,
    isUnauthorizedError,
    canManageModule,
    orderListHeaders: runInNewContext(`(${headers.slice(headers.indexOf('function orderListHeaders'))})`),
    GROUP_A_PAGE: PAGE,
    GROUP_A_EDIT: EDIT,
    useUserStore: () => ({ userInfo: { accessCodes } }),
    useDrawerRouteGuard: () => {},
    ElMessage: { success() {}, warning() {}, info() {}, error() {} },
    ElMessageBox: { confirm: async () => 'confirm' },
    document: { activeElement: null },
    notifyApiError(error) { throw error },
    ...api,
  })
  const vm = {
    $options: options,
    $refs: {},
    $nextTick: (fn) => Promise.resolve().then(fn),
    canOpenSynthesis: false,
    canOpenTransfection: false,
  }
  for (const part of [listRequestMixin, ...flattenMixins(options.mixins), options]) {
    Object.assign(vm, part.data?.call(vm))
    for (const [key, method] of Object.entries(part.methods || {})) vm[key] = method.bind(vm)
    for (const [key, getter] of Object.entries(part.computed || {})) {
      if (!(key in vm)) Object.defineProperty(vm, key, { get: getter.bind(vm), configurable: true })
    }
  }
  listRequestMixin.created.call(vm)
  vm.sheetColumns = groupAColumns.SHEET_COLUMNS
  vm.sheetBatchEdit = null
  vm.sheetUndoBusy = false
  vm.sheetUndoStack = []
  vm.viewMode = WORKBENCH_VIEW
  vm.selectTouchedSheetCells = async () => {}
  vm.list = [
    {
      id: 1,
      group_a_order_id: 'AGR-1',
      system_order_no: 'A',
      source_order_no: 'SRC-1',
      target_name: '名称',
      target_codes: ['X', 'Y'],
      status: '待构建',
      start_date: null,
      conclude_date: null,
      detection_remark: '第一行\n第二行',
      strategy_url: 'https://example.test',
      files: [],
    },
    {
      id: 2,
      group_a_order_id: 'AGR-2',
      system_order_no: 'B',
      source_order_no: 'SRC-2',
      target_name: '靶点B',
      target_codes: ['Z'],
      status: '构建中',
      start_date: '2026-01-02',
      conclude_date: null,
      detection_remark: '',
      strategy_url: '',
      files: [],
    },
  ]
  vm.list.forEach((row) => vm.updateRowBaseline(row))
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
  assert.equal(drawer.props.size, 'min(560px, 100vw)')
  assert.equal(drawer.props['label-width'], '92px')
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
  const tpl = descriptor.template.content
  assert.match(tpl, /<ElButton v-if="canEdit"[^>]+@click="createOrder">新建/)
  assert.match(tpl, /<ElUpload\s+v-if="canEdit"[\s\S]*?class="strategy-upload"/)
  assert.equal(tpl.match(/<ElUpload[\s\S]*?v-if="canEdit"/g)?.length, 2)
  assert.equal(tpl.match(/@click="downloadFile\((file|sheet), \$event\)"/g)?.length, 2)
  assert.equal(tpl.match(/<ElButton v-if="canEdit" link type="danger"/g)?.length, 2)

  const readonly = page([PAGE])
  const drawer = render(readonly, []).children.find(node => node.type.name === 'WorkbenchDrawer')
  const afterHtml = JSON.stringify(drawer.children['after-fields']())
  assert.doesNotMatch(afterHtml, /ElUpload/)
  assert.match(afterHtml, /drawer-readonly/)

  const srcScript = descriptor.script.content
  assert.match(srcScript, /if \(!this\.canEdit \|\| this\.creating\) return/)
  assert.match(srcScript, /if \(!this\.canEdit \|\| !this\.editingRow\?\.id \|\| this\.fileBusy\) return/)
  assert.match(srcScript, /async removeFile\(file\) \{\s+if \(!this\.canEdit\) return/)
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
  assert.match(tpl, /<template #conditions>\s*<WorkbenchHeaderFilterChip v-bind="headerChipBind" \/>\s*<\/template>/)
  assert.match(tpl, /<WorkbenchDataTable\s+v-if="viewMode === 'workbench'"/)
  assert.match(tpl, /<WorkbenchSheet\s+v-else/)
  assert.match(tpl, /size="min\(560px, 100vw\)"/)
  assert.equal(groupAColumns.FIELDS.target_name.label, '靶点')
  assert.equal(groupAColumns.WORKBENCH_COLUMNS.find(col => col.key === 'actions').width, 240)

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

test('A组通过单一路由守卫 prepareRouteLeave / finishRouteLeave 等补存，不重复注册路由钩子，失败留在原页，成功切出清理抽屉', async () => {
  const srcScript = descriptor.script.content
  assert.doesNotMatch(srcScript, /onBeforeRouteLeave|onBeforeRouteUpdate/)
  assert.match(srcScript, /useDrawerRouteGuard\(\)/)

  let save = Promise.withResolvers()
  const warnings = []
  let guardCount = 0
  let activeGuard = null
  const vm = page(undefined, {
    ElMessage: { warning: (msg) => warnings.push(msg), success() {}, info() {} },
    saveGroupAOrder: () => save.promise,
    notifyApiError() {},
  })
  vm.$router = {
    beforeResolve(fn) {
      guardCount += 1
      activeGuard = fn
      return () => { activeGuard = null }
    },
  }
  // 即使 mounted 与 activated 相继触发，_stopDrawerRouteGuard 也保证只注册一次守卫
  workbenchDrawerMixin.mounted.call(vm)
  workbenchDrawerMixin.activated.call(vm)
  assert.equal(guardCount, 1)
  assert.equal(typeof activeGuard, 'function')

  vm.field('detection_remark').props.onInput('末次输入\n第二行')
  const first = activeGuard({ path: '/other', fullPath: '/other' }, { path: '/group-a', fullPath: '/group-a' })
  save.reject(Error('保存失败'))
  assert.equal(await first, false)
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingRow.detection_remark, '末次输入\n第二行')
  assert.equal(vm.saveFailed, true)
  assert.ok(warnings.length >= 1)

  save = Promise.withResolvers()
  const retry = activeGuard({ path: '/other', fullPath: '/other' }, { path: '/group-a', fullPath: '/group-a' })
  save.resolve({ id: 1, detection_remark: '末次输入\n第二行' })
  assert.equal(await retry, true)
  assert.equal(vm.drawerVisible, true)

  workbenchDrawerMixin.deactivated.call(vm)
  vm.deactivate()
  assert.equal(activeGuard, null)
  assert.equal(vm.drawerVisible, false)
  assert.equal(vm.editingRow, null)

  vm.activate()
  workbenchDrawerMixin.activated.call(vm)
  assert.equal(vm.drawerVisible, false)

  vm.applyOrder(vm.list[0])
  assert.equal(await vm.prepareRouteLeave(), true)
  vm.field('pm').props.onInput('切页完成前的输入')
  workbenchDrawerMixin.deactivated.call(vm)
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

test('真双视图结构：工作台与 Excel v-if/v-else 互斥渲染、列偏好分开保存、右键恢复当前视图列、Excel 详情打开同一抽屉', async () => {
  const vm = page([PAGE, EDIT])
  vm.discardDrawer()

  // 工作台态：只渲染 WorkbenchDataTable，无管理权限时不画操作列，无平铺编辑器
  const wbTree = render(vm, [])
  const wbCard = wbTree.children.find(node => node.type.name === 'WorkbenchTableCard')
  const wbBody = wbCard.children.default()[0]
  assert.equal(wbBody.children[0].type.name, 'WorkbenchDataTable')
  assert.equal(wbBody.children[0].props['storage-key'], groupAColumns.GROUP_A_VIEW_PREFS_KEY)
  assert.equal(vm.workbenchColumns.some(col => col.key === 'actions'), false)
  assert.equal(vm.tableLayout.sheetActionsWidth, 88)

  const managerVm = page([PAGE, MANAGE])
  assert.equal(managerVm.workbenchColumns.find(col => col.key === 'actions')?.width, 240)
  assert.equal(managerVm.tableLayout.sheetActionsWidth, 312)

  // 工作台与 Excel 列偏好存储键彼此独立（验证真实写入 localStorage 的 key 不同）
  assert.notEqual(groupAColumns.GROUP_A_VIEW_PREFS_KEY, groupAColumns.GROUP_A_SHEET_ORDER_KEY)
  const stored = new Map()
  const prevStorage = globalThis.localStorage
  globalThis.localStorage = {
    getItem: (k) => (stored.has(k) ? stored.get(k) : null),
    setItem: (k, v) => { stored.set(k, String(v)) },
    removeItem: (k) => { stored.delete(k) },
  }
  try {
    groupAColumns.SHEET_COLUMN_ORDER.save(groupAColumns.SHEET_COLUMNS)
    groupAColumns.SHEET_COLUMN_ORDER.saveWidth('system_order_no', 180)
    assert.ok([...stored.keys()].some((k) => k.includes(groupAColumns.GROUP_A_SHEET_ORDER_KEY)))
    assert.ok([...stored.keys()].every((k) => !k.includes(groupAColumns.GROUP_A_VIEW_PREFS_KEY)))
  } finally {
    globalThis.localStorage = prevStorage
  }

  // 右键恢复列按当前视图分别执行
  let wbResetCount = 0
  let sheetResetCount = 0
  vm.$refs.workbenchTable = { resetColumnOrder: () => { wbResetCount += 1 } }
  vm.resetSheetColumns = () => { sheetResetCount += 1 }
  await vm.resetSheetColumnOrder()
  assert.equal(wbResetCount, 1)
  assert.equal(sheetResetCount, 0)

  // 切到 Excel 视图：只渲染 WorkbenchSheet，共享 listQuery/limit/headerFilters；操作列提供「详情」打开同一抽屉
  vm.listQuery.keyword = '过滤词'
  vm.listQuery.limit = 50
  vm.listQuery.page = 2
  vm.headerFilters = { pm: { values: ['张三'] } }
  await vm.toggleViewMode()
  assert.equal(vm.viewMode, EXCEL_VIEW)
  assert.equal(vm.listQuery.keyword, '过滤词')
  assert.equal(vm.listQuery.limit, 50)
  assert.equal(vm.listQuery.page, 2)
  assert.deepEqual(vm.headerFilters, { pm: { values: ['张三'] } })

  await vm.resetSheetColumnOrder()
  assert.equal(wbResetCount, 1)
  assert.equal(sheetResetCount, 1)

  const excelTree = render(vm, [])
  const excelCard = excelTree.children.find(node => node.type.name === 'WorkbenchTableCard')
  const excelBody = excelCard.children.default()[0]
  assert.equal(excelBody.children[0].type.name, 'WorkbenchSheet')
  const actionsNodes = excelBody.children[0].children.actions({ row: vm.list[1] })
  const detailBtn = actionsNodes[0].children.find(node => node.type?.name === 'ElButton')
  assert.match(JSON.stringify(detailBtn.children.default()), /详情/)
  await detailBtn.props.onClick({ stopPropagation() {} })
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingId, 2)
})

test('Excel 单元格编辑边界：日期/状态/工单/链接只读不可批量，普通文本 target_name/target_codes 无靶点库解析，权限与策略协议校验', async () => {
  const calls = []
  const warnings = []
  const vm = page([PAGE, EDIT], {
    ElMessage: { warning: (msg) => warnings.push(msg), success() {}, info() {} },
    saveGroupAOrder: async (payload) => {
      calls.push(structuredClone(payload))
      return {
        id: payload.id,
        ...payload,
        ...('target_codes' in payload
          ? { target_codes: payload.target_codes ? String(payload.target_codes).split('&') : [] }
          : {}),
      }
    },
  })
  vm.discardDrawer()
  vm.viewMode = EXCEL_VIEW

  // 只读边界：编号、状态、开始/结束日期、上游/下游单号在表格内全部锁定，不可批量改写
  for (const key of [
    'group_a_order_id',
    'status',
    'start_date',
    'conclude_date',
    'source_synthesis_no',
    'verification_order_no',
    'transfection_order_id',
  ]) {
    assert.equal(vm.isSheetCellLocked(vm.list[0], key), true, `${key} 应在 Excel 锁定`)
    assert.ok(vm.sheetCellLockReason(vm.list[0], key))
  }

  // 无编辑权限（含只读与仅 manage 无 page）不能编辑 Excel 普通文本格
  for (const codes of [[PAGE], [MANAGE]]) {
    const blocked = page(codes)
    blocked.viewMode = EXCEL_VIEW
    assert.equal(blocked.canEditSheet, false)
    assert.equal(blocked.isSheetCellLocked(blocked.list[0], 'system_order_no'), true)
  }

  // strategy_url 拒绝危险协议
  assert.equal(vm.coerceSheetValue('strategy_url', 'javascript:alert(1)', vm.list[0]).ok, false)
  assert.equal(vm.coerceSheetValue('strategy_url', 'data:text/html,1', vm.list[0]).ok, false)
  assert.equal(vm.coerceSheetValue('strategy_url', 'https://doc.example.test/a', vm.list[0]).ok, true)

  // target_codes 以 & 展示；双击编辑转成字符串，原值未变不发请求；改值后仅提交 target_codes（不联动 target_name）
  assert.equal(vm.sheetDirectTextValue(vm.list[0], 'target_codes'), 'X&Y')
  vm.onSheetEditActived({ row: vm.list[0], column: { field: 'target_codes' } })
  assert.equal(vm.list[0].target_codes, 'X&Y')
  await vm.finishSheetEdit({ row: vm.list[0], column: { field: 'target_codes' } })
  assert.deepEqual(calls, [])
  assert.deepEqual(vm.list[0].target_codes, ['X', 'Y'])

  vm.onSheetEditActived({ row: vm.list[0], column: { field: 'target_codes' } })
  vm.list[0].target_codes = 'A&B'
  await vm.finishSheetEdit({ row: vm.list[0], column: { field: 'target_codes' } })
  assert.deepEqual(calls, [{ id: 1, target_codes: 'A&B', _expected: { target_codes: ['X', 'Y'] } }])
  assert.deepEqual(vm.list[0].target_codes, ['A', 'B'])

  // target_name 单独编辑不连带 target_codes，不走靶点库解析
  vm.onSheetEditActived({ row: vm.list[0], column: { field: 'target_name' } })
  vm.list[0].target_name = '自定义靶点'
  await vm.finishSheetEdit({ row: vm.list[0], column: { field: 'target_name' } })
  assert.deepEqual(calls.at(-1), { id: 1, target_name: '自定义靶点', _expected: { target_name: '名称' } })
  assert.deepEqual(vm.list[0].target_codes, ['A', 'B'])
})

test('Excel 多行粘贴、清空与撤回：批量 _expected 原值、乱序按 id 回补、getList({ flushEditor: false }) 不自锁死', async () => {
  const batches = []
  let listCalls = 0
  let serverRows = [
    { id: 1, group_a_order_id: 'AGR-1', system_order_no: 'A', target_name: '名称', target_codes: ['X', 'Y'], status: '待构建', start_date: null, conclude_date: null, files: [] },
    { id: 2, group_a_order_id: 'AGR-2', system_order_no: 'B', target_name: '靶点B', target_codes: ['Z'], status: '构建中', start_date: '2026-01-02', conclude_date: null, files: [] },
  ]
  const vm = page([PAGE, EDIT], {
    batchSaveGroupAOrders: async ({ items }) => {
      batches.push(structuredClone(items))
      const saved = items.map((item) => {
        const row = serverRows.find((r) => r.id === item.id)
        const next = { ...row }
        for (const [key, val] of Object.entries(item)) {
          if (key === 'id' || key === '_expected') continue
          next[key] = key === 'target_codes'
            ? (val ? String(val).split('&').filter(Boolean) : [])
            : val
        }
        serverRows = serverRows.map((r) => (r.id === item.id ? next : r))
        return next
      })
      // 故意倒序返回，验证按 id 回补而不是按数组下标
      return { items: [...saved].reverse() }
    },
    fetchGroupAList: async () => {
      listCalls += 1
      return { page: 1, total: 2, items: structuredClone(serverRows) }
    },
    ElMessage: { success() {}, warning() {}, info() {} },
    ElMessageBox: { confirm: async () => 'confirm' },
  })
  vm.discardDrawer()
  vm.viewMode = EXCEL_VIEW
  vm.list = structuredClone(serverRows)
  vm.list.forEach((row) => vm.updateRowBaseline(row))

  // 多行粘贴：含 target_name、target_codes（以及只读列 status 应被跳过），并在 pendingSheetOps 内安全刷新 getList 而不死锁
  const ok = await vm.saveSheetCells([
    { rowIndex: 0, key: 'target_name', text: 'PD-1' },
    { rowIndex: 0, key: 'target_codes', text: 'T1&T2' },
    { rowIndex: 0, key: 'status', text: '结题' },
    { rowIndex: 1, key: 'target_name', text: 'PD-L1' },
    { rowIndex: 1, key: 'target_codes', text: 'T3' },
  ], { action: '粘贴', skipLocked: true })
  assert.equal(ok, true)
  assert.equal(vm.batchSaving, false)
  assert.equal(vm.pendingSheetOps.size, 0)
  assert.equal(listCalls, 1)
  assert.deepEqual(batches[0], [
    {
      id: 1,
      target_name: 'PD-1',
      target_codes: 'T1&T2',
      _expected: { target_name: '名称', target_codes: ['X', 'Y'] },
    },
    {
      id: 2,
      target_name: 'PD-L1',
      target_codes: 'T3',
      _expected: { target_name: '靶点B', target_codes: ['Z'] },
    },
  ])
  assert.equal(vm.list[0].target_name, 'PD-1')
  assert.deepEqual(vm.list[0].target_codes, ['T1', 'T2'])
  assert.equal(vm.list[0].status, '待构建')
  assert.equal(vm.list[1].target_name, 'PD-L1')
  assert.deepEqual(vm.list[1].target_codes, ['T3'])

  // Ctrl+Z 撤回：按原文字发批保存，并带最新基线 _expected
  await vm.undoSheetEdit()
  assert.deepEqual(batches[1], [
    {
      id: 1,
      target_name: '名称',
      target_codes: 'X&Y',
      _expected: { target_name: 'PD-1', target_codes: ['T1', 'T2'] },
    },
    {
      id: 2,
      target_name: '靶点B',
      target_codes: 'Z',
      _expected: { target_name: 'PD-L1', target_codes: ['T3'] },
    },
  ])
  assert.equal(vm.list[0].target_name, '名称')
  assert.deepEqual(vm.list[0].target_codes, ['X', 'Y'])

  // Delete 清空选区（跳过只读列）
  const targetColIndex = vm.sheetColumns.findIndex((col) => col.key === 'target_codes')
  vm.sheetRange = { r1: 0, c1: targetColIndex, r2: 1, c2: targetColIndex }
  await vm.clearSelectedSheetCells()
  assert.deepEqual(batches[2], [
    { id: 1, target_codes: null, _expected: { target_codes: ['X', 'Y'] } },
    { id: 2, target_codes: null, _expected: { target_codes: ['Z'] } },
  ])
  assert.deepEqual(vm.list[0].target_codes, [])
  assert.deepEqual(vm.list[1].target_codes, [])

  // 多行备注粘贴保留换行
  const remarkOk = await vm.saveSheetCells([
    { rowIndex: 0, key: 'detection_remark', text: '备注第一行\n备注第二行' },
  ], { action: '粘贴', skipLocked: true })
  assert.equal(remarkOk, true)
  assert.equal(batches[3][0].detection_remark, '备注第一行\n备注第二行')
  assert.equal(vm.list[0].detection_remark, '备注第一行\n备注第二行')
})

test('Excel 键入续写、单格保存失败回退基线且不记撤回、整批 409 冲突不污染原行也不自锁死', async () => {
  let singleFail = true
  let batchFail = true
  let silentReloads = 0
  const vm = page([PAGE, EDIT], {
    notifyApiError() {},
    saveGroupAOrder: async (payload) => {
      if (singleFail) {
        const err = new Error('记录已被其他用户修改')
        err.status = 409
        throw err
      }
      return payload
    },
    batchSaveGroupAOrders: async ({ items }) => {
      if (batchFail) {
        const err = new Error('批量记录已被修改')
        err.status = 409
        throw err
      }
      return { items }
    },
    fetchGroupAList: async () => {
      silentReloads += 1
      return {
        page: 1,
        total: 2,
        items: [
          { id: 1, group_a_order_id: 'AGR-1', system_order_no: 'A', target_name: '名称', target_codes: ['X', 'Y'], status: '待构建', files: [] },
          { id: 2, group_a_order_id: 'AGR-2', system_order_no: 'B', target_name: '靶点B', target_codes: ['Z'], status: '构建中', files: [] },
        ],
      }
    },
  })
  vm.discardDrawer()
  vm.viewMode = EXCEL_VIEW

  // 键盘直接键入：普通文本与 target_codes 均按当前显示文本续写
  const codesCol = vm.sheetColumns.findIndex((col) => col.key === 'target_codes')
  vm.pasteAnchor = { rowIndex: 0, colKey: 'target_codes' }
  vm.sheetRange = { r1: 0, c1: codesCol, r2: 0, c2: codesCol }
  await vm.startSheetTextEdit({ key: 'Z', preventDefault() {}, stopPropagation() {} }, 'character', 'Z')
  assert.equal(vm.list[0].target_codes, 'X&YZ')
  vm.cancelSheetEdit()
  assert.deepEqual(vm.list[0].target_codes, ['X', 'Y'])

  // Excel 单格编辑提交失败（409）：立即回退到原基线，不记录撤回，静默刷新不死锁
  vm.onSheetEditActived({ row: vm.list[0], column: { field: 'system_order_no' } })
  vm.list[0].system_order_no = '冲突值'
  await vm.finishSheetEditWithUndo({ row: vm.list[0], column: { field: 'system_order_no' } })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(vm.list[0].system_order_no, 'A')
  assert.equal(vm.sheetUndoStack.length, 0)
  assert.equal(silentReloads, 1)

  // Excel 整批保存 409 冲突：不改动行数据、不记录撤回、不自锁死、静默拉取最新列表
  const batchOk = await vm.saveSheetCells([
    { rowIndex: 0, key: 'system_order_no', text: '批改1' },
    { rowIndex: 1, key: 'system_order_no', text: '批改2' },
  ], { action: '粘贴', skipLocked: true })
  assert.equal(batchOk, false)
  assert.equal(vm.batchSaving, false)
  assert.equal(vm.pendingSheetOps.size, 0)
  assert.equal(vm.list[0].system_order_no, 'A')
  assert.equal(vm.list[1].system_order_no, 'B')
  assert.equal(vm.sheetUndoStack.length, 0)
  assert.equal(silentReloads, 2)

  // 进行中的 Excel 批量保存未完成前，点「详情」必须等待它完成；失败则不开抽屉
  const gate = Promise.withResolvers()
  const failedTask = gate.promise
  vm.pendingSheetOps.add(failedTask)
  const opening = vm.openDetail(vm.list[1])
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(vm.drawerVisible, false)
  gate.resolve(false)
  await opening
  vm.pendingSheetOps.delete(failedTask)
  assert.equal(vm.drawerVisible, false)

  // 进行中的 Excel 批量保存成功后，点「详情」顺利打开同一抽屉
  const okGate = Promise.withResolvers()
  const okTask = okGate.promise
  vm.pendingSheetOps.add(okTask)
  const openingOk = vm.openDetail(vm.list[1])
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(vm.drawerVisible, false)
  okGate.resolve(true)
  await openingOk
  vm.pendingSheetOps.delete(okTask)
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingId, 2)
})

test('视图切换、翻页、重置、切行与离页均等待已有保存，失败留在原处', async () => {
  let failSave = true
  let fetchCount = 0
  const vm = page([PAGE, EDIT], {
    notifyApiError() {},
    saveGroupAOrder: async (payload) => {
      if (failSave) throw new Error('保存失败')
      return payload
    },
    fetchGroupAList: async (query) => {
      fetchCount += 1
      return { page: query.page, limit: query.limit, total: 40, items: structuredClone(vm.list) }
    },
  })
  vm.onPageLoaded({ page: 1, limit: 20 })
  vm.listQuery.keyword = '保留条件'
  vm.headerFilters = { pm: { values: ['张三'] } }
  vm.loadedFilters = { query: { ...vm.listQuery }, headers: { ...vm.headerFilters } }

  // 抽屉有未保存失败草稿时：切换视图、重置、翻页、切行、离页全部留在原处
  vm.field('system_order_no').props.onInput('未存草稿')
  await vm.toggleViewMode()
  assert.equal(vm.viewMode, WORKBENCH_VIEW)
  assert.equal(await vm.reset(), false)
  assert.equal(vm.listQuery.keyword, '保留条件')
  assert.deepEqual(vm.headerFilters, { pm: { values: ['张三'] } })
  vm.listQuery.page = 2
  assert.equal(await vm.getList(), false)
  assert.equal(vm.listQuery.page, 1)
  assert.equal(fetchCount, 0)
  await vm.openDetail(vm.list[1])
  assert.equal(vm.editingId, 1)
  assert.equal(await vm.prepareRouteLeave(), false)

  // 保存恢复成功后：切换视图、重置与切行顺利放行
  failSave = false
  await vm.toggleViewMode()
  assert.equal(vm.viewMode, EXCEL_VIEW)
  assert.equal(vm.drawerVisible, false)

  // Excel 进行中的批量保存失败时，切回工作台留在 Excel
  const failedOp = Promise.resolve(false)
  vm.pendingSheetOps.add(failedOp)
  await vm.toggleViewMode()
  assert.equal(vm.viewMode, EXCEL_VIEW)
  vm.pendingSheetOps.delete(failedOp)

  // Excel 批量保存成功后，切回工作台、重置（保留 limit 和当前视图）均正常放行
  vm.listQuery.limit = 50
  await vm.reset()
  assert.equal(vm.viewMode, EXCEL_VIEW)
  assert.equal(vm.listQuery.limit, 50)
  assert.equal(vm.listQuery.page, 1)
  assert.equal(vm.listQuery.keyword, '')
  assert.deepEqual(vm.headerFilters, {})
  assert.equal(fetchCount, 1)

  await vm.toggleViewMode()
  assert.equal(vm.viewMode, WORKBENCH_VIEW)
})
