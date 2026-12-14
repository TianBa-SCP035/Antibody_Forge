import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { compile } from 'vue'
import { parse } from 'vue/compiler-sfc'

import { detectionTableLayout } from './detection/detectionColumns.js'

function pageTemplate(path) {
  const source = readFileSync(new URL(`./${path}.vue`, import.meta.url), 'utf8')
  return parse(source).descriptor.template.content
}

// 只检查行操作模板传给按钮的属性与事件，不挂载表格或加载业务模块。
function renderActions(path, context) {
  const render = compile(pageTemplate(`${path}RowActions`), { isCustomElement: () => true, prefixIdentifiers: true })
  const group = render(context, [])
  assert.equal(group.type, 'WorkbenchRowActionGroup')
  assert.ok(!Object.hasOwn(group.props ?? {}, 'round'))
  const buttons = group.children.filter((node) => node.type === 'el-button')
  for (const { props } of buttons) {
    assert.equal(props.class, 'list-table-action-btn')
    assert.ok(Object.hasOwn(props, 'plain') && Object.hasOwn(props, 'icon'))
    assert.ok(!Object.hasOwn(props, 'round'))
  }
  return buttons
}

test('检测右侧固定列随删除按钮收窄，Excel 保留详情入口', () => {
  for (const [canDelete, width, excelWidth] of [[false, 172, 240], [true, 240, 312]]) {
    const { columns, sheetActionsWidth } = detectionTableLayout(canDelete)
    const actions = columns.find((column) => column.key === 'actions')
    assert.equal(actions.fixed, 'right')
    assert.equal(actions.width, width)
    assert.equal(sheetActionsWidth, excelWidth)
  }
  const template = pageTemplate('detection/DetectionSynthesisList')
  assert.match(template, /:actions-width="tableLayout.sheetActionsWidth"/)
  assert.match(template, /class="sheet-actions"[^>]*>\s*<ElButton class="list-table-action-btn"[^>]*openDetail\(row\)"[^>]*>详情/)
  assert.equal(template.match(/<ElButton[^>]*size="small"[^>]*stampDate\(row,/g)?.length, 4)
})

test('检测、入库、每周需求、引物库使用普通列表按钮，不再指定胶囊形状', () => {
  for (const [path, count] of [
    ['detection/DetectionSynthesisList', 1],
    ['library/LibraryInbound', 3],
    ['lnp/LnpWeekly', 4],
    ['lnp/MrnaLibrary', 3],
    ['primer/PrimerLibrary', 3],
  ]) {
    const template = pageTemplate(path)
    assert.doesNotMatch(template, /mol-round-actions?|\sround\b/, path)
    assert.equal(template.match(/class="list-table-action-btn"/g)?.length, count, path)
  }
  assert.match(pageTemplate('library/LibraryInbound'), /label="操作" width="108"/)
  assert.match(pageTemplate('lnp/LnpWeekly'), /:width="canManage && canReject \? 172 : 108"/)
  assert.match(pageTemplate('primer/PrimerLibrary'), /actions-width="240"/)
})

test('文库操作仅在需要时插入库容计算，逐项禁用并保留悬停提示', () => {
  const basic = renderActions('library/Library', { canView: true, canHandoffThis: true })
  assert.deepEqual(basic.map((button) => button.children.trim()), ['质检', '交接', '删除'])
  assert.deepEqual(basic.map((button) => button.props.disabled), [false, false, true])
  const extra = renderActions('library/Library', { isPhageDisplay: true, canEdit: true })
  assert.deepEqual(extra.map((button) => button.children.trim()), ['质检', '库容计算', '交接', '删除'])
  assert.deepEqual(extra.map((button) => button.props.disabled), [true, true, true, false])
  assert.match(extra[1].props.title, /没有权限/)
})

test('各页保留原行事件，受限按钮传入 disabled，检测无删除权限时不渲染删除', () => {
  for (const [path, events, disabled] of [
    ['library/Library', ['qc', 'capacity', 'handoff', 'delete'], [true, true, true, true]],
    ['transfection/Transfection', ['proteins', 'conclude', 'handoff', 'delete'], [false, true, true, true]],
    ['groupA/GroupA', ['conclude', 'plasmid', 'delete'], [true, true, false]],
    ['groupB/GroupB', ['close', 'delete'], [true, true]],
    ['detection/Detection', ['conclude', 'handoff', 'delete'], [true, true]],
  ]) {
    const restricted = renderActions(path, { isPhageDisplay: true })
    assert.deepEqual(restricted.map((button) => Boolean(button.props.disabled)), disabled, path)
    const calls = []
    const row = { id: 1 }
    const allowed = renderActions(path, {
      row, isPhageDisplay: true, canView: true, canFill: true, canHandoffThis: true,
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
