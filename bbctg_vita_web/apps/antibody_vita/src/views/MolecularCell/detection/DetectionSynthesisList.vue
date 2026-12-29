<template>
  <div class="workbench-list-page detection-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <AdvancedOpsBar v-model="showAdvancedOps">
      <template #actions>
        <ElButton v-if="!isExcelMode" @click="showAdvancedOps = false; openColumnPicker()">显示字段</ElButton>
        <ElButton @click="showAdvancedOps = false; resetSheetColumnOrder()">{{ isExcelMode ? '恢复默认列序' : '恢复默认列序和显示字段' }}</ElButton>
      </template>
    </AdvancedOpsBar>
    <WorkbenchPageHeader
      title="检测与合成"
      :total="total"
    />
    <WorkbenchStatusTiles
      :items="statusTiles"
      :stats="stats"
      :active="listQuery.status || listQuery.source_status"
      @select="selectStatus"
    />
    <WorkbenchKeywordFilter
      v-model="listQuery.keyword"
      v-model:advanced="showAdvancedOps"
      v-bind="quickFilterBind"
      advanced-title="高级操作"
      placeholder="单号 / 关键词"
      title="搜索检测单号、转染单号、项目编号、靶点、PM、来源发现 ID"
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
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <div ref="listTableBody" class="list-table-body">
        <WorkbenchDataTable
          v-if="viewMode === 'workbench'"
          dock-horizontal-bar
          ref="workbenchTable"
          v-loading="loading"
          :empty-text="hasListConditions ? '没有符合条件的检测单' : '还没有检测单'"
          :height="listTableHeight"
          :storage-key="viewPrefsStorageKey"
          pin-first="detection_order_id"
          picker-hint="检测单号和操作列固定在首尾。拖动其他字段可调序，点字段后的圆点切换字体颜色。"
          :place-missing-after="placeMissingAfter"
          :columns="workbenchColumns"
          :data="list"
          border
          stripe
          fit
          highlight-current-row
          size="large"
          class="list-data-table"
          row-key="id"
          :header-menu-states="headerMenuStates"
          :row-class-name="workbenchRowClassName"
          @header-menu="openHeaderMenu"
          @row-click="onWorkbenchRowClick"
          @row-contextmenu="onWorkbenchRowContextMenu"
        >
          <template #test_sent_on="{ row }">
            <div class="date-stamp">
              <span v-if="row.test_sent_on" class="date-stamp-text">{{ row.test_sent_on }}</span>
              <ElButton
                v-if="canManage"
                size="small"
                :type="row.test_sent_on ? undefined : 'primary'"
                plain
                class="date-stamp-btn"
                :title="row.test_sent_on ? '将已有日期更新为今天' : '填写今天的日期'"
                :disabled="isStamping(row, 'test_sent_on')"
                @click.stop="stampDate(row, 'test_sent_on')"
              >
                {{ row.test_sent_on ? '更新' : '开始' }}
              </ElButton>
              <span v-else-if="!row.test_sent_on" class="cell-empty">—</span>
            </div>
          </template>
          <template #synthesis_on="{ row }">
            <div class="date-stamp">
              <span v-if="row.synthesis_on" class="date-stamp-text">{{ row.synthesis_on }}</span>
              <ElButton
                v-if="canManage"
                size="small"
                :type="row.synthesis_on ? undefined : 'primary'"
                plain
                class="date-stamp-btn"
                :title="row.synthesis_on ? '将已有日期更新为今天' : '填写今天的日期'"
                :disabled="isStamping(row, 'synthesis_on')"
                @click.stop="stampDate(row, 'synthesis_on')"
              >
                {{ row.synthesis_on ? '更新' : '开始' }}
              </ElButton>
              <span v-else-if="!row.synthesis_on" class="cell-empty">—</span>
            </div>
          </template>
          <template #remark="{ row }">
            <OrderListCell
              :model-value="String(row.remark ?? '')"
              label="备注"
              :editable="canManage"
              detail="auto"
              :detail-context="`检测单号 ${row.detection_order_id || '—'}`"
              :detail-session="detailSession"
              :save-detail="(value) => persistRowValue(row, 'remark', value)"
              :maxlength="1000"
              @update:model-value="row.remark = $event"
              @commit="persistRow(row, 'remark')"
            />
          </template>
          <template #source_status="{ row }">
            <WorkbenchStatusEditor
              :value="displayedStatus(row)"
              :options="manualProgressOptions"
              :type="progressTone(displayedStatus(row))"
              :editable="canEditDisplayedStatus(row)"
              @change="changeDisplayedStatus(row, $event)"
            />
          </template>
          <template #actions="{ row }">
            <DetectionRowActions v-if="canListAct" :row="row" can-edit :can-delete="canDeleteOrder" @conclude="confirmConclude" @handoff="openHandoff" @delete="confirmDelete" />
            <ElButton v-else class="list-table-action-btn" type="primary" plain :icon="View" @click.stop="openDetail(row)">详情</ElButton>
          </template>
          <template #result_excel="{ row }">
            <button
              v-if="resultExcelFile(row)"
              type="button"
              class="list-code-text is-clickable"
              :title="resultExcelFile(row).original_name"
              @click.stop="downloadResultExcel(row)"
            >
              {{ resultExcelFile(row).original_name }}
            </button>
          </template>
          <template #source_discovery_id="{ row }">
            <button
              v-if="canOpenDiscovery && String(row.source_discovery_id || '').trim()"
              type="button"
              class="list-code-text is-clickable discovery-id-btn"
              :title="`点击打开发现工作台：${row.source_discovery_id}`"
              @click.stop="openSourceDiscovery(row.source_discovery_id)"
            >
              {{ row.source_discovery_id }}
            </button>
            <span v-else-if="row.source_discovery_id" class="discovery-id-text" :title="row.source_discovery_id">{{ row.source_discovery_id }}</span>
            <span v-else class="cell-empty">—</span>
          </template>
        </WorkbenchDataTable>

        <WorkbenchSheet v-else :empty-text="hasListConditions ? '没有符合条件的检测单' : '还没有检测单'" :actions-width="tableLayout.sheetActionsWidth">
          <template #cell-test_sent_on="{ row }">
            <div class="date-stamp" @mousedown.stop @click.stop>
              <span v-if="row.test_sent_on" class="date-stamp-text">{{ row.test_sent_on }}</span>
              <ElButton
                v-if="canManage"
                size="small"
                :type="row.test_sent_on ? undefined : 'primary'"
                plain
                class="date-stamp-btn"
                :title="row.test_sent_on ? '将已有日期更新为今天' : '填写今天的日期'"
                :disabled="isStamping(row, 'test_sent_on')"
                @click.stop="stampDate(row, 'test_sent_on')"
              >
                {{ row.test_sent_on ? '更新' : '开始' }}
              </ElButton>
            </div>
          </template>
          <template #cell-synthesis_on="{ row }">
            <div class="date-stamp" @mousedown.stop @click.stop>
              <span v-if="row.synthesis_on" class="date-stamp-text">{{ row.synthesis_on }}</span>
              <ElButton
                v-if="canManage"
                size="small"
                :type="row.synthesis_on ? undefined : 'primary'"
                plain
                class="date-stamp-btn"
                :title="row.synthesis_on ? '将已有日期更新为今天' : '填写今天的日期'"
                :disabled="isStamping(row, 'synthesis_on')"
                @click.stop="stampDate(row, 'synthesis_on')"
              >
                {{ row.synthesis_on ? '更新' : '开始' }}
              </ElButton>
            </div>
          </template>
          <template #cell-result_excel="{ row }">
            <button
              v-if="resultExcelFile(row)"
              type="button"
              class="list-code-text is-clickable"
              :title="resultExcelFile(row).original_name"
              @mousedown.stop
              @click.stop="downloadResultExcel(row)"
            >
              {{ resultExcelFile(row).original_name }}
            </button>
          </template>
          <template #cell-source_status="{ row }">
            <WorkbenchStatusEditor
              :value="displayedStatus(row)"
              :options="manualProgressOptions"
              :type="progressTone(displayedStatus(row))"
              :editable="canEditDisplayedStatus(row)"
              @change="changeDisplayedStatus(row, $event)"
            />
          </template>
          <template #actions="{ row }">
            <div class="sheet-actions" @mousedown.stop @click.stop>
              <ElButton class="list-table-action-btn" type="primary" plain :icon="View" @mousedown.stop @click.stop="openDetail(row)">详情</ElButton>
              <DetectionRowActions v-if="canListAct" :row="row" can-edit :can-delete="canDeleteOrder" @conclude="confirmConclude" @handoff="openHandoff" @delete="confirmDelete" />
            </div>
          </template>
        </WorkbenchSheet>
      </div>
    </WorkbenchTableCard>

    <WorkbenchDrawer
      v-model="drawerVisible"
      compact-detail
      size="min(560px, 100vw)"
      label-width="92px"
      title-mark
      :title="detailDrawerTitle"
      :meta="detailDrawerMeta"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      :before-close="closeDrawer"
      @shift="openDetail(list[editingIndex + $event])"
    >
      <template v-if="editingRow && canListAct" #actions>
        <div class="drawer-record-actions">
          <DetectionRowActions
            :row="editingRow"
            can-edit
            :can-delete="canDeleteOrder"
            @conclude="confirmConclude"
            @handoff="openHandoff"
            @delete="confirmDelete"
          />
        </div>
      </template>
      <template #field="{ field }">
        <button
          v-if="field.key === 'source_discovery_id' && canOpenDiscovery && String(editingRow.source_discovery_id || '').trim()"
          type="button"
          class="list-code-text is-clickable discovery-id-text"
          @click="openSourceDiscovery(editingRow.source_discovery_id)"
        >
          {{ editingRow.source_discovery_id }} 查看
        </button>
        <span v-else-if="field.key === 'source_discovery_id'" class="drawer-readonly">{{ editingRow.source_discovery_id || '—' }}</span>
        <WorkbenchStatusEditor
          v-else-if="field.key === 'source_status'"
          :value="displayedStatus(editingRow)"
          :options="manualProgressOptions"
          :type="progressTone(displayedStatus(editingRow))"
          :editable="canEditDisplayedStatus(editingRow)"
          @change="changeDisplayedStatus(editingRow, $event)"
        />
        <DetectionDrawerField
          v-else
          :key="`${detailOpenSeq}-${editingRow.id}`"
          v-model="editingRow[field.key]"
          :field="field"
          :editable="canEditField(editingRow, field.key)"
          :can-manage="canManage"
          :stamping="isStamping(editingRow, field.key)"
          @commit="persistRow(editingRow, field.key)"
          @stamp="stampDate(editingRow, field.key)"
        />
      </template>
      <template #after-section="{ section }">
        <DetectionOrderFiles
          v-if="section.title === '手填' && editingRow"
          :key="`${detailOpenSeq}-${editingRow.id}`"
          :row="editingRow"
          :can-edit="canEdit"
          @files-change="onFilesChange"
        />
      </template>
    </WorkbenchDrawer>

    <ElDialog
      :model-value="handoffVisible"
      title="交接到合成与验证"
      width="min(460px, 94vw)"
      append-to-body
      :close-on-click-modal="!handoffSaving"
      :close-on-press-escape="!handoffSaving"
      :show-close="!handoffSaving"
      @update:model-value="onHandoffVisible"
    >
      <div v-if="handoffRow" class="handoff-context">
        <span class="list-code-text">{{ handoffRow.detection_order_id || '—' }}</span>
        <span v-if="handoffRow.target_name">· {{ handoffRow.target_name }}</span>
        <span v-if="handoffRow.project_code">· {{ handoffRow.project_code }}</span>
      </div>
      <p class="handoff-hint">交到合成与验证后订单号使用当前检测单号，以下三项均为必填。</p>
      <div class="handoff-form">
        <label><span class="req-dot">*</span>送测转码</label>
        <ElInput v-model="handoffForm.synthesis_code" maxlength="64" placeholder="请输入送测转码" />
        <label><span class="req-dot">*</span>合成个数</label>
        <ElInput v-model="handoffForm.synthetic_count" placeholder="请输入正整数" />
        <label><span class="req-dot">*</span>工单批次</label>
        <ElInput v-model="handoffForm.batch_label" maxlength="255" placeholder="请输入工单批次" />
      </div>
      <template #footer>
        <ElButton :disabled="handoffSaving" @click="closeHandoff()">取消</ElButton>
        <ElButton type="primary" :loading="handoffSaving" @click="submitHandoff">交接</ElButton>
      </template>
    </ElDialog>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
  </div>
</template>

<script>
import { View } from '@element-plus/icons-vue'
import { ElButton, ElDialog, ElInput, ElMessage, ElMessageBox } from 'element-plus'
import { useAccessStore, useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import {
  concludeDetectionOrder,
  deleteDetectionOrder,
  DETECTION_EDIT,
  downloadDetectionFile,
  fetchDetectionColumnValues,
  fetchDetectionList,
  fetchDetectionOrder,
  handoffDetectionPlasmid,
  saveDetectionOrder,
  saveDetectionOrdersBatch,
  stampDetectionDate,
} from '#/api/molecularDetection'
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
  useDrawerRouteGuard,
  workbenchDrawerMixin,
  workbenchExcelMixin,
  workbenchHeaderMenuMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { isUnauthorizedError } from '#/utils/auth-session'
import { downloadBlob } from '#/utils/file-resource'
import { canManageModule, routeAccessRoles } from '#/utils/molecularManage'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { rememberDiscoveryFocus } from '#/views/Discovery/workbench/discoveryFocus'
import { canAccessStartPath, createAccessChecker } from '#/views/Home/home-data'
import OrderListCell, { useOrderListDetailSession } from '../OrderListCell.vue'
import DetectionDrawerField from './DetectionDrawerField.vue'
import DetectionOrderFiles from './DetectionOrderFiles.vue'
import DetectionRowActions from './DetectionRowActions.vue'
import {
  canEditDetectionField,
  canEditDisplayedStatus,
  DATE_STAMP_KEYS,
  DETECTION_VIEW_PREFS_KEY,
  detectionListSections,
  detectionOrderMeta,
  detectionOrderTitle,
  detectionTableLayout,
  displayedStatus,
  isDetectionListDelete,
  isDetectionListHandoff,
  isDetectionScreenOperator,
  EDITABLE_KEYS,
  FIELDS,
  HEADER_MENU_COLUMNS,
  MANUAL_PROGRESS_OPTIONS,
  PLACE_MISSING_AFTER,
  progressTone,
  SHEET_COLUMN_ORDER,
  SHEET_COLUMNS,
} from './detectionColumns'
import { resultExcelFile } from './detectionFiles'

const EDITABLE = new Set(EDITABLE_KEYS)
const DATE_STAMPS = new Set(DATE_STAMP_KEYS)
const JOINED_KEYS = new Set(['plate_nos', 'target_codes'])

function emptyQuery(limit = 20) {
  return { page: 1, limit, keyword: '', status: '', source_status: '', sort_field: '', sort_dir: '' }
}

export default {
  name: 'DetectionSynthesisList',
  listFilterKey: 'detectionSynthesisList',
  components: {
    AdvancedOpsBar,
    ElButton,
    ElDialog,
    ElInput,
    DetectionDrawerField,
    DetectionOrderFiles,
    DetectionRowActions,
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
    list: fetchDetectionList,
    columnValues: fetchDetectionColumnValues,
    save: saveDetectionOrder,
    errors: {
      load: { default: '加载检测与合成失败' },
      save: { default: '保存失败' },
    },
  },
  workbenchSheet: { columns: SHEET_COLUMNS, order: SHEET_COLUMN_ORDER },
  setup() {
    useDrawerRouteGuard()
    const detailSession = typeof useOrderListDetailSession === 'function' ? useOrderListDetailSession() : null
    return { detailSession, View, displayedStatus, progressTone, manualProgressOptions: MANUAL_PROGRESS_OPTIONS }
  },
  data() {
    return {
      viewPrefsStorageKey: DETECTION_VIEW_PREFS_KEY,
      placeMissingAfter: PLACE_MISSING_AFTER,
      excelRowSelectKey: 'id',
      loading: false,
      listLoaded: false,
      needsReloadOnActivate: false,
      pageActive: true,
      showAdvancedOps: false,
      batchSaving: false,
      openSeq: 0,
      detailOpenSeq: 0,
      leaveGuardPromise: null,
      leaveApprovedSeq: -1,
      list: [],
      total: 0,
      stats: { 进行中: 0, 结题: 0, 已合成: 0, 已结题: 0, 可合成: 0 },
      listQuery: emptyQuery(),
      headerMenuColumns: HEADER_MENU_COLUMNS,
      stamping: {},
      handoffVisible: false,
      handoffSaving: false,
      handoffRow: null,
      handoffInitial: null,
      handoffForm: { synthesis_code: '', synthetic_count: '', batch_label: '' },
    }
  },
  computed: {
    canOpenDiscovery() {
      return this.canVisitDiscovery()
    },
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, DETECTION_EDIT)
    },
    canManage() {
      return canManageModule(useUserStore().userInfo, 'molecular.detection_synthesis.manage')
    },
    canEditStatus() {
      return isDetectionScreenOperator(useUserStore().userInfo)
    },
    canConcludeHandoff() {
      return isDetectionListHandoff(useUserStore().userInfo)
    },
    canDeleteOrder() {
      return isDetectionListDelete(useUserStore().userInfo)
    },
    canListAct() {
      return this.canConcludeHandoff || this.canDeleteOrder
    },
    canEditSheet() {
      return this.canEditStatus || this.canManage
    },
    tableLayout() {
      return detectionTableLayout(this.canListAct)
    },
    workbenchColumns() {
      return this.tableLayout.columns
    },
    statusTiles() {
      return [
        { status: '进行中', hint: '还没结题', tone: 'stat-blue' },
        { status: '结题', hint: '只结束这张检测单', tone: 'stat-green' },
        { status: '已合成', hint: '已交到合成与验证', tone: 'stat-orange' },
        { status: '已结题', hint: '以前的已结题', tone: 'stat-gray' },
        { status: '可合成', field: 'source_status', hint: '进度是可合成', tone: 'stat-teal' },
      ]
    },
    editorSections() {
      return detectionListSections()
    },
    detailDrawerTitle() {
      return detectionOrderTitle(this.editingRow, '检测与合成')
    },
    detailDrawerMeta() {
      return detectionOrderMeta(this.editingRow, this.detailDrawerTitle)
    },
  },
  created() {
    this.getList()
  },
  mounted() {
    if (typeof window !== 'undefined') window.addEventListener('vita-sequence-saved', this.onSequenceSaved)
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
    if (typeof window !== 'undefined') window.removeEventListener('vita-sequence-saved', this.onSequenceSaved)
    if (typeof window !== 'undefined') window.removeEventListener('beforeunload', this.onBeforeUnload)
  },
  methods: {
    buildQuery() {
      return this.buildHeaderQuery()
    },
    headerWriteTop(key, state) {
      // 状态列按显示词筛，不升到顶部五格。五格仍用原来的结题状态和进度可合成。
      if (key === 'source_status') return false
      if (key === 'status') {
        if (this.listQuery.status || this.listQuery.source_status || state.values?.length !== 1) return false
        if (!this.statusTiles.some(item => (item.field || 'status') === key && item.status === state.values[0])) return false
      }
      return workbenchHeaderMenuMixin.methods.headerWriteTop.call(this, key, state)
    },
    resultExcelFile(row) {
      return resultExcelFile(row?.files)
    },
    async downloadResultExcel(row) {
      const file = this.resultExcelFile(row)
      if (!file?.id) return
      try {
        const blob = await downloadDetectionFile(file.id)
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), file.original_name)
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载失败' } })
      }
    },
    canEditDisplayedStatus(row) {
      return canEditDisplayedStatus(row, this)
    },
    changeDisplayedStatus(row, value) {
      if (!this.canEditDisplayedStatus(row) || !MANUAL_PROGRESS_OPTIONS.includes(value)) return
      if (String(row?.source_status || '') === value) return
      row.source_status = value
      this.persistRow(row, 'source_status')
    },
    canEditField(row, key) {
      if (key === 'source_status') return this.canEditDisplayedStatus(row)
      return canEditDetectionField(key, this)
    },
    sheetCellLockReason(row, key) {
      if (!EDITABLE.has(key)) return this.sheetReadonlyLockReason(key) || '这一列不能在表格里改'
      if (key === 'remark') return this.canManage ? '' : '你没有权限修改备注'
      if (key === 'source_status') {
        if (!this.canEditStatus) return '你没有编辑状态的权限'
        if (!canEditDisplayedStatus(row, { canEditStatus: true })) return '这一档由结题、交接、送测日期、测序文件或合成日期带出'
        return ''
      }
      if (!this.canEdit) return '你没有编辑权限'
      return ''
    },
    isStamping(row, field) {
      return Boolean(this.stamping[`${row?.id}:${field}`])
    },
    sheetDirectTextValue(row, key) {
      if (key === 'source_status') return displayedStatus(row)
      if (JOINED_KEYS.has(key)) {
        const value = row?.[key]
        return Array.isArray(value) ? value.join('、') : String(value ?? '')
      }
      return workbenchExcelMixin.methods.sheetDirectTextValue.call(this, row, key)
    },
    sheetFormatter(column) {
      if (column.key === 'source_status' || JOINED_KEYS.has(column.key)) {
        return this.formatSheetCellValue
      }
      return this.sheetTypeFormatter(column)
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
    saveSheetPasteItems(entries) {
      return saveDetectionOrdersBatch(entries.map(({ payload }) => payload))
    },
    async saveRowField(row, field) {
      if (!row?.id || !this.canEditField(row, field)) return null
      if (!this.normalizeDrawerValue(row, field)) return null
      const fields = this.drawerValueKeys(field)
      if (this.rowFieldsUnchanged(row, fields)) return row
      const current = this.list.find(item => item.id === row.id)
      if (!current) return null
      const payload = this.rowSavePayload(row, fields)
      const stillCurrent = () => !this.listDisposed && this.list.includes(current)
      try {
        const saved = await this.$options.workbenchApi.save(payload)
        if (!stillCurrent() || saved?.id !== row.id || !(field in saved)) return null
        this.applySavedFields(saved, fields, row, payload)
        return saved
      } catch (error) {
        if (!stillCurrent()) return null
        notifyApiError(error, { messages: this.$options.workbenchApi.errors.save })
        if (isUnauthorizedError(error)) return null
        // 只回退本次提交的值；不要重载整页、丢掉其它草稿或覆盖正在重输的格子。
        const fresh = await fetchDetectionOrder(row.id).catch(() => null)
        if (stillCurrent() && row[field] === payload[field] && !this.queuedSaveKeys(row.id).has(field)) {
          const source = fresh?.id === row.id ? fresh : this.rowBaselines.get(row.id)
          if (source && field in source) this.applySavedFields(source, fields, row, payload)
        }
        return null
      }
    },
    applySavedFields(saved, fields, origin, payload) {
      const current = this.list.find(item => item.id === saved?.id)
      if (!current || !fields?.length) return
      const drawer = this.editingId === current.id ? this.editingRow : null
      const baseline = { ...(this.rowBaselines.get(current.id) || current) }
      for (const key of fields) {
        if (!(key in saved)) continue
        // 完整回包中未提交的字段可能已经过期，不能把它们变成下一次的 _expected。
        const writable = (target) => target === origin
          ? target[key] === payload[key]
          : !EDITABLE.has(key) || this.drawerComparable(key, target) === this.drawerComparable(key, baseline)
        if (!this.sheetEditRecordFor(current, key) && writable(current)) current[key] = saved[key]
        if (drawer && writable(drawer)) drawer[key] = this.cloneSheetValue(saved[key])
        baseline[key] = saved[key]
      }
      if ('display_status' in saved) {
        current.display_status = saved.display_status
        if (drawer) drawer.display_status = saved.display_status
      }
      this.updateRowBaseline(baseline)
    },
    acceptListRows() {
      const row = this.editingRow
      const old = this.rowBaselines.get(row?.id)
      const dirty = this.drawerDirtyFields()
      workbenchDrawerMixin.methods.acceptListRows.call(this)
      if (!old || row !== this.editingRow) return
      const next = this.rowBaselines.get(row.id)
      for (const key of dirty) next[key] = old[key]
    },
    isHandoffDirty() {
      if (!this.handoffVisible || !this.handoffInitial) return false
      return ['synthesis_code', 'synthetic_count', 'batch_label'].some(
        (key) => String(this.handoffForm?.[key] ?? '') !== String(this.handoffInitial[key] ?? ''),
      )
    },
    onHandoffVisible(visible) {
      if (!visible) this.closeHandoff()
    },
    closeHandoff(force = false) {
      if (!force && this.handoffSaving) return
      this.handoffVisible = false
      this.handoffRow = null
      this.handoffInitial = null
    },
    hasPendingLeaveWork() {
      return Boolean(
        this.handoffSaving
        || this.batchSaving
        || Object.keys(this.stamping || {}).length > 0
        || this.isHandoffDirty()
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
      if (this.detailSession && !this.detailSession.canLeave()) return false
      if (this.leaveApprovedSeq === this.openSeq) return true
      if (this.leaveGuardPromise) return this.leaveGuardPromise
      const task = (async () => {
        if (this.handoffSaving || this.batchSaving || Object.keys(this.stamping || {}).length > 0) {
          ElMessage.warning('操作正在处理，请完成后再切页')
          return false
        }
        if (this.isHandoffDirty()) {
          ElMessage.warning('请先提交或取消交接弹窗中的填写')
          return false
        }
        const pending = this.awaitRowSaves()
        if (!await this.flushAllEdits() || !await pending || this.drawerDirtyFields().length) {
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
      this.leaveApprovedSeq = -1
      this.openSeq += 1
      this.showAdvancedOps = false
      if (this.loading || !this.tabDataFetchedAt) {
        this.needsReloadOnActivate = true
      }
      this.listRequest?.cancel?.()
      this.loading = false
      this.discardDrawer()
      this.closeHandoff(true)
      this.closeHeaderMenu?.()
    },
    async closeDrawer(done) {
      if (this.editingRow) {
        const seq = ++this.openSeq
        if (this.drawerDirtyFields().length || this.rowSaveChains.size || this.sheetEditOriginal || this.pendingSheetOps.size) {
          if (!await this.flushAllEdits() || seq !== this.openSeq || !this.pageActive) return
        }
        this.discardDrawer()
      }
      done?.()
    },
    discardDrawer(rowId) {
      if (rowId != null && this.editingId !== rowId) return
      this.openSeq += 1
      this.detailOpenSeq += 1
      workbenchDrawerMixin.methods.discardDrawer.call(this, rowId)
    },
    async toggleViewMode() {
      if (!await this.flushAllEdits()) return
      this.openSeq++
      this.showAdvancedOps = false
      this.discardDrawer()
      return workbenchExcelMixin.methods.toggleViewMode.call(this)
    },
    onListLoaded(data, options) {
      workbenchCrudMixin.methods.onListLoaded.call(this, data, options)
      this.listLoaded = true
      this.needsReloadOnActivate = false
    },
    onDocumentPointerDown(event) {
      // 侧栏和标签页走路由守卫；不能在路由确认前被共用的抽屉外点击关闭。
      if (!this.$el?.contains(event.target)) return
      const target = event.target
      if (!(target instanceof Element)) return
      workbenchDrawerMixin.methods.onDocumentPointerDown.call(this, event)
    },
    onWorkbenchRowClick(row, _column, event) {
      if (this.workbenchRowClickIgnored(event)) return
      if (event?.target?.closest?.('button, a, input, textarea, .cell-editor, .date-stamp, .el-popper')) return
      return this.openDetail(row)
    },
    async rowToOpen(row) {
      const seq = ++this.openSeq
      if (!this.pageActive || !row?.id || !await this.flushAllEdits()) return null
      if (seq !== this.openSeq || this.listDisposed || !this.pageActive) return null
      return this.list.find(item => item.id === row.id)
    },
    async openDetail(row) {
      const target = await this.rowToOpen(row)
      if (!target) return
      this.detailOpenSeq += 1
      this.openDrawer(target)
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
      const field = this.statusTiles.find(item => item.status === status)?.field || 'status'
      const next = this.listQuery[field] === status ? '' : status
      this.listQuery.status = field === 'status' ? next : ''
      this.listQuery.source_status = field === 'source_status' ? next : ''
      if (this.headerFilters[field]) this.dropHeaderFilter(field)
      this.handleFilter()
    },
    applyOrder(saved, fields = ['status', 'conclusion', 'synthesis_order_id']) {
      this.applySavedFields(saved, fields)
    },
    onSequenceSaved(event) {
      if (!this.pageActive) this.needsReloadOnActivate = true
      else this.onFilesChange(event.detail)
    },
    onFilesChange(saved) {
      if (!saved?.id || !Array.isArray(saved.files)) return
      this.applyOrder(saved, ['files'])
    },
    canVisitDiscovery() {
      const name = 'DiscoveryWorkbench'
      if (!this.$router.hasRoute(name)) return false
      const roles = routeAccessRoles(useUserStore().userInfo, useAccessStore().accessCodes)
      return canAccessStartPath(this.$router.resolve({ name }).path, createAccessChecker(roles))
    },
    openSourceDiscovery(discoveryId) {
      const id = String(discoveryId || '').trim()
      if (!id || !this.canVisitDiscovery()) return
      if (this.hasPendingLeaveWork?.()) {
        this.navigateSourceDiscovery(id)
        return
      }
      rememberDiscoveryFocus(id)
      this.$router.push({ name: 'DiscoveryWorkbench' })
    },
    async navigateSourceDiscovery(id) {
      const seq = this.openSeq
      if (!await this.prepareRouteLeave() || seq !== this.openSeq || !this.pageActive) return
      this.leaveApprovedSeq = seq
      try {
        rememberDiscoveryFocus(id)
        await this.$router.push({ name: 'DiscoveryWorkbench' })
      } finally {
        if (this.leaveApprovedSeq === seq) this.leaveApprovedSeq = -1
      }
    },
    async stampDate(row, field) {
      if (!DATE_STAMPS.has(field) || !row?.id) return
      if (!this.canManage) {
        ElMessage.warning('您没有权限填写日期')
        return
      }
      const token = `${row.id}:${field}`
      if (this.stamping[token]) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const saved = await stampDetectionDate(row.id, field)
        if (!this.listDisposed && saved?.id === row.id) this.applyOrder(saved, [field])
      } catch (error) {
        if (!this.listDisposed && this.pageActive) notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    async confirmDelete(row) {
      const target = row?.id ? row : this.editingRow
      if (!this.canDeleteOrder || !target?.id) return
      const token = `${target.id}:delete`
      if (this.stamping[token]) return
      const seq = this.openSeq
      try {
        await ElMessageBox.confirm(
          `确认删除 ${target.detection_order_id || '这一张'}？只删这一张检测单，不删来源转染单，也不改转染状态。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      if (!this.canDeleteOrder || !this.pageActive || this.listDisposed || seq !== this.openSeq || !await this.flushEditorForAction(target)) return
      if (!this.pageActive || this.listDisposed || seq !== this.openSeq) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        await deleteDetectionOrder(target.id)
        if (this.listDisposed) return
        ElMessage.success('已删除')
        this.discardDrawer(target.id)
        if (this.handoffRow?.id === target.id) this.closeHandoff(true)
        if (this.pageActive) this.getList()
      } catch (error) {
        if (!this.listDisposed && this.pageActive) notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    async confirmConclude(row) {
      const target = row?.id ? row : this.editingRow
      if (!target?.id) return
      if (target.status === '结题' || target.status === '已结题') {
        ElMessage.info('这张检测单已经结题')
        return
      }
      if (target.status === '已合成' || target.synthesis_order_id) {
        ElMessage.info('这张检测单已经交接')
        return
      }
      if (!this.canConcludeHandoff) {
        ElMessage.warning('您没有权限结题')
        return
      }
      const token = `${target.id}:conclude`
      if (this.stamping[token]) return
      const seq = this.openSeq
      try {
        await ElMessageBox.confirm('结题后这张检测单标成结题，不建下游工单，也不改转染单。', '结题', { type: 'warning' })
      } catch {
        return
      }
      if (!this.canConcludeHandoff || !this.pageActive || this.listDisposed || seq !== this.openSeq || !await this.flushEditorForAction(target)) return
      if (!this.pageActive || this.listDisposed || seq !== this.openSeq) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const saved = await concludeDetectionOrder(target.id)
        if (this.listDisposed) return
        if (saved?.id === target.id) this.applyOrder(saved)
        ElMessage.success('已结题')
        if (this.pageActive) this.getList()
      } catch (error) {
        if (!this.listDisposed && this.pageActive) notifyApiError(error, { messages: { default: '结题失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    openHandoff(row) {
      const target = row?.id ? row : this.editingRow
      if (!target?.id) return
      if (target.status === '已合成' || target.synthesis_order_id) {
        ElMessage.info('这张检测单已经交接')
        return
      }
      if (target.status === '结题' || target.status === '已结题') {
        ElMessage.info('这张检测单已经结题')
        return
      }
      if (!this.canConcludeHandoff) {
        ElMessage.warning('您没有权限交接')
        return
      }
      this.handoffRow = target
      this.handoffForm = {
        synthesis_code: target.source_synthesis_code || '',
        synthetic_count: target.source_synthetic_count == null ? '' : String(target.source_synthetic_count),
        batch_label: target.source_batch_label || '',
      }
      this.handoffInitial = { ...this.handoffForm }
      this.handoffVisible = true
    },
    async submitHandoff() {
      const target = this.handoffRow
      if (!this.canConcludeHandoff || !target?.id || this.handoffSaving) return
      const synthesisCode = String(this.handoffForm.synthesis_code || '').trim()
      const batchLabel = String(this.handoffForm.batch_label || '').trim()
      const countText = String(this.handoffForm.synthetic_count ?? '').trim()
      if (!synthesisCode) {
        ElMessage.warning('请填写送测转码')
        return
      }
      if (!/^[1-9]\d*$/.test(countText)) {
        ElMessage.warning('合成个数必须是正整数')
        return
      }
      if (!batchLabel) {
        ElMessage.warning('请填写工单批次')
        return
      }
      const seq = this.openSeq
      this.handoffSaving = true
      try {
        if (!await this.flushEditorForAction(target) || seq !== this.openSeq || !this.pageActive || this.listDisposed) return
        const saved = await handoffDetectionPlasmid(target.id, {
          synthesis_code: synthesisCode,
          synthetic_count: Number(countText),
          batch_label: batchLabel,
        })
        if (this.listDisposed) return
        if (this.handoffRow === target) this.closeHandoff(true)
        const order = saved.order || saved
        if (order?.id === target.id) this.applyOrder(order)
        ElMessage.success(`已交到合成与验证 ${saved.synthesis_order_id || ''}`)
        if (this.pageActive) this.getList()
      } catch (error) {
        if (!this.listDisposed && this.pageActive) notifyApiError(error, { messages: { default: '交接失败' } })
      } finally {
        this.handoffSaving = false
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.date-stamp {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  justify-content: center;
  max-width: 100%;
  white-space: nowrap;
}

.date-stamp-text {
  font-variant-numeric: tabular-nums;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.date-stamp-btn {
  height: 24px;
  min-height: 24px;
  padding: 0 8px;
  font-size: 12px;
}

.cell-empty {
  color: var(--el-text-color-placeholder);
}

.status-cell-inline {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  max-width: 100%;
  min-width: 0;
  white-space: nowrap;
}

.conclusion-note {
  overflow: hidden;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.discovery-id-btn,
.discovery-id-text {
  display: block;
  width: 100%;
  max-width: 100%;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.list-code-text.is-clickable {
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}

.handoff-context {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  padding: 7px 10px;
  margin-bottom: 10px;
  font-size: 13px;
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.handoff-hint {
  margin: 0 0 12px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.5;
}

.handoff-form {
  display: grid;
  grid-template-columns: 80px minmax(0, 1fr);
  gap: 12px 10px;
  align-items: center;
}

.handoff-form label {
  font-size: 13px;
  color: var(--el-text-color-regular);
  text-align: right;
  white-space: nowrap;
}

.req-dot {
  margin-right: 3px;
  color: var(--el-color-danger);
}
</style>
