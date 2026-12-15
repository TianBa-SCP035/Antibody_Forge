import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import { createMemoryHistory, createRouter } from 'vue-router'

import { filterRouteTree, setCachedFeatureFilter } from '#/router/featureFilter'
import discovery from '#/router/routes/modules/discovery'
import molecular from '#/router/routes/modules/molecular-cell'
import {
  canViewManaged, CELL_CHECKOUT_READ, CELL_CHECKOUT_VIEW, CHECKOUT_READ,
  INBOUND_READ, INBOUND_VIEW, MRNA_CHECKOUT_VIEW, routeAccessRoles,
} from '#/utils/molecularManage'

const routes = [...discovery, ...molecular]
globalThis.__TEST_ACCESS_ROUTES__ = routes
const { canAccessStartPath, createAccessChecker } = await import('../Home/home-data.ts')
delete globalThis.__TEST_ACCESS_ROUTES__

// 编译页面原始插槽；不挂载组件、不运行 created，不加载业务接口。
function page(filename) {
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const { descriptor } = parse(source, { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const imports = scriptAst.filter(node => node.type === 'ImportDeclaration')
  const bindings = imports.flatMap(node => node.specifiers.map(item => [item.local.name, {}]))
  const script = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
  const { code, errors } = compileTemplate({
    source: descriptor.template.content, filename, id: filename, compilerOptions: { mode: 'function' },
  })
  assert.deepEqual(errors, [])
  const render = runInNewContext(`(function () { ${code} })()`, {
    Vue: { ...Vue, resolveComponent: name => ({ name }), resolveDirective() {}, withDirectives: node => node },
  })
  return (router, codes, focus, editingRow) => {
    const options = runInNewContext(`${script}\npage`, {
      ...Object.fromEntries(bindings), EDITABLE_KEYS: [], DATE_STAMP_KEYS: [], orderListHeaders: () => ({}),
      useUserStore: () => ({ userInfo: { accessCodes: codes } }), useAccessStore: () => ({ accessCodes: codes }),
      canAccessStartPath, createAccessChecker, routeAccessRoles,
      canViewManaged, CELL_CHECKOUT_READ, CHECKOUT_READ, INBOUND_READ,
      fieldOptionLists: () => ({}), STAT_TILES: [], statusTone() {},
      rememberSynthesisFocus: id => focus.push(['synthesis', id]),
      rememberDiscoveryFocus: id => focus.push(['discovery', id]),
    })
    const vm = {
      ...options.data(), $router: router, editingRow, listQuery: {}, viewMode: 'workbench',
      headerTop: () => ({}), handleFilter() {}, resetFilters() {},
    }
    for (const [key, method] of Object.entries(options.methods)) vm[key] = method.bind(vm)
    for (const [key, getter] of Object.entries(options.computed)) {
      if (key.startsWith('canOpen')) Object.defineProperty(vm, key, { get: getter.bind(vm) })
    }
    return render(vm, []).children
  }
}

const groupA = page('groupA/GroupAList.vue')
const detection = page('detection/DetectionSynthesisList.vue')
const cases = [
  [groupA, 'source_synthesis_no', '来源改造单', 'DiscoverySynthesisProgress', 'synthesis'],
  [groupA, 'verification_order_no', '验证单号', 'DiscoverySynthesisProgress', 'synthesis'],
  [groupA, 'transfection_order_id', '转染单号', 'TransfectionList'],
  [detection, 'source_discovery_id', '来源发现 ID', 'DiscoveryWorkbench', 'discovery'],
]

function elements(nodes) {
  return nodes.flatMap(node => Array.isArray(node.children) ? elements(node.children) : [node])
}

for (const [render, key, label, name, focusType] of cases) {
  const parent = routes.find(route => route.children?.some(child => child.name === name))
  const target = parent.children.find(child => child.name === name)
  const codes = target.meta.authority
  const hasMeta = key === 'verification_order_no' || key === 'transfection_order_id'

  function preview({ registered = true, access = codes, features = [], value = 'TEST-1' } = {}) {
    setCachedFeatureFilter(new Map(features), false)
    const router = createRouter({ history: createMemoryHistory(), routes: registered ? routes : [] })
    const calls = []
    router.push = location => calls.push(structuredClone(location))
    const row = { [key]: value }
    const root = render(router, access, calls, row)
    const [body] = root.find(node => node.type.name === 'WorkbenchTableCard').children.default()
    const drawer = root.find(node => node.type.name === 'WorkbenchDrawer').children
    const [cell] = render === groupA
      ? (body.children[0] ?? body).children.default().find(node => node.props?.label === label).children.default({ row })
      : body.children[0].children[key]({ row })
    const [field] = drawer.field({ field: { key } })
    const nodes = [cell, field]
    if (hasMeta) nodes.push(...elements(drawer.meta()).filter(node => ['button', 'span'].includes(node.type)))
    return { nodes, calls, router }
  }

  test(`${label}：列表、详情和标题保留原定位或查询参数`, () => {
    const { nodes, calls } = preview()
    assert.equal(nodes.length, hasMeta ? 3 : 2)
    for (const node of nodes) {
      assert.equal(node.type, 'button')
      node.props.onClick({ stopPropagation() {} })
      assert.deepEqual(calls.splice(0), focusType
        ? [[focusType, 'TEST-1'], { name }]
        : [{ name, query: { order: 'TEST-1' } }])
    }
  })

  test(`${label}：未注册、仅注册无权限、上级关闭或页面隐藏都只显示原编号`, () => {
    for (const options of [
      { registered: false },
      { access: ['molecular.page.group_a', 'molecular.page.detection_synthesis', 'discovery.page.ngs'] },
      { features: [[parent.meta.featureCode, { enabled: false, visible: true }]] },
      { features: [[target.meta.featureCode, { enabled: true, visible: false }]] },
    ]) {
      const { nodes, calls } = preview(options)
      assert.equal(nodes.length, hasMeta ? 3 : 2)
      for (const node of nodes) {
        assert.equal(node.type, 'span')
        assert.equal(node.children, 'TEST-1')
        node.props?.onClick?.({ stopPropagation() {} })
      }
      assert.deepEqual(calls, [])
    }
  })

  test(`${label}：空编号没有链接，点击前目标消失或功能关闭不写入定位`, () => {
    for (const value of ['', '   ', null]) {
      assert.ok(preview({ value }).nodes.every(node => node.type !== 'button'))
    }
    const { router, nodes, calls } = preview()
    setCachedFeatureFilter(new Map(), true)
    nodes[0].props.onClick({ stopPropagation() {} })
    setCachedFeatureFilter(new Map(), false)
    router.removeRoute(name)
    nodes[1].props.onClick()
    assert.deepEqual(calls, [])
  })
}

const library = page('library/LibraryConstructionList.vue')

function libraryHeader(disabled, codes = [INBOUND_VIEW, CELL_CHECKOUT_VIEW]) {
  const features = new Map(disabled ? [[disabled, { enabled: false, visible: true }]] : [])
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      ...filterRouteTree(molecular, features, false),
      { name: 'FallbackNotFound', path: '/:path(.*)*', component: {} },
    ],
  })
  const calls = []
  router.push = location => calls.push(router.resolve(location).name)
  const root = library(router, ['molecular.page.library', ...codes])
  const header = root.find(node => node.type.name === 'WorkbenchPageHeader')
  const buttons = elements(header.children.default()).filter(node => node.type.name === 'el-button')
  const clicks = Object.fromEntries(buttons.map(node => [node.children.default()[0].children.trim(), node.props.onClick]))
  const submit = root.find(node => node.type.name === 'LibraryCellCheckoutDialog').props.onSubmitted
  return { router, calls, clicks, submit }
}

test('文库页单独关闭一个目标后隐藏对应按钮，提交只跳已注册的审核页', () => {
  const inbound = libraryHeader('menu.molecular_cell.cell_checkout')
  assert.deepEqual(Object.keys(inbound.clicks), ['NGS入库记录'])
  inbound.clicks.NGS入库记录()
  inbound.submit()
  assert.deepEqual(inbound.calls, ['LibraryInbound'])

  const review = libraryHeader('menu.molecular_cell.library_inbound')
  assert.deepEqual(Object.keys(review.clicks), ['出库审核'])
  review.clicks.出库审核()
  review.submit()
  assert.deepEqual(review.calls, ['CellCheckoutReview', 'CellCheckoutReview'])
})

test('文库页渲染后移除路由，旧按钮和提交回调都不跳转', () => {
  const { calls, clicks, router, submit } = libraryHeader()
  router.removeRoute('LibraryInbound')
  router.removeRoute('CellCheckoutReview')
  clicks.NGS入库记录()
  clicks.出库审核()
  submit()
  assert.deepEqual(calls, [])
})

test('文库页保留查看权限，只有 mRNA 查看权限时可手动进入审核但不自动跳转', () => {
  const none = libraryHeader(null, [])
  assert.deepEqual(none.clicks, {})
  none.submit()
  assert.deepEqual(none.calls, [])
  const mrna = libraryHeader(null, [MRNA_CHECKOUT_VIEW])
  assert.deepEqual(Object.keys(mrna.clicks), ['出库审核'])
  mrna.submit()
  assert.deepEqual(mrna.calls, [])
  mrna.clicks.出库审核()
  assert.deepEqual(mrna.calls, ['CellCheckoutReview'])
})
