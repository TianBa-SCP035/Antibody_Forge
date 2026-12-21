<template>
  <div
    class="workbench-list-page group-b-page"
    :class="{ 'is-list-table-locked': listTableLocked }"
    @click.capture="onListActionCapture"
    @keydown.enter.capture="detailSession?.guardListAction($event)"
  >
    <AdvancedOpsBar v-model="showAdvancedOps">
      <template #actions>
        <ElButton v-if="!isExcelMode" @click="showAdvancedOps = false; openColumnPicker()">显示字段</ElButton>
        <ElButton @click="showAdvancedOps = false; resetSheetColumnOrder()">
          {{ isExcelMode ? '恢复默认列序' : '恢复默认列序和显示字段' }}
        </ElButton>
      </template>
    </AdvancedOpsBar>

    <WorkbenchPageHeader
      title="B组抗原细胞系质粒构建"
      :subtitle="pageSubtitle"
      :total="total"
    >
      <ElButton v-if="canEdit" type="primary" :icon="Plus" :loading="creating" @click="createOrder">新建</ElButton>
    </WorkbenchPageHeader>

    <WorkbenchStatusTiles
      :items="statusTiles"
      :stats="stats"
      :active="listQuery.status"
      @select="selectStatus"
    />

    <WorkbenchKeywordFilter
      v-model="listQuery.keyword"
      v-model:advanced="showAdvancedOps"
      v-bind="quickFilterBind"
      advanced-title="高级操作"
      placeholder="工单号 / 关键词"
      title="搜索内部工单号、项目号、靶点名称、下单人、改造类型、质粒去向"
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
      <div ref="listTableBody" class="list-table-body">
        <WorkbenchDataTable
          v-if="viewMode === 'workbench'"
          dock-horizontal-bar
          ref="workbenchTable"
          v-loading="loading"
          :empty-text="hasListConditions ? '没有符合条件的 B组单' : '还没有 B组单'"
          :height="listTableHeight"
          :storage-key="viewPrefsStorageKey"
          pin-first="group_b_order_id"
          :place-missing-after="placeMissingAfter"
          picker-hint="内部工单号和操作列固定在首尾。勾选工作台显示的字段，拖动可调序，点字段后的圆点切换字体颜色。Excel 列序单独保存。"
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
          :row-class-name="workbenchRowClassName"
          @header-menu="openHeaderMenu"
          @row-click="onWorkbenchRowClick"
          @row-contextmenu="onWorkbenchRowContextMenu"
        >
          <template #group_b_order_id="{ row }">
            <button type="button" class="list-code-text is-clickable" @click.stop="openDetail(row, $event)">{{ row.group_b_order_id }}</button>
          </template>
          <template #need_tag="{ row }">
            <span
              v-if="needTagText(row.need_tag)"
              class="group-b-need-tag"
              :class="needTagTone(row.need_tag) ? `is-${needTagTone(row.need_tag)}` : ''"
            >{{ needTagText(row.need_tag) }}</span>
          </template>
          <template #status="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
          </template>
          <template #start_date="{ row }">
            <span v-if="canManage && !row.start_date && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampListStart(row)">
              <ElButton class="list-table-action-btn" plain type="warning" :disabled="isStamping(row, 'start_date')">开始</ElButton>
            </span>
            <span v-else>{{ row.start_date || '-' }}</span>
          </template>
          <template #conclude_date="{ row }">
            <span v-if="canManage && !row.conclude_date && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampListFinish(row)">
              <ElButton class="list-table-action-btn" plain type="success" :disabled="isStamping(row, 'conclude_date')">完成</ElButton>
            </span>
            <span v-else>{{ row.conclude_date || '' }}</span>
          </template>
          <template #actions="{ row }">
            <GroupBRowActions
              v-if="!isTerminalStatus(row.status)"
              :row="row"
              :can-edit="canManage"
              @close="handleClose"
              @delete="handleDelete"
            />
          </template>
        </WorkbenchDataTable>

        <WorkbenchSheet
          v-else
          :empty-text="hasListConditions ? '没有符合条件的 B组单' : '还没有 B组单'"
          :actions-width="tableLayout.sheetActionsWidth"
        >
          <template #cell-status="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
          </template>
          <template #cell-start_date="{ row }">
            <span v-if="canManage && !row.start_date && !isTerminalStatus(row.status)" @mousedown.stop @click.stop @dblclick.stop>
              <ElButton class="list-table-action-btn" plain type="warning" :disabled="isStamping(row, 'start_date')" @click.stop="stampListStart(row)">开始</ElButton>
            </span>
            <span v-else>{{ row.start_date || '-' }}</span>
          </template>
          <template #cell-conclude_date="{ row }">
            <span v-if="canManage && !row.conclude_date && !isTerminalStatus(row.status)" @mousedown.stop @click.stop @dblclick.stop>
              <ElButton class="list-table-action-btn" plain type="success" :disabled="isStamping(row, 'conclude_date')" @click.stop="stampListFinish(row)">完成</ElButton>
            </span>
            <span v-else>{{ row.conclude_date || '' }}</span>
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
              <GroupBRowActions
                v-if="canManage && !isTerminalStatus(row.status)"
                :row="row"
                :can-edit="canManage"
                @close="handleClose"
                @delete="handleDelete"
              />
            </div>
          </template>
        </WorkbenchSheet>
      </div>
    </WorkbenchTableCard>

    <WorkbenchHeaderMenu v-bind="headerMenuBind" />

    <WorkbenchDrawer
      v-model="drawerVisible"
      compact-detail
      size="min(560px, 100vw)"
      label-width="92px"
      title-mark
      :title="drawerTitle"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      :before-close="closeDrawer"
      @shift="shiftDetail"
    >
      <template #title-side>
        <WorkbenchStatusEditor v-if="editingRow" :value="editingRow.status" :type="statusTone(editingRow.status)" :editable="false" />
      </template>
      <template #field="{ row, field }">
        <OrderListCell
          v-if="canEditField(row, field.key) || field.detail"
          :key="`${detailOpenSeq}-${row.id}:${field.key}`"
          :model-value="String(row[field.key] ?? '')"
          drawer
          :label="field.label"
          :editable="canEditField(row, field.key)"
          :options="field.options"
          :date="field.type === 'date'"
          :maxlength="field.maxlength"
          :detail="field.detail"
          :detail-session="detailSession"
          :save-detail="(value) => saveDrawerDetail(row, field.key, value)"
          @update:model-value="row[field.key] = $event"
          @commit="persistRow(row, field.key)"
        />
        <span v-else class="drawer-readonly">{{ row[field.key] || '—' }}</span>
      </template>
    </WorkbenchDrawer>
  </div>
</template>

<script>
import { Plus, View } from '@element-plus/icons-vue'
import { ElButton, ElMessage, ElMessageBox } from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import {
  batchSaveGroupBOrders,
  closeGroupBOrder,
  deleteGroupBOrder,
  fetchGroupBList,
  GROUP_B_EDIT,
  saveGroupBOrder,
} from '#/api/molecularGroupB'
import { requestClient, skipGlobalErrorHandler } from '#/api/request'
import AdvancedOpsBar from '#/components/AdvancedOpsBar.vue'
import {
  WorkbenchDataTable,
  WorkbenchDrawer,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderMenu,
  WorkbenchKeywordFilter,
  WorkbenchPageHeader,
  WorkbenchSheet,
  WorkbenchStatusEditor,
  WorkbenchStatusTiles,
  WorkbenchTableCard,
  WorkbenchViewToggle,
  workbenchCrudMixin,
  workbenchDrawerMixin,
  workbenchExcelMixin,
  workbenchHeaderMenuMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { isUnauthorizedError } from '#/utils/auth-session'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { canManageModule } from '#/utils/molecularManage'

import OrderListCell, { useOrderListDetailSession } from '../OrderListCell.vue'
import {
  canEditGroupBField,
  EDITABLE_KEYS,
  FIELDS,
  GROUP_B_DRAWER_SECTIONS,
  GROUP_B_VIEW_PREFS_KEY,
  groupBTableLayout,
  revealInboundPlasmidColumn,
  HEADER_MENU_COLUMNS,
  isTerminalStatus,
  KEYWORD_KEYS,
  MANAGE_EDITABLE_KEYS,
  needTagText,
  needTagTone,
  SHEET_COLUMN_ORDER,
  SHEET_COLUMNS,
  statusTone,
} from './groupBColumns'
import GroupBRowActions from './GroupBRowActions.vue'

const GROUP_B_PLACE_MISSING_AFTER = Object.freeze({ inbound_plasmid_name: 'conclude_date' })
const EDITABLE_SET = new Set(EDITABLE_KEYS)
const MANAGE_SET = new Set(MANAGE_EDITABLE_KEYS)
const KEYWORD_SET = new Set(KEYWORD_KEYS)
const DRAWER_OUTSIDE_IGNORE_SELECTOR = [
  '.el-drawer',
  '.el-popper',
  '.el-select-dropdown',
  '.el-picker-panel',
  '.el-message-box',
  '.el-overlay-message-box',
  '.el-overlay-dialog',
  '[role="dialog"]',
  '[data-dismissable-modal]',
  '.el-table__row',
  '.vxe-body--row',
  '.action-cell',
].join(', ')

function emptyQuery(limit = 20) {
  return { page: 1, limit, keyword: '', status: '', sort_field: '', sort_dir: '' }
}

export default {
  name: 'GroupBList',
  listFilterKey: 'groupBList',
  components: {
    AdvancedOpsBar,
    ElButton,
    GroupBRowActions,
    OrderListCell,
    WorkbenchDataTable,
    WorkbenchDrawer,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderMenu,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchSheet,
    WorkbenchStatusEditor,
    WorkbenchStatusTiles,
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
    list: fetchGroupBList,
    columnValues: (query) => requestClient.post('/molecular-cell/group-b/column_values', query, skipGlobalErrorHandler),
    save: saveGroupBOrder,
    saveBatch: batchSaveGroupBOrders,
    errors: {
      load: { default: '加载 B组抗原细胞系质粒构建失败' },
      save: { default: '保存失败' },
    },
  },
  workbenchSheet: { columns: SHEET_COLUMNS, order: SHEET_COLUMN_ORDER },
  setup() {
    const detailSession = typeof useOrderListDetailSession === 'function' ? useOrderListDetailSession() : null
    return { Plus, View, detailSession }
  },
  data() {
    return {
      viewPrefsStorageKey: GROUP_B_VIEW_PREFS_KEY,
      placeMissingAfter: GROUP_B_PLACE_MISSING_AFTER,
      excelRowSelectKey: 'id',
      sheetPinFirstKey: 'group_b_order_id',
      loading: false,
      creating: false,
      listLoaded: false,
      needsReloadOnActivate: false,
      pageActive: true,
      showAdvancedOps: false,
      batchSaving: false,
      refreshQueued: false,
      openSeq: 0,
      detailOpenSeq: 0,
      detailGuardHandled: false,
      leaveGuardPromise: null,
      list: [],
      total: 0,
      stats: { 待开展: 0, 进行中: 0, 已完成: 0 },
      listQuery: emptyQuery(),
      headerMenuColumns: HEADER_MENU_COLUMNS,
      stamping: {},
    }
  },
  computed: {
    userInfo() {
      return useUserStore().userInfo || {}
    },
    canEdit() {
      return hasAccessCode(this.userInfo, GROUP_B_EDIT)
    },
    canManage() {
      return canManageModule(this.userInfo, 'molecular.group_b.manage')
    },
    canEditSheet() {
      return this.canEdit || this.canManage
    },
    showActions() {
      return this.canManage && this.list.some((row) => !this.isTerminalStatus(row.status))
    },
    tableLayout() {
      return groupBTableLayout(this.showActions)
    },
    workbenchColumns() {
      return this.tableLayout.columns
    },
    editorSections() {
      return GROUP_B_DRAWER_SECTIONS
    },
    drawerTitle() {
      return this.editingRow?.group_b_order_id || 'B组工单'
    },
    pageSubtitle() {
      if (this.isExcelMode) {
        return this.canEditSheet
          ? '选中单元格可复制，双击或粘贴编辑，点「详情」看全部字段。结题和已完成的工单只读。'
          : '当前只读，选中单元格可复制，点「详情」看全部字段。'
      }
      return '按项目和状态查看构建工单，点击行查看需求、进度和备注。'
    },
    statusTiles() {
      return [
        { status: '待开展', hint: '还没开始', tone: 'stat-gray' },
        { status: '进行中', hint: '质粒构建中和质粒合成中', tone: 'stat-blue' },
        { status: '已完成', hint: '结题和旧的已完成', tone: 'stat-green' },
      ]
    },
  },
  created() {
    revealInboundPlasmidColumn()
    this.getList()
  },
  mounted() {
    this.pageActive = true
    if (typeof window !== 'undefined') window.addEventListener('beforeunload', this.onBeforeUnload)
  },
  activated() {
    this.pageActive = true
    if (typeof window !== 'undefined') window.addEventListener('beforeunload', this.onBeforeUnload)
    if (this.needsReloadOnActivate || (this.listLoaded && this.isListDataStale?.())) {
      this.needsReloadOnActivate = false
      this.getList({ flushEditor: false })
    }
  },
  deactivated() {
    if (typeof window !== 'undefined') window.removeEventListener('beforeunload', this.onBeforeUnload)
  },
  beforeUnmount() {
    if (typeof window !== 'undefined') window.removeEventListener('beforeunload', this.onBeforeUnload)
  },
  methods: {
    buildQuery() {
      return this.buildHeaderQuery()
    },
    isTerminalStatus(status) {
      return isTerminalStatus(status)
    },
    statusTone(status) {
      return statusTone(status)
    },
    needTagText(value) {
      return needTagText(value)
    },
    needTagTone(value) {
      return needTagTone(value)
    },
    canEditField(row, key) {
      return canEditGroupBField(row, key, this)
    },
    // 这里只维护靶点名称，没有成对的靶点编号。
    applySheetTargetText() {
      return true
    },
    drawerValueKeys(key) {
      return [key]
    },
    sheetPasteIdentityKey() {
      return 'group_b_order_id'
    },
    sheetCellLockReason(row, key) {
      if (!EDITABLE_SET.has(key)) return this.sheetReadonlyLockReason(key) || '这一列不能在表格里改'
      if (this.isTerminalStatus(row?.status)) return '结题和已完成的工单不能修改'
      if (MANAGE_SET.has(key)) return this.canManage ? '' : '只有管理人可以修改这一列'
      return this.canEdit ? '' : '你没有编辑权限'
    },
    sheetPasteLockedReason(row, key) {
      if (this.isTerminalStatus(row?.status)) return 'terminal'
      if (MANAGE_SET.has(key) && !this.canManage) return 'manageOnly'
      return 'locked'
    },
    sheetPasteInvalidMessage(invalid, count) {
      if (invalid.reason === 'terminal') return '结题和已完成的工单不能修改'
      if (invalid.reason === 'manageOnly') return `只有管理人可以修改「${this.sheetColumnLabel(invalid.key)}」`
      return workbenchExcelMixin.methods.sheetPasteInvalidMessage.call(this, invalid, count)
    },
    sheetBeforeEdit(context) {
      return !this.batchSaving && workbenchExcelMixin.methods.sheetBeforeEdit.call(this, context)
    },
    async saveSheetCells(cells, options) {
      if (this.batchSaving) return false
      this.batchSaving = true
      const task = workbenchExcelMixin.methods.saveSheetCells.call(this, cells, options)
      this.pendingSheetOps.add(task)
      try {
        return await task
      } finally {
        this.pendingSheetOps.delete(task)
        this.batchSaving = false
      }
    },
    headerWriteTop(key, state) {
      // 卡片按组合状态筛选，表头按行上的原值筛选，尤其不能把「已完成」写回卡片。
      if (key === 'status') return false
      return workbenchHeaderMenuMixin.methods.headerWriteTop.call(this, key, state)
    },
    shouldRefreshAfterSave(...fields) {
      const { keyword, sort_field } = this.listQuery
      const affectsQuery = fields.some((key) => this.headerFilterState?.(key) || sort_field === key)
      const affectsStats = fields.includes('status')
      const affectsKeyword = Boolean(keyword?.trim()) && fields.some((key) => KEYWORD_SET.has(key))
      return affectsQuery || affectsStats || affectsKeyword
    },
    async refreshAfterRowSaves() {
      if (this.refreshQueued) return
      this.refreshQueued = true
      await this.awaitRowSaves()
      this.refreshQueued = false
      if (this.pageActive && !this.listDisposed && !this.loading) {
        this.getList({ flushEditor: false, silent: true })
      }
    },
    async changePage(page, limit = this.listQuery.limit) {
      const seq = ++this.openSeq
      if (!this.detailSession.canLeave() || !await this.flushAllEdits() || seq !== this.openSeq) return false
      Object.assign(this.listQuery, { page, limit })
      return this.getList({ flushEditor: false })
    },
    async getList(options = {}) {
      const { flushEditor = true, silent = false } = options
      const api = this.$options.workbenchApi
      const isLatest = this.beginListRequest()
      if (!silent) this.loading = true
      try {
        if (flushEditor && !await this.flushAllEdits()) return false
        if (!isLatest()) return false
        const raw = await api.list(this.buildQuery())
        const data = this.detailSession ? await this.detailSession.afterDetail(raw) : raw
        if (!isLatest()) return false
        const previous = this.list
        this.list = data?.items || []
        this.acceptListRows()
        this.total = data?.total || 0
        if (data?.page) this.listQuery.page = data.page
        if (data?.limit) this.listQuery.limit = data.limit
        this.onListLoaded(data, options)
        this.markListFetched()
        const range = this.normalizedSheetRange()
        if (!silent || (range && (range.r2 >= this.list.length || previous.some((row, i) => row.id !== this.list[i]?.id)))) {
          this.clearSheetRange()
        }
        return true
      } catch (error) {
        if (!isLatest()) return false
        notifyApiError(error, { messages: api.errors?.load || { default: '加载列表失败' } })
        return false
      } finally {
        if (isLatest()) this.loading = false
      }
    },
    onListLoaded(data, options) {
      workbenchCrudMixin.methods.onListLoaded.call(this, data, options)
      this.listLoaded = true
      this.needsReloadOnActivate = false
    },
    acceptListRows() {
      const row = this.editingRow
      const old = this.rowBaselines.get(row?.id)
      const dirty = this.drawerDirtyFields()
      workbenchDrawerMixin.methods.acceptListRows.call(this)
      this.syncDetailSessionRow()
      if (!old || row !== this.editingRow) return
      const next = this.rowBaselines.get(row.id)
      if (!next) return
      for (const key of dirty) next[key] = old[key]
    },
    async saveDrawerDetail(row, field, value) {
      const saved = await this.persistRow(row, field, { value })
      return Boolean(saved)
    },
    async saveRowField(row, field, options = {}) {
      if (!row?.id || !this.canEditField(row, field)) return null
      const isDetail = Boolean(options && 'value' in options)
      const fields = this.drawerValueKeys(field)
      let target = row
      if (isDetail) {
        const result = this.coerceSheetValue(field, options.value, row)
        if (!result.ok) {
          ElMessage.warning(this.sheetValidationMessage(field, result.reason))
          return null
        }
        target = { ...row, [field]: result.value }
        if (this.rowFieldsUnchanged(target, fields)) return row
      } else {
        if (!this.normalizeDrawerValue(row, field)) return null
        if (this.rowFieldsUnchanged(row, fields)) return row
      }
      const current = this.list.find((item) => item.id === row.id)
      if (!current) return null
      const payload = this.rowSavePayload(target, fields)
      const stillCurrent = () => !this.listDisposed && this.list.includes(current)
      try {
        const saved = await this.$options.workbenchApi.save(payload)
        if (!stillCurrent() || saved?.id !== row.id || !(field in saved)) return null
        this.applySavedFields(saved, fields, target, payload)
        // 队列中任一笔命中查询条件就需要重查；不能在当前保存内等待自身。
        if (this.shouldRefreshAfterSave(field)) this.refreshAfterRowSaves()
        return saved
      } catch (error) {
        if (!stillCurrent()) return null
        notifyApiError(error, { messages: this.$options.workbenchApi.errors.save })
        if (isUnauthorizedError(error)) return null
        if (!isDetail) {
          if (row[field] === payload[field] && !this.queuedSaveKeys(row.id).has(field)) {
            const baseline = this.rowBaselines.get(row.id)
            if (baseline && field in baseline) this.applySavedFields(baseline, fields, row, payload)
          }
          if (row !== this.editingRow && !this.refreshQueued) {
            await this.getList({ flushEditor: false, silent: true })
          }
        }
        return null
      }
    },
    applySavedFields(saved, fields, origin, payload) {
      const current = this.list.find((item) => item.id === saved?.id)
      if (!current || !fields?.length) return
      const drawer = this.editingId === current.id ? this.editingRow : null
      const baseline = { ...(this.rowBaselines.get(current.id) || current) }
      for (const key of fields) {
        if (!(key in saved)) continue
        const writable = (target) => target === origin
          ? target[key] === payload[key]
          : !EDITABLE_SET.has(key) || this.drawerComparable(key, target) === this.drawerComparable(key, baseline)
        if (!this.sheetEditRecordFor(current, key) && writable(current)) current[key] = saved[key]
        if (drawer && writable(drawer)) drawer[key] = this.cloneSheetValue(saved[key])
        baseline[key] = saved[key]
      }
      this.updateRowBaseline(baseline)
    },
    syncDetailSessionRow() {
      if (this.detailSession) this.detailSession.rowId = this.editingId
    },
    onListActionCapture(event) {
      if (this.detailGuardHandled) {
        this.detailGuardHandled = false
        event.preventDefault()
        event.stopPropagation()
        return
      }
      this.detailSession?.guardListAction(event)
    },
    onDocumentPointerDown(event) {
      this.detailGuardHandled = false
      // 侧栏和标签页走路由守卫；不能在路由确认前被共用的抽屉外点击关闭。
      if (!this.$el?.contains(event.target)) return
      const target = event.target
      if (!(target instanceof Element)) return
      this.rememberRowPress(event)
      if (!this.drawerVisible) return
      if (target.closest(DRAWER_OUTSIDE_IGNORE_SELECTOR)) return
      if (this.detailSession && !this.detailSession.showRow(null)) {
        this.detailGuardHandled = true
        return
      }
      this.closeDrawer()
    },
    onWorkbenchRowClick(row, _column, event) {
      if (this.workbenchRowClickIgnored(event)) return
      if (event?.target?.closest?.('button, a, input, textarea, .cell-editor, .el-popper')) return
      return this.openDetail(row, event)
    },
    async openDetail(row, event) {
      if (!this.pageActive || !row?.id) return
      if (this.detailSession && !this.detailSession.showRow(row, event)) return
      if (this.detailSession && this.detailSession.rowId == null) {
        await this.closeDrawer()
        return
      }
      const seq = ++this.openSeq
      if (!await this.flushAllEdits()) {
        this.syncDetailSessionRow()
        return
      }
      if (seq !== this.openSeq || this.listDisposed || !this.pageActive) {
        this.syncDetailSessionRow()
        return
      }
      const target = this.list.find((item) => item.id === row.id)
      if (!target) {
        this.syncDetailSessionRow()
        return
      }
      this.detailOpenSeq += 1
      this.openDrawer(target)
      this.syncDetailSessionRow()
    },
    shiftDetail(delta) {
      const next = this.list[this.editingIndex + delta]
      if (next) return this.openDetail(next)
    },
    async closeDrawer(done) {
      if (this.detailSession && !this.detailSession.showRow(null)) return false
      if (this.editingRow) {
        const seq = ++this.openSeq
        if (this.drawerDirtyFields().length || this.rowSaveChains.size || this.sheetEditOriginal || this.pendingSheetOps.size) {
          if (!await this.flushAllEdits() || seq !== this.openSeq || !this.pageActive) {
            this.syncDetailSessionRow()
            return false
          }
        }
        this.discardDrawer()
      }
      done?.()
      return true
    },
    discardDrawer(rowId) {
      if (rowId != null && this.editingId !== rowId) return
      this.openSeq += 1
      this.detailOpenSeq += 1
      workbenchDrawerMixin.methods.discardDrawer.call(this, rowId)
      this.syncDetailSessionRow()
    },
    async toggleViewMode() {
      if (this.detailSession && !this.detailSession.showRow(null)) return
      if (!await this.flushAllEdits()) {
        this.syncDetailSessionRow()
        return
      }
      this.openSeq += 1
      this.showAdvancedOps = false
      this.discardDrawer()
      return workbenchExcelMixin.methods.toggleViewMode.call(this)
    },
    hasPendingLeaveWork() {
      return Boolean(
        this.creating
        || this.batchSaving
        || Object.keys(this.stamping || {}).length > 0
        || this.drawerDirtyFields?.().length
        || this.rowSaveChains?.size
        || this.sheetEditOriginal
        || this.pendingSheetOps?.size,
      )
    },
    onBeforeUnload(event) {
      if (!this.pageActive || !this.hasPendingLeaveWork()) return
      event.preventDefault()
      event.returnValue = ''
    },
    async prepareRouteLeave() {
      if (this.leaveGuardPromise) return this.leaveGuardPromise
      const task = (async () => {
        if (this.creating || this.batchSaving || Object.keys(this.stamping || {}).length > 0) {
          ElMessage.warning('操作正在处理，请完成后再切页')
          return false
        }
        if (this.detailSession && !this.detailSession.showRow(null)) return false
        const pending = this.awaitRowSaves()
        if (!await this.flushAllEdits() || !await pending || this.drawerDirtyFields().length) {
          this.syncDetailSessionRow()
          ElMessage.warning('未能保存当前修改，请处理后再切页')
          return false
        }
        return true
      })()
      this.leaveGuardPromise = task
      try {
        return await task
      } finally {
        if (this.leaveGuardPromise === task) this.leaveGuardPromise = null
      }
    },
    finishRouteLeave() {
      this.pageActive = false
      this.openSeq += 1
      this.showAdvancedOps = false
      if (this.loading || !this.tabDataFetchedAt) {
        this.needsReloadOnActivate = true
      }
      this.listRequest?.cancel?.()
      this.loading = false
      this.discardDrawer()
      this.closeHeaderMenu?.()
    },
    reset() {
      this.closeHeaderMenu()
      this.listQuery = emptyQuery(this.listQuery.limit)
      this.clearHeaderFilters()
      this.persistListFilters()
      this.getList()
    },
    async selectStatus(status) {
      if (this.isExcelMode && !await this.flushPendingSheetEdits()) return
      this.listQuery.status = this.listQuery.status === status ? '' : status
      if (this.headerFilters.status) this.dropHeaderFilter('status')
      this.handleFilter()
    },
    isStamping(row, key) {
      return Boolean(this.stamping[`${row?.id}:${key}`])
    },
    async createOrder() {
      if (!this.canEdit || this.creating) return
      if (this.detailSession && !this.detailSession.showRow(null)) return
      if (!await this.flushAllEdits()) {
        this.syncDetailSessionRow()
        return
      }
      this.creating = true
      try {
        await saveGroupBOrder({})
        if (this.listDisposed) return
        ElMessage.success('已新建')
        if (this.pageActive) this.getList({ flushEditor: false })
      } catch (error) {
        if (!this.listDisposed && this.pageActive) notifyApiError(error, { messages: { default: '新建失败' } })
      } finally {
        this.creating = false
      }
    },
    async stampListStart(row) {
      if (!this.canManage || !row?.id || row.start_date || this.isTerminalStatus(row.status)) return
      const token = `${row.id}:start_date`
      if (this.stamping[token]) return
      const seq = this.openSeq
      if (!await this.flushEditorForAction(row)) return
      if (!this.canManage || !this.pageActive || this.listDisposed || seq !== this.openSeq) return
      const current = this.list.find((item) => item.id === row.id)
      if (!current || current.start_date || this.isTerminalStatus(current.status)) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const saved = await saveGroupBOrder({ id: row.id, mark_started: true })
        if (this.listDisposed) return
        if (saved?.id === row.id) {
          this.applySavedFields(saved, ['status', 'start_date', 'conclude_date', 'updated_at'])
        }
        ElMessage.success(`已写成今天，状态为${saved.status}`)
        if (this.pageActive) this.getList({ flushEditor: false })
      } catch (error) {
        if (!this.listDisposed && this.pageActive) notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    async stampListFinish(row) {
      if (!this.canManage || !row?.id || row.conclude_date || this.isTerminalStatus(row.status)) return
      const token = `${row.id}:conclude_date`
      if (this.stamping[token]) return
      const seq = this.openSeq
      if (!await this.flushEditorForAction(row)) return
      if (!this.canManage || !this.pageActive || this.listDisposed || seq !== this.openSeq) return
      const current = this.list.find((item) => item.id === row.id)
      if (!current || current.conclude_date || this.isTerminalStatus(current.status)) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const saved = await saveGroupBOrder({ id: row.id, mark_finished: true })
        if (this.listDisposed) return
        if (saved?.id === row.id) {
          this.applySavedFields(saved, ['status', 'start_date', 'conclude_date', 'updated_at'])
        }
        ElMessage.success(`已写成今天，状态为${saved.status}`)
        if (this.pageActive) this.getList({ flushEditor: false })
      } catch (error) {
        if (!this.listDisposed && this.pageActive) notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    async handleClose(row) {
      if (!row?.id) return
      if (row.status === '结题') {
        ElMessage.info('这张单已经结题')
        return
      }
      if (row.status === '已完成') {
        ElMessage.warning('这是旧的已完成，不能改成结题')
        return
      }
      if (!this.canManage) {
        ElMessage.warning('您没有权限结题')
        return
      }
      const token = `${row.id}:close`
      if (this.stamping[token]) return
      const seq = this.openSeq
      try {
        await ElMessageBox.confirm(
          `把 ${row.group_b_order_id} 标成结题？结束日期写成今天，只改这一张。`,
          '结题',
          { type: 'warning', confirmButtonText: '结题' },
        )
      } catch {
        return
      }
      if (!this.canManage || !this.pageActive || this.listDisposed || seq !== this.openSeq || !await this.flushEditorForAction(row)) return
      if (!this.pageActive || this.listDisposed || seq !== this.openSeq) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const saved = await closeGroupBOrder(row.id)
        if (this.listDisposed) return
        if (saved?.id === row.id) {
          this.applySavedFields(saved, ['status', 'start_date', 'conclude_date', 'updated_at'])
        }
        ElMessage.success('已结题，结束日期写成今天')
        if (this.pageActive) this.getList({ flushEditor: false })
      } catch (error) {
        if (!this.listDisposed && this.pageActive) notifyApiError(error, { messages: { default: '结题失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    async handleDelete(row) {
      if (!row?.id) return
      if (this.isTerminalStatus(row.status)) {
        ElMessage.warning('结题和已完成的工单不能删除')
        return
      }
      if (!this.canManage) {
        ElMessage.warning('您没有权限删除工单')
        return
      }
      const token = `${row.id}:delete`
      if (this.stamping[token]) return
      const seq = this.openSeq
      try {
        await ElMessageBox.confirm(
          `确认删除 ${row.group_b_order_id}？只删这一张，不能恢复。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      if (!this.canManage || !this.pageActive || this.listDisposed || seq !== this.openSeq || !await this.flushEditorForAction(row)) return
      if (!this.pageActive || this.listDisposed || seq !== this.openSeq) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        await deleteGroupBOrder(row.id)
        if (this.listDisposed) return
        this.discardDrawer(row.id)
        ElMessage.success('已删除')
        if (this.pageActive) this.getList({ flushEditor: false })
      } catch (error) {
        if (!this.listDisposed && this.pageActive) notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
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

.group-b-need-tag {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 32px;
  padding: 0 8px;
  border-radius: 4px;
  font-size: 18px;
  font-weight: 700;
  line-height: 24px;
}

.group-b-need-tag.is-yes {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
}

.group-b-need-tag.is-no {
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
}
</style>
