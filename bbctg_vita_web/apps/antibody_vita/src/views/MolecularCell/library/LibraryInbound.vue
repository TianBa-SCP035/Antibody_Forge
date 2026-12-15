<script setup>
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, reactive, ref } from 'vue'
import { Delete, Refresh, Upload } from '@element-plus/icons-vue'
import { ElButton, ElImageViewer, ElMessage, ElMessageBox, ElTable, ElTableColumn, ElUpload } from 'element-plus'

import {
  deleteLibraryInbound,
  fetchLibraryInboundRecords,
  libraryInboundImageUrl,
  uploadLibraryInboundImages,
} from '#/api/molecularLibrary'
import { notifyApiError } from '#/api/errors'
import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchPagination from '#/components/workbench/WorkbenchPagination.vue'
import { fetchFileBlob } from '#/utils/file-resource'
import { createLatestRequest } from '#/utils/latestRequest'
import { canManageModule, INBOUND_MANAGE } from '#/utils/molecularManage'
import { useUserStore } from '@vben/stores'

const loading = ref(true)
const deleting = ref(false)
const loadFailed = ref(false)
const groups = ref([])
const keyword = ref('')
const filter = ref('')
const query = reactive({ page: 1, limit: 10 })
const previewUrl = ref('')
const userStore = useUserStore()
const canEdit = computed(() => canManageModule(userStore.userInfo, INBOUND_MANAGE))
const listRequest = createLatestRequest()
const imageRequest = createLatestRequest()
let needsRefresh = false

// 整批操作作用于整个分组，命中某一行时也展示完整分组。
const filteredGroups = computed(() => {
  if (!filter.value) return groups.value
  const matches = (value) => String(value ?? '').toLowerCase().includes(filter.value)
  return groups.value.filter((group) => matches(group.inbound_on) || matches(group.batch_key) || group.items?.some(
    (row) => matches(row.library_code) || matches(row.library_batch_no),
  ))
})
const pageGroups = computed(() => filteredGroups.value.slice((query.page - 1) * query.limit, query.page * query.limit))

function changePage(page, limit = query.limit) {
  closeImage()
  query.limit = limit
  query.page = Math.min(page, Math.max(1, Math.ceil(filteredGroups.value.length / limit)))
}

function search(reset = false) {
  if (reset) keyword.value = ''
  filter.value = keyword.value.trim().toLowerCase()
  changePage(1)
}

function dayLabel(group) {
  return group.inbound_on || '没有入库日期'
}

function batchLabel(batch) {
  return batch.library_batch_no || '未填库批次号'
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
    changePage(query.page)
  } catch (error) {
    if (!isLatest()) return
    groups.value = []
    loadFailed.value = true
    notifyApiError(error, { messages: { default: '加载入库记录失败' } })
  } finally {
    if (isLatest()) loading.value = false
  }
}

async function uploadImages(group, request) {
  try {
    await uploadLibraryInboundImages(group.batch_key, [request.file])
    ElMessage.success('已上传图片')
    await load()
  } catch (error) {
    notifyApiError(error, { messages: { default: '上传图片失败' } })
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
  if (!canEdit.value || loading.value || deleting.value) return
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
  const label = row.library_code || row.order_id
  return removeInbound(
    { id: row.inbound_id },
    `删除建库编号 ${label} 这一行入库记录？待入库、已完成或待交接的工单会回到待入库，库位置清空。`,
  )
}

function closeImage() {
  imageRequest.cancel()
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
}

async function openImage(image) {
  closeImage()
  const isLatest = imageRequest.begin()
  try {
    const blob = await fetchFileBlob(libraryInboundImageUrl(image.id))
    if (isLatest()) previewUrl.value = URL.createObjectURL(blob)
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
  listRequest.cancel()
  closeImage()
})
</script>

<template>
  <div class="workbench-list-page library-inbound-page">
    <WorkbenchPageHeader
      title="NGS入库记录"
      :subtitle="canEdit ? '按入库批次分组，可按库批次号补传图片。原有位置按日期分组。' : '按入库批次分组，原有位置按日期分组。'"
    >
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
    </WorkbenchPageHeader>

    <WorkbenchKeywordFilter
      v-model="keyword"
      placeholder="入库日期、入库批次、建库编号或库批次号"
      @search="search()"
      @reset="search(true)"
    >
      <span class="text-hint">按组分页，匹配后显示整组记录</span>
    </WorkbenchKeywordFilter>
    <ElImageViewer
      v-if="previewUrl"
      :url-list="[previewUrl]"
      teleported
      @close="closeImage"
    />

    <section v-loading="loading" class="inbound-groups">
      <p v-if="loadFailed" class="empty-line" role="alert">入库记录加载失败，请点击刷新重试。</p>
      <p v-else-if="!loading && !pageGroups.length" class="empty-line">
        {{ groups.length ? '没有符合筛选条件的入库记录' : '暂无入库记录' }}
      </p>
      <article v-for="(group, index) in pageGroups" :key="`${group.inbound_on}-${group.batch_key || 'legacy'}-${index}`" class="inbound-day">
        <header class="inbound-day-head">
          <strong>{{ dayLabel(group) }}</strong>
          <span v-if="group.legacy" class="legacy-tag">原有位置</span>
          <span v-else class="text-hint">入库批次 {{ group.batch_key }} · {{ group.items.length }} 条</span>
          <ElButton
            v-if="canEdit && !group.legacy"
            class="list-table-action-btn"
            type="danger"
            plain
            :icon="Delete"
            :disabled="deleting"
            @click="removeBatch(group)"
          >
            删除整批
          </ElButton>
        </header>
        <div v-if="group.images?.length" class="image-line">
          <button
            v-for="image in group.images"
            :key="image.id"
            type="button"
            class="image-link"
            @click="openImage(image)"
          >
            {{ image.original_name }}
          </button>
        </div>
        <div
          v-for="batch in group.batch_uploads || []"
          :key="batch.batch_key"
          class="batch-upload-row"
        >
          <span class="batch-label">{{ batchLabel(batch) }}</span>
          <ElUpload
            v-if="canEdit && !group.legacy"
            accept=".png,.jpg,.jpeg,.gif,.webp,.bmp"
            multiple
            :show-file-list="false"
            :http-request="(request) => uploadImages(batch, request)"
          >
            <ElButton class="list-table-action-btn" type="primary" plain :icon="Upload">上传图片</ElButton>
          </ElUpload>
          <button
            v-for="image in batch.images || []"
            :key="image.id"
            type="button"
            class="image-link"
            @click="openImage(image)"
          >
            {{ image.original_name }}
          </button>
        </div>
        <ElTable :data="group.items" size="large" border class="list-data-table" empty-text="这一天没有记录">
          <ElTableColumn prop="library_code" label="建库编号" min-width="140" show-overflow-tooltip />
          <ElTableColumn label="库位置" min-width="180">
            <template #default="{ row }">
              <span class="inbound-location">{{ row.location_text || row.fridge_location }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn prop="library_batch_no" label="库批次号" min-width="140" show-overflow-tooltip />
          <ElTableColumn prop="inbound_on" label="入库日期" width="120" />
          <ElTableColumn v-if="canEdit && !group.legacy" label="操作" width="108" align="center" fixed="right">
            <template #default="{ row }">
              <ElButton
                class="list-table-action-btn"
                type="danger"
                plain
                :icon="Delete"
                :disabled="deleting"
                @click="removeRow(row)"
              >
                删除
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </article>
      <WorkbenchPagination
        v-if="filteredGroups.length"
        :query="query"
        :total="filteredGroups.length"
        :page-sizes="[10, 20, 50]"
        @current-change="changePage"
        @size-change="changePage(1, $event)"
      />
    </section>
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.inbound-groups {
  display: flex;
  flex-direction: column;
  gap: var(--list-page-gap);
  min-width: 0;
  min-height: 100px;
  font-size: 14px;
}

.inbound-day {
  background: var(--el-bg-color);
  border-radius: var(--list-surface-radius);
  box-shadow: var(--list-surface-shadow);
  padding: 12px 12px 4px;
}

.inbound-day-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}

.legacy-tag {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.image-line {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}

.batch-upload-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.batch-label {
  min-width: 96px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.inbound-location {
  white-space: pre-line;
}

.image-link {
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  cursor: pointer;
  padding: 0;
  font-size: 13px;
  overflow-wrap: anywhere;
}

.empty-line {
  margin: 0;
  padding: 16px;
  background: var(--list-surface-bg);
  border-radius: var(--list-surface-radius);
  color: var(--el-text-color-secondary);
}
</style>
