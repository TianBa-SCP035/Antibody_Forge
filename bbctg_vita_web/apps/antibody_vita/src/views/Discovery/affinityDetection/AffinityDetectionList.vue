<script setup>
import { computed, nextTick, onDeactivated, onMounted, reactive, ref } from 'vue'
import { ArrowLeft, DArrowRight } from '@element-plus/icons-vue'
import { useUserStore } from '@vben/stores'
import {
  ElButton, ElDatePicker, ElDialog, ElInput, ElMessage, ElOption, ElSelect, ElTable, ElTableColumn,
} from 'element-plus'

import {
  AFFINITY_RESULT, AFFINITY_SCHEDULE, downloadAffinityFile, listAffinityOrders,
} from '#/api/discoveryAffinityDetection'
import { notifyApiError } from '#/api/errors'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { hasAccessCode } from '#/utils/accessCode'
import AffinityMonthlyStatsDialog from './AffinityMonthlyStatsDialog.vue'
import AffinityResultDialog from './AffinityResultDialog.vue'
import AffinityScheduleDialog from './AffinityScheduleDialog.vue'

defineOptions({ name: 'DiscoveryAffinityDetection' })

const userStore = useUserStore()
const canSchedule = computed(() => hasAccessCode(userStore.userInfo, AFFINITY_SCHEDULE))
const canUpload = computed(() => hasAccessCode(userStore.userInfo, AFFINITY_RESULT))
const query = reactive({ page: 1, limit: 20 })
const emptyFilters = () => ({
  target_name: '',
  experiment_type: '',
  project_level: '',
  project_status: '',
  experiment_owner: '',
  experimenter: '',
  pm: '',
  created_by: '',
  notebook_no: '',
  ordered_at: [],
})
const filters = reactive(emptyFilters())
const levelOptions = ['一级', '二级', '三级']
const statusOptions = ['执行中', '暂停', '完成', '终止', '待开展', '不开展']
const statusTones = ['ongoing', 'paused', 'completed', 'cancelled', 'planned', 'cancelled']
const hiddenStatuses = new Set(['', '待排班', '未设置'])
const statusCounts = ref(null)
const statusViews = computed(() => {
  const counts = new Map(Object.entries(statusCounts.value ?? {}))
  const otherStatuses = [...new Set([...counts.keys(), filters.project_status])]
    .filter(status => !hiddenStatuses.has(status) && !statusOptions.includes(status))
    .sort()
  const countFor = status => statusCounts.value ? (counts.get(status) ?? 0) : null
  return [
    { key: '', label: '全部', tone: 'all', count: statusCounts.value ? [...counts.values()].reduce((sum, count) => sum + count, 0) : null },
    ...[...statusOptions, ...otherStatuses].map((status, index) => ({
      key: status, label: status, tone: statusTones[index] ?? 'cancelled', count: countFor(status),
    })),
  ]
})
const ownerOptions = [
  '李紫燕', '徐佳乐', '都璐珩', '黄志诚', '王磊', '李天懿',
  '刘盼盼', '申钰', '谢名姣', '赵翊彤', '杨芯怡',
]
const defaultOrderTime = [new Date(2000, 0, 1, 0, 0, 0), new Date(2000, 0, 1, 23, 59, 59)]
const rows = ref([])
const total = ref(0)
const loading = ref(false)
const scheduleDialog = ref(null)
const resultDialog = ref(null)
const monthlyStatsDialog = ref(null)
const detailRow = ref(null)
const tableRef = ref(null)
const actionsCollapsed = ref(true)
const actionColumnWidth = computed(() => 80 + (actionsCollapsed.value ? 0 : (canSchedule.value ? 84 : 0) + (canUpload.value ? 108 : 0)))
const downloading = ref(null)
const columns = [
  { prop: 'target_name', label: '靶点名称', width: 150, fixed: 'left' },
  { prop: 'project_group_code', label: '项目集编号', width: 140 },
  { prop: 'experiment_project_code', label: '实验项目编号', width: 156 },
  { prop: 'is_customer_project', label: '是否客户项目', width: 124 },
  { prop: 'created_by', label: '创建人', width: 100 },
  { prop: 'experiment_type', label: '实验类型', width: 128 },
  { prop: 'experiment_category', label: '实验详细分类', width: 144 },
  { prop: 'sample_count', label: '样本数量', width: 100 },
  { prop: 'analysis_requirements', label: '分析需求', wide: true },
  { prop: 'project_status', label: '项目状态', width: 112 },
  { prop: 'ordered_at', label: '下单时间', width: 178 },
  { prop: 'order_attachments', label: '订单附件', width: 180, wide: true },
  { prop: 'project_level', label: '项目级别', width: 100 },
  { prop: 'pm', label: 'PM', width: 96 },
  { prop: 'group_task_code', label: '集任务编号', width: 144 },
  { prop: 'group_task_name', label: '集任务名称', width: 180 },
  { prop: 'sd', label: 'SD', width: 96 },
  { prop: 'experiment_description', label: '实验描述', wide: true },
  { prop: 'started_at', label: '开始时间', width: 178 },
  { prop: 'ended_at', label: '结束时间', width: 178 },
  { prop: 'experiment_owner', label: '实验负责人', width: 120 },
  { prop: 'experimenter', label: '实验员', width: 100 },
  { prop: 'notebook_no', label: '记录本号', width: 128 },
  { prop: 'estimated_duration', label: '预计时长', width: 112 },
  { prop: 'experiment_project_category', label: '实验项目分类', width: 144 },
  { prop: 'repeat', label: '是否重复' },
  { prop: 'experiment_result', label: '实验结果', wide: true },
  { prop: 'raw_data', label: '原始数据', wide: true },
  { prop: 'remark', label: '备注', width: 180, wide: true },
]

const listColumns = [
  'target_name', 'project_group_code', 'experiment_project_code', 'created_by', 'experiment_type', 'ordered_at',
  'remark', 'order_attachments', 'started_at', 'ended_at', 'experimenter', 'experiment_project_category',
].map(prop => columns.find(column => column.prop === prop))
const scheduleStart = columns.findIndex(column => column.prop === 'started_at')
const orderColumns = columns.slice(0, scheduleStart)
const orderFields = orderColumns.filter(column => !['order_attachments', 'created_by'].includes(column.prop))
const detailSections = [
  { title: '订单信息', fields: orderColumns },
  { title: '实验安排与结果', fields: columns.slice(scheduleStart) },
  {
    title: '记录信息',
    fields: [
      { prop: 'id', label: '记录 ID' },
      { prop: 'version', label: '记录版本' },
      { prop: 'created_at', label: '创建时间' },
      { prop: 'updated_at', label: '更新时间' },
    ],
  },
]

function detailValue(value) {
  if (value == null || value === '') return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  return value
}

function buildQuery(page, limit) {
  const [ordered_at_start, ordered_at_end] = filters.ordered_at ?? []
  return {
    page,
    limit,
    target_name: filters.target_name || undefined,
    experiment_type: filters.experiment_type || undefined,
    project_level: filters.project_level || undefined,
    project_status_exact: filters.project_status || undefined,
    experiment_owner: filters.experiment_owner || undefined,
    experimenter: filters.experimenter || undefined,
    pm: filters.pm || undefined,
    created_by: filters.created_by || undefined,
    notebook_no: filters.notebook_no || undefined,
    ordered_at_start: ordered_at_start || undefined,
    ordered_at_end: ordered_at_end || undefined,
  }
}

let requestId = 0
async function load(page = query.page, limit = query.limit) {
  const id = ++requestId
  loading.value = true
  try {
    const data = await listAffinityOrders(buildQuery(page, limit))
    if (id !== requestId) return
    rows.value = data.items
    total.value = data.total
    statusCounts.value = data.stats?.project_status_counts ?? null
    Object.assign(query, { page: data.page, limit: data.limit })
  } catch (error) {
    if (id === requestId) notifyApiError(error, { fallback: '亲和力检测列表加载失败' })
  } finally {
    if (id === requestId) loading.value = false
  }
}

let lastStatusCardQuery = null
function search() {
  lastStatusCardQuery = null
  monthlyStatsDialog.value?.close()
  load(1)
}

function selectStatus(item, card) {
  const { key, label } = item
  if (lastStatusCardQuery && filters.project_status === key && lastStatusCardQuery.project_status_exact === (key || undefined)) {
    monthlyStatsDialog.value?.open(label, lastStatusCardQuery, card)
    return
  }
  filters.project_status = key
  search()
  lastStatusCardQuery = buildQuery()
}

function resetFilters() {
  Object.assign(filters, emptyFilters())
  search()
}

onMounted(() => load())
onDeactivated(() => {
  detailRow.value = null
  lastStatusCardQuery = null
  monthlyStatsDialog.value?.close()
})

async function toggleActions() {
  actionsCollapsed.value = !actionsCollapsed.value
  await nextTick()
  tableRef.value?.doLayout()
}

function saved(row, data) {
  const statusChanged = data.project_status !== row.project_status
  Object.assign(row, data)
  ElMessage.success('保存成功')
  if (statusChanged) load()
}

async function downloadResult(file) {
  if (downloading.value) return
  downloading.value = file
  try {
    await downloadAffinityFile(file)
  } catch (error) {
    notifyApiError(error, { fallback: '附件下载失败' })
  } finally {
    downloading.value = null
  }
}
</script>

<template>
  <div class="workbench-list-page">
    <section class="workbench-console">
      <header class="console-header">
        <h1 class="page-title">亲和力检测</h1>
        <div class="console-actions">
          <span class="total-count">共 {{ total }} 条</span>
          <ElButton :loading="loading" @click="load()">刷新</ElButton>
        </div>
      </header>
      <nav class="lifecycle-nav" aria-label="项目状态统计">
        <button
          v-for="(item, index) in statusViews"
          :key="item.key"
          type="button"
          class="lifecycle-item"
          :class="[`stage-${item.tone}`, { 'is-active': filters.project_status === item.key }]"
          :aria-pressed="filters.project_status === item.key"
          :aria-expanded="filters.project_status === item.key && !!monthlyStatsDialog?.visible"
          aria-haspopup="dialog"
          :title="`${item.label}：点击筛选，再点查看年月统计`"
          @click="selectStatus(item, $event.currentTarget)"
          @keydown.esc="monthlyStatsDialog?.close()"
        >
          <span class="stage-marker" aria-hidden="true">{{ String(index).padStart(2, '0') }}</span>
          <span class="stage-copy"><strong>{{ item.label }}</strong></span>
          <span class="stage-count">{{ item.count ?? '—' }}</span>
        </button>
      </nav>
      <AffinityMonthlyStatsDialog ref="monthlyStatsDialog" />
    </section>
    <section class="filter-strip">
      <ElInput v-model="filters.target_name" class="filter-item" clearable placeholder="靶点名称" @keyup.enter="search" />
      <ElInput v-model="filters.experiment_type" class="filter-item tone-amber" clearable placeholder="实验类型" @keyup.enter="search" />
      <ElSelect v-model="filters.project_level" class="filter-item tone-amber" clearable placeholder="项目级别" @change="search">
        <ElOption v-for="option in levelOptions" :key="option" :label="option" :value="option" />
      </ElSelect>
      <ElSelect v-model="filters.project_status" class="filter-item tone-mint" clearable :value-on-clear="''" placeholder="项目状态" @change="search">
        <ElOption v-for="option in statusViews.slice(1)" :key="option.key" :label="option.label" :value="option.key" />
      </ElSelect>
      <ElSelect
        v-model="filters.experiment_owner"
        class="filter-item tone-amber"
        clearable
        filterable
        placeholder="实验负责人"
        @change="search"
      >
        <ElOption v-for="option in ownerOptions" :key="option" :label="option" :value="option" />
      </ElSelect>
      <ElSelect
        v-model="filters.experimenter"
        class="filter-item tone-amber"
        clearable
        filterable
        placeholder="实验人员"
        @change="search"
      >
        <ElOption v-for="option in ownerOptions" :key="option" :label="option" :value="option" />
      </ElSelect>
      <ElInput v-model="filters.pm" class="filter-item tone-amber" clearable placeholder="PM" @keyup.enter="search" />
      <ElInput v-model="filters.created_by" class="filter-item tone-amber" clearable placeholder="创建人" @keyup.enter="search" />
      <ElInput v-model="filters.notebook_no" class="filter-item" clearable placeholder="实验记录本号" @keyup.enter="search" />
      <ElDatePicker
        v-model="filters.ordered_at"
        class="filter-date-range"
        type="datetimerange"
        value-format="YYYY-MM-DD HH:mm:ss"
        :default-time="defaultOrderTime"
        range-separator="至"
        start-placeholder="下单开始时间"
        end-placeholder="下单结束时间"
        clearable
      />
      <div class="filter-actions">
        <ElButton type="primary" :loading="loading" @click="search">查询</ElButton>
        <ElButton @click="resetFilters">重置</ElButton>
      </div>
    </section>
    <WorkbenchTableCard
      :query="query" :total="total" :page-sizes="[20, 50, 100, 200]"
      @size-change="load(1, $event)" @current-change="load($event)"
    >
      <ElTable
        ref="tableRef"
        v-loading="loading"
        :data="rows"
        row-key="id"
        class="list-data-table"
        size="large"
        border
        stripe
        scrollbar-always-on
        show-overflow-tooltip
      >
        <ElTableColumn
          v-for="column in listColumns"
          :key="column.prop"
          :prop="column.prop"
          :label="column.prop === 'order_attachments' ? '附件' : column.label"
          :min-width="column.width"
          :fixed="column.fixed"
          :show-overflow-tooltip="column.prop !== 'order_attachments'"
        >
          <template #default="{ row }">
            <div v-if="column.prop === 'order_attachments' && row.order_attachments?.length" class="result-files table-attachments">
              <ElButton
                v-for="file in row.order_attachments"
                :key="file.id"
                link
                type="primary"
                :title="`${file.name}（点击加密下载）`"
                :disabled="!!downloading"
                :loading="downloading?.id === file.id"
                @click.stop="downloadResult(file)"
              >
                <span class="table-file-name">{{ file.name }}</span>
              </ElButton>
            </div>
            <span v-else>{{ column.prop === 'order_attachments' ? '—' : detailValue(row[column.prop]) }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn
          label="操作"
          fixed="right"
          align="center"
          class-name="action-column-cell"
          :show-overflow-tooltip="false"
          :width="actionColumnWidth"
        >
          <template #header>
            <div class="action-column-header">
              <span>操作</span>
              <ElButton
                class="action-column-toggle"
                link
                size="small"
                :icon="actionsCollapsed ? ArrowLeft : DArrowRight"
                :aria-expanded="!actionsCollapsed"
                :aria-label="actionsCollapsed ? '展开操作栏' : '收起操作栏'"
                :title="actionsCollapsed ? '展开操作栏' : '收起操作栏'"
                @click.stop="toggleActions"
              />
            </div>
          </template>
          <template #default="{ row }">
            <div v-if="!actionsCollapsed" class="schedule-actions">
              <ElButton class="tone-amber" size="small" aria-haspopup="dialog" @click.stop="detailRow = row">详情</ElButton>
              <ElButton v-if="canSchedule" type="primary" size="small" @click.stop="scheduleDialog.open(row)">开始排班</ElButton>
              <ElButton v-if="canUpload" type="success" class="tone-mint" size="small" @click.stop="resultDialog.open(row)">上传实验结果</ElButton>
            </div>
          </template>
        </ElTableColumn>
      </ElTable>
    </WorkbenchTableCard>
    <ElDialog
      :model-value="!!detailRow"
      title="亲和力检测详情"
      width="min(960px, 96vw)"
      align-center
      destroy-on-close
      @update:model-value="detailRow = null"
    >
      <div v-if="detailRow" class="detail-content">
        <section v-for="section in detailSections" :key="section.title">
          <h3>{{ section.title }}</h3>
          <dl class="detail-fields">
            <div v-for="column in section.fields" :key="column.prop" :class="{ wide: column.wide }">
              <dt>{{ column.label }}</dt>
              <dd v-if="['experiment_result', 'raw_data', 'order_attachments'].includes(column.prop)" class="result-files">
                <span v-if="!detailRow[column.prop]?.length">—</span>
                <ElButton
                  v-for="file in detailRow[column.prop]"
                  :key="file.id"
                  link
                  type="primary"
                  :title="`${file.name}（点击加密下载）`"
                  :disabled="!!downloading"
                  :loading="downloading === file"
                  @click.stop="downloadResult(file)"
                >
                  <span class="file-name">{{ file.name }}</span>
                </ElButton>
              </dd>
              <dd v-else>{{ detailValue(detailRow[column.prop]) }}</dd>
            </div>
          </dl>
        </section>
      </div>
      <template #footer>
        <ElButton @click="detailRow = null">关闭</ElButton>
      </template>
    </ElDialog>
    <AffinityScheduleDialog
      ref="scheduleDialog"
      :status-options="statusOptions"
      :hidden-statuses="hiddenStatuses"
      @confirm="saved"
    />
    <AffinityResultDialog ref="resultDialog" @confirm="saved" />
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped src="#/components/workbench/workbenchConsole.css"></style>
<style scoped>
.lifecycle-nav {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 132px), 1fr));
}

.lifecycle-item {
  min-height: 48px;
  padding: 6px 10px;
}

.lifecycle-item:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: -2px;
}

.stage-paused {
  --stage-color: var(--el-color-warning);
}

.stage-copy strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.filter-strip,
.schedule-actions {
  --affinity-accent: #06b6d4;
  --affinity-glow: #22d3ee;
  --affinity-ink: #0e7490;
  --affinity-ease-out: cubic-bezier(0.23, 1, 0.32, 1);
}

.tone-amber {
  --affinity-accent: #f59e0b;
  --affinity-glow: #fbbf24;
  --affinity-ink: #b45309;
}

.tone-mint {
  --affinity-accent: #00c896;
  --affinity-glow: #2ee6b8;
  --affinity-ink: #047857;
}

.action-column-header {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}

.action-column-toggle {
  min-width: 24px;
  min-height: 28px;
}

.schedule-actions {
  display: flex;
  gap: 6px;
  justify-content: center;
}

.filter-item {
  width: 150px;
}

.filter-date-range {
  width: 340px;
}

.filter-strip :deep(.el-input__wrapper),
.filter-strip :deep(.el-select__wrapper) {
  --filter-ink: color-mix(in srgb, var(--affinity-ink) 84%, var(--el-text-color-primary));
  --filter-placeholder: color-mix(in srgb, var(--affinity-ink) 66%, var(--el-text-color-secondary));
  background: linear-gradient(
    135deg,
    color-mix(in srgb, var(--affinity-accent) 7%, var(--el-bg-color)),
    color-mix(in srgb, var(--affinity-glow) 3%, var(--el-bg-color))
  );
  border-radius: var(--list-chip-radius);
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 78%),
    inset 0 0 0 1px color-mix(in srgb, var(--affinity-accent) 38%, transparent),
    0 2px 8px -3px color-mix(in srgb, var(--affinity-glow) 28%, transparent);
  transition: box-shadow 160ms var(--affinity-ease-out);
}

.filter-strip :deep(.el-input__inner),
.filter-strip :deep(.el-select__placeholder),
.filter-strip :deep(.el-select__input),
.filter-strip :deep(.el-range-input) {
  color: var(--filter-ink);
  font-weight: 600;
}

.filter-strip :deep(.el-input__inner::placeholder),
.filter-strip :deep(.el-select__placeholder.is-transparent),
.filter-strip :deep(.el-range-input::placeholder),
.filter-strip :deep(.el-range-separator) {
  color: var(--filter-placeholder);
  font-weight: 500;
}

.filter-strip :deep(.el-select__caret),
.filter-strip :deep(.el-range__icon) {
  color: var(--affinity-accent);
  transition: transform 180ms var(--affinity-ease-out);
}

.filter-strip :deep(.el-input__wrapper.is-focus),
.filter-strip :deep(.el-select__wrapper.is-focused) {
  background: var(--el-bg-color);
  box-shadow:
    inset 0 0 0 1px var(--affinity-accent),
    0 0 0 3px color-mix(in srgb, var(--affinity-glow) 22%, transparent),
    0 0 12px -2px color-mix(in srgb, var(--affinity-glow) 40%, transparent);
  transition: none;
}

.schedule-actions .el-button {
  --el-button-bg-color: color-mix(in srgb, var(--affinity-accent) 11%, var(--el-bg-color));
  --el-button-border-color: color-mix(in srgb, var(--affinity-accent) 36%, transparent);
  --el-button-text-color: var(--affinity-ink);
  --el-button-hover-bg-color: var(--el-button-bg-color);
  --el-button-hover-border-color: var(--el-button-border-color);
  --el-button-hover-text-color: var(--affinity-ink);
  --el-button-active-bg-color: color-mix(in srgb, var(--affinity-accent) 24%, var(--el-bg-color));
  --el-button-active-border-color: var(--affinity-accent);
  --el-button-active-text-color: var(--affinity-ink);
  margin: 0;
  font-weight: 600;
  background-image: linear-gradient(135deg, color-mix(in srgb, var(--affinity-glow) 10%, transparent), transparent 65%);
  border-radius: var(--list-chip-radius);
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 78%),
    0 2px 8px -3px color-mix(in srgb, var(--affinity-glow) 30%, transparent);
  transition:
    transform 150ms var(--affinity-ease-out),
    background-color 150ms ease,
    border-color 150ms ease,
    box-shadow 150ms var(--affinity-ease-out);
}

@media (hover: hover) and (pointer: fine) {
  .filter-strip :deep(.el-input__wrapper:not(.is-focus):hover),
  .filter-strip :deep(.el-select__wrapper:not(.is-focused):hover) {
    background: linear-gradient(
      135deg,
      color-mix(in srgb, var(--affinity-accent) 10%, var(--el-bg-color)),
      color-mix(in srgb, var(--affinity-glow) 5%, var(--el-bg-color))
    );
    box-shadow:
      inset 0 1px 0 rgb(255 255 255 / 84%),
      inset 0 0 0 1px color-mix(in srgb, var(--affinity-accent) 68%, transparent),
      0 0 10px -2px color-mix(in srgb, var(--affinity-glow) 38%, transparent);
  }

  .schedule-actions .el-button:hover {
    --el-button-hover-bg-color: color-mix(in srgb, var(--affinity-glow) 18%, var(--el-bg-color));
    --el-button-hover-border-color: color-mix(in srgb, var(--affinity-accent) 72%, transparent);
    box-shadow:
      inset 0 1px 0 rgb(255 255 255 / 86%),
      0 0 12px -2px color-mix(in srgb, var(--affinity-glow) 50%, transparent);
  }
}

.schedule-actions .el-button:focus-visible {
  outline: none;
  box-shadow:
    0 0 0 2px var(--el-bg-color),
    0 0 0 4px color-mix(in srgb, var(--affinity-glow) 55%, transparent);
  transition: none;
}

.schedule-actions .el-button:active:not(:focus-visible) {
  box-shadow: inset 0 1px 2px color-mix(in srgb, var(--affinity-ink) 20%, transparent);
}

@media (prefers-reduced-motion: no-preference) {
  .schedule-actions .el-button:active:not(:focus-visible) {
    transform: scale(0.965);
  }
}

@media (prefers-reduced-motion: reduce) {
  .filter-strip :deep(.el-select__caret) {
    transition: none;
  }
}

.detail-content {
  max-height: 68vh;
  padding-right: 6px;
  overflow-y: auto;
}

.detail-content h3 {
  margin: 0 0 12px;
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.detail-content section + section {
  padding-top: 16px;
  margin-top: 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.detail-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(210px, 100%), 1fr));
  gap: 14px 18px;
  margin: 0;
}

.detail-fields .wide {
  grid-column: 1 / -1;
  order: 1;
}

.detail-fields dt {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.detail-fields dd {
  margin: 4px 0 0;
  line-height: 1.5;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.result-files {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}

.result-files .el-button {
  flex: none;
  max-width: 100%;
  margin: 0;
}

.result-files :deep(.el-button > span) {
  min-width: 0;
}

.table-attachments {
  max-height: 72px;
  overflow: auto;
}

.table-file-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-name {
  text-align: left;
  overflow-wrap: anywhere;
  white-space: normal;
}
</style>
