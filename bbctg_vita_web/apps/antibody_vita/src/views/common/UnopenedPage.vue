<script lang="ts" setup>
defineOptions({ name: 'UnopenedPage' });
</script>

<template>
  <p class="unopened-page">这一页还没开放。</p>
</template>

<style scoped>
.unopened-page {
  margin: 0;
  padding: 24px;
  color: var(--el-text-color-primary);
  font-size: 14px;
}
</style>
