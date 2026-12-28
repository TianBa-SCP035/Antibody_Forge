import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileFunction } from 'node:vm'

import { createSSRApp } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

import { hasAccessCode } from '#/utils/accessCode'

import {
  EXPERIMENT_STATUS_SELECT_OPTIONS,
  nextOrderSort,
  ORDER_DRAWER_SECTIONS,
  ORDER_HEADER_COLUMNS,
  ORDER_SELECT_OPTIONS,
  ORDER_STATUS_EMPTY_LABEL,
  PLASMID_STATUS_SELECT_OPTIONS,
  orderCreateFields,
  orderEditFields,
  orderExportRows,
  orderFields,
  orderStatusStoredValue,
} from './orderFields.ts'

const load = path => parse(readFileSync(new URL(path, import.meta.url), 'utf8')).descriptor

function orderPageScript(page, overrides) {
  const imports = compileScript(page, { id: 'orders' }).scriptAst.filter(node => node.type === 'ImportDeclaration')
  const args = {
    ...Object.fromEntries(imports.flatMap(node => node.specifiers.map(({ local }) => [local.name, {}]))),
    ...overrides,
  }
  const script = page.script.content.slice(imports.at(-1).end).replace('export default', 'return')
  return compileFunction(script, Object.keys(args))(...Object.values(args))
}

test('下单页头对只读用户显示刷新，拥有页面和新增权限时才显示下单', async () => {
  const page = load('./CellLineOrders.vue')
  const header = load('../../components/workbench/WorkbenchPageHeader.vue')
  const { computed } = orderPageScript(page, {
    hasAccessCode, CELL_LINE_ORDER_PAGE: 'cell_line.page.order', CELL_LINE_ORDER_CREATE: 'cell_line.order.create', CELL_LINE_ORDER_DELETE: 'cell_line.order.delete', CELL_LINE_ORDER_EDIT: 'cell_line.order.edit',
  })
  const render = (accessCodes) => renderToString(createSSRApp({
    template: page.template.content.match(/<WorkbenchPageHeader\b[\s\S]*?<\/WorkbenchPageHeader>/)[0],
    components: {
      WorkbenchPageHeader: { template: header.template.content, props: ['title', 'subtitle', 'summary', 'total'] },
      ElButton: { template: '<button><slot /></button>' },
    },
    data: () => ({ userStore: { userInfo: { accessCodes } }, total: 0, loading: false, exporting: false, selectedRows: [], Refresh: '', Plus: '', Download: '' }),
    computed: { canCreate: computed.canCreate },
  }))
  for (const codes of [[], ['cell_line.page.order'], ['cell_line.order.create'], ['cell_line.page.query']]) {
    const html = await render(codes)
    assert.match(html, />\s*刷新\s*</)
    assert.match(html, />\s*导出\s*</)
    assert.doesNotMatch(html, />\s*下单\s*</)
  }
  const created = await render(['cell_line.page.order', 'cell_line.order.create'])
  assert.match(created, />\s*下单\s*</)
  assert.match(created, /每日 16:00 截止[\s\S]*下单/)
  const source = readFileSync(new URL('./CellLineOrders.vue', import.meta.url), 'utf8')
  assert.match(source, /class="order-create-btn"/)
  assert.match(source, /type="success"/)
  assert.match(source, /#center/)
  assert.doesNotMatch(source, /order-create-row/)
  assert.match(source, /label="操作"/)
  assert.match(source, /class-name="action-column-cell"/)
  assert.match(source, /:show-overflow-tooltip="false"/)
  assert.match(source, /:type="selectedRows.length \? 'primary' : 'default'"/)
  assert.match(source, /class="order-refresh-btn"/)
  assert.match(source, /class="order-filters"/)
  assert.match(source, /order-delete-btn/)
  assert.match(source, /order-edit-btn/)
  assert.match(source, /nth-child\(6\)/)
})

test('细胞下单表格和表单按当前列排列，备注前是基底细胞和实验状态', () => {
  assert.deepEqual(orderFields.map((field) => field.label), [
    '靶点', '登记日期', '项目编号', '下单人',
    '细胞名称', '需求量', '质粒名称', '检测需求', '质粒状态',
    '感染日期', '基底细胞', '实验状态', '备注',
  ])
  assert.equal(new Set(orderFields.map((field) => field.key)).size, 13)
  assert.deepEqual(
    orderFields.map((field) => field.key).slice(-3),
    ['basal_cell', 'experiment_status', 'remarks'],
  )
})

test('查询栏不再显示关键词框，其余快捷条件还在', () => {
  const source = readFileSync(new URL('./CellLineOrders.vue', import.meta.url), 'utf8')
  assert.match(source, /:show-keyword="false"/)
  assert.doesNotMatch(source, /placeholder="靶点 \/ 项目编号/)
})

test('细胞下单的必填项和日期控件与其他文本列分开', () => {
  const required = orderCreateFields.filter((field) => field.required)
  assert.deepEqual(required.map((field) => field.key), [
    'target', 'ordered_by', 'cell_name', 'quantity', 'plasmid_name',
  ])
  assert.equal(orderCreateFields.find((field) => field.key === 'project_no').hint, undefined)
  const dates = orderFields.filter((field) => field.type === 'date')
  assert.deepEqual(dates.map((field) => field.key), ['registration_date', 'infection_date'])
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
  assert.deepEqual(nextOrderSort('infection_date', current), { sort_field: 'infection_date', sort_dir: 'asc' })
  assert.equal(nextOrderSort('remarks', current), current)
  assert.equal(nextOrderSort('remarks', null), null)
})

test('表头筛选菜单覆盖除备注外的全部列，详情抽屉完整覆盖当前字段', () => {
  assert.deepEqual(
    Object.keys(ORDER_HEADER_COLUMNS),
    orderFields.filter((field) => field.key !== 'remarks').map((field) => field.key),
  )
  assert.equal(ORDER_HEADER_COLUMNS.project_no.top.kind, 'codes')
  assert.equal(ORDER_HEADER_COLUMNS.target.top.kind, 'contains')
  assert.equal(ORDER_HEADER_COLUMNS.ordered_by.top.viaHeader, true)
  assert.deepEqual(ORDER_SELECT_OPTIONS.plasmid_status, ['质粒大提中', '质粒大提完成'])
  assert.deepEqual(PLASMID_STATUS_SELECT_OPTIONS, ['质粒大提中', '质粒大提完成', ORDER_STATUS_EMPTY_LABEL])
  assert.equal(orderStatusStoredValue(ORDER_STATUS_EMPTY_LABEL), '')
  assert.equal(orderStatusStoredValue(''), '')
  assert.deepEqual(ORDER_SELECT_OPTIONS.basal_cell, ['CHO-S', 'CHO-K1', 'KOP293'])
  assert.deepEqual(orderEditFields.find((field) => field.key === 'basal_cell').options, ORDER_SELECT_OPTIONS.basal_cell)
  assert.deepEqual(ORDER_SELECT_OPTIONS.experiment_status, ['实验开始', '实验中止', '实验完成'])
  assert.deepEqual(ORDER_HEADER_COLUMNS.plasmid_status.top.options, PLASMID_STATUS_SELECT_OPTIONS)
  assert.equal(ORDER_HEADER_COLUMNS.plasmid_status.blankLabel, '——')
  assert.deepEqual(ORDER_HEADER_COLUMNS.basal_cell.top.options, ORDER_SELECT_OPTIONS.basal_cell)
  assert.deepEqual(ORDER_HEADER_COLUMNS.experiment_status.top.options, ['实验开始', '实验中止', '实验完成', '——'])
  assert.equal(ORDER_HEADER_COLUMNS.experiment_status.blankLabel, '——')
  assert.deepEqual(orderEditFields.find(field => field.key === 'experiment_status').options, EXPERIMENT_STATUS_SELECT_OPTIONS)
  assert.equal(ORDER_HEADER_COLUMNS.category, undefined)
  assert.equal(ORDER_HEADER_COLUMNS.required_date, undefined)
  assert.equal(ORDER_HEADER_COLUMNS.infection_date.type, 'date')
  const drawerKeys = ORDER_DRAWER_SECTIONS.flatMap((section) => section.fields.map((field) => field.key))
  assert.equal(drawerKeys.length, 13)
  assert.deepEqual(new Set(drawerKeys), new Set(orderFields.map((field) => field.key)))
})

test('下单只填到检测需求，编辑只补质粒状态及以后', () => {
  assert.deepEqual(orderCreateFields.map((field) => field.label), [
    '靶点', '登记日期', '项目编号', '下单人', '细胞名称', '需求量', '质粒名称', '检测需求',
  ])
  assert.deepEqual(orderEditFields.map((field) => field.label), [
    '质粒状态', '感染日期', '基底细胞', '实验状态', '备注',
  ])
  const dialog = readFileSync(new URL('./CellLineOrderDialog.vue', import.meta.url), 'utf8')
  assert.match(dialog, /orderCreateFields/)
  assert.match(dialog, /orderEditFields/)
  assert.match(dialog, /updateCellLineOrder/)
})

test('编辑和查询的状态空选项显示——，保存时清空，筛选时只查空值', async () => {
  const dialog = readFileSync(new URL('./CellLineOrderDialog.vue', import.meta.url), 'utf8')
  const { methods } = orderPageScript(load('./CellLineOrders.vue'), {
    ORDER_HEADER_COLUMNS, ORDER_SELECT_OPTIONS, orderStatusStoredValue,
  })
  for (const field of ['plasmid_status', 'experiment_status']) {
    assert.match(dialog, new RegExp(`${field}: props.order.${field} \\|\\| ORDER_STATUS_EMPTY_LABEL`))
    assert.match(dialog, new RegExp(`${field}: orderStatusStoredValue\\(draft.value.${field}\\) \\|\\| null`))
    const active = ORDER_SELECT_OPTIONS[field][0]
    const query = methods.buildQuery.call({
      buildHeaderQuery: () => ({ field_filters: [{ field, values: ['——', active] }] }),
    })
    assert.deepEqual(query.field_filters, [{ field, values: ['', active] }])
    assert.deepEqual(
      await methods.fetchHeaderValues({ field, value_keyword: '——' }),
      { items: [{ value: '' }] },
    )
  }
  assert.deepEqual(methods.buildQuery.call({ buildHeaderQuery: () => ({ page: 1 }) }), { page: 1 })
})

test('页面生成的导出文件走加密下载，不直接落盘', () => {
  const source = readFileSync(new URL('./CellLineOrders.vue', import.meta.url), 'utf8')
  assert.match(source, /downloadGeneratedFile/)
  assert.doesNotMatch(source, /downloadListExcel/)
})

test('导出只带当前列，空值写成空单元格', () => {
  assert.deepEqual(orderExportRows([
    { target: 'T1', project_no: 'P1', remarks: null },
  ]), [
    orderFields.map((field) => field.label),
    orderFields.map((field) => (field.key === 'target' ? 'T1' : field.key === 'project_no' ? 'P1' : '')),
  ])
})
