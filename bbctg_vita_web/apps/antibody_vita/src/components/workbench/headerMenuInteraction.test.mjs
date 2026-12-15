import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { createLatestRequest } from '#/utils/latestRequest'

import { headerSelectionPayload, restoreHeaderSelection } from './workbenchHeaderMenu.js'

const CELL_COLOR_OPTIONS = [
  { key: 'red', label: '红', swatch: '#f56c6c' },
]

function loadHeaderMenuComponent(viewport = {}) {
  const filename = 'WorkbenchHeaderMenu.vue'
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const { descriptor } = parse(source, { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const script = descriptor.script.content.slice(imports.at(-1).end)
  const globals = {
    ElButton: { name: 'ElButton' },
    ElCheckbox: { name: 'ElCheckbox' },
    ElDatePicker: { name: 'ElDatePicker' },
    ElInput: { name: 'ElInput' },
    ElOption: { name: 'ElOption' },
    ElSelect: { name: 'ElSelect' },
    useZIndex: () => ({ nextZIndex: () => 3001 }),
    createLatestRequest,
    CELL_COLOR_OPTIONS,
    headerSelectionPayload,
    restoreHeaderSelection,
    clearTimeout,
    setTimeout,
    cancelAnimationFrame: () => {},
    requestAnimationFrame: () => 0,
    window: {
      innerWidth: 1280,
      innerHeight: 800,
      addEventListener() {},
      removeEventListener() {},
      ...viewport,
    },
    document: {
      addEventListener() {},
      removeEventListener() {},
    },
  }
  const options = new Function(
    ...Object.keys(globals),
    `${script.replace('export default', 'const component =')}\nreturn component`,
  )(...Object.values(globals))

  const { code, errors } = compileTemplate({
    source: descriptor.template.content,
    filename,
    id: filename,
    compilerOptions: { mode: 'function' },
  })
  assert.deepEqual(errors, [])
  const resolved = {
    'el-button': { name: 'ElButton' },
    'el-checkbox': { name: 'ElCheckbox' },
    'el-date-picker': { name: 'ElDatePicker' },
    'el-input': { name: 'ElInput' },
    'el-option': { name: 'ElOption' },
    'el-select': { name: 'ElSelect' },
  }
  options.render = new Function('Vue', code)({
    ...Vue,
    resolveComponent: (name) => resolved[name] || { name },
    resolveDirective: () => ({}),
    renderSlot: () => null,
    withDirectives: (vnode) => vnode,
  })
  return options
}

const HeaderMenu = loadHeaderMenuComponent()

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

const flush = () => new Promise((resolve) => setImmediate(resolve))

function collectVNodes(node, out = []) {
  if (!node) return out
  if (Array.isArray(node)) {
    for (const item of node) collectVNodes(item, out)
    return out
  }
  if (typeof node === 'object') {
    out.push(node)
    if (Array.isArray(node.children)) {
      collectVNodes(node.children, out)
    } else if (node.children && typeof node.children === 'object') {
      for (const slot of Object.values(node.children)) {
        if (typeof slot === 'function') collectVNodes(slot(), out)
      }
    }
  }
  return out
}

function textOf(node) {
  if (node == null || typeof node === 'boolean') return ''
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(textOf).join('')
  if (typeof node === 'object') {
    if (Array.isArray(node.children)) return textOf(node.children)
    if (typeof node.children === 'string') return node.children
    if (node.children && typeof node.children === 'object' && typeof node.children.default === 'function') {
      return textOf(node.children.default())
    }
  }
  return ''
}

function createMenu(props = {}, component = HeaderMenu) {
  const events = []
  const vm = {
    visible: true,
    anchor: { getBoundingClientRect: () => ({ left: 100, bottom: 40, top: 10, right: 200, width: 100 }) },
    column: { key: 'remark', label: '备注', type: 'text', values: 'recent' },
    filter: null,
    sortDir: '',
    loadValues: async () => ({ items: [{ value: 'A', count: 1 }, { value: 'B', count: 1 }], truncated: false }),
    searchValues: null,
    externalHint: '',
    ...props,
    ...component.data(),
    $refs: {},
    $slots: {},
    $nextTick: (fn) => (fn ? Promise.resolve().then(() => fn.call(vm)) : Promise.resolve()),
    $emit: (...args) => events.push(args),
    nextZIndex: () => 3001,
  }
  for (const [name, getter] of Object.entries(component.computed)) {
    Object.defineProperty(vm, name, { get: getter, enumerable: true, configurable: true })
  }
  for (const [name, fn] of Object.entries(component.methods)) {
    vm[name] = fn.bind(vm)
  }
  component.created.call(vm)

  function open(nextProps = {}) {
    Object.assign(vm, nextProps)
    component.watch.activeColumnKey.call(vm, vm.activeColumnKey)
  }

  function renderNodes() {
    return collectVNodes(component.render(vm, []))
  }

  return { vm, events, open, renderNodes }
}

test('窗口变矮后保留表头条件，菜单不超出视口；关闭后不再监听 resize', async () => {
  const listeners = new Map()
  const component = loadHeaderMenuComponent({
    innerHeight: 208, innerWidth: 320,
    addEventListener: (key, fn) => listeners.set(key, fn),
    removeEventListener: (key) => listeners.delete(key),
  })
  const { vm, events, open } = createMenu({
    anchor: { isConnected: true, getBoundingClientRect: () => ({ left: 239, right: 300, width: 61, top: 150, bottom: 194 }) },
  }, component)
  open()
  await vm.pendingFetch?.promise
  vm.toggleValue('A', false)
  assert.equal(listeners.get('resize'), vm.onAnyScroll)
  vm.follow()
  assert.deepEqual(vm.position, { left: 44, top: 8, maxHeight: 192 })
  assert.equal(vm.isChecked('A'), false)
  assert.deepEqual(events, [])
  vm.anchor.isConnected = false
  vm.follow()
  assert.deepEqual(events, [['close']])
  open({ visible: false })
  assert.equal(listeners.size, 0)
})

test('日期面板内 Esc 不丢弃表头草稿，再按才关闭菜单', () => {
  const { vm, events } = createMenu()
  let hidden = false
  vm.$refs.endPicker = { handleClose() { hidden = true } }
  vm.condValue = '2026-12-15'
  vm.onKeydown({ key: 'Escape', target: { closest: (selector) => selector === '.wb-hm-popper' } })
  assert.ok(hidden)
  assert.equal(vm.condValue, '2026-12-15')
  assert.deepEqual(events, [])
  vm.onKeydown({ key: 'Escape' })
  assert.deepEqual(events, [['close']])
})

test('顶部独有条件 externalHint 时直接点确定不静默清条件，明确清除与新筛选正常生效', async () => {
  const { vm, events, open, renderNodes } = createMenu({
    column: { key: 'target_type', label: '靶点类型', type: 'enum', values: 'all', defaultUnchecked: ['已取消'] },
    filter: null,
    externalHint: '非分泌型',
    loadValues: async () => ({ items: [{ value: '分泌型', count: 3 }, { value: '多次穿膜', count: 2 }], truncated: false }),
  })
  open()
  await vm.pendingFetch?.promise

  const nodes = renderNodes()
  const clearBtn = nodes.find((n) => n.type === 'button' && textOf(n).includes('清除“靶点类型”的筛选'))
  const externalClearBtn = nodes.find((n) => n.type === 'button' && textOf(n) === '清除')
  const confirmBtn = nodes.find((n) => n.type?.name === 'ElButton' && textOf(n) === '确定')
  assert.ok(clearBtn)
  assert.equal(clearBtn.props.disabled, false)
  assert.ok(externalClearBtn)
  assert.equal(confirmBtn.props.disabled, false)

  // 未改动直接点确定：只关闭，不发 apply(null) 清掉顶部独有条件
  await vm.confirm()
  assert.deepEqual(events, [['close']])

  // 明确点顶部“清除筛选”或提示条“清除”均能清除
  events.length = 0
  clearBtn.props.onClick()
  assert.deepEqual(events, [['clear-external']])

  events.length = 0
  externalClearBtn.props.onClick()
  assert.deepEqual(events, [['clear-external']])

  // 用户主动改动筛选后点确定，仍正常提交新条件
  events.length = 0
  vm.toggleValue('分泌型', false)
  await vm.confirm()
  assert.deepEqual(events, [['apply', { exclude: ['已取消', '分泌型'] }]])

  // 普通列（无 externalHint）取消全部筛选后点确定，仍正常 apply(null)
  const normal = createMenu({
    column: { key: 'status', label: '状态', type: 'enum', values: 'all' },
    filter: { values: ['进行中'] },
    externalHint: '',
    loadValues: async () => ({ items: [{ value: '进行中', count: 1 }, { value: '已完成', count: 1 }], truncated: false }),
  })
  normal.open()
  await normal.vm.pendingFetch?.promise
  normal.vm.toggleAll(true)
  await normal.vm.confirm()
  assert.deepEqual(normal.events, [['apply', null]])
})

test('IME 中文回车在 keydown 下检测 isComposing / 229 / Process 不误确认，普通回车正常确认', async () => {
  const { vm, events, open, renderNodes } = createMenu({
    column: { key: 'remark', label: '备注', type: 'text', values: 'all' },
    loadValues: async () => ({ items: [{ value: '抗体甲', count: 2 }, { value: '抗体乙', count: 1 }], truncated: false }),
  })
  open()
  await vm.pendingFetch?.promise
  vm.condOp = 'between'
  vm.condValue = '1'
  vm.condValue2 = '9'

  const inputs = renderNodes().filter((n) => n.type?.name === 'ElInput')
  assert.equal(inputs.length, 3)
  for (const input of inputs) {
    assert.equal(input.props.onKeyup, undefined)
    assert.equal(typeof input.props.onKeydown, 'function')
  }

  const [condInput1, condInput2, searchInput] = inputs
  const fireKey = (input, extra) => {
    let prevented = false
    input.props.onKeydown({
      key: 'Enter',
      isComposing: false,
      keyCode: 13,
      preventDefault() { prevented = true },
      ...extra,
    })
    return prevented
  }

  // Chrome/Edge/Firefox IME 回车（isComposing: true）不确认且不阻止 IME 提交
  assert.equal(fireKey(searchInput, { isComposing: true, keyCode: 229 }), false)
  // Safari IME 回车（compositionend 先触发导致 isComposing: false，但 keyCode === 229）
  assert.equal(fireKey(searchInput, { isComposing: false, keyCode: 229 }), false)
  // Windows Chrome Process 键
  assert.equal(fireKey(condInput1, { key: 'Process', isComposing: true, keyCode: 229 }), false)
  // 普通字符键不触发确认
  assert.equal(fireKey(condInput2, { key: 'a', keyCode: 65 }), false)
  await flush()
  assert.deepEqual(events, [])

  // IME 中按 Esc 不关闭菜单
  let stopped = false
  vm.onPanelKeydown({ key: 'Escape', isComposing: true, keyCode: 229, stopPropagation() { stopped = true } })
  assert.equal(stopped, true)
  assert.deepEqual(events, [])

  // 普通回车在条件输入框与搜索框都触发确认
  assert.equal(fireKey(condInput1), true)
  await flush()
  assert.equal(events.length, 1)
  assert.deepEqual(events[0], ['apply', { condition: { op: 'between', value: '1', value2: '9' } }])

  events.length = 0
  assert.equal(fireKey(condInput2), true)
  await flush()
  assert.equal(events.length, 1)

  events.length = 0
  vm.condOp = ''
  vm.condValue = ''
  vm.condValue2 = ''
  vm.search = '甲'
  vm.scheduleSearch()
  assert.equal(fireKey(searchInput), true)
  await flush()
  assert.deepEqual(events, [['apply', { values: ['抗体甲'] }]])
})

test('切列、关闭、卸载与继续输入后，过期候选值回包不污染状态也不触发错误提交', async () => {
  // 1) 切列（含同 tick 尚未触发 watcher 的情况）
  const reqA = deferred()
  const reqB = deferred()
  const { vm, events, open } = createMenu({
    column: { key: 'col_a', label: '列A', type: 'text', values: 'search' },
    loadValues: (key) => (key === 'col_a' ? reqA.promise : reqB.promise),
  })
  open()
  vm.search = 'foo'
  const confirmA = vm.confirm()
  // 同 tick 切换列（模拟 watcher 尚未执行的微任务竞态）
  vm.column = { key: 'col_b', label: '列B', type: 'text', values: 'search' }
  reqA.resolve({ items: [{ value: 'foo1', count: 1 }], truncated: false })
  await confirmA
  assert.deepEqual(events, [])
  assert.deepEqual(vm.items, [])

  // 正常经过 watcher 切列后再回来失败包，也不能把列B标成 loadError
  const reqA2 = deferred()
  const menu2 = createMenu({
    column: { key: 'col_a', label: '列A', type: 'text', values: 'recent' },
    loadValues: (key) => (key === 'col_a' ? reqA2.promise : Promise.resolve({ items: [{ value: 'B1', count: 1 }], truncated: false })),
  })
  menu2.open()
  menu2.open({ column: { key: 'col_b', label: '列B', type: 'text', values: 'recent' } })
  reqA2.reject(new Error('network'))
  await flush()
  assert.equal(menu2.vm.loadError, false)
  assert.deepEqual(menu2.vm.items, [{ value: 'B1', count: 1 }])

  // 2) 关闭菜单与卸载组件后旧回包不提交
  for (const terminate of [
    (m) => { m.vm.close(); m.vm.visible = false },
    (m) => { HeaderMenu.beforeUnmount.call(m.vm) },
  ]) {
    const slow = deferred()
    const m = createMenu({
      column: { key: 'remark', label: '备注', type: 'text', values: 'search' },
      loadValues: () => slow.promise,
    })
    m.open()
    m.vm.search = 'abc'
    const pending = m.vm.confirm()
    terminate(m)
    slow.resolve({ items: [{ value: 'abc1', count: 1 }], truncated: false })
    await pending
    assert.equal(m.events.some(([name]) => name === 'apply'), false)
  }

  // 3) 等待回车结果期间用户继续输入新关键词，旧确认作废
  const reqOld = deferred()
  const typing = createMenu({
    column: { key: 'remark', label: '备注', type: 'text', values: 'search' },
    loadValues: () => reqOld.promise,
  })
  typing.open()
  typing.vm.search = 'ab'
  const staleConfirm = typing.vm.confirm()
  typing.vm.search = 'abc'
  typing.vm.scheduleSearch()
  reqOld.resolve({ items: [{ value: 'ab1', count: 1 }], truncated: false })
  await staleConfirm
  clearTimeout(typing.vm.searchTimer)
  assert.deepEqual(typing.events, [])
})

test('搜索中回车复用在途请求或等待最新结果，连续回车只提交一次', async () => {
  const calls = []
  const req1 = deferred()
  const { vm, events, open } = createMenu({
    column: { key: 'project_code', label: '项目号', type: 'text', values: 'search' },
    loadValues: (key, opts) => {
      calls.push([key, opts.keyword])
      return req1.promise
    },
  })
  open()
  vm.search = 'P01'
  const fetchPromise = vm.fetchValues()
  assert.equal(vm.loading, true)
  // 在途期间连续两次回车：复用同一在途请求且只提交一次
  const c1 = vm.confirm()
  const c2 = vm.confirm()
  assert.equal(calls.length, 1)
  req1.resolve({ items: [{ value: 'P01-A', count: 2 }], truncated: false })
  await Promise.all([fetchPromise, c1, c2])
  assert.deepEqual(events, [['apply', { condition: { op: 'contains', value: 'P01' } }]])

  // 旧关键词在途时改为新关键词并立刻回车：必须忽略旧响应、等待新结果
  const reqOld = deferred()
  const reqNew = deferred()
  const m2 = createMenu({
    column: { key: 'project_code', label: '项目号', type: 'text', values: 'search' },
    loadValues: (_key, opts) => (opts.keyword === 'old' ? reqOld.promise : reqNew.promise),
  })
  m2.open()
  m2.vm.search = 'old'
  const oldFetch = m2.vm.fetchValues()
  m2.vm.search = 'new'
  const newConfirm = m2.vm.confirm()
  // 模拟旧响应先到或乱序返回
  reqOld.resolve({ items: [{ value: 'old1', count: 1 }], truncated: false })
  await oldFetch
  assert.deepEqual(m2.events, [])
  reqNew.resolve({ items: [{ value: 'new1', count: 1 }], truncated: false })
  await newConfirm
  assert.deepEqual(m2.events, [['apply', { condition: { op: 'contains', value: 'new' } }]])

  // 防抖计时器未触发前直接回车：清掉计时器并立即请求最新结果提交
  const reqDebounced = deferred()
  const m3 = createMenu({
    column: { key: 'project_code', label: '项目号', type: 'text', values: 'search' },
    loadValues: () => reqDebounced.promise,
  })
  m3.open()
  m3.vm.search = 'P99'
  m3.vm.scheduleSearch()
  assert.ok(m3.vm.searchTimer)
  const enterNow = m3.vm.confirm()
  assert.equal(m3.vm.searchTimer, 0)
  reqDebounced.resolve({ items: [{ value: 'P99-1', count: 1 }], truncated: false })
  await enterNow
  assert.deepEqual(m3.events, [['apply', { condition: { op: 'contains', value: 'P99' } }]])
})

test('搜索或候选加载失败时不误清已有筛选，清空搜索后可恢复错误状态', async () => {
  // 1) 远程搜索回车遇到接口失败：停留在错误态，不 emit apply(null)
  const { vm, events, open } = createMenu({
    column: { key: 'remark', label: '备注', type: 'text', values: 'search' },
    filter: { values: ['旧值'] },
    loadValues: async () => { throw new Error('500') },
  })
  open()
  vm.search = '新词'
  await vm.confirm()
  assert.equal(vm.loadError, true)
  assert.equal(vm.activeKeyword, '')
  assert.deepEqual(events, [])

  // 清空搜索词后恢复初始提示状态，不再卡在错误态
  vm.search = ''
  await vm.fetchValues()
  assert.equal(vm.loadError, false)

  // 2) 初始加载失败时点确定保留原包含/排除，不误清；带 externalHint 也不误清
  const failed = createMenu({
    column: { key: 'status', label: '状态', type: 'enum', values: 'all' },
    filter: { include: ['已取消'], exclude: ['待下单'] },
    loadValues: async () => { throw new Error('timeout') },
  })
  failed.open()
  await failed.vm.pendingFetch?.promise
  assert.equal(failed.vm.loadError, true)
  await failed.vm.confirm()
  assert.deepEqual(failed.events, [['apply', { include: ['已取消'], exclude: ['待下单'] }]])

  const failedExt = createMenu({
    column: { key: 'assay', label: '检测方法', type: 'enum', values: 'all' },
    filter: null,
    externalHint: 'FACS',
    loadValues: async () => { throw new Error('timeout') },
  })
  failedExt.open()
  await failedExt.vm.pendingFetch?.promise
  await failedExt.vm.confirm()
  assert.deepEqual(failedExt.events, [['close']])
})

test('远程搜索全选与另一手填条件同时存在时不默默覆盖，并支持清理或部分勾选兼容', async () => {
  let remoteCalls = 0
  const { vm, events, open, renderNodes } = createMenu({
    column: { key: 'batch', label: '工单批次', type: 'text', values: 'recent' },
    filter: { condition: { op: 'starts', value: 'AB' } },
    loadValues: async (_key, opts) => {
      remoteCalls += 1
      if (!opts.keyword) return { items: [{ value: 'AB1', count: 1 }, { value: 'CD1', count: 1 }], truncated: true }
      return { items: [{ value: `${opts.keyword}1`, count: 1 }, { value: `${opts.keyword}2`, count: 1 }], truncated: false }
    },
  })
  open()
  await vm.pendingFetch?.promise
  assert.equal(vm.condOp, 'starts')
  assert.equal(vm.condValue, 'AB')

  // 输入搜索词后直接回车：拿到远程全选结果后发现与上方 starts AB 冲突，禁止默默覆盖
  vm.search = 'CD'
  await vm.confirm()
  assert.deepEqual(events, [])
  assert.equal(vm.hasSearchConditionConflict, true)
  assert.equal(vm.confirmDisabled, true)

  const nodes = renderNodes()
  const conflictTip = nodes.find((n) => n.props?.class === 'wb-hm-external' && textOf(n).includes('搜索全选与上方条件冲突'))
  const clearCondBtn = nodes.find((n) => n.type === 'button' && textOf(n) === '清条件')
  const clearSearchBtn = nodes.find((n) => n.type === 'button' && textOf(n) === '清搜索')
  assert.ok(conflictTip)
  assert.ok(clearCondBtn)
  assert.ok(clearSearchBtn)

  // 方式1：取消勾选其中一项 -> 转为精确 values，与手填条件兼容共存
  vm.toggleValue('CD2', false)
  assert.equal(vm.hasSearchConditionConflict, false)
  await vm.confirm()
  assert.deepEqual(events, [['apply', { values: ['CD1'], condition: { op: 'starts', value: 'AB', value2: '' } }]])

  // 方式2：恢复全选后点“清条件” -> 应用远程搜索的包含条件
  events.length = 0
  vm.toggleValue('CD2', true)
  assert.equal(vm.hasSearchConditionConflict, true)
  clearCondBtn.props.onClick()
  assert.equal(vm.hasSearchConditionConflict, false)
  await vm.confirm()
  assert.deepEqual(events, [['apply', { condition: { op: 'contains', value: 'CD' } }]])

  // 方式3：重新设回手填条件后点“清搜索” -> 复用 baseItems 不多发请求，应用原手填条件
  events.length = 0
  vm.condOp = 'starts'
  vm.condValue = 'AB'
  assert.equal(vm.hasSearchConditionConflict, true)
  const beforeClearSearchCalls = remoteCalls
  clearSearchBtn.props.onClick()
  assert.equal(remoteCalls, beforeClearSearchCalls)
  assert.equal(vm.hasSearchConditionConflict, false)
  await vm.confirm()
  assert.deepEqual(events, [['apply', { condition: { op: 'starts', value: 'AB', value2: '' } }]])

  // 同一“包含”条件与远程搜索词一致时不视为冲突
  events.length = 0
  vm.condOp = 'contains'
  vm.condValue = 'CD'
  vm.search = 'CD'
  await vm.confirm()
  assert.equal(vm.hasSearchConditionConflict, false)
  assert.deepEqual(events, [['apply', { condition: { op: 'contains', value: 'CD', value2: '' } }]])

  // 本地全量搜索（values: 'all' 且未截断）与手填条件原本就走 values + condition，保持兼容不报冲突
  const local = createMenu({
    column: { key: 'owner', label: '负责人', type: 'text', values: 'all' },
    filter: { condition: { op: 'starts', value: '张' } },
    loadValues: async () => ({ items: [{ value: '张三', count: 2 }, { value: '李四', count: 1 }], truncated: false }),
  })
  local.open()
  await local.vm.pendingFetch?.promise
  local.vm.search = '三'
  local.vm.scheduleSearch()
  assert.equal(local.vm.hasSearchConditionConflict, false)
  await local.vm.confirm()
  assert.deepEqual(local.events, [['apply', { values: ['张三'], condition: { op: 'starts', value: '张', value2: '' } }]])
})
