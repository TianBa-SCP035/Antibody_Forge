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

function handoffPage(overrides = {}) {
  const { template, scriptAst, script } = compilePage('SerumLnpHandoff.vue')
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const stubs = imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}]))
  const body = script.slice(imports.at(-1).end).replace('export default', 'const page =')
  const page = runInNewContext(`${body}\npage`, { ...Object.fromEntries(stubs), ...overrides })
  return { template, page }
}

test('中转列表只分页显示；跨页勾选、筛选后计数和末页回退不依赖接口', () => {
  const { template, page } = handoffPage()
  assert.match(template, /<WorkbenchTableCard[^>]+:total="displayRows.length"/)
  assert.match(template, /<ElTable\s[^>]+:data="pageRows"/)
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

test('中转只读可看状态、勾选导出；手填和确认同时要求详情与编辑权限', async () => {
  const writes = []
  const exports = []
  const { template, page } = handoffPage({
    hasAccessCode: (user, ...codes) => codes.some((code) => user.permissions.includes(code)),
    addSerumLnpHandoff: (payload) => writes.push(payload),
    confirmSerumLnpHandoff: (payload) => writes.push(payload),
    exportSerumLnpHandoff: (payload) => exports.push(payload),
    downloadListExcel: (download) => download(),
    excelTimestamp: () => '',
    ElMessage: { success() {} },
  })
  assert.match(template, /<ElButton\s+v-if="canEdit"[^>]+@click="openManual"/)
  assert.match(template, /<ElButton\s+v-if="canEdit"[^>]+@click="confirmSelected"/)
  assert.match(template, /v-if="canEdit && row.manual && row.source_key && !row.deleted"[^>]+@click.stop="onManualRow\(row\)"/)
  assert.match(template, /label="删除"/)
  assert.match(template, /@click.stop="deleteRow\(row\)"/)
  assert.match(template, /@click.stop="restoreRow\(row\)"/)
  assert.doesNotMatch(template, /@row-click|is-manual-row/)
  assert.match(template, /v-if="canEdit && row.can_confirm"[^>]+@click.stop="confirmRow\(row\)"/)
  assert.match(template, /<ElDialog\s+v-if="canEdit"/)
  assert.match(template, /v-else-if="row.confirmed"[^>]*>已确认/)
  assert.match(template, /v-else-if="!canEdit"[^>]*>待确认/)
  const detail = 'serum.page.detail'
  const edit = 'serum.lnp_handoff.edit'
  const userInfo = { permissions: [detail] }
  const row = { manual: true, source_key: 'A', project_code: 'P', can_confirm: true }
  const vm = {
    ...page.methods, userStore: { userInfo }, getList() {},
    rows: [row, { source_key: 'B', can_confirm: false }], selectedKeys: [],
    manualOpen: false, manual: { project_code: 'P' },
  }
  for (const [key, get] of Object.entries(page.computed)) Object.defineProperty(vm, key, { get })
  vm.toggleAllRows(true)
  await vm.exportVisible()
  assert.deepEqual([...exports[0].source_keys], ['A', 'B'])
  for (const permissions of [[detail], [edit]]) {
    userInfo.permissions = permissions
    assert.equal(vm.canEdit, false)
    assert.equal(vm.visibleSelectedCount, 0)
    vm.openManual()
    vm.onManualRow(row)
    assert.equal(vm.manualOpen, false)
    await vm.addManual()
    await vm.confirmRow(row)
    await vm.confirmSelected()
    assert.equal(writes.length, 0)
  }
  userInfo.permissions = [detail, edit]
  vm.onManualRow(vm.rows[1])
  assert.equal(vm.manualOpen, false)
  vm.onManualRow(row)
  assert.equal(vm.manualOpen, true)
  await vm.addManual()
  assert.equal(vm.visibleSelectedCount, 1)
  await vm.confirmSelected()
  assert.deepEqual(writes.map((item) => item.source_key), ['A', 'A'])
})
