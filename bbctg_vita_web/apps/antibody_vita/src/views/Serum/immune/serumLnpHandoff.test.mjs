import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

const filename = 'SerumLnpHandoff.vue'
const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
const { scriptAst } = compileScript(descriptor, { id: filename })
const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
const stubs = imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}]))
const script = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')

function handoff(mocks) {
  const page = runInNewContext(`${script}\npage`, {
    ...Object.fromEntries(stubs), ElMessage: { success() {} }, ...mocks,
  })
  return {
    ...page.methods, canEdit: true, weekStart: '2026-12-14', confirming: false, adding: false,
    getList: async () => {},
  }
}

test('可编辑但无法确认的行也显示待确认', () => {
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ source, filename, id: filename }).errors, [])
  assert.match(source, /v-else class="done-text"[^>]*>待确认/)
})

test('中转工具栏和行操作分组，两侧固定列不可拖宽，整周筛选后用共用分页', () => {
  const source = descriptor.template.content
  const toolbar = source.match(/<div class="list-filter-actions">([\s\S]*?)<\/div>/)[1]
  assert.match(toolbar, /加入项目[\s\S]*确认所选[\s\S]*导出所选/)
  assert.match(source, /<WorkbenchRowActionGroup>[\s\S]*修改[\s\S]*确认[\s\S]*<\/WorkbenchRowActionGroup>/)
  for (const side of ['left', 'right']) {
    assert.match(source, new RegExp(`<ElTableColumn [^>]*fixed="${side}"[^>]*:resizable="false"`))
  }
  const card = source.match(/<WorkbenchTableCard\b[^>]*>/)[0]
  assert.match(card, /:total="displayRows.length"/)
  assert.doesNotMatch(card, /page-sizes|show-jumper/)
})

test('关闭或取消不一致提示时整批不提交；重试明确继续仅提交一次', async () => {
  const sent = []
  const actions = ['close', 'cancel', 'confirm']
  const vm = handoff({
    ElMessageBox: { async confirm() {
      const action = actions.shift()
      if (action !== 'confirm') throw action
      return action
    } },
    confirmSerumLnpHandoff: async (data) => sent.push(data.source_key),
  })
  const rows = [{ source_key: 'A', can_confirm: true }, { source_key: 'B', can_confirm: true, type_mismatch: true }]
  await vm.confirmRows(rows)
  await vm.confirmRow(rows[1])
  assert.equal(vm.confirming, false)
  assert.equal(vm.confirmingKey, '')
  assert.deepEqual(sent, [])
  await Promise.all([vm.confirmRows(rows), vm.confirmRows(rows)])
  assert.deepEqual(sent, ['A', 'B'])
})

test('手填保存重复点击只提交一次，导出仅包含当前筛选中已勾选的行', async () => {
  const saved = []
  const exported = []
  const vm = handoff({
    addSerumLnpHandoff: async (data) => saved.push(data.project_code),
    downloadListExcel: async (load) => load(),
    excelTimestamp: () => '',
    exportSerumLnpHandoff: async (data) => exported.push(...data.source_keys),
  })
  vm.manual = { project_code: 'P1' }
  await Promise.all([vm.addManual(), vm.addManual()])
  assert.deepEqual(saved, ['P1'])
  vm.displayRows = [{ source_key: 'C' }, { source_key: 'B' }, { source_key: 'D' }]
  vm.selectedKeys = ['A', 'B', 'C']
  await vm.exportVisible()
  assert.deepEqual(exported, ['C', 'B'])
})
