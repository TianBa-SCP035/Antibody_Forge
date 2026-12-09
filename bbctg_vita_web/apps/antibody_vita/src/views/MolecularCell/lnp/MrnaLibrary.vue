<template>
  <div class="lnp-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">mRNA 库</h1>
        <p class="page-subtitle">位置从 1-1-1-A1 往后放。批量入库不填位置。批量出库先申请，审核通过才扣。图按类型上传。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">预警 {{ alertCount }} 条</span>
        <ElButton size="small" @click="downloadStockTemplate">入库模板</ElButton>
        <ElUpload accept=".xlsx" :show-file-list="false" :disabled="importingStock" :http-request="uploadStockSheet">
          <ElButton size="small" :loading="importingStock">批量入库</ElButton>
        </ElUpload>
        <ElButton size="small" @click="downloadCheckoutTemplate">出库模板</ElButton>
        <ElUpload accept=".xlsx" :show-file-list="false" :disabled="importingCheckout" :http-request="uploadCheckoutSheet">
          <ElButton size="small" :loading="importingCheckout">批量出库</ElButton>
        </ElUpload>
        <ElButton size="small" type="primary" :icon="Upload" @click="qcBatchVisible = true">批量上传</ElButton>
        <ElButton size="small" type="primary" :loading="creating" @click="createStock">入库</ElButton>
      </div>
    </div>

    <div class="filter-strip">
      <ElInput
        v-model="listQuery.keyword"
        class="filter-keyword"
        clearable
        placeholder="项目编号、库编号、靶点、种属、批号"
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
      <ElTable
        v-if="viewMode === 'workbench'"
        v-loading="loading"
        :data="list"
        size="small"
        stripe
        highlight-current-row
        empty-text="还没有 mRNA 库存"
        @row-click="openDrawer"
      >
        <ElTableColumn prop="project_code" label="项目编号" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="library_no" label="库编号" width="110" show-overflow-tooltip />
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
      <WorkbenchSheet v-else empty-text="还没有 mRNA 库存" />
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
      <h2>流式图</h2>
      <p class="page-subtitle">线性胶图和 mRNA胶图按文件名里的库编号挂。流式图仍按右侧文字拆靶点和批号，挂不上就手选。</p>
      <div class="filter-strip">
        <ElInput v-model="qcText" type="textarea" :rows="3" placeholder="一行一个 mRNA，例如 VISTA B1" />
        <ElUpload :show-file-list="false" :auto-upload="false" accept="image/*" :on-change="onPickImage">
          <ElButton size="small" :loading="uploading">上传流式图</ElButton>
        </ElUpload>
      </div>
      <ElTable :data="qcRows" size="small" empty-text="还没有流式图">
        <ElTableColumn prop="original_name" label="文件" min-width="140" show-overflow-tooltip />
        <ElTableColumn label="类型" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.image_kind_label || 'mRNA转染流式结果' }}</template>
        </ElTableColumn>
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

    <ElDialog v-model="qcBatchVisible" title="批量上传" width="480px" append-to-body>
      <div class="qc-batch">
        <ElSelect v-model="qcKind" placeholder="选择图类型" class="qc-kind">
          <ElOption v-for="item in qcKinds" :key="item" :label="item" :value="item" />
        </ElSelect>
        <ElInput v-model="qcBatchText" type="textarea" :rows="4" :placeholder="qcBatchPlaceholder" />
        <ElUpload
          :auto-upload="false"
          :file-list="qcBatchFiles"
          accept="image/*"
          multiple
          :on-change="onQcBatchFile"
          :on-remove="onQcBatchRemove"
        >
          <ElButton size="small">选择图片</ElButton>
        </ElUpload>
      </div>
      <template #footer>
        <ElButton @click="qcBatchVisible = false">取消</ElButton>
        <ElButton type="primary" :loading="uploading" :disabled="!qcKind || !qcBatchFiles.length" @click="submitQcBatch">
          上传
        </ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<script>
import { Upload } from '@element-plus/icons-vue'
import { useUserStore } from '@vben/stores'
import {
  ElButton,
  ElCard,
  ElDialog,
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

import { notifyApiError } from '#/api/errors'
import {
  MRNA_PAGE,
  assignMrnaQc,
  downloadMrnaCheckoutTemplate,
  downloadMrnaStockTemplate,
  fetchMrnaQc,
  fetchMrnaStocks,
  importMrnaCheckouts,
  importMrnaStocks,
  saveMrnaStock,
  saveMrnaStockBatch,
  submitMrnaCheckout,
  uploadMrnaQc,
} from '#/api/molecularMrna'
import { WorkbenchDrawer, WorkbenchSheet, WorkbenchViewToggle, workbenchExcelMixin } from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { downloadListExcel } from '#/utils/downloadExcel'
import { FIELDS, MRNA_VIEW_PREFS_KEY, SHEET_COLUMN_ORDER, SHEET_COLUMNS, SHEET_EDITABLE } from './mrnaColumns'

const QC_KINDS = ['mRNA胶图', '线性胶图', 'mRNA转染流式结果']
const GEL_KINDS = new Set(['mRNA胶图', '线性胶图'])

const EDITABLE = ['project_code', 'library_no', 'target_name', 'species', 'batch_no', 'order_qty', 'conc', 'tube_volume', 'tube_count', 'locations']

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
    ElDialog,
    ElUpload,
    WorkbenchDrawer,
    WorkbenchSheet,
    WorkbenchViewToggle,
  },
  mixins: [workbenchExcelMixin],
  workbenchFields: FIELDS,
  workbenchApi: {
    list: fetchMrnaStocks,
    save: saveMrnaStock,
    saveBatch: saveMrnaStockBatch,
    errors: {
      load: { default: '加载 mRNA 库失败' },
      save: { default: '保存失败' },
    },
  },
  workbenchSheet: { columns: SHEET_COLUMNS, order: SHEET_COLUMN_ORDER },
  data() {
    return {
      Upload,
      viewPrefsStorageKey: MRNA_VIEW_PREFS_KEY,
      excelRowSelectKey: 'id',
      listTableHeight: 480,
      loading: false,
      creating: false,
      uploading: false,
      importingStock: false,
      importingCheckout: false,
      qcBatchVisible: false,
      qcKind: '',
      qcBatchText: '',
      qcBatchFiles: [],
      qcKinds: QC_KINDS,
      list: [],
      total: 0,
      alertCount: 0,
      stockOptions: [],
      qcRows: [],
      qcText: '',
      listQuery: { page: 1, limit: 50, keyword: '' },
      drawerVisible: false,
      editingRow: null,
      manualSnapshot: {},
      readonlyKeys: new Set(['location_text', 'inbound_total', 'outbound_total', 'stock_total', 'stock_alert']),
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, MRNA_PAGE)
    },
    qcBatchPlaceholder() {
      if (GEL_KINDS.has(this.qcKind)) return '胶图按文件名里的库编号匹配，例如 M001-M002.png。这里的文字不参与匹配。'
      return '一行一个 mRNA，例如 VISTA B1。按靶点加批号匹配。'
    },
    editorSections() {
      return [
        {
          title: '库存',
          fields: [
            { key: 'project_code', label: '项目编号' },
            { key: 'library_no', label: '库编号' },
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
    this.getQc()
  },
  methods: {
    sheetCellLockReason(_row, key) {
      if (!this.canEdit) return '你没有编辑权限'
      if (!SHEET_EDITABLE.has(key)) return this.sheetReadonlyLockReason(key) || '这一列不能在表格里改'
      return ''
    },
    sheetFormatter(column) {
      if (column.key === 'stock_alert') return this.formatSheetCellValue
      return workbenchExcelMixin.methods.sheetFormatter.call(this, column)
    },
    sheetDirectTextValue(row, key) {
      if (key === 'stock_alert') return row?.stock_alert ? '预警' : '正常'
      return workbenchExcelMixin.methods.sheetDirectTextValue.call(this, row, key)
    },
    coerceSheetValue(key, value, row) {
      if (key !== 'library_no') return workbenchExcelMixin.methods.coerceSheetValue.call(this, key, value, row)
      const text = String(value ?? '').trim()
      if (!text) return { ok: true, value: null }
      if ([...text].some((char) => /\s/.test(char))) return { ok: false, reason: 'library_space' }
      if (!text.startsWith('M')) return { ok: false, reason: 'library_prefix' }
      if ([...text].length > 64) return { ok: false, reason: 'length' }
      return { ok: true, value: text }
    },
    sheetValidationExtraMessage(key, reason, label) {
      if (key === 'library_no' && reason === 'library_space') return '库编号中间不能有空格'
      if (key === 'library_no' && reason === 'library_prefix') return '库编号要以大写 M 开头'
      if (reason === 'length' && key === 'library_no') return `${label}不能超过 64 个字符`
      return ''
    },
    rowSavePayload(row, fields) {
      const payload = workbenchExcelMixin.methods.rowSavePayload.call(this, row, fields)
      if (Object.prototype.hasOwnProperty.call(payload, 'location_text')) {
        payload.locations = payload.location_text
        delete payload.location_text
      }
      return payload
    },
    async persistRow(row, key) {
      if (!row?.id || this.sheetCellLockReason(row, key)) return null
      try {
        const saved = await saveMrnaStock(this.rowSavePayload(row, [key]))
        this.patchExistingListRow(saved)
        if (this.editingRow?.id === saved.id) this.syncEditingStock(saved, key, row[key])
        return saved
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存失败' } })
        await this.getList()
        return null
      }
    },
    async resetSheetColumnOrder() {
      if (!this.isExcelMode) return
      return workbenchExcelMixin.methods.resetSheetColumnOrder.call(this)
    },
    async toggleViewMode() {
      if (!this.isExcelMode) this.drawerVisible = false
      return workbenchExcelMixin.methods.toggleViewMode.call(this)
    },
    display(key) {
      const row = this.editingRow
      if (!row) return '—'
      if (key === 'stock_alert') return row.stock_alert ? '预警' : '正常'
      if (key === 'locations') return Array.isArray(row.locations) ? row.locations.join('、') : (row.location_text || '—')
      const value = row[key]
      return value == null || value === '' ? '—' : value
    },
    async getList(options = {}) {
      const silent = Boolean(options?.silent)
      if (!silent) this.loading = true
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
      } catch (error) {
        if (error === 'cancel' || error === 'close') return
        notifyApiError(error, { messages: { default: '申请出库失败' } })
      }
    },
    async onPickImage(uploadFile) {
      const raw = uploadFile?.raw
      if (!raw) return
      this.uploading = true
      try {
        await uploadMrnaQc(raw, this.qcText, 'mRNA转染流式结果')
        ElMessage.success('图已存下')
        this.getQc()
      } catch (error) {
        notifyApiError(error, { messages: { default: '上传失败' } })
      } finally {
        this.uploading = false
      }
    },
    async downloadStockTemplate() {
      try {
        await downloadListExcel(downloadMrnaStockTemplate, 'mRNA批量入库.xlsx')
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载模板失败' } })
      }
    },
    async downloadCheckoutTemplate() {
      try {
        await downloadListExcel(downloadMrnaCheckoutTemplate, 'mRNA批量出库.xlsx')
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载模板失败' } })
      }
    },
    showImportResult(result, doneText) {
      const failed = result?.failed || []
      if (!failed.length) {
        ElMessage.success(`${doneText} ${result?.created || 0} 条`)
        return
      }
      const preview = failed.slice(0, 8).map((item) => `第${item.row}行 ${item.reason || ''}`).join('\n')
      ElMessageBox.alert(preview, `${doneText} ${result?.created || 0} 条，${failed.length} 行没写入`)
    },
    async uploadStockSheet(options) {
      this.importingStock = true
      try {
        const result = await importMrnaStocks(options.file)
        options.onSuccess?.(result)
        this.showImportResult(result, '已入库')
        this.getList()
        this.getStockOptions()
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '批量入库失败' } })
      } finally {
        this.importingStock = false
      }
    },
    async uploadCheckoutSheet(options) {
      this.importingCheckout = true
      try {
        const result = await importMrnaCheckouts(options.file)
        options.onSuccess?.(result)
        this.showImportResult(result, '已提交出库申请')
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '批量出库失败' } })
      } finally {
        this.importingCheckout = false
      }
    },
    onQcBatchFile(uploadFile, fileList) {
      this.qcBatchFiles = fileList
    },
    onQcBatchRemove(_uploadFile, fileList) {
      this.qcBatchFiles = fileList
    },
    async submitQcBatch() {
      if (!this.qcKind || !this.qcBatchFiles.length) return
      this.uploading = true
      let done = 0
      const missed = []
      try {
        for (const item of this.qcBatchFiles) {
          const raw = item.raw
          if (!raw) continue
          const saved = await uploadMrnaQc(raw, this.qcBatchText, this.qcKind)
          ;(saved?.unmatched || []).forEach((code) => missed.push(`${raw.name}：${code}`))
          done += 1
        }
        this.qcBatchFiles = []
        this.qcBatchVisible = false
        this.getQc()
        if (missed.length) {
          ElMessageBox.alert(missed.slice(0, 12).join('\n'), `已上传 ${done} 张，这些编号没对上`)
        } else {
          ElMessage.success(`已上传 ${done} 张`)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: done ? `已上传 ${done} 张，后面的失败` : '上传失败' } })
        this.getQc()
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
.filter-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.qc-batch {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.qc-kind {
  width: 100%;
}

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
