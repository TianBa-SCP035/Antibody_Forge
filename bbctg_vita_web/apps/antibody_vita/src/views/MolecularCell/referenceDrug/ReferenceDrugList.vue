<template>
  <div
    class="workbench-list-page reference-drug-page"
    :class="{ 'is-list-table-locked': listTableLocked }"
    @click.capture="detailSession.guardListAction"
    @keydown.enter.capture="detailSession.guardListAction"
  >
    <AdvancedOpsBar v-model="showAdvancedOps">
      <template #actions>
        <ElButton v-if="!isExcelMode" @click="showAdvancedOps = false; openColumnPicker()">显示字段</ElButton>
        <ElButton @click="downloadTemplate" title="下载六列导入模板">下载模板</ElButton>
        <ElUpload
          v-if="canEdit"
          class="ops-upload"
          accept=".xlsx"
          :show-file-list="false"
          :disabled="importing"
          :http-request="uploadSheet"
        >
          <ElButton :icon="Upload" :loading="importing" title="按模板逐行新建等待合成记录（单次最多 2000 行），与当前列表勾选无关">批量上传</ElButton>
        </ElUpload>
      </template>
    </AdvancedOpsBar>
    <WorkbenchPageHeader
      title="对照药合成"
      :subtitle="isExcelMode ? '已展开全部字段，点击详情查看记录。' : '按编号、靶点或名称查询合成记录，点击行查看详情。'"
      :total="total"
    >
      <ElButton :icon="Download" :loading="exporting" :disabled="loading || !selectedRows.length" :title="selectedRows.length ? `仅下载本页已勾选的 ${selectedRows.length} 条记录` : '请先在本页勾选要下载的记录，翻页或重查会清空勾选'" @click="downloadList">
        下载所选{{ selectedRows.length ? `（${selectedRows.length}）` : '' }}
      </ElButton>
      <ElButton v-if="canEdit" type="primary" :icon="Plus" :loading="creating" @click="createRow">下单</ElButton>
    </WorkbenchPageHeader>

    <WorkbenchKeywordFilter
      v-model="listQuery.keyword"
      v-model:advanced="showAdvancedOps"
      v-bind="quickFilterBind"
      :advanced-title="canEdit ? '高级操作：模板与批量上传' : '高级操作：下载模板'"
      placeholder="名称 / 关键词"
      title="搜索内部编号、靶点、抗体名称、重链名称、轻链名称、下单人"
      @search="handleFilter"
      @reset="reset"
    >
      <template #conditions>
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
      @size-change="changePage(1, $event)"
      @current-change="changePage($event)"
    >
      <p class="list-scope-hint">勾选和「下载所选」仅限当前页记录，重新查询或翻页后清空勾选。</p>
      <div ref="listTableBody" class="list-table-body" @mousedown.capture="rememberRowPress">
        <WorkbenchDataTable
          v-if="viewMode === 'workbench'"
          dock-horizontal-bar
          ref="workbenchTable"
          selectable
          :storage-key="viewPrefsStorageKey"
          :columns="workbenchColumns"
          pin-first="ref_no"
          :pin-last="canManage ? 'actions' : ''"
          v-loading="loading"
          :height="listTableHeight"
          :data="list"
          size="large"
          border
          stripe
          row-key="id"
          class="list-data-table"
          style="width: 100%"
          :empty-text="hasListConditions ? '没有符合条件的对照药' : '还没有对照药'"
          :header-menu-states="headerMenuStates"
          :row-class-name="({ row }) => row.id === detailSession.rowId ? 'current-row' : ''"
          @header-menu="openHeaderMenu"
          @selection-change="onSelectionChange"
          @row-click="openRow"
        >
          <template #ref_no="{ row }">
            <button type="button" class="list-code-text is-clickable" @click.stop="openDetail(row, $event)">{{ row.ref_no }}</button>
          </template>
          <template #synthesis_started_at="{ row }">
            <span v-if="canManage && !row.synthesis_started_at && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampList(row, 'synthesis_started_at')">
              <ElButton class="list-table-action-btn" plain type="warning" :disabled="isStamping(row, 'synthesis_started_at')">开始</ElButton>
            </span>
            <span v-else>{{ row.synthesis_started_at || '-' }}</span>
          </template>
          <template #synthesis_ended_at="{ row }">
            <span v-if="canManage && !row.synthesis_ended_at" @mousedown.stop @click.stop="stampList(row, 'synthesis_ended_at')">
              <ElButton class="list-table-action-btn" plain type="success" :disabled="isStamping(row, 'synthesis_ended_at')">完成</ElButton>
            </span>
            <span v-else>{{ row.synthesis_ended_at || '' }}</span>
          </template>
          <template #status="{ row }">
            <WorkbenchStatusEditor :value="row.status" :type="statusTone(row.status)" :editable="false" />
          </template>
          <template v-if="canManage" #actions="{ row }">
            <WorkbenchRowActionGroup>
              <ElButton class="list-table-action-btn" type="danger" plain :icon="Delete" title="删除这一张对照药单"
                :disabled="Boolean(stamping[`${row.id}:delete`])" @mousedown.stop @click.stop="deleteRow(row)">删除</ElButton>
            </WorkbenchRowActionGroup>
          </template>
        </WorkbenchDataTable>
        <WorkbenchSheet
          v-else
          :empty-text="hasListConditions ? '没有符合条件的对照药' : '还没有对照药'"
          :actions-width="canManage ? 176 : 108"
          @checkbox-change="onSheetCheckbox"
          @checkbox-all="onSheetCheckbox"
        >
          <template #cell-ordered_at="{ row }">
            <span style="font-variant-numeric: tabular-nums">{{ row.ordered_at || '' }}</span>
          </template>
          <template #cell-synthesis_started_at="{ row }">
            <span v-if="canManage && !row.synthesis_started_at && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampList(row, 'synthesis_started_at')">
              <ElButton class="list-table-action-btn" plain type="warning" :disabled="isStamping(row, 'synthesis_started_at')">开始</ElButton>
            </span>
            <span v-else>{{ row.synthesis_started_at || '-' }}</span>
          </template>
          <template #cell-synthesis_ended_at="{ row }">
            <span v-if="canManage && !row.synthesis_ended_at" @mousedown.stop @click.stop="stampList(row, 'synthesis_ended_at')">
              <ElButton class="list-table-action-btn" plain type="success" :disabled="isStamping(row, 'synthesis_ended_at')">完成</ElButton>
            </span>
            <span v-else>{{ row.synthesis_ended_at || '' }}</span>
          </template>
          <template #cell-status="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
          </template>
          <template #actions="{ row }">
            <div class="sheet-actions" @mousedown.stop @click.stop @dblclick.stop>
              <ElButton
                class="list-table-action-btn"
                type="primary"
                plain
                :icon="View"
                @mousedown.stop
                @click.stop="openDetail(row)"
              >详情</ElButton>
              <ElButton
                v-if="canManage"
                class="list-table-action-btn"
                type="danger"
                plain
                :icon="Delete"
                title="删除这一张对照药单"
                :disabled="Boolean(stamping[`${row.id}:delete`])"
                @mousedown.stop
                @click.stop="deleteRow(row)"
              >删除</ElButton>
            </div>
          </template>
        </WorkbenchSheet>
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
    <WorkbenchDrawer
      compact-detail
      size="min(560px, 100vw)"
      label-width="92px"
      :model-value="!!editingRow"
      :title="editingRow?.ref_no || '对照药合成'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="editingIndex > 0"
      :has-next="editingIndex >= 0 && editingIndex < list.length - 1"
      :before-close="() => openDetail(null)"
      @shift="openDetail(list[editingIndex + $event])"
    >
      <template #title-side>
        <WorkbenchStatusEditor v-if="editingRow" :value="editingRow.status" :type="statusTone(editingRow.status)" :editable="false" />
      </template>
      <template #field="{ row, field }">
        <OrderListCell
          v-if="field.editable || field.detail"
          :key="`${row.id}:${field.key}`"
          v-model="row[field.key]"
          drawer
          :label="field.label"
          :editable="field.editable"
          :options="field.options"
          :maxlength="field.max"
          :detail="field.detail"
          :detail-session="detailSession"
          :save-detail="value => commitCell(row, field.key, value)"
          @commit="persistRow(row, field.key)"
        />
        <span v-else class="drawer-readonly">{{ row[field.key] || '—' }}</span>
      </template>
    </WorkbenchDrawer>
  </div>
</template>

<script>
import { Delete, Download, Plus, Upload, View } from '@element-plus/icons-vue'
import {
  ElButton,
  ElMessage,
  ElMessageBox,
  ElUpload,
} from 'element-plus'
import { useUserStore } from '@vben/stores'

import AdvancedOpsBar from '#/components/AdvancedOpsBar.vue'
import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { notifyApiError } from '#/api/errors'
import {
  batchSaveReferenceDrugs,
  deleteReferenceDrug,
  downloadReferenceDrugTemplate,
  exportReferenceDrugs,
  fetchReferenceDrugList,
  importReferenceDrugs,
  REFERENCE_DRUG_EDIT,
  saveReferenceDrug,
} from '#/api/molecularReferenceDrug'
import { coerceFieldValue } from '#/components/workbench/fieldSchema'
import {
  useDrawerRouteGuard,
  WorkbenchDataTable,
  WorkbenchDrawer,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderMenu,
  WorkbenchSheet,
  WorkbenchStatusEditor,
  WorkbenchViewToggle,
  workbenchExcelMixin,
  workbenchHeaderMenuMixin,
  workbenchRowClickMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { canManageModule } from '#/utils/molecularManage'
import { downloadListExcel, excelTimestamp } from '#/utils/downloadExcel'
import { orderListHeaders } from '../orderListHeaders'
import OrderListCell, { useOrderListDetailSession } from '../OrderListCell.vue'
import {
  EDITABLE_KEYS,
  FIELDS,
  HEADER_MENU_COLUMNS,
  REFERENCE_DRUG_VIEW_PREFS_KEY,
  SHEET_COLUMN_ORDER,
  SHEET_COLUMNS,
  TEXT_COLUMNS,
  WORKBENCH_COLUMNS,
} from './referenceDrugColumns'

const KEYWORD_FIELDS = ['ref_no', 'target_name', 'antibody_name', 'heavy_chain_name', 'light_chain_name', 'ordered_by']
const EDITABLE = new Set(EDITABLE_KEYS)
const CELL_KEYS = [
  'target_name',
  ...TEXT_COLUMNS.map((column) => column.key),
  'ordered_by',
  'ordered_at',
  'project_level',
  'remark',
]
const ORDER_EDITORS = new Set(['杨静', '王雅洁'])

function storedValue(value) {
  return value == null || value === '' ? null : value
}

export default {
  name: 'ReferenceDrugList',
  listFilterKey: 'referenceDrugList',
  mixins: [
    workbenchExcelMixin,
    listTableLockMixin,
    listPageMixin,
    workbenchRowClickMixin,
    workbenchHeaderMenuMixin,
    orderListHeaders('reference-drug', HEADER_MENU_COLUMNS, {}, KEYWORD_FIELDS),
  ],
  components: {
    WorkbenchDrawer,
    WorkbenchViewToggle,
    AdvancedOpsBar,
    WorkbenchHeaderFilterChip,
    WorkbenchDataTable,
    WorkbenchHeaderMenu,
    WorkbenchSheet,
    ElButton,
    OrderListCell,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchRowActionGroup,
    WorkbenchTableCard,
    ElUpload,
    WorkbenchStatusEditor,
  },
  workbenchFields: FIELDS,
  workbenchApi: {
    save: saveReferenceDrug,
    saveBatch: batchSaveReferenceDrugs,
    errors: {
      load: { default: '加载对照药合成失败' },
      save: { default: '保存失败' },
    },
  },
  workbenchSheet: { columns: SHEET_COLUMNS, order: SHEET_COLUMN_ORDER },
  setup() {
    useDrawerRouteGuard()
    return { Delete, Download, Plus, Upload, View, detailSession: useOrderListDetailSession() }
  },
  data() {
    return {
      viewPrefsStorageKey: REFERENCE_DRUG_VIEW_PREFS_KEY,
      excelRowSelectKey: 'id',
      sheetPinFirstKey: 'ref_no',
      sheetCheckbox: true,
      loading: false,
      showAdvancedOps: false,
      creating: false,
      importing: false,
      exporting: false,
      batchSaving: false,
      holdSelection: false,
      reloadClearsSelection: false,
      pendingSelectionIds: null,
      navigationSeq: 0,
      list: [],
      total: 0,
      selectedRows: [],
      storedStatus: '已入库',
      baselines: {},
      rowBaselines: new Map(),
      rowSaveChains: new Map(),
      stamping: {},
      remarkMax: 0,
      textColumns: TEXT_COLUMNS,
    }
  },
  computed: {
    workbenchColumns() {
      return WORKBENCH_COLUMNS.filter(({ key }) =>
        (key !== 'remark' || this.remarkMax) && (key !== 'actions' || this.canManage))
    },
    canEditSheet() {
      return this.canEdit || this.canManage
    },
    editingIndex() {
      const id = this.detailSession.rowId
      return id == null ? -1 : this.list.findIndex((row) => row.id === id)
    },
    editingRow() {
      return this.list[this.editingIndex] || null
    },
    editorSections() {
      const editable = this.canEditCells
      const progress = [
        { key: 'synthesis_started_at', label: '开始时间' },
        { key: 'synthesis_ended_at', label: '结束时间' },
      ]
      if (this.remarkMax) progress.push({ key: 'remark', label: '备注', wide: true, max: this.remarkMax, detail: true, editable: this.canManage })
      return [
        { title: '订单信息', fields: [
          { key: 'target_name', label: '靶点', max: 128, editable },
          { key: 'project_level', label: '项目等级', options: ['普通', '加急'], editable },
          { key: 'ordered_by', label: '下单人', max: 64, editable: this.canEditOrder },
          { key: 'ordered_at', label: '下单时间' },
        ] },
        { title: '名称与序列', fields: this.textColumns.map((column) => ({ ...column, wide: true, editable })) },
        { title: '合成进度', fields: progress },
      ]
    },
    canEditCells() {
      return this.canEdit
    },
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, REFERENCE_DRUG_EDIT)
    },
    canEditOrder() {
      const info = useUserStore().userInfo || {}
      const name = String(info.realName || info.username || '').trim()
      return this.canEdit && ORDER_EDITORS.has(name)
    },
    canManage() {
      return canManageModule(useUserStore().userInfo, 'molecular.reference_drug.manage')
    },
    sheetStringMax() {
      const max = { ...workbenchExcelMixin.computed.sheetStringMax.call(this) }
      if (this.remarkMax) max.remark = this.remarkMax
      return max
    },
  },
  watch: {
    remarkMax() {
      this.rebuildSheetColumns()
    },
  },
  created() {
    this.getList()
  },
  methods: {
    openRow(row, column, event) {
      if (this.isExcelMode || column?.type === 'selection' || this.workbenchRowClickIgnored(event)) return
      return this.openDetail(row, event)
    },
    async flushViewEdits() {
      if (!this.detailSession.canLeave()) return false
      const pending = this.awaitRowSaves()
      return await this.flushPendingSheetEdits() && await pending
    },
    prepareRouteLeave() {
      return this.flushViewEdits()
    },
    finishRouteLeave() {
      this.navigationSeq++
      this.detailSession.showRow(null)
    },
    async openDetail(row, event) {
      const seq = ++this.navigationSeq
      if (!await this.flushViewEdits() || seq !== this.navigationSeq) return
      if (!row || this.list.some(item => item.id === row.id)) this.detailSession.showRow(row, event)
    },
    availableSheetColumns() {
      const columns = this.$options.workbenchSheet.columns
      return this.remarkMax ? columns : columns.filter((column) => column.key !== 'remark')
    },
    sheetCellLockReason(_row, key) {
      const readonly = this.sheetReadonlyLockReason?.(key)
      if (readonly) return readonly
      if (key === 'ordered_by') return this.canEditOrder ? '' : '只有杨静或王雅洁能改下单人'
      if (key === 'remark') {
        if (!this.remarkMax) return '备注当前不可填写'
        return this.canManage ? '' : '你没有权限修改备注'
      }
      if (EDITABLE.has(key)) return this.canEdit ? '' : '你没有编辑权限'
      return '这一列不能在表格里改'
    },
    coerceSheetValue(key, value, row) {
      if (key === 'remark' && this.remarkMax) {
        return coerceFieldValue({ ...this.workbenchField(key), max: this.remarkMax }, value)
      }
      return workbenchExcelMixin.methods.coerceSheetValue.call(this, key, value, row)
    },
    onSheetDblClickCapture(event) {
      if (event.target?.closest?.('button, a, .list-table-action-btn')) return
      return workbenchExcelMixin.methods.onSheetDblClickCapture.call(this, event)
    },
    sheetBeforeEdit(context) {
      return !this.batchSaving && workbenchExcelMixin.methods.sheetBeforeEdit.call(this, context)
    },
    selectionClearedBy(keys) {
      const { keyword, sort_field } = this.listQuery || {}
      return keys.some((key) => {
        if (this.headerFilterState?.(key) || sort_field === key) return true
        return Boolean(keyword?.trim()) && KEYWORD_FIELDS.includes(key)
      })
    },
    async saveSheetCells(cells, options) {
      if (this.batchSaving) return false
      this.reloadClearsSelection = this.selectionClearedBy((cells || []).map((cell) => cell.key))
      this.batchSaving = true
      const task = workbenchExcelMixin.methods.saveSheetCells.call(this, cells, options)
      this.pendingSheetOps?.add?.(task)
      try {
        return await task
      } finally {
        this.pendingSheetOps?.delete?.(task)
        this.batchSaving = false
        this.reloadClearsSelection = false
      }
    },
    persistRow(row, key) {
      const run = () => this.commitCell(row, key)
      if (!row?.id) return run()
      const previous = this.rowSaveChains.get(row.id) || Promise.resolve(true)
      const task = previous.then(run, run)
      this.rowSaveChains.set(row.id, task)
      const clear = () => {
        if (this.rowSaveChains.get(row.id) === task) this.rowSaveChains.delete(row.id)
      }
      task.then(clear, clear)
      return task
    },
    async awaitRowSaves() {
      const pending = [...this.rowSaveChains.values()]
      if (!pending.length) return true
      const results = await Promise.all(pending)
      return results.every((item) => item !== false && item !== null)
    },
    async toggleViewMode() {
      const seq = ++this.navigationSeq
      if (!await this.flushViewEdits() || seq !== this.navigationSeq || !this.detailSession.showRow(null)) return
      const ids = this.selectedRows.map((row) => row.id)
      this.holdSelection = true
      try {
        this.viewMode = this.isExcelMode ? 'workbench' : 'excel'
        await this.restoreSelection(ids)
        if (typeof this.$nextTick === 'function') await this.$nextTick()
      } finally {
        this.holdSelection = false
      }
    },
    blankCell(row) {
      const next = { ...row }
      for (const key of CELL_KEYS) {
        if (key === 'ordered_at') continue
        if (next[key] == null) next[key] = ''
      }
      return next
    },
    remember(rows) {
      const baselines = {}
      const raw = new Map()
      for (const row of rows) {
        const shown = Object.fromEntries(CELL_KEYS.map((key) => [key, row[key] ?? '']))
        baselines[row.id] = shown
        raw.set(row.id, Object.fromEntries(Object.entries(shown).map(([key, value]) => [key, storedValue(value)])))
      }
      this.baselines = baselines
      this.rowBaselines = raw
    },
    syncRawBaseline(id, shown) {
      const raw = { ...(this.rowBaselines.get(id) || {}) }
      for (const [key, value] of Object.entries(shown || {})) raw[key] = storedValue(value)
      this.rowBaselines.set(id, raw)
    },
    async changePage(page, limit = this.listQuery.limit) {
      const seq = ++this.navigationSeq
      if (!await this.flushViewEdits() || seq !== this.navigationSeq) return false
      Object.assign(this.listQuery, { page, limit })
      return this.getList({ flushEditor: false })
    },
    async getList(options = {}) {
      if (options.flushEditor !== false && (this.sheetEditOriginal || this.pendingSheetOps?.size || this.rowSaveChains.size)) {
        if (!await this.flushViewEdits()) return false
      }
      const keep = options.silent === true && !this.reloadClearsSelection
      this.pendingSelectionIds = keep ? this.selectedRows.map((row) => row.id) : null
      if (!keep) this.clearPageSelection()
      const previous = this.list
      const loaded = await this.loadListPage(
        async (query) => this.detailSession.afterDetail(await fetchReferenceDrugList(query)),
        '加载对照药合成失败',
        options,
      )
      if (loaded && this.sheetRange && (!options.silent || previous.some((row, index) => row.id !== this.list[index]?.id))) {
        this.clearSheetRange()
      }
      return loaded
    },
    onPageLoaded(data) {
      this.listQuery.page = data?.page || this.listQuery.page
      const keepIds = this.pendingSelectionIds
      this.pendingSelectionIds = null
      this.remarkMax = Number(data?.remark_limit) || 0
      this.list = this.list.map((row) => this.blankCell(row))
      if (this.detailSession?.rowId != null && !this.editingRow) this.detailSession.showRow(null)
      this.remember(this.list)
      if (keepIds) this.restoreSelection(keepIds)
      else this.selectedRows = []
    },
    clearPageSelection() {
      this.selectedRows = []
      this.$refs.workbenchTable?.clearSelection?.()
      this.sheetEl?.('table')?.clearCheckboxRow?.()
    },
    restoreSelection(ids) {
      const idSet = new Set(ids || [])
      const rows = this.list.filter((row) => idSet.has(row.id))
      this.selectedRows = rows
      const apply = () => {
        if (this.isExcelMode) {
          const table = this.sheetEl?.('table')
          table?.clearCheckboxRow?.()
          if (rows.length) table?.setCheckboxRow?.(rows, true)
        } else {
          const table = this.$refs.workbenchTable?.$refs.table
          table?.clearSelection?.()
          for (const row of rows) table?.toggleRowSelection?.(row, true)
        }
      }
      if (typeof this.$nextTick === 'function') return this.$nextTick(apply)
      apply()
    },
    onSelectionChange(rows) {
      if (this.holdSelection || this.isExcelMode) return
      this.selectedRows = rows || []
    },
    onSheetCheckbox() {
      if (this.holdSelection || !this.isExcelMode) return
      this.selectedRows = this.sheetEl('table')?.getCheckboxRecords?.() || []
    },
    async createRow() {
      if (!this.canEdit || this.creating) return
      this.creating = true
      try {
        await saveReferenceDrug({})
        ElMessage.success('已下单')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '下单失败' } })
      } finally {
        this.creating = false
      }
    },
    nowText() {
      const now = new Date()
      const pad = (value) => String(value).padStart(2, '0')
      return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`
    },
    shown(value) {
      return value == null ? '' : String(value)
    },
    isTerminalStatus(status) {
      return [this.storedStatus, '结题', '已完成'].includes(status)
    },
    statusTone(status) {
      if (status === '合成中') return 'primary'
      if (status === '已入库' || status === '结题' || status === '已完成') return 'success'
      return 'info'
    },
    isStamping(row, key) {
      return !!this.stamping[`${row?.id}:${key}`]
    },
    async stampList(row, key) {
      if (!this.canManage || !row?.id || row[key]) return
      if (key !== 'synthesis_started_at' && key !== 'synthesis_ended_at') return
      if (key === 'synthesis_started_at' && this.isTerminalStatus(row.status)) return
      const token = `${row.id}:${key}`
      if (this.stamping[token]) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const flag = key === 'synthesis_started_at' ? { mark_started: true } : { mark_finished: true }
        const previous = this.baselines[row.id]?.[key] ?? ''
        const saved = await saveReferenceDrug({
          id: row.id,
          [key]: this.nowText(),
          ...flag,
          _expected: { [key]: storedValue(previous) },
        })
        this.patchRow(saved)
        return this.refreshAfterSave(key, 'status')
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    patchRow(saved, savedKey = null, sentValue = undefined) {
      if (!saved?.id) return
      const { _expected, ...rest } = saved
      const current = this.list.find((item) => item.id === rest.id)
      if (!current) return
      const normalized = this.blankCell(rest)
      const nextBase = { ...(this.baselines[rest.id] || {}) }
      for (const linked of ['status', 'synthesis_started_at', 'synthesis_ended_at', 'updated_at']) {
        if (linked in normalized) current[linked] = normalized[linked]
      }
      if (savedKey) {
        if (savedKey in normalized) {
          nextBase[savedKey] = normalized[savedKey] ?? ''
          if (sentValue === undefined || this.shown(current[savedKey]) === this.shown(sentValue)) {
            current[savedKey] = normalized[savedKey]
          }
        }
      } else {
        for (const key of CELL_KEYS) {
          if (!(key in normalized)) continue
          if (this.shown(current[key]) === this.shown(nextBase[key])) {
            current[key] = normalized[key]
            nextBase[key] = normalized[key] ?? ''
          }
        }
      }
      this.baselines = {
        ...this.baselines,
        [rest.id]: nextBase,
      }
      this.syncRawBaseline(rest.id, nextBase)
    },
    async commitCell(row, key, detailValue) {
      if (!row?.id) return false
      if (key === 'ordered_by' && !this.canEditOrder) return false
      if (key === 'remark' ? !this.canManage : !this.canEditCells) return false
      const currentValue = row[key] ?? ''
      const value = detailValue ?? currentValue
      const previous = this.baselines[row.id]?.[key] ?? ''
      if (this.shown(value) === this.shown(previous)) return true
      try {
        const saved = await saveReferenceDrug({
          id: row.id,
          [key]: value,
          _expected: { [key]: storedValue(previous) },
        })
        this.patchRow(saved, key, currentValue)
        if (detailValue !== undefined) {
          this.refreshAfterSave(key)
          return true
        }
        return this.refreshAfterSave(key)
      } catch (error) {
        const current = this.list.find((item) => item.id === row.id) || row
        if (detailValue === undefined && this.shown(current[key]) === this.shown(value)) {
          current[key] = previous
        }
        notifyApiError(error, { messages: { default: '保存失败' } })
        return false
      }
    },
    async downloadTemplate() {
      this.showAdvancedOps = false
      try {
        await downloadListExcel(downloadReferenceDrugTemplate, '对照药合成模板.xlsx')
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载模板失败' } })
      }
    },
    async deleteRow(row) {
      if (!this.canManage || !row?.id) return
      const token = `${row.id}:delete`
      if (this.stamping[token]) return
      try {
        await ElMessageBox.confirm(
          `确认删除 ${row.ref_no || '这一张'}？只删这一张，不能恢复。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      this.stamping = { ...this.stamping, [token]: true }
      try {
        await deleteReferenceDrug(row.id)
        ElMessage.success('已删除')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    async downloadList() {
      if (this.loading || this.exporting) return
      const ids = this.selectedRows.map((row) => row.id).filter(Boolean)
      if (!ids.length) {
        ElMessage.warning('请先勾选要下载的行')
        return
      }
      this.exporting = true
      try {
        await downloadListExcel(
          () => exportReferenceDrugs({ ids, sort_field: this.listQuery.sort_field, sort_dir: this.listQuery.sort_dir }),
          `对照药合成_${excelTimestamp()}.xlsx`,
        )
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载失败' } })
      } finally {
        this.exporting = false
      }
    },
    async uploadSheet(options) {
      if (!this.canEdit || this.importing) return
      this.importing = true
      try {
        const saved = await importReferenceDrugs(options.file)
        options.onSuccess?.(saved)
        ElMessage.success(`已上传 ${saved?.created || 0} 条`)
        this.showAdvancedOps = false
        this.handleFilter()
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '上传失败' } })
      } finally {
        this.importing = false
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.list-code-text.is-clickable {
  padding: 0;
  border: 0;
  background: transparent;
  font-size: inherit;
  line-height: inherit;
  user-select: text;
}

.reference-drug-page :deep(.ops-actions > .ops-upload) {
  flex: 0 0 auto;
  width: auto;
}

.list-scope-hint {
  margin: 0 0 8px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.sheet-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
}
</style>
