<template>
  <div class="workbench-list-page legacy-workbench-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <AdvancedOpsBar v-model="showAdvancedOps">
      <template #actions>
        <ElButton v-if="!isExcelMode" @click="showAdvancedOps = false; openColumnPicker()">显示字段</ElButton>
        <ElButton @click="showAdvancedOps = false; resetSheetColumnOrder()">
          {{ isExcelMode ? '恢复默认列序' : '恢复默认列序和显示字段' }}
        </ElButton>
      </template>
    </AdvancedOpsBar>
    <WorkbenchPageHeader
      title="发现旧工作台"
      :subtitle="pageSubtitle"
      :total="total"
    />
    <WorkbenchKeywordFilter
      v-model="listQuery.target_name"
      v-model:advanced="showAdvancedOps"
      :class="{ 'is-target-header-filtered': Boolean(headerFilters.target_name) }"
      v-bind="quickFilterBind"
      advanced-title="高级操作"
      :placeholder="headerTop('target_name', '靶点').placeholder"
      title="靶点：包含查询"
      @search="handleFilter"
      @reset="reset"
    >
      <template #conditions>
        <ElInput
          v-model="listQuery.run_on"
          class="legacy-date-field"
          clearable
          v-bind="headerTop('run_on', '上机日期')"
          aria-label="上机日期"
          title="支持 2022-09-07、2022-09 或旧格式 09-07-22"
          @keydown.enter="!$event.isComposing && $event.keyCode !== 229 && handleFilter()"
          @clear="handleFilter"
        />
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
      </template>
      <WorkbenchViewToggle
        :model-value="viewMode"
        @toggle="toggleViewMode"
        @reset-columns="resetSheetColumnOrder"
      />
    </WorkbenchKeywordFilter>

    <WorkbenchTableCard
      :query="listQuery"
      :total="total"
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
          pin-first=""
          pin-last="actions"
          picker-hint="勾选工作台显示的字段，拖动可调序，点字段后的圆点切换字体颜色。Excel 列序单独保存。"
          :place-missing-after="placeMissingAfter"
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
          :empty-text="hasListConditions ? '没有符合条件的旧上机记录' : '还没有旧上机记录'"
          :row-class-name="workbenchRowClassName"
          :header-menu-states="headerMenuStates"
          :cell-class-name="legacyCellClassName"
          :tooltip-formatter="({ cellValue }) => String(cellValue ?? '')"
          :tooltip-options="{ popperClass: 'legacy-cell-tooltip' }"
          @header-menu="openHeaderMenu"
          @row-click="onLegacyRowClick"
          @cell-contextmenu="copyWorkbenchCell"
          @cell-dblclick="onWorkbenchCellDblclick"
        >
          <template v-for="col in dataColumns" :key="col.key" #[col.key]="{ row }">
            <ElInput
              v-if="isEditingCell(row, col.key)"
              v-model="editingCell.text"
              class="legacy-cell-editor"
              :class="{ 'is-wrap': isWrapColumn(col.key) }"
              :type="isWrapColumn(col.key) ? 'textarea' : 'text'"
              :autosize="isWrapColumn(col.key) ? { minRows: 1, maxRows: 8 } : false"
              :resize="isWrapColumn(col.key) ? 'none' : undefined"
              size="small"
              @blur="commitWorkbenchCell(row, col.key)"
              @keydown="onWorkbenchCellKeydown($event, col.key)"
            />
            <span
              v-else
              class="legacy-cell"
              :class="{ 'is-editable': canEdit, 'is-wrap': isWrapColumn(col.key) }"
              @dblclick.stop="beginWorkbenchCell(row, col.key)"
            >{{ row[col.key] }}</span>
          </template>
          <template #actions="{ row }">
            <WorkbenchRowActionGroup>
              <ElButton
                class="list-table-action-btn"
                type="primary"
                plain
                :icon="Document"
                @click.stop="openDrawer(row)"
              >详情</ElButton>
            </WorkbenchRowActionGroup>
          </template>
        </WorkbenchDataTable>
        <WorkbenchSheet v-else :empty-text="hasListConditions ? '没有符合条件的旧上机记录' : '还没有旧上机记录'" />
      </div>
    </WorkbenchTableCard>
    <WorkbenchDrawer
      v-model="drawerVisible"
      compact-detail
      size="min(560px, 100vw)"
      label-width="96px"
      title-mark
      :title="drawerTitle"
      :meta="drawerMeta"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      @shift="shiftEditor"
    >
      <template #field="{ field }">
        <WorkbenchDrawerField v-if="canEdit" :key="editingRow.id" v-bind="drawerFieldBind(field)" />
        <span v-else class="drawer-readonly">{{ drawerDisplayText(field.key) }}</span>
      </template>
    </WorkbenchDrawer>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
  </div>
</template>

<script>
import { Document } from '@element-plus/icons-vue'
import { ElButton, ElInput, ElMessage } from 'element-plus'
import { useUserStore } from '@vben/stores'

import AdvancedOpsBar from '#/components/AdvancedOpsBar.vue'
import {
  LEGACY_WORKBENCH_EDIT,
  batchSaveLegacyWorkbench,
  fetchLegacyWorkbenchColumnValues,
  fetchLegacyWorkbenchList,
  saveLegacyWorkbench,
} from '#/api/discoveryLegacy'
import {
  WorkbenchDataTable,
  WorkbenchDrawer,
  WorkbenchDrawerField,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderMenu,
  WorkbenchKeywordFilter,
  WorkbenchPageHeader,
  WorkbenchRowActionGroup,
  WorkbenchSheet,
  WorkbenchTableCard,
  WorkbenchViewToggle,
  createColumnOrder,
  defineFields,
  editorSections,
  headerMenuColumns,
  sheetColumns,
  workbenchCrudMixin,
  useDrawerRouteGuard,
  workbenchDrawerMixin,
  workbenchExcelMixin,
  workbenchHeaderMenuMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { copyToClipboard } from '#/utils/clipboard'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'

const topContains = (query, values = 'all') => ({ type: 'text', values, top: { query, kind: 'contains', viaHeader: true } })
const topCodes = (query) => ({ type: 'text', values: 'recent', top: { query, kind: 'codes', viaHeader: true } })
const topSelect = (query) => ({ type: 'text', values: 'all', top: { query, viaHeader: true } })

function column(label, listMinWidth, sheetWidth, max, show = true, header = { type: 'text', values: 'recent' }) {
  return {
    label,
    type: 'text',
    header,
    max,
    list: { minWidth: listMinWidth, show },
    sheet: { width: sheetWidth },
  }
}

// 这三列全文换行，编辑用多行。别的列仍是单行省略。
function wrapColumn(label, listMinWidth, sheetWidth, max, header = { type: 'text', values: 'recent' }) {
  return {
    label,
    type: 'textarea',
    header,
    max,
    list: { minWidth: listMinWidth, show: true },
    sheet: { width: sheetWidth, wrap: true, edit: 'textarea' },
  }
}

const WRAP_KEYS = new Set(['positive_cell_count', 'plate_no', 'corrected_plate_no'])

// 级别（grade）只留在库和接口里，两个视图和详情抽屉都不显示，保存也不接收。
const FIELDS = defineFields({
  project_level: column('项目等级', 96, 96, 64, true, { type: 'text', values: 'all' }),
  project_code: column('项目编号', 98, 120, 64, true, topCodes('project_code')),
  target_name: column('靶点', 88, 88, 128, true, { type: 'text', values: 'all', top: { query: 'target_name', kind: 'contains' } }),
  run_on: column('上机日期', 108, 108, 32, true, { type: 'date', values: 'all', top: { query: 'run_on', kind: 'contains' } }),
  mouse_type: column('鼠型', 106, 120, 128, true, topContains('mouse_type')),
  screening_method: column('筛选方式', 104, 120, 64, true, topSelect('screening_method')),
  pm: column('PM', 78, 88, 64, true, topContains('pm')),
  mouse_count: column('只数', 70, 64, 32, true),
  immune_antigen: column('免疫用抗原', 122, 140, 1000, true),
  mouse_id: column('小鼠ID', 136, 140, 1000, false),
  serum_titer: column('血清效价', 140, 100, 500, false),
  boost_time: column('冲击免疫时间', 122, 120, 64, false),
  titer_cell_provider: column('效价冲击细胞提供人', 162, 140, 64, false, { type: 'text', values: 'all' }),
  boost_method: column('冲击免方式', 136, 120, 500, false),
  spleen_method: column('脾脏处理方式', 128, 120, 255, false, { type: 'text', values: 'all' }),
  run_cell_provider: column('上机细胞/提供人', 152, 130, 500, false),
  screening_antigen: column('筛选抗原', 116, 120, 1000, true),
  positive_cell_count: wrapColumn('阳性细胞数', 118, 110, 1000),
  plate_no: wrapColumn('板号', 172, 110, 500, topContains('plate_no', 'recent')),
  corrected_plate_no: wrapColumn('校正板号', 148, 120, 500),
  rna: column('RNA', 96, 88, 255, false),
  cdna_stored: column('cDNA板是否已入库', 156, 140, 64, false, { type: 'text', values: 'all' }),
  pcr_stored: column('PCR板是否已入库', 148, 130, 32, false, { type: 'text', values: 'all' }),
  single_cell_owner: column('单细胞负责人', 118, 110, 64, true, { type: 'text', values: 'all' }),
  remark: {
    label: '备注',
    type: 'textarea',
    header: { type: 'text', values: 'search' },
    list: { minWidth: 160, show: false },
    sheet: { width: 120 },
  },
  sequencing_uploaded: column('测序结果是否上传', 148, 140, 32, false, { type: 'text', values: 'all' }),
})

const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)
const EXCEL_KEYS = Object.keys(FIELDS)
const SHEET_COLUMNS = sheetColumns(FIELDS, EXCEL_KEYS)
// 列序键不换。旧缓存没有项目编号时贴在项目等级右边，没有校正板号时仍贴在板号右边。
const SHEET_PLACE_MISSING_AFTER = Object.freeze({
  project_code: 'project_level',
  corrected_plate_no: 'plate_no',
})
const WORKBENCH_PLACE_MISSING_AFTER = Object.freeze({
  project_code: 'project_level',
  single_cell_owner: 'pm',
  corrected_plate_no: 'plate_no',
})
const SHEET_COLUMN_ORDER = createColumnOrder('discoveryLegacyWorkbenchColumnOrder', SHEET_COLUMNS, {
  placeMissingAfter: SHEET_PLACE_MISSING_AFTER,
})

// 工作台默认展示核心列，其余辅助和长文本列进详情抽屉，也可在「显示字段」按需勾选。
const DEFAULT_WORKBENCH_KEYS = [
  'project_level',
  'project_code',
  'target_name',
  'run_on',
  'mouse_type',
  'pm',
  'single_cell_owner',
  'screening_method',
  'mouse_count',
  'immune_antigen',
  'screening_antigen',
  'positive_cell_count',
  'plate_no',
  'corrected_plate_no',
]
const WORKBENCH_KEYS = [
  ...DEFAULT_WORKBENCH_KEYS,
  ...EXCEL_KEYS.filter(key => !DEFAULT_WORKBENCH_KEYS.includes(key)),
]
const DATA_COLUMNS = WORKBENCH_KEYS.map((key) => {
  const field = FIELDS[key]
  return {
    key,
    label: field.label,
    prop: key,
    minWidth: field.list.minWidth,
    defaultVisible: Boolean(field.list.show),
    showOverflowTooltip: !WRAP_KEYS.has(key),
  }
})
const LEGACY_ACTIONS_COLUMN = Object.freeze({
  key: 'actions',
  label: '操作',
  defaultVisible: true,
  width: 88,
  align: 'center',
  className: 'action-column-cell',
  fixed: 'right',
})
const WORKBENCH_COLUMNS = [...DATA_COLUMNS, LEGACY_ACTIONS_COLUMN]

const EDITOR_SECTIONS = editorSections(FIELDS, [
  {
    title: '基础信息',
    fields: [
      'project_level',
      'project_code',
      'target_name',
      'run_on',
      'mouse_type',
      'screening_method',
      'pm',
      'single_cell_owner',
    ],
  },
  {
    title: '动物与样本',
    fields: [
      'mouse_count',
      'boost_time',
      'titer_cell_provider',
      'spleen_method',
      { key: 'mouse_id', type: 'textarea', wide: true },
      { key: 'immune_antigen', type: 'textarea', wide: true },
      { key: 'serum_titer', type: 'textarea', wide: true },
      { key: 'boost_method', type: 'textarea', wide: true },
      { key: 'run_cell_provider', type: 'textarea', wide: true },
    ],
  },
  {
    title: '板号与归档',
    fields: [
      { key: 'screening_antigen', type: 'textarea', wide: true },
      { key: 'positive_cell_count', wide: true },
      { key: 'plate_no', wide: true },
      { key: 'corrected_plate_no', wide: true },
      'rna',
      'cdna_stored',
      'pcr_stored',
      'sequencing_uploaded',
      { key: 'remark', wide: true },
    ],
  },
])

function emptyQuery() {
  return {
    page: 1,
    limit: 20,
    target_name: '',
    project_code: '',
    run_on: '',
    mouse_type: '',
    screening_method: '',
    pm: '',
    plate_no: '',
    sort_field: '',
    sort_dir: '',
  }
}

export default {
  name: 'DiscoveryLegacyWorkbench',
  listFilterKey: 'discoveryLegacyWorkbench',
  components: {
    AdvancedOpsBar,
    ElButton,
    ElInput,
    WorkbenchDataTable,
    WorkbenchDrawer,
    WorkbenchDrawerField,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderMenu,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchRowActionGroup,
    WorkbenchSheet,
    WorkbenchTableCard,
    WorkbenchViewToggle,
  },
  mixins: [
    workbenchExcelMixin,
    workbenchDrawerMixin,
    workbenchCrudMixin,
    listPageMixin,
    workbenchHeaderMenuMixin,
    listTableLockMixin,
  ],
  workbenchFields: FIELDS,
  workbenchApi: {
    list: fetchLegacyWorkbenchList,
    columnValues: fetchLegacyWorkbenchColumnValues,
    save: saveLegacyWorkbench,
    saveBatch: batchSaveLegacyWorkbench,
    errors: {
      load: { default: '加载发现旧工作台失败' },
      save: { default: '保存失败' },
    },
  },
  workbenchSheet: { columns: SHEET_COLUMNS, order: SHEET_COLUMN_ORDER },
  setup() {
    useDrawerRouteGuard()
    return { Document }
  },
  data() {
    return {
      showAdvancedOps: false,
      viewPrefsStorageKey: 'discoveryLegacyWorkbenchViewColumnOrder',
      placeMissingAfter: WORKBENCH_PLACE_MISSING_AFTER,
      excelRowSelectKey: 'id',
      loading: false,
      list: [],
      total: 0,
      listQuery: emptyQuery(),
      headerMenuColumns: HEADER_MENU_COLUMNS,
      editingCell: null,
      // 这三列要按内容撑开行高。固定行高加纵向虚拟滚动会把换行裁掉。
      sheetCellConfig: Object.freeze({}),
      sheetVirtualYConfig: Object.freeze({ enabled: false }),
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, LEGACY_WORKBENCH_EDIT)
    },
    pageSubtitle() {
      if (this.isExcelMode) {
        return `千鼠万抗 Beacon 上机记录。${this.canEdit ? '选中单元格可复制，双击或粘贴编辑。' : '当前只读，选中单元格可复制。'}`
      }
      return this.canEdit
        ? '千鼠万抗 Beacon 上机记录。点详情看全部字段，右键复制整格，双击或进详情编辑。'
        : '千鼠万抗 Beacon 上机记录。当前只读，点行或详情看全部字段，右键复制整格。'
    },
    dataColumns() {
      return DATA_COLUMNS
    },
    workbenchColumns() {
      return WORKBENCH_COLUMNS
    },
    editorSections() {
      return EDITOR_SECTIONS
    },
    drawerTitle() {
      const row = this.editingRow
      if (!row) return '记录详情'
      return row.project_code || row.target_name || '记录详情'
    },
    drawerMeta() {
      const row = this.editingRow
      if (!row) return ''
      return [row.project_code ? row.target_name : '', row.run_on, row.mouse_type, row.pm]
        .filter(Boolean)
        .join(' · ')
    },
  },
  mounted() {
    this.getList()
  },
  activated() {
    if (this.listLoaded && this.isListDataStale()) this.getList()
  },
  methods: {
    prepareRouteLeave() {
      return this.flushAllEdits()
    },
    finishRouteLeave() {
      this.showAdvancedOps = false
      this.discardDrawer()
    },
    onDocumentPointerDown(event) {
      if (this.$el?.contains(event.target)) workbenchDrawerMixin.methods.onDocumentPointerDown.call(this, event)
    },
    buildQuery() {
      return this.buildHeaderQuery()
    },
    headerTopState(key) {
      // 顶部可输入旧日期片段，不能强行填进表头的日期选择器。
      if (key === 'run_on' && this.listQuery.run_on) return { hint: this.listQuery.run_on }
      return workbenchHeaderMenuMixin.methods.headerTopState.call(this, key)
    },
    reset() {
      this.closeHeaderMenu()
      this.listQuery = { ...emptyQuery(), limit: this.listQuery.limit }
      this.clearHeaderFilters()
      this.persistListFilters()
      this.getList()
    },
    canEditField(row, key) {
      return Boolean(this.canEdit && row?.id && FIELDS[key])
    },
    drawerDisplayText(key) {
      const text = String(this.editingRow?.[key] ?? '')
      return text || '—'
    },
    // 靶点名称不要连带靶点编号。这页没有编号列，也没有人员列。
    drawerValueKeys(key) {
      return [key]
    },
    loadAllUserOptions() {},
    flushDrawer() {
      const active = typeof document !== 'undefined' ? document.activeElement : null
      if (active instanceof HTMLElement && active.closest('.legacy-cell-editor')) {
        active.blur()
      }
      return workbenchDrawerMixin.methods.flushDrawer.call(this)
    },
    async saveRowField(row, field) {
      if (!this.canEditField(row, field)) return
      if (!this.normalizeDrawerValue(row, field)) return
      const fields = this.drawerValueKeys(field)
      if (this.rowFieldsUnchanged(row, fields)) return
      return this.submitRowFields(row, fields)
    },
    isEditingCell(row, key) {
      const editing = this.editingCell
      return Boolean(editing && row && editing.id === row.id && editing.key === key)
    },
    legacyColumnKey(column) {
      return column?.columnKey || column?.property || ''
    },
    isWrapColumn(key) {
      return WRAP_KEYS.has(key)
    },
    // 空格子没有文字，span 高度是 0，双击落在格子空白处到不了文字。有编辑权限时整格都显示可写。
    legacyCellClassName({ column }) {
      const key = this.legacyColumnKey(column)
      const names = []
      if (key === 'actions') names.push('action-column-cell')
      if (this.isWrapColumn(key)) names.push('legacy-wrap-cell')
      if (this.canEdit && FIELDS[key]) names.push('is-legacy-editable')
      return names.join(' ')
    },
    onLegacyRowClick(row, column, event) {
      const key = this.legacyColumnKey(column)
      if (key === 'actions' || this.workbenchRowClickIgnored(event) || event?.detail > 1 || this.editingCell) return
      // 编辑者用「详情」和抽屉导航切换，双击前的第一次单击不要换掉抽屉。
      if (!this.canEdit) this.openDrawer(row)
    },
    onWorkbenchCellDblclick(row, column, _cell, event) {
      if (event?.target?.closest?.('input, textarea, .legacy-cell-editor')) return
      this.beginWorkbenchCell(row, this.legacyColumnKey(column))
    },
    async copyWorkbenchCell(row, column, _cell, event) {
      const key = this.legacyColumnKey(column)
      if (!FIELDS[key] || this.isEditingCell(row, key)) return
      const text = String(row[key] ?? '')
      if (!text) return
      event.preventDefault()
      if (await copyToClipboard(text)) ElMessage.success('已复制整格内容')
      else ElMessage.warning('复制失败，请选中文字后手动复制')
    },
    beginWorkbenchCell(row, key) {
      if (!this.canEdit || !row?.id || !FIELDS[key]) return
      if (this.isEditingCell(row, key)) return
      this.editingCell = { id: row.id, key, text: row[key] == null ? '' : String(row[key]) }
      this.$nextTick(() => {
        const editor = this.$el.querySelector('.legacy-cell-editor textarea, .legacy-cell-editor input')
        editor?.focus()
        if (editor && editor.tagName !== 'TEXTAREA') editor.select?.()
      })
    },
    onWorkbenchCellKeydown(event, key) {
      if (event.isComposing || event.keyCode === 229) return
      if (event.key === 'Escape') {
        this.editingCell = null
        return
      }
      if (event.key !== 'Enter') return
      // 多行格的回车留在格子里。不要 preventDefault，否则插不进换行。
      if (this.isWrapColumn(key)) {
        if (event.ctrlKey || event.metaKey) {
          event.preventDefault()
          event.target.blur()
          return
        }
        event.stopPropagation()
        return
      }
      event.target.blur()
    },
    async commitWorkbenchCell(row, key) {
      const editing = this.editingCell
      if (!editing || !row || editing.id !== row.id || editing.key !== key) return
      this.editingCell = null
      if (!this.canEdit) return
      const result = this.coerceSheetValue(key, editing.text, row)
      if (!result.ok) {
        ElMessage.warning(this.sheetValidationMessage(key, result.reason))
        return
      }
      if (this.sameSheetValue(key, result.value, row[key])) return
      row[key] = result.value
      await this.persistRow(row, key)
    },
  },
}
</script>

<style src="#/components/workbench/workbenchDrawer.css"></style>
<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.legacy-workbench-page :deep(.filter-keyword) {
  width: min(168px, 100%);
}

@media (min-width: 701px) {
  .legacy-workbench-page :deep(.quick-field) {
    width: 120px;
  }
}

.legacy-workbench-page :deep(.is-target-header-filtered .filter-keyword .el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--el-color-primary-light-5) inset;
}

.legacy-workbench-page :deep(.is-target-header-filtered .filter-keyword input::placeholder) {
  color: var(--el-color-primary);
}

.legacy-date-field {
  width: min(150px, 100%);
}

.legacy-cell {
  user-select: text;
}

:global(.el-popper.legacy-cell-tooltip) {
  max-width: min(480px, 90vw);
  max-height: 60vh;
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  user-select: text;
}

.legacy-cell.is-wrap {
  display: block;
  min-height: 23px;
  overflow: visible;
  line-height: 1.4;
  text-overflow: unset;
  white-space: pre-wrap;
  word-break: break-word;
  overflow-wrap: anywhere;
}

.legacy-workbench-page :deep(td.legacy-wrap-cell > .cell) {
  overflow: visible;
  line-height: 1.4;
  text-overflow: unset;
  white-space: pre-wrap;
  word-break: break-word;
}

.legacy-cell-editor.is-wrap :deep(textarea) {
  line-height: 1.4;
  white-space: pre-wrap;
}

.legacy-workbench-page :deep(.vxe-body--row) {
  height: auto !important;
}

.legacy-workbench-page :deep(.vxe-body--column.sheet-wrap-cell) {
  height: auto !important;
  vertical-align: top;
}

.legacy-workbench-page :deep(.vxe-body--column.sheet-wrap-cell > .vxe-cell),
.legacy-workbench-page :deep(.vxe-body--column.sheet-wrap-cell > .vxe-cell > .vxe-cell--wrapper) {
  max-height: none !important;
  height: auto !important;
  overflow: visible !important;
  line-height: 1.4;
  text-overflow: clip !important;
  white-space: pre-wrap !important;
  word-break: break-word;
  overflow-wrap: anywhere;
}

.legacy-cell.is-editable,
.legacy-workbench-page :deep(td.is-legacy-editable) {
  cursor: text;
}

.legacy-cell-editor {
  width: 100%;
}
</style>
