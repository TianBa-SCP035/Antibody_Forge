<template>
  <div class="lnp-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">抗原 LNP-mRNA 下单</h1>
        <p class="page-subtitle">单次量按项目下各鼠型只数乘剂量相加。浓度和项目负责人是示例，还没从方案写入。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">{{ total ? `共 ${total} 条` : '暂无数据，下面是示例行' }}</span>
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
        :data="tableRows"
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
        <ElTableColumn prop="target_name" label="靶点" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="species" label="种属" width="80" show-overflow-tooltip />
        <ElTableColumn prop="single_amount" label="单次LNP需求量" width="130" />
        <ElTableColumn prop="immune_times" label="免疫次数" width="88" />
        <ElTableColumn prop="cage_position" label="笼位" min-width="120" show-overflow-tooltip />
        <ElTableColumn label="项目负责人" min-width="220" show-overflow-tooltip>
          <template #default>
            <span>免疫方案上的免疫实验员</span>
            <span class="sample-tag">示例</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="浓度" min-width="168" show-overflow-tooltip>
          <template #default>
            <span>10ug/100ul</span>
            <span class="sample-tag">示例</span>
          </template>
        </ElTableColumn>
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
                :editable="!row.sample"
                @change="(value) => saveStatus(row, value)"
              />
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
        <div v-if="field.key === 'owner_name'" class="sample-value">
          <span>带免疫方案上的免疫实验员（方案页叫负责人）</span>
          <span class="sample-tag">示例，还没带出</span>
        </div>
        <div v-else-if="field.key === 'concentration'" class="sample-value">
          <span>10ug/100ul</span>
          <span class="sample-tag">剂量/注射体积原文拼接，不换算</span>
        </div>
        <span v-else-if="editingRow?.sample">{{ display(field.key) }}</span>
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
import { fetchLnpOrders, pullLnpOrders, saveLnpOrder } from '#/api/molecularLnpOrder'
import { WorkbenchDrawer, WorkbenchStatusEditor } from '#/components/workbench'

const EDITABLE = [
  'order_kind',
  'project_code',
  'target_name',
  'species',
  'single_amount',
  'immune_times',
  'cage_position',
  'status',
  'antigen_name',
  'gap_note',
]
const STATUSES = [
  '未开始',
  '策略构建中',
  '策略构建完成',
  '线性中',
  '线性完成',
  'mRNA部分制备完成',
  'mRNA制备完成',
]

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
      list: [],
      total: 0,
      listQuery: { page: 1, limit: 20, keyword: '' },
      drawerVisible: false,
      editingRow: null,
      manualSnapshot: {},
      editableKeys: new Set(EDITABLE),
      statuses: STATUSES,
    }
  },
  computed: {
    tableRows() {
      if (this.list.length) return this.list
      return [
        {
          sample: true,
          lnp_order_id: '示例行',
          order_kind: '—',
          project_code: '—',
          target_name: '—',
          species: '—',
          single_amount: '—',
          immune_times: '—',
          cage_position: '—',
          antigen_name: '—',
          status: '示例',
          gap_note: '没有下单时用来看版式，不会入库',
        },
      ]
    },
    editorSections() {
      return [
        {
          title: '下单',
          fields: [
            { key: 'lnp_order_id', label: '下单号' },
            { key: 'order_kind', label: '类型' },
            { key: 'status', label: '状态' },
            { key: 'project_code', label: '项目编号' },
            { key: 'target_name', label: '靶点' },
            { key: 'species', label: '种属' },
            { key: 'antigen_name', label: '抗原', wide: true },
          ],
        },
        {
          title: '数量',
          fields: [
            { key: 'single_amount', label: '单次LNP需求量' },
            { key: 'immune_times', label: '免疫次数' },
            { key: 'cage_position', label: '笼位', wide: true },
            { key: 'owner_name', label: '项目负责人', wide: true },
            { key: 'concentration', label: '浓度', wide: true },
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
    rowClassName({ row }) {
      return row?.sample ? 'is-sample-row' : ''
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
        if (this.editingRow?.sample) {
          if (this.list.length) {
            this.editingRow = null
            this.drawerVisible = false
          }
        } else if (this.editingRow?.id) {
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
      if (!next.sample) {
        this.manualSnapshot = Object.fromEntries(EDITABLE.map((key) => [key, next[key] ?? '']))
        this.updateListRow(next)
      }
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
      if (!row?.id || row.sample || !this.editableKeys.has(key)) return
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
    async saveStatus(row, value) {
      if (!row?.id || row.sample) return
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

.sample-tag {
  margin-left: 6px;
  color: var(--el-text-color-secondary);
}

.sample-value {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: baseline;
}

:deep(.is-sample-row) {
  --el-table-tr-bg-color: var(--el-fill-color-lighter);
}
</style>
