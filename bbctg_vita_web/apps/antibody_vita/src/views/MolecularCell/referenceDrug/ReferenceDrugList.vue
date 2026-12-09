<template>
  <div class="reference-drug-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">对照药合成</h1>
        <p class="page-subtitle">下单后是等待合成。列表点开始写成当时时间，未结题变为合成中；点完成只写结束时间。结题后已入库。下载要先勾选。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">共 {{ total }} 条</span>
        <ElButton size="small" @click="downloadTemplate">下载模板</ElButton>
        <ElUpload
          v-if="canEdit"
          accept=".xlsx"
          :show-file-list="false"
          :disabled="importing"
          :http-request="uploadSheet"
        >
          <ElButton size="small" :loading="importing">上传</ElButton>
        </ElUpload>
        <ElButton size="small" :loading="exporting" @click="downloadList">下载勾选</ElButton>
        <ElButton v-if="canEdit" size="small" type="primary" @click="createRow">下单</ElButton>
      </div>
    </div>

    <div class="filter-strip">
      <ElInput
        v-model="listQuery.keyword"
        class="filter-keyword"
        clearable
        placeholder="编号、靶点、抗体名称、链名称、下单人"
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
        row-key="id"
        empty-text="还没有对照药"
        @row-click="onRowClick"
        @selection-change="onSelectionChange"
      >
        <ElTableColumn type="selection" width="42" />
        <ElTableColumn prop="ref_no" label="内部编号" min-width="148" />
        <ElTableColumn prop="target_name" label="靶点" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="antibody_name" label="抗体名称" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="heavy_chain_name" label="重链名称" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="heavy_chain_seq" label="重链序列" min-width="160" show-overflow-tooltip />
        <ElTableColumn prop="light_chain_name" label="轻链名称" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="light_chain_seq" label="轻链序列" min-width="160" show-overflow-tooltip />
        <ElTableColumn prop="ordered_by" label="下单人" width="88" show-overflow-tooltip />
        <ElTableColumn prop="ordered_at" label="下单时间" min-width="150" />
        <ElTableColumn label="合成开始时间" min-width="168">
          <template #default="{ row }">
            <span v-if="canEdit && !row.synthesis_started_at" @mousedown.stop @click.stop="stampList(row, 'synthesis_started_at')">
              <ElButton size="small" type="warning" :disabled="isStamping(row, 'synthesis_started_at')">开始</ElButton>
            </span>
            <span v-else>{{ row.synthesis_started_at || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="合成结束时间" min-width="168">
          <template #default="{ row }">
            <span v-if="canEdit && !row.synthesis_ended_at" @mousedown.stop @click.stop="stampList(row, 'synthesis_ended_at')">
              <ElButton size="small" type="success" :disabled="isStamping(row, 'synthesis_ended_at')">完成</ElButton>
            </span>
            <span v-else>{{ row.synthesis_ended_at || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="project_level" label="项目等级" width="88" show-overflow-tooltip />
        <ElTableColumn prop="status" label="状态" width="88" />
        <ElTableColumn label="操作" width="76" fixed="right">
          <template #default="{ row }">
            <ElButton
              v-if="canEdit && row.status !== storedStatus"
              size="small"
              @click.stop="concludeRow(row)"
            >结题</ElButton>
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
      size="680px"
      label-width="108px"
      title-mark
      :title="editingRow?.antibody_name || editingRow?.ref_no || '对照药合成'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrev"
      :has-next="hasNext"
      @shift="shiftEditor"
    >
      <template #meta>
        <p v-if="editingRow" class="drawer-header-meta">{{ editingRow.status }} · {{ editingRow.ref_no }}</p>
      </template>
      <template #field="{ field }">
        <ElDatePicker
          v-if="dateKeys.has(field.key) && canEdit"
          v-model="editingRow[field.key]"
          type="datetime"
          value-format="YYYY-MM-DD HH:mm:ss"
          clearable
          placeholder="选择时间"
          @change="saveManual(field.key)"
        />
        <ElInput
          v-else-if="longKeys.has(field.key) && canEdit"
          v-model="editingRow[field.key]"
          type="textarea"
          :rows="3"
          :maxlength="20000"
          @blur="saveManual(field.key)"
        />
        <ElInput
          v-else-if="editableKeys.has(field.key) && canEdit"
          v-model="editingRow[field.key]"
          :maxlength="textLimit(field.key)"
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
  concludeReferenceDrug,
  downloadReferenceDrugTemplate,
  exportReferenceDrugs,
  fetchReferenceDrugList,
  importReferenceDrugs,
  REFERENCE_DRUG_EDIT,
  saveReferenceDrug,
} from '#/api/molecularReferenceDrug'
import { WorkbenchDrawer } from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { downloadListExcel, excelTimestamp } from '#/utils/downloadExcel'

const EDITABLE = [
  'target_name',
  'antibody_name',
  'heavy_chain_name',
  'heavy_chain_seq',
  'light_chain_name',
  'light_chain_seq',
  'synthesis_started_at',
  'synthesis_ended_at',
  'project_level',
]
const LONG_KEYS = new Set(['heavy_chain_seq', 'light_chain_seq'])
const DATE_KEYS = new Set(['synthesis_ended_at'])
const LIST_STAMP_KEYS = new Set(['synthesis_started_at', 'synthesis_ended_at'])
const LIMITS = {
  target_name: 128,
  antibody_name: 255,
  heavy_chain_name: 255,
  light_chain_name: 255,
  project_level: 64,
}

export default {
  name: 'ReferenceDrugList',
  components: {
    ElButton,
    ElCard,
    ElDatePicker,
    ElInput,
    ElPagination,
    ElTable,
    ElTableColumn,
    ElUpload,
    WorkbenchDrawer,
  },
  data() {
    return {
      loading: false,
      importing: false,
      exporting: false,
      list: [],
      total: 0,
      listQuery: { page: 1, limit: 20, keyword: '' },
      drawerVisible: false,
      editingRow: null,
      selectedRows: [],
      storedStatus: '已入库',
      manualSnapshot: {},
      stamping: {},
      editableKeys: new Set(EDITABLE),
      longKeys: LONG_KEYS,
      dateKeys: DATE_KEYS,
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, REFERENCE_DRUG_EDIT)
    },
    editorSections() {
      return [
        {
          title: '下单',
          fields: [
            { key: 'ref_no', label: '内部编号' },
            { key: 'status', label: '状态' },
            { key: 'ordered_by', label: '下单人' },
            { key: 'ordered_at', label: '下单时间' },
          ],
        },
        {
          title: '抗体',
          fields: [
            { key: 'target_name', label: '靶点' },
            { key: 'antibody_name', label: '抗体名称' },
            { key: 'heavy_chain_name', label: '重链名称' },
            { key: 'heavy_chain_seq', label: '重链序列', wide: true },
            { key: 'light_chain_name', label: '轻链名称' },
            { key: 'light_chain_seq', label: '轻链序列', wide: true },
          ],
        },
        {
          title: '合成',
          fields: [
            { key: 'synthesis_ended_at', label: '合成结束时间' },
            { key: 'project_level', label: '项目等级' },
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
      return LIMITS[key] || 255
    },
    display(key) {
      const value = this.editingRow?.[key]
      return value == null || value === '' ? '—' : value
    },
    async getList() {
      this.loading = true
      try {
        const data = await fetchReferenceDrugList({ ...this.listQuery })
        this.list = data?.items || []
        this.total = data?.total || 0
        if (this.editingRow) {
          const fresh = this.list.find((item) => item.id === this.editingRow.id)
          if (fresh) this.applyRow(fresh, false)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载对照药合成失败' } })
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
    onRowClick(row, column, event) {
      if (column?.type === 'selection' || column?.label === '操作') return
      if (event?.target?.closest?.('.el-checkbox, .el-button, button')) return
      this.openDrawer(row)
    },
    onSelectionChange(rows) {
      this.selectedRows = rows || []
    },
    openDrawer(row) {
      this.applyRow(row)
      this.drawerVisible = true
    },
    applyRow(row, snapshot = true) {
      this.editingRow = { ...row }
      if (snapshot || !this.manualSnapshot) {
        this.manualSnapshot = Object.fromEntries(EDITABLE.map((key) => [key, row[key] ?? '']))
      }
      const index = this.list.findIndex((item) => item.id === row.id)
      if (index >= 0) this.list.splice(index, 1, this.editingRow)
    },
    shiftEditor(step) {
      const next = this.list[this.editorIndex + step]
      if (next) this.applyRow(next)
    },
    async createRow() {
      if (!this.canEdit) return
      try {
        const saved = await saveReferenceDrug({})
        this.applyRow(saved)
        this.drawerVisible = true
        ElMessage.success('已下单')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '下单失败' } })
      }
    },
    nowText() {
      const now = new Date()
      const pad = (value) => String(value).padStart(2, '0')
      return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`
    },
    isStamping(row, key) {
      return !!this.stamping[`${row?.id}:${key}`]
    },
    async stampList(row, key) {
      if (!this.canEdit || !row?.id || !LIST_STAMP_KEYS.has(key) || row[key]) return
      const token = `${row.id}:${key}`
      if (this.stamping[token]) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const saved = await saveReferenceDrug({ id: row.id, [key]: this.nowText() })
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
      if (this.editingRow?.id === saved.id) {
        this.applyRow(saved, false)
        this.manualSnapshot.synthesis_started_at = saved.synthesis_started_at ?? ''
        this.manualSnapshot.synthesis_ended_at = saved.synthesis_ended_at ?? ''
        return
      }
      const index = this.list.findIndex((item) => item.id === saved.id)
      if (index >= 0) this.list.splice(index, 1, { ...this.list[index], ...saved })
    },
    async saveManual(key) {
      const row = this.editingRow
      if (!this.canEdit || !row?.id) return
      const value = row[key] ?? ''
      if (String(value ?? '') === String(this.manualSnapshot[key] ?? '')) return
      try {
        const saved = await saveReferenceDrug({ id: row.id, [key]: value })
        this.manualSnapshot[key] = saved[key] ?? ''
        this.applyRow(saved, false)
      } catch (error) {
        row[key] = this.manualSnapshot[key] ?? ''
        notifyApiError(error, { messages: { default: '保存失败' } })
      }
    },
    async downloadTemplate() {
      try {
        await downloadListExcel(downloadReferenceDrugTemplate, '对照药合成模板.xlsx')
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载模板失败' } })
      }
    },
    async concludeRow(row) {
      if (!this.canEdit || !row?.id || row.status === this.storedStatus) return
      try {
        await ElMessageBox.confirm('结题后这条对照药标成已入库，之后改日期不会退回。', '结题', { type: 'warning' })
      } catch {
        return
      }
      try {
        const saved = await concludeReferenceDrug(row.id)
        if (this.editingRow?.id === saved.id) this.applyRow(saved, false)
        else {
          const index = this.list.findIndex((item) => item.id === saved.id)
          if (index >= 0) this.list.splice(index, 1, { ...this.list[index], ...saved })
        }
        ElMessage.success('已入库')
      } catch (error) {
        notifyApiError(error, { messages: { default: '结题失败' } })
      }
    },
    async downloadList() {
      const ids = this.selectedRows.map((row) => row.id).filter(Boolean)
      if (!ids.length) {
        ElMessage.warning('请先勾选要下载的行')
        return
      }
      this.exporting = true
      try {
        await downloadListExcel(
          () => exportReferenceDrugs({ ids }),
          `对照药合成_${excelTimestamp()}.xlsx`,
        )
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载失败' } })
      } finally {
        this.exporting = false
      }
    },
    async uploadSheet(options) {
      if (!this.canEdit) return
      this.importing = true
      try {
        const saved = await importReferenceDrugs(options.file)
        options.onSuccess?.(saved)
        ElMessage.success(`已上传 ${saved?.created || 0} 条`)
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
.header-actions,
.filter-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.reference-drug-page :deep(.el-date-editor) {
  width: 100%;
}

.filter-keyword {
  width: 320px;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}
</style>
