import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compile, createSSRApp } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

import { createColumnOrder } from '#/components/workbench/columnOrder.js'
import { hasAccessCode } from '#/utils/accessCode'
import { canManageModule } from '#/utils/molecularManage'

const filename = 'PrimerLibrary.vue'
const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
const { descriptor, errors } = parse(source, { filename })
assert.deepEqual(errors, [])
const render = compile(descriptor.template.content, { prefixIdentifiers: true })
const { scriptAst } = compileScript(descriptor, { id: filename })
const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
const importsStub = Object.fromEntries(imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}])))
const body = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
const EDIT = 'molecular.primer.edit'
const MANAGE = 'molecular.primer.manage'
const row = { id: 1, active: true }

function create(codes) {
  const page = runInNewContext(`${body}\npage`, {
    ...importsStub,
    createColumnOrder,
    hasAccessCode,
    canManageModule,
    useUserStore: () => ({ userInfo: { accessCodes: ['molecular.page.primer', ...codes] } }),
    PRIMER_EDIT: EDIT,
    PRESET_LIBRARIES: [],
    SHEET_ROW_NO_COLUMN: { key: 'row_no' },
    ElMessage: { warning: assert.fail },
  })
  const vm = {
    ...page.setup(),
    ...page.data(),
    sheetColumns: page.workbenchSheet.order.load(),
    handleFilter: assert.fail,
    headerMenuStates: {},
    headerTop: (_field, placeholder) => ({ placeholder }),
    sheetColumnWidth: (column) => column.width,
  }
  for (const [key, get] of Object.entries(page.computed)) Object.defineProperty(vm, key, { get })
  for (const [key, fn] of Object.entries(page.methods)) vm[key] = fn.bind(vm)
  return { page, vm }
}

// 运行真实页面模板，展开表格和高级操作栏插槽，不挂载表格或调用服务。
async function display({ page, vm }) {
  const result = { buttons: [], rowButtons: [], filters: [], dialogs: [] }
  const app = createSSRApp({ render: () => render(vm, []) })
  for (const name of Object.keys(page.components)) {
    app.component(name, (props, { slots }) => {
      if (name === 'WorkbenchSheet') {
        result.hasActions = Boolean(slots.actions)
        result.actionWidth = props['actions-width']
        result.dblclick = props.onCellDblclick
        return [slots.columns(), slots.actions?.({ row })]
      }
      if (name === 'WorkbenchRowActionGroup') {
        const children = slots.default()
        const buttons = children.filter((node) => node.props?.class === 'list-table-action-btn')
        assert.ok(buttons.every(({ props }) => !props.disabled))
        result.rowButtons = buttons.map((node) => node.children.default()[0].children.trim())
        return children
      }
      if (name === 'AdvancedOpsBar') return props.modelValue ? [slots.default(), slots.actions()] : null
      if (name === 'VxeColumn') {
        result.hasCheckboxColumn ||= props.width === '40'
        return null
      }
      if (name === 'ElInput' || name === 'ListFilterSelect') result.filters.push(props.placeholder)
      if (name === 'PrimerPlateDialog') result.plateCanEdit = props['can-edit']
      if (name.endsWith('Dialog')) result.dialogs.push(name)
      const children = slots.default?.()
      if (name === 'ElButton') result.buttons.push(children[0].children.trim())
      return children
    })
  }
  result.html = await renderToString(app)
  return result
}

for (const [role, codes, rowButtons, width] of [
  ['仅查看', [], [], 0],
  ['仅管理', [MANAGE], ['删除'], 96],
  ['仅编辑', [EDIT], ['编辑', '停用'], 168],
  ['编辑和管理', [EDIT, MANAGE], ['编辑', '停用', '删除'], 240],
]) {
  test(`${role}：只渲染授权操作，保留查看入口`, async () => {
    const component = create(codes)
    const { vm } = component
    const canEdit = codes.includes(EDIT)
    vm.showAdvancedOps = true
    vm.selectionMode = true
    vm.selectedIds.add(row.id)
    const view = await display(component)
    assert.equal(view.hasActions, rowButtons.length > 0)
    assert.equal(view.actionWidth, width)
    assert.deepEqual(view.rowButtons, rowButtons)
    assert.deepEqual(view.filters, ['名称', '显示序列', '核对序列', '备注', '方向', '状态'])
    assert.equal(view.plateCanEdit, canEdit)
    assert.equal(/list-advanced-trigger/.test(view.html), canEdit)
    assert.equal(view.hasCheckboxColumn, canEdit)
    assert.deepEqual(view.dialogs, canEdit
      ? ['PrimerEditorDialog', 'PrimerImportDialog', 'PrimerPlateDialog']
      : ['PrimerPlateDialog'])
    const batch = canEdit ? ['退出批量', '改系列', '改方向', '停用', '启用'] : []
    if (canEdit && codes.includes(MANAGE)) batch.push('删除')
    assert.deepEqual(view.buttons, [
      ...batch, '导出', ...(canEdit ? ['导入'] : []), '引物板', ...(canEdit ? ['新增'] : []),
      '查询', '重置', ...rowButtons,
    ])

    view.dblclick({ row, column: {} })
    view.dblclick({ row, column: { field: 'row_no' } })
    assert.equal(vm.editorVisible, false)
    view.dblclick({ row, column: { field: 'name' } })
    assert.equal(vm.editorVisible, canEdit)
  })
}
