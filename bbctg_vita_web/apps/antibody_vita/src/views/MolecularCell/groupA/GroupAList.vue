<template>
  <div class="workbench-list-page group-a-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <WorkbenchPageHeader
      title="A组构建"
      subtitle="点击工单查看详情，点击状态卡筛选。"
      :total="total"
    >
      <ElButton v-if="canEdit" type="primary" :icon="Plus" :loading="creating" @click="createOrder">新建</ElButton>
    </WorkbenchPageHeader>

    <WorkbenchStatusTiles
      :items="statusTiles"
      :stats="stats"
      :active="listQuery.status"
      single-row
      @select="selectStatus"
    />

    <WorkbenchKeywordFilter
      v-model="listQuery.keyword"
      v-bind="quickFilterBind"
      placeholder="工单号 / 关键词"
      title="搜索内部工单号、系统订单号、原订单号、项目编号、靶点、PM、小鼠品系、转染单号、来源改造单号"
      @search="handleFilter"
      @reset="reset"
    >
      <template #conditions>
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
      </template>
    </WorkbenchKeywordFilter>

    <WorkbenchTableCard
      :query="listQuery"
      :total="total"
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <div ref="listTableBody" class="list-table-body">
        <ElTable
          v-loading="loading"
          :height="listTableHeight"
          :data="list"
          row-key="id"
          size="large"
          border
          stripe
          highlight-current-row
          class="list-data-table"
          style="width: 100%"
          :empty-text="hasListConditions ? '没有符合条件的 A组单' : '还没有 A组单'"
          :header-cell-class-name="headerCellClassName"
          :row-class-name="workbenchRowClassName"
          @header-click="onTableHeaderClick"
          @row-click="openDrawer"
          @row-contextmenu="onWorkbenchRowContextMenu"
        >
        <ElTableColumn column-key="group_a_order_id" prop="group_a_order_id" label="内部工单号" min-width="148">
          <template #header>
            <WorkbenchHeaderLabel label="内部工单号" v-bind="headerMenuStates.group_a_order_id" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="system_order_no" prop="system_order_no" label="系统订单号" min-width="120" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="系统订单号" v-bind="headerMenuStates.system_order_no" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="source_order_no" prop="source_order_no" label="原订单号" min-width="120" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="原订单号" v-bind="headerMenuStates.source_order_no" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="synthesis_code" prop="synthesis_code" label="测转码" min-width="110" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="测转码" v-bind="headerMenuStates.synthesis_code" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="batch_label" prop="batch_label" label="工单批次" min-width="120" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="工单批次" v-bind="headerMenuStates.batch_label" />
          </template>
        </ElTableColumn>
        <ElTableColumn prop="detection_remark" label="检测备注" min-width="140" show-overflow-tooltip />
        <ElTableColumn column-key="project_code" prop="project_code" label="项目编号" min-width="110" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="项目编号" v-bind="headerMenuStates.project_code" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="target_name" prop="target_name" label="靶点" min-width="100" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="靶点" v-bind="headerMenuStates.target_name" />
          </template>
        </ElTableColumn>
        <ElTableColumn prop="mouse_strain" label="小鼠品系" width="100" show-overflow-tooltip />
        <ElTableColumn column-key="pm" prop="pm" label="PM" width="88" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="PM" v-bind="headerMenuStates.pm" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="状态" min-width="120" align="center" class-name="status-column-cell">
          <template #default="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="start_date" label="开始时间" width="112">
          <template #header>
            <WorkbenchHeaderLabel label="开始时间" v-bind="headerMenuStates.start_date" />
          </template>
          <template #default="{ row }">
            <span v-if="canManage && !row.start_date && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampList(row, 'start_date')">
              <ElButton class="list-table-action-btn" plain type="warning" :disabled="isStamping(row, 'start_date')">开始</ElButton>
            </span>
            <span v-else>{{ row.start_date || '-' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="conclude_date" label="结束时间" width="112">
          <template #header>
            <WorkbenchHeaderLabel label="结束时间" v-bind="headerMenuStates.conclude_date" />
          </template>
          <template #default="{ row }">
            <span v-if="canManage && !row.conclude_date" @mousedown.stop @click.stop="stampList(row, 'conclude_date')">
              <ElButton class="list-table-action-btn" plain type="success" :disabled="isStamping(row, 'conclude_date')">完成</ElButton>
            </span>
            <span v-else>{{ row.conclude_date || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="来源改造单" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <button
              v-if="canOpenSynthesis && orderNumber(row.source_synthesis_no)"
              type="button"
              class="list-code-text is-clickable"
              @click.stop="openSourceSynthesis(row.source_synthesis_no)"
            >{{ row.source_synthesis_no }}</button>
            <span v-else-if="row.source_synthesis_no" class="order-text" @click.stop>{{ row.source_synthesis_no }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="验证单号" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <button
              v-if="canOpenSynthesis && orderNumber(row.verification_order_no)"
              type="button"
              class="list-code-text is-clickable"
              @click.stop="openSourceSynthesis(row.verification_order_no)"
            >{{ row.verification_order_no }}</button>
            <span v-else-if="row.verification_order_no" class="order-text" @click.stop>{{ row.verification_order_no }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="transfection_order_id" label="转染单号" min-width="148" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="转染单号" v-bind="headerMenuStates.transfection_order_id" />
          </template>
          <template #default="{ row }">
            <button
              v-if="canOpenTransfection && orderNumber(row.transfection_order_id)"
              type="button"
              class="list-code-text is-clickable"
              @click.stop="openTransfection(row.transfection_order_id)"
            >{{ row.transfection_order_id }}</button>
            <span v-else-if="row.transfection_order_id" class="order-text" @click.stop>{{ row.transfection_order_id }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="canHandoff" label="操作" width="240" align="center" fixed="right" :resizable="false" class-name="action-column-cell">
          <template #default="{ row }">
            <GroupARowActions
              :row="row"
              :can-conclude="rowCanConclude(row)"
              :can-plasmid="rowCanPlasmid(row)"
              @conclude="confirmConclude"
              @delete="confirmDelete"
              @plasmid="confirmPlasmid"
            />
          </template>
        </ElTableColumn>
      </ElTable>
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />

    <WorkbenchDrawer
      v-model="drawerVisible"
      size="min(560px, 100vw)"
      label-width="92px"
      title-mark
      :title="editingRow?.group_a_order_id || 'A组构建'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      :before-close="closeDrawer"
      @shift="shiftEditor"
    >
      <template #meta>
        <p v-if="editingRow" class="drawer-header-meta">
          {{ editingRow.status }}
          <template v-if="orderNumber(editingRow.verification_order_no)">
            ·
            <button
              v-if="canOpenSynthesis"
              type="button"
              class="list-code-text is-clickable"
              @click="openSourceSynthesis(editingRow.verification_order_no)"
            >{{ editingRow.verification_order_no }}</button>
            <span v-else>{{ editingRow.verification_order_no }}</span>
          </template>
          <template v-if="orderNumber(editingRow.transfection_order_id)">
            ·
            <button
              v-if="canOpenTransfection"
              type="button"
              class="list-code-text is-clickable"
              @click="openTransfection(editingRow.transfection_order_id)"
            >{{ editingRow.transfection_order_id }}</button>
            <span v-else>{{ editingRow.transfection_order_id }}</span>
          </template>
        </p>
      </template>
      <template #field="{ field }">
        <div v-if="field.key === 'strategy_url'" class="url-field">
          <WorkbenchDrawerField v-if="canEdit" :key="editingRow.id" v-bind="drawerFieldBind(field)" />
          <a
            v-if="strategyHref(editingRow.strategy_url)"
            class="strategy-link"
            :href="strategyHref(editingRow.strategy_url)"
            target="_blank"
            rel="noopener noreferrer"
            @click.stop
          >{{ canEdit ? '打开' : strategyHref(editingRow.strategy_url) }}</a>
          <span v-else-if="!canEdit" class="drawer-value">{{ display(field.key) }}</span>
        </div>
        <div v-else-if="canManage && field.type === 'date'" class="date-stamp-row">
          <WorkbenchDrawerField :key="editingRow.id" v-bind="drawerFieldBind(field)" />
          <ElButton size="small" @click="stampToday(field.key)">今天</ElButton>
        </div>
        <button
          v-else-if="field.key === 'source_synthesis_no' && canOpenSynthesis && orderNumber(editingRow.source_synthesis_no)"
          type="button"
          class="list-code-text is-clickable"
          @click="openSourceSynthesis(editingRow.source_synthesis_no)"
        >{{ editingRow.source_synthesis_no }}</button>
        <button
          v-else-if="field.key === 'verification_order_no' && canOpenSynthesis && orderNumber(editingRow.verification_order_no)"
          type="button"
          class="list-code-text is-clickable"
          @click="openSourceSynthesis(editingRow.verification_order_no)"
        >{{ editingRow.verification_order_no }}</button>
        <button
          v-else-if="field.key === 'transfection_order_id' && canOpenTransfection && orderNumber(editingRow.transfection_order_id)"
          type="button"
          class="list-code-text is-clickable"
          @click="openTransfection(editingRow.transfection_order_id)"
        >{{ editingRow.transfection_order_id }}</button>
        <WorkbenchDrawerField
          v-else-if="canEditField(editingRow, field.key)"
          :key="editingRow.id"
          v-bind="drawerFieldBind(field)"
        />
        <span v-else class="drawer-value">{{ display(field.key) }}</span>
      </template>
      <template #after-fields>
        <section class="file-block">
          <h3 class="file-title">项目策略表格</h3>
          <ElUpload
            v-if="canEdit"
            class="strategy-upload"
            drag
            accept=".xlsx,.xls,.csv"
            :show-file-list="false"
            :disabled="uploading"
            :before-upload="checkStrategyFile"
            :http-request="uploadFile"
          >
            <div class="file-slot-head">
              <span class="file-hint">拖动 xlsx、xls 或 csv 文件到这里，只存文件</span>
              <ElButton size="small" :loading="uploading">上传</ElButton>
            </div>
          </ElUpload>
          <div v-for="file in strategyFiles" :key="file.id" class="file-row">
            <button type="button" class="list-code-text is-clickable" @click="downloadFile(file)">
              {{ file.original_name }}
            </button>
            <ElButton v-if="canEdit" link type="danger" @click="removeFile(file)">删除</ElButton>
          </div>
        </section>
        <section class="file-block">
          <h3 class="file-title">入库单</h3>
          <div v-if="canEdit" class="file-slot-head">
            <span class="file-hint">xlsx、xls，一份，再传替换</span>
            <ElUpload
              accept=".xlsx,.xls"
              :show-file-list="false"
              :disabled="uploading"
              :http-request="(options) => uploadKind('入库单', options)"
            >
              <ElButton size="small" :loading="uploading">上传</ElButton>
            </ElUpload>
          </div>
          <div v-if="inboundFile" class="file-row">
            <button type="button" class="list-code-text is-clickable" @click="downloadFile(inboundFile)">
              {{ inboundFile.original_name }}
            </button>
            <ElButton v-if="canEdit" link type="danger" @click="removeFile(inboundFile)">删除</ElButton>
          </div>
        </section>
        <section class="file-block">
          <h3 class="file-title">转染单</h3>
          <div v-if="canEdit" class="file-slot-head">
            <span class="file-hint">xlsx、xls，一份，再传替换</span>
            <ElUpload
              accept=".xlsx,.xls"
              :show-file-list="false"
              :disabled="uploading"
              :http-request="(options) => uploadKind('转染单', options)"
            >
              <ElButton size="small" :loading="uploading">上传</ElButton>
            </ElUpload>
          </div>
          <div v-if="transfectionSheet" class="file-row">
            <button type="button" class="list-code-text is-clickable" @click="downloadFile(transfectionSheet)">
              {{ transfectionSheet.original_name }}
            </button>
            <ElButton v-if="canEdit" link type="danger" @click="removeFile(transfectionSheet)">删除</ElButton>
          </div>
        </section>
      </template>
    </WorkbenchDrawer>
  </div>
</template>

<script>
import { Plus } from '@element-plus/icons-vue'
import {
  ElButton,
  ElMessage,
  ElMessageBox,
  ElTable,
  ElTableColumn,
  ElUpload,
} from 'element-plus'
import { useAccessStore, useUserStore } from '@vben/stores'

import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchStatusTiles from '#/components/workbench/WorkbenchStatusTiles.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { notifyApiError } from '#/api/errors'
import {
  concludeGroupAOrder,
  deleteGroupAFile,
  deleteGroupAOrder,
  downloadGroupAFile,
  fetchGroupAList,
  GROUP_A_EDIT,
  GROUP_A_PAGE,
  handoffGroupAToTransfection,
  saveGroupAOrder,
  uploadGroupAFile,
} from '#/api/molecularGroupA'
import {
  WorkbenchDrawer,
  WorkbenchDrawerField,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
  WorkbenchHeaderMenu,
  WorkbenchStatusEditor,
  workbenchDrawerMixin,
  workbenchHeaderMenuMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { canManageModule, routeAccessRoles } from '#/utils/molecularManage'
import { downloadBlob } from '#/utils/file-resource'
import { rememberSynthesisFocus } from '#/views/Discovery/synthesis/synthesisFocus'
import { canAccessStartPath, createAccessChecker } from '#/views/Home/home-data'

import { orderListHeaders } from '../orderListHeaders'
import GroupARowActions from './GroupARowActions.vue'

const HEADER_COLUMNS = {
  group_a_order_id: { label: '内部工单号', type: 'text', values: 'recent' },
  system_order_no: { label: '系统订单号', type: 'text', values: 'recent' },
  source_order_no: { label: '原订单号', type: 'text', values: 'recent' },
  synthesis_code: { label: '测转码', type: 'text', values: 'recent' },
  batch_label: { label: '工单批次', type: 'text', values: 'recent' },
  project_code: { label: '项目编号', type: 'text', values: 'recent', top: { query: 'project_code', kind: 'codes', viaHeader: true } },
  target_name: { label: '靶点', type: 'text', values: 'recent', top: { query: 'target_name', kind: 'contains', viaHeader: true } },
  pm: { label: 'PM', type: 'text', top: { query: 'pm', viaHeader: true } },
  start_date: { label: '开始时间', type: 'date' },
  conclude_date: { label: '结束时间', type: 'date' },
  transfection_order_id: { label: '转染单号', type: 'text', values: 'recent' },
}

const LIST_STAMP_KEYS = new Set(['start_date', 'conclude_date'])
const TEXT_KEYS = new Set([
  'system_order_no', 'source_order_no', 'synthesis_code', 'batch_label', 'detection_remark',
  'project_code', 'mouse_strain', 'pm', 'target_name', 'target_codes',
  'eng_type', 'eng_method', 'eng_requirement', 'eng_parent_seq', 'strategy_url',
])

export default {
  name: 'GroupAList',
  listFilterKey: 'groupAList',
  mixins: [listTableLockMixin, listPageMixin, workbenchDrawerMixin, workbenchHeaderMenuMixin, orderListHeaders('group-a', HEADER_COLUMNS, { status: '' })],
  components: {
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
    ElButton,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchStatusTiles,
    WorkbenchTableCard,
    ElTable,
    ElTableColumn,
    ElUpload,
    GroupARowActions,
    WorkbenchDrawer,
    WorkbenchDrawerField,
    WorkbenchStatusEditor,
  },
  setup() {
    return { Plus }
  },
  data() {
    return {
      loading: false,
      creating: false,
      uploading: false,
      list: [],
      total: 0,
      stats: {},
      flushing: null,
      waitingForEdits: false,
      loadedFilters: null,
      editorVersion: 0,
      stamping: {},
    }
  },
  computed: {
    canOpenSynthesis() {
      return this.canVisitOrderPage('DiscoverySynthesisProgress')
    },
    canOpenTransfection() {
      return this.canVisitOrderPage('TransfectionList')
    },
    canEdit() {
      const { userInfo } = useUserStore()
      return hasAccessCode(userInfo, GROUP_A_PAGE) && (hasAccessCode(userInfo, GROUP_A_EDIT) || this.canManage)
    },
    canManage() {
      return canManageModule(useUserStore().userInfo, 'molecular.group_a.manage')
    },
    canHandoff() {
      return this.canManage
    },
    strategyFiles() {
      return (this.editingRow?.files || []).filter((file) => !file.file_kind)
    },
    inboundFile() {
      return this.sheetOf('入库单')
    },
    transfectionSheet() {
      return this.sheetOf('转染单')
    },
    statusTiles() {
      return [
        { status: '待构建', hint: '还没点开始', tone: 'stat-gray' },
        { status: '构建中', hint: '已点开始', tone: 'stat-blue' },
        { status: '待交接', hint: '已点完成', tone: 'stat-blue' },
        { status: '已完成', hint: '结题和已完成', tone: 'stat-green' },
      ]
    },
    editorSections() {
      return [
        {
          title: '工单',
          fields: [
            { key: 'group_a_order_id', label: '内部工单号' },
            { key: 'status', label: '状态' },
            { key: 'system_order_no', label: '系统订单号', maxlength: 64 },
            { key: 'source_order_no', label: '原订单号', maxlength: 64 },
            { key: 'synthesis_code', label: '测转码', maxlength: 64 },
            { key: 'batch_label', label: '工单批次', maxlength: 255 },
            { key: 'source_synthesis_no', label: '来源改造单' },
            { key: 'verification_order_no', label: '验证单号' },
            { key: 'transfection_order_id', label: '转染单号', wide: true },
            { key: 'detection_remark', label: '检测备注', type: 'textarea', wide: true, maxlength: 1000 },
          ],
        },
        {
          title: '项目',
          fields: [
            { key: 'project_code', label: '项目编号', maxlength: 64 },
            { key: 'mouse_strain', label: '小鼠品系', maxlength: 128 },
            { key: 'pm', label: 'PM', maxlength: 64 },
            { key: 'target_name', label: '靶点', maxlength: 128 },
            { key: 'target_codes', label: '靶点编号', wide: true, maxlength: 500 },
          ],
        },
        {
          title: '改造与策略',
          fields: [
            { key: 'eng_type', label: '改造类型', maxlength: 128 },
            { key: 'eng_method', label: '改造方式', maxlength: 128 },
            { key: 'eng_requirement', label: '改造要求', type: 'textarea', wide: true, maxlength: 1000 },
            { key: 'eng_parent_seq', label: '母本序列', type: 'textarea', wide: true, maxlength: 500 },
            { key: 'strategy_url', label: '策略地址', wide: true, maxlength: 1000 },
            { key: 'conclude_date', label: '结题日期', type: 'date', wide: true },
          ],
        },
      ]
    },
  },
  created() {
    this.getList()
  },
  beforeRouteLeave() {
    return this.flushDrawer()
  },
  methods: {
    strategyHref(value) {
      const raw = String(value || '').trim()
      if (!raw) return ''
      // 浏览器会先删掉制表符、换行、回车，并去掉开头的控制符和空格，再认协议。
      const scheme = raw.replace(/[\t\n\r]/g, '').replace(/^[\u0000-\u001F\u0020]+/, '')
      if (/^(javascript|data|vbscript):/i.test(scheme)) return ''
      return raw
    },
    canEditField(row, key) {
      if (!row?.id) return false
      return key === 'conclude_date' ? this.canManage : this.canEdit && TEXT_KEYS.has(key)
    },
    // A 组名称和编号各自手填，不能按工作台联动靶点合并提交。
    drawerValueKeys(key) {
      return [key]
    },
    drawerComparable(key, row) {
      const value = row?.[key]
      return key === 'target_codes' && Array.isArray(value) ? value.join('&') : String(value ?? '')
    },
    drawerFieldValue(field, row) {
      return this.drawerComparable(field.key, row)
    },
    display(key) {
      return this.drawerComparable(key, this.editingRow) || '—'
    },
    async getList() {
      if (this.editingRow) {
        const latest = this.beginListRequest()
        this.waitingForEdits = true
        const saved = await this.flushDrawer()
        if (!latest()) return false
        this.waitingForEdits = false
        if (!saved) {
          this.loading = false
          if (this.loadedFilters) {
            this.listQuery = { ...this.loadedFilters.query, keyword: this.listQuery.keyword }
            this.headerFilters = this.loadedFilters.headers
          }
          return false
        }
      }
      return this.loadListPage(fetchGroupAList, '加载 A组构建失败')
    },
    refreshAfterSave(...fields) {
      // 查询已在等补存就沿用那次查询；字段自动刷新不可让用户刚聚焦的下一格失焦。
      if (this.waitingForEdits) return
      const { keyword, sort_field } = this.listQuery
      const filtered = fields.some((key) => this.headerFilterState(key) || sort_field === key)
      if (this.loading || filtered || keyword?.trim() || fields.includes('status')) {
        return this.loadListPage(fetchGroupAList, '加载 A组构建失败')
      }
    },
    onPageLoaded(data) {
      this.listQuery.page = data?.page || this.listQuery.page
      this.stats = data?.stats || {}
      this.loadedFilters = { query: { ...this.listQuery }, headers: { ...this.headerFilters } }
      if (!this.editingRow) return
      const selected = this.list.find((row) => row.id === this.editingId)
      if (!selected) {
        if (this.rowSaveChains.has(this.editingId) || this.drawerDirtyFields().length) return this.closeDrawer()
        this.discardDrawer()
        return
      }
      this.syncDrawerRowFields(selected)
      this.updateRowBaseline(selected)
    },
    selectStatus(status) {
      this.listQuery.status = this.listQuery.status === status ? '' : status
      this.handleFilter()
    },
    onDocumentPointerDown(event) {
      // 页内筛选、翻页由列表回包决定是否关抽屉；行内按下仍由共用逻辑记起点防留白拖选误触。
      if (!this.$el?.contains?.(event?.target) || event?.target?.closest?.('.el-table__row, .vxe-body--row')) {
        workbenchDrawerMixin.methods.onDocumentPointerDown.call(this, event)
        return
      }
      this.rowPress = null
    },
    async openDrawer(row, _column, event) {
      if (event && this.workbenchRowClickIgnored?.(event)) return
      const selection = event?.view?.getSelection?.()
      if (selection && !selection.isCollapsed && event?.target && selection.containsNode?.(event.target, true)) return
      if (!row?.id) return
      if (this.editingId === row.id) return this.closeDrawer()
      const version = ++this.editorVersion
      if (this.editingRow && !await this.flushDrawer()) return
      if (version !== this.editorVersion) return
      const next = this.list.find((item) => item.id === row.id)
      if (next) this.applyOrder(next)
    },
    shiftEditor(step) {
      const next = this.list[this.editingIndex + step]
      if (next) return this.openDrawer(next)
    },
    async closeDrawer(done) {
      const version = ++this.editorVersion
      if (!await this.flushDrawer() || version !== this.editorVersion) return false
      if (typeof done === 'function') done()
      this.discardDrawer()
      return true
    },
    orderNumber(value) {
      return String(value || '').trim()
    },
    canVisitOrderPage(name) {
      if (!this.$router.hasRoute(name)) return false
      const roles = routeAccessRoles(useUserStore().userInfo, useAccessStore().accessCodes)
      return canAccessStartPath(this.$router.resolve({ name }).path, createAccessChecker(roles))
    },
    async openSourceSynthesis(orderNo) {
      const id = this.orderNumber(orderNo)
      if (this.editingRow?.id && !await this.flushDrawer()) return
      if (!id || !this.canVisitOrderPage('DiscoverySynthesisProgress')) return
      rememberSynthesisFocus(id)
      this.$router.push({ name: 'DiscoverySynthesisProgress' })
    },
    async openTransfection(orderNo) {
      const id = this.orderNumber(orderNo)
      if (this.editingRow?.id && !await this.flushDrawer()) return
      if (!id || !this.canVisitOrderPage('TransfectionList')) return
      this.$router.push({ name: 'TransfectionList', query: { order: id } })
    },
    applyOrder(order) {
      this.editingId = order.id
      this.editingRow = { ...order }
      this.rowBaselines.clear()
      this.updateRowBaseline(order)
      this.drawerVisible = true
    },
    flushDrawer() {
      if (!this.editingRow) return Promise.resolve(true)
      if (!this.flushing) {
        this.flushing = this.flushManual(this.editingRow).finally(() => { this.flushing = null })
      }
      return this.flushing
    },
    async flushManual(row) {
      const active = document.activeElement
      if (active?.closest('.workbench-drawer')) {
        this.takeTypedDrawerDate()
        active.blur()
      }
      // 先等失焦那一笔，失败不重发、不切走；名称与编号也分别按原字段补存。
      if (!await this.awaitRowSaves(row.id)) return false
      for (const key of this.drawerDirtyFields(row)) {
        if (await this.persistRow(row, key) === null) return false
      }
      return row === this.editingRow && !this.drawerDirtyFields(row).length
    },
    async createOrder() {
      if (!this.canEdit || this.creating) return
      this.creating = true
      const version = ++this.editorVersion
      try {
        if (!await this.flushDrawer()) return
        const saved = await saveGroupAOrder({})
        const refreshed = version === this.editorVersion && await this.getList()
        const fresh = refreshed && version === this.editorVersion && this.list.find((item) => item.id === saved.id)
        if (fresh) await this.openDrawer(fresh)
        ElMessage.success(fresh ? '已新建，系统订单号请手填' : `已新建 ${saved.group_a_order_id}`)
      } catch (error) {
        notifyApiError(error, { messages: { default: '新建失败' } })
      } finally {
        this.creating = false
      }
    },
    todayText() {
      const now = new Date()
      const month = String(now.getMonth() + 1).padStart(2, '0')
      const day = String(now.getDate()).padStart(2, '0')
      return `${now.getFullYear()}-${month}-${day}`
    },
    async stampToday(key) {
      const row = this.editingRow
      if (!this.canManage || !row?.id || key !== 'conclude_date') return
      await this.persistRowValue(row, key, this.todayText())
    },
    isTerminalStatus(status) {
      return ['已结题', '已交转染', '结题', '已完成'].includes(status)
    },
    statusTone(status) {
      if (status === '构建中' || status === '待交接') return 'primary'
      if (status === '结题' || status === '已完成' || status === '已结题' || status === '已交转染') return 'success'
      return 'info'
    },
    isStamping(row, key) {
      return !!this.stamping[`${row?.id}:${key}`]
    },
    async stampList(row, key) {
      if (!this.canManage || !row?.id || !LIST_STAMP_KEYS.has(key) || row[key]) return
      if (key === 'start_date' && this.isTerminalStatus(row.status)) return
      const token = `${row.id}:${key}`
      if (this.stamping[token]) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        if (this.editingRow && !await this.flushDrawer()) return
        if (row[key]) return
        const flag = key === 'start_date' ? { mark_started: true } : { mark_finished: true }
        const saved = await saveGroupAOrder({ id: row.id, [key]: this.todayText(), ...flag })
        this.patchRow(saved, [key, 'status'])
        return this.refreshAfterSave(key, 'status')
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    patchRow(saved, fields, sent = {}) {
      // 保存与附件接口都返回整行，只接收该次操作负责的字段。
      const listed = this.list.find((item) => item.id === saved.id)
      const row = this.editingId === saved.id ? this.editingRow : null
      const baseline = row && this.rowBaselines.get(row.id)
      for (const key of fields) {
        if (!(key in saved)) continue
        if (listed) listed[key] = saved[key]
        if (!baseline) continue
        const previous = key in sent ? sent : baseline
        if (this.drawerComparable(key, row) === this.drawerComparable(key, previous)) row[key] = saved[key]
        baseline[key] = saved[key]
      }
    },
    async saveRowField(row, key) {
      if (row !== this.editingRow || !this.canEditField(row, key)) return null
      if (this.rowFieldsUnchanged(row, [key])) return
      const payload = { id: row.id, [key]: this.drawerComparable(key, row) }
      try {
        const saved = await saveGroupAOrder(payload)
        if (saved?.id !== row.id || row !== this.editingRow) return null
        const fields = key === 'conclude_date' ? [key, 'status'] : [key]
        this.patchRow(saved, fields, payload)
        this.refreshAfterSave(...fields)
        return saved
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存失败' } })
        return null
      }
    },
    sheetOn(row, kind) {
      const rows = (row?.files || []).filter((file) => file.file_kind === kind)
      return rows.length ? rows[rows.length - 1] : null
    },
    sheetOf(kind) {
      return this.sheetOn(this.editingRow, kind)
    },
    rowIsOpen(row) {
      const status = row?.status
      return status === '待构建' || status === '构建中' || status === '待交接' || status === '进行中'
    },
    rowCanConclude(row) {
      return this.canHandoff && this.rowIsOpen(row) && !!this.sheetOn(row, '入库单')
    },
    rowCanPlasmid(row) {
      return this.rowCanConclude(row) && !!this.sheetOn(row, '转染单')
    },
    async confirmDelete(row) {
      if (!this.canHandoff || !row?.id) return
      const rowId = row.id
      const code = row.group_a_order_id || '这张单'
      try {
        await ElMessageBox.confirm(`删除 ${code}？只删这一张 A组单。`, '删除', {
          type: 'warning',
          confirmButtonText: '删除',
          cancelButtonText: '取消',
        })
      } catch {
        return
      }
      if (!await this.flushDrawer()) return
      try {
        await deleteGroupAOrder(rowId)
        this.discardDrawer(rowId)
        ElMessage.success('已删除')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      }
    },
    async confirmConclude(row) {
      if (!this.rowCanConclude(row)) return
      const rowId = row.id
      try {
        await ElMessageBox.confirm('直接结题后这张 A组单标成结题，不建下游单。', '直接结题', { type: 'warning' })
      } catch {
        return
      }
      if (!await this.flushDrawer()) return
      try {
        const saved = await concludeGroupAOrder(rowId)
        this.patchRow(saved, ['status'])
        ElMessage.success('已标成结题')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '结题失败' } })
      }
    },
    async confirmPlasmid(row) {
      if (!this.rowCanPlasmid(row)) return
      const rowId = row.id
      try {
        await ElMessageBox.confirm(
          '新建一张质粒转染，状态待转染。同一张 A组单只能交一次。',
          '交质粒转染',
          { type: 'warning' },
        )
      } catch {
        return
      }
      if (!await this.flushDrawer()) return
      try {
        const saved = await handoffGroupAToTransfection(rowId)
        this.patchRow(saved, ['status', 'transfection_order_id'])
        ElMessage.success(`已交到质粒转染 ${saved.transfection_order_id || ''}`)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '交接失败' } })
      }
    },
    checkStrategyFile(file) {
      if (/\.(xlsx?|csv)$/i.test(file.name)) return true
      ElMessage.warning('项目策略表格只收 xlsx、xls 或 csv 文件')
      return false
    },
    async uploadFile(options) {
      await this.uploadKind('', options)
    },
    async uploadKind(kind, options) {
      if (!this.canEdit || !this.editingRow?.id) return
      const rowId = this.editingRow.id
      this.uploading = true
      try {
        if (!await this.flushDrawer() || this.editingId !== rowId) return
        const saved = await uploadGroupAFile(rowId, options.file, kind)
        this.patchRow(saved, ['files'])
        options.onSuccess?.(saved)
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '上传失败' } })
      } finally {
        this.uploading = false
      }
    },
    async removeFile(file) {
      if (!this.canEdit) return
      try {
        await ElMessageBox.confirm(`删除 ${file.original_name}？`, '删除文件', { type: 'warning' })
      } catch {
        return
      }
      if (!await this.flushDrawer()) return
      try {
        const saved = await deleteGroupAFile(file.id)
        this.patchRow(saved, ['files'])
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      }
    },
    async downloadFile(file) {
      try {
        const blob = await downloadGroupAFile(file.id)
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
.order-text,
.drawer-value {
  cursor: text;
  user-select: text;
}

.drawer-header-meta {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 20px;
  overflow-wrap: anywhere;
  user-select: text;
}

.drawer-value {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.file-slot-head,
.file-row,
.date-stamp-row,
.url-field {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  width: 100%;
  min-width: 0;
}

.file-block + .file-block {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.file-title {
  margin: 0 0 6px;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 650;
  line-height: 1.4;
}

.file-hint {
  flex: 1 1 160px;
  min-width: 0;
  color: var(--el-text-color-regular);
  font-size: 12px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.file-slot-head,
.file-row {
  justify-content: space-between;
}

.file-row > .list-code-text {
  flex: 1 1 160px;
  min-width: 0;
}

.strategy-upload :deep(.el-upload-dragger) {
  padding: 8px 12px;
}

.file-row {
  margin-top: 4px;
  font-size: 13px;
}

.url-field :deep(.el-input),
.date-stamp-row :deep(.el-date-editor) {
  flex: 1 1 180px;
  min-width: 0;
}

.strategy-link {
  flex: none;
  max-width: 100%;
  color: var(--el-color-primary);
  overflow-wrap: anywhere;
  user-select: text;
}

.list-code-text.is-clickable {
  max-width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
  overflow-wrap: anywhere;
  text-align: left;
  user-select: text;
}
</style>
