import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { WORKBENCH_COLUMNS } from './lnpOrderColumns.js'

function source(file) {
  return readFileSync(new URL(file, import.meta.url), 'utf8')
}

test('mRNA 库页头保留常用操作，模板和批量出入库集中展开，工作台不铺输入框', () => {
  const text = source('MrnaLibrary.vue')
  const header = text.match(/<WorkbenchPageHeader\b[\s\S]*?<\/WorkbenchPageHeader>/)[0]
  const ops = text.match(/<AdvancedOpsBar v-model="showAdvancedOps">[\s\S]*?<\/AdvancedOpsBar>/)[0]
  assert.match(header, /@click="showAdvancedOps = !showAdvancedOps"/)
  assert.match(header, /qcBatchVisible = true[\s\S]*exportSelected[\s\S]*createStock/)
  assert.doesNotMatch(header, /<ElUpload|downloadStockTemplate|downloadCheckoutTemplate/)
  assert.match(ops, /downloadStockTemplate[\s\S]*uploadStockSheet[\s\S]*downloadCheckoutTemplate[\s\S]*uploadCheckoutSheet/)
  assert.doesNotMatch(text.match(/<ElTable\b[\s\S]*?<\/ElTable>/)[0], /<El(Input|Select|DatePicker)\b|<WorkbenchDrawerField\b/)
})

test('三个列表在每页 50 条及以上锁表头，操作列固定，筛选胶囊在查询前', () => {
  for (const file of ['LnpOrderList.vue', 'MrnaLibrary.vue', 'LnpWeekly.vue']) {
    const text = source(file)
    assert.match(text, /'is-list-table-locked': listTableLocked/, file)
    assert.match(text, /listTableLockMixin/, file)
    assert.match(text, /ref="listTableBody"/, file)
    assert.match(text, /:height="listTableHeight"/, file)
    assert.match(text, /<template #conditions>[\s\S]*WorkbenchHeaderFilterChip/, file)
    assert.doesNotMatch(text, /page-sizes/, file)
    if (file === 'LnpOrderList.vue') {
      assert.equal(WORKBENCH_COLUMNS.at(-1).key, 'actions')
      assert.equal(WORKBENCH_COLUMNS.at(-1).fixed, 'right')
    } else assert.match(text, /label="操作" fixed="right"/, file)
  }
  assert.match(source('LnpOrderList.vue'), /size="min\(560px, 100vw\)"/)
  assert.match(source('LnpOrderList.vue'), /label-width="92px"/)
  const stock = source('MrnaLibrary.vue')
  assert.match(stock, /按上传表格逐行入库，不是当前列表/)
  assert.match(stock, /按上传表格逐行申请出库，不是当前列表/)
  assert.doesNotMatch(stock, /listTableHeight: 480/)
  const weekly = source('LnpWeekly.vue')
  assert.match(weekly, /勾选和导出针对本页已确认的行，导过一次还能再导/)
  assert.match(weekly, /与清单勾选无关/)
  assert.match(weekly, /这一周还有 \$\{this\.pendingReturnRows\.length\} 行未回库/)
  assert.match(weekly, /不看清单勾选/)
})
