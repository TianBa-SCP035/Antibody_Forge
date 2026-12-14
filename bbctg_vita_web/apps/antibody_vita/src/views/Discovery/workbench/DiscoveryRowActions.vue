<template>
  <WorkbenchRowActionGroup compact>
    <el-button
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
      type="success"
      plain
      :icon="CopyDocument"
      :class="{ 'no-permission-btn': !canHandoff }"
      :title="!canHandoff ? '您没有权限交接安排' : '交接至文库构建'"
      @click="$emit('handoff', row)"
    >
      交接
    </el-button>
    <el-button
      class="list-table-action-btn"
      type="primary"
      plain
      :icon="Box"
      title="留存细胞冻存入库"
      @click="$emit('freeze', row)"
    >
      冻存
    </el-button>
    <el-button
      class="list-table-action-btn"
      type="warning"
      plain
      :icon="Delete"
      :class="{ 'no-permission-btn': !canEdit }"
      :title="!canEdit ? '您没有权限删除安排' : ''"
      @click="$emit('delete', row)"
    >
      删除
    </el-button>
  </WorkbenchRowActionGroup>
</template>

<script>
import { Box, CopyDocument, Delete, Document } from '@element-plus/icons-vue'
import { ElButton } from 'element-plus'

import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'

export default {
  name: 'DiscoveryRowActions',
  components: { ElButton, WorkbenchRowActionGroup },
  props: {
    row: { type: Object, required: true },
    canEdit: { type: Boolean, default: false },
    canHandoff: { type: Boolean, default: false },
  },
  emits: ['detail', 'handoff', 'delete', 'freeze'],
  setup() {
    return { Box, CopyDocument, Delete, Document }
  },
}
</script>
