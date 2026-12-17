import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import { RESULT_GROUPS } from './synthesisColumns.js'

const filename = 'SynthesisProgress.vue'
const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
assert.deepEqual(errors, [])
assert.deepEqual(compileTemplate({ source: descriptor.template.content, filename, id: filename }).errors, [])
const { scriptAst } = compileScript(descriptor, { id: filename })
const options = scriptAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
const methods = options.find(node => node.key.name === 'methods').value.properties
  .filter(node => node.type === 'ObjectMethod').map(node => descriptor.script.content.slice(node.start, node.end)).join(',')
const group = { manage: 'flow', slots: [{ kind: 'flow_ppt' }] }
const entry = group.slots[0]
const file = id => ({ id, original_name: `附件${id}`, file_kind: entry.kind })
const row = id => ({ id, flow_ppt_file: file(id) })
const picked = () => ({ target: { files: [{ name: '附件', size: 10 }] } })

function page(api = {}) {
  const actions = runInNewContext(`({${methods}})`, {
    crypto, notifyApiError(error) { throw error }, ElMessageBox: { confirm: async () => {} }, ...api,
  })
  return Vue.reactive({
    ...actions, resultStage: null, resultSession: 0, affinityFileRequest: 0,
    canFlowEdit: true, canManageAffinityFiles: true,
    get canUploadStage() { return this.canUploadGroup(this.resultStage?.group) },
    $refs: { officeInput: { click() {} }, rawFolderInput: { click() {} } },
  })
}

test('功能实验和大小表对 PM、亲和力和流式开放，其他附件仍分开授权', () => {
  const computed = options.find(node => node.key.name === 'computed').value.properties
  const manage = computed.find(node => node.key.name === 'canManageResultFiles')
  const { canManageResultFiles } = runInNewContext(`({${descriptor.script.content.slice(manage.start, manage.end)}})`)
  const shared = ['func_exp', 'protein_affinity']
  for (const [role, allowed] of [
    ['canFullEdit', RESULT_GROUPS.map(item => item.key)],
    ['canPmEdit', shared],
    ['canAffinityEdit', [...shared, 'affinity_excel_result', 'affinity_raw_data']],
    ['canFlowEdit', [...shared, 'flow_result']],
    ['canEngEdit', []],
    ['canCellLineEdit', []],
    ['viewer', []],
  ]) {
    const vm = page()
    Object.assign(vm, { canFullEdit: false, canPmEdit: false, canAffinityEdit: false, canFlowEdit: false, [role]: true })
    vm.resultRow = row(1)
    for (const group of RESULT_GROUPS) {
      vm.resultGroup = group
      assert.equal(vm.canUploadGroup(group), allowed.includes(group.key), `${role} 列表 ${group.key}`)
      assert.equal(canManageResultFiles.call(vm), allowed.includes(group.key), `${role} 弹窗 ${group.key}`)
    }
  }
})

test('日期附件：无论日期和图标是否存在，流式固定保留图标位，其他列不占位', () => {
  const filename = 'SynthesisResultButtons.vue'
  const { descriptor: cell } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const { code, errors } = compileTemplate({
    source: cell.template.content, filename, id: filename, compilerOptions: { mode: 'function' },
  })
  assert.deepEqual(errors, [])
  const render = runInNewContext(`(function () { ${code} })()`, { Vue: { ...Vue, resolveComponent: name => ({ name }) } })
  for (const embed of ['flow_date', 'affinity_date']) {
    for (const weather of embed === 'flow_date' ? ['', 'sun', 'cloud'] : ['']) {
      for (const dateText of ['', '2026-12-04']) {
        const slot = render({
          group: { embed, view: 'split' }, weather, withDate: true, dateText,
          hasFile: Boolean(dateText), canManage: true, canChangeWeather: true,
        }, [])
        const [date, buttons] = slot.children
        assert.equal(date.children, dateText)
        assert.equal(buttons.props.class.includes('with-weather'), embed === 'flow_date')
        assert.equal(buttons.children.at(-1).type === 'button', Boolean(weather))
      }
    }
  }
})

test('附件窗口由全屏对话框管理焦点与关闭，窄屏上下排列', () => {
  const template = descriptor.template.content
  assert.match(template, /<ElDialog\s+:model-value="Boolean\(resultStage\)"[^>]+fullscreen[^>]+@open-auto-focus=/)
  assert.match(template, /ref="resultCloseButton"[^>]+@click="closeResultStage"/)
  assert.doesNotMatch(template, /ref="resultStageEl"/)
  assert.match(descriptor.styles.at(-1).content, /@media \(max-width: 720px\)[\s\S]+?\.affinity-excel-stage-body\.is-split\s*{\s*flex-direction: column/)
})

test('同单关窗重开后旧列表响应不会覆盖新列表，也不释放新窗口的锁', async () => {
  const loads = [Promise.withResolvers(), Promise.withResolvers()]
  let index = 0
  const vm = page({ listSynthesisFiles: () => loads[index++].promise })
  const order = row(1)
  const first = vm.openSplitResult(order, group)
  vm.closeResultStage()
  const second = vm.openSplitResult(order, group)
  loads[0].resolve({ files: [file(7)] })
  await first
  assert.equal(vm.resultStage.files.length, 0)
  assert.equal(vm.resultBusy, true)
  loads[1].resolve({ files: [file(9)] })
  await second
  assert.equal(vm.resultStage.files[0].id, 9)
  assert.equal(vm.resultBusy, false)
})

test('旧上传回包不能替换下一工单的预览或重开已关闭的窗口', async () => {
  for (const reopen of [false, true]) {
    const upload = Promise.withResolvers()
    let calls = 0
    const vm = page({ uploadSynthesisFile() { calls++; return upload.promise } })
    await vm.openResultStage(row(1), group, entry)
    vm.pickStageFile()
    const pending = vm.onOfficePicked(picked())
    vm.pickStageFile()
    await vm.onOfficePicked(picked())
    vm.closeResultStage()
    if (reopen) await vm.openResultStage(row(2), group, entry)
    upload.resolve({ files: [file(3)] })
    await pending
    assert.equal(calls, 1)
    assert.equal(vm.resultStage?.file.id, reopen ? 2 : undefined)
  }
})

test('选择器关闭后旧文件事件不作用于新工单，文件夹上传响应也不能重开窗口', async () => {
  const upload = Promise.withResolvers()
  const calls = []
  const vm = page({ uploadSynthesisFile(id) { calls.push(id); return upload.promise } })
  await vm.openResultStage(row(1), group, entry)
  vm.pickStageFile()
  await vm.openResultStage(row(2), group, entry)
  await vm.onOfficePicked(picked())
  assert.deepEqual(calls, [])
  vm.closeResultStage()
  vm.pickRawFolder({ row: row(3), group, entry: { ...entry, directory: true } })
  const pending = vm.onRawFolderPicked(picked())
  vm.closeResultStage()
  upload.resolve({ files: [file(4)] })
  await pending
  assert.deepEqual(calls, [3])
  assert.equal(vm.resultStage, null)
})

test('删除复核当前文件和权限，连点只提交一次，迟到回包不能关闭新窗口', async () => {
  const deletion = Promise.withResolvers()
  const calls = []
  const vm = page({ deleteSynthesisFile(id) { calls.push(id); return deletion.promise } })
  await vm.openResultStage(row(1), group, entry)
  await vm.removeStageFile(file(99))
  vm.canFlowEdit = false
  await vm.removeStageFile(vm.resultStage.file)
  vm.canFlowEdit = true
  const pending = vm.removeStageFile(vm.resultStage.file)
  await vm.removeStageFile(vm.resultStage.file)
  assert.deepEqual(calls, [1])
  await vm.openResultStage(row(2), group, entry)
  deletion.resolve({ files: [] })
  await pending
  assert.equal(vm.resultStage.file.id, 2)
})

test('抽屉换单后，上一单的删除响应不能清空当前附件', async () => {
  const deletion = Promise.withResolvers()
  const vm = page({ deleteSynthesisFile: () => deletion.promise })
  vm.editingRow = { id: 1, files: [file(1)] }
  const pending = vm.removeAffinityFile(vm.editingRow.files[0])
  await Promise.resolve()
  vm.editingRow = { id: 2, files: [file(2)] }
  deletion.resolve({ files: [] })
  await pending
  assert.equal(vm.editingRow.files[0].id, 2)
})
