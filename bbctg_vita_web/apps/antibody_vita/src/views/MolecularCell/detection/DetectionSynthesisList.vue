<template>
  <div class="detection-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">检测与合成</h1>
        <p class="page-subtitle">PCR 转染收完后在这里检测。可以结题，或交接到合成与验证。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">共 {{ total }} 条</span>
      </div>
    </div>

    <section class="workbench-panel">
      <div class="stats-strip">
        <button
          v-for="item in statusTiles"
          :key="item.status"
          type="button"
          class="stat-tile stat-tile-interactive"
          :class="[item.tone, { 'stat-tile-active': tileActive(item) }]"
          @click="selectStatus(item)"
        >
          <span class="stat-copy">
            <span class="stat-label">{{ item.status }}</span>
            <small>{{ item.hint }}</small>
          </span>
          <strong class="stat-value">{{ stats[item.status] || 0 }}</strong>
        </button>
      </div>
    </section>

    <div class="filter-strip">
      <ElInput
        v-model="listQuery.keyword"
        class="filter-keyword"
        clearable
        placeholder="单号、项目、靶点、PM、来源发现 ID"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <ElButton type="primary" @click="handleFilter">查询</ElButton>
      <ElButton @click="reset">重置</ElButton>
      <WorkbenchViewToggle
        :model-value="viewMode"
        @toggle="toggleViewMode"
        @reset-columns="resetSheetColumnOrder"
      />
    </div>

    <ElCard shadow="never" class="list-table-card">
      <div ref="listTableBody" class="list-table-body">
        <WorkbenchDataTable
          v-if="viewMode === 'workbench'"
          ref="workbenchTable"
          v-loading="loading"
          :height="listTableHeight"
          :storage-key="viewPrefsStorageKey"
          pin-first="detection_order_id"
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
          :row-class-name="workbenchRowClassName"
          @row-click="onWorkbenchRowClick"
        >
          <template #project_code="{ row }">
            <button type="button" class="list-code-text is-clickable project-code-btn" @click.stop="openPlate(row)">
              {{ row.project_code || '—' }}
            </button>
          </template>
          <template #target_name="{ row }">
            <button type="button" class="list-code-text is-clickable project-code-btn" @click.stop="openProduct(row)">
              {{ row.target_name || '—' }}
            </button>
          </template>
          <template #source_status="{ row }">
            <WorkbenchStatusEditor
              :value="row.source_status"
              :options="progressOptions"
              :type="progressTone(row.source_status)"
              :editable="canEditStatus"
              @change="(value) => persistRowValue(row, 'source_status', value)"
            />
          </template>
          <template #test_sent_on="{ row }">
            <div class="date-stamp" @mousedown.stop @click.stop>
              <span v-if="row.test_sent_on">{{ row.test_sent_on }}</span>
              <ElButton
                v-if="canManage"
                class="mol-round-action"
                round
                size="small"
                type="warning"
                :disabled="isStamping(row, 'test_sent_on')"
                @click="stampDate(row, 'test_sent_on')"
              >
                开始
              </ElButton>
            </div>
          </template>
          <template #synthesis_on="{ row }">
            <div class="date-stamp" @mousedown.stop @click.stop>
              <span v-if="row.synthesis_on">{{ row.synthesis_on }}</span>
              <ElButton
                v-if="canManage"
                class="mol-round-action"
                round
                size="small"
                type="warning"
                :disabled="isStamping(row, 'synthesis_on')"
                @click="stampDate(row, 'synthesis_on')"
              >
                开始
              </ElButton>
            </div>
          </template>
          <template #remark="{ row }">
            <ElInput
              v-if="canManage"
              v-model="row.remark"
              class="cell-control"
              size="small"
              type="textarea"
              :rows="2"
              maxlength="1000"
              @mousedown.stop
              @click.stop
              @blur="saveRowField(row, 'remark')"
            />
            <span v-else class="remark-text">{{ row.remark || '' }}</span>
          </template>
          <template #actions="{ row }">
            <DetectionRowActions :row="row" :can-edit="canManage" :can-delete="canManage" @conclude="confirmConclude" @handoff="openHandoff" @delete="confirmDelete" />
          </template>
          <template #status="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
            <span v-if="row.conclusion" class="conclusion-note">{{ row.conclusion }}</span>
          </template>
          <template #source_discovery_id="{ row }">
            <button
              v-if="row.source_discovery_id"
              type="button"
              class="list-code-text is-clickable"
              @click.stop="openSourceDiscovery(row.source_discovery_id)"
            >
              {{ row.source_discovery_id }}
            </button>
            <span v-else>—</span>
          </template>
        </WorkbenchDataTable>

        <WorkbenchSheet v-else actions-width="480">
          <template #cell-project_code="{ row }">
            <button
              type="button"
              class="list-code-text is-clickable project-code-btn"
              @mousedown.stop
              @click.stop="openPlate(row)"
            >
              {{ row.project_code || '—' }}
            </button>
          </template>
          <template #cell-target_name="{ row }">
            <button
              type="button"
              class="list-code-text is-clickable project-code-btn"
              @mousedown.stop
              @click.stop="openProduct(row)"
            >
              {{ row.target_name || '—' }}
            </button>
          </template>
          <template #cell-test_sent_on="{ row }">
            <div class="date-stamp" @mousedown.stop @click.stop>
              <span v-if="row.test_sent_on">{{ row.test_sent_on }}</span>
              <ElButton
                v-if="canManage"
                class="mol-round-action"
                round
                size="small"
                type="warning"
                :disabled="isStamping(row, 'test_sent_on')"
                @click="stampDate(row, 'test_sent_on')"
              >
                开始
              </ElButton>
            </div>
          </template>
          <template #cell-synthesis_on="{ row }">
            <div class="date-stamp" @mousedown.stop @click.stop>
              <span v-if="row.synthesis_on">{{ row.synthesis_on }}</span>
              <ElButton
                v-if="canManage"
                class="mol-round-action"
                round
                size="small"
                type="warning"
                :disabled="isStamping(row, 'synthesis_on')"
                @click="stampDate(row, 'synthesis_on')"
              >
                开始
              </ElButton>
            </div>
          </template>
          <template #cell-status="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
            <span v-if="row.conclusion" class="conclusion-note">{{ row.conclusion }}</span>
          </template>
          <template #actions="{ row }">
            <div class="sheet-actions" @mousedown.stop @click.stop>
              <ElButton class="list-table-action-btn mol-round-action" type="primary" plain round size="small" @mousedown.stop @click.stop="openDetail(row)">详情</ElButton>
              <DetectionRowActions :row="row" :can-edit="canManage" :can-delete="canManage" @conclude="confirmConclude" @handoff="openHandoff" @delete="confirmDelete" />
            </div>
          </template>
        </WorkbenchSheet>
      </div>
      <ElPagination
        v-show="total > 0"
        v-model:current-page="listQuery.page"
        v-model:page-size="listQuery.limit"
        :total="total"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        class="list-pagination"
        @size-change="handleSizeChange"
        @current-change="handleCurrentChange"
      />
    </ElCard>

    <WorkbenchDrawer
      v-model="drawerVisible"
      size="560px"
      label-width="96px"
      title-mark
      :title="editingRow?.detection_order_id || '检测与合成'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      @shift="shiftEditor"
    >
      <template #meta>
        <p v-if="editingRow" class="drawer-header-meta">
          {{ editingRow.status }}<template v-if="editingRow.conclusion"> · {{ editingRow.conclusion }}</template>
          <template v-if="editingRow.synthesis_order_id"> · {{ editingRow.synthesis_order_id }}</template>
        </p>
      </template>
      <template #actions>
        <DetectionRowActions
          v-if="editingRow"
          :row="editingRow"
          :can-edit="canManage"
          :can-delete="canManage"
          @conclude="confirmConclude"
          @handoff="openHandoff"
          @delete="confirmDelete"
        />
      </template>
      <template #field="{ field }">
        <ElSelect
          v-if="field.key === 'source_status'"
          :model-value="editingRow.source_status"
          :disabled="!canEditStatus"
          @change="(value) => persistRowValue(editingRow, 'source_status', value)"
        >
          <ElOption v-for="item in progressOptions" :key="item" :label="item" :value="item" />
        </ElSelect>
        <div v-else-if="dateStampKeys.has(field.key)" class="date-stamp">
          <span>{{ editingRow[field.key] || '—' }}</span>
          <ElButton
            v-if="canManage"
            size="small"
            type="warning"
            :disabled="isStamping(editingRow, field.key)"
            @click="stampDate(editingRow, field.key)"
          >
            开始
          </ElButton>
        </div>
        <ElInput
          v-else-if="field.key === 'remark' && canManage"
          v-model="editingRow.remark"
          type="textarea"
          :rows="3"
          maxlength="1000"
          @blur="persistRow(editingRow, 'remark')"
        />
        <span v-else-if="field.key === 'remark'" class="remark-text">{{ editingRow.remark || '' }}</span>
        <ElInput
          v-else-if="editableKeys.has(field.key)"
          v-model="editingRow[field.key]"
          maxlength="64"
          clearable
          :disabled="!canEdit"
          @blur="persistRow(editingRow, field.key)"
        />
        <button
          v-else-if="field.key === 'source_discovery_id' && editingRow.source_discovery_id"
          type="button"
          class="list-code-text is-clickable"
          @click="openSourceDiscovery(editingRow.source_discovery_id)"
        >
          {{ editingRow.source_discovery_id }} 查看
        </button>
        <span v-else>{{ display(field.key) }}</span>
      </template>
      <template #after-fields>
        <h3 class="file-title">测序文件</h3>
        <div class="file-slot-head">
          <span>上传 zip 或单个文件，后缀不限。再传一份会一起留着。</span>
          <ElUpload
            :show-file-list="false"
            :disabled="!canEdit || uploading"
            :http-request="uploadArchive"
          >
            <ElButton size="small" :disabled="!canEdit" :loading="uploading">上传文件</ElButton>
          </ElUpload>
        </div>
        <div v-for="group in archiveGroups" :key="group.zip.id" class="file-slot">
          <div class="file-slot-head">
            <button type="button" class="list-code-text is-clickable archive-name" @click="openArchivePreview(group)">
              {{ group.zip.original_name }}
            </button>
            <span class="file-slot-actions">
              <ElButton link type="primary" @click="downloadFile(group.zip)">下载</ElButton>
              <ElButton v-if="canEdit" link type="danger" @click="removeFile(group.zip, true)">删除压缩包</ElButton>
            </span>
          </div>
        </div>
        <div v-for="file in looseFiles" :key="file.id" class="file-row">
          <button type="button" class="list-code-text is-clickable" @click="downloadFile(file)">
            {{ kindLabel(file.file_kind) }} · {{ file.original_name }}
          </button>
          <ElButton v-if="canEdit" link type="danger" @click="removeFile(file)">删除</ElButton>
        </div>
      </template>
    </WorkbenchDrawer>

    <ElDrawer
      v-model="plateVisible"
      class="plate-drawer"
      :title="plateTitle"
      size="720px"
      append-to-body
      :modal="false"
    >
      <p class="plate-hint">只读，来自这张 PCR 转染的板号、重链、轻链和数量。这里不能改。</p>
      <TransfectionPcrRows
        v-if="plateRow"
        :key="plateRow.id"
        :order-id="plateRow.id"
        :rows="plateRow.pcr_rows || []"
        :can-edit="false"
        empty-text="没有板号"
      />
    </ElDrawer>

    <DetectionProductDrawer v-model="productVisible" :row="productRow" :can-edit="canEdit" />

    <ElDialog
      :model-value="Boolean(archivePreview)"
      :title="archivePreview ? archivePreview.zip.original_name : '压缩包'"
      width="520px"
      append-to-body
      @update:model-value="onArchivePreviewVisible"
    >
      <div v-if="archivePreview">
        <div v-for="file in archivePreview.files" :key="file.id" class="file-row">
          <span>{{ kindLabel(file.file_kind) }} · {{ file.original_name }}</span>
          <span class="file-slot-actions">
            <ElButton link type="primary" @click="downloadFile(file)">下载</ElButton>
            <ElButton v-if="canEdit" link type="danger" @click="removeFile(file)">删除</ElButton>
          </span>
        </div>
        <p v-if="!archivePreview.files.length" class="plate-hint">这个压缩包里没有列出文件。</p>
      </div>
    </ElDialog>

    <ElDialog v-model="handoffVisible" title="交接" width="420px" append-to-body>
      <p class="plate-hint">交到合成与验证，订单号用这张检测单号。送测转码、合成个数、工单批次按这里填的为准。</p>
      <div class="handoff-form">
        <label>送测转码</label>
        <ElInput v-model="handoffForm.synthesis_code" maxlength="64" />
        <label>合成个数</label>
        <ElInput v-model="handoffForm.synthetic_count" />
        <label>工单批次</label>
        <ElInput v-model="handoffForm.batch_label" maxlength="255" />
      </div>
      <template #footer>
        <ElButton @click="handoffVisible = false">取消</ElButton>
        <ElButton type="primary" :loading="handoffSaving" @click="submitHandoff">交接</ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<script>
import { ElButton, ElCard, ElDialog, ElDrawer, ElInput, ElMessage, ElMessageBox, ElOption, ElPagination, ElSelect, ElUpload } from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import {
  concludeDetectionOrder,
  deleteDetectionFile,
  deleteDetectionOrder,
  DETECTION_EDIT,
  DETECTION_STATUS_EDIT,
  downloadDetectionFile,
  fetchDetectionList,
  handoffDetectionPlasmid,
  saveDetectionOrder,
  stampDetectionDate,
  uploadDetectionFile,
} from '#/api/molecularDetection'
import {
  WorkbenchDataTable,
  WorkbenchDrawer,
  WorkbenchSheet,
  WorkbenchStatusEditor,
  WorkbenchViewToggle,
  workbenchCrudMixin,
  workbenchDrawerMixin,
  workbenchExcelMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { canManageModule } from '#/utils/molecularManage'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { downloadBlob } from '#/utils/file-resource'
import { rememberDiscoveryFocus } from '#/views/Discovery/workbench/discoveryFocus'
import TransfectionPcrRows from '../transfection/TransfectionPcrRows.vue'
import DetectionProductDrawer from './DetectionProductDrawer.vue'
import DetectionRowActions from './DetectionRowActions.vue'
import {
  DATE_STAMP_KEYS,
  DETECTION_VIEW_PREFS_KEY,
  EDITABLE_KEYS,
  FIELDS,
  PLACE_MISSING_AFTER,
  PROGRESS_OPTIONS,
  SHEET_COLUMN_ORDER,
  SHEET_COLUMNS,
  WORKBENCH_COLUMNS,
} from './detectionColumns'

const FILE_KIND_LABELS = { abi: 'ABI', fast: 'fast', table: '表格', clc: 'CLC', other: '其他' }
const EDITABLE = new Set(EDITABLE_KEYS)
const DATE_STAMPS = new Set(DATE_STAMP_KEYS)
const JOINED_KEYS = new Set(['plate_nos', 'target_codes'])

export default {
  name: 'DetectionSynthesisList',
  components: {
    ElButton,
    ElCard,
    ElDialog,
    ElDrawer,
    ElInput,
    ElOption,
    ElPagination,
    ElSelect,
    ElUpload,
    DetectionProductDrawer,
    DetectionRowActions,
    TransfectionPcrRows,
    WorkbenchDataTable,
    WorkbenchDrawer,
    WorkbenchSheet,
    WorkbenchStatusEditor,
    WorkbenchViewToggle,
  },
  mixins: [
    workbenchExcelMixin,
    workbenchDrawerMixin,
    workbenchCrudMixin,
    listPageMixin,
    listTableLockMixin,
  ],
  workbenchFields: FIELDS,
  workbenchApi: {
    list: fetchDetectionList,
    save: saveDetectionOrder,
    errors: {
      load: { default: '加载检测与合成失败' },
      save: { default: '保存失败' },
    },
  },
  workbenchSheet: { columns: SHEET_COLUMNS, order: SHEET_COLUMN_ORDER },
  data() {
    return {
      viewPrefsStorageKey: DETECTION_VIEW_PREFS_KEY,
      placeMissingAfter: PLACE_MISSING_AFTER,
      excelRowSelectKey: 'id',
      loading: false,
      uploading: false,
      list: [],
      total: 0,
      stats: { 进行中: 0, 结题: 0, 已合成: 0, 已结题: 0, 可合成: 0 },
      listQuery: { page: 1, limit: 20, keyword: '', status: '', source_status: '' },
      stamping: {},
      handoffVisible: false,
      handoffSaving: false,
      handoffRow: null,
      handoffForm: { synthesis_code: '', synthetic_count: '', batch_label: '' },
      plateVisible: false,
      plateRow: null,
      productVisible: false,
      productRow: null,
      archivePreviewZipId: null,
      editableKeys: EDITABLE,
      dateStampKeys: DATE_STAMPS,
      progressOptions: PROGRESS_OPTIONS,
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, DETECTION_EDIT)
    },
    canManage() {
      return canManageModule(useUserStore().userInfo, 'molecular.detection_synthesis.manage')
    },
    canEditStatus() {
      const info = useUserStore().userInfo
      return hasAccessCode(info, DETECTION_EDIT) || hasAccessCode(info, DETECTION_STATUS_EDIT)
    },
    workbenchColumns() {
      return WORKBENCH_COLUMNS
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
      return [
        {
          title: '来源',
          fields: [
            { key: 'detection_order_id', label: '检测单号' },
            { key: 'source_transfection_order_id', label: '转染单号' },
            { key: 'project_code', label: '项目编号' },
            { key: 'target_name', label: '靶点' },
            { key: 'target_codes', label: '靶点编号', wide: true },
            { key: 'transfection_type', label: '转染类型' },
            { key: 'instrument_on', label: '上机日期' },
            { key: 'source_status', label: '状态' },
            { key: 'pm', label: 'PM' },
            { key: 'mouse_strain', label: '鼠型' },
            { key: 'plate_nos', label: '板号', wide: true },
            { key: 'source_discovery_id', label: '来源发现 ID', wide: true },
          ],
        },
        {
          title: '手填',
          fields: [
            { key: 'species', label: '种属' },
            { key: 'synthesis_subtype', label: '合成亚型' },
            { key: 'project_abbr', label: '项目缩写' },
            { key: 'test_sent_on', label: '送测日期' },
            { key: 'synthesis_on', label: '合成日期' },
            { key: 'remark', label: '备注', wide: true },
            { key: 'sequence_analyst', label: '序列分析人' },
          ],
        },
      ]
    },
    plateTitle() {
      const row = this.plateRow
      if (!row) return '板号与重轻链'
      return `${row.project_code || row.detection_order_id || ''} 板号与重轻链`.trim()
    },
    archiveGroups() {
      const files = this.editingRow?.files || []
      return files.filter((item) => item.file_kind === 'zip').map((zip) => {
        const prefix = String(zip.storage_path || '').replace(/\.zip$/i, '/')
        const inner = files.filter((item) => item.file_kind !== 'zip' && String(item.storage_path || '').startsWith(prefix))
        return { zip, files: inner }
      })
    },
    looseFiles() {
      const files = this.editingRow?.files || []
      const grouped = new Set()
      this.archiveGroups.forEach((group) => {
        grouped.add(group.zip.id)
        group.files.forEach((file) => grouped.add(file.id))
      })
      return files.filter((item) => !grouped.has(item.id))
    },
    archivePreview() {
      const id = this.archivePreviewZipId
      if (id == null) return null
      return this.archiveGroups.find((group) => group.zip.id === id) || null
    },
  },
  watch: {
    drawerVisible(open) {
      if (!open) this.archivePreviewZipId = null
    },
    editingId() {
      this.archivePreviewZipId = null
    },
  },
  created() {
    this.getList()
  },
  methods: {
    buildQuery() {
      return { ...this.listQuery }
    },
    progressTone(status) {
      if (status === '检测中' || status === '已送测') return 'primary'
      if (status === '待检测') return 'warning'
      if (status === '检测完成' || status === '可合成') return 'success'
      return 'info'
    },
    statusTone(status) {
      if (status === '进行中') return 'primary'
      if (status === '结题' || status === '已结题') return 'success'
      if (status === '已合成') return 'warning'
      return 'info'
    },
    kindLabel(kind) {
      return FILE_KIND_LABELS[kind] || kind || '文件'
    },
    canEditField(_row, key) {
      if (!EDITABLE.has(key)) return false
      if (key === 'remark') return this.canManage
      if (key === 'source_status') return this.canEditStatus
      return this.canEdit
    },
    sheetCellLockReason(_row, key) {
      if (!EDITABLE.has(key)) return this.sheetReadonlyLockReason(key) || '这一列不能在表格里改'
      if (key === 'remark') return this.canManage ? '' : '你没有权限修改备注'
      if (key === 'source_status') return this.canEditStatus ? '' : '你没有编辑状态的权限'
      if (!this.canEdit) return '你没有编辑权限'
      return ''
    },
    isStamping(row, field) {
      return Boolean(this.stamping[`${row?.id}:${field}`])
    },
    sheetDirectTextValue(row, key) {
      if (key === 'source_status') return String(row?.source_status ?? '')
      if (JOINED_KEYS.has(key)) {
        const value = row?.[key]
        return Array.isArray(value) ? value.join('、') : String(value ?? '')
      }
      if (key === 'status') {
        const extra = row?.conclusion ? ` ${row.conclusion}` : ''
        return `${row?.status || ''}${extra}`.trim()
      }
      return workbenchExcelMixin.methods.sheetDirectTextValue.call(this, row, key)
    },
    sheetFormatter(column) {
      if (column.key === 'source_status' || column.key === 'status' || JOINED_KEYS.has(column.key)) {
        return this.formatSheetCellValue
      }
      return this.sheetTypeFormatter(column)
    },
    async saveSheetPasteItems(entries) {
      const items = []
      for (const { payload } of entries) {
        items.push(await saveDetectionOrder(payload))
      }
      return { items }
    },
    async saveRowField(row, field) {
      if (!row?.id || !this.canEditField(row, field)) return null
      if (!this.normalizeDrawerValue(row, field)) return null
      const fields = this.drawerValueKeys(field)
      if (this.rowFieldsUnchanged(row, fields)) return row
      return this.submitRowFields(row, fields)
    },
    async toggleViewMode() {
      this.closePlate()
      this.closeProduct()
      return workbenchExcelMixin.methods.toggleViewMode.call(this)
    },
    onListLoaded(data, options) {
      workbenchCrudMixin.methods.onListLoaded.call(this, data, options)
      if (this.plateRow) {
        const fresh = this.list.find((item) => item.id === this.plateRow.id)
        if (fresh) this.plateRow = fresh
        else this.closePlate()
      }
      if (this.productRow) {
        const fresh = this.list.find((item) => item.id === this.productRow.id)
        if (fresh) this.productRow = fresh
        else this.closeProduct()
      }
    },
    onDocumentPointerDown(event) {
      workbenchDrawerMixin.methods.onDocumentPointerDown.call(this, event)
      if (!this.plateVisible) return
      const target = event.target
      if (!(target instanceof Element)) return
      if (target.closest('.el-drawer') || target.closest('.project-code-btn')) return
      this.closePlate()
    },
    onWorkbenchRowClick(row, column, event) {
      if (this.workbenchRowClickIgnored(event)) return
      const key = column?.columnKey || column?.property
      if (key === 'project_code') {
        this.openPlate(row)
        return
      }
      if (key === 'target_name') {
        this.openProduct(row)
        return
      }
      this.openDetail(row)
    },
    openPlate(row) {
      if (!row?.id) return
      this.closeProduct()
      if (!(this.plateVisible && this.plateRow?.id === row.id)) this.closeDrawer()
      this.plateRow = this.list.find((item) => item.id === row.id) || row
      this.plateVisible = true
    },
    closePlate() {
      this.plateVisible = false
      this.plateRow = null
    },
    openDetail(row) {
      this.closePlate()
      this.closeProduct()
      this.openDrawer(row)
    },
    openProduct(row) {
      if (!row?.id) return
      this.closePlate()
      this.closeDrawer()
      this.productRow = this.list.find((item) => item.id === row.id) || row
      this.productVisible = true
    },
    closeProduct() {
      this.productVisible = false
      this.productRow = null
    },
    reset() {
      this.listQuery = { page: 1, limit: this.listQuery.limit, keyword: '', status: '', source_status: '' }
      this.getList()
    },
    tileActive(item) {
      const field = item.field || 'status'
      return this.listQuery[field] === item.status
    },
    async selectStatus(item) {
      if (this.isExcelMode && !await this.flushPendingSheetEdits()) return
      const field = item.field || 'status'
      const next = this.listQuery[field] === item.status ? '' : item.status
      this.listQuery.status = field === 'status' ? next : ''
      this.listQuery.source_status = field === 'source_status' ? next : ''
      this.handleFilter()
    },
    display(key) {
      const row = this.editingRow
      if (!row) return '—'
      if (JOINED_KEYS.has(key)) {
        const value = row[key]
        return Array.isArray(value) && value.length ? value.join('、') : '—'
      }
      const value = row[key]
      return value == null || value === '' ? '—' : value
    },
    applyOrder(saved) {
      if (!saved?.id) return
      const current = this.list.find((item) => item.id === saved.id)
      if (current) Object.assign(current, saved)
      if (this.editingId === saved.id && this.editingRow) {
        const dirty = new Set(this.drawerDirtyFields())
        Object.keys(saved).forEach((key) => {
          if (key === 'id' || dirty.has(key)) return
          this.editingRow[key] = saved[key]
        })
      }
      if (this.plateRow?.id === saved.id) this.plateRow = current || saved
      this.updateRowBaseline(current || saved)
    },
    openSourceDiscovery(discoveryId) {
      const id = String(discoveryId || '').trim()
      if (!id) return
      rememberDiscoveryFocus(id)
      this.$router.push({ name: 'DiscoveryWorkbench' })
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
        this.applyOrder(saved)
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    async confirmDelete(row) {
      const target = row?.id ? row : this.editingRow
      if (!this.canManage || !target?.id) return
      const token = `${target.id}:delete`
      if (this.stamping[token]) return
      try {
        await ElMessageBox.confirm(
          `确认删除 ${target.detection_order_id || '这一张'}？只删这一张检测单，不删来源转染单，也不改转染状态。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      this.stamping = { ...this.stamping, [token]: true }
      try {
        await deleteDetectionOrder(target.id)
        ElMessage.success('已删除')
        if (this.editingId === target.id) this.closeDrawer()
        if (this.plateRow?.id === target.id) {
          this.plateVisible = false
          this.plateRow = null
        }
        if (this.productRow?.id === target.id) {
          this.productVisible = false
          this.productRow = null
        }
        this.getList({ flushEditor: false })
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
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
      if (!this.canManage) {
        ElMessage.warning('您没有权限结题')
        return
      }
      try {
        await ElMessageBox.confirm('结题后这张检测单标成结题，不建下游工单，也不改转染单。', '结题', { type: 'warning' })
      } catch {
        return
      }
      try {
        const saved = await concludeDetectionOrder(target.id)
        this.applyOrder(saved)
        ElMessage.success('已结题')
        this.getList({ flushEditor: false })
      } catch (error) {
        notifyApiError(error, { messages: { default: '结题失败' } })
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
      if (!this.canManage) {
        ElMessage.warning('您没有权限交接')
        return
      }
      this.handoffRow = target
      this.handoffForm = {
        synthesis_code: target.source_synthesis_code || '',
        synthetic_count: target.source_synthetic_count == null ? '' : String(target.source_synthetic_count),
        batch_label: target.source_batch_label || '',
      }
      this.handoffVisible = true
    },
    async submitHandoff() {
      const target = this.handoffRow
      if (!this.canManage || !target?.id || this.handoffSaving) return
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
      this.handoffSaving = true
      try {
        const saved = await handoffDetectionPlasmid(target.id, {
          synthesis_code: synthesisCode,
          synthetic_count: Number(countText),
          batch_label: batchLabel,
        })
        this.handoffVisible = false
        this.applyOrder(saved.order || saved)
        ElMessage.success(`已交到合成与验证 ${saved.synthesis_order_id || ''}`)
        this.getList({ flushEditor: false })
      } catch (error) {
        notifyApiError(error, { messages: { default: '交接失败' } })
      } finally {
        this.handoffSaving = false
      }
    },
    async uploadArchive(options) {
      if (!this.canEdit || !this.editingRow) return
      this.uploading = true
      try {
        const saved = await uploadDetectionFile(this.editingRow.id, options.file)
        this.applyOrder(saved)
        options.onSuccess?.(saved)
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '上传失败' } })
      } finally {
        this.uploading = false
      }
    },
    async removeFile(file, wholePackage = false) {
      if (!this.canEdit) return
      const title = wholePackage ? '删除压缩包' : '删除文件'
      const message = wholePackage
        ? `删除 ${file.original_name}？包里列出的文件会一起删掉。`
        : `删除 ${file.original_name}？`
      try {
        await ElMessageBox.confirm(message, title, { type: 'warning' })
      } catch {
        return
      }
      try {
        const saved = await deleteDetectionFile(file.id)
        if (wholePackage && this.archivePreviewZipId === file.id) this.archivePreviewZipId = null
        this.applyOrder(saved)
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      }
    },
    openArchivePreview(group) {
      this.archivePreviewZipId = group?.zip?.id ?? null
    },
    onArchivePreviewVisible(open) {
      if (!open) this.archivePreviewZipId = null
    },
    async downloadFile(file) {
      try {
        const blob = await downloadDetectionFile(file.id)
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), file.original_name)
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载失败' } })
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.stats-strip {
  grid-template-columns: repeat(auto-fit, minmax(160px, 220px));
}

.date-stamp {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: center;
}

.remark-text {
  white-space: pre-wrap;
}

.handoff-form {
  display: grid;
  grid-template-columns: 72px 1fr;
  gap: 8px 10px;
  align-items: center;
}

.filter-strip {
  display: flex;
  gap: 8px;
  align-items: center;
}

.filter-keyword {
  width: 320px;
}

.conclusion-note {
  margin-left: 6px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}

.file-title {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 650;
}

.file-slot {
  margin-bottom: 10px;
}

.file-slot-head,
.file-row {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
}

.file-slot-actions {
  display: inline-flex;
  flex: none;
  gap: 4px;
  align-items: center;
}

.archive-name {
  min-width: 0;
  color: inherit;
  font: inherit;
  text-align: left;
}

.file-row {
  margin-top: 4px;
}

.list-code-text.is-clickable {
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}

.project-code-btn {
  display: inline-block;
  width: 100%;
  color: inherit;
  font: inherit;
  text-align: inherit;
}

.plate-hint {
  margin: 0 0 8px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
</style>
