import assert from 'node:assert/strict'
import test from 'node:test'

const { createColumnOrder } = await import('./columnOrder.js')

const COLUMNS = [
  { key: 'plate_no', label: '板号' },
  { key: 'corrected_plate_no', label: '校正板号' },
  { key: 'rna', label: 'RNA' },
]

function keys(columns) {
  return columns.map((column) => column.key)
}

function mockStorage(t, initial) {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  const store = {
    reads: 0,
    writes: 0,
    raw: JSON.stringify(initial),
    getItem() {
      this.reads += 1
      return this.raw
    },
    setItem(_key, value) {
      this.writes += 1
      this.raw = value
    },
  }
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: store })
  t.after(() => {
    if (original) Object.defineProperty(globalThis, 'localStorage', original)
    else delete globalThis.localStorage
  })
  return store
}

test('一次恢复列偏好，兼容旧键名、固定列和新增的默认隐藏列', (t) => {
  const store = mockStorage(t, {
    keys: ['rna', 'plate_no'],
    hidden: ['plate_no', 'removed'],
    widths: { rna: 1600, plate_no: 20, removed: 100 },
    colors: { rna: 'blue', plate_no: 'invalid' },
  })
  const order = createColumnOrder('table', COLUMNS, {
    pinFirstKey: 'plate_no',
    defaultHidden: ['corrected_plate_no', 'rna'],
  })
  const prefs = order.loadPreferences()
  assert.equal(store.reads, 1)
  assert.deepEqual(keys(prefs.orderedColumns), ['plate_no', 'rna', 'corrected_plate_no'])
  assert.deepEqual(prefs.hiddenKeys, ['corrected_plate_no'])
  assert.deepEqual(prefs.columnWidths, { rna: 1200 })
  assert.deepEqual(prefs.columnColors, { rna: 'blue' })
  assert.deepEqual(prefs.orderedColumns, order.load())
  assert.deepEqual(prefs.hiddenKeys, order.loadHidden())
})

test('确定显示字段一次写入列序、显隐及颜色；拖列不覆盖颜色，调宽不覆盖其他设置', (t) => {
  const store = mockStorage(t, { widths: { rna: 80 }, colors: { rna: 'red' } })
  const order = createColumnOrder('table', COLUMNS)
  order.save(COLUMNS, ['rna'], { plate_no: 'green', rna: 'invalid' })
  assert.deepEqual([store.reads, store.writes], [1, 1])
  assert.deepEqual(JSON.parse(store.raw), {
    order: keys(COLUMNS), hidden: ['rna'], widths: { rna: 80 }, colors: { plate_no: 'green' },
  })
  order.save([...COLUMNS].reverse())
  order.saveWidth('plate_no', 99.6)
  assert.deepEqual([store.reads, store.writes], [3, 3])
  assert.deepEqual(JSON.parse(store.raw), {
    order: keys(COLUMNS).reverse(), hidden: ['rna'], widths: { rna: 80, plate_no: 100 }, colors: { plate_no: 'green' },
  })
  assert.deepEqual(createColumnOrder('table', []).loadColors(), { plate_no: 'green' })
})

test('旧数组偏好和损坏的缓存仍按原有规则回退', (t) => {
  const store = mockStorage(t, ['rna'])
  const order = createColumnOrder('table', COLUMNS, { defaultHidden: ['rna'] })
  assert.deepEqual(order.loadPreferences().hiddenKeys, [])
  store.raw = '{'
  assert.deepEqual(order.loadPreferences(), {
    orderedColumns: COLUMNS, hiddenKeys: ['rna'], columnWidths: {}, columnColors: {},
  })
  assert.equal(store.writes, 0)
})

test('cached order without the new column keeps it beside the anchor', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS, {
    placeMissingAfter: { corrected_plate_no: 'plate_no' },
  })
  assert.deepEqual(
    keys(order.merge(['plate_no', 'rna'])),
    ['plate_no', 'corrected_plate_no', 'rna'],
  )
})

test('a saved position of the new column is kept', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS, {
    placeMissingAfter: { corrected_plate_no: 'plate_no' },
  })
  assert.deepEqual(
    keys(order.merge(['plate_no', 'rna', 'corrected_plate_no'])),
    ['plate_no', 'rna', 'corrected_plate_no'],
  )
})

test('empty cache keeps the default order', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS, {
    placeMissingAfter: { corrected_plate_no: 'plate_no' },
  })
  assert.deepEqual(keys(order.merge([])), ['plate_no', 'corrected_plate_no', 'rna'])
})

test('without an anchor, a new column still appends', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS)
  assert.deepEqual(keys(order.merge(['plate_no', 'rna'])), ['plate_no', 'rna', 'corrected_plate_no'])
})

test('saved order moves an existing column to the anchor and keeps the rest', () => {
  const order = createColumnOrder('legacy-columns', [
    { key: 'project_code', label: '项目编号' },
    { key: 'target_name', label: '靶点' },
    { key: 'priority', label: '优先级' },
    { key: 'status', label: '状态' },
    { key: 'owner', label: '负责人' },
  ], {
    placeAfter: { priority: 'target_name' },
  })
  assert.deepEqual(
    keys(order.merge(['project_code', 'owner', 'priority', 'status', 'target_name'])),
    ['project_code', 'owner', 'status', 'target_name', 'priority'],
  )
})

test('synthesis result columns missing from a saved order snap back beside their anchors', () => {
  const columns = [
    { key: 'affinity_date', label: '亲和力日期' },
    { key: 'affinity_result', label: '亲和力总结' },
    { key: 'flow_date', label: '流式日期' },
    { key: 'selection_method', label: '挑选方式' },
    { key: 'owner', label: '负责人' },
    { key: 'remark', label: '检测备注' },
    { key: 'affinity_positive_rate', label: '亲和力阳性率' },
    { key: 'affinity_raw_data', label: '原始数据' },
    { key: 'flow_positive_rate', label: '流式阳性率' },
    { key: 'func_exp', label: '功能实验' },
    { key: 'protein_affinity', label: '蛋白亲和力' },
  ]
  const placeAfter = {
    affinity_result: 'affinity_date',
    affinity_positive_rate: 'affinity_result',
    affinity_raw_data: 'affinity_positive_rate',
    flow_positive_rate: 'flow_date',
    func_exp: 'owner',
    protein_affinity: 'func_exp',
  }
  const order = createColumnOrder('synthesis-result-columns', columns, { placeAfter })
  assert.deepEqual(
    keys(order.merge([
      'affinity_date', 'affinity_excel_result', 'affinity_result',
      'flow_date', 'flow_result', 'selection_method', 'owner', 'remark',
    ])),
    [
      'affinity_date', 'affinity_result', 'affinity_positive_rate', 'affinity_raw_data',
      'flow_date', 'flow_positive_rate', 'selection_method', 'owner', 'func_exp', 'protein_affinity', 'remark',
    ],
  )
})

test('placeAfter leaves a column that is already beside the anchor', () => {
  const order = createColumnOrder('legacy-columns', COLUMNS, {
    placeAfter: { corrected_plate_no: 'plate_no' },
  })
  assert.deepEqual(
    keys(order.merge(['plate_no', 'corrected_plate_no', 'rna'])),
    ['plate_no', 'corrected_plate_no', 'rna'],
  )
})
