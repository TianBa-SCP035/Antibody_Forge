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

test('对照药只读时保留勾选和下载，写入口按字段区分', () => {
  assert.deepEqual(compileTemplate({ source: template, filename, id: filename }).errors, [])
  assert.match(template, /<ElTableColumn type="selection"/)
  assert.match(template, /<ElButton @click="downloadTemplate"/)
  assert.match(template, /<ElButton :icon="Download"[^>]+@click="downloadList"/)
  assert.match(template, /<ElUpload\s+v-if="canEdit"/)
  assert.match(template, /<ElButton v-if="canEdit"[^>]+@click="createRow"/)
  assert.equal(template.match(/:editable="canEditCells"/g)?.length, 2)
  assert.match(template, /:editable="canEditOrder"/)
  assert.match(template, /:editable="canManage"/)
})

test('对照药提交复核编辑码，下单人还要原名单，管理人只能单改备注', async () => {
  for (const [edit, manage, realName, expected] of [
    [false, false, '杨静', []],
    [false, true, '杨静', ['remark']],
    [true, false, '测试员', ['project_level']],
    [true, false, '王雅洁', ['project_level', 'ordered_by']],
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
    const vm = { ...page.data(), ...page.methods, refreshAfterSave() {} }
    for (const [key, get] of Object.entries(page.computed)) Object.defineProperty(vm, key, { get })
    const row = { id: 1, project_level: '普通', ordered_by: '甲', remark: '备注' }
    for (const key of ['project_level', 'ordered_by', 'remark']) await vm.commitCell(row, key)
    assert.deepEqual(saved, expected)
  }
})
