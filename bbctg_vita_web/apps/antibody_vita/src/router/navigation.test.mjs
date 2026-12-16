import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import test from 'node:test'
import { compileFunction } from 'node:vm'
import { computed, nextTick, ref } from 'vue'
import { createMemoryHistory, createRouter, isNavigationFailure, NavigationFailureType } from 'vue-router'

import drawer from '../components/workbench/workbenchDrawerMixin.js'
import { createLatestRequest } from '../utils/latestRequest.ts'

function load(file, start, end, result, mocks) {
  const source = readFileSync(new URL(file, import.meta.url), 'utf8')
  const body = source.slice(source.indexOf(start), end ? source.indexOf(end) : undefined)
  const code = stripTypeScriptTypes(body.replace('export async function', 'async function'))
  return compileFunction(`${code}\nreturn ${result}`, Object.keys(mocks))(...Object.values(mocks))
}

function setup(routes) {
  const events = []
  const messages = []
  const router = createRouter({ history: createMemoryHistory(), routes })
  const guard = load('./guard.ts', 'function setupCommonGuard', 'function setupAccessGuard', 'setupCommonGuard', {
    isNavigationFailure,
    NavigationFailureType,
    preferences: { transition: { progress: true } },
    startProgress: () => events.push('start'),
    stopProgress: () => events.push('stop'),
    ElMessage: { error: ({ message }) => { messages.push(message); events.push('error') } },
    syncMolecularMenuUnread: path => events.push(path),
  })
  guard(router)
  return { router, events, messages }
}

test('没有离页回调的工作台：首次进入和页签重新激活后都能正常切走', async t => {
  const paths = [
    '/molecular-cell/library-construction', '/molecular-cell/transfection', '/molecular-cell/group-a',
    '/discovery/workbench', '/discovery/ngs', '/serum/workbench',
  ]
  const target = '/molecular-cell/library-inbound'
  const { router, messages } = setup([...paths, target].map(path => ({ path, component: {} })))
  globalThis.document = { addEventListener() {}, removeEventListener() {} }
  t.after(() => { delete globalThis.document })

  for (const path of paths) {
    const page = { ...drawer.data(), ...drawer.methods, $router: router, closeDrawer() {} }
    await router.push(path)
    drawer.mounted.call(page)
    for (let visit = 0; visit < 2; visit++) {
      if (visit) await router.push(path)
      drawer.activated.call(page)
      assert.equal(await router.push(target), undefined, path)
      assert.equal(router.currentRoute.value.path, target)
      assert.equal(page._stopDrawerRouteGuard, undefined)
      drawer.deactivated.call(page)
    }
    drawer.beforeUnmount.call(page)
  }
  assert.deepEqual(messages, [])
})

test('有离页回调时保留草稿拦截，回调异常不误报网络或建议刷新', async t => {
  const { router, messages } = setup([{ path: '/edit', component: {} }, { path: '/away', component: {} }])
  globalThis.document = { addEventListener() {}, removeEventListener() {} }
  await router.push('/edit')
  const page = { $router: router, prepareRouteLeave: () => false }
  drawer.mounted.call(page)
  t.after(() => { drawer.beforeUnmount.call(page); delete globalThis.document })
  await router.push('/away')
  assert.equal(router.currentRoute.value.path, '/edit')
  assert.deepEqual(messages, [])
  page.prepareRouteLeave = () => { throw new Error('guard failed') }
  await assert.rejects(router.push('/away'), /guard failed/)
  assert.equal(messages.length, 1)
  assert.doesNotMatch(messages[0], /网络|刷新/)
  page.prepareRouteLeave = () => true
  assert.equal(await router.push('/away'), undefined)
})

test('分包失败时结束进度并提示，失败页不算已加载，重试成功才刷新角标', async () => {
  let fail = true
  const { router, events, messages } = setup([{ path: '/page', component: async () => {
    if (fail) throw new TypeError('Failed to fetch dynamically imported module')
    return {}
  } }])
  await assert.rejects(router.push('/page'), TypeError)
  assert.deepEqual(events, ['start', 'stop', 'error'])
  assert.match(messages[0], /保存.*刷新/)
  fail = false
  await router.push('/page')
  assert.deepEqual(events.slice(3), ['start', 'stop', '/page'])
})

test('旧页面的迟到异常不打断新导航，取消的导航不刷新角标', async () => {
  const old = Promise.withResolvers()
  const latest = Promise.withResolvers()
  const loading = [Promise.withResolvers(), Promise.withResolvers()]
  const { router, events } = setup([old, latest].map((request, i) => ({
    path: `/p${i}`, component: () => {
      loading[i].resolve()
      return request.promise
    },
  })))
  const first = router.push('/p0')
  await loading[0].promise
  const second = router.push('/p1')
  await loading[1].promise
  old.reject(new Error('stale'))
  await assert.rejects(first, /stale/)
  assert.deepEqual(events, ['start'])
  latest.resolve({})
  await second
  await router.push('/p1')
  assert.deepEqual(events, ['start', 'stop', '/p1'])
})

function setupSpinner(router) {
  const blocking = ref(false)
  const spinner = load(
    '../../../../packages/effects/layouts/src/basic/content/use-content-spinner.ts',
    'const FADE_OUT_MS', 'export { useContentSpinner', 'useContentSpinner',
    { computed, nextTick, ref, isNavigationFailure, NavigationFailureType, useRouter: () => router, onMounted() {},
      preferences: { transition: { loading: true } },
      contentOverlayActive: ref(false), contentOverlayBlocking: blocking },
  )()
  return { spinner, blocking }
}

for (const shown of [false, true]) {
  test(`慢页面加载中重选当前页：${shown ? '立即解除遮罩' : '取消待显示遮罩'}，结束进度且忽略迟到错误`, async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] })
    const started = Promise.withResolvers()
    const slow = Promise.withResolvers()
    const { router, events, messages } = setup([
      { path: '/a', component: {} },
      { path: '/b', component: () => { started.resolve(); return slow.promise } },
    ])
    await router.push('/a')
    const { spinner, blocking } = setupSpinner(router)
    events.length = 0
    const pending = router.push('/b')
    await started.promise
    if (shown) t.mock.timers.tick(150)
    assert.equal(blocking.value, shown)
    const duplicate = await router.push('/a')
    assert.equal(duplicate.type, NavigationFailureType.duplicated)
    assert.deepEqual(events, ['start', 'stop'])
    assert.equal(blocking.value, false)
    t.mock.timers.tick(500)
    assert.equal(spinner.spinning.value, false)
    assert.equal(blocking.value, false)
    slow.reject(new TypeError('Failed to fetch dynamically imported module'))
    await assert.rejects(pending, TypeError)
    assert.equal(router.currentRoute.value.path, '/a')
    assert.deepEqual(messages, [])
    assert.deepEqual(events, ['start', 'stop'])
  })
}

test('同一路径重新发起导航，第一次加载迟到的异常不应提前解除第二次的遮罩', async () => {
  const requests = [Promise.withResolvers(), Promise.withResolvers()]
  const loading = [Promise.withResolvers(), Promise.withResolvers()]
  let i = 0
  const { router, events } = setup([{ path: '/retry', component: () => {
    loading[i].resolve()
    return requests[i++].promise
  } }])
  const { spinner, blocking } = setupSpinner(router)
  const first = router.push('/retry')
  await loading[0].promise
  const second = router.push('/retry')
  await loading[1].promise
  requests[0].reject(new Error('old'))
  await assert.rejects(first, /old/)
  assert.ok(spinner.spinning.value && blocking.value)
  requests[1].reject(new Error('new'))
  await assert.rejects(second, /new/)
  assert.equal(spinner.spinning.value, false)
  assert.equal(blocking.value, false)
  assert.deepEqual(events, ['start', 'stop', 'error'])
})

test('同帧连续点击只执行最后一次，替换和失败时所有等待方都能结束', async () => {
  const frames = new Set()
  const add = fn => { frames.add(fn); return fn }
  const remove = fn => frames.delete(fn)
  const { scheduleNextFrameNavigation: schedule, pendingNavPath } = load(
    '../../../../packages/effects/layouts/src/basic/menu/use-navigation.ts',
    'const pendingNavPath', 'function useNavigation', '{ scheduleNextFrameNavigation, pendingNavPath }',
    { ref, requestAnimationFrame: add, cancelAnimationFrame: remove,
      window: { setTimeout: add, clearTimeout: remove }, console: { error() {} } },
  )
  const calls = []
  const actions = ['a', 'b', 'c'].map(path => schedule(async () => {
    calls.push(path)
    throw new Error('failed')
  }, path))
  assert.equal(pendingNavPath.value, 'c')
  for (const fn of frames) await fn()
  await Promise.all(actions)
  assert.deepEqual(calls, ['c'])
  assert.equal(pendingNavPath.value, '')
})

test('角标只合并在途请求，完成后可立即刷新，换账号后旧响应不覆盖新菜单', async () => {
  const store = { accessMenus: [], accessToken: 'test', isAccessChecked: true }
  const old = Promise.withResolvers()
  const calls = []
  const sync = load('./molecular-menu-unread.ts', 'const requests =', null, 'syncMolecularMenuUnread', {
    createLatestRequest, useAccessStore: () => store, unreadKey: path => path,
    markMolecularMenuRead: key => { calls.push(key); return key === 'a' ? old.promise : {} },
    paintUnread: () => calls.push('paint'),
  })
  const first = sync('a')
  await sync('b')
  store.accessMenus = []
  await sync('c')
  await sync('d')
  old.resolve({})
  await first
  assert.deepEqual(calls, ['a', 'c', 'paint', 'd', 'paint'])
})
