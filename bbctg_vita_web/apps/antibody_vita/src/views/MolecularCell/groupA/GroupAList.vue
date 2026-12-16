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
        <ElTableColumn column-key="group_a_order_id" prop="group_a_order_id" label="内部工单号" min-width="152" show-overflow-tooltip>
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
            <span v-if="canManage && !row.conclude_date && row.status !== '已取消'" @mousedown.stop @click.stop="stampList(row, 'conclude_date')">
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
              @click.stop="openSourceSynthesis(row.source_synthesis_no, $event)"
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
              @click.stop="openSourceSynthesis(row.verification_order_no, $event)"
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
              @click.stop="openTransfection(row.transfection_order_id, $event)"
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
      class="group-a-detail-drawer"
      compact-detail
      size="min(560px, 100vw)"
      label-width="92px"
      title-mark
      heading-inline
      :title="editingRow?.group_a_order_id || 'A组构建'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      :before-close="closeDrawer"
      @shift="shiftEditor"
    >
      <template #title-side>
        <WorkbenchStatusEditor
          v-if="editingRow?.status"
          :value="editingRow.status"
          :type="statusTone(editingRow.status)"
          :editable="false"
        />
      </template>
      <template #meta>
        <div v-if="editingRow" class="drawer-header-facts">
          <div v-if="drawerMetaText(editingRow)">{{ drawerMetaText(editingRow) }}</div>
          <div v-if="orderNumber(editingRow.verification_order_no) || orderNumber(editingRow.transfection_order_id)" class="drawer-related-orders">
            <small v-if="orderNumber(editingRow.verification_order_no)" class="drawer-meta-item">
              验证单
              <button
                v-if="canOpenSynthesis"
                type="button"
                class="list-code-text is-clickable"
                @click="openSourceSynthesis(editingRow.verification_order_no, $event)"
              >{{ orderNumber(editingRow.verification_order_no) }}</button>
              <span v-else class="drawer-readonly">{{ orderNumber(editingRow.verification_order_no) }}</span>
            </small>
            <small v-if="orderNumber(editingRow.transfection_order_id)" class="drawer-meta-item">
              转染单
              <button
                v-if="canOpenTransfection"
                type="button"
                class="list-code-text is-clickable"
                @click="openTransfection(editingRow.transfection_order_id, $event)"
              >{{ orderNumber(editingRow.transfection_order_id) }}</button>
              <span v-else class="drawer-readonly">{{ orderNumber(editingRow.transfection_order_id) }}</span>
            </small>
          </div>
        </div>
      </template>
      <template v-if="saveFailed" #actions>
        <ElButton size="small" :disabled="rowSaveChains.has(editingId)" @click="discardDraft">放弃修改并刷新</ElButton>
      </template>
      <template #field="{ field }">
        <div v-if="field.key === 'strategy_url'" class="url-field">
          <WorkbenchDrawerField v-if="canEditField(editingRow, field.key)" :key="editingRow.id" v-bind="drawerFieldBind(field)" />
          <a
            v-if="strategyHref(editingRow.strategy_url)"
            class="strategy-link"
            :href="strategyHref(editingRow.strategy_url)"
            target="_blank"
            rel="noopener noreferrer"
            @click.stop="onStrategyLinkClick"
          >{{ canEditField(editingRow, field.key) ? '打开' : strategyHref(editingRow.strategy_url) }}</a>
          <span v-else-if="!canEditField(editingRow, field.key)" class="drawer-readonly">{{ display(field.key) }}</span>
        </div>
        <div v-else-if="field.type === 'date' && canEditField(editingRow, field.key)" class="date-stamp-row">
          <WorkbenchDrawerField :key="editingRow.id" v-bind="drawerFieldBind(field)" />
          <ElButton size="small" @click="stampToday(field.key)">今天</ElButton>
        </div>
        <button
          v-else-if="field.key === 'source_synthesis_no' && canOpenSynthesis && orderNumber(editingRow.source_synthesis_no)"
          type="button"
          class="list-code-text is-clickable"
          @click="openSourceSynthesis(editingRow.source_synthesis_no, $event)"
        >{{ orderNumber(editingRow.source_synthesis_no) }}</button>
        <button
          v-else-if="field.key === 'verification_order_no' && canOpenSynthesis && orderNumber(editingRow.verification_order_no)"
          type="button"
          class="list-code-text is-clickable"
          @click="openSourceSynthesis(editingRow.verification_order_no, $event)"
        >{{ orderNumber(editingRow.verification_order_no) }}</button>
        <button
          v-else-if="field.key === 'transfection_order_id' && canOpenTransfection && orderNumber(editingRow.transfection_order_id)"
          type="button"
          class="list-code-text is-clickable"
          @click="openTransfection(editingRow.transfection_order_id, $event)"
        >{{ orderNumber(editingRow.transfection_order_id) }}</button>
        <WorkbenchDrawerField
          v-else-if="canEditField(editingRow, field.key)"
          :key="editingRow.id"
          v-bind="drawerFieldBind(field)"
        />
        <span v-else class="drawer-readonly">{{ display(field.key) }}</span>
      </template>
      <template #after-fields>
        <section class="file-block">
          <div class="file-slot-head">
            <h4 class="file-title">项目策略表格</h4>
            <span v-if="!canEdit && !strategyFiles.length" class="drawer-readonly">—</span>
          </div>
          <ElUpload
            v-if="canEdit"
            class="strategy-upload"
            drag
            accept=".xlsx,.xls,.csv"
            :show-file-list="false"
            :disabled="fileBusy"
            :before-upload="checkStrategyFile"
            :http-request="uploadFile"
          >
            <div class="file-slot-head">
              <span class="file-hint">拖动 xlsx、xls 或 csv 文件到这里，只存文件</span>
              <ElButton size="small" :loading="fileAction === 'upload:'" :disabled="fileBusy && fileAction !== 'upload:'">上传</ElButton>
            </div>
          </ElUpload>
          <div v-for="file in strategyFiles" :key="file.id" class="file-row">
            <button type="button" class="list-code-text is-clickable" @click="downloadFile(file, $event)">
              {{ file.original_name }}
            </button>
            <ElButton v-if="canEdit" link type="danger" size="small" :disabled="fileBusy" @click="removeFile(file)">删除</ElButton>
          </div>
        </section>
        <section v-for="[kind, sheet] in sheetSlots" :key="kind" class="file-block">
          <div class="file-slot-head">
            <h4 class="file-title">{{ kind }}</h4>
            <span v-if="canEdit" class="file-hint">xlsx、xls，一份，再传替换</span>
            <ElUpload
              v-if="canEdit"
              accept=".xlsx,.xls"
              :show-file-list="false"
              :disabled="fileBusy"
              :before-upload="checkSheetFile"
              :http-request="(options) => uploadKind(kind, options)"
            >
              <ElButton size="small" :loading="fileAction === `upload:${kind}`" :disabled="fileBusy && fileAction !== `upload:${kind}`">上传</ElButton>
            </ElUpload>
            <span v-else-if="!sheet" class="drawer-readonly">—</span>
          </div>
          <div v-if="sheet" class="file-row">
            <button type="button" class="list-code-text is-clickable" @click="downloadFile(sheet, $event)">
              {{ sheet.original_name }}
            </button>
            <ElButton v-if="canEdit" link type="danger" size="small" :disabled="fileBusy" @click="removeFile(sheet)">删除</ElButton>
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
import { getCurrentInstance } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'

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
const BREAK_TEXT_KEYS = new Set(['detection_remark', 'eng_requirement', 'eng_parent_seq'])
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
    const page = getCurrentInstance().proxy
    const flush = () => page.flushDrawer()
    onBeforeRouteLeave(flush)
    onBeforeRouteUpdate(flush)
    return { Plus }
  },
  data() {
    return {
      loading: false,
      creating: false,
      fileAction: '',
      saveFailed: false,
      list: [],
      total: 0,
      stats: {},
      flushing: null,
      waitingForEdits: false,
      loadedFilters: null,
      editorVersion: 0,
      drawerPageActive: true,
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
    fileBusy() {
      return Boolean(this.fileAction)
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
    sheetSlots() {
      return [
        ['入库单', this.inboundFile],
        ['转染单', this.transfectionSheet],
      ]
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
          queue: true,
          fields: [
            { key: 'system_order_no', label: '系统订单号', maxlength: 64 },
            { key: 'source_order_no', label: '原订单号', maxlength: 64 },
            { key: 'synthesis_code', label: '测转码', maxlength: 64 },
            { key: 'source_synthesis_no', label: '来源改造单' },
            { key: 'batch_label', label: '工单批次', wide: true, maxlength: 255 },
            { key: 'conclude_date', label: '结题日期', type: 'date', wide: true },
            { key: 'detection_remark', label: '检测备注', type: 'textarea', resize: 'vertical', wide: true, maxlength: 1000 },
          ],
        },
        {
          title: '项目',
          fields: [
            { key: 'project_code', label: '项目编号', maxlength: 64 },
            { key: 'pm', label: 'PM', maxlength: 64 },
            { key: 'target_name', label: '靶点', maxlength: 128 },
            { key: 'mouse_strain', label: '小鼠品系', maxlength: 128 },
            { key: 'target_codes', label: '靶点编号', wide: true, maxlength: 500 },
          ],
        },
        {
          title: '改造与策略',
          fields: [
            { key: 'eng_type', label: '改造类型', maxlength: 128 },
            { key: 'eng_method', label: '改造方式', maxlength: 128 },
            { key: 'eng_requirement', label: '改造要求', type: 'textarea', resize: 'vertical', wide: true, maxlength: 1000 },
            { key: 'eng_parent_seq', label: '母本序列', type: 'textarea', resize: 'vertical', wide: true, maxlength: 500 },
            { key: 'strategy_url', label: '策略地址', wide: true, maxlength: 1000 },
          ],
        },
      ]
    },
  },
  created() {
    this.getList()
  },
  activated() {
    this.drawerPageActive = true
    if (this.editingRow) this.drawerVisible = true
  },
  deactivated() {
    this.drawerPageActive = false
    if (this.rowSaveChains.has(this.editingId) || this.drawerDirtyFields().length) {
      // 兜住守卫通过后、切页完成前才产生的输入，隐藏但不清空。
      ++this.editorVersion
      this.drawerVisible = false
    } else {
      this.discardDrawer()
    }
  },
  methods: {
    drawerMetaText(row) {
      return [row?.project_code, row?.target_name, row?.pm]
        .map((item) => String(item || '').trim())
        .filter(Boolean)
        .join(' · ')
    },
    isSelectingText(event) {
      const selection = event?.view?.getSelection?.()
      return Boolean(selection && !selection.isCollapsed && event?.target && selection.containsNode?.(event.target, true))
    },
    onStrategyLinkClick(event) {
      if (this.isSelectingText(event)) event.preventDefault?.()
    },
    strategyHref(value) {
      const raw = String(value || '').trim()
      if (!raw) return ''
      // 浏览器会先删掉制表符、换行、回车，并去掉开头的控制符和空格，再认协议。
      const scheme = raw.replace(/[\t\n\r]/g, '').replace(/^[\u0000-\u001F\u0020]+/, '')
      if (/^(javascript|data|vbscript):/i.test(scheme)) return ''
      if (/^[a-z][a-z\d+.-]*:/i.test(scheme) || scheme.startsWith('//') || scheme.startsWith('/')) return raw
      if (/^[a-z\d][\w.-]*\.[a-z]{2,}(?:[/:?#]|$)/i.test(scheme)) return `https://${raw}`
      return raw
    },
    canEditField(row, key) {
      if (!row?.id) return false
      return key === 'conclude_date' ? this.canManage : this.canEdit && TEXT_KEYS.has(key)
    },
    drawerFieldBind(field) {
      const row = this.editingRow
      const bind = workbenchDrawerMixin.methods.drawerFieldBind.call(this, field)
      return {
        ...bind,
        onInput: (value) => {
          if (row !== this.editingRow || !this.canEditField(row, field.key)) return
          bind.onInput(value)
        },
        onChange: (value) => {
          if (row !== this.editingRow || !this.canEditField(row, field.key)) return
          return bind.onChange(value)
        },
        onBlur: () => {
          if (row !== this.editingRow || !this.canEditField(row, field.key)) return
          return bind.onBlur()
        },
      }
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
    drawerDirtyFields(row = this.editingRow) {
      const baseline = this.rowBaselines.get(row?.id)
      if (!row || !baseline) return []
      return this.drawerFieldDefs
        .map((field) => field.key)
        .filter((key) => this.canEditField(row, key) && this.drawerComparable(key, row) !== this.drawerComparable(key, baseline))
    },
    display(key) {
      const raw = this.drawerComparable(key, this.editingRow)
      if (!raw.trim()) return '—'
      return BREAK_TEXT_KEYS.has(key) ? raw : raw.trim()
    },
    expectedFieldValue(rowId, key) {
      const raw = this.rowBaselines.get(rowId)?.[key]
      if (key === 'target_codes') {
        if (Array.isArray(raw)) return [...raw]
        return raw ? String(raw).split(/[&,，]+/).map((item) => item.trim()).filter(Boolean) : []
      }
      if (raw == null) return null
      const text = String(raw)
      return text.trim() ? text : null
    },
    async getList() {
      if (this.editingRow) {
        const latest = this.beginListRequest()
        this.waitingForEdits = true
        let saved = false
        try {
          saved = await this.flushDrawer()
        } finally {
          this.waitingForEdits = false
        }
        if (!latest()) return false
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
        return this.loadListPage(fetchGroupAList, '加载 A组构建失败', { silent: true })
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
      const before = this.rowBaselines.get(selected.id)
      const dirty = this.drawerDirtyFields()
      const queued = this.queuedSaveKeys(selected.id)
      if (!dirty.length && !queued.size) {
        this.editingRow = { ...selected }
      } else {
        this.syncDrawerRowFields(selected, Object.keys(selected).filter((key) => !queued.has(key)))
      }
      this.updateRowBaseline(selected)
      if (before) {
        const next = this.rowBaselines.get(selected.id)
        for (const key of [...dirty, ...queued]) {
          if (key in before) next[key] = before[key]
          else delete next[key]
        }
      }
      if (!this.drawerDirtyFields().length) this.saveFailed = false
    },
    selectStatus(status) {
      this.listQuery.status = this.listQuery.status === status ? '' : status
      this.handleFilter()
    },
    onDocumentPointerDown(event) {
      // 侧栏、页签等导航成功后才关抽屉；筛选和翻页则等列表回包。
      if (this.$el?.contains?.(event?.target) && event.target.closest?.('.el-table__row, .vxe-body--row')) {
        workbenchDrawerMixin.methods.onDocumentPointerDown.call(this, event)
        return
      }
      this.rowPress = null
    },
    discardDrawer(rowId) {
      if (rowId != null && this.editingId !== rowId) return
      ++this.editorVersion
      this.saveFailed = false
      this.editingId = null
      this.editingRow = null
      this.drawerVisible = false
    },
    async discardDraft() {
      const rowId = this.editingId
      if (!this.editingRow || this.rowSaveChains.has(rowId)) return
      ++this.editorVersion
      const baseline = this.rowBaselines.get(rowId)
      if (baseline) this.editingRow = { ...baseline }
      this.saveFailed = false
      return this.loadListPage(fetchGroupAList, '加载 A组构建失败')
    },
    async openDrawer(row, _column, event) {
      if (event && this.workbenchRowClickIgnored?.(event)) return
      if (this.isSelectingText(event) || !row?.id) return
      if (this.editingId === row.id) return this.closeDrawer()
      const version = ++this.editorVersion
      if (this.editingRow && !await this.flushDrawer()) return
      if (this.listDisposed || !this.drawerPageActive || version !== this.editorVersion) return
      const next = this.list.find((item) => item.id === row.id)
      if (next) this.applyOrder(next)
    },
    shiftEditor(step) {
      const next = this.list[this.editingIndex + step]
      if (next) return this.openDrawer(next)
    },
    async closeDrawer(done) {
      if (!this.drawerPageActive) return false
      const version = ++this.editorVersion
      if (!await this.flushDrawer() || this.listDisposed || version !== this.editorVersion) {
        if (version === this.editorVersion && this.editingRow) this.drawerVisible = this.drawerPageActive
        return false
      }
      this.discardDrawer()
      if (typeof done === 'function') done()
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
    async openSourceSynthesis(orderNo, event) {
      if (this.isSelectingText(event)) return
      const id = this.orderNumber(orderNo)
      if (this.editingRow?.id && !await this.flushDrawer()) return
      if (!id || !this.canVisitOrderPage('DiscoverySynthesisProgress')) return
      rememberSynthesisFocus(id)
      this.$router.push({ name: 'DiscoverySynthesisProgress' })
    },
    async openTransfection(orderNo, event) {
      if (this.isSelectingText(event)) return
      const id = this.orderNumber(orderNo)
      if (this.editingRow?.id && !await this.flushDrawer()) return
      if (!id || !this.canVisitOrderPage('TransfectionList')) return
      this.$router.push({ name: 'TransfectionList', query: { order: id } })
    },
    applyOrder(order) {
      this.saveFailed = false
      this.editingId = order.id
      this.editingRow = { ...order }
      this.updateRowBaseline(order)
      this.drawerVisible = true
    },
    flushDrawer() {
      const active = typeof document !== 'undefined' ? document.activeElement : null
      if (active?.closest?.('.group-a-detail-drawer')) {
        this.takeTypedDrawerDate()
        active.blur?.()
      }
      if (!this.editingRow) return Promise.resolve(true)
      if (!this.flushing) {
        this.flushing = this.flushManual(this.editingRow).finally(() => { this.flushing = null })
      }
      return this.flushing
    },
    async flushManual(row) {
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
        const refreshed = !this.listDisposed && version === this.editorVersion && await this.getList()
        const fresh = refreshed && !this.listDisposed && version === this.editorVersion
          && this.list.find((item) => item.id === saved.id)
        if (fresh) this.applyOrder(fresh)
        if (!this.listDisposed) {
          ElMessage.success(fresh ? '已新建，系统订单号请手填' : `已新建 ${saved.group_a_order_id}`)
        }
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
      if (!saved?.id) return
      const listed = this.list.find((item) => item.id === saved.id)
      const row = this.editingId === saved.id ? this.editingRow : null
      const baseline = this.rowBaselines?.get?.(saved.id)
      for (const key of fields) {
        if (!(key in saved)) continue
        if (listed) listed[key] = saved[key]
        if (row && baseline) {
          const previous = key in sent ? sent : baseline
          if (this.drawerComparable(key, row) === this.drawerComparable(key, previous)) {
            row[key] = saved[key]
          }
        }
        if (baseline) baseline[key] = saved[key]
      }
    },
    async saveRowField(row, key) {
      if (row !== this.editingRow || !this.canEditField(row, key)) return null
      if (this.rowFieldsUnchanged(row, [key])) return
      const payload = {
        id: row.id,
        [key]: this.drawerComparable(key, row),
        _expected: { [key]: this.expectedFieldValue(row.id, key) },
      }
      try {
        const saved = await saveGroupAOrder(payload)
        if (saved?.id !== row.id || row !== this.editingRow) return null
        const fields = key === 'conclude_date' ? [key, 'status'] : [key]
        this.patchRow(saved, fields, payload)
        if (!this.drawerDirtyFields(row).length) this.saveFailed = false
        this.refreshAfterSave(...fields)
        return saved
      } catch (error) {
        if (row === this.editingRow) this.saveFailed = true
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
    checkSheetFile(file) {
      if (/\.xlsx?$/i.test(file.name)) return true
      ElMessage.warning('入库单和转染单只收 xlsx 或 xls 文件')
      return false
    },
    async uploadFile(options) {
      await this.uploadKind('', options)
    },
    async uploadKind(kind, options) {
      if (!this.canEdit || !this.editingRow?.id || this.fileBusy) return
      const rowId = this.editingRow.id
      this.fileAction = `upload:${kind}`
      try {
        if (!await this.flushDrawer() || this.editingId !== rowId) return
        const saved = await uploadGroupAFile(rowId, options.file, kind)
        this.patchRow(saved, ['files'])
        options.onSuccess?.(saved)
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '上传失败' } })
      } finally {
        this.fileAction = ''
      }
    },
    async removeFile(file) {
      if (!this.canEdit) return
      const rowId = this.editingRow?.id
      if (!rowId || !file?.id || this.fileBusy) return
      try {
        await ElMessageBox.confirm(`删除 ${file.original_name}？`, '删除文件', { type: 'warning' })
      } catch {
        return
      }
      if (!this.canEdit || this.editingId !== rowId || this.fileBusy) return
      this.fileAction = 'remove'
      try {
        if (!await this.flushDrawer() || this.editingId !== rowId) return
        const saved = await deleteGroupAFile(file.id)
        this.patchRow(saved, ['files'])
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        this.fileAction = ''
      }
    },
    async downloadFile(file, event) {
      if (this.isSelectingText(event) || !file?.id) return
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
.order-text {
  cursor: text;
  user-select: text;
}

.drawer-header-facts {
  display: flex;
  flex: 1 1 100%;
  flex-direction: column;
  gap: 2px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 20px;
  overflow-wrap: anywhere;
  user-select: text;
}

.drawer-related-orders {
  display: flex;
  flex-wrap: wrap;
  gap: 0 10px;
}

.drawer-meta-item {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: baseline;
  min-width: 0;
  font-size: 12px;
}

.file-slot-head,
.file-row,
.date-stamp-row,
.url-field {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 8px;
  align-items: center;
  width: 100%;
  min-width: 0;
}

.file-slot-head,
.file-row {
  justify-content: space-between;
}

.file-block {
  margin-top: 10px;
  padding: 10px 12px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.file-title {
  display: inline-flex;
  gap: 7px;
  align-items: center;
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 650;
  line-height: 24px;
}

.file-title::before {
  flex-shrink: 0;
  width: 3px;
  height: 13px;
  background: var(--el-color-primary);
  border-radius: 2px;
  content: '';
}

.file-hint {
  flex: 1 1 160px;
  min-width: 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
  text-align: left;
  overflow-wrap: anywhere;
}

.strategy-upload,
.strategy-upload :deep(.el-upload),
.strategy-upload :deep(.el-upload-dragger) {
  width: 100%;
}

.strategy-upload {
  margin-top: 6px;
}

.strategy-upload :deep(.el-upload-dragger) {
  padding: 8px 12px;
  background: var(--el-fill-color-lighter);
  border: 1px dashed var(--el-border-color);
  border-radius: 6px;
}

.file-row {
  padding: 6px 10px;
  margin-top: 6px;
  font-size: 13px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-extra-light);
  border-radius: 6px;
}

.file-row:hover {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-7);
}

.file-row > .list-code-text {
  flex: 1 1 0;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.list-data-table :deep(td.el-table__cell .cell) {
  overflow: hidden;
  line-height: 24px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.url-field :deep(.el-input) {
  flex: 1 1 180px;
  min-width: 0;
}

.date-stamp-row :deep(.el-date-editor) {
  flex: 0 1 200px;
  max-width: 100%;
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
  font-size: inherit;
  line-height: inherit;
  overflow-wrap: anywhere;
  text-align: left;
  user-select: text;
}
</style>
