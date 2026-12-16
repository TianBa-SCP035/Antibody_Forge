<template>
  <div
    class="workbench-list-page reference-drug-page"
    :class="{ 'is-list-table-locked': listTableLocked }"
    @click.capture="detailSession.guardListAction"
    @keydown.enter.capture="detailSession.guardListAction"
  >
    <AdvancedOpsBar v-model="showAdvancedOps">
      <template #actions>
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
      :subtitle="isExcelMode ? '已展开全部字段，点击内部编号查看详情。' : '按编号、靶点或名称查询合成记录，点击行查看详情。'"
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
      <WorkbenchViewToggle :model-value="detailSession.viewMode" :column-reset-enabled="false" @toggle="detailSession.toggleView" />
    </WorkbenchKeywordFilter>

    <WorkbenchTableCard
      :query="listQuery"
      :total="total"
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <p class="list-scope-hint">勾选和「下载所选」仅限当前页记录，重新查询或翻页后清空勾选。</p>
      <div ref="listTableBody" class="list-table-body" @mousedown.capture="rememberRowPress">
        <ElTable
          ref="listTable"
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
          :header-cell-class-name="headerCellClassName"
          :row-class-name="({ row }) => row.id === detailSession.rowId ? 'current-row' : ''"
          @header-click="onTableHeaderClick"
          @selection-change="onSelectionChange"
          @row-click="openRow"
        >
          <ElTableColumn type="selection" width="46" align="center" fixed="left" :resizable="false" />
        <ElTableColumn column-key="ref_no" prop="ref_no" label="内部编号" min-width="164" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="内部编号" v-bind="headerMenuStates.ref_no" />
          </template>
          <template #default="{ row }">
            <button type="button" class="list-code-text is-clickable" @click.stop="detailSession.showRow(row, $event)">{{ row.ref_no }}</button>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="project_level" prop="project_level" label="项目等级" width="106">
          <template #header>
            <WorkbenchHeaderLabel label="项目等级" v-bind="headerMenuStates.project_level" />
          </template>
          <template v-if="isExcelMode" #default="{ row }">
            <OrderListCell
              v-model="row.project_level"
              label="项目等级"
              :editable="canEditCells"
              :options="['普通', '加急']"
              @commit="commitCell(row, 'project_level')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="target_name" prop="target_name" label="靶点" min-width="120" :show-overflow-tooltip="!isExcelMode">
          <template #header>
            <WorkbenchHeaderLabel label="靶点" v-bind="headerMenuStates.target_name" />
          </template>
          <template v-if="isExcelMode" #default="{ row }">
            <OrderListCell
              v-model="row.target_name"
              label="靶点"
              :editable="canEditCells"
              :maxlength="128"
              @commit="commitCell(row, 'target_name')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-for="col in visibleTextColumns"
          :key="col.key"
          :prop="col.key"
          :show-overflow-tooltip="!isExcelMode"
          :label="col.label"
          :min-width="col.width"
        >
          <template v-if="isExcelMode" #default="{ row }">
            <OrderListCell
              v-model="row[col.key]"
              :label="col.label"
              :editable="canEditCells"
              :detail="col.detail"
              :detail-context="`内部编号 ${row.ref_no || '—'}`"
              :detail-session="detailSession"
              :save-detail="(value) => commitCell(row, col.key, value)"
              :maxlength="col.max"
              @commit="commitCell(row, col.key)"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="ordered_by" prop="ordered_by" label="下单人" width="98" :show-overflow-tooltip="!isExcelMode">
          <template #header>
            <WorkbenchHeaderLabel label="下单人" v-bind="headerMenuStates.ordered_by" />
          </template>
          <template v-if="isExcelMode" #default="{ row }">
            <OrderListCell
              v-model="row.ordered_by"
              label="下单人"
              :editable="canEditOrder"
              :maxlength="64"
              @commit="commitCell(row, 'ordered_by')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="ordered_at" label="下单时间" min-width="180" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="下单时间" v-bind="headerMenuStates.ordered_at" />
          </template>
          <template #default="{ row }">
            <span style="font-variant-numeric: tabular-nums">{{ row.ordered_at || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="synthesis_started_at" label="合成开始时间" min-width="168">
          <template #header>
            <WorkbenchHeaderLabel label="合成开始时间" v-bind="headerMenuStates.synthesis_started_at" />
          </template>
          <template #default="{ row }">
            <span v-if="canManage && !row.synthesis_started_at && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampList(row, 'synthesis_started_at')">
              <ElButton class="list-table-action-btn" plain type="warning" :disabled="isStamping(row, 'synthesis_started_at')">开始</ElButton>
            </span>
            <span v-else>{{ row.synthesis_started_at || '-' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="synthesis_ended_at" label="合成结束时间" min-width="168">
          <template #header>
            <WorkbenchHeaderLabel label="合成结束时间" v-bind="headerMenuStates.synthesis_ended_at" />
          </template>
          <template #default="{ row }">
            <span v-if="canManage && !row.synthesis_ended_at" @mousedown.stop @click.stop="stampList(row, 'synthesis_ended_at')">
              <ElButton class="list-table-action-btn" plain type="success" :disabled="isStamping(row, 'synthesis_ended_at')">完成</ElButton>
            </span>
            <span v-else>{{ row.synthesis_ended_at || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="status" label="状态" min-width="120" align="center" class-name="status-column-cell">
          <template #header>
            <WorkbenchHeaderLabel label="状态" v-bind="headerMenuStates.status" />
          </template>
          <template #default="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="remarkMax" column-key="remark" prop="remark" label="备注" min-width="152" :show-overflow-tooltip="!isExcelMode">
          <template #header>
            <WorkbenchHeaderLabel label="备注" v-bind="headerMenuStates.remark" />
          </template>
          <template v-if="isExcelMode" #default="{ row }">
            <OrderListCell
              v-model="row.remark"
              label="备注"
              :editable="canManage"
              detail
              :detail-context="`内部编号 ${row.ref_no || '—'}`"
              :detail-session="detailSession"
              :save-detail="(value) => commitCell(row, 'remark', value)"
              :maxlength="remarkMax"
              @commit="commitCell(row, 'remark')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="canManage" label="操作" width="108" align="center" fixed="right" :resizable="false" class-name="action-column-cell">
          <template #default="{ row }">
            <WorkbenchRowActionGroup>
              <ElButton
                class="list-table-action-btn"
                type="danger"
                plain
                :icon="Delete"
                title="删除这一张对照药单"
                :disabled="Boolean(stamping[`${row.id}:delete`])"
                @mousedown.stop
                @click.stop="deleteRow(row)"
              >删除</ElButton>
            </WorkbenchRowActionGroup>
          </template>
        </ElTableColumn>
      </ElTable>
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
    <WorkbenchDrawer
      compact-detail
      size="min(580px, 100vw)"
      label-width="84px"
      :model-value="!!editingRow"
      :title="editingRow?.ref_no || '对照药合成'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="editingIndex > 0"
      :has-next="editingIndex >= 0 && editingIndex < list.length - 1"
      :before-close="() => detailSession.showRow(null)"
      @shift="detailSession.showRow(list[editingIndex + $event])"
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
          @commit="commitCell(row, field.key)"
        />
        <span v-else class="drawer-readonly">{{ row[field.key] || '—' }}</span>
      </template>
    </WorkbenchDrawer>
  </div>
</template>

<script>
import { Delete, Download, Plus, Upload } from '@element-plus/icons-vue'
import {
  ElButton,
  ElMessage,
  ElMessageBox,
  ElTable,
  ElTableColumn,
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
  deleteReferenceDrug,
  downloadReferenceDrugTemplate,
  exportReferenceDrugs,
  fetchReferenceDrugList,
  importReferenceDrugs,
  REFERENCE_DRUG_EDIT,
  saveReferenceDrug,
} from '#/api/molecularReferenceDrug'
import {
  WorkbenchDrawer,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
  WorkbenchHeaderMenu,
  WorkbenchStatusEditor,
  WorkbenchViewToggle,
  workbenchHeaderMenuMixin,
  workbenchRowClickMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { canManageModule } from '#/utils/molecularManage'
import { downloadListExcel, excelTimestamp } from '#/utils/downloadExcel'
import { orderListHeaders } from '../orderListHeaders'
import OrderListCell, { useOrderListDetailSession } from '../OrderListCell.vue'

const HEADER_COLUMNS = {
  ref_no: { label: '内部编号', type: 'text', values: 'recent', top: { query: 'ref_no', kind: 'codes', viaHeader: true } },
  project_level: { label: '项目等级', type: 'enum' },
  target_name: { label: '靶点', type: 'text', values: 'recent', top: { query: 'target_name', kind: 'contains', viaHeader: true } },
  ordered_by: { label: '下单人', type: 'text', top: { query: 'ordered_by', viaHeader: true } },
  ordered_at: { label: '下单时间', type: 'date' },
  synthesis_started_at: { label: '合成开始时间', type: 'date' },
  synthesis_ended_at: { label: '合成结束时间', type: 'date' },
  status: { label: '状态', type: 'enum', top: { query: 'status', viaHeader: true } },
  remark: { label: '备注', type: 'text', values: 'recent' },
}
const KEYWORD_FIELDS = ['ref_no', 'target_name', 'antibody_name', 'heavy_chain_name', 'light_chain_name', 'ordered_by']

const TEXT_COLUMNS = [
  { key: 'antibody_name', label: '抗体名称', width: 140, max: 255, detail: 'auto' },
  { key: 'heavy_chain_name', label: '重链名称', width: 140, max: 255, detail: 'auto' },
  { key: 'heavy_chain_seq', label: '重链序列', width: 180, max: 20000, detail: true },
  { key: 'light_chain_name', label: '轻链名称', width: 140, max: 255, detail: 'auto' },
  { key: 'light_chain_seq', label: '轻链序列', width: 180, max: 20000, detail: true },
]
const CELL_KEYS = [
  'target_name',
  ...TEXT_COLUMNS.map((col) => col.key),
  'ordered_by',
  'ordered_at',
  'project_level',
  'remark',
]
const ORDER_EDITORS = new Set(['杨静', '王雅洁'])

export default {
  name: 'ReferenceDrugList',
  listFilterKey: 'referenceDrugList',
  mixins: [listTableLockMixin, listPageMixin, workbenchRowClickMixin, workbenchHeaderMenuMixin, orderListHeaders('reference-drug', HEADER_COLUMNS, {}, KEYWORD_FIELDS)],
  components: {
    WorkbenchDrawer,
    WorkbenchViewToggle,
    AdvancedOpsBar,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
    ElButton,
    OrderListCell,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchRowActionGroup,
    WorkbenchTableCard,
    ElTable,
    ElTableColumn,
    ElUpload,
    WorkbenchStatusEditor,
  },
  setup() {
    return { Delete, Download, Plus, Upload, detailSession: useOrderListDetailSession('ReferenceDrugList') }
  },
  data() {
    return {
      loading: false,
      showAdvancedOps: false,
      creating: false,
      importing: false,
      exporting: false,
      list: [],
      total: 0,
      selectedRows: [],
      storedStatus: '已入库',
      baselines: {},
      stamping: {},
      remarkMax: 0,
      textColumns: TEXT_COLUMNS,
    }
  },
  computed: {
    isExcelMode() {
      return this.detailSession.viewMode === 'excel'
    },
    visibleTextColumns() {
      return this.isExcelMode ? this.textColumns : this.textColumns.filter(col => col.key === 'antibody_name')
    },
    editingIndex() {
      const id = this.detailSession.rowId
      return id == null ? -1 : this.list.findIndex(row => row.id === id)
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
        { title: '名称与序列', fields: this.textColumns.map(col => ({ ...col, wide: true, editable })) },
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
  },
  created() {
    this.getList()
  },
  methods: {
    openRow(row, column, event) {
      if (this.isExcelMode || column?.type === 'selection' || this.workbenchRowClickIgnored(event)) return
      this.detailSession.showRow(row)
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
      for (const row of rows) {
        baselines[row.id] = Object.fromEntries(CELL_KEYS.map((key) => [key, row[key] ?? '']))
      }
      this.baselines = baselines
    },
    getList() {
      this.$refs.listTable?.clearSelection()
      this.selectedRows = []
      return this.loadListPage(
        async (query) => this.detailSession.afterDetail(await fetchReferenceDrugList(query)),
        '加载对照药合成失败',
      )
    },
    onPageLoaded(data) {
      this.listQuery.page = data?.page || this.listQuery.page
      this.selectedRows = []
      this.remarkMax = Number(data?.remark_limit) || 0
      this.list = this.list.map((row) => this.blankCell(row))
      if (this.detailSession?.rowId != null && !this.editingRow) this.detailSession.showRow(null)
      this.remember(this.list)
    },
    onSelectionChange(rows) {
      this.selectedRows = rows || []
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
        const saved = await saveReferenceDrug({ id: row.id, [key]: this.nowText(), ...flag })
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
      const current = this.list.find((item) => item.id === saved?.id)
      if (!current) return
      const normalized = this.blankCell(saved)
      const nextBase = { ...(this.baselines[saved.id] || {}) }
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
        [saved.id]: nextBase,
      }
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
        const saved = await saveReferenceDrug({ id: row.id, [key]: value })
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
</style>
