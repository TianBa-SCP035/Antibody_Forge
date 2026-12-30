import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { computed, ref, shallowRef } from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

const experimenterNames = [
  '李紫燕', '徐佳乐', '都璐珩', '黄志诚', '王磊', '李天懿',
  '刘盼盼', '申钰', '谢名姣', '赵翊彤', '杨芯怡',
]

function component(filename) {
  const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
  const script = compileScript(descriptor, { id: filename })
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ filename, source, id: filename, compilerOptions: { bindingMetadata: script.bindings } }).errors, [])
  return descriptor
}

function api(post) {
  const source = readFileSync(new URL('../../../api/discoveryAffinityDetection.ts', import.meta.url), 'utf8')
    .replace(/^import .*$/gm, '').replace(/^export /gm, '')
  return runInNewContext(`${stripTypeScriptTypes(source)}
    ;({ affinityResultExtensions, validateAffinityFiles, saveAffinityResults, createAffinityOrder, downloadAffinityFile, getAffinityMonthlyStats, listAffinityOrders, saveAffinitySchedule })`, {
    FormData, downloadFile: (...args) => args, requestClient: { post }, skipGlobalErrorHandler: {},
  })
}

test('主表展示订单附件与指定排班字段，详情仍可单独查看', () => {
  const { scriptSetup, template } = component('AffinityDetectionList.vue')
  const script = scriptSetup.content
  const { listColumns, detailSections, detailValue, orderFields } = runInNewContext(`
    ${script.slice(script.indexOf('const columns ='), script.indexOf('function buildQuery'))}
    ;({ listColumns, detailSections, detailValue, orderFields })`)
  assert.deepEqual(Array.from(listColumns, column => column.prop), [
    'target_name', 'project_group_code', 'experiment_project_code', 'created_by', 'experiment_type', 'ordered_at',
    'remark', 'order_attachments', 'started_at', 'ended_at', 'experimenter', 'experiment_project_category',
  ])
  const table = template.content.match(/<ElTable\b[\s\S]*?<\/ElTable>/)[0]
  assert.match(table, /v-for="column in listColumns"/)
  assert.match(table, /column\.prop === 'order_attachments' \? '附件' : column\.label/)
  assert.match(table, /v-for="file in row.order_attachments"[\s\S]*downloadResult\(file\)[\s\S]*{{ file.name }}/)
  assert.match(table, /detailValue\(row\[column.prop\]\)/)
  assert.doesNotMatch(table, /v-if="canSchedule \|\| canUpload"|row\.experiment_result|row\.raw_data/)
  assert.match(table, /@click\.stop="detailRow = row">详情/)
  const dialog = template.content.match(/<ElDialog\b[\s\S]*?<\/ElDialog>/)[0]
  assert.match(dialog, /:model-value="!!detailRow"[\s\S]*section in detailSections[\s\S]*column in section.fields/)
  assert.match(dialog, /file in detailRow\[column.prop\][\s\S]*downloadResult\(file\)/)
  assert.match(dialog, /detailValue\(detailRow\[column.prop\]\)/)
  assert.match(dialog, /@click="detailRow = null">关闭/)
  const props = detailSections.flatMap(section => section.fields.map(field => field.prop))
  assert.equal(new Set(props).size, 33)
  assert.ok(!props.includes('instrument'))
  assert.doesNotMatch(script, /experiment_progress/)
  assert.deepEqual(
    Array.from(detailSections.filter(section => section.fields.some(field => field.prop === 'notebook_no')), section => section.title),
    ['实验安排与结果'],
  )
  for (const prop of ['order_attachments', 'experiment_result', 'raw_data', 'repeat', 'remark', 'estimated_duration', 'updated_at']) {
    assert.ok(props.includes(prop))
  }
  assert.equal(orderFields.length, 16)
  assert.deepEqual([true, false, 0, null, ''].map(detailValue), ['是', '否', 0, '—', '—'])
})

test('排班修改项目状态后，刷新列表和状态统计', () => {
  const script = component('AffinityDetectionList.vue').scriptSetup.content
  const filters = { project_status: '待开展' }
  let reloads = 0
  const saved = runInNewContext(`
    ${script.slice(script.indexOf('function saved'), script.indexOf('async function downloadResult'))}
    saved`, { filters, ElMessage: { success() {} }, load() { reloads++ } })
  const row = { project_status: '待开展' }
  saved(row, { project_status: '待开展', remark: '新备注' })
  assert.equal(reloads, 0)
  saved(row, { project_status: '执行中' })
  assert.equal(row.project_status, '执行中')
  assert.equal(reloads, 1)
  filters.project_status = ''
  saved(row, { project_status: null })
  assert.equal(row.project_status, null)
  assert.equal(reloads, 2)
})

test('状态卡片首次点击筛选列表，再次点击在对应卡片打开年月统计', () => {
  const { scriptSetup, template } = component('AffinityDetectionList.vue')
  assert.match(template.content, /亲和力检测[\s\S]*aria-label="项目状态统计"[\s\S]*@click="selectStatus\(item, \$event.currentTarget\)"[\s\S]*{{ item.count/)
  assert.match(template.content, /v-model="filters.project_status"[\s\S]*v-for="option in statusViews.slice\(1\)"/)
  assert.match(template.content, /<AffinityMonthlyStatsDialog ref="monthlyStatsDialog"/)
  const script = scriptSetup.content
  const filters = ref({ project_status: '', target_name: 'PD' }).value
  const requests = []
  const dialogs = []
  const { statusCounts, statusViews, selectStatus, search } = runInNewContext(`
    ${script.slice(script.indexOf('const statusOptions'), script.indexOf('const ownerOptions'))}
    ${script.slice(script.indexOf('function buildQuery'), script.indexOf('let requestId'))}
    ${script.slice(script.indexOf('let lastStatusCardQuery'), script.indexOf('function resetFilters'))}
    function load(page) { requests.push(buildQuery(page, 20)) }
    ;({ statusCounts, statusViews, selectStatus, search })`, {
    ref, computed, filters, requests,
    monthlyStatsDialog: ref({ open: (label, query, card) => dialogs.push({ label, query, card }), close() {} }),
  })
  const views = () => Object.fromEntries(Array.from(statusViews.value, item => [item.label, item.count]))
  const allCard = {}
  const statusCard = {}
  const click = key => selectStatus(statusViews.value.find(item => item.key === key), key ? statusCard : allCard)
  assert.equal(views().全部, null)
  statusCounts.value = { '': 3, 完成: 26, 已完成: 2, 执行中: 1, 待排班: 4, 未设置: 5 }
  assert.deepEqual(views(), { 全部: 41, 执行中: 1, 暂停: 0, 完成: 26, 终止: 0, 待开展: 0, 不开展: 0, 已完成: 2 })
  click('')
  assert.equal(requests.length, 1)
  assert.equal(dialogs.length, 0)
  click('')
  assert.equal(requests.length, 1)
  assert.equal(dialogs[0].label, '全部')
  assert.equal(dialogs[0].card, allCard)
  assert.equal(dialogs[0].query.project_status_exact, undefined)
  click('已完成')
  assert.equal(filters.project_status, '已完成')
  assert.equal(requests.at(-1).project_status_exact, '已完成')
  assert.equal(dialogs.length, 1)
  filters.target_name = '新输入'
  click('已完成')
  assert.equal(dialogs[1].query.target_name, 'PD')
  assert.equal(dialogs[1].query.project_status_exact, '已完成')
  assert.equal(dialogs[1].card, statusCard)
  assert.ok(requests.every(req => req.page === 1 && req.target_name === 'PD'))
  search()
  click('已完成')
  assert.equal(dialogs.length, 2)
  assert.equal(requests.at(-1).target_name, '新输入')
  statusCounts.value = {}
  assert.equal(views().已完成, 0)
  click('')
  assert.equal(requests.at(-1).project_status_exact, undefined)
})

test('年月弹窗固定显示 2025 至 2029 年，仅合计这五年的记录', async () => {
  const { scriptSetup, template } = component('AffinityMonthlyStatsDialog.vue')
  assert.doesNotMatch(template.content, /@scroll|year-spacer/)
  assert.match(template.content, /<ElPopover[\s\S]*:virtual-ref="anchor"[\s\S]*placement="bottom"/)
  assert.match(template.content, /<thead>[\s\S]*month in months[\s\S]*<tfoot>[\s\S]*matrix.monthTotals[\s\S]*matrix.total/)
  const query = { project_status_exact: '执行中', target_name: 'PD' }
  const requests = []
  let fail = true
  let dismiss
  let focusCount = 0
  const card = { focus() { focusCount++ } }
  let months = [
    { year: 2026, month: 1, count: 3 },
    { year: 2029, month: 1, count: 2 },
    { year: 2025, month: 12, count: 4 },
    { year: 2024, month: 12, count: 7 },
    { year: 2030, month: 1, count: 8 },
  ]
  const script = scriptSetup.content
  const dialog = runInNewContext(`${script.slice(script.indexOf('const visible'), script.indexOf('defineExpose'))}
    ;({ open, close, load, matrix, failed, stats, visible })`, {
    ref, shallowRef, computed, onClickOutside: (target, handler) => { dismiss = handler },
    async getAffinityMonthlyStats(filters) {
      requests.push(filters)
      if (fail) throw new Error('network')
      return { months }
    },
  })
  await dialog.open('执行中', query, card)
  assert.equal(dialog.failed.value, true)
  assert.equal(dialog.stats.value, null)
  fail = false
  await dialog.load()
  assert.equal(dialog.failed.value, false)
  assert.deepEqual(requests, [query, query])
  const rows = () => Array.from(dialog.matrix.value.rows)
  assert.deepEqual(rows().map(row => row.year), [2025, 2026, 2027, 2028, 2029])
  assert.deepEqual(rows().map(row => row.total), [4, 3, 0, 0, 2])
  assert.equal(rows()[0].values[1], 0)
  assert.equal(dialog.matrix.value.monthTotals[0], 5)
  assert.equal(dialog.matrix.value.monthTotals[11], 4)
  assert.equal(dialog.matrix.value.total, 9)

  dialog.open('执行中', query, card)
  assert.equal(dialog.visible.value, false)
  assert.equal(requests.length, 2)
  months = []
  await dialog.open('执行中', query, card)
  assert.equal(rows().length, 5)
  assert.ok(rows().every(row => row.total === 0))
  assert.equal(dialog.matrix.value.total, 0)
  dialog.close(true)
  assert.equal(focusCount, 1)
  await dialog.open('执行中', query, card)
  dismiss()
  assert.equal(dialog.visible.value, false)
  assert.equal(focusCount, 1)
})

test('列表的实验人员筛选使用可搜索、可清空的名单下拉', () => {
  const { scriptSetup, template } = component('AffinityDetectionList.vue')
  assert.match(template.content, /<ElSelect\s+v-model="filters\.experimenter"[^>]+clearable\s+filterable[^>]+@change="search"[\s\S]*?<ElOption v-for="option in ownerOptions"/)
  const script = scriptSetup.content
  const filters = { experimenter: '申钰' }
  const { ownerOptions, buildQuery } = runInNewContext(`
    ${script.slice(script.indexOf('const ownerOptions'), script.indexOf('const defaultOrderTime'))}
    ${script.slice(script.indexOf('function buildQuery'), script.indexOf('let requestId'))}
    ;({ ownerOptions, buildQuery })`, { filters })
  assert.deepEqual([...ownerOptions], experimenterNames)
  assert.equal(buildQuery(1, 20).experimenter, '申钰')
  filters.experimenter = ''
  assert.equal(buildQuery(1, 20).experimenter, undefined)
})

test('表头箭头收起或展开整列，展开后按钮沿用原权限', async () => {
  const { scriptSetup, template } = component('AffinityDetectionList.vue')
  const source = template.content
  const actions = source.match(/<ElTableColumn\s+label="操作"[\s\S]*?<\/ElTableColumn>/)[0]
  assert.match(actions, /fixed="right"/)
  assert.match(actions, /:width="actionColumnWidth"/)
  assert.match(actions, /#header>\s*<div class="action-column-header">\s*<span>操作<\/span>/)
  assert.match(actions, /#header[\s\S]*:icon="actionsCollapsed \? ArrowLeft : DArrowRight"[\s\S]*:aria-expanded="!actionsCollapsed"[\s\S]*@click\.stop="toggleActions"/)
  assert.match(actions, /#default="\{ row \}"[\s\S]*v-if="!actionsCollapsed" class="schedule-actions"/)
  assert.match(actions, /v-if="canSchedule"[^>]+scheduleDialog.open\(row\)">开始排班/)
  assert.match(actions, /v-if="canUpload"[^>]+resultDialog.open\(row\)">上传实验结果/)
  assert.doesNotMatch(actions, /ElDropdown|更多/)
  assert.doesNotMatch(source.replace(actions, ''), /开始排班|上传实验结果/)
  assert.match(source, /experiment_result[\s\S]*raw_data[\s\S]*order_attachments[\s\S]*downloadResult\(file\)[\s\S]*{{ file.name }}/)
  assert.doesNotMatch(source, /previewRow|排班预览/)
  assert.doesNotMatch(source, /v-if="canCreate"|>新增</)
  assert.doesNotMatch(source, /实验进度/)
  const script = scriptSetup.content
  const canSchedule = ref(false)
  const canUpload = ref(false)
  const layoutWidths = []
  const { actionsCollapsed, actionColumnWidth, toggleActions } = runInNewContext(`
    ${script.slice(script.indexOf('const actionsCollapsed'), script.indexOf('const downloading'))}
    ${script.slice(script.indexOf('async function toggleActions'), script.indexOf('function saved'))}
    ;({ actionsCollapsed, actionColumnWidth, toggleActions })`, {
    ref, computed, canSchedule, canUpload,
    nextTick: () => Promise.resolve(),
    tableRef: ref({ doLayout: () => layoutWidths.push(actionColumnWidth.value) }),
  })
  assert.equal(actionsCollapsed.value, true)
  assert.equal(actionColumnWidth.value, 80)
  await toggleActions()
  assert.equal(actionsCollapsed.value, false)
  assert.equal(actionColumnWidth.value, 80)
  canSchedule.value = true
  assert.equal(actionColumnWidth.value, 164)
  canUpload.value = true
  assert.equal(actionColumnWidth.value, 272)
  await toggleActions()
  await toggleActions()
  assert.deepEqual(layoutWidths, [80, 80, 272])
  for (const label of [
    '靶点名称', '实验类型', '项目级别', '项目状态', '实验负责人',
    '实验人员', 'PM', '创建人', '实验记录本号', '下单开始时间', '下单结束时间',
  ]) {
    assert.match(source, new RegExp(label))
  }
  component('AffinityCreateDialog.vue')
})

test('实验结果和原始数据分别多选，仅确认后追加或移除，取消和失败不修改原文件', async () => {
  const dialog = component('AffinityResultDialog.vue')
  assert.match(dialog.template.content, /multiple[\s\S]*:auto-upload="false"/)
  assert.match(dialog.template.content, /v-for="group in groups"[\s\S]*v-model:file-list="files\[group.key\]"/)
  const script = dialog.scriptSetup.content
  const warnings = []
  const requests = []
  let failed = false
  const form = runInNewContext(`${script.slice(script.indexOf('const visible'), script.indexOf('defineExpose'))}
    ;({ open, confirm, reset, files, visible, groups, hasChanges })`, {
    computed, ref, shallowRef, ElMessage: { warning: message => warnings.push(message) },
    ...api(),
    notifyApiError: () => { failed = true },
    async saveAffinityResults(row, added, removed, rawFiles) {
      requests.push({ added, removed, rawFiles })
      if (requests.length === 2) throw new Error('network')
      return {
        version: row.version + 1,
        experiment_result: [...row.experiment_result.filter(f => !removed.includes(f.id)),
          ...added.map((f, i) => ({ name: f.name, id: row.version * 100 + i }))],
        raw_data: [...(row.raw_data ?? []).filter(f => !removed.includes(f.id)),
          ...rawFiles.map((f, i) => ({ name: f.name, id: row.version * 100 + 50 + i }))],
      }
    },
    emit(event, row, saved) { Object.assign(row, saved) },
  })
  assert.deepEqual(Array.from(form.groups, group => group.title), ['上传实验结果', '上传原始数据'])
  const legacy = { name: '旧图片.PNG', id: 1 }
  const row = { id: 1, version: 1, experiment_result: [legacy] }
  const files = ['结果.ZIP', '表格.xlsx', '报告.docx'].map(name => new File(['sample'], name))
  const rawFiles = ['原始.xls', '原始.zip'].map(name => new File(['sample'], name))
  form.open(row)
  assert.equal(Boolean(form.hasChanges.value), false)
  form.files.value.experiment_result.push(...files.map(raw => ({ raw })))
  form.files.value.raw_data = rawFiles.map(raw => ({ raw }))
  assert.deepEqual(row.experiment_result, [legacy])
  await form.confirm()
  const original = row.experiment_result
  const originalRaw = row.raw_data
  assert.deepEqual(original.map(f => f.name), [legacy.name, ...files.map(f => f.name)])
  assert.deepEqual(Array.from(originalRaw, f => f.name), rawFiles.map(f => f.name))
  form.open(row)
  form.files.value.experiment_result.splice(0, 1)
  form.files.value.raw_data.splice(0, 1)
  form.reset()
  assert.equal(row.experiment_result, original)
  assert.equal(row.raw_data, originalRaw)
  form.open({ experiment_result: [] })
  assert.equal(form.files.value.experiment_result.length, 0)
  assert.equal(form.files.value.raw_data.length, 0)
  form.open(row)
  for (const raw of [new File(['a'], 'a.PNG'), new File([], '空.doc'), { name: '大.zip', size: 52428801 }]) {
    form.files.value.raw_data.push({ raw })
    await form.confirm()
    assert.equal(form.visible.value, true)
    assert.equal(row.experiment_result, original)
    assert.equal(row.raw_data, originalRaw)
    form.files.value.raw_data.pop()
  }
  assert.equal(warnings.length, 3)
  assert.ok(warnings.every(message => message.startsWith('上传原始数据')))
  const extra = new File(['extra'], '原始记录.DOC')
  form.files.value.raw_data.shift()
  form.files.value.raw_data.push({ raw: extra })
  await form.confirm()
  assert.equal(failed, true)
  assert.equal(form.visible.value, true)
  assert.equal(row.experiment_result, original)
  assert.equal(row.raw_data, originalRaw)
  await form.confirm()
  assert.equal(row.version, 3)
  assert.deepEqual([...requests.at(-1).added], [])
  assert.deepEqual([...requests.at(-1).rawFiles], [extra])
  assert.deepEqual([...requests.at(-1).removed], [originalRaw[0].id])
  assert.deepEqual(Array.from(row.raw_data, f => f.name), [rawFiles[1].name, extra.name])
  form.open(row)
  form.files.value.experiment_result = []
  form.files.value.raw_data = []
  await form.confirm()
  assert.equal(row.experiment_result.length, 0)
  assert.equal(row.raw_data.length, 0)
})

test('分页、排班与附件接口路径和表单字段一致，下载只传附件 ID', async () => {
  const client = api((url, body) => [url, body])
  const file = new File(['selected'], '结果.zip')
  const rawFiles = [new File(['first'], '原始.xlsx'), new File(['second'], '原始.docx')]
  assert.equal(client.listAffinityOrders({ page: 1 })[0], '/discovery/affinity-detection/list')
  const monthlyQuery = { project_status_exact: '执行中' }
  assert.deepEqual(client.getAffinityMonthlyStats(monthlyQuery), ['/discovery/affinity-detection/monthly-stats', monthlyQuery])
  assert.equal(client.saveAffinitySchedule({ id: 4 })[0], '/discovery/affinity-detection/schedule')
  const [url, body] = client.saveAffinityResults({ id: 4, version: 2 }, [file], [3, 5], rawFiles)
  assert.equal(url, '/discovery/affinity-detection/results')
  assert.equal(body.get('id'), '4')
  assert.equal(body.get('version'), '2')
  assert.deepEqual(body.getAll('remove_ids'), ['3', '5'])
  assert.equal(await body.get('files').text(), 'selected')
  assert.deepEqual(body.getAll('raw_files').map(f => f.name), rawFiles.map(f => f.name))
  assert.deepEqual(client.downloadAffinityFile({ id: 7, name: file.name }), ['/api/discovery/affinity-detection/files/7', file.name])
})

test('排班默认不重复，拒绝不完整和倒序时间，跨日时长和项目状态保存成功后回显', async () => {
  const { scriptSetup, template } = component('AffinityScheduleDialog.vue')
  const script = scriptSetup.content
  assert.match(template.content, /:multiple="field.multiple"[\s\S]*v-if="!field.multiple && field.options.length"/)
  assert.match(template.content, /v-if="field.key === 'project_status' && initialProjectStatus[\s\S]*:value="initialProjectStatus"/)
  const list = component('AffinityDetectionList.vue')
  assert.match(list.template.content, /<AffinityScheduleDialog[^>]+:status-options="statusOptions"[^>]+:hidden-statuses="hiddenStatuses"/)
  const { statusOptions, hiddenStatuses } = runInNewContext(`
    ${list.scriptSetup.content.match(/^const (statusOptions|hiddenStatuses) = .*$/gm).join('\n')}
    ;({ statusOptions, hiddenStatuses })`)
  const warnings = []
  const requests = []
  const form = runInNewContext(`${script.slice(script.indexOf('const visible'), script.indexOf('defineExpose'))}
    ;({ open, confirm, draft, fields, visible, initialProjectStatus })`, {
    computed, ref, props: { statusOptions, hiddenStatuses }, ElMessage: { warning: text => warnings.push(text) },
    async saveAffinitySchedule(values) {
      requests.push(values)
      assert.equal(values.id, 12)
      assert.equal(Object.hasOwn(values, 'instrument'), false)
      assert.equal(Object.hasOwn(values, 'experiment_progress'), false)
      return { ...values, version: values.version + 1, estimated_duration: '1.5 h' }
    },
    emit(event, row, values) {
      assert.equal(event, 'confirm')
      Object.assign(row, values)
    },
  })
  assert.deepEqual(Array.from(form.fields, field => field.label), [
    '实验负责人', '实验人员', '记录本号', '实验项目分类', '项目状态',
  ])
  assert.deepEqual(Array.from(form.fields.filter(field => field.options), f => f.label), ['实验负责人', '实验人员', '实验项目分类', '项目状态'])
  const owner = form.fields.find(field => field.key === 'experiment_owner')
  assert.equal(new Set(owner.options).size, 11)
  assert.equal(owner.filterable, true)
  assert.equal(owner.multiple, true)
  const experimenter = form.fields.find(field => field.key === 'experimenter')
  assert.deepEqual([...experimenter.options], experimenterNames)
  assert.equal(experimenter.filterable, true)
  assert.equal(experimenter.multiple, true)
  const category = form.fields.find(field => field.key === 'experiment_project_category')
  assert.deepEqual([...category.options], ['T200', '8K', 'Fortebio', 'Carterra', '体外活性', 'Gator'])
  assert.equal(category.filterable, true)
  assert.equal(category.multiple, undefined)
  assert.equal(form.fields.find(field => field.key === 'project_status').options, statusOptions)
  const row = {
    id: 12, version: 2, remark: '原备注', notebook_no: 'NB-01', instrument: '旧仪器',
    experiment_owner: '李紫燕', experimenter: '原实验人员', project_status: '旧状态',
  }
  form.open(row)
  assert.equal(Object.hasOwn(form.draft.value, 'instrument'), false)
  assert.equal(form.draft.value.notebook_no, 'NB-01')
  form.draft.value.notebook_no = 'NB-02'
  assert.deepEqual([...form.draft.value.experiment_owner], ['李紫燕'])
  form.draft.value.experiment_owner.push(owner.options[2])
  assert.deepEqual([...form.draft.value.experimenter], ['原实验人员'])
  form.draft.value.experimenter.push(experimenter.options[7])
  assert.equal(form.draft.value.experiment_project_category, '')
  form.draft.value.experiment_project_category = 'Fortebio'
  assert.equal(form.draft.value.project_status, '旧状态')
  form.draft.value.project_status = '执行中'
  assert.equal(form.draft.value.repeat, false)
  Object.assign(form.draft.value, { startDate: '2026-12-18', startTime: '23:30', remark: '新备注', repeat: true })
  await form.confirm()
  Object.assign(form.draft.value, { endDate: '2026-12-18', endTime: '01:00' })
  await form.confirm()
  assert.equal(warnings.length, 2)
  assert.equal(form.visible.value, true)
  assert.equal(row.remark, '原备注')
  assert.equal(row.project_status, '旧状态')
  form.draft.value.endDate = '2026-12-19'
  await form.confirm()
  assert.equal(requests[0].version, 2)
  assert.equal(requests[0].estimated_duration, undefined)
  assert.equal(requests[0].ended_at, '2026-12-19 01:00')
  assert.equal(requests[0].notebook_no, 'NB-02')
  assert.equal(requests[0].experiment_owner, '李紫燕、都璐珩')
  assert.equal(requests[0].experimenter, '原实验人员、申钰')
  assert.equal(requests[0].project_status, '执行中')
  assert.equal(row.version, 3)
  assert.equal(row.estimated_duration, '1.5 h')
  assert.equal(row.remark, '新备注')
  assert.equal(row.notebook_no, 'NB-02')
  assert.equal(row.instrument, '旧仪器')
  assert.equal(form.visible.value, false)
  form.open(row)
  assert.deepEqual([...form.draft.value.experiment_owner], ['李紫燕', '都璐珩'])
  assert.deepEqual([...form.draft.value.experimenter], ['原实验人员', '申钰'])
  assert.equal(form.draft.value.experiment_project_category, 'Fortebio')
  assert.equal(form.draft.value.project_status, '执行中')
  assert.equal(form.draft.value.repeat, true)
  assert.equal(form.draft.value.startTime, '23:30')
  form.draft.value.experiment_owner = []
  form.draft.value.experimenter = []
  await form.confirm()
  assert.equal(requests[1].experiment_owner, null)
  assert.equal(requests[1].experimenter, null)
  assert.equal(Object.hasOwn(requests[1], 'project_status'), false)
  form.open(row)
  form.draft.value.project_status = undefined
  await form.confirm()
  assert.equal(requests[2].project_status, null)
  for (const hidden of ['待排班', '未设置', '   ', null]) {
    row.project_status = hidden
    form.open(row)
    assert.equal(form.initialProjectStatus.value, '')
    assert.equal(form.draft.value.project_status, '')
    await form.confirm()
    assert.equal(Object.hasOwn(requests.at(-1), 'project_status'), false)
    assert.equal(row.project_status, hidden)
    form.open(row)
    form.draft.value.project_status = '待开展'
    await form.confirm()
    assert.equal(row.project_status, '待开展')
  }
  form.open({})
  assert.deepEqual([...form.draft.value.experiment_owner], [])
  assert.deepEqual([...form.draft.value.experimenter], [])
  assert.equal(form.draft.value.experiment_project_category, '')
  assert.equal(form.draft.value.project_status, '')
  assert.equal(form.draft.value.remark, '')
  assert.equal(form.draft.value.repeat, false)
})
