<template>
  <WorkbenchRowActionGroup>
    <el-button
      v-if="showDetail"
      class="list-table-action-btn"
      type="primary"
      plain
      :icon="View"
      title="查看工单详情"
      @click="$emit('detail', row)"
    >
      详情
    </el-button>
    <el-button
      class="list-table-action-btn"
      type="primary"
      plain
      :icon="Document"
      :disabled="!canView"
      :title="!canView ? '您没有权限查看文库质检' : ''"
      @click="$emit('qc', row)"
    >
      质检
    </el-button>
    <el-button
      class="list-table-action-btn"
      type="success"
      plain
      :icon="CopyDocument"
      :disabled="!canHandoffThis"
      :title="handoffTitle"
      @click="$emit('handoff', row)"
    >
      交接
    </el-button>
    <el-button
      class="list-table-action-btn"
      type="warning"
      plain
      :icon="Delete"
      :disabled="!canEdit"
      :title="!canEdit ? '您没有权限删除工单' : ''"
      @click="$emit('delete', row)"
    >
      删除
    </el-button>
  </WorkbenchRowActionGroup>
</template>

<script>
import { CopyDocument, Delete, Document, View } from '@element-plus/icons-vue'
import { ElButton } from 'element-plus'

import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'

export default {
  name: 'LibraryRowActions',
  components: { ElButton, WorkbenchRowActionGroup },
  props: {
    row: { type: Object, required: true },
    canEdit: { type: Boolean, default: false },
    canHandoff: { type: Boolean, default: false },
    canNgs: { type: Boolean, default: false },
    canView: { type: Boolean, default: false },
    showDetail: { type: Boolean, default: false },
  },
  emits: ['detail', 'delete', 'handoff', 'qc'],
  setup() {
    return { CopyDocument, Delete, Document, View }
  },
  computed: {
    isPlate() {
      return this.row.build_type === 'plate_single_cell'
    },
    canHandoffThis() {
      return this.isPlate || this.row.build_type === 'phage_display' ? this.canHandoff : this.canNgs
    },
    handoffTitle() {
      if (!this.canHandoffThis) return '您没有权限交接工单'
      if (this.row.build_type === 'phage_display') return '交接到抗体发现 · 噬菌体'
      return this.isPlate ? '单细胞孔板交接到转染与表达' : '交接到 NGS测序'
    },
  },
}
</script>
