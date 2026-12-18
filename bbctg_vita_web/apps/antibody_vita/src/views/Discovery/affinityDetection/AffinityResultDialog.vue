<script setup>
import { ref } from 'vue'
import { ElButton, ElDialog, ElMessage, ElUpload } from 'element-plus'

import { affinityExtensions, saveAffinityResults, validateAffinityFiles } from '#/api/discoveryAffinityDetection'
import { notifyApiError } from '#/api/errors'

const emit = defineEmits(['confirm'])
const visible = ref(false)
const files = ref([])
const saving = ref(false)
let currentRow

function open(row) {
  currentRow = row
  files.value = row.experiment_result.map(file => ({
    id: file.id, name: file.name, uid: -file.id, status: 'success',
  }))
  visible.value = true
}

async function confirm() {
  if (!visible.value || saving.value) return
  const added = files.value.filter(file => !file.id).map(file => file.raw)
  const message = validateAffinityFiles(added)
  if (message) return ElMessage.warning(message)
  const kept = new Set(files.value.map(file => file.id))
  const removed = currentRow.experiment_result.map(file => file.id).filter(id => !kept.has(id))
  if (!added.length && !removed.length) {
    visible.value = false
    return
  }
  saving.value = true
  try {
    const saved = await saveAffinityResults(currentRow, added, removed)
    emit('confirm', currentRow, saved)
    visible.value = false
  } catch (error) {
    notifyApiError(error, { fallback: '实验结果保存失败' })
  } finally {
    saving.value = false
  }
}

function reset() {
  files.value = []
  currentRow = null
}

defineExpose({ open })
</script>

<template>
  <ElDialog
    v-model="visible"
    title="上传实验结果"
    width="min(560px, 94vw)"
    align-center
    destroy-on-close
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @closed="reset"
  >
    <ElUpload
      v-model:file-list="files"
      drag
      multiple
      :auto-upload="false"
      :disabled="saving"
      :accept="affinityExtensions.join(',')"
      :limit="20"
      :on-exceed="() => ElMessage.warning('每条记录最多选择 20 个文件')"
    >
      <div class="el-upload__text">拖拽文件到此处，或<em>点击选择文件</em></div>
      <template #tip>
        <div class="el-upload__tip">
          支持压缩包、图片、Excel 和 Word，最多 20 个，单个不超过 50 MB。新增和移除在确定后生效。
        </div>
      </template>
    </ElUpload>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!files.length && !currentRow?.experiment_result?.length" @click="confirm">
        确定
      </ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
:deep(.el-upload-list) {
  max-height: 32vh;
  overflow-y: auto;
}

</style>
