<template>
  <div class="action-cell" @click.stop>
    <el-button-group>
      <el-button
        class="list-table-action-btn"
        type="primary"
        plain
        :icon="Document"
        title="在转染表中查看本单蛋白"
        @click="$emit('proteins', row)"
      >
        蛋白
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="info"
        plain
        :icon="CircleCheck"
        :class="{ 'no-permission-btn': !canEdit }"
        :title="concludeTitle"
        @click="$emit('conclude', row)"
      >
        结题
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="success"
        plain
        :icon="CopyDocument"
        :class="{ 'no-permission-btn': !canEdit }"
        :title="handoffTitle"
        @click="$emit('handoff', row)"
      >
        {{ handedOff ? '已交接' : '交接' }}
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="warning"
        plain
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
import { CircleCheck, CopyDocument, Delete, Document } from '@element-plus/icons-vue'
import { ElButton, ElButtonGroup } from 'element-plus'

import { TYPE_PCR } from './transfectionColumns'

export default {
  name: 'TransfectionRowActions',
  components: { ElButton, ElButtonGroup },
  props: {
    row: { type: Object, required: true },
    canEdit: { type: Boolean, default: false },
  },
  emits: ['delete', 'handoff', 'conclude', 'proteins'],
  setup() {
    return { CircleCheck, CopyDocument, Delete, Document }
  },
  computed: {
    isPcr() {
      return this.row.transfection_type === TYPE_PCR
    },
    handedOff() {
      return this.isPcr ? Boolean(this.row.detection_order_id) : Boolean(this.row.synthesis_order_id)
    },
    concludeTitle() {
      if (this.row.status === '结题') return '这张转染工单已经结题'
      return this.canEdit ? '只改本单状态为结题，不建下游单' : '您没有权限结题'
    },
    handoffTitle() {
      if (this.isPcr) {
        if (this.row.detection_order_id) return `已交接到检测与合成 ${this.row.detection_order_id}`
        return this.canEdit ? '交到检测与合成，并把状态改成已完成' : '您没有权限交接工单'
      }
      if (this.row.synthesis_order_id) return `已交接到合成与验证 ${this.row.synthesis_order_id}`
      return this.canEdit ? '交到合成与验证，并把状态改成已完成' : '您没有权限交接工单'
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
