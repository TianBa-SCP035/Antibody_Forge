import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import headerMenu from '#/components/workbench/workbenchHeaderMenu.js'
import { displayTags } from '#/components/workbench/fieldSchema.js'
import { WORKBENCH_PRIORITY_DEFAULT } from '#/utils/serumProjectStatus'
import { detectionListSections } from '../../MolecularCell/detection/detectionColumns.js'
import { BUILD_PHAGE_NGS, orderEditorSections } from '../../MolecularCell/library/libraryColumns.js'
import { EDITOR_SECTIONS } from '../workbench/discoveryColumns.js'
import { phageColumns, phageColumnValues, phageDetailSections, phageDetailValue, phageDraft, phageFileDraft, phageHeaderColumns, phagePayload, phageRow, phageRows, removedFileIndices } from './phageColumns.ts'

test('噬菌体列表按顺序显示 26 列', () => {
  assert.deepEqual(phageColumns.map(column => column.label), [
    '来源', '噬菌体实验号', '实验类型', '目标', '靶点', '靶点类型', '项目等级', 'PM',
    '小鼠品系', '剖鼠日期', '负责人', '建库编号', '有效库容', '建库完成时间',
    '淘洗时间', '淘洗抗原', '淘洗投入产出',
    '检测阳性率', '检测质控', '单克隆测序质控', 'NGS送测淘洗轮数', 'NGS样品批次',
    'NGS样品浓度（ng/uL）', 'NGS交接日期', 'NGS质控结论', '项目运行状态',
  ])
})

test('详情按基本、小鼠、建库、淘洗分组，补充字段取当前噬菌体记录，不依赖工作台权限', () => {
  const sections = phageDetailSections(EDITOR_SECTIONS)
  assert.equal(sections[0].fields.find(field => field.key === 'project_code').label, '来源')
  assert.equal(EDITOR_SECTIONS[0].fields.find(field => field.key === 'project_code').label, '项目编号')
  assert.deepEqual(sections.map(section => section.title), ['基本信息', '小鼠信息', '建库信息', '淘洗信息'])
  for (const [index, title] of ['项目', '小鼠'].entries()) {
    const expected = EDITOR_SECTIONS.find(section => section.title === title).fields
    assert.deepEqual(sections[index].fields.filter(field => field.workbench).map(field => field.key),
      expected.map(field => field.key))
  }
  const local = phageDetailSections([])
  assert.deepEqual(local.map(section => section.fields.map(field => field.label)), [
    ['靶点类型'], ['剖鼠日期', '实验类型', '目标', '项目等级'], ['建库编号', '有效库容', '建库完成时间'],
    ['淘洗抗原', '淘洗时间', '淘洗投入产出', '检测阳性率', '检测质控', '项目运行状态'],
  ])
  assert.deepEqual(sections.map(section => section.fields.filter(field => !field.workbench)),
    local.map(section => section.fields))
  const row = phageRow({ files: { detection_qc: ['报告.pdf', '附件.zip'] } })
  assert.equal(phageDetailValue(row, 'detection_qc'), '报告.pdf、附件.zip')
  assert.equal(phageDetailValue({ target_name: '测试靶点' }, 'target'), '测试靶点')
  assert.equal(phageDetailValue({ mouse_count: 0 }, 'mouse_count'), '0')
  assert.equal(phageDetailValue({ screening_methods: ['甲', '乙'] }, 'screening_methods'), '甲、乙')
  assert.equal(phageDetailValue({ target_codes: [] }, 'target_codes'), '—')
})

function phagePage(api = {}) {
  const filename = 'PhageList.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ filename, id: filename, source }).errors, [])
  assert.match(source, /column\.field === 'project_code' && row\.project_code"[^>]*@click\.stop="toggleDetail\(row\)"/)
  assert.match(source, /<WorkbenchDrawer\b[^>]*:row="detailRow"/)
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const options = scriptAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
  const section = name => {
    const node = options.find(item => item.key.name === name).value
    return runInNewContext(`(${descriptor.script.content.slice(node.start, node.end)})`, { phageRows, ...api })
  }
  return section
}

test('无权限不请求工作台，快速切行不会展示上一条返回的工作台数据', async () => {
  const pending = new Map()
  const watch = phagePage({
    DISCOVERY_WORKBENCH_PAGE: 'discovery.page.workbench',
    hasAccessCode: user => user.allowed,
    fetchPhageWorkbench: id => new Promise(resolve => pending.set(id, resolve)),
  })('watch').detailRow
  const vm = { userStore: { userInfo: { allowed: false } } }
  let cleanup
  const open = id => {
    cleanup?.()
    return watch.call(vm, id ? { id } : null, null, fn => { cleanup = fn })
  }
  await open(1)
  assert.equal(pending.size, 0)
  assert.match(vm.detailMessage, /权限/)
  vm.userStore.userInfo.allowed = true
  const first = open(1)
  const second = open(2)
  pending.get(2)({ item: { pm: '第二条' } })
  await second
  pending.get(1)({ item: { pm: '第一条' } })
  await first
  assert.equal(vm.workbenchData.pm, '第二条')
  await open(null)
  assert.equal(vm.workbenchData, null)
})

test('只读用户也可通过操作列详情与来源编号切换同一抽屉', () => {
  const { descriptor } = parse(readFileSync(new URL('PhageList.vue', import.meta.url), 'utf8'))
  const actions = descriptor.template.content.match(/<ElTableColumn[^>]*label="操作"[\s\S]*?<\/ElTableColumn>/)[0]
  const detail = actions.slice(0, actions.indexOf('</ElButton>'))
  assert.doesNotMatch(detail, /v-if=|:disabled=/)
  assert.match(detail, /@click\.stop="toggleDetail\(row\)"[^>]*>\s*详情\s*$/)
  const vm = { ...phagePage()('methods'), detailId: null }
  const row = { id: 4, project_code: '' }
  vm.toggleDetail(row)
  assert.equal(vm.detailId, row.id)
  vm.toggleDetail(row)
  assert.equal(vm.detailId, null)
})

test('点击来源按记录 ID 打开抽屉，跟随当前页排序、编辑和筛选', () => {
  const section = phagePage()
  const vm = {
    ...section('methods'), detailId: null, listQuery: { page: 1, limit: 2 },
    records: [{ id: 1, project_code: 'P1' }, { id: 2, project_code: 'P1' }, { id: 3, project_code: 'P2' }],
    buildQuery() { return this.listQuery },
  }
  const { detailIndex, detailRow } = section('computed')
  Object.defineProperties(vm, { detailIndex: { get: detailIndex }, detailRow: { get: detailRow } })
  vm.getList()
  vm.toggleDetail(vm.rows[0])
  assert.equal(vm.detailRow.id, 1)
  vm.shiftDetail(1)
  assert.equal(vm.detailRow.id, 2)
  vm.shiftDetail(1)
  assert.equal(vm.detailRow.id, 2)
  vm.toggleDetail(vm.rows[1])
  assert.equal(vm.detailRow, null)
  vm.toggleDetail(vm.rows[0])
  vm.records[0] = { id: 1, project_code: 'P3' }
  Object.assign(vm.listQuery, { sort_field: 'project_code', sort_dir: 'desc' })
  vm.getList()
  assert.equal(vm.detailRow.project_code, 'P3')
  vm.shiftDetail(1)
  assert.equal(vm.detailRow.id, 3)
  vm.listQuery.field_filters = [{ field: 'project_code', values: ['P1'] }]
  vm.getList()
  assert.equal(vm.detailId, null)
  assert.equal(vm.detailRow, null)
})

test('首次进入列表和候选均为空，每次新增均为独立的 26 项空表单', () => {
  assert.deepEqual(phageRows([], {}), [])
  assert.deepEqual(phageColumnValues([], { field: 'project_status' }).items, [])
  const draft = phageDraft()
  assert.equal(Object.keys(draft).length, 26)
  assert.ok(Object.values(draft).every(value => value === ''))
  for (const { field } of phageColumns) draft[field] = ` ${field} `
  const record = phageDraft({ ...draft, id: 42, screening_methods: ['其他'] })
  assert.deepEqual(Object.values(record), phageColumns.map(column => column.field))
  draft.project_code = '修改草稿'
  assert.equal(record.project_code, 'project_code')
  assert.equal(phageDraft().project_code, '')
})

test('项目运行状态使用固定的五个单选项，可回填和清空', () => {
  const { descriptor } = parse(readFileSync(new URL('PhageCreateDialog.vue', import.meta.url), 'utf8'))
  const select = descriptor.template.content.match(/<ElSelect\b[\s\S]*?<\/ElSelect>/)?.[0]
  assert.match(select, /v-else-if="column\.options"[\s\S]*v-model="draft\[column\.field\]"[\s\S]*clearable/)
  assert.doesNotMatch(select, /allow-create|multiple/)
  const status = phageColumns.find(column => column.field === 'project_status')
  assert.deepEqual(status.options, ['未开始', '进行中', '项目结题-送测单克隆', '项目结题-送测NGS', '项目结题'])
  for (const value of [...status.options, '']) {
    assert.equal(phagePayload(phageDraft({ project_status: value })).project_status, value)
  }
})

test('操作列不使用文本省略号，交接弹窗保留三个入口', () => {
  const { descriptor } = parse(readFileSync(new URL('PhageList.vue', import.meta.url), 'utf8'))
  const actions = descriptor.template.content.match(/<ElTableColumn[^>]*label="操作"[\s\S]*?<\/ElTableColumn>/)?.[0]
  assert.match(actions, /:show-overflow-tooltip="false"/)
  assert.match(actions, /class="phage-actions"[\s\S]*编辑[\s\S]*记录展开[\s\S]*v-if="canHandoff"[\s\S]*交接/)
  assert.match(actions, /v-if="canDelete"[^>]*@click\.stop="deleteRecord\(row\)"[^>]*>\s*删除/)
  const dialog = descriptor.template.content.match(/<ElDialog[\s\S]*?<\/ElDialog>/)[0]
  assert.match(dialog, /:disabled="handoffRecord.display_handoff_status === 'expanded'"\s+@click="openDisplayHandoff"\s*>噬菌体展示</)
  assert.match(dialog, /:disabled="!canHandoffLater" @click="openNgsHandoff">噬菌体NGS</)
  assert.match(dialog, /:disabled="!canHandoffLater" @click="openDetectionHandoff">检测与合成</)
  assert.match(dialog, /@closed="onHandoffClosed"/)
  const preview = descriptor.template.content.match(/<ElDialog[^>]*title="交接至噬菌体展示"[\s\S]*?<\/ElDialog>/)[0]
  assert.match(preview, /v-for="\[label, value\] in displayPreview"/)
  assert.match(preview, /@click="displayVisible = false">取消</)
  assert.match(preview, /:loading="handingOff" @click="handoffDisplay">确定</)
  assert.match(preview, /@closed="displayRecord = null"/)
  assert.match(descriptor.styles.map(style => style.content).join(''), /\.phage-actions\s*\{[^}]*flex-wrap:\s*wrap/)
})

test('删除须授权和确认，失败不移除，成功后关闭当前详情并回退空页', async () => {
  const calls = []
  let confirmed = false
  const section = phagePage({
    PHAGE_PAGE: 'page', PHAGE_DELETE: 'delete',
    hasAccessCode: (user, code) => user.includes(code),
    ElMessageBox: { confirm: async () => {
      if (!confirmed) throw new Error('cancel')
      return 'confirm'
    } },
    deletePhageRecord: async (id, revision) => {
      calls.push([id, revision])
      if (calls.length === 1) throw new Error('conflict')
    },
    ElMessage: { success() {} },
  })
  const row = { id: 2, project_code: 'P1', revision: 'v2' }
  const vm = {
    ...section('methods'), deletingId: null, userStore: { userInfo: ['page'] },
    records: [{ id: 1, project_code: 'P1' }, row], detailId: 2,
    listQuery: { page: 2, limit: 1 }, buildQuery() { return this.listQuery },
  }
  const { canDelete, detailIndex, detailRow } = section('computed')
  Object.defineProperties(vm, { canDelete: { get: canDelete }, detailIndex: { get: detailIndex }, detailRow: { get: detailRow } })
  vm.getList()
  assert.equal(vm.canDelete, false)
  vm.userStore.userInfo.push('delete')
  await vm.deleteRecord(row)
  assert.equal(calls.length, 0)
  confirmed = true
  await vm.deleteRecord(row)
  assert.equal(vm.detailRow, row)
  assert.equal(vm.total, 2)
  await Promise.all([vm.deleteRecord(row), vm.deleteRecord(row)])
  assert.deepEqual(calls, [[2, 'v2'], [2, 'v2']])
  assert.equal(vm.total, 1)
  assert.equal(vm.listQuery.page, 1)
  assert.equal(vm.detailId, null)
  assert.equal(vm.rows[0].id, 1)
})

test('展示交接先预览当前行八项数据，取消不提交，重开不串行', async () => {
  const calls = []
  const section = phagePage({ handoffPhageDisplay: (...args) => calls.push(args) })
  const vm = {
    ...section('methods'), canHandoff: true, displayVisible: false,
    handoffRecord: {
      id: 2, revision: 'v2', project_code: 'P2', target_name: '甲', target_type: '类型甲', pm: '乙',
      mouse_strain: '品系甲', harvest_date: '2026-12-17', experiment_type: '抗体发现', objective: '目标甲',
    },
  }
  const { displayPreview } = section('computed')
  vm.openDisplayHandoff()
  assert.equal(vm.handoffRecord, null)
  assert.equal(vm.displayVisible, false)
  vm.onHandoffClosed()
  assert.equal(vm.displayVisible, true)
  assert.deepEqual(structuredClone(displayPreview.call(vm)), [
    ['项目编号', 'P2'], ['靶点', '甲'], ['靶点类型', '类型甲'], ['PM', '乙'],
    ['小鼠品系', '品系甲'], ['上机日期', '2026-12-17'], ['实验类型', '抗体发现'], ['实验目标', '目标甲'],
  ])
  vm.displayVisible = false
  await vm.handoffDisplay()
  vm.displayRecord = null
  vm.handoffRecord = { id: 3, project_code: 'P3', display_handoff_status: 'done' }
  vm.openDisplayHandoff()
  vm.onHandoffClosed()
  assert.equal(displayPreview.call(vm)[0][1], 'P3')
  assert.equal(displayPreview.call(vm)[1][1], undefined)
  assert.equal(calls.length, 0)
})

test('仅展示交接成功或展开记录可点后续入口，连点、失败和展开记录不重复建单', async () => {
  const calls = []
  const pending = Promise.withResolvers()
  const messages = []
  const section = phagePage({
    PHAGE_PAGE: 'page', PHAGE_HANDOFF: 'handoff', phageRow,
    hasAccessCode: (user, code) => user.includes(code),
    handoffPhageDisplay: (id, revision) => {
      calls.push([id, revision])
      return pending.promise
    },
    ElMessage: { success: msg => messages.push(msg), info: msg => messages.push(msg) },
  })
  const row = { id: 1, revision: 'before', display_handoff_status: 'pending', files: {} }
  const vm = {
    ...section('methods'), records: [row], handoffRecord: row, userStore: { userInfo: ['page'] }, getList() {},
  }
  const { canHandoff, canHandoffLater } = section('computed')
  Object.defineProperties(vm, { canHandoff: { get: canHandoff }, canHandoffLater: { get: canHandoffLater } })
  vm.openDisplayHandoff()
  assert.equal(vm.handoffRecord, row)
  await vm.handoffDisplay()
  assert.equal(calls.length, 0)
  vm.userStore.userInfo.push('handoff')
  assert.equal(vm.canHandoffLater, false)
  vm.openNgsHandoff()
  vm.openDetectionHandoff()
  assert.equal(vm.detectionRecord, undefined)
  assert.equal(vm.handoffRecord, row)
  assert.equal(vm.ngsRecord, undefined)
  vm.openDisplayHandoff()
  vm.onHandoffClosed()
  assert.equal(calls.length, 0)
  const saving = vm.handoffDisplay()
  await vm.handoffDisplay()
  assert.deepEqual(calls, [[1, 'before']])
  assert.equal(vm.canHandoffLater, false)
  pending.resolve({ created: true, library_order_id: 'O1', record: { ...row, revision: 'after', display_handoff_status: 'done' } })
  await saving
  assert.equal(vm.displayVisible, false)
  vm.displayRecord = null
  vm.handoffRecord = vm.records[0]
  assert.equal(vm.canHandoffLater, true)
  assert.equal(vm.records[0].revision, 'after')
  assert.match(messages[0], /新增.*O1/)
  vm.openNgsHandoff()
  assert.equal(vm.handoffRecord, null)
  assert.equal(vm.ngsRecord.revision, 'after')
  vm.onHandoffClosed()
  assert.equal(vm.ngsVisible, true)
  assert.equal(vm.detectionVisible, false)
  vm.ngsRecord = null
  vm.handoffRecord = vm.records[0]
  vm.openDetectionHandoff()
  assert.equal(vm.handoffRecord, null)
  assert.equal(vm.detectionVisible, false)
  vm.onHandoffClosed()
  assert.equal(vm.ngsVisible, false)
  assert.equal(vm.detectionVisible, true)
  assert.equal(vm.detectionRecord.revision, 'after')
  vm.detectionRecord = null
  vm.handoffRecord = { ...row, display_handoff_status: 'expanded' }
  vm.openDisplayHandoff()
  assert.equal(vm.displayRecord, null)
  await vm.handoffDisplay()
  assert.equal(vm.canHandoffLater, true)
  vm.openDetectionHandoff()
  assert.equal(vm.detectionRecord.display_handoff_status, 'expanded')
  vm.handoffRecord = vm.detectionRecord
  vm.detectionRecord = null
  vm.openNgsHandoff()
  assert.equal(vm.handoffRecord, null)
  assert.equal(vm.ngsRecord.display_handoff_status, 'expanded')
  assert.equal(calls.length, 1)
  vm.handoffRecord = row
  vm.ngsRecord = null
  vm.openDisplayHandoff()
  vm.onHandoffClosed()
  const fail = phagePage({ handoffPhageDisplay: async () => { calls.push('failed'); throw new Error('failed') } })('methods')
  await fail.handoffDisplay.call(vm)
  assert.equal(calls[1], 'failed')
  assert.equal(vm.displayVisible, true)
  assert.equal(vm.displayRecord, row)
  assert.equal(vm.canHandoffLater, false)
  assert.equal(vm.handingOff, false)
})

test('噬菌体NGS按样品表单预填、缺项不提交、双击只交接一次，重开不串行', async () => {
  const filename = 'PhageNgsDialog.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  assert.deepEqual(compileTemplate({ filename, id: filename, source: descriptor.template.content }).errors, [])
  compileScript(descriptor, { id: filename })
  const [section] = orderEditorSections(BUILD_PHAGE_NGS, {}, { sampleOnly: true })
  const calls = []
  const warnings = []
  const props = { record: phageRow({
    id: 3, revision: 'r3', ngs_date: '2026-12-17', project_code: 'P3', target_name: 'ROR2',
    pm: '甲', mouse_strain: 'RN', ngs_batch: 'A', ngs_concentration: '登记值', positive_rate: '已登记',
    files: { ngs_qc: ['质控.pdf'] },
  }) }
  const ctx = {
    props, section, displayTags, WORKBENCH_PRIORITY_DEFAULT,
    draft: {}, saving: { value: false }, visible: { value: true },
    ElMessage: { success() {}, warning: text => warnings.push(text) },
    handoffPhageNgs: async (...args) => calls.push(structuredClone(args)),
  }
  const script = descriptor.scriptSetup.content
  const form = runInNewContext(`${script.slice(script.indexOf('function openDialog'))}
    ;({ openDialog, setField, setTarget, submit })`, ctx)
  form.openDialog()
  assert.deepEqual(structuredClone(ctx.draft.value), {
    received_on: '2026-12-17', plasmid_handoff_person: '', source_project_code: 'P3', mouse_strain: 'RN',
    target_name: 'ROR2', target_codes: [], study_type: '', pm: '甲', priority: '正常', sample_batch: 'A',
    sample_concentration: '登记值', positive_rate: '已登记', sample_qc: '',
  })
  await form.submit()
  assert.equal(calls.length, 0)
  assert.match(warnings[0], /质粒交接人、课题类型、质控结论/)
  Object.assign(ctx.draft.value, { plasmid_handoff_person: '乙', study_type: '公司内部研发', sample_qc: '已填写' })
  form.setField({ key: 'mouse_strain', type: 'tags' }, ['RN', 'RL'])
  form.setTarget({ name: '靶点乙', codes: ['T2'] })
  await Promise.all([form.submit(), form.submit()])
  assert.equal(calls.length, 1)
  assert.deepEqual(calls[0].slice(0, 2), [3, 'r3'])
  assert.equal(calls[0][2].mouse_strain, 'RN、RL')
  assert.deepEqual(calls[0][2].target_codes, ['T2'])
  assert.equal(props.record.target_name, 'ROR2')
  assert.equal(ctx.visible.value, false)
  props.record = { id: 4, files: {}, ngs_qc: '历史结论' }
  form.openDialog()
  assert.equal(ctx.draft.value.sample_qc, '历史结论')
  assert.equal(ctx.draft.value.plasmid_handoff_person, '')
  assert.equal(ctx.draft.value.target_name, '')
})

test('检测与合成预填当前行，测序文件仅取单克隆测序质控，失败保留手填值，重开清空', async () => {
  const filename = 'PhageDetectionDialog.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ filename, id: filename, source }).errors, [])
  compileScript(descriptor, { id: filename })
  assert.match(source, /in record.files.sequencing_qc/)
  assert.match(source, /emit\('download', record.id, 'sequencing_qc', index, name\)/)
  assert.doesNotMatch(source, /ngs_qc|detection_qc/)
  const props = { record: phageRow({
    id: 4, revision: 'v4', project_code: 'P4', target_name: '甲', pm: '乙', mouse_strain: 'RN',
    project_status: '已完成', files: { sequencing_qc: ['a.txt'], ngs_qc: ['other.zip'] },
  }) }
  const calls = []
  const ctx = {
    props, detectionListSections, draft: {}, saving: { value: false }, visible: { value: true },
    ElMessage: { success() {}, warning() {} },
    handoffPhageDetection: async (...args) => {
      calls.push(structuredClone(args))
      if (calls.length === 1) throw new Error('failed')
      return { detection_order_id: 'DET-1' }
    },
  }
  const script = descriptor.scriptSetup.content
  const form = runInNewContext(`${script.slice(script.indexOf('const fields ='))}
    ;({ openDialog, sections, submit })`, ctx)
  assert.deepEqual(structuredClone(form.sections.flatMap(s => s.fields.map(f => f.label))), [
    '检测单号', '转染单号', '项目编号', '靶点', '靶点编号', '转染类型', '上机日期', '状态', 'PM', '鼠型', '板号',
    '来源发现 ID', '种属', '合成亚型', '项目缩写', '送测日期', '合成日期', '备注', '序列分析人',
  ])
  form.openDialog()
  assert.deepEqual(structuredClone(ctx.draft.value), {
    project_code: 'P4', target_name: '甲', pm: '乙', mouse_strain: 'RN', source_status: '待检测',
  })
  Object.assign(ctx.draft.value, { target_name: ' ', remark: '手填' })
  await form.submit()
  assert.equal(calls.length, 0)
  ctx.draft.value.target_name = '丙'
  await form.submit()
  assert.equal(ctx.visible.value, true)
  assert.equal(ctx.draft.value.remark, '手填')
  await Promise.all([form.submit(), form.submit()])
  assert.equal(calls.length, 2)
  assert.deepEqual(calls[1], [4, 'v4', structuredClone(ctx.draft.value)])
  assert.equal(ctx.visible.value, false)
  assert.equal(props.record.target_name, '甲')
  props.record = { id: 5 }
  form.openDialog()
  assert.equal(ctx.draft.value.remark, undefined)
  assert.equal(ctx.draft.value.target_name, '')
})

test('记录展开回填独立草稿，取消后重开恢复原值，确定只触发新增', async () => {
  const original = phageRow({
    id: 8, revision: 'v1', project_code: 'P1', owner: '甲',
    files: { detection_qc: ['a.pdf', 'b.pdf'] },
  })
  const page = phagePage()('methods')
  page.openForm(original, true)
  assert.equal(page.expanding, true)
  const filename = 'PhageCreateDialog.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ filename, id: filename, source }).errors, [])
  assert.match(source, /@click="visible = false">取消/)
  assert.match(source, /expanding \? '确定' : '保存'/)
  const script = descriptor.scriptSetup.content
  const calls = []
  const ctx = {
    props: { record: page.editingRecord, expanding: page.expanding }, FormData,
    form: { value: { validate: async () => true, clearValidate() {} } },
    draft: {}, files: {}, visible: { value: true }, saving: { value: false },
    phageDraft, phageFileDraft, phagePayload, removedFileIndices,
    expandPhageRecord: async data => { calls.push(data); return { id: 9 } },
    emit: (event, item) => calls.push([event, item.id]),
  }
  const dialog = runInNewContext(`${stripTypeScriptTypes(script.slice(script.indexOf('function openDialog')))}
    ;({ openDialog, submit })`, ctx)
  dialog.openDialog()
  ctx.draft.value.owner = '取消草稿'
  ctx.files.value.detection_qc.pop()
  ctx.visible.value = false
  assert.equal(calls.length, 0)
  ctx.visible.value = true
  dialog.openDialog()
  assert.equal(ctx.draft.value.owner, '甲')
  assert.equal(ctx.files.value.detection_qc.length, 2)
  ctx.draft.value.owner = '乙'
  ctx.files.value.detection_qc.shift()
  await Promise.all([dialog.submit(), dialog.submit()])
  assert.equal(calls.length, 2)
  assert.equal(calls[0].get('record_id'), '8')
  assert.equal(calls[0].get('revision'), 'v1')
  assert.equal(JSON.parse(calls[0].get('payload')).owner, '乙')
  assert.deepEqual(JSON.parse(calls[0].get('removed')).detection_qc, [0])
  assert.deepEqual(calls[1], ['created', 9])
  assert.equal(ctx.visible.value, false)
  assert.equal(original.owner, '甲')
  assert.deepEqual(original.files.detection_qc, ['a.pdf', 'b.pdf'])
  page.openForm(original)
  assert.equal(page.expanding, false)
})

test('编辑独立回填字段和附件，移除同名文件时按原位置提交', () => {
  const row = phageRow({
    id: 10, revision: 'original', project_code: 'P1', library_completed_at: '2026-12-16 12:34:56',
    files: { ngs_qc: ['同名.zip', '同名.zip'] },
  })
  const draft = phageDraft(row)
  const files = phageFileDraft(row.files)
  assert.equal(draft.library_completed_at, row.library_completed_at)
  draft.project_code = 'P2'
  assert.equal(row.project_code, 'P1')
  assert.deepEqual(removedFileIndices(row.files.ngs_qc, files.ngs_qc), [])
  files.ngs_qc.shift()
  files.ngs_qc.push({ name: '新增.zip', uid: 1 })
  assert.deepEqual(removedFileIndices(row.files.ngs_qc, files.ngs_qc), [0])
  assert.deepEqual(row.files.ngs_qc, ['同名.zip', '同名.zip'])
  assert.deepEqual(phageFileDraft().ngs_qc, [])
  const payload = phagePayload(draft)
  assert.equal(payload.project_code, 'P2')
  assert.ok(!('id' in payload || 'revision' in payload || 'ngs_qc' in payload))
})

test('26 个表头与弹窗字段一一对应，包含三个查询条件', () => {
  assert.equal(Object.keys(phageHeaderColumns).length, 26)
  for (const { field, label } of phageColumns) {
    const column = phageHeaderColumns[field]
    assert.equal(column.label, label)
    assert.equal(Boolean(column.top), ['target_name', 'mouse_strain', 'project_status'].includes(field))
  }
  assert.equal(phageHeaderColumns.harvest_date.type, 'date')
  assert.equal(phageHeaderColumns.ngs_date.type, 'date')
  assert.equal(phageColumns.find(column => column.field === 'library_completed_at').datetime, true)
})

test('建库字段按原文本和秒级时间提交，支持表头筛选、排序及空值', () => {
  const item = phagePayload({
    library_code: ' 0001 ', effective_library_size: '待登记', library_completed_at: '2026-12-16 12:30:01',
  })
  assert.equal(item.library_code, '0001')
  assert.equal(item.effective_library_size, '待登记')
  assert.equal(item.library_completed_at, '2026-12-16 12:30:01')
  const earlier = phageDraft({ library_completed_at: '2026-12-16 12:30:00' })
  const empty = phageDraft()
  const rows = [empty, item, earlier]
  assert.deepEqual(phageRows(rows, { sort_field: 'library_completed_at', sort_dir: 'asc' }), [earlier, item, empty])
  for (const field of ['library_code', 'effective_library_size', 'library_completed_at']) {
    assert.deepEqual(phageRows(rows, { field_filters: [{ field, values: [item[field]] }] }), [item])
  }
})

const records = [
  phageDraft({ project_code: 'P10', target_name: 'ABCD', mouse_strain: '甲', project_status: '登记', pm: '一' }),
  phageDraft({ project_code: 'P2', target_name: 'abc', mouse_strain: '乙', project_status: '归档' }),
  phageDraft({ project_code: 'P3', target_name: 'XYZ', mouse_strain: '甲', project_status: '归档' }),
]

test('附件不以文本提交，文件名可筛选并保留原始下载顺序', () => {
  const data = phagePayload({ project_code: ' P1 ', detection_qc: 'abc', ngs_qc: 'xyz', sequencing_qc: '001' })
  assert.equal(Object.keys(data).length, 23)
  assert.equal(data.project_code, 'P1')
  assert.equal(data.sequencing_qc, undefined)
  assert.equal(data.detection_qc, undefined)
  assert.equal(data.ngs_qc, undefined)
  const files = { detection_qc: [], sequencing_qc: ['a.SPF', 'b.clc'], ngs_qc: ['b.zip', 'a.pdf'] }
  const row = phageRow({ id: 42, ...data, files })
  assert.equal(row.id, 42)
  assert.equal(row.detection_qc, '')
  assert.equal(row.sequencing_qc, 'a.SPF、b.clc')
  assert.equal(row.ngs_qc, 'b.zip、a.pdf')
  assert.deepEqual(row.files.ngs_qc, ['b.zip', 'a.pdf'])
  assert.deepEqual(phageRows([row], { field_filters: [
    { field: 'sequencing_qc', condition: { op: 'contains', value: '.spf' } },
    { field: 'ngs_qc', condition: { op: 'contains', value: '.pdf' } },
  ] }), [row])
})

test('查询区固定展示表单的五个项目运行状态，支持搜索，品系仍按记录取值', () => {
  const { quickFilters } = phagePage({ phageColumns })('computed')
  const { loadValues } = quickFilters.call({
    quickFilterBind: { fields: [], loadValues: key => phageColumnValues(records, { field: key }) },
  })
  const values = (key, keyword) => Array.from(loadValues(key, { keyword }).items, item => item.value)
  assert.deepEqual(values('project_status'), phageColumns.find(column => column.field === 'project_status').options)
  assert.deepEqual(values('project_status', 'ngs'), ['项目结题-送测NGS'])
  assert.deepEqual(values('project_status', '归档'), [])
  assert.deepEqual(values('mouse_strain'), ['甲', '乙'])
})

test('靶点、品系和项目运行状态支持组合、清空和候选计数', () => {
  const vm = {
    ...headerMenu.data(),
    ...headerMenu.methods,
    headerMenuColumns: phageHeaderColumns,
    listQuery: { page: 1, limit: 20, target_name: '  abc  ', mouse_strain: '', project_status: '' },
  }
  const results = () => phageRows(records, vm.buildHeaderQuery()).map(row => row.project_code)
  assert.deepEqual(results(), ['P10', 'P2'])
  vm.changeQuickFilter('mouse_strain', ['甲', '乙'])
  vm.changeQuickFilter('project_status', '归档')
  assert.deepEqual(results(), ['P2'])
  const options = phageColumnValues(records, { ...vm.buildHeaderQuery(), field: 'project_status' })
  assert.deepEqual(options.items.map(item => item.value).sort(), ['归档', '登记'])
  vm.changeQuickFilter('mouse_strain', '甲')
  assert.deepEqual(results(), [])
  vm.headerClearTop('target_name')
  assert.deepEqual(results(), ['P3'])
  vm.headerClearTop('mouse_strain')
  assert.deepEqual(results(), ['P2', 'P3'])
  vm.headerClearTop('project_status')
  assert.deepEqual(results(), ['P10', 'P2', 'P3'])
  assert.deepEqual(phageColumnValues(records, { field: 'project_status', value_keyword: '档' }).items,
    [{ value: '归档', count: 2 }])
})

test('本地表头排序不改变录入顺序，可筛选空白和排除指定值', () => {
  const sorted = phageRows(records, { sort_field: 'project_code', sort_dir: 'asc' })
  assert.deepEqual(sorted.map(row => row.project_code), ['P2', 'P3', 'P10'])
  assert.equal(records[0].project_code, 'P10')
  const filtered = phageRows(records, { field_filters: [
    { field: 'pm', condition: { op: 'blank' } },
    { field: 'project_code', exclude: ['P3'] },
  ] })
  assert.deepEqual(filtered, [records[1]])
})
