import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import test from 'node:test'
import { compileFunction } from 'node:vm'

import { computed, defineComponent, nextTick, reactive, ref, watch } from 'vue'
import { babelParse, compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { setCachedFeatureFilter } from '../../router/featureFilter.ts'
import { routeAccessRoles } from '../../utils/molecularManage.ts'

const directory = new URL('../../router/routes/modules/', import.meta.url)
const routes = []
for (const file of readdirSync(directory).filter((name) => name.endsWith('.ts'))) {
  routes.push(...(await import(new URL(file, directory))).default)
}
globalThis.__TEST_ACCESS_ROUTES__ = routes
const home = await import('./home-data.ts')
const { createAccessChecker, getLocalizedQuickNavPresets, quickNavSlots } = home
const menu = (path, options = {}) => ({ path, name: path, children: [], ...options })
const allow = () => true
const paths = (items) => items.map((item) => item.url)

test('按实际菜单顺序列出三级页面，隐藏详情、旧跳转、未开放页、空目录和重复项不展开', () => {
  setCachedFeatureFilter(new Map(), false)
  function menus(items) {
    return items.map((route) => menu(route.path, {
      name: route.meta.title, children: menus(route.children ?? []),
    }))
  }
  const candidates = getLocalizedQuickNavPresets([
    menu('/system/features', { name: '功能设置' }),
    menu('/serum'), menu('/molecular-cell/lnp'), menu('/unknown'),
    ...menus(routes.filter((route) => route.name !== 'Profile')),
  ], allow, true)
  const urls = paths(candidates)
  assert.equal(candidates[0].title, '功能设置')
  assert.equal(urls.length, new Set(urls).size)
  for (const url of ['/serum/blocking', '/serum/lnp-handoff', '/discovery/phage', '/discovery/legacy-workbench',
    '/molecular-cell/group-b', '/molecular-cell/lnp-weekly', '/molecular-cell/mrna-library',
    '/molecular-cell/cell-checkout', '/system/features', '/profile']) {
    assert.ok(urls.includes(url), url)
  }
  for (const url of ['/home', '/serum', '/serum/detail', '/molecular-cell/lnp', '/unknown',
    '/discovery/flow-pending', '/antibody-assay', '/cell-line-order']) {
    assert.ok(!urls.includes(url), url)
  }
  assert.deepEqual(home.defaultQuickNavChoices(candidates), [
    'serum-list', 'discovery-synthesis', 'system', 'titer-order-list', 'profile', 'target-library',
  ])
})

test('预览页在侧栏保留，不占快捷入口，旧的起始页设置回退到首页', (t) => {
  setCachedFeatureFilter(new Map(), false)
  const group = routes.find(route => route.name === 'CellLineConstruction')
  const presets = getLocalizedQuickNavPresets(group.children.map(route => menu(route.path)), allow, false)
  assert.deepEqual(paths(presets), ['/cell-line-construction/orders'])
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: () => JSON.stringify({ path: '/cell-line-construction/inventory' }),
  } })
  t.after(() => original ? Object.defineProperty(globalThis, 'localStorage', original) : delete globalThis.localStorage)
  assert.equal(home.resolveUserStartPath('/home', allow), '/home')
  assert.equal(home.canAccessStartPath('/cell-line-construction/query', allow), false)
  assert.equal(home.canAccessStartPath('/cell-line-construction/orders', allow), true)
})

test('预设沿用原翻译和图标，新增入口取菜单名称和图标', () => {
  setCachedFeatureFilter(new Map(), false)
  const presets = getLocalizedQuickNavPresets([
    menu('/system/features', { name: '功能设置', icon: 'lucide:settings' }),
    menu('/system/user-permission', { name: '用户权限', icon: 'lucide:user' }),
    menu('/serum/list', { name: '实验列表', icon: 'lucide:list' }),
  ], allow, true)
  assert.deepEqual(presets.map(({ presetId, title, icon }) => [presetId, title, icon]), [
    ['/system/features', '功能设置', 'lucide:settings'],
    ['system', 'page.home.presetSystemTitle', 'lucide:shield'],
    ['serum-list', 'page.home.presetSerumTitle', 'lucide:flask-conical'],
    ['profile', 'page.home.presetProfileTitle', 'lucide:users'],
  ])
})

test('已授权菜单与页面权限、父子开关取交集，不回退静态清单', () => {
  const menus = [
    menu('/system', { children: [menu('/system/features'), menu('/system/user-permission')] }),
    menu('/serum', { disabled: true, children: [menu('/serum/list')] }),
    menu('/atlas/targets', { show: false }), menu('/discovery/ngs', { disabled: true }),
  ]
  setCachedFeatureFilter(new Map(), false)
  assert.deepEqual(getLocalizedQuickNavPresets([], allow, false), [])
  assert.deepEqual(getLocalizedQuickNavPresets([menu('/profile', { disabled: true })], allow, true), [])
  const check = createAccessChecker(['system.page.feature'])
  assert.deepEqual(paths(getLocalizedQuickNavPresets(menus, allow, false)),
    ['/system/features', '/system/user-permission'])
  assert.deepEqual(home.defaultQuickNavChoices(getLocalizedQuickNavPresets(menus, check, false)),
    ['/system/features'])
  for (const code of ['menu.system', 'menu.system.features']) {
    setCachedFeatureFilter(new Map([[code, { enabled: false, visible: true }]]), false)
    assert.deepEqual(getLocalizedQuickNavPresets(menus, check, false), [])
  }
  setCachedFeatureFilter(new Map(), true)
  assert.deepEqual(getLocalizedQuickNavPresets(menus, allow, false), [])
})

test('旧 ID、空位、自定义项与旧路径按原位恢复，未开放、外链及无权项不产生可点击地址', () => {
  setCachedFeatureFilter(new Map(), false)
  const presets = getLocalizedQuickNavPresets([
    menu('/serum/list'), menu('/discovery/synthesis-progress'), menu('/system/features'),
  ], allow, false)
  const choices = ['system', 'serum-list', null, '/antibody-assay', '/system/features',
    { title: '我的入口', url: '/serum/list' }]
  const slots = quickNavSlots(choices, presets)
  assert.deepEqual(paths(slots), [undefined, '/serum/list', undefined,
    '/discovery/synthesis-progress', '/system/features', '/serum/list'])
  assert.equal(slots[5].title, '我的入口')
  assert.equal(slots[0].disabled, true)
  assert.ok(!slots[2].disabled)
  assert.ok(home.canAccessStartPath('/antibody-assay', allow))
  assert.ok(!home.canAccessStartPath('/antibody-assay', createAccessChecker([])))
  assert.ok(!home.canAccessStartPath('/cell-line-order', allow))
  for (const slot of quickNavSlots(['analytics', 'literature', 'announcements', '/cell-line-order',
    { presetId: 'serum-list', url: '//example.invalid' }, { url: '/serum/list', comingSoon: true }], presets)) {
    assert.equal(slot.disabled, true)
    assert.equal(home.quickNavSlotPath(slot), null)
  }
})

// 编译首页实际组件，只替换宿主状态、消息和跳转，不挂载浏览器。
function setupNav(store, pushes) {
  const filename = 'components/HomeQuickNav.vue'
  const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  assert.deepEqual(errors, [])
  const { content, bindings } = compileScript(descriptor, { id: filename, genDefaultAs: 'page' })
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ id: filename, filename, source,
    compilerOptions: { bindingMetadata: bindings, expressionPlugins: ['typescript'] } }).errors, [])
  assert.match(source, /:disabled="slot.disabled/)
  const mocks = {
    ...home, computed, ref, watch, _defineComponent: defineComponent, routeAccessRoles,
    preferences: { app: { locale: 'zh-CN' } }, $t: (key) => key,
    HOME_QUICK_NAV_STORAGE_KEY: 'slots', useAccessStore: () => store, useUserStore: () => ({}),
    useRouter: () => ({ push: (path) => pushes.push(path) }), ElMessage: { warning() {}, success() {} },
  }
  const script = stripTypeScriptTypes(content)
  const body = babelParse(script, { sourceType: 'module' }).program.body
  const args = {}
  const code = []
  for (const node of body) {
    if (node.type === 'ImportDeclaration') {
      for (const { local } of node.specifiers) args[local.name] = mocks[local.name]
    } else code.push(script.slice(node.start, node.end))
  }
  const page = compileFunction(`${code.join('\n')}\nreturn page`, Object.keys(args))(...Object.values(args))
  return page.setup({}, { expose() {} })
}

test('弹窗打开后撤权或关停：不能点击、拖入或设为默认页；保存不打乱其余位置', async (t) => {
  setCachedFeatureFilter(new Map(), false)
  const custom = { title: '我的入口', url: '/serum/list' }
  const data = new Map([
    ['slots', JSON.stringify([custom, null, '/system/features', '/antibody-assay'])],
    ['test-start-page', JSON.stringify({ path: '/antibody-assay' })],
  ])
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: (key) => data.get(key), setItem: (key, value) => data.set(key, value),
    removeItem: (key) => data.delete(key),
  } })
  t.after(() => original ? Object.defineProperty(globalThis, 'localStorage', original) : delete globalThis.localStorage)
  const store = reactive({
    accessMenus: [menu('/serum/list'), menu('/system/features'), menu('/discovery/synthesis-progress')],
    accessRoutes: routes, isAccessChecked: true,
    accessCodes: ['serum.page.list', 'system.page.feature', 'discovery.page.synthesis_progress'],
  })
  const pushes = []
  const vm = setupNav(store, pushes)
  vm.openCustomize()
  await nextTick()
  assert.equal(vm.isSlotStartPage(3), true)
  const previous = vm.slots.value
  vm.onActivate(previous[0])
  vm.dragPresetId.value = '/system/features'
  store.accessMenus[1].disabled = true
  vm.onSlotDrop(1)
  vm.onPresetClick('/system/features')
  assert.equal(vm.draft.value[1].url, undefined)
  assert.equal(vm.slots.value[2].disabled, true)
  vm.onActivate(previous[2])
  vm.toggleSlotStartPage(2)
  assert.equal(vm.isSlotStartPage(3), true)
  assert.equal(home.resolveUserStartPath('/home', allow), '/discovery/synthesis-progress')
  setCachedFeatureFilter(new Map([['menu.discovery', { enabled: true, visible: false }]]), false)
  assert.equal(home.resolveUserStartPath('/home', allow), '/discovery/synthesis-progress')
  setCachedFeatureFilter(new Map([['menu.antibody_detection', { enabled: true, visible: false }]]), false)
  vm.onActivate(previous[3])
  assert.equal(home.resolveUserStartPath('/home', allow), '/home')
  assert.deepEqual(pushes, ['/serum/list'])
  vm.saveCustomize()
  assert.deepEqual(JSON.parse(data.get('slots')), [custom, null, null, null, null, null])
  assert.equal(data.has('test-start-page'), false)
})
