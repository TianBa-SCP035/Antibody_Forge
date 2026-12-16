<template>
  <WorkbenchRowActionGroup
    v-if="layout.detail || layout.claim || groupedDirect.length || layout.menu.length"
    class="synthesis-row-actions"
    @mousedown.stop
    @dblclick.stop
    @keydown.stop
  >
    <el-button
      v-if="layout.detail"
      class="list-table-action-btn"
      type="primary"
      plain
      :icon="Document"
      :disabled="disabled"
      :title="disabled ? disabledTitle : ''"
      @click="$emit(layout.detail, row)"
    >
      详情
    </el-button>
    <el-button
      v-if="layout.claim"
      class="list-table-action-btn"
      type="success"
      plain
      :icon="User"
      :disabled="disabled || !canClaim"
      :title="disabled ? disabledTitle : claimTitle || (!canClaim ? '您没有权限认领合成结果' : '认领该批次合成结果')"
      @click="$emit('claim', row)"
    >
      认领
    </el-button>
    <el-button
      v-for="key in groupedDirect"
      :key="key"
      class="list-table-action-btn"
      plain
      :type="items[key].destructive || key === 'adopt' ? 'warning' : 'primary'"
      :icon="items[key].icon"
      :title="disabled ? disabledTitle : items[key].title"
      :disabled="disabled || (items[key].destructive && !canDelete)"
      @click="onCommand({ key, id: row.id }, true)"
    >
      {{ items[key].label }}
    </el-button>
    <el-dropdown
      v-if="layout.menu.length"
      trigger="click"
      ref="more"
      :placement="drawer ? 'bottom' : 'bottom-end'"
      :teleported="true"
      :disabled="disabled"
      @command="onCommand($event)"
    >
      <el-button
        class="list-table-action-btn"
        type="warning"
        plain
        :icon="ArrowDown"
        :disabled="disabled"
        :title="disabled ? disabledTitle : '更多操作'"
        @keydown.esc.stop="$refs.more.handleClose()"
      >
        更多
      </el-button>
      <template #dropdown>
        <el-dropdown-menu @mousedown.stop @click.stop>
          <el-dropdown-item
            v-for="(key, index) in layout.menu"
            :key="key"
            :command="{ key, id: row.id }"
            :icon="items[key].icon"
            :title="items[key].title"
            :divided="index > 0 && items[key].destructive"
            :disabled="disabled || (items[key].destructive && !canDelete)"
            :class="{ 'synthesis-warning': items[key].destructive || key === 'adopt' }"
          >
            {{ items[key].label }}
          </el-dropdown-item>
        </el-dropdown-menu>
      </template>
    </el-dropdown>
  </WorkbenchRowActionGroup>
  <el-button
    v-if="drawer && layout.direct.includes('layout')"
    class="list-table-action-btn"
    type="primary"
    plain
    :icon="items.layout.icon"
    :title="disabled ? disabledTitle : items.layout.title"
    :disabled="disabled"
    @click.stop="onCommand({ key: 'layout', id: row.id }, true)"
  >
    {{ items.layout.label }}
  </el-button>
</template>

<script>
import { ArrowDown, Check, CircleClose, Connection, CopyDocument, Delete, Document, Download, Promotion, User } from '@element-plus/icons-vue'
import { ElButton, ElDropdown, ElDropdownItem, ElDropdownMenu } from 'element-plus'

import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'

export default {
  name: 'SynthesisRowActions',
  components: { ElButton, ElDropdown, ElDropdownItem, ElDropdownMenu, WorkbenchRowActionGroup },
  props: {
    row: { type: Object, required: true },
    layout: { type: Object, required: true },
    drawer: Boolean,
    layoutTitle: { type: String, default: '' },
    canClaim: { type: Boolean, default: false },
    claimTitle: { type: String, default: '' },
    canDelete: { type: Boolean, default: false },
    deleteTitle: { type: String, default: '' },
    disabled: { type: Boolean, default: false },
    disabledTitle: { type: String, default: '' },
  },
  emits: ['record', 'detail', 'claim', 'delete', 'pairing', 'place', 'layout', 'duplicate', 'adopt'],
  setup() {
    return { ArrowDown, Document, User }
  },
  computed: {
    groupedDirect() {
      return this.drawer ? this.layout.direct.filter(key => key !== 'layout') : this.layout.direct
    },
    items() {
      return {
        pairing: { label: '配对', icon: Connection, title: '查看转染表里的重链、轻链配对' },
        place: { label: '下单', icon: Promotion, title: '把这张改造单下到 A组' },
        layout: { label: '版布局', icon: Download, title: this.layoutTitle },
        duplicate: {
          label: '加单',
          icon: CopyDocument,
          title: '复制当前工单的基础与改造需求信息，新建一笔合成单（若同转码在 One 库有未关联新单将自动拉取）',
        },
        adopt: { label: `全部采用 (${this.row.drift_fields?.length || 0})`, icon: Check },
        delete: { label: '删除', icon: Delete, title: this.deleteTitle, destructive: true },
        cancel: { label: '取消', icon: CircleClose, title: this.deleteTitle, destructive: true },
      }
    },
  },
  methods: {
    onCommand({ key, id }, direct = false) {
      const available = direct ? this.layout.direct : this.layout.menu
      if (this.disabled || !id || id !== this.row.id || !available.includes(key)) return
      if (this.items[key].destructive) {
        if (this.canDelete) this.$emit('delete', this.row)
        return
      }
      this.$emit(key, this.row)
    },
  },
}
</script>

<style scoped>
.synthesis-row-actions {
  max-width: 100%;
}

.synthesis-row-actions :deep(.el-button-group) {
  max-width: 100%;
  flex-wrap: wrap;
  row-gap: 4px;
}

.synthesis-row-actions :deep(.el-button .el-icon + span) {
  margin-left: var(--list-filter-button-icon-gap);
}

/* 下拉按钮也是容器的首个子项，不能把它的外框当成组内分隔线。 */
.synthesis-row-actions :deep(.el-button:is(:hover, :focus-visible)) {
  --action-edge: var(--el-button-hover-border-color);
}

.synthesis-row-actions :deep(.el-button-group > .el-dropdown:last-child > .el-button:not(.is-disabled)),
.synthesis-row-actions :deep(.el-button-group > .el-button:only-child:not(.is-disabled)) {
  border-right-color: var(--action-edge, var(--el-button-border-color));
  border-top-right-radius: var(--el-border-radius-base);
  border-bottom-right-radius: var(--el-border-radius-base);
}

.synthesis-row-actions :deep(.el-button-group > .el-dropdown:only-child > .el-button:not(.is-disabled)) {
  border-radius: var(--el-border-radius-base);
  border-left-color: var(--action-edge, var(--el-button-border-color));
}

.synthesis-warning:not(.is-disabled) {
  color: var(--el-color-warning);
}
</style>
