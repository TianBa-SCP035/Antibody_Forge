<template>
  <div class="protein-panel">
    <div class="protein-head">
      <h3 class="protein-title">
        转染蛋白
        <span class="protein-count">{{ items.length }}</span>
      </h3>
      <div class="protein-tools">
        <ElButton v-if="importable && items.length" link type="danger" size="small" :loading="clearing" @click="clearAll">
          整批删除
        </ElButton>
        <ElButton
          link
          type="primary"
          size="small"
          title="按导入格式导出本单清单，改好后直接导入；清单为空时就是导入模板"
          @click="exportList"
        >
          导出
        </ElButton>
        <ElButton link type="primary" size="small" @click="openLibrary">在转染表中查看</ElButton>
      </div>
    </div>

    <ElUpload
      v-if="importable"
      v-loading="importing"
      class="protein-upload"
      drag
      :auto-upload="false"
      accept=".xlsx,.xls,.csv"
      :show-file-list="false"
      :disabled="importing"
      :on-change="readFile"
    >
      <ElIcon class="protein-upload-icon"><UploadFilled /></ElIcon>
      <div class="protein-upload-hint">抗体名称、重链名称、轻链名称（只填名称会自动查重轻链） · 整份替换 · 有问题整份不导入</div>
    </ElUpload>
    <p v-else-if="lockReason" class="protein-lock">{{ lockReason }}</p>

    <ElAlert
      v-if="problems"
      class="protein-problems"
      type="error"
      show-icon
      :title="problems"
      @close="problems = ''"
    />

    <ElTable
      v-loading="loading"
      class="protein-table"
      :data="items"
      size="small"
      max-height="320"
      empty-text="还没有导入蛋白"
    >
      <ElTableColumn type="index" label="#" width="44" align="center" />
      <ElTableColumn prop="protein_name" label="蛋白名称" min-width="120" show-overflow-tooltip />
      <ElTableColumn prop="heavy_chain" label="重链" min-width="100" show-overflow-tooltip />
      <ElTableColumn label="轻链" min-width="100" show-overflow-tooltip>
        <template #default="{ row }">{{ row.light_chain || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="来源" width="78" align="center">
        <template #default="{ row }">{{ row.registered_here ? '本单登记' : '已有' }}</template>
      </ElTableColumn>
    </ElTable>

    <section v-if="showLayout" v-loading="layoutLoading" class="plate-layout">
      <div class="plate-layout-head">
        <h3 class="protein-title">版布局</h3>
        <ElButton v-if="plasmid && importable" link type="primary" size="small" @click="manualVisible = true">
          手搓版布局
        </ElButton>
        <ElButton v-if="plasmid" link type="primary" size="small" @click="exportLayout">导出版布局</ElButton>
        <span class="plate-hint">{{ layoutHint }}</span>
        <ElCheckbox
          v-if="plasmid && items.length"
          class="plate-switch"
          :model-value="switchChecked"
          :disabled="switchDisabled"
          @update:model-value="onSwitch"
        >
          内部老质粒，排满 G12、H12
        </ElCheckbox>
      </div>
      <div v-for="plate in plates" :key="plate.plate_no || plate.no" class="plate">
        <p v-if="plates.length > 1" class="plate-no">{{ plate.plate_no || `第 ${plate.no} 板` }}</p>
        <div class="plate-scroll">
          <table class="plate-grid">
            <thead>
              <tr>
                <th></th>
                <th v-for="column in 12" :key="column">{{ column }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in plate.rows" :key="row.letter">
                <th>{{ row.letter }}</th>
                <td
                  v-for="well in row.wells"
                  :key="well.label"
                  :title="well.title"
                  :class="{ filled: Boolean(well.name) }"
                >
                  <span class="well-name">{{ well.name }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>

    <ElDialog
      v-model="manualVisible"
      title="手搓版布局"
      width="min(520px, 94vw)"
      append-to-body
      @closed="manualProblems = ''"
    >
      <p class="manual-hint">
        第一行固定为位置、抗体名称、重链名称、轻链名称。位置写成 H1-A1：H 加板号再减号，H1- 是第 1 块板，H2- 是第 2 块，后面是孔号。有抗体名称的行从上到下就是这份布局的蛋白顺序。重链、轻链以这张表为准，没填的空着，不改转染表。
      </p>
      <ElUpload
        v-loading="manualSaving"
        class="protein-upload"
        drag
        :auto-upload="false"
        accept=".xlsx,.xls,.csv"
        :show-file-list="false"
        :disabled="manualSaving"
        :on-change="readManualFile"
      >
        <ElIcon class="protein-upload-icon"><UploadFilled /></ElIcon>
        <div class="protein-upload-hint">xlsx、xls、csv。不上传或关掉，仍按原来的规则排</div>
      </ElUpload>
      <ElAlert
        v-if="manualProblems"
        class="protein-problems"
        type="error"
        show-icon
        :title="manualProblems"
        @close="manualProblems = ''"
      />
    </ElDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';

import { UploadFilled } from '@element-plus/icons-vue';
import {
  ElAlert,
  ElButton,
  ElCheckbox,
  ElDialog,
  ElIcon,
  ElMessage,
  ElMessageBox,
  ElTable,
  ElTableColumn,
  ElUpload,
  type UploadFile,
} from 'element-plus';

import type { WorkSheet } from 'xlsx';

import { extractApiError, notifyApiError } from '#/api/errors';
import {
  clearTransfectionProteins,
  exportOrderProteins,
  exportTransfectionPlateLayout,
  fetchOrderProteins,
  fetchTransfectionPlateLayout,
  importTransfectionProteins,
  saveManualPlateLayout,
} from '#/api/molecularTransfection';
import { downloadBlob } from '#/utils/file-resource';

import { manualRowsFromWorkbook } from './manualPlate.js';
import { platesFromItems } from './plateLayout.js';
import { proteinRowsFromWorkbook } from './proteinSheet';

type OrderProtein = {
  id: number;
  protein_name: string;
  heavy_chain: string;
  light_chain: null | string;
  registered_here: boolean;
};

type PlateLayout = {
  mode: string;
  switch_enabled: boolean;
  fill_reserved: boolean;
  hint: string;
  plates: Array<{
    no: number;
    plate_no?: string;
    rows: Array<{ letter: string; wells: Array<{ label: string; name: string; title: string }> }>;
  }>;
};

const props = defineProps<{
  canEdit: boolean;
  fillReserved?: boolean;
  handedOff?: boolean;
  lockReason?: string;
  orderCode?: string;
  orderId: number;
  plasmid?: boolean;
}>();
const emit = defineEmits<{
  changed: [order: Record<string, unknown>];
  'update:fillReserved': [value: boolean];
}>();

const router = useRouter();
const items = ref<OrderProtein[]>([]);
const layout = ref<PlateLayout | null>(null);
const loading = ref(false);
const layoutLoading = ref(false);
const importing = ref(false);
const clearing = ref(false);
const problems = ref('');
const manualVisible = ref(false);
const manualSaving = ref(false);
const manualProblems = ref('');
const importable = computed(() => props.canEdit && !props.lockReason);
const plates = computed(() => (props.plasmid ? layout.value?.plates || [] : platesFromItems(items.value)));
const showLayout = computed(() => (props.plasmid ? items.value.length > 0 : plates.value.length > 0));
const layoutHint = computed(() =>
  props.plasmid ? layout.value?.hint || '按上传顺序竖排，每板空出 G12、H12' : '按清单顺序竖向排：A1→H1，再 A2→H2',
);
const switchChecked = computed(() => (layout.value?.switch_enabled ? Boolean(props.fillReserved) : false));
const switchDisabled = computed(() => layoutLoading.value || !layout.value?.switch_enabled);
let loadSeq = 0;
let layoutSeq = 0;

async function load() {
  const seq = ++loadSeq;
  loading.value = true;
  try {
    const data = await fetchOrderProteins(props.orderId);
    if (seq === loadSeq) items.value = data?.items || [];
    if (seq === loadSeq) await loadLayout();
  } catch (error) {
    if (seq === loadSeq) {
      items.value = [];
      layout.value = null;
      notifyApiError(error, { messages: { default: '加载转染蛋白失败' } });
    }
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

function applyLayout(data: PlateLayout | null) {
  layout.value = data;
  if (!data?.switch_enabled && props.fillReserved) emit('update:fillReserved', false);
}

async function loadLayout() {
  if (!props.plasmid || !items.value.length) {
    layout.value = null;
    return;
  }
  const seq = ++layoutSeq;
  const orderId = props.orderId;
  layoutLoading.value = true;
  try {
    const data = await fetchTransfectionPlateLayout(orderId, Boolean(props.fillReserved));
    if (seq !== layoutSeq || orderId !== props.orderId) return;
    applyLayout(data);
  } catch (error) {
    if (seq === layoutSeq) {
      layout.value = null;
      notifyApiError(error, { messages: { default: '版布局加载失败' } });
    }
  } finally {
    if (seq === layoutSeq) layoutLoading.value = false;
  }
}

function onSwitch(value: boolean | number | string) {
  if (switchDisabled.value) return;
  emit('update:fillReserved', Boolean(value));
}

async function exportLayout() {
  try {
    downloadBlob(
      await exportTransfectionPlateLayout(props.orderId, Boolean(props.fillReserved)),
      `${props.orderCode || props.orderId}孔板上清布局.xlsx`,
    );
  } catch (error) {
    notifyApiError(error, { messages: { default: '导出版布局失败' } });
  }
}

watch(
  () => props.orderId,
  () => {
    problems.value = '';
    items.value = [];
    layout.value = null;
    load();
  },
  { immediate: true },
);

watch(
  () => [props.fillReserved, props.handedOff, props.plasmid] as const,
  () => {
    if (props.plasmid && items.value.length) void loadLayout();
  },
);

async function readManualFile(file: UploadFile) {
  if (!file.raw || manualSaving.value) return;
  const orderId = props.orderId;
  manualProblems.value = '';
  let parsed;
  try {
    const XLSX = await import('xlsx');
    const workbook = XLSX.read(await file.raw.arrayBuffer(), { type: 'array' });
    parsed = manualRowsFromWorkbook(workbook, (sheet: WorkSheet) => ({
      rows: sheet ? XLSX.utils.sheet_to_json(sheet, { defval: '', header: 1 }) : [],
    }));
  } catch (error) {
    manualProblems.value = error instanceof Error && error.message ? error.message : '文件解析失败';
    return;
  }
  if (layout.value?.mode === 'manual') {
    try {
      await ElMessageBox.confirm('用这份表替换当前的手搓版布局？', '手搓版布局', {
        type: 'warning',
        confirmButtonText: '替换',
      });
    } catch {
      return;
    }
  }
  manualSaving.value = true;
  try {
    const data = await saveManualPlateLayout(orderId, parsed.header, parsed.items);
    if (orderId !== props.orderId) return;
    applyLayout(data);
    manualVisible.value = false;
    ElMessage.success('已按这份表排版');
  } catch (error) {
    const { backendMessage, httpStatus } = extractApiError(error);
    if (httpStatus === 422 && backendMessage) manualProblems.value = backendMessage;
    else notifyApiError(error, { messages: { default: '手搓版布局失败' } });
  } finally {
    manualSaving.value = false;
  }
}

async function readRows(file: File) {
  const XLSX = await import('xlsx');
  const workbook = XLSX.read(await file.arrayBuffer(), { type: 'array' });
  return proteinRowsFromWorkbook(workbook, (sheet: WorkSheet) => ({
    rows: sheet ? XLSX.utils.sheet_to_json(sheet, { defval: '', header: 1 }) : [],
    firstRow: sheet?.['!ref'] ? XLSX.utils.decode_range(sheet['!ref']).s.r + 1 : 1,
  }));
}

async function readFile(file: UploadFile) {
  if (!file.raw || importing.value) return;
  const orderId = props.orderId;
  problems.value = '';
  let rows;
  try {
    rows = await readRows(file.raw);
  } catch (error) {
    ElMessage.warning(error instanceof Error && error.message ? error.message : '文件解析失败');
    return;
  }
  if (items.value.length) {
    try {
      await ElMessageBox.confirm(
        `用文件里的 ${rows.length} 个蛋白替换本单当前的 ${items.value.length} 个？本单登记、且别的工单没用到的蛋白，不在文件里时会从转染表删除。`,
        '替换蛋白清单',
        { type: 'warning', confirmButtonText: '替换' },
      );
    } catch {
      return;
    }
  }
  importing.value = true;
  try {
    const result = await importTransfectionProteins(orderId, rows);
    const looked = [
      result.from_table ? `转染表补全 ${result.from_table} 个` : '',
      result.from_api ? `基因名接口补全 ${result.from_api} 个` : '',
    ].filter(Boolean);
    ElMessage.success(
      `已导入 ${result.total} 个蛋白：新登记 ${result.created} 个，改重轻链 ${result.updated} 个，从转染表删除 ${result.removed} 个${looked.length ? `；只填名称的行${looked.join('、')}` : ''}`,
    );
    emit('changed', result.order);
    if (orderId === props.orderId) await load();
  } catch (error) {
    const { backendMessage, httpStatus } = extractApiError(error);
    if (httpStatus === 422 && backendMessage) problems.value = backendMessage;
    else notifyApiError(error, { messages: { default: '导入转染蛋白失败' } });
  } finally {
    importing.value = false;
  }
}

async function clearAll() {
  const orderId = props.orderId;
  if (clearing.value) return;
  try {
    await ElMessageBox.confirm(
      `删除本单全部 ${items.value.length} 个蛋白？本单登记、且别的工单没用到的，会一并从转染表删除。`,
      '整批删除',
      { type: 'warning', confirmButtonText: '删除' },
    );
  } catch {
    return;
  }
  clearing.value = true;
  try {
    const result = await clearTransfectionProteins(orderId);
    ElMessage.success(`已删除本单 ${result.total} 个蛋白，其中 ${result.removed} 个从转染表删除`);
    emit('changed', result.order);
    if (orderId === props.orderId) await load();
  } catch (error) {
    notifyApiError(error, { messages: { default: '删除蛋白失败' } });
  } finally {
    clearing.value = false;
  }
}

async function exportList() {
  try {
    downloadBlob(await exportOrderProteins(props.orderId), `转染蛋白_${props.orderCode || props.orderId}.xlsx`);
  } catch (error) {
    notifyApiError(error, { messages: { default: '导出失败' } });
  }
}

function openLibrary() {
  router.push({ name: 'TransfectionProteins', query: props.orderCode ? { order_code: props.orderCode } : {} });
}
</script>

<style scoped>
.protein-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.protein-title {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 650;
  letter-spacing: 0.02em;
}

.protein-title::before {
  flex-shrink: 0;
  width: 3px;
  height: 13px;
  background: var(--el-color-primary);
  border-radius: 2px;
  content: '';
}

.protein-count {
  color: var(--el-text-color-secondary);
  font-weight: 500;
}

.protein-tools {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
}

.protein-upload {
  width: 100%;
  margin-bottom: 8px;
}

.protein-upload :deep(.el-upload),
.protein-upload :deep(.el-upload-dragger) {
  width: 100%;
}

.protein-upload :deep(.el-upload-dragger) {
  padding: 10px 12px;
  background: var(--el-fill-color-blank);
  border-radius: 6px;
}

.protein-upload-icon {
  color: var(--el-text-color-placeholder);
  font-size: 24px;
}

.protein-upload-hint {
  margin-top: 2px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
}

.protein-lock {
  margin: 0 0 8px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
}

.protein-problems {
  margin-bottom: 8px;
}

.protein-problems :deep(.el-alert__title) {
  white-space: pre-line;
  line-height: 1.55;
}

.protein-table {
  width: 100%;
}

.protein-table :deep(.el-table__header th) {
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-secondary);
  font-weight: 600;
}

.protein-table :deep(.el-table__cell) {
  padding: 6px 0;
}

.plate-layout {
  margin-top: 12px;
}

.plate-layout-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.plate-switch {
  flex-basis: 100%;
  height: 24px;
}

.plate-switch :deep(.el-checkbox__label) {
  font-size: 12px;
  font-weight: 400;
}

.plate-hint,
.plate-no,
.manual-hint {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.manual-hint {
  margin-bottom: 10px;
  line-height: 1.5;
}

.plate + .plate {
  margin-top: 10px;
}

.plate-scroll {
  overflow-x: auto;
}

.plate-grid {
  border-collapse: collapse;
  font-size: 11px;
}

.plate-grid th,
.plate-grid td {
  box-sizing: border-box;
  width: 72px;
  max-width: 72px;
  height: 26px;
  padding: 2px 4px;
  border: 1px solid var(--el-border-color-lighter);
  color: var(--el-text-color-secondary);
  font-weight: 500;
  text-align: center;
}

.plate-grid th:first-child {
  width: 22px;
  max-width: 22px;
}

.plate-grid td.filled {
  background: var(--el-fill-color-light);
  color: var(--el-text-color-primary);
  text-align: left;
}

.well-name {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
