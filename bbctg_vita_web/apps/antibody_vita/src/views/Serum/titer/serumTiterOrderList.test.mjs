import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { compile, createSSRApp, h } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

const filename = 'SerumTiterOrderList.vue'
const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
assert.deepEqual(errors, [])
const { scriptAst } = compileScript(descriptor, { id: filename })
const components = scriptAst.find(node => node.type === 'ExportDefaultDeclaration')
  .declaration.properties.find(node => node.key.name === 'components').value.properties
const render = compile(descriptor.template.content, { prefixIdentifiers: true })

// 渲染页面实际插槽；只替换控件外壳和业务回调，不挂载列表生命周期或请求数据。
async function renderList(flag, visible, { canView = true, canEdit = true, experimentId = 1 } = {}) {
  const row = { project_code: 'DEMO', experiment_id: experimentId, measure_blocking: flag }
  const calls = []
  const columns = []
  const controls = new Map()
  const ctx = {
    listQuery: { page: 1, limit: 20 }, total: 50, stats: {}, statFilterActive: {}, allOwnerOptions: [],
    canEditTiterOrder: () => canEdit, canDeleteTiterOrder: () => false, canEditTiter: () => canEdit,
    canEditTiterOrderRecord: () => canEdit,
    canViewFlowOrders: canView, canSendToDiscovery: canEdit, canViewTiterPage: canView,
    Document: 'Document', DataAnalysis: 'DataAnalysis', TrendCharts: 'TrendCharts',
    showBlockingEntry: item => item === row && visible,
    headerTop: () => ({}), filterMethodFor: () => null,
  }
  for (const name of [
    'goDetail', 'openOrderDialog', 'goInstrumentOrder', 'openInstrumentFlowList',
    'goSequencing', 'goTiterAudit', 'goBlocking', 'handlePendingStatFilter',
    'handleThisWeekStatFilter', 'openOwnerStatsDialog', 'clearPlateSelection',
    'handleCurrentChange', 'handleSizeChange', 'handleFilter',
  ]) ctx[name] = (...args) => calls.push([name, ...args])

  const app = createSSRApp({ render: () => render(ctx, []) })
  const passthrough = (_, { slots }) => h('div', slots.default())
  const control = (props, { slots }) => {
    const children = slots.default?.()
    const label = props.title || children?.[0]?.children.trim()
    controls.set('link' in props ? `链接:${label}` : label, props)
    return h('button', children)
  }
  const stubs = {
    ElCard: passthrough, ElTable: passthrough, ElButtonGroup: passthrough,
    ElDropdownMenu: passthrough, ElButton: control, ElDropdownItem: control,
    ElDropdown(props, { slots }) {
      assert.equal(props.trigger, 'click')
      return [slots.default(), slots.dropdown()]
    },
    ElTableColumn(props, { slots }) {
      const key = props['column-key']
      columns.push(props)
      if (key !== 'project_code' && key !== 'measure_blocking' && props.label !== '操作') return null
      const children = slots.default({ row })
      if (key === 'project_code') {
        assert.equal(children[0].type, 'button')
        controls.set('项目编号', children[0].props)
      }
      return h('div', { id: key || 'actions' }, children)
    },
    WorkbenchPagination(props) {
      controls.set('分页', props)
    },
  }
  for (const { key } of components) app.component(key.name, stubs[key.name] || (() => null))
  app.directive('loading', {})
  const html = await renderToString(app)
  return { html, columns, controls, calls, row }
}

test('项目编号左首固定，是否测阻断紧跟血清状态，右侧只固定紧凑操作列', async () => {
  const { columns, html, controls } = await renderList('是', true)
  assert.equal(columns[0]['column-key'], 'project_code')
  assert.deepEqual(columns.filter(col => 'fixed' in col), [columns[0], columns.at(-1)])
  const status = columns.findIndex(col => col['column-key'] === 'serum_status')
  assert.equal(columns[status + 1]['column-key'], 'measure_blocking')
  assert.equal(columns.at(-1).fixed, 'right')
  assert.equal(columns.at(-1).width, '216')
  const actions = html.match(/id="actions">(.*?)<\/div>/)?.[1] ?? ''
  const labels = ['工单', '测序', '数据']
  assert.deepEqual(Array.from(actions.matchAll(/<button\b[^>]*>(.*?)<\/button>/g), match => match[1].trim()), labels)
  const buttons = labels.map(label => controls.get(label))
  assert.deepEqual(buttons.map(btn => btn.type), ['primary', 'warning', 'success'])
  assert.deepEqual(buttons.map(btn => btn.icon), ['Document', 'DataAnalysis', 'TrendCharts'])
  assert.ok(buttons.every(btn => 'plain' in btn && !btn.disabled))
  assert.equal(controls.has('更多操作'), false)
})

test('无相关权限时保留禁用状态和提示', async () => {
  const { controls } = await renderList('否', false, { canView: false, canEdit: false })
  for (const title of ['没有流式工单查看权限', '没有发现工作台编辑权限', '没有效价数据页权限']) {
    assert.equal(controls.get(title).disabled, true)
  }
  assert.equal(controls.has('更多操作'), false)
})

test('只有查看权限时工单仍可左键查看、右键打开关联列表', async () => {
  const { controls, calls, row } = await renderList('否', false, { canEdit: false })
  const order = controls.get('工单')
  assert.equal(order.disabled, false)
  order.onClick()
  order.onContextmenu({ preventDefault() {} })
  assert.deepEqual(calls, [['goInstrumentOrder', row], ['openInstrumentFlowList', row]])
  assert.equal(controls.get('您没有权限编辑此项目').disabled, true)
})

test('阻断入口在只有查看权限或缺少实验号时显示禁用原因', async () => {
  const read = await renderList('是', true, { canEdit: false })
  assert.equal(read.controls.get('链接:您没有权限编辑此工单').disabled, true)
  const incomplete = await renderList('是', true, { experimentId: '' })
  assert.equal(incomplete.controls.get('链接:缺少实验号').disabled, true)
})

test('是/否独立显示，只在标记旁按原条件显示一个阻断实验链接', async () => {
  for (const [flag, visible] of [['否', false], [undefined, false], ['是', false], ['是', true]]) {
    const { html, controls, calls, row } = await renderList(flag, visible)
    assert.ok(html.includes(`<span>${flag || '否'}</span>`))
    assert.equal(html.match(/<button\b[^>]*>阻断实验<\/button>/g)?.length || 0, visible ? 1 : 0)
    if (visible) {
      assert.ok(html.includes('<span>是</span><button>阻断实验</button>'))
      const link = controls.get('链接:阻断实验')
      assert.equal(link.type, 'primary')
      link.onClick()
      assert.deepEqual(calls, [['goBlocking', row]])
    }
  }
})

test('项目编号和三个按钮传入当前行，保留两个右键入口', async () => {
  const { controls, calls, row } = await renderList('否', false)
  const event = { preventDefault() {} }
  for (const label of ['项目编号', '工单', '测序', '数据']) {
    controls.get(label).onClick()
  }
  controls.get('项目编号').onContextmenu(event)
  controls.get('工单').onContextmenu(event)
  assert.deepEqual(calls, [
    ['goDetail', row], ['goInstrumentOrder', row], ['goSequencing', row], ['goTiterAudit', row],
    ['openOrderDialog', row], ['openInstrumentFlowList', row],
  ])
})

test('顶部快捷操作不依赖右键，共用分页保留原档位和事件', async () => {
  const { controls, calls } = await renderList('否', false)
  for (const label of ['未填检测日期', '已填日期但未改为已检测', '负责人统计', '清除表格选区']) {
    controls.get(label).onClick()
  }
  const pager = controls.get('分页')
  assert.deepEqual(pager['page-sizes'], [20, 50, 100, 200, 500])
  assert.ok(Object.hasOwn(pager, 'show-jumper'))
  pager.onCurrentChange(2)
  pager.onSizeChange(50)
  assert.deepEqual(calls, [
    ['handlePendingStatFilter', 'empty'], ['handleThisWeekStatFilter', 'unsubmitted'],
    ['openOwnerStatsDialog'], ['clearPlateSelection'], ['handleCurrentChange', 2], ['handleSizeChange', 50],
  ])
})
