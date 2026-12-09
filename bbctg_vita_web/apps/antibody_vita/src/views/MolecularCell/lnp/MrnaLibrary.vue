<template>
  <div class="lnp-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">mRNA 库</h1>
        <p class="page-subtitle">位置从 1-1-1-A1 往后放。剩余小于 600ug 预警。出库要审核。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">预警 {{ alertCount }} 条</span>
        <ElButton size="small" type="primary" :loading="creating" @click="createStock">入库</ElButton>
      </div>
    </div>

    <div class="filter-strip">
      <ElInput
        v-model="listQuery.keyword"
        class="filter-keyword"
        clearable
        placeholder="靶点、种属、批号"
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
        size="small"
        stripe
        highlight-current-row
        empty-text="还没有 mRNA 库存"
        @row-click="openDrawer"
      >
        <ElTableColumn prop="target_name" label="靶点名称" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="species" label="种属" width="80" />
        <ElTableColumn prop="batch_no" label="批号" width="100" />
        <ElTableColumn prop="location_text" label="库存位置" min-width="160" show-overflow-tooltip />
        <ElTableColumn prop="order_qty" label="下单量" width="90" />
        <ElTableColumn prop="conc" label="入库浓度" width="90" />
        <ElTableColumn prop="tube_volume" label="单管体积" width="90" />
        <ElTableColumn prop="tube_count" label="管数" width="70" />
        <ElTableColumn prop="inbound_total" label="入库总量" width="90" />
        <ElTableColumn prop="outbound_total" label="出库总量" width="90" />
        <ElTableColumn prop="stock_total" label="库存总量" width="90" />
        <ElTableColumn label="库存预警" width="90">
          <template #default="{ row }">
            <span :class="{ 'is-alert': row.stock_alert }">{{ row.stock_alert ? '预警' : '正常' }}</span>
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

    <section class="workbench-panel">
      <div class="section-head">
        <h2>出库审核</h2>
        <ElButton size="small" @click="exportSheet">导出表格</ElButton>
      </div>
      <ElTable v-loading="checkoutLoading" :data="checkouts" size="small" empty-text="还没有出库申请">
        <ElTableColumn prop="request_no" label="出库单号" min-width="148" />
        <ElTableColumn prop="target_name" label="靶点名称" min-width="110" />
        <ElTableColumn prop="batch_no" label="批号" width="100" />
        <ElTableColumn prop="quantity" label="出库量" width="90" />
        <ElTableColumn prop="status" label="状态" width="88" />
        <ElTableColumn prop="applicant" label="申请人" width="100" />
        <ElTableColumn label="审核" width="160">
          <template #default="{ row }">
            <ElButton
              v-if="row.status === '待审核'"
              size="small"
              type="primary"
              :disabled="!canReview"
              @click="review(row, '已通过')"
            >
              通过
            </ElButton>
            <ElButton
              v-if="row.status === '待审核'"
              size="small"
              :disabled="!canReview"
              @click="review(row, '已驳回')"
            >
              驳回
            </ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
      <ElPagination
        v-show="checkoutTotal > 0"
        v-model:current-page="checkoutQuery.page"
        v-model:page-size="checkoutQuery.limit"
        :total="checkoutTotal"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        class="list-pagination"
        @size-change="resetCheckouts"
        @current-change="getCheckouts"
      />
    </section>

    <section class="workbench-panel">
      <h2>流式图</h2>
      <p class="page-subtitle">图先存下来。右侧文字能拆就按靶点和批号挂上，挂不上就手选。没有批号时只在靶点唯一时才挂。</p>
      <div class="filter-strip">
        <ElInput v-model="qcText" type="textarea" :rows="3" placeholder="一行一个 mRNA，例如 VISTA B1" />
        <ElUpload :show-file-list="false" :auto-upload="false" accept="image/*" :on-change="onPickImage">
          <ElButton size="small" type="primary" :loading="uploading">上传流式图</ElButton>
        </ElUpload>
      </div>
      <ElTable :data="qcRows" size="small" empty-text="还没有流式图">
        <ElTableColumn prop="original_name" label="文件" min-width="140" show-overflow-tooltip />
        <ElTableColumn prop="parsed_target" label="靶点名称" width="120" />
        <ElTableColumn prop="parsed_batch" label="批号" width="100" />
        <ElTableColumn prop="match_status" label="匹配" width="88" />
        <ElTableColumn label="手选" min-width="220">
          <template #default="{ row }">
            <div v-if="row.match_status !== '已匹配'" class="header-actions">
              <ElSelect v-model="row.pickId" placeholder="选对应 mRNA" filterable size="small">
                <ElOption
                  v-for="item in stockOptions"
                  :key="item.id"
                  :label="`${item.target_name || '未命名'} ${item.batch_no || ''}`"
                  :value="item.id"
                />
              </ElSelect>
              <ElButton size="small" :disabled="!row.pickId" @click="assign(row)">挂上</ElButton>
            </div>
            <span v-else>已挂库存 {{ row.stock_id }}</span>
          </template>
        </ElTableColumn>
      </ElTable>
    </section>

    <WorkbenchDrawer
      v-model="drawerVisible"
      size="640px"
      label-width="108px"
      title-mark
      :title="editingRow?.target_name || 'mRNA 入库'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrev"
      :has-next="hasNext"
      @shift="shiftEditor"
    >
      <template #actions>
        <ElButton size="small" type="primary" :disabled="!editingRow?.id" @click="askCheckout">申请出库</ElButton>
      </template>
      <template #field="{ field }">
        <span v-if="readonlyKeys.has(field.key)">{{ display(field.key) }}</span>
        <ElInput
          v-else-if="editingRow"
          v-model="editingRow[field.key]"
          clearable
          @blur="saveManual(field.key)"
        />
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
  ElMessageBox,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElUpload,
} from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import {
  assignMrnaQc,
  exportMrnaCheckouts,
  fetchMrnaCheckouts,
  fetchMrnaQc,
  fetchMrnaStocks,
  MRNA_REVIEW,
  reviewMrnaCheckout,
  saveMrnaStock,
  submitMrnaCheckout,
  uploadMrnaQc,
} from '#/api/molecularMrna'
import { WorkbenchDrawer } from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { downloadListExcel } from '#/utils/downloadExcel'

const EDITABLE = ['target_name', 'species', 'batch_no', 'order_qty', 'conc', 'tube_volume', 'tube_count', 'locations']

export default {
  name: 'MrnaLibrary',
  components: {
    ElButton,
    ElCard,
    ElInput,
    ElOption,
    ElPagination,
    ElSelect,
    ElTable,
    ElTableColumn,
    ElUpload,
    WorkbenchDrawer,
  },
  data() {
    return {
      loading: false,
      creating: false,
      checkoutLoading: false,
      uploading: false,
      list: [],
      total: 0,
      alertCount: 0,
      checkouts: [],
      checkoutTotal: 0,
      stockOptions: [],
      qcRows: [],
      qcText: '',
      listQuery: { page: 1, limit: 50, keyword: '' },
      checkoutQuery: { page: 1, limit: 50 },
      drawerVisible: false,
      editingRow: null,
      manualSnapshot: {},
      readonlyKeys: new Set(['location_text', 'inbound_total', 'outbound_total', 'stock_total', 'stock_alert']),
    }
  },
  computed: {
    canReview() {
      return hasAccessCode(useUserStore().userInfo, MRNA_REVIEW)
    },
    editorSections() {
      return [
        {
          title: '库存',
          fields: [
            { key: 'target_name', label: '靶点名称' },
            { key: 'species', label: '种属' },
            { key: 'batch_no', label: '批号' },
            { key: 'order_qty', label: '下单量' },
            { key: 'conc', label: '入库浓度' },
            { key: 'tube_volume', label: '单管体积' },
            { key: 'tube_count', label: '管数' },
            { key: 'locations', label: '库存位置', wide: true },
            { key: 'inbound_total', label: '入库总量' },
            { key: 'outbound_total', label: '出库总量' },
            { key: 'stock_total', label: '库存总量' },
            { key: 'stock_alert', label: '库存预警' },
          ],
        },
      ]
    },
    editorIndex() {
      if (!this.editingRow?.id) return -1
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
    this.getStockOptions()
    this.getCheckouts()
    this.getQc()
  },
  methods: {
    display(key) {
      const row = this.editingRow
      if (!row) return '—'
      if (key === 'stock_alert') return row.stock_alert ? '预警' : '正常'
      if (key === 'locations') return Array.isArray(row.locations) ? row.locations.join('、') : (row.location_text || '—')
      const value = row[key]
      return value == null || value === '' ? '—' : value
    },
    async getList() {
      this.loading = true
      try {
        const data = await fetchMrnaStocks({ ...this.listQuery })
        this.list = data?.items || []
        this.total = data?.total || 0
        this.alertCount = data?.stats?.alert || 0
        if (this.editingRow?.id) {
          const fresh = this.list.find((item) => item.id === this.editingRow.id)
          if (fresh) this.syncEditingStock(fresh)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载 mRNA 库失败' } })
      } finally {
        this.loading = false
      }
    },
    async getStockOptions() {
      try {
        const data = await fetchMrnaStocks({ page: 1, limit: 500 })
        this.stockOptions = data?.items || []
      } catch {
        this.stockOptions = []
      }
    },
    async getCheckouts() {
      this.checkoutLoading = true
      try {
        const data = await fetchMrnaCheckouts({ ...this.checkoutQuery })
        this.checkouts = data?.items || []
        this.checkoutTotal = data?.total || 0
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载出库审核失败' } })
      } finally {
        this.checkoutLoading = false
      }
    },
    async getQc() {
      try {
        const data = await fetchMrnaQc({ page: 1, limit: 50 })
        this.qcRows = (data?.items || []).map((item) => ({ ...item, pickId: item.stock_id || null }))
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载流式图失败' } })
      }
    },
    handleFilter() {
      this.listQuery.page = 1
      this.getList()
    },
    resetCheckouts() {
      this.checkoutQuery.page = 1
      this.getCheckouts()
    },
    reset() {
      this.listQuery = { page: 1, limit: this.listQuery.limit, keyword: '' }
      this.getList()
    },
    stockInputValue(row, key) {
      if (key === 'locations') {
        return Array.isArray(row?.locations) ? row.locations.join('、') : String(row?.locations ?? row?.location_text ?? '')
      }
      return row?.[key] ?? ''
    },
    updateListRow(saved) {
      if (!saved?.id) return
      const index = this.list.findIndex((item) => item.id === saved.id)
      if (index < 0) return
      this.list.splice(index, 1, { ...this.list[index], ...saved })
    },
    applyStock(row) {
      this.editingRow = {
        ...row,
        locations: this.stockInputValue(row, 'locations'),
      }
      this.manualSnapshot = Object.fromEntries(EDITABLE.map((key) => [key, this.editingRow[key] ?? '']))
    },
    syncEditingStock(saved, savedKey = null, sentValue = undefined) {
      this.updateListRow(saved)
      if (!this.editingRow || this.editingRow.id !== saved.id) return
      const next = {
        ...this.editingRow,
        ...saved,
        locations: this.stockInputValue(saved, 'locations'),
      }
      for (const key of EDITABLE) {
        const currentVal = this.editingRow[key] ?? ''
        const snapVal = this.manualSnapshot[key] ?? ''
        const serverVal = this.stockInputValue(saved, key)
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
      if (next) this.applyStock(next)
    },
    openDrawer(row) {
      this.applyStock(row)
      this.drawerVisible = true
    },
    async createStock() {
      if (this.creating) return
      this.creating = true
      try {
        const saved = await saveMrnaStock({})
        await Promise.all([this.getList(), this.getStockOptions()])
        const fresh = this.list.find((item) => item.id === saved.id) || saved
        this.openDrawer(fresh)
        ElMessage.success('已建一条空库存')
      } catch (error) {
        notifyApiError(error, { messages: { default: '入库失败' } })
      } finally {
        this.creating = false
      }
    },
    async saveManual(key) {
      const row = this.editingRow
      if (!row?.id) return
      const rowId = row.id
      const prevSnap = this.manualSnapshot[key] ?? ''
      const value = row[key] ?? ''
      if (String(value) === String(prevSnap)) return
      const payload = { id: rowId, [key]: value }
      if (key === 'locations') payload.locations = String(value || '').split(/[、,，\s]+/).filter(Boolean)
      try {
        const saved = await saveMrnaStock(payload)
        this.syncEditingStock(saved, key, value)
        this.getList()
        this.getStockOptions()
      } catch (error) {
        if (this.editingRow?.id === rowId) {
          this.editingRow[key] = prevSnap
        }
        notifyApiError(error, { messages: { default: '保存失败' } })
      }
    },
    async askCheckout() {
      if (!this.editingRow?.id) return
      try {
        const { value } = await ElMessageBox.prompt('出库量', '申请出库', {
          inputPattern: /^(?:0|[1-9]\d*)(?:\.\d+)?$/,
          inputErrorMessage: '出库量要写成大于 0 的数字',
        })
        await submitMrnaCheckout({ stock_id: this.editingRow.id, quantity: value })
        ElMessage.success('已提交审核')
        this.getCheckouts()
      } catch (error) {
        if (error === 'cancel' || error === 'close') return
        notifyApiError(error, { messages: { default: '申请出库失败' } })
      }
    },
    async review(row, decision) {
      if (!this.canReview) return
      try {
        await reviewMrnaCheckout({ id: row.id, decision })
        ElMessage.success(decision)
        this.getCheckouts()
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '审核失败' } })
      }
    },
    exportSheet() {
      downloadListExcel(() => exportMrnaCheckouts({}), 'mRNA出库审核.xlsx').catch((error) => {
        notifyApiError(error, { messages: { default: '导出失败' } })
      })
    },
    async onPickImage(uploadFile) {
      const raw = uploadFile?.raw
      if (!raw) return
      this.uploading = true
      try {
        await uploadMrnaQc(raw, this.qcText)
        ElMessage.success('图已存下')
        this.getQc()
      } catch (error) {
        notifyApiError(error, { messages: { default: '上传失败' } })
      } finally {
        this.uploading = false
      }
    },
    async assign(row) {
      if (!row.pickId) return
      try {
        await assignMrnaQc(row.id, row.pickId)
        ElMessage.success('已挂上')
        this.getQc()
      } catch (error) {
        notifyApiError(error, { messages: { default: '手选失败' } })
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.header-actions,
.filter-strip,
.section-head {
  display: flex;
  gap: 8px;
  align-items: center;
}

.section-head,
.workbench-panel h2 {
  margin: 16px 0 8px;
  font-size: 15px;
}

.filter-keyword {
  width: 280px;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}

.is-alert {
  color: var(--el-color-danger);
  font-weight: 650;
}
</style>
