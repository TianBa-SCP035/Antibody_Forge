<script setup lang="ts">
import type { FormInstance } from 'element-plus';
import type { CellLineOrder, CellLineOrderDraft } from '#/api/cellLineOrders';

import { computed, ref } from 'vue';
import { useUserStore } from '@vben/stores';
import {
  ElButton,
  ElDatePicker,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElOption,
  ElSelect,
} from 'element-plus';

import { createCellLineOrder, updateCellLineOrder } from '#/api/cellLineOrders';
import { notifyApiError } from '#/api/errors';

import {
  ORDER_STATUS_EMPTY_LABEL,
  orderCreateFields,
  orderEditFields,
  orderStatusStoredValue,
} from './orderFields';

const visible = defineModel<boolean>({ required: true });
const props = defineProps<{ order?: CellLineOrder | null }>();
const emit = defineEmits<{ saved: [] }>();
const userStore = useUserStore();
const form = ref<FormInstance>();
const draft = ref<CellLineOrderDraft>({});
const saving = ref(false);
const editing = computed(() => Boolean(props.order?.id));
const fields = computed(() => (editing.value ? orderEditFields : orderCreateFields));

function startForm() {
  if (props.order?.id) {
    draft.value = {
      plasmid_status: props.order.plasmid_status || ORDER_STATUS_EMPTY_LABEL,
      infection_date: props.order.infection_date || '',
      basal_cell: props.order.basal_cell || '',
      experiment_status: props.order.experiment_status || ORDER_STATUS_EMPTY_LABEL,
      remarks: props.order.remarks || '',
    };
  } else {
    const user = userStore.userInfo;
    draft.value = {
      registration_date: new Intl.DateTimeFormat('sv-SE', {
        timeZone: 'Asia/Shanghai',
      }).format(new Date()),
      ordered_by: user?.realName || user?.username || '',
    };
  }
  form.value?.clearValidate();
}

async function submit() {
  if (!form.value || saving.value) return;
  saving.value = true;
  try {
    const valid = await form.value.validate().catch(() => false);
    if (!valid) return;
    if (editing.value && props.order?.id) {
      await updateCellLineOrder(props.order.id, {
        plasmid_status: orderStatusStoredValue(draft.value.plasmid_status) || null,
        infection_date: draft.value.infection_date || null,
        basal_cell: draft.value.basal_cell || null,
        experiment_status: orderStatusStoredValue(draft.value.experiment_status) || null,
        remarks: draft.value.remarks || null,
      });
      ElMessage.success('已保存');
    } else {
      await createCellLineOrder(draft.value);
      ElMessage.success('已下单');
    }
    visible.value = false;
    emit('saved');
  } catch (error) {
    notifyApiError(error, { fallback: editing.value ? '保存失败，请重试' : '下单失败，请重试' });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ElDialog
    v-model="visible"
    :title="editing ? '编辑' : '细胞下单'"
    width="min(920px, 94vw)"
    align-center
    destroy-on-close
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @open="startForm"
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
      <template v-for="field in fields" :key="field.key">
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
          <ElSelect
            v-else-if="field.type === 'select'"
            v-model="draft[field.key]"
            clearable
            :placeholder="`请选择${field.label}`"
          >
            <ElOption
              v-for="item in field.options"
              :key="item"
              :label="item"
              :value="item"
            />
          </ElSelect>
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
      <ElButton type="primary" :loading="saving" @click="submit">{{ editing ? '保存' : '确认下单' }}</ElButton>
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

.order-form :deep(.el-date-editor),
.order-form :deep(.el-select) {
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
