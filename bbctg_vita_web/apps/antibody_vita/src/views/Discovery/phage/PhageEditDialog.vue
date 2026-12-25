<script setup lang="ts">
import type { UploadUserFile } from 'element-plus';
import type { PhageRecord, PhageUploadRules } from '#/api/discoveryPhage';
import type { phageGroups } from './phageColumns';

import { nextTick, ref } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import { ElButton, ElDatePicker, ElDialog, ElForm, ElFormItem, ElInput, ElMessage, ElMessageBox, ElOption, ElSelect, ElUpload } from 'element-plus';

import { createPhageRecord, updatePhageRecord } from '#/api/discoveryPhage';
import { experimentColumns, experimentEditGroups, hasExperiment, libraryColumns, phageCodeAlertTitle, phageCodeConflict, phageDraft, phageFileDraft, removedFileIndices } from './phageColumns';

type Group = ReturnType<typeof phageGroups>[number];
type Build = Group['builds'][number];
const props = defineProps<{ group: Group; canCreate: boolean; upload: PhageUploadRules; records?: PhageRecord[] }>();
const emit = defineEmits<{ closed: []; saved: [records: PhageRecord[]] }>();
const visible = ref(true);
function statusChoices(row: Row, options: string[]) {
  const current = row.values.project_status;
  return current && !options.includes(current) ? [current, ...options] : options;
}
const editGroups = experimentEditGroups();
const saving = ref(false);
const panel = ref<HTMLElement>();
let sequence = 0;

function draftRow(record?: PhageRecord) {
  const files: Record<string, UploadUserFile[]> = phageFileDraft(record?.files);
  return { key: ++sequence, record, values: phageDraft(record), files };
}

type Row = ReturnType<typeof draftRow>;
type Section = { build?: Build; rows: Row[] };
// 只有交接来源本身还没有建库和实验内容时，才可用它补录第一条。
const sections = ref<Section[]>([]);
const unassigned = [];
for (const row of props.group.unassigned) {
  if (hasExperiment(row) || !props.group.builds.length) unassigned.push(draftRow(row));
}
for (const build of props.group.builds) {
  if (build.readOnly) continue;
  const rows = build.records.filter(hasExperiment).map(draftRow);
  if (!rows.length && build.library_code && props.canCreate) rows.push(draftRow());
  sections.value.push({ build, rows });
}
if (unassigned.length) sections.value.push({ rows: unassigned });
if (!sections.value.length && props.canCreate) sections.value.push({ rows: [draftRow()] });

async function addRow(section: Section) {
  if (!props.canCreate || saving.value) return;
  const row = draftRow();
  section.rows.push(row);
  await nextTick();
  const item = panel.value?.querySelector<HTMLElement>(`[data-row="${row.key}"]`);
  item?.scrollIntoView({ block: 'nearest' });
  item?.querySelector('input')?.focus({ preventScroll: true });
}

function prepare(row: Row, build: Build | undefined) {
  const data = new FormData();
  const values: Record<string, string> = {};
  const removed: Record<string, number[]> = {};
  const original = phageDraft(row.record);
  for (const { field, attachment } of experimentColumns) {
    if (!attachment) {
      const value = String(row.values[field] ?? '').trim();
      if (value !== original[field]) values[field] = value;
      continue;
    }
    const files = row.files[field] ?? [];
    const indices = removedFileIndices(row.record?.files[field] ?? [], files);
    if (indices.length) removed[field] = indices;
    for (const { raw, uid } of files) {
      if (uid !== undefined && uid < 0) continue;
      if (!raw || !props.upload.extensions[field]?.some(ext => raw.name.toLowerCase().endsWith(ext))) {
        throw new Error(`附件格式不支持：${raw?.name ?? ''}`);
      }
      if (!raw.size || raw.size > props.upload.max_bytes) throw new Error(`附件为空或超出大小限制：${raw.name}`);
      data.append(field, raw);
    }
  }
  if (!Object.keys(values).length && !Object.keys(removed).length && !Array.from(data.keys()).length) return;

  const record = row.record;
  if (!record) {
    if (!props.canCreate) throw new Error('补充多条记录需要新增噬菌体记录权限');
    values.source_id = String(props.group.source.id);
    if (build?.id) values.library_id = String(build.id);
  }
  if (record) {
    data.append('record_id', String(record.id));
    data.append('revision', record.revision);
    data.append('removed', JSON.stringify(removed));
  }
  data.append('payload', JSON.stringify(values));
  return { row, data, record };
}

function phageCodeConflictMessage(row: Row) {
  const code = String(row.values.phage_code ?? '').trim();
  const original = String(row.record?.phage_code ?? '').trim();
  if (row.record && code === original) return '';
  const sourceId = props.group.source.id;
  const drafts = sections.value.flatMap(section => section.rows)
    .filter(item => item.record || hasExperiment({ ...item.values, files: item.files }));
  const draftIds = new Set(drafts.map(item => item.record?.id).filter(Boolean));
  const rows = [
    ...(props.records ?? props.group.records).filter(item => !draftIds.has(item.id)),
    ...drafts
      .filter(item => item.key !== row.key)
      .map(item => ({ id: item.record?.id, source_id: sourceId, phage_code: item.values.phage_code })),
  ];
  return phageCodeConflict(code, rows, row.record?.id, sourceId);
}

function alertPhageCodeConflict(row: Row) {
  const conflict = phageCodeConflictMessage(row);
  if (!conflict) return false;
  void ElMessageBox.alert(conflict, phageCodeAlertTitle(conflict), { type: 'warning', confirmButtonText: '知道了' });
  return true;
}

async function submit() {
  if (saving.value) return;
  saving.value = true;
  const saved: PhageRecord[] = [];
  try {
    const pending = [];
    try {
      for (const { rows, build } of sections.value) {
        for (const row of rows) {
          const change = prepare(row, build);
          if (change) pending.push(change);
        }
      }
    } catch (error) {
      ElMessage.warning((error as Error).message);
      return;
    }
    for (const { row } of pending) {
      if (alertPhageCodeConflict(row)) return;
    }
    for (const { row, data, record } of pending) {
      const result = await (record ? updatePhageRecord(data) : createPhageRecord(data));
      saved.push(result);
      // 单条接口分别提交，后续失败重试时跳过已保存的行和附件。
      Object.assign(row, draftRow(result), { key: row.key });
    }
    if (saved.length) ElMessage.success(`已保存 ${saved.length} 条噬菌体产生数据`);
    visible.value = false;
  } catch {
    if (saved.length) ElMessage.warning(`已保存 ${saved.length} 条，其余内容已保留，请核对后重试`);
  } finally {
    if (saved.length) emit('saved', saved);
    saving.value = false;
  }
}
</script>

<template>
  <ElDialog
    v-model="visible"
    title="编辑噬菌体记录"
    width="min(1140px, 95vw)"
    align-center
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @closed="emit('closed')"
  >
    <p class="summary">
      来源：{{ group.source.project_code }}　靶点：{{ group.source.target_name || '—' }}　共 {{ group.builds.length }} 条文库构建数据
    </p>
    <div ref="panel" class="editor-panel">
      <section v-for="(section, i) in sections" :key="section.build?.key ?? 'unassigned'">
        <header>
          <template v-if="section.build">
            <strong>文库构建数据 {{ i + 1 }}</strong>
            <span v-for="column in libraryColumns" :key="column.field">
              {{ column.label }}：{{ section.build[column.field as keyof Build] || '—' }}
            </span>
          </template>
          <strong v-else>噬菌体产生数据</strong>
          <ElButton
            v-if="canCreate && !section.rows.length"
            type="primary"
            plain
            circle
            size="small"
            :icon="Plus"
            :disabled="saving"
            aria-label="添加噬菌体产生数据"
            title="添加一条噬菌体产生数据"
            @click="addRow(section)"
          />
        </header>
        <p v-if="!section.rows.length" class="note">暂无产生数据，补充新记录需要新增权限。</p>
        <article v-for="(row, j) in section.rows" :key="row.key" :data-row="row.key">
          <div class="row-heading">
            <strong>噬菌体产生数据 {{ section.build ? `${i + 1}.${j + 1}` : j + 1 }}</strong>
            <ElButton
              v-if="canCreate && j === section.rows.length - 1"
              type="primary"
              plain
              circle
              size="small"
              :icon="Plus"
              :disabled="saving"
              :aria-label="section.build?.library_code ? `添加噬菌体产生数据（建库编号 ${section.build.library_code}）` : '添加噬菌体产生数据'"
              title="添加一条噬菌体产生数据"
              @click="addRow(section)"
            />
            <ElButton
              v-if="!row.record && section.rows.length > 1"
              link
              type="danger"
              :disabled="saving"
              @click="section.rows.splice(j, 1)"
            >移除</ElButton>
          </div>
          <ElForm label-position="top" :disabled="saving" @submit.prevent>
            <section v-for="group in editGroups" :key="group.key" class="phage-field-group" :class="`is-${group.key}`">
              <p class="phage-field-group-title">{{ group.label }}</p>
              <div class="phage-field-grid">
                <ElFormItem v-for="column in group.columns" :key="column.field" :label="column.label">
                  <ElUpload
                    v-if="column.attachment"
                    v-model:file-list="row.files[column.field]"
                    :accept="upload.extensions[column.field]?.join(',')"
                    :auto-upload="false"
                    :limit="upload.max_files"
                    :disabled="saving"
                    multiple
                    :on-exceed="() => ElMessage.warning(`每列最多上传 ${upload.max_files} 个文件`)"
                  >
                    <ElButton>选择文件</ElButton>
                    <template #tip>
                      <div class="el-upload__tip">{{ column.hint }}</div>
                      <div v-if="row.record && !row.record.files[column.field] && row.record[column.field]" class="el-upload__tip">
                        原有文本：{{ row.record[column.field] }}。上传文件将替换该文本
                      </div>
                    </template>
                  </ElUpload>
                  <ElDatePicker
                    v-else-if="column.date || column.datetime"
                    v-model="row.values[column.field]"
                    :type="column.datetime ? 'datetime' : 'date'"
                    :value-format="column.datetime ? 'YYYY-MM-DD HH:mm:ss' : 'YYYY-MM-DD'"
                    :placeholder="`请选择${column.label}`"
                  />
                  <ElSelect
                    v-else-if="column.options"
                    v-model="row.values[column.field]"
                    clearable
                    :placeholder="`请选择${column.label}`"
                  >
                    <ElOption
                      v-for="option in statusChoices(row, column.options || [])"
                      :key="option"
                      :label="option"
                      :value="option"
                    />
                  </ElSelect>
                  <ElInput
                    v-else
                    v-model="row.values[column.field]"
                    clearable
                    :type="column.number ? 'number' : 'text'"
                    :maxlength="column.number ? undefined : (column.maxLength ?? 1000)"
                    :placeholder="`请输入${column.label}`"
                    @blur="column.field === 'phage_code' && alertPhageCodeConflict(row)"
                  />
                </ElFormItem>
              </div>
            </section>
          </ElForm>
        </article>
      </section>
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">保存</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.summary { margin: 0 0 12px; overflow-wrap: anywhere; }
.editor-panel { max-height: 65vh; overflow-y: auto; padding: 8px 6px 8px 8px; background: var(--el-fill-color-lighter); border-radius: var(--el-border-radius-base); }
section {
  overflow: hidden;
  padding: 0 0 12px;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  box-shadow: 0 8px 18px -14px color-mix(in srgb, #0f172a 28%, transparent);
}
section + section { margin-top: 16px; }
header, .row-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 20px; }
header {
  position: sticky;
  top: 0;
  z-index: 2;
  padding: 12px 16px;
  overflow-wrap: anywhere;
  background: var(--el-fill-color);
  border-bottom: 1px solid var(--el-border-color);
  border-radius: 0;
}
header strong { font-size: 15px; font-weight: 650; color: var(--el-text-color-primary); }
header span { color: var(--el-text-color-regular); font-size: 13px; }
article {
  margin: 12px 12px 0;
  padding: 0 12px 12px;
  overflow: hidden;
  scroll-margin-top: 70px;
  background: var(--el-bg-color);
  border: 1px solid color-mix(in srgb, #0e7490 32%, var(--el-border-color));
  border-radius: var(--el-border-radius-base);
  box-shadow: 0 8px 18px -12px color-mix(in srgb, #0f172a 42%, transparent);
}
.row-heading { gap: 8px; margin: 0 -12px 12px; padding: 9px 12px; color: var(--el-text-color-primary); background: color-mix(in srgb, #0e7490 14%, var(--el-fill-color-light)); border-bottom: 1px solid color-mix(in srgb, #0e7490 22%, var(--el-border-color)); font-size: 14px; }
.row-heading .el-button.is-link { margin-left: auto; }
.el-form { display: block; }
.phage-field-group {
  padding: 8px 10px 10px;
  border: 1px solid color-mix(in srgb, #06b6d4 42%, transparent);
  border-radius: var(--el-border-radius-base);
  background: color-mix(in srgb, #06b6d4 20%, var(--el-bg-color));
  box-shadow:
    inset 0 1px 0 color-mix(in srgb, var(--el-bg-color) 50%, transparent),
    0 4px 10px -6px color-mix(in srgb, #06b6d4 48%, transparent);
}
.phage-field-group.is-ngs {
  border-color: color-mix(in srgb, #f59e0b 48%, transparent);
  background: color-mix(in srgb, #f59e0b 22%, var(--el-bg-color));
  box-shadow:
    inset 0 1px 0 color-mix(in srgb, var(--el-bg-color) 50%, transparent),
    0 4px 10px -6px color-mix(in srgb, #f59e0b 50%, transparent);
}
.phage-field-group.is-submit {
  border-color: color-mix(in srgb, #00c896 48%, transparent);
  background: color-mix(in srgb, #00c896 22%, var(--el-bg-color));
  box-shadow:
    inset 0 1px 0 color-mix(in srgb, var(--el-bg-color) 50%, transparent),
    0 4px 10px -6px color-mix(in srgb, #00c896 50%, transparent);
}
.phage-field-group + .phage-field-group { margin-top: 10px; }
.phage-field-group-title { margin: 0 0 8px; color: #0e7490; font-size: 12px; font-weight: 600; line-height: 1.4; }
.phage-field-group.is-ngs .phage-field-group-title { color: #b45309; }
.phage-field-group.is-submit .phage-field-group-title { color: #047857; }
.phage-field-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(234px, 100%), 1fr)); gap: 12px 16px; }
.el-form-item { min-width: 0; margin-bottom: 0; }
.el-form :deep(.el-date-editor), .el-form :deep(.el-form-item__content > div) { width: 100%; }
.el-upload__tip, .note { color: var(--el-text-color-secondary); font-size: 12px; line-height: 1.5; }
.note { margin: 10px 14px; }
</style>
