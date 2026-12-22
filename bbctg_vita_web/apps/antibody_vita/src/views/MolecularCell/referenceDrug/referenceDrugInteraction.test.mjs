import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import {
  EDITABLE_KEYS,
  FIELDS,
  HEADER_MENU_COLUMNS,
  REFERENCE_DRUG_VIEW_PREFS_KEY,
  SHEET_COLUMN_ORDER,
  SHEET_COLUMNS,
  TEXT_COLUMNS,
  WORKBENCH_COLUMNS,
} from './referenceDrugColumns.js'

const filename = 'ReferenceDrugList.vue'
const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
const { descriptor, errors } = parse(source, { filename })
assert.deepEqual(errors, [])
const template = descriptor.template.content
const { scriptAst } = compileScript(descriptor, { id: filename })
const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
const bindings = imports.flatMap((node) => node.specifiers.map((item) => [item.local.name, {}]))
const script = descriptor.script.content.slice(imports.at(-1).end)
const tableTemplate = template.slice(0, template.indexOf('<WorkbenchDrawer'))
const drawerTemplate = template.slice(template.indexOf('<WorkbenchDrawer'))

function pageContext(extra = {}) {
  return {
    ...Object.fromEntries(bindings),
    EDITABLE_KEYS,
    FIELDS,
    HEADER_MENU_COLUMNS,
    REFERENCE_DRUG_VIEW_PREFS_KEY,
    SHEET_COLUMN_ORDER,
    SHEET_COLUMNS,
    TEXT_COLUMNS,
    WORKBENCH_COLUMNS,
    REFERENCE_DRUG_EDIT: 'edit',
    REFERENCE_DRUG_PAGE: 'page',
    useUserStore: () => ({ userInfo: { realName: '测试员' } }),
    hasAccessCode: () => false,
    canManageModule: () => false,
    orderListHeaders() {},
    workbenchExcelMixin: {
      computed: {
        sheetStringMax() {
          return {}
        },
      },
      methods: {
        async toggleViewMode() {
          this.viewMode = this.viewMode === 'excel' ? 'workbench' : 'excel'
        },
        coerceSheetValue(_key, value) {
          return { ok: true, value }
        },
        sheetBeforeEdit() {
          return true
        },
        onSheetDblClickCapture() {},
        saveSheetCells() {
          return this.getList({ flushEditor: false, silent: true })
        },
      },
    },
    notifyApiError(error) { throw error },
    ...extra,
  }
}

function createPage(extra) {
  return runInNewContext(`${script.replace('export default', 'const page =')}\npage`, pageContext(extra))
}

test('对照药工作台轻列表和 Excel 不同时出现，抽屉仍用长文格', () => {
  assert.deepEqual(compileTemplate({ source: template, filename, id: filename }).errors, [])
  assert.match(template, /v-if="viewMode === 'workbench'"/)
  assert.match(template, /<WorkbenchSheet\s+v-else/)
  assert.match(template, /<WorkbenchDataTable[^>]*\bselectable\b/)
  assert.match(template, /<ElButton @click="downloadTemplate"/)
  assert.match(template, /<ElButton :icon="Download"[^>]+@click="downloadList"/)
  assert.match(template, /<ElUpload\s+v-if="canEdit"/)
  assert.match(template, /<ElButton v-if="canEdit"[^>]+@click="createRow"/)
  assert.match(template, /<WorkbenchViewToggle[\s\S]*:model-value="viewMode"[\s\S]*@toggle="toggleViewMode"[\s\S]*@reset-columns="resetSheetColumnOrder"/)
  assert.match(template, /sheetCheckbox|checkbox-change/)
  assert.match(template, /@checkbox-change="onSheetCheckbox"/)
  assert.match(template, /@click\.stop="openDetail\(row\)"/)
  assert.match(drawerTemplate, /compact-detail/)
  assert.match(drawerTemplate, /size="min\(560px, 100vw\)"/)
  assert.match(drawerTemplate, /label-width="92px"/)
  assert.match(drawerTemplate, /<OrderListCell[\s\S]*:detail="field\.detail"[\s\S]*:save-detail="value => commitCell\(row, field\.key, value\)"/)
  assert.doesNotMatch(tableTemplate, /<OrderListCell/)
  assert.equal(WORKBENCH_COLUMNS.find(col => col.key === 'target_name').minWidth, 120)
  assert.equal(source.match(/useDrawerRouteGuard\(\)/g).length, 1)
  assert.doesNotMatch(source, /detailSession\.toggleView|detailSession\.viewMode/)
  assert.match(source, /canEditSheet\(\) \{\s*return this\.canEdit \|\| this\.canManage/)
  assert.match(source, /saveBatch: batchSaveReferenceDrugs/)
  assert.match(source, /excelRowSelectKey: 'id'/)
  assert.match(script, /column\?\.type === 'selection'/)
  assert.deepEqual(Object.keys(HEADER_MENU_COLUMNS), [
    'ref_no', 'project_level', 'target_name', 'ordered_by', 'ordered_at',
    'synthesis_started_at', 'synthesis_ended_at', 'status', 'remark',
  ])
  assert.deepEqual(
    SHEET_COLUMNS.filter((column) => column.edit === 'readonly').map((column) => column.key),
    ['ref_no', 'ordered_at', 'synthesis_started_at', 'synthesis_ended_at', 'status'],
  )
  assert.deepEqual(TEXT_COLUMNS.map((column) => [column.key, column.detail]), [
    ['antibody_name', 'auto'],
    ['heavy_chain_name', 'auto'],
    ['heavy_chain_seq', true],
    ['light_chain_name', 'auto'],
    ['light_chain_seq', true],
  ])
  assert.ok(SHEET_COLUMNS.filter((column) => ['antibody_name', 'heavy_chain_seq', 'remark'].includes(column.key)).every((column) => column.edit === 'textarea' && column.wrap))
})

test('对照药提交带主键和旧值，下单人需编辑加管理人，管理人只能单改备注', async () => {
  for (const [edit, manage, realName, expected] of [
    [false, false, '杨静', []],
    [false, true, '杨静', ['remark']],
    [true, false, '测试员', ['project_level', 'target_name']],
    [true, false, '王雅洁', ['project_level', 'target_name']],
    [true, true, '王雅洁', ['project_level', 'target_name', 'ordered_by', 'remark']],
  ]) {
    const saved = []
    const page = createPage({
      useUserStore: () => ({ userInfo: { realName } }),
      hasAccessCode: (_, ...codes) => codes.includes('page') || (edit && codes.includes('edit')),
      canManageModule: () => manage,
      saveReferenceDrug: async (payload) => {
        saved.push(payload)
        return { id: payload.id, [Object.keys(payload).find((key) => key !== 'id' && key !== '_expected')]: payload[Object.keys(payload).find((key) => key !== 'id' && key !== '_expected')] }
      },
    })
    const vm = {
      ...page.data(),
      ...page.methods,
      detailSession: { viewMode: 'workbench', rowId: null, showRow() {} },
      listQuery: { page: 1, limit: 20, keyword: '', sort_field: '', sort_dir: '' },
      remarkMax: 1000,
      refreshAfterSave() {},
      sheetReadonlyLockReason(key) {
        return ['ref_no', 'ordered_at', 'synthesis_started_at', 'synthesis_ended_at', 'status'].includes(key) ? '只读' : ''
      },
    }
    for (const [key, get] of Object.entries(page.computed)) {
      if (key === 'sheetStringMax') continue
      Object.defineProperty(vm, key, { get })
    }
    assert.deepEqual(Array.from(vm.textColumns, (column) => column.key), TEXT_COLUMNS.map((column) => column.key))
    const editable = vm.editorSections.flatMap((section) => section.fields).filter((field) => field.editable)
    assert.equal(editable.some((field) => field.key === 'ordered_by'), expected.includes('ordered_by'))
    assert.equal(editable.some((field) => field.key === 'remark'), manage)
    assert.equal(editable.some((field) => field.key === 'target_name'), edit)
    assert.equal(vm.canEditSheet, edit || manage)
    assert.equal(Boolean(vm.sheetCellLockReason({}, 'ordered_by')), !expected.includes('ordered_by'))
    assert.equal(Boolean(vm.sheetCellLockReason({}, 'remark')), !manage)
    assert.equal(Boolean(vm.sheetCellLockReason({}, 'target_name')), !edit)
    assert.equal(vm.sheetCellLockReason({}, 'ordered_at'), '只读')
    assert.equal(vm.sheetCellLockReason({}, 'synthesis_started_at'), '只读')
    const row = { id: 1, project_level: '普通', target_name: 'HER2', ordered_by: '甲', remark: '备注' }
    vm.list = [row]
    vm.onPageLoaded({ remark_limit: 1000 })
    for (const key of ['project_level', 'target_name', 'ordered_by', 'remark']) {
      row[key] = `${row[key]}-新`
      await vm.commitCell(row, key)
    }
    assert.deepEqual(saved.map((payload) => Object.keys(payload).find((key) => key !== 'id' && key !== '_expected')), expected)
    for (const payload of saved) {
      const key = Object.keys(payload).find((item) => item !== 'id' && item !== '_expected')
      assert.equal(payload.id, 1)
      assert.ok(payload._expected && key in payload._expected)
    }
  }
})

test('对照药切换视图保留勾选，重查清空，非筛选列的静默刷新不丢勾选', async () => {
  const queries = []
  const page = createPage({
    fetchReferenceDrugList: async (query) => {
      queries.push(query)
      return { items: [{ id: 1, ref_no: 'REF-1' }, { id: 2, ref_no: 'REF-2' }], total: 2, remark_limit: 1000 }
    },
  })
  const cleared = []
  const vm = {
    ...page.data(),
    ...page.methods,
    viewMode: 'workbench',
    isExcelMode: false,
    listQuery: { page: 1, limit: 20, keyword: 'REF', sort_field: '', sort_dir: '' },
    detailSession: { rowId: null, canLeave: () => true, showRow: () => true, afterDetail: (data) => data },
    async flushPendingSheetEdits() { return true },
    headerFilterState: () => false,
    $refs: { workbenchTable: { $refs: { table: { clearSelection() { cleared.push('table') }, toggleRowSelection() {} } } } },
    sheetEl: () => null,
    $nextTick(fn) { fn?.(); return Promise.resolve() },
    loadListPage(fetchPage, _message, options) {
      return fetchPage(vm.listQuery).then((data) => {
        vm.list = data.items
        vm.onPageLoaded(data)
        return options
      })
    },
  }
  Object.defineProperty(vm, 'isExcelMode', { get() { return this.viewMode === 'excel' }, configurable: true })
  vm.list = [{ id: 1 }, { id: 2 }]
  vm.onPageLoaded({ remark_limit: 1000 })
  vm.onSelectionChange([{ id: 1 }, { id: 2 }])
  await vm.toggleViewMode()
  assert.equal(vm.viewMode, 'excel')
  assert.deepEqual(vm.selectedRows.map((row) => row.id), [1, 2])
  await vm.toggleViewMode()
  assert.equal(vm.viewMode, 'workbench')
  assert.deepEqual(vm.selectedRows.map((row) => row.id), [1, 2])

  vm.detailSession.showRow = () => false
  await vm.toggleViewMode()
  assert.equal(vm.viewMode, 'workbench')

  vm.detailSession.showRow = () => true
  vm.onSelectionChange([{ id: 1 }])
  await vm.getList()
  assert.equal(vm.selectedRows.length, 0)
  assert.equal(queries.length, 1)

  vm.onSelectionChange([{ id: 1 }, { id: 2 }])
  const kept = vm.selectedRows.map((row) => row.id)
  await vm.saveSheetCells([{ rowIndex: 0, key: 'project_level', text: '加急' }], {})
  assert.deepEqual(vm.selectedRows.map((row) => row.id), kept)

  await vm.saveSheetCells([{ rowIndex: 0, key: 'target_name', text: 'HER2' }], {})
  assert.equal(vm.selectedRows.length, 0)
})

test('对照药 Excel 翻页、筛选和静默重排行清空旧选区，原行静默刷新保留选区与勾选', async () => {
  const page = createPage()
  const range = { r1: 0, r2: 1, c1: 2, c2: 2 }
  const vm = {
    ...page.data(),
    ...page.methods,
    $refs: {},
    isExcelMode: true,
    listQuery: { page: 1, limit: 20 },
    list: [{ id: 1 }, { id: 2 }],
    selectedRows: [{ id: 1 }],
    sheetRange: range,
    flushViewEdits: async () => true,
    clearSheetRange() { this.sheetRange = null },
    async loadListPage() {
      if (this.fail) return false
      this.list = this.nextRows || this.list.map(row => ({ ...row }))
      this.onPageLoaded({})
      return true
    },
  }
  await vm.getList({ silent: true })
  assert.equal(vm.sheetRange, range)
  assert.deepEqual(vm.selectedRows.map(row => row.id), [1])
  vm.nextRows = [{ id: 2 }, { id: 1 }]
  await vm.getList({ silent: true })
  assert.equal(vm.sheetRange, null)
  assert.deepEqual(vm.selectedRows.map(row => row.id), [1])
  vm.sheetRange = range
  vm.nextRows = [{ id: 3 }, { id: 4 }]
  await vm.changePage(2)
  assert.equal(vm.sheetRange, null)
  assert.equal(vm.selectedRows.length, 0)
  vm.sheetRange = range
  vm.fail = true
  await vm.getList()
  assert.equal(vm.sheetRange, range)
  vm.fail = false
  vm.listQuery.keyword = '关键词'
  await vm.getList()
  assert.equal(vm.sheetRange, null)
})

test('对照药每页50条起锁表头，表头筛选在查询前，写明当页下载范围并将固定操作放在末尾', async () => {
  assert.match(template, /'is-list-table-locked': listTableLocked/)
  assert.match(template, /ref="listTableBody" class="list-table-body"/)
  assert.match(template, /:height="listTableHeight"/)
  assert.doesNotMatch(template, /page-sizes/)
  assert.match(template, /<WorkbenchKeywordFilter[\s\S]*?v-bind="quickFilterBind"[\s\S]*?placeholder="名称 \/ 关键词"[\s\S]*?title="搜索内部编号、靶点、抗体名称、重链名称、轻链名称、下单人"/)
  assert.match(template, /<template #conditions>\s*<WorkbenchHeaderFilterChip v-bind="headerChipBind" \/>\s*<\/template>/)
  assert.match(template, /勾选和「下载所选」仅限当前页记录，重新查询或翻页后清空勾选。/)
  assert.match(template, /请先在本页勾选要下载的记录/)
  assert.match(template, /与当前列表勾选无关/)
  assert.equal(WORKBENCH_COLUMNS.at(-1).width, 108)
  assert.equal(WORKBENCH_COLUMNS.at(-1).fixed, 'right')
  assert.equal(WORKBENCH_COLUMNS.at(-2).key, 'remark')
  assert.match(source, /\.reference-drug-page :deep\(\.ops-actions > \.ops-upload\)/)

  let downloaded = 0
  const page = createPage({
    downloadListExcel: () => { downloaded++ },
  })
  const vm = { ...page.data(), ...page.methods, showAdvancedOps: true }
  await vm.downloadTemplate()
  assert.equal(vm.showAdvancedOps, false)
  assert.equal(downloaded, 1)
})
