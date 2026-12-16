import assert from 'node:assert/strict'
import { resolveObjectURL } from 'node:buffer'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { effectScope, nextTick, ref } from 'vue'
import { parse } from 'vue/compiler-sfc'
import * as XLSX from 'xlsx'

import { slidePreview, textPreview, useFilePreview } from './useFilePreview.js'

test('Excel 默认完整显示 300×30，只有实际数据或图片越界才提示截断', () => {
  const source = readFileSync(new URL('./FilePreviewer.vue', import.meta.url), 'utf8')
  const script = parse(source).descriptor.scriptSetup.content
  const props = script.slice(script.indexOf('const props ='), script.indexOf('const emit ='))
  const bounds = script.slice(script.indexOf('function sheetBounds('), script.indexOf('function sheetTexts('))
  const preview = runInNewContext(`${props}\n${bounds}\n(sheet, points = []) => sheetBounds(XLSX, sheet, points, props)`, {
    XLSX,
    defineProps: (fields) => Object.fromEntries(Object.entries(fields).map(([key, field]) => [key, field.default])),
  })
  const sheet = XLSX.utils.aoa_to_sheet(Array.from({ length: 300 }, () => Array(30).fill(1)))
  assert.equal(XLSX.utils.encode_range(preview(sheet)), 'A1:AD300')
  assert.equal(preview(sheet).truncated, false)
  sheet['!ref'] = 'A1:XFD1048576'
  assert.equal(preview(sheet).truncated, false)
  sheet.GR5000 = { v: 1, t: 'n' }
  assert.equal(preview(sheet).truncated, false)
  assert.equal(preview(sheet, [{ r: 5000, c: 0 }]).truncated, true)
  sheet.GS5001 = { v: 2, t: 'n' }
  assert.equal(preview(sheet).truncated, true)
  assert.equal(XLSX.utils.encode_range(preview(sheet)), 'A1:GR5000')
})

function startPreview(t, load) {
  const scope = effectScope()
  t.after(() => scope.stop())
  const source = ref('first')
  const events = []
  const state = scope.run(() => useFilePreview(source, load, (value) => events.push(value)))
  return { ...state, source, events, scope }
}

test('切换文件后，旧请求不能改写内容、错误或结束当前加载', async (t) => {
  const requests = {}
  const state = startPreview(t, (file, { signal }) => new Promise((resolve, reject) => {
    requests[file] = { resolve, reject, signal }
  }))
  state.source.value = 'second'
  await nextTick()
  assert.equal(requests.first.signal.aborted, true)
  requests.first.reject(new Error('旧请求失败'))
  await nextTick()
  assert.equal(state.loading.value, true)
  assert.equal(state.errorMessage.value, '')
  assert.ok(!state.events.includes(false))

  state.source.value = 'third'
  await nextTick()
  requests.third.resolve({ text: '当前内容' })
  await nextTick()
  requests.second.resolve({ text: '旧内容' })
  await nextTick()
  assert.equal(state.preview.value.text, '当前内容')
  assert.equal(state.loading.value, false)
  assert.equal(state.events.filter((value) => !value).length, 1)
})

test('切换和卸载时释放各自的媒体、幻灯片图片 URL', async (t) => {
  const image = { type: 'image', mime: 'image/png', bytes: Uint8Array.of(1) }
  const deck = { slides: [{ items: [image, { type: 'text' }] }] }
  const state = startPreview(t, (file, { createUrl }) => file === 'first'
    ? { url: createUrl(new Blob(['a'])) }
    : { deck: slidePreview(deck, createUrl) })
  await nextTick()
  const { url } = state.preview.value
  assert.ok(resolveObjectURL(url))
  state.source.value = 'ppt'
  await nextTick()
  assert.equal(resolveObjectURL(url), undefined)
  const [picture, text] = state.preview.value.deck.slides[0].items
  assert.equal(resolveObjectURL(picture.url).type, 'image/png')
  assert.equal(picture.bytes, undefined)
  assert.equal(text.type, 'text')
  state.scope.stop()
  assert.equal(resolveObjectURL(picture.url), undefined)
})

test('解析中途失败立即释放已生成的 URL，清空文件后重置错误', async (t) => {
  const urls = []
  const state = startPreview(t, (_, { createUrl }) => {
    urls.push(createUrl(Uint8Array.of(1)), createUrl(Uint8Array.of(2)))
    throw new Error('解析失败')
  })
  assert.equal(state.errorMessage.value, '解析失败')
  assert.equal(state.loading.value, false)
  for (const url of urls) assert.equal(resolveObjectURL(url), undefined)
  state.source.value = null
  await nextTick()
  assert.equal(state.errorMessage.value, '')
  assert.deepEqual(state.preview.value, {})
})

test('加载中卸载会取消请求，迟到的解析不能新建 URL 或重复通知', async (t) => {
  let finish
  let create
  const state = startPreview(t, (_, { createUrl }) => new Promise((resolve) => {
    finish = resolve
    create = createUrl
  }))
  state.scope.stop()
  assert.throws(() => create(new Blob()), { name: 'AbortError' })
  finish({ text: '旧内容' })
  await nextTick()
  assert.deepEqual(state.events, [true, false])
  assert.deepEqual(state.preview.value, {})
})

test('文本与 DOCX 使用相同截断边界，保留各自提示', () => {
  const full = '字'.repeat(200_000)
  assert.deepEqual(textPreview(full, 'DOCX'), { text: full, note: 'DOCX' })
  const text = textPreview(`${full}尾`)
  const doc = textPreview(`${full}尾`, 'DOCX')
  assert.ok(text.text.startsWith(`${full}\n\n……内容过长`))
  assert.equal(text.note, '')
  assert.equal(text.text, doc.text)
  assert.equal(doc.note, 'DOCX；内容已截断')
})
