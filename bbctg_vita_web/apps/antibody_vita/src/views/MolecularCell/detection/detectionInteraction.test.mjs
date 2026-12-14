import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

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

function productPage(services = {}) {
  const { scriptAst } = compileScript(product, { id: 'product' })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const bindings = Object.fromEntries(imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}])))
  const body = product.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
  const page = runInNewContext(`${body}\npage`, {
    ...bindings, ElMessage: { success() {} }, notifyApiError(error) { throw error }, ...services,
  })
  return { ...page.data(), ...page.methods, modelValue: true, embedded: true, row: { id: 1 }, canEdit: true }
}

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

test('检测列表和两种详情默认显示文字，不再常驻输入框', () => {
  const listTemplate = list.template.content
  assert.match(listTemplate, /<OrderListCell[\s\S]*?label="备注"[\s\S]*?:editable="canManage"/)
  assert.doesNotMatch(listTemplate, /class="cell-control"/)
  assert.match(listTemplate, /<DetectionRowActions v-if="canManage"/)
  assert.match(listTemplate, /v-if="editingRow && canManage"/)

  const detailTemplate = detail.template.content
  assert.match(detailTemplate, /<OrderListCell/)
  assert.match(detailTemplate, /:editable="canEditField\(item\.key\)"/)
  assert.match(detailTemplate, /<WorkbenchStatusEditor[\s\S]*?:editable="canEditField\(field\.key\)"/)
  assert.match(detailTemplate, /<DetectionRowActions\s+v-if="canManage"/)
})

test('产物详情以显式批量编辑切换输入，查看态保留文件查看下载', () => {
  const template = product.template.content
  assert.match(template, /v-if="!editing"[^>]+@click="beginEdit">编辑/)
  assert.match(template, /v-else class="readonly-cell"/)
  assert.match(template, /class="product-file-card"[\s\S]*?@click="downloadOrderFile\(file\)"/)
  assert.match(template, /@click="viewFacs\(file\)"/)
  assert.match(template, /@click="downloadElisa\(plate\)"/)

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
  assert.match(list.template.content, /<ElUpload\s+v-if="canEdit"/)
  assert.match(detail.template.content, /<ElUpload\s+v-if="canEdit"/)

  const actionTemplate = actions.template.content
  assert.equal(actionTemplate.match(/:disabled="!canEdit \|\| row\.status/g)?.length, 2)
  assert.match(actionTemplate, /row\.status === '已合成'/)
  assert.match(actionTemplate, /Boolean\(row\.synthesis_order_id\)/)
})
