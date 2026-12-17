<template>
  <div class="transfection-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <AdvancedOpsBar v-model="showAdvancedOps">
      <template v-if="showAdvancedOps">
        <el-date-picker
          v-model="finishedRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          v-bind="headerTop('finished_on', '完成日起', 'startPlaceholder')"
          end-placeholder="完成日止"
          @change="handleFilter"
        />
        <ListFilterSelect v-model="listQuery.mouse_strain" clearable v-bind="headerTop('mouse_strain', '小鼠品系')" @change="handleFilter">
          <el-option v-for="item in optionLists.mouse_strain" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
        <UserSelect v-model="listQuery.pm" multi-gesture :options="optionLists.pm" v-bind="headerTop('pm', 'PM')" clearable @change="handleFilter" />
        <ListFilterSelect v-model="listQuery.study_type" clearable filterable v-bind="headerTop('study_type', '课题类型')" @change="handleFilter">
          <el-option v-for="item in optionLists.study_type" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
        <el-input
          v-model="listQuery.source_library_order_id"
          clearable
          v-bind="headerTop('source_library_order_id', '来源文库工单')"
          title="多个编号用逗号、空格或换行分隔，按完整编号查找；只填一个时按包含查找"
          @keyup.enter="handleFilter"
          @clear="handleFilter"
        />
        <el-input
          v-model="listQuery.transfection_order_id"
          clearable
          v-bind="headerTop('transfection_order_id', '系统工单号')"
          title="多个编号用逗号、空格或换行分隔，按完整编号查找；只填一个时按包含查找"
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

    <WorkbenchPageHeader
      title="转染与表达"
      subtitle="工单由单细胞孔板转入或手动新建。PCR 交至检测与合成，质粒交至合成与验证。结题只影响本单。"
      :summary="`共 ${total} 条工单`"
    >
      <el-button :icon="Tickets" @click="openProteinLibrary">转染表</el-button>
      <el-button v-if="canEdit" type="primary" :icon="Plus" @click="handleCreate">新建</el-button>
    </WorkbenchPageHeader>

    <WorkbenchStatusTiles single-row :items="statusTiles" :stats="stats" :active="listQuery.status" @select="selectStatus" />

    <div class="filter-strip list-filter-controls">
      <el-input
        v-model="listQuery.project_code"
        class="filter-item filter-keyword"
        clearable
        v-bind="headerTop('project_code', '项目编号')"
        title="多个编号用逗号、空格或换行分隔，按完整编号查找；只填一个时按包含查找"
        :prefix-icon="Search"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <WorkbenchTargetFilter
        v-model="listQuery.target_name"
        class="filter-item"
        v-bind="headerTop('target_name', '靶点')"
        :search="fetchTransfectionRecordedTargets"
        @change="handleFilter"
      />
      <ListFilterSelect v-model="listQuery.transfection_type" class="filter-item" clearable v-bind="headerTop('transfection_type', '转染类型')" @change="handleFilter">
        <el-option v-for="item in optionLists.transfection_type" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <el-input
        v-model="listQuery.protein_name"
        class="filter-item"
        clearable
        placeholder="蛋白名称"
        title="查找含有该蛋白的工单"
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
      <el-date-picker
        v-model="transfectedRange"
        class="filter-range"
        type="daterange"
        value-format="YYYY-MM-DD"
        range-separator="至"
        v-bind="headerTop('transfected_on', '转染日起', 'startPlaceholder')"
        end-placeholder="转染日止"
        @change="handleFilter"
      />
      <ListFilterSelect v-model="listQuery.priority" class="filter-item" clearable v-bind="headerTop('priority', '优先级')" @change="handleFilter">
        <el-option v-for="item in optionLists.priority" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <div class="filter-actions list-filter-actions">
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
        <button
          type="button"
          class="list-advanced-trigger"
          :class="{ 'is-active': showAdvancedOps || hasAdvancedFilters }"
          :aria-expanded="showAdvancedOps"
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
        dock-horizontal-bar
        ref="workbenchTable"
        v-loading="loading"
        :height="listTableHeight"
        :storage-key="viewPrefsStorageKey"
        pin-first="project_code"
        :place-after="priorityPlaceAfter"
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
        :expand="pcrExpand"
        :header-menu-states="headerMenuStates"
        :row-class-name="workbenchRowClassName"
        @expand-toggle="togglePcrExpand"
        @header-menu="openHeaderMenu"
        @row-click="onWorkbenchRowClick"
        @row-contextmenu="onWorkbenchRowContextMenu"
      >
        <template #expand="{ row }">
          <TransfectionPcrRows
            v-if="pcrExpandKeys.includes(row.id)"
            :key="`${row.id}-${pcrRowVersions[row.id] || 0}`"
            :order-id="row.id"
            :rows="pcrRowsFor(row)"
            :can-edit="canEdit"
            @change="onPcrRowsChange(row, $event)"
          />
        </template>
        <template #priority="{ row }">
          <WorkbenchPriorityCell
            :value="row.priority"
            :options="optionLists.priority"
            :editable="canEdit"
            @change="(value) => persistRowValue(row, 'priority', value)"
          />
        </template>
        <template #status="{ row }">
          <WorkbenchStatusEditor
            :value="row.status"
            :options="statusOptionsFor(row)"
            :type="statusTone(row.status)"
            :editable="canEditField(row, 'status')"
            @change="(value) => persistRowValue(row, 'status', value)"
          />
        </template>
        <template #transfected_on="{ row }">
          <span v-if="!canOperateSchedule" class="plain-date">{{ scheduleDateText(row, 'transfected_on') }}</span>
          <WorkbenchInlineDatePicker
            v-else
            v-model="row.transfected_on"
            class="inline-date"
            :disabled="!canEditField(row, 'transfected_on')"
            @change="persistRow(row, 'transfected_on')"
          />
        </template>
        <template #finished_on="{ row }">
          <span v-if="!canOperateSchedule" class="plain-date">{{ scheduleDateText(row, 'finished_on') }}</span>
          <WorkbenchInlineDatePicker
            v-else
            v-model="row.finished_on"
            class="inline-date"
            :disabled="!canEditField(row, 'finished_on')"
            @change="persistRow(row, 'finished_on')"
          />
        </template>
        <template #actions="{ row }">
          <TransfectionRowActions
            :row="row"
            :show-detail="!canOperateSchedule"
            :can-edit="canOperateSchedule"
            @detail="openRecordDetail"
            @proteins="openOrderProteins"
            @conclude="handleConclude"
            @handoff="handleHandoff"
            @delete="handleDelete"
          />
        </template>
      </WorkbenchDataTable>

      <WorkbenchSheet v-else :actions-width="canOperateSchedule ? 352 : 152">
        <template #actions="{ row }">
          <div @mousedown.stop @click.stop>
            <TransfectionRowActions
              :row="row"
              show-detail
              :can-edit="canOperateSchedule"
              @detail="openRecordDetail"
              @proteins="openOrderProteins"
              @conclude="handleConclude"
              @handoff="handleHandoff"
              @delete="handleDelete"
            />
          </div>
        </template>
      </WorkbenchSheet>
      </div>

    </WorkbenchTableCard>

    <WorkbenchDrawer
      v-model="drawerVisible"
      size="min(560px, 100vw)"
      label-width="92px"
      title-mark
      :title="drawerTitle"
      :row="editingRow"
      :sections="editorSections"
      :disabled="!canEdit && !canOperateSchedule"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      @shift="shiftEditor"
    >
      <template #meta>
        <div v-if="drawerHeaderFacts.length" class="drawer-header-facts">
          <span v-for="fact in drawerHeaderFacts" :key="fact.key" :class="{ 'is-type': fact.key === 'type' }">
            {{ fact.text }}
          </span>
        </div>
      </template>
      <template v-if="editingRow?.id" #actions>
        <TransfectionRowActions
          :row="editingRow"
          :can-edit="canOperateSchedule"
          @proteins="openOrderProteins"
          @conclude="handleConclude"
          @handoff="handleHandoff"
          @delete="handleDelete"
        />
      </template>
      <template #field="{ field }">
        <WorkbenchLineInput
          v-if="field.type === 'plate-list'"
          :model-value="plateDraft"
          placeholder="一行一个板号"
          :disabled="!canEdit"
          @update:model-value="onPlateDraftInput"
          @blur="persistRow(editingRow, 'plate_nos')"
        />
        <div
          v-else-if="field.type === 'source-link'"
          class="source-link"
          :class="{ 'is-link': Boolean(editingRow[field.key]) }"
          @click="openSourceDiscovery(editingRow[field.key])"
        >
          <el-input :model-value="editingRow[field.key] || ''" readonly>
            <template v-if="editingRow[field.key]" #suffix>
              <span class="source-link-action">查看</span>
            </template>
          </el-input>
        </div>
        <span v-else-if="isPlainScheduleDate(field)" class="drawer-plain-date">{{ scheduleDateText(editingRow, field.key) }}</span>
        <span v-else-if="field.key === 'remark' && !canOperateSchedule" class="remark-text">{{ editingRow.remark || '' }}</span>
        <div v-else class="drawer-field-stack">
          <WorkbenchDrawerField v-bind="drawerFieldBind(field)" />
          <div
            v-if="field.key === 'synthesis_code' && matchesCurrentOrder && (synthesisMatchHint || synthesisMatches.length)"
            class="synthesis-match-box"
          >
            <p v-if="synthesisMatchHint" class="synthesis-match-hint">{{ synthesisMatchHint }}</p>
            <button
              v-for="item in synthesisMatches"
              :key="item.id"
              type="button"
              class="synthesis-match-item"
              @click="applySynthesisMatch(item)"
            >
              {{ synthesisMatchLabel(item) }}
            </button>
          </div>
        </div>
      </template>
      <template #after-fields>
        <div v-if="editingRow.handoff_file" class="handoff-sheet">
          <span class="handoff-sheet-label">转染单</span>
          <button type="button" class="handoff-sheet-name" @click="downloadHandoffFile(editingRow.handoff_file)">
            {{ editingRow.handoff_file.original_name }}
          </button>
        </div>
        <TransfectionProteinPanel
          :order-id="editingRow.id"
          :order-code="editingRow.transfection_order_id"
          :can-edit="canEdit"
          :lock-reason="proteinLockReason"
          :plasmid="editingRow.transfection_type === TYPE_PLASMID"
          :handed-off="Boolean(editingRow.synthesis_order_id)"
          :fill-reserved="Boolean(fillReservedByOrder[editingRow.id])"
          @changed="onProteinsChanged"
          @update:fill-reserved="setFillReserved(editingRow.id, $event)"
        />
      </template>
    </WorkbenchDrawer>

    <el-dialog v-model="createVisible" title="新建转染工单" width="min(460px, 94vw)" append-to-body>
      <el-radio-group v-model="createType" class="create-types">
        <el-radio v-for="type in optionLists.transfection_type" :key="type" :value="type" border>
          <span class="create-type-label">{{ type }}</span>
          <small class="create-type-hint">{{ typeHints[type] }}</small>
        </el-radio>
      </el-radio-group>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :disabled="!createType" :loading="creating" @click="confirmCreate">创建</el-button>
      </template>
    </el-dialog>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
  </div>
</template>

<script>
import { Download, Plus, Refresh, Search, Tickets, Tools } from '@element-plus/icons-vue'
import {
  ElButton,
  ElDatePicker,
  ElDialog,
  ElIcon,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElRadio,
  ElRadioGroup,
} from 'element-plus'
import { useUserStore } from '@vben/stores'

import {
  batchSaveTransfectionOrders,
  concludeTransfectionOrder,
  deleteTransfectionOrder,
  downloadTransfectionFile,
  exportTransfectionList,
  fetchTransfectionColumnValues,
  fetchTransfectionList,
  fetchTransfectionOptions,
  fetchTransfectionRecordedTargets,
  fetchTransfectionSynthesisMatches,
  handoffTransfectionToDetection,
  handoffTransfectionToSynthesis,
  saveTransfectionOrder,
  TRANSFECTION_EDIT,
} from '#/api/molecularTransfection'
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
  WorkbenchLineInput,
  WorkbenchPageHeader,
  WorkbenchPriorityCell,
  WorkbenchSheet,
  WorkbenchStatusEditor,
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
import { downloadBlob } from '#/utils/file-resource'
import { canManageModule } from '#/utils/molecularManage'
import { rememberDiscoveryFocus } from '#/views/Discovery/workbench/discoveryFocus'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { applyOptionLists } from '#/utils/optionLists'
import { uniqueNames } from '#/utils/userOptions'
import { plateNumbersFromText, plateNumbersText } from '../library/libraryColumns'
import TransfectionPcrRows from './TransfectionPcrRows.vue'
import TransfectionProteinPanel from './TransfectionProteinPanel.vue'
import TransfectionRowActions from './TransfectionRowActions.vue'
import { applyProteinOrderChange, dirtyFieldsKeepingTargetName } from './transfectionOrderSync'
import {
  FIELDS,
  HANDOFF_LOCKED_KEYS,
  HEADER_MENU_COLUMNS,
  ORDER_EDITOR_SECTIONS,
  PRIORITY_PLACE_AFTER,
  SCHEDULE_DATE_KEYS,
  SHEET_COLUMN_ORDER,
  SHEET_COLUMNS,
  STATUS_CONCLUDED,
  STATUS_OPTIONS,
  statusOptionsFor as statusOptionsForType,
  statusTone,
  TRANSFECTION_VIEW_PREFS_KEY,
  TYPE_HINTS,
  TYPE_PCR,
  TYPE_PLASMID,
  WORKBENCH_COLUMNS,
} from './transfectionColumns'

function emptyQuery() {
  return {
    page: 1,
    limit: 20,
    transfection_order_id: '',
    transfection_type: '',
    source_library_order_id: '',
    project_code: '',
    target_name: '',
    study_type: '',
    status: '',
    priority: '',
    pm: '',
    owner: '',
    mouse_strain: '',
    protein_name: '',
    remark: '',
    transfected_on_start: '',
    transfected_on_end: '',
    finished_on_start: '',
    finished_on_end: '',
    sort_field: '',
    sort_dir: '',
  }
}

const STATUS_TILES = [
  { status: '待转染', hint: '还没开始转染', tone: 'stat-blue' },
  { status: '转染中', hint: '已填转染日期', tone: 'stat-orange' },
  { status: '已完成', hint: '本单已完成', tone: 'stat-green' },
  { status: '已取消', hint: '不再进行', tone: 'stat-gray' },
]
const READONLY_KEYS = new Set([
  'transfection_order_id',
  'source_library_order_id',
  'protein_count',
  'synthesis_order_id',
  'instrument_on',
  'source_discovery_id',
])
const SYNTHESIS_AUTOFILL_KEYS = ['target_codes', 'target_type', 'synthetic_count', 'synthetic_date', 'arrival_date']
const DERIVED_FIELDS = ['status', 'transfected_on', 'finished_on']
const PEOPLE_FIELDS = ['pm', 'owner', 'order_sender']
const OPTION_SOURCES = {
  types: 'transfection_type',
  statuses: 'status',
  priorities: 'priority',
  mouse_strains: 'mouse_strain',
  target_types: 'target_type',
  supply_modes: 'supply_mode',
}
const ADVANCED_FILTER_KEYS = ['mouse_strain', 'pm', 'study_type', 'source_library_order_id', 'transfection_order_id', 'remark']

export default {
  name: 'TransfectionList',
  components: {
    AdvancedOpsBar,
    ElButton,
    ElDatePicker,
    ElDialog,
    ElIcon,
    ElInput,
    ElOption,
    ElRadio,
    ElRadioGroup,
    ListFilterSelect,
    Tools,
    TransfectionPcrRows,
    TransfectionProteinPanel,
    TransfectionRowActions,
    UserSelect,
    WorkbenchDataTable,
    WorkbenchDrawer,
    WorkbenchDrawerField,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderMenu,
    WorkbenchInlineDatePicker,
    WorkbenchLineInput,
    WorkbenchPageHeader,
    WorkbenchPriorityCell,
    WorkbenchSheet,
    WorkbenchStatusEditor,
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
  listFilterKey: 'transfectionList',
  workbenchFields: FIELDS,
  workbenchApi: {
    list: fetchTransfectionList,
    save: saveTransfectionOrder,
    saveBatch: batchSaveTransfectionOrders,
    remove: deleteTransfectionOrder,
    export: exportTransfectionList,
    exportName: '转染与表达',
    columnValues: fetchTransfectionColumnValues,
    errors: { load: { default: '加载转染工单失败' } },
  },
  workbenchSheet: { columns: SHEET_COLUMNS, order: SHEET_COLUMN_ORDER },
  setup() {
    return {
      Download,
      fetchTransfectionRecordedTargets,
      priorityPlaceAfter: PRIORITY_PLACE_AFTER,
      Plus,
      Refresh,
      Search,
      Tickets,
      TYPE_PCR,
      TYPE_PLASMID,
      typeHints: TYPE_HINTS,
    }
  },
  data() {
    return {
      viewPrefsStorageKey: TRANSFECTION_VIEW_PREFS_KEY,
      optionLists: { ...fieldOptionLists(FIELDS), pm: [], owner: [], order_sender: [] },
      excelRowSelectKey: 'id',
      showAdvancedOps: false,
      loading: false,
      list: [],
      total: 0,
      stats: Object.fromEntries(STATUS_OPTIONS.map((status) => [status, 0])),
      listQuery: emptyQuery(),
      headerMenuColumns: HEADER_MENU_COLUMNS,
      transfectedRange: [],
      finishedRange: [],
      plateDraft: '',
      synthesisMatches: [],
      synthesisMatchHint: '',
      synthesisMatchRequest: null,
      orderActionBusy: false,
      createVisible: false,
      createType: TYPE_PLASMID,
      creating: false,
      listLoaded: false,
      consumingFocus: false,
      pcrExpandedId: null,
      pcrRowVersions: {},
      fillReservedByOrder: {},
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, TRANSFECTION_EDIT)
    },
    canOperateSchedule() {
      return canManageModule(useUserStore().userInfo, 'molecular.transfection.manage')
    },
    canEditSheet() {
      return this.canEdit || this.canOperateSchedule
    },
    matchesCurrentOrder() {
      const request = this.synthesisMatchRequest
      return this.canEdit && Boolean(request) && request.row === this.editingRow
        && request.code === String(this.editingRow?.synthesis_code || '').trim()
    },
    statusTiles() {
      return STATUS_TILES
    },
    workbenchColumns() {
      const width = this.canOperateSchedule ? 288 : 152
      return WORKBENCH_COLUMNS.map((column) => (
        column.key === 'actions' ? { ...column, width } : column
      ))
    },
    editorSections() {
      if (this.editingRow?.transfection_type === TYPE_PCR) return ORDER_EDITOR_SECTIONS
      return ORDER_EDITOR_SECTIONS.map((section) => ({
        ...section,
        fields: section.fields.filter((field) => field.key !== 'source_discovery_id'),
      }))
    },
    hasAdvancedFilters() {
      return ADVANCED_FILTER_KEYS.some((key) => String(this.listQuery[key] || '').trim())
        || Boolean(this.finishedRange?.length)
    },
    drawerTitle() {
      return this.editingRow?.transfection_order_id || '转染工单'
    },
    drawerHeaderFacts() {
      const row = this.editingRow
      if (!row) return []
      const targetText = [row.target_name, uniqueTargetCodes(row.target_codes).join('、')].filter(Boolean).join(' · ')
      return [
        { key: 'type', text: row.transfection_type },
        { key: 'target', text: targetText || '靶点待关联' },
        ...(row.transfection_type === TYPE_PCR && row.detection_order_id
          ? [{ key: 'detection', text: `已交接 ${row.detection_order_id}` }]
          : []),
        ...(row.transfection_type !== TYPE_PCR && row.synthesis_order_id
          ? [{ key: 'synthesis', text: `已交接 ${row.synthesis_order_id}` }]
          : []),
      ]
    },
    proteinLockReason() {
      const id = this.editingRow?.synthesis_order_id
      return id ? `已交接到合成与验证 ${id}，蛋白清单不能再改` : ''
    },
    pcrExpandKeys() {
      if (this.pcrExpandedId == null) return []
      const row = this.list.find((item) => item.id === this.pcrExpandedId)
      if (!this.isPcrOrder(row)) return []
      return [this.pcrExpandedId]
    },
    pcrExpand() {
      return {
        keys: this.pcrExpandKeys,
        expandable: this.isPcrOrder,
        label: '板号与重轻链',
      }
    },
  },
  watch: {
    '$route.query.order'() {
      this.consumeFocusQuery()
    },
  },
  created() {
    this.loadOptionLists()
    this.initialLoad()
  },
  async activated() {
    if (!this.listLoaded) return
    if (!await this.consumeFocusQuery() && this.isListDataStale()) this.getList({ flushEditor: false })
  },
  methods: {
    statusTone,
    statusOptionsFor(row) {
      return statusOptionsForType(row?.transfection_type)
    },
    fieldOptions(field, row) {
      if (field?.key === 'status') return this.statusOptionsFor(row)
      return this.optionLists?.[field.key] ?? field.options ?? []
    },
    async downloadHandoffFile(file) {
      if (!file?.id) return
      try {
        const blob = await downloadTransfectionFile(file.id)
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), file.original_name || '转染单.xlsx')
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载失败' } })
      }
    },
    async initialLoad() {
      if (!await this.consumeFocusQuery()) await this.getList({ flushEditor: false })
      this.listLoaded = true
    },
    handoffLockReason(row, key) {
      if (!row || !HANDOFF_LOCKED_KEYS.includes(key)) return ''
      if (row.synthesis_order_id) return `已交接到合成与验证 ${row.synthesis_order_id}，不能再改`
      if (row.transfection_type === TYPE_PCR && row.detection_order_id) {
        return `已交接到检测与合成 ${row.detection_order_id}，不能再改`
      }
      return ''
    },
    scheduleDateText(row, key) {
      const value = row?.[key]
      return value == null || value === '' ? '' : String(value)
    },
    isPlainScheduleDate(field) {
      return SCHEDULE_DATE_KEYS.has(field?.key) && !this.canOperateSchedule
    },
    canEditField(row, key) {
      if (key === 'remark' || SCHEDULE_DATE_KEYS.has(key)) {
        return this.canOperateSchedule && !this.handoffLockReason(row, key)
      }
      if (!this.canEdit || READONLY_KEYS.has(key)) return false
      return !this.handoffLockReason(row, key)
    },
    sheetCellLockReason(row, key) {
      if (key === 'remark') {
        if (!this.canOperateSchedule) return '你没有权限修改备注'
        return this.handoffLockReason(row, key) || ''
      }
      if (SCHEDULE_DATE_KEYS.has(key)) {
        if (!this.canOperateSchedule) return '你没有权限修改这个日期'
        return this.handoffLockReason(row, key) || ''
      }
      if (!this.canEdit) return '你没有编辑权限'
      const handedOff = this.handoffLockReason(row, key)
      if (handedOff) return handedOff
      if (key === 'plate_nos' && Array.isArray(row?.plate_nos) && row.plate_nos.length > 1) {
        return '单元格只能写一行，多个板号请在详情里修改'
      }
      return this.sheetReadonlyLockReason(key)
    },
    drawerFieldValue(field, row) {
      if (field.key === 'source_library_order_id') return row?.source_library_order_id || '自建'
      return row?.[field.key]
    },
    openSourceDiscovery(discoveryId) {
      const id = String(discoveryId || '').trim()
      if (!id) return
      rememberDiscoveryFocus(id)
      this.$router.push({ name: 'DiscoveryWorkbench' })
    },
    async selectStatus(status) {
      if (this.isExcelMode && !await this.flushPendingSheetEdits()) return
      this.listQuery.status = this.listQuery.status === status ? '' : status
      if (this.headerFilters.status) this.dropHeaderFilter('status')
      this.handleFilter()
    },
    resetFilters() {
      this.listQuery = { ...emptyQuery(), limit: this.listQuery.limit }
      this.transfectedRange = []
      this.finishedRange = []
      this.clearHeaderFilters()
      this.persistListFilters()
      this.getList()
    },
    listFilterExtras() {
      return { transfectedRange: this.transfectedRange, finishedRange: this.finishedRange }
    },
    restoreListFilterExtras(state) {
      if (Array.isArray(state.transfectedRange)) this.transfectedRange = state.transfectedRange
      if (Array.isArray(state.finishedRange)) this.finishedRange = state.finishedRange
    },
    buildQuery() {
      const [transfectedStart, transfectedEnd] = this.transfectedRange || []
      const [finishedStart, finishedEnd] = this.finishedRange || []
      const payload = {
        ...this.listQuery,
        transfected_on_start: transfectedStart || '',
        transfected_on_end: transfectedEnd || '',
        finished_on_start: finishedStart || '',
        finished_on_end: finishedEnd || '',
      }
      const fieldFilters = this.headerFilterPayload()
      if (fieldFilters.length) payload.field_filters = fieldFilters
      return payload
    },
    async loadOptionLists() {
      try {
        const data = await fetchTransfectionOptions()
        const people = uniqueNames(data?.people || [])
        PEOPLE_FIELDS.forEach((key) => { this.optionLists[key] = people })
        applyOptionLists(this.optionLists, data, OPTION_SOURCES)
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载转染选项失败，暂用本地默认选项' } })
      }
    },
    onDrawerRowSynced(row) {
      this.plateDraft = plateNumbersText(row?.plate_nos)
      if (!this.matchesCurrentOrder) {
        this.synthesisMatchRequest = null
        this.synthesisMatches = []
        this.synthesisMatchHint = ''
      }
    },
    isPcrOrder(row) {
      return row?.transfection_type === TYPE_PCR
    },
    pcrRowsFor(row) {
      const current = this.list.find((item) => item.id === row?.id) || row
      return current?.pcr_rows
    },
    blurPcrExpand() {
      if (typeof document === 'undefined' || typeof HTMLElement === 'undefined') return
      const active = document.activeElement
      if (active instanceof HTMLElement && active.closest('.wb-row-expand')) active.blur()
    },
    hasInvalidPcrExpandInput() {
      if (typeof document === 'undefined' || this.pcrExpandedId == null) return false
      const root = this.$refs?.workbenchTable?.$el || document
      const limits = [64, 128, 128]
      for (const cell of root.querySelectorAll?.('.wb-row-expand [data-pcr-col]') || []) {
        const col = Number(cell.getAttribute('data-pcr-col'))
        const input = cell.querySelector?.('input')
        const text = String(input?.value ?? '').trim()
        if (!text) continue
        if (col === 3 && !/^\d+$/.test(text)) return true
        if (limits[col] && text.length > limits[col]) return true
      }
      return false
    },
    workbenchRowClickIgnored(event) {
      return workbenchDrawerMixin.methods.workbenchRowClickIgnored.call(this, event)
        || Boolean(event?.target?.closest?.('.wb-expand-trigger-col, .wb-expand-cell, .wb-expand-btn'))
    },
    async togglePcrExpand(row) {
      if (!row?.id || !this.isPcrOrder(row)) return
      const currentId = this.pcrExpandedId
      if (currentId != null) {
        if (this.hasInvalidPcrExpandInput()) {
          this.blurPcrExpand()
          return
        }
        this.blurPcrExpand()
        if (!await this.awaitRowSaves(currentId)) return
      }
      if (this.pcrExpandedId !== currentId) return
      if (!this.isPcrOrder(this.list.find((item) => item.id === row.id) || row)) return
      this.pcrExpandedId = currentId === row.id ? null : row.id
    },
    onPcrRowsChange(row, rows) {
      if (!this.canEdit || row?.id !== this.pcrExpandedId) return
      const source = this.list.find((item) => item.id === row.id) || row
      if (!this.isPcrOrder(source)) return
      source.pcr_rows = rows
      return this.persistRow(source, 'pcr_rows')
    },
    onListLoaded(data, options) {
      workbenchCrudMixin.methods.onListLoaded.call(this, data, options)
      if (this.pcrExpandedId != null && !this.list.some((row) => row.id === this.pcrExpandedId && this.isPcrOrder(row))) {
        this.pcrExpandedId = null
      }
    },
    applySavedFields(saved, fields) {
      workbenchDrawerMixin.methods.applySavedFields.call(this, saved, fields)
      if (saved?.id === this.pcrExpandedId && !this.isPcrOrder(saved)) {
        this.pcrExpandedId = null
      }
    },
    async flushAllEdits() {
      if (this.hasInvalidPcrExpandInput()) {
        this.blurPcrExpand()
        return false
      }
      return workbenchDrawerMixin.methods.flushAllEdits.call(this)
    },
    async flushEditorForAction(row) {
      if (row?.id && row.id === this.pcrExpandedId) {
        if (this.hasInvalidPcrExpandInput()) {
          this.blurPcrExpand()
          return false
        }
        this.blurPcrExpand()
      }
      return workbenchDrawerMixin.methods.flushEditorForAction.call(this, row)
    },
    async toggleViewMode() {
      if (!this.isExcelMode) {
        if (!await this.flushAllEdits()) return
        this.pcrExpandedId = null
      }
      return workbenchExcelMixin.methods.toggleViewMode.call(this)
    },
    onPlateDraftInput(value) {
      if (!this.editingRow) return
      this.plateDraft = value
      this.editingRow.plate_nos = plateNumbersFromText(value)
    },
    async saveRowField(row, field, { force = false } = {}) {
      if (!row?.id) return
      const fields = this.drawerValueKeys(field)
      if (!fields.length || fields.some((key) => !this.canEditField(row, key))) return
      if (!this.normalizeDrawerValue(row, field)) return
      if (!force && this.rowFieldsUnchanged(row, fields)) return
      const code = row.synthesis_code
      const pcrSnapshot = field === 'pcr_rows' ? this.drawerComparable('pcr_rows', row) : ''
      const saved = await this.submitRowFields(row, fields)
      if (saved === null && field === 'pcr_rows' && this.drawerComparable('pcr_rows', row) !== pcrSnapshot) {
        this.pcrRowVersions = { ...this.pcrRowVersions, [row.id]: (this.pcrRowVersions[row.id] || 0) + 1 }
      }
      if (saved && field === 'synthesis_code' && this.editingRow === row && code === row.synthesis_code) {
        await this.refreshSynthesisMatches(row)
      }
      return saved
    },
    savedFieldKeys(fields) {
      const targets = fields.some((key) => key === 'target_codes' || key === 'target_name')
        ? ['target_codes', 'target_name', 'target_type']
        : []
      const autofill = fields.includes('synthesis_code') ? SYNTHESIS_AUTOFILL_KEYS : []
      return new Set([...fields, ...targets, ...autofill, ...DERIVED_FIELDS])
    },
    synthesisMatchLabel(item) {
      return [
        item.synthesis_order_id || '无单号',
        item.order_no || '无订单号',
        item.target_name || '无靶点',
        item.synthetic_date || '无合成日期',
        item.arrival_date || '无发货日期',
      ].join(' · ')
    },
    async refreshSynthesisMatches(row) {
      if (row !== this.editingRow || !this.canEdit) return
      const code = String(row?.synthesis_code || '').trim()
      this.synthesisMatches = []
      this.synthesisMatchHint = ''
      this.synthesisMatchRequest = code ? { row, code } : null
      const request = this.synthesisMatchRequest
      if (!request) return
      try {
        const data = await fetchTransfectionSynthesisMatches(code)
        if (request !== this.synthesisMatchRequest || !this.matchesCurrentOrder) return
        const items = Array.isArray(data?.items) ? data.items : []
        this.synthesisMatches = items.length > 1 ? items : []
        this.synthesisMatchHint = items.length ? '' : '这个送测转码没有对上合成单'
      } catch (error) {
        if (request !== this.synthesisMatchRequest || !this.matchesCurrentOrder) return
        notifyApiError(error, { messages: { default: '查询合成单失败' } })
      }
    },
    async applySynthesisMatch(item) {
      const row = this.editingRow
      if (!row?.id || !this.matchesCurrentOrder || !this.synthesisMatches.includes(item)) return
      this.synthesisMatchRequest = null
      row.target_codes = Array.isArray(item.target_codes) ? [...item.target_codes] : []
      row.synthetic_count = item.synthetic_count ?? null
      row.synthetic_date = item.synthetic_date || null
      row.arrival_date = item.arrival_date || null
      const fields = ['target_codes', 'synthetic_count', 'synthetic_date', 'arrival_date']
      if (item.target_type) {
        row.target_type = item.target_type
        fields.push('target_type')
      }
      this.synthesisMatches = []
      this.synthesisMatchHint = ''
      await this.submitRowFields(row, fields)
    },
    deleteBlockReason(row) {
      if (!this.canOperateSchedule) return '您没有删除权限'
      if (row.detection_order_id) return '已交接生成下游检测单，不能删除'
      return row.synthesis_order_id ? `已交接到合成与验证 ${row.synthesis_order_id}，不能删除` : ''
    },
    deleteConfirmText(row) {
      return `确认删除 ${row.transfection_order_id}？本单登记、且别的工单没用到的蛋白会一并从转染表删除，无法恢复。`
    },
    handleCreate() {
      if (!this.canEdit) {
        ElMessage.warning('您没有权限新建转染工单')
        return
      }
      this.createType = TYPE_PLASMID
      this.createVisible = true
    },
    async confirmCreate() {
      if (this.creating || !this.createType) return
      this.creating = true
      try {
        const saved = await saveTransfectionOrder({ transfection_type: this.createType })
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
    async handleConclude(row) {
      if (this.orderActionBusy) return
      if (row.status === STATUS_CONCLUDED) {
        ElMessage.info('这张转染工单已经结题')
        return
      }
      if (!this.canOperateSchedule) {
        ElMessage.warning('您没有权限结题')
        return
      }
      this.orderActionBusy = true
      try {
        await ElMessageBox.confirm(
          `把 ${row.transfection_order_id} 标成结题？只改这一张的状态，不补日期，不新建检测与合成单，也不新建合成与验证单。已经交出去的单不动。`,
          '结题',
          { type: 'warning', confirmButtonText: '结题' },
        )
        if (!await this.flushEditorForAction(row) || !this.canOperateSchedule) return
        const saved = await concludeTransfectionOrder(row.id)
        this.applySavedFields(saved, ['status'])
        ElMessage.success('已结题')
      } catch (error) {
        if (error === 'cancel' || error === 'close') return
        notifyApiError(error, { messages: { default: '结题失败' } })
        await this.getList({ flushEditor: false, silent: true })
      } finally {
        this.orderActionBusy = false
      }
    },
    async handleHandoff(row) {
      if (this.orderActionBusy) return
      const pcr = row.transfection_type === TYPE_PCR
      if (pcr && row.detection_order_id) {
        ElMessage.info(`已交接到检测与合成 ${row.detection_order_id}`)
        return
      }
      if (!pcr && row.synthesis_order_id) {
        ElMessage.info(`已交接到合成与验证 ${row.synthesis_order_id}`)
        return
      }
      if (!this.canOperateSchedule) {
        ElMessage.warning('您没有权限交接转染工单')
        return
      }
      if (row.status === '已取消') {
        ElMessage.warning('已取消的转染工单不能交接')
        return
      }
      if (!pcr && !row.protein_count) {
        ElMessage.warning('请先在详情里导入转染蛋白')
        return
      }
      this.orderActionBusy = true
      try {
        const message = pcr
          ? `把 ${row.transfection_order_id} 交到检测与合成？状态会改成已完成。完成日期空着会补成今天，并先补上转染日期。已有检测单不覆盖，也不会建合成与验证单。交接后不能再改转染类型、状态、转染日期和完成日期。`
          : `把 ${row.transfection_order_id} 交到合成与验证？状态会改成已完成。完成日期空着会补成今天。没有来源序列改造单时，新建一条内部转染的合成单（${row.protein_count} 个蛋白），合成日期取转染日期，发货日期取完成日期。来自序列改造下到 A 组的，用原来的那张单，只把状态改成待检测，不再新建。检测备注里出现「只检流式」「只检测流式」「检测流式」时只留流式，出现「只检亲和力」「只检测亲和力」「检测亲和力」时只留亲和力；两类都有，或只写「流式」「亲和力」，仍两项都留。句前紧挨「不」「未」「非」「不要」「不用」「无需」「无须」的这次不算。交接后不能再改转染类型、状态、转染日期、完成日期和蛋白清单。`
        await ElMessageBox.confirm(message, '交接确认', { type: 'warning', confirmButtonText: '交接' })
        if (!await this.flushEditorForAction(row) || !this.canOperateSchedule) return
        if (pcr) {
          const result = await handoffTransfectionToDetection(row.id)
          this.applySavedFields(result.order, ['detection_order_id'])
          ElMessage.success(`已交到检测与合成 ${result.detection_order_id}`)
          return
        }
        const result = await handoffTransfectionToSynthesis(row.id, Boolean(this.fillReservedByOrder[row.id]))
        this.applySavedFields(result.order, ['synthesis_order_id'])
        ElMessage.success(`已交接为合成与验证单 ${result.synthesis_order_id}`)
      } catch (error) {
        if (error === 'cancel' || error === 'close') return
        notifyApiError(error, { messages: { default: '交接失败' } })
        await this.getList({ flushEditor: false, silent: true })
      } finally {
        this.orderActionBusy = false
      }
    },
    drawerDirtyFields(row) {
      return dirtyFieldsKeepingTargetName(
        this,
        row,
        workbenchDrawerMixin.methods.drawerDirtyFields.call(this, row),
      )
    },
    onProteinsChanged(order) {
      applyProteinOrderChange(this, order)
    },
    setFillReserved(orderId, value) {
      this.fillReservedByOrder = { ...this.fillReservedByOrder, [orderId]: Boolean(value) }
    },
    async openProteinLibrary() {
      if (!await this.flushAllEdits()) return
      this.$router.push({ name: 'TransfectionProteins' })
    },
    async openRecordDetail(row) {
      if (await this.flushAllEdits()) this.openDrawer(row)
    },
    async openOrderProteins(row) {
      if (!row?.transfection_order_id || !await this.flushAllEdits()) return
      this.$router.push({ name: 'TransfectionProteins', query: { order_code: row.transfection_order_id } })
    },
    /** 文库构建交接后跳过来时带 ?order=系统工单号：只按这个工单号筛选并打开它。返回是否已按它重新加载。 */
    async consumeFocusQuery() {
      if (this.$route.name !== 'TransfectionList' || this.consumingFocus) return false
      const raw = this.$route.query.order
      const code = String(Array.isArray(raw) ? raw[0] : raw || '').trim()
      if (!code) return false
      this.consumingFocus = true
      try {
        const nextQuery = { ...this.$route.query }
        delete nextQuery.order
        await this.$router.replace({ path: this.$route.path, query: nextQuery })
        this.listQuery = { ...emptyQuery(), limit: this.listQuery.limit, transfection_order_id: code }
        this.showAdvancedOps = true
        this.transfectedRange = []
        this.finishedRange = []
        this.clearHeaderFilters()
        this.persistListFilters()
        if (await this.getList()) {
          const row = this.list.find((item) => item.transfection_order_id === code)
          if (row && !this.isExcelMode) this.openDrawer(row)
        }
      } finally {
        this.consumingFocus = false
      }
      return true
    },
    sheetCellValue(row, key) {
      return key === 'plate_nos' ? plateNumbersText(row.plate_nos) : row[key]
    },
    sheetFormatter(column) {
      return column.key === 'plate_nos' ? this.formatSheetCellValue : this.sheetTypeFormatter(column)
    },
    coerceSheetValue(key, text, row) {
      if (key === 'plate_nos') {
        return { ok: true, value: plateNumbersFromText(Array.isArray(text) ? text.join('\n') : text) }
      }
      return this.coerceSheetField(key, text, row)
    },
    sheetPasteIdentityKey() {
      return 'transfection_order_id'
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style src="#/components/workbench/workbenchDrawer.css"></style>
<style scoped>
.transfection-page {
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

.filter-strip :deep(.filter-range) {
  flex: 1 1 200px;
  width: auto;
  min-width: 100px;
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

.table-card :deep(.date-column-cell .cell) {
  padding: 4px 10px;
  overflow: hidden;
}

.inline-date {
  --el-date-editor-width: 100%;

  width: 100%;
  max-width: 100%;
}

.plain-date,
.drawer-plain-date,
.remark-text {
  color: var(--el-text-color-regular);
  line-height: 24px;
}

.remark-text {
  white-space: pre-wrap;
  word-break: break-word;
}

.drawer-header-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 10px;
  align-items: center;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 20px;
}

.drawer-header-facts span {
  min-width: 0;
  overflow-wrap: anywhere;
}

.drawer-header-facts .is-type {
  padding: 0 7px;
  color: #4e5969;
  font-weight: 500;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-light);
  border-radius: 5px;
}

.create-types {
  display: flex;
  flex-direction: column;
  gap: 10px;
  align-items: stretch;
}

.create-types :deep(.el-radio) {
  height: auto;
  margin-right: 0;
  padding: 10px 14px;
}

.create-types :deep(.el-radio__label) {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.create-type-label {
  font-weight: 600;
}

.create-type-hint {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  font-weight: 400;
  white-space: normal;
}

.drawer-field-stack {
  width: 100%;
  min-width: 0;
}

.source-link.is-link {
  cursor: pointer;
}

.source-link.is-link :deep(.el-input) {
  pointer-events: none;
}

.source-link-action {
  color: var(--el-color-primary);
  font-size: 12px;
  font-weight: 600;
}

.synthesis-match-box {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 6px;
}

.synthesis-match-hint {
  margin: 0;
  font-size: 12px;
  line-height: 1.4;
  color: var(--el-text-color-secondary);
}

.synthesis-match-item {
  min-width: 0;
  overflow-wrap: anywhere;
  padding: 4px 8px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 4px;
  background: var(--el-fill-color-blank);
  color: var(--el-text-color-regular);
  font-size: 12px;
  line-height: 1.4;
  text-align: left;
  cursor: pointer;
}

.synthesis-match-item:hover {
  border-color: var(--el-border-color);
  background: var(--el-fill-color-light);
}

html.dark .drawer-header-facts .is-type {
  color: var(--el-text-color-regular);
}

.handoff-sheet {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 12px;
}

.handoff-sheet-label {
  flex: none;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.handoff-sheet-name {
  min-width: 0;
  overflow-wrap: anywhere;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  font-size: 13px;
  cursor: pointer;
}
</style>
