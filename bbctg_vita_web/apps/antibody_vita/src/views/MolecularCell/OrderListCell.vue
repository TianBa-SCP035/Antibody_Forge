<template>
  <div v-if="drawer && showDetail()" class="drawer-text" :class="{ 'is-preview': !inDetail }" @click.stop>
    <ElInput
      v-if="inDetail && editable"
      ref="editor"
      v-model="draft"
      type="textarea"
      :aria-label="label"
      :readonly="detailSaving"
      :maxlength="maxlength"
      :autosize="{ minRows: 3, maxRows: 8 }"
      @keydown.esc.stop="!$event.isComposing && closeDetail()"
    />
    <div v-else class="drawer-readonly">{{ detailText() || '—' }}</div>
    <div v-if="editable || detailText()" class="drawer-text-actions">
      <ElButton v-if="detailText()" link type="primary" @click="copyDetail">复制</ElButton>
      <template v-if="inDetail">
        <ElButton link :disabled="detailSaving" @click="closeDetail()">取消</ElButton>
        <ElButton type="primary" size="small" :loading="detailSaving" :disabled="!editable || !detailChanged()" @click="submitDetail">保存</ElButton>
      </template>
      <ElButton v-else-if="editable" link type="primary" :aria-label="`编辑${label}`" @click="openDetail">
        {{ hasValue() ? '编辑' : '填写' }}
      </ElButton>
    </div>
  </div>
  <div v-else-if="showDetail()" class="cell-detail" @click.stop>
    <span class="cell-value" :title="hasValue() ? modelValue : undefined">{{ hasValue() ? modelValue : '—' }}</span>
    <ElButton link type="primary" :aria-label="`${editable ? '编辑' : '查看'}${label}`" @click="openDetail">
      {{ editable ? '编辑' : '查看' }}
    </ElButton>
    <ElDialog
      v-if="active && inDetail && (!detailSession || detailSession.visible)"
      :model-value="true"
      :title="label"
      width="min(640px, 94vw)"
      append-to-body
      :close-on-click-modal="!detailChanged()"
      :before-close="closeDetail"
    >
      <template #header="{ titleId }">
        <h2 :id="titleId" class="cell-detail-title">{{ label }}</h2>
        <p v-if="detailContext" class="cell-detail-context">{{ detailContext }}</p>
      </template>
      <ElInput
        v-if="editable"
        ref="editor"
        v-model="draft"
        type="textarea"
        :aria-label="label"
        :readonly="detailSaving"
        :maxlength="maxlength"
        :autosize="{ minRows: 5, maxRows: 14 }"
      />
      <div v-else class="cell-detail-readonly" role="region" :aria-label="label">{{ detailText() || '—' }}</div>
      <template #footer>
        <ElButton v-if="detailText()" @click="copyDetail">复制</ElButton>
        <ElButton :disabled="detailSaving" @click="closeDetail()">{{ editable ? '取消' : '关闭' }}</ElButton>
        <ElButton v-if="editable" type="primary" :loading="detailSaving" :disabled="!detailChanged()" @click="submitDetail">保存</ElButton>
      </template>
    </ElDialog>
  </div>
  <span
    v-else-if="!editable"
    :class="drawer ? 'drawer-readonly' : ['cell-value', { 'is-multiline': multiline }]"
    :title="hasValue() ? modelValue : undefined"
  >{{ hasValue() ? modelValue : '—' }}</span>
  <button
    v-else-if="!active"
    ref="trigger"
    type="button"
    class="cell-value cell-trigger"
    :class="{ 'is-empty': !hasValue(), 'is-multiline': multiline, 'in-drawer': drawer, 'has-picker': options || date }"
    :aria-label="`编辑${label}：${hasValue() ? modelValue.slice(0, 80) : '空'}`"
    :title="hasValue() ? modelValue : `点击填写${label}`"
    @click.stop="activate"
  >{{ hasValue() ? modelValue : '—' }}</button>
  <div
    v-else
    class="cell-editor"
    :class="{ 'is-conflict': hasInlineConflict(), 'in-drawer': drawer }"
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
import { onActivated, onDeactivated, reactive } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'

import { coerceWorkbenchViewMode, readWorkbenchViewMode, writeWorkbenchViewMode } from '#/components/workbench/viewMode'
import { copyToClipboard } from '#/utils/clipboard'

// 每页只保留当前记录和正在编辑的长文，不给表格单元格注册路由守卫。
export function useOrderListDetailSession(pageName) {
  let owner = null
  let closed = null
  let release = null
  const session = reactive({
    visible: true,
    rowId: null,
    viewMode: pageName ? coerceWorkbenchViewMode(readWorkbenchViewMode(pageName)) : 'workbench',
    showRow(row, event) {
      const selection = event?.detail && event.view?.getSelection?.()
      if (selection && !selection.isCollapsed && selection.containsNode(event.currentTarget, true)) return false
      if (!canLeave()) return false
      owner?.closeDetail()
      session.rowId = row?.id === session.rowId ? null : row?.id ?? null
      return true
    },
    // 抽屉挂在 body 上。长文有草稿时，先拦住背后列表的查询、翻页和行操作。
    guardListAction(event) {
      if (!owner?.drawer || event.isComposing) return
      if (canLeave()) return owner.closeDetail()
      event.preventDefault()
      event.stopPropagation()
    },
    toggleView() {
      if (!session.showRow(null)) return
      session.viewMode = session.viewMode === 'workbench' ? 'excel' : 'workbench'
      writeWorkbenchViewMode(pageName, session.viewMode)
    },
    open(cell) {
      if (owner && (!owner.drawer || !canLeave())) return false
      owner?.closeDetail()
      owner = cell
      closed = new Promise((resolve) => { release = resolve })
      return true
    },
    close(cell) {
      if (owner !== cell) return
      owner = null
      closed = null
      release()
    },
    async afterDetail(data) {
      // 避免列表回包移除仍打开的单元格。
      while (closed) await closed
      return data
    },
  })
  const canLeave = () => {
    if (!owner?.detailSaving && !owner?.detailChanged()) return true
    ElMessage.warning('请先保存或取消当前详情的修改')
    return false
  }
  onBeforeRouteLeave(canLeave)
  onBeforeRouteUpdate(canLeave)
  onActivated(() => { session.visible = true })
  onDeactivated(() => {
    session.visible = false
    if (!owner?.detailSaving && !owner?.detailChanged()) session.showRow(null)
  })
  return session
}

export default {
  name: 'OrderListCell',
  components: { ElButton, ElDatePicker, ElDialog, ElInput, ElOption, ElSelect },
  props: {
    modelValue: String,
    label: { type: String, required: true },
    editable: Boolean,
    drawer: Boolean,
    options: Array,
    date: Boolean,
    detail: [Boolean, String],
    detailContext: String,
    detailSession: Object,
    saveDetail: Function,
    multiline: Boolean,
    maxlength: Number,
  },
  emits: ['update:modelValue', 'commit'],
  data() {
    return { active: false, inDetail: false, composing: false, detailSaving: false, draft: '', original: '' }
  },
  watch: {
    editable(allowed) {
      if (!allowed && !this.inDetail) {
        this.active = false
        this.composing = false
      }
    },
  },
  beforeUnmount() {
    if (this.inDetail) this.detailSession?.close(this)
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
    detailChanged() {
      return this.draft !== this.original && this.draft !== (this.modelValue ?? '')
    },
    detailText() {
      if (!this.inDetail) return this.hasValue() ? this.modelValue : ''
      if (this.editable || this.detailChanged()) return this.draft
      return this.hasValue() ? this.modelValue : ''
    },
    openDetail() {
      if (this.active || (!this.editable && !this.hasValue())) return
      if (this.detailSession && !this.detailSession.open(this)) return
      this.original = this.modelValue ?? ''
      this.draft = this.original
      this.inDetail = true
      this.composing = false
      this.active = true
      if (this.editable) this.$nextTick(() => this.$refs.editor?.focus?.())
    },
    closeDetail(done) {
      if (this.detailSaving) return
      this.finish(true)
      if (typeof done === 'function') done()
    },
    async submitDetail() {
      if (this.detailSaving || !this.editable || !this.detailChanged()) return
      if (!this.saveDetail || this.original !== (this.modelValue ?? '')) return this.finish()
      this.detailSaving = true
      try {
        if (await this.saveDetail(this.draft)) this.finish(true)
      } finally {
        this.detailSaving = false
      }
    },
    async copyDetail() {
      const text = this.detailText()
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
      if (this.inDetail) this.detailSession?.close(this)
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
.drawer-text,
.cell-editor.in-drawer {
  width: 100%;
  min-width: 0;
}
.drawer-text.is-preview {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: start;
  gap: 8px;
}
.drawer-text .drawer-readonly {
  max-height: min(160px, 24vh);
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.drawer-text-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 3px;
}
.drawer-text-actions .el-button {
  margin-left: 0;
}
.cell-trigger.in-drawer {
  position: relative;
  padding: 0 8px;
  text-align: left;
  border-radius: var(--el-border-radius-base);
  box-shadow: inset 0 0 0 1px var(--el-border-color);
}
.cell-trigger.in-drawer.has-picker {
  padding-right: 22px;
}
.cell-trigger.in-drawer.has-picker::after {
  position: absolute;
  top: 8px;
  right: 9px;
  width: 6px;
  height: 6px;
  border: solid var(--el-text-color-secondary);
  border-width: 0 1px 1px 0;
  transform: rotate(45deg);
  content: '';
}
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
.cell-detail-title,
.cell-detail-context {
  margin: 0;
  line-height: 1.4;
  overflow-wrap: anywhere;
  user-select: text;
}
.cell-detail-title {
  color: var(--el-text-color-primary);
  font-size: 16px;
  font-weight: 650;
}
.cell-detail-context {
  margin-top: 4px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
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
