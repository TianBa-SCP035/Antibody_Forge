import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

const filename = 'ReferenceDrugList.vue'
const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
const { descriptor, errors } = parse(source, { filename })
assert.deepEqual(errors, [])
const template = descriptor.template.content
const { scriptAst } = compileScript(descriptor, { id: filename })
const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
const bindings = imports.flatMap((node) => node.specifiers.map((item) => [item.local.name, {}]))
const script = descriptor.script.content.slice(imports.at(-1).end)

test('对照药只读时保留勾选和下载，写入口按字段区分，仅靶点接入表头且不改动其余循环列', () => {
  assert.deepEqual(compileTemplate({ source: template, filename, id: filename }).errors, [])
  assert.match(template, /<ElTableColumn type="selection"/)
  assert.match(template, /<ElButton @click="downloadTemplate"/)
  assert.match(template, /<ElButton :icon="Download"[^>]+@click="downloadList"/)
  assert.match(template, /<ElUpload\s+v-if="canEdit"/)
  assert.match(template, /<ElButton v-if="canEdit"[^>]+@click="createRow"/)
  assert.equal(template.match(/:editable="canEditCells"/g)?.length, 3)
  assert.match(template, /:editable="canEditOrder"/)
  assert.match(template, /:editable="canManage"/)
  assert.match(template, /<ElTableColumn column-key="target_name" prop="target_name" label="靶点" min-width="120"[^>]*>[\s\S]*?<WorkbenchHeaderLabel label="靶点" v-bind="headerMenuStates\.target_name" \/>/)
  const loopCol = template.match(/<ElTableColumn\s+v-for="col in visibleTextColumns"[\s\S]*?<\/ElTableColumn>/)[0]
  assert.doesNotMatch(loopCol, /column-key|WorkbenchHeaderLabel/)
  assert.match(loopCol, /:detail="col\.detail"/)
  assert.match(loopCol, /<template v-if="isExcelMode" #default/)
  assert.match(template, /<WorkbenchViewToggle .*@toggle="detailSession.toggleView"/)
  assert.match(template, /<WorkbenchDrawer\s+compact-detail[\s\S]*?:row="editingRow"/)
  assert.match(script, /column\?\.type === 'selection'/)
})

test('对照药提交复核编辑码，下单人还要原名单，管理人只能单改备注', async () => {
  for (const [edit, manage, realName, expected] of [
    [false, false, '杨静', []],
    [false, true, '杨静', ['remark']],
    [true, false, '测试员', ['project_level', 'target_name']],
    [true, false, '王雅洁', ['project_level', 'target_name', 'ordered_by']],
  ]) {
    const saved = []
    const page = runInNewContext(`${script.replace('export default', 'const page =')}\npage`, {
      ...Object.fromEntries(bindings),
      REFERENCE_DRUG_EDIT: 'edit',
      REFERENCE_DRUG_PAGE: 'page',
      useUserStore: () => ({ userInfo: { realName } }),
      hasAccessCode: (_, ...codes) => codes.includes('page') || (edit && codes.includes('edit')),
      canManageModule: () => manage,
      orderListHeaders() {},
      saveReferenceDrug: async ({ id, ...fields }) => { saved.push(...Object.keys(fields)); return { id } },
      notifyApiError(error) { throw error },
    })
    const vm = { ...page.data(), ...page.methods, detailSession: { viewMode: 'workbench' }, remarkMax: 1000, refreshAfterSave() {} }
    for (const [key, get] of Object.entries(page.computed)) Object.defineProperty(vm, key, { get })
    assert.deepEqual(Array.from(vm.visibleTextColumns, col => col.key), ['antibody_name'])
    vm.detailSession.viewMode = 'excel'
    assert.equal(vm.visibleTextColumns.length, 5)
    const editable = vm.editorSections.flatMap(section => section.fields).filter(field => field.editable)
    assert.equal(editable.some(field => field.key === 'ordered_by'), expected.includes('ordered_by'))
    assert.equal(editable.some(field => field.key === 'remark'), manage)
    assert.equal(editable.some(field => field.key === 'target_name'), edit)
    assert.deepEqual(Array.from(vm.textColumns, (col) => [col.key, col.detail]), [
      ['antibody_name', 'auto'],
      ['heavy_chain_name', 'auto'],
      ['heavy_chain_seq', true],
      ['light_chain_name', 'auto'],
      ['light_chain_seq', true],
    ])
    const row = { id: 1, project_level: '普通', target_name: 'HER2', ordered_by: '甲', remark: '备注' }
    for (const key of ['project_level', 'target_name', 'ordered_by', 'remark']) await vm.commitCell(row, key)
    assert.deepEqual(saved, expected)
  }
})

test('对照药每页50条起锁表头，表头筛选在查询前，写明当页下载范围并将固定操作放在末尾', async () => {
  assert.match(template, /'is-list-table-locked': listTableLocked/)
  assert.match(template, /ref="listTableBody" class="list-table-body"/)
  assert.match(template, /:height="listTableHeight"/)
  assert.doesNotMatch(template, /page-sizes/)
  assert.match(template, /<WorkbenchKeywordFilter[\s\S]*?v-bind="quickFilterBind"[\s\S]*?placeholder="名称 \/ 关键词"[\s\S]*?title="搜索内部编号、靶点、抗体名称、重链名称、轻链名称、下单人"/)
  assert.match(template, /<template #conditions>\s*<WorkbenchHeaderFilterChip v-bind="headerChipBind" \/>\s*<\/template>/)
  assert.match(template, /勾选和「下载所选」仅限当前页记录，重新查询或翻页后清空勾选。/)
  assert.match(template, /请先在本页勾选要下载的记录/)
  assert.match(template, /与当前列表勾选无关/)
  assert.match(template, /label="操作" width="108" align="center" fixed="right" :resizable="false" class-name="action-column-cell"/)
  assert.ok(template.indexOf('column-key="remark"') < template.indexOf('label="操作" width="108"'))
  assert.match(source, /\.reference-drug-page :deep\(\.ops-actions > \.ops-upload\)/)

  let downloaded = 0
  const page = runInNewContext(`${script.replace('export default', 'const page =')}\npage`, {
    ...Object.fromEntries(bindings),
    orderListHeaders() {},
    downloadListExcel: () => { downloaded++ },
    notifyApiError(error) { throw error },
  })
  const vm = { ...page.data(), ...page.methods, showAdvancedOps: true }
  await vm.downloadTemplate()
  assert.equal(vm.showAdvancedOps, false)
  assert.equal(downloaded, 1)
})
