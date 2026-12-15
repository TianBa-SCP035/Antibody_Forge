<script setup>
import { ElOption, ElPagination, ElSelect } from 'element-plus'
import { nextTick } from 'vue'

defineProps({
  query: { type: Object, required: true },
  total: { type: Number, required: true },
  pageSizes: { type: Array, default: () => [20, 50, 100, 200, 500] },
  totalUnit: { type: String, default: '' },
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
    :layout="`${totalUnit ? 'slot' : 'total, sizes'}, prev, pager, next${showJumper ? ', jumper' : ''}`"
    @update:current-page="changePage"
    @update:page-size="changeSize"
  >
    <template v-if="totalUnit">
      <span class="el-pagination__total">共 {{ total }} {{ totalUnit }}</span>
      <ElSelect
        class="unit-sizes"
        :model-value="query.limit"
        :aria-label="`每页${totalUnit}数`"
        @change="changeSize"
      >
        <ElOption v-for="size in pageSizes" :key="size" :value="size" :label="`${size}${totalUnit}/页`" />
      </ElSelect>
    </template>
  </ElPagination>
</template>

<style scoped>
.list-pagination {
  flex-wrap: wrap;
  row-gap: 6px;
}

.unit-sizes {
  width: 112px;
  margin-right: 12px;
}

/* 带跳页的完整分页沿用 list-page-surface 的左对齐和间距。 */
.compact-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}
</style>
