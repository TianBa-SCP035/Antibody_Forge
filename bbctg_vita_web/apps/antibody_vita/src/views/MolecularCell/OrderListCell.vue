<template>
  <span v-if="!editable" class="cell-value" :class="{ 'is-multiline': multiline }" :title="modelValue">{{ modelValue || '—' }}</span>
  <button
    v-else-if="!active"
    ref="trigger"
    type="button"
    class="cell-value cell-trigger"
    :class="{ 'is-empty': !modelValue, 'is-multiline': multiline }"
    :aria-label="`编辑${label}：${modelValue?.slice(0, 80) || '空'}`"
    :title="modelValue || `点击填写${label}`"
    @click.stop="activate"
  >{{ modelValue || '—' }}</button>
  <div v-else class="cell-editor" @click.stop @keydown.capture="onKeydown">
    <ElSelect
      v-if="options"
      ref="editor"
      v-model="draft"
      automatic-dropdown
      clearable
      size="small"
      :aria-label="label"
      placeholder="请选择"
      @change="finish()"
      @visible-change="onVisibleChange"
      @blur="finish()"
    >
      <ElOption v-for="item in options" :key="item" :label="item" :value="item" />
    </ElSelect>
    <ElDatePicker
      v-else-if="date"
      ref="editor"
      v-model="draft"
      type="date"
      value-format="YYYY-MM-DD"
      clearable
      size="small"
      :aria-label="label"
      @change="finish()"
      @visible-change="onVisibleChange"
      @blur="$nextTick(() => finish())"
    />
    <ElInput
      v-else
      ref="editor"
      v-model="draft"
      size="small"
      :aria-label="label"
      :type="multiline ? 'textarea' : 'text'"
      :autosize="multiline ? { minRows: 1, maxRows: 4 } : undefined"
      :maxlength="maxlength"
      :clearable="!multiline"
      @blur="finish()"
    />
  </div>
</template>

<script>
import { ElDatePicker, ElInput, ElOption, ElSelect } from 'element-plus'

export default {
  name: 'OrderListCell',
  components: { ElDatePicker, ElInput, ElOption, ElSelect },
  props: {
    modelValue: String,
    label: { type: String, required: true },
    editable: Boolean,
    options: Array,
    date: Boolean,
    multiline: Boolean,
    maxlength: Number,
  },
  emits: ['update:modelValue', 'commit'],
  data() {
    return { active: false, draft: '' }
  },
  watch: {
    editable(allowed) {
      if (!allowed) this.active = false
    },
  },
  methods: {
    activate(event) {
      if (!this.editable || this.active) return
      // 拖选文字结束时浏览器也可能派发 click；键盘激活不受已有选区影响。
      const selection = event?.detail ? event.view?.getSelection() : null
      if (selection && !selection.isCollapsed && selection.containsNode(event.currentTarget, true)) return
      this.draft = this.modelValue ?? ''
      this.active = true
      this.$nextTick(() => this.$refs.editor?.focus())
    },
    onKeydown(event) {
      if (event.isComposing || event.keyCode === 229) return
      const cancel = event.key === 'Escape'
      // 下拉和日期由控件处理回车；多行保留 Shift+Enter 换行。
      const submit = event.key === 'Enter' && !this.options && !this.date && !(this.multiline && event.shiftKey)
      if (!cancel && !submit) return
      event.preventDefault()
      event.stopPropagation()
      this.finish(cancel)
      this.$nextTick(() => this.$refs.trigger?.focus())
    },
    onVisibleChange(visible) {
      if (!visible) this.finish()
    },
    finish(cancel = false) {
      if (!this.active) return
      this.active = false
      const value = this.draft ?? ''
      if (cancel || !this.editable || value === (this.modelValue ?? '')) return
      this.$emit('update:modelValue', value)
      this.$emit('commit')
    },
  },
}
</script>

<style scoped>
.cell-value {
  display: block;
  width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cell-value.is-multiline {
  max-height: 4lh;
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.cell-trigger {
  min-height: 24px;
  padding: 0;
  border: 0;
  border-radius: var(--list-inner-radius);
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: inherit;
  cursor: pointer;
  user-select: text;
}

.cell-trigger.is-empty {
  color: var(--el-text-color-placeholder);
}

.cell-trigger:hover,
.cell-trigger:focus-visible {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
}

.cell-trigger:focus-visible {
  outline: 1px solid var(--el-color-primary);
  outline-offset: -1px;
}

.cell-editor :deep(.el-date-editor.el-input) {
  width: 100%;
}
</style>
