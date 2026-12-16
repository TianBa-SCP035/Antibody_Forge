<script setup lang="ts">
import type { FormInstance } from 'element-plus';
import type { PhageDraft } from './phageColumns';

import { ref } from 'vue';
import { ElButton, ElDatePicker, ElDialog, ElForm, ElFormItem, ElInput } from 'element-plus';

import { phageColumns, phageDraft } from './phageColumns';

const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ created: [record: PhageDraft] }>();
const form = ref<FormInstance>();
const draft = ref(phageDraft());
const saving = ref(false);

function openDialog() {
  draft.value = phageDraft();
  form.value?.clearValidate();
}

async function submit() {
  if (!form.value || saving.value) return;
  saving.value = true;
  try {
    if (!await form.value.validate().catch(() => false)) return;
    emit('created', phageDraft(draft.value));
    visible.value = false;
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ElDialog
    v-model="visible"
    title="新增噬菌体记录"
    width="min(960px, 94vw)"
    align-center
    destroy-on-close
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @open="openDialog"
  >
    <p class="create-note">仅添加到当前页面，不写入数据库，刷新浏览器后清空</p>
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
        :rules="column.field === 'project_code'
          ? [{ required: true, whitespace: true, message: '请填写项目编号', trigger: 'blur' }]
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
          :maxlength="column.field === 'project_code' ? 64 : 1000"
          :placeholder="`请输入${column.label}`"
          clearable
        />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">添加到列表</ElButton>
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

.phage-form :deep(.el-date-editor) {
  width: 100%;
}
</style>
