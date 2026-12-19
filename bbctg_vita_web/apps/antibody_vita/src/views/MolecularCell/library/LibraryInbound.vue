<script setup>
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, reactive, ref } from 'vue'
import { ArrowDown, ArrowUp, Delete, Refresh, Upload } from '@element-plus/icons-vue'
import { ElButton, ElDatePicker, ElImageViewer, ElInput, ElMessage, ElMessageBox, ElTable, ElTableColumn, ElUpload } from 'element-plus'

import {
  deleteLibraryInbound,
  deleteLibraryInboundImage,
  fetchLibraryInboundRecords,
  libraryInboundImageUrl,
  uploadLibraryInboundImages,
} from '#/api/molecularLibrary'
import { notifyApiError } from '#/api/errors'
import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { fetchFileBlob } from '#/utils/file-resource'
import { createLatestRequest } from '#/utils/latestRequest'
import { canManageModule, INBOUND_MANAGE } from '#/utils/molecularManage'
import { useUserStore } from '@vben/stores'

const loading = ref(true)
const deleting = ref(false)
const uploading = ref(0)
const loadFailed = ref(false)
const groups = ref([])
const keyword = ref('')
const filter = ref('')
const dateRange = ref([])
const dateFilter = ref(['', ''])
const batchNo = ref('')
const batchFilter = ref('')
const batchComposing = ref(false)
const query = reactive({ page: 1, limit: 10 })
const previewUrl = ref('')
const expandedGroupKey = ref('')
const userStore = useUserStore()
const canEdit = computed(() => canManageModule(userStore.userInfo, INBOUND_MANAGE))
const listRequest = createLatestRequest()
const imageRequest = createLatestRequest()
const imageUrls = new Map()
const pendingImages = new Map()
let needsRefresh = false
let disposed = false

const hasDateFilter = computed(() => Boolean(dateFilter.value[0] || dateFilter.value[1]))
const hasRowFilter = computed(() => Boolean(filter.value || batchFilter.value))
const hasFilter = computed(() => hasRowFilter.value || hasDateFilter.value)

// 整批操作作用于整个分组，命中某一行时也展示完整分组。
const filteredGroups = computed(() => {
  if (!hasFilter.value) return groups.value
  return groups.value.filter((group) => groupMatches(group))
})
const pageGroups = computed(() => filteredGroups.value.slice((query.page - 1) * query.limit, query.page * query.limit))
const expandedGroup = computed(() => pageGroups.value.find((group) => groupKey(group) === expandedGroupKey.value))

function normalizeDateRange(value) {
  if (!Array.isArray(value)) return ['', '']
  const start = String(value[0] ?? '').trim()
  const end = String(value[1] ?? '').trim()
  return start && end && start > end ? [end, start] : [start, end]
}

function clampPage(page, limit = query.limit) {
  const safeLimit = Math.max(1, Math.trunc(Number(limit) || 10))
  const maxPage = Math.max(1, Math.ceil(filteredGroups.value.length / safeLimit))
  const safePage = Math.max(1, Math.trunc(Number(page) || 1))
  return Math.min(safePage, maxPage)
}

function changePage(page, limit = query.limit) {
  closeImage()
  expandedGroupKey.value = ''
  query.limit = Math.max(1, Math.trunc(Number(limit) || 10))
  query.page = clampPage(page, query.limit)
}

function search(reset = false) {
  if (reset) {
    keyword.value = ''
    dateRange.value = []
    batchNo.value = ''
  }
  filter.value = keyword.value.trim().toLowerCase()
  dateFilter.value = normalizeDateRange(dateRange.value)
  batchFilter.value = batchNo.value.trim().toLowerCase()
  changePage(1)
}

function onBatchEnter(event) {
  if (batchComposing.value || event?.isComposing || event?.keyCode === 229) return
  search()
}

function dayLabel(group) {
  return group.inbound_on || '没有入库日期'
}

function batchLabel(batch) {
  return batch.library_batch_no || '未填库批次号'
}

function groupKey(group) {
  return group.legacy ? `legacy:${group.inbound_on || 'undated'}` : `batch:${group.batch_key}`
}

function contains(value, needle) {
  return Boolean(needle) && String(value ?? '').toLowerCase().includes(needle)
}

function dateMatches(group) {
  if (!hasDateFilter.value) return true
  const day = String(group?.inbound_on ?? '').trim()
  if (!day) return false
  const [start, end] = dateFilter.value
  if (start && day < start) return false
  if (end && day > end) return false
  return true
}

function groupHeaderMatches(group) {
  return Boolean(group) && (contains(group.inbound_on, filter.value) || contains(group.batch_key, filter.value))
}

function rowKeywordMatches(row) {
  return contains(row.library_code, filter.value) || contains(row.library_batch_no, filter.value)
}

function rowBatchMatches(row) {
  return contains(row.library_batch_no, batchFilter.value)
}

function rowMatches(row, group = expandedGroup.value) {
  if (!hasRowFilter.value) return false
  if (batchFilter.value && !rowBatchMatches(row)) return false
  if (!filter.value) return true
  if (rowKeywordMatches(row)) return true
  return Boolean(batchFilter.value && groupHeaderMatches(group))
}

function groupMatches(group) {
  if (!dateMatches(group)) return false
  if (!hasRowFilter.value) return true
  if (!batchFilter.value && groupHeaderMatches(group)) return true
  return Boolean(group.items?.some((row) => rowMatches(row, group)))
}

function detailRowClassName({ row }) {
  return rowMatches(row) ? 'is-search-match' : ''
}

function toggleDetails(group) {
  closeImage()
  const key = groupKey(group)
  expandedGroupKey.value = expandedGroupKey.value === key ? '' : key
}

function attachmentCount(group) {
  const images = [...(group.images || [])]
  for (const batch of group.batch_uploads || []) images.push(...(batch.images || []))
  return new Set(images.map((image, index) => image.id ?? `${image.original_name}-${index}`)).size
}

function hasAttachments(group) {
  return attachmentCount(group) > 0
}

async function load() {
  const isLatest = listRequest.begin()
  loading.value = true
  loadFailed.value = false
  closeImage()
  try {
    const data = await fetchLibraryInboundRecords()
    if (!isLatest()) return
    groups.value = Array.isArray(data?.groups) ? data.groups : []
    query.page = clampPage(query.page, query.limit)
    if (expandedGroupKey.value && !expandedGroup.value) expandedGroupKey.value = ''
  } catch (error) {
    if (!isLatest()) return
    groups.value = []
    expandedGroupKey.value = ''
    loadFailed.value = true
    notifyApiError(error, { messages: { default: '加载入库记录失败' } })
  } finally {
    if (isLatest()) loading.value = false
  }
}

async function uploadImages(batch, request) {
  const group = expandedGroup.value
  if (!canEdit.value || loading.value || deleting.value
    || !group || group.legacy || !group.batch_uploads?.includes(batch) || !batch.batch_key) return
  uploading.value++
  try {
    await uploadLibraryInboundImages(batch.batch_key, [request.file])
    if (!disposed) ElMessage.success('已上传图片')
  } catch (error) {
    if (!disposed) notifyApiError(error, { messages: { default: '上传图片失败' } })
  } finally {
    uploading.value--
    if (!uploading.value && !disposed) await load()
  }
}

async function reportDelete(result) {
  const deleted = result?.deleted || []
  const skipped = result?.skipped || []
  if (skipped.length) {
    const lines = []
    if (deleted.length) lines.push(`已删除 ${deleted.length} 行`)
    skipped.forEach((item) => lines.push(item.reason))
    await ElMessageBox.alert(lines.join('\n'), '删除入库记录').catch(() => {})
  } else if (deleted.length) {
    ElMessage.success('已删除，工单回到待入库')
  }
  await load()
}

async function removeInbound(payload, confirmText) {
  if (!canEdit.value || loading.value || deleting.value || uploading.value) return
  deleting.value = true
  try {
    try {
      await ElMessageBox.confirm(confirmText, '删除入库记录', {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消',
      })
    } catch {
      return
    }
    if (!canEdit.value || loading.value || disposed) return
    const result = await deleteLibraryInbound(payload)
    await reportDelete(result)
  } catch (error) {
    notifyApiError(error, { messages: { default: '删除入库记录失败' } })
  } finally {
    deleting.value = false
  }
}

function removeBatch(group) {
  if (group.legacy || !group.batch_key) return
  return removeInbound(
    { batch_key: group.batch_key },
    `删除 ${dayLabel(group)} 的入库批次 ${group.batch_key}（本组 ${group.items.length} 条）？待入库、已完成或待交接的工单会回到待入库，库位置清空，可以再一键入库。`,
  )
}

function removeRow(row) {
  if (!row.inbound_id || expandedGroup.value?.legacy || !expandedGroup.value?.items.includes(row)) return
  const label = row.library_code || row.order_id
  return removeInbound(
    { id: row.inbound_id },
    `删除建库编号 ${label} 这一行入库记录？待入库、已完成或待交接的工单会回到待入库，库位置清空。`,
  )
}

function forgetImage(imageId) {
  const key = String(imageId)
  const url = imageUrls.get(key)
  if (url) {
    URL.revokeObjectURL(url)
    imageUrls.delete(key)
    if (previewUrl.value === url) closeImage()
  }
}

async function removeImage(image) {
  if (!canEdit.value || loading.value || deleting.value || uploading.value) return
  if (!image?.id || expandedGroup.value?.legacy) return
  deleting.value = true
  try {
    try {
      await ElMessageBox.confirm('删除这张图片？', '删除图片', {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消',
      })
    } catch {
      return
    }
    if (!canEdit.value || loading.value || disposed) return
    await deleteLibraryInboundImage(image.id)
    forgetImage(image.id)
    if (!disposed) ElMessage.success('已删除图片')
    await load()
  } catch (error) {
    notifyApiError(error, { messages: { default: '删除图片失败' } })
  } finally {
    deleting.value = false
  }
}

function closeImage() {
  imageRequest.cancel()
  previewUrl.value = ''
}

async function openImage(image) {
  closeImage()
  const isLatest = imageRequest.begin()
  const key = String(image.id)
  try {
    let task = pendingImages.get(key)
    if (!task && !imageUrls.has(key)) {
      task = fetchFileBlob(libraryInboundImageUrl(image.id)).then((blob) => {
        if (disposed) return ''
        const url = URL.createObjectURL(blob)
        imageUrls.set(key, url)
        return url
      }).finally(() => {
        if (pendingImages.get(key) === task) pendingImages.delete(key)
      })
      pendingImages.set(key, task)
    }
    const url = imageUrls.get(key) || await task
    if (isLatest() && url) previewUrl.value = url
  } catch (error) {
    if (isLatest()) notifyApiError(error, { messages: { default: '打开图片失败' } })
  }
}

onMounted(load)
onDeactivated(() => {
  needsRefresh = true
  closeImage()
})
onActivated(() => {
  if (!needsRefresh) return
  needsRefresh = false
  load()
})
onBeforeUnmount(() => {
  disposed = true
  listRequest.cancel()
  closeImage()
  for (const url of imageUrls.values()) URL.revokeObjectURL(url)
  imageUrls.clear()
  pendingImages.clear()
})
</script>

<template>
  <div class="workbench-list-page library-inbound-page">
    <WorkbenchPageHeader
      title="NGS入库记录"
      subtitle="按入库批次查询，展开「明细」查看建库编号、库位置和附件。"
      :summary="`共 ${filteredGroups.length} 组`"
    >
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
    </WorkbenchPageHeader>

    <WorkbenchKeywordFilter
      v-model="keyword"
      placeholder="入库批次 / 建库编号"
      title="搜索入库批次、建库编号、入库日期或库批次号"
      @search="search()"
      @reset="search(true)"
    >
      <template #conditions>
        <ElDatePicker
          v-model="dateRange"
          class="filter-date-range"
          type="daterange"
          value-format="YYYY-MM-DD"
          range-separator="至"
          start-placeholder="入库日起"
          end-placeholder="入库日止"
          aria-label="入库日期范围"
          clearable
          @change="search()"
        />
        <ElInput
          v-model="batchNo"
          class="filter-batch"
          clearable
          placeholder="库批次号"
          aria-label="库批次号"
          @compositionstart="batchComposing = true"
          @compositionend="batchComposing = false"
          @blur="batchComposing = false"
          @keydown.enter="onBatchEnter"
          @clear="search()"
        />
        <span v-if="hasRowFilter" class="text-hint">显示完整批次，明细标出匹配行</span>
      </template>
    </WorkbenchKeywordFilter>
    <ElImageViewer
      v-if="previewUrl"
      :url-list="[previewUrl]"
      teleported
      @close="closeImage"
    />

    <WorkbenchTableCard
      v-loading="loading"
      class="inbound-card"
      :query="query"
      :total="filteredGroups.length"
      :page-sizes="[10, 20, 50]"
      total-unit="组"
      show-jumper
      @current-change="changePage"
      @size-change="changePage(1, $event)"
    >
      <p v-if="loadFailed" class="empty-line" role="alert">入库记录加载失败，请点击刷新重试。</p>
      <ElTable
        v-else
        :data="pageGroups"
        size="large"
        border
        class="list-data-table group-summary-table"
        :empty-text="loading ? '加载中…' : groups.length ? '没有符合筛选条件的入库记录' : '暂无入库记录'"
        :row-key="groupKey"
        :expand-row-keys="expandedGroup ? [expandedGroupKey] : []"
      >
        <ElTableColumn label="查看" width="100" align="center" fixed="left" :resizable="false">
          <template #default="{ row }">
            <ElButton
              class="list-table-action-btn"
              type="primary"
              plain
              :icon="expandedGroupKey === groupKey(row) ? ArrowUp : ArrowDown"
              :aria-expanded="expandedGroupKey === groupKey(row)"
              @click.stop="toggleDetails(row)"
            >
              {{ expandedGroupKey === groupKey(row) ? '收起' : '明细' }}
            </ElButton>
          </template>
        </ElTableColumn>
        <ElTableColumn label="入库日期" width="124">
          <template #default="{ row }">{{ dayLabel(row) }}</template>
        </ElTableColumn>
        <ElTableColumn label="入库批次" min-width="210" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.legacy">—</span>
            <span v-else>{{ row.batch_key }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="条数" width="88" align="center">
          <template #default="{ row }">{{ row.items?.length || 0 }} 条</template>
        </ElTableColumn>
        <ElTableColumn label="附件数" width="92" align="center">
          <template #default="{ row }">{{ attachmentCount(row) }} 个</template>
        </ElTableColumn>
        <ElTableColumn label="历史标记" width="112" align="center">
          <template #default="{ row }">
            <span v-if="row.legacy" class="legacy-tag">原有位置</span>
            <span v-else>—</span>
          </template>
        </ElTableColumn>
        <ElTableColumn type="expand" width="1" class-name="inbound-expander" :resizable="false">
          <template #default="{ row }">
            <section v-if="expandedGroup && groupKey(row) === expandedGroupKey" class="detail-panel" aria-live="polite" @click.stop>
              <header class="detail-head">
                <div>
                  <strong>批次明细</strong>
                  <span>{{ dayLabel(expandedGroup) }}</span>
                  <span v-if="expandedGroup.legacy" class="legacy-tag">原有位置</span>
                  <span v-else>入库批次 {{ expandedGroup.batch_key }}</span>
                </div>
                <ElButton
                  v-if="canEdit && !expandedGroup.legacy"
                  type="danger"
                  link
                  :icon="Delete"
                  :disabled="deleting || !!uploading"
                  @click.stop="removeBatch(expandedGroup)"
                >删除整批</ElButton>
              </header>

              <p v-if="expandedGroup.legacy" class="history-note">原有位置是只读历史组，不提供上传、整批删除或行删除。</p>
              <div v-else class="attachment-panel">
                <div v-if="expandedGroup.images?.length" class="batch-upload-row">
                  <span class="batch-label">本次入库附件</span>
                  <span
                    v-for="image in expandedGroup.images"
                    :key="image.id"
                    class="image-item"
                  >
                    <button
                      type="button"
                      class="image-link"
                      @click.stop="openImage(image)"
                    >
                      {{ image.original_name }}
                    </button>
                    <button
                      v-if="canEdit"
                      type="button"
                      class="image-remove"
                      :disabled="deleting || !!uploading"
                      :aria-label="`删除图片 ${image.original_name}`"
                      @click.stop="removeImage(image)"
                    >×</button>
                  </span>
                </div>
                <div
                  v-for="batch in expandedGroup.batch_uploads || []"
                  :key="batch.batch_key"
                  class="batch-upload-row"
                >
                  <span class="batch-label">{{ batchLabel(batch) }}</span>
                  <ElUpload
                    v-if="canEdit"
                    accept=".png,.jpg,.jpeg,.gif,.webp,.bmp"
                    multiple
                    :disabled="deleting || !!uploading"
                    :show-file-list="false"
                    :http-request="(request) => uploadImages(batch, request)"
                  >
                    <ElButton class="list-table-action-btn" type="primary" plain :icon="Upload">上传图片</ElButton>
                  </ElUpload>
                  <span
                    v-for="image in batch.images || []"
                    :key="image.id"
                    class="image-item"
                  >
                    <button
                      type="button"
                      class="image-link"
                      @click.stop="openImage(image)"
                    >
                      {{ image.original_name }}
                    </button>
                    <button
                      v-if="canEdit"
                      type="button"
                      class="image-remove"
                      :disabled="deleting || !!uploading"
                      :aria-label="`删除图片 ${image.original_name}`"
                      @click.stop="removeImage(image)"
                    >×</button>
                  </span>
                  <span v-if="!batch.images?.length" class="text-hint">暂无附件</span>
                </div>
                <p v-if="!expandedGroup.batch_uploads?.length && !hasAttachments(expandedGroup)" class="attachment-empty">暂无附件</p>
              </div>

              <ElTable
                :data="expandedGroup.items"
                size="large"
                border
                class="list-data-table detail-table"
                empty-text="本组没有记录"
                :row-class-name="detailRowClassName"
              >
                <ElTableColumn label="建库编号" min-width="160">
                  <template #default="{ row }">
                    <div class="code-cell">
                      <span>{{ row.library_code || '—' }}</span>
                      <span v-if="rowMatches(row)" class="match-tag">命中</span>
                    </div>
                  </template>
                </ElTableColumn>
                <ElTableColumn label="库位置" min-width="180">
                  <template #default="{ row }">
                    <span class="inbound-location">{{ row.location_text || row.fridge_location }}</span>
                  </template>
                </ElTableColumn>
                <ElTableColumn prop="library_batch_no" label="库批次号" min-width="140" show-overflow-tooltip />
                <ElTableColumn prop="inbound_on" label="入库日期" width="120" />
                <ElTableColumn v-if="canEdit && !expandedGroup.legacy" label="操作" width="108" align="center" fixed="right">
                  <template #default="{ row }">
                    <ElButton
                      class="list-table-action-btn"
                      type="danger"
                      plain
                      :icon="Delete"
                      :disabled="deleting || !!uploading"
                      @click="removeRow(row)"
                    >
                      删除
                    </ElButton>
                  </template>
                </ElTableColumn>
              </ElTable>
            </section>
          </template>
        </ElTableColumn>
      </ElTable>
    </WorkbenchTableCard>
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.inbound-card {
  min-width: 0;
}

.library-inbound-page :deep(.filter-keyword) {
  width: min(194px, 100%);
}

.library-inbound-page :deep(.filter-date-range) {
  flex: 0 1 240px;
  width: min(240px, 100%);
  max-width: 100%;
  min-width: 0;
}

.filter-batch {
  flex: 0 1 148px;
  width: min(148px, 100%);
  max-width: 100%;
  min-width: 0;
}

.group-summary-table {
  container-type: inline-size;
}

.group-summary-table :deep(.inbound-expander .cell) {
  display: none;
}

.group-summary-table :deep(.el-table__expanded-cell) {
  padding: 0 !important;
}

.group-summary-table,
.detail-table {
  width: 100%;
}

.detail-panel {
  position: sticky;
  left: 0;
  width: 100cqi;
  max-width: 100%;
  padding: 14px 16px;
  min-width: 0;
  background: var(--list-page-bg);
}

.detail-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px 16px;
  margin-bottom: 12px;
}

.detail-head > div {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}

.legacy-tag {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.attachment-panel,
.history-note {
  margin: 0 0 12px;
  padding: 10px 12px;
  border-radius: var(--el-border-radius-base);
  background: var(--el-fill-color-lighter);
}

.history-note,
.attachment-empty {
  color: var(--el-text-color-secondary);
}

.batch-upload-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-height: 34px;
}

.batch-upload-row + .batch-upload-row {
  margin-top: 6px;
}

.batch-label {
  min-width: 96px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.inbound-location {
  white-space: pre-line;
}

.image-item {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  min-width: 0;
}

.image-link {
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  cursor: pointer;
  padding: 4px 2px;
  font-size: 13px;
  overflow-wrap: anywhere;
}

.image-link:hover,
.image-link:focus-visible {
  text-decoration: underline;
}

.image-remove {
  border: 0;
  background: transparent;
  color: var(--el-color-danger);
  cursor: pointer;
  padding: 4px;
  font-size: 14px;
  line-height: 1;
}

.image-remove:hover,
.image-remove:focus-visible {
  color: var(--el-color-danger-dark-2);
}

.image-remove:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.code-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.match-tag {
  flex: 0 0 auto;
  padding: 1px 6px;
  border-radius: 999px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  font-size: 12px;
  line-height: 18px;
}

.detail-table :deep(.is-search-match > td.el-table__cell) {
  background: var(--el-color-primary-light-9);
}

.empty-line {
  margin: 0;
  padding: 16px;
  background: var(--list-surface-bg);
  border-radius: var(--list-surface-radius);
  color: var(--el-text-color-secondary);
}

@media (max-width: 700px) {
  .library-inbound-page :deep(.filter-keyword),
  .library-inbound-page :deep(.filter-date-range),
  .filter-batch {
    flex: 1 1 100%;
    width: 100%;
  }

  .library-inbound-page :deep(.list-filter-actions) {
    width: 100%;
    justify-content: flex-start;
  }

  .detail-panel {
    padding: 10px;
  }

  .detail-head {
    align-items: flex-start;
  }

  .batch-label {
    flex-basis: 100%;
  }
}
</style>
