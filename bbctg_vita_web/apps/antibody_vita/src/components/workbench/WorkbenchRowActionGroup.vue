<template>
  <div class="action-cell" :class="{ 'is-compact': compact, 'is-inline': inline }" @click.stop>
    <el-button-group>
      <slot />
    </el-button-group>
  </div>
</template>

<script>
import { ElButtonGroup } from 'element-plus'

export default {
  name: 'WorkbenchRowActionGroup',
  components: { ElButtonGroup },
  props: {
    compact: Boolean,
    inline: Boolean,
  },
}
</script>

<style scoped>
.action-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
}

.is-compact {
  justify-content: flex-end;
}

.is-inline {
  width: auto;
  flex: none;
  justify-content: flex-start;
}

.action-cell :deep(.el-button-group) {
  display: inline-flex;
  flex-wrap: nowrap;
  vertical-align: middle;
}

.is-compact :deep(.el-button.list-table-action-btn) {
  height: 24px;
  min-height: 24px;
  min-width: 0;
  padding: 0 6px;
  font-size: 12px;
  line-height: 1;
  white-space: nowrap;
}

.is-compact :deep(.el-button .el-icon) {
  font-size: 12px;
  width: 12px;
  height: 12px;
}

.is-compact :deep(.el-button .el-icon + span) {
  margin-left: 2px;
}
</style>
