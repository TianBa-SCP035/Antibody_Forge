<template>
  <div class="ngs-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <AdvancedOpsBar v-model="showAdvancedOps">
      <template v-if="showAdvancedOps">
        <ListFilterSelect v-model="listQuery.sample_library" clearable v-bind="headerTop('sample_library', '样品库')" @change="handleFilter">
          <el-option v-for="item in optionLists.sample_library" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
        <el-date-picker
          v-model="sequencingRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          v-bind="headerTop('sequencing_date', '上机日起', 'startPlaceholder')"
          end-placeholder="上机日止"
          @change="handleFilter"
        />
        <ListFilterSelect v-model="listQuery.project_level" clearable v-bind="headerTop('project_level', '项目级别')" @change="handleFilter">
          <el-option v-for="item in optionLists.project_level" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
        <ListFilterSelect v-model="listQuery.mouse_strain" clearable v-bind="headerTop('mouse_strain', '小鼠品系')" @change="handleFilter">
          <el-option v-for="item in optionLists.mouse_strain" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
        <UserSelect v-model="listQuery.pm" multi-gesture :options="optionLists.pm" v-bind="headerTop('pm', 'PM')" clearable @change="handleFilter" />
        <el-input
          v-model="listQuery.source_library_order_id"
          clearable
          v-bind="headerTop('source_library_order_id', '来源文库工单')"
          @keyup.enter="handleFilter"
          @clear="handleFilter"
        />
        <el-input
          v-model="listQuery.ngs_run_id"
          clearable
          v-bind="headerTop('ngs_run_id', '测序单号')"
          @keyup.enter="handleFilter"
          @clear="handleFilter"
        />
        <el-input v-model="listQuery.remark" clearable v-bind="headerTop('remark', '备注')" @keyup.enter="handleFilter" @clear="handleFilter" />
      </template>
      <template #actions>
        <el-button v-if="!isExcelMode" @click="openColumnPicker">显示字段</el-button>
        <el-button type="warning" :icon="Download" @click="handleListExport">列表导出</el-button>
      </template>
    </AdvancedOpsBar>

    <WorkbenchPageHeader title="NGS测序" subtitle="按样品库查看测序单，点击卡片筛选，再次点击取消。" :total="total">
      <el-button v-if="canEdit" type="primary" :icon="Plus" @click="handleCreate">新建</el-button>
    </WorkbenchPageHeader>
    <WorkbenchStatusTiles single-row :items="libraryTiles" :stats="stats" :active="listQuery.sample_library" @select="selectLibrary" />

    <div class="filter-strip list-filter-controls">
      <el-input
        v-model="listQuery.library_code"
        class="filter-item filter-keyword"
        clearable
        v-bind="headerTop('library_code', '建库编号')"
        :prefix-icon="Search"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <WorkbenchTargetFilter
        v-model="listQuery.target_name"
        class="filter-item"
        v-bind="headerTop('target_name', '靶点')"
        :search="fetchNgsRecordedTargets"
        @change="handleFilter"
      />
      <ListFilterSelect v-model="listQuery.status" class="filter-item" clearable v-bind="headerTop('status', '状态')" @change="handleFilter">
        <el-option v-for="item in optionLists.status" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <el-input
        v-model="listQuery.synthesis_code"
        class="filter-item"
        clearable
        v-bind="headerTop('synthesis_code', '送合成转码')"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <el-input
        v-model="listQuery.instrument_no"
        class="filter-item"
        clearable
        v-bind="headerTop('instrument_no', '仪器号')"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <UserSelect
        v-model="listQuery.owner"
        class="filter-item"
        multi-gesture
        :options="optionLists.owner"
        v-bind="headerTop('owner', '负责人')"
        clearable
        @change="handleFilter"
      />
      <div class="filter-actions list-filter-actions">
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
        <button
          type="button"
          class="list-advanced-trigger"
          :class="{ 'is-active': showAdvancedOps || hasAdvancedFilters }"
          :title="hasAdvancedFilters ? '高级筛选已启用' : '高级操作'"
          @click="showAdvancedOps = !showAdvancedOps"
        >
          <el-icon><Tools /></el-icon>
        </button>
        <el-button
          class="list-filter-action-button"
          type="primary"
          :icon="Search"
          title="右键清空筛选"
          @click="handleFilter"
          @contextmenu.prevent="resetFilters"
        >查询</el-button>
        <el-button class="list-filter-action-button" :icon="Refresh" @click="resetFilters">重置</el-button>
        <WorkbenchViewToggle
          :model-value="viewMode"
          @toggle="toggleViewMode"
          @reset-columns="resetSheetColumnOrder"
        />
      </div>
    </div>

    <WorkbenchTableCard
      class="table-card"
      :query="listQuery"
      :total="total"
      :page-sizes="[20, 50, 100, 200, 500]"
      show-jumper
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <div ref="listTableBody" class="list-table-body">
        <WorkbenchDataTable
          v-if="viewMode === 'workbench'"
          ref="workbenchTable"
          v-loading="loading"
          :height="listTableHeight"
          :storage-key="viewPrefsStorageKey"
          :pin-first="pinFirstKey"
          :columns="workbenchColumns"
          :data="list"
          border
          stripe
          fit
          highlight-current-row
          size="large"
          class="list-data-table"
          style="width: 100%"
          row-key="id"
          :header-menu-states="headerMenuStates"
          @header-menu="openHeaderMenu"
          @row-click="onWorkbenchRowClick"
          @row-contextmenu="onWorkbenchRowContextMenu"
        >
          <template #status="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :options="editableStatuses(row)"
              :type="statusTone(row.status)"
              :editable="canEditField(row, 'status')"
              @change="(value) => persistRowValue(row, 'status', value)"
            />
          </template>
          <template #sequencing_date="{ row }">
            <WorkbenchInlineDatePicker
              v-model="row.sequencing_date"
              class="inline-date"
              :disabled="!canEditField(row, 'sequencing_date')"
              @change="persistRow(row, 'sequencing_date')"
            />
          </template>
          <template #sequencing_date_dup="{ row }">
            <WorkbenchInlineDatePicker
              v-model="row.sequencing_date"
              class="inline-date"
              :disabled="!canEditField(row, 'sequencing_date')"
              @change="persistRow(row, 'sequencing_date')"
            />
          </template>
          <template #actions="{ row }">
            <NgsRowActions v-if="canEdit" :row="row" :can-edit="canEdit" @handoff="handleHandoff" @delete="handleDelete" />
            <el-button v-else class="list-table-action-btn" type="primary" plain @click.stop="openDrawer(row)">详情</el-button>
          </template>
        </WorkbenchDataTable>

        <WorkbenchSheet v-else :actions-width="canEdit ? 248 : 88">
          <template #actions="{ row }">
            <div class="sheet-actions" @mousedown.stop @click.stop>
              <el-button class="list-table-action-btn" type="primary" plain @click="openSheetDetail(row)">详情</el-button>
              <NgsRowActions v-if="canEdit" :row="row" :can-edit="canEdit" @handoff="handleHandoff" @delete="handleDelete" />
            </div>
          </template>
        </WorkbenchSheet>
      </div>

    </WorkbenchTableCard>

    <WorkbenchDrawer
      v-model="drawerVisible"
      compact-detail
      size="min(560px, 100%)"
      label-width="92px"
      title-mark
      :title="drawerTitle"
      :row="editingRow"
      :sections="editorSections"
      :disabled="!canEdit"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      @shift="shiftEditor"
    >
      <template #meta>
        <div v-if="drawerHeaderFacts.length" class="drawer-header-facts">
          <span v-for="fact in drawerHeaderFacts" :key="fact.key" :class="{ 'is-type': fact.key === 'library' }">
            {{ fact.text }}
          </span>
        </div>
      </template>
      <template #actions>
        <NgsRowActions v-if="canEdit" :row="editingRow" :can-edit="canEdit" @handoff="handleHandoff" @delete="handleDelete" />
      </template>
      <template #field="{ field }">
        <WorkbenchDrawerField v-bind="drawerFieldBind(field)" />
      </template>
    </WorkbenchDrawer>

    <el-dialog v-model="createVisible" title="新建测序单" width="min(420px, 94vw)" append-to-body>
      <ListFilterSelect v-model="createLibrary" placeholder="样品库" style="width: 100%">
        <el-option v-for="item in optionLists.sample_library" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :disabled="!createLibrary" :loading="creating" @click="confirmCreate">创建</el-button>
      </template>
    </el-dialog>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
  </div>
</template>

<script>
import { Download, Plus, Refresh, Search, Tools } from '@element-plus/icons-vue'
import {
  ElButton,
  ElDatePicker,
  ElDialog,
  ElIcon,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
} from 'element-plus'
import { useUserStore } from '@vben/stores'

import {
  batchSaveNgsRuns,
  deleteNgsRun,
  exportNgsList,
  fetchNgsColumnValues,
  fetchNgsList,
  fetchNgsOptions,
  fetchNgsRecordedTargets,
  handoffNgsToSynthesis,
  NGS_EDIT,
  saveNgsRun,
} from '#/api/discoveryNgs'
import { notifyApiError } from '#/api/errors'
import AdvancedOpsBar from '#/components/AdvancedOpsBar.vue'
import ListFilterSelect from '#/components/ListFilterSelect.vue'
import UserSelect from '#/components/UserSelect.vue'
import {
  fieldOptionLists,
  uniqueTargetCodes,
  WorkbenchDataTable,
  WorkbenchDrawer,
  WorkbenchDrawerField,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderMenu,
  WorkbenchInlineDatePicker,
  WorkbenchSheet,
  WorkbenchStatusEditor,
  WorkbenchPageHeader,
  WorkbenchStatusTiles,
  WorkbenchTableCard,
  WorkbenchTargetFilter,
  WorkbenchViewToggle,
  workbenchCrudMixin,
  workbenchDrawerMixin,
  workbenchExcelMixin,
  workbenchHeaderMenuMixin,
  workbenchTargetMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { applyOptionLists } from '#/utils/optionLists'
import { uniqueNames } from '#/utils/userOptions'
import NgsRowActions from './NgsRowActions.vue'
import {
  aliasKeysOf,
  ALL_SHEET_COLUMNS,
  SHEET_COLUMN_ORDER,
  SHEET_PASTE_ALIASES,
  editableStatuses,
  EDITOR_SECTIONS,
  FIELDS,
  HANDOFF_LOCKED_KEYS,
  HEADER_MENU_COLUMNS,
  NGS_VIEW_PREFS_KEY,
  realFieldKey,
  SAMPLE_LIBRARIES,
  sheetColumnOrderForLibrary,
  sheetColumnsForLibrary,
  statusTone,
  syncAliasFields,
  workbenchColumnsForLibrary,
} from './ngsColumns'

function emptyQuery() {
  return {
    page: 1,
    limit: 20,
    ngs_run_id: '',
    sample_library: '',
    library_code: '',
    synthesis_code: '',
    source_library_order_id: '',
    project_code: '',
    project_level: '',
    target_name: '',
    study_type: '',
    status: '',
    pm: '',
    owner: '',
    mouse_strain: '',
    instrument_no: '',
    remark: '',
    sequencing_date_start: '',
    sequencing_date_end: '',
    sort_field: '',
    sort_dir: '',
  }
}

const LIBRARY_TONES = ['stat-blue', 'stat-teal', 'stat-orange', 'stat-purple', 'stat-green', 'stat-slate', 'stat-gray', 'stat-blue']
const READONLY_KEYS = new Set([
  'ngs_run_id',
  'source_library_order_id',
  'synthesis_order_id',
  'group_name',
  'harvest_date',
  'fridge_location',
  'row_uid',
])
const PEOPLE_FIELDS = ['pm', 'owner']
const OPTION_SOURCES = {
  sample_libraries: 'sample_library',
  project_levels: 'project_level',
  statuses: 'status',
  mouse_strains: 'mouse_strain',
}
const ADVANCED_FILTER_KEYS = [
  'project_level',
  'mouse_strain',
  'pm',
  'source_library_order_id',
  'ngs_run_id',
  'remark',
]

export default {
  name: 'NgsList',
  components: {
    AdvancedOpsBar,
    ElButton,
    ElDatePicker,
    ElDialog,
    ElIcon,
    ElInput,
    ElOption,
    ListFilterSelect,
    NgsRowActions,
    Tools,
    UserSelect,
    WorkbenchDataTable,
    WorkbenchDrawer,
    WorkbenchDrawerField,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderMenu,
    WorkbenchInlineDatePicker,
    WorkbenchSheet,
    WorkbenchStatusEditor,
    WorkbenchPageHeader,
    WorkbenchStatusTiles,
    WorkbenchTableCard,
    WorkbenchTargetFilter,
    WorkbenchViewToggle,
  },
  mixins: [
    workbenchExcelMixin,
    workbenchDrawerMixin,
    workbenchCrudMixin,
    workbenchTargetMixin,
    listPageMixin,
    workbenchHeaderMenuMixin,
    listTableLockMixin,
  ],
  listFilterKey: 'ngsList',
  workbenchFields: FIELDS,
  workbenchApi: {
    list: fetchNgsList,
    save: saveNgsRun,
    saveBatch: batchSaveNgsRuns,
    remove: deleteNgsRun,
    export: exportNgsList,
    exportName: 'NGS测序',
    columnValues: fetchNgsColumnValues,
    errors: { load: { default: '加载测序单失败' } },
  },
  workbenchSheet: { columns: ALL_SHEET_COLUMNS, order: SHEET_COLUMN_ORDER, aliases: SHEET_PASTE_ALIASES },
  setup() {
    return { Download, fetchNgsRecordedTargets, Plus, Refresh, Search }
  },
  data() {
    return {
      optionLists: { ...fieldOptionLists(FIELDS), pm: [], owner: [] },
      excelRowSelectKey: 'id',
      showAdvancedOps: false,
      loading: false,
      list: [],
      total: 0,
      stats: {},
      pendingBio: {},
      listQuery: emptyQuery(),
      headerMenuColumns: HEADER_MENU_COLUMNS,
      sequencingRange: [],
      createVisible: false,
      createLibrary: SAMPLE_LIBRARIES[0],
      creating: false,
      listLoaded: false,
      consumingFocus: false,
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, NGS_EDIT)
    },
    libraryTiles() {
      return SAMPLE_LIBRARIES.map((name, index) => ({
        status: name,
        tone: LIBRARY_TONES[index],
        hint: `待生信 ${this.pendingBio[name] || 0} 单`,
      }))
    },
    selectedLibrary() {
      const current = this.listQuery.sample_library
      if (Array.isArray(current)) return current.length === 1 ? current[0] : ''
      return SAMPLE_LIBRARIES.includes(current) ? current : ''
    },
    pinFirstKey() {
      return this.selectedLibrary ? 'target_name' : 'library_code'
    },
    viewPrefsStorageKey() {
      return this.selectedLibrary ? `${NGS_VIEW_PREFS_KEY}.${this.selectedLibrary}` : NGS_VIEW_PREFS_KEY
    },
    workbenchColumns() {
      return workbenchColumnsForLibrary(this.selectedLibrary).map((column) => (
        column.key === 'actions' ? { ...column, width: this.canEdit ? 184 : 88 } : column
      ))
    },
    editorSections() {
      return EDITOR_SECTIONS
    },
    hasAdvancedFilters() {
      return ADVANCED_FILTER_KEYS.some((key) => String(this.listQuery[key] || '').trim())
        || Boolean(this.sequencingRange?.length)
    },
    drawerTitle() {
      return this.editingRow?.ngs_run_id || '测序单'
    },
    drawerHeaderFacts() {
      const row = this.editingRow
      if (!row) return []
      const targetText = [row.target_name, uniqueTargetCodes(row.target_codes).join('、')].filter(Boolean).join(' · ')
      return [
        { key: 'library', text: row.sample_library },
        { key: 'target', text: targetText || '靶点待关联' },
        ...(row.synthesis_order_id ? [{ key: 'synthesis', text: `已交接 ${row.synthesis_order_id}` }] : []),
      ]
    },
  },
  watch: {
    selectedLibrary() {
      this.rebuildSheetColumns()
    },
    '$route.query.run'() {
      this.consumeFocusQuery()
    },
    sheetEditOriginal: {
      flush: 'sync',
      handler(edit) {
        if (edit) this.pauseSaveRefresh()
        else if (this.pendingSaveRefresh?.()) this.scheduleSaveRefresh()
      },
    },
  },
  created() {
    this.rebuildSheetColumns()
    this.loadOptionLists()
    this.initialLoad()
  },
  async activated() {
    if (!this.listLoaded) return
    if (!await this.consumeFocusQuery() && this.isListDataStale()) this.getList({ flushEditor: false })
  },
  methods: {
    editableStatuses,
    statusTone,
    fieldOptions(field, row) {
      if (field.key === 'status' && row) return editableStatuses(row)
      return workbenchExcelMixin.methods.fieldOptions.call(this, field)
    },
    workbenchField(key) {
      const real = realFieldKey(key)
      const field = FIELDS[real]
      return field ? { ...field, key } : undefined
    },
    sheetColumnStore() {
      return sheetColumnOrderForLibrary(this.selectedLibrary)
    },
    availableSheetColumns() {
      return sheetColumnsForLibrary(this.selectedLibrary)
    },
    rebuildSheetColumns() {
      const store = this.sheetColumnStore()
      const stored = store ? store.load() : this.sheetColumns
      const available = this.availableSheetColumns()
      const remaining = new Map(available.map((column) => [column.key, column]))
      const ordered = []
      stored.forEach((column) => {
        const hit = remaining.get(column.key)
        if (!hit) return
        ordered.push(hit)
        remaining.delete(column.key)
      })
      this.sheetColumns = [...ordered, ...remaining.values()]
      this.sheetColumnWidths = store?.loadWidths() || {}
    },
    drawerValueKeys(key) {
      if (key === 'target_name' || key === 'target_codes' || key === 'target') {
        return workbenchDrawerMixin.methods.drawerValueKeys.call(this, key)
      }
      return aliasKeysOf(key)
    },
    savedFieldKeys(fields) {
      const extra = fields.includes('sequencing_date') || fields.includes('sequencing_date_dup') ? ['status'] : []
      const targets = fields.some((key) => key === 'target_codes' || key === 'target_name')
        ? ['target_codes', 'target_name']
        : []
      const aliases = fields.flatMap((key) => aliasKeysOf(key))
      return new Set([...fields, ...extra, ...targets, ...aliases])
    },
    onListLoaded(data) {
      this.stats = data?.stats || {}
      this.pendingBio = data?.pending_bio || {}
      this.list.forEach((row) => syncAliasFields(row))
    },
    async initialLoad() {
      if (!await this.consumeFocusQuery()) await this.getList({ flushEditor: false })
      this.listLoaded = true
    },
    handoffLockReason(row, key) {
      if (!row?.synthesis_order_id || !HANDOFF_LOCKED_KEYS.includes(key)) return ''
      return `已交接到合成与验证 ${row.synthesis_order_id}，不能再改`
    },
    canEditField(row, key) {
      const real = realFieldKey(key)
      if (!this.canEdit || READONLY_KEYS.has(real) || READONLY_KEYS.has(key)) return false
      const locked = real === 'target' ? 'target_name' : real
      return !this.handoffLockReason(row, locked)
    },
    sheetCellLockReason(row, key) {
      if (!this.canEdit) return '你没有编辑权限'
      const real = realFieldKey(key)
      if (READONLY_KEYS.has(real) || READONLY_KEYS.has(key)) return this.sheetReadonlyLockReason(key) || '这一列只读'
      return this.handoffLockReason(row, real) || this.sheetReadonlyLockReason(key)
    },
    sheetReadonlyLockReason(key) {
      const real = realFieldKey(key)
      if (READONLY_KEYS.has(real) || READONLY_KEYS.has(key)) {
        return FIELDS[key]?.sheet?.lockHint || FIELDS[real]?.sheet?.lockHint || '这一列只读'
      }
      return workbenchExcelMixin.methods.sheetReadonlyLockReason?.call(this, key) || ''
    },
    drawerFieldValue(field, row) {
      if (field.key === 'source_library_order_id') return row?.source_library_order_id || '自建'
      if (field.key === 'synthesis_order_id') return row?.synthesis_order_id || '未送合成'
      return row?.[field.key]
    },
    async selectLibrary(library) {
      if (this.isExcelMode && !await this.flushPendingSheetEdits()) return
      const current = this.listQuery.sample_library
      const selected = Array.isArray(current) ? current.length === 1 && current[0] === library : current === library
      if (this.headerFilters.sample_library) this.dropHeaderFilter('sample_library')
      this.listQuery.sample_library = selected ? '' : library
      this.rebuildSheetColumns()
      this.handleFilter()
    },
    resetFilters() {
      this.listQuery = { ...emptyQuery(), limit: this.listQuery.limit }
      this.sequencingRange = []
      this.clearHeaderFilters()
      this.persistListFilters()
      this.rebuildSheetColumns()
      this.getList()
    },
    listFilterExtras() {
      return { sequencingRange: this.sequencingRange }
    },
    restoreListFilterExtras(state) {
      if (Array.isArray(state.sequencingRange)) this.sequencingRange = state.sequencingRange
    },
    buildQuery() {
      const [start, end] = this.sequencingRange || []
      const payload = {
        ...this.listQuery,
        sequencing_date_start: start || '',
        sequencing_date_end: end || '',
      }
      const fieldFilters = this.headerFilterPayload()
      if (fieldFilters.length) payload.field_filters = fieldFilters
      return payload
    },
    async loadOptionLists() {
      try {
        const data = await fetchNgsOptions()
        const people = uniqueNames(data?.people || [])
        PEOPLE_FIELDS.forEach((key) => { this.optionLists[key] = people })
        applyOptionLists(this.optionLists, data, OPTION_SOURCES)
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载NGS选项失败，暂用本地默认选项' } })
      }
    },
    pauseSaveRefresh() {
      // 只作废本页保存触发的静默回读，不能取消后来发起的翻页或筛选。
      if (!this.activeSaveRefresh?.()) return
      this.listRequest.cancel()
      this.pendingSaveRefresh = this.listRequest.peek()
    },
    async scheduleSaveRefresh() {
      if (this.loading || this.listDisposed) return
      const current = this.listRequest.peek()
      this.pendingSaveRefresh = current
      // 编辑器关闭时先让这一格入队。保存任务本身不等待刷新，避免队列等自己。
      await this.$nextTick()
      if (this.pendingSaveRefresh !== current || !current() || this.sheetEditOriginal) return
      await this.awaitRowSaves()
      if (this.pendingSaveRefresh !== current || !current() || this.sheetEditOriginal) return
      this.pendingSaveRefresh = null
      const request = this.getList({ flushEditor: false, silent: true })
      const active = this.listRequest.peek()
      this.activeSaveRefresh = active
      await request
      if (this.activeSaveRefresh === active) this.activeSaveRefresh = null
    },
    async saveRowField(row, field, { force = false } = {}) {
      if (!this.canEdit || !row?.id) return
      if (!this.normalizeDrawerValue(row, field)) return
      const fields = this.drawerValueKeys(field)
      if (!force && this.rowFieldsUnchanged(row, fields)) return
      this.pauseSaveRefresh()
      const saved = await this.submitRowFields(row, fields)
      if (saved && (this.pendingSaveRefresh?.() || fields.some(key =>
        ['sample_library', 'status', 'sequencing_date', 'sequencing_date_dup'].includes(key)
        || this.headerFilterState(key) || this.listQuery.sort_field === key))) {
        this.scheduleSaveRefresh()
      }
      return saved
    },
    rowSavePayload(row, fields) {
      fields.forEach((key) => {
        const real = realFieldKey(key)
        if (key !== real) row[real] = row[key]
      })
      const mapped = [...new Set(fields.map((key) => realFieldKey(key)))]
      mapped.forEach((real) => aliasKeysOf(real).forEach((key) => { row[key] = row[real] }))
      return workbenchExcelMixin.methods.rowSavePayload.call(this, row, mapped)
    },
    handleCreate() {
      if (!this.canEdit) {
        ElMessage.warning('您没有权限新建测序单')
        return
      }
      const selected = this.listQuery.sample_library
      this.createLibrary = SAMPLE_LIBRARIES.includes(selected) ? selected : this.optionLists.sample_library[0] || SAMPLE_LIBRARIES[0]
      this.createVisible = true
    },
    async confirmCreate() {
      if (this.creating || !this.createLibrary) return
      this.creating = true
      try {
        const saved = await saveNgsRun({ sample_library: this.createLibrary })
        this.createVisible = false
        this.listQuery.page = 1
        await this.getList({ flushEditor: false })
        if (!this.isExcelMode) this.openDrawer(this.list.find((row) => row.id === saved.id) || saved)
      } catch (error) {
        notifyApiError(error, { messages: { default: '新建失败' } })
      } finally {
        this.creating = false
      }
    },
    async openSheetDetail(row) {
      if (await this.flushAllEdits()) this.openDrawer(row)
    },
    async handleHandoff(row) {
      if (row.synthesis_order_id) {
        ElMessage.info(`已交接到合成与验证 ${row.synthesis_order_id}`)
        return
      }
      if (!this.canEdit) {
        ElMessage.warning('您没有权限送合成')
        return
      }
      if (!String(row.synthesis_code || '').trim()) {
        ElMessage.warning('请先填写送合成转码')
        return
      }
      try {
        await ElMessageBox.confirm(
          `把 ${row.ngs_run_id} 送到合成与验证？会按转码 ${row.synthesis_code} 新建一条常规合成、合成到货的工单。送出后靶点、小鼠品系、PM 和转码不能再改。`,
          '送合成',
          { type: 'warning', confirmButtonText: '送合成' },
        )
      } catch {
        return
      }
      if (!await this.flushEditorForAction(row)) return
      try {
        const result = await handoffNgsToSynthesis(row.id)
        this.applySavedFields(result.order, ['synthesis_order_id', 'status'])
        this.pauseSaveRefresh()
        this.scheduleSaveRefresh()
        ElMessage.success(`已交接为合成与验证单 ${result.synthesis_order_id}`)
      } catch (error) {
        notifyApiError(error, { messages: { default: '送合成失败' } })
        await this.getList({ flushEditor: false, silent: true })
      }
    },
    deleteBlockReason(row) {
      if (!this.canEdit) return '您没有删除权限'
      return row.synthesis_order_id ? `已交接到合成与验证 ${row.synthesis_order_id}，不能删除` : ''
    },
    deleteConfirmText(row) {
      return `确认删除 ${row.ngs_run_id}？删除后不能恢复。`
    },
    async consumeFocusQuery() {
      if (this.$route.name !== 'DiscoveryNgs' || this.consumingFocus) return false
      const raw = this.$route.query.run
      const code = String(Array.isArray(raw) ? raw[0] : raw || '').trim()
      if (!code) return false
      this.consumingFocus = true
      try {
        const nextQuery = { ...this.$route.query }
        delete nextQuery.run
        await this.$router.replace({ path: this.$route.path, query: nextQuery })
        this.listQuery = { ...emptyQuery(), limit: this.listQuery.limit, ngs_run_id: code }
        this.showAdvancedOps = true
        this.sequencingRange = []
        this.clearHeaderFilters()
        this.persistListFilters()
        this.rebuildSheetColumns()
        if (await this.getList()) {
          const row = this.list.find((item) => item.ngs_run_id === code)
          if (row && !this.isExcelMode) this.openDrawer(row)
        }
      } finally {
        this.consumingFocus = false
      }
      return true
    },
    sheetPasteIdentityKey() {
      return 'ngs_run_id'
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style src="#/components/workbench/workbenchDrawer.css"></style>
<style scoped>
.ngs-page {
  position: relative;
  min-height: 100%;
  padding: var(--list-page-padding);
  background: var(--list-page-bg);
}

.filter-item {
  flex: 1 1 100px;
  min-width: 100px;
}

.filter-keyword {
  flex: 2 1 150px;
}

.filter-actions {
  flex: 0 0 auto;
  flex-wrap: wrap;
  max-width: 100%;
  margin-left: auto;
}

.table-card :deep(.status-column-cell .cell),
.table-card :deep(.action-column-cell .cell),
.table-card :deep(.date-column-cell .cell) {
  display: flex;
  align-items: center;
  justify-content: center;
}
</style>
