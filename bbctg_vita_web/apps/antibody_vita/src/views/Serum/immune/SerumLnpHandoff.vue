<template>
  <div class="lnp-handoff-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">免疫LNP下单中转</h1>
        <p class="page-subtitle">正在看 {{ weekLabel(weekStart) }}。方案里有实际日期的常规 LNP 列在下面。冲击免不再自动进来，在这页手填。确认后才出现在每周需求推送。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">{{ countLabel }}</span>
      </div>
    </div>

    <div class="filter-strip">
      <ElSelect v-model="weekStart" class="week-pick" placeholder="周" @change="onWeekChange">
        <ElOption v-for="item in weeks" :key="item.start" :label="item.label" :value="item.start" />
      </ElSelect>
      <ElButton plain @click="openManual">加入</ElButton>
      <ElButton
        plain
        type="primary"
        :disabled="confirming || !visibleSelectedCount"
        :loading="confirming && !confirmingKey"
        @click="confirmSelected"
      >
        确认所选
      </ElButton>
      <ElButton plain :loading="exporting" @click="exportVisible">导出</ElButton>
      <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
    </div>

    <ElCard shadow="never" class="list-table-card handoff-table-card">
      <div ref="listTableBody" class="handoff-table-body">
      <ElTable
        v-loading="loading"
        :data="displayRows"
        :height="tableHeight"
        size="large"
        border
        stripe
        class="list-data-table"
        :empty-text="tableEmptyText"
        :header-cell-class-name="headerCellClassName"
        :row-class-name="manualRowClass"
        @header-click="onTableHeaderClick"
        @row-click="onManualRow"
      >
        <ElTableColumn width="46" align="center">
          <template #header>
            <ElCheckbox
              v-if="selectableRows.length"
              :model-value="allRowsChecked"
              :indeterminate="someRowsChecked"
              @change="toggleAllRows"
              @click.stop
            />
          </template>
          <template #default="{ row }">
            <ElCheckbox
              v-if="row.source_key"
              :model-value="selectedKeys.includes(row.source_key)"
              @change="(checked) => toggleRow(row, checked)"
              @click.stop
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="order_kind" prop="order_kind" label="类型" width="88">
          <template #header>
            <WorkbenchHeaderLabel label="类型" v-bind="headerMenuStates.order_kind" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="project_code" label="项目号" min-width="120" show-overflow-tooltip>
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
        <ElTableColumn column-key="single_amount" prop="single_amount" label="免疫总量" min-width="110">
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
        <ElTableColumn column-key="mouse_count" prop="mouse_count" label="免疫只数" width="110">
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
        <ElTableColumn column-key="rna_kind" prop="rna_kind" label="RNA种类" min-width="120" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="RNA种类" v-bind="headerMenuStates.rna_kind" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="segment_choice" prop="segment_choice" label="区段选择" min-width="120" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="区段选择" v-bind="headerMenuStates.segment_choice" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="96" align="center">
          <template #default="{ row }">
            <ElButton
              v-if="row.can_confirm"
              size="small"
              plain
              :loading="confirmingKey === row.source_key"
              :disabled="confirming && confirmingKey !== row.source_key"
              @click.stop="confirmRow(row)"
            >
              确认
            </ElButton>
            <span v-else-if="row.confirmed" class="done-text">已确认</span>
          </template>
        </ElTableColumn>
      </ElTable>
      </div>
    </ElCard>

    <ElDialog
      v-model="manualOpen"
      :title="manualSourceKey ? '修改项目' : '加入项目'"
      width="480px"
      append-to-body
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
          <span>项目号</span>
          <ElInput v-model="manual.project_code" maxlength="64" clearable placeholder="项目号" />
        </label>
        <label class="manual-field">
          <span>靶点</span>
          <ElInput v-model="manual.target_name" maxlength="128" clearable placeholder="靶点" />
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
          <ElInput v-model="manual.rna_kind" maxlength="64" clearable placeholder="RNA种类" />
        </label>
        <label class="manual-field">
          <span>区段选择</span>
          <ElInput v-model="manual.segment_choice" maxlength="64" clearable placeholder="区段选择" />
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
import {
  ElButton,
  ElCard,
  ElCheckbox,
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
import { addSerumLnpHandoff, confirmSerumLnpHandoff, exportSerumLnpHandoff, fetchSerumLnpHandoff } from '#/api/serumLnpHandoff'
import { downloadListExcel, excelTimestamp } from '#/utils/downloadExcel'
import { listPageMixin } from '#/utils/listPage'
import {
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
  WorkbenchHeaderMenu,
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

function isoDate(day) {
  const month = String(day.getMonth() + 1).padStart(2, '0')
  const date = String(day.getDate()).padStart(2, '0')
  return `${day.getFullYear()}-${month}-${date}`
}

function mondayOf(day) {
  const date = new Date(day.getFullYear(), day.getMonth(), day.getDate())
  const dow = date.getDay()
  const delta = dow === 0 ? -6 : 1 - dow
  date.setDate(date.getDate() + delta)
  return date
}

function mondayKey(iso) {
  const [year, month, day] = String(iso || '').slice(0, 10).split('-').map(Number)
  if (!year || !month || !day) return ''
  const date = new Date(year, month - 1, day)
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) return ''
  return isoDate(mondayOf(date))
}

function weekLabel(iso) {
  if (!iso) return ''
  const [year, month, day] = String(iso).slice(0, 10).split('-').map(Number)
  if (!year || !month || !day) return String(iso)
  const start = new Date(year, month - 1, day)
  const end = new Date(year, month - 1, day + 6)
  return `${start.getMonth() + 1}.${start.getDate()}-${end.getMonth() + 1}.${end.getDate()}`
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
    ElButton,
    ElCard,
    ElCheckbox,
    ElDialog,
    ElInput,
    ElOption,
    ElSelect,
    ElTable,
    ElTableColumn,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
  },
  data() {
    const current = isoDate(mondayOf(new Date()))
    return {
      weekStart: current,
      weeks: buildWeeks(),
      rows: [],
      total: 0,
      loading: false,
      confirming: false,
      confirmingKey: '',
      adding: false,
      exporting: false,
      manualOpen: false,
      manualSourceKey: '',
      manual: emptyManual(),
      selectedKeys: [],
      listQuery: { sort_field: '', sort_dir: '', page: 1 },
      tableHeight: undefined,
    }
  },
  computed: {
    headerMenuColumns() {
      return HEADER_COLUMNS
    },
    displayRows() {
      const filters = this.headerFilters || {}
      const list = this.rows.filter((row) => rowMatchesFilters(row, filters))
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
    confirmableRows() {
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
      if (!this.total) return '这一周没有'
      if (this.headerFilterCount) return `筛出 ${this.displayRows.length} 条`
      return `共 ${this.total} 条`
    },
    tableEmptyText() {
      if (this.rows.length && !this.displayRows.length) return '没有符合筛选的行'
      return '这一周没有 LNP 免疫'
    },
  },
  watch: {
    rows() {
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
    weekLabel,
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
      this.closeHeaderMenu()
    },
    onWeekChange() {
      this.clearHeaderFilters()
      this.listQuery.sort_field = ''
      this.listQuery.sort_dir = ''
      this.selectedKeys = []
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
    async getList() {
      const asked = mondayKey(this.weekStart) || isoDate(mondayOf(new Date()))
      this.weekStart = asked
      this.loading = true
      try {
        const data = await fetchSerumLnpHandoff({ week_start: asked })
        this.rows = data?.items || []
        this.total = data?.total || 0
        const echoed = mondayKey(data?.week_start)
        if (echoed && echoed === asked) this.weekStart = echoed
      } catch (error) {
        notifyApiError(error, { messages: { default: '列表加载失败' } })
      } finally {
        this.loading = false
      }
    },
    openProject(row) {
      if (row?.project_id == null || row.project_id === '') return
      this.$router.push({ path: '/serum/detail', query: { id: row.project_id } })
    },
    manualRowClass({ row }) {
      return row?.manual ? 'is-manual-row' : ''
    },
    openManual() {
      this.manualSourceKey = ''
      this.manual = emptyManual()
      this.manualOpen = true
    },
    onManualRow(row, _column, event) {
      if (!row?.manual || !row.source_key) return
      const target = event?.target
      if (target && typeof target.closest === 'function' && target.closest('button, a, .el-checkbox')) return
      this.manualSourceKey = row.source_key
      this.manual = manualFromRow(row)
      this.manualOpen = true
    },
    async addManual() {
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
        .map((row) => row.source_key)
        .filter((key) => key && picked.has(key))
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
      const targets = (list || []).filter((row) => row && row.can_confirm && row.source_key)
      if (!targets.length || this.confirming) return
      this.confirming = true
      this.confirmingKey = targets.length === 1 ? targets[0].source_key : ''
      const failed = []
      if (targets.some((row) => row.type_mismatch)) {
        try {
          await ElMessageBox.alert('不一致', 'mRNA类型', { confirmButtonText: '继续确认' })
        } catch {
          // 关掉提示也继续确认，不拦保存
        }
      }
      try {
        for (const row of targets) {
          try {
            await confirmSerumLnpHandoff({
              source_key: row.source_key,
              week_start: this.weekStart,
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

.header-actions,
.filter-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.filter-strip {
  margin-bottom: 12px;
}

.week-pick {
  width: 148px;
}

.manual-fields {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 60vh;
  overflow: auto;
}

:deep(.is-manual-row) {
  cursor: pointer;
}

.manual-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  color: var(--el-text-color-regular);
  font-size: 13px;
}

.manual-field :deep(.el-select),
.manual-field :deep(.el-input) {
  width: 100%;
}

.done-text {
  color: var(--el-text-color-secondary);
}
</style>
