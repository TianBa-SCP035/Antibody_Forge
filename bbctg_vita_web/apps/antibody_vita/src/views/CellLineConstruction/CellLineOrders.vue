<script setup lang="ts">
import type { CellLineOrder, CellLineOrderSort } from '#/api/cellLineOrders';

import { onMounted, ref } from 'vue';
import { CaretBottom, InfoFilled, Plus, Refresh } from '@element-plus/icons-vue';
import {
  ElButton,
  ElCard,
  ElEmpty,
  ElIcon,
  ElPagination,
  ElTable,
  ElTableColumn,
  ElTooltip,
} from 'element-plus';

import { fetchCellLineOrders } from '#/api/cellLineOrders';
import { notifyApiError } from '#/api/errors';
import { createLatestRequest } from '#/utils/latestRequest';

import CellLineOrderDialog from './CellLineOrderDialog.vue';
import { nextOrderSort, orderFields } from './orderFields';

const orders = ref<CellLineOrder[]>([]);
const total = ref(0);
const page = ref(1);
const sort = ref<CellLineOrderSort | null>(null);
const pageSize = 20;
const loading = ref(false);
const failed = ref(false);
const dialogVisible = ref(false);
const request = createLatestRequest();

async function loadOrders(nextPage: number, nextSort = sort.value) {
  const isLatest = request.begin();
  loading.value = true;
  try {
    const result = await fetchCellLineOrders(nextPage, pageSize, nextSort);
    if (!isLatest()) return;
    orders.value = result.items;
    total.value = result.total;
    page.value = nextPage;
    sort.value = nextSort;
    failed.value = false;
  } catch (error) {
    if (!isLatest()) return;
    failed.value = true;
    notifyApiError(error, { fallback: '订单加载失败，请刷新列表' });
  } finally {
    if (isLatest()) loading.value = false;
  }
}

onMounted(() => loadOrders(1));
</script>

<template>
  <div class="workbench-list-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">细胞下单</h1>
        <p class="page-subtitle">每日 16:00 截止，超过截止时间的订单次日处理</p>
      </div>
      <div class="header-actions">
        <span class="total-count">共 {{ total }} 条</span>
        <ElButton :icon="Refresh" :loading="loading" @click="loadOrders(page)">
          刷新
        </ElButton>
        <ElButton type="primary" :icon="Plus" @click="dialogVisible = true">
          下单
        </ElButton>
      </div>
    </div>

    <ElCard class="list-table-card" shadow="never">
      <ElTable
        v-loading="loading"
        :data="orders"
        class="list-data-table"
        size="large"
        row-key="id"
        max-height="calc(100vh - 310px)"
        scrollbar-always-on
        show-overflow-tooltip
      >
        <ElTableColumn
          v-for="field in orderFields"
          :key="field.key"
          :prop="field.key"
          :label="field.label"
          :min-width="field.width"
          :fixed="field.key === 'target'"
        >
          <template #header>
            <span v-if="field.key === 'remarks'">{{ field.label }}</span>
            <button
              v-else
              type="button"
              class="sort-header"
              :class="{ 'is-sorted': sort?.sort_field === field.key }"
              :aria-label="sort?.sort_field === field.key
                ? `${field.label}，${sort.sort_dir === 'asc' ? '当前升序，点击降序' : '当前降序，点击取消排序'}`
                : `${field.label}，点击升序排列`"
              @click.stop="loadOrders(1, nextOrderSort(field.key, sort))"
            >
              <span v-if="field.required" class="required-mark">*</span>
              <ElTooltip v-if="field.hint" :content="`${field.label}（${field.hint}）`" placement="top">
                <span class="column-hint">{{ field.label }} <ElIcon><InfoFilled /></ElIcon></span>
              </ElTooltip>
              <template v-else>{{ field.label }}</template>
              <ElIcon
                class="order-sort-icon"
                :class="{ 'is-ascending': sort?.sort_field === field.key && sort.sort_dir === 'asc' }"
              >
                <CaretBottom />
              </ElIcon>
            </button>
          </template>
        </ElTableColumn>
        <template #empty>
          <ElEmpty
            v-if="!loading"
            :description="failed ? '订单加载失败，请点击「刷新」重试' : '暂无订单，点击右上角「下单」填写信息'"
          />
        </template>
      </ElTable>
      <ElPagination
        class="list-pagination"
        layout="prev, pager, next"
        hide-on-single-page
        :current-page="page"
        :page-size="pageSize"
        :total="total"
        :disabled="loading"
        @current-change="loadOrders"
      />
    </ElCard>
    <CellLineOrderDialog v-model="dialogVisible" @created="loadOrders(1, null)" />
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>

<style scoped>
.sort-header,
.column-hint {
  display: inline-flex;
  gap: 4px;
  align-items: center;
}

.sort-header {
  width: 100%;
  padding: 0;
  font: inherit;
  color: inherit;
  cursor: pointer;
  background: none;
  border: 0;
}

.order-sort-icon {
  flex: none;
  opacity: 0;
}

.list-data-table :deep(th:hover .order-sort-icon),
.sort-header:focus-visible .order-sort-icon,
.sort-header.is-sorted .order-sort-icon {
  color: var(--el-color-primary);
  opacity: 1;
}

.order-sort-icon.is-ascending {
  transform: rotate(180deg);
}

@media (hover: none) {
  .order-sort-icon {
    opacity: 1;
  }
}

.column-hint .el-icon {
  color: var(--el-text-color-secondary);
}

.required-mark {
  color: var(--el-color-danger);
}
</style>
