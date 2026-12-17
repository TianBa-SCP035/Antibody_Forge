import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import test from 'node:test'
import { compileFunction } from 'node:vm'

import { computed, defineComponent, effectScope, reactive, ref, watch } from 'vue'
import { babelParse, compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { canAccessRoutePath } from '../../router/routeAccess.ts'
import routes from '../../router/routes/modules/lingxi.ts'
import { hasAccessCode } from '../../utils/accessCode.ts'
import { routeAccessRoles } from '../../utils/molecularManage.ts'

const permission = 'system.page.lingxi'
const code = 'menu.lingxi'
const read = file => readFileSync(new URL(file, import.meta.url), 'utf8')
const filename = 'Lingxi.vue'
const { descriptor } = parse(read(filename), { filename })
const { content, bindings } = compileScript(descriptor, { id: filename, genDefaultAs: 'page' })
const source = descriptor.template.content

test('刷新后普通用户与超管均不沿用已撤回的灵汐菜单权限', () => {
  for (const isSuperuser of [false, true]) {
    const user = { isSuperuser, accessCodes: [] }
    const roles = routeAccessRoles(user, [permission, 'system.page.feature'])
    assert.equal(roles.includes(permission), false)
    assert.equal(roles.includes('system.page.feature'), true)
    user.accessCodes = [permission]
    assert.equal(routeAccessRoles(user, []).includes(permission), true)
  }
})

test('独立菜单只认灵汐授权和明确可见的开关，不进入 Vita 首页', async () => {
  const [route] = routes
  assert.equal(route.path, '/lingxi')
  assert.equal(route.meta.featureCode, code)
  assert.deepEqual(route.meta.authority, [permission])
  assert.equal(route.meta.keepAlive, false)
  const canOpen = (granted, state) => canAccessRoutePath('/lingxi', routes, codes => codes.includes(granted), {
    stateMap: new Map(state ? [[code, state]] : []), treatMissingFeatureAsHidden: false,
  })
  const active = { enabled: true, visible: true }
  assert.equal(canOpen(permission, active), true)
  assert.equal(canOpen('system.page.feature', active), false)
  for (const state of [undefined, { enabled: true, visible: false }, { enabled: false, visible: true },
    { enabled: 'false', visible: true }]) assert.equal(canOpen(permission, state), false)
  globalThis.__TEST_ACCESS_ROUTES__ = routes
  const home = await import('../Home/home-data.ts')
  assert.equal(home.canAccessStartPath('/lingxi', () => true), false)
})

test('入口只使用原生新标签链接，不自动开窗或传业务参数', () => {
  assert.deepEqual(compileTemplate({ filename, id: filename, source,
    compilerOptions: { bindingMetadata: bindings } }).errors, [])
  assert.match(source, /独立账号登录/)
  assert.match(source, /<a\s+v-else-if="origin"\s+:href="origin"\s+target="_blank"\s+rel="noopener noreferrer"/)
  assert.match(source, /@click="retry\+\+"/)
  assert.doesNotMatch(content + source, /window\.open|<iframe|localStorage|sessionStorage/)
  const api = read('../../api/core/system.ts')
  assert.match(api, /requestClient\.post<\{ origin: string \}>\('\/lingxi\/launch', undefined, config\)/)
})

// 执行真实组件 setup 和 Vue 监听器；仅替换宿主状态和请求。
function setup(t) {
  const requests = []
  const access = reactive({ accessToken: 'first', loginExpired: false, getMenuByPath: () => ({}) })
  const user = reactive({ userInfo: { id: 1, accessCodes: [permission] } })
  const mocks = {
    _defineComponent: defineComponent, computed, ref, watch, hasAccessCode,
    useAccessStore: () => access, useUserStore: () => user, skipGlobalErrorHandler: {},
    launchLingxiApi({ signal }) {
      const pending = Promise.withResolvers()
      requests.push({ ...pending, signal })
      return pending.promise
    },
  }
  const script = stripTypeScriptTypes(content)
  const args = { window: { location: { origin: 'https://vita.example' } } }
  const code = []
  for (const node of babelParse(script, { sourceType: 'module' }).program.body) {
    if (node.type === 'ImportDeclaration') {
      for (const { local } of node.specifiers) args[local.name] = mocks[local.name]
    } else code.push(script.slice(node.start, node.end))
  }
  const page = compileFunction(`${code.join('\n')}\nreturn page`, Object.keys(args))(...Object.values(args))
  const scope = effectScope()
  t.after(() => scope.stop())
  const vm = scope.run(() => page.setup({}, { expose() {} }))
  return { access, user, requests, vm }
}

test('失败和非规范地址不产生链接，重试后才使用获准的根地址', async t => {
  const { requests, vm } = setup(t)
  assert.equal(vm.loading.value, true)
  requests[0].reject(new Error('offline'))
  await Promise.resolve()
  assert.equal(vm.loading.value, false)
  assert.equal(vm.origin.value, '')
  for (const origin of ['javascript:alert(1)', 'http://example.org', 'https://user@example.org',
    'https://example.org/p', 'https://example.org?', 'https://example.org#', 'https://vita.example']) {
    vm.retry.value++
    requests.at(-1).resolve({ origin })
    await Promise.resolve()
    assert.equal(vm.origin.value, '')
  }
  vm.retry.value++
  requests.at(-1).resolve({ origin: 'http://127.0.0.1:4318' })
  await Promise.resolve()
  assert.equal(vm.origin.value, 'http://127.0.0.1:4318')
})

test('重登作废迟到响应，换人或失去权限立即清空原地址', async t => {
  const { access, user, requests, vm } = setup(t)
  access.loginExpired = true
  assert.equal(requests[0].signal.aborted, true)
  access.accessToken = 'second'
  user.userInfo = { id: 2, accessCodes: [permission] }
  access.loginExpired = false
  assert.equal(requests.length, 2)
  requests[1].resolve({ origin: 'https://new.example' })
  requests[0].resolve({ origin: 'https://old.example' })
  await Promise.resolve()
  assert.equal(vm.origin.value, 'https://new.example')
  user.userInfo = { id: 3, accessCodes: [permission] }
  assert.equal(vm.origin.value, '')
  user.userInfo.accessCodes = []
  requests[2].resolve({ origin: 'https://old.example' })
  await Promise.resolve()
  assert.equal(vm.origin.value, '')
  assert.equal(vm.canLaunch.value, false)
})
