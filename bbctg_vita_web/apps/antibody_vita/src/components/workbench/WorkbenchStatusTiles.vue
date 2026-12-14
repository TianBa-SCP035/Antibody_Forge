<script setup>
defineProps({
  items: { type: Array, required: true },
  stats: { type: Object, required: true },
  active: { type: String, default: '' },
  singleRow: Boolean,
})
defineEmits(['select'])
</script>

<template>
  <section class="workbench-panel">
    <div class="stats-strip" :class="{ 'single-row': singleRow }">
      <button
        v-for="item in items"
        :key="item.status"
        type="button"
        class="stat-tile stat-tile-interactive"
        :class="[item.tone, { 'stat-tile-active': active === item.status }]"
        :aria-pressed="active === item.status"
        @click="$emit('select', item.status)"
      >
        <span class="stat-copy">
          <span class="stat-label">{{ item.status }}</span>
          <small>{{ item.hint }}</small>
        </span>
        <strong class="stat-value">{{ stats[item.status] || 0 }}</strong>
      </button>
    </div>
  </section>
</template>

<style scoped src="./workbenchPanel.css"></style>
<style scoped>
.stats-strip {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 160px), 1fr));
}

.single-row {
  grid-template-columns: none;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
}

@media (max-width: 768px) {
  .single-row { gap: 6px; }
  .single-row .stat-tile { gap: 4px; padding: 8px 6px 8px 8px; }
  .single-row .stat-label { font-size: 12px; }
  .single-row .stat-copy small { font-size: 10px; line-height: 14px; }
  .single-row .stat-value { font-size: 16px; }
}
</style>
