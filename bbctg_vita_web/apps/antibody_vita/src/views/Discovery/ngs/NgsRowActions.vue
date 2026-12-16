<template>
  <WorkbenchRowActionGroup>
    <el-button
      class="list-table-action-btn handoff-btn"
      type="success"
      plain
      :icon="CopyDocument"
      :disabled="!canEdit || Boolean(row.synthesis_order_id)"
      :title="handoffTitle"
      @click="$emit('handoff', row)"
    >
      {{ row.synthesis_order_id ? '已送合成' : '送合成' }}
    </el-button>
    <el-button
      class="list-table-action-btn"
      type="warning"
      plain
      :icon="Delete"
      :disabled="!canEdit || Boolean(row.synthesis_order_id)"
      :title="deleteTitle"
      @click="$emit('delete', row)"
    >
      删除
    </el-button>
  </WorkbenchRowActionGroup>
</template>

<script>
import { CopyDocument, Delete } from '@element-plus/icons-vue'
import { ElButton } from 'element-plus'

import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'

export default {
  name: 'NgsRowActions',
  components: { ElButton, WorkbenchRowActionGroup },
  props: {
    row: { type: Object, required: true },
    canEdit: { type: Boolean, default: false },
  },
  emits: ['delete', 'handoff'],
  setup() {
    return { CopyDocument, Delete }
  },
  computed: {
    deleteTitle() {
      if (!this.canEdit) return '您没有权限删除测序单'
      return this.row.synthesis_order_id ? '已送合成，不能删除' : ''
    },
    handoffTitle() {
      if (!this.canEdit) return '您没有权限送合成'
      if (this.row.synthesis_order_id) return `已交接到合成与验证 ${this.row.synthesis_order_id}`
      return '按送合成转码新建一条合成与验证单'
    },
  },
}
</script>

<style scoped>
.handoff-btn {
  width: 94px;
}
</style>
