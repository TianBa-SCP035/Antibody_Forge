import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileFunction } from 'node:vm'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

import { listPageMixin, listRequestMixin } from '#/utils/listPage'
import { hasAccessCode } from '#/utils/accessCode'
import workbenchHeaderMenuMixin from '#/components/workbench/workbenchHeaderMenu.js'

const filename = 'PackageStats.vue'
const { descriptor } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
const imports = compileScript(descriptor, { id: filename }).scriptAst.filter(node => node.type === 'ImportDeclaration')
const script = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'return')
const pageCode = 'discovery.page.package_stats'
const editCode = 'discovery.package_stats.edit'
const feedbackCode = 'discovery.package_stats.feedback'
const materialCode = 'discovery.package_stats.material'
const row = { id: 1, owner: '甲', immune_reopen: '原文', expedite: 0, handler: '', files: [], human_expected_package_count: 12, human_monkey_expected_package_count: 5 }
const flush = () => new Promise(resolve => setImmediate(resolve))

function page({ edit = true, feedback = false, material = false, pageAccess = true, ...api } = {}) {
  const permissions = [...(pageAccess ? [pageCode] : []), ...(edit ? [editCode] : []), ...(feedback ? [feedbackCode] : []), ...(material ? [materialCode] : [])]
  const args = {
    ...Object.fromEntries(imports.flatMap(node => node.specifiers.map(({ local }) => [local.name, {}]))),
    useUserStore: () => ({ userInfo: { permissions } }),
    hasAccessCode, PACKAGE_STATS_PAGE: pageCode, PACKAGE_STATS_EDIT: editCode, PACKAGE_STATS_FEEDBACK: feedbackCode, PACKAGE_STATS_MATERIAL: materialCode, ElMessage: { warning() {} }, notifyApiError() {},
    fetchPackageRuns: async () => ({ items: {} }),
    fetchPackageStats: async () => ({ items: [row], total: 1, summary: { rows: 1 } }),
    fetchPackageStatsColumnValues: async () => ({ items: [], truncated: false }),
    uploadPackageMaterial: async () => ({ files: [] }),
    deletePackageMaterial: async () => ({ files: [] }),
    downloadPackageMaterial: async () => new Blob(),
    downloadBlob() {},
    ...api,
  }
  const component = compileFunction(script, Object.keys(args))(...Object.values(args))
  const vm = {
    ...workbenchHeaderMenuMixin.data(), ...component.data(), ...listPageMixin.data(),
    ...workbenchHeaderMenuMixin.methods, ...listRequestMixin.methods, ...listPageMixin.methods, ...component.methods,
    leave: component.beforeRouteLeave, start: component.created,
  }
  for (const [name, get] of Object.entries({ ...workbenchHeaderMenuMixin.computed, ...component.computed })) {
    Object.defineProperty(vm, name, { get })
  }
  listRequestMixin.created.call(vm)
  return vm
}

test('统计表使用工作台筛选和合法分页，查看角色没有输入框或编辑入口', async () => {
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ source, filename, id: filename }).errors, [])
  assert.match(source, /<WorkbenchKeywordFilter\b/)
  const table = source.match(/<ElTable\b[\s\S]*?<\/ElTable>/)[0]
  const handlerColumn = table.match(/<ElTableColumn[^>]*label="处理人"[\s\S]*?<\/ElTableColumn>/)[0]
  assert.match(handlerColumn, /v-if="canFill"/)
  assert.doesNotMatch(table.replace(handlerColumn, ''), /<El(?:Input|Select|Checkbox)/)
  assert.match(table, /<ElTableColumn v-if="canFill" label="操作"/)
  assert.match(table, /<ElButton v-if="canEdit"[^>]*aria-label="刷新统计"/)
  const vm = page({ edit: false })
  vm.listQuery.limit = 500
  vm.start()
  await flush()
  assert.deepEqual(vm.pageSizes, [20, 50, 100, 200])
  assert.equal(vm.listQuery.limit, 50)
  vm.edit(row)
  assert.equal(vm.editor, null)
  assert.equal(vm.canSave, false)
  const editWithoutPage = page({ edit: true, pageAccess: false })
  assert.equal(editWithoutPage.canEdit, false)
})

test('靶点列在名称旁展示类型标签，保留编号，缺少类型时不显示标签', () => {
  const cell = descriptor.template.content.match(/<ElTableColumn column-key="name"[\s\S]*?<\/ElTableColumn>/)[0]
  assert.match(cell, /row\.name[\s\S]*<ElTag\s+v-if="row\.target_type"[\s\S]*{{ row\.target_type }}[\s\S]*row\.snum/)
  assert.ok(cell.includes("row.target_type.includes('分泌') ? 'target-tone-secreted' : 'target-tone-cell'"))
  assert.match(cell, /openHeaderMenu\('name'/)
  assert.match(cell, /openHeaderMenu\('target_type'/)
  assert.doesNotMatch(descriptor.template.content, /<ElTableColumn[^>]*label="靶点类型"/)
  assert.doesNotMatch(descriptor.template.content, /需求人/)
})

test('鼠型标签 RM、RL、RN 是深底白字，三种颜色差得开', () => {
  const styles = descriptor.styles.map(style => style.content).join('\n')
  assert.match(styles, /\.mouse-tag\[data-type="RM"\]\s*\{[^}]*color:\s*#fff;[^}]*background:\s*#dc2626;/)
  assert.match(styles, /\.mouse-tag\[data-type="RL"\]\s*\{[^}]*color:\s*#fff;[^}]*background:\s*#4b5563;/)
  assert.match(styles, /\.mouse-tag\[data-type="RN"\]\s*\{[^}]*color:\s*#fff;[^}]*background:\s*#1e40af;/)
  assert.match(styles, /html\.dark \.mouse-tag\[data-type="RM"\]\s*\{[^}]*color:\s*#fff;[^}]*background:\s*#dc2626;/)
  assert.match(styles, /html\.dark \.mouse-tag\[data-type="RL"\]\s*\{[^}]*color:\s*#fff;[^}]*background:\s*#4b5563;/)
  assert.match(styles, /html\.dark \.mouse-tag\[data-type="RN"\]\s*\{[^}]*color:\s*#fff;[^}]*background:\s*#1e40af;/)
  assert.doesNotMatch(styles, /#b91c1c|#a16207|#c2410c|#1d4ed8|#6d28d9|#15803d/)
  assert.doesNotMatch(styles, /\.mouse-tag\[data-type="RM"\]\s*\{[^}]*background:\s*var\(--el-color-primary-light-9\)/)
  assert.doesNotMatch(styles, /\.mouse-tag\[data-type="RL"\]\s*\{[^}]*background:\s*var\(--vita-king-bg\)/)
  assert.doesNotMatch(styles, /\.mouse-tag\[data-type="RN"\]\s*\{[^}]*background:\s*var\(--vita-library-bg\)/)
})

test('任务列平级显示，隐藏课题状态、统计状态和提示', () => {
  const table = descriptor.template.content.match(/<ElTable\b[\s\S]*?<\/ElTable>/)[0]
  for (const label of ['进行中免疫', '上机任务', '转染、检测与合成', '亲和力']) {
    assert.ok(table.includes(`label="${label}"`))
  }
  for (const key of ['immune_info', 'one_run_info', 'production_info', 'affinity_info']) {
    assert.ok(table.includes(`row.${key}.statuses`))
  }
  assert.doesNotMatch(table, /label="(?:在途任务|发现与建库|ONE 上机任务|课题状态|统计状态|提示)"|row\.(?:discovery_info|project_status|statistics_status|gap_hint)/)
  assert.ok(descriptor.template.content.includes('v-model="listQuery.project_status"'))
  assert.ok(descriptor.template.content.includes('v-model="editor.draft.project_status"'))
  assert.ok(page().sortOptions.some(option => option.key === 'project_status'))
})

test('指定列表头可勾选筛选，操作列没有筛选，重置清掉表头条件', async () => {
  const source = descriptor.template.content
  const table = source.match(/<ElTable\b[\s\S]*?<\/ElTable>/)[0]
  assert.match(table, /:header-cell-class-name="headerCellClassName"/)
  assert.match(table, /@header-click="onTableHeaderClick"/)
  for (const key of [
    'expedite', 'immune_reopen', 'files', 'handler', 'name', 'mouse_type',
    'human_binding_clone_count', 'human_monkey_binding_clone_count',
    'human_existing_package_count', 'human_expected_package_count', 'human_package_gap',
    'human_monkey_existing_package_count', 'human_monkey_expected_package_count', 'human_monkey_package_gap',
    'immune_info', 'one_run_info', 'production_info', 'affinity_info',
  ]) {
    assert.match(table, new RegExp(`column-key="${key}"`))
    assert.match(source, new RegExp(`headerMenuStates\\.${key}`))
  }
  assert.match(source, /headerMenuStates\.target_type/)
  assert.match(source, /<WorkbenchHeaderMenu\b/)
  assert.match(source, /<WorkbenchHeaderFilterChip\b/)
  const action = table.match(/<ElTableColumn v-if="canFill" label="操作"[\s\S]*?<\/ElTableColumn>/)[0]
  assert.doesNotMatch(action, /column-key=|WorkbenchHeaderLabel/)
  assert.match(source, /v-model="listQuery.mouse_type"/)
  assert.match(source, /v-model="listQuery.project_status"/)
  const calls = []
  const vm = page({ fetchPackageStats: async query => { calls.push(query); return { total: 0 } } })
  vm.headerFilters = { handler: { values: ['纪鑫'] } }
  vm.listQuery.mouse_type = 'RN'
  vm.search()
  await flush()
  assert.deepEqual(calls[0].field_filters, [{ field: 'handler', values: ['纪鑫'] }])
  assert.equal(calls[0].mouse_type, 'RN')
  vm.reset()
  await flush()
  assert.deepEqual(vm.headerFilters, {})
  assert.equal(Object.hasOwn(calls[1], 'field_filters'), false)
  assert.equal(calls[1].mouse_type, '')
})

test('两类缺口单独筛选、重复点击取消；重置保留合法分页大小', async () => {
  const calls = []
  const vm = page({ fetchPackageStats: async query => { calls.push(query); return { total: 0 } } })
  Object.assign(vm.listQuery, { page: 3, limit: 100, mouse_type: 'RN' })
  vm.keyword = ' 示例 '
  vm.listQuery.owner = '甲'
  vm.setView('human')
  vm.setView('dual')
  vm.setView('dual')
  vm.reset()
  await flush()
  assert.deepEqual(calls.map(item => item.view), ['human', 'dual', 'all', 'all'])
  assert.equal(Object.hasOwn(calls[0], 'owner'), false)
  assert.deepEqual(calls[0], { keyword: '示例', mouse_type: 'RN', view: 'human', project_status: '', limit: 100, page: 1, sort_field: 'human_existing_package_count', sort_dir: 'desc' })
  assert.deepEqual(calls[3], { keyword: '', mouse_type: '', view: 'all', project_status: '', limit: 100, page: 1, sort_field: 'human_existing_package_count', sort_dir: 'desc' })
})

test('默认人现有包数降序，切换字段和方向回首页，翻页保留，重置恢复', async () => {
  const calls = []
  const vm = page({ fetchPackageStats: async query => { calls.push(query); return { total: 120 } } })
  vm.start()
  vm.listQuery.mouse_type = 'RL'
  vm.listQuery.page = 3
  vm.keyword = '尚未查询'
  vm.changeSort('human_monkey_package_gap')
  vm.toggleSortDirection()
  vm.handleCurrentChange(2)
  vm.changeSort('name')
  vm.reset()
  await flush()
  assert.deepEqual(calls.map(q => [q.sort_field, q.sort_dir, q.page]), [
    ['human_existing_package_count', 'desc', 1],
    ['human_monkey_package_gap', 'desc', 1],
    ['human_monkey_package_gap', 'asc', 1],
    ['human_monkey_package_gap', 'asc', 2],
    ['name', 'asc', 1],
    ['human_existing_package_count', 'desc', 1],
  ])
  assert.equal(calls[1].mouse_type, 'RL')
  assert.equal(calls[1].keyword, '')
  assert.equal(calls[5].mouse_type, '')
})

test('翻页过期失败不清结果，当前失败不显示可误编的旧行，重试恢复', async () => {
  const old = Promise.withResolvers()
  let fail = false
  const vm = page({ fetchPackageStats: async query => {
    if (query.page === 1) return old.promise
    if (fail) throw new Error('offline')
    return { items: [row], total: 62, summary: { rows: 62 } }
  } })
  const earlier = vm.getList()
  vm.listQuery.page = 2
  await vm.getList()
  old.reject(new Error('late'))
  await earlier
  assert.equal(vm.list.length, 1)
  assert.equal(vm.tileStats.all, 62)
  fail = true
  await vm.getList()
  assert.equal(vm.loadFailed, true)
  assert.equal(vm.list.length, 0)
  assert.equal(vm.total, 0)
  fail = false
  await vm.getList()
  assert.equal(vm.loadFailed, false)
  assert.equal(vm.listQuery.page, 2)
  assert.equal(vm.list.length, 1)
})

test('独立草稿校验整数、离开拦截、失败重试；保存只发差异且防连点', async () => {
  const saved = Promise.withResolvers()
  const writes = []
  const vm = page({ savePackageStats: async payload => {
    writes.push(payload)
    if (writes.length === 1) throw new Error('offline')
    return saved.promise
  } })
  vm.edit(row)
  assert.equal(vm.canSave, false)
  for (const value of [null, '', -1, 1.5]) {
    vm.editor.draft.human_expected_package_count = value
    assert.equal(vm.canSave, false)
    await vm.save()
  }
  assert.equal(writes.length, 0)
  vm.editor.draft.human_expected_package_count = 0
  vm.editor.draft.immune_reopen = ' 修改 '
  assert.equal(vm.leave(), false)
  await vm.save()
  assert.equal(vm.editor.draft.immune_reopen, ' 修改 ')
  assert.equal(row.immune_reopen, '原文')
  const pending = vm.save()
  vm.cancelEdit()
  await vm.save()
  assert.equal(writes.length, 2)
  assert.deepEqual(writes[1], { id: 1, human_expected_package_count: 0, immune_reopen: '修改' })
  saved.resolve()
  await pending
  await flush()
  assert.equal(vm.editor, null)
  assert.equal(vm.summary.rows, 1)
  assert.notEqual(vm.leave(), false)
})

test('多行刷新各自结束，不吞其他行正在编辑的草稿，不自动应用未查询的输入', async () => {
  const slow = Promise.withResolvers()
  const requests = []
  const vm = page({
    refreshPackageStats: async id => { requests.push(id); if (id === 2) await slow.promise },
    fetchPackageStats: async query => { requests.push(query.keyword); return { items: [row], total: 1 } },
  })
  vm.keyword = '尚未查询'
  const pending = vm.refresh({ id: 2 })
  await vm.refresh({ id: 2 })
  vm.edit(row)
  vm.editor.draft.immune_reopen = '未保存'
  await vm.refresh({ id: 3 })
  assert.deepEqual([...vm.refreshing], [2])
  slow.resolve()
  await pending
  await flush()
  assert.deepEqual(requests, [2, 3, '', ''])
  assert.equal(vm.refreshing.size, 0)
  assert.equal(vm.editor.draft.immune_reopen, '未保存')
  assert.equal(vm.changed, true)
  vm.cancelEdit()
  assert.equal(vm.list[0].immune_reopen, '原文')
})

test('PM反馈钉在最左边，弹窗只提交勾选、多行和指定处理人', async () => {
  const source = descriptor.template.content
  const table = source.match(/<ElTable\b[\s\S]*?<\/ElTable>/)[0]
  const groupAt = table.indexOf('label="PM反馈，请在这里填写"')
  const targetAt = table.indexOf('label="靶点"')
  assert.ok(groupAt >= 0 && groupAt < targetAt)
  assert.match(table, /<ElTableColumn label="PM反馈，请在这里填写" fixed/)
  for (const label of ['催加急', '没有功能抗体需要开免疫', '材料信息', '处理人']) {
    assert.ok(table.includes(`label="${label}"`))
  }
  assert.ok(table.indexOf('label="没有功能抗体需要开免疫"') < table.indexOf('label="材料信息"'))
  assert.ok(table.indexOf('label="材料信息"') < table.indexOf('label="处理人"'))
  const materialColumn = table.match(/<ElTableColumn[^>]*label="材料信息"[\s\S]*?<\/ElTableColumn>/)[0]
  assert.match(materialColumn, /downloadMaterial\(file\)/)
  assert.match(materialColumn, /v-if="canMaterial"/)
  assert.match(materialColumn, /uploadMaterial\(row, \$event\)/)
  assert.match(materialColumn, /deleteMaterial\(row, file\)/)
  assert.match(materialColumn, /type="file"/)
  assert.match(materialColumn, /multiple/)
  assert.doesNotMatch(source, /label="开免"|label="PM 反馈信息"|pm_feedback|负责人/)
  assert.doesNotMatch(table, /<El(?:Input|Checkbox)/)
  const handlerColumn = table.match(/<ElTableColumn[^>]*label="处理人"[\s\S]*?<\/ElTableColumn>/)[0]
  assert.match(handlerColumn, /<ElSelect[\s\S]*v-if="canFill"[\s\S]*clearable[\s\S]*saveHandler\(row, \$event\)[\s\S]*handlerOptions/)
  assert.match(handlerColumn, /<span v-else>\{\{ row\.handler \|\| /)
  assert.doesNotMatch(table.replace(handlerColumn, ''), /<ElSelect/)
  for (const label of ['催加急', '没有功能抗体需要开免疫']) {
    const column = table.match(new RegExp(`<ElTableColumn[^>]*label="${label}"[\\s\\S]*?<\\/ElTableColumn>`))[0]
    assert.doesNotMatch(column, /<El(?:Input|Select|Checkbox)/)
  }
  const dialog = source.match(/<ElDialog[\s\S]*<\/ElDialog>/)[0]
  assert.doesNotMatch(dialog, /负责人/)
  assert.match(dialog, /v-if="canEdit" class="package-edit-grid"/)
  assert.ok(dialog.indexOf('PM反馈，请在这里填写') < dialog.indexOf('label="课题状态"'))
  assert.match(dialog, /v-model="editor\.draft\.expedite"[\s\S]*:true-value="1"[\s\S]*:false-value="0"/)
  assert.ok(dialog.includes('v-model="editor.draft.immune_reopen"'))
  assert.ok(dialog.includes('type="textarea"'))
  assert.ok(dialog.includes('v-model="editor.draft.handler"'))
  const writes = []
  const vm = page({ savePackageStats: async payload => { writes.push(payload); return {} } })
  assert.deepEqual(vm.handlerOptions, ['张琳', '汪梦俊', '苏正凤', '纪鑫'])
  assert.equal(vm.sortOptions.some(item => item.key === 'owner' || item.label === '负责人'), false)
  vm.edit({ ...row, expedite: 0, handler: '', immune_reopen: '' })
  vm.editor.draft.expedite = 1
  vm.editor.draft.immune_reopen = '第一行\n第二行'
  vm.editor.draft.handler = '纪鑫'
  await vm.save()
  assert.deepEqual(writes[0], { id: 1, expedite: 1, immune_reopen: '第一行\n第二行', handler: '纪鑫' })
  vm.edit({ ...row, expedite: 1, handler: '纪鑫', immune_reopen: '有字' })
  vm.editor.draft.expedite = 0
  vm.editor.draft.immune_reopen = '   '
  vm.editor.draft.handler = ''
  await vm.save()
  await flush()
  assert.deepEqual(writes[1], { id: 1, expedite: 0, immune_reopen: '', handler: '' })
})

test('材料信息按填写权和只传材料开关决定能不能传删，只能看页的人只能下载', async () => {
  const uploads = []
  const deletes = []
  const downloads = []
  const filler = page({
    uploadPackageMaterial: async (id, file) => {
      uploads.push([id, file.name])
      return { files: [{ id: 11, original_name: file.name }] }
    },
    deletePackageMaterial: async id => {
      deletes.push(id)
      return { files: [] }
    },
    downloadPackageMaterial: async id => {
      downloads.push(id)
      return new Blob(['a'])
    },
    downloadBlob(blob, name) { downloads.push(name) },
  })
  assert.equal(filler.canFill, true)
  assert.equal(filler.canMaterial, true)
  const current = { ...row, files: [] }
  await filler.uploadMaterial(current, { target: { files: [{ name: 'a.txt' }, { name: 'b.bin' }], value: 'x' } })
  assert.deepEqual(uploads, [[1, 'a.txt'], [1, 'b.bin']])
  assert.equal(current.files[0].original_name, 'b.bin')
  await filler.deleteMaterial(current, { id: 11 })
  assert.deepEqual(deletes, [11])
  assert.deepEqual(current.files, [])
  await filler.downloadMaterial({ id: 11, original_name: 'a.txt' })
  assert.deepEqual(downloads, [11, 'a.txt'])

  const feedbackOnly = page({ edit: false, feedback: true })
  assert.equal(feedbackOnly.canFill, true)
  assert.equal(feedbackOnly.canMaterial, true)

  const viewer = page({
    edit: false,
    uploadPackageMaterial: async () => { throw new Error('no') },
    deletePackageMaterial: async () => { throw new Error('no') },
    downloadPackageMaterial: async id => {
      downloads.push(id)
      return new Blob(['b'])
    },
    downloadBlob(blob, name) { downloads.push(name) },
  })
  assert.equal(viewer.canFill, false)
  assert.equal(viewer.canMaterial, false)
  const locked = { ...row, files: [{ id: 3, original_name: 'keep.txt' }] }
  await viewer.uploadMaterial(locked, { target: { files: [{ name: 'x.txt' }], value: '' } })
  await viewer.deleteMaterial(locked, { id: 3 })
  assert.equal(locked.files[0].original_name, 'keep.txt')
  await viewer.downloadMaterial({ id: 3, original_name: 'keep.txt' })
  assert.equal(downloads.at(-1), 'keep.txt')

  const materialOnly = page({
    edit: false,
    material: true,
    savePackageStats: async () => { throw new Error('should not save') },
    refreshPackageStats: async () => { throw new Error('should not refresh') },
    uploadPackageMaterial: async (id, file) => ({ files: [{ id: 21, original_name: file.name }] }),
    deletePackageMaterial: async () => ({ files: [] }),
  })
  assert.equal(materialOnly.canEdit, false)
  assert.equal(materialOnly.canFill, false)
  assert.equal(materialOnly.canMaterial, true)
  materialOnly.edit(row)
  assert.equal(materialOnly.editor, null)
  await materialOnly.saveHandler({ ...row, handler: '' }, '张琳')
  await materialOnly.refresh(row)
  const onlyFiles = { ...row, files: [] }
  await materialOnly.uploadMaterial(onlyFiles, { target: { files: [{ name: 'note.pdf' }], value: '' } })
  assert.equal(onlyFiles.files[0].original_name, 'note.pdf')
  await materialOnly.deleteMaterial(onlyFiles, { id: 21 })
  assert.deepEqual(onlyFiles.files, [])
  const noPage = page({ edit: false, material: true, pageAccess: false })
  assert.equal(noPage.canMaterial, false)
})

test('只有填写权时能改三项反馈，不能改预期、课题状态，也不能刷新', async () => {
  const writes = []
  const vm = page({
    edit: false,
    feedback: true,
    savePackageStats: async payload => { writes.push(payload); return { handler: payload.handler ?? null } },
    refreshPackageStats: async () => { throw new Error('should not refresh') },
  })
  assert.equal(vm.canEdit, false)
  assert.equal(vm.canFill, true)
  vm.edit({ ...row, project_status: '不可补挑', expedite: 0, handler: '', immune_reopen: '' })
  assert.deepEqual(Object.keys(vm.editor.original).sort(), ['expedite', 'handler', 'immune_reopen'])
  vm.editor.draft.expedite = 1
  vm.editor.draft.immune_reopen = '要开免疫'
  vm.editor.draft.handler = '张琳'
  await vm.save()
  await flush()
  assert.deepEqual(writes[0], { id: 1, expedite: 1, immune_reopen: '要开免疫', handler: '张琳' })
  const current = { ...row, id: 4, handler: '' }
  await vm.saveHandler(current, '纪鑫')
  assert.deepEqual(writes[1], { id: 4, handler: '纪鑫' })
  await vm.refresh(current)
  assert.equal(vm.refreshing.size, 0)
  const noPage = page({ edit: false, feedback: true, pageAccess: false })
  assert.equal(noPage.canFill, false)
})

test('处理人格子只提交处理人，其它名字不保存，弹窗也不提交负责人', async () => {
  const writes = []
  const warnings = []
  let release
  const gate = new Promise(resolve => { release = resolve })
  const vm = page({
    ElMessage: { warning: text => warnings.push(text) },
    savePackageStats: async payload => {
      writes.push(payload)
      if (payload.handler === '汪梦俊') await gate
      return { handler: payload.handler ?? null }
    },
  })
  assert.doesNotMatch(descriptor.script.content, /负责人/)
  const current = { ...row, id: 7, handler: '纪鑫' }
  await vm.saveHandler(current, '纪鑫')
  await vm.saveHandler(current, '  别人 ')
  assert.deepEqual(writes, [])
  assert.deepEqual(warnings, ['处理人只能选张琳、汪梦俊、苏正凤、纪鑫'])
  assert.equal(current.handler, '纪鑫')
  await vm.saveHandler(current, ' 张琳 ')
  assert.deepEqual(writes[0], { id: 7, handler: '张琳' })
  assert.equal(current.handler, '张琳')
  await vm.saveHandler(current, null)
  assert.deepEqual(writes[1], { id: 7, handler: '' })
  assert.equal(current.handler, '')

  const pendingRow = { ...row, id: 9, handler: '' }
  const pending = vm.saveHandler(pendingRow, '汪梦俊')
  vm.edit(pendingRow)
  assert.equal(vm.editor, null)
  await vm.refresh(pendingRow)
  assert.equal(vm.refreshing.size, 0)
  await vm.saveHandler(pendingRow, '苏正凤')
  assert.deepEqual(writes[2], { id: 9, handler: '汪梦俊' })
  assert.equal(writes.length, 3)
  release()
  await pending
  assert.equal(pendingRow.handler, '汪梦俊')

  const errors = []
  const failing = page({
    savePackageStats: async () => { throw new Error('offline') },
    notifyApiError() { errors.push('fail') },
  })
  const kept = { ...row, id: 8, handler: '纪鑫' }
  await failing.saveHandler(kept, '苏正凤')
  assert.equal(kept.handler, '纪鑫')
  assert.deepEqual(errors, ['fail'])

  const viewer = page({ edit: false, savePackageStats: async () => { throw new Error('no') } })
  const locked = { ...row, handler: '纪鑫' }
  await viewer.saveHandler(locked, '张琳')
  assert.equal(locked.handler, '纪鑫')

  vm.edit({ ...row, owner: '甲', handler: '' })
  vm.editor.original.owner = '甲'
  vm.editor.draft.owner = ''
  vm.editor.draft.human_expected_package_count = 3
  await vm.save()
  await flush()
  assert.deepEqual(writes[3], { id: 1, human_expected_package_count: 3 })
  assert.equal(Object.hasOwn(writes[3], 'owner'), false)
  assert.equal(vm.editor, null)
})

test('更早发出的列表回来后仍保留刚保存的处理人，之后的列表以服务端为准', async () => {
  let releaseList
  const listGate = new Promise(resolve => { releaseList = resolve })
  let fetches = 0
  const vm = page({
    fetchPackageStats: async () => {
      fetches += 1
      if (fetches === 1) await listGate
      return { items: [{ id: 7, handler: fetches === 1 ? '旧' : '纪鑫' }], total: 1 }
    },
    savePackageStats: async payload => ({ handler: payload.handler }),
  })
  const loading = vm.getList()
  const stale = { id: 7, handler: '' }
  await vm.saveHandler(stale, '张琳')
  assert.equal(stale.handler, '张琳')
  releaseList()
  await loading
  await flush()
  assert.equal(vm.list[0].handler, '张琳')
  await vm.getList()
  await flush()
  assert.equal(vm.list[0].handler, '纪鑫')
})

test('列表使用已保存的上机汇总，只在点击时读取该行明细，翻页后丢弃旧请求', async () => {
  const old = Promise.withResolvers()
  const requests = []
  const vm = page({
    edit: false,
    fetchPackageStats: async query => ({
      items: [{ id: query.page, one_run_info: { total: 5, statuses: [
        { status: '有挑选未出结果', count: 4 }, { status: '可补未挑', count: 1 },
      ] } }], total: 80,
    }),
    fetchPackageRuns: async ids => {
      requests.push(ids)
      if (ids[0] === 1) return old.promise
      return { items: { 2: { total: 4, statuses: [], tasks: [] } } }
    },
  })
  await vm.getList()
  assert.deepEqual(requests, [])
  assert.equal(vm.list[0].one_run_info.highlight.status, '可补未挑')
  const loading = vm.loadRuns(vm.list[0])
  assert.equal(vm.loadingRunId, 1)
  vm.listQuery.page = 2
  await vm.getList()
  await vm.loadRuns(vm.list[0])
  old.resolve({ items: { 1: { total: 2 } } })
  await loading
  assert.deepEqual(requests, [[1], [2]])
  assert.equal(vm.runRow.id, 2)
  assert.equal(vm.runDetail.total, 4)
  assert.equal(vm.list[0].one_run_info.total, 5)
  assert.equal(vm.canEdit, false)
})

test('ONE 明细失败或未配置时保留汇总，允许重新打开，实时为零仍可查看', async () => {
  let attempt = 0
  const vm = page({
    fetchPackageStats: async () => ({ items: [{ id: 1, one_run_info: { total: 2, statuses: [] } }], total: 1 }),
    fetchPackageRuns: async () => {
      if (++attempt === 1) throw new Error('offline')
      if (attempt === 2) return { unconfigured: true }
      return { items: { 1: { total: 0, statuses: [], tasks: [] } } }
    },
  })
  await vm.getList()
  await vm.loadRuns(vm.list[0])
  assert.equal(vm.loadingRunId, null)
  assert.equal(vm.runRow, null)
  await vm.loadRuns(vm.list[0])
  assert.equal(vm.runRow, null)
  await vm.loadRuns(vm.list[0])
  assert.equal(vm.runDetail.total, 0)
  assert.equal(vm.list[0].one_run_info.total, 2)
})

test('手动刷新提示部分来源失败，仍重新加载已保存的数据', async () => {
  const warnings = []
  const vm = page({
    ElMessage: { warning: text => warnings.push(text) },
    refreshPackageStats: async () => ({ progress: { errors: ['上机统计未更新'] } }),
  })
  await vm.refresh(row)
  await flush()
  assert.deepEqual(warnings, ['上机统计未更新'])
  assert.equal(vm.list[0].id, 1)
})
