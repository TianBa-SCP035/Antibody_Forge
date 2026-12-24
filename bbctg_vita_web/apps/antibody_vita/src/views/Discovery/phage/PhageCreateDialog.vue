<script setup lang="ts">
import type { FormInstance } from 'element-plus';
import type { PhageRecord } from '#/api/discoveryPhage';

import { ref } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import { ElButton, ElDatePicker, ElDialog, ElForm, ElFormItem, ElInput, ElMessage, ElRadio, ElRadioGroup } from 'element-plus';

import { createPhageRecord } from '#/api/discoveryPhage';
import { libraryColumns, phageDraft, sourceColumns } from './phageColumns';

const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ created: [records: PhageRecord[]] }>();
const form = ref<FormInstance>();
const draft = ref(phageDraft());
const addLibrary = ref(false);
const libraries = ref<Record<string, string>[]>([]);
const saving = ref(false);
let sequence = 0;

function emptyLibrary() {
  return { key: String(++sequence), library_code: '', effective_library_size: '', library_completed_at: '' };
}

function openDialog() {
  draft.value = phageDraft();
  addLibrary.value = false;
  libraries.value = [emptyLibrary()];
  form.value?.clearValidate();
}

function setAddLibrary(value: string | number | boolean | undefined) {
  const enabled = Boolean(value);
  addLibrary.value = enabled;
  if (enabled && !libraries.value.length) libraries.value = [emptyLibrary()];
}

function addLibraryRow() {
  if (saving.value) return;
  libraries.value.push(emptyLibrary());
}

function libraryPayloads() {
  if (!addLibrary.value) return [{}];
  const rows = libraries.value
    .map(row => Object.fromEntries(libraryColumns.map(({ field }) => [field, (row[field] ?? '').trim()])))
    .filter(row => Object.values(row).some(Boolean));
  const codes = rows.map(row => row.library_code).filter(Boolean);
  if (new Set(codes).size !== codes.length) throw new Error('建库编号不能重复');
  return rows.length ? rows : [{}];
}

async function submit() {
  if (!form.value || saving.value) return;
  saving.value = true;
  const saved: PhageRecord[] = [];
  try {
    if (!await form.value.validate().catch(() => false)) return;
    const source = Object.fromEntries(sourceColumns.map(({ field }) => [field, (draft.value[field] ?? '').trim()]));
    let rows: Record<string, string>[];
    try {
      rows = libraryPayloads();
    } catch (error) {
      ElMessage.warning((error as Error).message);
      return;
    }
    for (const library of rows) {
      const data = new FormData();
      data.append('payload', JSON.stringify({ ...source, ...library }));
      saved.push(await createPhageRecord(data));
    }
    emit('created', saved);
    visible.value = false;
  } catch {
    if (saved.length) {
      emit('created', saved);
      ElMessage.warning(`已保存 ${saved.length} 条文库构建数据，其余内容已保留，请核对后重试`);
    }
    // 请求拦截器显示错误，保留表单供重试。
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ElDialog
    v-model="visible"
    title="新增噬菌体记录"
    width="min(760px, 94vw)"
    align-center
    destroy-on-close
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @open="openDialog"
  >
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
        v-for="column in sourceColumns"
        :key="column.field"
        :label="column.label"
        :prop="column.field"
        :rules="column.field === 'project_code'
          ? [{ required: true, whitespace: true, message: `请填写${column.label}`, trigger: 'blur' }]
          : []"
      >
        <ElDatePicker
          v-if="column.date"
          v-model="draft[column.field]"
          type="date"
          value-format="YYYY-MM-DD"
          :placeholder="`请选择${column.label}`"
        />
        <ElInput
          v-else
          v-model="draft[column.field]"
          :maxlength="column.maxLength ?? 1000"
          :placeholder="`请输入${column.label}`"
          clearable
        />
      </ElFormItem>
      <ElFormItem class="library-choice" label="是否添加文库构建数据">
        <ElRadioGroup :model-value="addLibrary" @update:model-value="setAddLibrary">
          <ElRadio :value="false">否</ElRadio>
          <ElRadio :value="true">是</ElRadio>
        </ElRadioGroup>
      </ElFormItem>
      <template v-if="addLibrary">
        <section v-for="(row, index) in libraries" :key="row.key" class="library-block">
          <div class="library-heading">
            <strong>文库构建数据 {{ index + 1 }}</strong>
            <ElButton
              v-if="index === libraries.length - 1"
              type="primary"
              plain
              circle
              size="small"
              :icon="Plus"
              :disabled="saving"
              aria-label="添加文库构建数据"
              title="添加一条文库构建数据"
              @click="addLibraryRow"
            />
            <ElButton
              v-if="libraries.length > 1"
              link
              type="danger"
              :disabled="saving"
              @click="libraries.splice(index, 1)"
            >移除</ElButton>
          </div>
          <ElFormItem v-for="column in libraryColumns" :key="column.field" :label="column.label">
            <ElDatePicker
              v-if="column.datetime"
              v-model="row[column.field]"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              :placeholder="`请选择${column.label}`"
            />
            <ElInput
              v-else
              v-model="row[column.field]"
              :maxlength="column.maxLength ?? 64"
              :placeholder="`请输入${column.label}`"
              clearable
            />
          </ElFormItem>
        </section>
      </template>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">保存</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.phage-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr));
  gap: 0 16px;
  max-height: min(65vh, 640px);
  padding: 0 6px;
  overflow-y: auto;
}

.library-choice,
.library-block {
  grid-column: 1 / -1;
}

.library-block {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr));
  gap: 0 16px;
  margin-bottom: 8px;
}

.library-heading {
  display: flex;
  grid-column: 1 / -1;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.library-heading .el-button.is-link {
  margin-left: auto;
}

.phage-form :deep(.el-date-editor),
.phage-form :deep(.el-form-item__content > div) {
  width: 100%;
}
</style>
