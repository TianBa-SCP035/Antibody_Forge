<template>
  <div class="lnp-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">每周需求推送</h1>
        <p class="page-subtitle">正在看 {{ weekText }}。打开时年份、月份、周落在默认周，周一到周五是本周，周六、周日是下一周。三个都清空后也是这一周。改了年月周就按所选的周查。包封率、质控浓度、粒径要按要打的日期、项目编号、靶点、种属在这一周里对上一条才写。少一列、对不上或对上多行，整份不写。空单元格不覆盖。</p>
        <p v-if="progressText" class="confirm-progress">{{ progressText }}</p>
      </div>
      <div class="header-actions">
        <span class="total-count">{{ total ? `共 ${total} 条` : '暂无数据，下面是示例行' }}</span>
        <ElButton size="small" :loading="exporting" @click="exportSheet">导出</ElButton>
        <ElButton v-if="canConfirm" size="small" type="primary" :loading="confirming" @click="confirmBatch">批量确认</ElButton>
        <ElButton size="small" @click="openYield">得率计算</ElButton>
        <ElUpload
          accept=".xlsx"
          :show-file-list="false"
          :disabled="importing"
          :http-request="uploadSheet"
        >
          <ElButton size="small" type="primary" :icon="Upload" :loading="importing">批量上传</ElButton>
        </ElUpload>
        <ElButton size="small" type="primary" :loading="generating" @click="generate">{{ generateLabel }}</ElButton>
      </div>
    </div>

    <div class="filter-strip">
      <ElSelect v-model="year" class="week-year" clearable placeholder="年份" @change="onYearChange">
        <ElOption v-for="item in yearOptions" :key="item" :label="String(item)" :value="item" />
      </ElSelect>
      <ElSelect v-model="month" class="week-month" clearable placeholder="月份" :disabled="!year" @change="onMonthChange">
        <ElOption v-for="item in 12" :key="item" :label="`${item}月`" :value="item" />
      </ElSelect>
      <ElSelect
        v-model="pickedWeek"
        class="week-pick"
        clearable
        placeholder="周"
        :disabled="!year || !month"
        @change="onWeekChange"
      >
        <ElOption v-for="item in weekOptions" :key="item.start" :label="item.label" :value="item.start" />
      </ElSelect>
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
        empty-text="这周还没有 LNP 需求"
        :row-class-name="rowClassName"
        @row-click="openDrawer"
      >
        <ElTableColumn width="88" align="center" label="导出">
          <template #header>
            <ElCheckbox
              :model-value="allExportableChecked"
              :indeterminate="exportableIndeterminate"
              :disabled="!exportableRows.length"
              @change="toggleExportAll"
              @click.stop
            />
          </template>
          <template #default="{ row }">
            <span v-if="row.exported_on" @click.stop>已导出</span>
            <ElCheckbox
              v-else-if="canExportRow(row)"
              :model-value="checkedIds.includes(row.id)"
              @change="(checked) => toggleExportRow(row, checked)"
              @click.stop
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="要打的日期" width="168">
          <template #default="{ row }">
            <span>{{ showText(row.dose_date) }}</span>
            <span v-if="row.boost_label" class="boost-tag">冲击免</span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="project_code" label="项目编号" min-width="110" />
        <ElTableColumn prop="target_name" label="靶点" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="species" label="种属" width="80" />
        <ElTableColumn prop="single_amount" label="单次免疫量" width="110" />
        <ElTableColumn prop="immune_times" label="免疫次数" width="88" />
        <ElTableColumn prop="lipid" label="脂质" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="other_component" label="其它添加组分" min-width="130" show-overflow-tooltip />
        <ElTableColumn prop="segment_choice" label="区段选择" min-width="120" show-overflow-tooltip />
        <ElTableColumn label="mRNA类型" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <span>{{ showText(row.rna_kind) }}</span>
            <span v-if="row.type_mismatch" class="type-mismatch">不一致</span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="cage_position" label="笼位" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="stock_location" label="库存位置" min-width="140" show-overflow-tooltip />
        <ElTableColumn label="项目负责人" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.owner_name) }}</template>
        </ElTableColumn>
        <ElTableColumn label="LNP定容体积" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ showPrepVolume(row.lnp_prep_volume) }}</template>
        </ElTableColumn>
        <ElTableColumn label="包封率" width="80" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.qc_encapsulation) }}</template>
        </ElTableColumn>
        <ElTableColumn label="质控浓度" width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.qc_concentration) }}</template>
        </ElTableColumn>
        <ElTableColumn label="粒径" width="72" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.qc_particle_size) }}</template>
        </ElTableColumn>
        <ElTableColumn label="状态" width="108" align="center" class-name="status-column-cell">
          <template #default="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="mRNA浓度" width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.mrna_conc) }}</template>
        </ElTableColumn>
        <ElTableColumn label="mRNA体积" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.mrna_volume) }}</template>
        </ElTableColumn>
        <ElTableColumn label="mRNA量" width="100" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.mrna_amount) }}</template>
        </ElTableColumn>
        <ElTableColumn v-if="canManage || canReject" label="操作" :width="canManage && canReject ? 196 : 108" align="center">
          <template #default="{ row }">
            <div v-if="row.id && !row.sample" class="action-cell" @click.stop>
              <ElButton
                v-if="canReject"
                class="list-table-action-btn mol-round-action"
                type="warning"
                plain
                round
                title="驳回为待确认，行不删"
                :disabled="rejectingId === row.id"
                @mousedown.stop
                @click.stop="rejectRow(row)"
              >驳回</ElButton>
              <ElButton
                v-if="canManage"
                class="list-table-action-btn mol-round-action"
                type="danger"
                plain
                round
                :icon="Delete"
                title="删除这一行每周需求"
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
        :page-sizes="[50, 100, 200]"
        layout="total, sizes, prev, pager, next"
        class="list-pagination"
        @size-change="handleSize"
        @current-change="getList"
      />
    </ElCard>

    <WorkbenchDrawer
      v-model="drawerVisible"
      size="640px"
      label-width="108px"
      title-mark
      :title="editingRow?.project_code || '每周需求推送'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrev"
      :has-next="hasNext"
      @shift="shiftEditor"
    >
      <template #actions>
        <ElButton
          class="mol-round-action"
          round
          size="small"
          type="primary"
          :disabled="!canConfirm || !ownsEditing || editingRow?.status === '已确认'"
          @click="confirmRow"
        >
          确认
        </ElButton>
      </template>
      <template #meta>
        <p v-if="editingRow" class="drawer-header-meta">
          {{ editingRow.status }}
          <template v-if="editingRow.confirmed_by"> · {{ editingRow.confirmed_by }}</template>
          <template v-if="editingRow.gap_note"> · {{ editingRow.gap_note }}</template>
        </p>
      </template>
      <template #field="{ field }">
        <span>
          {{ display(field.key) }}
          <span v-if="field.key === 'rna_kind' && editingRow?.type_mismatch" class="type-mismatch">不一致</span>
        </span>
      </template>
    </WorkbenchDrawer>

    <ElDialog v-model="yieldVisible" title="得率计算" width="640px" append-to-body>
      <p class="page-subtitle">公式仍可保存在这里。这一周的 mRNA 量按单次免疫量和脂质反推，不用公式覆盖。算完可以一键出库。</p>
      <div v-for="item in yieldRows" :key="item.lipid" class="yield-row">
        <span class="yield-lipid">{{ item.lipid }}</span>
        <ElInput v-model="item.formula" placeholder="例如 mRNA*0.05" clearable @input="yieldReady = false" />
        <span v-if="!item.in_week" class="sample-tag">这周没有</span>
      </div>
      <p v-if="!yieldRows.length" class="page-subtitle">这一周还没有脂质，也没有存过公式。</p>
      <ul v-if="yieldNotes.length" class="yield-notes">
        <li v-for="(item, index) in yieldNotes" :key="index">{{ noteText(item) }}</li>
      </ul>
      <template #footer>
        <ElButton :loading="yieldCalculating" @click="runYield">计算</ElButton>
        <ElButton type="primary" :disabled="!yieldReady" :loading="yieldCheckingOut" @click="runCheckout">一键出库</ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<script>
import { Delete, Upload } from '@element-plus/icons-vue'
import {
  ElButton,
  ElCard,
  ElCheckbox,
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
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import {
  calculateLnpYield,
  checkoutLnpYield,
  confirmLnpWeekly,
  confirmLnpWeeklyBatch,
  deleteLnpWeekly,
  exportLnpWeekly,
  fetchLnpWeekly,
  fetchLnpYieldFormulas,
  generateLnpWeekly,
  importLnpWeeklyQc,
  rejectLnpWeekly,
  LNP_WEEKLY_CONFIRM,
} from '#/api/molecularLnpWeekly'
import { WorkbenchDrawer, WorkbenchStatusEditor } from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { downloadListExcel } from '#/utils/downloadExcel'
import { canHold } from '#/utils/molecularManage'
import { showPrepVolume } from './prepVolumeText.js'

function isoDate(day) {
  const month = String(day.getMonth() + 1).padStart(2, '0')
  const date = String(day.getDate()).padStart(2, '0')
  return `${day.getFullYear()}-${month}-${date}`
}

function mondayOf(day) {
  const date = new Date(day.getFullYear(), day.getMonth(), day.getDate())
  const dow = date.getDay()
  const delta = dow === 0 ? -6 : 1 - dow
  date.setDate(date.getDate() + delta)
  return date
}

function defaultWeekMonday(day) {
  const monday = mondayOf(day)
  const dow = new Date(day.getFullYear(), day.getMonth(), day.getDate()).getDay()
  if (dow === 0 || dow === 6) monday.setDate(monday.getDate() + 7)
  return monday
}

function weekLabel(iso) {
  if (!iso) return '当周'
  const [year, month, day] = String(iso).slice(0, 10).split('-').map(Number)
  if (!year || !month || !day) return String(iso)
  const start = new Date(year, month - 1, day)
  const end = new Date(year, month - 1, day + 6)
  return `${start.getMonth() + 1}/${start.getDate()}-${end.getMonth() + 1}/${end.getDate()}`
}

const WEEKLY_REJECT_JOBS = new Set(['BJ1404', 'BJ2300', 'BJ1308'])

function handoverFileName() {
  const day = new Date(Date.now() + 8 * 60 * 60 * 1000).toISOString().slice(0, 10).replace(/-/g, '')
  return `${day}LNP-mRNA交接单.xlsx`
}

function weeksOverlapping(year, month) {
  const first = new Date(year, month - 1, 1)
  const last = new Date(year, month, 0)
  const start = mondayOf(first)
  const end = mondayOf(last)
  const weeks = []
  for (let cursor = new Date(start); cursor <= end; cursor.setDate(cursor.getDate() + 7)) {
    const sunday = new Date(cursor.getFullYear(), cursor.getMonth(), cursor.getDate() + 6)
    weeks.push({
      start: isoDate(cursor),
      label: `${cursor.getMonth() + 1}/${cursor.getDate()}-${sunday.getMonth() + 1}/${sunday.getDate()}`,
    })
  }
  return weeks
}

export default {
  name: 'LnpWeekly',
  components: {
    ElButton,
    ElCard,
    ElCheckbox,
    ElDialog,
    ElInput,
    ElOption,
    ElPagination,
    ElSelect,
    ElTable,
    ElTableColumn,
    ElUpload,
    WorkbenchDrawer,
    WorkbenchStatusEditor,
  },
  data() {
    const today = new Date()
    const monday = defaultWeekMonday(today)
    const year = today.getFullYear()
    const mondayYear = monday.getFullYear()
    const yearChoices = [year - 1, year, year + 1]
    if (!yearChoices.includes(mondayYear)) yearChoices.push(mondayYear)
    yearChoices.sort((left, right) => left - right)
    return {
      Upload,
      Delete,
      loading: false,
      generating: false,
      exporting: false,
      confirming: false,
      deletingId: null,
      rejectingId: null,
      importing: false,
      list: [],
      checkedIds: [],
      progress: null,
      total: 0,
      weekStart: isoDate(monday),
      year: mondayYear,
      month: monday.getMonth() + 1,
      pickedWeek: isoDate(monday),
      yearChoices,
      listQuery: { page: 1, limit: 100 },
      drawerVisible: false,
      editingRow: null,
      yieldVisible: false,
      yieldCalculating: false,
      yieldCheckingOut: false,
      yieldReady: false,
      yieldRows: [],
      yieldNotes: [],
    }
  },
  computed: {
    userInfo() {
      return useUserStore().userInfo || {}
    },
    viewerName() {
      return String(this.userInfo.realName || this.userInfo.display_name || this.userInfo.displayName || '').trim()
    },
    canConfirm() {
      return hasAccessCode(this.userInfo, LNP_WEEKLY_CONFIRM)
    },
    canManage() {
      return canHold(this.userInfo, 'molecular.lnp.manage', 'molecular.lnp_weekly.manage')
    },
    canReject() {
      const job = String(this.userInfo.jobNo || this.userInfo.job_no || '').trim()
      return WEEKLY_REJECT_JOBS.has(job)
    },
    ownsEditing() {
      return this.ownsRow(this.editingRow)
    },
    yearOptions() {
      return this.yearChoices
    },
    weekOptions() {
      if (!this.year || !this.month) return []
      return weeksOverlapping(this.year, this.month)
    },
    weekText() {
      return weekLabel(this.weekStart)
    },
    generateLabel() {
      return this.pickedWeek ? '生成这周清单' : '生成当周清单'
    },
    exportableRows() {
      return this.list.filter((row) => this.canExportRow(row))
    },
    allExportableChecked() {
      return this.exportableRows.length > 0 && this.exportableRows.every((row) => this.checkedIds.includes(row.id))
    },
    exportableIndeterminate() {
      const picked = this.exportableRows.filter((row) => this.checkedIds.includes(row.id)).length
      return picked > 0 && picked < this.exportableRows.length
    },
    progressText() {
      const progress = this.progress
      if (!progress) return ''
      const parts = (progress.owners || []).map((item) => {
        const name = String(item.owner_name || '')
        const confirmed = Number(item.confirmed) || 0
        const pending = Number(item.pending) || 0
        if (!name) return ''
        if (!pending) return `${name}已全部确认`
        if (confirmed) return `${name} 确认${confirmed}条 未确认${pending}条`
        return `${name} 未确认${pending}条`
      }).filter(Boolean)
      const blank = Number(progress.blank_owner) || 0
      if (blank) parts.push(`未填负责人 ${blank}条`)
      return parts.join('。')
    },
    tableRows() {
      if (this.list.length) return this.list
      return [
        {
          sample: true,
          dose_date: '—',
          project_code: '示例行',
          target_name: '—',
          species: '—',
          single_amount: '—',
          immune_times: '—',
          lipid: '—',
          cage_position: '—',
          stock_location: '—',
          status: '示例',
          gap_note: '没有清单时用来看版式，不会入库',
        },
      ]
    },
    editorSections() {
      return [
        {
          title: '当周',
          fields: [
            { key: 'week_start', label: '当周周一' },
            { key: 'dose_date', label: '要打的日期' },
            { key: 'project_code', label: '项目编号' },
            { key: 'target_name', label: '靶点' },
            { key: 'species', label: '种属' },
            { key: 'antigen_name', label: '抗原', wide: true },
            { key: 'single_amount', label: '单次免疫量' },
            { key: 'immune_times', label: '免疫次数' },
            { key: 'lipid', label: '脂质' },
            { key: 'other_component', label: '其它添加组分' },
            { key: 'segment_choice', label: '区段选择' },
            { key: 'rna_kind', label: 'mRNA类型' },
            { key: 'cage_position', label: '笼位', wide: true },
            { key: 'stock_location', label: '库存位置', wide: true },
            { key: 'owner_name', label: '项目负责人', wide: true },
            { key: 'lnp_prep_volume', label: 'LNP定容体积' },
          ],
        },
        {
          title: '质控',
          fields: [
            { key: 'qc_encapsulation', label: '包封率' },
            { key: 'qc_concentration', label: '质控浓度' },
            { key: 'qc_particle_size', label: '粒径' },
          ],
        },
        {
          title: '得率',
          fields: [
            { key: 'mrna_amount', label: 'mRNA量' },
            { key: 'mrna_conc', label: 'mRNA浓度' },
            { key: 'mrna_volume', label: 'mRNA体积' },
            { key: 'checkout_request_nos', label: '出库单号', wide: true },
          ],
        },
      ]
    },
    editorIndex() {
      if (!this.editingRow || this.editingRow.sample) return -1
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
    showText(value) {
      return value == null || value === '' ? '—' : value
    },
    ownsRow(row) {
      if (!row || row.sample) return false
      const owner = String(row.owner_name || '').trim()
      return Boolean(owner) && owner === this.viewerName
    },
    canExportRow(row) {
      return Boolean(row && !row.sample && row.status === '已确认' && !row.exported_on)
    },
    toggleExportRow(row, checked) {
      const ids = new Set(this.checkedIds)
      if (checked) ids.add(row.id)
      else ids.delete(row.id)
      this.checkedIds = [...ids]
    },
    toggleExportAll(checked) {
      this.checkedIds = checked ? this.exportableRows.map((row) => row.id) : []
    },
    statusTone(status) {
      if (status === '已确认') return 'success'
      if (status === '未确认' || status === '待确认') return 'warning'
      return 'info'
    },
    noteText(item) {
      return [item?.project_code, item?.target_name, item?.dose_date, item?.reason].filter((part) => part != null && part !== '').join(' ')
    },
    listPayload() {
      const payload = { ...this.listQuery }
      if (this.pickedWeek) payload.week_start = this.pickedWeek
      return payload
    },
    rowClassName({ row }) {
      if (row?.sample) return 'is-sample-row'
      if (row?.boost_label) return 'is-boost-row'
      return ''
    },
    async getList() {
      this.loading = true
      try {
        const data = await fetchLnpWeekly(this.listPayload())
        this.list = data?.items || []
        this.total = data?.total || 0
        this.weekStart = data?.week_start || ''
        this.progress = data?.progress || null
        this.checkedIds = this.list.filter((row) => this.canExportRow(row)).map((row) => row.id)
        if (this.editingRow?.sample) {
          if (this.list.length) {
            this.editingRow = null
            this.drawerVisible = false
          }
        } else if (this.editingRow) {
          const fresh = this.list.find((item) => item.id === this.editingRow.id)
          if (fresh) this.editingRow = { ...fresh }
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载每周需求失败' } })
      } finally {
        this.loading = false
      }
    },
    handleSize() {
      this.listQuery.page = 1
      this.getList()
    },
    openDrawer(row) {
      this.editingRow = { ...row }
      this.drawerVisible = true
    },
    shiftEditor(step) {
      const next = this.list[this.editorIndex + step]
      if (next) this.editingRow = { ...next }
    },
    onYearChange() {
      if (!this.year) this.month = null
      this.pickedWeek = ''
      this.listQuery.page = 1
      this.getList()
    },
    onMonthChange() {
      this.pickedWeek = ''
      this.listQuery.page = 1
      this.getList()
    },
    onWeekChange() {
      this.listQuery.page = 1
      this.getList()
    },
    async exportSheet() {
      const ids = this.checkedIds.filter((id) => this.list.some((row) => row.id === id && row.status === '已确认'))
      if (!ids.length) {
        ElMessage.warning('先勾选已确认、还没导出的行')
        return
      }
      this.exporting = true
      try {
        const payload = { ids }
        if (this.weekStart) payload.week_start = this.weekStart
        await downloadListExcel(() => exportLnpWeekly(payload), handoverFileName())
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '导出失败' } })
      } finally {
        this.exporting = false
      }
    },
    async uploadSheet(options) {
      if (!this.weekStart) {
        ElMessage.warning('先等这周的清单加载完')
        return
      }
      this.importing = true
      try {
        const result = await importLnpWeeklyQc(options.file, this.weekStart)
        options.onSuccess?.(result)
        const errors = result?.errors || []
        if (result?.written === false || errors.length) {
          const lines = errors.slice(0, 12).map((item) => {
            const bits = [item.project_code, item.dose_date, item.target_name, item.species].filter(Boolean).join(' ')
            return `第${item.row}行 ${bits} ${item.reason || ''}`.trim()
          })
          const more = errors.length > lines.length ? `<br>还有 ${errors.length - lines.length} 行` : ''
          ElMessageBox.alert(
            `${lines.map((line) => line.replace(/[&<>]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[ch]))).join('<br>')}${more}`,
            `整份没有写入${errors.length ? `，${errors.length} 行有问题` : ''}`,
            { dangerouslyUseHTMLString: true },
          )
          return
        }
        ElMessage.success(`写入 ${result?.updated || 0} 行`)
        this.getList()
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '上传失败' } })
      } finally {
        this.importing = false
      }
    },
    async generate() {
      this.generating = true
      try {
        const payload = this.pickedWeek ? { week_start: this.pickedWeek } : {}
        const result = await generateLnpWeekly(payload)
        ElMessage.success(`新增 ${result?.created || 0} 条，更新 ${result?.updated || 0} 条`)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '生成失败' } })
      } finally {
        this.generating = false
      }
    },
    async openYield() {
      if (!this.weekStart) {
        ElMessage.warning('先等这周的清单加载完')
        return
      }
      this.yieldVisible = true
      this.yieldReady = false
      this.yieldNotes = []
      try {
        const data = await fetchLnpYieldFormulas({ week_start: this.weekStart })
        this.yieldRows = (data?.items || []).map((item) => ({
          lipid: item.lipid,
          formula: item.formula || '',
          in_week: item.in_week !== false,
        }))
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载得率公式失败' } })
      }
    },
    async runYield() {
      if (!this.weekStart) return
      this.yieldCalculating = true
      this.yieldNotes = []
      try {
        const result = await calculateLnpYield({
          week_start: this.weekStart,
          formulas: this.yieldRows.map((item) => ({ lipid: item.lipid, formula: item.formula })),
        })
        const formulaErrors = (result?.formula_errors || []).map((item) => ({
          reason: [item.lipid, item.reason].filter(Boolean).join(' '),
        }))
        this.yieldNotes = [...formulaErrors, ...(result?.failed || [])]
        const calcCount = Number(result?.calculated || 0)
        this.yieldReady = calcCount > 0
        const failed = this.yieldNotes.length
        ElMessage.success(failed ? `算出 ${calcCount} 行，${failed} 行没算成` : `算出 ${calcCount} 行`)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '计算失败' } })
      } finally {
        this.yieldCalculating = false
      }
    },
    async runCheckout() {
      if (!this.weekStart || !this.yieldReady || this.yieldCheckingOut) return
      this.yieldCheckingOut = true
      try {
        const result = await checkoutLnpYield({ week_start: this.weekStart })
        this.yieldNotes = result?.notes || []
        this.yieldReady = false
        ElMessage.success(`提出库 ${result?.created || 0} 张`)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '出库失败' } })
      } finally {
        this.yieldCheckingOut = false
      }
    },
    async deleteRow(row) {
      if (!this.canManage || !row?.id || row.sample || this.deletingId) return
      const label = row.project_code || '这一行'
      try {
        await ElMessageBox.confirm(
          `确认删除 ${label}？只删这一行每周需求，不能恢复。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      this.deletingId = row.id
      try {
        await deleteLnpWeekly(row.id)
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
    async rejectRow(row) {
      if (!this.canReject || !row?.id || row.sample || this.rejectingId) return
      const label = row.project_code || '这一行'
      try {
        await ElMessageBox.confirm(
          `确认驳回 ${label}？这一行改回待确认，中转可以再确认。行不删。`,
          '驳回确认',
          { type: 'warning', confirmButtonText: '驳回', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      this.rejectingId = row.id
      try {
        await rejectLnpWeekly(row.id)
        if (this.editingRow?.id === row.id) {
          this.drawerVisible = false
          this.editingRow = null
        }
        ElMessage.success('已驳回，中转可以再确认')
        await this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '驳回失败' } })
      } finally {
        this.rejectingId = null
      }
    },
    async confirmBatch() {
      if (!this.canConfirm || this.confirming) return
      try {
        await ElMessageBox.confirm('只确认你负责的、还没确认的行。别人的行不动。', '批量确认', {
          type: 'warning',
          confirmButtonText: '确认',
          cancelButtonText: '取消',
        })
      } catch {
        return
      }
      this.confirming = true
      try {
        const payload = this.weekStart ? { week_start: this.weekStart } : {}
        const result = await confirmLnpWeeklyBatch(payload)
        const count = result?.confirmed || 0
        ElMessage.success(count ? `已确认 ${count} 行` : '没有你负责的、还没确认的行')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '确认失败' } })
      } finally {
        this.confirming = false
      }
    },
    async confirmRow() {
      if (!this.canConfirm || !this.ownsRow(this.editingRow) || this.editingRow?.status === '已确认') return
      const rowId = this.editingRow.id
      try {
        const saved = await confirmLnpWeekly(rowId)
        if (this.editingRow?.id === rowId) {
          this.editingRow = { ...saved }
        }
        ElMessage.success('已确认，之后不能再改')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '确认失败' } })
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

.action-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}

.week-year,
.week-month {
  width: 96px;
}

.week-pick {
  width: 148px;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}

.confirm-progress {
  margin: 8px 0 0;
}

.boost-tag {
  margin-left: 6px;
  color: #6d28d9;
  font-weight: 600;
}

.type-mismatch {
  margin-left: 4px;
  color: var(--el-color-danger-dark-2);
  font-size: 12px;
}

:deep(.el-table__body tr.is-boost-row td.el-table__cell),
:deep(.el-table--striped .el-table__body tr.is-boost-row.el-table__row--striped td.el-table__cell) {
  background-color: #f4f0ff;
}

:deep(.el-table__body tr.is-boost-row:hover > td.el-table__cell),
:deep(.el-table__body tr.is-boost-row.hover-row > td.el-table__cell) {
  background-color: #ebe4ff;
}

.sample-tag {
  margin-left: 6px;
  color: var(--el-text-color-secondary);
}

.yield-row {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
}

.yield-lipid {
  width: 140px;
  flex: none;
}

.yield-notes {
  margin: 8px 0 0;
  padding-left: 18px;
}

.list-table-card :deep(.status-column-cell .cell) {
  display: flex;
  align-items: center;
  justify-content: center;
}

:deep(.is-sample-row) {
  --el-table-tr-bg-color: var(--el-fill-color-lighter);
}
</style>
