import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

function resources(fetchApiResource) {
  const saved = []
  const source = readFileSync(new URL('file-resource.ts', import.meta.url), 'utf8')
    .replace(/^import .*$/gm, '').replace(/^export /gm, '')
  const api = runInNewContext(`${stripTypeScriptTypes(source)}
    ;({ downloadBlob, downloadGeneratedFile, fetchFileBlob, registerDownload })`, {
    Blob, Headers, FormData, fetchApiResource,
    ApiFetchError: Error,
    useAccessStore: () => ({}),
    URL: { createObjectURL: (blob) => blob, revokeObjectURL() {} },
    document: {
      body: { appendChild() {} },
      createElement: () => ({ click() { saved.push([this.href, this.download]) }, remove() {} }),
    },
  })
  return { ...api, saved }
}

test('预览、未标记响应和新建 Blob 不能落盘，只有确认过的响应对象可以下载', async () => {
  const api = resources(async (_url, init) => {
    assert.equal(init.headers.get('X-Vita-Preview'), '1')
    return new Response('preview')
  })
  const preview = await api.fetchFileBlob('/image')
  assert.throws(() => api.downloadBlob(preview, 'a.png'), /停止下载/)
  const blob = new Blob(['sealed'])
  api.registerDownload(blob, null)
  assert.throws(() => api.downloadBlob(blob, 'a.png'), /停止下载/)
  api.registerDownload(blob, 'encrypted')
  assert.throws(() => api.downloadBlob(new Blob([blob]), 'a.png'), /停止下载/)
  api.downloadBlob(blob, 'a.png')
  assert.deepEqual(api.saved, [[blob, 'a.png']])
})

test('本地报表只下载加密接口返回的文件，缺少加密标记不回退', async () => {
  let sealed = false
  const api = resources(async (url, init) => {
    assert.equal(url, '/api/system/files/encrypt')
    assert.equal(init.headers.has('X-Vita-Preview'), false)
    assert.equal(init.body.get('file').name, '统计.xlsx')
    assert.equal(await init.body.get('file').text(), 'input')
    return new Response(sealed ? 'ciphertext' : 'input', {
      headers: sealed ? { 'X-Vita-DRM': 'encrypted' } : {},
    })
  })
  const generate = () => api.downloadGeneratedFile(new Blob(['input']), '统计.xlsx')
  await assert.rejects(generate(), /停止下载/)
  assert.equal(api.saved.length, 0)
  sealed = true
  await generate()
  assert.equal(await api.saved[0][0].text(), 'ciphertext')
  assert.equal(api.saved[0][1], '统计.xlsx')
})
