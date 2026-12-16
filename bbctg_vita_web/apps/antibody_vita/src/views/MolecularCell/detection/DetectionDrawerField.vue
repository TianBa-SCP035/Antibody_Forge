<template>
  <WorkbenchStatusEditor
    v-if="field.key === 'source_status'"
    :value="modelValue"
    :options="field.options"
    :type="progressTone(modelValue)"
    :editable="editable"
    @change="changeStatus"
  />
  <div v-else-if="dateKeys.includes(field.key)" class="date-stamp">
    <span class="drawer-readonly">{{ detectionText(modelValue) }}</span>
    <ElButton
      v-if="canManage"
      size="small"
      :type="modelValue ? undefined : 'primary'"
      plain
      :title="modelValue ? '将已有日期更新为今天' : '填写今天的日期'"
      :disabled="stamping"
      @click.stop="$emit('stamp')"
    >
      {{ modelValue ? '更新' : '开始' }}
    </ElButton>
  </div>
  <WorkbenchDrawerField
    v-else-if="editable"
    :field="field"
    :kind="field.type || 'text'"
    :value="modelValue ?? ''"
    @input="$emit('update:modelValue', $event)"
    @blur="$emit('commit')"
  />
  <span v-else class="drawer-readonly">{{ detectionText(modelValue) }}</span>
</template>

<script>
import { ElButton } from 'element-plus'

import { WorkbenchDrawerField, WorkbenchStatusEditor } from '#/components/workbench'
import { DATE_STAMP_KEYS, detectionText, progressTone } from './detectionColumns'

export default {
  name: 'DetectionDrawerField',
  components: { ElButton, WorkbenchDrawerField, WorkbenchStatusEditor },
  props: {
    field: { type: Object, required: true },
    modelValue: { type: [String, Number, Array], default: null },
    editable: Boolean,
    canManage: Boolean,
    stamping: Boolean,
  },
  emits: ['update:modelValue', 'commit', 'stamp'],
  setup() {
    return { dateKeys: DATE_STAMP_KEYS, detectionText, progressTone }
  },
  methods: {
    changeStatus(value) {
      if (!this.editable) return
      this.$emit('update:modelValue', value)
      this.$emit('commit')
    },
  },
}
</script>

<style scoped>
.date-stamp {
  display: inline-flex;
  flex-wrap: nowrap;
  gap: 8px;
  align-items: center;
  min-width: 0;
  max-width: 100%;
}
.date-stamp .drawer-readonly {
  min-width: 0;
  font-variant-numeric: tabular-nums;
}
.date-stamp :deep(.el-button) {
  flex: none;
  height: 24px;
  min-height: 24px;
  padding: 0 8px;
  font-size: 12px;
}
</style>
