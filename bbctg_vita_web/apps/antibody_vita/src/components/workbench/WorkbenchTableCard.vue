<script setup>
import { ElCard } from 'element-plus'

import WorkbenchPagination from './WorkbenchPagination.vue'

defineProps({
  query: { type: Object, required: true },
  total: { type: Number, required: true },
  pageSizes: { type: Array, default: undefined },
  totalUnit: { type: String, default: '' },
  showJumper: { type: Boolean, default: true },
  showWhenEmpty: Boolean,
})
defineEmits(['size-change', 'current-change'])
</script>

<template>
  <ElCard shadow="never" class="list-table-card">
    <slot />
    <WorkbenchPagination
      :query="query"
      :total="total"
      :page-sizes="pageSizes"
      :total-unit="totalUnit"
      :show-jumper="showJumper"
      :show-when-empty="showWhenEmpty"
      @size-change="$emit('size-change', $event)"
      @current-change="$emit('current-change', $event)"
    />
  </ElCard>
</template>

<style scoped>
.list-table-card {
  container-type: inline-size;
  min-width: 0;
}

/* 固定列比可视区还宽时，让操作随表格一起横向滚动。 */
@container (max-width: 480px) {
  .list-table-card :deep(.list-data-table .el-table-fixed-column--right),
  .list-table-card :deep(.list-data-table .el-table-fixed-column--left) {
    /* Element Plus 固定单元格的 sticky 规则会盖住窄屏上的首列或操作按钮。 */
    position: static !important;
  }

  .list-table-card :deep(.el-pager) {
    flex-wrap: wrap;
    justify-content: flex-start;
  }
}
</style>
