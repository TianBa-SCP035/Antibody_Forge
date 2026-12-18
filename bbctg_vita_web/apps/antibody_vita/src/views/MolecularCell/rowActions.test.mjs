import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { workbenchColumns } from '#/components/workbench/fieldSchema.js'
import { detectionTableLayout } from './detection/detectionColumns.js'

function pageTemplate(path) {
  const source = readFileSync(new URL(`./${path}.vue`, import.meta.url), 'utf8')
  return parse(source).descriptor.template.content
}

// 只检查行操作模板传给按钮的属性与事件，不挂载表格或加载业务模块。
function renderActions(path, context) {
  const filename = `${path}RowActions`
  const { code, errors } = compileTemplate({
    source: pageTemplate(filename), filename, id: filename,
    compilerOptions: { mode: 'function', comments: false, isCustomElement: tag => tag !== 'component' },
  })
  assert.deepEqual(errors, [])
  const render = runInNewContext(`(function () { ${code} })()`, { Vue: { ...Vue, resolveDynamicComponent: name => name } })
  const group = render(context, [])
  const singleProtein = path === 'transfection/Transfection' && !context.showDetail && !context.canEdit
  assert.equal(group.type, singleProtein ? 'div' : 'WorkbenchRowActionGroup')
  assert.ok(!Object.hasOwn(group.props ?? {}, 'round'))
  const buttons = Array.from(group.children).filter((node) => node.type === 'el-button')
  for (const { props } of buttons) {
    assert.equal(props.class, 'list-table-action-btn')
    assert.ok(Object.hasOwn(props, 'plain') && Object.hasOwn(props, 'icon'))
    assert.ok(!Object.hasOwn(props, 'round'))
  }
  return buttons
}

test('检测无结题交接删除时两种视图都保留紧凑的详情入口，有按钮时保留原行操作', () => {
  for (const [showActions, width, excelWidth] of [[false, 88, 88], [true, 240, 312]]) {
    const { columns, sheetActionsWidth } = detectionTableLayout(showActions)
    const actions = columns.find((column) => column.key === 'actions')
    assert.equal(actions.fixed, 'right')
    assert.equal(actions.width, width)
    assert.equal(sheetActionsWidth, excelWidth)
  }
  const template = pageTemplate('detection/DetectionSynthesisList')
  assert.match(template, /:actions-width="tableLayout.sheetActionsWidth"/)
  assert.match(template, /<ElButton v-else class="list-table-action-btn"[^>]*openDetail\(row\)"[^>]*>详情/)
  assert.match(template, /class="sheet-actions"[^>]*>\s*<ElButton class="list-table-action-btn"[^>]*openDetail\(row\)"[^>]*>详情/)
  assert.equal(template.match(/<ElButton[^>]*size="small"[^>]*stampDate\(row,/g)?.length, 4)
})

test('检测、入库、每周需求、引物库使用普通列表按钮，不再指定胶囊形状', () => {
  for (const [path, count] of [
    ['detection/DetectionSynthesisList', 2],
    ['library/LibraryInbound', 3],
    ['lnp/LnpWeekly', 4],
    ['lnp/MrnaLibrary', 4],
    ['primer/PrimerLibrary', 3],
  ]) {
    const template = pageTemplate(path)
    assert.doesNotMatch(template, /mol-round-actions?|\sround\b/, path)
    assert.equal(template.match(/class="list-table-action-btn"/g)?.length, count, path)
  }
  assert.match(pageTemplate('library/LibraryInbound'), /label="操作" width="108"/)
  assert.match(pageTemplate('lnp/LnpWeekly'), /:width="canManage && canReject \? 172 : 108"/)
  assert.match(pageTemplate('primer/PrimerLibrary'), /:actions-width="actionWidth"/)
})

test('文库操作只在 Excel 增加详情，质检、交接和删除逐项禁用并保留悬停提示', () => {
  const basic = renderActions('library/Library', { canView: true, canHandoffThis: true })
  assert.deepEqual(basic.map((button) => button.children.trim()), ['质检', '交接', '删除'])
  assert.deepEqual(basic.map((button) => button.props.type), ['primary', 'success', 'warning'])
  assert.deepEqual(basic.map((button) => button.props.disabled), [false, false, true])
  const row = { id: 5, build_type: 'phage_display' }
  const calls = []
  const extra = renderActions('library/Library', { row, showDetail: true, canEdit: true, $emit: (...args) => calls.push(args) })
  assert.deepEqual(extra.map((button) => button.children.trim()), ['详情', '质检', '交接', '删除'])
  assert.deepEqual(extra.map((button) => Boolean(button.props.disabled)), [false, true, true, false])
  assert.match(extra[1].props.title, /没有权限/)
  extra[0].props.onClick()
  assert.deepEqual(calls, [['detail', row]])
})

test('转染查看者始终可从列表和 Excel 打开详情、按本单查看蛋白，不出现管理动作', () => {
  const row = { id: 8, transfection_order_id: 'TRF-8' }
  const calls = []
  const ctx = { row, canEdit: false, showDetail: true, $emit: (...args) => calls.push(args) }
  const buttons = renderActions('transfection/Transfection', ctx)
  assert.deepEqual(buttons.map((node) => node.children.trim()), ['详情', '蛋白'])
  for (const button of buttons) {
    assert.ok(!button.props.disabled)
    button.props.onClick()
  }
  assert.deepEqual(calls, [['detail', row], ['proteins', row]])
  const drawer = renderActions('transfection/Transfection', { ...ctx, showDetail: false })
  assert.equal(drawer.length, 1)
  drawer[0].props.onClick()
  assert.deepEqual(calls.at(-1), ['proteins', row])
  assert.equal(renderActions('transfection/Transfection', { row: {} })[0].props.disabled, true)
  assert.equal(renderActions('transfection/Transfection', { ...ctx, canEdit: true }).length, 5)
  const list = pageTemplate('transfection/TransfectionList')
  assert.equal(list.match(/<template #actions="\{ row \}">/g)?.length, 2)
  assert.doesNotMatch(list, /v-if="canOperateSchedule" #actions/)
})

test('转染操作列始终固定，切换详情或跳到转染表前必须保存成功', async () => {
  const filename = './transfection/TransfectionList.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const options = scriptAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
  const selected = options.filter(node => ['computed', 'methods'].includes(node.key.name))
    .flatMap(node => node.value.properties)
    .filter(node => ['workbenchColumns', 'openRecordDetail', 'openProteinLibrary', 'openOrderProteins'].includes(node.key.name))
    .map(node => descriptor.script.content.slice(node.start, node.end)).join(',')
  const actions = runInNewContext(`({${selected}})`, { WORKBENCH_COLUMNS: workbenchColumns({}, []) })
  for (const [canOperateSchedule, width] of [[false, 152], [true, 288]]) {
    const column = actions.workbenchColumns.call({ canOperateSchedule }).at(-1)
    assert.equal(column.key, 'actions')
    assert.equal(column.fixed, 'right')
    assert.equal(column.width, width)
  }
  const row = { id: 8, transfection_order_id: 'TRF-8' }
  for (const saved of [false, true]) {
    const calls = []
    const vm = {
      ...actions, flushAllEdits: async () => saved, openDrawer: item => calls.push(item.id),
      $router: { push: route => calls.push(route.query?.order_code ?? route.name) },
    }
    await vm.openRecordDetail(row)
    await vm.openProteinLibrary()
    await vm.openOrderProteins(row)
    await vm.openOrderProteins({})
    assert.deepEqual(calls, saved ? [8, 'TransfectionProteins', 'TRF-8'] : [])
  }
})

test('各页保留原行事件，受限按钮传入 disabled，检测无删除权限时不渲染删除', () => {
  for (const [path, events, disabled] of [
    ['library/Library', ['qc', 'handoff', 'delete'], [true, true, true]],
    ['transfection/Transfection', ['proteins', 'conclude', 'handoff', 'delete'], [false]],
    ['groupA/GroupA', ['conclude', 'plasmid', 'delete'], [true, true, false]],
    ['groupB/GroupB', ['close', 'delete'], [true, true]],
    ['detection/Detection', ['conclude', 'handoff', 'delete'], [true, true]],
  ]) {
    const row = { id: 1, transfection_order_id: 'TRF-1' }
    const restricted = renderActions(path, { row })
    assert.deepEqual(restricted.map((button) => Boolean(button.props.disabled)), disabled, path)
    const calls = []
    const allowed = renderActions(path, {
      row, canView: true, canHandoffThis: true,
      canEdit: true, canConclude: true, canPlasmid: true, canDelete: true,
      $emit: (...args) => calls.push(args),
    })
    for (const { props } of allowed) {
      assert.ok(!props.disabled, path)
      props.onClick()
    }
    assert.deepEqual(calls, events.map((event) => [event, row]), path)
  }
})
