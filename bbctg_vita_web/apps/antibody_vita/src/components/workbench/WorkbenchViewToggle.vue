<template>
  <el-button
    class="list-filter-action-button view-toggle-button"
    :class="{ 'is-excel': isExcel }"
    :title="title"
    @click="$emit('toggle')"
    @contextmenu="onContextMenu"
  >
    <el-icon><ViewIcon /></el-icon>
    <span>视图</span>
  </el-button>
</template>

<script>
import { View as ViewIcon } from '@element-plus/icons-vue'
import { ElButton, ElIcon } from 'element-plus'

import { EXCEL_VIEW, WORKBENCH_VIEW } from './viewMode'

export default {
  name: 'WorkbenchViewToggle',
  components: { ElButton, ElIcon, ViewIcon },
  props: {
    modelValue: { type: String, default: WORKBENCH_VIEW },
    columnResetEnabled: { type: Boolean, default: true },
  },
  emits: ['toggle', 'reset-columns'],
  computed: {
    isExcel() {
      return this.modelValue === EXCEL_VIEW
    },
    title() {
      if (!this.columnResetEnabled) {
        return this.isExcel ? '当前为 Excel。点击切换到工作台。' : '当前为工作台。点击切换到 Excel。'
      }
      if (this.isExcel) {
        return '当前为 Excel。Shift 拖列表头可调列顺序，右键此按钮恢复默认。点击切换到工作台。'
      }
      return '当前为工作台。Shift 拖列表头可调列顺序，右键此按钮恢复默认列序和显示字段。点击切换到 Excel。'
    },
  },
  methods: {
    onContextMenu(event) {
      if (!this.columnResetEnabled) return
      event.preventDefault()
      this.$emit('reset-columns')
    },
  },
}
</script>

<style scoped>
.view-toggle-button.is-excel {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-5);
}
</style>
