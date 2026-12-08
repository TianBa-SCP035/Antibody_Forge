<template>
  <div class="detection-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">检测与合成</h1>
        <p class="page-subtitle">PCR 转染收完后在这里检测。可以直接结题，或把合成质粒交到合成与验证。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">共 {{ total }} 条</span>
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
        placeholder="单号、项目、靶点、PM、来源发现 ID"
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
        empty-text="还没有检测单"
        @row-click="openDrawer"
      >
        <ElTableColumn prop="detection_order_id" label="检测单号" min-width="148" />
        <ElTableColumn prop="project_code" label="项目编号" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="target_name" label="靶点" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="source_status" label="状态" width="88" />
        <ElTableColumn label="结题" width="120">
          <template #default="{ row }">
            <span>{{ row.status }}</span>
            <span v-if="row.conclusion" class="conclusion-note">{{ row.conclusion }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="pm" label="PM" width="88" show-overflow-tooltip />
        <ElTableColumn prop="mouse_strain" label="鼠型" width="88" show-overflow-tooltip />
        <ElTableColumn label="板号" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ joinList(row.plate_nos) }}</template>
        </ElTableColumn>
        <ElTableColumn label="来源发现 ID" min-width="150">
          <template #default="{ row }">
            <button
              v-if="row.source_discovery_id"
              type="button"
              class="list-code-text is-clickable"
              @click.stop="openSourceDiscovery(row.source_discovery_id)"
            >
              {{ row.source_discovery_id }}
            </button>
            <span v-else>—</span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="species" label="种属" width="80" show-overflow-tooltip />
        <ElTableColumn prop="synthesis_subtype" label="合成亚型" width="96" show-overflow-tooltip />
        <ElTableColumn prop="project_abbr" label="项目缩写" width="96" show-overflow-tooltip />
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
      size="560px"
      label-width="96px"
      title-mark
      :title="editingRow?.detection_order_id || '检测与合成'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrev"
      :has-next="hasNext"
      @shift="shiftEditor"
    >
      <template #meta>
        <p v-if="editingRow" class="drawer-header-meta">
          {{ editingRow.status }}<template v-if="editingRow.conclusion"> · {{ editingRow.conclusion }}</template>
          <template v-if="editingRow.synthesis_order_id"> · {{ editingRow.synthesis_order_id }}</template>
        </p>
      </template>
      <template #actions>
        <ElButton size="small" :disabled="!canEdit || concluded" @click="confirmConclude">直接结题</ElButton>
        <ElButton size="small" type="primary" :disabled="!canEdit || concluded" @click="confirmHandoff">合成质粒</ElButton>
      </template>
      <template #field="{ field }">
        <ElInput
          v-if="editableKeys.has(field.key)"
          v-model="editingRow[field.key]"
          maxlength="64"
          clearable
          :disabled="!canEdit"
          @blur="saveManual(field.key)"
        />
        <button
          v-else-if="field.key === 'source_discovery_id' && editingRow.source_discovery_id"
          type="button"
          class="list-code-text is-clickable"
          @click="openSourceDiscovery(editingRow.source_discovery_id)"
        >
          {{ editingRow.source_discovery_id }} 查看
        </button>
        <span v-else>{{ display(field.key) }}</span>
      </template>
      <template #after-fields>
        <h3 class="file-title">测序文件</h3>
        <div v-for="slot in fileSlots" :key="slot.kind" class="file-slot">
          <div class="file-slot-head">
            <span>{{ slot.label }}</span>
            <ElUpload
              :accept="slot.accept"
              :show-file-list="false"
              :disabled="!canEdit || uploading"
              :http-request="(options) => uploadFile(slot.kind, options)"
            >
              <ElButton size="small" :disabled="!canEdit" :loading="uploading === slot.kind">上传</ElButton>
            </ElUpload>
          </div>
          <div v-for="file in filesOf(slot.kind)" :key="file.id" class="file-row">
            <button type="button" class="list-code-text is-clickable" @click="downloadFile(file)">
              {{ file.original_name }}
            </button>
            <ElButton v-if="canEdit" link type="danger" @click="removeFile(file)">删除</ElButton>
          </div>
        </div>
      </template>
    </WorkbenchDrawer>
  </div>
</template>

<script>
import { ElButton, ElCard, ElInput, ElMessage, ElMessageBox, ElPagination, ElTable, ElTableColumn, ElUpload } from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import {
  concludeDetectionOrder,
  deleteDetectionFile,
  DETECTION_EDIT,
  downloadDetectionFile,
  fetchDetectionList,
  handoffDetectionPlasmid,
  saveDetectionOrder,
  uploadDetectionFile,
} from '#/api/molecularDetection'
import { WorkbenchDrawer } from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { downloadBlob } from '#/utils/file-resource'
import { rememberDiscoveryFocus } from '#/views/Discovery/workbench/discoveryFocus'

const EDITABLE = ['species', 'synthesis_subtype', 'project_abbr']
const FILE_SLOTS = [
  { kind: 'abi', label: 'ABI', accept: '.ab1,.abi' },
  { kind: 'fast', label: 'fast', accept: '.fastq,.fq,.fasta,.fa,.fast' },
  { kind: 'table', label: '表格', accept: '.xlsx,.xls,.csv' },
  { kind: 'clc', label: 'CLC', accept: '.clc' },
]

export default {
  name: 'DetectionSynthesisList',
  components: { ElButton, ElCard, ElInput, ElPagination, ElTable, ElTableColumn, ElUpload, WorkbenchDrawer },
  data() {
    return {
      loading: false,
      uploading: '',
      list: [],
      total: 0,
      stats: {},
      listQuery: { page: 1, limit: 20, keyword: '', status: '' },
      drawerVisible: false,
      editingRow: null,
      manualSnapshot: {},
      fileSlots: FILE_SLOTS,
      editableKeys: new Set(EDITABLE),
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, DETECTION_EDIT)
    },
    concluded() {
      return this.editingRow?.status === '已结题'
    },
    statusTiles() {
      return [
        { status: '进行中', hint: '还没结题', tone: 'stat-blue' },
        { status: '已结题', hint: '直接结题或已交合成', tone: 'stat-green' },
      ]
    },
    editorSections() {
      return [
        {
          title: '来源',
          fields: [
            { key: 'detection_order_id', label: '检测单号' },
            { key: 'source_transfection_order_id', label: '转染单号' },
            { key: 'project_code', label: '项目编号' },
            { key: 'target_name', label: '靶点' },
            { key: 'target_codes', label: '靶点编号', wide: true },
            { key: 'transfection_type', label: '转染类型' },
            { key: 'instrument_on', label: '上机日期' },
            { key: 'source_status', label: '状态' },
            { key: 'pm', label: 'PM' },
            { key: 'mouse_strain', label: '鼠型' },
            { key: 'plate_nos', label: '板号', wide: true },
            { key: 'source_discovery_id', label: '来源发现 ID', wide: true },
          ],
        },
        {
          title: '手填',
          fields: [
            { key: 'species', label: '种属' },
            { key: 'synthesis_subtype', label: '合成亚型' },
            { key: 'project_abbr', label: '项目缩写' },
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
    joinList(value) {
      return Array.isArray(value) && value.length ? value.join('、') : '—'
    },
    display(key) {
      const row = this.editingRow
      if (!row) return '—'
      if (key === 'target_codes' || key === 'plate_nos') return this.joinList(row[key])
      const value = row[key]
      return value == null || value === '' ? '—' : value
    },
    filesOf(kind) {
      return (this.editingRow?.files || []).filter((item) => item.file_kind === kind)
    },
    async getList() {
      this.loading = true
      try {
        const data = await fetchDetectionList({ ...this.listQuery })
        this.list = data?.items || []
        this.total = data?.total || 0
        this.stats = data?.stats || {}
        if (this.editingRow) {
          const fresh = this.list.find((item) => item.id === this.editingRow.id)
          if (fresh) this.applyOrder(fresh, false)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载检测与合成失败' } })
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
    openDrawer(row) {
      this.applyOrder(row, false)
      this.drawerVisible = true
    },
    applyOrder(order, snapshot = true) {
      this.editingRow = { ...order, files: order.files || [] }
      if (snapshot || !this.manualSnapshot) {
        this.manualSnapshot = Object.fromEntries(EDITABLE.map((key) => [key, order[key] ?? '']))
      }
      const index = this.list.findIndex((item) => item.id === order.id)
      if (index >= 0) this.list.splice(index, 1, this.editingRow)
    },
    shiftEditor(step) {
      const next = this.list[this.editorIndex + step]
      if (next) this.applyOrder(next, false)
    },
    openSourceDiscovery(discoveryId) {
      const id = String(discoveryId || '').trim()
      if (!id) return
      rememberDiscoveryFocus(id)
      this.$router.push({ name: 'DiscoveryWorkbench' })
    },
    async saveManual(key) {
      const row = this.editingRow
      if (!this.canEdit || !row?.id) return
      const value = row[key] ?? ''
      if (value === (this.manualSnapshot[key] ?? '')) return
      try {
        const saved = await saveDetectionOrder({ id: row.id, [key]: value })
        this.manualSnapshot[key] = saved[key] ?? ''
        this.applyOrder(saved)
      } catch (error) {
        row[key] = this.manualSnapshot[key] ?? ''
        notifyApiError(error, { messages: { default: '保存失败' } })
      }
    },
    async confirmConclude() {
      if (!this.canEdit || !this.editingRow || this.concluded) return
      try {
        await ElMessageBox.confirm('直接结题后这张检测单标成已结题，不建下游工单。', '直接结题', { type: 'warning' })
      } catch {
        return
      }
      try {
        const saved = await concludeDetectionOrder(this.editingRow.id)
        this.applyOrder(saved)
        ElMessage.success('已结题')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '结题失败' } })
      }
    },
    async confirmHandoff() {
      if (!this.canEdit || !this.editingRow || this.concluded) return
      try {
        await ElMessageBox.confirm(
          '在合成与验证新建一张工单，订单号用这张检测单号。交完检测单标成已结题，不改转染单。',
          '合成质粒',
          { type: 'warning' },
        )
      } catch {
        return
      }
      try {
        const saved = await handoffDetectionPlasmid(this.editingRow.id)
        this.applyOrder(saved.order || saved)
        ElMessage.success(`已交到合成与验证 ${saved.synthesis_order_id || ''}`)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '交接失败' } })
      }
    },
    async uploadFile(kind, options) {
      if (!this.canEdit || !this.editingRow) return
      this.uploading = kind
      try {
        const saved = await uploadDetectionFile(this.editingRow.id, kind, options.file)
        this.applyOrder(saved)
        options.onSuccess?.(saved)
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '上传失败' } })
      } finally {
        this.uploading = ''
      }
    },
    async removeFile(file) {
      if (!this.canEdit) return
      try {
        await ElMessageBox.confirm(`删除 ${file.original_name}？`, '删除文件', { type: 'warning' })
      } catch {
        return
      }
      try {
        const saved = await deleteDetectionFile(file.id)
        this.applyOrder(saved)
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      }
    },
    async downloadFile(file) {
      try {
        const blob = await downloadDetectionFile(file.id)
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
.stats-strip {
  grid-template-columns: repeat(2, minmax(160px, 240px));
}

.filter-strip {
  display: flex;
  gap: 8px;
  align-items: center;
}

.filter-keyword {
  width: 320px;
}

.conclusion-note {
  margin-left: 6px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}

.file-title {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 650;
}

.file-slot {
  margin-bottom: 10px;
}

.file-slot-head,
.file-row {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
}

.file-row {
  margin-top: 4px;
}

.list-code-text.is-clickable {
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}
</style>
