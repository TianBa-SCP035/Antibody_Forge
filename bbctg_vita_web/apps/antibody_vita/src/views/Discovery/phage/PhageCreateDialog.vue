<script setup lang="ts">
import type { FormInstance, UploadUserFile } from 'element-plus';
import type { PhageRecord, PhageUploadRules } from '#/api/discoveryPhage';

import { computed, ref } from 'vue';
import { ElButton, ElDatePicker, ElDialog, ElForm, ElFormItem, ElInput, ElMessage, ElOption, ElSelect, ElUpload } from 'element-plus';

import { createPhageRecord, updatePhageRecord } from '#/api/discoveryPhage';
import { libraryColumns, phageColumns, phageDraft, phageFileDraft, phagePayload, removedFileIndices, sourceColumns } from './phageColumns';

const props = defineProps<{ upload: PhageUploadRules; record?: PhageRecord | null }>();
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ created: [record: PhageRecord]; updated: [record: PhageRecord] }>();
const columns = computed(() => props.record ? phageColumns : sourceColumns);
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
    const payload = props.record
      ? phagePayload(draft.value)
      : Object.fromEntries(sourceColumns.map(({ field }) => [field, (draft.value[field] ?? '').trim()]));
    if (props.record) {
      for (const { field } of libraryColumns) delete payload[field];
    }
    data.append('payload', JSON.stringify(payload));
    if (props.record) {
      for (const [field, items] of Object.entries(files.value)) {
        removed[field] = removedFileIndices(props.record.files[field] ?? [], items);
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
      data.append('record_id', String(props.record.id));
      data.append('revision', props.record.revision);
      data.append('removed', JSON.stringify(removed));
      emit('updated', await updatePhageRecord(data));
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
    :title="record ? '编辑噬菌体记录' : '新增噬菌体记录'"
    :width="record ? 'min(960px, 94vw)' : 'min(560px, 94vw)'"
    align-center
    destroy-on-close
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @open="openDialog"
  >
    <p v-if="record" class="create-note">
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
        v-for="column in columns"
        :key="column.field"
        :label="column.label"
        :prop="column.field"
        :rules="column.field === 'project_code' && (!record || record.project_code)
          ? [{ required: true, whitespace: true, message: `请填写${column.label}`, trigger: 'blur' }]
          : []"
      >
        <span v-if="record && libraryColumns.includes(column)">{{ draft[column.field] || '—' }}</span>
        <ElUpload
          v-else-if="column.attachment"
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
      <ElButton type="primary" :loading="saving" @click="submit">保存</ElButton>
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
