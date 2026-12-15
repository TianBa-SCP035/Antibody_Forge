<template>
  <WorkbenchDrawer
    class="detection-order-fullscreen"
    compact-detail
    :model-value="modelValue"
    size="100%"
    label-width="96px"
    title-mark
    :title="order?.detection_order_id || (loading ? '加载中' : '检测与合成')"
    :row="order"
    :sections="sections"
    :navigation="false"
    :before-close="confirmClose"
    @update:model-value="onVisible"
  >
    <template #meta>
      <p v-if="loading" class="drawer-header-meta">正在读取这张检测单</p>
      <p v-else-if="order" class="drawer-header-meta">
        {{ order.status }}<template v-if="order.conclusion"> · {{ order.conclusion }}</template>
        <template v-if="order.synthesis_order_id"> · {{ order.synthesis_order_id }}</template>
      </p>
    </template>
    <template v-if="canManage" #actions>
      <div class="drawer-record-actions">
        <DetectionRowActions
          v-if="order"
          :row="order"
          can-edit
          can-delete
          @conclude="confirmConclude"
          @handoff="openHandoff"
          @delete="confirmDelete"
        />
      </div>
    </template>
    <template #field="{ field }">
      <button
        v-if="field.key === 'source_discovery_id' && String(order.source_discovery_id || '').trim()"
        type="button"
        class="source-link"
        @click.stop="openSourceDiscovery(order.source_discovery_id)"
      >
        {{ order.source_discovery_id }} 查看
      </button>
      <DetectionDrawerField v-else v-bind="fieldBind(field)" />
    </template>
    <template #after-section="{ section }">
      <DetectionProductDrawer
        v-if="section.title === '来源' && order"
        ref="product"
        embedded
        :model-value="modelValue"
        :row="order"
        :can-edit="canEdit"
        @order-change="onProductOrder"
      />
    </template>
    <template #after-fields>
      <DetectionOrderFiles ref="files" :key="order.id" :row="order" :can-edit="canEdit" @files-change="onProductOrder" />
    </template>
  </WorkbenchDrawer>

  <ElDialog v-model="handoffVisible" title="交接" width="min(420px, 94vw)" append-to-body>
    <p class="file-hint">交到合成与验证，订单号用这张检测单号。送测转码、合成个数、工单批次按这里填的为准。</p>
    <div class="handoff-form">
      <label>送测转码</label>
      <ElInput v-model="handoffForm.synthesis_code" maxlength="64" />
      <label>合成个数</label>
      <ElInput v-model="handoffForm.synthetic_count" />
      <label>工单批次</label>
      <ElInput v-model="handoffForm.batch_label" maxlength="255" />
    </div>
    <template #footer>
      <ElButton @click="handoffVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="handoffSaving" @click="submitHandoff">交接</ElButton>
    </template>
  </ElDialog>
</template>

<script>
import { ElButton, ElDialog, ElInput, ElMessage, ElMessageBox } from 'element-plus'

import { notifyApiError } from '#/api/errors'
import {
  concludeDetectionOrder,
  deleteDetectionOrder,
  fetchDetectionOrder,
  handoffDetectionPlasmid,
  saveDetectionOrder,
  stampDetectionDate,
} from '#/api/molecularDetection'
import { rememberDiscoveryFocus } from '#/views/Discovery/workbench/discoveryFocus'
import { WorkbenchDrawer } from '#/components/workbench'
import { cleanFieldValue } from '#/components/workbench/fieldSchema'
import {
  canEditDetectionField,
  DATE_STAMP_KEYS,
  DETECTION_DRAWER_SECTIONS,
  EDITABLE_KEYS,
  FIELDS,
} from './detectionColumns'
import DetectionDrawerField from './DetectionDrawerField.vue'
import DetectionOrderFiles from './DetectionOrderFiles.vue'
import DetectionProductDrawer from './DetectionProductDrawer.vue'
import DetectionRowActions from './DetectionRowActions.vue'

const DATE_STAMPS = new Set(DATE_STAMP_KEYS)

export default {
  name: 'DetectionOrderDrawer',
  components: {
    DetectionDrawerField,
    DetectionOrderFiles,
    DetectionProductDrawer,
    DetectionRowActions,
    ElButton,
    ElDialog,
    ElInput,
    WorkbenchDrawer,
  },
  props: {
    modelValue: { type: Boolean, default: false },
    orderId: { type: Number, default: 0 },
    canEdit: { type: Boolean, default: false },
    canManage: { type: Boolean, default: false },
    canEditStatus: { type: Boolean, default: false },
  },
  emits: ['update:modelValue', 'focus-discovery'],
  data() {
    return {
      order: null,
      loading: false,
      baseline: {},
      pendingSaves: new Map(),
      loadSeq: 0,
      stamping: {},
      handoffVisible: false,
      handoffSaving: false,
      handoffForm: { synthesis_code: '', synthetic_count: '', batch_label: '' },
    }
  },
  computed: {
    activeOrderId() {
      return this.modelValue ? Number(this.orderId) : 0
    },
    sections() {
      return DETECTION_DRAWER_SECTIONS
    },
  },
  watch: {
    activeOrderId: {
      immediate: true,
      handler() {
        this.load()
      },
    },
  },
  beforeUnmount() {
    this.loadSeq++
    this.order = null
  },
  methods: {
    onVisible(open) {
      this.$emit('update:modelValue', open)
    },
    async confirmClose(done) {
      const target = this.order
      if (this.$refs.files?.busy || this.handoffSaving) return
      if (target && !await this.flushFields(target)) return
      const seq = this.loadSeq
      const close = () => {
        if (seq === this.loadSeq && this.order === target) done()
      }
      const product = Array.isArray(this.$refs.product) ? this.$refs.product[0] : this.$refs.product
      if (product?.handleBeforeClose) {
        product.handleBeforeClose(close)
        return
      }
      close()
    },
    async load() {
      const id = this.activeOrderId
      const seq = ++this.loadSeq
      this.pendingSaves.clear()
      this.order = null
      this.baseline = {}
      this.stamping = {}
      this.handoffVisible = false
      this.handoffSaving = false
      this.loading = Boolean(id)
      if (!id) return
      try {
        const order = await fetchDetectionOrder(id)
        if (seq !== this.loadSeq || id !== this.activeOrderId) return
        if (order?.id !== id) throw new Error('返回的检测单号不匹配')
        this.baseline = { ...order }
        this.order = { ...order }
      } catch (error) {
        if (seq !== this.loadSeq || id !== this.activeOrderId) return
        notifyApiError(error, { messages: { default: '加载检测单详情失败' } })
        this.confirmClose(() => this.$emit('update:modelValue', false))
      } finally {
        if (seq === this.loadSeq) this.loading = false
      }
    },
    isCurrent(row) {
      return Boolean(row?.id && this.order === row && this.activeOrderId === row.id)
    },
    canEditField(key) {
      return canEditDetectionField(key, this)
    },
    fieldBind(field) {
      const row = this.order
      const { key } = field
      return {
        field,
        modelValue: row[key],
        editable: this.canEditField(key),
        canManage: this.canManage,
        stamping: Boolean(this.stamping[key]),
        'onUpdate:modelValue': (value) => {
          if (this.isCurrent(row) && this.canEditField(key)) row[key] = value
        },
        onCommit: () => this.isCurrent(row) && this.persistField(key),
        onStamp: () => this.isCurrent(row) && this.stampDate(key),
      }
    },
    openSourceDiscovery(discoveryId) {
      const id = String(discoveryId || '').trim()
      if (!id) return
      this.confirmClose(() => {
        rememberDiscoveryFocus(id)
        this.$emit('focus-discovery')
        this.$emit('update:modelValue', false)
      })
    },
    dirtyFields(row) {
      return EDITABLE_KEYS.filter(key => this.canEditField(key) && (row[key] ?? '') !== (this.baseline[key] ?? ''))
    },
    async flushFields(row) {
      if (!this.isCurrent(row)) return false
      this.dirtyFields(row).forEach(key => {
        if (!this.pendingSaves.has(key)) this.persistField(key)
      })
      const results = await Promise.all(this.pendingSaves.values())
      return results.every(Boolean) && this.isCurrent(row) && !this.dirtyFields(row).length
    },
    persistField(key) {
      const row = this.order
      if (!this.isCurrent(row) || !this.canEditField(key)) return false
      const previous = this.pendingSaves.get(key)
      if (!previous && (row[key] ?? '') === (this.baseline[key] ?? '')) return true
      const value = cleanFieldValue(FIELDS[key], row[key])
      row[key] = value
      // 同一格按提交顺序取最新已保存值做预期，不让旧回包替换仍在输入的整单。
      const task = Promise.resolve(previous).then(() => this.saveField(row, key, value))
      this.pendingSaves.set(key, task)
      return task.finally(() => {
        if (this.pendingSaves.get(key) === task) this.pendingSaves.delete(key)
      })
    },
    async saveField(row, key, value) {
      if (!this.isCurrent(row) || !this.canEditField(key)) return false
      if ((this.baseline[key] ?? null) === value) return true
      const payload = { id: row.id, [key]: value }
      if (key in this.baseline) payload._expected = { [key]: this.baseline[key] ?? null }
      try {
        const saved = await saveDetectionOrder(payload)
        if (!this.isCurrent(row) || saved?.id !== row.id || !(key in saved)) return false
        this.baseline[key] = saved[key]
        if (row[key] === value) row[key] = saved[key]
        return true
      } catch (error) {
        if (!this.isCurrent(row)) return false
        notifyApiError(error, { messages: { default: '保存失败' } })
        if (row[key] !== value || !this.isCurrent(row)) return false
        const fresh = await fetchDetectionOrder(row.id).catch(() => null)
        if (!this.isCurrent(row) || row[key] !== value) return false
        if (fresh?.id === row.id && key in fresh) {
          this.baseline[key] = fresh[key]
          row[key] = fresh[key]
        } else {
          row[key] = this.baseline[key]
        }
        return false
      }
    },
    async stampDate(field) {
      const target = this.order
      if (!DATE_STAMPS.has(field) || !this.isCurrent(target)) return
      if (!this.canManage) {
        ElMessage.warning('您没有权限填写日期')
        return
      }
      if (this.stamping[field]) return
      this.stamping[field] = true
      try {
        const saved = await stampDetectionDate(target.id, field)
        if (this.isCurrent(target) && saved?.id === target.id) target[field] = saved[field]
      } catch (error) {
        if (this.isCurrent(target)) notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        if (this.isCurrent(target)) delete this.stamping[field]
      }
    },
    async confirmDelete() {
      const target = this.order
      if (!this.canManage || !target?.id) return
      try {
        await ElMessageBox.confirm(
          `确认删除 ${target.detection_order_id || '这一张'}？只删这一张检测单，不删来源转染单，也不改转染状态。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      if (!this.canManage || !await this.flushFields(target)) return
      try {
        await deleteDetectionOrder(target.id)
        if (!this.isCurrent(target)) return
        ElMessage.success('已删除')
        this.$emit('update:modelValue', false)
      } catch (error) {
        if (this.isCurrent(target)) notifyApiError(error, { messages: { default: '删除失败' } })
      }
    },
    applyStatus(target, saved) {
      if (!this.isCurrent(target) || saved?.id !== target.id) return false
      for (const key of ['status', 'conclusion', 'synthesis_order_id']) {
        if (key in saved) target[key] = saved[key]
      }
      return true
    },
    async confirmConclude() {
      const target = this.order
      if (!target?.id) return
      if (target.status === '结题' || target.status === '已结题') {
        ElMessage.info('这张检测单已经结题')
        return
      }
      if (target.status === '已合成' || target.synthesis_order_id) {
        ElMessage.info('这张检测单已经交接')
        return
      }
      if (!this.canManage) {
        ElMessage.warning('您没有权限结题')
        return
      }
      try {
        await ElMessageBox.confirm('结题后这张检测单标成结题，不建下游工单，也不改转染单。', '结题', { type: 'warning' })
      } catch {
        return
      }
      if (!this.canManage || !await this.flushFields(target)) return
      try {
        const saved = await concludeDetectionOrder(target.id)
        if (!this.applyStatus(target, saved)) return
        ElMessage.success('已结题')
      } catch (error) {
        if (this.isCurrent(target)) notifyApiError(error, { messages: { default: '结题失败' } })
      }
    },
    openHandoff() {
      const target = this.order
      if (!target?.id) return
      if (target.status === '已合成' || target.synthesis_order_id) {
        ElMessage.info('这张检测单已经交接')
        return
      }
      if (target.status === '结题' || target.status === '已结题') {
        ElMessage.info('这张检测单已经结题')
        return
      }
      if (!this.canManage) {
        ElMessage.warning('您没有权限交接')
        return
      }
      this.handoffForm = {
        synthesis_code: target.source_synthesis_code || '',
        synthetic_count: target.source_synthetic_count == null ? '' : String(target.source_synthetic_count),
        batch_label: target.source_batch_label || '',
      }
      this.handoffVisible = true
    },
    async submitHandoff() {
      const target = this.order
      if (!this.canManage || !target?.id || this.handoffSaving) return
      const synthesisCode = String(this.handoffForm.synthesis_code || '').trim()
      const batchLabel = String(this.handoffForm.batch_label || '').trim()
      const countText = String(this.handoffForm.synthetic_count ?? '').trim()
      if (!synthesisCode) {
        ElMessage.warning('请填写送测转码')
        return
      }
      if (!/^[1-9]\d*$/.test(countText)) {
        ElMessage.warning('合成个数必须是正整数')
        return
      }
      if (!batchLabel) {
        ElMessage.warning('请填写工单批次')
        return
      }
      this.handoffSaving = true
      try {
        if (!await this.flushFields(target)) return
        const saved = await handoffDetectionPlasmid(target.id, {
          synthesis_code: synthesisCode,
          synthetic_count: Number(countText),
          batch_label: batchLabel,
        })
        if (!this.applyStatus(target, saved.order || saved)) return
        this.handoffVisible = false
        ElMessage.success(`已交到合成与验证 ${saved.synthesis_order_id || ''}`)
      } catch (error) {
        if (this.isCurrent(target)) notifyApiError(error, { messages: { default: '交接失败' } })
      } finally {
        if (this.isCurrent(target)) this.handoffSaving = false
      }
    },
    onProductOrder(saved) {
      if (this.isCurrent(this.order) && saved?.id === this.order.id && Array.isArray(saved.files)) {
        this.order.files = saved.files
      }
    },
  },
}
</script>

<style>
.detection-order-fullscreen.el-drawer,
.el-drawer.detection-order-fullscreen {
  width: 100% !important;
  max-width: none !important;
  height: 100% !important;
}
.el-drawer.detection-order-fullscreen .drawer-title {
  max-width: 100%;
  overflow-wrap: anywhere;
}
</style>

<style scoped>
.source-link {
  display: inline-block;
  max-width: 100%;
  min-width: 0;
  overflow-wrap: anywhere;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  font: inherit;
  line-height: 1.4;
  text-align: left;
  white-space: normal;
  cursor: pointer;
}
.file-hint {
  margin: 0 0 8px;
  color: var(--el-text-color-secondary);
}
.handoff-form {
  display: grid;
  grid-template-columns: 72px 1fr;
  gap: 8px 10px;
  align-items: center;
}
</style>
