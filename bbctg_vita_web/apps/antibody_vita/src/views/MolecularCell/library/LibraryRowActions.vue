<template>
  <div class="action-cell" @click.stop>
    <el-button-group class="mol-round-actions">
      <el-button
        class="list-table-action-btn"
        type="primary"
        plain
        round
        :icon="Document"
        :class="{ 'no-permission-btn': !canView }"
        :title="!canView ? '您没有权限查看文库质检' : ''"
        @click="$emit('qc', row)"
      >
        质检
      </el-button>
      <el-button
        v-if="isPhageDisplay"
        class="list-table-action-btn"
        type="warning"
        plain
        round
        :icon="Histogram"
        :class="{ 'no-permission-btn': !canFill }"
        :title="!canFill ? '您没有权限修改库容' : '按板号和菌落数算库容'"
        @click="$emit('capacity', row)"
      >
        库容计算
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="success"
        plain
        round
        :icon="CopyDocument"
        :class="{ 'no-permission-btn': !canHandoffThis }"
        :title="handoffTitle"
        @click="$emit('handoff', row)"
      >
        交接
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="danger"
        plain
        round
        :icon="Delete"
        :class="{ 'no-permission-btn': !canEdit }"
        :title="!canEdit ? '您没有权限删除工单' : ''"
        @click="$emit('delete', row)"
      >
        删除
      </el-button>
    </el-button-group>
  </div>
</template>

<script>
import { CopyDocument, Delete, Document, Histogram } from '@element-plus/icons-vue'
import { ElButton, ElButtonGroup } from 'element-plus'

export default {
  name: 'LibraryRowActions',
  components: { ElButton, ElButtonGroup },
  props: {
    row: { type: Object, required: true },
    canEdit: { type: Boolean, default: false },
    canHandoff: { type: Boolean, default: false },
    canNgs: { type: Boolean, default: false },
    canView: { type: Boolean, default: false },
    canFill: { type: Boolean, default: false },
  },
  emits: ['capacity', 'delete', 'handoff', 'qc'],
  setup() {
    return { CopyDocument, Delete, Document, Histogram }
  },
  computed: {
    isPlate() {
      return this.row.build_type === 'plate_single_cell'
    },
    isPhageDisplay() {
      return this.row.build_type === 'phage_display'
    },
    canHandoffThis() {
      return this.isPlate ? this.canHandoff : this.canNgs
    },
    handoffTitle() {
      if (!this.canHandoffThis) return '您没有权限交接工单'
      return this.isPlate ? '单细胞孔板交接到转染与表达' : '交接到 NGS测序'
    },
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
</style>
