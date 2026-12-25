import assert from 'node:assert/strict'
import test from 'node:test'

const { resolveUserMessage } = await import('./errors.ts')

const httpError = (status, data) => ({ response: { status, data } })

test('403/404 优先显示后端提示，缺失时用通用文案', () => {
  assert.equal(resolveUserMessage(httpError(403, { code: 1, message: '只有负责人可以修改' })).message, '只有负责人可以修改')
  assert.equal(resolveUserMessage(httpError(404, { code: 1, message: '工作台记录不存在' })).message, '工作台记录不存在')
  assert.equal(resolveUserMessage(httpError(404, { detail: 'Not Found' })).message, '请求的资源不存在')
  assert.equal(resolveUserMessage(httpError(403, { code: 1, message: '' })).message, '没有权限执行此操作')
})

test('页面自定义文案优先于后端提示', () => {
  const messages = { forbidden: '没有权限下载此文件', notFound: '文件不存在' }
  assert.equal(resolveUserMessage(httpError(403, { code: 1, message: 'x' }), { messages }).message, '没有权限下载此文件')
  assert.equal(resolveUserMessage(httpError(404, { code: 1, message: 'x' }), { messages }).message, '文件不存在')
})

test('5xx 不暴露后端提示，只显示通用文案', () => {
  assert.equal(resolveUserMessage(httpError(500, { code: 1, message: 'secret' })).message, '服务器异常，请联系管理员')
})

test('板号重复弹框，不走自动消失的提示', async () => {
  globalThis.crudCalls = []
  const { notifyApiError } = await import('./errors.ts')
  const message = '靶点 CD122 的板号 1 已在发现旧工作台校正板号里，请重新录入正确板号'
  notifyApiError(httpError(422, { code: 1, message, errorCode: 'plate_duplicate' }))
  assert.deepEqual(globalThis.crudCalls, [['alert', '板号重复', message]])
})

test('噬菌体实验号重复弹框，不走自动消失的提示', async () => {
  globalThis.crudCalls = []
  const { notifyApiError, toastApiError } = await import('./errors.ts')
  const message = '噬菌体实验号 EXP-1 已在其他主表使用，不能重复'
  notifyApiError(httpError(422, { code: 1, message, errorCode: 'phage_code_duplicate' }))
  toastApiError(httpError(422, { code: 1, message, errorCode: 'phage_code_duplicate' }))
  await new Promise(resolve => setTimeout(resolve, 0))
  assert.deepEqual(globalThis.crudCalls, [
    ['alert', '噬菌体实验号重复', message],
    ['alert', '噬菌体实验号重复', message],
  ])
})

test('同一主表噬菌体实验号不一致弹框，不走自动消失的提示', async () => {
  globalThis.crudCalls = []
  const { notifyApiError, toastApiError } = await import('./errors.ts')
  const message = '同一主表下的噬菌体实验号必须一致'
  notifyApiError(httpError(422, { code: 1, message, errorCode: 'phage_code_mismatch' }))
  toastApiError(httpError(422, { code: 1, message, errorCode: 'phage_code_mismatch' }))
  await new Promise(resolve => setTimeout(resolve, 0))
  assert.deepEqual(globalThis.crudCalls, [
    ['alert', '噬菌体实验号不一致', message],
    ['alert', '噬菌体实验号不一致', message],
  ])
})
