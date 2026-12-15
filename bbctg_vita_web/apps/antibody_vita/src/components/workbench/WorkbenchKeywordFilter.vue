<script setup>
import { Refresh, Search, Tools } from '@element-plus/icons-vue'
import { ElButton, ElIcon, ElInput } from 'element-plus'

const keyword = defineModel({ type: String, required: true })
const advanced = defineModel('advanced', { type: Boolean, default: false })
defineProps({
  placeholder: { type: String, required: true },
  advancedTitle: { type: String, default: '' },
})
defineEmits(['search', 'reset'])
</script>

<template>
  <div class="filter-strip list-filter-controls">
    <ElInput
      v-model="keyword"
      class="filter-keyword"
      clearable
      :placeholder="placeholder"
      :aria-label="placeholder"
      @keyup.enter="!$event.isComposing && $emit('search')"
      @clear="$emit('search')"
    />
    <slot name="conditions" />
    <div class="list-filter-actions">
      <button
        v-if="advancedTitle"
        type="button"
        class="list-advanced-trigger"
        :class="{ 'is-active': advanced }"
        :aria-expanded="advanced"
        :title="advancedTitle"
        @click="advanced = !advanced"
      >
        <ElIcon><Tools /></ElIcon>
      </button>
      <ElButton
        class="list-filter-action-button"
        type="primary"
        :icon="Search"
        title="右键清空筛选"
        @click="$emit('search')"
        @contextmenu.prevent="$emit('reset')"
      >查询</ElButton>
      <ElButton class="list-filter-action-button" :icon="Refresh" @click="$emit('reset')">重置</ElButton>
    </div>
    <slot />
  </div>
</template>

<style scoped>
.filter-keyword {
  width: min(320px, 100%);
}
</style>
