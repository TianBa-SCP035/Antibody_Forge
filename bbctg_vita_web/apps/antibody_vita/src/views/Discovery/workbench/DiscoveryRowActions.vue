<template>
  <div class="action-cell" @click.stop>
    <el-button-group>
      <el-button
        class="list-table-action-btn"
        type="primary"
        plain
        :icon="Document"
        @click="$emit('detail', row)"
      >
        详情
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="success"
        plain
        :icon="CopyDocument"
        :class="{ 'no-permission-btn': !canHandoff }"
        :title="!canHandoff ? '您没有权限交接安排' : '交接至文库构建'"
        @click="$emit('handoff', row)"
      >
        交接
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="primary"
        plain
        :icon="Box"
        title="留存细胞冻存入库"
        @click="$emit('freeze', row)"
      >
        冻存
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="warning"
        plain
        :icon="Delete"
        :class="{ 'no-permission-btn': !canEdit }"
        :title="!canEdit ? '您没有权限删除安排' : ''"
        @click="$emit('delete', row)"
      >
        删除
      </el-button>
    </el-button-group>
  </div>
</template>

<script>
import { Box, CopyDocument, Delete, Document } from '@element-plus/icons-vue'
import { ElButton, ElButtonGroup } from 'element-plus'

export default {
  name: 'DiscoveryRowActions',
  components: { ElButton, ElButtonGroup },
  props: {
    row: { type: Object, required: true },
    canEdit: { type: Boolean, default: false },
    canHandoff: { type: Boolean, default: false },
  },
  emits: ['detail', 'handoff', 'delete', 'freeze'],
  setup() {
    return { Box, CopyDocument, Delete, Document }
  },
}
</script>

<style scoped>
.action-cell {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  width: 100%;
}

/* 只缩发现工作台这一组，不改全局 list-table-action-btn。文案、图标、颜色不变。 */
.action-cell :deep(.el-button-group) {
  display: inline-flex;
  flex-wrap: nowrap;
  vertical-align: middle;
}

.action-cell :deep(.el-button.list-table-action-btn) {
  height: 24px;
  min-height: 24px;
  min-width: 0;
  padding: 0 6px;
  font-size: 12px;
  line-height: 1;
  white-space: nowrap;
}

.action-cell :deep(.el-button .el-icon) {
  font-size: 12px;
  width: 12px;
  height: 12px;
}

.action-cell :deep(.el-button .el-icon + span) {
  margin-left: 2px;
}
</style>
