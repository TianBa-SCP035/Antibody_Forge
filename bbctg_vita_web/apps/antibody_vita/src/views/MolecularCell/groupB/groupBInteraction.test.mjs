import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { compileTemplate, parse } from 'vue/compiler-sfc'

function component(filename) {
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const parsed = parse(source, { filename })
  assert.deepEqual(parsed.errors, [])
  const compiled = compileTemplate({
    source: parsed.descriptor.template.content,
    filename,
    id: `group-b-${filename}`,
  })
  assert.deepEqual(compiled.errors, [])
  return parsed.descriptor
}

const page = component('GroupBList.vue')
const actions = component('GroupBRowActions.vue')

test('B组工作台点行开单条抽屉，Excel 保留按需单格编辑与长文详情', () => {
  const template = page.template.content
  const table = template.split('</WorkbenchTableCard>')[0]
  assert.equal(table.match(/<OrderListCell/g)?.length, 12)
  assert.doesNotMatch(table, /<ElInput|<ElSelect|<ElDatePicker|<WorkbenchDrawer/)
  assert.match(table, /<WorkbenchViewToggle .*@toggle="detailSession.toggleView"/)
  assert.match(table, /@row-click="openRow"/)
  assert.match(template, /<WorkbenchDrawer\s+compact-detail[\s\S]*?:row="editingRow"/)
  assert.match(template, /:key="`\$\{row.id\}:\$\{field.key\}`"/)
  assert.match(template, /:editable="openCell\(row\)"/)
  assert.match(template, /:editable="openDetail\(row\)"/)
  assert.match(template, /:editable="openRemark\(row\)"/)
  assert.match(template, /<OrderListCell[\s\S]*?v-model="row\.plasmid_destination"[\s\S]*?detail="auto"/)
  assert.match(template, /<OrderListCell[\s\S]*?v-model="row\.inbound_plasmid_name"[\s\S]*?detail="auto"/)
  assert.doesNotMatch(template, /<ElTableColumn v-if="isExcelMode" label="具体改造要求"/)
  assert.match(template, /<ElTableColumn v-if="isExcelMode" column-key="project_code" prop="project_code" label="项目号"/)
  assert.match(template, /<ElTableColumn prop="eng_type" label="改造类型"[\s\S]*?<ElTableColumn prop="eng_requirement" label="具体改造要求" min-width="180" :show-overflow-tooltip="!isExcelMode">\s*<template v-if="isExcelMode" #default="\{ row \}">[\s\S]*?v-model="row\.eng_requirement"/)
  assert.doesNotMatch(template, /<ElTableColumn v-if="isExcelMode" label="质粒去向"/)
  assert.match(template, /<ElTableColumn v-if="isExcelMode" label="质粒构建需求类型"/)
  assert.doesNotMatch(template, /<ElTableColumn v-if="isExcelMode" label="标签"/)
  assert.match(template, /<ElTableColumn prop="eng_requirement" label="具体改造要求"[\s\S]*?<ElTableColumn prop="plasmid_destination" label="质粒去向" min-width="160" :show-overflow-tooltip="!isExcelMode">\s*<template v-if="isExcelMode" #default="\{ row \}">[\s\S]*?v-model="row\.plasmid_destination"[\s\S]*?<ElTableColumn prop="need_tag" label="标签" width="110">\s*<template v-if="isExcelMode" #default="\{ row \}">[\s\S]*?v-model="row\.need_tag"[\s\S]*?:options="\['是', '否'\]"[\s\S]*?<ElTableColumn column-key="status" label="状态"/)
  assert.match(page.script.content, /\{ key: 'project_code', label: '项目号', maxlength: 64, editable \}/)
  assert.match(page.script.content, /\{ key: 'plasmid_destination', label: '质粒去向'/)
  assert.match(page.script.content, /\{ key: 'need_tag', label: '标签', options: \['是', '否'\], editable \}/)
  assert.match(template, /<OrderListCell[\s\S]*?v-model="row\.eng_requirement"[\s\S]*?\bdetail\b/)
  assert.match(template, /<OrderListCell[\s\S]*?v-model="row\.remark"[\s\S]*?\bdetail\b/)
})

test('B组页面码只读，普通格和新建都要编辑码，备注仍需管理权限', () => {
  const script = page.script.content
  assert.doesNotMatch(script, /GROUP_B_PAGE/)
  assert.match(script, /canEditCells\(\) \{\s+return this\.canEdit\s+\}/)
  assert.match(script, /canEdit\(\) \{\s+return hasAccessCode\(this\.userInfo, GROUP_B_EDIT\)/)
  assert.match(script, /canEditRemark\(\) \{\s+return this\.canManage/)
  assert.match(script, /: this\.canEditCells\s+if \(!allowed\) return/)
  assert.match(page.template.content, /<ElButton v-if="canEdit"[^>]+@click="createOrder"/)
})

test('B组终态只读，非管理人或整页终态不显示固定操作列', () => {
  const template = page.template.content
  assert.match(template, /<ElTableColumn v-if="showActions" label="操作"/)
  assert.match(template, /<GroupBRowActions[\s\S]*?v-if="!isTerminalStatus\(row\.status\)"/)

  const script = page.script.content
  assert.match(script, /return this\.canManage && this\.list\.some\(\(row\) => !this\.isTerminalStatus\(row\.status\)\)/)
  assert.match(script, /openCell\(row\) \{\s+return this\.canEditCells && !this\.isTerminalStatus/)
  assert.match(script, /openDetail\(row\) \{\s+return this\.canEdit && !this\.isTerminalStatus/)
  assert.match(script, /openRemark\(row\) \{\s+return this\.canEditRemark && !this\.isTerminalStatus/)
  assert.match(script, /if \(!row\?\.id \|\| this\.isTerminalStatus\(row\.status\)\) return/)

  assert.equal(actions.template.content.match(/:disabled="!canEdit"/g)?.length, 2)
})

test('B组每页50条起锁表头，表头筛选胶囊在查询前，右侧操作列固定且沿用500分页上限', () => {
  const template = page.template.content
  const script = page.script.content
  assert.match(template, /'is-list-table-locked': listTableLocked/)
  assert.match(template, /ref="listTableBody" class="list-table-body"/)
  assert.match(template, /:height="listTableHeight"/)
  assert.doesNotMatch(template, /page-sizes/)
  assert.match(template, /<WorkbenchKeywordFilter[\s\S]*?v-bind="quickFilterBind"[\s\S]*?placeholder="工单号 \/ 关键词"[\s\S]*?title="搜索内部工单号、项目号、靶点名称、下单人、改造类型、质粒去向"/)
  assert.match(template, /<ElTableColumn column-key="target_name" prop="target_name" label="靶点名称"[^>]*>[\s\S]*?<WorkbenchHeaderLabel label="靶点名称" v-bind="headerMenuStates\.target_name" \/>/)
  assert.match(template, /<template #conditions>\s*<WorkbenchHeaderFilterChip v-bind="headerChipBind" \/>\s*<\/template>/)
  assert.match(template, /<ElTableColumn v-if="showActions" label="操作" width="172" fixed="right" align="center" :resizable="false" class-name="action-column-cell">/)
  assert.match(script, /listTableLockMixin/)
})
