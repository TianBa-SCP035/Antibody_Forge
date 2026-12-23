import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { computed, ref } from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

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
    ;({ validateAffinityFiles, saveAffinityResults, createAffinityOrder, downloadAffinityFile, listAffinityOrders, saveAffinitySchedule })`, {
    FormData, downloadFile: (...args) => args, requestClient: { post }, skipGlobalErrorHandler: {},
  })
}

test('主表只显示六列，查看权限即可打开当前行的完整详情', () => {
  const { scriptSetup, template } = component('AffinityDetectionList.vue')
  const script = scriptSetup.content
  const { listColumns, detailSections, detailValue, orderFields } = runInNewContext(`
    ${script.slice(script.indexOf('const columns ='), script.indexOf('function buildQuery'))}
    ;({ listColumns, detailSections, detailValue, orderFields })`)
  assert.deepEqual(Array.from(listColumns, column => column.label),
    ['靶点名称', '项目集编号', '实验项目编号', '创建人', '实验类型', '下单时间'])
  const table = template.content.match(/<ElTable\b[\s\S]*?<\/ElTable>/)[0]
  assert.match(table, /v-for="column in listColumns"/)
  assert.doesNotMatch(table, /v-if="canSchedule \|\| canUpload"|downloadResult/)
  assert.match(table, /@click\.stop="detailRow = row">详情/)
  const dialog = template.content.match(/<ElDialog\b[\s\S]*?<\/ElDialog>/)[0]
  assert.match(dialog, /:model-value="!!detailRow"[\s\S]*section in detailSections[\s\S]*column in section.fields/)
  assert.match(dialog, /file in detailRow\[column.prop\][\s\S]*downloadResult\(file\)/)
  assert.match(dialog, /detailValue\(detailRow\[column.prop\]\)/)
  assert.match(dialog, /@click="detailRow = null">关闭/)
  const props = detailSections.flatMap(section => section.fields.map(field => field.prop))
  assert.equal(new Set(props).size, 34)
  for (const prop of ['order_attachments', 'experiment_result', 'repeat', 'remark', 'estimated_duration', 'updated_at']) {
    assert.ok(props.includes(prop))
  }
  assert.equal(orderFields.length, 18)
  assert.deepEqual([true, false, 0, null, ''].map(detailValue), ['是', '否', 0, '—', '—'])
})

test('排班和上传按钮仅出现一次，位于右侧操作列', () => {
  const source = component('AffinityDetectionList.vue').template.content
  const actions = source.match(/<ElTableColumn\s+label="操作"[\s\S]*?<\/ElTableColumn>/)[0]
  assert.match(actions, /fixed="right"/)
  assert.match(actions, /scheduleDialog.open\(row\)">开始排班[\s\S]*resultDialog.open\(row\)">上传实验结果/)
  assert.doesNotMatch(source.replace(actions, ''), /开始排班|上传实验结果/)
  assert.match(source, /experiment_result[\s\S]*order_attachments[\s\S]*downloadResult\(file\)[\s\S]*{{ file.name }}/)
  assert.doesNotMatch(source, /previewRow|排班预览/)
  assert.doesNotMatch(source, /v-if="canCreate"|>新增</)
  assert.match(actions, /v-if="canSchedule"[\s\S]*v-if="canUpload"/)
  for (const label of [
    '靶点名称', '实验类型', '实验进度', '项目级别', '项目状态', '实验负责人',
    '实验人员', 'PM', '创建人', '实验记录本号', '下单开始时间', '下单结束时间',
  ]) {
    assert.match(source, new RegExp(label))
  }
  component('AffinityCreateDialog.vue')
})

test('实验结果多选、追加及删除仅在确认后作用于当前行，取消和失败不修改原文件', async () => {
  const dialog = component('AffinityResultDialog.vue')
  assert.match(dialog.template.content, /multiple[\s\S]*:auto-upload="false"/)
  const script = dialog.scriptSetup.content
  const warnings = []
  const requests = []
  let failed = false
  const form = runInNewContext(`${script.slice(script.indexOf('const visible'), script.indexOf('defineExpose'))}
    ;({ open, confirm, reset, files, visible })`, {
    ref, ElMessage: { warning: message => warnings.push(message) },
    validateAffinityFiles: api().validateAffinityFiles,
    notifyApiError: () => { failed = true },
    async saveAffinityResults(row, added, removed) {
      requests.push({ added, removed })
      if (requests.length === 2) throw new Error('network')
      return {
        version: row.version + 1,
        experiment_result: [...row.experiment_result.filter(f => !removed.includes(f.id)),
          ...added.map((f, i) => ({ name: f.name, id: row.version * 100 + i }))],
      }
    },
    emit(event, row, saved) { Object.assign(row, saved) },
  })
  const row = { id: 1, version: 1, experiment_result: [] }
  const files = ['结果.zip', '图片.PNG', '表格.xlsx', '报告.docx'].map(name => new File(['sample'], name))
  form.open(row)
  form.files.value = files.map(raw => ({ raw }))
  assert.equal(row.experiment_result.length, 0)
  await form.confirm()
  const original = row.experiment_result
  assert.deepEqual(original.map(f => f.name), files.map(f => f.name))
  form.open(row)
  form.files.value.splice(0, 1)
  form.reset()
  assert.equal(row.experiment_result, original)
  form.open({ experiment_result: [] })
  assert.equal(form.files.value.length, 0)
  form.open(row)
  for (const raw of [new File(['a'], 'a.exe'), new File([], '空.doc'), { name: '大.zip', size: 52428801 }]) {
    form.files.value.push({ raw })
    await form.confirm()
    assert.equal(form.visible.value, true)
    assert.equal(row.experiment_result, original)
    form.files.value.pop()
  }
  assert.equal(warnings.length, 3)
  const extra = new File(['extra'], '图片.PNG')
  form.files.value.shift()
  form.files.value.push({ raw: extra })
  await form.confirm()
  assert.equal(failed, true)
  assert.equal(form.visible.value, true)
  assert.equal(row.experiment_result, original)
  await form.confirm()
  assert.equal(row.version, 3)
  assert.deepEqual([...requests.at(-1).added], [extra])
  assert.deepEqual([...requests.at(-1).removed], [original[0].id])
  assert.deepEqual(row.experiment_result.map(f => f.name), [...files.slice(1), extra].map(f => f.name))
  form.open(row)
  form.files.value = []
  await form.confirm()
  assert.equal(row.experiment_result.length, 0)
})

test('分页、排班与附件接口路径和表单字段一致，下载只传附件 ID', async () => {
  const client = api((url, body) => [url, body])
  const file = new File(['selected'], '结果.7z')
  assert.equal(client.listAffinityOrders({ page: 1 })[0], '/discovery/affinity-detection/list')
  assert.equal(client.saveAffinitySchedule({ id: 4 })[0], '/discovery/affinity-detection/schedule')
  const [url, body] = client.saveAffinityResults({ id: 4, version: 2 }, [file], [3, 5])
  assert.equal(url, '/discovery/affinity-detection/results')
  assert.equal(body.get('id'), '4')
  assert.equal(body.get('version'), '2')
  assert.deepEqual(body.getAll('remove_ids'), ['3', '5'])
  assert.equal(await body.get('files').text(), 'selected')
  assert.deepEqual(client.downloadAffinityFile({ id: 7, name: file.name }), ['/api/discovery/affinity-detection/files/7', file.name])
})

test('排班默认不重复，拒绝不完整和倒序时间，跨日时长保存成功后才回显', async () => {
  const script = component('AffinityScheduleDialog.vue').scriptSetup.content
  const warnings = []
  const form = runInNewContext(`${script.slice(script.indexOf('const visible'), script.indexOf('defineExpose'))}
    ;({ open, confirm, draft, fields, visible })`, {
    computed, ref, ElMessage: { warning: text => warnings.push(text) },
    async saveAffinitySchedule(values) {
      assert.equal(values.id, 12)
      assert.equal(values.version, 2)
      assert.equal(values.estimated_duration, undefined)
      assert.equal(values.ended_at, '2026-12-19 01:00')
      assert.equal(values.notebook_no, null)
      assert.equal(values.instrument, null)
      return { ...values, version: 3, estimated_duration: '1.5 h' }
    },
    emit(event, row, values) {
      assert.equal(event, 'confirm')
      Object.assign(row, values)
    },
  })
  assert.deepEqual(Array.from(form.fields, field => field.label), [
    '实验负责人', '实验人员', '记录本号', '使用仪器', '实验项目分类', '实验进度',
  ])
  assert.deepEqual(Array.from(form.fields.filter(field => field.options), f => f.label), ['实验负责人', '实验项目分类', '实验进度'])
  const owner = form.fields.find(field => field.key === 'experiment_owner')
  assert.equal(new Set(owner.options).size, 11)
  assert.equal(owner.filterable, true)
  const progress = form.fields.find(field => field.key === 'experiment_progress')
  assert.deepEqual([...progress.options], ['未开始', '进行中', '已完成', '已暂停', '已终止'])
  const category = form.fields.find(field => field.key === 'experiment_project_category')
  assert.deepEqual([...category.options], ['T200', '8K', 'Fortebio', 'Carterra', '体外活性', 'Gator'])
  assert.equal(category.filterable, true)
  const row = { id: 12, version: 2, remark: '原备注' }
  form.open(row)
  assert.equal(form.draft.value.experiment_owner, '')
  form.draft.value.experiment_owner = owner.options[2]
  assert.equal(form.draft.value.experiment_project_category, '')
  form.draft.value.experiment_project_category = 'Fortebio'
  assert.equal(form.draft.value.experiment_progress, '')
  form.draft.value.experiment_progress = '已暂停'
  assert.equal(form.draft.value.repeat, false)
  Object.assign(form.draft.value, { startDate: '2026-12-18', startTime: '23:30', remark: '新备注', repeat: true })
  await form.confirm()
  Object.assign(form.draft.value, { endDate: '2026-12-18', endTime: '01:00' })
  await form.confirm()
  assert.equal(warnings.length, 2)
  assert.equal(form.visible.value, true)
  assert.equal(row.remark, '原备注')
  form.draft.value.endDate = '2026-12-19'
  await form.confirm()
  assert.equal(row.version, 3)
  assert.equal(row.estimated_duration, '1.5 h')
  assert.equal(row.remark, '新备注')
  assert.equal(form.visible.value, false)
  form.open(row)
  assert.equal(form.draft.value.experiment_owner, '都璐珩')
  assert.equal(form.draft.value.experiment_progress, '已暂停')
  assert.equal(form.draft.value.experiment_project_category, 'Fortebio')
  assert.equal(form.draft.value.repeat, true)
  assert.equal(form.draft.value.startTime, '23:30')
  form.open({})
  assert.equal(form.draft.value.experiment_owner, '')
  assert.equal(form.draft.value.experiment_project_category, '')
  assert.equal(form.draft.value.remark, '')
  assert.equal(form.draft.value.repeat, false)
})
