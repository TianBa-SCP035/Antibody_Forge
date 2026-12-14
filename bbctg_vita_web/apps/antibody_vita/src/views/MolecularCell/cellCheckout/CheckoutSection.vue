<script setup>
defineProps({
  title: { type: String, required: true },
})
</script>

<template>
  <section class="checkout-block">
    <header>
      <h2>{{ title }}</h2>
      <div class="actions"><slot name="actions" /></div>
    </header>
    <slot />
  </section>
</template>

<style scoped>
.checkout-block + .checkout-block {
  margin-top: var(--list-page-gap);
}

header,
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

header {
  justify-content: space-between;
  margin-bottom: 10px;
}

h2 {
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 16px;
  font-weight: 600;
}

.actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
</style>
