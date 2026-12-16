import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { reactive } from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { applyProteinOrderChange, dirtyFieldsKeepingTargetName } from './transfectionOrderSync.js'

const filename = 'TransfectionList.vue'
const sourceText = readFileSync(new URL(filename, import.meta.url), 'utf8')
const { descriptor, errors } = parse(sourceText, { filename })
assert.deepEqual(errors, [])
assert.deepEqual(compileTemplate({ source: descriptor.template.content, filename, id: filename }).errors, [])
const { scriptAst } = compileScript(descriptor, { id: filename })
const options = scriptAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
const pageMethodNodes = options.find(node => node.key.name === 'methods').value.properties
  .filter(node => node.type === 'ObjectMethod')
const pageMethodNames = new Set(pageMethodNodes.map(node => node.key.name))
const methodSource = pageMethodNodes.map(node => descriptor.script.content.slice(node.start, node.end)).join(',')
const computedNodes = options.find(node => node.key.name === 'computed').value.properties
  .filter(node => node.type === 'ObjectMethod')
const pickComputed = name => {
  const node = computedNodes.find(item => item.key.name === name)
  return descriptor.script.content.slice(node.start, node.end)
}
const readonly = scriptAst.find(node => node.declarations?.[0]?.id.name === 'READONLY_KEYS')

const tableFilename = 'WorkbenchDataTable.vue'
const tableUrl = new URL('../../../components/workbench/WorkbenchDataTable.vue', import.meta.url)
const tableSource = readFileSync(tableUrl, 'utf8')
const { descriptor: tableDescriptor, errors: tableErrors } = parse(tableSource, { filename: tableFilename })
assert.deepEqual(tableErrors, [])
assert.deepEqual(compileTemplate({ source: tableDescriptor.template.content, filename: tableFilename, id: tableFilename }).errors, [])
const { scriptAst: tableAst } = compileScript(tableDescriptor, { id: tableFilename })
const tableDefault = tableAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
const tableMethodSource = tableDefault.find(node => node.key.name === 'methods').value.properties
  .filter(node => node.type === 'ObjectMethod')
  .map(node => tableDescriptor.script.content.slice(node.start, node.end)).join(',')
const tableComputedSource = tableDefault.find(node => node.key.name === 'computed').value.properties
  .filter(node => node.type === 'ObjectMethod')
  .map(node => tableDescriptor.script.content.slice(node.start, node.end)).join(',')

const drawerMixinSource = readFileSync(
  new URL('../../../components/workbench/workbenchDrawerMixin.js', import.meta.url),
  'utf8',
)
  .replace(/^import .*$/gm, '')
  .replace(/^export const /gm, 'const ')
  .replaceAll('import.meta.env', '({})')
  .replace('export default', 'const drawerMixin =')
const drawerMixin = runInNewContext(`${drawerMixinSource}; drawerMixin`, {
  ElMessage: { warning() {} },
  getTiterPriorityTone: () => 'info',
  uniqueNames: list => list,
  cleanFieldValue: (_field, value) => (typeof value === 'string' ? value.trim() || null : value ?? null),
  joinTags: (_opts, value) => value,
  multiValues: (_opts, value) => value,
  splitTags: value => (value ? String(value).split('、') : []),
  syncTextareaHeights() {},
  get document() { return globalThis.document || {} },
  get HTMLElement() { return globalThis.HTMLElement || class {} },
  get HTMLInputElement() { return globalThis.HTMLInputElement || class {} },
  get Element() { return globalThis.Element || class {} },
  JSON,
  Map,
  Set,
  Promise,
  Boolean,
  String,
  Array,
})

const TYPE_PCR = 'PCR转染'
const TYPE_PLASMID = '质粒转染'

function createTableVm({ expand = false, hasSlot = false, attrs = { 'row-key': 'id' } } = {}) {
  const evaluated = runInNewContext(
    `({ computed: { ${tableComputedSource} }, methods: { ${tableMethodSource} } })`,
    {
      COLUMN_TEXT_COLORS: [],
      columnTextClass: () => '',
      createColumnOrder: () => ({ loadPreferences: () => ({ orderedColumns: [], hiddenKeys: [], columnWidths: {}, columnColors: {} }) }),
      window: globalThis.window,
      Element: globalThis.Element,
      ResizeObserver: globalThis.ResizeObserver,
      setTimeout,
      clearTimeout,
      requestAnimationFrame: fn => setTimeout(fn, 0),
      cancelAnimationFrame: id => clearTimeout(id),
      Math,
      Number,
      String,
      Boolean,
      Array,
      Set,
      Map,
    },
  )
  const emitted = []
  const state = reactive({
    ...evaluated.methods,
    columns: [],
    anchorColumns: [],
    pinFirst: 'project_code',
    pinLast: 'actions',
    expand,
    $attrs: attrs,
    $slots: hasSlot ? { expand: () => [] } : {},
    $refs: {},
    $nextTick: fn => Promise.resolve().then(fn),
    $emit: (event, ...args) => emitted.push([event, ...args]),
    emitted,
    get hasRowExpand() { return evaluated.computed.hasRowExpand.call(this) },
    get activeExpandKeys() { return evaluated.computed.activeExpandKeys.call(this) },
    get tableAttrs() { return evaluated.computed.tableAttrs.call(this) },
  })
  return state
}

function page(api = {}) {
  const crudMixin = {
    methods: {
      onListLoaded(data) {
        if (!this.stats) return
        this.stats = Object.fromEntries(Object.keys(this.stats).map(key => [key, data?.stats?.[key] || 0]))
      },
    },
  }
  const excelMixin = {
    methods: {
      async toggleViewMode() {
        if (this.isExcelMode) {
          if (this.flushPendingSheetEdits && !await this.flushPendingSheetEdits()) return
          this.viewMode = 'workbench'
          return
        }
        this.closeDrawer?.()
        this.viewMode = 'excel'
      },
    },
  }
  const source = `${descriptor.script.content.slice(readonly.start, readonly.end)}
    ;({
      methods: { ${methodSource} },
      computed: {
        ${pickComputed('matchesCurrentOrder')},
        ${pickComputed('pcrExpandKeys')},
        ${pickComputed('pcrExpand')},
      },
    })`
  const { methods, computed } = runInNewContext(source, {
    SCHEDULE_DATE_KEYS: new Set(['transfected_on', 'finished_on']),
    HANDOFF_LOCKED_KEYS: ['transfection_type', 'status', 'transfected_on', 'finished_on'],
    SYNTHESIS_AUTOFILL_KEYS: ['target_codes', 'target_type', 'synthetic_count', 'synthetic_date', 'arrival_date'],
    DERIVED_FIELDS: ['status', 'transfected_on', 'finished_on'],
    STATUS_CONCLUDED: '结题',
    TYPE_PCR,
    TYPE_PLASMID,
    workbenchDrawerMixin: drawerMixin,
    workbenchCrudMixin: crudMixin,
    workbenchExcelMixin: excelMixin,
    applyProteinOrderChange,
    dirtyFieldsKeepingTargetName,
    plateNumbersText: list => (Array.isArray(list) ? list.join('\n') : ''),
    plateNumbersFromText: text => String(text || '').split('\n').map(s => s.trim()).filter(Boolean),
    emptyQuery: () => ({ page: 1, limit: 20 }),
    ElMessage: { success() {}, warning() {}, info() {} },
    notifyApiError(error) { throw error },
    get document() { return globalThis.document },
    get HTMLElement() { return globalThis.HTMLElement },
    JSON,
    Set,
    Number,
    String,
    Boolean,
    Array,
    ...api,
  })
  const baseDrawerData = drawerMixin.data()
  const vm = reactive({
    ...baseDrawerData,
    ...drawerMixin.methods,
    ...excelMixin.methods,
    ...crudMixin.methods,
    ...methods,
    canEdit: true,
    canOperateSchedule: false,
    viewMode: 'workbench',
    get isExcelMode() { return this.viewMode === 'excel' },
    calls: [],
    list: [],
    stats: { 待转染: 0 },
    listQuery: { page: 1, limit: 20 },
    pcrExpandedId: null,
    pcrRowVersions: {},
    plateDraft: '',
    synthesisMatches: [],
    synthesisMatchHint: '',
    synthesisMatchRequest: null,
    orderActionBusy: false,
    creating: false,
    createVisible: false,
    createType: TYPE_PLASMID,
    consumingFocus: false,
    drawerFieldDefs: [{ key: 'project_code' }, { key: 'plate_nos' }, { key: 'synthesis_code' }],
    editingRow: { id: 1, synthesis_code: 'A' },
    $refs: {},
    $nextTick: fn => Promise.resolve().then(fn),
    cloneSheetValue: value => (value == null ? value : JSON.parse(JSON.stringify(value))),
    patchExistingListRow(saved, fields) {
      const target = this.list.find(item => item.id === saved?.id)
      if (!target) return
      const keys = fields?.length ? this.savedFieldKeys(fields) : Object.keys(saved)
      for (const key of keys) {
        if (key in saved) target[key] = this.cloneSheetValue(saved[key])
      }
    },
    workbenchField: () => undefined,
    get editingIndex() { return drawerMixin.computed.editingIndex.call(this) },
    get matchesCurrentOrder() { return computed.matchesCurrentOrder.call(this) },
    get pcrExpandKeys() { return Array.from(computed.pcrExpandKeys.call(this)) },
    get pcrExpand() { return computed.pcrExpand.call(this) },
    submitRowFields(row, fields) {
      if (this.editingId === row.id && this.editingRow && row !== this.editingRow) {
        for (const key of fields) this.editingRow[key] = this.cloneSheetValue(row[key])
      }
      this.calls.push([row.id, ...fields])
      const saved = JSON.parse(JSON.stringify(row))
      this.applySavedFields(saved, fields)
      return saved
    },
  })
  return vm
}

test('仅管理人可保存备注和管理日期，普通编辑人只能改普通字段', async () => {
  const vm = page()
  Object.assign(vm.editingRow, { remark: '新备注', transfected_on: '2026-12-01', finished_on: '2026-12-02', detection_remark: '新检测', instrument_on: '2026-12-03' })
  for (const [canEdit, canOperateSchedule, allowed] of [
    [false, true, ['remark', 'transfected_on', 'finished_on']],
    [true, false, ['detection_remark']],
    [false, false, []],
  ]) {
    Object.assign(vm, { canEdit, canOperateSchedule, calls: [] })
    for (const key of ['remark', 'transfected_on', 'finished_on', 'detection_remark', 'instrument_on']) {
      vm.updateRowBaseline({ id: 1, remark: '', transfected_on: null, finished_on: null, detection_remark: '', instrument_on: null })
      await vm.saveRowField(vm.editingRow, key)
    }
    assert.deepEqual(vm.calls.map(call => call[1]), allowed)
  }
})

test('错序响应只保留新候选，切单和同单改码均不能套用旧候选', async () => {
  const first = Promise.withResolvers()
  const second = Promise.withResolvers()
  const vm = page({ fetchTransfectionSynthesisMatches: key => key === 'A' ? first.promise : second.promise })
  const a = vm.refreshSynthesisMatches(vm.editingRow)
  vm.editingRow = { id: 2, synthesis_code: 'B' }
  const b = vm.refreshSynthesisMatches(vm.editingRow)
  second.resolve({ items: [{ id: 21 }, { id: 22 }] })
  await b
  first.resolve({ items: [{ id: 11 }, { id: 12 }] })
  await a
  const item = vm.synthesisMatches[0]
  assert.equal(item.id, 21)
  vm.editingRow.synthesis_code = 'C'
  await vm.applySynthesisMatch(item)
  vm.editingRow = { id: 3, synthesis_code: 'B' }
  await vm.applySynthesisMatch(item)
  assert.equal(vm.calls.length, 0)
})

test('只有当前候选可以点，连续点击只提交一次', async () => {
  const vm = page({ fetchTransfectionSynthesisMatches: async () => ({ items: [{ id: 1 }, { id: 2 }] }) })
  await vm.refreshSynthesisMatches(vm.editingRow)
  await vm.applySynthesisMatch({ id: 1 })
  assert.equal(vm.calls.length, 0)
  const item = vm.synthesisMatches[0]
  await Promise.all([vm.applySynthesisMatch(item), vm.applySynthesisMatch(item)])
  assert.equal(vm.calls.length, 1)
})

test('结题确认时不重复弹窗或同时交接，取消后释放锁', async () => {
  const response = Promise.withResolvers()
  let asks = 0
  const vm = page({ ElMessageBox: { confirm() { asks++; return response.promise } } })
  vm.canOperateSchedule = true
  const pending = vm.handleConclude(vm.editingRow)
  await vm.handleConclude(vm.editingRow)
  await vm.handleHandoff(vm.editingRow)
  assert.equal(asks, 1)
  response.reject('cancel')
  await pending
  assert.equal(vm.orderActionBusy, false)
})

test('转染列表支持点击和右键重置，窄屏弹层不超出视口，主表不铺输入框', () => {
  const template = descriptor.template.content
  assert.match(template, /@contextmenu\.prevent="resetFilters"/)
  assert.match(template, /@click="resetFilters">重置<\/el-button>/)
  assert.match(template, /<WorkbenchDrawer\b[^>]*size="min\(560px, 100vw\)"/)
  assert.match(template, /<el-dialog\b[^>]*width="min\(460px, 94vw\)"/)
  const table = template.match(/<WorkbenchDataTable\b[\s\S]*?<\/WorkbenchDataTable>/)[0]
  assert.doesNotMatch(table, /<el-(input|date-picker|select)\b/i)
  assert.match(table, /<TransfectionPcrRows\s+v-if="pcrExpandKeys\.includes\(row\.id\)"/)
})

test('普通行点击始终走原工作台抽屉，取消首次点行展开且开抽屉不再自动展开', async () => {
  assert.equal(pageMethodNames.has('onWorkbenchRowClick'), false)
  assert.equal(pageMethodNames.has('onPcrRowClick'), false)
  assert.equal(pageMethodNames.has('onDrawerOpened'), false)

  const pcr1 = { id: 10, transfection_order_id: 'TRF-01', transfection_type: TYPE_PCR, pcr_rows: [] }
  const pcr2 = { id: 11, transfection_order_id: 'TRF-02', transfection_type: TYPE_PCR, pcr_rows: [] }
  const plasmid = { id: 12, transfection_order_id: 'TRF-03', transfection_type: TYPE_PLASMID, pcr_rows: [] }
  const vm = page({
    saveTransfectionOrder: async payload => ({ id: 13, transfection_order_id: 'TRF-04', ...payload }),
  })
  vm.editingRow = null
  vm.editingId = null
  vm.drawerVisible = false
  vm.list = [pcr1, pcr2, plasmid]
  vm.acceptListRows()

  const cellEvent = { target: { closest: () => null } }

  // 第一次点 PCR 行即直接打开抽屉，不自动展开明细
  vm.onWorkbenchRowClick(pcr1, null, cellEvent)
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingId, 10)
  assert.equal(vm.pcrExpandedId, null)
  assert.deepEqual(vm.pcrExpandKeys, [])

  // 再次点同一 PCR 行关闭抽屉，仍不展开明细
  vm.onWorkbenchRowClick(pcr1, null, cellEvent)
  assert.equal(vm.drawerVisible, false)
  assert.equal(vm.editingId, null)
  assert.deepEqual(vm.pcrExpandKeys, [])

  // 打开抽屉后上下条切换到另一条 PCR 行，也不自动展开
  vm.onWorkbenchRowClick(pcr1, null, cellEvent)
  vm.shiftEditor(1)
  assert.equal(vm.editingId, 11)
  assert.deepEqual(vm.pcrExpandKeys, [])

  // 先手动展开 PCR 行 10，再点质粒转染行打开详情：抽屉切到质粒行，已展开的 PCR 明细保持不动
  await vm.togglePcrExpand(pcr1)
  assert.deepEqual(vm.pcrExpandKeys, [10])
  vm.onWorkbenchRowClick(plasmid, null, cellEvent)
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingId, 12)
  assert.deepEqual(vm.pcrExpandKeys, [10])

  // 新建 PCR 工单打开抽屉时不自动展开
  vm.pcrExpandedId = null
  vm.createType = TYPE_PCR
  vm.getList = async () => {
    vm.list = [{ id: 13, transfection_order_id: 'TRF-04', transfection_type: TYPE_PCR, pcr_rows: [] }, pcr1]
    return true
  }
  await vm.confirmCreate()
  assert.equal(vm.drawerVisible, true)
  assert.equal(vm.editingId, 13)
  assert.equal(vm.pcrExpandedId, null)
  assert.deepEqual(vm.pcrExpandKeys, [])
})

test('WorkbenchDataTable 仅在传 expand 时启用，仅 PCR 行有键盘可用可收起的展开按钮', async () => {
  // 未传 expand 时完全不启用，不影响其它工作台页面
  const plainTable = createTableVm({ expand: false, hasSlot: false, attrs: { 'row-key': 'id', border: true } })
  assert.equal(plainTable.hasRowExpand, false)
  assert.equal(plainTable.activeExpandKeys, undefined)
  assert.deepEqual(plainTable.tableAttrs, { 'row-key': 'id', border: true })
  assert.equal(plainTable.canExpandRow({ id: 1, transfection_type: TYPE_PCR }, 0), false)

  // 即使只有插槽而未传 expand 属性也不启用
  const slotOnlyTable = createTableVm({ expand: false, hasSlot: true })
  assert.equal(slotOnlyTable.hasRowExpand, false)

  // TransfectionList 传入 pcrExpand 与 #expand 插槽时启用
  assert.match(descriptor.template.content, /:expand="pcrExpand"/)
  assert.match(descriptor.template.content, /@expand-toggle="togglePcrExpand"/)
  assert.match(tableDescriptor.template.content, /<button[\s\S]*?type="button"[\s\S]*?class="wb-expand-btn"[\s\S]*?:aria-expanded="isRowExpanded\(scope\.row\)"[\s\S]*?:aria-label="expandTriggerLabel\(scope\.row, isRowExpanded\(scope\.row\)\)"/)

  const pcr1 = { id: 21, transfection_type: TYPE_PCR }
  const pcr2 = { id: 22, transfection_type: TYPE_PCR }
  const plasmid = { id: 23, transfection_type: TYPE_PLASMID }
  const vm = page()
  vm.editingRow = null
  vm.editingId = null
  vm.drawerVisible = false
  vm.list = [pcr1, pcr2, plasmid]

  const expandTable = createTableVm({ expand: vm.pcrExpand, hasSlot: true, attrs: { 'row-key': 'id' } })
  assert.equal(expandTable.hasRowExpand, true)
  assert.equal(expandTable.canExpandRow(pcr1, 0), true)
  assert.equal(expandTable.canExpandRow(plasmid, 2), false)
  assert.equal(expandTable.isRowExpanded(pcr1), false)
  assert.equal(expandTable.expandTriggerLabel(pcr1, false), '展开板号与重轻链')

  // 点按钮只切换明细，阻止冒泡且不打开抽屉
  let stopped = 0
  expandTable.onExpandTriggerClick(pcr1, { stopPropagation() { stopped += 1 } })
  assert.equal(stopped, 1)
  assert.deepEqual(expandTable.emitted.at(-1), ['expand-toggle', pcr1, true])
  await vm.togglePcrExpand(pcr1)
  expandTable.expand = vm.pcrExpand
  assert.deepEqual(vm.pcrExpandKeys, [21])
  assert.equal(vm.drawerVisible, false)
  assert.equal(expandTable.isRowExpanded(pcr1), true)
  assert.equal(expandTable.expandTriggerLabel(pcr1, true), '收起板号与重轻链')

  // 点另一条 PCR 行的展开按钮：单行切换到新行
  await vm.togglePcrExpand(pcr2)
  expandTable.expand = vm.pcrExpand
  assert.deepEqual(vm.pcrExpandKeys, [22])
  assert.equal(vm.drawerVisible, false)

  // 再点当前已展开行的按钮：收起明细
  await vm.togglePcrExpand(pcr2)
  expandTable.expand = vm.pcrExpand
  assert.deepEqual(vm.pcrExpandKeys, [])
  assert.equal(vm.drawerVisible, false)

  // 质粒行不可展开
  expandTable.onExpandTriggerClick(plasmid, { stopPropagation() {} })
  assert.equal(expandTable.emitted.length, 1)
  await vm.togglePcrExpand(plasmid)
  assert.deepEqual(vm.pcrExpandKeys, [])
})

test('展开区子表与拖选交互不误开行详情，Element Plus 滚动视口可视宽度测量正确', (t) => {
  const vm = page()
  vm.editingRow = null
  vm.editingId = null
  vm.drawerVisible = false
  const pcr = { id: 31, transfection_type: TYPE_PCR }
  vm.list = [pcr]

  // 展开区及展开按钮选择器均忽略行点击
  for (const matched of ['.wb-row-expand', '.el-table__expanded-cell', '.wb-expand-btn', '.wb-expand-cell', '.wb-expand-trigger-col']) {
    const event = {
      target: {
        closest: selector => selector.split(',').some(item => item.trim() === matched) ? {} : null,
      },
    }
    assert.equal(vm.workbenchRowClickIgnored(event), true)
    vm.onWorkbenchRowClick(pcr, null, event)
    assert.equal(vm.drawerVisible, false)
  }

  // 从展开区按下拖选到外部主表行松开时，吞掉跨行误派发的 click，不影响展开区内部点击及后续正常点行
  const listeners = new Map()
  class MockElement {
    constructor(zone) { this.zone = zone }
    closest(selector) {
      return this.zone && selector.includes(this.zone) ? this : null
    }
  }
  globalThis.Element = MockElement
  globalThis.window = {
    addEventListener(type, fn) { listeners.set(type, fn) },
    removeEventListener(type, fn) { if (listeners.get(type) === fn) listeners.delete(type) },
  }
  t.after(() => {
    delete globalThis.Element
    delete globalThis.window
  })

  const expandTable = createTableVm({ expand: true, hasSlot: true })
  expandTable.onExpandAreaMouseDown({ button: 2 })
  assert.equal(listeners.size, 0)
  for (const interrupt of ['contextmenu', 'blur', 'mousedown']) {
    expandTable.onExpandAreaMouseDown({ button: 0 })
    listeners.get(interrupt)()
    assert.equal(listeners.size, 0)
  }
  expandTable.onExpandAreaMouseDown({ button: 0 })
  assert.equal(typeof listeners.get('mouseup'), 'function')
  listeners.get('mouseup')()
  assert.equal(typeof listeners.get('click'), 'function')

  let rowClickStopped = 0
  let rowClickPrevented = 0
  listeners.get('click')({
    target: new MockElement('.el-table__row'),
    stopPropagation() { rowClickStopped += 1 },
    preventDefault() { rowClickPrevented += 1 },
  })
  assert.equal(rowClickStopped, 1)
  assert.equal(rowClickPrevented, 1)
  assert.equal(listeners.has('click'), false)

  // 展开区内部点击（子表输入框、按钮、复制粘贴选区）不被拦截
  expandTable.onExpandAreaMouseDown({ button: 0 })
  listeners.get('mouseup')()
  let innerStopped = 0
  listeners.get('click')({
    target: new MockElement('.wb-row-expand'),
    stopPropagation() { innerStopped += 1 },
    preventDefault() { innerStopped += 1 },
  })
  assert.equal(innerStopped, 0)

  // layoutExpandPanel 按外层 Element Plus .el-scrollbar__wrap 可视宽度设置 --wb-expand-width
  const styleMap = new Map()
  const scrollWrap = { clientWidth: 742 }
  const body = {
    clientWidth: 760,
    querySelector: sel => (sel.includes('.el-scrollbar__wrap') && !sel.includes('.el-table__expanded-cell') ? scrollWrap : null),
  }
  expandTable.$refs = {
    table: { $el: { querySelector: () => body } },
    wrap: {
      style: {
        getPropertyValue: key => styleMap.get(key) || '',
        setProperty: (key, val) => styleMap.set(key, val),
      },
      querySelector: () => body,
    },
  }
  expandTable.layoutExpandPanel()
  assert.equal(styleMap.get('--wb-expand-width'), '742px')
})

test('同一行编辑源唯一，展开区补存、非法输入拦截与切换离开失败保护完整', async (t) => {
  // 抽屉模板不重复渲染 TransfectionPcrRows，只保留列表展开区唯一编辑源
  const drawerTemplate = descriptor.template.content.slice(descriptor.template.content.indexOf('<WorkbenchDrawer'))
  assert.equal(drawerTemplate.includes('TransfectionPcrRows'), false)

  const pcr1 = {
    id: 41,
    transfection_order_id: 'TRF-41',
    transfection_type: TYPE_PCR,
    pcr_rows: [{ plate_no: 'P-01', heavy_chain: 'H1', light_chain: 'L1', quantity: '2' }],
  }
  const pcr2 = {
    id: 42,
    transfection_order_id: 'TRF-42',
    transfection_type: TYPE_PCR,
    pcr_rows: [],
  }
  const vm = page()
  vm.editingRow = null
  vm.editingId = null
  vm.drawerVisible = false
  vm.list = [pcr1, pcr2]
  vm.acceptListRows()

  // 同一行同时打开抽屉与展开区：修改 pcr_rows 后关闭抽屉，pcrRowsFor 始终读列表行不回退旧值
  vm.openDrawer(pcr1)
  await vm.togglePcrExpand(pcr1)
  const updatedRows = [{ plate_no: 'P-02', heavy_chain: 'H2', light_chain: 'L2', quantity: '5' }]
  await vm.onPcrRowsChange(pcr1, updatedRows)
  assert.deepEqual(vm.editingRow.pcr_rows, updatedRows)
  await vm.closeDrawer()
  assert.equal(vm.editingRow, null)
  assert.deepEqual(vm.pcrRowsFor(pcr1), updatedRows)

  // 展开区存在非法数量输入时，收起、切另一行展开、切 Excel 视图、翻页刷新与行操作均失焦提示并留在原处
  let blurred = 0
  let invalidQty = '12a'
  class ExpandInput {
    closest(sel) { return sel.includes('.wb-row-expand') ? this : null }
    blur() { blurred += 1 }
  }
  globalThis.HTMLElement = ExpandInput
  globalThis.document = {
    activeElement: new ExpandInput(),
    querySelectorAll: () => [{
      getAttribute: () => '3',
      querySelector: () => ({ value: invalidQty }),
    }],
  }
  t.after(() => {
    delete globalThis.HTMLElement
    delete globalThis.document
  })

  await vm.togglePcrExpand(pcr2)
  assert.equal(blurred, 1)
  assert.deepEqual(vm.pcrExpandKeys, [41])

  await vm.toggleViewMode()
  assert.equal(vm.viewMode, 'workbench')
  assert.deepEqual(vm.pcrExpandKeys, [41])

  assert.equal(await vm.flushAllEdits(), false)
  assert.equal(await vm.flushEditorForAction(pcr1), false)

  // 输入合法但保存失败时：阻止切换离开、保持当前展开行，并在列表回滚后递增版本重置子表草稿
  invalidQty = '8'
  const serverRows = [{ plate_no: 'P-02', heavy_chain: 'H2', light_chain: 'L2', quantity: '5' }]
  vm.submitRowFields = async (row) => {
    row.pcr_rows = JSON.parse(JSON.stringify(serverRows))
    return null
  }
  globalThis.document.activeElement = {
    closest: sel => (sel.includes('.wb-row-expand') ? {} : null),
    blur() {
      vm.onPcrRowsChange(pcr1, [{ plate_no: 'P-99', heavy_chain: 'H9', light_chain: 'L9', quantity: '8' }])
    },
  }
  Object.setPrototypeOf(globalThis.document.activeElement, ExpandInput.prototype)

  await vm.togglePcrExpand(pcr2)
  assert.deepEqual(vm.pcrExpandKeys, [41])
  assert.equal(vm.pcrRowVersions[41], 1)
  assert.deepEqual(vm.pcrRowsFor(pcr1), serverRows)

  // 保存恢复正常后，展开区失焦补存成功才允许切换到另一行或切到 Excel 视图，类型改成质粒转染时自动收起展开
  vm.submitRowFields = async (row, fields) => {
    const saved = JSON.parse(JSON.stringify(row))
    vm.applySavedFields(saved, fields)
    return saved
  }
  globalThis.document.activeElement = Object.assign(new ExpandInput(), {
    blur() {
      vm.onPcrRowsChange(pcr1, [{ plate_no: 'P-03', heavy_chain: 'H3', light_chain: 'L3', quantity: '9' }])
    },
  })
  await vm.togglePcrExpand(pcr2)
  assert.deepEqual(vm.pcrExpandKeys, [42])
  assert.deepEqual(pcr1.pcr_rows[0].plate_no, 'P-03')

  vm.applySavedFields({ ...pcr2, transfection_type: TYPE_PLASMID }, ['transfection_type'])
  assert.equal(vm.pcrExpandedId, null)
  assert.deepEqual(vm.pcrExpandKeys, [])
})
