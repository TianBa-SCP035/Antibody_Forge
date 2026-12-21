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
    ...Object.fromEntries(stubs), ElMessage: { success() {}, warning() {} }, notifyApiError() {}, ...mocks,
  })
  return {
    ...page.methods, canEdit: true, weekStart: '2026-12-14', confirming: false, adding: false,
    remarkBaseline: new Map(), remarkSaves: new Map(), remarkSaveFailed: new Set(),
    getList: async () => {},
  }
}

test('可编辑但无法确认的行也显示待确认', () => {
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ source, filename, id: filename }).errors, [])
  assert.match(source, /v-else class="done-text"[^>]*>待确认/)
})

test('手填弹窗和中转列表有备注，未确认行在备注栏直接填', () => {
  const source = descriptor.template.content
  assert.match(source, /column-key="remark"[^>]*label="备注"/)
  assert.match(source, /<OrderListCell[\s\S]*label="备注"[\s\S]*:editable="canEditRemark\(row\)"[\s\S]*:maxlength="1000"/)
  assert.match(source, /v-model="manual\.remark"[\s\S]*type="textarea"[\s\S]*maxlength="1000"/)
  assert.match(source, /:disabled="manualConfirmed"/)
  assert.match(source, /:title="manualSourceKey \? '修改项目' : '加入项目'"/)
  assert.match(source, /v-if="canEdit && row\.manual && row\.source_key && !row\.deleted"/)
  const dialog = source.match(/<ElDialog[\s\S]*?<\/ElDialog>/)[0]
  assert.match(dialog, /<span>备注<\/span>/)
  assert.match(dialog, /placeholder="备注"/)
})

test('加入和修改弹窗能填给药日期，中转列表不加这一列', () => {
  const source = descriptor.template.content
  const dialog = source.match(/<ElDialog[\s\S]*?<\/ElDialog>/)[0]
  assert.match(dialog, /<span>给药日期<\/span>/)
  assert.match(dialog, /<ElDatePicker[\s\S]*v-model="manual\.dose_date"[\s\S]*value-format="YYYY-MM-DD"[\s\S]*clearable/)
  assert.match(dialog, /placeholder="给药日期"/)
  assert.match(source, /:title="manualSourceKey \? '修改项目' : '加入项目'"/)
  assert.doesNotMatch(source, /column-key="dose_date"/)
  assert.doesNotMatch(source, /<ElTableColumn[^>]*label="给药日期"/)
  assert.doesNotMatch(source, /<ElTableColumn[^>]*label="要打的日期"/)
  assert.match(descriptor.script.content, /dose_date: ''/)
  assert.match(descriptor.script.content, /ElDatePicker/)
  const vm = handoff({})
  vm.manual = { project_code: 'P1', dose_date: '2026-12-25' }
  assert.equal(vm.manual.dose_date, '2026-12-25')
})

test('中转工具栏和行操作分组，两侧固定列不可拖宽，整周筛选后用共用分页', () => {
  const source = descriptor.template.content
  const toolbar = source.match(/<div class="list-filter-actions">([\s\S]*?)<\/div>/)[1]
  assert.match(toolbar, /加入项目[\s\S]*确认所选[\s\S]*导出所选/)
  assert.match(source, /<WorkbenchRowActionGroup>[\s\S]*修改[\s\S]*确认[\s\S]*<\/WorkbenchRowActionGroup>/)
  assert.match(source, /label="删除"[\s\S]*恢复[\s\S]*删除/)
  const vue = readFileSync(new URL(filename, import.meta.url), 'utf8')
  assert.match(vue, /handoffRowClassName/)
  assert.match(vue, /is-deleted-row/)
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

test('确认前等备注保存完，保存失败就不确认', async () => {
  let release
  const saved = []
  const confirmed = []
  const vm = handoff({
    ElMessage: { success() {}, warning() {} },
    saveSerumLnpHandoffRemark: async (data) => {
      saved.push(data.remark)
      await new Promise((resolve) => { release = resolve })
      return { remark: data.remark }
    },
    confirmSerumLnpHandoff: async (data) => confirmed.push(data.source_key),
  })
  const row = { source_key: 'A', remark: '新备注', can_confirm: true, confirmed: false }
  const saving = vm.saveHandoffRemark(row)
  const confirming = vm.confirmRows([row])
  await Promise.resolve()
  assert.deepEqual(confirmed, [])
  release()
  await saving
  await confirming
  assert.deepEqual(saved, ['新备注'])
  assert.deepEqual(confirmed, ['A'])

  const failed = []
  const blocked = handoff({
    ElMessage: { success() {}, warning(text) { failed.push(text) } },
    saveSerumLnpHandoffRemark: async () => { throw new Error('保存失败') },
    confirmSerumLnpHandoff: async (data) => failed.push(data.source_key),
    notifyApiError() {},
  })
  blocked.remarkBaseline = new Map([['B', '']])
  const bad = { source_key: 'B', remark: '未存上', can_confirm: true, confirmed: false }
  assert.equal(await blocked.saveHandoffRemark(bad), false)
  await blocked.confirmRows([bad])
  assert.deepEqual(failed, ['备注还没保存好，先保存备注再确认'])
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

test('未确认行可删可恢复，已删除行不导出，灰行备注不能改', async () => {
  const deleted = []
  const restored = []
  const exported = []
  const vm = handoff({
    deleteSerumLnpHandoff: async (data) => deleted.push(data.source_key),
    restoreSerumLnpHandoff: async (data) => restored.push(data.source_key),
    downloadListExcel: async (load) => load(),
    excelTimestamp: () => '',
    exportSerumLnpHandoff: async (data) => exported.push(...data.source_keys),
    ElMessage: { success() {}, warning() {} },
  })
  vm.deleting = false
  vm.deletingKey = ''
  const open = { source_key: 'A', can_delete: true, can_restore: false, deleted: false }
  const gray = { source_key: 'B', can_delete: false, can_restore: true, deleted: true }
  await vm.deleteRow(open)
  await vm.restoreRow(gray)
  assert.deepEqual(deleted, ['A'])
  assert.deepEqual(restored, ['B'])
  assert.equal(vm.canEditRemark({ source_key: 'B', confirmed: false, deleted: true }), false)
  assert.equal(vm.canEditRemark({ source_key: 'A', confirmed: false, deleted: false }), true)
  vm.displayRows = [open, gray, { source_key: 'C' }]
  vm.selectedKeys = ['A', 'B', 'C']
  await vm.exportVisible()
  assert.deepEqual(exported, ['A', 'C'])
})

test('中转页编辑权限放行免疫方案编辑与管理员，只读访客仍只读，靶点支持已录入候选', async () => {
  assert.match(descriptor.template.content, /<ElAutocomplete[\s\S]*?v-model="manual\.target_name"[\s\S]*?:fetch-suggestions="suggestTargets"/)
  const queries = []
  const page = runInNewContext(`${script}\npage`, {
    ...Object.fromEntries(stubs),
    hasAccessCode(user, ...codes) {
      if (user?.is_superuser) return true
      const held = new Set(user?.codes || [])
      return codes.some((code) => held.has(code))
    },
    fetchSerumRecordedTargets: async (keyword) => {
      queries.push(keyword)
      return [{ value: 'CD3', label: 'CD3' }, { value: 'PD1', label: 'PD1' }, { value: 'CD3', label: 'CD3' }]
    },
  })
  const check = (userInfo) => page.computed.canEdit.call({ userStore: { userInfo } })
  assert.equal(check({ codes: ['serum.page.detail'] }), false)
  assert.equal(check({ codes: ['serum.project.edit'] }), false)
  assert.equal(check({ codes: ['serum.page.detail', 'serum.titer.edit'] }), false)
  assert.equal(check({ codes: ['serum.page.detail', 'serum.lnp_handoff.edit'] }), true)
  assert.equal(check({ codes: ['serum.page.detail', 'serum.project.edit'] }), true)
  assert.equal(check({ codes: ['serum.page.detail', 'serum.project.edit_all'] }), true)
  assert.equal(check({ is_superuser: true }), true)

  let suggested = null
  await page.methods.suggestTargets.call({}, 'CD', (list) => { suggested = list })
  assert.deepEqual(queries, ['CD'])
  assert.deepEqual(JSON.parse(JSON.stringify(suggested)), [{ value: 'CD3' }, { value: 'PD1' }])
})
