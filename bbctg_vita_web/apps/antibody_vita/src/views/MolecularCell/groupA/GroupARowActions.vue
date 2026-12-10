<template>
  <div class="action-cell" @mousedown.stop @click.stop>
    <el-button-group class="mol-round-actions">
      <el-button
        class="list-table-action-btn"
        type="info"
        plain
        round
        :icon="Clock"
        :disabled="!canConclude"
        title="直接结题后这张 A组单标成结题，不建下游单。"
        @click="$emit('conclude', row)"
      >
        结题
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="success"
        plain
        round
        :icon="Refresh"
        :disabled="!canPlasmid"
        title="新建一张质粒转染，状态待转染。同一张 A组单只能交一次。"
        @click="$emit('plasmid', row)"
      >
        交接
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="danger"
        plain
        round
        :icon="Delete"
        title="只删这一张 A组单"
        @click="$emit('delete', row)"
      >
        删除
      </el-button>
    </el-button-group>
  </div>
</template>

<script>
import { Clock, Delete, Refresh } from '@element-plus/icons-vue'
import { ElButton, ElButtonGroup } from 'element-plus'

export default {
  name: 'GroupARowActions',
  components: { ElButton, ElButtonGroup },
  props: {
    row: { type: Object, required: true },
    canConclude: { type: Boolean, default: false },
    canPlasmid: { type: Boolean, default: false },
  },
  emits: ['conclude', 'delete', 'plasmid'],
  setup() {
    return { Clock, Delete, Refresh }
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
