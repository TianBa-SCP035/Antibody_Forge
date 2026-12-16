import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { registerHooks } from 'node:module'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { nextTick, reactive } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'

import * as schema from '../../../components/workbench/fieldSchema.js'
import workbenchCrudMixin from '../../../components/workbench/workbenchCrudMixin.js'
import workbenchDrawerMixin from '../../../components/workbench/workbenchDrawerMixin.js'
import workbenchHeaderMenuMixin from '../../../components/workbench/workbenchHeaderMenu.js'
import { listPageMixin, listRequestMixin } from '../../../utils/listPage.js'

// 本文件只隔离浏览器样式、偏好存储和网络，实际执行工作台的单格、粘贴、抽屉及翻页逻辑。
const hooks = registerHooks({
  resolve(id, context, next) {
    if (id === './shiftHeld') return { shortCircuit: true, url: 'data:text/javascript,' }
    if (id === '#/constants/storageKeys' && context.parentURL.endsWith('/viewMode.ts')) {
      return { shortCircuit: true, url: 'data:text/javascript,export const WORKBENCH_VIEW_MODE_PREFIX="test:"' }
    }
    if (id === '#/api/request') {
      return { shortCircuit: true, url: 'data:text/javascript,export const requestClient={},skipGlobalErrorHandler={}' }
    }
    return next(id, context)
  },
})
const { default: workbenchExcelMixin } = await import('../../../components/workbench/workbenchExcelMixin.js')
const { orderListHeaders } = await import('../orderListHeaders.js')
hooks.deregister()

const source = (file) => readFileSync(new URL(file, import.meta.url), 'utf8')
const columns = runInNewContext(
  `${source('./mrnaColumns.js').replace(/^import .*$/m, '').replaceAll('export const ', 'const ')}
   ;({ FIELDS, HEADER_MENU_COLUMNS, MRNA_CATEGORIES, MRNA_VIEW_PREFS_KEY, SHEET_COLUMN_ORDER, SHEET_COLUMNS, SHEET_EDITABLE })`,
  { ...schema, createColumnOrder: () => null },
)
const { descriptor } = parse(source('./MrnaLibrary.vue'))
const { scriptAst } = compileScript(descriptor, { id: 'mrna' })
const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
const bindings = Object.fromEntries(imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}])))
const script = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
const copy = (value) => JSON.parse(JSON.stringify(value))
const row = (id) => ({ id, project_code: `P${id}`, library_no: `M${id}`, target_name: null, locations: [], location_text: '' })

function page(api = {}) {
  const options = runInNewContext(`${script}\npage`, {
    ...bindings, ...columns, listPageMixin, workbenchDrawerMixin, workbenchCrudMixin, workbenchExcelMixin,
    workbenchHeaderMenuMixin, orderListHeaders, ElMessage: { warning() {} },
  })
  options.workbenchApi = { ...options.workbenchApi, ...api }
  const vm = reactive({ $options: options, $nextTick: nextTick, sheetUndoStack: [] })
  for (const mixin of [listRequestMixin, workbenchExcelMixin.mixins[0], ...options.mixins, options]) {
    Object.assign(vm, mixin.data?.call(vm), mixin.methods)
    for (const [key, get] of Object.entries(mixin.computed || {})) {
      if (key !== 'canEdit') Object.defineProperty(vm, key, { get, configurable: true })
    }
  }
  listRequestMixin.created.call(vm)
  Object.assign(vm, {
    canEdit: true, sheetColumns: columns.SHEET_COLUMNS, list: [row(1), row(2)],
    loadDetailQc() {}, clearSheetRange() {}, scheduleSheetRangePaint() {},
  })
  vm.acceptListRows()
  return vm
}

test.beforeEach(() => {
  globalThis.HTMLElement = class {}
  globalThis.HTMLInputElement = class extends HTMLElement {}
  globalThis.document = { activeElement: null }
})
test.afterEach(() => {
  delete globalThis.HTMLElement
  delete globalThis.HTMLInputElement
  delete globalThis.document
})

test('抽屉失焦、切行共用同一笔保存，排队的新输入取前一笔成功后的基线', async () => {
  const requests = []
  const first = Promise.withResolvers()
  const vm = page({
    save(payload) {
      requests.push(copy(payload))
      return requests.length === 1 ? first.promise : { ...row(1), project_code: payload.project_code }
    },
  })
  await vm.openDrawer(vm.list[0])
  const original = vm.list[0]
  vm.editingRow.project_code = 'A'
  const pending = vm.saveManual('project_code')
  await nextTick()
  vm.editingRow.project_code = 'B'
  const change = vm.openDrawer(vm.list[1])
  assert.equal(vm.editingId, 1)
  first.resolve({ ...row(1), project_code: 'A' })
  await Promise.all([pending, change])
  assert.deepEqual(requests, [
    { id: 1, project_code: 'A', _expected: { project_code: 'P1' } },
    { id: 1, project_code: 'B', _expected: { project_code: 'A' } },
  ])
  assert.equal(vm.list[0], original)
  assert.equal(vm.list[0].project_code, 'B')
  assert.equal(vm.editingId, 2)
})

test('慢回包到达前手动改回最初的值，仍按最新基线提交第二笔', async () => {
  const first = Promise.withResolvers()
  const requests = []
  const vm = page({
    save(payload) {
      requests.push(copy(payload))
      return requests.length === 1 ? first.promise : row(1)
    },
  })
  await vm.openDrawer(vm.list[0])
  vm.editingRow.project_code = '临时值'
  const saving = vm.saveManual('project_code')
  await nextTick()
  vm.editingRow.project_code = 'P1'
  const reverting = vm.saveManual('project_code')
  first.resolve({ ...row(1), project_code: '临时值' })
  await Promise.all([saving, reverting])
  assert.deepEqual(requests[1], { id: 1, project_code: 'P1', _expected: { project_code: '临时值' } })
  assert.equal(vm.editingRow.project_code, 'P1')
})

test('Excel 单格和多格使用入库基线，位置统一用 locations 数组核对', async () => {
  const saved = []
  const vm = page({
    save(payload) {
      saved.push(copy(payload))
      return { ...row(1), target_name: '文本' }
    },
    saveBatch({ items }) {
      saved.push(copy(items))
      return { items: [row(1), row(2)] }
    },
    list: () => ({ items: [row(1), row(2)], total: 2, page: 1 }),
  })
  const item = vm.list[0]
  vm.sheetEditOriginal = vm.createSheetEditOriginal(item, 'target_name')
  item.target_name = '文本'
  await vm.finishSheetEdit({ row: item, column: { field: 'target_name' } })
  assert.equal(await vm.saveSheetCells([
    { rowIndex: 0, key: 'location_text', text: '位置甲' },
    { rowIndex: 1, key: 'project_code', text: '新值' },
  ], { action: '粘贴' }), true)
  assert.deepEqual(saved, [
    { id: 1, target_name: '文本', _expected: { target_name: null } },
    [
      { id: 1, locations: '位置甲', _expected: { locations: [] } },
      { id: 2, project_code: '新值', _expected: { project_code: 'P2' } },
    ],
  ])
})

test('翻页先补存位置及名称，采用服务端修正的页码，关掉已离开列表的抽屉', async () => {
  const events = []
  const vm = page({
    save(payload) {
      events.push(copy(payload))
      return { ...row(1), target_name: '新名称', locations: ['甲', '乙'], location_text: '甲、乙' }
    },
    list(query) {
      events.push(query.page)
      return { items: [row(2)], total: 2, page: 2, limit: 1, stats: { alert: 1 } }
    },
  })
  await vm.openDrawer(vm.list[0])
  vm.editingRow.locations = '甲，乙'
  vm.editingRow.target_name = '新名称'
  vm.listQuery.page = 9
  assert.equal(await vm.getList(), true)
  assert.deepEqual(events, [
    { id: 1, target_name: '新名称', _expected: { target_name: null } },
    { id: 1, locations: ['甲', '乙'], _expected: { locations: [] } },
    9,
  ])
  assert.equal(vm.listQuery.page, 2)
  assert.equal(vm.listQuery.limit, 1)
  assert.equal(vm.alertCount, 1)
  assert.equal(vm.drawerVisible, false)
  assert.equal(vm.editingRow, null)
})

test('排序字段保存后静默重算，不抢新输入框焦点；更早发出的列表响应失效', async () => {
  const stale = Promise.withResolvers()
  let count = 0
  const vm = page({
    save: () => ({ ...row(1), project_code: '新值' }),
    list: () => ++count === 1 ? stale.promise : {
      items: [row(2), { ...row(1), project_code: '新值', library_no: 'M9' }], total: 2,
    },
  })
  await vm.openDrawer(vm.list[0])
  vm.listQuery.sort_field = 'project_code'
  const old = vm.getList({ silent: true, flushEditor: false })
  vm.editingRow.project_code = '新值'
  const saving = vm.saveManual('project_code')
  vm.editingRow.library_no = '正在输入'
  let blurs = 0
  document.activeElement = Object.assign(new HTMLInputElement(), {
    closest: (selector) => selector === '.el-drawer' ? {} : null,
    blur: () => { blurs += 1 },
  })
  await saving
  stale.resolve({ items: [], total: 0 })
  assert.equal(await old, false)
  assert.equal(blurs, 0)
  assert.equal(vm.list[0].id, 2)
  assert.equal(vm.editingRow.library_no, '正在输入')
  assert.equal(vm.rowSavePayload(vm.editingRow, ['library_no'])._expected.library_no, 'M1')
})

test('无筛选的 Excel 更新也不能被更早的静默刷新回滚', async () => {
  const old = Promise.withResolvers()
  const updated = { ...row(1), project_code: '最新' }
  let count = 0
  const vm = page({
    save: () => updated,
    list: () => ++count === 1 ? old.promise : { items: [updated], total: 1 },
  })
  const loading = vm.getList({ silent: true, flushEditor: false })
  vm.list[0].project_code = '最新'
  await vm.persistRow(vm.list[0], 'project_code')
  old.resolve({ items: [row(1)], total: 1 })
  assert.equal(await loading, false)
  assert.equal(vm.list[0].project_code, '最新')
  assert.equal(vm.rowBaselines.get(1).project_code, '最新')
})

test('冲突时只发送一次，回读最新值并阻止切行', async () => {
  let count = 0
  const vm = page({
    save() { count += 1; throw Object.assign(new Error('conflict'), { status: 409 }) },
    list: () => ({ items: [{ ...row(1), project_code: '别人修改' }, row(2)], total: 2 }),
  })
  await vm.openDrawer(vm.list[0])
  vm.editingRow.project_code = '自己修改'
  await vm.openDrawer(vm.list[1])
  assert.equal(count, 1)
  assert.equal(vm.editingId, 1)
  assert.equal(vm.editingRow.project_code, '别人修改')
  assert.deepEqual(copy(vm.drawerDirtyFields()), [])
})

test('库存路由切换复用现有保存队列，失败不自动重发或关闭详情', async () => {
  const request = Promise.withResolvers()
  let calls = 0
  const vm = page({
    save() { calls += 1; return request.promise },
    list: () => ({ items: [row(1), row(2)], total: 2 }),
  })
  await vm.openDrawer(vm.list[0])
  vm.editingRow.project_code = '未保存输入'
  const saving = vm.saveManual('project_code')
  const navigation = vm.prepareRouteLeave()
  request.reject(new Error('保存失败'))
  await saving
  assert.equal(await navigation, false)
  assert.equal(calls, 1)
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingId, 1)
})

test('抽屉改浓度或入库总量后同步推进自动带出的下单量基线，校验库编号与出库量大于零', async () => {
  const vm = page({
    save(payload) {
      return {
        ...row(1),
        conc: payload.conc ?? '1.0',
        order_qty: '300',
        tube_volume: '136',
        tube_count: '2',
        total_volume: '272.0',
        inbound_total: '272',
        stock_total: '272',
        stock_alert: false,
      }
    },
  })
  await vm.openDrawer(vm.list[0])
  vm.editingRow.conc = '1.0'
  await vm.saveManual('conc')
  assert.equal(vm.editingRow.order_qty, '300')
  assert.equal(vm.editingRow.total_volume, '272.0')
  assert.equal(vm.rowBaselines.get(1).order_qty, '300')
  assert.equal(vm.rowBaselines.get(1).total_volume, '272.0')

  vm.editingRow.library_no = 'm123'
  assert.equal(vm.normalizeDrawerValue(vm.editingRow, 'library_no'), false)
  assert.equal(vm.editingRow.library_no, 'M1')

  vm.checkoutVisible = true
  vm.checkoutQuantity = '0.0'
  await vm.submitCheckout()
  assert.equal(vm.checkoutError, '出库量要写成大于 0 的数字')
})

test('总体积可在抽屉和表格手填，保存后带上重算的管数', async () => {
  assert.equal(columns.SHEET_EDITABLE.has('total_volume'), true)
  assert.equal(columns.SHEET_EDITABLE.has('tube_count'), false)
  assert.equal(columns.SHEET_COLUMNS.find((column) => column.key === 'total_volume').edit, 'text')
  const vm = page({
    save(payload) {
      assert.equal(payload.total_volume, '2820')
      return {
        ...row(1),
        total_volume: '2820.0',
        tube_volume: '1410.0',
        tube_count: '2',
        inbound_total: '648.6',
        locations: ['1-1-1-A1', '1-1-1-A2'],
        location_text: '1-1-1-A1、1-1-1-A2',
      }
    },
  })
  await vm.openDrawer(vm.list[0])
  assert.equal(vm.readonlyKeys.has('total_volume'), false)
  assert.equal(vm.canEditField(vm.editingRow, 'total_volume'), true)
  assert.equal(vm.sheetCellLockReason(vm.editingRow, 'total_volume'), '')
  assert.ok(vm.sheetCellLockReason(vm.editingRow, 'tube_count'))
  vm.editingRow.total_volume = '2820'
  await vm.saveManual('total_volume')
  assert.equal(vm.editingRow.total_volume, '2820.0')
  assert.equal(vm.editingRow.tube_count, '2')
  assert.deepEqual(vm.editingRow.locations, ['1-1-1-A1', '1-1-1-A2'])
  assert.equal(vm.rowBaselines.get(1).total_volume, '2820.0')
  assert.equal(vm.rowBaselines.get(1).tube_count, '2')
})
