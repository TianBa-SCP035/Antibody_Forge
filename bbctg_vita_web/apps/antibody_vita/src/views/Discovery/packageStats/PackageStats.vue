<template>
  <div class="workbench-list-page">
    <WorkbenchPageHeader
      title="分包统计"
      subtitle="按靶点和鼠型查看两类数据包的覆盖与缺口。未确认的统计值显示为「—」。"
      :summary="summaryText"
    />

    <WorkbenchStatusTiles class="package-tiles" :items="statusTiles" :stats="tileStats" :active="tileActive" @select="setView" />

    <div class="filter-strip list-filter-controls">
      <ElInput v-model="keyword" class="filter-keyword" :prefix-icon="Search" clearable placeholder="搜索靶点或靶点编号" @keyup.enter="search" @clear="search" />
      <ElSelect v-model="mouseType" class="filter-select" clearable placeholder="全部鼠型" @change="search">
        <template #label="{ label }"><span class="mouse-tag" :data-type="label">{{ label }}</span></template>
        <ElOption v-for="item in mouseOptions" :key="item" :label="item" :value="item">
          <span class="mouse-tag" :data-type="item">{{ item }}</span>
        </ElOption>
      </ElSelect>
      <ElSelect v-model="view" class="filter-select" placeholder="全部统计" @change="search">
        <ElOption label="全部统计" value="all" />
        <ElOption label="有缺口" value="gap" />
        <ElOption label="需联动" value="linkage" />
        <ElOption label="待统计" value="pending" />
      </ElSelect>
      <ElSelect v-model="projectStatus" class="filter-select filter-status" clearable placeholder="全部课题状态" @change="search">
        <template #label="{ label }"><span class="state" :class="statusTone(label)">{{ label }}</span></template>
        <ElOption v-for="item in projectStatuses" :key="item" :label="item" :value="item">
          <span class="state" :class="statusTone(item)">{{ item }}</span>
        </ElOption>
      </ElSelect>
      <div class="filter-actions list-filter-actions">
        <ElButton class="list-filter-action-button" type="primary" :icon="Search" @click="search">查询</ElButton>
      </div>
    </div>

    <WorkbenchTableCard :query="listQuery" :total="total" @size-change="handleSizeChange" @current-change="handleCurrentChange">
      <ElTable
        v-loading="loading"
        :data="items"
        size="large"
        border
        stripe
        row-key="id"
        class="list-data-table"
        empty-text="当前筛选条件下没有匹配的组合"
      >
        <ElTableColumn label="靶点" width="112" fixed>
          <template #default="{ row }">
            <div class="target-name">{{ row.name }}</div>
            <div class="cell-caption">{{ row.snum }}</div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="鼠型" width="64" align="center" fixed>
          <template #default="{ row }"><span class="mouse-tag" :data-type="row.mouse_type">{{ row.mouse_type }}</span></template>
        </ElTableColumn>
        <ElTableColumn label="负责人" width="110">
          <template #default="{ row }">
            <ElSelect v-if="canEdit" v-model="row.owner" class="owner-select" clearable placeholder="未填" @change="save(row, 'owner')">
              <ElOption v-for="item in ownerOptions" :key="item" :label="item" :value="item" />
            </ElSelect>
            <span v-else>{{ row.owner || '—' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="结合克隆数" align="center">
          <ElTableColumn label="人" width="60" align="center">
            <template #default="{ row }">{{ countText(row, 'human_binding_clone_count') }}</template>
          </ElTableColumn>
          <ElTableColumn label="人&猴" width="68" align="center">
            <template #default="{ row }">{{ countText(row, 'human_monkey_binding_clone_count') }}</template>
          </ElTableColumn>
        </ElTableColumn>
        <ElTableColumn label="人数据包" align="center" label-class-name="pkg-human">
          <ElTableColumn label="现有" width="56" align="center">
            <template #default="{ row }">{{ countText(row, 'human_existing_package_count') }}</template>
          </ElTableColumn>
          <ElTableColumn label="预期" width="68" align="center">
            <template #default="{ row }">
              <ElInputNumber v-if="canEdit" v-model="row.human_expected_package_count" class="expect-input" size="default" :min="0" :controls="false" @blur="save(row, 'human_expected_package_count')" />
              <span v-else>{{ row.human_expected_package_count }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="缺口" width="56" align="center">
            <template #default="{ row }">
              <span v-if="row.counts_confirmed" class="gap-value" :class="gapClass(row.human_package_gap)">{{ row.human_package_gap }}</span>
              <span v-else class="cell-caption">—</span>
            </template>
          </ElTableColumn>
        </ElTableColumn>
        <ElTableColumn label="人&猴数据包" align="center" label-class-name="pkg-dual">
          <ElTableColumn label="现有" width="56" align="center">
            <template #default="{ row }">{{ countText(row, 'human_monkey_existing_package_count') }}</template>
          </ElTableColumn>
          <ElTableColumn label="预期" width="68" align="center">
            <template #default="{ row }">
              <ElInputNumber v-if="canEdit" v-model="row.human_monkey_expected_package_count" class="expect-input" size="default" :min="0" :controls="false" @blur="save(row, 'human_monkey_expected_package_count')" />
              <span v-else>{{ row.human_monkey_expected_package_count }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="缺口" width="56" align="center">
            <template #default="{ row }">
              <span v-if="row.counts_confirmed" class="gap-value" :class="gapClass(row.human_monkey_package_gap)">{{ row.human_monkey_package_gap }}</span>
              <span v-else class="cell-caption">—</span>
            </template>
          </ElTableColumn>
        </ElTableColumn>
        <ElTableColumn label="课题状态" :width="canEdit ? 176 : 152" align="center">
          <template #default="{ row }">
            <ElSelect v-if="canEdit" v-model="row.project_status" size="default" clearable placeholder="未填" @change="save(row, 'project_status')">
              <template #label="{ label }"><span class="state" :class="statusTone(label)">{{ label }}</span></template>
              <ElOption v-for="item in projectStatuses" :key="item" :label="item" :value="item">
                <span class="state" :class="statusTone(item)">{{ item }}</span>
              </ElOption>
            </ElSelect>
            <span v-else-if="row.project_status" class="state with-dot" :class="statusTone(row.project_status)">{{ row.project_status }}</span>
            <span v-else class="cell-caption">—</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="统计状态" width="136" align="center">
          <template #default="{ row }">
            <ElTag class="list-status-tag" :type="statisticsTones[row.statistics_status] || 'info'" effect="plain">
              {{ statisticsLabel(row) }}
            </ElTag>
            <div v-if="row.statistics_time" class="cell-caption">{{ row.statistics_time.slice(0, 16) }}</div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="提示" min-width="120">
          <template #default="{ row }">
            <span v-if="row.gap_hint" class="hint" :class="{ urgent: row.counts_confirmed }">{{ row.gap_hint }}</span>
            <span v-else class="cell-caption">—</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="PM 反馈信息" min-width="148">
          <template #default="{ row }">
            <ElInput v-if="canEdit" v-model="row.pm_feedback" size="default" @blur="save(row, 'pm_feedback')" />
            <span v-else>{{ row.pm_feedback || '—' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="84" fixed="right" align="center" class-name="action-column-cell">
          <template #default="{ row }">
            <ElButton class="list-table-action-btn" :loading="refreshingId === row.id" @click="refresh(row)">刷新</ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
    </WorkbenchTableCard>
  </div>
</template>

<script>
import { Search } from '@element-plus/icons-vue'
import { ElButton, ElInput, ElInputNumber, ElOption, ElSelect, ElTable, ElTableColumn, ElTag } from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchStatusTiles from '#/components/workbench/WorkbenchStatusTiles.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { fetchPackageStats, PACKAGE_STATS_EDIT, refreshPackageStats, savePackageStats } from '#/api/discoveryPackageStats'
import { hasAccessCode } from '#/utils/accessCode'

const PROJECT_STATUSES = ['可补挑的都补完', '不可补挑', '可补未挑', '可补已挑未出结果', '已上机未挑选']
const OWNER_OPTIONS = ['张琳', '汪梦俊']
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
  components: {
    ElButton,
    ElInput,
    ElInputNumber,
    ElOption,
    ElSelect,
    ElTable,
    ElTableColumn,
    ElTag,
    WorkbenchPageHeader,
    WorkbenchStatusTiles,
    WorkbenchTableCard,
  },
  setup() {
    return { Search }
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
      ownerOptions: OWNER_OPTIONS,
      statisticsTones: { PENDING: 'warning', RUNNING: 'primary', SUCCESS: 'success', FAILED: 'danger' },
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
.workbench-list-page {
  container-type: inline-size;
}

.package-tiles {
  --tile-columns: repeat(4, minmax(0, 1fr));
}

.package-tiles :deep(.stat-value) {
  color: color-mix(in srgb, var(--stat-accent) 72%, var(--el-text-color-primary));
}

.filter-keyword {
  flex: 2 1 200px;
  min-width: 0;
}

.filter-select {
  flex: 1 1 108px;
  min-width: 0;
}

.filter-status {
  flex-basis: 160px;
}

.owner-select {
  width: 100%;
}

@container (max-width: 900px) {
  .package-tiles :deep(.stats-strip) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .package-tiles :deep(.stat-label),
  .package-tiles :deep(.stat-copy small) {
    white-space: normal;
  }
}

@container (max-width: 740px) {
  .filter-strip {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .filter-keyword {
    grid-column: 1 / -1;
  }

  .filter-actions,
  .list-filter-action-button {
    width: 100%;
  }
}

@container (max-width: 440px) {
  .package-tiles :deep(.stat-tile) {
    gap: 4px;
    padding: 8px 8px 8px 12px;
  }

  .package-tiles :deep(.stat-value) {
    font-size: 18px;
  }
}

.list-data-table {
  font-variant-numeric: tabular-nums;
}

.list-data-table :deep(.el-table__cell > .cell) {
  padding-inline: 8px;
}

.list-data-table :deep(.expect-input.el-input-number) {
  width: 100%;
}

.list-data-table :deep(.expect-input .el-input__wrapper) {
  padding-inline: 4px;
}

.target-name {
  color: var(--el-color-primary-dark-2);
  font-weight: 600;
}

.cell-caption {
  color: var(--el-text-color-secondary);
  font-size: var(--list-caption-font-size);
  line-height: 18px;
}

.mouse-tag {
  display: inline-block;
  padding: 0 7px;
  color: var(--el-text-color-regular);
  font-size: var(--list-caption-font-size);
  font-weight: 600;
  line-height: 22px;
  background: var(--el-fill-color);
  border-radius: var(--list-inner-radius);
}

.mouse-tag[data-type="RM"] {
  color: var(--el-color-primary-dark-2);
  background: var(--el-color-primary-light-9);
}

.mouse-tag[data-type="RL"] {
  color: var(--vita-king-text);
  background: var(--vita-king-bg);
}

.mouse-tag[data-type="RN"] {
  color: color-mix(in srgb, var(--vita-library-text) 65%, var(--el-text-color-primary));
  background: var(--vita-library-bg);
}

.gap-value {
  display: inline-block;
  min-width: 26px;
  padding: 0 4px;
  font-weight: 600;
  border-radius: var(--list-inner-radius);
}

.gap-value.missing {
  color: var(--el-color-danger-dark-2);
  background: var(--el-color-danger-light-9);
}

.gap-value.ok {
  color: var(--el-color-success-dark-2);
  background: var(--el-color-success-light-9);
}

.state.with-dot {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  white-space: nowrap;
}

.state.with-dot::before {
  width: 6px;
  height: 6px;
  content: '';
  background: currentColor;
  border-radius: 50%;
}

.state.unavailable { color: var(--el-color-danger-dark-2); }
.state.waiting { color: var(--el-color-warning-dark-2); }
.state.available { color: var(--el-color-primary-dark-2); }
.state.exhausted { color: var(--el-color-success-dark-2); }
.state.fresh { color: var(--vita-king-text); }

.hint {
  display: block;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.hint.urgent { color: var(--el-color-danger-dark-2); }

.list-data-table :deep(thead.is-group th.pkg-human) {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary-dark-2);
}

.list-data-table :deep(thead.is-group th.pkg-dual) {
  background: color-mix(in srgb, var(--vita-king-bg) 65%, var(--list-surface-bg));
  color: var(--vita-king-text);
}
</style>
