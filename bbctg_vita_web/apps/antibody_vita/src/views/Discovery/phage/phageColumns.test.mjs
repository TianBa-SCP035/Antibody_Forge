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
import {
  experimentColumns, experimentEditGroups, hasExperiment, libraryColumns, listColumns, phageCodeAlertTitle, phageCodeConflict, phageColumns, phageColumnValues, phageDetailSections, phageDetailValue,
  phageDraft, phageFileDraft, phageGroups, phageHandoffFields, phageHandoffOptions, phageHeaderColumns, phageListRows, phagePayload, phageQuickFilterDefaults, phageRow, phageRows,
  phageStatusStats, phageStatusView, removedFileIndices, sourceColumns, splitProjectStatus,
} from './phageColumns.ts'

function asTables(rows, extras = [], handoffs = {}) {
  const sources = []
  const libraries = []
  const experiments = []
  const sourceByKey = new Map()
  let librarySeq = 1
  const sourceOf = row => {
    const key = row.project_code
      ? JSON.stringify(sourceColumns.map(({ field }) => row[field] ?? ''))
      : `row:${row.id}`
    let source = sourceByKey.get(key)
    if (!source) {
      source = {
        id: row.id, revision: row.revision ?? `s${row.id}`, display_handoff_status: row.display_handoff_status ?? 'pending',
        project_code: row.project_code ?? '', target_name: row.target_name ?? '', target_type: row.target_type ?? '',
        pm: row.pm ?? '', mouse_strain: row.mouse_strain ?? '', harvest_date: row.harvest_date ?? '',
      }
      sources.push(source)
      sourceByKey.set(key, source)
    }
    return source
  }
  const libraryOf = (source, row) => {
    const code = String(row.library_code ?? '').trim()
    const size = String(row.effective_library_size ?? '')
    const done = String(row.library_completed_at ?? '')
    if (!code && !size && !done) return null
    let library = libraries.find(item => item.source_id === source.id && (code ? item.library_code === code : item._row === row.id))
    if (!library) {
      library = {
        id: librarySeq++, source_id: source.id, revision: `l${row.id}`, _row: row.id,
        library_code: code, effective_library_size: size, library_completed_at: done,
      }
      libraries.push(library)
    } else {
      library.effective_library_size = library.effective_library_size || size
      library.library_completed_at = library.library_completed_at || done
    }
    return library
  }
  for (const row of rows) {
    const source = sourceOf(row)
    const library = libraryOf(source, row)
    if (hasExperiment(row) || row.files) {
      experiments.push({ ...row, source_id: source.id, library_id: library?.id ?? null, files: row.files ?? {} })
    }
  }
  for (const extra of extras) {
    const source = sources.find(item => item.id === extra.source_id) ?? sources[0]
    if (!source) continue
    libraries.push({
      id: extra.id ?? librarySeq++, source_id: source.id, revision: extra.revision ?? `l${extra.id ?? librarySeq}`,
      library_code: extra.library_code || '', effective_library_size: extra.effective_library_size || '',
      library_completed_at: extra.library_completed_at || '',
    })
  }
  for (const [rowId, details] of Object.entries(handoffs)) {
    const row = rows.find(item => String(item.id) === String(rowId))
    const source = row ? sourceOf(row) : sources[0]
    if (!source) continue
    for (const detail of details) {
      const existing = libraries.find(item => item.source_id === source.id && item.library_code && item.library_code === detail.library_code)
      if (existing) {
        existing.library_code = detail.library_code || existing.library_code
        existing.effective_library_size = detail.effective_library_size || existing.effective_library_size
        existing.library_completed_at = detail.library_completed_at || existing.library_completed_at
        existing.revision = detail.revision ?? existing.revision
      } else {
        libraries.push({
          id: detail.id, source_id: source.id, revision: detail.revision ?? `h${detail.id}`,
          library_code: detail.library_code || '', effective_library_size: detail.effective_library_size || '',
          library_completed_at: detail.library_completed_at || '',
        })
      }
    }
  }
  return { sources, libraries, records: experiments }
}

function grouped(rows, extras, handoffs) {
  const data = asTables(rows, extras, handoffs)
  return phageGroups(data.sources, data.libraries, data.records)
}

test('噬菌体表单保留产生数据字段，列表按来源、建库、实验分层展示', () => {
  assert.deepEqual(phageColumns.map(column => column.label), [
    '来源', '噬菌体实验号', '实验类型', '目标', '靶点', '靶点类型', '项目等级', 'PM',
    '小鼠品系', '剖鼠日期', '负责人', '建库编号', '有效库容', '建库完成时间',
    '淘洗时间', '淘洗抗原', '淘洗投入产出',
    '检测阳性率', '检测质控', '质控', '送测样品名称', '送测日期', '备注', 'NGS样品批次',
    'NGS样品浓度（ng/ul）', '交接日期', '项目运行状态',
  ])
  assert.deepEqual(sourceColumns.map(c => c.label), ['来源', '靶点', '靶点类型', 'PM', '小鼠品系', '剖鼠日期'])
  assert.deepEqual(listColumns.map(c => c.label), [
    '项目编号', '靶点', '靶点类型', 'PM', '小鼠品系', '剖鼠日期',
    '建库编号', '有效库容', '建库完成时间',
    '噬菌体实验号', '实验类型', '目标', '项目等级', '负责人', '淘洗时间', '淘洗抗原', '淘洗投入产出',
    '检测阳性率', '检测质控', '项目运行状态', '质控', '备注',
    'NGS样品批次', 'NGS样品浓度（ng/ul）', '交接日期', '送测样品名称', '送测日期',
  ])
  assert.equal(phageHeaderColumns.project_code.label, '项目编号')
  assert.deepEqual(libraryColumns.map(c => c.label), ['建库编号', '有效库容', '建库完成时间'])
  assert.deepEqual(experimentColumns.map(c => c.label), [
    '噬菌体实验号', '实验类型', '目标', '项目等级', '负责人', '淘洗时间', '淘洗抗原', '淘洗投入产出',
    '检测阳性率', '检测质控', '质控', '送测样品名称', '送测日期', '备注', 'NGS样品批次',
    'NGS样品浓度（ng/ul）', '交接日期', '项目运行状态',
  ])
})

test('表头只展示列名，文件格式提示保留在上传表单', () => {
  const list = parse(readFileSync(new URL('PhageList.vue', import.meta.url), 'utf8')).descriptor.template.content
  const header = list.match(/<template #header>([\s\S]*?)<\/template>/)[1]
  assert.match(header, /:label="column.label"/)
  assert.doesNotMatch(header, /column\.hint|ElTooltip|InfoFilled/)
  assert.deepEqual(phageColumns.filter(column => column.hint).map(column => column.field),
    ['detection_qc', 'sequencing_qc'])
  const dialog = readFileSync(new URL('PhageEditDialog.vue', import.meta.url), 'utf8')
  assert.match(dialog, /el-upload__tip">\{\{ column\.hint \}\}/)
})

test('详情按基本、小鼠、建库、淘洗分组，补充字段取当前噬菌体记录，不依赖工作台权限', () => {
  const [group] = grouped([{ id: 1, project_code: 'P1', library_code: 'L1', panning_antigen: '甲' }])
  assert.equal(group.phage_code, '')
  assert.equal(grouped([{ id: 2, project_code: 'P2', phage_code: 'EXP-2' }])[0].phage_code, 'EXP-2')
  const [detail] = phageListRows(group)
  const sections = phageDetailSections(EDITOR_SECTIONS, detail)
  assert.equal(sections[0].fields.find(field => field.key === 'project_code').label, '来源')
  assert.equal(EDITOR_SECTIONS[0].fields.find(field => field.key === 'project_code').label, '项目编号')
  assert.deepEqual(sections.map(section => section.title), ['基本信息', '小鼠信息', '筛选信息', '日程信息', '建库信息', '淘洗信息'])
  for (const [index, title] of ['项目', '小鼠', '筛选', '日程'].entries()) {
    const expected = EDITOR_SECTIONS.find(section => section.title === title).fields
    assert.deepEqual(sections[index].fields.filter(field => field.workbench).map(field => field.key),
      expected.map(field => field.key))
  }
  const local = phageDetailSections([], detail)
  assert.deepEqual(local.map(section => section.fields.map(field => field.label)), [
    ['靶点类型'], ['剖鼠日期', '实验类型', '目标', '项目等级'], ['建库编号', '有效库容', '建库完成时间'],
    ['噬菌体实验号', '淘洗抗原', '淘洗时间', '淘洗投入产出', '检测阳性率', '检测质控', '项目运行状态'],
  ])
  assert.deepEqual(sections.filter(section => !['筛选信息', '日程信息'].includes(section.title))
    .map(section => section.fields.filter(field => !field.workbench)),
    local.map(section => section.fields))
  const row = phageRow({ files: { detection_qc: ['报告.pdf', '附件.zip'] } })
  assert.equal(phageDetailValue(row, 'detection_qc'), '报告.pdf、附件.zip')
  assert.equal(phageDetailValue({ target_name: '测试靶点' }, 'target'), '测试靶点')
  assert.equal(phageDetailValue({ mouse_count: 0 }, 'mouse_count'), '0')
  assert.equal(phageDetailValue({ screening_methods: ['甲', '乙'] }, 'screening_methods'), '甲、乙')
  assert.equal(phageDetailValue({ target_codes: [] }, 'target_codes'), '—')
})

test('详情只显示当前行的建库和淘洗，缺建库或淘洗时不借用同来源的其他记录', () => {
  const [group] = grouped([
    phageRow({ id: 1, project_code: 'P1', library_code: 'L1', phage_code: 'A', panning_antigen: '甲',
      files: { detection_qc: ['甲.pdf'] } }),
    { id: 2, project_code: 'P1', library_code: 'L2', phage_code: 'A', panning_antigen: '乙' },
    phageRow({ id: 3, project_code: 'P1', library_code: 'L1', phage_code: 'A', panning_antigen: '丙',
      files: { detection_qc: ['丙.pdf', '附件.zip'] } }),
    { id: 4, project_code: 'P1', phage_code: 'A', panning_antigen: '丁' },
    { id: 5, project_code: 'P1' },
  ], [], { 1: [
    { id: 7, library_code: 'L1', effective_library_size: '交接值', library_completed_at: '2026-12-21' },
    { id: 8, library_code: 'L3', effective_library_size: '', library_completed_at: '' },
  ] })
  const [first, second, otherLibrary, emptyLibrary, unassigned] = phageListRows(group)
  const details = row => phageDetailSections([], row).slice(2)
  assert.deepEqual(details(second).map(section => section.title), ['建库信息', '淘洗信息 · A'])
  assert.equal(details(second)[0].data.effective_library_size, '交接值')
  assert.deepEqual(
    [first, second, otherLibrary].map(row => details(row).map((section, index) => (
      section.data[index ? 'panning_antigen' : 'library_code']
    ))),
    [['L1', '甲'], ['L1', '丙'], ['L2', '乙']],
  )
  assert.deepEqual([first, second].map(row => phageDetailValue(details(row)[1].data, 'detection_qc')), ['甲.pdf', '丙.pdf、附件.zip'])
  assert.deepEqual(details(emptyLibrary).map(section => [section.title, section.data.library_code, section.emptyPanning]), [
    ['建库信息', 'L3', true],
  ])
  assert.deepEqual(details(unassigned).map(section => [section.title, section.data.panning_antigen]), [
    ['未关联建库的淘洗信息 · A', '丁'],
  ])
  const { sources } = asTables([{ id: 9, project_code: 'P9' }])
  const [sourceOnly] = phageListRows(phageGroups(sources, [], [], { 9: { library_code: '未交接预览' } })[0])
  assert.deepEqual(details(sourceOnly), [])
})

function phagePage(api = {}) {
  const filename = 'PhageList.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ filename, id: filename, source }).errors, [])
  assert.match(source, /row\.values\[column.field\]"[^>]*@click\.stop="toggleDetail\(row\)"/)
  assert.doesNotMatch(source, /v-for="column in sourceColumns"/)
  assert.match(source, /<WorkbenchDrawer\b[^>]*:row="detailRow"/)
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const options = scriptAst.find(node => node.type === 'ExportDefaultDeclaration').declaration.properties
  const section = name => {
    const node = options.find(item => item.key.name === name).value
    return runInNewContext(`(${descriptor.script.content.slice(node.start, node.end)})`, {
      phageRows, phageGroups, phageListRows, phageHandoffFields, phageStatusStats, phageStatusView, libraryColumns, phageColumnValues, phageDetailSections, EDITOR_SECTIONS, sourceColumns, ...api,
    })
  }
  return section
}

test('主表横向展示实际数据，操作列只保留详情、编辑、交接', () => {
  const { descriptor } = parse(readFileSync(new URL('PhageList.vue', import.meta.url), 'utf8'))
  const template = descriptor.template.content
  const main = template.match(/<WorkbenchTableCard[\s\S]*?<\/WorkbenchTableCard>/)[0]
  assert.match(main, /:data="tableRows"[\s\S]*v-for="column in listColumns"/)
  assert.match(main, /download\(row.experiment.id, column.field, index, name\)/)
  const actions = main.match(/<ElTableColumn[^>]*label="操作"[\s\S]*?<\/ElTableColumn>/)[0]
  assert.deepEqual([...actions.matchAll(/<ElButton\b[^>]*>\s*([^<]+?)\s*<\/ElButton>/g)].map(([, label]) => label), ['详情', '编辑', '交接'])
  assert.doesNotMatch(actions, /ElDropdown|openGroup/)
  assert.doesNotMatch(template, /activeGroup|experimentView|libraryDrafts|experimentDrafts/)
  const methods = phagePage()('methods')
  for (const name of ['openGroup', 'saveLibraryDrafts', 'saveExperiment', 'relocateExperiment', 'confirmExperimentHandoff', 'confirmExperimentDelete', 'confirmSourceDelete']) {
    assert.equal(methods[name], undefined)
  }
  assert.doesNotMatch(main, /记录展开|type="expand"|expand-row-keys|openForm\(row, true\)/)
  assert.deepEqual(experimentEditGroups().map(group => [group.label, group.columns.map(column => column.label)]), [
    ['基础数据', [
      '噬菌体实验号', '实验类型', '目标', '项目等级', '负责人', '淘洗时间', '淘洗抗原', '淘洗投入产出',
      '检测阳性率', '检测质控', '质控', '备注', '项目运行状态',
    ]],
    ['NGS', ['NGS样品批次', 'NGS样品浓度（ng/ul）', '交接日期']],
    ['送测', ['送测样品名称', '送测日期']],
  ])
})

function editDialog(group, api = {}) {
  const filename = 'PhageEditDialog.vue'
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const script = compileScript(descriptor, { id: filename })
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({
    filename, id: filename, source, compilerOptions: { bindingMetadata: script.bindings, expressionPlugins: ['typescript'] },
  }).errors, [])
  const header = source.match(/<header>[\s\S]*?<\/header>/)[0]
  assert.match(header, /文库构建数据[\s\S]*libraryColumns/)
  assert.doesNotMatch(header.match(/<template v-if="section.build">[\s\S]*?<\/template>/)[0], /ElButton|@click|v-model/)
  const heading = source.match(/<div class="row-heading">[\s\S]*?<\/div>/)[0]
  assert.match(heading, /噬菌体产生数据[\s\S]*j === section.rows.length - 1[\s\S]*:icon="Plus"[\s\S]*@click="addRow\(section\)"/)
  assert.match(source, /v-model:file-list="row.files\[column.field\]"/)
  const ctx = {
    FormData, experimentColumns, experimentEditGroups, hasExperiment, sourceColumns, phageCodeAlertTitle, phageCodeConflict, phageDraft, phageFileDraft, removedFileIndices,
    ref: value => ({ value }), nextTick: async () => {}, ElMessage: { success() {}, warning() {} },
    ElMessageBox: { alert: async () => {} },
    props: { group, canCreate: true, upload: { extensions: { detection_qc: ['.pdf'] }, max_bytes: 100 } },
    ...api,
  }
  const setup = descriptor.scriptSetup.content
  return runInNewContext(`${stripTypeScriptTypes(setup.slice(setup.indexOf('const visible =')))}
    ;({ sections: sections.value, visible, addRow, submit })`, ctx)
}

test('编辑打开完整来源，追加行只属于所选文库，保存后条数和抽屉同步', async () => {
  const main = readFileSync(new URL('PhageList.vue', import.meta.url), 'utf8')
  assert.match(main, /@click\.stop="editGroup\(row\.source\)"/)
  assert.match(main, /@click="editGroup\(detailRow\)"/)
  assert.doesNotMatch(main, /openForm\(row\)/)
  const page = phagePage({ phageRow })
  const vm = {
    ...page('methods'), canEdit: true, upload: {}, closeHeaderMenu() {}, buildQuery() { return this.listQuery },
    listQuery: { page: 1, limit: 20, field_filters: [{ field: 'project_status', values: ['进行中'] }] },
    ...asTables([
      { id: 5, revision: 'v5', project_code: 'P1', target_name: '甲', library_code: 'L1', phage_code: 'A2', files: { detection_qc: ['a.pdf'] }, project_status: '进行中' },
      { id: 4, revision: 'v4', project_code: 'P1', target_name: '甲', library_code: 'L2', phage_code: 'A2', files: {}, owner: '原值' },
      { id: 3, project_code: 'P1', target_name: '乙', library_code: 'L3', files: {} },
    ]),
  }
  for (const key of ['tableRows', 'detailIndex', 'detailEntry']) {
    Object.defineProperty(vm, key, { get: page('computed')[key] })
  }
  vm.getList()
  assert.equal(vm.groups[0].builds.length, 2)
  assert.deepEqual(vm.groups[0].records.map(row => row.id), [5, 4])
  vm.editGroup(vm.tableRows[0].source)
  const single = {
    ...page('methods'), canEdit: true, upload: {}, createVisible: false, closeHeaderMenu() {}, buildQuery() { return this.listQuery },
    listQuery: { page: 1, limit: 20 }, ...asTables([{ id: 9, project_code: 'P9', target_name: '乙', files: {} }]),
  }
  single.getList()
  single.editGroup(single.groups[0].source)
  assert.equal(single.editingGroup.records[0].id, 9)
  assert.equal(single.createVisible, false)
  vm.listQuery.field_filters = []
  vm.getList()
  vm.toggleDetail(vm.tableRows.find(row => row.experiment?.id === 4))
  const calls = []
  const editor = editDialog(vm.editingGroup, {
    updatePhageRecord: async data => {
      calls.push(data)
      return { ...vm.records[1], ...JSON.parse(data.get('payload')), revision: 'v4-2' }
    },
    createPhageRecord: async data => {
      calls.push(data)
      return { id: 6, ...JSON.parse(data.get('payload')), files: {}, revision: 'v6' }
    },
    emit: (name, rows) => { assert.equal(name, 'saved'); vm.applyEdits(rows) },
  })
  const [first, second] = editor.sections
  await editor.addRow(second)
  assert.equal(first.rows.length, 1)
  assert.equal(second.rows.length, 2)
  assert.equal(second.rows[1].values.owner, '')
  assert.notEqual(second.rows[0].files, second.rows[1].files)
  second.rows[0].values.owner = '新值'
  second.rows[1].values.phage_code = 'A2'
  assert.equal(vm.records[1].owner, '原值')
  await Promise.all([editor.submit(), editor.submit()])
  assert.equal(calls.length, 2)
  assert.equal(calls[0].get('revision'), 'v4')
  assert.deepEqual(JSON.parse(calls[0].get('payload')), { owner: '新值' })
  assert.equal(calls[1].has('record_id'), false)
  assert.equal(Number(JSON.parse(calls[1].get('payload')).library_id), vm.groups[0].builds.find(build => build.library_code === 'L2').id)
  assert.equal(vm.detailEntry.experiment.id, 4)
  assert.equal(vm.detailEntry.values.owner, '新值')
  assert.equal(vm.groups[0].records.length, 3)
  assert.equal(vm.groups[0].builds.length, 2)
  assert.deepEqual(vm.groups[0].builds.find(build => build.library_code === 'L2').records.map(row => row.id), [4, 6])
  assert.equal(editor.visible.value, false)
})

test('两条交接明细各有空表单，首次只占用一次空来源，失败重试不重复提交成功行', async () => {
  const original = { id: 12, revision: 'v12', project_code: 'P', target_name: 'T' }
  const [group] = grouped([original], [], { 12: [
    { id: 7, library_code: 'L1', effective_library_size: '只读', library_completed_at: '2026-12-21' },
    { id: 8, library_code: 'L2', effective_library_size: '', library_completed_at: '' },
  ] })
  const calls = []
  const editor = editDialog(group, {
    updatePhageRecord: async data => {
      calls.push(data)
      return { ...original, ...JSON.parse(data.get('payload')), revision: 'new' }
    },
    createPhageRecord: async data => {
      calls.push(data)
      if (calls.length === 2) throw new Error('failed')
      return { id: 13, files: {}, ...JSON.parse(data.get('payload')) }
    },
    emit() {},
  })
  assert.equal(editor.sections.length, 2)
  const [first, second] = editor.sections
  first.rows[0].values.phage_code = 'A'
  second.rows[0].values.phage_code = 'A'
  await editor.addRow(first)
  await editor.submit()
  assert.equal(editor.visible.value, true)
  assert.equal(calls[0].has('record_id'), false)
  assert.deepEqual(JSON.parse(calls[0].get('payload')), { phage_code: 'A', source_id: '12', library_id: String(group.builds[0].id) })
  assert.equal(second.rows[0].values.phage_code, 'A')
  await editor.submit()
  assert.equal(editor.visible.value, false)
  assert.equal(calls.length, 3)
  assert.equal(calls[2].has('record_id'), false)
  assert.equal(JSON.parse(calls[2].get('payload')).library_id, String(group.builds[1].id))
})

test('附件按行校验，取消或空白行不写入，仅编辑权限不能追加', async () => {
  const original = { id: 8, project_code: 'P1', library_code: 'L', files: { detection_qc: ['同名.pdf', '同名.pdf'] } }
  const [group] = grouped([original])
  const readonly = editDialog(group, { props: { group, canCreate: false } })
  await readonly.addRow(readonly.sections[0])
  assert.equal(readonly.sections[0].rows.length, 1)
  readonly.sections[0].rows[0].files.detection_qc.shift()
  readonly.visible.value = false
  const calls = []
  const editor = editDialog(group, {
    updatePhageRecord: async data => { calls.push(data); return original },
    createPhageRecord: async data => { calls.push(data); return { id: 9, files: {} } },
    emit() {},
  })
  const section = editor.sections[0]
  await editor.addRow(section)
  await editor.addRow(section)
  assert.equal(section.rows[0].files.detection_qc.length, 2)
  section.rows[0].files.detection_qc.shift()
  section.rows[1].files.detection_qc.push({ raw: new File(['test'], 'a.exe') })
  await editor.submit()
  assert.equal(calls.length, 0)
  section.rows[1].files.detection_qc[0].raw = new File(['test'], 'b.pdf')
  await editor.submit()
  assert.equal(calls.length, 2)
  assert.deepEqual(JSON.parse(calls[0].get('removed')), { detection_qc: [0] })
  assert.equal(calls[1].get('detection_qc').name, 'b.pdf')
  assert.equal(original.files.detection_qc.length, 2)
})

test('产生数据按记录先后排列，新增在末尾，删除后后面的记录前移', () => {
  const page = phagePage({ phageRow })
  const vm = {
    ...page('methods'), listQuery: { page: 1, limit: 20 }, buildQuery() { return this.listQuery }, closeHeaderMenu() {},
    ...asTables([
      { id: 3, project_code: 'P1', library_code: 'L1', phage_code: 'C', files: {} },
      { id: 1, project_code: 'P1', library_code: 'L1', phage_code: 'A', files: {} },
      { id: 2, project_code: 'P1', library_code: 'L1', phage_code: 'B', files: {} },
    ]),
  }
  const listedIds = () => Array.from(vm.groups[0].displayRows, row => row.experiment.id)
  vm.getList()
  assert.deepEqual(listedIds(), [1, 2, 3])
  vm.applyEdits([{ id: 4, source_id: vm.sources[0].id, library_id: vm.libraries[0].id, project_code: 'P1', library_code: 'L1', phage_code: 'D', files: {} }])
  assert.deepEqual(listedIds(), [1, 2, 3, 4])
  vm.records = vm.records.filter(row => row.id !== 2)
  vm.getList()
  assert.deepEqual(listedIds(), [1, 3, 4])
})

test('同来源多文库、同文库多条记录在同页，状态命中一条时展示完整来源', () => {
  const page = phagePage()
  const vm = {
    ...page('methods'), listQuery: { page: 1, limit: 1 }, buildQuery() { return this.listQuery }, closeHeaderMenu() {},
    ...asTables([
      { id: 1, project_code: 'P1', library_code: 'L1', project_status: '进行中' },
      { id: 2, project_code: 'P1', library_code: 'L2', phage_code: 'B' },
      { id: 3, project_code: 'P1', library_code: 'L1', effective_library_size: '新值', library_completed_at: '2026-12-20', owner: '负责人' },
      { id: 4, project_code: 'P1', library_code: 'L1', mouse_strain: '另一批' },
    ]),
  }
  vm.getList()
  assert.equal(vm.total, 2)
  const [group] = vm.groups
  assert.deepEqual(group.builds.map(item => item.library_code), ['L1', 'L2'])
  assert.equal(group.builds[0].effective_library_size, '新值')
  assert.deepEqual(Array.from(group.displayRows, row => row.experiment.id), [1, 3, 2])
  assert.equal(vm.records[2].effective_library_size, '新值')
  vm.openForm()
  assert.equal(vm.createVisible, true)
  vm.getList(2)
  assert.equal(vm.groups[0].source.id, 4)
  vm.listQuery.field_filters = [{ field: 'project_status', values: ['进行中'] }]
  vm.getList(1)
  assert.equal(vm.total, 1)
  assert.deepEqual(vm.groups[0].records.map(row => row.id), [1, 3, 2])
  assert.deepEqual(vm.groups[0].builds.map(item => item.library_code), ['L1', 'L2'])
})

test('主表按真实关联展开，同库多条分行，保留没有下级数据的来源和文库', () => {
  const page = phagePage()
  const vm = {
    ...page('methods'), listQuery: { page: 1, limit: 1 }, buildQuery() { return this.listQuery },
    ...asTables([
      { id: 1, project_code: 'P1', target_name: '靶点甲', library_code: 'L1', owner: '甲', files: { detection_qc: ['同名.pdf'] } },
      { id: 2, project_code: 'P1', target_name: '靶点甲', library_code: 'L1', owner: '乙', files: { detection_qc: ['同名.pdf'] } },
      { id: 3, project_code: 'P1', target_name: '靶点甲', library_code: 'L2', owner: '丙' },
      { id: 4, project_code: 'P1', target_name: '靶点甲', library_code: 'L3' },
      { id: 5, project_code: 'P1', target_name: '靶点甲', phage_code: 'A', remark: '未关联建库' },
      { id: 6, project_code: 'P2' },
    ]),
    orderViews: { 6: { library_code: '未写入文库表的预览' } },
  }
  const tableRows = page('computed').tableRows.bind(vm)
  vm.getList()
  const rows = tableRows()
  assert.equal(vm.total, 2)
  assert.deepEqual(Array.from(rows, row => row.values.project_code), Array(5).fill('P1'))
  assert.deepEqual(Array.from(rows, row => [row.values.library_code, row.experiment?.id]), [
    ['L1', 1], ['L1', 2], ['L2', 3], ['L3', undefined], ['', 5],
  ])
  assert.ok(rows.every(row => row.source.id === 1))
  assert.equal(new Set(rows.map(row => row.key)).size, 5)
  assert.equal(rows[1].values.detection_qc, '同名.pdf')
  vm.getList(2)
  assert.deepEqual(Array.from(tableRows(), row => [row.values.project_code, row.values.library_code, row.experiment]), [
    ['P2', '', undefined],
  ])

  vm.listQuery.field_filters = [{ field: 'library_code', values: ['L2'] }, { field: 'owner', values: ['乙'] }]
  vm.getList(1)
  assert.equal(vm.total, 0)
  assert.deepEqual(vm.fetchHeaderValues({ ...vm.listQuery, field: 'owner' }).items.map(item => item.value), ['丙'])
  for (const [code, id] of [['L2', 3], ['L3', undefined], ['', 5]]) {
    vm.listQuery.field_filters = [{ field: 'library_code', values: [code] }]
    vm.getList(1)
    assert.deepEqual(Array.from(tableRows(), row => row.experiment?.id), [id])
    assert.equal(vm.total, code ? 1 : 2)
  }
})

test('交接文库可独立筛选，同编号只显示一次，不增加来源和噬菌体实验', () => {
  const original = { id: 6, project_code: 'P1', target_name: '甲', library_code: 'L1', effective_library_size: '旧值' }
  const vm = {
    ...phagePage()('methods'), ...asTables([original], [], { 6: [
      { id: 1, library_code: 'L1', effective_library_size: '新值', library_completed_at: '2026-12-21' },
      { id: 2, library_code: 'L2', effective_library_size: '其他值', library_completed_at: '' },
    ] }), listQuery: { page: 1, limit: 20 }, buildQuery() { return this.listQuery },
  }
  vm.getList()
  assert.equal(vm.total, 1)
  assert.equal(vm.groups[0].builds.length, 2)
  assert.equal(vm.groups[0].builds[0].effective_library_size, '新值')
  assert.equal(vm.groups[0].records.length, 0)
  assert.equal(original.effective_library_size, '旧值')
  assert.deepEqual(vm.fetchHeaderValues({ field: 'library_code' }).items.map(item => item.value), ['L1', 'L2'])
  vm.listQuery.field_filters = [{ field: 'library_code', values: ['L2'] }]
  vm.getList()
  assert.deepEqual(vm.groups[0].builds.map(item => item.library_code), ['L2'])
  assert.equal(vm.groups[0].records.length, 0)
})

test('来源缺失不合并，未编号文库独立展示，无建库信息仍可操作原记录', () => {
  const groups = grouped([
    { id: 1 }, { id: 2 }, { id: 3, project_code: 'P1' },
    { id: 4, project_code: 'P1', effective_library_size: 'A' },
    { id: 5, project_code: 'P1', effective_library_size: 'B' },
  ])
  assert.equal(groups.length, 3)
  assert.equal(groups[2].builds.length, 2)
  assert.deepEqual(phageListRows(groups[2]).map(row => row.values.effective_library_size), ['A', 'B'])
  assert.equal(groups[2].experiments.length, 0)
  assert.deepEqual(groups[2].records.map(row => row.id), [])
})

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

test('只读用户也可通过操作列详情打开和关闭当前展开行的抽屉', () => {
  const { descriptor } = parse(readFileSync(new URL('PhageList.vue', import.meta.url), 'utf8'))
  const actions = descriptor.template.content.match(/<ElTableColumn[^>]*label="操作"[\s\S]*?<\/ElTableColumn>/)[0]
  const detail = actions.slice(0, actions.indexOf('</ElButton>'))
  assert.doesNotMatch(detail, /v-if=|:disabled=/)
  assert.match(detail, /@click\.stop="toggleDetail\(row\)"[^>]*>\s*详情\s*$/)
  const vm = { ...phagePage()('methods'), detailKey: null }
  const row = { key: '4:source:empty', source: { id: 4, project_code: '' } }
  vm.toggleDetail(row)
  assert.equal(vm.detailKey, row.key)
  vm.toggleDetail(row)
  assert.equal(vm.detailKey, null)
})

test('详情导航跟随展开行、排序和筛选，空建库补录后保持在同一建库', () => {
  const section = phagePage({ phageRow })
  const vm = {
    ...section('methods'), detailKey: null, listQuery: { page: 1, limit: 2 },
    ...asTables([
      { id: 1, project_code: 'P1', library_code: 'L1', panning_antigen: '甲' },
      { id: 2, project_code: 'P1', library_code: 'L2' },
      { id: 3, project_code: 'P2', library_code: 'L3' },
    ]),
    buildQuery() { return this.listQuery },
  }
  const computed = section('computed')
  for (const key of ['tableRows', 'detailIndex', 'detailEntry', 'detailRow', 'detailSections']) {
    Object.defineProperty(vm, key, { get: computed[key] })
  }
  const library = () => vm.detailSections.find(section => section.title === '建库信息').data.library_code
  vm.getList()
  vm.toggleDetail(vm.tableRows[0])
  assert.equal(vm.detailRow.id, 1)
  assert.equal(library(), 'L1')
  vm.shiftDetail(1)
  assert.equal(vm.detailRow.id, 1)
  assert.equal(library(), 'L2')
  assert.equal(vm.detailEntry.experiment, undefined)
  vm.applyEdits([{
    id: 4, source_id: 1, library_id: vm.detailEntry.library.id, panning_antigen: '新值', files: {},
  }])
  assert.equal(library(), 'L2')
  assert.equal(vm.detailEntry.experiment.id, 4)
  vm.shiftDetail(1)
  assert.equal(vm.detailRow.id, 3)
  assert.equal(library(), 'L3')
  vm.shiftDetail(1)
  assert.equal(vm.detailRow.id, 3)
  vm.toggleDetail(vm.tableRows[2])
  assert.equal(vm.detailRow, null)
  vm.toggleDetail(vm.tableRows[0])
  vm.sources[0] = { ...vm.sources[0], project_code: 'P3' }
  Object.assign(vm.listQuery, { sort_field: 'project_code', sort_dir: 'desc' })
  vm.getList()
  assert.equal(vm.detailRow.project_code, 'P3')
  assert.equal(library(), 'L1')
  vm.shiftDetail(1)
  assert.equal(library(), 'L2')
  vm.shiftDetail(1)
  assert.equal(vm.detailRow.id, 3)
  vm.listQuery.field_filters = [{ field: 'project_code', values: ['P1'] }]
  vm.getList()
  assert.equal(vm.detailKey, null)
  assert.equal(vm.detailRow, null)
})

test('首次进入列表和候选均为空，每次新增均为独立的空表单', () => {
  assert.deepEqual(phageRows([], {}), [])
  assert.deepEqual(phageColumnValues([], { field: 'project_status' }).items, [])
  const draft = phageDraft()
  assert.equal(Object.keys(draft).length, phageColumns.length)
  assert.ok(Object.values(draft).every(value => value === ''))
  for (const { field } of phageColumns) draft[field] = ` ${field} `
  const record = phageDraft({ ...draft, id: 42, screening_methods: ['其他'] })
  assert.deepEqual(Object.values(record), phageColumns.map(column => column.field))
  draft.project_code = '修改草稿'
  assert.equal(record.project_code, 'project_code')
  assert.equal(phageDraft().project_code, '')
})

test('项目运行状态使用固定的五个选项，编辑只能单选', () => {
  const { descriptor } = parse(readFileSync(new URL('PhageEditDialog.vue', import.meta.url), 'utf8'))
  const select = descriptor.template.content.match(/<ElSelect\b[\s\S]*?<\/ElSelect>/)?.[0]
  assert.match(select, /v-model="row.values\[column.field\]"[\s\S]*clearable/)
  assert.doesNotMatch(select, /multiple|allow-create|joinProjectStatus/)
  const status = phageColumns.find(column => column.field === 'project_status')
  assert.equal(status.multiple, undefined)
  assert.deepEqual(status.options, ['未开始', '进行中', '项目结题-送测单克隆', '项目结题-送测NGS', '项目结题'])
  for (const value of [...status.options, '']) {
    assert.equal(phagePayload(phageDraft({ project_status: value })).project_status, value)
  }
  const matched = phageRows([
    phageDraft({ project_code: 'A', project_status: '未开始' }),
    phageDraft({ project_code: 'B', project_status: '未开始、进行中' }),
    phageDraft({ project_code: 'C', project_status: '项目结题' }),
  ], { field_filters: [{ field: 'project_status', values: ['进行中', '项目结题'] }] })
  assert.deepEqual(matched.map(row => row.project_code), ['B', 'C'])
})

test('操作列不使用文本省略号，有交接权限才显示交接弹窗入口', () => {
  const { descriptor } = parse(readFileSync(new URL('PhageList.vue', import.meta.url), 'utf8'))
  const actions = descriptor.template.content.match(/<ElTableColumn[^>]*label="操作"[\s\S]*?<\/ElTableColumn>/)?.[0]
  assert.match(actions, /:show-overflow-tooltip="false"/)
  assert.match(actions, /class="phage-actions"[\s\S]*编辑[\s\S]*v-if="canHandoff"[\s\S]*openHandoff\(row\)[\s\S]*交接/)
  assert.doesNotMatch(actions, /canCreate|删除|recordCount/)
  const dialog = descriptor.template.content.match(/<ElDialog\s+:model-value="!!handoffRow && canHandoff"[\s\S]*?<\/ElDialog>/)[0]
  assert.match(dialog, /v-model="handoffTarget"[\s\S]*v-for="option in phageHandoffOptions"[\s\S]*v-for="field in handoffFields"/)
  assert.match(dialog, /仅预览[\s\S]*@click="closeHandoff"[\s\S]*@click="confirmHandoff"/)
  assert.match(descriptor.styles.map(style => style.content).join(''), /\.phage-actions\s*\{[^}]*flex-wrap:\s*wrap/)
})

test('交接三种去向显示各自字段，当前行没有产生数据时不借用同来源的其他行', () => {
  const source = { project_code: 'P2', target_name: '靶点甲', target_type: '蛋白', pm: 'PM甲', mouse_strain: '品系甲', harvest_date: '2026-01-02' }
  const [group] = grouped([
    {
      ...source, id: 2, library_code: 'L1', ngs_date: '2026-02-03', ngs_batch: 'B1', ngs_concentration: 0,
      positive_rate: '10%', files: { sequencing_qc: ['质控1.txt', '质控2.txt'] }, ngs_qc: '旧质控',
      submit_sample_name: '样品甲', submit_date: '2026-03-04', remark: '备注甲',
    },
    { ...source, id: 3, library_code: 'L1', ngs_batch: 'B2', ngs_qc: '历史质控', submit_sample_name: '样品乙', remark: '备注乙' },
    { ...source, id: 4, library_code: 'L2' },
  ])
  const [first, second, empty] = phageListRows(group)
  const preview = (row, target) => phageHandoffFields(row, target).map(({ label, value }) => [label, value])
  assert.deepEqual(phageHandoffOptions.map(option => option.label), ['噬菌体展示', 'NGS', '单克隆'])
  assert.deepEqual(preview(first, 'display'), [
    ['项目编号', 'P2'], ['靶点', '靶点甲'], ['靶点类型', '蛋白'], ['PM', 'PM甲'], ['小鼠品系', '品系甲'], ['剖鼠日期', '2026-01-02'],
  ])
  assert.deepEqual(preview(first, 'ngs'), [
    ['靶点', '靶点甲'], ['小鼠品系', '品系甲'], ['交接日期', '2026-02-03'], ['项目编号', 'P2'],
    ['NGS样品批次', 'B1'], ['NGS样品浓度（ng/ul）', '0'], ['检测阳性率', '10%'], ['质控', '质控1.txt、质控2.txt'],
  ])
  assert.deepEqual(preview(first, 'monoclonal'), [
    ['送测样品名称', '样品甲'], ['靶点', '靶点甲'], ['小鼠品系', '品系甲'], ['板号', '—'], ['送测日期', '2026-03-04'], ['备注', '备注甲'],
  ])
  assert.deepEqual(preview(second, 'ngs').slice(4), [
    ['NGS样品批次', 'B2'], ['NGS样品浓度（ng/ul）', '—'], ['检测阳性率', '—'], ['质控', '历史质控'],
  ])
  assert.equal(preview(second, 'monoclonal')[0][1], '样品乙')
  assert.deepEqual(preview(empty, 'ngs').slice(4).map(([, value]) => value), ['—', '—', '—', '—'])
  assert.deepEqual(preview(empty, 'monoclonal').slice(3).map(([, value]) => value), ['—', '—', '—'])
})

test('主表取消、未选择去向、确认 NGS 和单克隆均不调用交接接口', async () => {
  const calls = []
  const submit = (...args) => calls.push(args)
  const section = phagePage({ handoffPhageDisplay: submit, handoffPhageNgs: submit, handoffPhageDetection: submit })
  const [row] = phageListRows(grouped([{ id: 2, project_code: 'P2', ngs_batch: 'B2' }])[0])
  const vm = {
    ...section('methods'), canHandoff: true, upload: {}, handingOff: false, closeHeaderMenu() {},
  }
  const { handoffFields, displayHandoffBlocked } = section('computed')
  Object.defineProperties(vm, { handoffFields: { get: handoffFields }, displayHandoffBlocked: { get: displayHandoffBlocked } })
  vm.openHandoff(row)
  await vm.confirmHandoff()
  assert.equal(vm.handoffRow, row)
  vm.handoffTarget = 'display'
  vm.closeHandoff()
  assert.equal(vm.handoffRow, null)
  for (const target of ['ngs', 'monoclonal']) {
    vm.openHandoff(row)
    assert.equal(vm.handoffTarget, '')
    vm.handoffTarget = target
    await vm.confirmHandoff()
    assert.equal(vm.handoffRow, null)
  }
  assert.deepEqual(calls, [])
})

test('展示交接用来源 ID 和版本提交，多条明细可选，权限和历史状态受限，失败可重试', async () => {
  const calls = []
  const pending = Promise.withResolvers()
  const messages = []
  let reloads = 0
  const section = phagePage({
    PHAGE_PAGE: 'page', PHAGE_HANDOFF: 'handoff',
    hasAccessCode: (user, code) => user.includes(code),
    handoffPhageDisplay: (id, revision) => {
      calls.push([id, revision])
      if (calls.length === 1) return Promise.reject(new Error('failed'))
      return pending.promise
    },
    ElMessage: { success: msg => messages.push(msg) },
  })
  const [, row] = phageListRows(grouped([
    { id: 1, revision: 'source-version', project_code: 'P1', objective: '甲' },
    { id: 2, revision: 'experiment-version', project_code: 'P1', objective: '乙' },
  ])[0])
  const vm = {
    ...section('methods'), upload: {}, handingOff: false, handoffRow: null, userStore: { userInfo: ['page'] },
    closeHeaderMenu() {}, loadRecords() { reloads++ },
  }
  const { canHandoff, handoffFields, displayHandoffBlocked } = section('computed')
  Object.defineProperties(vm, {
    canHandoff: { get: canHandoff }, handoffFields: { get: handoffFields }, displayHandoffBlocked: { get: displayHandoffBlocked },
  })
  vm.openHandoff(row)
  assert.equal(vm.handoffRow, null)
  vm.userStore.userInfo.push('handoff')
  vm.openHandoff({ ...row, source: { ...row.source, display_handoff_status: 'expanded' } })
  vm.handoffTarget = 'display'
  assert.equal(vm.displayHandoffBlocked, true)
  await vm.confirmHandoff()
  assert.equal(calls.length, 0)
  vm.closeHandoff()
  vm.openHandoff(row)
  vm.handoffTarget = 'display'
  vm.userStore.userInfo.pop()
  await vm.confirmHandoff()
  assert.equal(calls.length, 0)
  vm.userStore.userInfo.push('handoff')
  await vm.confirmHandoff()
  assert.equal(vm.handoffRow, row)
  assert.equal(vm.handingOff, false)
  assert.equal(reloads, 0)
  const saving = vm.confirmHandoff()
  vm.closeHandoff()
  assert.equal(vm.handoffRow, row)
  await vm.confirmHandoff()
  assert.deepEqual(calls, [[1, 'source-version'], [1, 'source-version']])
  pending.resolve({ created: true, library_order_id: 'O1' })
  await saving
  assert.equal(vm.handoffRow, null)
  assert.equal(vm.handingOff, false)
  assert.equal(reloads, 1)
  assert.match(messages[0], /新增.*O1/)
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

test('编辑取消后重开恢复原值，保存只更新原记录', async () => {
  const original = {
    id: 8, revision: 'v1', project_code: 'P1', library_code: 'L1', owner: '甲',
    files: { detection_qc: ['a.pdf', 'b.pdf'] },
  }
  const [group] = grouped([original])
  const editor = editDialog(group)
  assert.equal(editor.sections[0].rows[0].values.owner, '甲')
  assert.equal(editor.sections[0].rows[0].files.detection_qc.length, 2)
  editor.sections[0].rows[0].values.owner = '取消草稿'
  editor.sections[0].rows[0].files.detection_qc.pop()
  editor.visible.value = false
  const reopened = editDialog(group)
  assert.equal(reopened.sections[0].rows[0].values.owner, '甲')
  assert.equal(reopened.sections[0].rows[0].files.detection_qc.length, 2)
  const calls = []
  const saving = editDialog(group, {
    updatePhageRecord: async data => { calls.push(data); return { ...original, owner: '乙' } },
    emit() {},
  })
  saving.sections[0].rows[0].values.owner = '乙'
  saving.sections[0].rows[0].files.detection_qc.shift()
  await Promise.all([saving.submit(), saving.submit()])
  assert.equal(calls.length, 1)
  assert.equal(calls[0].get('record_id'), '8')
  assert.equal(calls[0].get('revision'), 'v1')
  assert.equal(JSON.parse(calls[0].get('payload')).owner, '乙')
  assert.deepEqual(JSON.parse(calls[0].get('removed')).detection_qc, [0])
  assert.equal(saving.visible.value, false)
  assert.equal(original.owner, '甲')
  assert.deepEqual(original.files.detection_qc, ['a.pdf', 'b.pdf'])
})

test('没有文库时也可以追加产生数据，新记录只带入来源', async () => {
  const original = { id: 1, revision: 'v1', project_code: 'P1', target_name: '甲', files: {} }
  const [group] = grouped([original])
  const calls = []
  const editor = editDialog(group, {
    updatePhageRecord: async data => {
      calls.push(data)
      return { ...original, ...JSON.parse(data.get('payload')), revision: 'v2' }
    },
    createPhageRecord: async data => {
      calls.push(data)
      return { id: 2, files: {}, ...JSON.parse(data.get('payload')) }
    },
    emit() {},
  })
  assert.equal(group.builds.length, 0)
  editor.sections[0].rows[0].values.phage_code = 'A'
  await editor.addRow(editor.sections[0])
  editor.sections[0].rows[1].values.phage_code = 'A'
  await editor.submit()
  assert.equal(calls.length, 2)
  assert.equal(calls[0].get('record_id'), '1')
  assert.equal(calls[1].has('record_id'), false)
  assert.equal(JSON.parse(calls[1].get('payload')).source_id, '1')
  assert.equal(JSON.parse(calls[1].get('payload')).phage_code, 'A')
  assert.equal('library_id' in JSON.parse(calls[1].get('payload')), false)
})

test('没有建库数据的单条记录也按新编辑弹窗展示产生数据', () => {
  const original = { id: 1, revision: 'v1', project_code: 'P1', target_name: '甲', files: {} }
  const [group] = grouped([original])
  const editor = editDialog(group)
  assert.equal(group.builds.length, 0)
  assert.equal(editor.sections.length, 1)
  assert.equal(editor.sections[0].build, undefined)
  assert.equal(editor.sections[0].rows[0].record.id, 1)
  const source = readFileSync(new URL('PhageEditDialog.vue', import.meta.url), 'utf8')
  assert.match(source, /噬菌体产生数据/)
  assert.doesNotMatch(source, /暂不能追加噬菌体产生数据|请先补齐建库编号/)
  assert.match(source, /v-for="group in editGroups"/)
  assert.match(source, /v-for="column in group.columns"/)
  assert.doesNotMatch(source, /v-for="column in phageColumns"|ngs_round|ngs_qc|单克隆测序质控|NGS送测淘洗轮数|NGS交接日期|NGS质控结论/)
  assert.deepEqual(experimentColumns.map(column => column.label), [
    '噬菌体实验号', '实验类型', '目标', '项目等级', '负责人', '淘洗时间', '淘洗抗原', '淘洗投入产出',
    '检测阳性率', '检测质控', '质控', '送测样品名称', '送测日期', '备注', 'NGS样品批次',
    'NGS样品浓度（ng/ul）', '交接日期', '项目运行状态',
  ])
  const values = editor.sections[0].rows[0].values
  assert.equal(values.submit_sample_name, '')
  assert.equal(values.submit_date, '')
  assert.equal(values.remark, '')
  assert.equal('ngs_round' in values, false)
  assert.equal('ngs_qc' in values, false)
  const list = readFileSync(new URL('PhageList.vue', import.meta.url), 'utf8')
  assert.doesNotMatch(list, /:record="editingRecord"|@updated="updateRecord"/)
})

test('点击新增只填写主表六项并只提交来源字段', async () => {
  const { descriptor } = parse(readFileSync(new URL('PhageCreateDialog.vue', import.meta.url), 'utf8'))
  assert.match(descriptor.template.content, /v-for="column in sourceColumns"/)
  assert.match(descriptor.template.content, /是否添加文库构建数据/)
  assert.match(descriptor.template.content, /v-if="addLibrary"[\s\S]*:icon="Plus"[\s\S]*libraryColumns/)
  assert.doesNotMatch(descriptor.template.content, /record \?|ElUpload|编辑噬菌体记录/)
  const payloads = []
  const ctx = {
    FormData, sourceColumns, libraryColumns, phageDraft,
    form: { value: { validate: async () => true, clearValidate() {} } },
    draft: {}, addLibrary: { value: false }, libraries: { value: [] },
    visible: { value: true }, saving: { value: false },
    createPhageRecord: async data => { payloads.push(JSON.parse(data.get('payload'))); return { id: payloads.length } },
    emit() {}, ElMessage: { warning() {} },
  }
  const dialog = runInNewContext(`${stripTypeScriptTypes(descriptor.scriptSetup.content.slice(descriptor.scriptSetup.content.indexOf('let sequence')))}
    ;({ openDialog, setAddLibrary, addLibraryRow, submit })`, ctx)
  dialog.openDialog()
  Object.assign(ctx.draft.value, {
    project_code: ' P9 ', target_name: 'PD-1', target_type: '膜蛋白',
    pm: '张三', mouse_strain: 'Balb/c', harvest_date: '2026-12-22', owner: '忽略',
  })
  await dialog.submit()
  assert.deepEqual(payloads, [{
    project_code: 'P9', target_name: 'PD-1', target_type: '膜蛋白',
    pm: '张三', mouse_strain: 'Balb/c', harvest_date: '2026-12-22',
  }])
  dialog.openDialog()
  Object.assign(ctx.draft.value, { project_code: 'P9', target_name: 'PD-1' })
  dialog.setAddLibrary(true)
  dialog.addLibraryRow()
  Object.assign(ctx.libraries.value[0], {
    library_code: ' L1 ', effective_library_size: ' 10^8 ', library_completed_at: '2026-12-22 10:00:00',
  })
  Object.assign(ctx.libraries.value[1], { library_code: 'L2', effective_library_size: '', library_completed_at: '' })
  payloads.length = 0
  await dialog.submit()
  assert.deepEqual(payloads, [
    { project_code: 'P9', target_name: 'PD-1', target_type: '', pm: '', mouse_strain: '', harvest_date: '',
      library_code: 'L1', effective_library_size: '10^8', library_completed_at: '2026-12-22 10:00:00' },
    { project_code: 'P9', target_name: 'PD-1', target_type: '', pm: '', mouse_strain: '', harvest_date: '',
      library_code: 'L2', effective_library_size: '', library_completed_at: '' },
  ])
})

test('编辑独立回填字段和附件，移除同名文件时按原位置提交', () => {
  const row = phageRow({
    id: 10, revision: 'original', project_code: 'P1', library_completed_at: '2026-12-16 12:34:56',
    files: { sequencing_qc: ['同名.zip', '同名.zip'] },
  })
  const draft = phageDraft(row)
  const files = phageFileDraft(row.files)
  assert.equal(draft.library_completed_at, row.library_completed_at)
  draft.project_code = 'P2'
  assert.equal(row.project_code, 'P1')
  assert.deepEqual(removedFileIndices(row.files.sequencing_qc, files.sequencing_qc), [])
  files.sequencing_qc.shift()
  files.sequencing_qc.push({ name: '新增.zip', uid: 1 })
  assert.deepEqual(removedFileIndices(row.files.sequencing_qc, files.sequencing_qc), [0])
  assert.deepEqual(row.files.sequencing_qc, ['同名.zip', '同名.zip'])
  assert.deepEqual(phageFileDraft().sequencing_qc, [])
  const payload = phagePayload(draft)
  assert.equal(payload.project_code, 'P2')
  assert.ok(!('id' in payload || 'revision' in payload || 'ngs_qc' in payload))
})

test('表头与弹窗使用相同字段，列表将来源列显示为项目编号', () => {
  assert.equal(Object.keys(phageHeaderColumns).length, phageColumns.length)
  for (const { field, label } of phageColumns) {
    const column = phageHeaderColumns[field]
    assert.equal(column.label, field === 'project_code' ? '项目编号' : label)
    assert.equal(Boolean(column.top), [
      'target_name', 'mouse_strain', 'project_status', 'pm', 'library_code', 'phage_code', 'experiment_type', 'project_level', 'owner',
    ].includes(field))
  }
  assert.equal(phageHeaderColumns.harvest_date.type, 'date')
  assert.equal(phageHeaderColumns.ngs_date.type, 'date')
  assert.equal(phageHeaderColumns.submit_date.type, 'date')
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
  const data = phagePayload({ project_code: ' P1 ', detection_qc: 'abc', sequencing_qc: '001', remark: ' 备注 ' })
  assert.equal(Object.keys(data).length, phageColumns.length - 2)
  assert.equal(data.project_code, 'P1')
  assert.equal(data.remark, '备注')
  assert.equal(data.sequencing_qc, undefined)
  assert.equal(data.detection_qc, undefined)
  const files = { detection_qc: [], sequencing_qc: ['a.SPF', 'b.clc'] }
  const row = phageRow({ id: 42, ...data, files })
  assert.equal(row.id, 42)
  assert.equal(row.detection_qc, '')
  assert.equal(row.sequencing_qc, 'a.SPF、b.clc')
  assert.deepEqual(row.files.sequencing_qc, ['a.SPF', 'b.clc'])
  assert.deepEqual(phageRows([row], { field_filters: [
    { field: 'sequencing_qc', condition: { op: 'contains', value: '.spf' } },
    { field: 'remark', condition: { op: 'contains', value: '备注' } },
  ] }), [row])
})

test('查询区固定展示表单的五个项目运行状态，支持搜索和多选，品系仍按记录取值', () => {
  const source = readFileSync(new URL('PhageList.vue', import.meta.url), 'utf8')
  assert.match(source, /field\.key === 'project_status' \? \{ \.\.\.field, multiple: true \}/)
  const { quickFilters } = phagePage({ phageColumns })('computed')
  const { fields, loadValues } = quickFilters.call({
    quickFilterBind: {
      fields: [{ key: 'mouse_strain', value: '' }, { key: 'project_status', value: '' }],
      loadValues: key => phageColumnValues(records, { field: key }),
    },
  })
  const values = (key, keyword) => Array.from(loadValues(key, { keyword }).items, item => item.value)
  assert.deepEqual(values('project_status'), phageColumns.find(column => column.field === 'project_status').options)
  assert.deepEqual(values('project_status', 'ngs'), ['项目结题-送测NGS'])
  assert.deepEqual(values('project_status', '归档'), [])
  assert.deepEqual(values('mouse_strain'), ['甲', '乙'])
  assert.equal(fields.find(field => field.key === 'project_status').multiple, true)
})

test('靶点、品系和项目运行状态支持组合、清空和候选计数', () => {
  const vm = {
    ...headerMenu.data(),
    ...headerMenu.methods,
    headerMenuColumns: phageHeaderColumns,
    listQuery: { page: 1, limit: 20, target_name: '  abc  ', mouse_strain: '', project_status: '' },
  }
  const results = () => phageRows(records, vm.buildHeaderQuery()).map(row => row.project_code)
  assert.deepEqual(results(), ['P2'])
  assert.deepEqual(phageColumnValues(records, { field: 'target_name', value_keyword: 'abc' }).items.map(item => item.value).sort(),
    ['ABCD', 'abc'])
  vm.changeQuickFilter('target_name', ['ABCD', 'abc'])
  assert.deepEqual(results(), ['P10', 'P2'])
  vm.changeQuickFilter('mouse_strain', ['甲', '乙'])
  vm.changeQuickFilter('project_status', ['归档', '登记'])
  assert.deepEqual(results(), ['P10', 'P2'])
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

test('靶点和新增查询条件是可搜索下拉，按当前展开行组合并可一起重置', () => {
  const selected = {
    target_name: '靶点甲', pm: 'PM甲', library_code: 'L1', phage_code: 'EXP-A',
    experiment_type: '抗体发现', project_level: 'A级', owner: '负责人甲',
  }
  const baseline = { project_code: 'P1', ...selected }
  const page = phagePage({ phageQuickFilterDefaults })
  const vm = {
    ...headerMenu.data(),
    ...headerMenu.methods,
    ...page('methods'),
    headerMenuColumns: phageHeaderColumns,
    listQuery: { ...phageQuickFilterDefaults, page: 1, limit: 1 },
    ...asTables([
      { id: 1, ...baseline },
      { id: 2, ...baseline, library_code: 'L2', owner: '负责人乙' },
      { id: 3, project_code: 'P2', target_name: '靶点乙', pm: 'PM乙', library_code: 'L3', phage_code: 'EXP-B', experiment_type: '亲和力改造', project_level: 'B级', owner: '负责人乙' },
    ]),
  }
  const fields = headerMenu.computed.quickFilterBind.call(vm).fields
  assert.equal(fields[0].key, 'target_name')
  const { descriptor } = parse(readFileSync(new URL('PhageList.vue', import.meta.url), 'utf8'))
  assert.match(descriptor.template.content, /<WorkbenchKeywordFilter\b[^>]*:show-keyword="false"/)
  for (const [field, value] of Object.entries(selected)) {
    const binding = fields.find(item => item.key === field)
    assert.ok(binding, `${field} 未登记到查询栏`)
    assert.equal(binding.kind, undefined)
    assert.equal(binding.options, undefined)
    assert.equal(binding.value, '')
    assert.deepEqual(vm.loadHeaderMenuValues(field, { keyword: value }).items.map(item => item.value), [value])
  }
  assert.ok(vm.loadHeaderMenuValues('library_code').items.some(item => item.value === 'L3'))
  for (const [field, value] of Object.entries(selected)) vm.changeQuickFilter(field, value)
  vm.getList()
  assert.equal(vm.total, 1)
  assert.deepEqual(Array.from(vm.groups[0].displayRows, row => row.experiment.id), [1])
  vm.changeQuickFilter('owner', '负责人乙')
  vm.getList()
  assert.equal(vm.total, 0)
  assert.deepEqual(vm.loadHeaderMenuValues('owner').items.map(item => item.value), ['负责人甲'])
  vm.resetFilters()
  assert.equal(vm.total, 2)
  assert.ok(Object.keys(selected).every(key => vm.listQuery[key] === ''))
  assert.equal(vm.buildQuery().field_filters, undefined)
})

test('主表按产生数据状态分成未开始、进行中和结题', () => {
  const groups = grouped([
    { id: 1, project_code: 'P1', library_code: 'L0' },
    { id: 2, project_code: 'P2', phage_code: 'A', project_status: '未开始' },
    { id: 3, project_code: 'P2', phage_code: 'A', project_status: '未开始' },
    { id: 4, project_code: 'P3', phage_code: 'B', project_status: '进行中' },
    { id: 5, project_code: 'P4', phage_code: 'C', project_status: '未开始' },
    { id: 6, project_code: 'P4', phage_code: 'C', project_status: '进行中' },
    { id: 7, project_code: 'P5', phage_code: 'D', project_status: '项目结题' },
    { id: 8, project_code: 'P6', phage_code: 'E', project_status: '项目结题-送测NGS' },
    { id: 9, project_code: 'P7', phage_code: 'F', project_status: '项目结题-送测单克隆' },
    { id: 10, project_code: 'P8', phage_code: 'G', project_status: '已完成' },
    { id: 11, project_code: 'P9', phage_code: 'H', project_status: '项目结题' },
    { id: 12, project_code: 'P9', phage_code: 'H', project_status: '进行中' },
    { id: 13, project_code: 'P10', phage_code: 'I', project_status: '项目结题-送测NGS' },
    { id: 14, project_code: 'P10', phage_code: 'I', project_status: '项目结题' },
  ])
  assert.deepEqual(groups.map(group => phageStatusView(group)), [
    'planned', 'planned', 'ongoing', 'ongoing', 'closed', 'closed', 'closed', 'ongoing', 'ongoing', 'closed',
  ])
  assert.deepEqual(phageStatusStats(groups), { all: 10, planned: 2, ongoing: 4, closed: 4 })
  const page = phagePage()
  const vm = {
    ...headerMenu.data(),
    ...headerMenu.methods,
    ...page('methods'), closeHeaderMenu() {},
    headerMenuColumns: phageHeaderColumns,
    listQuery: { page: 1, limit: 20, status_view: '', target_name: '', mouse_strain: '', project_status: '', sort_field: '', sort_dir: '' },
    ...asTables([
      { id: 1, project_code: 'P1' },
      { id: 2, project_code: 'P2', phage_code: 'A', project_status: '未开始' },
      { id: 3, project_code: 'P3', phage_code: 'B', project_status: '进行中' },
      { id: 4, project_code: 'P4', phage_code: 'C', project_status: '项目结题' },
    ]),
  }
  Object.defineProperty(vm, 'statusStats', { get: page('computed').statusStats })
  vm.getList()
  assert.equal(vm.total, 4)
  assert.deepEqual(vm.statusStats, { all: 4, planned: 2, ongoing: 1, closed: 1 })
  vm.selectStatusView('planned')
  assert.deepEqual(Array.from(vm.groups, group => group.source.project_code), ['P1', 'P2'])
  vm.selectStatusView('closed')
  assert.deepEqual(Array.from(vm.groups, group => group.source.project_code), ['P4'])
  vm.selectStatusView('ongoing')
  assert.deepEqual(Array.from(vm.groups, group => group.source.project_code), ['P3'])
  assert.equal(vm.groups.some(group => !group.experiments.length), false)
  vm.selectStatusView('')
  assert.equal(vm.total, 4)
})

test('同一主表实验号必须一致，不同主表不能重复', () => {
  const rows = [
    { id: 1, source_id: 10, phage_code: 'EXP-1' },
    { id: 2, source_id: 10, phage_code: 'EXP-1' },
    { id: 3, source_id: 11, phage_code: 'EXP-2' },
  ]
  assert.equal(phageCodeConflict('EXP-1', rows, undefined, 10), '')
  assert.equal(phageCodeConflict('EXP-9', rows, undefined, 10), '同一主表下的噬菌体实验号必须一致')
  assert.equal(phageCodeConflict('EXP-2', rows, undefined, 10), '同一主表下的噬菌体实验号必须一致')
  assert.equal(phageCodeConflict('EXP-2', rows, undefined, 12), '噬菌体实验号 EXP-2 已在其他主表使用，不能重复')
  assert.equal(phageCodeConflict('EXP-1', rows, 1, 10), '')
  assert.equal(phageCodeAlertTitle('同一主表下的噬菌体实验号必须一致'), '噬菌体实验号不一致')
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
