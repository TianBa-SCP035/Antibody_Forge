import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

function compilePage(filename) {
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const { descriptor, errors } = parse(source, { filename })
  assert.deepEqual(errors, [])
  const template = descriptor.template.content
  assert.deepEqual(compileTemplate({ filename, id: filename, source: template }).errors, [])
  const { scriptAst } = compileScript(descriptor, { id: filename })
  return { template, scriptAst, script: descriptor.script.content }
}

test('免疫列表保留原生按钮组，输入和人员选择只在当前单元格编辑时出现', () => {
  const { template } = compilePage('SerumList.vue')
  const table = template.slice(template.search(/<el-table\s/), template.indexOf('</el-table>'))
  assert.match(table, /<el-button-group>/)
  assert.equal(table.match(/class="list-table-action-btn"/g).length, 3)
  const editors = [...table.matchAll(/<(?:el-input|UserSelect)\s+([^>]+)>/g)]
  assert.equal(editors.length, 3)
  for (const [, attrs] of editors) assert.match(attrs, /v-if="[^"]*editingField === '\w+' && editingRowId === row.id"/)
})

test('免疫列表保留原版三色行操作和实色工具按钮', () => {
  const { template } = compilePage('SerumList.vue')
  const buttons = [...template.matchAll(/<el-button\b([^>]*)>\s*([^<]+?)\s*<\/el-button>/g)]
  const styles = Object.fromEntries(buttons.map(([, attrs, text]) => [
    text.trim(), [attrs.match(/\btype="(\w+)"/)?.[1], /\bplain\b/.test(attrs)],
  ]))
  assert.deepEqual(styles['详情'], ['primary', true])
  assert.deepEqual(styles['方案'], ['success', true])
  assert.deepEqual(styles['数据'], ['warning', true])
  assert.deepEqual(styles['查询'], ['primary', false])
  assert.deepEqual(styles['新建'], ['success', false])
  assert.deepEqual(styles['曼波'], ['danger', false])
  assert.deepEqual(styles['鼠鼠'], ['warning', false])
  assert.match(template, /@click="handleAutoUpdateStatus"\s*>\s*曼波\s*<\/el-button>/)
  assert.match(template, /@click="handleExport"\s+@contextmenu.prevent="handleMouseRightClick"\s*>\s*鼠鼠\s*<\/el-button>/)
  assert.deepEqual(styles['列表导出'], ['warning', false])
  assert.match(template, /label="操作"[^>]*width="240"[^>]*fixed="right"/)
})

test('中转列表只分页显示；跨页勾选、筛选后计数和末页回退不依赖接口', () => {
  const { template, scriptAst, script } = compilePage('SerumLnpHandoff.vue')
  assert.match(template, /<WorkbenchTableCard[^>]+:total="displayRows.length"/)
  assert.match(template, /<ElTable\s[^>]+:data="pageRows"/)
  assert.match(template, /v-if="row.manual && row.source_key"[^>]+@click.stop="onManualRow\(row\)"/)
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const stubs = imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}]))
  const body = script.slice(imports.at(-1).end).replace('export default', 'const page =')
  const page = runInNewContext(`${body}\npage`, Object.fromEntries(stubs))
  const vm = {
    ...page.methods,
    closeHeaderMenu() {},
    listQuery: { page: 2, limit: 20 },
    rows: Array.from({ length: 21 }, (_, i) => ({ source_key: `${i}`, project_code: `P${i}` })),
    selectedKeys: ['0', '20'],
  }
  for (const [key, get] of Object.entries(page.computed)) Object.defineProperty(vm, key, { get })
  assert.equal(vm.pageRows.length, 1)
  assert.equal(vm.pageRows[0].project_code, 'P20')
  assert.equal(vm.selectedCount, 2)
  vm.headerFilters = { project_code: { values: ['P0'] } }
  vm.reloadAfterHeaderChange()
  assert.equal(vm.listQuery.page, 1)
  assert.equal(vm.selectedCount, 1)
  vm.headerFilters = {}
  vm.listQuery.page = 2
  vm.handleSizeChange(50)
  assert.equal(vm.listQuery.page, 1)
  assert.equal(vm.pageRows.length, 21)
  vm.listQuery.page = 3
  page.watch.rows.call(vm)
  assert.equal(vm.listQuery.page, 1)
  assert.equal(vm.selectedCount, 2)
})
