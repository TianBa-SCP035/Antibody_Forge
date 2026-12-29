import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { registerHooks } from 'node:module'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { cleanFieldValue } from '../../../components/workbench/fieldSchema.js'
import workbenchDrawerMixin from '../../../components/workbench/workbenchDrawerMixin.js'
import workbenchHeaderMenuMixin from '../../../components/workbench/workbenchHeaderMenu.js'
import * as columns from './detectionColumns.js'
import { groupDetectionFiles, resultExcelFile, sequencingFiles } from './detectionFiles.js'
import { controlNcThreshold, platePairKey, positiveMask, resolvedMask, storedWellTotal, summaryRow, summarySheetRows, wellTotal } from './productPlate.js'

// 运行真实的单格、粘贴和保存队列，只隔离浏览器的快捷键监听和偏好缓存。
const hooks = registerHooks({
  resolve(id, context, next) {
    if (id === './shiftHeld') return { shortCircuit: true, url: 'data:text/javascript,' }
    if (id === '#/constants/storageKeys' && context.parentURL.endsWith('/viewMode.ts')) {
      return { shortCircuit: true, url: 'data:text/javascript,export const WORKBENCH_VIEW_MODE_PREFIX="test:"' }
    }
    return next(id, context)
  },
})
const { default: workbenchExcelMixin } = await import('../../../components/workbench/workbenchExcelMixin.js')
hooks.deregister()

function component(filename) {
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const parsed = parse(source, { filename })
  assert.deepEqual(parsed.errors, [])
  const compiled = compileTemplate({
    source: parsed.descriptor.template.content,
    filename,
    id: `detection-${filename}`,
  })
  assert.deepEqual(compiled.errors, [])
  return parsed.descriptor
}

const list = component('DetectionSynthesisList.vue')
const detail = component('DetectionOrderDrawer.vue')
const product = component('DetectionProductDrawer.vue')
const actions = component('DetectionRowActions.vue')
const field = component('DetectionDrawerField.vue')
const files = component('DetectionOrderFiles.vue')

function optionsOf(descriptor, services = {}) {
  const { scriptAst } = compileScript(descriptor, { id: descriptor.filename })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const bindings = Object.fromEntries(imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}])))
  const body = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
  return runInNewContext(`${body}\npage`, {
    ...bindings, ...columns, storedWellTotal, wellTotal, cleanFieldValue, workbenchDrawerMixin, workbenchExcelMixin, groupDetectionFiles, sequencingFiles, resultExcelFile,
    ElMessage: { success() {} }, notifyApiError(error) { throw error }, isUnauthorizedError: () => false, ...services,
  })
}

function productPage(services = {}) {
  const page = optionsOf(product, services)
  return { ...page.data(), ...page.methods, modelValue: true, embedded: true, row: { id: 1 }, canEdit: true }
}

const sample = id => ({ id, species: null, remark: '旧备注', source_status: '待检测', project_abbr: 'A' })

function pageVm(component, services = {}) {
  const page = optionsOf(component, services)
  const vm = Vue.reactive({
    $options: page, $refs: {}, modelValue: true, orderId: 1,
    canEdit: true, canManage: true, canEditStatus: true, canScreenAct: true,
    canListAct: true, canDeleteOrder: true, canConcludeHandoff: true,
  })
  const mixins = component === list ? [workbenchExcelMixin.mixins[0], ...page.mixins] : []
  for (const mixin of [...mixins, page]) {
    Object.assign(vm, mixin.data?.call(vm), mixin.methods)
    for (const [key, get] of Object.entries(mixin.computed || {})) {
      if (!(key in vm) || key === 'canEditSheet') Object.defineProperty(vm, key, { get, configurable: true })
    }
  }
  if (component === list) {
    Object.assign(vm, {
      sheetColumns: columns.SHEET_COLUMNS, list: [sample(1), sample(2)], sheetUndoStack: [],
      async getList() {}, async selectTouchedSheetCells() {},
    })
    vm.acceptListRows()
  }
  return vm
}

test('高级操作只用关键词栏的开关，表头筛选在查询前，视图切换保留在后', () => {
  const source = list.template.content.match(/<WorkbenchKeywordFilter\b[\s\S]*?<\/WorkbenchKeywordFilter>/)[0]
  assert.doesNotMatch(source, /list-advanced-trigger/)
  const { code } = compileTemplate({
    source, filename: list.filename, id: 'filter', compilerOptions: { mode: 'function' },
  })
  const render = runInNewContext(`(function () { ${code} })()`, {
    Vue: { ...Vue, resolveComponent: name => ({ name }) },
  })
  const vm = pageVm(list)
  const filter = render(vm, [])
  assert.equal(filter.props['advanced-title'], '高级操作')
  assert.equal(filter.props.advanced, false)
  filter.props['onUpdate:advanced'](true)
  assert.equal(vm.showAdvancedOps, true)
  assert.equal(filter.children.conditions()[0].type.name, 'WorkbenchHeaderFilterChip')
  assert.equal(filter.children.default()[0].type.name, 'WorkbenchViewToggle')
  for (const manage of [true, false]) {
    const { columns: layout } = columns.detectionTableLayout(manage)
    assert.equal(layout[0].key, 'detection_order_id')
    assert.equal(layout.at(-1).fixed, 'right')
    assert.equal(layout.at(-1).width, manage ? 240 : 88)
  }
})

test('工作台和 Excel 使用同一查询：快捷筛选不覆盖状态卡，不能表达的精确单值保留在表头', () => {
  const vm = pageVm(list, { workbenchHeaderMenuMixin })
  const { fields } = vm.quickFilterBind
  assert.deepEqual(fields.map(f => f.label), ['项目编号', '靶点', 'PM'])
  assert.equal(vm.hasListConditions, false)
  Object.assign(vm.listQuery, { status: '进行中', keyword: 'TX', page: 3, limit: 50 })
  vm.changeQuickFilter('project_code', 'P1、P2\nP3')
  vm.changeQuickFilter('target_name', '  甲 乙  ')
  vm.changeQuickFilter('pm', ['甲', '乙'])
  const query = vm.buildQuery()
  assert.deepEqual(query.field_filters, [
    { field: 'project_code', values: ['P1', 'P2', 'P3'] },
    { field: 'target_name', condition: { op: 'contains', value: '甲 乙' } },
    { field: 'pm', values: ['甲', '乙'] },
  ])
  assert.equal(query.project_code, undefined)
  assert.equal(query.status, '进行中')
  assert.equal(query.keyword, 'TX')
  assert.equal(vm.headerFilterCount, 0)
  vm.viewMode = 'excel'
  assert.deepEqual(vm.buildQuery(), query)
  vm.headerMenu.key = 'project_code'
  vm.onHeaderMenuApply({ values: ['P1'] })
  assert.equal(vm.listQuery.page, 1)
  assert.equal(vm.listQuery.project_code, '')
  assert.match(vm.quickFilterBind.fields[0].placeholder, /表头：P1/)
  assert.equal(vm.headerFilterCount, 1)
  assert.deepEqual(vm.buildQuery().field_filters[0], { field: 'project_code', values: ['P1'] })
  vm.changeQuickFilter('project_code', 'P')
  assert.equal(vm.headerFilterCount, 0)
  assert.equal(vm.buildQuery().field_filters[0].condition.op, 'contains')
  vm.persistListFilters = () => {}
  vm.reset()
  assert.equal(vm.hasListConditions, false)
  assert.equal(vm.buildQuery().field_filters, undefined)
  assert.equal(vm.listQuery.limit, 50)
})

test('取消保留原值，正式保存才提交；无权限时不能进入编辑', async () => {
  const submitted = []
  const vm = productPage({
    ElMessageBox: { confirm: async () => {} },
    fetchDetectionProduct: async () => ({ targets: [{ name: '原值' }] }),
    saveDetectionProduct(data) { submitted.push(data); return data },
  })
  await vm.load()
  vm.beginEdit()
  vm.targets[0].name = '草稿'
  await vm.cancelEdit()
  assert.equal(vm.targets[0].name, '原值')
  assert.equal(vm.editing, false)
  assert.equal(submitted.length, 0)
  vm.beginEdit()
  vm.targets[0].name = '新值'
  await vm.save()
  assert.equal(submitted[0].targets[0].name, '新值')
  assert.equal(vm.editing, false)
  vm.canEdit = false
  vm.beginEdit()
  await vm.save()
  assert.equal(vm.editing, false)
  assert.equal(submitted.length, 1)
})

test('上传队列阻止关闭和保存，换单后未开始的文件不能传到下一单', async () => {
  const calls = []
  let finish
  const vm = productPage({
    uploadDetectionFile(id, file) {
      calls.push([id, file])
      return new Promise((resolve) => { finish = resolve })
    },
    saveDetectionProduct: () => assert.fail('上传中不能保存'),
  })
  vm.beginEdit()
  const first = vm.uploadOrderFile({ file: 'a' })
  const second = vm.uploadOrderFile({ file: 'b' })
  vm.handleBeforeClose(() => assert.fail('上传中不能关闭'))
  await vm.cancelEdit()
  await vm.save()
  assert.equal(vm.editing, true)
  vm.openSeq++
  vm.row = { id: 2 }
  finish({ id: 1 })
  await Promise.all([first, second])
  assert.deepEqual(calls, [[1, 'a']])
  assert.equal(vm.orderFileUploading, false)
})

test('列表侧栏有手填和测序文件，整屏详情和产物详情都没有', () => {
  const listTemplate = list.template.content
  assert.match(listTemplate, /<OrderListCell[\s\S]*?label="备注"[\s\S]*?:editable="canManage"/)
  assert.doesNotMatch(listTemplate, /class="cell-control"/)
  assert.match(listTemplate, /<DetectionRowActions v-if="canListAct"/)
  assert.match(listTemplate, /v-if="editingRow && canListAct"/)

  const detailTemplate = detail.template.content
  const listDrawer = listTemplate.split('<WorkbenchDrawer')[1]
  for (const template of [detailTemplate, listDrawer]) {
    assert.doesNotMatch(template, /<OrderListCell/)
    assert.match(template, /<DetectionDrawerField/)
  }
  assert.match(listDrawer, /<DetectionOrderFiles[\s\S]*:row="editingRow"[\s\S]*:can-edit="canEdit"/)
  assert.match(listDrawer, /section\.title === '手填'/)
  assert.match(list.script.content, /detectionListSections/)
  assert.doesNotMatch(detailTemplate, /<DetectionOrderFiles/)
  assert.doesNotMatch(detail.script.content, /detectionListSections|DetectionOrderFiles/)
  assert.match(detailTemplate, /<DetectionProductDrawer[\s\S]*?:can-edit="canEditStatus"/)
  assert.doesNotMatch(detailTemplate, /:can-edit="canEdit"(?![\w])/)
  assert.doesNotMatch(product.template.content, /<DetectionOrderFiles/)
  assert.match(detailTemplate, /<DetectionRowActions[\s\S]*v-if="order && canScreenAct"/)
  assert.doesNotMatch(detailTemplate, /can-delete/)
  assert.match(detailTemplate, /#title-side/)
  assert.equal(listTemplate.match(/<WorkbenchDrawer\b/g).length, 1)
  for (const template of [detailTemplate, listTemplate]) {
    assert.match(template, /compact-detail/)
    assert.doesNotMatch(template, /heading-inline|hand_fill_row|source-headline/)
  }
  assert.match(listTemplate, /class="drawer-readonly"/)
  assert.match(field.template.content, /class="drawer-readonly"/)
  assert.match(files.template.content, /class="drawer-readonly"/)

  const detailStyle = detail.styles.map((style) => style.content).join('\n')
  assert.match(detailStyle, /grid-template-columns: repeat\(8, max-content\)/)
  assert.match(detailStyle, /\[data-field-key="plate_nos"\]/)
  assert.match(detailStyle, /\[data-field-key="source_discovery_id"\]/)
  assert.doesNotMatch(detailStyle, /\[data-field-key="sequence_analyst"\]/)
  assert.doesNotMatch(detailStyle, /\[data-field-key="test_sent_on"\]/)
  assert.match(detailStyle, /white-space: nowrap/)
})

test('测序与产物预览都将当前文件地址传给 FilePreviewer 的 sourceUrl', () => {
  for (const page of [files, product]) {
    const template = page.template.content.match(/<FilePreviewer\b[\s\S]*?\/>/)[0]
    const { methods } = optionsOf(page, { detectionFilePreviewUrl: (id) => `/files/${id}` })
    const file = { id: 18, original_name: 'report.xlsx' }
    const render = Vue.compile(template, { isCustomElement: (tag) => tag === 'FilePreviewer' })
    const node = render({ ...methods, onlineFile: file, onlineOrderFile: file }, [])
    assert.equal(node.props['source-url'], '/files/18')
    assert.equal(node.props['file-name'], file.original_name)
  }
})

test('产物详情以显式批量编辑切换输入，查看态保留文件查看下载', () => {
  const template = product.template.content
  assert.match(template, /v-if="!editing"[^>]+@click="beginEdit">编辑/)
  assert.match(template, /v-else class="drawer-readonly"/)
  assert.match(template, /产物详情没有加载出来/)
  assert.match(template, /@click="load">重试/)
  assert.match(product.script.content, /scrollToEntryTop/)
  assert.match(template, /class="product-file-card"[\s\S]*?@click="downloadOrderFile\(file\)"/)
  assert.match(template, /@click="viewFacs\(file\)"/)
  assert.match(template, /@click="downloadElisa\(plate\)"/)
  assert.match(template, /阳性是大于对照板两个 NC 平均的两倍/)
  const summary = template.split('class="summary-block"')[1].split('</section>')[0]
  assert.match(summary, /class="summary-sheet"/)
  assert.match(summary, /summarySheet/)
  assert.doesNotMatch(summary, /<ElTable|label="文件"|prop="plate"|prop="positive"|prop="rate"/)
  assert.match(product.script.content, /detectionResultBook\(/)
  assert.match(product.script.content, /ELISA_CONTROL_PLATE_MARKS/)
  assert.match(product.script.content, /elisaControlPlateMarks\(\)/)
  assert.match(product.script.content, /\{ CONTROL_PLATE_MARKS, ELISA_CONTROL_PLATE_MARKS/)
  assert.doesNotMatch(product.script.content, /aoa_to_sheet\(summarySheetRows/)
  const manualElisa = template.split('v-if="!embedded" class="assay-block"')[1].split('FACS 结果')[0]
  assert.match(manualElisa, /label="列"/)
  assert.match(manualElisa, /label="结论"/)
  assert.match(template, /class="od-grid is-plain"/)
  assert.doesNotMatch(template, /OD≥0\.50|OD >= 0\.50/)
  assert.doesNotMatch(product.script.content, /elisaPlate/)
  assert.match(product.script.content, /controlNcThreshold/)
  assert.match(template, /'is-positive': isPositive\(plate, rowIndex, column - 1\)/)
  for (const plain of template.split('class="od-grid is-plain"').slice(1)) {
    const block = plain.slice(0, plain.indexOf('class="od-grid') === -1 ? plain.length : plain.indexOf('class="od-grid'))
    assert.match(block, /is-positive': embeddedPositive/)
    assert.doesNotMatch(block, /isPositive\(/)
  }
  const controlPlate = template.split('<h3>对照板')[1].split('<h3>检测板')[0]
  assert.match(controlPlate, /<span class="well-badge">96 孔<\/span>/)
  assert.doesNotMatch(controlPlate, /<input|well-total/)
  assert.match(controlPlate, /elisaControlPlateMarks/)
  assert.match(controlPlate, /class="control-mark"/)
  assert.doesNotMatch(controlPlate, /is-stack|control-mark-tag|mark\.tag/)
  assert.doesNotMatch(controlPlate, /is-pair|hasMarks\(controlPlate\)|wellHeaders\(controlPlate\)/)
  const controlGrid = controlPlate.split('class="od-grid is-plain"')[1] || ''
  assert.ok(controlGrid.indexOf('control-mark-row') !== -1 && controlGrid.indexOf('control-mark-row') < controlGrid.indexOf('od-row od-head'))
  const detectionPlate = template.split('<h3>检测板')[1].split('summary-block')[0]
  assert.match(detectionPlate, /class="well-badge well-total"/)
  assert.match(detectionPlate, /aria-label="总孔数"/)
  assert.match(detectionPlate, /<span>孔<\/span>/)
  assert.match(detectionPlate, /hasMarks\(activeDetection\)/)
  assert.match(detectionPlate, /class="od-row detection-mark-row"/)
  assert.doesNotMatch(detectionPlate, /controlPlateMarks|class="control-mark"/)
  const detectionGrid = detectionPlate.split('class="od-grid is-plain"')[1] || ''
  assert.ok(detectionGrid.indexOf('detection-mark-row') !== -1 && detectionGrid.indexOf('detection-mark-row') < detectionGrid.indexOf('od-row od-head'))
  assert.equal(detectionGrid.includes('wellHeaders(activeDetection)'), true)
  const productStyle = product.styles.map((style) => style.content).join('\n')
  assert.match(productStyle, /\.summary-sheet \{[^}]*width:\s*max-content/)
  assert.match(productStyle, /\.summary-sheet th,\s*\n\.summary-sheet td \{[^}]*text-align:\s*left/)
  assert.match(productStyle, /\.plate-pair \{[^}]*align-items:\s*stretch/)
  assert.match(productStyle, /\.product-top \{[^}]*align-items:\s*stretch/)
  const topCard = productStyle.split('.product-top > .product-card {')[1].split('}')[0]
  assert.match(topCard, /align-self:\s*stretch/)
  assert.match(topCard, /box-sizing:\s*border-box/)
  assert.match(topCard, /height:\s*auto/)
  assert.match(summary, /v-for="line in summarySheet"/)
  assert.match(summary, /<th scope="row">\{\{ line\[0\] \}\}<\/th>/)
  assert.doesNotMatch(summary, /ElTableColumn|label="文件"|prop="plate"/)
  assert.match(productStyle, /\.summary-sheet \{[^}]*width:\s*max-content/)
  assert.match(product.script.content, /detectionResultBook\(/)
  assert.doesNotMatch(product.script.content, /aoa_to_sheet\(this\.summarySheet\)/)
  assert.match(productStyle, /grid-template-rows:\s*subgrid/)
  assert.match(productStyle, /grid-template-columns:\s*18px repeat\(12, minmax\(0, 1fr\)\)/)
  const markStyle = productStyle.split('.control-mark {')[1].split('}')[0]
  assert.match(markStyle, /height:\s*22px/)
  assert.match(markStyle, /min-width:\s*0/)
  assert.doesNotMatch(productStyle, /\.control-mark-row \{[^}]*margin-bottom/)
  assert.match(productStyle, /\.control-mark\.is-stack \{[^}]*flex-direction:\s*column/)
  assert.doesNotMatch(productStyle, /\.control-mark\.is-pair|grid-column:\s*span 2/)
  assert.match(productStyle, /\.facs-control-marks \.control-mark\.is-stack \{[^}]*flex-direction:\s*column/)
  const facsImage = template.split('class="facs-plate"')[1].split("facsViewMode(panel.heat) === 'grid'")[0]
  assert.match(facsImage, /v-if="panel\.control"/)
  assert.match(facsImage, /class="facs-control-marks"/)
  assert.match(facsImage, /facsMarkStyle/)
  assert.match(facsImage, /in controlPlateMarks/)
  assert.doesNotMatch(facsImage, /elisaControlPlateMarks/)
  assert.match(facsImage, /is-stack/)
  assert.match(facsImage, /control-mark-tag/)
  assert.doesNotMatch(facsImage, /is-pair/)
  assert.match(productStyle, /\.facs-control-marks \{[^}]*position:\s*absolute/)
  const facsGrid = template.split("facsViewMode(panel.heat) === 'grid'")[1].split('plate-grid-slot')[0]
  assert.doesNotMatch(facsGrid, /facs-control-marks|controlPlateMarks|class="control-mark"/)
  const plainWhite = productStyle.split('.od-grid.is-plain .od-cell,')[1].split('}')[0]
  assert.doesNotMatch(plainWhite, /is-positive/)
  const plainPositive = productStyle.split('.od-grid.is-plain .od-cell.is-positive,')[1].split('}')[0]
  assert.match(plainPositive, /var\(--el-color-danger\)/)

  const inputs = template.match(/<ElInput\b[\s\S]*?\/>/g) || []
  assert.ok(inputs.length > 10)
  for (const input of inputs) assert.match(input, /v-if="editing"/)
  const uploads = template.match(/<ElUpload\b[\s\S]*?>/g) || []
  assert.ok(uploads.length >= 3)
  for (const upload of uploads) assert.match(upload, /v-if="editing"/)

  const script = product.script.content
  assert.match(script, /if \(!this\.canEdit \|\| !this\.editing \|\| !this\.row\?\.id/)
  assert.match(script, /if \(!this\.canEdit \|\| !this\.editing \|\| !plate\?\.id/)
})

test('检测只读用户不出现写操作，终态结题和交接按钮禁用', () => {
  assert.match(files.template.content, /<div v-if="canEdit"[^>]*>\s*<input ref="files"[^>]*>\s*<input ref="folder"[^>]*webkitdirectory/)
  assert.match(files.template.content, /<div v-if="canEdit" class="seq-drop"/)

  const actionTemplate = actions.template.content
  assert.match(actionTemplate, /:disabled="!canEdit \|\| row\.status === '结题'/)
  assert.match(actionTemplate, /screen && concludeDisabled/)
  assert.match(actionTemplate, /screen && handoffDisabled/)
  assert.match(actionTemplate, /:inline="screen"/)
  assert.match(actions.script.content, /row\.status === '已合成'/)
  assert.match(actions.script.content, /Boolean\(this\.row\.synthesis_order_id\)/)
  const actionGroup = readFileSync(new URL('../../../components/workbench/WorkbenchRowActionGroup.vue', import.meta.url), 'utf8')
  assert.match(actionGroup, /'is-inline': inline/)
  assert.match(actionGroup, /\.is-inline \{[\s\S]*width: auto;[\s\S]*justify-content: flex-start;/)
  assert.match(actionGroup, /\.action-cell \{[\s\S]*justify-content: center;[\s\S]*width: 100%;/)
})

test('只读、仅进度、编辑和管理权限在两种详情和 Excel 保持一致', async () => {
  const vm = pageVm(detail, { fetchDetectionOrder: async () => sample(1) })
  await vm.load()
  const table = pageVm(list)
  const handKeys = ['species', 'synthesis_subtype', 'project_abbr', 'remark', 'sequence_analyst', 'test_sent_on', 'synthesis_on']
  assert.deepEqual(table.editorSections.find((section) => section.title === '手填').fields.map((item) => item.key), handKeys)
  assert.equal(vm.sections.some((section) => section.title === '手填' || section.fields.some((item) => handKeys.includes(item.key))), false)
  const { code } = compileTemplate({
    source: field.template.content, filename: field.filename, id: 'field', compilerOptions: { mode: 'function' },
  })
  const render = runInNewContext(`(function () { ${code} })()`, {
    Vue: { ...Vue, resolveComponent: name => ({ name }) },
  })
  const fieldSetup = optionsOf(field).setup()
  for (const [canEdit, canManage, canEditStatus] of [
    [false, false, false], [false, false, true], [true, false, true], [false, true, false],
  ]) {
    Object.assign(vm, { canEdit, canManage, canEditStatus })
    Object.assign(table, { canEdit, canManage, canEditStatus })
    assert.equal(table.canEditSheet, canManage || canEditStatus)
    for (const key of ['species', 'synthesis_subtype', 'project_abbr', 'sequence_analyst']) {
      assert.equal(table.canEditField(table.list[0], key), canEdit)
    }
    assert.equal(table.canEditField(table.list[0], 'remark'), canManage)
    for (const key of columns.DATE_STAMP_KEYS) {
      assert.equal(table.canEditField(table.list[0], key), false)
    }
    const drawerFields = vm.sections.flatMap(section => section.fields)
    assert.equal(drawerFields.some(item => item.key === 'source_status'), false)
    assert.match(detail.template.content, /#title-side/)
    assert.equal(vm.canPickScreenProgress, canEditStatus)
    assert.equal(vm.screenProgressValue, '待检测')
    assert.equal(table.workbenchColumns.some(column => column.key === 'source_status'), true)
    assert.equal(table.workbenchColumns.some(column => column.key === 'status'), false)
    assert.equal(columns.SHEET_COLUMNS.some(column => column.key === 'source_status'), true)
    assert.equal(columns.SHEET_COLUMNS.some(column => column.key === 'status'), false)
    const listStatus = table.editorSections.flatMap(section => section.fields).find(item => item.key === 'source_status')
    assert.ok(listStatus)
    const statusNode = render({
      field: listStatus,
      modelValue: table.list[0].source_status,
      editable: table.canEditField(table.list[0], 'source_status'),
      canManage,
      stamping: false,
      ...fieldSetup,
    }, [])
    assert.equal(statusNode.type.name, 'WorkbenchStatusEditor')
    assert.equal(statusNode.props.editable, canEditStatus)
    assert.equal(table.canEditField(table.list[0], 'source_status'), !table.isSheetCellLocked(table.list[0], 'source_status'))
    for (const definition of drawerFields) {
      const key = definition.key
      const props = vm.fieldBind(definition)
      const node = render({ ...props, ...fieldSetup }, [])
      assert.equal(props.editable, table.canEditField(table.list[0], key))
      assert.equal(props.editable, !table.isSheetCellLocked(table.list[0], key))
      if (key === 'source_status') {
        assert.equal(node.type.name, 'WorkbenchStatusEditor')
        assert.equal(node.props.editable, canEditStatus)
      } else if (columns.DATE_STAMP_KEYS.includes(key)) {
        assert.equal(node.children.some(child => child.type?.name === 'ElButton'), canManage)
        const text = node.children.find(child => child.type === 'span')
        assert.equal(text.props.class, 'drawer-readonly')
      } else if ((key === 'remark' ? canManage : canEdit) && columns.EDITABLE_KEYS.includes(key)) {
        assert.equal(node.type.name, 'WorkbenchDrawerField')
        assert.equal(node.props.kind, key === 'remark' ? 'textarea' : 'text')
        assert.equal(node.props.field.maxlength, key === 'remark' ? 1000 : 64)
      } else {
        assert.equal(node.type, 'span')
        assert.equal(node.props.class, 'drawer-readonly')
      }
    }
  }
})

test('整屏进度是一个点开再选的控件，只含待检测、检测中和检测完成，其它不预选，只读不能写', async () => {
  assert.equal((detail.template.content.match(/<WorkbenchStatusEditor\b/g) || []).length, 1)
  assert.match(detail.template.content, /emit-same/)
  assert.doesNotMatch(field.template.content, /emit-same/)
  assert.doesNotMatch(detail.template.content, /<button[^>]*>\s*待检测/)
  assert.deepEqual(columns.SCREEN_PROGRESS_OPTIONS, ['待检测', '检测中', '检测完成'])
  const saved = []
  const vm = pageVm(detail, {
    fetchDetectionOrder: async () => ({ id: 1, source_status: '待检测', status: '进行中', detection_order_id: 'DET-1' }),
    saveDetectionOrder: async (payload) => {
      saved.push(structuredClone(payload))
      return { id: 1, source_status: payload.source_status, status: '结题' }
    },
  })
  await vm.load()
  assert.equal(vm.screenProgressValue, '待检测')
  assert.equal(vm.canPickScreenProgress, true)
  assert.equal(await vm.setScreenProgress('检测中'), true)
  assert.deepEqual(saved, [{
    id: 1,
    source_status: '检测中',
    sync_discovery: true,
    _expected: { source_status: '待检测' },
  }])
  assert.equal(vm.order.source_status, '检测中')
  assert.equal(vm.order.status, '进行中')
  assert.equal(await vm.setScreenProgress('检测中'), true)
  assert.equal(saved.length, 2)
  assert.equal(saved[1].source_status, '检测中')
  assert.equal(saved[1].sync_discovery, true)
  vm.order.source_status = '已送测'
  vm.baseline.source_status = '已送测'
  delete vm.order.display_status
  delete vm.order.screen_status
  assert.equal(vm.screenProgressValue, '检测完成')
  assert.equal(await vm.setScreenProgress('已送测'), false)
  assert.equal(await vm.setScreenProgress('检测中'), true)
  assert.equal(saved.at(-1).source_status, '检测中')
  assert.equal(saved.at(-1)._expected.source_status, '已送测')
  assert.equal(vm.order.status, '进行中')
  vm.order.source_status = '可合成'
  delete vm.order.display_status
  delete vm.order.screen_status
  assert.equal(vm.screenProgressValue, '检测完成')
  vm.canEdit = false
  vm.canEditStatus = false
  assert.equal(vm.canPickScreenProgress, false)
  const before = saved.length
  assert.equal(await vm.setScreenProgress('待检测'), false)
  assert.equal(saved.length, before)
  vm.canEdit = true
  vm.canEditStatus = false
  assert.equal(vm.canPickScreenProgress, false)
  vm.canEdit = false
  vm.canEditStatus = true
  assert.equal(vm.canPickScreenProgress, true)
  assert.equal(await vm.setScreenProgress('已送测'), false)
  assert.equal(saved.length, before)
})

function statusEditorVm() {
  const descriptor = component('../../../components/workbench/WorkbenchStatusEditor.vue')
  const { scriptAst } = compileScript(descriptor, { id: 'status-editor' })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const body = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
  const page = runInNewContext(`${body}\npage`, { ElPopover: {}, ElTag: {} })
  const emitted = []
  return {
    emitted,
    vm: {
      ...page.data(),
      ...page.methods,
      value: '检测中',
      multiple: false,
      emitSame: false,
      $emit(name, value) { emitted.push([name, value]) },
    },
  }
}

test('整屏进度已是检测中时打开和再点同一项都同步，只读、已送测和空发现号不写', async () => {
  const { emitted, vm: editor } = statusEditorVm()
  editor.choose('检测中')
  assert.deepEqual(emitted, [])
  editor.emitSame = true
  editor.choose('检测中')
  assert.deepEqual(emitted, [['change', '检测中']])

  const saved = []
  const messages = []
  let current = {
    id: 1,
    source_status: '检测中',
    source_discovery_id: 'DSC-261027-D99AV5',
    status: '进行中',
    detection_order_id: 'DET-261210-QQLCY2',
  }
  let failSave = false
  const vm = pageVm(detail, {
    fetchDetectionOrder: async () => ({ ...current }),
    saveDetectionOrder: async (payload) => {
      if (failSave) throw new Error('同步失败')
      saved.push(structuredClone(payload))
      return { ...current, source_status: payload.source_status, status: '结题' }
    },
    notifyApiError: (_error, opts) => messages.push(opts?.messages?.default || '未带提示'),
  })
  await vm.load()
  assert.deepEqual(saved, [{
    id: 1,
    source_status: '检测中',
    sync_discovery: true,
    _expected: { source_status: '检测中' },
  }])
  assert.equal(vm.order.status, '进行中')
  assert.equal(vm.order.source_status, '检测中')

  vm.canEdit = false
  vm.canEditStatus = true
  saved.length = 0
  await vm.load()
  assert.equal(saved.length, 1)
  assert.equal(saved[0].sync_discovery, true)

  current = { ...current, source_status: '已送测' }
  saved.length = 0
  vm.canEdit = true
  await vm.load()
  assert.equal(saved.length, 0)
  assert.equal(vm.screenProgressValue, '检测完成')

  current = { ...current, source_status: '检测中', display_status: '结题', status: '结题' }
  saved.length = 0
  await vm.load()
  assert.equal(saved.length, 0)
  assert.equal(vm.screenProgressValue, '检测完成')
  assert.equal(vm.canPickScreenProgress, false)
  assert.equal(await vm.setScreenProgress('待检测'), false)

  current = {
    id: 1,
    source_status: '可合成',
    source_discovery_id: 'DSC-261027-D99AV5',
    status: '进行中',
    detection_order_id: 'DET-261210-QQLCY2',
  }
  await vm.load()
  assert.equal(saved.length, 0)

  current = { ...current, source_status: '检测中', source_discovery_id: '   ' }
  await vm.load()
  assert.equal(saved.length, 0)

  current = { ...current, source_discovery_id: '' }
  await vm.load()
  assert.equal(saved.length, 0)

  current = { ...current, source_discovery_id: 'DSC-261027-D99AV5' }
  vm.canEdit = false
  vm.canEditStatus = false
  await vm.load()
  assert.equal(saved.length, 0)
  assert.equal(await vm.setScreenProgress('检测中'), false)

  vm.canEditStatus = true
  failSave = true
  await vm.load()
  assert.deepEqual(messages, ['同步发现工作台失败'])
  assert.equal(vm.order?.id, 1)
  assert.equal(vm.order.status, '进行中')
  assert.equal(vm.order.source_status, '检测中')
  assert.equal(saved.length, 0)
})

test('仅管理与仅状态用户可粘贴各自列，普通字段仍不能写；只读不接管粘贴', async () => {
  for (const [key, text] of [['remark', '新备注'], ['source_status', '检测中']]) {
    const saved = []
    const vm = pageVm(list, {
      async saveDetectionOrdersBatch(items) {
        saved.push(structuredClone(items))
        return { items }
      },
    })
    Object.assign(vm, { canEdit: false, canManage: false, canEditStatus: false })
    const paste = colKey => {
      vm.pasteAnchor = { rowIndex: 0, colKey }
      return vm.onSheetPaste({
        clipboardData: { getData: type => type === 'text/plain' ? `${text}\n${text}` : '' },
        preventDefault() { assert.ok(vm.canEditSheet) },
      })
    }
    await paste(key)
    assert.equal(saved.length, 0)
    vm.canManage = key === 'remark'
    vm.canEditStatus = key === 'source_status'
    await paste('project_abbr')
    assert.equal(saved.length, 0)
    await paste(key)
    assert.deepEqual(saved, [[1, 2].map(id => ({ id, [key]: text, _expected: { [key]: sample(id)[key] } }))])
  }
})

test('Excel 真实多行粘贴一次提交，附各格旧值，非法值整批拦下，接口拒绝不部分回填', async () => {
  const submitted = []
  let fail = false
  const vm = pageVm(list, {
    saveDetectionOrder: () => assert.fail('不能退回逐行保存'),
    async saveDetectionOrdersBatch(items) {
      submitted.push(structuredClone(items))
      if (fail) throw new Error('冲突')
      return { items: items.map(({ id, species, project_abbr }) => ({ id, species, project_abbr })) }
    },
  })
  await vm.onSheetPaste({
    clipboardData: { getData: type => type === 'text/plain' ? '种属\t项目缩写\n甲\tB\n乙\tC' : '' },
    preventDefault() {},
  })
  assert.deepEqual(submitted, [[
    { id: 1, species: '甲', project_abbr: 'B', _expected: { species: null, project_abbr: 'A' } },
    { id: 2, species: '乙', project_abbr: 'C', _expected: { species: null, project_abbr: 'A' } },
  ]])
  assert.equal(vm.sheetUndoStack.length, 1)
  const cells = [{ rowIndex: 0, key: 'species', text: '新' }, { rowIndex: 1, key: 'species', text: 'x'.repeat(65) }]
  assert.equal(await vm.saveSheetCells(cells, { action: '粘贴' }), false)
  assert.equal(submitted.length, 1)
  cells[1].text = '新'
  fail = true
  assert.equal(await vm.saveSheetCells(cells, { action: '粘贴' }), false)
  assert.equal(submitted.length, 2)
  assert.deepEqual(submitted[1][1]._expected, { species: '乙' })
  assert.deepEqual(vm.list.map(row => row.species), ['甲', '乙'])
  assert.equal(vm.sheetUndoStack.length, 1)
  assert.equal(vm.pendingSheetOps.size, 0)
})

test('工作台与 Excel 单格按行排队，迟到回包不能修改其他字段的基线或草稿', async () => {
  const pending = Promise.withResolvers()
  const requests = []
  const vm = pageVm(list, {
    saveDetectionOrder(payload) {
      requests.push(structuredClone(payload))
      if (requests.length === 1) return pending.promise
      return { ...sample(1), species: payload.species, remark: '旧响应' }
    },
  })
  const row = vm.list[0]
  vm.editingId = row.id
  vm.editingRow = { ...row, remark: '未提交的草稿' }
  const first = vm.persistRowValue(row, 'species', '第一版')
  await Vue.nextTick()
  vm.sheetEditOriginal = vm.createSheetEditOriginal(row, 'species')
  row.species = '第二版'
  const second = vm.finishSheetEdit({ row, column: { field: 'species' } })
  pending.resolve({ ...sample(1), species: '第一版', remark: '无关回包' })
  await Promise.all([first, second])
  assert.deepEqual(requests, [
    { id: 1, species: '第一版', _expected: { species: null } },
    { id: 1, species: '第二版', _expected: { species: '第一版' } },
  ])
  assert.equal(vm.list[0], row)
  assert.equal(row.species, '第二版')
  assert.equal(vm.editingRow.remark, '未提交的草稿')
  assert.equal(vm.rowBaselines.get(1).remark, '旧备注')
  vm.applyOrder({ id: 1, species: '过期', files: [{ id: 8 }] }, ['files'])
  assert.equal(vm.editingRow.species, '第二版')
  assert.equal(vm.editingRow.files[0].id, 8)
})

test('全屏同字段连续提交按成功值更新预期，其他草稿、日期、附件互不覆盖', async () => {
  const pending = Promise.withResolvers()
  const requests = []
  const vm = pageVm(detail, {
    fetchDetectionOrder: async id => sample(id),
    stampDetectionDate: async id => ({ ...sample(id), test_sent_on: '2026-01-01' }),
    saveDetectionOrder(payload) {
      requests.push(structuredClone(payload))
      if (requests.length === 1) return pending.promise
      return { ...sample(1), species: payload.species }
    },
  })
  await vm.load()
  const control = vm.fieldBind({ key: 'species' })
  control['onUpdate:modelValue']('第一版')
  const first = control.onCommit()
  await Vue.nextTick()
  control['onUpdate:modelValue']('第二版')
  const second = control.onCommit()
  vm.order.remark = '草稿'
  vm.onProductOrder({ ...sample(1), files: [{ id: 7 }] })
  await vm.stampDate('test_sent_on')
  pending.resolve({ ...sample(1), species: '第一版' })
  await Promise.all([first, second])
  assert.deepEqual(requests.map(payload => payload._expected), [{ species: null }, { species: '第一版' }])
  assert.equal(vm.order.species, '第二版')
  assert.equal(vm.order.remark, '草稿')
  assert.equal(vm.order.test_sent_on, '2026-01-01')
  assert.equal(vm.order.files[0].id, 7)
})

test('全屏换单和同单重开后忽略迟到的加载、保存、日期和旧控件事件', async () => {
  const lateLoad = Promise.withResolvers()
  const lateSave = Promise.withResolvers()
  const lateStamp = Promise.withResolvers()
  const vm = pageVm(detail, {
    fetchDetectionOrder: async id => id === 2 ? lateLoad.promise : sample(id),
    saveDetectionOrder: () => lateSave.promise,
    stampDetectionDate: () => lateStamp.promise,
  })
  await vm.load()
  const old = vm.fieldBind({ key: 'species' })
  old['onUpdate:modelValue']('在途')
  const saving = old.onCommit()
  const stamping = vm.stampDate('test_sent_on')
  await Vue.nextTick()
  vm.orderId = 2
  const loading = vm.load()
  vm.orderId = 1
  await vm.load()
  vm.order.species = '新草稿'
  old['onUpdate:modelValue']('旧控件')
  lateLoad.resolve(sample(2))
  lateSave.resolve({ ...sample(1), species: '过期' })
  lateStamp.resolve({ ...sample(1), test_sent_on: '2026-01-01' })
  await Promise.all([saving, stamping, loading])
  assert.equal(vm.order.id, 1)
  assert.equal(vm.order.species, '新草稿')
  assert.equal(vm.order.test_sent_on, undefined)
  assert.equal(vm.baseline.species, null)
})

test('冲突只回退失败的那一格，保留其他输入并阻止这次关闭', async () => {
  const pending = Promise.withResolvers()
  const messages = []
  const vm = pageVm(detail, {
    fetchDetectionOrder: async id => ({ ...sample(id), species: '服务端' }),
    saveDetectionOrder: () => pending.promise,
    notifyApiError: error => messages.push(error.message),
  })
  await vm.load()
  vm.order.species = '未保存'
  const closing = vm.confirmClose(() => assert.fail('冲突时不能关闭'))
  vm.order.remark = '新草稿'
  pending.reject(new Error('已被修改'))
  await closing
  assert.deepEqual(messages, ['已被修改'])
  assert.equal(vm.order.species, '服务端')
  assert.equal(vm.order.remark, '新草稿')
  assert.equal(vm.baseline.remark, '旧备注')
})

test('全屏保存失败且刷新失败时只退回这一格，其他草稿留着', async () => {
  let calls = 0
  const messages = []
  const vm = pageVm(detail, {
    fetchDetectionOrder: async (id) => {
      calls += 1
      if (calls > 1) throw new Error('刷新失败')
      return sample(id)
    },
    saveDetectionOrder: async () => { throw new Error('已被修改') },
    notifyApiError: error => messages.push(error.message),
  })
  await vm.load()
  vm.order.species = '未保存'
  vm.order.remark = '新草稿'
  const saved = vm.persistField('species')
  await saved
  assert.deepEqual(messages, ['已被修改'])
  assert.equal(vm.order.species, null)
  assert.equal(vm.baseline.species, null)
  assert.equal(vm.order.remark, '新草稿')
  assert.equal(vm.baseline.remark, '旧备注')
})

test('产物整单保存带打开时的版本，冲突留下草稿，附件更新同步版本', async () => {
  const submitted = []
  let refresh = false
  let loads = 0
  const vm = productPage({
    fetchDetectionProduct: async () => {
      loads += 1
      return loads === 1
        ? { targets: [{ name: '原值' }], content_version: 'v1' }
        : { targets: [{ name: '别人' }], content_version: 'v2' }
    },
    saveDetectionProduct(data) {
      submitted.push(data)
      const error = new Error('冲突')
      error.status = 409
      throw error
    },
    async uploadDetectionElisa(id, file, version) {
      assert.deepEqual([id, file, version], [3, 'a', 'v1'])
      return { plate: { original_name: 'a.xlsx', has_file: true }, content_version: 'v3' }
    },
    async uploadDetectionFacs(_id, _file, version) {
      assert.equal(version, 'v3')
      throw Object.assign(new Error('冲突'), { status: 409 })
    },
    ElMessageBox: { confirm: async () => { if (!refresh) throw new Error('留下') } },
    notifyApiError() { throw new Error('冲突不应再弹普通错误') },
  })
  await vm.load()
  vm.beginEdit()
  vm.targets[0].name = '草稿'
  await vm.save()
  assert.equal(submitted[0].content_version, 'v1')
  assert.equal(vm.targets[0].name, '草稿')
  assert.equal(vm.editing, true)
  vm.elisa = [{ id: 3, qr_code: 'Q', dilutions: [] }]
  await vm.uploadElisa(0, { file: 'a', onSuccess() {} })
  assert.equal(vm.contentVersion, 'v3')
  assert.equal(vm.targets[0].name, '草稿')
  assert.equal(vm.elisa[0].original_name, 'a.xlsx')
  await vm.uploadFacs({ file: 'b' })
  assert.equal(vm.contentVersion, 'v3')
  assert.equal(vm.targets[0].name, '草稿')
  assert.equal(vm.facsFiles.length, 0)
  refresh = true
  await vm.save()
  assert.equal(vm.editing, false)
  assert.equal(vm.targets[0].name, '别人')
  assert.equal(vm.contentVersion, 'v2')
})

test('产物详情加载失败可以重试，空表不当成没有记录', async () => {
  let fail = true
  const vm = productPage({
    fetchDetectionProduct: async () => {
      if (fail) throw new Error('网络')
      return { targets: [{ name: '甲' }] }
    },
    notifyApiError() {},
  })
  await vm.load()
  assert.equal(vm.loadFailed, true)
  assert.equal(vm.targets.length, 0)
  assert.equal(vm.editing, false)
  fail = false
  await vm.load()
  assert.equal(vm.loadFailed, false)
  assert.equal(vm.targets[0].name, '甲')
})

test('按钮不触发行点击，项目编号和靶点跟其他格一样打开检测单详情', async () => {
  const vm = pageVm(list)
  const pending = Promise.withResolvers()
  const opened = []
  vm.openDrawer = row => opened.push(row.id)
  vm.closeDrawer = () => {}
  vm.flushAllEdits = () => pending.promise
  vm.onWorkbenchRowClick(vm.list[0], { property: 'pm' }, { target: { closest: selector => selector.includes('button') } })
  assert.equal(vm.openSeq, 0)
  assert.doesNotMatch(list.template.content, /openPlate|openProduct|project-code-btn|点击项目编号查看板号/)
  const first = vm.openDetail(vm.list[0])
  const second = vm.openDetail(vm.list[1])
  pending.resolve(true)
  await Promise.all([first, second])
  assert.deepEqual(opened, [2])
  await vm.onWorkbenchRowClick(vm.list[0], { property: 'project_code' }, { target: { closest: () => false } })
  await vm.onWorkbenchRowClick(vm.list[1], { columnKey: 'target_name' }, { target: { closest: () => false } })
  assert.deepEqual(
    { opened, list: vm.list.map((row) => row.id), openSeq: vm.openSeq, pageActive: vm.pageActive },
    { opened: [2, 1, 2], list: [1, 2], openSeq: vm.openSeq, pageActive: true },
  )
})

test('附件无路径的旧记录可独立下载，只有编辑者能写，换单后确认或回包不串单', async () => {
  const list = [
    { id: 1, file_kind: 'zip', storage_path: 'f.zip' },
    { id: 2, file_kind: 'abi', storage_path: 'f/a.abi' },
    { id: 3, file_kind: 'zip' }, { id: 4, file_kind: 'other' },
  ]
  const groups = groupDetectionFiles(list)
  const hidden = sequencingFiles([
    { id: 9, product_upload: true, original_name: 'IFNA-H-对照板.xlsx' },
    { id: 8, original_name: 'reads.ab1' },
    { id: 7, file_kind: 'result_xlsx', original_name: '结果.xlsx' },
  ])
  assert.deepEqual(hidden.map(file => file.id), [8])
  assert.equal(resultExcelFile([{ id: 7, file_kind: 'result_xlsx' }]).id, 7)
  assert.deepEqual(groups.preview.map(file => file.id), [1, 3, 4])
  assert.deepEqual(groups.loose.map(file => file.id), [4])
  assert.deepEqual(groups.archives[0].files.map(file => file.id), [2])
  const pending = Promise.withResolvers()
  const calls = []
  const page = optionsOf(files, {
    ElMessageBox: { confirm: async () => {} },
    uploadDetectionFile(id) { calls.push(id); return pending.promise },
    deleteDetectionFile() { assert.fail('已切换记录') },
    downloadDetectionFile: async () => 'blob',
    Blob, downloadBlob() { calls.push('下载') },
  })
  const vm = { ...page.data(), ...page.methods, row: sample(1), canEdit: false, $emit: () => assert.fail('禁止回填旧附件') }
  await vm.downloadFile(list[3])
  await vm.uploadArchive({ file: 'a' })
  await vm.removeFile(list[0], true)
  vm.canEdit = true
  const removing = vm.removeFile(list[0], true)
  vm.row = sample(2)
  await removing
  const uploading = vm.uploadArchive({ file: 'b' })
  vm.row = sample(3)
  pending.resolve({ id: 2, files: list })
  await uploading
  assert.deepEqual(calls, ['下载', 2])
})

function productVm(extra = {}) {
  const page = optionsOf(product, { controlNcThreshold, platePairKey, positiveMask, resolvedMask, summaryRow, summarySheetRows })
  const vm = {
    ...page.data(),
    ...page.methods,
    embedded: true,
    modelValue: true,
    row: { id: 46, files: [] },
    canEdit: false,
    ...extra,
  }
  for (const [key, get] of Object.entries(page.computed || {})) {
    Object.defineProperty(vm, key, { get, configurable: true })
  }
  return vm
}

function numberMatrix() {
  const matrix = Array.from({ length: 8 }, () => Array(12).fill(null))
  matrix[0][7] = 63
  matrix[0][8] = 59
  matrix[1][7] = 59
  matrix[1][8] = 71
  return matrix
}

test('对照板没有可视化图前缀也能配上，只有一边数据时不摆出空的 ELISA 或 FACS', () => {
  const template = product.template.content
  assert.match(template, /产物结果/)
  assert.match(template, /v-for="tab in embeddedResultTabs"/)
  assert.match(template, /selectResultTab\(tab\)/)
  assert.doesNotMatch(template, /板\{\{ index \+ 1 \}\}/)
  assert.match(template, /embedded && showEmbeddedElisa && assayView === 'elisa'/)
  assert.match(template, /!embedded \|\| \(showEmbeddedFacs && assayView === 'facs'\)/)
  const files = [
    { id: 46, product_upload: true, original_name: '可视化图_TFR1-H-BC-60_261210.png' },
    { id: 403, product_upload: true, original_name: 'TFR1-H-对照板.png' },
    { id: 49, product_upload: true, original_name: '热图_TFR1-H-BC-60_261210.csv' },
    { id: 404, product_upload: true, original_name: '热图_TFR1-H-对照板.csv' },
  ]
  const paired = productVm({ row: { id: 46, files } })
  assert.equal(paired.pairedImage({ original_name: '热图_TFR1-H-对照板.csv' }).id, 403)
  assert.equal(paired.pairedImage({ original_name: '热图_TFR1-H-BC-60_261210.csv' }).id, 46)
  assert.equal(paired.isFacsControl({ original_name: '热图_TFR1-H-对照板.csv' }), true)

  const facsOnly = productVm({ row: { id: 46, files } })
  facsOnly.facsReads = [{ file_id: 404, original_name: '热图_TFR1-H-对照板.csv', matrix: numberMatrix() }]
  facsOnly.elisaReads = []
  facsOnly.elisa = []
  assert.equal(facsOnly.showEmbeddedElisa, false)
  assert.equal(facsOnly.showEmbeddedFacs, true)
  facsOnly.syncAssayView()
  assert.equal(facsOnly.assayView, 'facs')
  assert.equal(facsOnly.facsPanels[0].heat.file_id, 404)
  assert.equal(facsOnly.pairedImage(facsOnly.facsPanels[0].heat).id, 403)
  assert.notEqual(facsOnly.facsViewMode(facsOnly.facsPanels[0].heat), 'empty')
  facsOnly.facsImageUrls = { 403: 'blob:control' }
  assert.equal(facsOnly.facsViewMode(facsOnly.facsPanels[0].heat), 'image')

  const elisaOnly = productVm()
  elisaOnly.elisaReads = [{ file_id: 8, original_name: '吸光度.csv', absorbance: { matrix: numberMatrix() } }]
  elisaOnly.facsReads = []
  elisaOnly.elisa = []
  assert.equal(elisaOnly.showEmbeddedElisa, true)
  assert.equal(elisaOnly.showEmbeddedFacs, false)
  elisaOnly.assayView = 'facs'
  elisaOnly.syncAssayView()
  assert.equal(elisaOnly.assayView, 'elisa')

  const both = productVm()
  both.elisaReads = [{ file_id: 8, original_name: '吸光度.csv', absorbance: { matrix: numberMatrix() } }]
  both.facsReads = [{ file_id: 9, original_name: '热图.csv', matrix: numberMatrix() }]
  both.elisa = []
  assert.equal(both.showEmbeddedElisa, true)
  assert.equal(both.showEmbeddedFacs, true)
  both.assayView = 'facs'
  both.syncAssayView()
  assert.equal(both.assayView, 'facs')
})

test('嵌入 FACS 板下有结论横表，阳性跟热图掩码和手改走', () => {
  const template = product.template.content
  const facs = template.split('FACS 结果')[1]
  const facsSummary = facs.split('class="summary-block"')[1].split('class="facs-block"')[0]
  assert.match(facsSummary, /facsSummarySheet/)
  assert.match(facsSummary, /阳性是热图大于 15%/)
  assert.match(facsSummary, /@click="exportFacsSummary"/)
  assert.match(facsSummary, /导出 Excel/)
  assert.doesNotMatch(facsSummary, /两个 NC|well-total|总孔数|<input|ElTable/)
  assert.match(template.split('FACS 结果')[0], /阳性是大于对照板两个 NC 平均的两倍/)
  const script = product.script.content
  const facsExport = script.split('exportFacsSummary()')[1].split('plateRef(')[0]
  assert.match(facsExport, /FACS_POSITIVE_THRESHOLD/)
  assert.match(facsExport, /facs:\s*true/)
  assert.match(facsExport, /judgedMask\(this\.heatmapPlate\(heat\)\)/)
  assert.match(facsExport, /detect_target:\s*heat\?\.detect_target/)
  assert.doesNotMatch(facsExport, /controlNcThreshold|summarySheetRows|aoa_to_sheet\(facsSummary/)
  assert.doesNotMatch(facsExport, /threshold:\s*controlNcThreshold/)
  const elisaExport = script.split('async exportSummary()')[1].split('async exportFacsSummary')[0]
  assert.match(elisaExport, /controlNcThreshold/)
  assert.match(elisaExport, /plate\?\.detect_target/)
  assert.match(elisaExport, /mouse_strain/)
  assert.doesNotMatch(elisaExport, /FACS_POSITIVE_THRESHOLD|positive: heat|facs:\s*true/)

  const matrix = Array.from({ length: 8 }, () => Array(12).fill(null))
  matrix[0][0] = 15
  matrix[0][1] = 16
  const positive = Array.from({ length: 8 }, () => Array(12).fill(false))
  positive[0][1] = true
  const vm = productVm({
    row: { id: 46, target_name: 'CD71', plate_nos: ['TFR1-BC-60', 'TFR1-BC-61'], files: [] },
    controls: [{ name: 'Human CD71' }],
  })
  vm.facsReads = [
    {
      file_id: 404,
      original_name: '热图_TFR1-H-对照板.csv',
      matrix,
      positive,
      well_total: 40,
      created_at: '2026-12-16 16:43:49',
    },
    {
      file_id: 49,
      original_name: '热图_TFR1-H-BC-60_261210.csv',
      matrix,
      positive,
      positive_overrides: { A1: true, A2: false },
      well_total: 48,
      created_at: '2026-12-16 15:20:03',
    },
    {
      file_id: 50,
      original_name: '热图_TFR1-H-BC-61_261210.csv',
      matrix,
      positive,
      created_at: '2026-12-16 15:20:08',
    },
  ]
  assert.deepEqual(vm.facsSummarySheet, [
    ['板号', '热图_TFR1-H-对照板', '热图_TFR1-H-BC-60_261210', '热图_TFR1-H-BC-61_261210'],
    ['阳性孔', '—', '1', '1'],
    ['阳性率', '—', '2.1%', '1.0%'],
  ])
  vm.facsReads[1].well_total = null
  assert.equal(vm.facsSummarySheet[2][2], '1.0%')
  vm.facsReads = [{ file_id: 1, original_name: '热图_空.csv', matrix: [[null]], positive: null }]
  assert.deepEqual(vm.facsSummarySheet, [
    ['板号', '未导入', '热图_空'],
    ['阳性孔', '—', '—'],
    ['阳性率', '—', '—'],
  ])
})

test('嵌入产物结果按检测板出卡片页签，对照板不占页签', async () => {
  const template = product.template.content
  const style = product.styles.map((item) => item.content).join('\n')
  assert.match(style, /stroke:\s*#6D28D9/)
  assert.match(style, /stroke-width:\s*2;/)
  assert.doesNotMatch(style, /#1aaa46/)
  assert.doesNotMatch(style, /stroke-width:\s*4\.2/)
  const detectionPlate = template.split('<h3>检测板')[1].split('summary-block')[0]
  assert.match(detectionPlate, /@click="addPlate">加板/)
  assert.match(detectionPlate, /删除此板/)
  assert.match(detectionPlate, /上传 Excel/)

  const matrix = numberMatrix()
  const facsOnly = productVm({ row: { id: 46, files: [] } })
  facsOnly.facsReads = [
    { file_id: 49, original_name: '热图_TFR1-H-BC-60.csv', matrix },
    { file_id: 50, original_name: '热图_TFR1-H-BC-61.csv', matrix },
    { file_id: 404, original_name: '热图_TFR1-H-对照板.csv', matrix },
  ]
  facsOnly.elisaReads = []
  facsOnly.elisa = []
  facsOnly.syncAssayView()
  const labelCodes = (vm) => vm.embeddedResultTabs.map((tab) => [...tab.label].map((ch) => ch.charCodeAt(0)))
  const plateCodes = (kind, n) => [...kind].map((ch) => ch.charCodeAt(0)).concat([26495, 45, 48 + n])
  assert.equal(labelCodes(facsOnly).map((row) => row.join('.')).join('|'), [1, 2].map((n) => plateCodes('FACS', n)).map((row) => row.join('.')).join('|'))
  assert.equal(facsOnly.assayView, 'facs')
  assert.equal(facsOnly.activeFacsDetection.file_id, 49)
  assert.equal(facsOnly.facsPanels[0].heat.file_id, 404)
  await facsOnly.selectResultTab(facsOnly.embeddedResultTabs[1])
  assert.equal(facsOnly.activeFacsDetection.file_id, 50)
  assert.equal(facsOnly.facsPanels[0].heat.file_id, 404)
  assert.equal(facsOnly.facsPanels[1].heat.file_id, 50)

  const elisa = productVm()
  elisa.elisaReads = [
    { file_id: 1, original_name: 'IFNA-H-对照板.xlsx', absorbance: { matrix } },
    { file_id: 2, original_name: 'IFNA-H-BC-6.xlsx', absorbance: { matrix } },
    { file_id: 3, original_name: 'IFNA-H-BC-7.xlsx', absorbance: { matrix } },
  ]
  elisa.facsReads = [
    { file_id: 8, original_name: '热图_对照板.csv', matrix },
    { file_id: 9, original_name: '热图_BC.csv', matrix },
  ]
  elisa.elisa = []
  elisa.syncAssayView()
  assert.equal(labelCodes(elisa).map((row) => row.join('.')).join('|'), [1, 2].map((n) => plateCodes('ELISA', n)).concat([plateCodes('FACS', 1)]).map((row) => row.join('.')).join('|'))
  assert.equal(elisa.activeDetection.original_name, 'IFNA-H-BC-6.xlsx')
  assert.equal(elisa.controlPlate.original_name, 'IFNA-H-对照板.xlsx')
  await elisa.selectResultTab(elisa.embeddedResultTabs[1])
  assert.equal(elisa.assayView, 'elisa')
  assert.equal(elisa.activeDetection.original_name, 'IFNA-H-BC-7.xlsx')
  assert.equal(elisa.controlPlate.original_name, 'IFNA-H-对照板.xlsx')
  await elisa.selectResultTab(elisa.embeddedResultTabs[2])
  assert.equal(elisa.assayView, 'facs')
  assert.equal(elisa.facsPanels[0].heat.file_id, 8)
  assert.equal(elisa.facsPanels[1].heat.file_id, 9)
  assert.notEqual(elisa.facsPanels[0].heat, elisa.controlPlate)

  const controlOnly = productVm()
  controlOnly.elisaReads = [{ file_id: 1, original_name: 'IFNA-H-对照板.xlsx', absorbance: { matrix } }]
  controlOnly.facsReads = [
    { file_id: 8, original_name: '热图_对照板.csv', matrix },
    { file_id: 9, original_name: '热图_BC.csv', matrix },
  ]
  controlOnly.elisa = []
  controlOnly.assayView = 'elisa'
  controlOnly.syncAssayView()
  assert.equal(labelCodes(controlOnly).map((row) => row.join('.')).join('|'), [plateCodes('FACS', 1)].map((row) => row.join('.')).join('|'))
  assert.equal(controlOnly.assayView, 'facs')
  assert.equal(controlOnly.activeResultKey, controlOnly.embeddedResultTabs[0].key)
  assert.equal(controlOnly.facsPanels[0].heat.file_id, 8)
  assert.equal(controlOnly.facsPanels[1].heat.file_id, 9)
})

test('嵌入 FACS 检测板右上角能改总孔数，对照板仍是 96 孔，ELISA 仍走吸光度回读', async () => {
  const template = product.template.content
  const facsHead = template.split('v-for="panel in facsPanels"')[1].split('class="plate-meta"')[0]
  assert.match(facsHead, /panel\.control \|\| !panel\.heat/)
  assert.match(facsHead, /<span v-if="panel\.control \|\| !panel\.heat" class="well-badge">96 孔<\/span>/)
  assert.match(facsHead, /v-else class="well-badge well-total"/)
  assert.match(facsHead, /aria-label="总孔数"/)
  assert.match(facsHead, /facsWellPlate\(panel\.heat\)/)
  const elisaDetection = template.split('<h3>检测板')[1].split('summary-block')[0]
  assert.match(elisaDetection, /aria-label="总孔数"/)
  const elisaControl = template.split('<h3>对照板')[1].split('<h3>检测板')[0]
  assert.doesNotMatch(elisaControl, /<input|well-total/)

  const calls = []
  const page = optionsOf(product, {
    platePairKey,
    async saveDetectionWellTotal(body) {
      calls.push(body)
      const item = {
        file_id: body.id,
        well_total: body.well_total,
        original_name: body.id === 50 ? '热图_BC.csv' : '吸光度.csv',
      }
      return {
        content_version: 'v2',
        elisa_reads: body.id === 2 ? [item] : [],
        facs_reads: body.id === 50 ? [item] : [],
        elisa: [],
      }
    },
  })
  const vm = {
    ...page.data(),
    ...page.methods,
    embedded: true,
    modelValue: true,
    row: { id: 46, files: [] },
    canEdit: true,
  }
  for (const [key, get] of Object.entries(page.computed || {})) {
    Object.defineProperty(vm, key, { get, configurable: true })
  }
  const matrix = numberMatrix()
  vm.facsReads = [
    { file_id: 8, original_name: '热图_对照板.csv', matrix, well_total: null },
    { file_id: 50, original_name: '热图_BC.csv', matrix, well_total: null },
  ]
  vm.elisaReads = [{ file_id: 2, original_name: '吸光度.csv', absorbance: { matrix }, well_total: 32 }]
  vm.elisa = []
  assert.equal(vm.facsPanels[1].heat.file_id, 50)
  const plate = vm.facsWellPlate(vm.facsPanels[1].heat)
  assert.equal(vm.plateRef(plate).kind, 'product')
  assert.equal(vm.plateRef(plate).id, 50)
  assert.equal(vm.detectionWellText(plate, 0), '96')
  vm.setDetectionWellTotal(plate, 0, '48')
  await vm.commitDetectionWellTotal(plate, 0)
  assert.equal(calls.at(-1).kind, 'product')
  assert.equal(calls.at(-1).id, 50)
  assert.equal(calls.at(-1).well_total, 48)
  assert.equal(vm.facsReads.find((item) => item.file_id === 50).well_total, 48)
  assert.equal(vm.elisaReads[0].well_total, 32)
  assert.equal(vm.detectionWellText(vm.facsWellPlate(vm.facsReads.find((item) => item.file_id === 50)), 0), '48')

  vm.writeOverrides({ kind: 'product', id: 50 }, { A1: true })
  assert.equal(vm.facsReads.find((item) => item.file_id === 50).well_total, 48)
  assert.deepEqual(vm.facsReads.find((item) => item.file_id === 50).positive_overrides, { A1: true })

  vm.setDetectionWellTotal(vm.facsWellPlate(vm.facsReads.find((item) => item.file_id === 50)), 0, '0')
  await vm.commitDetectionWellTotal(vm.facsWellPlate(vm.facsReads.find((item) => item.file_id === 50)), 0)
  assert.equal(calls.at(-1).well_total, null)
  assert.equal(vm.facsReads.find((item) => item.file_id === 50).well_total, null)
  assert.equal(vm.detectionWellText(vm.facsWellPlate(vm.facsReads.find((item) => item.file_id === 50)), 0), '96')

  const before = calls.length
  const control = vm.facsWellPlate(vm.facsReads.find((item) => item.file_id === 8))
  vm.setDetectionWellTotal(control, 0, '40')
  await vm.commitDetectionWellTotal(control, 0)
  assert.equal(calls.length, before)
  assert.equal(vm.facsReads.find((item) => item.file_id === 8).well_total, null)

  const elisaPlate = {
    _fromFile: true,
    file_id: 2,
    id: 'file-2',
    original_name: '吸光度.csv',
    well_total: 32,
  }
  vm.setDetectionWellTotal(elisaPlate, 0, '64')
  await vm.commitDetectionWellTotal(elisaPlate, 0)
  assert.equal(calls.at(-1).id, 2)
  assert.equal(calls.at(-1).kind, 'product')
  assert.equal(calls.at(-1).well_total, 64)
  assert.equal(vm.elisaReads[0].well_total, 64)
  assert.equal(vm.facsReads.find((item) => item.file_id === 50).well_total, null)
})

test('嵌入检测信息去掉副标题，检测靶标跟当前检测板走', async () => {
  const template = product.template.content
  assert.doesNotMatch(template, /产物检测靶标与阳性对照/)
  assert.match(template, /class="detect-target-row"/)
  assert.match(template, /检测靶标/)
  const info = template.split('检测信息')[1].split('产物结果')[0]
  assert.match(info, /阳性对照/)
  assert.match(info, /detect-target-row/)
  assert.ok(info.indexOf('阳性对照') < info.indexOf('detect-target-row'))
  assert.match(template, /<h3>产物检测靶标<\/h3>/)
  const originalTargets = template.split('<h3>产物检测靶标</h3>')[1].split('阳性对照')[0]
  assert.doesNotMatch(originalTargets, /detect-target-row/)

  const calls = []
  const page = optionsOf(product, {
    platePairKey,
    async saveDetectionDetectTarget(body) {
      calls.push(body)
      const item = {
        file_id: body.id,
        detect_target: body.detect_target || '',
        original_name: body.id === 50 ? '热图_BC.csv' : '吸光度.csv',
      }
      return {
        content_version: 'v2',
        elisa_reads: body.id === 2 ? [item] : [],
        facs_reads: body.id === 50 ? [item] : [],
        elisa: body.kind === 'elisa' ? [{ id: body.id, detect_target: body.detect_target || '' }] : [],
      }
    },
  })
  const vm = {
    ...page.data(),
    ...page.methods,
    embedded: true,
    modelValue: true,
    row: { id: 46, files: [] },
    canEdit: true,
  }
  for (const [key, get] of Object.entries(page.computed || {})) {
    Object.defineProperty(vm, key, { get, configurable: true })
  }
  const matrix = numberMatrix()
  vm.elisaReads = [
    { file_id: 1, original_name: 'IFNA-H-对照板.xlsx', absorbance: { matrix }, detect_target: '' },
    { file_id: 2, original_name: 'IFNA-H-BC-6.xlsx', absorbance: { matrix }, detect_target: 'HER3' },
    { file_id: 3, original_name: 'IFNA-H-BC-7.xlsx', absorbance: { matrix }, detect_target: '' },
  ]
  vm.facsReads = [
    { file_id: 8, original_name: '热图_对照板.csv', matrix, detect_target: '' },
    { file_id: 50, original_name: '热图_BC.csv', matrix, detect_target: 'TFR1' },
  ]
  vm.elisa = []
  vm.editing = true
  vm.syncAssayView()
  assert.equal(vm.detectTargetText, 'HER3')
  assert.equal(vm.canFillDetectTarget, true)
  await vm.selectResultTab(vm.embeddedResultTabs[1])
  assert.equal(vm.detectTargetText, '')
  await vm.selectResultTab(vm.embeddedResultTabs[2])
  assert.equal(vm.assayView, 'facs')
  assert.equal(vm.detectTargetText, 'TFR1')
  vm.setDetectTarget('BCMA')
  await vm.commitDetectTarget()
  assert.equal(calls.at(-1).kind, 'product')
  assert.equal(calls.at(-1).id, 50)
  assert.equal(calls.at(-1).detect_target, 'BCMA')
  assert.equal(vm.facsReads.find((item) => item.file_id === 50).detect_target, 'BCMA')
  assert.equal(vm.elisaReads.find((item) => item.file_id === 2).detect_target, 'HER3')

  await vm.selectResultTab(vm.embeddedResultTabs[0])
  vm.setDetectTarget('  CD71  ')
  await vm.commitDetectTarget()
  assert.equal(calls.at(-1).id, 2)
  assert.equal(calls.at(-1).detect_target, 'CD71')
  assert.equal(vm.elisaReads.find((item) => item.file_id === 2).detect_target, 'CD71')

  let release
  const delayed = []
  const racing = optionsOf(product, {
    platePairKey,
    saveDetectionDetectTarget(body) {
      delayed.push(body)
      return new Promise((resolve) => {
        release = () => resolve({
          content_version: delayed.length === 1 ? 'v2' : 'v3',
          elisa_reads: body.id === 2 ? [{ file_id: 2, detect_target: body.detect_target || '', original_name: 'IFNA-H-BC-6.xlsx' }] : [],
          facs_reads: body.id === 50 ? [{ file_id: 50, detect_target: body.detect_target || '', original_name: '热图_BC.csv' }] : [],
          elisa: [],
        })
      })
    },
  })
  const raceVm = {
    ...racing.data(),
    ...racing.methods,
    embedded: true,
    modelValue: true,
    row: { id: 46, files: [] },
    canEdit: true,
    contentVersion: 'v1',
  }
  for (const [key, get] of Object.entries(racing.computed || {})) {
    Object.defineProperty(raceVm, key, { get, configurable: true })
  }
  raceVm.elisaReads = [
    { file_id: 1, original_name: 'IFNA-H-对照板.xlsx', absorbance: { matrix }, detect_target: '' },
    { file_id: 2, original_name: 'IFNA-H-BC-6.xlsx', absorbance: { matrix }, detect_target: 'HER3' },
  ]
  raceVm.facsReads = [
    { file_id: 8, original_name: '热图_对照板.csv', matrix, detect_target: '' },
    { file_id: 50, original_name: '热图_BC.csv', matrix, detect_target: 'TFR1' },
  ]
  raceVm.elisa = []
  raceVm.editing = true
  raceVm.syncAssayView()
  raceVm.setDetectTarget('CD71')
  const firstSave = raceVm.commitDetectTarget()
  await Promise.resolve()
  const switched = raceVm.selectResultTab(raceVm.embeddedResultTabs[1])
  await Promise.resolve()
  assert.equal(raceVm.detectTargetText, 'CD71')
  assert.equal(delayed.length, 1)
  assert.equal(delayed[0].content_version, 'v1')
  release()
  await firstSave
  await switched
  assert.equal(raceVm.assayView, 'facs')
  assert.equal(raceVm.detectTargetText, 'TFR1')
  raceVm.setDetectTarget('BCMA')
  const secondSave = raceVm.commitDetectTarget()
  await Promise.resolve()
  assert.equal(delayed.length, 2)
  assert.equal(delayed[1].id, 50)
  assert.equal(delayed[1].content_version, 'v2')
  release()
  await secondSave
  assert.equal(raceVm.contentVersion, 'v3')

  let releaseWell
  const queued = []
  const serial = optionsOf(product, {
    platePairKey,
    saveDetectionWellTotal(body) {
      queued.push({ type: 'well', ...body })
      return new Promise((resolve) => {
        releaseWell = () => resolve({
          content_version: 'v2',
          elisa_reads: [{ file_id: 2, well_total: body.well_total, detect_target: 'HER3', original_name: 'IFNA-H-BC-6.xlsx' }],
          facs_reads: [],
          elisa: [],
        })
      })
    },
    async saveDetectionDetectTarget(body) {
      queued.push({ type: 'target', ...body })
      return {
        content_version: 'v3',
        elisa_reads: [{ file_id: 2, well_total: 48, detect_target: body.detect_target || '', original_name: 'IFNA-H-BC-6.xlsx' }],
        facs_reads: [],
        elisa: [],
      }
    },
  })
  const serialVm = {
    ...serial.data(),
    ...serial.methods,
    embedded: true,
    modelValue: true,
    row: { id: 46, files: [] },
    canEdit: true,
    contentVersion: 'v1',
  }
  for (const [key, get] of Object.entries(serial.computed || {})) {
    Object.defineProperty(serialVm, key, { get, configurable: true })
  }
  serialVm.elisaReads = [
    { file_id: 1, original_name: 'IFNA-H-对照板.xlsx', absorbance: { matrix }, well_total: null, detect_target: '' },
    { file_id: 2, original_name: 'IFNA-H-BC-6.xlsx', absorbance: { matrix }, well_total: 32, detect_target: 'HER3' },
  ]
  serialVm.facsReads = []
  serialVm.elisa = []
  serialVm.editing = true
  serialVm.syncAssayView()
  const wellPlate = {
    _fromFile: true,
    file_id: 2,
    id: 'file-2',
    original_name: 'IFNA-H-BC-6.xlsx',
    well_total: 32,
    detect_target: 'HER3',
  }
  serialVm.setDetectionWellTotal(wellPlate, 0, '48')
  const wellSave = serialVm.commitDetectionWellTotal(wellPlate, 0)
  await Promise.resolve()
  serialVm.setDetectTarget('CD71')
  const targetSave = serialVm.commitDetectTarget()
  await Promise.resolve()
  assert.equal(queued.length, 1)
  assert.equal(queued[0].type, 'well')
  assert.equal(queued[0].content_version, 'v1')
  releaseWell()
  await wellSave
  await targetSave
  assert.equal(queued.length, 2)
  assert.equal(queued[1].type, 'target')
  assert.equal(queued[1].detect_target, 'CD71')
  assert.equal(queued[1].content_version, 'v2')
  assert.equal(serialVm.contentVersion, 'v3')

  let releaseFirst
  const consecutive = []
  const handwritten = optionsOf(product, {
    platePairKey,
    saveDetectionDetectTarget(body) {
      consecutive.push(body)
      return new Promise((resolve) => {
        const version = consecutive.length === 1 ? 'v2' : 'v3'
        const finish = () => resolve({
          content_version: version,
          elisa_reads: [],
          facs_reads: [],
          elisa: [{ id: body.id, detect_target: body.detect_target || '' }],
        })
        if (consecutive.length === 1) releaseFirst = finish
        else finish()
      })
    },
  })
  const handVm = {
    ...handwritten.data(),
    ...handwritten.methods,
    embedded: true,
    modelValue: true,
    row: { id: 46, files: [] },
    canEdit: true,
    contentVersion: 'v1',
  }
  for (const [key, get] of Object.entries(handwritten.computed || {})) {
    Object.defineProperty(handVm, key, { get, configurable: true })
  }
  const handPlate = { id: 9, original_name: '', detect_target: '', qr_code: '手填' }
  handVm.elisa = [handPlate]
  handVm.elisaReads = []
  handVm.facsReads = []
  handVm.editing = true
  handVm.assayView = 'elisa'
  handVm.activePlate = handVm.plateKey(handPlate, 0)
  handVm.syncAssayView()
  handVm.setDetectTarget('HER3')
  const firstHand = handVm.commitDetectTarget()
  await Promise.resolve()
  handVm.setDetectTarget('TFR1')
  const secondHand = handVm.commitDetectTarget()
  await Promise.resolve()
  assert.equal(consecutive.length, 1)
  assert.equal(consecutive[0].content_version, 'v1')
  releaseFirst()
  await firstHand
  await secondHand
  assert.equal(consecutive.length, 2)
  assert.equal(consecutive[1].detect_target, 'TFR1')
  assert.equal(consecutive[1].content_version, 'v2')
  assert.equal(handVm.contentVersion, 'v3')
  assert.equal(handPlate.detect_target, 'TFR1')

  const empty = {
    ...page.data(),
    ...page.methods,
    embedded: true,
    modelValue: true,
    row: { id: 46, files: [] },
    canEdit: true,
  }
  for (const [key, get] of Object.entries(page.computed || {})) {
    Object.defineProperty(empty, key, { get, configurable: true })
  }
  empty.elisaReads = [{ file_id: 1, original_name: 'IFNA-H-对照板.xlsx', absorbance: { matrix }, detect_target: '' }]
  empty.facsReads = []
  empty.elisa = []
  empty.editing = true
  empty.syncAssayView()
  assert.equal(empty.embeddedResultTabs.length, 0)
  assert.equal(empty.canFillDetectTarget, false)
  assert.equal(empty.detectTargetText, '')
  empty.setDetectTarget('不该写')
  await empty.commitDetectTarget()
  assert.equal(calls.filter((item) => item.detect_target === '不该写').length, 0)

  const readonly = productVm({ canEdit: false })
  readonly.elisaReads = [
    { file_id: 2, original_name: 'IFNA-H-BC-6.xlsx', absorbance: { matrix }, detect_target: 'HER3' },
  ]
  readonly.elisa = []
  readonly.editing = true
  readonly.syncAssayView()
  assert.equal(readonly.canFillDetectTarget, false)
  assert.equal(readonly.detectTargetText, 'HER3')
})

test('嵌入 ELISA 按检测靶标选对照板 NC 孔，Human 和 Cyno 各用自己的阈值', () => {
  const control = Array.from({ length: 8 }, () => Array(12).fill(null))
  control[0][1] = 0.05
  control[0][2] = 0.05
  control[2][1] = 0.2
  control[2][2] = 0.2
  const sample = Array.from({ length: 8 }, () => Array(12).fill(null))
  sample[0][0] = 0.15
  const vm = productVm({ row: { id: 55, mouse_strain: 'Trianni Tac', files: [] } })
  vm.elisaReads = [
    { file_id: 754, original_name: 'NBTR2-H-F-对照板.xlsx', absorbance: { matrix: control }, detect_target: '' },
    { file_id: 690, original_name: 'NBTR2-H-1.xlsx', absorbance: { matrix: sample }, detect_target: 'HumanNBTR2-his' },
    { file_id: 691, original_name: 'NBTR2-F-1.xlsx', absorbance: { matrix: sample }, detect_target: 'CynoNBTR2-his' },
  ]
  vm.elisa = []
  vm.syncAssayView()
  const human = vm.detectionPlates.find((plate) => plate.original_name === 'NBTR2-H-1.xlsx')
  const cyno = vm.detectionPlates.find((plate) => plate.original_name === 'NBTR2-F-1.xlsx')
  assert.equal(vm.judgedMask(human)[0][0], true)
  assert.equal(vm.judgedMask(cyno)[0][0], false)
  assert.equal(vm.summaryRows.find((row) => row.file === 'NBTR2-H-1.xlsx').positive, '1')
  assert.equal(vm.summaryRows.find((row) => row.file === 'NBTR2-F-1.xlsx').positive, '0')
  vm.row = { id: 59, mouse_strain: 'RABBIT', files: [] }
  cyno.detect_target = 'CynoNBTR2-his'
  assert.equal(vm.judgedMask(cyno)[0][0], true)
  cyno.detect_target = ''
  vm.row = { id: 59, mouse_strain: 'Trianni Tac', files: [] }
  assert.equal(vm.judgedMask(cyno)[0][0], true)
  assert.match(product.script.content, /controlNcThreshold\(control\?\.matrix, plate\?\.detect_target, this\.row\?\.mouse_strain\)/)
})

test('检测结果excel只在整屏交接时生成，列表两种视图都能下载', () => {
  assert.equal(columns.WORKBENCH_COLUMNS.some((column) => column.key === 'result_excel' && column.label === '检测结果excel'), true)
  assert.equal(columns.SHEET_COLUMNS.some((column) => column.key === 'result_excel' && column.label === '检测结果excel'), true)
  assert.match(list.template.content, /#result_excel/)
  assert.match(list.template.content, /#cell-result_excel/)
  assert.match(list.script.content, /downloadResultExcel/)
  assert.match(detail.script.content, /from_workbench:\s*true/)
  assert.match(detail.script.content, /concludeDetectionOrder\(target\.id,\s*true\)/)
  assert.doesNotMatch(list.script.content, /from_workbench/)
  assert.match(list.script.content, /concludeDetectionOrder\(target\.id\)/)
  assert.match(product.script.content, /file_kind !== 'result_xlsx'/)
  assert.doesNotMatch(product.template.content, /检测结果excel/)
})

test('产物详情读取和回写等待长过板多时的解密解析', () => {
  const source = readFileSync(new URL('../../../api/molecularDetection.ts', import.meta.url), 'utf8')
  assert.match(source, /const PRODUCT_TIMEOUT = 120_000/)
  assert.match(source, /fetchDetectionProduct\(id: number\) \{\r?\n  return requestClient\.post\(`\$\{BASE\}\/product`, \{ id \}, \{ timeout: PRODUCT_TIMEOUT, \.\.\.skipGlobalErrorHandler \}\)/)
  assert.match(source, /saveDetectionProduct[\s\S]*timeout: PRODUCT_TIMEOUT/)
  assert.match(source, /saveDetectionWellOverrides[\s\S]*timeout: PRODUCT_TIMEOUT/)
  assert.match(source, /saveDetectionWellTotal[\s\S]*timeout: PRODUCT_TIMEOUT/)
  assert.match(source, /saveDetectionDetectTarget[\s\S]*timeout: PRODUCT_TIMEOUT/)
})

test('测序附件搜索可按目录区分同名文件，筛选或删除后页码有效', () => {
  const component = optionsOf(files)
  const all = Array.from({ length: 201 }, (_, i) => ({
    original_name: 'read.seq', storage_path: '/upload/pkg/' + String(i).padStart(4, '0') + '.seq',
  }))
  const vm = {
    ...component.data(), ...component.methods, previewId: 9, preview: { files: all },
    paths: { 200: 'BatchB/read.seq' }, page: 3, $refs: { memberList: { scrollTop: 100 } },
  }
  for (const key of ['filteredFiles', 'pageCount', 'currentPage', 'pageFiles']) {
    Object.defineProperty(vm, key, { get: component.computed[key] })
  }
  assert.equal(vm.pageCount, 3)
  assert.equal(vm.pageFiles.length, 1)
  vm.search = 'batchb'
  assert.equal(vm.currentPage, 1)
  assert.equal(vm.pageFiles[0], all[200])
  assert.equal(vm.memberDirectory(all[200]), 'BatchB')
  vm.changePage(1)
  assert.equal(vm.$refs.memberList.scrollTop, 0)
  vm.search = 'missing'
  assert.equal(vm.pageFiles.length, 0)
  vm.search = ''
  vm.page = 3
  all.pop()
  assert.equal(vm.currentPage, 2)
})
