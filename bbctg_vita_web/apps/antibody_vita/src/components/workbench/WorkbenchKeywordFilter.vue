<script setup>
import { Refresh, Search } from '@element-plus/icons-vue'
import { ElButton, ElInput } from 'element-plus'

const keyword = defineModel({ type: String, required: true })
defineProps({ placeholder: { type: String, required: true } })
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
    <div class="list-filter-actions">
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
