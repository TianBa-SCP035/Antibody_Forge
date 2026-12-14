<template>
  <WorkbenchRowActionGroup round>
    <el-button
      class="list-table-action-btn"
      type="info"
      plain
      round
      :icon="CircleCheck"
      :class="{ 'no-permission-btn': !canEdit }"
      :title="concludeTitle"
      @click="$emit('close', row)"
    >
      结题
    </el-button>
    <el-button
      class="list-table-action-btn"
      type="danger"
      plain
      round
      :icon="Delete"
      :class="{ 'no-permission-btn': !canEdit }"
      :title="deleteTitle"
      @click="$emit('delete', row)"
    >
      删除
    </el-button>
  </WorkbenchRowActionGroup>
</template>

<script>
import { CircleCheck, Delete } from '@element-plus/icons-vue'
import { ElButton } from 'element-plus'

import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'

export default {
  name: 'GroupBRowActions',
  components: { ElButton, WorkbenchRowActionGroup },
  props: {
    row: { type: Object, required: true },
    canEdit: { type: Boolean, default: false },
  },
  emits: ['close', 'delete'],
  setup() {
    return { CircleCheck, Delete }
  },
  computed: {
    concludeTitle() {
      if (this.row.status === '结题') return '这张单已经结题'
      if (this.row.status === '已完成') return '这是旧的已完成，不能改成结题'
      return this.canEdit ? '结束日期写成今天，状态改为结题' : '您没有权限结题'
    },
    deleteTitle() {
      return this.canEdit ? '删除这一张 B组单' : '您没有权限删除工单'
    },
  },
}
</script>
