<template>
  <div class="group-a-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">A组构建</h1>
        <p class="page-subtitle">自己新建。有入库单后可以直接结题，入库单和转染单都有才能交到质粒转染。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">共 {{ total }} 条</span>
        <ElButton size="small" type="primary" :loading="creating" @click="createOrder">新建</ElButton>
      </div>
    </div>

    <section class="workbench-panel">
      <div class="stats-strip">
        <button
          v-for="item in statusTiles"
          :key="item.status"
          type="button"
          class="stat-tile stat-tile-interactive"
          :class="[item.tone, { 'stat-tile-active': listQuery.status === item.status }]"
          @click="selectStatus(item.status)"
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
        placeholder="工单号、系统订单号、项目、靶点、PM"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <ElButton type="primary" @click="handleFilter">查询</ElButton>
      <ElButton @click="reset">重置</ElButton>
    </div>

    <ElCard shadow="never" class="list-table-card">
      <ElTable
        v-loading="loading"
        :data="list"
        size="large"
        border
        stripe
        highlight-current-row
        class="list-data-table"
        empty-text="还没有 A组单"
        @row-click="openDrawer"
      >
        <ElTableColumn prop="group_a_order_id" label="内部工单号" min-width="148" />
        <ElTableColumn prop="system_order_no" label="系统订单号" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="source_order_no" label="原订单号" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="synthesis_code" label="测转码" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="batch_label" label="工单批次" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="detection_remark" label="检测备注" min-width="140" show-overflow-tooltip />
        <ElTableColumn prop="project_code" label="项目编号" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="target_name" label="靶点" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="mouse_strain" label="小鼠品系" width="100" show-overflow-tooltip />
        <ElTableColumn prop="pm" label="PM" width="88" show-overflow-tooltip />
        <ElTableColumn label="状态" min-width="120" align="center" class-name="status-column-cell">
          <template #default="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="开始时间" width="112">
          <template #default="{ row }">
            <span v-if="canManage && !row.start_date && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampList(row, 'start_date')">
              <ElButton class="mol-round-action" round size="small" type="warning" :disabled="isStamping(row, 'start_date')">开始</ElButton>
            </span>
            <span v-else>{{ row.start_date || '-' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="结束时间" width="112">
          <template #default="{ row }">
            <span v-if="canManage && !row.conclude_date" @mousedown.stop @click.stop="stampList(row, 'conclude_date')">
              <ElButton class="mol-round-action" round size="small" type="success" :disabled="isStamping(row, 'conclude_date')">完成</ElButton>
            </span>
            <span v-else>{{ row.conclude_date || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="来源改造单" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <button
              v-if="row.source_synthesis_no"
              type="button"
              class="list-code-text is-clickable"
              @click.stop="openSourceSynthesis(row.source_synthesis_no)"
            >{{ row.source_synthesis_no }}</button>
          </template>
        </ElTableColumn>
        <ElTableColumn label="验证单号" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <button
              v-if="row.verification_order_no"
              type="button"
              class="list-code-text is-clickable"
              @click.stop="openSourceSynthesis(row.verification_order_no)"
            >{{ row.verification_order_no }}</button>
          </template>
        </ElTableColumn>
        <ElTableColumn label="转染单号" min-width="148" show-overflow-tooltip>
          <template #default="{ row }">
            <button
              v-if="row.transfection_order_id"
              type="button"
              class="list-code-text is-clickable"
              @click.stop="openTransfection(row.transfection_order_id)"
            >{{ row.transfection_order_id }}</button>
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="canHandoff" label="操作" width="360" align="center" fixed="right">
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
      <ElPagination
        v-show="total > 0"
        v-model:current-page="listQuery.page"
        v-model:page-size="listQuery.limit"
        :total="total"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        class="list-pagination"
        @size-change="handleFilter"
        @current-change="getList"
      />
    </ElCard>

    <WorkbenchDrawer
      v-model="drawerVisible"
      size="640px"
      label-width="108px"
      title-mark
      :title="editingRow?.group_a_order_id || 'A组构建'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrev"
      :has-next="hasNext"
      @shift="shiftEditor"
    >
      <template #meta>
        <p v-if="editingRow" class="drawer-header-meta">
          {{ editingRow.status }}
          <template v-if="editingRow.verification_order_no">
            ·
            <button
              type="button"
              class="list-code-text is-clickable"
              @click="openSourceSynthesis(editingRow.verification_order_no)"
            >{{ editingRow.verification_order_no }}</button>
          </template>
          <template v-if="editingRow.transfection_order_id">
            ·
            <button
              type="button"
              class="list-code-text is-clickable"
              @click="openTransfection(editingRow.transfection_order_id)"
            >{{ editingRow.transfection_order_id }}</button>
          </template>
        </p>
      </template>
      <template #field="{ field }">
        <ElInput
          v-if="field.key === 'target_codes'"
          v-model="codesInput"
          maxlength="500"
          clearable
          placeholder="多个用 & 连接"
          @blur="saveManual('target_codes')"
        />
        <ElInput
          v-else-if="longKeys.has(field.key)"
          v-model="editingRow[field.key]"
          type="textarea"
          :rows="3"
          :maxlength="field.key === 'eng_parent_seq' ? 500 : 1000"
          @blur="saveManual(field.key)"
        />
        <div v-else-if="field.key === 'strategy_url'" class="url-field">
          <ElInput
            v-model="editingRow.strategy_url"
            maxlength="1000"
            clearable
            @blur="saveManual('strategy_url')"
          />
          <a
            v-if="strategyHref(editingRow.strategy_url)"
            class="strategy-link"
            :href="strategyHref(editingRow.strategy_url)"
            target="_blank"
            rel="noopener noreferrer"
            @click.stop
          >{{ strategyHref(editingRow.strategy_url) }}</a>
        </div>
        <div v-else-if="canManage && dateKeys.has(field.key)" class="date-stamp-row">
          <ElDatePicker
            v-model="editingRow[field.key]"
            class="field-control"
            type="date"
            value-format="YYYY-MM-DD"
            clearable
            @change="saveManual(field.key)"
          />
          <ElButton
            v-if="stampKeys.has(field.key)"
            size="small"
            @click="stampToday(field.key)"
          >今天</ElButton>
        </div>
        <ElInput
          v-else-if="editableKeys.has(field.key) && !dateKeys.has(field.key)"
          v-model="editingRow[field.key]"
          :maxlength="textLimit(field.key)"
          clearable
          @blur="saveManual(field.key)"
        />
        <button
          v-else-if="field.key === 'source_synthesis_no' && editingRow.source_synthesis_no"
          type="button"
          class="list-code-text is-clickable"
          @click="openSourceSynthesis(editingRow.source_synthesis_no)"
        >{{ editingRow.source_synthesis_no }}</button>
        <button
          v-else-if="field.key === 'verification_order_no' && editingRow.verification_order_no"
          type="button"
          class="list-code-text is-clickable"
          @click="openSourceSynthesis(editingRow.verification_order_no)"
        >{{ editingRow.verification_order_no }}</button>
        <button
          v-else-if="field.key === 'transfection_order_id' && editingRow.transfection_order_id"
          type="button"
          class="list-code-text is-clickable"
          @click="openTransfection(editingRow.transfection_order_id)"
        >{{ editingRow.transfection_order_id }}</button>
        <span v-else>{{ display(field.key) }}</span>
      </template>
      <template #after-fields>
        <section class="file-block">
          <h3 class="file-title">项目策略表格</h3>
          <ElUpload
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
            <ElButton link type="danger" @click="removeFile(file)">删除</ElButton>
          </div>
        </section>
        <section class="file-block">
          <h3 class="file-title">入库单</h3>
          <div class="file-slot-head">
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
            <ElButton link type="danger" @click="removeFile(inboundFile)">删除</ElButton>
          </div>
        </section>
        <section class="file-block">
          <h3 class="file-title">转染单</h3>
          <div class="file-slot-head">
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
            <ElButton link type="danger" @click="removeFile(transfectionSheet)">删除</ElButton>
          </div>
        </section>
      </template>
    </WorkbenchDrawer>
  </div>
</template>

<script>
import {
  ElButton,
  ElCard,
  ElDatePicker,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElPagination,
  ElTable,
  ElTableColumn,
  ElUpload,
} from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import {
  concludeGroupAOrder,
  deleteGroupAFile,
  deleteGroupAOrder,
  downloadGroupAFile,
  fetchGroupAList,
  GROUP_A_HANDOFF,
  GROUP_A_PAGE,
  handoffGroupAToTransfection,
  saveGroupAOrder,
  uploadGroupAFile,
} from '#/api/molecularGroupA'
import { WorkbenchDrawer, WorkbenchStatusEditor } from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { canManageModule } from '#/utils/molecularManage'
import { downloadBlob } from '#/utils/file-resource'
import { rememberSynthesisFocus } from '#/views/Discovery/synthesis/synthesisFocus'

import GroupARowActions from './GroupARowActions.vue'

const EDITABLE = [
  'system_order_no',
  'source_order_no',
  'synthesis_code',
  'batch_label',
  'detection_remark',
  'project_code',
  'mouse_strain',
  'pm',
  'target_name',
  'target_codes',
  'eng_type',
  'eng_method',
  'eng_requirement',
  'eng_parent_seq',
  'strategy_url',
  'start_date',
  'conclude_date',
]
const LONG_KEYS = new Set(['eng_requirement', 'eng_parent_seq', 'detection_remark'])
const DATE_KEYS = new Set(['conclude_date'])
const STAMP_KEYS = new Set(['conclude_date'])
const LIST_STAMP_KEYS = new Set(['start_date', 'conclude_date'])
const LIMITS = {
  system_order_no: 64,
  source_order_no: 64,
  synthesis_code: 64,
  batch_label: 255,
  project_code: 64,
  mouse_strain: 128,
  pm: 64,
  target_name: 128,
  eng_type: 128,
  eng_method: 128,
}

export default {
  name: 'GroupAList',
  components: {
    ElButton,
    ElCard,
    ElDatePicker,
    ElInput,
    ElPagination,
    ElTable,
    ElTableColumn,
    ElUpload,
    GroupARowActions,
    WorkbenchDrawer,
    WorkbenchStatusEditor,
  },
  data() {
    return {
      loading: false,
      creating: false,
      uploading: false,
      list: [],
      total: 0,
      stats: {},
      listQuery: { page: 1, limit: 20, keyword: '', status: '' },
      drawerVisible: false,
      editingRow: null,
      codesInput: '',
      manualSnapshot: {},
      stamping: {},
      editableKeys: new Set(EDITABLE),
      longKeys: LONG_KEYS,
      dateKeys: DATE_KEYS,
      stampKeys: STAMP_KEYS,
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, GROUP_A_PAGE)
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
            { key: 'system_order_no', label: '系统订单号' },
            { key: 'source_order_no', label: '原订单号' },
            { key: 'synthesis_code', label: '测转码' },
            { key: 'batch_label', label: '工单批次' },
            { key: 'detection_remark', label: '检测备注', wide: true },
            { key: 'status', label: '状态' },
            { key: 'source_synthesis_no', label: '来源改造单' },
            { key: 'verification_order_no', label: '验证单号' },
            { key: 'transfection_order_id', label: '转染单号' },
          ],
        },
        {
          title: '项目',
          fields: [
            { key: 'project_code', label: '项目编号' },
            { key: 'mouse_strain', label: '小鼠品系' },
            { key: 'pm', label: 'PM' },
            { key: 'target_name', label: '靶点' },
            { key: 'target_codes', label: '靶点编号', wide: true },
          ],
        },
        {
          title: '改造与策略',
          fields: [
            { key: 'eng_type', label: '改造类型' },
            { key: 'eng_method', label: '改造方式' },
            { key: 'eng_requirement', label: '改造要求', wide: true },
            { key: 'eng_parent_seq', label: '母本序列', wide: true },
            { key: 'strategy_url', label: '策略地址', wide: true },
            { key: 'conclude_date', label: '结题日期' },
          ],
        },
      ]
    },
    editorIndex() {
      if (!this.editingRow) return -1
      return this.list.findIndex((item) => item.id === this.editingRow.id)
    },
    hasPrev() {
      return this.editorIndex > 0
    },
    hasNext() {
      return this.editorIndex >= 0 && this.editorIndex < this.list.length - 1
    },
  },
  created() {
    this.getList()
  },
  methods: {
    textLimit(key) {
      return LIMITS[key] || 128
    },
    strategyHref(value) {
      const raw = String(value || '').trim()
      if (!raw) return ''
      // 浏览器会先删掉制表符、换行、回车，并去掉开头的控制符和空格，再认协议。
      const scheme = raw.replace(/[\t\n\r]/g, '').replace(/^[\u0000-\u001F\u0020]+/, '')
      if (/^(javascript|data|vbscript):/i.test(scheme)) return ''
      return raw
    },
    joinList(value) {
      return Array.isArray(value) && value.length ? value.join('&') : '—'
    },
    display(key) {
      const row = this.editingRow
      if (!row) return '—'
      if (key === 'target_codes') return this.joinList(row[key])
      const value = row[key]
      return value == null || value === '' ? '—' : value
    },
    async getList() {
      this.loading = true
      try {
        const data = await fetchGroupAList({ ...this.listQuery })
        this.list = data?.items || []
        this.total = data?.total || 0
        this.stats = data?.stats || {}
        if (this.editingRow?.id) {
          const fresh = this.list.find((item) => item.id === this.editingRow.id)
          if (fresh) this.syncEditingOrder(fresh)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载 A组构建失败' } })
      } finally {
        this.loading = false
      }
    },
    handleFilter() {
      this.listQuery.page = 1
      this.getList()
    },
    reset() {
      this.listQuery = { page: 1, limit: this.listQuery.limit, keyword: '', status: '' }
      this.getList()
    },
    selectStatus(status) {
      this.listQuery.status = this.listQuery.status === status ? '' : status
      this.handleFilter()
    },
    fieldInputValue(order, key) {
      if (key === 'target_codes') {
        return Array.isArray(order?.target_codes) ? order.target_codes.join('&') : ''
      }
      return order?.[key] ?? ''
    },
    currentFieldValue(key) {
      if (!this.editingRow) return ''
      return key === 'target_codes' ? this.codesInput : (this.editingRow[key] ?? '')
    },
    updateListRow(order) {
      const index = this.list.findIndex((item) => item.id === order.id)
      if (index < 0) return
      const current = this.list[index]
      this.list.splice(index, 1, { ...current, ...order, files: order.files || current.files || [] })
    },
    openDrawer(row) {
      this.applyOrder(row)
      this.drawerVisible = true
    },
    openSourceSynthesis(orderNo) {
      const id = String(orderNo || '').trim()
      if (!id) return
      rememberSynthesisFocus(id)
      this.$router.push({ name: 'DiscoverySynthesisProgress' })
    },
    openTransfection(orderNo) {
      const id = String(orderNo || '').trim()
      if (!id) return
      this.$router.push({ name: 'TransfectionList', query: { order: id } })
    },
    applyOrder(order) {
      const next = { ...order, files: order.files || [] }
      this.editingRow = next
      this.codesInput = this.fieldInputValue(next, 'target_codes')
      this.manualSnapshot = Object.fromEntries(EDITABLE.map((key) => [
        key,
        this.fieldInputValue(next, key),
      ]))
      this.updateListRow(next)
    },
    syncEditingOrder(order, savedKey = null, sentValue = undefined) {
      this.updateListRow(order)
      if (!this.editingRow || this.editingRow.id !== order.id) return
      const next = { ...this.editingRow, ...order, files: order.files || this.editingRow.files || [] }
      for (const key of EDITABLE) {
        const currentVal = this.currentFieldValue(key)
        const snapVal = this.manualSnapshot[key] ?? ''
        const serverVal = this.fieldInputValue(order, key)
        if (key === savedKey) {
          this.manualSnapshot[key] = serverVal
          if (String(currentVal ?? '') !== String(sentValue ?? '')) {
            if (key !== 'target_codes') next[key] = this.editingRow[key]
          } else if (key === 'target_codes') {
            this.codesInput = serverVal
          }
        } else if (String(currentVal ?? '') !== String(snapVal)) {
          if (key !== 'target_codes') next[key] = this.editingRow[key]
        } else {
          this.manualSnapshot[key] = serverVal
          if (key === 'target_codes') this.codesInput = serverVal
        }
      }
      this.editingRow = next
    },
    shiftEditor(step) {
      const next = this.list[this.editorIndex + step]
      if (next) this.applyOrder(next)
    },
    async createOrder() {
      if (this.creating) return
      this.creating = true
      try {
        const saved = await saveGroupAOrder({})
        await this.getList()
        const fresh = this.list.find((item) => item.id === saved.id) || saved
        this.applyOrder(fresh)
        this.drawerVisible = true
        ElMessage.success('已新建，系统订单号请手填')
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
      if (!this.canManage || !row?.id || !this.stampKeys.has(key)) return
      row[key] = this.todayText()
      await this.saveManual(key)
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
        const flag = key === 'start_date' ? { mark_started: true } : { mark_finished: true }
        const saved = await saveGroupAOrder({ id: row.id, [key]: this.todayText(), ...flag })
        this.patchRow(saved)
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    patchRow(saved) {
      this.syncEditingOrder(saved)
    },
    async saveManual(key) {
      const row = this.editingRow
      if (!row?.id) return
      const rowId = row.id
      const prevSnap = this.manualSnapshot[key] ?? ''
      const value = this.currentFieldValue(key)
      if (String(value ?? '') === String(prevSnap)) return
      try {
        const saved = await saveGroupAOrder({ id: rowId, [key]: value })
        this.syncEditingOrder(saved, key, value)
      } catch (error) {
        if (this.editingRow?.id === rowId) {
          if (key === 'target_codes') this.codesInput = prevSnap
          else this.editingRow[key] = prevSnap
        }
        notifyApiError(error, { messages: { default: '保存失败' } })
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
      try {
        await deleteGroupAOrder(rowId)
        if (this.editingRow?.id === rowId) {
          this.drawerVisible = false
          this.editingRow = null
        }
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
      try {
        const saved = await concludeGroupAOrder(rowId)
        this.syncEditingOrder(saved)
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
      try {
        const saved = await handoffGroupAToTransfection(rowId)
        this.syncEditingOrder(saved)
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
      if (!this.editingRow?.id) return
      const rowId = this.editingRow.id
      this.uploading = true
      try {
        const saved = await uploadGroupAFile(rowId, options.file, kind)
        this.syncEditingOrder(saved)
        options.onSuccess?.(saved)
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '上传失败' } })
      } finally {
        this.uploading = false
      }
    },
    async removeFile(file) {
      try {
        await ElMessageBox.confirm(`删除 ${file.original_name}？`, '删除文件', { type: 'warning' })
      } catch {
        return
      }
      try {
        const saved = await deleteGroupAFile(file.id)
        this.syncEditingOrder(saved)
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
.group-a-page .stats-strip {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

@media (max-width: 768px) {
  .group-a-page .stats-strip {
    gap: 6px;
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }

  .group-a-page .stat-tile {
    gap: 4px;
    padding: 8px 6px 8px 8px;
  }

  .group-a-page .stat-label {
    font-size: 12px;
  }

  .group-a-page .stat-copy small {
    font-size: 10px;
    line-height: 14px;
  }

  .group-a-page .stat-value {
    font-size: 16px;
  }
}

.list-table-card :deep(.status-column-cell .cell) {
  display: flex;
  align-items: center;
  justify-content: center;
}

.header-actions,
.filter-strip,
.file-slot-head,
.file-row,
.url-field {
  display: flex;
  gap: 8px;
  align-items: center;
}

.filter-keyword {
  width: 320px;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}

.file-block + .file-block {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--el-border-color-light);
}

.file-title {
  margin: 0 0 8px;
  color: var(--el-text-color-primary);
  font-size: var(--el-font-size-medium);
  font-weight: 650;
  line-height: 1.4;
}

.file-hint {
  color: var(--el-text-color-regular);
  font-size: var(--el-font-size-medium);
  line-height: 1.4;
}

.file-slot-head,
.file-row {
  justify-content: space-between;
}

.strategy-upload :deep(.el-upload-dragger) {
  padding: 8px 12px;
}

.file-row {
  margin-top: 4px;
}

.url-field {
  flex-direction: column;
  align-items: stretch;
}

.url-field .el-input {
  flex: none;
  width: 100%;
}

.field-control {
  width: 100%;
}

.date-stamp-row {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
}

.date-stamp-row .field-control {
  flex: 1;
  width: auto;
}

.strategy-link {
  flex: none;
  font-size: 13px;
  line-height: 1.4;
  word-break: break-all;
}

.list-code-text.is-clickable {
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}
</style>
