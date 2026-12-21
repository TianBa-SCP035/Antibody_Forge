<template>
  <div class="workbench-list-page lnp-handoff-page">
    <WorkbenchPageHeader
      title="免疫LNP下单中转"
      :subtitle="`当前周：${weekLabel(weekStart)}。确认后显示在每周需求推送中。`"
      :summary="countLabel"
    />

    <div class="filter-strip list-filter-controls">
      <ElSelect v-model="weekStart" class="week-pick" placeholder="周" aria-label="选择周次" :disabled="confirming || adding || deleting" @change="onWeekChange">
        <ElOption v-for="item in weeks" :key="item.start" :label="item.label" :value="item.start" />
      </ElSelect>
      <ElInput
        v-model="keyword"
        class="handoff-keyword"
        clearable
        :prefix-icon="Search"
        placeholder="项目号 / 靶点 / 负责人 / 笼位"
        aria-label="搜索中转列表"
        @update:model-value="listQuery.page = 1"
      />
      <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
      <ElButton v-if="hasHandoffFilters" :icon="Refresh" @click="resetHandoffFilters">重置</ElButton>
      <span v-if="selectedCount" class="selection-summary">
        跨页已选 {{ selectedCount }} 条<template v-if="canEdit">，可确认 {{ visibleSelectedCount }} 条</template>
      </span>
      <div class="list-filter-actions">
        <ElButton v-if="canEdit" class="list-filter-action-button" plain :icon="Plus" :disabled="adding || confirming || deleting" @click="openManual">加入项目</ElButton>
        <ElButton
          v-if="canEdit"
          class="list-filter-action-button"
          type="primary"
          :icon="CircleCheck"
          :disabled="adding || confirming || deleting || !visibleSelectedCount"
          :loading="confirming && !confirmingKey"
          @click="confirmSelected"
        >
          确认所选
        </ElButton>
        <ElButton class="list-filter-action-button" plain :icon="Download" :loading="exporting" @click="exportVisible">导出所选</ElButton>
      </div>
    </div>

    <WorkbenchTableCard
      class="handoff-table-card"
      :query="listQuery"
      :total="displayRows.length"
      @current-change="listQuery.page = $event"
      @size-change="handleSizeChange"
    >
      <div ref="listTableBody" class="handoff-table-body">
      <ElTable
        ref="handoffTable"
        v-loading="loading"
        :data="pageRows"
        :height="tableHeight"
        size="large"
        border
        stripe
        class="list-data-table"
        :empty-text="tableEmptyText"
        :row-class-name="handoffRowClassName"
        :header-cell-class-name="headerCellClassName"
        @header-click="onTableHeaderClick"
      >
        <ElTableColumn width="50" align="center" fixed="left" :resizable="false">
          <template #header>
            <ElCheckbox
              v-if="selectableRows.length"
              title="全选当前筛选结果（含其他页）"
              aria-label="全选当前筛选结果（含其他页）"
              :model-value="allRowsChecked"
              :indeterminate="someRowsChecked"
              @change="toggleAllRows"
              @click.stop
            />
          </template>
          <template #default="{ row }">
            <ElCheckbox
              v-if="row.source_key"
              :aria-label="`选择 ${row.project_code || '当前行'}`"
              :model-value="selectedKeys.includes(row.source_key)"
              @change="(checked) => toggleRow(row, checked)"
              @click.stop
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="order_kind" prop="order_kind" label="类型" width="80">
          <template #header>
            <WorkbenchHeaderLabel label="类型" v-bind="headerMenuStates.order_kind" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="project_code" label="项目号" min-width="136" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="项目号" v-bind="headerMenuStates.project_code" />
          </template>
          <template #default="{ row }">
            <span
              v-if="row.project_id != null && row.project_id !== ''"
              class="list-code-text is-clickable"
              @click.stop="openProject(row)"
            >{{ row.project_code }}</span>
            <span v-else>{{ row.project_code }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="target_name" prop="target_name" label="靶点" min-width="110" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="靶点" v-bind="headerMenuStates.target_name" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="species" prop="species" label="免疫种属" min-width="110" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="免疫种属" v-bind="headerMenuStates.species" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="single_amount" prop="single_amount" label="免疫总量" min-width="110" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="免疫总量" v-bind="headerMenuStates.single_amount" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="adjuvant_name" prop="adjuvant_name" label="佐剂" min-width="100" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="佐剂" v-bind="headerMenuStates.adjuvant_name" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="lnp_prep_volume" prop="lnp_prep_volume" label="LNP定容体积" min-width="130" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="LNP定容体积" v-bind="headerMenuStates.lnp_prep_volume" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="owner_name" prop="owner_name" label="免疫负责人" min-width="120" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="免疫负责人" v-bind="headerMenuStates.owner_name" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="mouse_count" prop="mouse_count" label="免疫只数" width="110" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="免疫只数" v-bind="headerMenuStates.mouse_count" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="cage_position" prop="cage_position" label="笼位" min-width="120" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="笼位" v-bind="headerMenuStates.cage_position" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="lipid" prop="lipid" label="脂质体" min-width="110" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="脂质体" v-bind="headerMenuStates.lipid" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="other_component" prop="other_component" label="其它添加组分" min-width="140" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="其它添加组分" v-bind="headerMenuStates.other_component" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="rna_kind" prop="rna_kind" label="RNA种类" min-width="136" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="RNA种类" v-bind="headerMenuStates.rna_kind" />
          </template>
          <template #default="{ row }">
            <span>{{ row.rna_kind }}</span>
            <span v-if="row.type_mismatch" class="type-mismatch">不一致</span>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="segment_choice" prop="segment_choice" label="区段选择" min-width="120" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="区段选择" v-bind="headerMenuStates.segment_choice" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="remark" prop="remark" label="备注" min-width="180">
          <template #header>
            <WorkbenchHeaderLabel label="备注" v-bind="headerMenuStates.remark" />
          </template>
          <template #default="{ row }">
            <OrderListCell
              :model-value="String(row.remark ?? '')"
              label="备注"
              multiline
              detail="auto"
              :editable="canEditRemark(row)"
              :maxlength="1000"
              :detail-context="row.project_code || ''"
              :detail-session="detailSession"
              :save-detail="(value) => saveHandoffRemark(row, value)"
              @update:model-value="row.remark = $event"
              @commit="saveHandoffRemark(row)"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="canEdit ? '操作' : '状态'" :width="canEdit && hasManualRows ? 160 : 96" align="center" fixed="right" :resizable="false" class-name="action-column-cell">
          <template #default="{ row }">
            <WorkbenchRowActionGroup>
              <ElButton
                v-if="canEdit && row.manual && row.source_key && !row.deleted"
                class="list-table-action-btn"
                type="primary"
                :icon="Edit"
                plain
                :disabled="adding || confirming || deleting"
                @click.stop="onManualRow(row)"
              >
                修改
              </ElButton>
              <ElButton
                v-if="canEdit && row.can_confirm"
                class="list-table-action-btn"
                type="success"
                :icon="CircleCheck"
                plain
                :loading="confirmingKey === row.source_key"
                :disabled="adding || deleting || (confirming && confirmingKey !== row.source_key)"
                @click.stop="confirmRow(row)"
              >
                确认
              </ElButton>
              <span v-else-if="row.confirmed" class="done-text">已确认</span>
              <span v-else-if="row.deleted" class="done-text">已删除</span>
              <span v-else-if="!canEdit" class="done-text">待确认</span>
              <span v-else class="done-text" title="当前账号不能确认此行">待确认</span>
            </WorkbenchRowActionGroup>
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="canEdit" label="删除" width="96" align="center" fixed="right" :resizable="false" class-name="delete-column-cell">
          <template #default="{ row }">
            <ElButton
              v-if="canEdit && row.can_restore"
              class="list-table-action-btn"
              type="primary"
              :icon="RefreshLeft"
              plain
              :loading="deletingKey === row.source_key"
              :disabled="adding || confirming || (deleting && deletingKey !== row.source_key)"
              @click.stop="restoreRow(row)"
            >
              恢复
            </ElButton>
            <ElButton
              v-else-if="canEdit && row.can_delete"
              class="list-table-action-btn"
              type="danger"
              :icon="Delete"
              plain
              :loading="deletingKey === row.source_key"
              :disabled="adding || confirming || (deleting && deletingKey !== row.source_key)"
              @click.stop="deleteRow(row)"
            >
              删除
            </ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
      </div>
    </WorkbenchTableCard>

    <ElDialog
      v-if="canEdit"
      v-model="manualOpen"
      :title="manualSourceKey ? '修改项目' : '加入项目'"
      width="min(680px, 94vw)"
      append-to-body
      :close-on-click-modal="false"
    >
      <div class="manual-fields">
        <label class="manual-field">
          <span>类型</span>
          <ElSelect v-model="manual.order_kind" placeholder="类型">
            <ElOption label="常规" value="常规" />
            <ElOption label="冲击" value="冲击" />
          </ElSelect>
        </label>
        <label class="manual-field">
          <span>给药日期</span>
          <ElDatePicker
            v-model="manual.dose_date"
            type="date"
            value-format="YYYY-MM-DD"
            clearable
            placeholder="给药日期"
            aria-label="给药日期"
          />
        </label>
        <label class="manual-field">
          <span>项目号</span>
          <ElInput v-model="manual.project_code" maxlength="64" clearable placeholder="项目号" />
        </label>
        <label class="manual-field">
          <span>靶点</span>
          <ElAutocomplete
            v-model="manual.target_name"
            :fetch-suggestions="suggestTargets"
            maxlength="128"
            clearable
            placeholder="靶点"
          />
        </label>
        <label class="manual-field">
          <span>免疫种属</span>
          <ElInput v-model="manual.species" maxlength="64" clearable placeholder="免疫种属" />
        </label>
        <label class="manual-field">
          <span>免疫总量</span>
          <ElInput v-model="manual.single_amount" maxlength="64" clearable placeholder="免疫总量" />
        </label>
        <label class="manual-field">
          <span>佐剂</span>
          <ElInput v-model="manual.adjuvant_name" maxlength="64" clearable placeholder="佐剂" />
        </label>
        <label class="manual-field">
          <span>LNP定容体积</span>
          <ElInput v-model="manual.lnp_prep_volume" maxlength="64" clearable placeholder="LNP定容体积" />
        </label>
        <label class="manual-field">
          <span>免疫负责人</span>
          <ElInput v-model="manual.owner_name" maxlength="64" clearable placeholder="免疫负责人" />
        </label>
        <label class="manual-field">
          <span>免疫只数</span>
          <ElInput v-model="manual.mouse_count" maxlength="64" clearable placeholder="免疫只数" />
        </label>
        <label class="manual-field">
          <span>笼位</span>
          <ElInput v-model="manual.cage_position" maxlength="255" clearable placeholder="笼位" />
        </label>
        <label class="manual-field">
          <span>脂质体</span>
          <ElInput v-model="manual.lipid" maxlength="128" clearable placeholder="脂质体" />
        </label>
        <label class="manual-field">
          <span>其它添加组分</span>
          <ElInput v-model="manual.other_component" maxlength="64" clearable placeholder="其它添加组分" />
        </label>
        <label class="manual-field">
          <span>RNA种类</span>
          <ElSelect v-model="manual.rna_kind" filterable allow-create default-first-option clearable placeholder="选择或输入 RNA种类">
            <ElOption v-for="item in rnaKindPresets" :key="item" :label="item" :value="item" />
          </ElSelect>
        </label>
        <label class="manual-field">
          <span>区段选择</span>
          <ElInput v-model="manual.segment_choice" maxlength="64" clearable placeholder="区段选择" />
        </label>
        <label class="manual-field manual-field-wide">
          <span>备注</span>
          <ElInput
            v-model="manual.remark"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 6 }"
            maxlength="1000"
            :disabled="manualConfirmed"
            placeholder="备注"
          />
        </label>
      </div>
      <template #footer>
        <ElButton @click="manualOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="adding" @click="addManual">确定</ElButton>
      </template>
    </ElDialog>

    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
  </div>
</template>

<script>
import { CircleCheck, Delete, Download, Edit, Plus, Refresh, RefreshLeft, Search } from '@element-plus/icons-vue'
import { useUserStore } from '@vben/stores'

import {
  ElAutocomplete,
  ElButton,
  ElCheckbox,
  ElDatePicker,
  ElDialog,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElSelect,
  ElTable,
  ElTableColumn,
} from 'element-plus'

import { notifyApiError, resolveUserMessage } from '#/api/errors'
import { fetchSerumRecordedTargets } from '#/api/serum'
import { addSerumLnpHandoff, confirmSerumLnpHandoff, deleteSerumLnpHandoff, exportSerumLnpHandoff, fetchSerumLnpHandoff, restoreSerumLnpHandoff, saveSerumLnpHandoffRemark } from '#/api/serumLnpHandoff'
import OrderListCell, { useOrderListDetailSession } from '#/views/MolecularCell/OrderListCell.vue'
import { hasAccessCode } from '#/utils/accessCode'
import { isoDate, mondayKey, mondayOf, weekRangeLabel } from '#/utils/calendarWeek'
import { downloadListExcel, excelTimestamp } from '#/utils/downloadExcel'
import { listPageMixin } from '#/utils/listPage'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import {
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
  WorkbenchHeaderMenu,
  WorkbenchRowActionGroup,
  WorkbenchTableCard,
  workbenchHeaderMenuMixin,
} from '#/components/workbench'

const HEADER_COLUMNS = Object.freeze({
  order_kind: { type: 'enum', label: '类型', values: 'all' },
  project_code: { type: 'enum', label: '项目号', values: 'all' },
  target_name: { type: 'enum', label: '靶点', values: 'all' },
  species: { type: 'enum', label: '免疫种属', values: 'all' },
  single_amount: { type: 'enum', label: '免疫总量', values: 'all' },
  adjuvant_name: { type: 'enum', label: '佐剂', values: 'all' },
  lnp_prep_volume: { type: 'enum', label: 'LNP定容体积', values: 'all' },
  owner_name: { type: 'enum', label: '免疫负责人', values: 'all' },
  mouse_count: { type: 'enum', label: '免疫只数', values: 'all' },
  cage_position: { type: 'enum', label: '笼位', values: 'all' },
  lipid: { type: 'enum', label: '脂质体', values: 'all' },
  other_component: { type: 'enum', label: '其它添加组分', values: 'all' },
  rna_kind: { type: 'enum', label: 'RNA种类', values: 'all' },
  segment_choice: { type: 'enum', label: '区段选择', values: 'all' },
  remark: { type: 'enum', label: '备注', values: 'all' },
})

function emptyManual() {
  return {
    order_kind: '常规',
    project_code: '',
    target_name: '',
    species: '',
    single_amount: '',
    adjuvant_name: '',
    lnp_prep_volume: '',
    owner_name: '',
    mouse_count: '',
    cage_position: '',
    lipid: '',
    other_component: '',
    rna_kind: '',
    segment_choice: '',
    dose_date: '',
    remark: '',
  }
}

function manualFromRow(row) {
  const next = emptyManual()
  for (const key of Object.keys(next)) {
    if (row?.[key] == null) continue
    next[key] = String(row[key])
  }
  if (next.order_kind !== '常规' && next.order_kind !== '冲击') next.order_kind = '常规'
  return next
}

function weekLabel(iso) {
  return weekRangeLabel(iso, '.')
}

function buildWeeks() {
  const current = mondayOf(new Date())
  const start = new Date(current)
  start.setDate(start.getDate() - 16 * 7)
  const weeks = []
  for (let index = 0; index < 24; index += 1) {
    const cursor = new Date(start)
    cursor.setDate(start.getDate() + index * 7)
    const iso = isoDate(cursor)
    weeks.push({ start: iso, label: weekLabel(iso) })
  }
  return weeks
}

function cellText(row, key) {
  const raw = row?.[key]
  if (raw == null) return ''
  return String(raw).trim()
}

function rowMatchesFilters(row, filters) {
  for (const [key, state] of Object.entries(filters || {})) {
    if (!state) continue
    const text = cellText(row, key)
    if (Array.isArray(state.values) && !state.values.map((item) => String(item)).includes(text)) return false
    if (Array.isArray(state.exclude) && state.exclude.map((item) => String(item)).includes(text)) return false
    const op = state.condition?.op
    if (op === 'blank' && text !== '') return false
    if (op === 'not_blank' && text === '') return false
  }
  return true
}

function rowTag(row) {
  const code = String(row?.project_code || '').trim() || '未填项目号'
  const target = String(row?.target_name || '').trim()
  const kind = String(row?.order_kind || '').trim()
  return [code, target, kind].filter(Boolean).join(' / ')
}

export default {
  name: 'SerumLnpHandoff',
  mixins: [listPageMixin, workbenchHeaderMenuMixin],
  listFilterKey: 'serumLnpHandoff',
  components: {
    ElAutocomplete,
    ElButton,
    ElCheckbox,
    ElDatePicker,
    ElDialog,
    ElInput,
    ElOption,
    ElSelect,
    ElTable,
    ElTableColumn,
    WorkbenchPageHeader,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
    WorkbenchRowActionGroup,
    WorkbenchTableCard,
    OrderListCell,
  },
  setup() {
    const detailSession = useOrderListDetailSession()
    return {
      CircleCheck,
      Delete,
      Download,
      Edit,
      Plus,
      Refresh,
      RefreshLeft,
      Search,
      detailSession,
      rnaKindPresets: ['mRNA', 'mRNA加尾', 'mRNA-3340', 'mRNA加尾-3340', 'CircRNA', 'saRNA'],
      userStore: useUserStore(),
    }
  },
  data() {
    const current = isoDate(mondayOf(new Date()))
    return {
      weekStart: current,
      weeks: buildWeeks(),
      keyword: '',
      rows: [],
      total: 0,
      loading: false,
      confirming: false,
      confirmingKey: '',
      deleting: false,
      deletingKey: '',
      adding: false,
      exporting: false,
      manualOpen: false,
      manualSourceKey: '',
      manualConfirmed: false,
      manual: emptyManual(),
      remarkBaseline: new Map(),
      remarkSaves: new Map(),
      remarkSaveFailed: new Set(),
      selectedKeys: [],
      listQuery: { sort_field: '', sort_dir: '', page: 1, limit: 20 },
      tableHeight: undefined,
    }
  },
  computed: {
    canEdit() {
      const user = this.userStore.userInfo
      return hasAccessCode(user, 'serum.page.detail') && (
        hasAccessCode(user, 'serum.lnp_handoff.edit')
        || hasAccessCode(user, 'serum.project.edit')
        || hasAccessCode(user, 'serum.project.edit_all')
      )
    },
    headerMenuColumns() {
      return HEADER_COLUMNS
    },
    hasHandoffFilters() {
      return Boolean(String(this.keyword || '').trim() || this.headerFilterCount || this.listQuery?.sort_field)
    },
    displayRows() {
      const filters = this.headerFilters || {}
      const term = String(this.keyword || '').trim().toLowerCase()
      const list = this.rows.filter((row) => {
        if (!rowMatchesFilters(row, filters)) return false
        if (!term) return true
        return ['project_code', 'target_name', 'species', 'owner_name', 'cage_position', 'rna_kind', 'segment_choice']
          .some((key) => cellText(row, key).toLowerCase().includes(term))
      })
      const field = this.listQuery?.sort_field
      if (!field || !HEADER_COLUMNS[field]) return list
      const dir = this.listQuery.sort_dir === 'desc' ? -1 : 1
      return list.slice().sort((a, b) => {
        const left = cellText(a, field)
        const right = cellText(b, field)
        if (left === right) return 0
        if (left === '') return 1
        if (right === '') return -1
        return left.localeCompare(right, 'zh', { numeric: true }) * dir
      })
    },
    // 只分页渲染，勾选和批量操作仍以整份筛选结果为准。
    pageRows() {
      const { page, limit } = this.listQuery
      return this.displayRows.slice((page - 1) * limit, page * limit)
    },
    hasManualRows() {
      return this.displayRows.some((row) => row.manual && row.source_key)
    },
    selectedCount() {
      const picked = new Set(this.selectedKeys)
      return this.selectableRows.filter((row) => picked.has(row.source_key)).length
    },
    confirmableRows() {
      if (!this.canEdit) return []
      return this.displayRows.filter((row) => row.can_confirm && row.source_key)
    },
    selectableRows() {
      return this.displayRows.filter((row) => row.source_key)
    },
    visibleSelectedCount() {
      const picked = new Set(this.selectedKeys)
      return this.confirmableRows.filter((row) => picked.has(row.source_key)).length
    },
    allRowsChecked() {
      const picked = new Set(this.selectedKeys)
      return this.selectableRows.length > 0 && this.selectableRows.every((row) => picked.has(row.source_key))
    },
    someRowsChecked() {
      if (this.allRowsChecked) return false
      const picked = new Set(this.selectedKeys)
      return this.selectableRows.some((row) => picked.has(row.source_key))
    },
    countLabel() {
      if (this.headerFilterCount || String(this.keyword || '').trim()) return `筛出 ${this.displayRows.length} 条`
      return `共 ${this.total} 条`
    },
    tableEmptyText() {
      if (this.rows.length && !this.displayRows.length) return '没有符合筛选的行'
      return '这一周没有 LNP 免疫'
    },
  },
  watch: {
    'listQuery.page'() {
      this.$nextTick(() => this.$refs.handoffTable?.setScrollTop(0))
    },
    rows() {
      const lastPage = Math.max(1, Math.ceil(this.displayRows.length / this.listQuery.limit))
      if (this.listQuery.page > lastPage) this.listQuery.page = lastPage
      this.pruneSelection()
    },
  },
  created() {
    this.getList()
  },
  mounted() {
    this.bindTableHeight()
  },
  activated() {
    this.$nextTick(() => this.syncTableHeight())
  },
  beforeUnmount() {
    this._tableHeightObserver?.disconnect()
    this._tableHeightObserver = null
  },
  methods: {
    bindTableHeight() {
      this.syncTableHeight()
      const body = this.$refs.listTableBody
      if (typeof ResizeObserver === 'undefined' || !(body instanceof HTMLElement)) return
      this._tableHeightObserver = new ResizeObserver(() => {
        this.syncTableHeight()
      })
      this._tableHeightObserver.observe(body)
    },
    syncTableHeight() {
      const body = this.$refs.listTableBody
      if (!(body instanceof HTMLElement)) return
      const height = Math.floor(body.clientHeight)
      if (height > 0 && height !== this.tableHeight) this.tableHeight = height
    },
    resetHandoffFilters() {
      this.keyword = ''
      this.closeHeaderMenu()
      this.clearHeaderFilters()
      this.listQuery.sort_field = ''
      this.listQuery.sort_dir = ''
      this.listQuery.page = 1
      this.persistListFilters?.()
    },
    weekLabel,
    handoffRowClassName({ row }) {
      return row?.deleted ? 'is-deleted-row' : ''
    },
    listFilterExtras() {
      return { weekStart: this.weekStart }
    },
    restoreListFilterExtras(state) {
      const week = mondayKey(state?.weekStart)
      if (!week) return
      this.weekStart = week
      if (!this.weeks.some((item) => item.start === week)) {
        this.weeks = [...this.weeks, { start: week, label: weekLabel(week) }]
          .sort((a, b) => a.start.localeCompare(b.start))
      }
    },
    buildQuery() {
      return { week_start: this.weekStart }
    },
    fetchHeaderValues(query) {
      const field = query?.field
      const filters = { ...(this.headerFilters || {}) }
      if (field) delete filters[field]
      const counts = new Map()
      for (const row of this.rows) {
        if (!rowMatchesFilters(row, filters)) continue
        const value = cellText(row, field)
        counts.set(value, (counts.get(value) || 0) + 1)
      }
      if (!counts.has('')) counts.set('', 0)
      const items = [...counts.entries()].map(([value, count]) => ({ value, count }))
      items.sort((a, b) => {
        if (a.value === b.value) return 0
        if (a.value === '') return -1
        if (b.value === '') return 1
        return String(a.value).localeCompare(String(b.value), 'zh', { numeric: true })
      })
      return { items, truncated: false }
    },
    reloadAfterHeaderChange() {
      this.listQuery.page = 1
      this.closeHeaderMenu()
    },
    handleSizeChange(limit) {
      this.listQuery.limit = limit
      this.listQuery.page = 1
    },
    onWeekChange() {
      this.listQuery.page = 1
      this.clearHeaderFilters()
      this.listQuery.sort_field = ''
      this.listQuery.sort_dir = ''
      this.selectedKeys = []
      this.rows = []
      this.total = 0
      this.getList()
    },
    pruneSelection() {
      const allowed = new Set(
        this.rows.filter((row) => row.source_key).map((row) => row.source_key),
      )
      const next = this.selectedKeys.filter((key) => allowed.has(key))
      if (next.length !== this.selectedKeys.length) this.selectedKeys = next
    },
    toggleRow(row, checked) {
      if (!row?.source_key || this.confirming) return
      if (checked) {
        if (!this.selectedKeys.includes(row.source_key)) {
          this.selectedKeys = [...this.selectedKeys, row.source_key]
        }
        return
      }
      this.selectedKeys = this.selectedKeys.filter((key) => key !== row.source_key)
    },
    toggleAllRows(checked) {
      if (this.confirming) return
      const keys = this.selectableRows.map((row) => row.source_key)
      if (!checked) {
        const drop = new Set(keys)
        this.selectedKeys = this.selectedKeys.filter((key) => !drop.has(key))
        return
      }
      this.selectedKeys = [...new Set([...this.selectedKeys, ...keys])]
    },
    getList() {
      const asked = mondayKey(this.weekStart) || isoDate(mondayOf(new Date()))
      this.weekStart = asked
      return this.loadLatestList(
        () => fetchSerumLnpHandoff({ week_start: asked }),
        (data) => {
          this.rows = data?.items || []
          this.total = data?.total || 0
          this.remarkSaveFailed = new Set()
          this.remarkBaseline = new Map(
            this.rows.filter((row) => row?.source_key).map((row) => [row.source_key, row.remark ?? '']),
          )
          this.markListFetched()
        },
        '列表加载失败',
      )
    },
    async suggestTargets(query, callback) {
      try {
        const items = await fetchSerumRecordedTargets(String(query || ''))
        const seen = new Set()
        const options = []
        for (const item of items || []) {
          const value = String(typeof item === 'string' ? item : (item?.value || item?.label || '')).trim()
          if (!value || seen.has(value)) continue
          seen.add(value)
          options.push({ value })
        }
        callback(options)
      } catch {
        callback([])
      }
    },
    openProject(row) {
      if (row?.project_id == null || row.project_id === '') return
      this.$router.push({ path: '/serum/detail', query: { id: row.project_id } })
    },
    canEditRemark(row) {
      return Boolean(this.canEdit && row?.source_key && !row.confirmed && !row.deleted && !this.confirming && !this.adding && !this.deleting)
    },
    remarkMaps() {
      if (!(this.remarkBaseline instanceof Map)) this.remarkBaseline = new Map()
      if (!(this.remarkSaves instanceof Map)) this.remarkSaves = new Map()
      if (!(this.remarkSaveFailed instanceof Set)) this.remarkSaveFailed = new Set()
    },
    async saveHandoffRemark(row, value) {
      if (!this.canEditRemark(row)) return false
      this.remarkMaps()
      if (this.remarkSaves.has(row.source_key)) {
        const prior = await this.remarkSaves.get(row.source_key)
        if (prior === false) return false
      }
      const next = value !== undefined ? value : (row.remark ?? '')
      const expected = this.remarkBaseline.get(row.source_key) ?? ''
      if (String(next ?? '') === String(expected ?? '')) return true
      const job = (async () => {
        try {
          const saved = await saveSerumLnpHandoffRemark({
            source_key: row.source_key,
            week_start: this.weekStart,
            remark: next === '' ? null : next,
          })
          const remark = saved?.remark ?? null
          row.remark = remark
          this.remarkBaseline.set(row.source_key, remark ?? '')
          this.remarkSaveFailed.delete(row.source_key)
          return true
        } catch (error) {
          row.remark = this.remarkBaseline.get(row.source_key) || null
          this.remarkSaveFailed.add(row.source_key)
          notifyApiError(error, { messages: { default: '保存备注失败' } })
          return false
        }
      })()
      this.remarkSaves.set(row.source_key, job)
      try {
        return await job
      } finally {
        if (this.remarkSaves.get(row.source_key) === job) this.remarkSaves.delete(row.source_key)
      }
    },
    async flushRemarks() {
      this.remarkMaps()
      if (this.detailSession && !this.detailSession.canLeave()) return false
      const active = typeof document !== 'undefined' ? document.activeElement : null
      if (active && typeof active.blur === 'function') active.blur()
      if (typeof this.$nextTick === 'function') await this.$nextTick()
      const pending = [...this.remarkSaves.values()]
      if (!pending.length) return true
      const results = await Promise.all(pending)
      return results.every((ok) => ok !== false)
    },
    openManual() {
      if (!this.canEdit || this.adding || this.confirming) return
      this.manualSourceKey = ''
      this.manualConfirmed = false
      this.manual = emptyManual()
      this.manualOpen = true
    },
    onManualRow(row) {
      if (!this.canEdit || this.adding || this.confirming || this.deleting || !row?.manual || !row.source_key || row.deleted) return
      this.manualSourceKey = row.source_key
      this.manualConfirmed = Boolean(row.confirmed)
      this.manual = manualFromRow(row)
      this.manualOpen = true
    },
    async addManual() {
      if (!this.canEdit || this.adding || this.confirming) return
      const projectCode = String(this.manual.project_code || '').trim()
      if (!projectCode) {
        ElMessage.warning('先填项目号')
        return
      }
      const editing = Boolean(this.manualSourceKey)
      this.adding = true
      try {
        const payload = {
          week_start: this.weekStart,
          ...this.manual,
          project_code: projectCode,
        }
        if (editing) payload.source_key = this.manualSourceKey
        if (this.manualConfirmed) delete payload.remark
        await addSerumLnpHandoff(payload)
        this.manualSourceKey = ''
        this.manual = emptyManual()
        this.manualOpen = false
        ElMessage.success(editing ? '已改' : '已加入，确认后才进每周需求')
        await this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: editing ? '修改失败' : '加入失败' } })
      } finally {
        this.adding = false
      }
    },
    async exportVisible() {
      const picked = new Set(this.selectedKeys)
      const sourceKeys = this.displayRows
        .filter((row) => row.source_key && picked.has(row.source_key) && !row.deleted)
        .map((row) => row.source_key)
      if (!sourceKeys.length) {
        ElMessage.warning(this.displayRows.some((row) => row.source_key) ? '先勾选要导出的行' : '没有可导出的行')
        return
      }
      if (this.exporting) return
      this.exporting = true
      try {
        await downloadListExcel(
          () => exportSerumLnpHandoff({
            week_start: this.weekStart,
            source_keys: sourceKeys,
          }),
          `免疫LNP下单中转_${excelTimestamp()}.xlsx`,
        )
      } catch (error) {
        notifyApiError(error, { messages: { default: '导出失败' } })
      } finally {
        this.exporting = false
      }
    },
    confirmRow(row) {
      return this.confirmRows([row])
    },
    confirmSelected() {
      const picked = new Set(this.selectedKeys)
      return this.confirmRows(this.confirmableRows.filter((row) => picked.has(row.source_key)))
    },
    async confirmRows(list) {
      if (!this.canEdit || this.adding || this.deleting) return
      const targets = (list || []).filter((row) => row && row.can_confirm && row.source_key)
      if (!targets.length || this.confirming) return
      this.remarkMaps()
      if (!(await this.flushRemarks()) || targets.some((row) => this.remarkSaveFailed.has(row.source_key))) {
        ElMessage.warning('备注还没保存好，先保存备注再确认')
        return
      }
      for (const row of targets) {
        if (!(await this.saveHandoffRemark(row))) {
          ElMessage.warning('备注还没保存好，先保存备注再确认')
          return
        }
      }
      const week = this.weekStart
      this.confirming = true
      this.confirmingKey = targets.length === 1 ? targets[0].source_key : ''
      const failed = []
      try {
        if (targets.some((row) => row.type_mismatch)) {
          try {
            await ElMessageBox.confirm(`所选记录中存在 mRNA 类型不一致的项目，继续确认 ${targets.length} 条记录？`, 'mRNA类型', {
              type: 'warning', confirmButtonText: '继续确认', cancelButtonText: '取消',
            })
          } catch {
            return
          }
        }
        for (const row of targets) {
          try {
            await confirmSerumLnpHandoff({
              source_key: row.source_key,
              week_start: week,
            })
          } catch (error) {
            const detail = resolveUserMessage(error, { fallback: '确认失败' }).message
            failed.push(`${rowTag(row)}：${detail}`)
          }
        }
        await this.getList()
      } finally {
        this.confirming = false
        this.confirmingKey = ''
      }
      if (failed.length) {
        const head = failed.length === 1 ? '这一条没确认成' : '这几条没确认成'
        ElMessage({
          type: 'error',
          showClose: true,
          duration: 8000,
          message: `${head}：${failed.join('；')}`,
        })
        return
      }
      ElMessage.success(targets.length > 1 ? `已确认 ${targets.length} 条` : '已确认')
    },
    deleteRow(row) {
      return this.markHandoffRow(row, 'delete')
    },
    restoreRow(row) {
      return this.markHandoffRow(row, 'restore')
    },
    async markHandoffRow(row, action) {
      if (!this.canEdit || this.adding || this.confirming || this.deleting || !row?.source_key) return
      if (action === 'delete' && !row.can_delete) return
      if (action === 'restore' && !row.can_restore) return
      this.deleting = true
      this.deletingKey = row.source_key
      try {
        const payload = { source_key: row.source_key, week_start: this.weekStart }
        if (action === 'restore') await restoreSerumLnpHandoff(payload)
        else await deleteSerumLnpHandoff(payload)
        await this.getList()
        ElMessage.success(action === 'restore' ? '已恢复' : '已删除')
      } catch (error) {
        notifyApiError(error, { messages: { default: action === 'restore' ? '恢复失败' : '删除失败' } })
      } finally {
        this.deleting = false
        this.deletingKey = ''
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.lnp-handoff-page {
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  height: var(--vben-content-height, calc(100dvh - var(--vben-header-height, 90px)));
  min-height: 0;
  overflow: hidden;
}

.lnp-handoff-page > .page-header-band,
.lnp-handoff-page > .filter-strip {
  flex: none;
}

.handoff-table-card {
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.handoff-table-card :deep(.el-card__body) {
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.handoff-table-body {
  flex: 1 1 0;
  min-height: 0;
  overflow: hidden;
}

.handoff-table-card :deep(.action-column-cell .cell),
.handoff-table-card :deep(.delete-column-cell .cell) {
  padding: 0 6px;
  white-space: nowrap;
}

.handoff-table-card :deep(.el-table__body tr.is-deleted-row > td.el-table__cell),
.handoff-table-card :deep(.el-table--striped .el-table__body tr.is-deleted-row.el-table__row--striped > td.el-table__cell),
.handoff-table-card :deep(.el-table__body tr.is-deleted-row:hover > td.el-table__cell),
.handoff-table-card :deep(.el-table__body tr.is-deleted-row.hover-row > td.el-table__cell) {
  background-color: var(--el-fill-color);
  color: var(--el-text-color-secondary);
}

.handoff-table-card :deep(.el-table__body tr.is-deleted-row > td.el-table__cell:not(.action-column-cell):not(.delete-column-cell) .cell) {
  text-decoration: line-through;
}

.list-table-action-btn + .done-text {
  margin-left: 6px;
}

.list-filter-actions {
  flex-wrap: wrap;
  margin-left: auto;
}

.selection-summary {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.week-pick {
  width: 148px;
}

.handoff-keyword {
  width: 224px;
}

.type-mismatch {
  margin-left: 4px;
  color: var(--el-color-danger-dark-2);
  font-size: 12px;
}

.manual-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr));
  gap: 12px 16px;
  max-height: 60vh;
  overflow: auto;
}

.manual-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  color: var(--el-text-color-regular);
  font-size: 14px;
}

.manual-field-wide {
  grid-column: 1 / -1;
}

.manual-field :deep(.el-select),
.manual-field :deep(.el-autocomplete),
.manual-field :deep(.el-input),
.manual-field :deep(.el-textarea),
.manual-field :deep(.el-date-editor) {
  width: 100%;
}

.done-text {
  align-self: center;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

</style>
