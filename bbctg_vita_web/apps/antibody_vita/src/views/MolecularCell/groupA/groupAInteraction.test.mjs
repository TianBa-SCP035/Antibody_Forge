import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { compileTemplate, parse } from 'vue/compiler-sfc'

const filename = 'GroupAList.vue'
const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
const { descriptor, errors } = parse(source, { filename })

test('A组详情默认显示文字，编辑时才由现有单元格组件接管', () => {
  assert.deepEqual(errors, [])
  const compiled = compileTemplate({
    source: descriptor.template.content,
    filename,
    id: 'group-a-interaction',
  })
  assert.deepEqual(compiled.errors, [])

  const fieldSlot = descriptor.template.content.match(/<template #field="\{ field \}">([\s\S]*?)<\/template>/)?.[1] || ''
  assert.match(fieldSlot, /<OrderListCell/)
  assert.doesNotMatch(fieldSlot, /<ElInput|<ElDatePicker/)
  assert.match(fieldSlot, /:editable="canEdit"/)
  assert.match(fieldSlot, /v-else-if="canManage && dateKeys\.has\(field\.key\)"/)
})

test('A组普通编辑需要页面码及编辑码或模块管理能力，管理动作不随编辑码开放', () => {
  const api = readFileSync(new URL('../../../api/molecularGroupA.ts', import.meta.url), 'utf8')
  assert.match(api, /export const GROUP_A_EDIT = 'molecular\.group_a\.edit'/)
  const script = descriptor.script.content
  assert.match(script, /return hasAccessCode\(userInfo, GROUP_A_PAGE\) && \(hasAccessCode\(userInfo, GROUP_A_EDIT\) \|\| this\.canManage\)/)
  assert.match(script, /canManage\(\) \{\s+return canManageModule\(useUserStore\(\)\.userInfo, 'molecular\.group_a\.manage'\)/)
  assert.match(script, /canHandoff\(\) \{\s+return this\.canManage/)
})

test('A组只读态不渲染新建、上传和删除写操作，保存方法也复核权限', () => {
  const template = descriptor.template.content
  assert.match(template, /<ElButton v-if="canEdit"[^>]+@click="createOrder">新建/)
  assert.match(template, /<ElUpload\s+v-if="canEdit"[\s\S]*?class="strategy-upload"/)
  assert.equal(template.match(/<div v-if="canEdit" class="file-slot-head">/g)?.length, 2)
  assert.equal(template.match(/@click="downloadFile\(/g)?.length, 3)
  assert.equal(template.match(/<ElButton v-if="canEdit" link type="danger"/g)?.length, 3)

  const script = descriptor.script.content
  assert.match(script, /if \(!this\.canEdit \|\| this\.creating\) return/)
  assert.match(script, /if \(this\.dateKeys\.has\(key\) \? !this\.canManage : !this\.canEdit\) return/)
  assert.match(script, /if \(!this\.canEdit \|\| !this\.editingRow\?\.id\) return/)
  assert.match(script, /async removeFile\(file\) \{\s+if \(!this\.canEdit\) return/)
})
