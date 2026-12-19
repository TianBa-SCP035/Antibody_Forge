import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { Comment, compile, createSSRApp, h } from 'vue'
import { compileTemplate, parse } from 'vue/compiler-sfc'
import { renderToString } from 'vue/server-renderer'

async function renderTable(source, row, canEdit) {
  const cells = []
  const tooltips = []
  let table
  const stub = () => null
  const ElTooltip = () => null
  const app = createSSRApp({
    render: compile(source),
    data: () => ({
      canEdit, group: {},
      hasLnpAntigen: row?.antigen_type === 'LNP',
      showAntigenLnpColumns: row?.antigen_type === 'LNP',
      postForm: { antigens: [row] }, getStepsForGroup: () => [row],
      getAntigenDisplay: () => '完整显示名称',
    }),
    components: {
      ElTable: (props, { slots }) => {
        table = props
        return h('div', slots.default())
      },
      ElTableColumn: (props, { slots }) => {
        let [node] = slots.default({ row, $index: 0 })
        if (node.type === Comment) return null
        if (node.type === ElTooltip) {
          tooltips.push(node.props)
          node = node.children.default()[0]
        }
        cells.push({ label: props.label, node })
        return null
      },
      ElTooltip, ElInput: stub, ElSelect: stub, ElOption: stub, ElDatePicker: stub,
      ListFilterSelect: stub, ElIcon: stub, Edit: stub, Delete: stub,
    },
  })
  await renderToString(app)
  return { cells, table, tooltips }
}

for (const filename of ['../immune/SerumEdit.vue', '../workbench/SerumWorkbenchScheme.vue']) {
  test(`${filename} 两张宽表只读可横滚、可读全文，不挂载编辑控件或写入监听`, async () => {
    const { descriptor, errors } = parse(readFileSync(new URL(filename, import.meta.url), 'utf8'), { filename })
    assert.deepEqual(errors, [])
    const source = descriptor.template.content
    assert.deepEqual(compileTemplate({ source, filename, id: filename }).errors, [])
    assert.match(source, /<span\s+v-if="canEdit"\s+@contextmenu\.prevent="openCopyDialogFromTab/)
    for (const dialog of ['remarkDialogVisible', 'copyDialogVisible']) {
      assert.match(source, new RegExp(`<el-dialog[^>]+v-if="canEdit"[^>]+v-model="${dialog}"`))
    }
    const tables = source.match(/<el-table\s+:data="(?:postForm\.antigens|getStepsForGroup\(group\.group_id\))"[\s\S]*?<\/el-table>/g)
    assert.equal(tables.length, 2)
    const row = { antigen_name: '完整名称', antigen_type: 'LNP', segment_choice: '末列全文', day_relative: 0, remark: '完整备注' }
    for (const [index, template] of tables.entries()) {
      const { cells, table, tooltips } = await renderTable(template, row, false)
      assert.equal(table.inert, undefined)
      assert.equal(table['scrollbar-tabindex'], 0)
      assert.equal(table['show-overflow-tooltip'], true)
      for (const { label, node } of cells) {
        assert.notEqual(label, '操作')
        assert.equal(node.type, 'span', label)
        assert.ok(!Object.keys(node.props ?? {}).some(key => /^on[A-Z]/.test(key)), label)
      }
      const text = cells.map(({ node }) => node.children)
      if (index === 0) {
        assert.ok(text.includes(row.antigen_name))
        assert.ok(text.includes(row.segment_choice))
        const other = await renderTable(template, { ...row, antigen_type: '' }, false)
        assert.equal(other.cells.length, cells.length - 5)
      } else {
        assert.ok(text.includes('完整显示名称'))
        assert.ok(text.includes('0'))
        assert.equal(tooltips[0].content, row.remark)
        assert.equal(cells.at(-1).node.props.tabindex, 0)
        const labels = cells.map(({ label }) => label)
        for (const name of ['LNP定容体积', '脂质体', '其它添加组分', 'RNA种类', '区段选择']) {
          assert.ok(labels.includes(name), name)
        }
        assert.ok(text.includes(row.segment_choice))
        const other = await renderTable(template, { ...row, antigen_type: '' }, false)
        assert.equal(other.cells.length, cells.length - 5)
        const hidden = other.cells.map(({ label }) => label)
        for (const name of ['LNP定容体积', '脂质体', '其它添加组分', 'RNA种类', '区段选择']) {
          assert.equal(hidden.includes(name), false, name)
        }
      }
      const edit = await renderTable(template, row, true)
      assert.equal(edit.cells.at(-1).label, '操作')
      assert.equal(edit.cells.length, cells.length + 1)
      assert.ok(edit.cells.some(({ node }) => node.props['onUpdate:modelValue']))
      assert.ok(edit.cells.some(({ node }) => index === 0 ? node.props.onPaste : node.props.onChange))
      if (index === 1) {
        const segment = edit.cells.find(({ label }) => label === '区段选择')
        assert.equal(segment.node.type, 'span')
        assert.equal(segment.node.children, row.segment_choice)
        assert.equal(segment.node.props?.['onUpdate:modelValue'], undefined)
      }
    }
  })
}
