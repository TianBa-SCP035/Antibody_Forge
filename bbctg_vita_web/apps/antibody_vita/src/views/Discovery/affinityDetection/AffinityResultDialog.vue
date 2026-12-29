<script setup>
import { computed, ref, shallowRef } from 'vue'
import { ElButton, ElDialog, ElMessage, ElUpload } from 'element-plus'

import { affinityResultExtensions, saveAffinityResults, validateAffinityFiles } from '#/api/discoveryAffinityDetection'
import { notifyApiError } from '#/api/errors'

const emit = defineEmits(['confirm'])
const visible = ref(false)
const files = ref({ experiment_result: [], raw_data: [] })
const saving = ref(false)
const currentRow = shallowRef(null)
const groups = [
  { key: 'experiment_result', title: '上传实验结果' },
  { key: 'raw_data', title: '上传原始数据' },
]

function open(row) {
  currentRow.value = row
  for (const { key } of groups) {
    files.value[key] = (row[key] ?? []).map(file => ({
      id: file.id, name: file.name, uid: -file.id, status: 'success',
    }))
  }
  visible.value = true
}

const changes = computed(() => {
  const added = {}
  const removed = []
  for (const { key } of groups) {
    const list = files.value[key]
    added[key] = list.filter(file => !file.id).map(file => file.raw)
    const kept = new Set(list.map(file => file.id))
    for (const file of currentRow.value?.[key] ?? []) {
      if (!kept.has(file.id)) removed.push(file.id)
    }
  }
  return { added, removed }
})

const hasChanges = computed(() => changes.value.removed.length
  || Object.values(changes.value.added).some(list => list.length))

async function confirm() {
  if (!visible.value || saving.value || !hasChanges.value) return
  const { added, removed } = changes.value
  for (const { key, title } of groups) {
    const message = validateAffinityFiles(added[key], affinityResultExtensions)
    if (message) return ElMessage.warning(`${title}：${message}`)
  }
  const row = currentRow.value
  saving.value = true
  try {
    const saved = await saveAffinityResults(row, added.experiment_result, removed, added.raw_data)
    emit('confirm', row, saved)
    visible.value = false
  } catch (error) {
    notifyApiError(error, { fallback: '实验结果保存失败' })
  } finally {
    saving.value = false
  }
}

function reset() {
  files.value = { experiment_result: [], raw_data: [] }
  currentRow.value = null
}

defineExpose({ open })
</script>

<template>
  <ElDialog
    v-model="visible"
    title="上传实验结果"
    width="min(820px, 94vw)"
    align-center
    destroy-on-close
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @closed="reset"
  >
    <div class="upload-sections">
      <section v-for="group in groups" :key="group.key">
        <h3 class="upload-title">{{ group.title }}</h3>
        <ElUpload
          v-model:file-list="files[group.key]"
          drag
          multiple
          :auto-upload="false"
          :disabled="saving"
          :accept="affinityResultExtensions.join(',')"
          :limit="20"
          :on-exceed="() => ElMessage.warning(`${group.title}：最多保留 20 个文件`)"
        >
          <div class="el-upload__text">拖拽文件到此处，或<em>点击选择文件</em></div>
        </ElUpload>
      </section>
    </div>
    <div class="el-upload__tip">
      两个区域可分别上传 ZIP、Excel 或 Word 文件，各最多 20 个，单个不超过 50 MB。新增和移除在确定后生效。
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!hasChanges" @click="confirm">
        确定
      </ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.upload-sections {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  max-height: 65vh;
  overflow: auto;
}

.upload-title {
  margin: 0 0 8px;
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 600;
}

:deep(.el-upload-list) {
  max-height: 32vh;
  overflow-y: auto;
}

@media (max-width: 640px) {
  .upload-sections {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
