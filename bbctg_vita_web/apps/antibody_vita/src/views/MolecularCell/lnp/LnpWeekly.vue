<template>
  <div class="workbench-list-page lnp-page">
    <WorkbenchPageHeader
      title="每周需求推送"
      :subtitle="`当前周：${weekText}。周末默认显示下周。`"
      :total="weekStart ? total : undefined"
      :summary="weekStart && !total ? '暂无数据，以下为示例' : ''"
    >
      <template #extra>
        <details v-if="canEdit" class="page-subtitle">
          <summary>批量上传说明</summary>
          包封率、质控浓度、粒径要按要打的日期、项目编号、靶点、种属在这一周里对上一条才写。少一列、对不上或对上多行，整份不写。空单元格不覆盖。
        </details>
        <p v-if="progressText" class="confirm-progress" role="status">{{ progressText }}</p>
      </template>
      <ElButton :icon="Download" :disabled="loading" :loading="exporting" @click="exportSheet">
        {{ canEdit ? '导出' : '下载副本' }}
      </ElButton>
      <ElButton v-if="canConfirm" :disabled="!weekStart || loading" :loading="confirming" @click="confirmBatch">批量确认</ElButton>
      <ElButton @click="openYield">{{ canEdit ? '得率计算' : '查看公式' }}</ElButton>
      <ElButton :disabled="!weekStart || loading" @click="openReturn">{{ canEdit ? '回库' : '回库预览' }}</ElButton>
      <ElUpload
        v-if="canEdit"
        accept=".xlsx"
        :show-file-list="false"
        :disabled="importing || !weekStart"
        :http-request="uploadSheet"
      >
        <ElButton :icon="Upload" :loading="importing">批量上传</ElButton>
      </ElUpload>
      <ElButton v-if="canEdit" type="primary" :loading="generating" @click="generate">{{ generateLabel }}</ElButton>
    </WorkbenchPageHeader>

    <div class="filter-strip list-filter-controls">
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

    <WorkbenchTableCard
      :query="listQuery"
      :total="total"
      :page-sizes="[50, 100, 200]"
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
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
        <ElTableColumn label="mRNA类型" min-width="148">
          <template #default="{ row }">
            <div class="mrna-cell">
              <span>{{ showText(row.rna_kind) }}</span>
              <span v-if="row.type_mismatch" class="type-mismatch">不一致</span>
            </div>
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
        <ElTableColumn v-if="canManage || canReject" label="操作" :width="canManage && canReject ? 172 : 108" align="center" class-name="action-column-cell">
          <template #default="{ row }">
            <WorkbenchRowActionGroup v-if="row.id && !row.sample">
              <ElButton
                v-if="canReject"
                class="list-table-action-btn"
                type="warning"
                plain
                title="驳回为待确认，行不删"
                :disabled="rejectingId === row.id"
                @mousedown.stop
                @click.stop="rejectRow(row)"
              >驳回</ElButton>
              <ElButton
                v-if="canManage"
                class="list-table-action-btn"
                type="danger"
                plain
                :icon="Delete"
                title="删除这一行每周需求"
                :disabled="deletingId === row.id"
                @mousedown.stop
                @click.stop="deleteRow(row)"
              >删除</ElButton>
            </WorkbenchRowActionGroup>
          </template>
        </ElTableColumn>
      </ElTable>
    </WorkbenchTableCard>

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
      <template v-if="canConfirm" #actions>
        <ElButton
          class="list-table-action-btn"
          type="primary"
          plain
          :disabled="!ownsEditing || editingRow?.status === '已确认'"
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

    <ElDialog v-model="returnVisible" :title="canEdit ? '回库' : '回库预览'" width="1100px" append-to-body>
      <p class="page-subtitle">这一周已确认的行。退回量是下单反推的单次 mRNA 减去这一周的 mRNA 量，大于 0 才列出。<template v-if="canEdit">点确认才从出库总量里减，库存位置不动。</template></p>
      <ul v-if="returnNotes.length" class="yield-notes">
        <li v-for="(item, index) in returnNotes" :key="index">{{ noteText(item) }}</li>
      </ul>
      <ElTable
        v-loading="returnLoading"
        :data="returnRows"
        size="large"
        border
        class="list-data-table return-table"
        empty-text="这一周没有要退的"
        max-height="420"
      >
        <ElTableColumn label="要打的日期" width="120" fixed="left">
          <template #default="{ row }">{{ showText(row.dose_date) }}</template>
        </ElTableColumn>
        <ElTableColumn prop="project_code" label="项目编号" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="library_no" label="库编号" width="110" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.library_no) }}</template>
        </ElTableColumn>
        <ElTableColumn prop="target_name" label="靶点名称" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="species" label="种属" width="80" />
        <ElTableColumn prop="segment" label="区段" width="100" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.segment) }}</template>
        </ElTableColumn>
        <ElTableColumn prop="batch_no" label="批号" width="100" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.batch_no) }}</template>
        </ElTableColumn>
        <ElTableColumn prop="location_text" label="库存位置" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.location_text) }}</template>
        </ElTableColumn>
        <ElTableColumn label="下单量" width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.order_qty) }}</template>
        </ElTableColumn>
        <ElTableColumn label="入库浓度" width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.conc) }}</template>
        </ElTableColumn>
        <ElTableColumn label="单管体积" width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.tube_volume) }}</template>
        </ElTableColumn>
        <ElTableColumn label="管数" width="70" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.tube_count) }}</template>
        </ElTableColumn>
        <ElTableColumn label="入库总量" width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.inbound_total) }}</template>
        </ElTableColumn>
        <ElTableColumn label="出库总量" width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.outbound_total) }}</template>
        </ElTableColumn>
        <ElTableColumn label="库存总量" width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ showText(row.stock_total) }}</template>
        </ElTableColumn>
        <ElTableColumn label="库存预警" width="100">
          <template #default="{ row }">
            <span v-if="row.stock_alert == null">—</span>
            <span v-else>{{ row.stock_alert ? '预警' : '正常' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="退回量" width="100" fixed="right">
          <template #default="{ row }">{{ showText(row.return_amount) }}</template>
        </ElTableColumn>
        <ElTableColumn :label="canEdit ? '确认' : '状态'" width="108" align="center" fixed="right">
          <template #default="{ row }">
            <ElButton
              v-if="canEdit"
              class="list-table-action-btn"
              type="primary"
              plain
              :disabled="!!row.returned || returningId === row.weekly_id"
              @click="confirmReturnRow(row)"
            >{{ row.returned ? '已回库' : '确认' }}</ElButton>
            <span v-else>{{ row.returned ? '已回库' : '未回库' }}</span>
          </template>
        </ElTableColumn>
      </ElTable>
      <template v-if="canEdit" #footer>
        <ElButton
          type="primary"
          :loading="returnBatching"
          :disabled="!pendingReturnRows.length"
          @click="confirmReturnBatch"
        >批量确认</ElButton>
      </template>
    </ElDialog>

    <ElDialog v-model="yieldVisible" :title="canEdit ? '得率计算' : '查看公式'" width="640px" append-to-body>
      <p class="page-subtitle">这一周的 mRNA 量按单次免疫量和脂质反推，不用公式覆盖。<template v-if="canEdit">算完可以一键出库。</template></p>
      <div v-for="item in yieldRows" :key="item.lipid" class="yield-row">
        <span class="yield-lipid">{{ item.lipid }}</span>
        <ElInput v-if="canEdit" v-model="item.formula" placeholder="例如 mRNA*0.05" clearable @input="yieldReady = false" />
        <span v-else>{{ showText(item.formula) }}</span>
        <span v-if="!item.in_week" class="sample-tag">这周没有</span>
      </div>
      <p v-if="!yieldRows.length" class="page-subtitle">这一周还没有脂质，也没有存过公式。</p>
      <ul v-if="yieldNotes.length" class="yield-notes">
        <li v-for="(item, index) in yieldNotes" :key="index">{{ noteText(item) }}</li>
      </ul>
      <template v-if="canEdit" #footer>
        <ElButton :loading="yieldCalculating" @click="runYield">计算</ElButton>
        <ElButton type="primary" :disabled="!yieldReady" :loading="yieldCheckingOut" @click="runCheckout">一键出库</ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<script>
import { Delete, Download, Upload } from '@element-plus/icons-vue'
import {
  ElButton,
  ElCheckbox,
  ElDialog,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElUpload,
} from 'element-plus'
import { useUserStore } from '@vben/stores'

import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { listPageMixin } from '#/utils/listPage'
import { notifyApiError } from '#/api/errors'
import {
  calculateLnpYield,
  checkoutLnpYield,
  confirmLnpWeekly,
  confirmLnpWeeklyReturn,
  confirmLnpWeeklyReturnBatch,
  confirmLnpWeeklyBatch,
  deleteLnpWeekly,
  exportLnpWeekly,
  fetchLnpWeekly,
  fetchLnpWeeklyReturns,
  fetchLnpYieldFormulas,
  generateLnpWeekly,
  importLnpWeeklyQc,
  rejectLnpWeekly,
  LNP_WEEKLY_CONFIRM,
  LNP_WEEKLY_EDIT,
  LNP_WEEKLY_PAGE,
} from '#/api/molecularLnpWeekly'
import { WorkbenchDrawer, WorkbenchStatusEditor } from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { downloadListExcel } from '#/utils/downloadExcel'
import { canHold, canManageModule } from '#/utils/molecularManage'
import { isoDate, mondayOf, weekRangeLabel } from '#/utils/calendarWeek'
import { showPrepVolume } from './prepVolumeText.js'

function defaultWeekMonday(day) {
  const monday = mondayOf(day)
  const dow = new Date(day.getFullYear(), day.getMonth(), day.getDate()).getDay()
  if (dow === 0 || dow === 6) monday.setDate(monday.getDate() + 7)
  return monday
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
    const key = isoDate(cursor)
    weeks.push({ start: key, label: weekRangeLabel(key) })
  }
  return weeks
}

export default {
  name: 'LnpWeekly',
  mixins: [listPageMixin],
  components: {
    ElButton,
    ElCheckbox,
    ElDialog,
    ElInput,
    ElOption,
    WorkbenchPageHeader,
    WorkbenchRowActionGroup,
    WorkbenchTableCard,
    ElSelect,
    ElTable,
    ElTableColumn,
    ElUpload,
    WorkbenchDrawer,
    WorkbenchStatusEditor,
  },
  setup() {
    return { Delete, Download, Upload }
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
      weekStart: '',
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
      returnVisible: false,
      returnLoading: false,
      returnBatching: false,
      returningId: null,
      returnRows: [],
      returnNotes: [],
    }
  },
  computed: {
    userInfo() {
      return useUserStore().userInfo || {}
    },
    viewerName() {
      return String(this.userInfo.realName || this.userInfo.display_name || this.userInfo.displayName || '').trim()
    },
    canEdit() {
      const info = this.userInfo
      return hasAccessCode(info, LNP_WEEKLY_PAGE) && (hasAccessCode(info, LNP_WEEKLY_EDIT) || canManageModule(info, 'molecular.lnp.manage'))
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
      return weekRangeLabel(this.weekStart) || (this.loading ? '加载中…' : '未加载')
    },
    pendingReturnRows() {
      return this.returnRows.filter((row) => !row.returned)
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
      if (this.list.length || !this.weekStart) return this.list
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
    getList() {
      return this.loadListPage(fetchLnpWeekly, '加载每周需求失败')
    },
    onPageLoaded(data) {
      this.weekStart = data?.week_start || ''
      this.progress = data?.progress || null
      this.checkedIds = this.list.filter((row) => this.canExportRow(row)).map((row) => row.id)
      if (!this.editingRow) return
      if (this.editingRow.sample && !this.list.length) return
      const fresh = this.list.find((item) => item.id === this.editingRow.id)
      this.editingRow = fresh ? { ...fresh } : null
      if (!fresh) this.drawerVisible = false
    },
    openDrawer(row, _column, event) {
      const selection = event?.view?.getSelection()
      if (selection && !selection.isCollapsed && selection.containsNode(event.target, true)) return
      this.editingRow = { ...row }
      this.drawerVisible = true
    },
    shiftEditor(step) {
      const next = this.list[this.editorIndex + step]
      if (next) this.editingRow = { ...next }
    },
    onYearChange() {
      if (!this.year) this.month = null
      this.onMonthChange()
    },
    onMonthChange() {
      this.pickedWeek = ''
      this.onWeekChange()
    },
    onWeekChange() {
      this.weekStart = ''
      this.list = []
      this.total = 0
      this.progress = null
      this.checkedIds = []
      this.drawerVisible = false
      this.editingRow = null
      this.handleFilter()
    },
    async exportSheet() {
      if (this.exporting || this.loading) return
      const ids = this.exportableRows.filter((row) => this.checkedIds.includes(row.id)).map((row) => row.id)
      if (!ids.length) {
        ElMessage.warning('先勾选已确认、还没导出的行')
        return
      }
      const copyOnly = !this.canEdit
      const week = this.weekStart
      this.exporting = true
      try {
        if (!copyOnly) {
          try {
            await ElMessageBox.confirm(`导出后，这 ${ids.length} 行会标为「已导出」，其他人也能看到此状态。`, '确认导出', {
              confirmButtonText: '导出',
              cancelButtonText: '取消',
            })
          } catch {
            return
          }
          if (week !== this.weekStart || !this.canEdit) return
        }
        const payload = { ids, copy_only: copyOnly }
        if (week) payload.week_start = week
        const name = handoverFileName()
        await downloadListExcel(() => exportLnpWeekly(payload), copyOnly ? name.replace('.xlsx', '-副本.xlsx') : name)
        if (!copyOnly) this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '导出失败' } })
      } finally {
        this.exporting = false
      }
    },
    async uploadSheet(options) {
      if (!this.canEdit) return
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
      if (!this.canEdit) return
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
      if (!this.canEdit || !this.weekStart || this.yieldCalculating) return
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
      if (!this.canEdit || !this.weekStart || !this.yieldReady || this.yieldCheckingOut) return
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
    returnNoteList(data, extra = []) {
      const missing = data?.notes || []
      const unmatched = (data?.items || [])
        .filter((row) => row?.reason && !row.returned)
        .map((row) => ({
          project_code: row.project_code,
          target_name: row.target_name,
          dose_date: row.dose_date,
          reason: row.reason,
        }))
      const seen = new Set()
      return [...missing, ...unmatched, ...extra].filter((item) => {
        const text = this.noteText(item)
        if (!text || seen.has(text)) return false
        seen.add(text)
        return true
      })
    },
    async openReturn() {
      if (!this.weekStart) {
        ElMessage.warning('先等这周的清单加载完')
        return
      }
      this.returnVisible = true
      await this.loadReturns()
    },
    async loadReturns() {
      if (!this.weekStart) return
      this.returnLoading = true
      try {
        const data = await fetchLnpWeeklyReturns({ week_start: this.weekStart })
        this.returnRows = data?.items || []
        this.returnNotes = this.returnNoteList(data)
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载回库清单失败' } })
      } finally {
        this.returnLoading = false
      }
    },
    async confirmReturnRow(row) {
      if (!this.canEdit || !row?.weekly_id || row.returned || this.returningId) return
      this.returningId = row.weekly_id
      try {
        const result = await confirmLnpWeeklyReturn(row.weekly_id)
        if (result?.already) ElMessage.success('已经回库过')
        else if (result?.ok) ElMessage.success('已回库')
        else ElMessage.warning(this.noteText(result?.note) || '这一行没有回库')
        const data = await fetchLnpWeeklyReturns({ week_start: this.weekStart })
        this.returnRows = data?.items || []
        const extra = result?.note && !result?.ok ? [result.note] : []
        this.returnNotes = this.returnNoteList(data, extra)
      } catch (error) {
        notifyApiError(error, { messages: { default: '回库失败' } })
      } finally {
        this.returningId = null
      }
    },
    async confirmReturnBatch() {
      if (!this.canEdit || !this.weekStart || this.returnBatching || !this.pendingReturnRows.length) return
      try {
        await ElMessageBox.confirm(
          '把这一周还没回库、退回量大于 0 的都减出库总量。对不上或减不掉的会跳过。',
          '批量回库',
          { type: 'warning', confirmButtonText: '确认', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      if (!this.canEdit) return
      this.returnBatching = true
      try {
        const result = await confirmLnpWeeklyReturnBatch({ week_start: this.weekStart })
        this.returnRows = result?.items || []
        this.returnNotes = this.returnNoteList(
          { notes: result?.missing || [], items: result?.items || [] },
          result?.notes || [],
        )
        const count = Number(result?.confirmed || 0)
        ElMessage.success(count ? `回库 ${count} 行` : '没有回库成功的行')
      } catch (error) {
        notifyApiError(error, { messages: { default: '回库失败' } })
      } finally {
        this.returnBatching = false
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
      if (!this.canConfirm || this.confirming || !this.weekStart || this.loading) return
      const week = this.weekStart
      try {
        await ElMessageBox.confirm('只确认你负责的、还没确认的行。别人的行不动。', '批量确认', {
          type: 'warning',
          confirmButtonText: '确认',
          cancelButtonText: '取消',
        })
      } catch {
        return
      }
      if (week !== this.weekStart) return
      this.confirming = true
      try {
        const result = await confirmLnpWeeklyBatch({ week_start: week })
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
summary {
  cursor: pointer;
  color: var(--el-color-primary);
}

.week-year,
.week-month {
  width: min(96px, 100%);
}

.week-pick {
  width: min(148px, 100%);
}

.confirm-progress {
  margin: 8px 0 0;
}

.boost-tag {
  margin-left: 6px;
  color: #6d28d9;
  font-weight: 600;
}

.mrna-cell {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  overflow-wrap: anywhere;
  word-break: normal;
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

:deep(.is-sample-row) {
  --el-table-tr-bg-color: var(--el-fill-color-lighter);
}
</style>
