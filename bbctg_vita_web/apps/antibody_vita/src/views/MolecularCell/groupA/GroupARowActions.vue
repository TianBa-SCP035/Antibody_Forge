<template>
  <div class="action-cell" @mousedown.stop @click.stop>
    <el-button-group>
      <el-button
        class="list-table-action-btn"
        type="info"
        plain
        :icon="CircleCheck"
        :disabled="!canConclude"
        title="直接结题后这张 A组单标成结题，不建下游单。"
        @click="$emit('conclude', row)"
      >
        直接结题
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="warning"
        plain
        :icon="Delete"
        title="只删这一张 A组单"
        @click="$emit('delete', row)"
      >
        删除
      </el-button>
      <el-button
        class="list-table-action-btn"
        type="success"
        plain
        :icon="CopyDocument"
        :disabled="!canPlasmid"
        title="新建一张质粒转染，状态待转染。同一张 A组单只能交一次。"
        @click="$emit('plasmid', row)"
      >
        交质粒转染
      </el-button>
    </el-button-group>
  </div>
</template>

<script>
import { CircleCheck, CopyDocument, Delete } from '@element-plus/icons-vue'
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
    return { CircleCheck, CopyDocument, Delete }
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
