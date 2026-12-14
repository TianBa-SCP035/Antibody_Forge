<template>
  <div class="workbench-list-page cell-checkout-page">
    <WorkbenchPageHeader title="出库审核" />

    <MrnaCheckoutReviewSection v-if="canSeeMrna" ref="mrnaSection" :can-review="canReviewMrna" />

    <CheckoutSection
      v-if="canSeeCell"
      title="细胞"
      :status="status"
      :loading="loading"
      :loaded="loaded"
      :exporting="exporting"
      :selected-count="selectedRequests.length"
      @filter="setStatus"
      @export="exportSelected"
      @refresh="load"
    >
      <WorkbenchTableCard
        v-loading="loading"
        :query="listQuery"
        :total="requests.length"
        @current-change="changePage"
        @size-change="changePage(1, $event)"
      >
      <div class="table-meta">
        <span class="meta-hint">
          点击申请单行或左侧箭头展开明细{{ canReview ? '；点中整批质控图或某条明细的质控区后可直接 Ctrl+V 粘贴图片' : '' }}
        </span>
        <span>仅显示最近 200 张申请单</span>
      </div>

      <el-table
        :data="pageRequests"
        size="large"
        border
        class="list-data-table"
        row-key="id"
        :expand-row-keys="expandedRowKeys"
        :empty-text="loading ? '加载中…' : status ? '当前状态下暂无出库申请' : '暂无出库申请'"
        @row-click="toggleExpand"
        @selection-change="onSelectionChange"
        @expand-change="onExpandChange"
      >
        <el-table-column type="selection" width="48" align="center" />
        <el-table-column type="expand" width="40">
          <template #default="{ row }">
            <div class="expand-panel" @click.stop>
              <div v-if="canReview && row.status === '待审核'" class="review-bar">
                <el-input
                  v-model="reviewNotes[row.id]"
                  maxlength="500"
                  placeholder="审核备注（选填）"
                  clearable
                  class="review-note-input"
                />
                <el-button
                  class="list-table-action-btn"
                  type="success"
                  :loading="Boolean(reviewing[row.id])"
                  @click="approveRequest(row)"
                >
                  通过并出库
                </el-button>
                <el-button
                  class="list-table-action-btn"
                  plain
                  :loading="Boolean(reviewing[row.id])"
                  @click="rejectRequest(row)"
                >
                  驳回
                </el-button>
              </div>

              <div
                class="batch-qc"
                :class="{ 'is-paste-target': canReview && pasteRequestId === row.id }"
                @mousedown="setRequestPasteTarget(row.id)"
              >
                <span class="batch-qc-label">整批质控图</span>
                <div class="qc-images">
                  <div
                    v-for="img in row.qc_images || []"
                    :key="img.file"
                    class="qc-thumb"
                  >
                    <el-image
                      v-if="thumbs[batchThumbKey(row.id, img.file)]"
                      :src="thumbs[batchThumbKey(row.id, img.file)]"
                      :preview-src-list="batchPreviewList(row)"
                      :title="img.name"
                      fit="cover"
                      preview-teleported
                      :z-index="5000"
                    />
                    <button
                      v-if="canReview"
                      type="button"
                      class="qc-remove"
                      title="删除图片"
                      @click="removeBatchQcImage(row, img)"
                    >
                      ×
                    </button>
                  </div>
                  <label v-if="canReview" class="qc-upload-btn" title="上传、粘贴或更换这一张整批质控图">
                    <span>{{ uploadingBatch[row.id] ? '上传中...' : ((row.qc_images || []).length ? '更换图片' : '上传图片') }}</span>
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp,image/gif,image/bmp"
                      hidden
                      :disabled="Boolean(uploadingBatch[row.id])"
                      @change="onPickBatchQcImage($event, row)"
                    />
                  </label>
                  <span v-else-if="!(row.qc_images || []).length" class="qc-empty">未上传</span>
                </div>
              </div>

              <el-table
                :data="row.items || []"
                size="large"
                border
                class="list-data-table detail-table"
                empty-text="无明细"
              >
                <el-table-column prop="library_code" label="建库编号" width="110" show-overflow-tooltip />
                <el-table-column prop="target_name" label="靶点" min-width="100" show-overflow-tooltip />
                <el-table-column prop="instrument_on" label="上机日期" width="120" />
                <el-table-column prop="mouse_strain" label="鼠型" min-width="90" show-overflow-tooltip />
                <el-table-column prop="sample_source" label="样品来源" width="100" show-overflow-tooltip />
                <el-table-column prop="cell_kind" label="细胞类型" width="100" show-overflow-tooltip />
                <el-table-column prop="cell_count" label="细胞数" width="88" show-overflow-tooltip />
                <el-table-column prop="tube_count" label="管数" width="68" align="center" />
                <el-table-column v-if="canSeeLocation" prop="box_location" label="冻存位置" min-width="96" show-overflow-tooltip />
                <el-table-column prop="remark" label="备注" min-width="110" show-overflow-tooltip />
                <el-table-column label="库管质控" :min-width="canReview ? 360 : 180">
                  <template #default="{ row: item }">
                    <div
                      class="qc-cell"
                      :class="{ 'is-paste-target': canReview && pasteItemId === item.id }"
                      @mousedown="setPasteTarget(item.id)"
                    >
                      <template v-if="canReview">
                        <div class="qc-top-row">
                          <el-radio-group
                            :model-value="item.qc_result || ''"
                            size="default"
                            :disabled="Boolean(qcSaving[item.id])"
                            @change="value => onQcResultChange(item, value)"
                          >
                            <el-radio-button value="合格">合格</el-radio-button>
                            <el-radio-button value="不合格">不合格</el-radio-button>
                          </el-radio-group>
                          <el-button
                            v-if="item.qc_result"
                            link
                            class="list-table-action-btn"
                            :disabled="Boolean(qcSaving[item.id])"
                            @click="onQcResultChange(item, '')"
                          >
                            清空
                          </el-button>
                        </div>
                        <div class="qc-note-row">
                          <el-input
                            v-model="qcNoteDrafts[item.id]"
                            size="default"
                            maxlength="500"
                            placeholder="质控说明（失焦或点保存提交）"
                            :disabled="Boolean(qcSaving[item.id])"
                            @blur="saveQcNoteIfChanged(item)"
                            @keyup.enter="saveQcNoteIfChanged(item)"
                          />
                          <el-button
                            class="list-table-action-btn"
                            type="primary"
                            plain
                            :loading="Boolean(qcSaving[item.id])"
                            @click="saveQcNoteIfChanged(item, true)"
                          >
                            保存
                          </el-button>
                        </div>
                        <div class="qc-images">
                          <div
                            v-for="img in item.qc_images || []"
                            :key="img.file"
                            class="qc-thumb"
                          >
                            <el-image
                              v-if="thumbs[thumbKey(item.id, img.file)]"
                              :src="thumbs[thumbKey(item.id, img.file)]"
                              :preview-src-list="previewList(item)"
                              :initial-index="previewIndex(item, img)"
                              :title="img.name"
                              fit="cover"
                              preview-teleported
                              :z-index="5000"
                            />
                            <button
                              type="button"
                              class="qc-remove"
                              title="删除图片"
                              @click="removeQcImage(item, img)"
                            >
                              ×
                            </button>
                          </div>
                          <label class="qc-upload-btn" title="本条另附图，选中本行质控区后也可 Ctrl+V 粘贴">
                            <span>{{ uploading[item.id] ? '上传中...' : '本条另附图' }}</span>
                            <input
                              type="file"
                              accept="image/png,image/jpeg,image/webp,image/gif,image/bmp"
                              multiple
                              hidden
                              :disabled="Boolean(uploading[item.id])"
                              @change="onPickQcImages($event, item)"
                            />
                          </label>
                        </div>
                      </template>

                      <template v-else>
                        <div class="qc-readonly-row">
                          <el-tag
                            v-if="item.qc_result"
                            :type="item.qc_result === '合格' ? 'success' : 'danger'"
                            size="small"
                            effect="plain"
                          >
                            {{ item.qc_result }}
                          </el-tag>
                          <span v-else class="qc-empty">未质控</span>
                          <span v-if="item.qc_note" class="qc-note-text">{{ item.qc_note }}</span>
                        </div>
                        <div v-if="(item.qc_images || []).length" class="qc-images">
                          <div
                            v-for="img in item.qc_images"
                            :key="img.file"
                            class="qc-thumb"
                          >
                            <el-image
                              v-if="thumbs[thumbKey(item.id, img.file)]"
                              :src="thumbs[thumbKey(item.id, img.file)]"
                              :preview-src-list="previewList(item)"
                              :initial-index="previewIndex(item, img)"
                              :title="img.name"
                              fit="cover"
                              preview-teleported
                              :z-index="5000"
                            />
                          </div>
                        </div>
                      </template>
                    </div>
                  </template>
                </el-table-column>
              </el-table>
            </div>
          </template>
        </el-table-column>

        <el-table-column prop="request_no" label="申请单号" min-width="180" show-overflow-tooltip />
        <el-table-column label="状态" width="108" align="center">
          <template #default="{ row }">
            <el-tag class="list-status-tag" :type="statusTone(row.status)" effect="plain">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="applicant" label="申请人" width="100" show-overflow-tooltip />
        <el-table-column prop="applied_on" label="申请日期" width="120" />
        <el-table-column prop="item_count" label="明细条数" width="100" align="center" />
        <el-table-column prop="reviewer" label="审核人" width="100" show-overflow-tooltip />
        <el-table-column prop="reviewed_at" label="审核时间" width="184" show-overflow-tooltip />
        <el-table-column prop="review_note" label="审核备注" min-width="140" show-overflow-tooltip />
        <el-table-column label="操作" :width="actionWidth" align="center" fixed="right">
          <template #default="{ row }">
            <WorkbenchRowActionGroup>
              <el-button class="list-table-action-btn" plain type="primary" :icon="View" @click="toggleExpand(row)">
                {{ expandedRowKeys.includes(row.id) ? '收起' : '明细' }}
              </el-button>
              <template v-if="canReview && row.status === '待审核'">
                <el-button class="list-table-action-btn" plain type="success" :icon="Check" :disabled="reviewing[row.id]" @click="approveRequest(row)">通过</el-button>
                <el-button class="list-table-action-btn" plain :icon="Close" :disabled="reviewing[row.id]" @click="rejectRequest(row)">驳回</el-button>
              </template>
            </WorkbenchRowActionGroup>
          </template>
        </el-table-column>
      </el-table>
      </WorkbenchTableCard>
    </CheckoutSection>
  </div>
</template>

<script>
import { Check, Close, View } from '@element-plus/icons-vue'
import { useUserStore } from '@vben/stores'
import {
  ElButton,
  ElImage,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElRadioButton,
  ElRadioGroup,
  ElTable,
  ElTableColumn,
  ElTag,
} from 'element-plus'

import { notifyApiError } from '#/api/errors'
import {
  cellCheckoutItemQcImageUrl,
  exportCellCheckoutRequests,
  cellCheckoutRequestQcImageUrl,
  deleteCellCheckoutItemQcImage,
  deleteCellCheckoutRequestQcImage,
  fetchCellCheckoutRequests,
  LIBRARY_CHECKOUT_REVIEW,
  reviewCellCheckout,
  saveCellCheckoutItemQc,
  uploadCellCheckoutItemQcImage,
  uploadCellCheckoutRequestQcImage,
} from '#/api/molecularLibrary'
import { MRNA_REVIEW } from '#/api/molecularMrna'
import { downloadListExcel } from '#/utils/downloadExcel'
import { listRequestMixin } from '#/utils/listPage'
import { canReviewAsHolder, canViewManaged, CELL_CHECKOUT_READ, isSuperuser, MRNA_CHECKOUT_READ } from '#/utils/molecularManage'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import CheckoutSection from './CheckoutSection.vue'
import MrnaCheckoutReviewSection from './MrnaCheckoutReviewSection.vue'
import { clipboardHasImage, clipboardImageFiles } from '#/utils/clipboardImages'
import { fetchFileBlob } from '#/utils/file-resource'

const STATUS_TONES = { 待审核: 'warning', 已通过: 'success', 已驳回: 'info' }

export default {
  name: 'CellCheckoutReviewPage',
  mixins: [listRequestMixin],
  components: {
    CheckoutSection,
    WorkbenchPageHeader,
    WorkbenchRowActionGroup,
    WorkbenchTableCard,
    ElButton,
    ElImage,
    ElInput,
    ElRadioButton,
    ElRadioGroup,
    ElTable,
    ElTableColumn,
    ElTag,
    MrnaCheckoutReviewSection,
  },
  setup() {
    return { Check, Close, View }
  },
  data() {
    return {
      status: '待审核',
      listQuery: { page: 1, limit: 50 },
      loading: true,
      loaded: false,
      exporting: false,
      selectedRequests: [],
      requests: [],
      expandedRowKeys: [],
      reviewNotes: {},
      reviewing: {},
      qcNoteDrafts: {},
      qcSaving: {},
      uploading: {},
      uploadingBatch: {},
      thumbs: {},
      pendingThumbs: new Map(),
      needsRefresh: false,
      pasteItemId: null,
      pasteRequestId: null,
      uploadChain: Promise.resolve(),
    }
  },
  computed: {
    pageRequests() {
      if (!this.loaded) return []
      const { page, limit } = this.listQuery
      return this.requests.slice((page - 1) * limit, page * limit)
    },
    actionWidth() {
      return this.canReview && this.pageRequests.some((row) => row.status === '待审核') ? 240 : 108
    },
    canReview() {
      return canReviewAsHolder(useUserStore().userInfo, LIBRARY_CHECKOUT_REVIEW)
    },
    canSeeLocation() {
      return isSuperuser(useUserStore().userInfo) || this.canReview
    },
    canSeeCell() {
      return canViewManaged(useUserStore().userInfo, ...CELL_CHECKOUT_READ)
    },
    canSeeMrna() {
      return canViewManaged(useUserStore().userInfo, ...MRNA_CHECKOUT_READ)
    },
    canReviewMrna() {
      return canReviewAsHolder(useUserStore().userInfo, MRNA_REVIEW)
    },
  },
  mounted() {
    window.addEventListener('paste', this.onWindowPaste, true)
    if (this.canSeeCell) this.load()
  },
  activated() {
    if (!this.needsRefresh) return
    this.needsRefresh = false
    window.addEventListener('paste', this.onWindowPaste, true)
    if (this.canSeeCell) this.load()
    this.$refs.mrnaSection?.getList()
  },
  deactivated() {
    this.needsRefresh = true
    window.removeEventListener('paste', this.onWindowPaste, true)
  },
  beforeUnmount() {
    window.removeEventListener('paste', this.onWindowPaste, true)
    this.clearThumbs()
  },
  methods: {
    statusTone(status) {
      return STATUS_TONES[status] || 'info'
    },
    thumbKey(itemId, fileName) {
      return `${itemId}:${fileName}`
    },
    batchThumbKey(requestId, fileName) {
      return `batch:${requestId}:${fileName}`
    },
    setPasteTarget(itemId) {
      if (!this.canReview) return
      this.pasteItemId = itemId
      this.pasteRequestId = null
    },
    setRequestPasteTarget(requestId) {
      if (!this.canReview) return
      this.pasteRequestId = requestId
      this.pasteItemId = null
    },
    findItemById(itemId) {
      for (const req of this.pageRequests) {
        if (!this.expandedRowKeys.includes(req.id)) continue
        const found = (req.items || []).find((item) => item.id === itemId)
        if (found) return found
      }
      return null
    },
    onSelectionChange(rows) {
      this.selectedRequests = rows || []
    },
    exportSelected() {
      if (!this.loaded || this.loading || this.exporting) return
      const ids = this.selectedRequests.filter((row) => this.pageRequests.includes(row)).map((row) => row.id)
      if (!ids.length) {
        ElMessage.warning('请先勾选申请单')
        return
      }
      this.exporting = true
      downloadListExcel(() => exportCellCheckoutRequests({ ids }), '细胞出库审核.xlsx').catch((error) => {
        notifyApiError(error, { messages: { default: '导出失败' } })
      }).finally(() => {
        this.exporting = false
      })
    },
    toggleExpand(row, column) {
      if (column?.type === 'selection') return
      const idx = this.expandedRowKeys.indexOf(row.id)
      if (idx >= 0) {
        this.expandedRowKeys = this.expandedRowKeys.filter((id) => id !== row.id)
      } else {
        this.expandedRowKeys = [...this.expandedRowKeys, row.id]
        this.loadThumbsForRequest(row)
      }
    },
    onExpandChange(row, expandedRows) {
      this.expandedRowKeys = expandedRows.map((item) => item.id)
      if (this.expandedRowKeys.includes(row.id)) {
        this.loadThumbsForRequest(row)
      }
    },
    setStatus(status) {
      this.status = status
      this.listQuery.page = 1
      this.requests = []
      this.expandedRowKeys = []
      return this.load()
    },
    resetSelection() {
      this.selectedRequests = []
      this.pasteItemId = null
      this.pasteRequestId = null
    },
    changePage(page, limit = this.listQuery.limit) {
      this.resetSelection()
      this.listQuery.limit = limit
      this.listQuery.page = Math.min(page, Math.max(1, Math.ceil(this.requests.length / limit)))
      const kept = this.pageRequests.filter((row) => this.expandedRowKeys.includes(row.id))
      const expanded = kept.length ? kept : this.pageRequests.slice(0, 1)
      this.expandedRowKeys = expanded.map((row) => row.id)
      for (const row of expanded) this.loadThumbsForRequest(row)
    },
    load() {
      this.resetSelection()
      this.loaded = false
      return this.loadLatestList(() => fetchCellCheckoutRequests(this.status), (data) => {
        const list = Array.isArray(data?.items) ? data.items : []
        this.requests = list
        const nextDrafts = {}
        const nextReviewNotes = { ...this.reviewNotes }
        for (const req of list) {
          if (nextReviewNotes[req.id] === undefined) {
            nextReviewNotes[req.id] = ''
          }
          for (const item of req.items || []) {
            nextDrafts[item.id] = item.qc_note || ''
          }
        }
        this.qcNoteDrafts = nextDrafts
        this.reviewNotes = nextReviewNotes

        this.loaded = true
        this.pruneThumbs()
        this.changePage(this.listQuery.page)
      }, '加载出库申请失败')
    },
    pruneThumbs() {
      const validKeys = new Set()
      for (const req of this.requests) {
        for (const img of req.qc_images || []) {
          validKeys.add(this.batchThumbKey(req.id, img.file))
        }
        for (const item of req.items || []) {
          for (const img of item.qc_images || []) {
            validKeys.add(this.thumbKey(item.id, img.file))
          }
        }
      }
      for (const key of [...Object.keys(this.thumbs), ...this.pendingThumbs.keys()]) {
        if (!validKeys.has(key)) this.discardThumb(key)
      }
    },
    discardThumb(key) {
      this.pendingThumbs.delete(key)
      if (this.thumbs[key]) URL.revokeObjectURL(this.thumbs[key])
      delete this.thumbs[key]
    },
    clearThumbs() {
      this.pendingThumbs.clear()
      Object.values(this.thumbs).forEach((url) => URL.revokeObjectURL(url))
      this.thumbs = {}
    },
    async loadThumbsForRequest(req) {
      const tasks = []
      for (const img of req.qc_images || []) {
        const key = this.batchThumbKey(req.id, img.file)
        if (!this.thumbs[key]) tasks.push(this.loadBatchThumb(req.id, img.file))
      }
      for (const item of req.items || []) {
        for (const img of item.qc_images || []) {
          const key = this.thumbKey(item.id, img.file)
          if (this.thumbs[key]) continue
          tasks.push(this.loadSingleThumb(item.id, img.file))
        }
      }
      if (tasks.length) {
        await Promise.all(tasks)
      }
    },
    loadBatchThumb(requestId, fileName) {
      return this.loadThumb(this.batchThumbKey(requestId, fileName), cellCheckoutRequestQcImageUrl(requestId, fileName))
    },
    loadSingleThumb(itemId, fileName) {
      return this.loadThumb(this.thumbKey(itemId, fileName), cellCheckoutItemQcImageUrl(itemId, fileName))
    },
    loadThumb(key, url) {
      if (this.listDisposed || this.thumbs[key]) return
      if (this.pendingThumbs.has(key)) return this.pendingThumbs.get(key)
      const task = fetchFileBlob(url).then((blob) => {
        if (this.pendingThumbs.get(key) === task) this.thumbs[key] = URL.createObjectURL(blob)
      }).catch(() => {
        // 单张预览失败不影响其他图片，下一次展开可重试。
      }).finally(() => {
        if (this.pendingThumbs.get(key) === task) this.pendingThumbs.delete(key)
      })
      this.pendingThumbs.set(key, task)
      return task
    },
    batchPreviewList(row) {
      return (row.qc_images || [])
        .map((img) => this.thumbs[this.batchThumbKey(row.id, img.file)])
        .filter(Boolean)
    },
    previewList(item) {
      return (item.qc_images || [])
        .map((img) => this.thumbs[this.thumbKey(item.id, img.file)])
        .filter(Boolean)
    },
    previewIndex(item, target) {
      const loaded = (item.qc_images || []).filter(
        (img) => this.thumbs[this.thumbKey(item.id, img.file)],
      )
      return Math.max(0, loaded.findIndex((img) => img.file === target.file))
    },
    async onQcResultChange(item, value) {
      if (!this.canReview) return
      const nextResult = value || null
      const note = String(this.qcNoteDrafts[item.id] ?? item.qc_note ?? '').trim() || null
      await this.persistItemQc(item, nextResult, note)
    },
    async saveQcNoteIfChanged(item, force = false) {
      if (!this.canReview) return
      const draft = String(this.qcNoteDrafts[item.id] ?? '').trim()
      const current = String(item.qc_note || '').trim()
      if (!force && draft === current) return
      await this.persistItemQc(item, item.qc_result || null, draft || null, true)
    },
    async persistItemQc(item, qcResult, qcNote, notify = false) {
      this.qcSaving = { ...this.qcSaving, [item.id]: true }
      try {
        const updated = await saveCellCheckoutItemQc(item.id, {
          qc_result: qcResult,
          qc_note: qcNote,
        })
        item.qc_result = updated?.qc_result ?? qcResult
        item.qc_note = updated?.qc_note ?? qcNote
        this.qcNoteDrafts[item.id] = item.qc_note || ''
        if (notify) ElMessage.success('质控信息已保存')
      } catch (error) {
        this.qcNoteDrafts[item.id] = item.qc_note || ''
        notifyApiError(error, { messages: { default: '保存质控信息失败' } })
      } finally {
        this.qcSaving = { ...this.qcSaving, [item.id]: false }
      }
    },
    onPickQcImages(event, item) {
      const files = [...(event.target.files || [])]
      event.target.value = ''
      this.setPasteTarget(item.id)
      if (files.length) {
        this.enqueueUpload(item, files)
      }
    },
    onWindowPaste(event) {
      if (!this.canReview) return
      if (this.pasteRequestId) {
        const request = this.pageRequests.find((row) => row.id === this.pasteRequestId && this.expandedRowKeys.includes(row.id))
        if (!request) return
        const files = clipboardImageFiles(event.clipboardData, `出库整批质控-${request.id}`)
        if (!files.length) {
          if (clipboardHasImage(event.clipboardData)) {
            event.preventDefault()
            ElMessage.warning('不支持的图片格式，请使用 PNG / JPG / WEBP / GIF')
          }
          return
        }
        event.preventDefault()
        event.stopPropagation()
        this.uploadBatchImage(request, files[0])
        return
      }
      if (!this.pasteItemId) return
      const item = this.findItemById(this.pasteItemId)
      if (!item) return
      const files = clipboardImageFiles(event.clipboardData, `出库质控-${item.id}`)
      if (!files.length) {
        if (clipboardHasImage(event.clipboardData)) {
          event.preventDefault()
          ElMessage.warning('不支持的图片格式，请使用 PNG / JPG / WEBP / GIF')
        }
        return
      }
      event.preventDefault()
      event.stopPropagation()
      this.enqueueUpload(item, files)
    },
    enqueueUpload(item, files) {
      this.uploadChain = files.reduce(
        (chain, file) => chain.then(() => this.uploadOneImage(item, file)),
        this.uploadChain,
      )
      return this.uploadChain
    },
    async uploadOneImage(item, file) {
      if (!this.canReview) return
      this.uploading = { ...this.uploading, [item.id]: true }
      try {
        const res = await uploadCellCheckoutItemQcImage(item.id, file)
        item.qc_images = Array.isArray(res?.qc_images) ? res.qc_images : item.qc_images || []
        for (const img of item.qc_images) {
          await this.loadSingleThumb(item.id, img.file)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '上传质控图片失败' } })
      } finally {
        this.uploading = { ...this.uploading, [item.id]: false }
      }
    },
    onPickBatchQcImage(event, row) {
      const file = (event.target.files || [])[0]
      event.target.value = ''
      this.setRequestPasteTarget(row.id)
      if (file) this.uploadBatchImage(row, file)
    },
    async uploadBatchImage(row, file) {
      if (!this.canReview) return
      this.uploadingBatch = { ...this.uploadingBatch, [row.id]: true }
      try {
        const res = await uploadCellCheckoutRequestQcImage(row.id, file)
        const previous = row.qc_images || []
        row.qc_images = Array.isArray(res?.qc_images) ? res.qc_images : []
        for (const img of previous) {
          if (row.qc_images.some((one) => one.file === img.file)) continue
          this.discardThumb(this.batchThumbKey(row.id, img.file))
        }
        for (const img of row.qc_images) {
          await this.loadBatchThumb(row.id, img.file)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '上传整批质控图失败' } })
      } finally {
        this.uploadingBatch = { ...this.uploadingBatch, [row.id]: false }
      }
    },
    async removeBatchQcImage(row, img) {
      if (!this.canReview) return
      try {
        const res = await deleteCellCheckoutRequestQcImage(row.id, img.file)
        this.discardThumb(this.batchThumbKey(row.id, img.file))
        row.qc_images = Array.isArray(res?.qc_images) ? res.qc_images : []
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除整批质控图失败' } })
      }
    },
    async removeQcImage(item, img) {
      if (!this.canReview) return
      try {
        const res = await deleteCellCheckoutItemQcImage(item.id, img.file)
        this.discardThumb(this.thumbKey(item.id, img.file))
        item.qc_images = Array.isArray(res?.qc_images) ? res.qc_images : []
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除质控图片失败' } })
      }
    },
    async approveRequest(row) {
      if (!this.canReview) return
      const note = String(this.reviewNotes[row.id] || '').trim()
      try {
        await ElMessageBox.confirm(
          `确认通过 ${row.request_no}？${row.item_count} 条冻存细胞将记为已出库，出库人 ${row.applicant || '申请人'}。`,
          '通过并出库',
          { type: 'warning', confirmButtonText: '通过并出库' },
        )
      } catch {
        return
      }
      await this.submitReview(row, true, note)
    },
    async rejectRequest(row) {
      if (!this.canReview) return
      let note = String(this.reviewNotes[row.id] || '').trim()
      if (!note) {
        try {
          const result = await ElMessageBox.prompt('驳回原因（可不填）', `驳回 ${row.request_no}`, {
            inputPlaceholder: '驳回原因',
            confirmButtonText: '驳回',
            inputValidator: (value) => String(value || '').length <= 500 || '不能超过 500 个字',
          })
          note = String(result.value || '').trim()
        } catch {
          return
        }
      } else {
        try {
          await ElMessageBox.confirm(`确认驳回 ${row.request_no}？`, '驳回出库申请', {
            type: 'warning',
            confirmButtonText: '驳回',
          })
        } catch {
          return
        }
      }
      await this.submitReview(row, false, note)
    },
    async submitReview(row, approve, note = '') {
      this.reviewing = { ...this.reviewing, [row.id]: true }
      try {
        await reviewCellCheckout({ id: row.id, approve, note })
        ElMessage.success(approve ? '已通过，冻存细胞已出库' : '已驳回')
        this.reviewNotes[row.id] = ''
      } catch (error) {
        notifyApiError(error, { messages: { default: '审核失败' } })
      } finally {
        this.reviewing = { ...this.reviewing, [row.id]: false }
      }
      await this.load()
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.table-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.expand-panel {
  padding: 10px 14px 12px 24px;
  background: var(--el-fill-color-lighter);
}

.review-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.batch-qc {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: 6px;
}

.batch-qc.is-paste-target {
  border-color: var(--el-color-primary-light-5);
  background: var(--el-color-primary-light-9);
}

.batch-qc-label {
  flex: none;
  font-size: 14px;
  color: var(--el-text-color-regular);
}

.review-note-input {
  max-width: 420px;
}

.detail-table {
  background: var(--el-bg-color);
}

.review-bar :deep(.el-button + .el-button) {
  margin-left: 0;
}

.qc-top-row :deep(.el-radio-button__inner) {
  font-size: 13px;
  padding: 7px 10px;
}

.qc-cell {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 4px 6px;
  border: 1px solid transparent;
  border-radius: 6px;
}

.qc-cell.is-paste-target {
  border-color: var(--el-color-primary-light-5);
  background: var(--el-color-primary-light-9);
}

.qc-top-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.qc-note-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.qc-readonly-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.qc-note-text {
  font-size: 14px;
  color: var(--el-text-color-regular);
  word-break: break-word;
}

.qc-empty {
  font-size: 12px;
  color: var(--el-text-color-placeholder);
}

.qc-images {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.qc-thumb {
  position: relative;
  width: 48px;
  height: 48px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 4px;
  overflow: hidden;
  background: var(--el-fill-color-light);
}

.qc-thumb :deep(.el-image) {
  width: 100%;
  height: 100%;
  display: block;
}

.qc-remove {
  position: absolute;
  top: 1px;
  right: 1px;
  width: 16px;
  height: 16px;
  padding: 0;
  border: none;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.55);
  color: #fff;
  font-size: 12px;
  line-height: 16px;
  text-align: center;
  cursor: pointer;
}

.qc-remove:hover {
  background: var(--el-color-danger);
}

.qc-upload-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 28px;
  padding: 0 8px;
  border: 1px dashed var(--el-border-color);
  border-radius: 4px;
  font-size: 13px;
  color: var(--el-color-primary);
  cursor: pointer;
  background: var(--el-bg-color);
}

.qc-upload-btn:hover {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}
</style>
