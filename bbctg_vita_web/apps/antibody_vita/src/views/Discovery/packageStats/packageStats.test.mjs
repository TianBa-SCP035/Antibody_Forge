import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileFunction } from 'node:vm'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { listPageMixin, listRequestMixin } from '#/utils/listPage'
import { hasAccessCode } from '#/utils/accessCode'

const filename = 'PackageStats.vue'
const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
const imports = compileScript(descriptor, { id: filename }).scriptAst.filter(node => node.type === 'ImportDeclaration')
const script = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'return')
const pageCode = 'discovery.page.package_stats'
const editCode = 'discovery.package_stats.edit'
const row = { id: 1, owner: '甲', pm_feedback: '原文', human_expected_package_count: 12, human_monkey_expected_package_count: 5 }
const flush = () => new Promise(resolve => setImmediate(resolve))

function page({ edit = true, pageAccess = true, ...api } = {}) {
  const permissions = [...(pageAccess ? [pageCode] : []), ...(edit ? [editCode] : [])]
  const args = {
    ...Object.fromEntries(imports.flatMap(node => node.specifiers.map(({ local }) => [local.name, {}]))),
    useUserStore: () => ({ userInfo: { permissions } }),
    hasAccessCode, PACKAGE_STATS_PAGE: pageCode, PACKAGE_STATS_EDIT: editCode, ElMessage: { warning() {} }, notifyApiError() {},
    fetchPackageStats: async () => ({ items: [row], total: 1, summary: { rows: 1 } }),
    ...api,
  }
  const component = compileFunction(script, Object.keys(args))(...Object.values(args))
  const vm = {
    ...component.data(), ...listPageMixin.data(),
    ...listRequestMixin.methods, ...listPageMixin.methods, ...component.methods,
    leave: component.beforeRouteLeave, start: component.created,
  }
  for (const [name, get] of Object.entries(component.computed)) Object.defineProperty(vm, name, { get })
  listRequestMixin.created.call(vm)
  return vm
}

test('统计表使用工作台筛选和合法分页，查看角色没有输入框或编辑入口', async () => {
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ source, filename, id: filename }).errors, [])
  assert.match(source, /<WorkbenchKeywordFilter\b/)
  const table = source.match(/<ElTable\b[\s\S]*?<\/ElTable>/)[0]
  assert.doesNotMatch(table, /<El(?:Input|Select)/)
  assert.match(table, /<ElTableColumn v-if="canEdit" label="操作"/)
  const vm = page({ edit: false })
  vm.listQuery.limit = 500
  vm.start()
  await flush()
  assert.deepEqual(vm.pageSizes, [20, 50, 100, 200])
  assert.equal(vm.listQuery.limit, 50)
  vm.edit(row)
  assert.equal(vm.editor, null)
  assert.equal(vm.canSave, false)
  const editWithoutPage = page({ edit: true, pageAccess: false })
  assert.equal(editWithoutPage.canEdit, false)
})

test('两类缺口单独筛选、重复点击取消；重置保留合法分页大小', async () => {
  const calls = []
  const vm = page({ fetchPackageStats: async query => { calls.push(query); return { total: 0 } } })
  Object.assign(vm.listQuery, { page: 3, limit: 100, mouse_type: 'RN' })
  vm.keyword = ' 示例 '
  vm.owner = ' 甲 '
  vm.setView('human')
  vm.setView('dual')
  vm.setView('dual')
  vm.reset()
  await flush()
  assert.deepEqual(calls.map(item => item.view), ['human', 'dual', 'all', 'all'])
  assert.deepEqual(calls[0], { keyword: '示例', owner: '甲', mouse_type: 'RN', view: 'human', project_status: '', limit: 100, page: 1 })
  assert.deepEqual(calls[3], { keyword: '', owner: '', mouse_type: '', view: 'all', project_status: '', limit: 100, page: 1 })
})

test('翻页过期失败不清结果，当前失败不显示可误编的旧行，重试恢复', async () => {
  const old = Promise.withResolvers()
  let fail = false
  const vm = page({ fetchPackageStats: async query => {
    if (query.page === 1) return old.promise
    if (fail) throw new Error('offline')
    return { items: [row], total: 62, summary: { rows: 62 } }
  } })
  const earlier = vm.getList()
  vm.listQuery.page = 2
  await vm.getList()
  old.reject(new Error('late'))
  await earlier
  assert.equal(vm.list.length, 1)
  assert.equal(vm.tileStats.all, 62)
  fail = true
  await vm.getList()
  assert.equal(vm.loadFailed, true)
  assert.equal(vm.list.length, 0)
  assert.equal(vm.total, 0)
  fail = false
  await vm.getList()
  assert.equal(vm.loadFailed, false)
  assert.equal(vm.listQuery.page, 2)
  assert.equal(vm.list.length, 1)
})

test('独立草稿校验整数、离开拦截、失败重试；保存只发差异且防连点', async () => {
  const saved = Promise.withResolvers()
  const writes = []
  const vm = page({ savePackageStats: async payload => {
    writes.push(payload)
    if (writes.length === 1) throw new Error('offline')
    return saved.promise
  } })
  vm.edit(row)
  assert.equal(vm.canSave, false)
  for (const value of [null, '', -1, 1.5]) {
    vm.editor.draft.human_expected_package_count = value
    assert.equal(vm.canSave, false)
    await vm.save()
  }
  assert.equal(writes.length, 0)
  vm.editor.draft.human_expected_package_count = 0
  vm.editor.draft.pm_feedback = ' 修改 '
  assert.equal(vm.leave(), false)
  await vm.save()
  assert.equal(vm.editor.draft.pm_feedback, ' 修改 ')
  assert.equal(row.pm_feedback, '原文')
  const pending = vm.save()
  vm.cancelEdit()
  await vm.save()
  assert.equal(writes.length, 2)
  assert.deepEqual(writes[1], { id: 1, human_expected_package_count: 0, pm_feedback: '修改' })
  saved.resolve()
  await pending
  await flush()
  assert.equal(vm.editor, null)
  assert.equal(vm.summary.rows, 1)
  assert.notEqual(vm.leave(), false)
})

test('多行刷新各自结束，不吞其他行正在编辑的草稿，不自动应用未查询的输入', async () => {
  const slow = Promise.withResolvers()
  const requests = []
  const vm = page({
    refreshPackageStats: async id => { requests.push(id); if (id === 2) await slow.promise },
    fetchPackageStats: async query => { requests.push(query.keyword); return { items: [row], total: 1 } },
  })
  vm.keyword = '尚未查询'
  const pending = vm.refresh({ id: 2 })
  await vm.refresh({ id: 2 })
  vm.edit(row)
  vm.editor.draft.pm_feedback = '未保存'
  await vm.refresh({ id: 3 })
  assert.deepEqual([...vm.refreshing], [2])
  slow.resolve()
  await pending
  await flush()
  assert.deepEqual(requests, [2, 3, '', ''])
  assert.equal(vm.refreshing.size, 0)
  assert.equal(vm.editor.draft.pm_feedback, '未保存')
  assert.equal(vm.changed, true)
  vm.cancelEdit()
  assert.equal(vm.list[0].pm_feedback, '原文')
})
