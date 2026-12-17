import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, parse } from 'vue/compiler-sfc'

const workbenchExcelMixin = {
  methods: {
    coerceSheetValue(_key, value) {
      const text = String(value ?? '').trim()
      return { ok: true, value: text || null }
    },
    sheetFormatter() {},
    sheetDirectTextValue() { return '' },
    saveSheetCells() { return Promise.resolve(true) },
  },
}

function source(file) {
  return readFileSync(new URL(file, import.meta.url), 'utf8')
}

const SHEET_EDITABLE = new Set(
  [...source('lnpOrderColumns.js').match(/export const SHEET_EDITABLE = new Set\(\[([\s\S]*?)\]\)/)[1].matchAll(/'([^']+)'/g)]
    .map((match) => match[1]),
)

function pageMethods(bindings = {}) {
  const filename = 'LnpOrderList.vue'
  const { descriptor } = parse(source(filename), { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const page = scriptAst.find((node) => node.type === 'ExportDefaultDeclaration').declaration
  const methods = page.properties.find((prop) => prop.key.name === 'methods').value
  return runInNewContext(`(${descriptor.script.content.slice(methods.start, methods.end)})`, {
    showPrepVolume: (value) => String(value ?? ''),
    SHEET_EDITABLE,
    workbenchExcelMixin,
    ...bindings,
  })
}

test('下单工作台与 Excel 分开挂载，抽屉用普通紧凑尺寸', () => {
  const text = source('LnpOrderList.vue')
  const table = text.match(/<WorkbenchDataTable\b[\s\S]*?<\/WorkbenchDataTable>/)[0]
  const sheet = text.match(/<WorkbenchSheet\b[\s\S]*?<\/WorkbenchSheet>/)[0]
  assert.match(table, /v-if="viewMode === 'workbench'"/)
  assert.match(table, /@row-click="openDrawer"/)
  assert.match(text, /<WorkbenchSheet\s+v-else/)
  assert.match(sheet, />详情</)
  assert.doesNotMatch(sheet, /@(row|cell)-(click|dblclick)/)
  assert.match(sheet, /#cell-build_started_on/)
  assert.match(sheet, /#cell-linear_finished_on/)
  assert.match(text, /size="min\(560px, 100vw\)"/)
  assert.match(text, /label-width="92px"/)
  assert.match(text, /compact-detail/)
  assert.match(table, /:storage-key="viewPrefsStorageKey"/)
  assert.match(source('lnpOrderColumns.js'), /lnpOrderWorkbench\.v1/)
  assert.match(text, /@reset-columns="resetSheetColumnOrder"/)
  assert.match(text, /@reset="reset"/)
  assert.match(text, /saveBatch: batchSaveLnpOrders/)
  assert.match(source('lnpOrderColumns.js'), /lnpOrderSheet\.v1/)
  assert.match(table, /#remark=/)
  assert.doesNotMatch(sheet, /备注/)
  const drawer = text.match(/<WorkbenchDrawer\b[\s\S]*?<\/WorkbenchDrawer>/)[0]
  assert.doesNotMatch(drawer, /备注/)
  const sheetKeys = source('lnpOrderColumns.js').match(/const SHEET_KEYS = \[([\s\S]*?)\]/)[1]
  assert.doesNotMatch(sheetKeys, /remark/)
})

test('专用日期和只读列不能改，备注不在可编辑列里', () => {
  const vm = {
    ...pageMethods(),
    canEdit: true,
    sheetReadonlyLockReason: (key) => `只读:${key}`,
  }
  for (const key of ['build_started_on', 'build_finished_on', 'linear_started_on', 'linear_finished_on', 'lnp_order_id', 'library_no', 'remark']) {
    assert.match(vm.sheetCellLockReason({}, key), /^只读:/, key)
  }
  assert.equal(vm.sheetCellLockReason({}, 'project_code'), '')
  assert.equal(vm.sheetCellLockReason({}, 'gap_note'), '')
  vm.canEdit = false
  assert.equal(vm.sheetCellLockReason({}, 'status'), '你没有编辑权限')
  assert.match(vm.sheetCellLockReason({}, 'adjuvant_name'), /^只读:/)
})

test('表格单格失败只回退当前格，切换视图不把未确认值写成新基线', async () => {
  const calls = []
  const vm = {
    ...pageMethods({
      saveLnpOrder: async ({ project_code, _expected }) => {
        calls.push([project_code, _expected.project_code])
        throw new Error('冲突')
      },
      notifyApiError() {},
    }),
    canEdit: true,
    editableKeys: new Set(['project_code']),
    list: [{ id: 1, project_code: '已写进格子' }, { id: 2, project_code: '下一行' }],
    pendingSaves: new Map(),
    rowBaselines: new Map([[1, { id: 1, project_code: '原值' }]]),
    listMrnaUi: {},
    mrnaQueued: {},
    drawerVisible: false,
    editingRow: null,
    navigationSeq: 0,
    viewMode: 'excel',
    flushViewEdits: async () => true,
    refreshAfterSave() {},
  }
  assert.equal(await vm.persistRow(vm.list[0], 'project_code'), false)
  assert.deepEqual(calls, [['已写进格子', '原值']])
  assert.equal(vm.list[0].project_code, '原值')
  assert.equal(vm.list[1].project_code, '下一行')
  assert.equal(vm.editingRow, null)
  vm.list[0].project_code = '后续输入'
  await vm.toggleViewMode()
  await vm.toggleViewMode()
  assert.equal(vm.baselineValue(1, 'project_code'), '原值')
  await vm.persistRow(vm.list[0], 'project_code')
  assert.deepEqual(calls.at(-1), ['后续输入', '原值'])
})

test('Excel 迟到的失败不回退继续输入的值，不给同一行的抽屉误报失败', async () => {
  const gate = Promise.withResolvers()
  const vm = {
    ...pageMethods({ saveLnpOrder: () => gate.promise, notifyApiError() {} }),
    canEdit: true,
    editableKeys: new Set(['project_code']),
    list: [{ id: 1, project_code: '提交值' }],
    pendingSaves: new Map(),
    rowBaselines: new Map([[1, { id: 1, project_code: '原值' }]]),
    editingRow: { id: 1, project_code: '抽屉草稿' },
    manualSnapshot: { project_code: '原值' },
    saveFailed: false,
  }
  const pending = vm.persistRow(vm.list[0], 'project_code')
  await Promise.resolve()
  vm.list[0].project_code = '后续输入'
  gate.reject(new Error('保存失败'))
  assert.equal(await pending, false)
  assert.equal(vm.list[0].project_code, '后续输入')
  assert.equal(vm.baselineValue(1, 'project_code'), '原值')
  assert.equal(vm.editingRow.project_code, '抽屉草稿')
  assert.equal(vm.saveFailed, false)
})

test('下单翻页、筛选重查和静默换行后清空旧选区；加载失败或原行静默刷新不清', async () => {
  const range = { r1: 0, r2: 1, c1: 2, c2: 2 }
  const vm = {
    ...pageMethods({ fetchLnpOrders() {} }),
    navigationSeq: 0,
    listQuery: { page: 1, limit: 20, sort_field: 'project_code' },
    list: [{ id: 1 }, { id: 2 }],
    sheetRange: range,
    flushViewEdits: async () => true,
    headerFilterState: () => false,
    clearSheetRange() { this.sheetRange = null },
    async loadListPage() {
      if (this.fail) return false
      this.list = this.nextRows || this.list.map(row => ({ ...row }))
      return true
    },
  }
  await vm.getList({ silent: true })
  assert.equal(vm.sheetRange, range)
  vm.fail = true
  await vm.getList()
  assert.equal(vm.sheetRange, range)
  vm.fail = false
  vm.nextRows = [{ id: 3 }, { id: 4 }]
  await vm.changePage(2)
  assert.equal(vm.sheetRange, null)
  vm.sheetRange = range
  await vm.refreshAfterSave('project_code')
  assert.equal(vm.sheetRange, null)
  vm.sheetRange = range
  vm.nextRows = [{ id: 4 }, { id: 3 }]
  await vm.getList({ silent: true })
  assert.equal(vm.sheetRange, null)
})

test('下单翻页等待编辑保存，失败保留页码和每页条数', async () => {
  const calls = []
  const vm = {
    ...pageMethods(), navigationSeq: 0, listQuery: { page: 3, limit: 50 },
    flushViewEdits: async () => false,
    getList({ flushEditor }) { calls.push([this.listQuery.page, this.listQuery.limit, flushEditor]) },
  }
  await vm.changePage(1, 500)
  assert.deepEqual(vm.listQuery, { page: 3, limit: 50 })
  vm.flushViewEdits = async () => true
  await Promise.all([vm.changePage(2), vm.changePage(1, 100)])
  assert.deepEqual(calls, [[1, 100, false]])
})

test('批量保存交给混入，刷新回调不再等待自己', async () => {
  const text = source('LnpOrderList.vue')
  assert.match(text, /workbenchExcelMixin\.methods\.saveSheetCells\.call/)
  assert.doesNotMatch(text, /rowSavePayload\s*\(/)
  assert.match(text, /options\.flushEditor !== false/)

  let flushed = 0
  let loaded = 0
  const page = {
    ...pageMethods({ fetchLnpOrders() { return {} } }),
    listQuery: { keyword: '', sort_field: 'project_code' },
    pendingSaves: new Map([[1, new Promise(() => {})]]),
    headerFilterState: () => false,
    flushViewEdits: async () => { flushed += 1; return true },
    loadListPage: async () => { loaded += 1; return true },
  }
  assert.equal(await page.getList({ flushEditor: false }), true)
  assert.equal(flushed, 0)
  assert.equal(loaded, 1)
  await page.refreshAfterSave('project_code')
  assert.equal(flushed, 0)
  assert.equal(loaded, 2)
})

test('其他不能当作脂质或 mRNA 类型写入', () => {
  const vm = { ...pageMethods({ workbenchExcelMixin }) }
  assert.equal(vm.coerceSheetValue('mrna_type', '其他', {}).ok, false)
  assert.equal(vm.coerceSheetValue('lipid', ' 其他 ', {}).ok, false)
  assert.deepEqual(vm.coerceSheetValue('mrna_type', ' 手填类型 ', {}), { ok: true, value: '手填类型' })
  assert.match(vm.sheetValidationExtraMessage('lipid', 'lipid_other'), /脂质体/)
})
