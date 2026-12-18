<script setup>
import { ref } from 'vue'
import {
  ElButton, ElDatePicker, ElDialog, ElForm, ElFormItem, ElInput, ElInputNumber,
  ElMessage, ElOption, ElSelect, ElUpload,
} from 'element-plus'

import { affinityExtensions, createAffinityOrder, validateAffinityFiles } from '#/api/discoveryAffinityDetection'
import { notifyApiError } from '#/api/errors'

defineProps({ fields: { type: Array, required: true } })
const emit = defineEmits(['created'])
const visible = ref(false)
const saving = ref(false)
const form = ref(null)
const draft = ref({})
const files = ref([])
const longText = ['analysis_requirements', 'experiment_description']
const lengths = { target_name: 255, experiment_category: 255, group_task_name: 255, project_status: 64, project_level: 64 }

function open() {
  draft.value = {}
  files.value = []
  visible.value = true
}

async function confirm() {
  if (saving.value || !visible.value) return
  saving.value = true
  try {
    if (!await form.value.validate().catch(() => false)) return
    const uploads = files.value.map(file => file.raw)
    const message = validateAffinityFiles(uploads)
    if (message) return ElMessage.warning(message)
    await createAffinityOrder(draft.value, uploads)
    visible.value = false
    emit('created')
  } catch (error) {
    notifyApiError(error, { fallback: '新增亲和力检测失败' })
  } finally {
    saving.value = false
  }
}

defineExpose({ open })
</script>

<template>
  <ElDialog
    v-model="visible" title="新增亲和力检测" width="min(960px, 96vw)" align-center destroy-on-close
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" @closed="files = []"
  >
    <ElForm
      ref="form" :model="draft" :disabled="saving" class="order-form" label-position="top"
      :rules="{ target_name: [{ required: true, whitespace: true, message: '请填写靶点名称', trigger: 'blur' }] }"
      @submit.prevent="confirm"
    >
      <ElFormItem
        v-for="{ prop, label } in fields" :key="prop" :prop="prop" :label="label"
        :class="{ wide: longText.includes(prop) }"
      >
        <ElSelect v-if="prop === 'is_customer_project'" v-model="draft[prop]" clearable placeholder="请选择">
          <ElOption label="是" :value="true" />
          <ElOption label="否" :value="false" />
        </ElSelect>
        <ElInputNumber
          v-else-if="prop === 'sample_count'" v-model="draft[prop]" :min="0" :max="2147483647" :precision="0"
          :controls="false"
        />
        <ElDatePicker
          v-else-if="prop === 'ordered_at'" v-model="draft[prop]" type="datetime" value-format="YYYY-MM-DD HH:mm:ss"
          placeholder="默认当前时间"
        />
        <ElInput v-else-if="longText.includes(prop)" v-model="draft[prop]" type="textarea" :rows="2" maxlength="10000" />
        <ElInput v-else v-model="draft[prop]" :maxlength="lengths[prop] || 128" clearable />
      </ElFormItem>
      <ElFormItem label="订单附件" class="wide">
        <ElUpload
          v-model:file-list="files" multiple :auto-upload="false" :accept="affinityExtensions.join(',')" :limit="20"
          :on-exceed="() => ElMessage.warning('订单附件最多 20 个')"
        >
          <ElButton plain size="small">选择文件</ElButton>
          <template #tip>
            <div class="el-upload__tip">支持压缩包、图片、Excel 和 Word，最多 20 个，单个不超过 50 MB。</div>
          </template>
        </ElUpload>
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="confirm">确定</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.order-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(235px, 100%), 1fr));
  column-gap: 16px;
  max-height: 65vh;
  padding-right: 6px;
  overflow-y: auto;
}

.wide {
  grid-column: 1 / -1;
}

.order-form :deep(.el-input-number),
.order-form :deep(.el-date-editor) {
  width: 100%;
}
</style>
