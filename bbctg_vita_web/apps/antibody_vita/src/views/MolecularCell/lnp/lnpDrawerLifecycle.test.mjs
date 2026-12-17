import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import * as Router from 'vue-router'

import workbenchDrawerMixin, { useDrawerRouteGuard } from '../../../components/workbench/workbenchDrawerMixin.js'
import * as calendar from '../../../utils/calendarWeek.js'

// 真实 RouterView、外层包装和 KeepAlive；不挂载表格、不触发页面请求。
const renderer = Vue.createRenderer({
  createElement: () => ({}),
  createText: () => ({}),
  createComment: () => ({}),
  insert(node, parent) { node.parent = parent },
  remove(node) { node.parent = null },
  parentNode: (node) => node.parent,
  nextSibling: () => null,
  patchProp() {},
  setText() {},
  setElementText() {},
})

const row = { id: 1, project_code: 'P1', lnp_order_id: 'L1', library_no: 'M1', owner_name: '甲' }
const week = '2026-01-05'
const names = ['LnpOrderList', 'MrnaLibrary', 'LnpWeekly']

async function mount(t, name, services = {}) {
  const filename = `${name}.vue`
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const { descriptor } = parse(source, { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const bindings = Object.fromEntries(imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}])))
  const code = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
  const notices = []
  const options = runInNewContext(`${code}\npage`, {
    ...bindings, ...Vue, ...Router, ...calendar, workbenchDrawerMixin, useDrawerRouteGuard,
    useOrderListDetailSession: () => ({ canLeave: () => true }),
    orderListHeaders: () => ({}),
    showPrepVolume: String,
    useUserStore: () => ({ userInfo: { realName: '甲' } }),
    hasAccessCode: () => true,
    canManageModule: () => false,
    canHold: () => false,
    ElMessage: { success() {}, warning: (text) => notices.push(text) },
    notifyApiError: (error) => notices.push(error.message),
    ...services,
  })
  let page
  const component = {
    ...options,
    components: {},
    mixins: name === 'MrnaLibrary' ? [{
      data: workbenchDrawerMixin.data,
      methods: {
        drawerDirtyFields: () => [],
        awaitRowSaves: async () => true,
        flushAllEdits: async () => true,
        flushEditorForAction: async () => true,
      },
    }] : [],
    methods: { ...options.methods, getList() {}, refreshAfterSave() {} },
    created() {
      page = this
      this.list = [{ ...row }]
      this.listQuery = { keyword: '保留' }
    },
    render: () => Vue.h('article'),
  }
  const away = { name: 'OtherPage', path: '/other', component: { render: () => Vue.h('aside') } }
  const router = Router.createRouter({
    history: Router.createMemoryHistory(),
    routes: [
      { name, path: '/', component: { render: () => Vue.h(component) } },
      away,
    ],
  })
  const app = renderer.createApp({
    render: () => Vue.h(Router.RouterView, null, {
      default: ({ Component, route }) => Vue.h(Vue.KeepAlive, null, () => (
        Vue.cloneVNode(Component, { key: route.fullPath })
      )),
    }),
  })
  app.use(router)
  await router.push({ name })
  app.mount({})
  t.after(() => app.unmount())
  return { page, router, away: away.name, notices }
}

for (const name of names) {
  test(`${name}：导航取消不收起，成功切换后详情收起而列表条件保留`, async (t) => {
    const { page, router, away } = await mount(t, name)
    page.drawerVisible = true
    page.editingRow = { ...row }
    if (name === 'LnpOrderList') page.applyOrder(row)
    if (name === 'LnpWeekly') page.pickedWeek = week
    const stop = router.beforeResolve(() => false)
    assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
    assert.equal(page.drawerVisible, true)
    stop()
    assert.equal(await router.push({ name: away }), undefined)
    assert.equal(page.drawerVisible, false)
    assert.equal(page.editingRow, null)
    await router.push({ name })
    assert.equal(page.drawerVisible, false)
    assert.equal(page.listQuery.keyword, '保留')
    if (name === 'LnpWeekly') assert.equal(page.pickedWeek, week)
  })
}

test('同一路由的不同页签独立校验，后台缓存页不再参与切页', async (t) => {
  const { page, router, away } = await mount(t, 'LnpOrderList')
  page.applyOrder(row)
  assert.equal(await router.push({ name: 'LnpOrderList', query: { tab: '2' } }), undefined)
  assert.equal(page.drawerVisible, false)
  page.prepareRouteLeave = () => false
  assert.equal(await router.push({ name: away }), undefined)
  assert.equal(await router.push({ name: 'LnpOrderList' }), undefined)
  assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
})

test('下单切页等待字段保存，失败保留输入、不自动重发', async (t) => {
  const target = Promise.withResolvers()
  const loadingTarget = Promise.withResolvers()
  const request = Promise.withResolvers()
  const started = Promise.withResolvers()
  let calls = 0
  const { page, router, away, notices } = await mount(t, 'LnpOrderList', {
    saveLnpOrder() { calls += 1; started.resolve(); return request.promise },
  })
  await page.openDrawer(page.list[0])
  const stop = router.beforeEach(() => {
    loadingTarget.resolve()
    return target.promise
  })
  const navigation = router.push({ name: away })
  await loadingTarget.promise
  page.editingRow.project_code = '未保存输入'
  target.resolve()
  stop()
  await started.promise
  assert.equal(page.drawerVisible, true)
  assert.equal(router.currentRoute.value.name, 'LnpOrderList')
  request.reject(new Error('保存出错'))
  assert.ok(Router.isNavigationFailure(await navigation))
  assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
  assert.equal(calls, 1)
  assert.equal(page.editingRow.project_code, '未保存输入')
  assert.ok(notices.some((text) => text.includes('未保存')))
  page.discardDraft()
  assert.equal(await router.push({ name: away }), undefined)
})

test('库存切页保护出库草稿与提交，成功切页释放图片且迟到响应不重开', async (t) => {
  const blob = Promise.withResolvers()
  const checkout = Promise.withResolvers()
  const released = []
  const { page, router, away } = await mount(t, 'MrnaLibrary', {
    fetchMrnaQc: () => ({ items: [{ id: 1 }, { id: 2 }] }),
    mrnaQcFileUrl: String,
    fetchFileBlob: () => blob.promise,
    submitMrnaCheckout: () => checkout.promise,
    URL: {
      createObjectURL: () => assert.fail('迟到的图片不应分配 URL'),
      revokeObjectURL: (url) => released.push(url),
    },
  })
  page.editingRow = { ...row }
  page.editingId = row.id
  page.drawerVisible = true
  await page.loadDetailQc(row.id)
  page.detailQc[0].objectUrl = 'blob:old'
  await page.previewQc(page.detailQc[0])
  const preview = page.previewQc(page.detailQc[1])
  await page.askCheckout()
  page.checkoutQuantity = '1'
  assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
  const submission = page.submitCheckout()
  assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
  checkout.reject(new Error('请求失败'))
  await submission
  assert.equal(page.checkoutQuantity, '1')
  page.closeCheckout()
  assert.equal(await router.push({ name: away }), undefined)
  blob.resolve({})
  await preview
  assert.equal(page.checkoutVisible, false)
  assert.equal(page.qcPreview, null)
  assert.deepEqual(released, ['blob:old'])
})

test('每周切走再切回：旧回库预览与待确认回包不会覆盖新预览', async (t) => {
  const returns = Promise.withResolvers()
  const pending = Promise.withResolvers()
  let calls = 0
  const { page, router, away } = await mount(t, 'LnpWeekly', {
    fetchLnpWeeklyReturns: () => ++calls === 1 ? returns.promise : { items: [{ weekly_id: 2 }] },
    fetchLnpWeeklyConfirmPreview: () => pending.promise,
  })
  page.weekStart = week
  const before = page.openReturn()
  const preview = page.confirmBatch()
  assert.equal(await router.push({ name: away }), undefined)
  assert.equal(page.returnVisible, false)
  await router.push({ name: 'LnpWeekly' })
  await page.openReturn()
  returns.resolve({ items: [{ weekly_id: 1 }] })
  pending.resolve({ week_start: week, items: [{ id: 1 }], preview_token: 'old' })
  await Promise.all([before, preview])
  assert.equal(page.returnRows[0].weekly_id, 2)
  assert.equal(page.previewVisible, false)
  assert.equal(page.returnLoading, false)
})

test('每周同一条记录重新打开后，旧确认回包不替换新打开的详情', async (t) => {
  const confirmation = Promise.withResolvers()
  const { page, router, away } = await mount(t, 'LnpWeekly', {
    confirmLnpWeekly: () => confirmation.promise,
  })
  page.openDrawer(page.list[0])
  const saving = page.confirmRow()
  assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
  page.setDrawerVisible(false)
  page.openDrawer(page.list[0])
  confirmation.resolve({ ...row, status: '已确认' })
  await saving
  assert.equal(page.editingRow.status, undefined)
  assert.equal(await router.push({ name: away }), undefined)
})

test('每周公式修改失败后仍阻止切页，成功保存后允许切页', async (t) => {
  let fail = true
  const { page, router, away } = await mount(t, 'LnpWeekly', {
    fetchLnpYieldFormulas: () => ({ items: [{ lipid: '甲', formula: '' }] }),
    calculateLnpYield: () => {
      if (fail) throw new Error('保存失败')
      return { calculated: 1 }
    },
  })
  page.weekStart = week
  await page.openYield()
  page.yieldRows[0].formula = '草稿'
  assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
  await page.runYield()
  assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
  assert.equal(page.yieldRows[0].formula, '草稿')
  fail = false
  await page.runYield()
  assert.equal(await router.push({ name: away }), undefined)
  assert.equal(page.yieldVisible, false)
})
