<template>
  <div class="reference-drug-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">对照药合成</h1>
        <p class="page-subtitle">在列表里改。点开始写成当时时间，没入库就变成合成中；点完成写成当时时间并入库。下载要先勾选。</p>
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
        <ElButton v-if="canEdit" size="small" type="primary" :loading="creating" @click="createRow">下单</ElButton>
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
        size="large"
        border
        stripe
        row-key="id"
        class="list-data-table"
        style="width: 100%"
        empty-text="还没有对照药"
        @selection-change="onSelectionChange"
      >
        <ElTableColumn type="selection" width="42" />
        <ElTableColumn prop="ref_no" label="内部编号" min-width="148" show-overflow-tooltip />
        <ElTableColumn label="项目等级" width="120">
          <template #default="{ row }">
            <ElSelect
              v-model="row.project_level"
              class="cell-editor"
              size="small"
              clearable
              placeholder=""
              @click.stop
              @change="commitCell(row, 'project_level')"
            >
              <ElOption label="普通" value="普通" />
              <ElOption label="加急" value="加急" />
            </ElSelect>
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-for="col in textColumns"
          :key="col.key"
          :label="col.label"
          :min-width="col.width"
        >
          <template #default="{ row }">
            <ElInput
              v-model="row[col.key]"
              class="cell-editor"
              size="small"
              :type="col.long ? 'textarea' : 'text'"
              :autosize="col.long ? { minRows: 1, maxRows: 4 } : undefined"
              :maxlength="col.max"
              @click.stop
              @blur="commitCell(row, col.key)"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="下单人" width="110">
          <template #default="{ row }">
            <ElInput
              v-if="canEditOrder"
              v-model="row.ordered_by"
              class="cell-editor"
              size="small"
              maxlength="64"
              @click.stop
              @blur="commitCell(row, 'ordered_by')"
            />
            <span v-else>{{ row.ordered_by || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="下单时间" min-width="188">
          <template #default="{ row }">
            <ElDatePicker
              v-if="canEditOrder"
              v-model="row.ordered_at"
              class="cell-editor"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              size="small"
              clearable
              @click.stop
              @change="commitCell(row, 'ordered_at')"
            />
            <span v-else>{{ row.ordered_at || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="合成开始时间" min-width="168">
          <template #default="{ row }">
            <span v-if="canEdit && !row.synthesis_started_at && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampList(row, 'synthesis_started_at')">
              <ElButton size="small" type="warning" :disabled="isStamping(row, 'synthesis_started_at')">开始</ElButton>
            </span>
            <span v-else>{{ row.synthesis_started_at || '-' }}</span>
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
        <ElTableColumn label="状态" min-width="120" align="center" class-name="status-column-cell">
          <template #default="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="112" align="center">
          <template #default="{ row }">
            <div class="action-cell" @click.stop>
              <ElButton
                class="list-table-action-btn"
                type="warning"
                plain
                :icon="Delete"
                :class="{ 'no-permission-btn': !canEdit }"
                :title="canEdit ? '删除这一张对照药单' : '您没有权限删除'"
                @mousedown.stop
                @click.stop="deleteRow(row)"
              >删除</ElButton>
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="remarkMax" label="备注" min-width="180">
          <template #default="{ row }">
            <ElInput
              v-if="canEditOrder"
              v-model="row.remark"
              class="cell-editor"
              type="textarea"
              :autosize="{ minRows: 1, maxRows: 4 }"
              :maxlength="remarkMax"
              @click.stop
              @blur="commitCell(row, 'remark')"
            />
            <span v-else class="remark-text">{{ row.remark || '' }}</span>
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
  </div>
</template>

<script>
import { Delete } from '@element-plus/icons-vue'
import {
  ElButton,
  ElCard,
  ElDatePicker,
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
  deleteReferenceDrug,
  downloadReferenceDrugTemplate,
  exportReferenceDrugs,
  fetchReferenceDrugList,
  importReferenceDrugs,
  REFERENCE_DRUG_EDIT,
  saveReferenceDrug,
} from '#/api/molecularReferenceDrug'
import { WorkbenchStatusEditor } from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { downloadListExcel, excelTimestamp } from '#/utils/downloadExcel'

const TEXT_COLUMNS = [
  { key: 'target_name', label: '靶点', width: 120, max: 128 },
  { key: 'antibody_name', label: '抗体名称', width: 140, max: 255 },
  { key: 'heavy_chain_name', label: '重链名称', width: 140, max: 255 },
  { key: 'heavy_chain_seq', label: '重链序列', width: 180, max: 20000, long: true },
  { key: 'light_chain_name', label: '轻链名称', width: 140, max: 255 },
  { key: 'light_chain_seq', label: '轻链序列', width: 180, max: 20000, long: true },
]
const CELL_KEYS = [
  ...TEXT_COLUMNS.map((col) => col.key),
  'ordered_by',
  'ordered_at',
  'project_level',
  'remark',
]
const OWNER_KEYS = new Set(['ordered_by', 'ordered_at', 'remark'])
const ORDER_EDITORS = new Set(['杨静', '王雅洁'])

export default {
  name: 'ReferenceDrugList',
  components: {
    ElButton,
    ElCard,
    ElDatePicker,
    ElInput,
    ElOption,
    ElPagination,
    ElSelect,
    ElTable,
    ElTableColumn,
    ElUpload,
    WorkbenchStatusEditor,
  },
  setup() {
    return { Delete }
  },
  data() {
    return {
      loading: false,
      creating: false,
      importing: false,
      exporting: false,
      list: [],
      total: 0,
      listQuery: { page: 1, limit: 20, keyword: '' },
      selectedRows: [],
      storedStatus: '已入库',
      baselines: {},
      stamping: {},
      remarkMax: 0,
      textColumns: TEXT_COLUMNS,
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, REFERENCE_DRUG_EDIT)
    },
    canEditOrder() {
      const info = useUserStore().userInfo || {}
      const name = String(info.realName || info.username || '').trim()
      return ORDER_EDITORS.has(name)
    },
  },
  created() {
    this.getList()
  },
  methods: {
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
    async getList() {
      this.loading = true
      try {
        const data = await fetchReferenceDrugList({ ...this.listQuery })
        this.remarkMax = Number(data?.remark_limit) || 0
        this.list = (data?.items || []).map((row) => this.blankCell(row))
        this.total = data?.total || 0
        this.remember(this.list)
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
      if (!this.canEdit || !row?.id || row[key]) return
      if (key !== 'synthesis_started_at' && key !== 'synthesis_ended_at') return
      if (key === 'synthesis_started_at' && this.isTerminalStatus(row.status)) return
      const token = `${row.id}:${key}`
      if (this.stamping[token]) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const flag = key === 'synthesis_started_at' ? { mark_started: true } : { mark_finished: true }
        const saved = await saveReferenceDrug({ id: row.id, [key]: this.nowText(), ...flag })
        this.patchRow(saved)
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
    async commitCell(row, key) {
      if (!row?.id) return
      if (OWNER_KEYS.has(key) && !this.canEditOrder) return
      const value = row[key] ?? ''
      const previous = this.baselines[row.id]?.[key] ?? ''
      if (this.shown(value) === this.shown(previous)) return
      try {
        const saved = await saveReferenceDrug({ id: row.id, [key]: value })
        this.patchRow(saved, key, value)
      } catch (error) {
        const current = this.list.find((item) => item.id === row.id) || row
        if (this.shown(current[key]) === this.shown(value)) {
          current[key] = previous
        }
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
    async deleteRow(row) {
      if (!row?.id) return
      if (!this.canEdit) {
        ElMessage.warning('您没有权限删除')
        return
      }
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
.reference-drug-page {
  position: relative;
  min-height: 100%;
  padding: var(--list-page-padding);
  background: var(--list-page-bg);
}

.header-actions,
.filter-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.list-table-card :deep(.status-column-cell .cell) {
  display: flex;
  align-items: center;
  justify-content: center;
}

.reference-drug-page :deep(.cell-editor) {
  width: 100%;
}

.filter-keyword {
  width: 320px;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}

.remark-text {
  white-space: pre-wrap;
  word-break: break-word;
}

.action-cell {
  display: flex;
  gap: 4px;
  align-items: center;
  justify-content: center;
  width: 100%;
}
</style>
