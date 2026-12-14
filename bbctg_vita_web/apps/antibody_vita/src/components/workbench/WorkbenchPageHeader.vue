<script setup>
defineProps({
  title: { type: String, required: true },
  subtitle: { type: String, default: '' },
  total: { type: Number, default: undefined },
  summary: { type: String, default: '' },
})
</script>

<template>
  <header class="page-header-band">
    <div class="title-group">
      <h1 class="page-title">{{ title }}</h1>
      <p v-if="subtitle" class="page-subtitle">{{ subtitle }}</p>
      <slot name="extra" />
    </div>
    <div v-if="summary || total != null || $slots.default" class="header-actions">
      <span v-if="summary" class="total-count">{{ summary }}</span>
      <span v-else-if="total != null" class="total-count">共 {{ total }} 条</span>
      <slot />
    </div>
  </header>
</template>

<style scoped src="./workbenchPanel.css"></style>
<style scoped>
.page-header-band {
  flex-wrap: wrap;
  gap: var(--list-page-gap) 16px;
}

.title-group {
  flex: 1 1 240px;
  max-width: 100%;
  overflow-wrap: anywhere;
}

.header-actions {
  flex-shrink: 1;
  flex-wrap: wrap;
  justify-content: flex-end;
  max-width: 100%;
}

.header-actions :slotted(.action-pair) {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  max-width: 100%;
}

.total-count {
  white-space: normal;
}

@media (max-width: 768px) {
  .title-group {
    flex-basis: auto;
  }
}
</style>
