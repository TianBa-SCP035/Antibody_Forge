import assert from 'node:assert/strict'
import test from 'node:test'
import { unzipSync } from 'fflate'
import { captureDrop, planSupplement, scanFiles, MAX_BYTES, splitSelection } from './sequenceFiles.js'

const scan = entries => scanFiles(entries, () => {}, new AbortController().signal)
const entry = name => ({ isFile: true, file: resolve => resolve(new File(['x'], name)) })

test('拖放同步获取入口，读完目录的多批文件，跳过隐藏文件', async () => {
  const batches = [[entry('A.seq')], [entry('B.seq'), entry('.DS_Store')], []]
  const folder = { name: '数据', isDirectory: true, createReader: () => ({ readEntries: ok => ok(batches.shift()) }) }
  const entries = captureDrop({ items: [{ webkitGetAsEntry: () => folder }] })
  const batch = await scan(entries)
  assert.equal(batch.pack, true)
  assert.equal(batch.skipped, 1)
  assert.deepEqual(batch.rows.map(r => r.path), ['数据/A.seq', '数据/B.seq'])
})

test('单个 ZIP 原样上传，拒绝空文件、同路径、超限及取消', async () => {
  assert.equal((await scan([new File(['z'], 'a.zip')])).pack, false)
  await assert.rejects(scan([new File([], 'empty.seq')]), /空文件/)
  await assert.rejects(scan([entry('a.seq'), entry('A.seq')]), /重复/)
  await assert.rejects(scan([{ name: 'big', size: MAX_BYTES + 1 }]), /500 MB/)
  await assert.rejects(scanFiles([entry('a')], () => {}, AbortSignal.abort()), /abort/i)
})

test('实际打包 3000 个小文件，保留子目录与同名文件，3001 个拒绝', async () => {
  const entries = Array.from({ length: 3000 }, (_, i) => {
    const file = new File([String(i)], (i % 100) + '.seq')
    Object.defineProperty(file, 'webkitRelativePath', { value: '数据/' + Math.floor(i / 100) + '/' + file.name })
    return file
  })
  const batch = await scan(entries)
  let output
  globalThis.self = { postMessage(msg) {
    if (msg.error) throw Error(msg.error)
    if (msg.file) output = msg.file
  } }
  try {
    await import('./sequencePack.worker.js')
    await self.onmessage({ data: batch })
    const zip = unzipSync(new Uint8Array(await output.arrayBuffer()))
    assert.equal(Object.keys(zip).length, 3000)
    assert.equal(new TextDecoder().decode(zip['数据/29/99.seq']), '2999')
    assert.equal(new TextDecoder().decode(zip['数据/0/99.seq']), '99')
  } finally { delete globalThis.self }
  await assert.rejects(scan([...entries, entry('extra.seq')]), /3000/)
})

test('多选的 ZIP 和 RAR 各自上传，其他散文件合成一包，保留文件夹中的 ZIP', () => {
  const files = ['一.zip', '二.RAR', 'A.seq', 'B.seq'].map(name => ({ name }))
  const nested = { name: 'sub.zip', webkitRelativePath: 'folder/sub.zip' }
  assert.deepEqual(splitSelection([...files, nested]), [[files[0]], [files[1]], [files[2], files[3], nested]])
})

test('补传定位到选中目录，跳过已有项，保留新子目录', () => {
  const plan = path => planSupplement({ rows: [{ path }], skipped: 0 }, 'A/B/C', ['A/B/C/a.seq'])
  assert.equal(plan('C/b.seq').rows[0].path, 'A/B/C/b.seq')
  assert.equal(plan('C/A.seq').rows.length, 0)
  assert.equal(plan('D/a.seq').rows[0].path, 'A/B/C/D/a.seq')
  assert.equal(plan('b.seq').rows[0].path, 'A/B/C/b.seq')
})
