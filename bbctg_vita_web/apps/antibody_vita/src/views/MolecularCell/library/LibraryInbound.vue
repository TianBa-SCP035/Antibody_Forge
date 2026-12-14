<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { Delete, Upload } from '@element-plus/icons-vue'
import { ElButton, ElMessage, ElMessageBox, ElTable, ElTableColumn, ElUpload } from 'element-plus'

import {
  deleteLibraryInbound,
  fetchLibraryInboundRecords,
  libraryInboundImageUrl,
  uploadLibraryInboundImages,
} from '#/api/molecularLibrary'
import { notifyApiError } from '#/api/errors'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import { fetchFileBlob } from '#/utils/file-resource'
import { createLatestRequest } from '#/utils/latestRequest'
import { canManageModule, INBOUND_MANAGE } from '#/utils/molecularManage'
import { useUserStore } from '@vben/stores'

const loading = ref(false)
const groups = ref([])
const previewUrl = ref('')
const userStore = useUserStore()
const canEdit = computed(() => canManageModule(userStore.userInfo, INBOUND_MANAGE))
const listRequest = createLatestRequest()
const imageRequest = createLatestRequest()

function dayLabel(group) {
  if (!group.inbound_on) return '没有入库日期'
  return group.legacy ? `${group.inbound_on} · 原有位置` : group.inbound_on
}

function batchLabel(batch) {
  return batch.library_batch_no || '未填库批次号'
}

async function load() {
  const isLatest = listRequest.begin()
  loading.value = true
  try {
    const data = await fetchLibraryInboundRecords()
    if (isLatest()) groups.value = data?.groups || []
  } catch (error) {
    if (isLatest()) notifyApiError(error, { messages: { default: '加载入库记录失败' } })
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
    await ElMessageBox.alert(lines.join('\n'), '删除入库记录')
  } else if (deleted.length) {
    ElMessage.success('已删除，工单回到待入库')
  }
  await load()
}

async function removeInbound(payload, confirmText) {
  try {
    await ElMessageBox.confirm(confirmText, '删除入库记录', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    const result = await deleteLibraryInbound(payload)
    await reportDelete(result)
  } catch (error) {
    notifyApiError(error, { messages: { default: '删除入库记录失败' } })
  }
}

function removeBatch(group) {
  return removeInbound(
    { batch_key: group.batch_key },
    `删除 ${dayLabel(group)} 这一整批入库记录？待入库、已完成或待交接的工单会回到待入库，库位置清空，可以再一键入库。`,
  )
}

function removeRow(row) {
  const label = row.library_code || row.order_id
  return removeInbound(
    { id: row.inbound_id },
    `删除建库编号 ${label} 这一行入库记录？待入库、已完成或待交接的工单会回到待入库，库位置清空。`,
  )
}

async function openImage(image) {
  const isLatest = imageRequest.begin()
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
  try {
    const blob = await fetchFileBlob(libraryInboundImageUrl(image.id))
    if (isLatest()) previewUrl.value = URL.createObjectURL(blob)
  } catch (error) {
    if (isLatest()) notifyApiError(error, { messages: { default: '打开图片失败' } })
  }
}

onMounted(load)
onBeforeUnmount(() => {
  listRequest.cancel()
  imageRequest.cancel()
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
})
</script>

<template>
  <div class="workbench-list-page library-inbound-page">
    <WorkbenchPageHeader
      title="NGS入库记录"
      subtitle="按日期分组，可按库批次号补传图片。历史孔位标为「原有位置」。"
    />

    <img v-if="previewUrl" class="preview" :src="previewUrl" alt="">
    <section v-loading="loading" class="inbound-groups">
      <p v-if="!loading && !groups.length" class="empty-line">还没有入库记录</p>
      <article v-for="(group, index) in groups" :key="`${group.inbound_on}-${group.batch_key || 'legacy'}-${index}`" class="inbound-day">
        <header class="inbound-day-head">
          <strong>{{ dayLabel(group) }}</strong>
          <span v-if="group.legacy" class="legacy-tag">原有位置</span>
          <ElButton
            v-if="canEdit && !group.legacy"
            class="list-table-action-btn mol-round-action"
            type="danger"
            plain
            round
            :icon="Delete"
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
            <ElButton class="list-table-action-btn mol-round-action" type="primary" plain round :icon="Upload">上传图片</ElButton>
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
          <ElTableColumn prop="library_code" label="建库编号" min-width="140" />
          <ElTableColumn label="库位置" min-width="180">
            <template #default="{ row }">
              <span class="inbound-location">{{ row.location_text || row.fridge_location }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn prop="library_batch_no" label="库批次号" min-width="140" />
          <ElTableColumn prop="inbound_on" label="入库日期" width="120" />
          <ElTableColumn v-if="canEdit && !group.legacy" label="操作" width="140" align="center">
            <template #default="{ row }">
              <ElButton
                class="list-table-action-btn mol-round-action"
                type="danger"
                plain
                round
                :icon="Delete"
                @click="removeRow(row)"
              >
                删除
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </article>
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
}

.preview {
  display: block;
  max-width: min(360px, 100%);
  max-height: 240px;
  margin-bottom: 8px;
}

.empty-line {
  color: var(--el-text-color-secondary);
}
</style>
