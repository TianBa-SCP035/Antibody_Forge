<script setup>
import { computed } from 'vue'

const props = defineProps({
  items: { type: Array, required: true },
  stats: { type: Object, required: true },
  active: { type: [String, Array], default: '' },
  singleRow: Boolean,
})
defineEmits(['select'])
const selected = computed(() => Array.isArray(props.active) ? props.active : [props.active])
</script>

<template>
  <section class="workbench-panel">
    <div class="stats-strip" :class="{ 'single-row': singleRow }">
      <button
        v-for="item in items"
        :key="item.status"
        type="button"
        class="stat-tile stat-tile-interactive"
        :class="[item.tone, { 'stat-tile-active': selected.includes(item.status) }]"
        :aria-pressed="selected.includes(item.status)"
        :title="item.hint"
        @click="$emit('select', item.status)"
      >
        <span class="stat-copy">
          <span class="stat-label">{{ item.label || item.status }}</span>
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
  grid-template-columns: var(--tile-columns, repeat(auto-fit, minmax(min(100%, 160px), 1fr)));
}

.single-row {
  grid-template-columns: none;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
}

@media (max-width: 768px) {
  .stats-strip,
  .single-row {
    grid-auto-flow: row;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 132px), 1fr));
    gap: 6px;
  }
  .single-row .stat-tile { gap: 4px; padding: 8px 6px 8px 8px; }
  .single-row .stat-copy small { line-height: 16px; }
  .single-row .stat-value { font-size: 16px; }
}
</style>
