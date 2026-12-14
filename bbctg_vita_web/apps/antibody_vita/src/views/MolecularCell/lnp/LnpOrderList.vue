<template>
  <div class="lnp-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">抗原 LNP-mRNA 下单</h1>
        <p class="page-subtitle">单次量按项目下各鼠型只数乘剂量相加。项目负责人没有真值就空着。构建和线性点一次记当天，之后不能改。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">{{ total ? `共 ${total} 条` : '暂无数据' }}</span>
        <ElButton class="mol-round-action" round size="small" :loading="pulling" @click="pullOrders">从免疫方案带出</ElButton>
        <ElButton class="mol-round-action" round size="small" type="primary" :loading="creating" @click="createOrder">手建</ElButton>
      </div>
    </div>

    <div class="filter-strip">
      <ElInput
        v-model="listQuery.keyword"
        class="filter-keyword"
        clearable
        placeholder="下单号、项目、靶点、种属、笼位"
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
        empty-text="还没有 LNP 下单"
        :row-class-name="rowClassName"
        @row-click="openDrawer"
      >
        <ElTableColumn prop="lnp_order_id" label="下单号" min-width="148" />
        <ElTableColumn prop="order_kind" label="类型" width="72" />
        <ElTableColumn prop="project_code" label="项目编号" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="project_level" label="项目等级" width="88" />
        <ElTableColumn prop="target_name" label="靶点" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="species" label="种属" width="80" show-overflow-tooltip />
        <ElTableColumn label="mRNA类型" min-width="148" class-name="mrna-type-cell">
          <template #default="{ row }">
            <div class="mrna-cell" @click.stop>
              <ElSelect
                class="mrna-cell-control"
                :model-value="listMrnaChoice(row)"
                clearable
                placeholder="选择mRNA类型"
                @mousedown.capture="markMrnaSelect(row)"
                @focus="markMrnaSelect(row)"
                @visible-change="(visible) => onMrnaVisible(row, visible)"
                @change="(value) => pickListMrna(row, value)"
              >
                <ElOption v-for="item in mrnaTypes" :key="item" :label="item" :value="item" />
                <ElOption label="其他" value="其他" />
              </ElSelect>
              <ElInput
                v-if="listMrnaChoice(row) === '其他'"
                class="mrna-cell-control"
                :model-value="listMrnaCustom(row)"
                clearable
                placeholder="手填mRNA类型"
                @update:model-value="(value) => setListMrnaCustom(row, value)"
                @blur="saveListCustomMrna(row)"
                @clear="saveListCustomMrna(row)"
              />
              <span v-if="row.type_mismatch" class="type-mismatch">不一致</span>
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="single_amount" label="单次LNP需求量" width="130" />
        <ElTableColumn prop="immune_times" label="免疫次数" width="88" />
        <ElTableColumn prop="mrna_total" label="mRNA需求总量" width="120" />
        <ElTableColumn prop="cage_position" label="笼位" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="owner_name" label="项目负责人" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="adjuvant_name" label="佐剂" min-width="100" show-overflow-tooltip />
        <ElTableColumn label="LNP定容体积" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ showPrepVolume(row.lnp_prep_volume) }}</template>
        </ElTableColumn>
        <ElTableColumn prop="lipid" label="脂质体" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="other_component" label="其它添加组分" min-width="130" show-overflow-tooltip />
        <ElTableColumn label="状态" min-width="188" align="center" class-name="status-column-cell">
          <template #default="{ row }">
            <div class="status-cell" @click.stop>
              <WorkbenchStatusEditor
                :value="row.status"
                :options="statuses"
                :type="statusTone(row.status)"
                @change="(value) => saveStatus(row, value)"
              />
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="构建线性" min-width="280">
          <template #default="{ row }">
            <div class="stamp-cell" @click.stop>
              <ElButton
                v-if="!row.build_started_on"
                class="list-table-action-btn"
                size="small"
                plain
                :disabled="isStamping(row, 'build_start')"
                @click="stamp(row, 'build_start')"
              >构建开始</ElButton>
              <span v-else class="stamp-done">构建开始 {{ row.build_started_on }}</span>
              <ElButton
                v-if="!row.build_finished_on"
                class="list-table-action-btn"
                size="small"
                plain
                :disabled="!row.build_started_on || isStamping(row, 'build_finish')"
                @click="stamp(row, 'build_finish')"
              >构建结束</ElButton>
              <span v-else class="stamp-done">构建结束 {{ row.build_finished_on }}</span>
              <ElButton
                v-if="!row.linear_started_on"
                class="list-table-action-btn"
                size="small"
                plain
                :disabled="linearStartBlocked(row) || isStamping(row, 'linear_start')"
                @click="stamp(row, 'linear_start')"
              >线性开始</ElButton>
              <span v-else class="stamp-done">线性开始 {{ row.linear_started_on }}</span>
              <ElButton
                v-if="!row.linear_finished_on"
                class="list-table-action-btn"
                size="small"
                plain
                :disabled="!row.linear_started_on || isStamping(row, 'linear_finish')"
                @click="stamp(row, 'linear_finish')"
              >线性结束</ElButton>
              <span v-else class="stamp-done">线性结束 {{ row.linear_finished_on }}</span>
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="canManage" label="操作" width="108" align="center">
          <template #default="{ row }">
            <div class="action-cell" @click.stop>
              <ElButton
                class="list-table-action-btn mol-round-action"
                type="danger"
                plain
                round
                :icon="Delete"
                title="删除这一张下单"
                :disabled="deletingId === row.id"
                @mousedown.stop
                @click.stop="deleteRow(row)"
              >删除</ElButton>
            </div>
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
      label-width="120px"
      title-mark
      :title="editingRow?.lnp_order_id || '抗原 LNP-mRNA 下单'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrev"
      :has-next="hasNext"
      @shift="shiftEditor"
    >
      <template #meta>
        <p v-if="editingRow" class="drawer-header-meta">
          {{ editingRow.order_kind }} · {{ editingRow.status }}
          <template v-if="editingRow.gap_note"> · {{ editingRow.gap_note }}</template>
        </p>
      </template>
      <template #field="{ field }">
        <div v-if="field.key === 'progress' && editingRow" class="stamp-cell">
          <ElButton
            v-if="!editingRow.build_started_on"
            class="list-table-action-btn"
            size="small"
            plain
            :disabled="isStamping(editingRow, 'build_start')"
            @click="stamp(editingRow, 'build_start')"
          >构建开始</ElButton>
          <span v-else class="stamp-done">构建开始 {{ editingRow.build_started_on }}</span>
          <ElButton
            v-if="!editingRow.build_finished_on"
            class="list-table-action-btn"
            size="small"
            plain
            :disabled="!editingRow.build_started_on || isStamping(editingRow, 'build_finish')"
            @click="stamp(editingRow, 'build_finish')"
          >构建结束</ElButton>
          <span v-else class="stamp-done">构建结束 {{ editingRow.build_finished_on }}</span>
          <ElButton
            v-if="!editingRow.linear_started_on"
            class="list-table-action-btn"
            size="small"
            plain
            :disabled="linearStartBlocked(editingRow) || isStamping(editingRow, 'linear_start')"
            @click="stamp(editingRow, 'linear_start')"
          >线性开始</ElButton>
          <span v-else class="stamp-done">线性开始 {{ editingRow.linear_started_on }}</span>
          <ElButton
            v-if="!editingRow.linear_finished_on"
            class="list-table-action-btn"
            size="small"
            plain
            :disabled="!editingRow.linear_started_on || isStamping(editingRow, 'linear_finish')"
            @click="stamp(editingRow, 'linear_finish')"
          >线性结束</ElButton>
          <span v-else class="stamp-done">线性结束 {{ editingRow.linear_finished_on }}</span>
        </div>
        <ElSelect
          v-else-if="field.key === 'project_level' && editingRow"
          v-model="editingRow.project_level"
          clearable
          @change="saveManual('project_level')"
        >
          <ElOption v-for="item in levels" :key="item" :label="item" :value="item" />
        </ElSelect>
        <div v-else-if="field.key === 'lipid' && editingRow" class="lipid-editor">
          <ElSelect :model-value="lipidChoice" clearable placeholder="选择脂质体" @change="pickLipid">
            <ElOption v-for="item in lipidPresets" :key="item" :label="item" :value="item" />
            <ElOption label="其他" value="其他" />
          </ElSelect>
          <ElInput
            v-if="lipidChoice === '其他'"
            v-model="lipidCustom"
            clearable
            placeholder="手填脂质体名称"
            @blur="saveCustomLipid"
          />
        </div>
        <ElSelect
          v-else-if="field.key === 'status' && editingRow"
          v-model="editingRow.status"
          @change="saveManual('status')"
        >
          <ElOption v-for="item in statuses" :key="item" :label="item" :value="item" />
        </ElSelect>
        <ElSelect
          v-else-if="field.key === 'order_kind' && editingRow"
          v-model="editingRow.order_kind"
          @change="saveManual('order_kind')"
        >
          <ElOption label="常规" value="常规" />
          <ElOption label="冲击" value="冲击" />
        </ElSelect>
        <div v-else-if="field.key === 'mrna_type' && editingRow" class="mrna-cell">
          <ElSelect
            class="mrna-cell-control"
            :model-value="listMrnaChoice(editingRow)"
            clearable
            placeholder="选择mRNA类型"
            @mousedown.capture="markMrnaSelect(editingRow)"
            @focus="markMrnaSelect(editingRow)"
            @visible-change="(visible) => onMrnaVisible(editingRow, visible)"
            @change="(value) => pickListMrna(editingRow, value)"
          >
            <ElOption v-for="item in mrnaTypes" :key="item" :label="item" :value="item" />
            <ElOption label="其他" value="其他" />
          </ElSelect>
          <ElInput
            v-if="listMrnaChoice(editingRow) === '其他'"
            class="mrna-cell-control"
            :model-value="listMrnaCustom(editingRow)"
            clearable
            placeholder="手填mRNA类型"
            @update:model-value="(value) => setListMrnaCustom(editingRow, value)"
            @blur="saveListCustomMrna(editingRow)"
            @clear="saveListCustomMrna(editingRow)"
          />
          <span v-if="editingRow.type_mismatch" class="type-mismatch">不一致</span>
        </div>
        <ElInput
          v-else-if="editingRow && editableKeys.has(field.key)"
          v-model="editingRow[field.key]"
          clearable
          @blur="saveManual(field.key)"
        />
        <span v-else>{{ display(field.key) }}</span>
      </template>
    </WorkbenchDrawer>
  </div>
</template>

<script>
import { Delete } from '@element-plus/icons-vue'
import { useUserStore } from '@vben/stores'
import {
  ElButton,
  ElCard,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
} from 'element-plus'

import { notifyApiError } from '#/api/errors'
import { deleteLnpOrder, fetchLnpOrders, pullLnpOrders, saveLnpOrder, stampLnpOrder } from '#/api/molecularLnpOrder'
import { WorkbenchDrawer, WorkbenchStatusEditor } from '#/components/workbench'
import { canManageModule } from '#/utils/molecularManage'
import { showPrepVolume } from './prepVolumeText.js'

const EDITABLE = [
  'order_kind',
  'project_code',
  'target_name',
  'species',
  'project_level',
  'mrna_type',
  'single_amount',
  'immune_times',
  'cage_position',
  'lipid',
  'other_component',
  'status',
  'antigen_name',
  'gap_note',
]
const STATUSES = [
  '未开始',
  '策略构建中',
  '策略构建完成',
  '构建中',
  '构建完成',
  '有质粒',
  '线性中',
  '线性完成',
  'mRNA部分制备完成',
  'mRNA制备完成',
]
const LEVELS = ['普通', '加急']
const MRNA_TYPES = ['mRNA', 'mRNA加尾', 'mRNA-3340', 'mRNA加尾-3340', 'CircRNA', 'saRNA']
const LIPID_PRESETS = ['ALC', 'SM102', 'Z1', 'Z2']

export default {
  name: 'LnpOrderList',
  components: {
    ElButton,
    ElCard,
    ElInput,
    ElOption,
    ElPagination,
    ElSelect,
    ElTable,
    ElTableColumn,
    WorkbenchDrawer,
    WorkbenchStatusEditor,
  },
  setup() {
    return { Delete }
  },
  data() {
    return {
      loading: false,
      creating: false,
      pulling: false,
      deletingId: null,
      stamping: '',
      lipidCustom: '',
      lipidOther: false,
      listMrnaUi: {},
      listMrnaConfirmed: {},
      mrnaSaveSeq: 0,
      mrnaQueued: {},
      mrnaDraining: {},
      mrnaSelectOpenId: null,
      mrnaBlurWaitingId: null,
      list: [],
      total: 0,
      listQuery: { page: 1, limit: 20, keyword: '' },
      drawerVisible: false,
      editingRow: null,
      manualSnapshot: {},
      editableKeys: new Set(EDITABLE),
      statuses: STATUSES,
      levels: LEVELS,
      mrnaTypes: MRNA_TYPES,
      lipidPresets: LIPID_PRESETS,
    }
  },
  computed: {
    canManage() {
      return canManageModule(useUserStore().userInfo, 'molecular.lnp.manage')
    },
    lipidChoice() {
      if (this.lipidOther) return '其他'
      const lipid = String(this.editingRow?.lipid || '')
      if (!lipid) return ''
      if (this.lipidPresets.includes(lipid)) return lipid
      return '其他'
    },
    editorSections() {
      return [
        {
          title: '下单',
          fields: [
            { key: 'lnp_order_id', label: '下单号' },
            { key: 'order_kind', label: '类型' },
            { key: 'project_level', label: '项目等级' },
            { key: 'status', label: '状态' },
            { key: 'progress', label: '构建线性', wide: true },
            { key: 'project_code', label: '项目编号' },
            { key: 'target_name', label: '靶点' },
            { key: 'species', label: '种属' },
            { key: 'mrna_type', label: 'mRNA类型' },
            { key: 'antigen_name', label: '抗原', wide: true },
          ],
        },
        {
          title: '数量',
          fields: [
            { key: 'single_amount', label: '单次LNP需求量' },
            { key: 'immune_times', label: '免疫次数' },
            { key: 'mrna_total', label: 'mRNA需求总量' },
            { key: 'cage_position', label: '笼位', wide: true },
            { key: 'owner_name', label: '项目负责人' },
            { key: 'adjuvant_name', label: '佐剂' },
            { key: 'lnp_prep_volume', label: 'LNP定容体积' },
            { key: 'lipid', label: '脂质体' },
            { key: 'other_component', label: '其它添加组分' },
            { key: 'gap_note', label: '说明', wide: true },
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
    showPrepVolume,
    display(key) {
      const value = this.editingRow?.[key]
      if (key === 'lnp_prep_volume') return showPrepVolume(value)
      return value == null || value === '' ? '—' : value
    },
    rowClassName() {
      return ''
    },
    linearStartBlocked(row) {
      return Boolean(row?.build_started_on && !row?.build_finished_on)
    },
    isStamping(row, action) {
      return this.stamping === `${row?.id}:${action}`
    },
    statusTone(status) {
      const text = String(status || '')
      if (text === '有质粒') return 'warning'
      if (text.includes('完成')) return 'success'
      if (text.includes('中')) return 'primary'
      return 'info'
    },
    async getList() {
      this.invalidateMrnaDrafts()
      this.loading = true
      try {
        const data = await fetchLnpOrders({ ...this.listQuery })
        this.list = data?.items || []
        this.total = data?.total || 0
        if (this.editingRow?.id) {
          const fresh = this.list.find((item) => item.id === this.editingRow.id)
          if (fresh) this.syncEditingOrder(fresh)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载 LNP 下单失败' } })
      } finally {
        this.loading = false
      }
    },
    handleFilter() {
      this.listQuery.page = 1
      this.getList()
    },
    reset() {
      this.listQuery = { page: 1, limit: this.listQuery.limit, keyword: '' }
      this.getList()
    },
    updateListRow(order) {
      if (!order?.id) return
      const index = this.list.findIndex((item) => item.id === order.id)
      if (index < 0) return
      this.list.splice(index, 1, { ...this.list[index], ...order })
    },
    openDrawer(row) {
      this.applyOrder(row)
      this.drawerVisible = true
    },
    applyOrder(order) {
      const next = { ...order }
      this.editingRow = next
      const lipid = String(next.lipid || '')
      this.lipidOther = Boolean(lipid) && !this.lipidPresets.includes(lipid)
      this.lipidCustom = this.lipidOther ? lipid : ''
      this.manualSnapshot = Object.fromEntries(EDITABLE.map((key) => [key, next[key] ?? '']))
      this.updateListRow(next)
    },
    syncEditingOrder(order, savedKey = null, sentValue = undefined) {
      this.updateListRow(order)
      if (!this.editingRow || this.editingRow.sample || this.editingRow.id !== order.id) return
      const next = { ...this.editingRow, ...order }
      for (const key of EDITABLE) {
        const currentVal = this.editingRow[key] ?? ''
        const snapVal = this.manualSnapshot[key] ?? ''
        const serverVal = order[key] ?? ''
        if (key === savedKey) {
          this.manualSnapshot[key] = serverVal
          if (String(currentVal) !== String(sentValue ?? '')) {
            next[key] = this.editingRow[key]
          }
        } else if (String(currentVal) !== String(snapVal)) {
          next[key] = this.editingRow[key]
        } else {
          this.manualSnapshot[key] = serverVal
        }
      }
      this.editingRow = next
    },
    shiftEditor(step) {
      const next = this.list[this.editorIndex + step]
      if (next) this.applyOrder(next)
    },
    async pullOrders() {
      this.pulling = true
      try {
        const result = await pullLnpOrders()
        ElMessage.success(`带出 ${result?.created || 0} 张，更新 ${result?.updated || 0} 张`)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '带出失败' } })
      } finally {
        this.pulling = false
      }
    },
    async createOrder() {
      if (this.creating) return
      this.creating = true
      try {
        const saved = await saveLnpOrder({})
        await this.getList()
        const fresh = this.list.find((item) => item.id === saved.id) || saved
        this.applyOrder(fresh)
        this.drawerVisible = true
        ElMessage.success('已手建')
      } catch (error) {
        notifyApiError(error, { messages: { default: '手建失败' } })
      } finally {
        this.creating = false
      }
    },
    async saveManual(key) {
      const row = this.editingRow
      if (!row?.id || !this.editableKeys.has(key)) return
      const rowId = row.id
      const prevSnap = this.manualSnapshot[key] ?? ''
      const value = row[key] ?? ''
      if (String(value) === String(prevSnap)) return
      try {
        const saved = await saveLnpOrder({ id: rowId, [key]: value })
        this.syncEditingOrder(saved, key, value)
      } catch (error) {
        if (this.editingRow?.id === rowId) {
          this.editingRow[key] = prevSnap
        }
        notifyApiError(error, { messages: { default: '保存失败' } })
      }
    },
    invalidateMrnaDrafts() {
      this.mrnaSaveSeq += 1
      this.mrnaQueued = {}
      this.mrnaDraining = {}
      this.listMrnaUi = {}
      this.listMrnaConfirmed = {}
      this.mrnaSelectOpenId = null
      this.mrnaBlurWaitingId = null
    },
    listMrnaChoice(row) {
      const ui = this.listMrnaUi[row?.id]
      if (ui?.other) return '其他'
      const kind = String(row?.mrna_type || '')
      if (!kind) return ''
      if (this.mrnaTypes.includes(kind)) return kind
      return '其他'
    },
    listMrnaCustom(row) {
      const ui = this.listMrnaUi[row?.id]
      if (ui?.other) return ui.custom ?? ''
      const kind = String(row?.mrna_type || '')
      if (!kind || this.mrnaTypes.includes(kind)) return ''
      return kind
    },
    setListMrnaPending(id, custom) {
      this.listMrnaUi = { ...this.listMrnaUi, [id]: { other: true, custom } }
    },
    clearListMrnaPending(id) {
      if (!this.listMrnaUi[id]) return
      const next = { ...this.listMrnaUi }
      delete next[id]
      this.listMrnaUi = next
    },
    setListMrnaCustom(row, value) {
      if (!row?.id) return
      this.setListMrnaPending(row.id, value ?? '')
    },
    rememberConfirmedMrna(row) {
      if (!row?.id) return
      if (Object.prototype.hasOwnProperty.call(this.listMrnaConfirmed, row.id)) return
      this.listMrnaConfirmed = { ...this.listMrnaConfirmed, [row.id]: row.mrna_type ?? '' }
    },
    restoreMrnaRow(row, previous) {
      if (!row?.id) return
      const current = this.list.find((item) => item.id === row.id) || row
      current.mrna_type = previous ?? ''
      const text = String(previous ?? '')
      if (!text || this.mrnaTypes.includes(text)) this.clearListMrnaPending(row.id)
      else this.setListMrnaPending(row.id, text)
    },
    markMrnaSelect(row) {
      if (!row?.id) return
      this.mrnaSelectOpenId = row.id
    },
    onMrnaVisible(row, visible) {
      if (!row?.id) return
      if (visible) {
        this.mrnaSelectOpenId = row.id
        return
      }
      if (this.mrnaSelectOpenId === row.id) this.mrnaSelectOpenId = null
      if (this.mrnaBlurWaitingId !== row.id) return
      this.mrnaBlurWaitingId = null
      if (this.listMrnaChoice(row) !== '其他') return
      this.commitCustomMrna(row)
    },
    pickListMrna(row, value) {
      if (!row?.id) return
      this.mrnaBlurWaitingId = null
      if (value === '其他') {
        const shown = String(row.mrna_type || '')
        const custom = this.mrnaTypes.includes(shown) ? '' : shown
        this.setListMrnaPending(row.id, custom)
        return
      }
      this.clearListMrnaPending(row.id)
      this.enqueueMrnaSave(row, value || '')
    },
    saveListCustomMrna(row) {
      if (!row?.id) return
      setTimeout(() => {
        if (this.mrnaSelectOpenId === row.id) {
          this.mrnaBlurWaitingId = row.id
          return
        }
        this.commitCustomMrna(row)
      }, 0)
    },
    commitCustomMrna(row) {
      if (!row?.id) return
      const ui = this.listMrnaUi[row.id]
      const stored = String(row.mrna_type || '')
      const showingOther = Boolean(ui?.other) || (Boolean(stored) && !this.mrnaTypes.includes(stored))
      if (!showingOther) return
      const text = String((ui?.other ? ui.custom : stored) || '').trim()
      if (!text || this.mrnaTypes.includes(text)) this.clearListMrnaPending(row.id)
      else this.setListMrnaPending(row.id, text)
      this.enqueueMrnaSave(row, text)
    },
    enqueueMrnaSave(row, value) {
      if (!row?.id) return
      this.rememberConfirmedMrna(row)
      this.mrnaQueued = { ...this.mrnaQueued, [row.id]: value ?? '' }
      this.drainMrnaSave(row.id)
    },
    async drainMrnaSave(id) {
      if (this.mrnaDraining[id]) return
      const epoch = this.mrnaSaveSeq
      this.mrnaDraining = { ...this.mrnaDraining, [id]: true }
      try {
        while (Object.prototype.hasOwnProperty.call(this.mrnaQueued, id)) {
          if (this.mrnaSaveSeq !== epoch) return
          const normalized = this.mrnaQueued[id] ?? ''
          const queued = { ...this.mrnaQueued }
          delete queued[id]
          this.mrnaQueued = queued
          const row = this.list.find((item) => item.id === id)
          if (!row) continue
          const previous = this.listMrnaConfirmed[id] ?? ''
          if (String(normalized) === String(previous ?? '')) {
            this.restoreMrnaRow(row, previous)
            continue
          }
          row.mrna_type = normalized
          try {
            const saved = await saveLnpOrder({ id, mrna_type: normalized })
            if (this.mrnaSaveSeq !== epoch) return
            if (Object.prototype.hasOwnProperty.call(this.mrnaQueued, id)) continue
            const savedType = saved?.mrna_type ?? ''
            this.listMrnaConfirmed = { ...this.listMrnaConfirmed, [id]: savedType }
            this.updateListRow(saved)
            if (this.editingRow && !this.editingRow.sample && this.editingRow.id === id) {
              this.syncEditingOrder(saved, 'mrna_type', normalized)
            }
            const fresh = this.list.find((item) => item.id === id) || row
            this.restoreMrnaRow(fresh, savedType)
          } catch (error) {
            if (this.mrnaSaveSeq !== epoch) return
            if (Object.prototype.hasOwnProperty.call(this.mrnaQueued, id)) continue
            this.restoreMrnaRow(row, previous)
            notifyApiError(error, { messages: { default: '保存失败' } })
            break
          }
        }
      } finally {
        if (this.mrnaSaveSeq !== epoch) return
        const draining = { ...this.mrnaDraining }
        delete draining[id]
        this.mrnaDraining = draining
        if (Object.prototype.hasOwnProperty.call(this.mrnaQueued, id)) this.drainMrnaSave(id)
      }
    },
    pickLipid(value) {
      if (!this.editingRow) return
      if (value === '其他') {
        const current = String(this.editingRow.lipid || '')
        this.lipidCustom = this.lipidPresets.includes(current) ? '' : current
        this.lipidOther = true
        return
      }
      this.lipidOther = false
      this.lipidCustom = ''
      this.editingRow.lipid = value || ''
      this.saveManual('lipid')
    },
    saveCustomLipid() {
      if (!this.editingRow || !this.lipidOther) return
      const text = String(this.lipidCustom || '').trim()
      this.editingRow.lipid = text
      if (!text || this.lipidPresets.includes(text)) this.lipidOther = false
      this.saveManual('lipid')
    },
    async deleteRow(row) {
      if (!this.canManage || !row?.id || this.deletingId) return
      try {
        await ElMessageBox.confirm(
          `确认删除 ${row.lnp_order_id || '这一张'}？只删这一张下单，不能恢复。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      this.deletingId = row.id
      try {
        await deleteLnpOrder(row.id)
        if (this.editingRow?.id === row.id) {
          this.drawerVisible = false
          this.editingRow = null
        }
        ElMessage.success('已删除')
        await this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        this.deletingId = null
      }
    },
    async stamp(row, action) {
      if (!row?.id) return
      const key = `${row.id}:${action}`
      if (this.stamping === key) return
      this.stamping = key
      try {
        const saved = await stampLnpOrder({ id: row.id, action })
        this.updateListRow(saved)
        if (this.editingRow && this.editingRow.id === row.id) {
          this.syncEditingOrder(saved)
          const lipid = String(saved.lipid || '')
          this.lipidCustom = this.lipidPresets.includes(lipid) ? '' : lipid
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '记录日期失败' } })
      } finally {
        if (this.stamping === key) this.stamping = ''
      }
    },
    async saveStatus(row, value) {
      if (!row?.id) return
      const previous = row.status
      if (String(value) === String(previous)) return
      row.status = value
      try {
        const saved = await saveLnpOrder({ id: row.id, status: value })
        this.updateListRow(saved)
        if (this.editingRow && !this.editingRow.sample && this.editingRow.id === row.id) {
          this.syncEditingOrder(saved, 'status', value)
        }
      } catch (error) {
        if (row.status === value) row.status = previous
        notifyApiError(error, { messages: { default: '保存失败' } })
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.header-actions,
.filter-strip {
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

.list-table-card :deep(.status-column-cell .cell) {
  display: flex;
  align-items: center;
  justify-content: center;
}

.action-cell,
.stamp-cell,
.lipid-editor {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.mrna-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 100%;
  min-width: 0;
}

.type-mismatch {
  color: var(--el-color-danger-dark-2);
  font-size: 12px;
}

.mrna-cell-control {
  width: 100%;
  max-width: 100%;
  min-width: 0;
}

.mrna-cell :deep(.mrna-cell-control.el-select),
.mrna-cell :deep(.mrna-cell-control.el-input) {
  width: 100%;
  max-width: 100%;
  min-width: 0;
}

.mrna-cell :deep(.mrna-cell-control .el-select__wrapper),
.mrna-cell :deep(.mrna-cell-control .el-input__wrapper) {
  width: 100%;
  min-width: 0;
}

.list-table-card :deep(td.mrna-type-cell .cell) {
  min-width: 0;
}

.list-table-card :deep(.mrna-cell-control.el-select),
.list-table-card :deep(.mrna-cell-control.el-input) {
  width: 100%;
  max-width: 100%;
  min-width: 0;
}

.list-table-card :deep(.mrna-cell-control .el-select__wrapper),
.list-table-card :deep(.mrna-cell-control .el-input__wrapper) {
  width: 100%;
  min-width: 0;
}

.stamp-done {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
</style>
