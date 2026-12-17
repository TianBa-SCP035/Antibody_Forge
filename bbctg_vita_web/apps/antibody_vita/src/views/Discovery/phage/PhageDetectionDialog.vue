<script setup>
import { ref } from 'vue';
import { ElButton, ElDialog, ElForm, ElFormItem, ElInput, ElMessage } from 'element-plus';

import { handoffPhageDetection } from '#/api/discoveryPhage';
import WorkbenchDrawerField from '#/components/workbench/WorkbenchDrawerField.vue';
import { detectionListSections } from '#/views/MolecularCell/detection/detectionColumns';

const props = defineProps({ record: { type: Object, required: true } });
const visible = defineModel({ type: Boolean, required: true });
const emit = defineEmits(['closed', 'download']);
const draft = ref({});
const saving = ref(false);
const fields = Object.fromEntries(detectionListSections().flatMap(section => section.fields.map(field => [field.key, field])));
const sections = [
  {
    title: '来源',
    fields: [
      { key: 'detection_order_id', label: '检测单号' },
      { ...fields.source_transfection_order_id, maxlength: 32 },
      { ...fields.project_code, maxlength: 64 },
      { ...fields.target_name, wide: false, maxlength: 128 },
      fields.target_codes,
      { ...fields.transfection_type, maxlength: 16 },
      { ...fields.instrument_on, type: 'date' },
      fields.source_status,
      { ...fields.pm, maxlength: 64 },
      { ...fields.mouse_strain, maxlength: 128 },
      { ...fields.plate_nos, type: 'textarea' },
      { ...fields.source_discovery_id, maxlength: 32 },
    ],
  },
  {
    title: '手填',
    fields: [
      fields.species, fields.synthesis_subtype, fields.project_abbr, fields.test_sent_on,
      fields.synthesis_on, fields.remark, fields.sequence_analyst,
    ],
  },
];

function openDialog() {
  const row = props.record;
  draft.value = {
    project_code: row.project_code || '',
    target_name: row.target_name || '',
    pm: row.pm || '',
    mouse_strain: row.mouse_strain || '',
    source_status: '待检测',
  };
}

async function submit() {
  if (saving.value) return;
  if (!draft.value.project_code.trim() || !draft.value.target_name.trim()) {
    ElMessage.warning('请填写项目编号和靶点');
    return;
  }
  saving.value = true;
  try {
    const order = await handoffPhageDetection(props.record.id, props.record.revision, draft.value);
    ElMessage.success(`已交接至检测与合成，检测单号 ${order.detection_order_id}`);
    visible.value = false;
  } catch {
    // 由请求拦截器提示原因，保留手填内容。
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ElDialog
    v-model="visible"
    title="交接至检测与合成"
    width="min(720px, 94vw)"
    align-center
    destroy-on-close
    :show-close="!saving"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    @open="openDialog"
    @closed="emit('closed')"
  >
    <ElForm label-width="106px" :disabled="saving" @submit.prevent="submit">
      <section v-for="section in sections" :key="section.title">
        <h3>{{ section.title }}</h3>
        <div class="field-grid">
          <ElFormItem
            v-for="field in section.fields"
            :key="field.key"
            :class="{ wide: field.wide }"
            :label="field.label"
            :required="['project_code', 'target_name'].includes(field.key)"
          >
            <ElInput v-if="field.key === 'detection_order_id'" disabled placeholder="确认后自动生成" />
            <WorkbenchDrawerField
              v-else
              :field="field"
              :kind="field.type"
              :value="draft[field.key] || ''"
              :options="field.options"
              :clearable="field.clearable !== false"
              :disabled="saving"
              @input="draft[field.key] = $event ?? ''"
              @change="draft[field.key] = $event ?? ''"
            />
          </ElFormItem>
        </div>
      </section>
      <section class="files">
        <h3>测序文件</h3>
        <template v-if="record.files?.sequencing_qc?.length">
          <ElButton
            v-for="(name, index) in record.files.sequencing_qc"
            :key="index"
            link
            type="primary"
            @click="emit('download', record.id, 'sequencing_qc', index, name)"
          >{{ name }}</ElButton>
        </template>
        <span v-else-if="record.sequencing_qc">历史质控文本：{{ record.sequencing_qc }}（无附件）</span>
        <span v-else>暂无文件</span>
      </section>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">确认交接</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.el-form {
  max-height: 68vh;
  padding-right: 6px;
  overflow-y: auto;
}

section + section {
  padding-top: 14px;
  margin-top: 14px;
  border-top: 1px solid var(--el-border-color-lighter);
}

h3 {
  padding-left: 9px;
  margin: 0 0 12px;
  border-left: 3px solid var(--el-color-primary);
  color: var(--el-text-color-primary);
  font-size: 15px;
  line-height: 18px;
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 14px;
}

.el-form-item {
  min-width: 0;
  margin: 0;
}

.wide {
  grid-column: 1 / -1;
}

.files {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
}

.files .el-button {
  height: auto;
  margin: 0;
  white-space: normal;
}

@media (max-width: 640px) {
  .field-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
