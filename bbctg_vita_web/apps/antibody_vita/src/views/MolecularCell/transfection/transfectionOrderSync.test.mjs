import assert from 'node:assert/strict'
import test from 'node:test'

import { TARGET_DRAWER_FIELD } from '#/components/workbench/fieldSchema.js'
import drawerMixin from '#/components/workbench/workbenchDrawerMixin.js'

import { applyProteinOrderChange, dirtyFieldsKeepingTargetName, isBlankOrderDraft } from './transfectionOrderSync.js'

// flushDrawer 会读 document / HTMLInputElement；Node 里没有浏览器环境。
globalThis.HTMLElement = class HTMLElement {}
globalThis.HTMLInputElement = class HTMLInputElement extends globalThis.HTMLElement {}
globalThis.document = { activeElement: null }

// 与 transfectionColumns.js 的 ORDER_EDITOR_SECTIONS 一致：靶点控件键是 target，不是 target_name。
const DRAWER_FIELDS = [
  'status', 'priority', 'owner', 'instrument_on', 'source_discovery_id', 'transfected_on', 'finished_on', 'remark', 'detection_remark',
  'transfection_type', 'source_library_order_id', 'project_code', 'study_type', 'pm', 'mouse_strain',
  TARGET_DRAWER_FIELD,
  'target_codes', 'target_type', 'plate_nos',
  'source_order_no', 'synthesis_code', 'order_sender', 'synthetic_count', 'synthetic_date', 'arrival_date', 'supply_mode', 'batch_label',
].map((entry) => (typeof entry === 'string' ? { key: entry } : entry))
const READONLY_KEYS = new Set([
  'transfection_order_id', 'source_library_order_id', 'protein_count', 'synthesis_order_id', 'instrument_on', 'source_discovery_id',
])

function blankOrder(id = 7) {
  return {
    id,
    transfection_order_id: 'TRF-1',
    source_order_no: '',
    target_name: null,
    target_codes: [],
    mouse_strain: null,
    synthesis_code: '   ',
    batch_label: '',
    order_sender: null,
    pm: '',
    project_code: null,
    target_type: '',
    supply_mode: '内部转染',
    synthetic_count: null,
    protein_count: 0,
    remark: '原备注',
    detection_remark: '检测\n备注',
    status: '待转染',
  }
}

function filledOrder(id = 7) {
  return {
    ...blankOrder(id),
    source_order_no: 'BAO0000051',
    target_name: 'VISTA',
    target_codes: ['20R062'],
    mouse_strain: 'RNKO',
    synthesis_code: '20R062_RNBK01',
    batch_label: '批次',
    order_sender: '杨静',
    pm: '王五',
    project_code: 'P1',
    target_type: '单次跨膜',
    supply_mode: '内部转染',
    synthetic_count: 178,
    protein_count: 178,
    remark: '原备注',
    detection_remark: '检测\n备注',
  }
}

function page(row) {
  const saved = []
  const vm = {
    $options: { name: 'TransfectionList' },
    list: [structuredClone(row)],
    canEdit: true,
    drawerFieldDefs: DRAWER_FIELDS,
    canEditField: (_row, key) => !READONLY_KEYS.has(key),
    onDrawerRowSynced() {},
    // 与 workbenchExcelMixin.patchExistingListRow 相同：整份工单按键写回列表，排队中的键除外。
    patchExistingListRow(savedRow, fields) {
      const current = savedRow?.id && this.list.find((item) => item.id === savedRow.id)
      if (!current) return
      const queued = this.queuedSaveKeys?.(savedRow.id) || new Set()
      const keys = fields?.length ? (this.savedFieldKeys?.(fields) ?? fields) : Object.keys(savedRow)
      keys.forEach((key) => {
        if (key in savedRow && !queued.has(key)) current[key] = savedRow[key]
      })
    },
    async saveRowField(current, field) {
      saved.push({ field, row: structuredClone(current) })
      return { id: current.id }
    },
  }
  Object.assign(vm, drawerMixin.data())
  for (const [name, fn] of Object.entries(drawerMixin.methods)) {
    if (!(name in vm)) vm[name] = fn.bind(vm)
  }
  const mixinDirty = vm.drawerDirtyFields
  vm.drawerDirtyFields = (row) => dirtyFieldsKeepingTargetName(vm, row, mixinDirty(row))
  vm.editingId = row.id
  vm.editingRow = structuredClone(row)
  vm.updateRowBaseline(vm.list[0])
  vm.saved = saved
  return vm
}

test('空草稿不算手填', () => {
  assert.equal(isBlankOrderDraft(null), true)
  assert.equal(isBlankOrderDraft(''), true)
  assert.equal(isBlankOrderDraft('  \n'), true)
  assert.equal(isBlankOrderDraft([]), true)
  assert.equal(isBlankOrderDraft('VISTA'), false)
  assert.equal(isBlankOrderDraft(['20R062']), false)
  assert.equal(isBlankOrderDraft(0), false)
})

test('抽屉开着、头字段为空时，导入带回的值不会被空草稿再提交', async () => {
  const vm = page(blankOrder())
  const returned = filledOrder()
  applyProteinOrderChange(vm, returned)

  for (const key of ['source_order_no', 'target_name', 'target_codes', 'mouse_strain', 'synthesis_code']) {
    assert.deepEqual(vm.editingRow[key], returned[key], key)
    assert.deepEqual(vm.list[0][key], returned[key], `list ${key}`)
    assert.equal(vm.drawerComparable(key, vm.editingRow), vm.drawerComparable(key, vm.rowBaselines.get(7)))
  }
  assert.equal(vm.editingRow.remark, '原备注')

  await vm.flushDrawer()
  assert.deepEqual(vm.saved, [])
})

test('手填的非空值留在抽屉里，之后保存仍提交；空着的编号采用服务端', async () => {
  const vm = page(blankOrder())
  assert.equal(vm.drawerFieldDefs.some((field) => field.key === 'target'), true)
  assert.equal(vm.drawerFieldDefs.some((field) => field.key === 'target_name'), false)
  vm.editingRow.source_order_no = 'HAND-1'
  vm.editingRow.pm = '杨静'
  vm.editingRow.target_name = '手填靶点'
  const returned = filledOrder()
  applyProteinOrderChange(vm, returned)

  assert.equal(vm.editingRow.source_order_no, 'HAND-1')
  assert.equal(vm.editingRow.pm, '杨静')
  assert.equal(vm.editingRow.target_name, '手填靶点')
  assert.deepEqual(vm.editingRow.target_codes, ['20R062'])
  assert.equal(vm.editingRow.mouse_strain, 'RNKO')
  assert.equal(vm.list[0].source_order_no, 'BAO0000051')
  assert.equal(vm.list[0].target_name, 'VISTA')
  assert.equal(vm.rowBaselines.get(7).source_order_no, 'BAO0000051')
  assert.equal(vm.rowBaselines.get(7).target_name, 'VISTA')

  await vm.flushDrawer()
  const fields = vm.saved.map((item) => item.field)
  assert.ok(fields.includes('source_order_no'))
  assert.ok(fields.includes('pm'))
  assert.ok(fields.includes('target_codes'))
  for (const item of vm.saved) {
    assert.equal(item.row.source_order_no, 'HAND-1')
    assert.equal(item.row.pm, '杨静')
    assert.equal(item.row.target_name, '手填靶点')
    assert.deepEqual(item.row.target_codes, ['20R062'])
    assert.notEqual(item.row.source_order_no, '')
  }
})

test('把已有值改成空白仍算空草稿，采用服务端，不把空白提交回去', async () => {
  const opened = blankOrder()
  opened.source_order_no = 'OLD'
  const vm = page(opened)
  vm.editingRow.source_order_no = '   '
  applyProteinOrderChange(vm, filledOrder())
  assert.equal(vm.editingRow.source_order_no, 'BAO0000051')
  await vm.flushDrawer()
  assert.deepEqual(vm.saved, [])
})

test('整批删除带回空的带出字段后，关抽屉不会把旧值再存回去', async () => {
  const vm = page(filledOrder())
  const cleared = {
    ...filledOrder(),
    source_order_no: null,
    target_name: null,
    target_codes: [],
    mouse_strain: null,
    synthesis_code: null,
    batch_label: null,
    order_sender: null,
    pm: null,
    target_type: null,
    synthetic_count: null,
    protein_count: 0,
  }
  applyProteinOrderChange(vm, cleared)
  for (const key of [
    'source_order_no', 'target_name', 'target_codes', 'mouse_strain', 'synthesis_code',
    'batch_label', 'order_sender', 'pm', 'target_type', 'synthetic_count',
  ]) {
    assert.deepEqual(vm.editingRow[key], cleared[key], key)
    assert.deepEqual(vm.list[0][key], cleared[key], `list ${key}`)
    assert.equal(vm.drawerComparable(key, vm.editingRow), vm.drawerComparable(key, vm.rowBaselines.get(7)))
  }
  assert.equal(vm.editingRow.remark, '原备注')
  assert.equal(vm.editingRow.supply_mode, '内部转染')
  await vm.flushDrawer()
  assert.deepEqual(vm.saved, [])
})

test('返回工单缺的列留在基线上，不会被整份替换丢掉', async () => {
  const vm = page(blankOrder())
  const returned = filledOrder()
  delete returned.remark
  applyProteinOrderChange(vm, returned)
  assert.equal(vm.editingRow.remark, '原备注')
  assert.equal(vm.rowBaselines.get(7).remark, '原备注')
  assert.equal(vm.editingRow.source_order_no, 'BAO0000051')
  await vm.flushDrawer()
  assert.deepEqual(vm.saved, [])
})
