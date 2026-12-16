import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileFunction } from 'node:vm'

import { createSSRApp } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

import { hasAccessCode } from '#/utils/accessCode'

import {
  nextOrderSort,
  ORDER_DRAWER_SECTIONS,
  ORDER_HEADER_COLUMNS,
  orderFields,
} from './orderFields.ts'

test('下单页头对只读用户显示刷新，拥有页面和新增权限时才显示下单', async () => {
  const load = path => parse(readFileSync(new URL(path, import.meta.url), 'utf8')).descriptor
  const page = load('./CellLineOrders.vue')
  const header = load('../../components/workbench/WorkbenchPageHeader.vue')
  const imports = compileScript(page, { id: 'orders' }).scriptAst.filter(node => node.type === 'ImportDeclaration')
  const args = {
    ...Object.fromEntries(imports.flatMap(node => node.specifiers.map(({ local }) => [local.name, {}]))),
    hasAccessCode, CELL_LINE_ORDER_PAGE: 'cell_line.page.order', CELL_LINE_ORDER_CREATE: 'cell_line.order.create',
  }
  const script = page.script.content.slice(imports.at(-1).end).replace('export default', 'return')
  const { computed } = compileFunction(script, Object.keys(args))(...Object.values(args))
  const render = (accessCodes) => renderToString(createSSRApp({
    template: page.template.content.match(/<WorkbenchPageHeader\b[\s\S]*?<\/WorkbenchPageHeader>/)[0],
    components: {
      WorkbenchPageHeader: { template: header.template.content, props: ['title', 'subtitle', 'summary', 'total'] },
      ElButton: { template: '<button><slot /></button>' },
    },
    data: () => ({ userStore: { userInfo: { accessCodes } }, total: 0, loading: false, Refresh: '', Plus: '' }),
    computed: { canCreate: computed.canCreate },
  }))
  for (const codes of [[], ['cell_line.page.order'], ['cell_line.order.create'], ['cell_line.page.query']]) {
    const html = await render(codes)
    assert.match(html, />\s*刷新\s*</)
    assert.doesNotMatch(html, />\s*下单\s*</)
  }
  assert.match(await render(['cell_line.page.order', 'cell_line.order.create']), />\s*下单\s*</)
})

test('细胞下单表格和表单按登记表的 16 列排列，各列独立取值', () => {
  assert.deepEqual(orderFields.map((field) => field.label), [
    '靶点', '登记日期', '项目编号', '下单人', '类别', '需求日期',
    '细胞名称', '需求量', '质粒名称', '检测需求', '质粒状态',
    '转感染系统1', '转感染系统2', '转感染系统3', '感染日期', '备注',
  ])
  assert.equal(new Set(orderFields.map((field) => field.key)).size, 16)
})

test('细胞下单的必填项和日期控件与其他文本列分开', () => {
  const required = orderFields.filter((field) => field.required)
  assert.deepEqual(required.map((field) => field.key), ['project_no', 'required_date', 'test_requirements'])
  assert.ok(required.every((field) => field.hint))
  const dates = orderFields.filter((field) => field.type === 'date')
  assert.deepEqual(dates.map((field) => field.key), ['registration_date', 'required_date', 'infection_date'])
})

test('除备注外的表头依次升序、降序、取消排序，切列从升序开始', () => {
  for (const { key } of orderFields) {
    if (key === 'remarks') continue
    const asc = nextOrderSort(key, null)
    assert.deepEqual(asc, { sort_field: key, sort_dir: 'asc' })
    const desc = nextOrderSort(key, asc)
    assert.deepEqual(desc, { sort_field: key, sort_dir: 'desc' })
    assert.equal(nextOrderSort(key, desc), null)
  }
  const current = nextOrderSort('project_no', null)
  assert.deepEqual(nextOrderSort('required_date', current), { sort_field: 'required_date', sort_dir: 'asc' })
  assert.equal(nextOrderSort('remarks', current), current)
  assert.equal(nextOrderSort('remarks', null), null)
})

test('表头筛选菜单覆盖除备注外的全部 15 列，详情抽屉完整覆盖 16 个字段', () => {
  assert.deepEqual(
    Object.keys(ORDER_HEADER_COLUMNS),
    orderFields.filter((field) => field.key !== 'remarks').map((field) => field.key),
  )
  assert.equal(ORDER_HEADER_COLUMNS.project_no.top.kind, 'codes')
  assert.equal(ORDER_HEADER_COLUMNS.target.top.kind, 'contains')
  assert.equal(ORDER_HEADER_COLUMNS.ordered_by.top.viaHeader, true)
  assert.equal(ORDER_HEADER_COLUMNS.category.top.viaHeader, true)
  assert.equal(ORDER_HEADER_COLUMNS.required_date.type, 'date')
  const drawerKeys = ORDER_DRAWER_SECTIONS.flatMap((section) => section.fields.map((field) => field.key))
  assert.equal(drawerKeys.length, 16)
  assert.deepEqual(new Set(drawerKeys), new Set(orderFields.map((field) => field.key)))
})
