<script setup lang="ts">
import type { FormInstance, UploadUserFile } from 'element-plus';
import type { PhageRecord, PhageUploadRules } from '#/api/discoveryPhage';

import { ref } from 'vue';
import { ElButton, ElDatePicker, ElDialog, ElForm, ElFormItem, ElInput, ElMessage, ElOption, ElSelect, ElUpload } from 'element-plus';

import { createPhageRecord, expandPhageRecord, updatePhageRecord } from '#/api/discoveryPhage';
import { phageColumns, phageDraft, phageFileDraft, phagePayload, removedFileIndices } from './phageColumns';

const props = defineProps<{ upload: PhageUploadRules; record?: PhageRecord | null; expanding?: boolean }>();
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ created: [record: PhageRecord]; updated: [record: PhageRecord] }>();
const form = ref<FormInstance>();
const draft = ref(phageDraft());
const files = ref<Record<string, UploadUserFile[]>>({});
const saving = ref(false);

function openDialog() {
  draft.value = phageDraft(props.record ?? {});
  files.value = phageFileDraft(props.record?.files);
  form.value?.clearValidate();
}

async function submit() {
  if (!form.value || saving.value) return;
  saving.value = true;
  try {
    if (!await form.value.validate().catch(() => false)) return;
    const data = new FormData();
    const removed: Record<string, number[]> = {};
    data.append('payload', JSON.stringify(phagePayload(draft.value)));
    for (const [field, items] of Object.entries(files.value)) {
      if (props.record) removed[field] = removedFileIndices(props.record.files[field] ?? [], items);
      for (const { raw, uid } of items) {
        if (uid !== undefined && uid < 0) continue;
        if (!raw || !props.upload.extensions[field]?.some(ext => raw.name.toLowerCase().endsWith(ext))) {
          ElMessage.warning(`附件格式不支持：${raw?.name ?? ''}`);
          return;
        }
        if (!raw.size || raw.size > props.upload.max_bytes) {
          ElMessage.warning(`附件为空或超出大小限制：${raw.name}`);
          return;
        }
        data.append(field, raw);
      }
    }
    if (props.record) {
      data.append('record_id', String(props.record.id));
      data.append('revision', props.record.revision);
      data.append('removed', JSON.stringify(removed));
      if (props.expanding) {
        emit('created', await expandPhageRecord(data));
      } else {
        emit('updated', await updatePhageRecord(data));
      }
    } else {
      emit('created', await createPhageRecord(data));
    }
    visible.value = false;
  } catch {
    // 请求拦截器显示错误，保留表单和附件供重试。
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ElDialog
    v-model="visible"
    :title="expanding ? '记录展开' : record ? '编辑噬菌体记录' : '新增噬菌体记录'"
    width="min(960px, 94vw)"
    align-center
    destroy-on-close
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @open="openDialog"
  >
    <p class="create-note">
      <span v-if="expanding">点击「确定」将另存为新记录，不修改原记录及其附件。</span>
      每个质控附件栏最多 {{ upload.max_files }} 个文件，单个文件不超过 {{ upload.max_bytes / 1024 / 1024 }} MB
    </p>
    <ElForm
      ref="form"
      class="phage-form"
      :model="draft"
      :disabled="saving"
      label-position="top"
      scroll-to-error
      @submit.prevent="submit"
    >
      <ElFormItem
        v-for="column in phageColumns"
        :key="column.field"
        :label="column.label"
        :prop="column.field"
        :rules="column.field === 'project_code' && (expanding || !record || record.project_code)
          ? [{ required: true, whitespace: true, message: `请填写${column.label}`, trigger: 'blur' }]
          : []"
      >
        <ElUpload
          v-if="column.attachment"
          v-model:file-list="files[column.field]"
          :accept="upload.extensions[column.field]?.join(',')"
          :auto-upload="false"
          :disabled="saving"
          :limit="upload.max_files"
          multiple
          :on-exceed="() => ElMessage.warning(`每列最多上传 ${upload.max_files} 个文件`)"
        >
          <ElButton>选择文件</ElButton>
          <template #tip>
            <div class="el-upload__tip">{{ column.hint }}</div>
            <div v-if="record && !record.files[column.field] && record[column.field]" class="el-upload__tip">
              原有文本：{{ record[column.field] }}。上传文件将替换该文本
            </div>
          </template>
        </ElUpload>
        <ElDatePicker
          v-else-if="column.date || column.datetime"
          v-model="draft[column.field]"
          :type="column.datetime ? 'datetime' : 'date'"
          :value-format="column.datetime ? 'YYYY-MM-DD HH:mm:ss' : 'YYYY-MM-DD'"
          :placeholder="`请选择${column.label}`"
        />
        <ElSelect
          v-else-if="column.options"
          v-model="draft[column.field]"
          :placeholder="`请选择${column.label}`"
          clearable
        >
          <ElOption v-for="option in column.options" :key="option" :label="option" :value="option" />
        </ElSelect>
        <ElInput
          v-else
          v-model="draft[column.field]"
          :maxlength="column.maxLength ?? 1000"
          :placeholder="`请输入${column.label}`"
          clearable
        />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">{{ expanding ? '确定' : '保存' }}</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.create-note {
  margin: 0 0 16px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.phage-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr));
  gap: 0 16px;
  max-height: min(65vh, 640px);
  padding: 0 6px;
  overflow-y: auto;
}

.phage-form :deep(.el-date-editor),
.phage-form :deep(.el-form-item__content > div) {
  width: 100%;
}
</style>
