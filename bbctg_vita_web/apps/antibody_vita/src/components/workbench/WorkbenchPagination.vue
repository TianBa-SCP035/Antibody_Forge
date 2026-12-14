<script setup>
import { ElPagination } from 'element-plus'
import { nextTick } from 'vue'

defineProps({
  query: { type: Object, required: true },
  total: { type: Number, required: true },
  pageSizes: { type: Array, default: () => [20, 50, 100] },
  showJumper: Boolean,
  showWhenEmpty: Boolean,
})
const emit = defineEmits(['current-change', 'size-change'])

// 换每页条数由列表回到第一页，忽略分页器同一轮自动修正旧页码的事件。
let resizing = false
async function changeSize(size) {
  resizing = true
  emit('size-change', size)
  await nextTick()
  resizing = false
}

function changePage(page) {
  if (!resizing) emit('current-change', page)
}
</script>

<template>
  <ElPagination
    v-show="total > 0 || showWhenEmpty"
    class="list-pagination"
    :class="{ 'compact-pagination': !showJumper }"
    :current-page="query.page"
    :page-size="query.limit"
    :total="total"
    :page-sizes="pageSizes"
    :layout="showJumper ? 'total, sizes, prev, pager, next, jumper' : 'total, sizes, prev, pager, next'"
    @update:current-page="changePage"
    @update:page-size="changeSize"
  />
</template>

<style scoped>
.list-pagination {
  flex-wrap: wrap;
  row-gap: 6px;
}

/* 带跳页的完整分页沿用 list-page-surface 的左对齐和间距。 */
.compact-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}
</style>
