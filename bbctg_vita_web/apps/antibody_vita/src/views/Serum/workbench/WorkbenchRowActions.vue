<template>
  <WorkbenchRowActionGroup>
    <el-button
      class="list-table-action-btn"
      type="primary"
      plain
      :icon="row.aligned_locked ? ViewIcon : Document"
      :title="row.aligned_locked ? '左键查看详情，右键进入编辑' : '查看方案'"
      @click="$emit(row.aligned_locked ? 'view' : 'scheme', row)"
      @contextmenu="onDetailContextMenu"
    >
      {{ row.aligned_locked ? '详情' : '方案' }}
    </el-button>
    <el-button
      class="list-table-action-btn"
      plain
      :icon="CopyDocument"
      :class="{ 'no-permission-btn': !canCopy }"
      :title="!canCopy ? '您没有权限复制工作台记录' : ''"
      @click="$emit('copy', row)"
    >
      复制
    </el-button>
    <el-button
      class="list-table-action-btn"
      :type="row.aligned_locked ? 'default' : 'danger'"
      plain
      :icon="row.aligned_locked ? Bottom : Delete"
      :class="{ 'no-permission-btn': !(row.aligned_locked ? canUnlist : canDelete) }"
      :title="!(row.aligned_locked ? canUnlist : canDelete) ? '您没有权限执行此操作' : ''"
      @click="$emit(row.aligned_locked ? 'unlist' : 'delete', row)"
    >
      {{ row.aligned_locked ? '下架' : '删除' }}
    </el-button>
  </WorkbenchRowActionGroup>
</template>

<script>
import {
  Bottom,
  CopyDocument,
  Delete,
  Document,
  View as ViewIcon,
} from '@element-plus/icons-vue'
import { ElButton } from 'element-plus'

import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'

export default {
  name: 'WorkbenchRowActions',
  components: { ElButton, WorkbenchRowActionGroup },
  props: {
    row: { type: Object, required: true },
    canCopy: { type: Boolean, default: false },
    canDelete: { type: Boolean, default: false },
    canUnlist: { type: Boolean, default: false },
  },
  emits: ['scheme', 'view', 'edit', 'copy', 'delete', 'unlist'],
  setup() {
    return { Bottom, CopyDocument, Delete, Document, ViewIcon }
  },
  methods: {
    onDetailContextMenu(event) {
      if (!this.row.aligned_locked) return
      event.preventDefault()
      this.$emit('edit', this.row)
    },
  },
}
</script>
