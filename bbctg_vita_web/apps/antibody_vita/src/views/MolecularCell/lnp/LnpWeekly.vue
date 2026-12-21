<template>
  <div class="workbench-list-page lnp-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <WorkbenchPageHeader
      title="每周需求推送"
      :subtitle="`当前周：${weekText}。周末默认显示下周。`"
      :total="weekStart ? total : undefined"
      :summary="weekStart && !total && !filtered ? '暂无数据' : ''"
    >
      <template #extra>
        <p v-if="progressText" class="confirm-progress" role="status">{{ progressText }}</p>
      </template>
      <ElButton v-if="canManage" @click="openYield">得率计算</ElButton>
      <ElButton v-if="canManage" :disabled="!weekStart || loading" @click="openReturn">回库</ElButton>
      <ElButton
        v-if="canManage"
        type="primary"
        :disabled="!weekStart || loading || !checkedIds.length"
        :loading="listCheckingOut"
        title="只出勾选中的已确认行，按整管出够单次 mRNA 量"
        @click="runListCheckout"
      >一键出库</ElButton>
      <ElUpload
        v-if="canManage"
        accept=".xlsx"
        :show-file-list="false"
        :disabled="importing || !weekStart"
        :http-request="uploadSheet"
      >
        <ElButton :icon="Upload" :loading="importing" title="按要打的日期、项目编号、靶点、种属匹配本周记录回填包封率、质控浓度、粒径；空单元格不覆盖">批量上传</ElButton>
      </ElUpload>
      <span v-if="canManage" class="ops-inline-hint">批量上传按「日期 + 项目编号 + 靶点 + 种属」唯一匹配回填质控，空单元格不覆盖</span>
      <ElButton :icon="Download" :disabled="!weekStart || loading || !checkedIds.length" :loading="exporting" @click="exportSheet()">
        {{ canEdit ? '导出' : '下载副本' }}
      </ElButton>
      <ElButton
        v-if="canConfirm"
        title="确认你负责的待确认行，与清单勾选无关"
        :disabled="!weekStart || loading || previewVisible || Boolean(confirmingId)"
        :loading="confirming"
        @click="confirmBatch"
      >批量确认</ElButton>
      <ElButton v-if="canEdit" type="primary" :loading="generating" @click="generate">{{ generateLabel }}</ElButton>
    </WorkbenchPageHeader>

    <WorkbenchKeywordFilter
      v-model="listQuery.keyword"
      v-bind="quickFilterBind"
      placeholder="项目编号 / 关键词"
      title="搜索项目编号、靶点、种属、负责人、mRNA类型"
      @search="handleFilter"
      @reset="resetFilters"
    >
      <template #conditions>
        <ElSelect v-model="year" class="week-year" clearable placeholder="年份" title="清空回到默认周" @change="onMonthChange">
          <ElOption v-for="item in yearOptions" :key="item" :label="String(item)" :value="item" />
        </ElSelect>
        <ElSelect v-model="month" class="week-month" clearable placeholder="月份" title="清空回到默认周" @change="onMonthChange">
          <ElOption v-for="item in 12" :key="item" :label="`${item}月`" :value="item" />
        </ElSelect>
        <ElSelect
          v-model="pickedWeek"
          class="week-pick"
          placeholder="周"
          title="所选月份里的自然周。含当前默认周时用默认周，否则用该月第一个周一"
          :disabled="!year || !month"
          @change="onWeekChange"
        >
          <ElOption v-for="item in weekOptions" :key="item.start" :label="item.label" :value="item.start" />
        </ElSelect>
        <ElSelect v-model="listQuery.export_status" class="week-export" clearable placeholder="导出状态" @change="handleFilter">
          <ElOption label="未导出" value="未导出" />
          <ElOption label="已导出" value="已导出" />
        </ElSelect>
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
      </template>
    </WorkbenchKeywordFilter>

    <WorkbenchTableCard
      :query="listQuery"
      :total="total"
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <p class="list-scope-hint">勾选针对本页已确认的行，导出和一键出库都只处理勾中的行。导过一次还能再导。批量确认按你负责的待确认行，与这些勾选无关。</p>
      <div ref="listTableBody" class="list-table-body" @mousedown.capture="rememberRowPress">
      <ElTable
        v-loading="loading"
        :height="listTableHeight"
        :data="list"
        size="large"
        border
        stripe
        highlight-current-row
        class="list-data-table"
        :empty-text="filtered ? '本周没有符合条件的已确认记录' : '这周还没有 LNP 需求'"
        :row-class-name="rowClassName"
        :header-cell-class-name="headerCellClassName"
        @header-click="onTableHeaderClick"
        @row-click="openDrawer"
      >
        <ElTableColumn :width="exportColumnWidth" align="center" label="导出">
          <template #header>
            <ElCheckbox
              :model-value="allExportableChecked"
              :indeterminate="exportableIndeterminate"
              :disabled="loading || exporting || !exportableRows.length"
              aria-label="全选本页已确认行"
              @change="toggleExportAll"
              @mousedown.stop
              @click.stop
            />
          </template>
          <template #default="{ row }">
            <span v-if="canExportRow(row)" class="exported-cell" @mousedown.stop @click.stop>
              <ElCheckbox
                :model-value="checkedIds.includes(row.id)"
                :disabled="loading || exporting"
                @change="(checked) => toggleExportRow(row, checked)"
                @mousedown.stop
                @click.stop
              />
              <template v-if="row.exported_on">
                <span :title="`首次导出：${row.exported_on}`">已导出</span>
                <ElButton
                  v-if="canView"
                  link
                  type="primary"
                  title="下载当前数据副本，不改变首次导出日期"
                  :disabled="loading || exporting"
                  @mousedown.stop
                  @click.stop="exportSheet(row)"
                >下载副本</ElButton>
              </template>
            </span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="order_kind" label="类型" width="88" align="center" show-overflow-tooltip />
        <ElTableColumn column-key="dose_date" label="要打的日期" width="160" align="center">
          <template #header><WorkbenchHeaderLabel label="要打的日期" v-bind="headerMenuStates.dose_date" /></template>
          <template #default="{ row }">
            <div class="dose-date-cell">
              <span class="dose-date-text">{{ showText(row.dose_date) }}</span>
              <span v-if="row.boost_label" class="boost-tag">冲击</span>
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="project_code" prop="project_code" label="项目编号" min-width="124" align="center" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="项目编号" v-bind="headerMenuStates.project_code" /></template>
        </ElTableColumn>
        <ElTableColumn column-key="target_name" prop="target_name" label="靶点" min-width="132" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="靶点" v-bind="headerMenuStates.target_name" /></template>
        </ElTableColumn>
        <ElTableColumn column-key="species" prop="species" label="种属" min-width="92" align="center" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="种属" v-bind="headerMenuStates.species" /></template>
        </ElTableColumn>
        <ElTableColumn prop="single_amount" label="单次免疫量" width="112" align="right" class-name="num-col-cell" show-overflow-tooltip />
        <ElTableColumn prop="immune_times" label="免疫次数" width="88" align="right" class-name="num-col-cell" show-overflow-tooltip />
        <ElTableColumn prop="lipid" label="脂质" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="other_component" label="其它添加组分" min-width="130" show-overflow-tooltip />
        <ElTableColumn prop="segment_choice" label="区段选择" min-width="120" show-overflow-tooltip />
        <ElTableColumn label="mRNA类型" min-width="156">
          <template #default="{ row }">
            <div class="mrna-cell" :title="showText(row.rna_kind)">
              <span class="mrna-kind-text">{{ showText(row.rna_kind) }}</span>
              <span v-if="row.type_mismatch" class="type-mismatch">不一致</span>
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="cage_position" label="笼位" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="stock_location" label="库存位置" min-width="140" show-overflow-tooltip />
        <ElTableColumn column-key="owner_name" label="项目负责人" min-width="132" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="项目负责人" v-bind="headerMenuStates.owner_name" /></template>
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
        <ElTableColumn label="备注" min-width="180" align="left">
          <template #default="{ row }">
            <OrderListCell
              v-if="row.id && !row.sample"
              :model-value="String(row.remark ?? '')"
              label="备注"
              multiline
              detail="auto"
              :editable="canEditRemark"
              :maxlength="1000"
              :detail-context="row.project_code || ''"
              :detail-session="detailSession"
              :save-detail="(value) => saveWeeklyRemark(row, value)"
              @update:model-value="row.remark = $event"
              @commit="saveWeeklyRemark(row)"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="canManage || canReject" label="操作" fixed="right" :width="canManage && canReject ? 172 : 108" align="center" class-name="action-column-cell">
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
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />

    <WorkbenchDrawer
      :model-value="drawerVisible"
      compact-detail
      size="min(640px, 100vw)"
      label-width="108px"
      title-mark
      :title="editingRow?.project_code || '每周需求详情'"
      :meta="[editingRow?.status, editingRow?.confirmed_by].filter(Boolean).join(' · ')"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrev"
      :has-next="hasNext"
      @update:model-value="setDrawerVisible"
      @shift="shiftEditor"
    >
      <template v-if="canConfirm && ownsEditing && editingRow?.status !== '已确认'" #actions>
        <ElButton
          class="list-table-action-btn"
          type="primary"
          plain
          :loading="confirmingId === editingRow.id"
          :disabled="Boolean(confirmingId) || confirming"
          @click="confirmRow"
        >
          确认
        </ElButton>
      </template>
      <template #field="{ field }">
        <span class="drawer-readonly">
          {{ display(field.key) }}
          <span v-if="field.key === 'rna_kind' && editingRow?.type_mismatch" class="type-mismatch">不一致</span>
        </span>
      </template>
    </WorkbenchDrawer>

    <ElDialog
      v-if="canConfirm && previewVisible"
      :model-value="previewVisible"
      title="批量确认预览"
      class="lnp-weekly-dialog"
      width="min(680px, calc(100vw - 24px))"
      top="5vh"
      append-to-body
      :close-on-click-modal="!confirming"
      :close-on-press-escape="!confirming"
      :show-close="!confirming"
      @update:model-value="closePreview"
    >
      <p class="page-subtitle">
        {{ weekStart }} 起这一周，仅确认你负责的下列待确认行。与已确认清单的筛选、导出勾选无关。
      </p>
      <ElTable
        v-loading="previewLoading"
        :data="previewRows"
        border
        class="list-data-table"
        :empty-text="previewLoading ? '正在加载…' : '这周没有你负责的待确认行'"
        max-height="48vh"
      >
        <ElTableColumn prop="id" label="记录 ID" width="90" />
        <ElTableColumn prop="dose_date" label="要打的日期" width="124" />
        <ElTableColumn prop="project_code" label="项目编号" min-width="120" />
        <ElTableColumn prop="target_name" label="靶点" min-width="120" />
        <ElTableColumn prop="species" label="种属" min-width="84" />
      </ElTable>
      <template #footer>
        <ElButton :disabled="confirming" @click="closePreview">取消</ElButton>
        <ElButton type="primary" :disabled="!canSubmitPreview" :loading="confirming" @click="submitPreview">
          确认以上 {{ previewRows.length }} 行
        </ElButton>
      </template>
    </ElDialog>

    <ElDialog v-if="canManage" :model-value="returnVisible" title="回库" class="lnp-weekly-dialog" width="min(1100px, calc(100vw - 24px))" top="5vh" append-to-body @update:model-value="setReturnVisible">
      <p class="page-subtitle">这一周已确认的行。退回量是这一次出库总量减去需求量，大于 0 才列出。点确认才从出库总量里减，库存位置不动。</p>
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
        <ElTableColumn label="确认" width="108" align="center" fixed="right">
          <template #default="{ row }">
            <ElButton
              class="list-table-action-btn"
              type="primary"
              plain
              :disabled="!!row.returned || returningId === row.weekly_id"
              @click="confirmReturnRow(row)"
            >{{ row.returned ? '已回库' : '确认' }}</ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
      <template #footer>
        <ElButton
          type="primary"
          :loading="returnBatching"
          :disabled="!pendingReturnRows.length"
          :title="pendingReturnRows.length ? `确认这 ${pendingReturnRows.length} 行` : '这一周没有待回库的行'"
          @click="confirmReturnBatch"
        >批量确认</ElButton>
      </template>
    </ElDialog>

    <ElDialog
      v-if="canManage"
      :model-value="yieldVisible"
      title="得率计算"
      class="lnp-weekly-dialog"
      width="min(640px, calc(100vw - 24px))"
      top="5vh"
      append-to-body
      :close-on-click-modal="!yieldCalculating && !yieldCheckingOut"
      :close-on-press-escape="!yieldCalculating && !yieldCheckingOut"
      :show-close="!yieldCalculating && !yieldCheckingOut"
      @update:model-value="setYieldVisible"
    >
      <p class="page-subtitle">这一周的 mRNA 量按单次免疫量和脂质反推，不用公式覆盖。一键出库按这一周已确认的行申请，不看清单勾选，也不用先点计算。</p>
      <div v-for="item in yieldRows" :key="item.lipid" class="yield-row">
        <span class="yield-lipid">{{ item.lipid }}</span>
        <ElInput v-model="item.formula" placeholder="例如 mRNA*0.05" clearable @input="yieldReady = false" />
        <span v-if="!item.in_week" class="sample-tag">这周没有</span>
      </div>
      <p v-if="yieldLoading" class="page-subtitle" role="status">正在加载公式…</p>
      <p v-else-if="!yieldRows.length" class="page-subtitle">这一周还没有脂质，也没有存过公式。</p>
      <ul v-if="yieldNotes.length" class="yield-notes">
        <li v-for="(item, index) in yieldNotes" :key="index">{{ noteText(item) }}</li>
      </ul>
      <template #footer>
        <ElButton :loading="yieldCalculating" :disabled="yieldLoading" @click="runYield">计算</ElButton>
        <ElButton type="primary" :disabled="yieldCalculating || yieldLoading" :loading="yieldCheckingOut" @click="runCheckout">一键出库</ElButton>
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

import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { notifyApiError } from '#/api/errors'
import {
  calculateLnpYield,
  checkoutLnpYield,
  checkoutLnpWeeklySelected,
  confirmLnpWeekly,
  confirmLnpWeeklyReturn,
  confirmLnpWeeklyReturnBatch,
  confirmLnpWeeklyBatch,
  deleteLnpWeekly,
  exportLnpWeekly,
  fetchLnpWeekly,
  fetchLnpWeeklyConfirmPreview,
  fetchLnpWeeklyReturns,
  fetchLnpYieldFormulas,
  generateLnpWeekly,
  importLnpWeeklyQc,
  rejectLnpWeekly,
  saveLnpWeeklyRemark,
  LNP_WEEKLY_CONFIRM,
  LNP_WEEKLY_EDIT,
  LNP_WEEKLY_PAGE,
} from '#/api/molecularLnpWeekly'
import {
  WorkbenchDrawer, WorkbenchHeaderFilterChip, WorkbenchHeaderLabel, WorkbenchHeaderMenu,
  WorkbenchStatusEditor, useDrawerRouteGuard, workbenchHeaderMenuMixin, workbenchRowClickMixin,
} from '#/components/workbench'
import OrderListCell, { useOrderListDetailSession } from '../OrderListCell.vue'
import { orderListHeaders } from '../orderListHeaders'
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

const HEADER_COLUMNS = {
  dose_date: { label: '要打的日期', type: 'date' },
  project_code: { label: '项目编号', type: 'text', values: 'recent' },
  target_name: { label: '靶点', type: 'text', values: 'recent' },
  species: { label: '种属', type: 'text' },
  owner_name: { label: '项目负责人', type: 'text', top: { query: 'owner_name', viaHeader: true } },
}
const WEEKLY_REJECT_JOBS = new Set(['BJ1404', 'BJ2300', 'BJ1308'])

function handoverFileName(copyOnly) {
  const day = new Date(Date.now() + 8 * 60 * 60 * 1000).toISOString().slice(0, 10).replace(/-/g, '')
  return `${day}LNP-mRNA交接单${copyOnly ? '-当前数据副本' : ''}.xlsx`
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
  listFilterKey: 'lnpWeekly',
  mixins: [listTableLockMixin, listPageMixin, workbenchRowClickMixin, workbenchHeaderMenuMixin, orderListHeaders('lnp-weekly', HEADER_COLUMNS)],
  components: {
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
    ElButton,
    ElCheckbox,
    ElDialog,
    ElInput,
    ElOption,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchRowActionGroup,
    WorkbenchTableCard,
    ElSelect,
    ElTable,
    ElTableColumn,
    ElUpload,
    WorkbenchDrawer,
    WorkbenchStatusEditor,
    OrderListCell,
  },
  setup() {
    useDrawerRouteGuard()
    const detailSession = useOrderListDetailSession()
    return { Delete, Download, Upload, detailSession }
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
      confirmingId: null,
      preview: null,
      previewLoading: false,
      deletingId: null,
      rejectingId: null,
      importing: false,
      list: [],
      checkedIds: [],
      uncheckedIds: new Set(),
      progress: null,
      total: 0,
      weekStart: '',
      year: mondayYear,
      month: monday.getMonth() + 1,
      pickedWeek: isoDate(monday),
      yearChoices,
      listQuery: { page: 1, limit: 100, keyword: '', export_status: '' },
      drawerVisible: false,
      editingRow: null,
      drawerSeq: 0,
      yieldVisible: false,
      yieldSeq: 0,
      yieldLoading: false,
      yieldBaseline: new Map(),
      yieldCalculating: false,
      yieldCheckingOut: false,
      yieldReady: false,
      listCheckingOut: false,
      yieldRows: [],
      yieldNotes: [],
      returnVisible: false,
      returnSeq: 0,
      returnLoading: false,
      returnBatching: false,
      returningId: null,
      returnRows: [],
      returnNotes: [],
      remarkBaseline: new Map(),
    }
  },
  computed: {
    userInfo() {
      return useUserStore().userInfo || {}
    },
    viewerName() {
      return String(this.userInfo.realName || this.userInfo.display_name || this.userInfo.displayName || '').trim()
    },
    canView() {
      return hasAccessCode(this.userInfo, LNP_WEEKLY_PAGE)
    },
    canEdit() {
      const info = this.userInfo
      return this.canView && (hasAccessCode(info, LNP_WEEKLY_EDIT) || canManageModule(info, 'molecular.lnp.manage'))
    },
    canConfirm() {
      return hasAccessCode(this.userInfo, LNP_WEEKLY_CONFIRM)
    },
    previewVisible() {
      return Boolean(this.preview)
    },
    previewRows() {
      return this.preview?.items || []
    },
    canSubmitPreview() {
      return Boolean(this.canConfirm && this.weekStart && this.preview?.week_start === this.weekStart
        && this.preview.preview_token && this.previewRows.length && !this.previewLoading && !this.confirming && !this.loading)
    },
    canManage() {
      // 删除，以及页头得率计算、回库、批量上传。超管不算；总管理工号 BJ1404 算。
      return canHold(this.userInfo, 'molecular.lnp.manage', 'molecular.lnp_weekly.manage')
    },
    canRunHeaderOps() {
      return this.canEdit || this.canManage
    },
    canEditRemark() {
      return canManageModule(this.userInfo, 'molecular.lnp.manage')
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
    filtered() {
      return Boolean(this.hasListConditions || this.listQuery.export_status)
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
    exportColumnWidth() {
      return this.list.some((row) => row?.exported_on) ? 184 : 68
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
        return `${name} ${pending}/${confirmed + pending}待确认`
      }).filter(Boolean)
      const blank = Number(progress.blank_owner) || 0
      if (blank) parts.push(`未填负责人 ${blank}条`)
      return parts.join('。')
    },
    editorSections() {
      return [
        {
          title: '当周信息',
          fields: [
            { key: 'order_kind', label: '类型' },
            { key: 'week_start', label: '当周周一' },
            { key: 'dose_date', label: '计划日期' },
            { key: 'target_name', label: '靶点' },
            { key: 'species', label: '种属' },
            { key: 'owner_name', label: '项目负责人' },
            ...(this.editingRow?.gap_note ? [{ key: 'gap_note', label: '说明', wide: true }] : []),
          ],
        },
        {
          title: '需求明细',
          fields: [
            { key: 'antigen_name', label: '抗原', wide: true },
            { key: 'single_amount', label: '单次免疫量' },
            { key: 'immune_times', label: '免疫次数' },
            { key: 'lipid', label: '脂质' },
            { key: 'segment_choice', label: '区段选择' },
            { key: 'rna_kind', label: 'mRNA类型' },
            { key: 'other_component', label: '其它添加组分', wide: true },
            { key: 'cage_position', label: '笼位', wide: true },
            { key: 'stock_location', label: '库存位置', wide: true },
            { key: 'lnp_prep_volume', label: 'LNP定容体积', wide: true },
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
    async saveWeeklyRemark(row, value) {
      if (!this.canEditRemark || !row?.id) return false
      const next = value !== undefined ? value : (row.remark ?? '')
      const expected = this.remarkBaseline.get(row.id) ?? ''
      if (String(next ?? '') === String(expected ?? '')) return true
      try {
        const saved = await saveLnpWeeklyRemark({ id: row.id, remark: next === '' ? null : next })
        const remark = saved?.remark ?? null
        row.remark = remark
        this.remarkBaseline.set(row.id, remark ?? '')
        if (this.editingRow?.id === row.id) this.editingRow.remark = remark
        return true
      } catch (error) {
        row.remark = this.remarkBaseline.get(row.id) || null
        notifyApiError(error, { messages: { default: '保存备注失败' } })
        return false
      }
    },
    prepareRouteLeave() {
      if (this.detailSession && !this.detailSession.canLeave()) return false
      if (this.confirming || this.confirmingId || this.returnBatching || this.returningId
        || this.yieldCalculating || this.yieldCheckingOut || this.importing || this.generating
        || this.deletingId || this.rejectingId || this.exporting) {
        ElMessage.warning('操作正在处理，请完成后再切页')
        return false
      }
      if (this.canEdit && this.yieldVisible && this.yieldRows.some(({ lipid, formula }) => formula !== this.yieldBaseline.get(lipid))) {
        ElMessage.warning('公式尚未保存，请先保存或关闭弹窗')
        return false
      }
      return true
    },
    finishRouteLeave() {
      this.setDrawerVisible(false)
      this.closePreview()
      this.setReturnVisible(false)
      this.setYieldVisible(false)
    },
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
      return Boolean(row?.id && !row.sample && row.status === '已确认')
    },
    toggleExportRow(row, checked) {
      if (!this.canExportRow(row)) return
      if (checked) this.uncheckedIds.delete(row.id)
      else this.uncheckedIds.add(row.id)
      this.syncCheckedIds()
    },
    toggleExportAll(checked) {
      for (const row of this.exportableRows) {
        if (checked) this.uncheckedIds.delete(row.id)
        else this.uncheckedIds.add(row.id)
      }
      this.syncCheckedIds()
    },
    syncCheckedIds() {
      this.checkedIds = this.exportableRows.filter((row) => !this.uncheckedIds.has(row.id)).map((row) => row.id)
    },
    statusTone(status) {
      if (status === '已确认') return 'success'
      if (status === '未确认' || status === '待确认') return 'warning'
      return 'info'
    },
    noteText(item) {
      return [item?.project_code, item?.target_name, item?.dose_date, item?.reason].filter((part) => part != null && part !== '').join(' ')
    },
    buildQuery() {
      const payload = this.buildHeaderQuery()
      if (this.pickedWeek || this.weekStart) payload.week_start = this.pickedWeek || this.weekStart
      return payload
    },
    resetFilters() {
      this.clearHeaderFilters()
      delete this.listQuery.sort_field
      delete this.listQuery.sort_dir
      this.listQuery.keyword = ''
      this.listQuery.export_status = ''
      this.listQuery.owner_name = ''
      this.handleFilter()
    },
    rowClassName({ row }) {
      if (row?.boost_label) return 'is-boost-row'
      return ''
    },
    async getList() {
      const request = this.loadListPage(fetchLnpWeekly, '加载每周需求失败')
      const isLatest = this.listRequest.peek()
      if (!await request && isLatest()) this.clearWeek()
    },
    onPageLoaded(data) {
      this.weekStart = data?.week_start || ''
      this.listQuery.page = data?.page || this.listQuery.page
      this.progress = data?.progress || null
      this.remarkBaseline = new Map((this.list || []).filter((row) => row?.id).map((row) => [row.id, row.remark ?? '']))
      this.syncCheckedIds()
      if (!this.editingRow) return
      const fresh = this.list.find((item) => item.id === this.editingRow.id)
      if (fresh) this.editingRow = { ...fresh }
      else this.setDrawerVisible(false)
    },
    openDrawer(row, _column, event) {
      if (event && this.workbenchRowClickIgnored(event)) return
      const selection = event?.view?.getSelection()
      if (selection && !selection.isCollapsed && selection.containsNode(event.target, true)) return
      this.drawerSeq += 1
      this.editingRow = { ...row }
      this.drawerVisible = true
    },
    setDrawerVisible(visible) {
      this.drawerVisible = visible
      if (!visible) {
        this.drawerSeq += 1
        this.editingRow = null
      }
    },
    shiftEditor(step) {
      const next = this.list[this.editorIndex + step]
      if (next) this.openDrawer(next)
    },
    onMonthChange() {
      const preferred = defaultWeekMonday(new Date())
      if (!this.year || !this.month) {
        this.year = preferred.getFullYear()
        this.month = preferred.getMonth() + 1
      }
      // 月初的跨月周属于上个月；自动定位只选本月的周一，仍可手动选跨月周。
      const prefix = isoDate(new Date(this.year, this.month - 1, 1)).slice(0, 7)
      const monday = isoDate(preferred)
      this.pickedWeek = monday.startsWith(prefix)
        ? monday
        : (this.weekOptions.find((item) => item.start.startsWith(prefix))?.start || this.weekOptions[0]?.start || monday)
      this.onWeekChange()
    },
    onWeekChange() {
      if (this.pickedWeek === this.weekStart) return
      this.uncheckedIds.clear()
      this.clearWeek()
      this.handleFilter()
    },
    clearWeek() {
      this.closePreview()
      this.setReturnVisible(false)
      this.weekStart = ''
      this.list = []
      this.total = 0
      this.progress = null
      this.checkedIds = []
      this.setDrawerVisible(false)
    },
    async exportSheet(row = null) {
      if (!this.canView || this.exporting || this.loading || !this.weekStart) return
      const list = this.list
      if (row && !list.some((item) => item.id && item.id === row.id && !item.sample
        && item.status === '已确认' && item.exported_on && item.exported_on === row.exported_on)) return
      const ids = row ? [row.id] : this.exportableRows.filter((item) => this.checkedIds.includes(item.id)).map((item) => item.id)
      if (!ids.length) {
        ElMessage.warning('先勾选要导出的已确认行')
        return
      }
      const copyOnly = Boolean(row) || !this.canEdit
      const week = this.weekStart
      const current = () => !this.listDisposed && this.list === list && this.weekStart === week
      this.exporting = true
      try {
        if (row || !copyOnly) {
          try {
            await ElMessageBox.confirm(
              row
                ? `${row.project_code || `记录 ${row.id}`}：按当前数据生成副本，不是历史文件。首次导出日期 ${row.exported_on} 不变。`
                : `${week} 起这一周，导出本页勾选的 ${ids.length} 行。还没导出的标成「已导出」，已经导出的可以再导，首次日期不变。`,
              row ? '下载当前数据副本' : '确认导出',
              { confirmButtonText: row ? '下载副本' : '导出', cancelButtonText: '取消' },
            )
          } catch {
            return
          }
          if (!current() || this.loading || !this.canView || (!copyOnly && !this.canEdit)) return
        }
        const payload = { ids, copy_only: copyOnly, week_start: week }
        await downloadListExcel(() => exportLnpWeekly(payload), handoverFileName(copyOnly))
        if (current() && !copyOnly) await this.getList()
      } catch (error) {
        if (current()) notifyApiError(error, { messages: { default: '导出失败' } })
      } finally {
        this.exporting = false
      }
    },
    async uploadSheet(options) {
      if (!this.canRunHeaderOps) return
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
      if (this.yieldVisible) return
      const seq = ++this.yieldSeq
      const week = this.weekStart
      this.yieldVisible = true
      this.yieldLoading = true
      this.yieldReady = false
      this.yieldNotes = []
      try {
        const data = await fetchLnpYieldFormulas({ week_start: week })
        if (seq !== this.yieldSeq || week !== this.weekStart) return
        this.yieldRows = (data?.items || []).map((item) => ({
          lipid: item.lipid,
          formula: item.formula || '',
          in_week: item.in_week !== false,
        }))
        this.yieldBaseline = new Map(this.yieldRows.map(({ lipid, formula }) => [lipid, formula]))
      } catch (error) {
        if (seq === this.yieldSeq && week === this.weekStart) {
          notifyApiError(error, { messages: { default: '加载得率公式失败' } })
        }
      } finally {
        if (seq === this.yieldSeq) this.yieldLoading = false
      }
    },
    setYieldVisible(visible) {
      if (visible) return
      this.yieldSeq += 1
      this.yieldVisible = false
      this.yieldLoading = false
      this.yieldRows = []
      this.yieldBaseline.clear()
      this.yieldReady = false
      this.yieldNotes = []
    },
    async runYield() {
      if (!this.canRunHeaderOps || !this.weekStart || this.yieldCalculating || this.yieldLoading) return
      const seq = this.yieldSeq
      const formulas = this.yieldRows.map(({ lipid, formula }) => ({ lipid, formula }))
      this.yieldCalculating = true
      this.yieldNotes = []
      try {
        const result = await calculateLnpYield({
          week_start: this.weekStart,
          formulas,
        })
        if (seq !== this.yieldSeq) return
        const formulaErrors = (result?.formula_errors || []).map((item) => ({
          reason: [item.lipid, item.reason].filter(Boolean).join(' '),
        }))
        this.yieldNotes = [...formulaErrors, ...(result?.failed || [])]
        if (!formulaErrors.length) this.yieldBaseline = new Map(formulas.map(({ lipid, formula }) => [lipid, formula]))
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
      if (!this.canRunHeaderOps || !this.weekStart || this.yieldCheckingOut) return
      const seq = this.yieldSeq
      this.yieldCheckingOut = true
      try {
        const result = await checkoutLnpYield({ week_start: this.weekStart })
        if (seq !== this.yieldSeq) return
        this.yieldNotes = result?.notes || []
        ElMessage.success(`提出库 ${result?.created || 0} 张`)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '出库失败' } })
      } finally {
        this.yieldCheckingOut = false
      }
    },
    async runListCheckout() {
      if (!this.canManage || !this.weekStart || this.listCheckingOut || this.loading) return
      const ids = this.exportableRows.filter((item) => this.checkedIds.includes(item.id)).map((item) => item.id)
      if (!ids.length) {
        ElMessage.warning('先勾选要出库的已确认行')
        return
      }
      const week = this.weekStart
      try {
        await ElMessageBox.confirm(
          `${week} 起这一周，给勾中的 ${ids.length} 行按整管提出库。没勾的不出。申请后待审核，通过才扣库存。`,
          '一键出库',
          { confirmButtonText: '提出库', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      this.listCheckingOut = true
      try {
        const result = await checkoutLnpWeeklySelected({ week_start: week, ids })
        const failed = (result?.notes || []).length
        ElMessage.success(failed ? `提出库 ${result?.created || 0} 张，${failed} 行没出成` : `提出库 ${result?.created || 0} 张`)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '出库失败' } })
      } finally {
        this.listCheckingOut = false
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
    setReturnVisible(visible) {
      if (visible) return
      this.returnSeq += 1
      this.returnVisible = false
      this.returnLoading = false
      this.returnRows = []
      this.returnNotes = []
    },
    async loadReturns(extra = []) {
      if (!this.returnVisible || !this.weekStart) return
      const seq = ++this.returnSeq
      const week = this.weekStart
      this.returnLoading = true
      try {
        const data = await fetchLnpWeeklyReturns({ week_start: week })
        if (seq !== this.returnSeq || week !== this.weekStart) return
        this.returnRows = data?.items || []
        this.returnNotes = this.returnNoteList(data, extra)
      } catch (error) {
        if (seq === this.returnSeq && week === this.weekStart) {
          notifyApiError(error, { messages: { default: '加载回库清单失败' } })
        }
      } finally {
        if (seq === this.returnSeq) this.returnLoading = false
      }
    },
    async confirmReturnRow(row) {
      if (!this.canRunHeaderOps || !row?.weekly_id || row.returned || this.returningId) return
      const seq = this.returnSeq
      this.returningId = row.weekly_id
      try {
        const result = await confirmLnpWeeklyReturn(row.weekly_id)
        if (result?.already) ElMessage.success('已经回库过')
        else if (result?.ok) ElMessage.success('已回库')
        else ElMessage.warning(this.noteText(result?.note) || '这一行没有回库')
        const extra = result?.note && !result?.ok ? [result.note] : []
        if (seq === this.returnSeq) await this.loadReturns(extra)
      } catch (error) {
        notifyApiError(error, { messages: { default: '回库失败' } })
      } finally {
        this.returningId = null
      }
    },
    async confirmReturnBatch() {
      if (!this.canRunHeaderOps || !this.weekStart || this.returnBatching || !this.pendingReturnRows.length) return
      const seq = this.returnSeq
      const week = this.weekStart
      this.returnBatching = true
      try {
        try {
          await ElMessageBox.confirm(
            `这一周还有 ${this.pendingReturnRows.length} 行未回库、退回量大于 0。确认后从对应出库总量里减。对不上或减不掉的会跳过。`,
            '批量回库',
            { type: 'warning', confirmButtonText: '确认', cancelButtonText: '取消' },
          )
        } catch {
          return
        }
        if (!this.canRunHeaderOps || seq !== this.returnSeq || week !== this.weekStart) return
        const result = await confirmLnpWeeklyReturnBatch({ week_start: week })
        if (seq !== this.returnSeq || week !== this.weekStart) return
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
      const seq = this.drawerSeq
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
      if (seq !== this.drawerSeq) return
      this.deletingId = row.id
      try {
        await deleteLnpWeekly(row.id)
        if (this.editingRow?.id === row.id) {
          this.setDrawerVisible(false)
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
      const seq = this.drawerSeq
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
      if (seq !== this.drawerSeq) return
      this.rejectingId = row.id
      try {
        await rejectLnpWeekly(row.id)
        if (this.editingRow?.id === row.id) {
          this.setDrawerVisible(false)
        }
        ElMessage.success('已驳回，中转可以再确认')
        await this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '驳回失败' } })
      } finally {
        this.rejectingId = null
      }
    },
    closePreview() {
      this.preview = null
      this.previewLoading = false
    },
    async confirmBatch() {
      if (!this.canConfirm || this.confirming || this.confirmingId || this.previewVisible || !this.weekStart || this.loading) return
      const week = this.weekStart
      this.preview = { week_start: week, items: [] }
      const preview = this.preview
      this.previewLoading = true
      try {
        const data = await fetchLnpWeeklyConfirmPreview({ week_start: week })
        if (this.preview !== preview) return
        if (this.weekStart !== week || !this.canConfirm) return this.closePreview()
        const rows = data?.items
        if (data?.week_start !== week || !Array.isArray(rows)
          || rows.some((row) => !Number.isSafeInteger(row?.id) || row.id <= 0)
          || new Set(rows.map((row) => row.id)).size !== rows.length
          || (rows.length && !data.preview_token)) {
          this.closePreview()
          ElMessage.warning('预览范围无效，请重新预览')
          return
        }
        preview.items = rows
        preview.preview_token = data.preview_token
      } catch (error) {
        if (this.preview !== preview) return
        this.closePreview()
        notifyApiError(error, { messages: { default: '加载待确认行失败' } })
      } finally {
        if (this.preview === preview) this.previewLoading = false
      }
    },
    async submitPreview() {
      if (!this.canSubmitPreview) return
      const preview = this.preview
      this.confirming = true
      try {
        const result = await confirmLnpWeeklyBatch({
          week_start: preview.week_start,
          ids: preview.items.map((row) => row.id),
          preview_token: preview.preview_token,
        })
        if (this.preview !== preview || this.weekStart !== preview.week_start) return
        this.closePreview()
        ElMessage.success(`已确认 ${result.confirmed} 行`)
        await this.getList()
      } catch (error) {
        if (this.preview !== preview || this.weekStart !== preview.week_start) return
        this.closePreview()
        notifyApiError(error, { messages: { default: '确认失败' } })
      } finally {
        this.confirming = false
      }
    },
    async confirmRow() {
      if (this.confirmingId || this.confirming || this.previewVisible || !this.canConfirm || !this.ownsRow(this.editingRow) || this.editingRow?.status === '已确认') return
      const rowId = this.editingRow.id
      const seq = this.drawerSeq
      this.confirmingId = rowId
      try {
        const saved = await confirmLnpWeekly(rowId)
        if (seq === this.drawerSeq && this.editingRow?.id === rowId) {
          this.editingRow = { ...saved }
        }
        ElMessage.success('已确认，之后不能再改')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '确认失败' } })
      } finally {
        this.confirmingId = null
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.list-data-table :deep(td.el-table__cell .cell) {
  overflow: hidden;
  line-height: 24px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.list-data-table :deep(td.num-col-cell .cell) {
  font-variant-numeric: tabular-nums;
}

.ops-inline-hint {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
}

.week-year,
.week-month {
  width: min(96px, 100%);
}

.week-pick {
  width: min(148px, 100%);
}

.week-export {
  width: min(120px, 100%);
}

.list-scope-hint {
  margin: 0 0 8px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.exported-cell {
  display: inline-flex;
  flex-wrap: nowrap;
  gap: 6px;
  align-items: center;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

:global(.lnp-weekly-dialog.el-dialog) {
  display: flex;
  flex-direction: column;
  max-height: 90vh;
}

:global(.lnp-weekly-dialog .el-dialog__body) {
  min-width: 0;
  overflow: auto;
  overflow-wrap: anywhere;
}

.confirm-progress {
  margin: 8px 0 0;
}

.dose-date-cell {
  display: inline-flex;
  flex-wrap: nowrap;
  gap: 6px;
  align-items: center;
  white-space: nowrap;
}

.dose-date-text {
  font-variant-numeric: tabular-nums;
}

.boost-tag {
  padding: 0 5px;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
  color: var(--vita-king-fg, var(--el-color-primary));
  background: var(--el-color-primary-light-9);
  border: 1px solid var(--el-color-primary-light-7);
  border-radius: 4px;
}

.mrna-cell {
  display: flex;
  flex-wrap: nowrap;
  gap: 6px;
  align-items: center;
  min-width: 0;
  white-space: nowrap;
}

.mrna-kind-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.type-mismatch {
  flex: none;
  padding: 0 5px;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
  border: 1px solid var(--el-color-danger-light-5);
  border-radius: 4px;
}

:deep(.el-table__body tr.is-boost-row td.el-table__cell),
:deep(.el-table--striped .el-table__body tr.is-boost-row.el-table__row--striped td.el-table__cell) {
  background-color: var(--vita-king-bg, var(--el-color-primary-light-9));
}

:deep(.el-table__body tr.is-boost-row:hover > td.el-table__cell),
:deep(.el-table__body tr.is-boost-row.hover-row > td.el-table__cell) {
  background-color: color-mix(in srgb, var(--vita-king-border, var(--el-color-primary-light-7)) 38%, var(--vita-king-bg, var(--el-color-primary-light-9)));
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

@media (max-width: 520px) {
  .yield-row {
    flex-wrap: wrap;
  }

  :global(.lnp-weekly-dialog .return-table .el-table-fixed-column--left),
  :global(.lnp-weekly-dialog .return-table .el-table-fixed-column--right) {
    position: static;
  }
}

.yield-lipid {
  width: 140px;
  flex: none;
}

.yield-notes {
  margin: 8px 0 0;
  padding-left: 18px;
}

</style>
