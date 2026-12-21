import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { setImmediate as nextTurn } from 'node:timers/promises'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import { fieldOptionLists } from '#/components/workbench/fieldSchema'
import crud from '#/components/workbench/workbenchCrudMixin'
import drawer from '#/components/workbench/workbenchDrawerMixin'
import header from '#/components/workbench/workbenchHeaderMenu'
import { createLatestRequest } from '#/utils/latestRequest'
import * as columns from './ngsColumns.js'

const filename = 'NgsList.vue'
const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
const { scriptAst } = compileScript(descriptor, { id: filename })
const imports = scriptAst.filter(node => node.type === 'ImportDeclaration')
const bindings = imports.flatMap(node => node.specifiers.map(item => [item.local.name, {}]))
const script = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
const page = runInNewContext(`${script}\npage`, { ...Object.fromEntries(bindings), ...columns, fieldOptionLists })

test('样品库卡片保留状态和每页条数，取消同库与清空筛选各有独立入口', async () => {
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ source, filename, id: filename }).errors, [])
  assert.match(source, /:active="listQuery.sample_library" @select="selectLibrary"/)
  assert.match(source, /v-model="listQuery.status"/)
  assert.match(source, /@contextmenu.prevent="resetFilters"/)
  assert.match(source, /@click="resetFilters">重置/)
  const vm = {
    ...page.data(), ...page.methods, isExcelMode: true,
    headerFilters: { sample_library: { values: ['Lite'] }, owner: { values: ['测试'] } },
    flushPendingSheetEdits: async () => false,
    dropHeaderFilter(key) { delete this.headerFilters[key] },
    handleFilter() { this.listQuery.page = 1 },
    clearHeaderFilters() { this.headerFilters = {} },
    persistListFilters() {}, getList() {},
    rebuildSheetColumns() {},
  }
  vm.onListLoaded({ stats: { Nano: 8 }, pending_bio: { Nano: 3 } })
  const tiles = page.computed.libraryTiles.call(vm)
  assert.deepEqual(tiles.map(tile => tile.status), columns.SAMPLE_LIBRARIES)
  assert.deepEqual(columns.SAMPLE_LIBRARIES, ['Nano', 'Lite', '达普库', '噬菌体库', '测序库', '外周血库', '研发库', '外来带样'])
  assert.equal(tiles[0].hint, '待生信 3 单')
  assert.equal(tiles[1].hint, '待生信 0 单')
  assert.deepEqual(columns.workbenchColumnsForLibrary('').map(column => column.key), columns.WORKBENCH_COLUMNS.map(column => column.key))
  assert.deepEqual(
    columns.workbenchColumnsForLibrary('Nano').map(column => column.label),
    ['靶点', '项目级别', '剖鼠日期', '鼠型', '抗原标签', '免疫抗原', '细胞数量', '建库编号', '筛选库核对', '测序上机日期', '仪器号', '上库备注', '解离液', '筛选抗原', '下机批号', '送合成转码', 'RNA冻存位置', 'CDNA冻存位置', '库冻存位置', '项目编号', '行唯一标识列', '状态', '操作'],
  )
  const dapu = columns.workbenchColumnsForLibrary('达普库')
  assert.deepEqual(
    dapu.map(column => column.label),
    ['靶点', '项目级别', '剖鼠日期', '鼠型', '样品来源', '建库编号', '测序库核对', '大小bp', '库存位置', 'i7 名称', 'i7 序列', 'i5 名称', 'i5 序列', '测序上机日期', '仪器号', 'RNA冻存位置', 'CDNA冻存位置', '库冻存位置', '项目编号', '筛选库建库编号', '筛选库核对', '库冻存位置', '筛选抗原', '测序日期', '仪器号', '状态', '操作'],
  )
  assert.equal(dapu.filter(column => column.label === '库冻存位置').length, 2)
  assert.equal(dapu.filter(column => column.label === '仪器号').length, 2)
  assert.equal(columns.workbenchColumnsForLibrary('Lite').map(column => column.label).includes('行唯一标识列'), true)
  assert.equal(columns.workbenchColumnsForLibrary('测序库').some(column => column.key === 'i7_name'), true)
  assert.deepEqual(
    columns.sheetColumnOrderForLibrary('Nano').load().map(column => column.key),
    columns.sheetColumnsForLibrary('Nano').map(column => column.key),
  )
  assert.equal(columns.sheetColumnsForLibrary('Nano')[0].key, 'ngs_run_id')
  assert.equal(columns.sheetColumnsForLibrary('Nano')[1].label, '靶点')
  assert.equal(columns.sheetColumnOrderForLibrary('').load().map(column => column.key).includes('library_code'), true)
  assert.equal(columns.SHEET_PASTE_ALIASES['鼠型'], 'mouse_strain')
  assert.equal(columns.SHEET_PASTE_ALIASES['大小bp'], 'fragment_size')
  assert.equal(columns.SHEET_PASTE_ALIASES['筛选库核对'], 'library_checked')
  assert.equal(columns.SHEET_PASTE_ALIASES['CDNA冻存位置'], 'cdna_location')
  assert.equal(columns.ALL_SHEET_COLUMNS.find(column => column.key === 'mouse_strain').label, '小鼠品系')
  const pasteLabels = new Set([
    ...columns.ALL_SHEET_COLUMNS.map(column => column.label),
    ...Object.keys(columns.SHEET_PASTE_ALIASES),
  ])
  for (const library of columns.SAMPLE_LIBRARIES) {
    for (const column of columns.sheetColumnsForLibrary(library)) {
      assert.equal(pasteLabels.has(column.label), true, `${library} ${column.label}`)
    }
  }
  Object.assign(vm.listQuery, { status: '待生信', page: 4, limit: 100 })
  await vm.selectLibrary('Nano')
  assert.equal(vm.listQuery.page, 4)
  assert.ok(vm.headerFilters.sample_library)
  vm.flushPendingSheetEdits = async () => true
  await vm.selectLibrary('Nano')
  assert.equal(vm.listQuery.sample_library, 'Nano')
  assert.equal(vm.listQuery.page, 1)
  assert.deepEqual(Object.keys(vm.headerFilters), ['owner'])
  await vm.selectLibrary('Nano')
  assert.equal(vm.listQuery.sample_library, '')
  assert.equal(vm.listQuery.status, '待生信')
  vm.resetFilters()
  assert.equal(vm.listQuery.status, '')
  assert.equal(vm.listQuery.limit, 100)
})

function editablePage() {
  const requests = []
  const rows = [1, 2].map(id => ({ id, status: '待上机', sample_library: 'Nano', remark: '原文' }))
  const api = {
    async save({ id, ...changes }) {
      return { ...Object.assign(rows.find(row => row.id === id), changes) }
    },
    list(query) {
      const items = structuredClone(rows)
      return new Promise(resolve => requests.push({
        query,
        finish: data => resolve({ items, total: items.length, ...data }),
      }))
    },
  }
  const vm = {
    ...page.data(), ...drawer.data(), ...header.data(),
    ...crud.methods, ...drawer.methods, ...header.methods, ...page.methods,
    canEdit: true, list: structuredClone(rows), listRequest: createLatestRequest(),
    $options: { workbenchApi: api }, $nextTick: () => Promise.resolve(),
    beginListRequest() { return this.listRequest.begin() },
    flushAllEdits() { return this.awaitRowSaves() },
    workbenchField: key => columns.FIELDS[key],
    rowSavePayload: (row, fields) => ({ id: row.id, ...Object.fromEntries(fields.map(key => [key, row[key]])) }),
    patchExistingListRow() {}, markListFetched() {}, normalizedSheetRange() {}, clearSheetRange() {},
  }
  vm.acceptListRows()
  return { vm, requests, api }
}

test('同一行连续保存和其他行在途的保存全部结束后，只刷新一次列表和统计', async () => {
  const { vm, requests, api } = editablePage()
  const gate = Promise.withResolvers()
  const save = api.save
  api.save = async payload => {
    if (payload.id === 2) await gate.promise
    return save(payload)
  }
  const other = vm.persistRowValue(vm.list[1], 'remark', '新值')
  await Promise.all([
    vm.persistRowValue(vm.list[0], 'status', '待生信'),
    vm.persistRowValue(vm.list[0], 'sample_library', 'Lite'),
  ])
  await nextTurn()
  assert.equal(requests.length, 0)
  gate.resolve()
  await other
  await nextTurn()
  assert.equal(requests.length, 1)
  assert.equal(vm.loading, false)
  requests[0].finish({ stats: { Lite: 1 }, pending_bio: { Lite: 1 } })
  await nextTurn()
  assert.equal(vm.stats.Lite, 1)
  assert.equal(vm.pendingBio.Lite, 1)
  assert.equal(vm.list[1].remark, '新值')
})

test('静默回读期间另一行保存成功，迟到的旧快照不能覆盖新值、基线和卡片', async () => {
  const { vm, requests } = editablePage()
  await vm.persistRowValue(vm.list[0], 'status', '待生信')
  await nextTurn()
  assert.equal(requests.length, 1)
  await vm.persistRowValue(vm.list[1], 'remark', '新值')
  await nextTurn()
  assert.equal(requests.length, 2)
  requests[0].finish({ stats: { Nano: 99 } })
  await nextTurn()
  assert.equal(vm.list[1].remark, '新值')
  assert.equal(vm.rowBaselines.get(2).remark, '新值')
  assert.equal(vm.stats.Nano, undefined)
  requests[1].finish({ stats: { Nano: 2 }, pending_bio: { Nano: 1 } })
  await nextTurn()
  assert.equal(vm.stats.Nano, 2)
  assert.equal(vm.pendingBio.Nano, 1)
  await vm.persistRowValue(vm.list[1], 'remark', '无筛选')
  await nextTurn()
  assert.equal(requests.length, 2)
})

test('静默回读遇到下一格正在编辑，保留草稿；关闭后按当前筛选刷新', async () => {
  const { vm, requests } = editablePage()
  vm.headerFilters.remark = { condition: { op: 'not_blank' } }
  await vm.persistRowValue(vm.list[0], 'remark', '新值')
  await nextTurn()
  const changeEditor = edit => {
    vm.sheetEditOriginal = edit
    page.watch.sheetEditOriginal.handler.call(vm, edit)
  }
  changeEditor({ rowId: 2, key: 'remark' })
  vm.list[1].remark = '草稿'
  requests[0].finish({})
  await nextTurn()
  assert.equal(vm.list[1].remark, '草稿')
  assert.equal(requests.length, 1)
  changeEditor(null)
  await vm.persistRow(vm.list[1], 'remark')
  await nextTurn()
  assert.equal(requests.length, 2)
  assert.equal(requests[1].query.field_filters[0].field, 'remark')
  requests[1].finish({})
  await nextTurn()
  assert.equal(vm.rowBaselines.get(2).remark, '草稿')
})

test('翻页筛选先于行保存完成时不补发请求，也不会被旧的静默回读打断', async () => {
  const { vm, requests } = editablePage()
  await vm.persistRowValue(vm.list[0], 'sequencing_date', '2026-01-01')
  await nextTurn()
  const saving = vm.persistRowValue(vm.list[1], 'status', '待生信')
  Object.assign(vm.listQuery, { page: 2, status: '待生信' })
  const paging = vm.getList()
  await saving
  await nextTurn()
  assert.equal(requests.length, 2)
  assert.equal(requests[1].query.page, 2)
  assert.equal(requests[1].query.status, '待生信')
  requests[0].finish({ page: 1 })
  await nextTurn()
  assert.equal(vm.loading, true)
  requests[1].finish({ page: 2, items: [{ id: 3 }], stats: { Nano: 1 } })
  assert.equal(await paging, true)
  assert.equal(vm.listQuery.page, 2)
  assert.equal(vm.list[0].id, 3)
  assert.equal(vm.stats.Nano, 1)
  assert.equal(requests.length, 2)
})

test('状态筛选可选全部状态，工作台、抽屉和 Excel 的编辑选项遵循交接限制', () => {
  const vm = { ...page.data(), ...page.methods, canEdit: false }
  assert.deepEqual(vm.optionLists.status, ['待上机', '已上机', '待生信', '已送合成', '已完成', '已取消'])
  assert.equal(columns.statusTone('待生信'), 'warning')
  assert.equal(vm.canEditField({}, 'status'), false)
  assert.equal(vm.sheetCellLockReason({}, 'status'), '你没有编辑权限')
  for (const row of [{}, { synthesis_order_id: 'test' }]) {
    const options = vm.fieldOptions(columns.FIELDS.status, row)
    assert.deepEqual(vm.editableStatuses(row), options)
    assert.ok(!options.includes('已送合成'))
    assert.equal(options.includes('待生信'), !row.synthesis_order_id)
    if (row.synthesis_order_id) assert.deepEqual(options, ['已完成', '已取消'])
  }
})
