import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, parse } from 'vue/compiler-sfc'

const filename = 'SynthesisProgress.vue'
const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
const { scriptAst } = compileScript(descriptor, { id: filename })
const methods = scriptAst.find(node => node.type === 'ExportDefaultDeclaration')
  .declaration.properties.find(node => node.key.name === 'methods').value.properties
const navigation = methods.filter(node => ['switchRecordView', 'listFilterStorageKey'].includes(node.key.name))
  .map(node => descriptor.script.content.slice(node.start, node.end)).join(',')
const actions = runInNewContext(`({${navigation}})`)

test('切换记录视图先保存编辑，再按离开页保存筛选，两个方向的筛选键独立', async () => {
  for (const [flowPending, key, target] of [
    [false, 'synthesisProgress', 'DiscoveryFlowPending'],
    [true, 'synthesisFlowPending', 'DiscoverySynthesisProgress'],
  ]) {
    const calls = []
    const page = {
      ...actions, flowPending,
      async flushAllEdits() { calls.push('save'); return true },
      persistListFilters() { calls.push(this.listFilterStorageKey()) },
      $router: { push: route => calls.push(route.name) },
    }
    await page.switchRecordView()
    assert.deepEqual(calls, ['save', key, target])
  }
})

test('有草稿、正在提交或保存失败时停留在当前视图', async () => {
  for (const state of [{ isDraftEditing: true }, { draftSaving: true }, {}]) {
    const page = {
      ...actions, ...state,
      async flushAllEdits() { assert.deepEqual(state, {}); return false },
      persistListFilters: assert.fail,
      $router: { push: assert.fail },
    }
    await page.switchRecordView()
  }
})
