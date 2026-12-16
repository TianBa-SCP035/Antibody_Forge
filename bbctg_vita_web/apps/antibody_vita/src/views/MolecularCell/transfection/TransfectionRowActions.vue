<template>
  <!-- 只有「蛋白」时避开按钮组首尾分隔色，保留按钮自身的两侧边框。 -->
  <component :is="showDetail || canEdit ? 'WorkbenchRowActionGroup' : 'div'">
    <el-button
      v-if="showDetail"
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
      type="primary"
      plain
      :icon="Tickets"
      :disabled="!row.transfection_order_id"
      title="在转染表中查看本单蛋白"
      @click="$emit('proteins', row)"
    >
      蛋白
    </el-button>
    <el-button
      v-if="canEdit"
      class="list-table-action-btn"
      type="primary"
      plain
      :icon="CircleCheck"
      :title="concludeTitle"
      @click="$emit('conclude', row)"
    >
      结题
    </el-button>
    <el-button
      v-if="canEdit"
      class="list-table-action-btn"
      type="success"
      plain
      :icon="CopyDocument"
      :title="handoffTitle"
      @click="$emit('handoff', row)"
    >
      交接
    </el-button>
    <el-button
      v-if="canEdit"
      class="list-table-action-btn"
      type="warning"
      plain
      :icon="Delete"
      @click="$emit('delete', row)"
    >
      删除
    </el-button>
  </component>
</template>

<script>
import { CircleCheck, CopyDocument, Delete, Document, Tickets } from '@element-plus/icons-vue'
import { ElButton } from 'element-plus'

import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'

import { TYPE_PCR } from './transfectionColumns'

export default {
  name: 'TransfectionRowActions',
  components: { ElButton, WorkbenchRowActionGroup },
  props: {
    row: { type: Object, required: true },
    canEdit: { type: Boolean, default: false },
    showDetail: { type: Boolean, default: false },
  },
  emits: ['delete', 'detail', 'handoff', 'conclude', 'proteins'],
  setup() {
    return { CircleCheck, CopyDocument, Delete, Document, Tickets }
  },
  computed: {
    isPcr() {
      return this.row.transfection_type === TYPE_PCR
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
