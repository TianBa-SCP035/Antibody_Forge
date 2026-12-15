<template>
  <div class="package-stats-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">分包统计</h1>
        <p class="page-subtitle">按靶点和鼠型看人数据包、人&猴数据包。没统计成功前不把 0 当成结果。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">{{ summaryText }}</span>
      </div>
    </div>

    <section class="workbench-panel">
      <div class="stats-strip package-stats">
        <button type="button" class="stat-tile stat-tile-interactive stat-slate" :class="{ 'stat-tile-active': view === 'all' }" @click="setView('all')">
          <span class="stat-copy"><span class="stat-label">靶点 × 鼠型</span><small>覆盖 {{ summary.targets }} 个靶点</small></span>
          <strong class="stat-value">{{ summary.rows }}</strong>
        </button>
        <button type="button" class="stat-tile stat-tile-interactive stat-blue" :class="{ 'stat-tile-active': view === 'gap' }" @click="setView('gap')">
          <span class="stat-copy"><span class="stat-label">人数据包缺口</span><small>{{ coverageNote(summary.human_existing, summary.human_expected) }}</small></span>
          <strong class="stat-value">{{ summary.human_gap }}</strong>
        </button>
        <button type="button" class="stat-tile stat-tile-interactive stat-purple" :class="{ 'stat-tile-active': view === 'gap' }" @click="setView('gap')">
          <span class="stat-copy"><span class="stat-label">人&猴数据包缺口</span><small>{{ coverageNote(summary.dual_existing, summary.dual_expected) }}</small></span>
          <strong class="stat-value">{{ summary.dual_gap }}</strong>
        </button>
        <button type="button" class="stat-tile stat-tile-interactive stat-orange" :class="{ 'stat-tile-active': view === 'linkage' }" @click="setView('linkage')">
          <span class="stat-copy"><span class="stat-label">需联动</span><small>已统计、有缺口且无可补挑</small></span>
          <strong class="stat-value">{{ summary.linkage }}</strong>
        </button>
      </div>
    </section>

    <div class="filter-strip">
      <ElButton :type="view === 'all' ? 'primary' : 'default'" @click="setView('all')">全部</ElButton>
      <ElButton :type="view === 'gap' ? 'primary' : 'default'" @click="setView('gap')">有缺口</ElButton>
      <ElButton :type="view === 'linkage' ? 'primary' : 'default'" @click="setView('linkage')">需联动</ElButton>
      <ElButton :type="view === 'pending' ? 'primary' : 'default'" @click="setView('pending')">待统计</ElButton>
      <ElInput v-model="keyword" class="filter-keyword" clearable placeholder="搜索靶点或靶点编号" @keyup.enter="search" @clear="search" />
      <ElSelect v-model="mouseType" class="filter-select" clearable placeholder="全部鼠型" @change="search">
        <ElOption v-for="item in mouseOptions" :key="item" :label="item" :value="item" />
      </ElSelect>
      <ElSelect v-model="projectStatus" class="filter-select filter-status" clearable placeholder="全部课题状态" @change="search">
        <ElOption v-for="item in projectStatuses" :key="item" :label="item" :value="item" />
      </ElSelect>
      <ElButton type="primary" @click="search">查询</ElButton>
    </div>

    <ElCard shadow="never" class="list-table-card">
      <ElTable v-loading="loading" :data="items" size="small" row-key="id" class="package-table" empty-text="当前筛选条件下没有匹配的组合">
        <ElTableColumn label="靶点" min-width="120" fixed>
          <template #default="{ row }">
            <div class="target-name">{{ row.name }}</div>
            <div class="target-code">{{ row.snum }}</div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="鼠型" width="72" align="center">
          <template #default="{ row }"><span class="mouse-tag">{{ row.mouse_type }}</span></template>
        </ElTableColumn>
        <ElTableColumn label="负责人" width="110">
          <template #default="{ row }">
            <ElInput v-if="canEdit" v-model="row.owner" size="small" maxlength="64" @blur="save(row, 'owner')" />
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
        <ElTableColumn label="人数据包" align="center" label-class-name="pkg-human">
          <ElTableColumn label="现有" width="68" align="center" label-class-name="pkg-human">
            <template #default="{ row }">{{ countText(row, 'human_existing_package_count') }}</template>
          </ElTableColumn>
          <ElTableColumn label="预期" width="88" align="center" label-class-name="pkg-human">
            <template #default="{ row }">
              <ElInputNumber v-if="canEdit" v-model="row.human_expected_package_count" size="small" :min="0" :controls="false" @blur="save(row, 'human_expected_package_count')" />
              <span v-else>{{ row.human_expected_package_count }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="缺口" width="68" align="center" label-class-name="pkg-human">
            <template #default="{ row }">
              <span v-if="row.counts_confirmed" class="gap-value" :class="gapClass(row.human_package_gap)">{{ row.human_package_gap }}</span>
              <span v-else class="muted">—</span>
            </template>
          </ElTableColumn>
        </ElTableColumn>
        <ElTableColumn label="人&猴数据包" align="center" label-class-name="pkg-dual">
          <ElTableColumn label="现有" width="68" align="center" label-class-name="pkg-dual">
            <template #default="{ row }">{{ countText(row, 'human_monkey_existing_package_count') }}</template>
          </ElTableColumn>
          <ElTableColumn label="预期" width="88" align="center" label-class-name="pkg-dual">
            <template #default="{ row }">
              <ElInputNumber v-if="canEdit" v-model="row.human_monkey_expected_package_count" size="small" :min="0" :controls="false" @blur="save(row, 'human_monkey_expected_package_count')" />
              <span v-else>{{ row.human_monkey_expected_package_count }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="缺口" width="68" align="center" label-class-name="pkg-dual">
            <template #default="{ row }">
              <span v-if="row.counts_confirmed" class="gap-value" :class="gapClass(row.human_monkey_package_gap)">{{ row.human_monkey_package_gap }}</span>
              <span v-else class="muted">—</span>
            </template>
          </ElTableColumn>
        </ElTableColumn>
        <ElTableColumn label="课题状态" min-width="150">
          <template #default="{ row }">
            <ElSelect v-if="canEdit" v-model="row.project_status" size="small" clearable placeholder="未填" @change="save(row, 'project_status')">
              <ElOption v-for="item in projectStatuses" :key="item" :label="item" :value="item" />
            </ElSelect>
            <span v-else-if="row.project_status" class="state" :class="statusTone(row.project_status)">{{ row.project_status }}</span>
            <span v-else class="muted">—</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="统计" width="108">
          <template #default="{ row }">
            <div>{{ statisticsLabel(row) }}</div>
            <div class="target-code">{{ row.statistics_time ? row.statistics_time.slice(0, 16) : '' }}</div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="提示" min-width="180">
          <template #default="{ row }">
            <span class="hint" :class="{ urgent: row.counts_confirmed && row.gap_hint }">{{ row.gap_hint || statisticsLabel(row) }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="PM反馈信息" min-width="160">
          <template #default="{ row }">
            <ElInput v-if="canEdit" v-model="row.pm_feedback" size="small" @blur="save(row, 'pm_feedback')" />
            <span v-else class="feedback">{{ row.pm_feedback || '—' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="88" fixed="right">
          <template #default="{ row }">
            <ElButton size="small" :loading="refreshingId === row.id" @click="refresh(row)">刷新</ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
      <div class="table-footer">
        <span>缺口按预期减去现有，小于 0 时记 0。统计任务不改预期、负责人、课题状态和 PM 反馈。</span>
        <ElPagination
          v-model:current-page="page"
          v-model:page-size="limit"
          layout="total, prev, pager, next"
          :total="total"
          @current-change="load"
        />
      </div>
    </ElCard>
  </div>
</template>

<script>
import { ElButton, ElCard, ElInput, ElInputNumber, ElOption, ElPagination, ElSelect, ElTable, ElTableColumn } from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import { fetchPackageStats, PACKAGE_STATS_EDIT, refreshPackageStats, savePackageStats } from '#/api/discoveryPackageStats'
import { hasAccessCode } from '#/utils/accessCode'

const PROJECT_STATUSES = ['可补挑的都补完', '不可补挑', '可补未挑', '可补已挑未出结果', '已上机未挑选']
const STATUS_TONE = {
  可补挑的都补完: 'exhausted',
  不可补挑: 'unavailable',
  可补未挑: 'available',
  可补已挑未出结果: 'waiting',
  已上机未挑选: 'fresh',
}
const STATISTICS_LABEL = {
  PENDING: '待统计',
  RUNNING: '统计中',
  SUCCESS: '已统计',
  NO_DATA: '无记录',
  FAILED: '统计失败',
}

export default {
  name: 'PackageStats',
  components: { ElButton, ElCard, ElInput, ElInputNumber, ElOption, ElPagination, ElSelect, ElTable, ElTableColumn },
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
      this.view = view
      this.search()
    },
    countText(row, key) {
      return row.counts_confirmed ? row[key] : '—'
    },
    gapClass(value) {
      return Number(value) > 0 ? 'missing' : 'ok'
    },
    statusTone(status) {
      return STATUS_TONE[status] || 'fresh'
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
.package-stats-page .package-stats { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.filter-keyword { width: 200px; }
.filter-select { width: 128px; }
.filter-status { width: 168px; }
.list-table-card :deep(.el-card__body) { padding: 0; }
.package-table { width: 100%; }
.package-table :deep(.el-input-number) { width: 72px; }
.target-name { color: var(--el-color-primary); font-weight: 650; line-height: 1.3; }
.target-code { color: var(--el-text-color-secondary); font-size: 12px; font-variant-numeric: tabular-nums; }
.mouse-tag { display: inline-block; padding: 1px 6px; color: var(--el-text-color-regular); font-size: 12px; font-weight: 650; background: var(--el-fill-color); border-radius: 4px; }
.gap-value { display: inline-block; min-width: 22px; padding: 0 5px; font-size: 12px; font-weight: 700; font-variant-numeric: tabular-nums; border-radius: 4px; }
.gap-value.missing { color: var(--el-color-danger); background: var(--el-color-danger-light-9); }
.gap-value.ok { color: var(--el-color-success); background: var(--el-color-success-light-9); }
.state { display: inline-flex; gap: 6px; align-items: center; font-size: 12px; font-weight: 600; white-space: nowrap; }
.state::before { width: 6px; height: 6px; content: ''; background: currentColor; border-radius: 50%; }
.state.unavailable { color: var(--el-color-danger); }
.state.waiting { color: var(--el-color-warning); }
.state.available { color: var(--el-color-primary); }
.state.exhausted, .state.fresh { color: var(--el-text-color-secondary); }
.hint, .feedback, .muted { color: var(--el-text-color-secondary); font-size: 12px; line-height: 1.45; overflow-wrap: anywhere; }
.hint.urgent { color: var(--el-color-danger); }
.package-table :deep(th.pkg-human) { color: var(--el-color-primary); background: var(--el-color-primary-light-9); }
.package-table :deep(th.pkg-dual) { color: #6d28d9; background: color-mix(in srgb, #8b5cf6 14%, var(--el-fill-color-blank)); }
.table-footer { display: flex; gap: 12px; align-items: center; justify-content: space-between; padding: 8px 12px 10px; color: var(--el-text-color-secondary); font-size: 12px; border-top: 1px solid var(--el-border-color-lighter); }
@media (max-width: 900px) {
  .package-stats-page .package-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .table-footer { flex-direction: column; align-items: flex-start; }
}
</style>
