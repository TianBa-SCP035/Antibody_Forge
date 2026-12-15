<script setup lang="ts">
import { ElCard, ElEmpty } from 'element-plus';

import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue';

defineProps<{
  title: string;
  subtitle: string;
}>();
</script>

<template>
  <div class="workbench-list-page">
    <WorkbenchPageHeader :title="title" :subtitle="subtitle" />
    <ElCard class="list-table-card" shadow="never">
      <ElEmpty :description="`${title}尚未开放`" />
    </ElCard>
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
