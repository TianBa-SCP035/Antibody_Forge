import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { createColumnOrder } from '../../../components/workbench/columnOrder.js'
import * as fields from '../../../components/workbench/fieldSchema.js'

const filename = 'LegacyWorkbench.vue'
const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
const { scriptAst } = compileScript(descriptor, { id: filename })
const imports = scriptAst.filter(node => node.type === 'ImportDeclaration')
const stubs = imports.flatMap(node => node.specifiers.map(({ local }) => [local.name, {}]))
const script = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')

function legacy(copyToClipboard) {
  return runInNewContext(`${script}\npage`, {
    ...Object.fromEntries(stubs), ...fields, createColumnOrder, copyToClipboard, ElMessage: { success() {} },
  })
}

test('单行列溢出时展示全文，原有三列仍在格内换行', () => {
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ source, filename, id: filename }).errors, [])
  assert.match(source, /@cell-contextmenu="copyWorkbenchCell"/)
  assert.match(source, /:tooltip-formatter="[^"]*cellValue/)
  const columns = legacy().computed.workbenchColumns()
  for (const column of columns) {
    const wraps = ['positive_cell_count', 'plate_no', 'corrected_plate_no'].includes(column.key)
    assert.equal(column.showOverflowTooltip, !wraps, column.key)
  }
})

test('只读和可编辑用户均可复制原文，编辑中和空格不接管右键', async () => {
  const copied = []
  const vm = { ...legacy(text => { copied.push(text); return true }).methods, canEdit: false }
  const row = { id: 1, project_code: '长文本'.repeat(20), plate_no: ' 第一行\n第二行 ' }
  let prevented = 0
  const copy = columnKey => vm.copyWorkbenchCell(row, { columnKey }, null, { preventDefault() { prevented++ } })
  await copy('project_code')
  vm.canEdit = true
  await copy('plate_no')
  vm.editingCell = { id: 1, key: 'plate_no', text: '草稿' }
  await copy('plate_no')
  await copy('pm')
  assert.deepEqual(copied, [row.project_code, row.plate_no])
  assert.equal(prevented, 2)
})
