<template>
  <div class="workbench-list-page legacy-workbench-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <AdvancedOpsBar v-if="!isExcelMode" v-model="showAdvancedOps">
      <ElButton @click="showAdvancedOps = false; openColumnPicker()">显示字段</ElButton>
    </AdvancedOpsBar>
    <WorkbenchPageHeader
      title="发现旧工作台"
      :subtitle="`千鼠万抗 Beacon 上机记录。${isExcelMode ? '选中单元格后可复制。' : '悬停查看省略内容，右键复制整格。'}${canEdit ? '双击单元格编辑。' : '当前只读。'}`"
      :total="total"
    />
    <div class="filter-strip list-filter-controls">
      <ElInput
        v-for="(label, key) in filterFields"
        :key="key"
        v-model="listQuery[key]"
        class="filter-field"
        clearable
        v-bind="headerTop(key, label)"
        :aria-label="label"
        @keyup.enter="!$event.isComposing && handleFilter()"
        @clear="handleFilter"
      />
      <div class="list-filter-actions">
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
        <button
          v-if="!isExcelMode"
          type="button"
          class="list-advanced-trigger"
          :class="{ 'is-active': showAdvancedOps }"
          :aria-expanded="showAdvancedOps"
          title="高级操作"
          @click="showAdvancedOps = !showAdvancedOps"
        >
          <ElIcon><Tools /></ElIcon>
        </button>
        <ElButton class="list-filter-action-button" type="primary" :icon="Search" title="右键清空筛选" @click="handleFilter" @contextmenu.prevent="reset">查询</ElButton>
        <ElButton class="list-filter-action-button" :icon="Refresh" @click="reset">重置</ElButton>
      </div>
      <WorkbenchViewToggle
        :model-value="viewMode"
        @toggle="toggleViewMode"
        @reset-columns="resetSheetColumnOrder"
      />
    </div>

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
          pin-last=""
          picker-hint="勾选工作台显示的字段，拖动可调序，点字段后的圆点切换字体颜色。Excel 列序单独保存。"
          :place-missing-after="placeMissingAfter"
          :columns="workbenchColumns"
          :data="list"
          border
          stripe
          fit
          size="large"
          class="list-data-table"
          row-key="id"
          empty-text="还没有旧上机记录"
          :header-menu-states="headerMenuStates"
          :cell-class-name="legacyCellClassName"
          :tooltip-formatter="({ cellValue }) => String(cellValue ?? '')"
          :tooltip-options="{ popperClass: 'legacy-cell-tooltip' }"
          @header-menu="openHeaderMenu"
          @cell-contextmenu="copyWorkbenchCell"
          @cell-dblclick="onWorkbenchCellDblclick"
        >
          <template v-for="col in workbenchColumns" :key="col.key" #[col.key]="{ row }">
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
        </WorkbenchDataTable>
        <WorkbenchSheet v-else empty-text="还没有旧上机记录" />
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
  </div>
</template>

<script>
import { Refresh, Search, Tools } from '@element-plus/icons-vue'
import { ElButton, ElIcon, ElInput, ElMessage } from 'element-plus'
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
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderMenu,
  WorkbenchPageHeader,
  WorkbenchSheet,
  WorkbenchTableCard,
  WorkbenchViewToggle,
  createColumnOrder,
  defineFields,
  headerMenuColumns,
  sheetColumns,
  workbenchCrudMixin,
  workbenchDrawerMixin,
  workbenchExcelMixin,
  workbenchHeaderMenuMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { copyToClipboard } from '#/utils/clipboard'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'

const topText = (query) => ({ type: 'text', values: 'all', top: { query, kind: 'contains' } })

function column(label, width, max, header = { type: 'text', values: 'recent' }) {
  return {
    label,
    type: 'text',
    header,
    max,
    list: { width, show: true },
    sheet: { width },
  }
}

// 这三列全文换行，编辑用多行。别的列仍是单行省略。
function wrapColumn(label, width, max) {
  return {
    label,
    type: 'textarea',
    header: { type: 'text', values: 'recent' },
    max,
    list: { width, show: true },
    sheet: { width, wrap: true, edit: 'textarea' },
  }
}

const WRAP_KEYS = new Set(['positive_cell_count', 'plate_no', 'corrected_plate_no'])

// 级别（grade）只留在库和接口里，两个视图都不显示，保存也不接收。
const FIELDS = defineFields({
  project_level: column('项目等级', 96, 64),
  project_code: column('项目编号', 120, 64),
  target_name: column('靶点', 88, 128, topText('target_name')),
  run_on: column('上机日期', 108, 32, { type: 'date', values: 'all', top: { query: 'run_on', kind: 'contains' } }),
  mouse_type: column('鼠型', 120, 128, topText('mouse_type')),
  screening_method: column('筛选方式', 120, 64),
  pm: column('PM', 88, 64, topText('pm')),
  mouse_count: column('只数', 64, 32),
  immune_antigen: column('免疫用抗原', 140, 1000),
  mouse_id: column('小鼠ID', 140, 1000),
  serum_titer: column('血清效价', 100, 500),
  boost_time: column('冲击免疫时间', 120, 64),
  titer_cell_provider: column('效价冲击细胞提供人', 140, 64),
  boost_method: column('冲击免方式', 120, 500),
  spleen_method: column('脾脏处理方式', 120, 255),
  run_cell_provider: column('上机细胞/提供人', 130, 500),
  screening_antigen: column('筛选抗原', 120, 1000),
  positive_cell_count: wrapColumn('阳性细胞数', 110, 1000),
  plate_no: wrapColumn('板号', 110, 500),
  corrected_plate_no: wrapColumn('校正板号', 120, 500),
  rna: column('RNA', 88, 255),
  cdna_stored: column('cDNA板是否已入库', 140, 64),
  pcr_stored: column('PCR板是否已入库', 130, 32),
  single_cell_owner: column('单细胞负责人', 110, 64),
  remark: {
    label: '备注',
    type: 'textarea',
    header: { type: 'text', values: 'search' },
    list: { width: 120, show: true },
    sheet: { width: 120 },
  },
  sequencing_uploaded: column('测序结果是否上传', 140, 32),
})

const HEADER_MENU_COLUMNS = headerMenuColumns(FIELDS)
const EXCEL_KEYS = Object.keys(FIELDS)
const SHEET_COLUMNS = sheetColumns(FIELDS, EXCEL_KEYS)
// 列序键不换。旧缓存没有项目编号时贴在项目等级右边，没有校正板号时仍贴在板号右边。
const PLACE_MISSING_AFTER = Object.freeze({
  project_code: 'project_level',
  corrected_plate_no: 'plate_no',
})
const SHEET_COLUMN_ORDER = createColumnOrder('discoveryLegacyWorkbenchColumnOrder', SHEET_COLUMNS, {
  placeMissingAfter: PLACE_MISSING_AFTER,
})

// 工作台视图单独记列序，避免被整表的旧顺序打乱。顺序按苏正凤的图，项目编号紧挨项目等级。
const WORKBENCH_KEYS = [
  'project_level',
  'project_code',
  'target_name',
  'run_on',
  'mouse_type',
  'pm',
  'screening_method',
  'mouse_count',
  'immune_antigen',
  'screening_antigen',
  'positive_cell_count',
  'plate_no',
  'corrected_plate_no',
]
const WORKBENCH_COLUMNS = WORKBENCH_KEYS.map((key) => {
  const field = FIELDS[key]
  return {
    key,
    label: field.label,
    prop: key,
    width: field.list.width,
    defaultVisible: true,
    showOverflowTooltip: !WRAP_KEYS.has(key),
  }
})

function emptyQuery() {
  return {
    page: 1,
    limit: 20,
    target_name: '',
    run_on: '',
    mouse_type: '',
    pm: '',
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
    ElIcon,
    ElInput,
    Tools,
    WorkbenchDataTable,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderMenu,
    WorkbenchPageHeader,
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
    return { Refresh, Search }
  },
  data() {
    return {
      showAdvancedOps: false,
      viewPrefsStorageKey: 'discoveryLegacyWorkbenchViewColumnOrder',
      placeMissingAfter: PLACE_MISSING_AFTER,
      excelRowSelectKey: 'id',
      loading: false,
      list: [],
      total: 0,
      filterFields: { target_name: '靶点', run_on: '上机日期', mouse_type: '鼠型', pm: 'PM' },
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
    workbenchColumns() {
      return WORKBENCH_COLUMNS
    },
    editorSections() {
      return []
    },
  },
  mounted() {
    this.getList()
  },
  methods: {
    buildQuery() {
      const payload = { ...this.listQuery }
      const filters = this.headerFilterPayload()
      if (filters.length) payload.field_filters = filters
      return payload
    },
    headerTopState(key) {
      // 顶部可输入旧日期片段，不能强行填进表头的日期选择器。
      if (key === 'run_on' && this.listQuery.run_on) return { hint: this.listQuery.run_on }
      return workbenchHeaderMenuMixin.methods.headerTopState.call(this, key)
    },
    reset() {
      this.listQuery = { ...emptyQuery(), limit: this.listQuery.limit }
      this.clearHeaderFilters()
      this.persistListFilters()
      this.getList()
    },
    // 靶点名称不要连带靶点编号。这页没有编号列，也没有人员列。
    drawerValueKeys(key) {
      return [key]
    },
    loadAllUserOptions() {},
    async saveRowField(row, field) {
      if (!this.canEdit || !row?.id || !FIELDS[field]) return null
      if (!this.normalizeDrawerValue(row, field)) return null
      const fields = this.drawerValueKeys(field)
      if (this.rowFieldsUnchanged(row, fields)) return row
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
      if (this.isWrapColumn(key)) names.push('legacy-wrap-cell')
      if (this.canEdit && FIELDS[key]) names.push('is-legacy-editable')
      return names.join(' ')
    },
    onWorkbenchCellDblclick(row, column, _cell, event) {
      if (event?.target?.closest?.('input, textarea, .legacy-cell-editor')) return
      this.beginWorkbenchCell(row, this.legacyColumnKey(column))
    },
    async copyWorkbenchCell(row, column, _cell, event) {
      const key = this.legacyColumnKey(column)
      if (!WORKBENCH_KEYS.includes(key) || this.isEditingCell(row, key)) return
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

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.filter-field {
  width: min(160px, 100%);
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
