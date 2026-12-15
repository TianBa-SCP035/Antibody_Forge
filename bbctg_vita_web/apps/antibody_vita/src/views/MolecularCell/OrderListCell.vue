<template>
  <div v-if="showDetail()" class="cell-detail" @click.stop>
    <span class="cell-value" :title="hasValue() ? modelValue : undefined">{{ hasValue() ? modelValue : '—' }}</span>
    <ElButton link type="primary" :aria-label="`${editable ? '编辑' : '查看'}${label}`" @click="openDetail">
      {{ editable ? '编辑' : '查看' }}
    </ElButton>
    <ElDialog
      v-if="active && inDetail"
      :model-value="true"
      :title="label"
      width="min(640px, 94vw)"
      append-to-body
      @close="finish(true)"
    >
      <ElInput
        v-if="editable"
        ref="editor"
        v-model="draft"
        type="textarea"
        :aria-label="label"
        :maxlength="maxlength"
        :autosize="{ minRows: 5, maxRows: 14 }"
      />
      <div v-else class="cell-detail-readonly" role="region" :aria-label="label">{{ hasValue() ? modelValue : '—' }}</div>
      <template #footer>
        <ElButton v-if="editable ? draft : hasValue()" @click="copyDetail">复制</ElButton>
        <ElButton @click="finish(true)">{{ editable ? '取消' : '关闭' }}</ElButton>
        <ElButton v-if="editable" type="primary" :disabled="draft === (modelValue ?? '')" @click="finish()">保存</ElButton>
      </template>
    </ElDialog>
  </div>
  <span
    v-else-if="!editable"
    class="cell-value"
    :class="{ 'is-multiline': multiline }"
    :title="hasValue() ? modelValue : undefined"
  >{{ hasValue() ? modelValue : '—' }}</span>
  <button
    v-else-if="!active"
    ref="trigger"
    type="button"
    class="cell-value cell-trigger"
    :class="{ 'is-empty': !hasValue(), 'is-multiline': multiline }"
    :aria-label="`编辑${label}：${hasValue() ? modelValue.slice(0, 80) : '空'}`"
    :title="hasValue() ? modelValue : `点击填写${label}`"
    @click.stop="activate"
  >{{ hasValue() ? modelValue : '—' }}</button>
  <div
    v-else
    class="cell-editor"
    :class="{ 'is-conflict': hasInlineConflict() }"
    @click.stop
    @compositionstart.capture="onCompositionStart"
    @compositionend.capture="onCompositionEnd"
    @keydown.capture="onKeydown"
  >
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
      @compositionstart="onCompositionStart"
      @compositionend="onCompositionEnd"
      @blur="finish()"
    />
    <ElButton
      v-if="hasInlineConflict()"
      link
      type="primary"
      size="small"
      aria-label="取消编辑"
      @mousedown.prevent
      @click="cancelInline"
    >取消</ElButton>
  </div>
</template>

<script>
import { ElButton, ElDatePicker, ElDialog, ElInput, ElMessage, ElOption, ElSelect } from 'element-plus'

import { copyToClipboard } from '#/utils/clipboard'

export default {
  name: 'OrderListCell',
  components: { ElButton, ElDatePicker, ElDialog, ElInput, ElOption, ElSelect },
  props: {
    modelValue: String,
    label: { type: String, required: true },
    editable: Boolean,
    options: Array,
    date: Boolean,
    detail: [Boolean, String],
    multiline: Boolean,
    maxlength: Number,
  },
  emits: ['update:modelValue', 'commit'],
  data() {
    return { active: false, inDetail: false, composing: false, draft: '', original: '' }
  },
  watch: {
    editable(allowed) {
      if (!allowed) {
        this.active = false
        this.inDetail = false
        this.composing = false
      }
    },
  },
  methods: {
    hasValue() {
      return Boolean(this.modelValue && this.modelValue.trim())
    },
    isLongValue() {
      const text = this.modelValue ?? ''
      if (!text.trim()) return false
      if (/[\r\n]/.test(text)) return true
      let units = 0
      for (const ch of text) {
        units += ch.charCodeAt(0) > 0x7f ? 2 : 1
        if (units > 20) return true
      }
      return false
    },
    showDetail() {
      if (this.active) return this.inDetail
      if (this.detail === 'auto') return this.isLongValue()
      return Boolean(this.detail) && (this.editable || this.hasValue())
    },
    isInlineText() {
      return !this.inDetail && !this.options && !this.date
    },
    hasInlineConflict() {
      return this.active && this.editable && this.isInlineText() && this.original !== (this.modelValue ?? '')
    },
    openDetail() {
      if (!this.editable && !this.hasValue()) return
      this.original = this.modelValue ?? ''
      this.draft = this.original
      this.inDetail = true
      this.composing = false
      this.active = true
      if (this.editable) this.$nextTick(() => this.$refs.editor?.focus?.())
    },
    async copyDetail() {
      const text = this.editable ? this.draft : (this.modelValue ?? '')
      if (!text || typeof copyToClipboard !== 'function') return false
      const copied = await copyToClipboard(text)
      if (copied) ElMessage.success?.('已复制')
      else ElMessage.warning?.('复制失败，请手动选中文本复制')
      return copied
    },
    activate(event) {
      if (!this.editable || this.active) return
      // 拖选文字结束时浏览器也可能派发 click；键盘激活不受已有选区影响。
      const selection = event?.detail ? event.view?.getSelection() : null
      if (selection && !selection.isCollapsed && selection.containsNode(event.currentTarget, true)) return
      this.original = this.modelValue ?? ''
      this.draft = this.original
      this.inDetail = false
      this.composing = false
      this.active = true
      this.$nextTick(() => this.$refs.editor?.focus?.())
    },
    onCompositionStart() {
      this.composing = true
    },
    onCompositionEnd() {
      this.composing = false
    },
    cancelInline() {
      this.finish(true)
      this.$nextTick(() => this.$refs.trigger?.focus?.())
    },
    onKeydown(event) {
      if (this.composing || event.isComposing || event.keyCode === 229) return
      const cancel = event.key === 'Escape'
      // 下拉和日期由控件处理回车；多行保留 Shift+Enter 换行。
      const submit = event.key === 'Enter' && !this.options && !this.date && !(this.multiline && event.shiftKey)
      if (!cancel && !submit) return
      event.preventDefault()
      event.stopPropagation()
      if (this.finish(cancel) !== false) {
        this.$nextTick(() => this.$refs.trigger?.focus?.())
      }
    },
    onVisibleChange(visible) {
      if (!visible) this.finish()
    },
    finish(cancel = false) {
      if (!this.active) return true
      this.composing = false
      const current = this.modelValue ?? ''
      const value = this.draft ?? ''
      if (!cancel && this.editable && (this.inDetail || this.isInlineText()) && this.original !== current && value !== current) {
        ElMessage.warning?.(this.inDetail ? '内容已更新，请复制草稿后重新打开核对' : '内容已更新，请复制草稿或取消后重试')
        return false
      }
      this.active = false
      this.inDetail = false
      if (cancel || !this.editable || value === current) return true
      this.$emit('update:modelValue', value)
      this.$emit('commit')
      return true
    },
  },
}
</script>

<style scoped>
.cell-detail {
  display: flex;
  align-items: center;
  gap: 6px;
  text-align: left;
}
.cell-detail .cell-value {
  min-width: 0;
}
.cell-detail .el-button {
  flex-shrink: 0;
}
.cell-detail-readonly {
  max-height: min(52vh, 360px);
  padding: 10px 12px;
  overflow: auto;
  color: var(--el-text-color-primary);
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  word-break: break-word;
  user-select: text;
  background: var(--el-fill-color-lighter);
  border-radius: var(--list-inner-radius, 6px);
}
.cell-value {
  display: block;
  width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  user-select: text;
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

.cell-editor.is-conflict {
  display: flex;
  align-items: center;
  gap: 6px;
}

.cell-editor.is-conflict :deep(.el-input),
.cell-editor.is-conflict :deep(.el-textarea) {
  flex: 1 1 0;
  min-width: 0;
}

.cell-editor.is-conflict .el-button {
  flex-shrink: 0;
}

.cell-editor :deep(.el-date-editor.el-input) {
  width: 100%;
}
</style>
