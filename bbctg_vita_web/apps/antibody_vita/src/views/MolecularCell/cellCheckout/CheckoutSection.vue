<script setup>
import { Download, Refresh } from '@element-plus/icons-vue'
import { ElButton, ElRadioButton, ElRadioGroup } from 'element-plus'

defineProps({
  title: { type: String, required: true },
  status: { type: String, required: true },
  loading: Boolean,
  loaded: Boolean,
  exporting: Boolean,
  selectedCount: { type: Number, required: true },
})
defineEmits(['filter', 'export', 'refresh'])
</script>

<template>
  <section class="checkout-block">
    <header>
      <h2>{{ title }}</h2>
      <div class="actions">
        <ElRadioGroup :model-value="status" :aria-label="`${title}出库状态`" @change="$emit('filter', $event)">
          <ElRadioButton value="">全部</ElRadioButton>
          <ElRadioButton v-for="value in ['待审核', '已通过', '已驳回']" :key="value" :value="value">
            {{ value }}
          </ElRadioButton>
        </ElRadioGroup>
        <ElButton type="primary" plain :icon="Download" :loading="exporting" :disabled="!loaded || loading" @click="$emit('export')">
          导出选中{{ selectedCount ? `（${selectedCount}）` : '' }}
        </ElButton>
        <ElButton :icon="Refresh" :loading="loading" @click="$emit('refresh')">刷新</ElButton>
      </div>
    </header>
    <p v-if="!loading && !loaded" role="alert">{{ title }}出库申请加载失败，请点击刷新重试。</p>
    <slot v-else />
  </section>
</template>

<style scoped>
.checkout-block {
  min-width: 0;
  max-width: 100%;
}

.checkout-block + .checkout-block {
  margin-top: var(--list-page-gap);
}

header,
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  min-width: 0;
  max-width: 100%;
}

header {
  justify-content: space-between;
  margin-bottom: 10px;
}

h2 {
  min-width: 0;
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 16px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

p {
  min-width: 0;
  max-width: 100%;
  margin: 0;
  padding: 16px;
  border-radius: var(--list-surface-radius);
  background: var(--list-surface-bg);
  color: var(--el-text-color-secondary);
  font-size: 14px;
  overflow-wrap: anywhere;
}

.actions :deep(.el-radio-group) {
  display: inline-flex;
  flex-wrap: wrap;
  max-width: 100%;
}

.actions :deep(.el-button) {
  max-width: 100%;
}

.checkout-block :deep(.list-table-card),
.checkout-block :deep(.el-table) {
  min-width: 0;
  max-width: 100%;
}

.actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.actions :deep(.el-radio-button__inner) {
  padding: 7px 10px;
  font-size: 13px;
}
</style>
