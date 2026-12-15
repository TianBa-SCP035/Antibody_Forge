import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

function source(file) {
  return readFileSync(new URL(file, import.meta.url), 'utf8')
}

test('三个列表在每页 50 条及以上锁表头，操作列固定，筛选胶囊在查询前', () => {
  for (const file of ['LnpOrderList.vue', 'MrnaLibrary.vue', 'LnpWeekly.vue']) {
    const text = source(file)
    assert.match(text, /'is-list-table-locked': listTableLocked/, file)
    assert.match(text, /listTableLockMixin/, file)
    assert.match(text, /ref="listTableBody"/, file)
    assert.match(text, /:height="listTableHeight"/, file)
    assert.match(text, /<template #conditions>[\s\S]*WorkbenchHeaderFilterChip/, file)
    assert.doesNotMatch(text, /page-sizes/, file)
    assert.match(text, /label="操作" fixed="right"/, file)
  }
  assert.match(source('LnpOrderList.vue'), /size="min\(640px, 100vw\)"/)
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
