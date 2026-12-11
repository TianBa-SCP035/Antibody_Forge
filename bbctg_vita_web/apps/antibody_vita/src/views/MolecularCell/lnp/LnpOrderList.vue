<template>
  <div class="lnp-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">抗原 LNP-mRNA 下单</h1>
        <p class="page-subtitle">单次量按项目下各鼠型只数乘剂量相加。浓度和项目负责人没有真值就空着。构建和线性点一次记当天，之后不能改。</p>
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
        <ElTableColumn prop="mrna_type" label="mRNA类型" min-width="148" show-overflow-tooltip />
        <ElTableColumn prop="single_amount" label="单次LNP需求量" width="130" />
        <ElTableColumn prop="immune_times" label="免疫次数" width="88" />
        <ElTableColumn prop="mrna_total" label="mRNA需求总量" width="120" />
        <ElTableColumn prop="cage_position" label="笼位" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="owner_name" label="项目负责人" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="concentration" label="浓度" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="adjuvant_name" label="佐剂" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="lnp_prep_volume" label="LNP定容体积" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="lipid" label="脂质体" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="other_component" label="其它添加组分" min-width="130" show-overflow-tooltip />
        <ElTableColumn prop="rna_kind" label="RNA种类" min-width="120" show-overflow-tooltip />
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
        <div v-else-if="field.key === 'mrna_type' && editingRow" class="lipid-editor">
          <ElSelect :model-value="mrnaChoice" clearable placeholder="选择mRNA类型" @change="pickMrna">
            <ElOption v-for="item in mrnaTypes" :key="item" :label="item" :value="item" />
            <ElOption label="其他" value="其他" />
          </ElSelect>
          <ElInput
            v-if="mrnaChoice === '其他'"
            v-model="mrnaCustom"
            clearable
            placeholder="手填mRNA类型"
            @blur="saveCustomMrna"
          />
        </div>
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
import {
  ElButton,
  ElCard,
  ElInput,
  ElMessage,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
} from 'element-plus'

import { notifyApiError } from '#/api/errors'
import { fetchLnpOrders, pullLnpOrders, saveLnpOrder, stampLnpOrder } from '#/api/molecularLnpOrder'
import { WorkbenchDrawer, WorkbenchStatusEditor } from '#/components/workbench'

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
  data() {
    return {
      loading: false,
      creating: false,
      pulling: false,
      stamping: '',
      lipidCustom: '',
      lipidOther: false,
      mrnaCustom: '',
      mrnaOther: false,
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
    lipidChoice() {
      if (this.lipidOther) return '其他'
      const lipid = String(this.editingRow?.lipid || '')
      if (!lipid) return ''
      if (this.lipidPresets.includes(lipid)) return lipid
      return '其他'
    },
    mrnaChoice() {
      if (this.mrnaOther) return '其他'
      const kind = String(this.editingRow?.mrna_type || '')
      if (!kind) return ''
      if (this.mrnaTypes.includes(kind)) return kind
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
            { key: 'concentration', label: '浓度' },
            { key: 'adjuvant_name', label: '佐剂' },
            { key: 'lnp_prep_volume', label: 'LNP定容体积' },
            { key: 'lipid', label: '脂质体' },
            { key: 'other_component', label: '其它添加组分' },
            { key: 'rna_kind', label: 'RNA种类' },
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
    display(key) {
      const value = this.editingRow?.[key]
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
      if (text.includes('完成')) return 'success'
      if (text.includes('中')) return 'primary'
      return 'info'
    },
    async getList() {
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
      const mrna = String(next.mrna_type || '')
      this.mrnaOther = Boolean(mrna) && !this.mrnaTypes.includes(mrna)
      this.mrnaCustom = this.mrnaOther ? mrna : ''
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
    pickMrna(value) {
      if (!this.editingRow) return
      if (value === '其他') {
        const current = String(this.editingRow.mrna_type || '')
        this.mrnaCustom = this.mrnaTypes.includes(current) ? '' : current
        this.mrnaOther = true
        return
      }
      this.mrnaOther = false
      this.mrnaCustom = ''
      this.editingRow.mrna_type = value || ''
      this.saveManual('mrna_type')
    },
    saveCustomMrna() {
      if (!this.editingRow || !this.mrnaOther) return
      const text = String(this.mrnaCustom || '').trim()
      this.editingRow.mrna_type = text
      if (!text || this.mrnaTypes.includes(text)) this.mrnaOther = false
      this.saveManual('mrna_type')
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
          const mrna = String(saved.mrna_type || '')
          this.mrnaCustom = this.mrnaTypes.includes(mrna) ? '' : mrna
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

.stamp-cell,
.lipid-editor {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.stamp-done {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
</style>
