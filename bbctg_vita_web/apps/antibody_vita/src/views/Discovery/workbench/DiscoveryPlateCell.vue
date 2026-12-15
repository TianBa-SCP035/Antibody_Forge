<script setup>
import { ElButton } from 'element-plus'
import { plateCellText, plateViewKeys } from './discoveryColumns'

defineProps({ value: { type: String, default: '' } })
defineEmits(['view'])
</script>

<template>
  <div class="plate-cell">
    <span class="plate-text">{{ plateCellText(value) }}</span>
    <ElButton
      v-if="plateViewKeys(value).length"
      link
      type="primary"
      title="查看关联检测单"
      @mousedown.stop
      @dblclick.stop
      @click.stop="$emit('view')"
    >查看</ElButton>
  </div>
</template>

<style scoped>
.plate-cell {
  display: flex;
  gap: 6px;
  align-items: flex-start;
}
.plate-text {
  flex: 1;
  min-width: 0;
  line-height: 1.4;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  text-align: left;
}
.plate-cell .el-button {
  flex-shrink: 0;
  user-select: none;
}
</style>
