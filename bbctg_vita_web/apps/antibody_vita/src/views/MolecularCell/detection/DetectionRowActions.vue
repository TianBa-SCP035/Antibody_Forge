<template>
  <div class="action-cell" @mousedown.stop @click.stop>
    <el-button-group class="mol-round-actions">
      <el-button
        class="list-table-action-btn"
        type="info"
        plain
        round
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
        round
        :icon="CopyDocument"
        :class="{ 'no-permission-btn': !canEdit }"
        :title="handoffTitle"
        @click="$emit('handoff', row)"
      >
        交接
      </el-button>
      <el-button
        v-if="canDelete"
        class="list-table-action-btn"
        type="danger"
        plain
        round
        :icon="Delete"
        title="只删这一张检测单，不删来源转染单，也不改转染状态"
        @click="$emit('delete', row)"
      >
        删除
      </el-button>
    </el-button-group>
  </div>
</template>

<script>
import { CircleCheck, CopyDocument, Delete } from '@element-plus/icons-vue'
import { ElButton, ElButtonGroup } from 'element-plus'

export default {
  name: 'DetectionRowActions',
  components: { ElButton, ElButtonGroup },
  props: {
    row: { type: Object, required: true },
    canEdit: { type: Boolean, default: false },
    canDelete: { type: Boolean, default: false },
  },
  emits: ['conclude', 'handoff', 'delete'],
  setup() {
    return { CircleCheck, CopyDocument, Delete }
  },
  computed: {
    concludeTitle() {
      if (this.row.status === '结题' || this.row.status === '已结题') return '这张检测单已经结题'
      if (this.row.status === '已合成' || this.row.synthesis_order_id) return '这张检测单已经交接'
      return this.canEdit ? '只把状态改成结题，不建下游单' : '您没有权限结题'
    },
    handoffTitle() {
      if (this.row.status === '已合成' || this.row.synthesis_order_id) {
        return this.row.synthesis_order_id
          ? `已交接到合成与验证 ${this.row.synthesis_order_id}`
          : '这张检测单已经交接'
      }
      if (this.row.status === '结题' || this.row.status === '已结题') return '这张检测单已经结题'
      return this.canEdit ? '填写送测转码、合成个数、工单批次后交到合成与验证' : '您没有权限交接'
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
