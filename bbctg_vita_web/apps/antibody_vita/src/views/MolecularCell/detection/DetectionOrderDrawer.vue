<template>
  <WorkbenchDrawer
    class="detection-order-fullscreen"
    :model-value="modelValue"
    size="100%"
    label-width="96px"
    title-mark
    :title="order?.detection_order_id || (loading ? '加载中' : '检测与合成')"
    :row="order"
    :sections="sections"
    :has-prev="false"
    :has-next="false"
    heading-inline
    :before-close="confirmClose"
    @update:model-value="onVisible"
  >
    <template #meta>
      <p v-if="loading" class="drawer-header-meta">正在读取这张检测单</p>
    </template>
    <template #title-side>
      <div v-if="order" class="header-side">
        <span class="header-status">
          {{ order.status }}<template v-if="order.conclusion"> · {{ order.conclusion }}</template>
          <template v-if="order.synthesis_order_id"> · {{ order.synthesis_order_id }}</template>
        </span>
        <DetectionRowActions
          v-if="canManage"
          :row="order"
          can-edit
          can-delete
          @conclude="confirmConclude"
          @handoff="openHandoff"
          @delete="confirmDelete"
        />
      </div>
    </template>
    <template #before-fields>
      <div class="source-headline">
        <div v-for="field in headlineFields" :key="field.key" class="source-headline-item">
          <span class="source-headline-label">{{ field.label }}</span>
          <span class="source-headline-value">{{ display(field.key) }}</span>
        </div>
      </div>
    </template>
    <template #field="{ field }">
      <div v-if="field.key === 'hand_fill_row'" class="hand-fill-row">
        <div v-for="item in handFillFields" :key="item.key" class="hand-fill-item">
          <span class="hand-fill-label">{{ item.label }}</span>
          <div class="hand-fill-control">
            <div v-if="dateStampKeys.has(item.key)" class="date-stamp">
              <span>{{ order[item.key] || '—' }}</span>
              <ElButton
                v-if="canManage"
                size="small"
                type="warning"
                :disabled="isStamping(item.key)"
                @click="stampDate(item.key)"
              >
                开始
              </ElButton>
            </div>
            <OrderListCell
              v-else
              :model-value="String(order[item.key] ?? '')"
              :label="item.label"
              :editable="canEditField(item.key)"
              :maxlength="64"
              @update:model-value="order[item.key] = $event"
              @commit="persistField(item.key)"
            />
          </div>
        </div>
      </div>
      <WorkbenchStatusEditor
        v-else-if="field.key === 'source_status'"
        :value="order.source_status"
        :options="progressOptions"
        :type="progressTone(order.source_status)"
        :editable="canEditField(field.key)"
        @change="(value) => persistValue('source_status', value)"
      />
      <div v-else-if="dateStampKeys.has(field.key)" class="date-stamp">
        <span>{{ order[field.key] || '—' }}</span>
        <ElButton
          v-if="canManage"
          size="small"
          type="warning"
          :disabled="isStamping(field.key)"
          @click="stampDate(field.key)"
        >
          开始
        </ElButton>
      </div>
      <OrderListCell
        v-else-if="field.key === 'remark'"
        :model-value="String(order.remark ?? '')"
        label="备注"
        :editable="canEditField(field.key)"
        multiline
        :maxlength="1000"
        @update:model-value="order.remark = $event"
        @commit="persistField('remark')"
      />
      <button
        v-else-if="field.key === 'source_discovery_id' && order.source_discovery_id"
        type="button"
        class="archive-name"
        @click="openSourceDiscovery(order.source_discovery_id)"
      >
        {{ order.source_discovery_id }} 查看
      </button>
      <OrderListCell
        v-else-if="editableKeys.has(field.key)"
        :model-value="String(order[field.key] ?? '')"
        :label="field.label"
        :editable="canEditField(field.key)"
        :maxlength="64"
        @update:model-value="order[field.key] = $event"
        @commit="persistField(field.key)"
      />
      <span v-else>{{ display(field.key) }}</span>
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
      <h3 class="file-title">测序文件</h3>
      <div class="file-slot-head">
        <span>上传 zip 或单个文件，后缀不限。再传一份会一起留着。</span>
        <ElUpload
          v-if="canEdit"
          :show-file-list="false"
          :disabled="uploading"
          :http-request="uploadArchive"
        >
          <ElButton size="small" :loading="uploading">上传文件</ElButton>
        </ElUpload>
      </div>
      <div v-for="group in archiveGroups" :key="group.zip.id" class="file-slot">
        <div class="file-slot-head">
          <button type="button" class="archive-name" @click="openArchivePreview(group)">
            {{ group.zip.original_name }}
          </button>
          <span class="file-slot-actions">
            <ElButton link type="primary" @click="downloadFile(group.zip)">下载</ElButton>
            <ElButton v-if="canEdit" link type="danger" @click="removeFile(group.zip, true)">删除压缩包</ElButton>
          </span>
        </div>
      </div>
      <div v-for="file in looseFiles" :key="file.id" class="file-row">
        <button type="button" class="archive-name" @click="downloadFile(file)">
          {{ kindLabel(file.file_kind) }} · {{ file.original_name }}
        </button>
        <ElButton v-if="canEdit" link type="danger" @click="removeFile(file)">删除</ElButton>
      </div>
    </template>
  </WorkbenchDrawer>

  <ElDialog
    :model-value="Boolean(archivePreview)"
    :title="archivePreview ? archivePreview.zip.original_name : '压缩包'"
    width="520px"
    append-to-body
    @update:model-value="onArchivePreviewVisible"
  >
    <div v-if="archivePreview">
      <div v-for="file in archivePreview.files" :key="file.id" class="file-row">
        <span>{{ kindLabel(file.file_kind) }} · {{ file.original_name }}</span>
        <span class="file-slot-actions">
          <ElButton link type="primary" @click="downloadFile(file)">下载</ElButton>
          <ElButton v-if="canEdit" link type="danger" @click="removeFile(file)">删除</ElButton>
        </span>
      </div>
      <p v-if="!archivePreview.files.length" class="file-hint">这个压缩包里没有列出文件。</p>
    </div>
  </ElDialog>

  <ElDialog v-model="handoffVisible" title="交接" width="420px" append-to-body>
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
import { ElButton, ElDialog, ElInput, ElMessage, ElMessageBox, ElUpload } from 'element-plus'

import { notifyApiError } from '#/api/errors'
import {
  concludeDetectionOrder,
  deleteDetectionFile,
  deleteDetectionOrder,
  downloadDetectionFile,
  fetchDetectionOrder,
  handoffDetectionPlasmid,
  saveDetectionOrder,
  stampDetectionDate,
  uploadDetectionFile,
} from '#/api/molecularDetection'
import { downloadBlob } from '#/utils/file-resource'
import { rememberDiscoveryFocus } from '#/views/Discovery/workbench/discoveryFocus'
import { WorkbenchDrawer, WorkbenchStatusEditor } from '#/components/workbench'
import OrderListCell from '../OrderListCell.vue'
import {
  DATE_STAMP_KEYS,
  DETECTION_DRAWER_SECTIONS,
  EDITABLE_KEYS,
  PROGRESS_OPTIONS,
} from './detectionColumns'
import DetectionProductDrawer from './DetectionProductDrawer.vue'
import DetectionRowActions from './DetectionRowActions.vue'

const FILE_KIND_LABELS = { abi: 'ABI', fast: 'fast', table: '表格', clc: 'CLC', other: '其他' }
const EDITABLE = new Set(EDITABLE_KEYS)
const DATE_STAMPS = new Set(DATE_STAMP_KEYS)
const JOINED_KEYS = new Set(['plate_nos', 'target_codes'])
const HEADLINE_KEYS = [
  'detection_order_id',
  'source_transfection_order_id',
  'project_code',
  'target_name',
  'target_codes',
  'instrument_on',
  'mouse_strain',
  'pm',
]
const HEADLINE_KEY_SET = new Set(HEADLINE_KEYS)
const HAND_FILL_KEYS = ['species', 'synthesis_subtype', 'project_abbr', 'test_sent_on', 'synthesis_on']
const HAND_FILL_KEY_SET = new Set(HAND_FILL_KEYS)

function sectionFields(title) {
  const section = DETECTION_DRAWER_SECTIONS.find((item) => item.title === title)
  return section?.fields || []
}

export default {
  name: 'DetectionOrderDrawer',
  components: {
    DetectionProductDrawer,
    DetectionRowActions,
    ElButton,
    ElDialog,
    ElInput,
    ElUpload,
    OrderListCell,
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
  data() {
    return {
      order: null,
      loading: false,
      uploading: false,
      loadSeq: 0,
      stamping: {},
      archivePreviewZipId: null,
      handoffVisible: false,
      handoffSaving: false,
      handoffForm: { synthesis_code: '', synthetic_count: '', batch_label: '' },
      editableKeys: EDITABLE,
      dateStampKeys: DATE_STAMPS,
      progressOptions: PROGRESS_OPTIONS,
    }
  },
  computed: {
    headlineFields() {
      const byKey = new Map(sectionFields('来源').map((field) => [field.key, field]))
      return HEADLINE_KEYS.map((key) => byKey.get(key)).filter(Boolean)
    },
    handFillFields() {
      const byKey = new Map(sectionFields('手填').map((field) => [field.key, field]))
      return HAND_FILL_KEYS.map((key) => byKey.get(key)).filter(Boolean)
    },
    sections() {
      return DETECTION_DRAWER_SECTIONS.map((section) => {
        if (section.title === '来源') {
          return {
            ...section,
            fields: section.fields.filter((field) => !HEADLINE_KEY_SET.has(field.key)),
          }
        }
        if (section.title !== '手填') return section
        return {
          ...section,
          fields: [
            { key: 'hand_fill_row', label: '', labelWidth: '0px', wide: true },
            ...section.fields.filter((field) => !HAND_FILL_KEY_SET.has(field.key)),
          ],
        }
      })
    },
    archiveGroups() {
      const files = this.order?.files || []
      return files.filter((item) => item.file_kind === 'zip').map((zip) => {
        const prefix = String(zip.storage_path || '').replace(/\.zip$/i, '/')
        const inner = files.filter((item) => item.file_kind !== 'zip' && String(item.storage_path || '').startsWith(prefix))
        return { zip, files: inner }
      })
    },
    looseFiles() {
      const files = this.order?.files || []
      const grouped = new Set()
      this.archiveGroups.forEach((group) => {
        grouped.add(group.zip.id)
        group.files.forEach((file) => grouped.add(file.id))
      })
      return files.filter((item) => !grouped.has(item.id))
    },
    archivePreview() {
      const id = this.archivePreviewZipId
      if (id == null) return null
      return this.archiveGroups.find((group) => group.zip.id === id) || null
    },
  },
  watch: {
    modelValue(open) {
      if (open) this.load()
      else this.archivePreviewZipId = null
    },
    orderId() {
      if (this.modelValue) this.load()
    },
  },
  methods: {
    onVisible(open) {
      this.$emit('update:modelValue', open)
    },
    confirmClose(done) {
      const product = Array.isArray(this.$refs.product) ? this.$refs.product[0] : this.$refs.product
      if (product?.handleBeforeClose) {
        product.handleBeforeClose(done)
        return
      }
      done()
    },
    async load() {
      const id = Number(this.orderId)
      if (!id) return
      if (this.order?.id !== id) this.order = null
      const seq = (this.loadSeq || 0) + 1
      this.loadSeq = seq
      this.loading = true
      try {
        const order = await fetchDetectionOrder(id)
        if (seq !== this.loadSeq) return
        this.order = order
      } catch (error) {
        if (seq !== this.loadSeq) return
        notifyApiError(error, { messages: { default: '加载检测单详情失败' } })
        this.confirmClose(() => this.$emit('update:modelValue', false))
      } finally {
        if (seq === this.loadSeq) this.loading = false
      }
    },
    kindLabel(kind) {
      return FILE_KIND_LABELS[kind] || kind || '文件'
    },
    canEditField(key) {
      if (!EDITABLE.has(key)) return false
      if (key === 'remark') return this.canManage
      if (key === 'source_status') return this.canEditStatus
      return this.canEdit
    },
    progressTone(status) {
      if (status === '检测中' || status === '已送测') return 'primary'
      if (status === '待检测') return 'warning'
      if (status === '检测完成' || status === '可合成') return 'success'
      return 'info'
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
    display(key) {
      const row = this.order
      if (!row) return '—'
      if (JOINED_KEYS.has(key)) {
        const value = row[key]
        return Array.isArray(value) && value.length ? value.join('、') : '—'
      }
      const value = row[key]
      return value == null || value === '' ? '—' : value
    },
    isStamping(field) {
      return Boolean(this.stamping[`${this.order?.id}:${field}`])
    },
    async persistValue(key, value) {
      if (!this.order?.id || !this.canEditField(key)) return
      this.order[key] = value
      await this.persistField(key)
    },
    async persistField(key) {
      const row = this.order
      if (!row?.id || !this.canEditField(key)) return
      try {
        this.order = await saveDetectionOrder({ id: row.id, [key]: row[key] })
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存失败' } })
        this.load()
      }
    },
    async stampDate(field) {
      if (!DATE_STAMPS.has(field) || !this.order?.id) return
      if (!this.canManage) {
        ElMessage.warning('您没有权限填写日期')
        return
      }
      const token = `${this.order.id}:${field}`
      if (this.stamping[token]) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        this.order = await stampDetectionDate(this.order.id, field)
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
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
      try {
        await deleteDetectionOrder(target.id)
        ElMessage.success('已删除')
        this.$emit('update:modelValue', false)
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      }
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
      try {
        this.order = await concludeDetectionOrder(target.id)
        ElMessage.success('已结题')
      } catch (error) {
        notifyApiError(error, { messages: { default: '结题失败' } })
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
        const saved = await handoffDetectionPlasmid(target.id, {
          synthesis_code: synthesisCode,
          synthetic_count: Number(countText),
          batch_label: batchLabel,
        })
        this.handoffVisible = false
        this.order = saved.order || saved
        ElMessage.success(`已交到合成与验证 ${saved.synthesis_order_id || ''}`)
      } catch (error) {
        notifyApiError(error, { messages: { default: '交接失败' } })
      } finally {
        this.handoffSaving = false
      }
    },
    onProductOrder(saved) {
      if (saved?.id && this.order?.id === saved.id) this.order = saved
    },
    async uploadArchive(options) {
      if (!this.canEdit || !this.order) return
      this.uploading = true
      try {
        this.order = await uploadDetectionFile(this.order.id, options.file)
        options.onSuccess?.(this.order)
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '上传失败' } })
      } finally {
        this.uploading = false
      }
    },
    async removeFile(file, wholePackage = false) {
      if (!this.canEdit) return
      const title = wholePackage ? '删除压缩包' : '删除文件'
      const message = wholePackage
        ? `删除 ${file.original_name}？包里列出的文件会一起删掉。`
        : `删除 ${file.original_name}？`
      try {
        await ElMessageBox.confirm(message, title, { type: 'warning' })
      } catch {
        return
      }
      try {
        this.order = await deleteDetectionFile(file.id)
        if (wholePackage && this.archivePreviewZipId === file.id) this.archivePreviewZipId = null
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      }
    },
    openArchivePreview(group) {
      this.archivePreviewZipId = group?.zip?.id ?? null
    },
    onArchivePreviewVisible(open) {
      if (!open) this.archivePreviewZipId = null
    },
    async downloadFile(file) {
      try {
        const blob = await downloadDetectionFile(file.id)
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), file.original_name)
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载失败' } })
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
.el-drawer.detection-order-fullscreen .el-form-item[data-field-key='hand_fill_row'] .el-form-item__content {
  margin-left: 0 !important;
}
</style>

<style scoped>
.drawer-header-meta {
  margin: 4px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.header-side {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.header-status {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.3;
  white-space: nowrap;
}
.header-side :deep(.action-cell) {
  width: auto;
  justify-content: flex-start;
}
.source-headline {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 170px), 1fr));
  column-gap: 12px;
  align-items: start;
  margin: 0 0 6px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.source-headline-item {
  display: flex;
  gap: 8px;
  min-width: 0;
  margin-bottom: 8px;
}
.source-headline-label {
  flex: none;
  color: var(--el-text-color-regular);
  font-size: 13px;
  line-height: 24px;
  white-space: nowrap;
}
.source-headline-value {
  min-width: 0;
  color: var(--el-text-color-primary);
  font-size: 13px;
  line-height: 24px;
  overflow-wrap: anywhere;
}
.hand-fill-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 228px), 1fr));
  gap: 8px 12px;
  align-items: center;
  width: 100%;
}
.hand-fill-item {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}
.hand-fill-label {
  flex: none;
  color: var(--el-text-color-regular);
  font-size: 13px;
  line-height: 24px;
  white-space: nowrap;
}
.hand-fill-control {
  flex: 1;
  min-width: 0;
}
.hand-fill-control :deep(.el-input) {
  width: 100%;
}
.date-stamp {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.file-title {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 650;
}
.file-slot {
  margin-bottom: 10px;
}
.file-slot-head,
.file-row {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
}
.file-slot-actions {
  display: inline-flex;
  flex: none;
  gap: 4px;
  align-items: center;
}
.archive-name {
  min-width: 0;
  overflow-wrap: anywhere;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.file-row {
  margin-top: 4px;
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
