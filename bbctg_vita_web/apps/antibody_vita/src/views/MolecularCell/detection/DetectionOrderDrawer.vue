<template>
  <WorkbenchDrawer
    class="detection-order-fullscreen"
    compact-detail
    :model-value="modelValue"
    size="100%"
    label-width="96px"
    title-mark
    :title="drawerTitle"
    :meta="drawerMeta"
    :row="order"
    :sections="sections"
    :navigation="false"
    :before-close="confirmClose"
    @update:model-value="onVisible"
  >
    <template #title-side>
      <WorkbenchStatusEditor
        v-if="order"
        :value="screenProgressValue"
        :options="screenProgressOptions"
        :type="screenProgressTone"
        :editable="canPickScreenProgress && !screenProgressSaving"
        emit-same
        @change="setScreenProgress"
      />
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
        :title="`打开发现工作台：${order.source_discovery_id}`"
        @click.stop="openSourceDiscovery(order.source_discovery_id)"
      >
        <span class="list-code-text">{{ order.source_discovery_id }}</span>
        <span class="source-link-tag">查看 →</span>
      </button>
      <DetectionDrawerField v-else v-bind="fieldBind(field)" />
    </template>
    <template #after-section="{ section }">
      <DetectionProductDrawer
        v-if="section.title === '来源' && order"
        :key="`${loadSeq}-${order.id}`"
        ref="product"
        embedded
        :model-value="modelValue"
        :row="order"
        :open-token="loadSeq"
        :can-edit="canEdit"
        @order-change="onProductOrder"
      />
    </template>
  </WorkbenchDrawer>

  <ElDialog
    :model-value="handoffVisible"
    title="交接到合成与验证"
    width="min(460px, 94vw)"
    append-to-body
    :close-on-click-modal="!handoffSaving"
    :close-on-press-escape="!handoffSaving"
    :show-close="!handoffSaving"
    @update:model-value="onHandoffVisible"
  >
    <div v-if="order" class="handoff-context">
      <span class="list-code-text">{{ order.detection_order_id || '—' }}</span>
      <span v-if="order.target_name">· {{ order.target_name }}</span>
      <span v-if="order.project_code">· {{ order.project_code }}</span>
    </div>
    <p class="file-hint">交到合成与验证后订单号使用当前检测单号，以下三项均为必填。</p>
    <div class="handoff-form">
      <label><span class="req-dot">*</span>送测转码</label>
      <ElInput v-model="handoffForm.synthesis_code" maxlength="64" placeholder="请输入送测转码" />
      <label><span class="req-dot">*</span>合成个数</label>
      <ElInput v-model="handoffForm.synthetic_count" placeholder="请输入正整数" />
      <label><span class="req-dot">*</span>工单批次</label>
      <ElInput v-model="handoffForm.batch_label" maxlength="255" placeholder="请输入工单批次" />
    </div>
    <template #footer>
      <ElButton :disabled="handoffSaving" @click="closeHandoff()">取消</ElButton>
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
import { WorkbenchDrawer, WorkbenchStatusEditor, useDrawerRouteGuard } from '#/components/workbench'
import { cleanFieldValue } from '#/components/workbench/fieldSchema'
import {
  canEditDetectionField,
  DATE_STAMP_KEYS,
  detectionOrderMeta,
  detectionOrderSections,
  detectionOrderTitle,
  displayedStatus,
  EDITABLE_KEYS,
  FIELDS,
  progressTone,
  SCREEN_PROGRESS_OPTIONS,
} from './detectionColumns'
import DetectionDrawerField from './DetectionDrawerField.vue'
import DetectionProductDrawer from './DetectionProductDrawer.vue'
import DetectionRowActions from './DetectionRowActions.vue'

const DATE_STAMPS = new Set(DATE_STAMP_KEYS)

export default {
  name: 'DetectionOrderDrawer',
  components: {
    DetectionDrawerField,
    DetectionProductDrawer,
    DetectionRowActions,
    ElButton,
    ElDialog,
    ElInput,
    WorkbenchDrawer,
    WorkbenchStatusEditor,
  },
  props: {
    modelValue: { type: Boolean, default: false },
    orderId: { type: Number, default: 0 },
    canEdit: { type: Boolean, default: false },
    canManage: { type: Boolean, default: false },
    canEditStatus: { type: Boolean, default: false },
  },
  emits: ['update:modelValue', 'focus-discovery'],
  setup() {
    useDrawerRouteGuard()
  },
  data() {
    return {
      order: null,
      loading: false,
      active: true,
      baseline: {},
      pendingSaves: new Map(),
      loadSeq: 0,
      stamping: {},
      actionBusy: false,
      screenProgressSaving: false,
      leaveGuardPromise: null,
      handoffVisible: false,
      handoffSaving: false,
      handoffInitial: null,
      handoffForm: { synthesis_code: '', synthetic_count: '', batch_label: '' },
    }
  },
  computed: {
    activeOrderId() {
      return this.modelValue ? Number(this.orderId) : 0
    },
    drawerTitle() {
      if (this.loading && !this.order) return '加载中'
      return detectionOrderTitle(this.order, '检测与合成')
    },
    drawerMeta() {
      if (this.loading && !this.order) return '正在读取这张检测单'
      return detectionOrderMeta(this.order, this.drawerTitle)
    },
    sections() {
      return detectionOrderSections()
    },
    screenProgressOptions() {
      return SCREEN_PROGRESS_OPTIONS
    },
    screenProgressValue() {
      return displayedStatus(this.order)
    },
    screenProgressTone() {
      return progressTone(this.screenProgressValue)
    },
    canPickScreenProgress() {
      if (!(this.canEdit || this.canEditStatus)) return false
      return SCREEN_PROGRESS_OPTIONS.includes(this.screenProgressValue)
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
  mounted() {
    this.active = true
  },
  activated() {
    this.active = true
  },
  methods: {
    productRef() {
      return Array.isArray(this.$refs?.product) ? this.$refs.product[0] : this.$refs?.product
    },
    isHandoffDirty() {
      if (!this.handoffVisible || !this.handoffInitial) return false
      return ['synthesis_code', 'synthetic_count', 'batch_label'].some(
        (key) => String(this.handoffForm?.[key] ?? '') !== String(this.handoffInitial[key] ?? ''),
      )
    },
    onHandoffVisible(visible) {
      if (!visible) this.closeHandoff()
    },
    closeHandoff(force = false) {
      if (!force && this.handoffSaving) return
      this.handoffVisible = false
      this.handoffInitial = null
    },
    async prepareRouteLeave() {
      if (!this.modelValue && !this.order && !this.loading) return true
      if (this.leaveGuardPromise) return this.leaveGuardPromise
      const task = (async () => {
        if (this.handoffSaving || this.actionBusy || this.screenProgressSaving || Object.keys(this.stamping || {}).length > 0) {
          ElMessage.warning('操作正在处理，请完成后再切页')
          return false
        }
        const product = this.productRef()
        if (product?.saving || product?.uploading || product?.orderFileUploading) {
          ElMessage.warning(product.uploading || product.orderFileUploading ? '文件正在上传，请完成后再切页' : '正在保存，请完成后再切页')
          return false
        }
        if (this.isHandoffDirty()) {
          ElMessage.warning('请先提交或取消交接弹窗中的填写')
          return false
        }
        if (this.order && !await this.flushFields(this.order)) {
          ElMessage.warning('未能保存当前修改，请处理后再切页')
          return false
        }
        if (product?.editing && product.isDirty?.()) {
          return await product.confirmDiscardChanges('离开当前页面将放弃未保存的产物实验修改，是否继续？', '放弃并离开')
        }
        return true
      })()
      this.leaveGuardPromise = task
      try {
        return await task
      } finally {
        if (this.leaveGuardPromise === task) this.leaveGuardPromise = null
      }
    },
    finishRouteLeave() {
      this.active = false
      this.loadSeq += 1
      this.pendingSaves.clear()
      this.order = null
      this.baseline = {}
      this.stamping = {}
      this.loading = false
      this.actionBusy = false
      this.screenProgressSaving = false
      this.handoffSaving = false
      this.closeHandoff(true)
      this.productRef()?.resetForClose?.()
      if (this.modelValue) this.$emit('update:modelValue', false)
    },
    onVisible(open) {
      this.$emit('update:modelValue', open)
    },
    async confirmClose(done) {
      const seq = this.loadSeq
      const target = this.order
      const product = this.productRef()
      if (this.handoffSaving || this.actionBusy || this.screenProgressSaving || Object.keys(this.stamping || {}).length > 0) return
      if (product?.saving || product?.uploading || product?.orderFileUploading) return
      if (target && !await this.flushFields(target)) return
      const close = () => {
        if (this.active && seq === this.loadSeq && this.order === target) done()
      }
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
      this.actionBusy = false
      this.screenProgressSaving = false
      this.handoffSaving = false
      this.closeHandoff(true)
      this.loading = Boolean(id)
      if (!id) return
      try {
        const order = await fetchDetectionOrder(id)
        if (!this.active || seq !== this.loadSeq || id !== this.activeOrderId) return
        if (order?.id !== id) throw new Error('返回的检测单号不匹配')
        this.baseline = { ...order }
        this.order = { ...order }
      } catch (error) {
        if (!this.active || seq !== this.loadSeq || id !== this.activeOrderId) return
        notifyApiError(error, { messages: { default: '加载检测单详情失败' } })
        this.confirmClose(() => this.$emit('update:modelValue', false))
      } finally {
        if (seq === this.loadSeq) this.loading = false
      }
      if (this.active && seq === this.loadSeq && id === this.activeOrderId && this.order?.id === id) {
        await this.syncOpenedScreenProgress(seq)
      }
    },
    isCurrent(row) {
      return Boolean(this.active && row?.id && this.order === row && this.activeOrderId === row.id)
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
    async syncOpenedScreenProgress(seq) {
      const target = this.order
      const progress = String(target?.source_status || '').trim()
      const discoveryId = String(target?.source_discovery_id || '').trim()
      if (!this.canPickScreenProgress || !SCREEN_PROGRESS_OPTIONS.includes(progress) || !discoveryId) return
      if (!this.active || seq !== this.loadSeq || !this.isCurrent(target)) return
      try {
        await this.setScreenProgress(progress, '同步发现工作台失败')
      } catch {
        // 打开后的同步失败只提示，不关闭已经打开的整屏。
      }
    },
    async setScreenProgress(value, failureMessage = '保存失败') {
      const target = this.order
      const next = String(value || '').trim()
      if (!this.canPickScreenProgress || !this.isCurrent(target) || this.screenProgressSaving) return false
      if (!SCREEN_PROGRESS_OPTIONS.includes(next)) return false
      const seq = this.loadSeq
      const payload = { id: target.id, source_status: next, sync_discovery: true }
      if ('source_status' in this.baseline) payload._expected = { source_status: this.baseline.source_status ?? null }
      this.screenProgressSaving = true
      try {
        const saved = await saveDetectionOrder(payload)
        if (!this.isCurrent(target) || seq !== this.loadSeq || saved?.id !== target.id || !('source_status' in saved)) return false
        this.baseline.source_status = saved.source_status
        target.source_status = saved.source_status
        if ('display_status' in saved) {
          this.baseline.display_status = saved.display_status
          target.display_status = saved.display_status
        }
        return true
      } catch (error) {
        if (this.isCurrent(target) && seq === this.loadSeq) {
          try {
            notifyApiError(error, { messages: { default: failureMessage } })
          } catch {
            // 提示本身失败也不要把整屏关掉。
          }
        }
        return false
      } finally {
        if (seq === this.loadSeq) this.screenProgressSaving = false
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
      if (!this.canManage || !target?.id || this.actionBusy) return
      const seq = this.loadSeq
      try {
        await ElMessageBox.confirm(
          `确认删除 ${target.detection_order_id || '这一张'}？只删这一张检测单，不删来源转染单，也不改转染状态。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      if (!this.canManage || seq !== this.loadSeq || !this.isCurrent(target) || !await this.flushFields(target)) return
      this.actionBusy = true
      try {
        await deleteDetectionOrder(target.id)
        if (seq !== this.loadSeq || !this.isCurrent(target)) return
        ElMessage.success('已删除')
        this.$emit('update:modelValue', false)
      } catch (error) {
        if (seq === this.loadSeq && this.isCurrent(target)) notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        if (seq === this.loadSeq) this.actionBusy = false
      }
    },
    applyStatus(target, saved) {
      if (!this.isCurrent(target) || saved?.id !== target.id) return false
      for (const key of ['status', 'conclusion', 'synthesis_order_id', 'display_status']) {
        if (key in saved) target[key] = saved[key]
      }
      return true
    },
    async confirmConclude() {
      const target = this.order
      if (!target?.id || this.actionBusy) return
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
      const seq = this.loadSeq
      try {
        await ElMessageBox.confirm('结题后这张检测单标成结题，不建下游工单，也不改转染单。', '结题', { type: 'warning' })
      } catch {
        return
      }
      if (!this.canManage || seq !== this.loadSeq || !this.isCurrent(target) || !await this.flushFields(target)) return
      this.actionBusy = true
      try {
        const saved = await concludeDetectionOrder(target.id, true)
        if (seq !== this.loadSeq || !this.applyStatus(target, saved)) return
        ElMessage.success('已结题')
      } catch (error) {
        if (seq === this.loadSeq && this.isCurrent(target)) notifyApiError(error, { messages: { default: '结题失败' } })
      } finally {
        if (seq === this.loadSeq) this.actionBusy = false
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
      this.handoffInitial = { ...this.handoffForm }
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
      const seq = this.loadSeq
      this.handoffSaving = true
      try {
        if (!await this.flushFields(target) || seq !== this.loadSeq || !this.isCurrent(target)) return
        const saved = await handoffDetectionPlasmid(target.id, {
          synthesis_code: synthesisCode,
          synthetic_count: Number(countText),
          batch_label: batchLabel,
          from_workbench: true,
        })
        if (seq !== this.loadSeq || !this.applyStatus(target, saved.order || saved)) return
        this.closeHandoff(true)
        ElMessage.success(`已交到合成与验证 ${saved.synthesis_order_id || ''}`)
      } catch (error) {
        if (seq === this.loadSeq && this.isCurrent(target)) notifyApiError(error, { messages: { default: '交接失败' } })
      } finally {
        if (seq === this.loadSeq) this.handoffSaving = false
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
/* 来源：转染单号到鼠型同一行，放不下横向排开；下一行只放板号，再下一行只放来源发现 ID。 */
.el-drawer.detection-order-fullscreen .drawer-form > article.drawer-card:first-of-type .drawer-card-grid {
  display: grid;
  grid-template-columns: repeat(8, max-content);
  column-gap: 16px;
  align-items: start;
  max-width: 100%;
  overflow-x: auto;
}
.el-drawer.detection-order-fullscreen .drawer-form > article.drawer-card:first-of-type .drawer-field {
  width: auto;
  max-width: none;
  min-width: max-content;
}
.el-drawer.detection-order-fullscreen .drawer-form > article.drawer-card:first-of-type .drawer-field.is-wide {
  grid-column: auto;
  flex: none;
  width: auto;
  max-width: none;
  min-width: max-content;
}
.el-drawer.detection-order-fullscreen .drawer-form > article.drawer-card:first-of-type .drawer-field[data-field-key="plate_nos"],
.el-drawer.detection-order-fullscreen .drawer-form > article.drawer-card:first-of-type .drawer-field[data-field-key="source_discovery_id"] {
  grid-column: 1 / -1;
  width: 0;
  min-width: 100%;
  max-width: 100%;
}
.el-drawer.detection-order-fullscreen .drawer-form > article.drawer-card:first-of-type .drawer-field:not([data-field-key="plate_nos"]):not([data-field-key="source_discovery_id"]) .el-form-item__label,
.el-drawer.detection-order-fullscreen .drawer-form > article.drawer-card:first-of-type .drawer-field:not([data-field-key="plate_nos"]):not([data-field-key="source_discovery_id"]) .el-form-item__content,
.el-drawer.detection-order-fullscreen .drawer-form > article.drawer-card:first-of-type .drawer-field:not([data-field-key="plate_nos"]):not([data-field-key="source_discovery_id"]) .drawer-readonly {
  white-space: nowrap;
  overflow-wrap: normal;
  max-width: none;
}
</style>

<style scoped>
.source-link {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  max-width: 100%;
  min-width: 0;
  padding: 2px 8px;
  border: 1px solid var(--el-color-primary-light-7);
  border-radius: 6px;
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  font: inherit;
  line-height: 1.4;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.15s, background-color 0.15s;
}
.source-link:hover {
  border-color: var(--el-color-primary-light-5);
  background: var(--el-color-primary-light-8);
}
.source-link-tag {
  font-size: 12px;
  font-weight: 500;
}
.handoff-context {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  padding: 7px 10px;
  margin-bottom: 10px;
  font-size: 13px;
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}
.file-hint {
  margin: 0 0 12px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.5;
}
.handoff-form {
  display: grid;
  grid-template-columns: 80px minmax(0, 1fr);
  gap: 12px 10px;
  align-items: center;
}
.handoff-form label {
  font-size: 13px;
  color: var(--el-text-color-regular);
  text-align: right;
  white-space: nowrap;
}
.req-dot {
  margin-right: 3px;
  color: var(--el-color-danger);
}
</style>
