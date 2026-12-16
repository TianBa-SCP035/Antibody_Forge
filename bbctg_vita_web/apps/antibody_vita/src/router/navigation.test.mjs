import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import test from 'node:test'
import { compileFunction } from 'node:vm'
import { computed, nextTick, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import { createLatestRequest } from '../utils/latestRequest.ts'

function load(file, start, end, result, mocks) {
  const source = readFileSync(new URL(file, import.meta.url), 'utf8')
  const body = source.slice(source.indexOf(start), end ? source.indexOf(end) : undefined)
  const code = stripTypeScriptTypes(body.replace('export async function', 'async function'))
  return compileFunction(`${code}\nreturn ${result}`, Object.keys(mocks))(...Object.values(mocks))
}

function setup(routes) {
  const events = []
  const router = createRouter({ history: createMemoryHistory(), routes })
  const guard = load('./guard.ts', 'function setupCommonGuard', 'function setupAccessGuard', 'setupCommonGuard', {
    preferences: { transition: { progress: true } },
    startProgress: () => events.push('start'),
    stopProgress: () => events.push('stop'),
    ElMessage: { error: () => events.push('error') },
    syncMolecularMenuUnread: path => events.push(path),
  })
  guard(router)
  return { router, events }
}

test('分包失败时结束进度并提示，失败页不算已加载，重试成功才刷新角标', async () => {
  let fail = true
  const { router, events } = setup([{ path: '/page', component: async () => {
    if (fail) throw new TypeError('Failed to fetch dynamically imported module')
    return {}
  } }])
  await assert.rejects(router.push('/page'), TypeError)
  assert.deepEqual(events, ['start', 'stop', 'error'])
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

test('同一路径重新发起导航，第一次加载迟到的异常不应提前解除第二次的遮罩', async () => {
  const requests = [Promise.withResolvers(), Promise.withResolvers()]
  const loading = [Promise.withResolvers(), Promise.withResolvers()]
  let i = 0
  const { router, events } = setup([{ path: '/retry', component: () => {
    loading[i].resolve()
    return requests[i++].promise
  } }])
  const blocking = ref(false)
  const spinner = load(
    '../../../../packages/effects/layouts/src/basic/content/use-content-spinner.ts',
    'const FADE_OUT_MS', 'export { useContentSpinner', 'useContentSpinner',
    { computed, nextTick, ref, useRouter: () => router, onMounted() {},
      preferences: { transition: { loading: true } },
      contentOverlayActive: ref(false), contentOverlayBlocking: blocking },
  )()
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

test('同一菜单树只有一个角标请求，换账号后旧响应不覆盖新菜单', async () => {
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
  old.resolve({})
  await first
  assert.deepEqual(calls, ['a', 'c', 'paint'])
})
