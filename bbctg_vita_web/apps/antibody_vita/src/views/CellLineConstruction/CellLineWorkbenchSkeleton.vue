<script setup lang="ts">
import { ElCard, ElEmpty, ElTable, ElTableColumn } from 'element-plus';

defineProps<{
  title: string;
  subtitle: string;
}>();
</script>

<template>
  <div class="cell-line-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">{{ title }}</h1>
        <p class="page-subtitle">{{ subtitle }}</p>
      </div>
      <div class="header-actions">
        <span class="total-count">共 0 条</span>
      </div>
    </div>

    <section class="workbench-panel">
      <div class="stats-strip">
        <div class="stat-tile">
          <span class="stat-label">全部</span>
          <strong class="stat-value">0</strong>
        </div>
      </div>
    </section>

    <div class="filter-strip list-filter-controls">
      <span class="filter-placeholder">筛选与操作将在接口就绪后接入</span>
    </div>

    <el-card class="list-table-card" shadow="never">
      <el-table
        class="list-data-table"
        :data="[]"
        size="large"
        empty-text=" "
      >
        <el-table-column prop="code" label="编号" min-width="140" />
        <el-table-column prop="name" label="名称" min-width="180" />
        <el-table-column prop="status" label="状态" min-width="120" />
        <el-table-column prop="updated_at" label="更新时间" min-width="160" />
        <template #empty>
          <ElEmpty description="暂无数据，后端接口接入后在此展示列表" />
        </template>
      </el-table>
    </el-card>
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>

<style scoped>
.cell-line-page {
  display: flex;
  flex-direction: column;
  gap: var(--list-page-gap, 12px);
  padding: var(--list-page-padding, 16px);
  background: var(--list-page-bg, var(--el-fill-color-light));
  min-height: 100%;
  box-sizing: border-box;
}

.filter-placeholder {
  color: var(--el-text-color-secondary);
  font-size: var(--list-filter-font-size, 14px);
  line-height: var(--list-filter-control-height, 32px);
}
</style>
