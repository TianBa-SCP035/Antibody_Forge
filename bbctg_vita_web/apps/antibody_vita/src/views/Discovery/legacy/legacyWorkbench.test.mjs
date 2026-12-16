import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { createColumnOrder } from '../../../components/workbench/columnOrder.js'
import * as fields from '../../../components/workbench/fieldSchema.js'
import workbenchHeaderMenuMixin from '../../../components/workbench/workbenchHeaderMenu.js'
import { hasAccessCode } from '../../../utils/accessCode.ts'

const LEGACY_WORKBENCH_EDIT = 'discovery.legacy_workbench.edit'

const filename = 'LegacyWorkbench.vue'
const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
const { scriptAst } = compileScript(descriptor, { id: filename })
const imports = scriptAst.filter(node => node.type === 'ImportDeclaration')
const stubs = imports.flatMap(node => node.specifiers.map(({ local }) => [local.name, {}]))
const script = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')

function legacy({ copyToClipboard = () => true, userInfo = null } = {}) {
  return runInNewContext(`${script}\npage`, {
    ...Object.fromEntries(stubs),
    ...fields,
    LEGACY_WORKBENCH_EDIT,
    createColumnOrder,
    copyToClipboard,
    hasAccessCode,
    useUserStore: () => ({ userInfo }),
    workbenchHeaderMenuMixin,
    workbenchDrawerMixin: { methods: { flushDrawer: () => true } },
    ElMessage: { success() {}, warning() {} },
  })
}

test('工作台列覆盖全部26个业务字段且按 minWidth 自适应，默认显隐与换行提示符合预期', () => {
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ source, filename, id: filename }).errors, [])
  assert.match(source, /<WorkbenchKeywordFilter\b/)
  assert.match(source, /<WorkbenchDrawer\b/)
  assert.match(source, /pin-last="actions"/)
  assert.match(source, /@cell-contextmenu="copyWorkbenchCell"/)
  assert.match(source, /:tooltip-formatter="[^"]*cellValue/)

  const comp = legacy()
  const schemaKeys = Object.keys(comp.workbenchFields)
  assert.equal(schemaKeys.length, 26)
  assert.equal(Object.hasOwn(comp.workbenchFields, 'grade'), false)
  assert.equal(Object.hasOwn(comp.workbenchFields, 'source_row_no'), false)

  const columns = comp.computed.workbenchColumns()
  const dataCols = columns.filter(col => col.key !== 'actions')
  assert.equal(dataCols.length, 26)
  assert.equal(columns.at(-1).key, 'actions')
  assert.equal(columns.at(-1).fixed, 'right')

  const visibleKeys = [...dataCols.filter(col => col.defaultVisible).map(col => col.key)]
  assert.deepEqual(visibleKeys, [
    'project_level',
    'project_code',
    'target_name',
    'run_on',
    'mouse_type',
    'pm',
    'single_cell_owner',
    'screening_method',
    'mouse_count',
    'immune_antigen',
    'screening_antigen',
    'positive_cell_count',
    'plate_no',
    'corrected_plate_no',
  ])

  for (const column of dataCols) {
    assert.equal(column.width, undefined, `${column.key} 不应设固定 width 以免大屏留白`)
    assert.equal(typeof column.minWidth, 'number', column.key)
    assert.equal(column.showOverflowTooltip, true, column.key)
  }
  assert.equal(comp.data().sheetVirtualYConfig, undefined)
  for (const key of ['positive_cell_count', 'plate_no', 'corrected_plate_no']) {
    const column = comp.workbenchSheet.columns.find(col => col.key === key)
    assert.equal(column.edit, 'textarea')
    assert.ok(!column.wrap)
    assert.equal(comp.methods.isWrapColumn(key), true)
  }

  // 详情抽屉完整覆盖全部26个业务字段
  const drawerKeys = comp.computed.editorSections().flatMap(sec => sec.fields.map(f => f.key))
  assert.equal(drawerKeys.length, 26)
  assert.deepEqual(new Set(drawerKeys), new Set(schemaKeys))
})

test('旧列序缓存升级时单细胞负责人插在 PM 右侧，新增可选列保持默认隐藏', () => {
  const store = new Map([[
    'discoveryLegacyWorkbenchViewColumnOrder',
    JSON.stringify({
      order: ['project_level', 'project_code', 'target_name', 'run_on', 'mouse_type', 'pm', 'screening_method', 'plate_no', 'corrected_plate_no'],
      hidden: [],
    }),
  ]])
  globalThis.localStorage = {
    getItem: key => store.get(key) ?? null,
    setItem: (key, val) => store.set(key, val),
    removeItem: key => store.delete(key),
  }
  try {
    const comp = legacy()
    const columns = comp.computed.workbenchColumns()
    const defaultHidden = columns.filter(col => col.defaultVisible === false).map(col => col.key)
    const order = createColumnOrder('discoveryLegacyWorkbenchViewColumnOrder', columns, {
      pinLastKey: 'actions',
      defaultHidden,
      placeMissingAfter: comp.data().placeMissingAfter,
    })
    const prefs = order.loadPreferences()
    const orderedKeys = prefs.orderedColumns.map(col => col.key)
    assert.equal(orderedKeys[orderedKeys.indexOf('pm') + 1], 'single_cell_owner')
    assert.equal(orderedKeys.at(-1), 'actions')
    assert.equal(prefs.hiddenKeys.includes('single_cell_owner'), false)
    assert.equal(prefs.hiddenKeys.includes('remark'), true)
    assert.equal(prefs.hiddenKeys.includes('serum_titer'), true)
    assert.equal(prefs.hiddenKeys.length, 12)
  } finally {
    delete globalThis.localStorage
  }
})

test('顶部常用筛选通过表头机制合成 field_filters，并保留靶点与旧日期片段查询', () => {
  const comp = legacy()
  const data = comp.data()
  const vm = {
    ...workbenchHeaderMenuMixin.data(),
    ...data,
    ...workbenchHeaderMenuMixin.methods,
    ...comp.methods,
    persistListFilters() {},
    getList() {},
  }
  vm.listQuery.target_name = 'CCR4'
  vm.listQuery.run_on = '01-04-21'
  vm.listQuery.project_code = 'P001, P002'
  vm.listQuery.mouse_type = 'RenMab'
  vm.listQuery.screening_method = 'Beacon'
  vm.listQuery.pm = '宋'
  vm.listQuery.plate_no = 'CD73-9'

  assert.deepEqual({ ...vm.headerTopState('run_on') }, { hint: '01-04-21' })

  const payload = vm.buildQuery()
  assert.equal(payload.target_name, 'CCR4')
  assert.equal(payload.run_on, '01-04-21')
  assert.equal(Object.hasOwn(payload, 'project_code'), false)
  assert.equal(Object.hasOwn(payload, 'mouse_type'), false)
  assert.equal(Object.hasOwn(payload, 'screening_method'), false)
  assert.equal(Object.hasOwn(payload, 'pm'), false)
  assert.equal(Object.hasOwn(payload, 'plate_no'), false)
  assert.deepEqual(payload.field_filters, [
    { field: 'project_code', values: ['P001', 'P002'] },
    { field: 'mouse_type', condition: { op: 'contains', value: 'RenMab' } },
    { field: 'screening_method', values: ['Beacon'] },
    { field: 'pm', condition: { op: 'contains', value: '宋' } },
    { field: 'plate_no', condition: { op: 'contains', value: 'CD73-9' } },
  ])

  vm.reset()
  assert.equal(vm.listQuery.target_name, '')
  assert.equal(vm.listQuery.project_code, '')
  assert.equal(vm.listQuery.pm, '')
})

test('编辑权限、副标题说明与行单击开详情互不干扰双击编辑', async () => {
  const readonlyComp = legacy({ userInfo: { permissions: ['discovery.page.legacy_workbench'] } })
  const editableComp = legacy({ userInfo: { permissions: ['discovery.page.legacy_workbench', LEGACY_WORKBENCH_EDIT] } })
  assert.equal(readonlyComp.computed.canEdit.call({}), false)
  assert.equal(editableComp.computed.canEdit.call({}), true)
  assert.match(readonlyComp.computed.pageSubtitle.call({ isExcelMode: false, canEdit: false }), /当前只读.*详情/)
  assert.match(editableComp.computed.pageSubtitle.call({ isExcelMode: false, canEdit: true }), /详情.*双击/)

  const opened = []
  const rowVm = {
    ...editableComp.methods,
    canEdit: false,
    drawerVisible: false,
    editingId: null,
    editingCell: null,
    workbenchRowClickIgnored: () => false,
    openDrawer(row) {
      opened.push(row.id)
      this.drawerVisible = true
      this.editingId = row.id
    },
  }
  // 只读用户单击任意数据列直接打开详情
  rowVm.onLegacyRowClick({ id: 10 }, { columnKey: 'target_name' }, { detail: 1 })
  assert.deepEqual(opened, [10])

  // 可编辑用户单击/双击单元格不弹抽屉，也不切走已开的详情
  rowVm.canEdit = true
  rowVm.drawerVisible = false
  rowVm.editingId = null
  rowVm.onLegacyRowClick({ id: 11 }, { columnKey: 'corrected_plate_no' }, { detail: 1 })
  rowVm.onLegacyRowClick({ id: 11 }, { columnKey: 'corrected_plate_no' }, { detail: 2 })
  assert.deepEqual(opened, [10])

  rowVm.drawerVisible = true
  rowVm.editingId = 10
  rowVm.onLegacyRowClick({ id: 12 }, { columnKey: 'target_name' }, { detail: 1 })
  assert.deepEqual(opened, [10])

  // 无权限或未改动时 saveRowField 返回 undefined，避免阻塞 flushAllEdits
  const noOp = await editableComp.methods.saveRowField.call({ canEdit: false, canEditField: editableComp.methods.canEditField }, { id: 1 }, 'pm')
  assert.equal(noOp, undefined)
})

test('只读和可编辑用户均可复制默认列与可选列原文，编辑中、操作列和空格不接管右键', async () => {
  const copied = []
  const vm = { ...legacy({ copyToClipboard: text => { copied.push(text); return true } }).methods, canEdit: false }
  const row = { id: 1, project_code: '长文本'.repeat(20), plate_no: ' 第一行\n第二行 ', remark: '抽屉或可选列备注' }
  let prevented = 0
  const copy = columnKey => vm.copyWorkbenchCell(row, { columnKey }, null, { preventDefault() { prevented++ } })
  await copy('project_code')
  vm.canEdit = true
  await copy('plate_no')
  await copy('remark')
  vm.editingCell = { id: 1, key: 'plate_no', text: '草稿' }
  await copy('plate_no')
  await copy('pm')
  await copy('actions')
  assert.deepEqual(copied, [row.project_code, row.plate_no, row.remark])
  assert.equal(prevented, 3)
})
