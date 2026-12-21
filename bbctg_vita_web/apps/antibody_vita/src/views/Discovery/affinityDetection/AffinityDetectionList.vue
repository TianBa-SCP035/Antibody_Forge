<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useUserStore } from '@vben/stores'
import {
  ElButton, ElDatePicker, ElInput, ElMessage, ElOption, ElSelect, ElTable, ElTableColumn,
} from 'element-plus'

import {
  AFFINITY_CREATE, AFFINITY_RESULT, AFFINITY_SCHEDULE, downloadAffinityFile, listAffinityOrders,
} from '#/api/discoveryAffinityDetection'
import { notifyApiError } from '#/api/errors'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { hasAccessCode } from '#/utils/accessCode'
import AffinityCreateDialog from './AffinityCreateDialog.vue'
import AffinityResultDialog from './AffinityResultDialog.vue'
import AffinityScheduleDialog from './AffinityScheduleDialog.vue'

defineOptions({ name: 'DiscoveryAffinityDetection' })

const userStore = useUserStore()
const canCreate = computed(() => hasAccessCode(userStore.userInfo, AFFINITY_CREATE))
const canSchedule = computed(() => hasAccessCode(userStore.userInfo, AFFINITY_SCHEDULE))
const canUpload = computed(() => hasAccessCode(userStore.userInfo, AFFINITY_RESULT))
const query = reactive({ page: 1, limit: 20 })
const emptyFilters = () => ({
  target_name: '',
  experiment_type: '',
  experiment_progress: '',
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
const progressOptions = ['未排班', '未开始', '进行中', '已完成', '已暂停', '已终止']
const levelOptions = ['一级', '二级', '三级']
const statusOptions = ['执行中', '暂停', '完成', '终止', '待开展', '不开展']
const ownerOptions = [
  '李紫燕', '徐佳乐', '都璐珩', '黄志诚', '王磊', '李天懿',
  '刘盼盼', '申钰', '谢名姣', '赵翊彤', '杨芯怡',
]
const defaultOrderTime = [new Date(2000, 0, 1, 0, 0, 0), new Date(2000, 0, 1, 23, 59, 59)]
const rows = ref([])
const total = ref(0)
const loading = ref(false)
const createDialog = ref(null)
const scheduleDialog = ref(null)
const resultDialog = ref(null)
const tableRef = ref(null)
const downloading = ref(null)
const columns = [
  { prop: 'target_name', label: '靶点名称', width: 150, fixed: 'left' },
  { prop: 'project_group_code', label: '项目集编号', width: 140 },
  { prop: 'experiment_project_code', label: '实验项目编号', width: 156 },
  { prop: 'notebook_no', label: '记录本号', width: 128 },
  { prop: 'is_customer_project', label: '是否客户项目', width: 124 },
  { prop: 'created_by', label: '创建人', width: 100 },
  { prop: 'experiment_type', label: '实验类型', width: 128 },
  { prop: 'experiment_category', label: '实验详细分类', width: 144 },
  { prop: 'sample_count', label: '样本数量', width: 100 },
  { prop: 'analysis_requirements', label: '分析需求', width: 200 },
  { prop: 'project_status', label: '项目状态', width: 112 },
  { prop: 'ordered_at', label: '下单时间', width: 178 },
  { prop: 'order_attachments', label: '订单附件', width: 148, showOverflowTooltip: false },
  { prop: 'instrument', label: '使用机器', width: 128 },
  { prop: 'project_level', label: '项目级别', width: 100 },
  { prop: 'pm', label: 'PM', width: 96 },
  { prop: 'group_task_code', label: '集任务编号', width: 144 },
  { prop: 'group_task_name', label: '集任务名称', width: 180 },
  { prop: 'sd', label: 'SD', width: 96 },
  { prop: 'experiment_description', label: '实验描述', width: 200 },
  { prop: 'started_at', label: '开始时间', width: 178 },
  { prop: 'ended_at', label: '结束时间', width: 178 },
  { prop: 'experiment_owner', label: '实验负责人', width: 120 },
  { prop: 'experimenter', label: '实验员', width: 100 },
  { prop: 'experiment_progress', label: '实验进度', width: 120 },
  { prop: 'estimated_duration', label: '预计时长', width: 112 },
  { prop: 'experiment_project_category', label: '实验项目分类', width: 144 },
  { prop: 'experiment_result', label: '实验结果', width: 180, showOverflowTooltip: false },
  { prop: 'remark', label: '备注', width: 180 },
]

const orderFields = columns.slice(0, columns.findIndex(column => column.prop === 'started_at'))
  .filter(column => !['order_attachments', 'created_by'].includes(column.prop))

function buildQuery(page, limit) {
  const [ordered_at_start, ordered_at_end] = filters.ordered_at ?? []
  return {
    page,
    limit,
    target_name: filters.target_name || undefined,
    experiment_type: filters.experiment_type || undefined,
    experiment_progress: filters.experiment_progress || undefined,
    project_level: filters.project_level || undefined,
    project_status: filters.project_status || undefined,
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
    Object.assign(query, { page: data.page, limit: data.limit })
  } catch (error) {
    if (id === requestId) notifyApiError(error, { fallback: '亲和力检测列表加载失败' })
  } finally {
    if (id === requestId) loading.value = false
  }
}

function search() {
  load(1)
}

function resetFilters() {
  Object.assign(filters, emptyFilters())
  load(1)
}

onMounted(() => load())

function created() {
  ElMessage.success('新增成功')
  tableRef.value?.setScrollLeft(0)
  load(1)
}

function saved(row, data) {
  Object.assign(row, data)
  ElMessage.success('保存成功')
  tableRef.value?.setScrollLeft(columns.reduce((sum, column) => sum + column.width, 0))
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
    <WorkbenchPageHeader title="亲和力检测" :total="total">
      <ElButton :loading="loading" @click="load()">刷新</ElButton>
      <ElButton v-if="canCreate" type="primary" @click="createDialog.open()">新增</ElButton>
    </WorkbenchPageHeader>
    <section class="filter-strip">
      <ElInput v-model="filters.target_name" class="filter-item" clearable placeholder="靶点名称" @keyup.enter="search" />
      <ElInput v-model="filters.experiment_type" class="filter-item" clearable placeholder="实验类型" @keyup.enter="search" />
      <ElSelect v-model="filters.experiment_progress" class="filter-item" clearable placeholder="实验进度" @change="search">
        <ElOption v-for="option in progressOptions" :key="option" :label="option" :value="option" />
      </ElSelect>
      <ElSelect v-model="filters.project_level" class="filter-item" clearable placeholder="项目级别" @change="search">
        <ElOption v-for="option in levelOptions" :key="option" :label="option" :value="option" />
      </ElSelect>
      <ElSelect v-model="filters.project_status" class="filter-item" clearable placeholder="项目状态" @change="search">
        <ElOption v-for="option in statusOptions" :key="option" :label="option" :value="option" />
      </ElSelect>
      <ElSelect
        v-model="filters.experiment_owner"
        class="filter-item"
        clearable
        filterable
        placeholder="实验负责人"
        @change="search"
      >
        <ElOption v-for="option in ownerOptions" :key="option" :label="option" :value="option" />
      </ElSelect>
      <ElInput v-model="filters.experimenter" class="filter-item" clearable placeholder="实验人员" @keyup.enter="search" />
      <ElInput v-model="filters.pm" class="filter-item" clearable placeholder="PM" @keyup.enter="search" />
      <ElInput v-model="filters.created_by" class="filter-item" clearable placeholder="创建人" @keyup.enter="search" />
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
        <ElTableColumn v-for="column in columns" :key="column.prop" v-bind="column">
          <template #default="{ row }">
            <template v-if="column.prop === 'is_customer_project'">
              {{ row.is_customer_project == null ? '' : row.is_customer_project ? '是' : '否' }}
            </template>
            <div v-else-if="column.prop === 'experiment_result' || column.prop === 'order_attachments'" class="result-files">
              <ElButton
                v-for="file in row[column.prop]"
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
            </div>
            <template v-else>{{ row[column.prop] }}</template>
          </template>
        </ElTableColumn>
        <ElTableColumn
          label="操作"
          v-if="canSchedule || canUpload"
          fixed="right"
          align="center"
          class-name="action-column-cell"
          :show-overflow-tooltip="false"
          :width="canSchedule && canUpload ? 216 : 136"
        >
          <template #default="{ row }">
            <div class="schedule-actions">
              <ElButton v-if="canSchedule" type="primary" plain size="small" @click.stop="scheduleDialog.open(row)">开始排班</ElButton>
              <ElButton v-if="canUpload" plain size="small" @click.stop="resultDialog.open(row)">上传实验结果</ElButton>
            </div>
          </template>
        </ElTableColumn>
      </ElTable>
    </WorkbenchTableCard>
    <AffinityCreateDialog ref="createDialog" :fields="orderFields" @created="created" />
    <AffinityScheduleDialog ref="scheduleDialog" @confirm="saved" />
    <AffinityResultDialog ref="resultDialog" @confirm="saved" />
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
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

.schedule-actions .el-button {
  margin: 0;
}

.result-files {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  max-height: 132px;
  overflow-y: auto;
}

.result-files .el-button {
  flex: none;
  max-width: 100%;
  margin: 0;
}

.result-files :deep(.el-button > span) {
  min-width: 0;
}

.file-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
