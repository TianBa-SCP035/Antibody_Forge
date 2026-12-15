import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { reactive } from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

const filename = 'TransfectionList.vue'
const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
assert.deepEqual(errors, [])
assert.deepEqual(compileTemplate({ source: descriptor.template.content, filename, id: filename }).errors, [])
const { scriptAst } = compileScript(descriptor, { id: filename })
const options = scriptAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
const methodSource = options.find(node => node.key.name === 'methods').value.properties
  .filter(node => node.type === 'ObjectMethod').map(node => descriptor.script.content.slice(node.start, node.end)).join(',')
const match = options.find(node => node.key.name === 'computed').value.properties.find(node => node.key.name === 'matchesCurrentOrder')
const readonly = scriptAst.find(node => node.declarations?.[0]?.id.name === 'READONLY_KEYS')

function page(api = {}) {
  const source = `${descriptor.script.content.slice(readonly.start, readonly.end)}
    ;({${methodSource},${descriptor.script.content.slice(match.start, match.end)}})`
  const { matchesCurrentOrder, ...methods } = runInNewContext(source, {
    SCHEDULE_DATE_KEYS: new Set(['transfected_on', 'finished_on']), HANDOFF_LOCKED_KEYS: [],
    STATUS_CONCLUDED: '结题', TYPE_PCR: 'test', ElMessage: { success() {} },
    notifyApiError(error) { throw error }, ...api,
  })
  return reactive({
    ...methods, canEdit: true, canOperateSchedule: false, calls: [],
    editingRow: { id: 1, synthesis_code: 'A' },
    drawerValueKeys: key => [key], normalizeDrawerValue: () => true, rowFieldsUnchanged: () => false,
    get matchesCurrentOrder() { return matchesCurrentOrder.call(this) },
    submitRowFields(row, fields) { this.calls.push([row.id, ...fields]); return row },
  })
}

test('仅管理人可保存备注和管理日期，普通编辑人只能改普通字段', async () => {
  const vm = page()
  for (const [canEdit, canOperateSchedule, allowed] of [
    [false, true, ['remark', 'transfected_on', 'finished_on']],
    [true, false, ['detection_remark']],
    [false, false, []],
  ]) {
    Object.assign(vm, { canEdit, canOperateSchedule, calls: [] })
    for (const key of ['remark', 'transfected_on', 'finished_on', 'detection_remark', 'instrument_on']) {
      await vm.saveRowField(vm.editingRow, key)
    }
    assert.deepEqual(vm.calls.map(call => call[1]), allowed)
  }
})

test('错序响应只保留新候选，切单和同单改码均不能套用旧候选', async () => {
  const first = Promise.withResolvers()
  const second = Promise.withResolvers()
  const vm = page({ fetchTransfectionSynthesisMatches: key => key === 'A' ? first.promise : second.promise })
  const a = vm.refreshSynthesisMatches(vm.editingRow)
  vm.editingRow = { id: 2, synthesis_code: 'B' }
  const b = vm.refreshSynthesisMatches(vm.editingRow)
  second.resolve({ items: [{ id: 21 }, { id: 22 }] })
  await b
  first.resolve({ items: [{ id: 11 }, { id: 12 }] })
  await a
  const item = vm.synthesisMatches[0]
  assert.equal(item.id, 21)
  vm.editingRow.synthesis_code = 'C'
  await vm.applySynthesisMatch(item)
  vm.editingRow = { id: 3, synthesis_code: 'B' }
  await vm.applySynthesisMatch(item)
  assert.equal(vm.calls.length, 0)
})

test('只有当前候选可以点，连续点击只提交一次', async () => {
  const vm = page({ fetchTransfectionSynthesisMatches: async () => ({ items: [{ id: 1 }, { id: 2 }] }) })
  await vm.refreshSynthesisMatches(vm.editingRow)
  await vm.applySynthesisMatch({ id: 1 })
  assert.equal(vm.calls.length, 0)
  const item = vm.synthesisMatches[0]
  await Promise.all([vm.applySynthesisMatch(item), vm.applySynthesisMatch(item)])
  assert.equal(vm.calls.length, 1)
})

test('结题确认时不重复弹窗或同时交接，取消后释放锁', async () => {
  const response = Promise.withResolvers()
  let asks = 0
  const vm = page({ ElMessageBox: { confirm() { asks++; return response.promise } } })
  vm.canOperateSchedule = true
  const pending = vm.handleConclude(vm.editingRow)
  await vm.handleConclude(vm.editingRow)
  await vm.handleHandoff(vm.editingRow)
  assert.equal(asks, 1)
  response.reject('cancel')
  await pending
  assert.equal(vm.orderActionBusy, false)
})
