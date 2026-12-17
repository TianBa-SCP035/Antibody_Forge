<script setup>
import { ref } from 'vue';
import { ElButton, ElDialog, ElForm, ElFormItem, ElMessage } from 'element-plus';

import { handoffPhageNgs } from '#/api/discoveryPhage';
import { displayTags, splitTags } from '#/components/workbench/fieldSchema';
import WorkbenchDrawerField from '#/components/workbench/WorkbenchDrawerField.vue';
import { WORKBENCH_PRIORITY_DEFAULT } from '#/utils/serumProjectStatus';
import { BUILD_PHAGE_NGS, orderEditorSections } from '#/views/MolecularCell/library/libraryColumns';

const props = defineProps({ record: { type: Object, required: true } });
const visible = defineModel({ type: Boolean, required: true });
const emit = defineEmits(['closed']);
const [section] = orderEditorSections(BUILD_PHAGE_NGS, {}, { sampleOnly: true });
const draft = ref({});
const saving = ref(false);

function openDialog() {
  const row = props.record;
  draft.value = {
    received_on: row.ngs_date || '',
    plasmid_handoff_person: '',
    source_project_code: row.project_code || '',
    mouse_strain: row.mouse_strain || '',
    target_name: row.target_name || '',
    target_codes: [],
    study_type: '',
    pm: row.pm || '',
    priority: WORKBENCH_PRIORITY_DEFAULT,
    sample_batch: row.ngs_batch || '',
    sample_concentration: row.ngs_concentration || '',
    positive_rate: row.positive_rate || '',
    // 列表把附件名拼成展示文字，只有历史纯文本可以作为结论。
    sample_qc: row.files?.ngs_qc?.length ? '' : row.ngs_qc || '',
  };
}

function setTarget({ name, codes }) {
  draft.value.target_name = name;
  draft.value.target_codes = codes;
}

function setField(field, value) {
  draft.value[field.key] = field.type === 'tags' ? displayTags(value) : value ?? '';
}

async function submit() {
  if (saving.value) return;
  const missing = section.fields.filter(field => {
    const key = field.type === 'target' ? 'target_name' : field.key;
    return !String(draft.value[key] ?? '').trim();
  });
  if (missing.length) {
    ElMessage.warning(`请填写${missing.map(field => field.label).join('、')}`);
    return;
  }
  saving.value = true;
  try {
    await handoffPhageNgs(props.record.id, props.record.revision, draft.value);
    ElMessage.success('已交接至文库构建 · 噬菌体NGS');
    visible.value = false;
  } catch {
    // 请求拦截器提示错误，保留本次填写内容。
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ElDialog
    v-model="visible"
    title="交接至噬菌体NGS"
    width="min(700px, 94vw)"
    align-center
    destroy-on-close
    :show-close="!saving"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    @open="openDialog"
    @closed="emit('closed')"
  >
    <h3>{{ section.title }}</h3>
    <ElForm class="sample-form" label-width="112px" :disabled="saving" @submit.prevent="submit">
      <ElFormItem
        v-for="field in section.fields"
        :key="field.key"
        :class="{ wide: field.wide }"
        :label="field.label"
      >
        <WorkbenchDrawerField
          :field="field"
          :kind="field.type"
          :options="field.options"
          :clearable="field.clearable !== false"
          :target-name="draft.target_name"
          :value="field.type === 'target' ? draft.target_codes : field.type === 'tags' ? splitTags(draft[field.key]) : draft[field.key]"
          :disabled="saving"
          @input="setField(field, $event)"
          @change="setField(field, $event)"
          @target-change="setTarget"
        />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">确认交接</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
h3 {
  margin: 0 0 14px;
  padding-left: 9px;
  border-left: 3px solid var(--el-color-primary);
  color: var(--el-text-color-primary);
  font-size: 15px;
  line-height: 18px;
}

.sample-form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 14px;
}

.sample-form .el-form-item {
  min-width: 0;
  margin: 0;
}

.wide {
  grid-column: 1 / -1;
}

@media (max-width: 640px) {
  .sample-form {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
