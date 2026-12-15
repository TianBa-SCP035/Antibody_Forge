<template>
  <div class="workbench-list-page">
    <WorkbenchPageHeader
      title="分包统计"
      subtitle="按靶点和鼠型看人数据包、人&猴数据包。没统计成功前不把 0 当成结果。"
      :summary="summaryText"
    />

    <WorkbenchStatusTiles :items="statusTiles" :stats="tileStats" :active="tileActive" @select="setView" />

    <div class="filter-strip list-filter-controls">
      <ElInput v-model="keyword" class="filter-keyword" clearable placeholder="搜索靶点或靶点编号" @keyup.enter="search" @clear="search" />
      <ElSelect v-model="mouseType" class="filter-select" clearable placeholder="全部鼠型" @change="search">
        <ElOption v-for="item in mouseOptions" :key="item" :label="item" :value="item" />
      </ElSelect>
      <ElSelect v-model="view" class="filter-select filter-status" placeholder="全部统计" @change="search">
        <ElOption label="全部统计" value="all" />
        <ElOption label="有缺口" value="gap" />
        <ElOption label="需联动" value="linkage" />
        <ElOption label="待统计" value="pending" />
      </ElSelect>
      <ElSelect v-model="projectStatus" class="filter-select filter-status" clearable placeholder="全部课题状态" @change="search">
        <ElOption v-for="item in projectStatuses" :key="item" :label="item" :value="item" />
      </ElSelect>
      <div class="list-filter-actions">
        <ElButton class="list-filter-action-button" type="primary" @click="search">查询</ElButton>
      </div>
    </div>

    <WorkbenchTableCard :query="listQuery" :total="total" @size-change="handleSizeChange" @current-change="handleCurrentChange">
      <ElTable v-loading="loading" :data="items" size="large" border row-key="id" class="list-data-table" empty-text="当前筛选条件下没有匹配的组合">
        <ElTableColumn label="靶点" min-width="120" fixed>
          <template #default="{ row }">
            <div>{{ row.name }}</div>
            <div class="cell-caption">{{ row.snum }}</div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="鼠型" width="72" align="center">
          <template #default="{ row }">{{ row.mouse_type }}</template>
        </ElTableColumn>
        <ElTableColumn label="负责人" width="110">
          <template #default="{ row }">
            <ElInput v-if="canEdit" v-model="row.owner" maxlength="64" @blur="save(row, 'owner')" />
            <span v-else>{{ row.owner || '—' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="结合克隆数" align="center">
          <ElTableColumn label="人" width="72" align="center">
            <template #default="{ row }">{{ countText(row, 'human_binding_clone_count') }}</template>
          </ElTableColumn>
          <ElTableColumn label="人&猴" width="80" align="center">
            <template #default="{ row }">{{ countText(row, 'human_monkey_binding_clone_count') }}</template>
          </ElTableColumn>
        </ElTableColumn>
        <ElTableColumn label="人数据包" align="center">
          <ElTableColumn label="现有" width="72" align="center">
            <template #default="{ row }">{{ countText(row, 'human_existing_package_count') }}</template>
          </ElTableColumn>
          <ElTableColumn label="预期" width="96" align="center">
            <template #default="{ row }">
              <ElInputNumber v-if="canEdit" v-model="row.human_expected_package_count" :min="0" :controls="false" @blur="save(row, 'human_expected_package_count')" />
              <span v-else>{{ row.human_expected_package_count }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="缺口" width="72" align="center">
            <template #default="{ row }">
              <span v-if="row.counts_confirmed" :class="{ 'is-gap': Number(row.human_package_gap) > 0 }">{{ row.human_package_gap }}</span>
              <span v-else class="cell-caption">—</span>
            </template>
          </ElTableColumn>
        </ElTableColumn>
        <ElTableColumn label="人&猴数据包" align="center">
          <ElTableColumn label="现有" width="72" align="center">
            <template #default="{ row }">{{ countText(row, 'human_monkey_existing_package_count') }}</template>
          </ElTableColumn>
          <ElTableColumn label="预期" width="96" align="center">
            <template #default="{ row }">
              <ElInputNumber v-if="canEdit" v-model="row.human_monkey_expected_package_count" :min="0" :controls="false" @blur="save(row, 'human_monkey_expected_package_count')" />
              <span v-else>{{ row.human_monkey_expected_package_count }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="缺口" width="72" align="center">
            <template #default="{ row }">
              <span v-if="row.counts_confirmed" :class="{ 'is-gap': Number(row.human_monkey_package_gap) > 0 }">{{ row.human_monkey_package_gap }}</span>
              <span v-else class="cell-caption">—</span>
            </template>
          </ElTableColumn>
        </ElTableColumn>
        <ElTableColumn label="课题状态" min-width="150">
          <template #default="{ row }">
            <ElSelect v-if="canEdit" v-model="row.project_status" clearable placeholder="未填" @change="save(row, 'project_status')">
              <ElOption v-for="item in projectStatuses" :key="item" :label="item" :value="item" />
            </ElSelect>
            <span v-else>{{ row.project_status || '—' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="统计" width="108">
          <template #default="{ row }">
            <div>{{ statisticsLabel(row) }}</div>
            <div class="cell-caption">{{ row.statistics_time ? row.statistics_time.slice(0, 16) : '' }}</div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="提示" min-width="180">
          <template #default="{ row }">
            <span :class="{ 'is-gap': row.counts_confirmed && row.gap_hint }">{{ row.gap_hint || statisticsLabel(row) }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="PM反馈信息" min-width="160">
          <template #default="{ row }">
            <ElInput v-if="canEdit" v-model="row.pm_feedback" @blur="save(row, 'pm_feedback')" />
            <span v-else>{{ row.pm_feedback || '—' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="88" fixed="right" class-name="action-column-cell">
          <template #default="{ row }">
            <ElButton class="list-table-action-btn" :loading="refreshingId === row.id" @click="refresh(row)">刷新</ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
    </WorkbenchTableCard>
  </div>
</template>

<script>
import { ElButton, ElInput, ElInputNumber, ElOption, ElSelect, ElTable, ElTableColumn } from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchStatusTiles from '#/components/workbench/WorkbenchStatusTiles.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { fetchPackageStats, PACKAGE_STATS_EDIT, refreshPackageStats, savePackageStats } from '#/api/discoveryPackageStats'
import { hasAccessCode } from '#/utils/accessCode'

const PROJECT_STATUSES = ['可补挑的都补完', '不可补挑', '可补未挑', '可补已挑未出结果', '已上机未挑选']
const STATISTICS_LABEL = {
  PENDING: '待统计',
  RUNNING: '统计中',
  SUCCESS: '已统计',
  NO_DATA: '无记录',
  FAILED: '统计失败',
}

export default {
  name: 'PackageStats',
  components: {
    ElButton,
    ElInput,
    ElInputNumber,
    ElOption,
    ElSelect,
    ElTable,
    ElTableColumn,
    WorkbenchPageHeader,
    WorkbenchStatusTiles,
    WorkbenchTableCard,
  },
  data() {
    return {
      loading: false,
      items: [],
      total: 0,
      page: 1,
      limit: 50,
      view: 'all',
      keyword: '',
      mouseType: '',
      projectStatus: '',
      refreshingId: 0,
      baselines: {},
      summary: { rows: 0, targets: 0, human_gap: 0, dual_gap: 0, human_existing: 0, human_expected: 0, dual_existing: 0, dual_expected: 0, linkage: 0 },
      mouseOptions: ['RM', 'RL', 'RN'],
      projectStatuses: PROJECT_STATUSES,
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo || {}, PACKAGE_STATS_EDIT)
    },
    summaryText() {
      return `${this.summary.targets} 个靶点 · ${this.summary.rows} 组`
    },
    listQuery() {
      return { page: this.page, limit: this.limit }
    },
    tileStats() {
      return {
        all: this.summary.rows,
        human: this.summary.human_gap,
        dual: this.summary.dual_gap,
        linkage: this.summary.linkage,
      }
    },
    tileActive() {
      return this.view === 'gap' ? ['human', 'dual'] : this.view
    },
    statusTiles() {
      return [
        { status: 'all', label: '靶点 × 鼠型', hint: `覆盖 ${this.summary.targets} 个靶点`, tone: 'stat-slate' },
        { status: 'human', label: '人数据包缺口', hint: this.coverageNote(this.summary.human_existing, this.summary.human_expected), tone: 'stat-blue' },
        { status: 'dual', label: '人&猴数据包缺口', hint: this.coverageNote(this.summary.dual_existing, this.summary.dual_expected), tone: 'stat-purple' },
        { status: 'linkage', label: '需联动', hint: '已统计、有缺口且无可补挑', tone: 'stat-orange' },
      ]
    },
  },
  created() {
    this.load()
  },
  methods: {
    async load() {
      this.loading = true
      try {
        const data = await fetchPackageStats({
          keyword: this.keyword.trim(),
          mouse_type: this.mouseType,
          project_status: this.projectStatus,
          view: this.view,
          page: this.page,
          limit: this.limit,
        })
        this.items = data?.items || []
        this.total = data?.total || 0
        this.summary = { ...this.summary, ...(data?.summary || {}) }
        this.captureBaselines()
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载分包统计失败' } })
      } finally {
        this.loading = false
      }
    },
    captureBaselines() {
      const next = {}
      for (const row of this.items) {
        next[row.id] = {
          owner: row.owner || '',
          pm_feedback: row.pm_feedback || '',
          project_status: row.project_status || '',
          human_expected_package_count: row.human_expected_package_count,
          human_monkey_expected_package_count: row.human_monkey_expected_package_count,
        }
      }
      this.baselines = next
    },
    search() {
      this.page = 1
      this.load()
    },
    setView(view) {
      this.view = view === 'human' || view === 'dual' ? 'gap' : view
      this.search()
    },
    handleCurrentChange(page) {
      this.page = page
      this.load()
    },
    handleSizeChange(limit) {
      this.limit = limit
      this.page = 1
      this.load()
    },
    countText(row, key) {
      return row.counts_confirmed ? row[key] : '—'
    },
    statisticsLabel(row) {
      return STATISTICS_LABEL[row.statistics_status] || '待统计'
    },
    coverageNote(existing, expected) {
      if (!expected) return '暂无可计算的预期包'
      return `已覆盖 ${existing} / ${expected}`
    },
    async save(row, field) {
      const previous = this.baselines[row.id] || {}
      const current = row[field] == null ? '' : row[field]
      const before = previous[field] == null ? '' : previous[field]
      if (String(current) === String(before)) return
      try {
        const saved = await savePackageStats({ id: row.id, [field]: row[field] ?? '' })
        Object.assign(row, saved)
        this.baselines[row.id] = { ...this.baselines[row.id], [field]: row[field] ?? '' }
      } catch (error) {
        row[field] = previous[field]
        notifyApiError(error, { messages: { default: '保存分包统计失败' } })
      }
    },
    async refresh(row) {
      this.refreshingId = row.id
      try {
        const result = await refreshPackageStats(row.id)
        if (result?.item) Object.assign(row, result.item)
        this.captureBaselines()
      } catch (error) {
        notifyApiError(error, { messages: { default: '刷新分包统计失败' } })
        this.load()
      } finally {
        this.refreshingId = 0
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.filter-keyword { width: 220px; }
.filter-select { width: 140px; }
.filter-status { width: 180px; }
.list-data-table :deep(.el-input-number) { width: 88px; }
.cell-caption {
  color: var(--el-text-color-secondary);
  font-size: var(--list-caption-font-size);
}
.is-gap { color: var(--el-color-danger); }
</style>
