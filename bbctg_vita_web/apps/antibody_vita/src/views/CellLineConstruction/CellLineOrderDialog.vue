<script setup lang="ts">
import type { FormInstance } from 'element-plus';
import type { CellLineOrderDraft } from '#/api/cellLineOrders';

import { ref } from 'vue';
import { useUserStore } from '@vben/stores';
import {
  ElButton,
  ElDatePicker,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
} from 'element-plus';

import { createCellLineOrder } from '#/api/cellLineOrders';
import { notifyApiError } from '#/api/errors';

import { orderFields } from './orderFields';

const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ created: [] }>();
const userStore = useUserStore();
const form = ref<FormInstance>();
const draft = ref<CellLineOrderDraft>({});
const saving = ref(false);

function startOrder() {
  const user = userStore.userInfo;
  draft.value = {
    registration_date: new Intl.DateTimeFormat('sv-SE', {
      timeZone: 'Asia/Shanghai',
    }).format(new Date()),
    ordered_by: user?.realName || user?.username || '',
  };
  form.value?.clearValidate();
}

async function submit() {
  if (!form.value || saving.value) return;
  saving.value = true;
  try {
    const valid = await form.value.validate().catch(() => false);
    if (!valid) return;
    await createCellLineOrder(draft.value);
    visible.value = false;
    ElMessage.success('已下单');
    emit('created');
  } catch (error) {
    notifyApiError(error, { fallback: '下单失败，请重试' });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ElDialog
    v-model="visible"
    title="细胞下单"
    width="min(920px, 94vw)"
    align-center
    destroy-on-close
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @open="startOrder"
  >
    <ElForm
      ref="form"
      class="order-form"
      label-position="top"
      :model="draft"
      :disabled="saving"
      scroll-to-error
      @submit.prevent="submit"
    >
      <template v-for="field in orderFields" :key="field.key">
        <ElFormItem
          :label="field.label"
          :prop="field.key"
          :class="{ 'full-row': field.type === 'textarea' }"
          :rules="field.required ? [{
            required: true,
            whitespace: true,
            message: `请填写${field.label}`,
            trigger: 'blur',
          }] : []"
        >
          <template #label>
            {{ field.label }}
            <span v-if="field.hint && field.type !== 'date'" class="field-hint">
              （{{ field.hint }}）
            </span>
          </template>
          <ElDatePicker
            v-if="field.type === 'date'"
            v-model="draft[field.key]"
            type="date"
            value-format="YYYY-MM-DD"
            :placeholder="`请选择${field.label}`"
          />
          <ElInput
            v-else
            v-model="draft[field.key]"
            :type="field.type || 'text'"
            :maxlength="field.max"
            :show-word-limit="field.type === 'textarea'"
            :placeholder="field.hint ? `请输入${field.label}（${field.hint}）` : `请输入${field.label}`"
            :rows="field.key === 'test_requirements' ? 3 : 2"
          />
          <div v-if="field.type === 'date' && field.hint" class="field-subhint">
            {{ field.hint }}
          </div>
        </ElFormItem>
      </template>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">确认下单</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.order-form {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 4px 16px;
  max-height: 68vh;
  padding: 0 6px;
  overflow-y: auto;
}

.order-form :deep(.el-date-editor) {
  width: 100%;
}

.full-row {
  grid-column: 1 / -1;
  margin: 0 0 18px;
}

.field-hint {
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.field-subhint {
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

@media (max-width: 720px) {
  .order-form {
    grid-template-columns: 1fr;
  }
}
</style>
