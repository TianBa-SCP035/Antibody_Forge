<template>
  <div class="workbench-list-page lnp-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <AdvancedOpsBar v-model="showAdvancedOps">
      <div class="stock-ops">
        <ElButton :icon="Download" @click="downloadStockTemplate">入库模板</ElButton>
        <ElUpload v-if="canEdit" accept=".xlsx" :show-file-list="false" :disabled="importingStock" :http-request="uploadStockSheet">
          <ElButton :loading="importingStock" title="按上传表格逐行入库，不是当前列表">批量入库</ElButton>
        </ElUpload>
      </div>
      <div class="stock-ops">
        <ElButton :icon="Download" @click="downloadCheckoutTemplate">出库模板</ElButton>
        <ElUpload v-if="canEdit" accept=".xlsx" :show-file-list="false" :disabled="importingCheckout" :http-request="uploadCheckoutSheet">
          <ElButton :loading="importingCheckout" title="按上传表格逐行申请出库，不是当前列表">批量出库</ElButton>
        </ElUpload>
      </div>
    </AdvancedOpsBar>
    <WorkbenchPageHeader
      title="mRNA 库"
      subtitle="按项目或批号查看库存位置、余量和质控图。"
      :summary="`预警 ${alertCount} 条`"
    >
      <ElButton
        :icon="Tools"
        :aria-expanded="showAdvancedOps"
        :title="canEdit ? '下载模板、批量入库或批量申请出库' : '下载入库和出库模板'"
        @click="showAdvancedOps = !showAdvancedOps"
      >{{ canEdit ? '批量出入库' : '出入库模板' }}</ElButton>
      <ElButton v-if="canEdit" :icon="Upload" @click="qcBatchVisible = true">批量上传质控图</ElButton>
      <ElButton
        :icon="Download"
        :loading="exporting"
        :disabled="loading || !selectedCount"
        :title="selectedCount ? `按库位置导出本页已勾选的 ${selectedCount} 条，一个位置一行` : '请先在本页勾选库存，翻页或重查会清空勾选'"
        @click="exportSelected"
      >
        {{ exportLabel }}
      </ElButton>
      <ElButton v-if="canEdit" type="primary" :icon="Plus" :loading="creating" @click="createStock">入库</ElButton>
    </WorkbenchPageHeader>

    <WorkbenchKeywordFilter
      v-model="listQuery.keyword"
      v-bind="quickFilterBind"
      placeholder="种属、区段 / 关键词"
      title="搜索项目编号、库编号、mRNA分类、靶点、种属、区段、批号"
      @search="handleFilter"
      @reset="reset"
    >
      <template #conditions>
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
      </template>
      <WorkbenchViewToggle
        :model-value="viewMode"
        :column-reset-enabled="isExcelMode"
        @toggle="toggleViewMode"
        @reset-columns="resetSheetColumnOrder"
      />
    </WorkbenchKeywordFilter>

    <WorkbenchTableCard
      :query="listQuery"
      :total="total"
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <p class="list-scope-hint">仅导出本页勾选的库存，每个库位一行。翻页、重查或切换视图会清空勾选。</p>
      <div ref="listTableBody" class="list-table-body">
      <ElTable
        v-if="viewMode === 'workbench'"
        ref="stockTable"
        v-loading="loading"
        row-key="id"
        :height="listTableHeight"
        :data="list"
        size="large"
        border
        stripe
        highlight-current-row
        class="list-data-table"
        :empty-text="hasListConditions ? '没有符合条件的 mRNA 库存' : '还没有 mRNA 库存'"
        :header-cell-class-name="headerCellClassName"
        @header-click="onTableHeaderClick"
        @row-click="openDrawer"
        @selection-change="onSelectionChange"
      >
        <ElTableColumn type="selection" width="46" align="center" fixed="left" :resizable="false" />
        <ElTableColumn column-key="project_code" prop="project_code" label="项目编号" min-width="128" align="center" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="项目编号" v-bind="headerMenuStates.project_code" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="library_no" prop="library_no" label="库编号" min-width="112" align="center" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="库编号" v-bind="headerMenuStates.library_no" />
          </template>
          <template #default="{ row }">
            <span class="list-code-text">{{ row.library_no || '—' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="mrna_category" prop="mrna_category" label="mRNA分类" min-width="132" align="center" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="mRNA分类" v-bind="headerMenuStates.mrna_category" />
          </template>
          <template #default="{ row }">
            <span v-if="row.mrna_category" class="mrna-cat-pill">{{ row.mrna_category }}</span>
            <span v-else class="cell-empty">—</span>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="target_name" prop="target_name" label="靶点名称" min-width="148" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="靶点名称" v-bind="headerMenuStates.target_name" />
          </template>
          <template #default="{ row }">
            <span class="target-name-cell">{{ row.target_name || '—' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="species" label="种属" min-width="92" align="center" show-overflow-tooltip />
        <ElTableColumn prop="segment" label="区段" min-width="116" show-overflow-tooltip />
        <ElTableColumn column-key="batch_no" prop="batch_no" label="批号" min-width="120" align="center" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="批号" v-bind="headerMenuStates.batch_no" />
          </template>
        </ElTableColumn>
        <ElTableColumn prop="location_text" label="库存位置" min-width="192" show-overflow-tooltip />
        <ElTableColumn prop="order_qty" label="下单量" min-width="100" align="right" class-name="num-col-cell" show-overflow-tooltip />
        <ElTableColumn prop="conc" label="入库浓度" min-width="104" align="right" class-name="num-col-cell" show-overflow-tooltip />
        <ElTableColumn prop="tube_mass" label="单管质量" min-width="104" align="right" class-name="num-col-cell" show-overflow-tooltip />
        <ElTableColumn prop="tube_volume" label="单管体积" min-width="104" align="right" class-name="num-col-cell" show-overflow-tooltip />
        <ElTableColumn prop="tube_count" label="管数" width="80" align="right" class-name="num-col-cell" show-overflow-tooltip />
        <ElTableColumn prop="total_volume" label="总体积" min-width="104" align="right" class-name="num-col-cell" show-overflow-tooltip />
        <ElTableColumn prop="inbound_total" label="入库总量" min-width="104" align="right" class-name="num-col-cell" show-overflow-tooltip />
        <ElTableColumn prop="outbound_total" label="出库总量" min-width="104" align="right" class-name="num-col-cell" show-overflow-tooltip />
        <ElTableColumn prop="stock_total" label="库存总量" min-width="104" align="right" class-name="num-col-cell" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="stock-total-num" :class="{ 'is-alert': row.stock_alert }">{{ row.stock_total ?? '—' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="库存预警" width="96" align="center">
          <template #default="{ row }">
            <ElTag class="list-status-tag" :type="row.stock_alert ? 'warning' : 'success'" effect="plain">
              {{ row.stock_alert ? '预警' : '正常' }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="备注" :min-width="workbenchRemark.minWidth" align="left">
          <template #default="{ row }">
            <OrderListCell
              :model-value="String(row.remark ?? '')"
              label="备注"
              multiline
              detail="auto"
              :editable="canManageRemark"
              :maxlength="1000"
              :detail-context="row.library_no || row.target_name || ''"
              :detail-session="detailSession"
              :save-detail="(value) => persistRowValue(row, 'remark', value)"
              @update:model-value="row.remark = $event"
              @commit="persistRow(row, 'remark')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="canManage" label="操作" fixed="right" width="108" align="center" class-name="action-column-cell">
          <template #default="{ row }">
            <WorkbenchRowActionGroup>
              <ElButton
                class="list-table-action-btn"
                type="danger"
                plain
                :icon="Delete"
                title="删除这一条库存"
                :disabled="deletingId === row.id"
                @mousedown.stop
                @click.stop="deleteRow(row)"
              >删除</ElButton>
            </WorkbenchRowActionGroup>
          </template>
        </ElTableColumn>
      </ElTable>
      <WorkbenchSheet v-else
        :empty-text="hasListConditions ? '没有符合条件的 mRNA 库存' : '还没有 mRNA 库存'"
        :actions-width="canManage ? 172 : 108"
        @checkbox-change="onSheetCheckbox"
        @checkbox-all="onSheetCheckbox"
      >
        <template #actions="{ row }">
          <WorkbenchRowActionGroup @mousedown.stop @dblclick.stop>
            <ElButton
              class="list-table-action-btn"
              type="primary"
              plain
              :icon="View"
              @click.stop="openDrawer(row)"
            >详情</ElButton>
            <ElButton
              v-if="canManage"
              class="list-table-action-btn"
              type="danger"
              plain
              :icon="Delete"
              title="删除这一条库存"
              :disabled="deletingId === row.id"
              @click.stop="deleteRow(row)"
            >删除</ElButton>
          </WorkbenchRowActionGroup>
        </template>
        <template #cell-stock_alert="{ row }">
          <ElTag class="list-status-tag" :type="row.stock_alert ? 'warning' : 'success'" effect="plain">
            {{ row.stock_alert ? '预警' : '正常' }}
          </ElTag>
        </template>
      </WorkbenchSheet>
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />

    <WorkbenchDrawer
      v-model="drawerVisible"
      compact-detail
      size="min(640px, 100vw)"
      label-width="108px"
      title-mark
      :title="editingRow?.library_no || 'mRNA 库存详情'"
      :meta="drawerMeta"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      :before-close="closeDrawer"
      @shift="shiftEditor"
    >
      <template v-if="editingRow" #title-side>
        <ElTag class="list-status-tag" :type="editingRow.stock_alert ? 'warning' : 'success'" effect="plain">
          {{ editingRow.stock_alert ? '库存预警' : '库存正常' }}
        </ElTag>
      </template>
      <template v-if="canEdit" #actions>
        <ElButton class="list-table-action-btn" plain type="primary" :disabled="!editingRow?.id" @click="askCheckout">申请出库</ElButton>
      </template>
      <template v-if="editingRow" #before-fields>
        <div class="mrna-kpi-strip">
          <div class="mrna-kpi-card" :class="{ 'is-alert': editingRow.stock_alert }">
            <span class="mrna-kpi-label">当前库存 (ug)</span>
            <span class="mrna-kpi-value">{{ display('stock_total') }}</span>
          </div>
          <div class="mrna-kpi-card">
            <span class="mrna-kpi-label">入库总量 (ug)</span>
            <span class="mrna-kpi-value">{{ display('inbound_total') }}</span>
          </div>
          <div class="mrna-kpi-card">
            <span class="mrna-kpi-label">出库总量 (ug)</span>
            <span class="mrna-kpi-value">{{ display('outbound_total') }}</span>
          </div>
          <div class="mrna-kpi-card">
            <span class="mrna-kpi-label">入库管数</span>
            <span class="mrna-kpi-value">{{ display('tube_count') }}<small v-if="editingRow.tube_volume"> · {{ editingRow.tube_volume }}ul</small></span>
          </div>
        </div>
      </template>
      <template #field="{ field }">
        <span v-if="!canEdit || readonlyKeys.has(field.key)" class="drawer-readonly">{{ display(field.key) }}</span>
        <WorkbenchDrawerField
          v-else
          :field="field"
          :kind="field.key === 'locations' ? 'textarea' : field.key === 'mrna_category' ? 'select' : 'text'"
          :options="field.options || []"
          :value="stockInputValue(editingRow, field.key)"
          @input="editingRow[field.key] = $event"
          @change="onDrawerChoice(field.key, $event)"
          @blur="saveManual(field.key)"
        />
      </template>
      <template #after-fields>
        <section class="qc-detail-card">
          <div class="qc-detail-head">
            <div class="qc-detail-title-wrap">
              <h3 class="qc-detail-title">质控图</h3>
              <span class="qc-count-badge">{{ detailQc.length }}</span>
            </div>
            <ElButton v-if="canEdit" size="small" type="primary" plain @click="qcBatchVisible = true">上传质控图</ElButton>
          </div>
          <div v-if="detailQcLoading" class="qc-detail-empty" role="status">正在加载文件列表…</div>
          <div v-else-if="detailQcFailed" class="qc-detail-empty" role="alert">
            <span>文件列表加载失败</span>
            <ElButton link type="primary" @click="loadDetailQc(editingRow.id)">重试</ElButton>
          </div>
          <div v-else-if="!detailQc.length" class="qc-detail-empty">暂无质控图</div>
          <div v-else class="qc-detail-groups">
            <div v-for="group in detailQcGroups" :key="group.kind" class="qc-detail-group">
              <div class="qc-detail-kind">
                <span class="qc-kind-label">{{ group.kind }}</span>
                <span class="qc-kind-count">{{ group.items.length }} 张</span>
              </div>
              <div class="qc-detail-list">
                <div v-for="item in group.items" :key="item.id" class="qc-detail-file">
                  <div class="qc-file-main">
                    <span class="qc-img-tag">IMG</span>
                    <span class="drawer-readonly qc-file-name" :title="item.original_name || `图片 ${item.id}`">{{ item.original_name || `图片 ${item.id}` }}</span>
                  </div>
                  <ElButton link type="primary" :loading="item.loading" @click="previewQc(item)">
                    {{ item.failed ? '重试' : /\.tiff?$/i.test(item.original_name) ? '预览首页' : '预览' }}
                  </ElButton>
                </div>
              </div>
            </div>
          </div>
        </section>
        <ElImageViewer
          v-if="qcPreview"
          :url-list="qcPreview.urls"
          :initial-index="qcPreview.index"
          :z-index="5000"
          teleported
          @close="qcPreview = null"
        />
      </template>
    </WorkbenchDrawer>

    <ElDialog
      v-if="canEdit && checkoutVisible"
      :model-value="checkoutVisible"
      title="申请 mRNA 出库"
      width="min(460px, 94vw)"
      append-to-body
      :close-on-click-modal="!checkoutSubmitting && !checkoutQuantity"
      :close-on-press-escape="!checkoutSubmitting"
      :show-close="!checkoutSubmitting"
      @open-auto-focus="$refs.checkoutInput?.focus()"
      @update:model-value="closeCheckout"
    >
      <div v-if="editingRow" class="checkout-context">
        <div class="checkout-context-main">
          <span class="list-code-text">{{ editingRow.library_no || '—' }}</span>
          <span v-if="editingRow.target_name">· {{ editingRow.target_name }}</span>
          <span v-if="editingRow.batch_no">· 批号 {{ editingRow.batch_no }}</span>
        </div>
        <div class="checkout-context-stock">
          当前可用库存：<strong>{{ display('stock_total') }} ug</strong>
        </div>
      </div>
      <form class="checkout-form" @submit.prevent="submitCheckout">
        <label class="dialog-field-label">出库量 (ug)</label>
        <ElInput
          ref="checkoutInput"
          v-model="checkoutQuantity"
          aria-label="出库量"
          placeholder="请输入本次申请出库量（正数）"
          :disabled="checkoutSubmitting"
          @input="checkoutError = ''"
        />
        <p v-if="checkoutError" class="checkout-error" role="alert">{{ checkoutError }}</p>
      </form>
      <template #footer>
        <ElButton :disabled="checkoutSubmitting" @click="closeCheckout">取消</ElButton>
        <ElButton type="primary" :loading="checkoutSubmitting" @click="submitCheckout">提交申请</ElButton>
      </template>
    </ElDialog>

    <ElDialog
      v-if="canEdit"
      v-model="qcBatchVisible"
      title="批量上传质控图"
      width="min(500px, 94vw)"
      append-to-body
      :close-on-click-modal="!uploading"
      :close-on-press-escape="!uploading"
      :show-close="!uploading"
    >
      <div class="qc-batch">
        <div class="qc-batch-field">
          <label class="dialog-field-label">质控图类型</label>
          <ElSelect v-model="qcKind" :disabled="uploading" placeholder="请选择图片类型" class="qc-kind">
            <ElOption v-for="item in qcKinds" :key="item" :label="item" :value="item" />
          </ElSelect>
        </div>
        <div class="qc-batch-field">
          <label class="dialog-field-label">匹配说明 / 编号清单</label>
          <ElInput v-model="qcBatchText" :disabled="uploading" type="textarea" :rows="4" :placeholder="qcBatchPlaceholder" />
        </div>
        <div class="qc-batch-field">
          <label class="dialog-field-label">选择图片文件</label>
          <ElUpload
            :auto-upload="false"
            :disabled="uploading"
            :file-list="qcBatchFiles"
            accept="image/*"
            multiple
            :on-change="onQcBatchFile"
            :on-remove="onQcBatchRemove"
          >
            <ElButton size="small" type="primary" plain :disabled="uploading">选择图片</ElButton>
          </ElUpload>
        </div>
      </div>
      <template #footer>
        <ElButton :disabled="uploading" @click="qcBatchVisible = false">取消</ElButton>
        <ElButton type="primary" :loading="uploading" :disabled="!qcKind || !qcBatchFiles.length" @click="submitQcBatch">
          上传
        </ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<script>
import { Delete, Download, Plus, Tools, Upload, View } from '@element-plus/icons-vue'
import { useUserStore } from '@vben/stores'
import {
  ElButton,
  ElDialog,
  ElImageViewer,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag,
  ElUpload,
} from 'element-plus'

import AdvancedOpsBar from '#/components/AdvancedOpsBar.vue'
import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { notifyApiError } from '#/api/errors'
import {
  MRNA_EDIT,
  MRNA_PAGE,
  deleteMrnaStock,
  downloadMrnaCheckoutTemplate,
  downloadMrnaStockTemplate,
  exportMrnaStocks,
  fetchMrnaQc,
  fetchMrnaStocks,
  importMrnaCheckouts,
  importMrnaStocks,
  mrnaQcFileUrl,
  saveMrnaStock,
  saveMrnaStockBatch,
  submitMrnaCheckout,
  uploadMrnaQc,
} from '#/api/molecularMrna'
import {
  WorkbenchDrawer,
  WorkbenchDrawerField,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
  WorkbenchHeaderMenu,
  WorkbenchSheet,
  WorkbenchViewToggle,
  workbenchCrudMixin,
  useDrawerRouteGuard,
  workbenchDrawerMixin,
  workbenchExcelMixin,
  workbenchHeaderMenuMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { downloadListExcel, excelTimestamp } from '#/utils/downloadExcel'
import { fetchFileBlob } from '#/utils/file-resource'
import { canHold, canManageModule } from '#/utils/molecularManage'
import OrderListCell, { useOrderListDetailSession } from '../OrderListCell.vue'
import { orderListHeaders } from '../orderListHeaders'
import { FIELDS, HEADER_MENU_COLUMNS, MRNA_CATEGORIES, MRNA_VIEW_PREFS_KEY, MRNA_WORKBENCH_REMARK, SHEET_COLUMN_ORDER, SHEET_COLUMNS, SHEET_EDITABLE } from './mrnaColumns'

const QC_KINDS = ['mRNA胶图', '线性胶图', 'mRNA转染流式结果']
const GEL_KINDS = new Set(['mRNA胶图', '线性胶图'])

const KEYWORD_FIELDS = new Set(['project_code', 'library_no', 'mrna_category', 'target_name', 'species', 'segment', 'batch_no'])
const QUANTITY_FIELDS = new Set(['conc', 'tube_mass', 'inbound_total', 'total_volume'])
const ORDER_QTY_KEYS = new Set(['project_code', 'target_name', 'species', 'segment'])

export default {
  name: 'MrnaLibrary',
  listFilterKey: 'mrnaLibrary',
  components: {
    AdvancedOpsBar,
    ElButton,
    ElImageViewer,
    ElInput,
    ElOption,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchRowActionGroup,
    WorkbenchTableCard,
    ElSelect,
    ElTable,
    ElTableColumn,
    ElTag,
    ElDialog,
    ElUpload,
    WorkbenchDrawer,
    WorkbenchDrawerField,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
    WorkbenchSheet,
    WorkbenchViewToggle,
    OrderListCell,
  },
  mixins: [
    listTableLockMixin,
    listPageMixin,
    workbenchExcelMixin,
    workbenchDrawerMixin,
    workbenchCrudMixin,
    workbenchHeaderMenuMixin,
    orderListHeaders('mrna-library', HEADER_MENU_COLUMNS),
  ],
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
  setup() {
    useDrawerRouteGuard()
    const detailSession = useOrderListDetailSession()
    return { Delete, Download, Plus, Tools, Upload, View, detailSession }
  },
  data() {
    return {
      viewPrefsStorageKey: MRNA_VIEW_PREFS_KEY,
      workbenchRemark: MRNA_WORKBENCH_REMARK,
      excelRowSelectKey: 'id',
      showAdvancedOps: false,
      loading: false,
      sheetCheckbox: true,
      selectedRows: [],
      sheetSelected: [],
      exporting: false,
      creating: false,
      deletingId: null,
      uploading: false,
      importingStock: false,
      importingCheckout: false,
      checkoutVisible: false,
      checkoutQuantity: '',
      checkoutError: '',
      checkoutSubmitting: false,
      qcBatchVisible: false,
      qcKind: '',
      qcBatchText: '',
      qcBatchFiles: [],
      qcKinds: QC_KINDS,
      list: [],
      total: 0,
      alertCount: 0,
      detailQc: [],
      detailQcLoading: false,
      detailQcFailed: false,
      detailQcSeq: 0,
      qcPreview: null,
      qcPreviewSeq: 0,
      listQuery: { page: 1, limit: 50, keyword: '', sort_field: '', sort_dir: '' },
      drawerSeq: 0,
      stockSaves: new Map(),
      stockReload: null,
      readonlyKeys: new Set(['location_text', 'tube_volume', 'tube_count', 'outbound_total', 'stock_total', 'stock_alert']),
    }
  },
  computed: {
    canEdit() {
      const info = useUserStore().userInfo
      return hasAccessCode(info, MRNA_PAGE) && (hasAccessCode(info, MRNA_EDIT) || this.canManageRemark)
    },
    canManageRemark() {
      return canManageModule(useUserStore().userInfo, 'molecular.lnp.manage')
    },
    canManage() {
      return canHold(useUserStore().userInfo, 'molecular.mrna_library.manage', 'molecular.lnp.manage')
    },
    qcBatchPlaceholder() {
      if (GEL_KINDS.has(this.qcKind)) return '胶图按文件名里的库编号匹配，例如 M001-M002.png。这里的文字不参与匹配。'
      return '一行一个 mRNA，例如 VISTA B1。按靶点加批号匹配。'
    },
    drawerMeta() {
      const row = this.editingRow
      if (!row) return ''
      return [
        row.mrna_category,
        row.target_name,
        row.species,
        row.batch_no ? `批号 ${row.batch_no}` : '',
      ].filter(Boolean).join(' · ')
    },
    editorSections() {
      return [
        {
          title: '基本信息',
          fields: [
            { key: 'project_code', label: '项目编号' },
            { key: 'library_no', label: '库编号' },
            { key: 'mrna_category', label: 'mRNA分类', options: MRNA_CATEGORIES },
            { key: 'target_name', label: '靶点名称' },
            { key: 'species', label: '种属' },
            { key: 'segment', label: '区段' },
            { key: 'batch_no', label: '批号', wide: true },
          ],
        },
        {
          title: '入库与分装',
          fields: [
            { key: 'order_qty', label: '下单量 (ug)' },
            { key: 'conc', label: '入库浓度 (ng/ul)' },
            { key: 'tube_mass', label: '单管质量 (ug)' },
            { key: 'inbound_total', label: '入库总量 (ug)' },
            { key: 'tube_volume', label: '单管体积 (ul)' },
            { key: 'tube_count', label: '管数' },
            { key: 'total_volume', label: '总体积 (ul)' },
            { key: 'locations', label: '库存位置', wide: true, placeholder: '多个冻存孔用顿号分隔，如 1-1-1-A1、1-1-1-A2' },
          ],
        },
        {
          title: '库存台账',
          fields: [
            { key: 'outbound_total', label: '出库总量 (ug)' },
            { key: 'stock_total', label: '库存总量 (ug)' },
            { key: 'stock_alert', label: '库存状态' },
          ],
        },
      ]
    },
    selectedCount() {
      return this.selectedStockRows().length
    },
    exportLabel() {
      return this.selectedCount ? `导出所选（${this.selectedCount}）` : '导出所选'
    },
    detailQcGroups() {
      const order = [...new Set([...this.qcKinds, ...this.detailQc.map((item) => item.kind)])]
      return order
        .map((kind) => ({
          kind,
          items: this.detailQc.filter((item) => item.kind === kind),
        }))
        .filter((group) => group.items.length)
    },
  },
  created() {
    this.getList({ flushEditor: false })
  },
  beforeUnmount() {
    this.clearDetailQc()
  },
  methods: {
    async prepareRouteLeave() {
      if (this.detailSession && !this.detailSession.canLeave()) return false
      if (this.creating || this.deletingId || this.uploading || this.importingStock
        || this.importingCheckout || this.checkoutSubmitting) {
        ElMessage.warning('操作正在处理，请完成后再切页')
        return false
      }
      if ((this.checkoutVisible && this.checkoutQuantity)
        || (this.qcBatchVisible && (this.qcKind || this.qcBatchText || this.qcBatchFiles.length))) {
        ElMessage.warning('请先提交或取消弹窗中的草稿')
        return false
      }
      const pending = this.awaitRowSaves()
      if (!await this.flushAllEdits() || !await pending || this.drawerDirtyFields().length) {
        ElMessage.warning('未能保存当前修改，请处理后再切页')
        return false
      }
      return true
    },
    finishRouteLeave() {
      this.discardDrawer()
      this.showAdvancedOps = false
      this.qcBatchVisible = false
    },
    onDocumentPointerDown(event) {
      // 侧栏和标签页走路由守卫；不能在路由确认前被共用的抽屉外点击关闭。
      if (!this.$el?.contains(event.target)) return
      workbenchDrawerMixin.methods.onDocumentPointerDown.call(this, event)
    },
    async closeDrawer(done) {
      if (this.editingRow) {
        const seq = ++this.drawerSeq
        if (this.checkoutSubmitting || (this.checkoutVisible && this.checkoutQuantity)) return
        if (this.drawerDirtyFields().length || this.rowSaveChains.size || this.sheetEditOriginal || this.pendingSheetOps.size) {
          if (!await this.flushAllEdits() || seq !== this.drawerSeq) return
        }
        this.discardDrawer()
      }
      done?.()
    },
    discardDrawer(rowId) {
      if (rowId != null && this.editingId !== rowId) return
      this.drawerSeq += 1
      this.closeCheckout()
      this.clearDetailQc()
      workbenchDrawerMixin.methods.discardDrawer.call(this, rowId)
    },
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
    // 这里只维护靶点名称，没有与之成对的靶点编号。
    applySheetTargetText() {
      return true
    },
    canEditField(_row, key) {
      if (key === 'remark') return this.canManageRemark
      return this.canEdit && (key === 'locations' || SHEET_EDITABLE.has(key))
    },
    drawerValueKeys(key) {
      return key === 'locations' || key === 'location_text' ? ['locations', 'location_text'] : [key]
    },
    drawerComparable(key, row) {
      return String(this.stockInputValue(row, key))
    },
    rowPayload(row, fields) {
      const payload = workbenchExcelMixin.methods.rowPayload.call(this, row, fields)
      // 在公共 rowSavePayload 取基线之前换成接口键，旧值始终是列表里的位置数组。
      if (Object.prototype.hasOwnProperty.call(payload, 'location_text')) {
        payload.locations = payload.location_text
        delete payload.location_text
      } else if (fields.includes('locations')) {
        payload.locations = this.stockInputValue(row, 'locations').split(/[、,，\s]+/).filter(Boolean)
      }
      return payload
    },
    savedFieldKeys(fields) {
      const keys = new Set(fields.flatMap((key) => this.drawerValueKeys(key)))
      if (fields.some((key) => ORDER_QTY_KEYS.has(key) || QUANTITY_FIELDS.has(key))) {
        for (const key of ['order_qty', 'mrna_category', 'tube_mass', 'tube_volume', 'tube_count', 'total_volume', 'inbound_total', 'stock_total', 'stock_alert']) keys.add(key)
      }
      if (fields.some((key) => QUANTITY_FIELDS.has(key))) {
        keys.add('locations')
        keys.add('location_text')
      }
      return keys
    },
    normalizeDrawerValue(row, key) {
      if (!workbenchDrawerMixin.methods.normalizeDrawerValue.call(this, row, key)) return false
      if (key !== 'library_no') return true
      const result = this.coerceSheetValue('library_no', row.library_no, row)
      if (result.ok) {
        row.library_no = result.value
        return true
      }
      row.library_no = this.rowBaselines.get(row.id)?.library_no ?? null
      ElMessage.warning(this.sheetValidationMessage('library_no', result.reason))
      return false
    },
    applySavedFields(saved, fields) {
      if (!saved?.id) return
      // 基线只推进这次保存涉及的键。另一格的未存输入由 syncDrawerRowFields 按脏字段挡住，不写进副本。
      const next = { ...this.rowBaselines.get(saved.id), id: saved.id }
      for (const key of this.savedFieldKeys(fields)) {
        if (key in saved) next[key] = saved[key]
      }
      workbenchDrawerMixin.methods.applySavedFields.call(this, next, fields)
    },
    syncDrawerRowFields(source, keys = Object.keys(source)) {
      // 刚改回旧值时和基线相同，也不能被前一笔回包覆盖。正在提交的格子由 saveRowField 核对后回填。
      const available = [...keys].filter((key) => !this.stockSaves.has(`${source.id}:${key}`))
      workbenchDrawerMixin.methods.syncDrawerRowFields.call(this, source, available)
    },
    persistRow(row, field) {
      const key = field === 'target_codes' ? 'target_name' : field
      if (!row?.id || !this.canEditField(row, key)) return null
      // 失焦和切行补存可能同时触发；同一笔只排队一次，失败也不能被重复提交掩盖。
      const id = `${row.id}:${key}`
      const pending = this.stockSaves.get(id)
      const value = this.drawerComparable(key, row)
      if (pending?.value === value) return pending.task
      const task = workbenchDrawerMixin.methods.persistRow.call(this, row, key).finally(() => {
        if (this.stockSaves.get(id)?.task === task) this.stockSaves.delete(id)
      })
      this.stockSaves.set(id, { value, task })
      return task
    },
    async saveRowField(row, key) {
      if (!this.canEditField(row, key)) return null
      if (key !== 'locations' && !this.normalizeDrawerValue(row, key)) return null
      if (this.rowFieldsUnchanged(row, [key])) return
      const sent = this.drawerComparable(key, row)
      const saved = await this.submitRowFields(row, [key], { reload: { failedRowId: row.id, failedKey: key } })
      if (!saved) return null
      if (this.editingId === row.id && this.drawerComparable(key, this.editingRow) === sent) {
        this.editingRow[key] = this.cloneSheetValue(saved[key])
      }
      const { keyword, sort_field } = this.listQuery
      const refresh = QUANTITY_FIELDS.has(key) || this.headerFilterState(key) || sort_field === key
        || (keyword?.trim() && KEYWORD_FIELDS.has(key))
      // 翻页本身会拉新列表；失焦后的静默刷新不能再去 blur 刚接手输入的控件。
      if ((refresh || this.stockReload) && !this.loading) await this.getList({ flushEditor: false, silent: true })
      return saved
    },
    saveSheetCells(cells, options) {
      const operation = workbenchExcelMixin.methods.saveSheetCells.call(this, cells, options)
      this.pendingSheetOps.add(operation)
      return operation.finally(() => this.pendingSheetOps.delete(operation))
    },
    async saveSheetPasteItems(entries) {
      if (!this.canEdit) return null
      return workbenchExcelMixin.methods.saveSheetPasteItems.call(this, entries)
    },
    async resetSheetColumnOrder() {
      if (!this.isExcelMode) return
      return workbenchExcelMixin.methods.resetSheetColumnOrder.call(this)
    },
    async toggleViewMode() {
      if (!await this.flushAllEdits()) return
      this.discardDrawer()
      this.clearStockSelection()
      return workbenchExcelMixin.methods.toggleViewMode.call(this)
    },
    display(key) {
      const row = this.editingRow
      if (!row) return '—'
      if (key === 'stock_alert') return row.stock_alert ? '预警' : '正常'
      if (key === 'locations') return this.stockInputValue(row, key) || '—'
      const value = row[key]
      return value == null || value === '' ? '—' : value
    },
    selectedStockRows() {
      return this.isExcelMode ? this.sheetSelected : this.selectedRows
    },
    onSelectionChange(rows) {
      this.selectedRows = rows || []
    },
    onSheetCheckbox() {
      this.sheetSelected = this.sheetEl('table')?.getCheckboxRecords?.() || []
    },
    clearStockSelection() {
      this.selectedRows = []
      this.sheetSelected = []
      this.$refs?.stockTable?.clearSelection?.()
      this.sheetEl('table')?.clearCheckboxRow?.()
    },
    async exportSelected() {
      if (this.loading || this.exporting) return
      const ids = this.selectedStockRows().map((row) => row.id).filter(Boolean)
      if (!ids.length) {
        ElMessage.warning('请先勾选要导出的库存')
        return
      }
      this.exporting = true
      try {
        await downloadListExcel(
          () => exportMrnaStocks({ ids }),
          `mRNA库位置_${excelTimestamp()}.xlsx`,
        )
      } catch (error) {
        notifyApiError(error, { messages: { default: '导出失败' } })
      } finally {
        this.exporting = false
      }
    },
    async getList(options = {}) {
      this.clearStockSelection()
      const request = workbenchCrudMixin.methods.getList.call(this, options)
      this.stockReload = options.silent ? { request, ...options } : null
      try {
        return await request
      } finally {
        if (this.stockReload?.request === request) this.stockReload = null
      }
    },
    acceptListRows() {
      // 静默回读期间用户可能正在改另一格。保留那一格开始编辑时看到的值，不能把别人的更新当成已确认。
      const row = this.editingRow
      const before = this.rowBaselines.get(row?.id)
      const dirty = this.drawerDirtyFields(row)
      workbenchDrawerMixin.methods.acceptListRows.call(this)
      if (!before || this.editingRow !== row) return
      const current = this.rowBaselines.get(row.id)
      const { failedRowId, failedKey } = this.stockReload || {}
      const reverted = row.id === failedRowId ? this.drawerValueKeys(failedKey) : []
      for (const key of dirty.flatMap((field) => this.drawerValueKeys(field))) {
        if (!reverted.includes(key)) current[key] = before[key]
      }
    },
    onListLoaded(data) {
      this.alertCount = data?.stats?.alert || 0
    },
    clearDetailQc() {
      this.detailQcSeq += 1
      this.qcPreviewSeq += 1
      this.qcPreview = null
      const urls = this.detailQc.map((item) => item.objectUrl).filter(Boolean)
      this.detailQc = []
      this.detailQcLoading = false
      this.detailQcFailed = false
      urls.forEach((url) => URL.revokeObjectURL(url))
    },
    async loadDetailQc(stockId) {
      this.clearDetailQc()
      const seq = this.detailQcSeq
      if (!stockId) return
      this.detailQcLoading = true
      try {
        const data = await fetchMrnaQc({ page: 1, limit: 500, stock_id: stockId })
        if (this.detailQcSeq !== seq) return
        this.detailQc = (data?.items || []).map((item) => ({
          ...item,
          kind: item.image_kind_label || 'mRNA转染流式结果',
          objectUrl: '',
          loading: false,
          failed: false,
        }))
      } catch (error) {
        if (this.detailQcSeq !== seq) return
        this.detailQcFailed = true
        notifyApiError(error, { messages: { default: '加载质控图失败' } })
      } finally {
        if (this.detailQcSeq === seq) this.detailQcLoading = false
      }
    },
    async previewQc(item) {
      if (item.loading || !this.detailQc.includes(item)) return
      const seq = this.detailQcSeq
      const preview = ++this.qcPreviewSeq
      item.loading = true
      item.failed = false
      try {
        if (!item.objectUrl) {
          const blob = await fetchFileBlob(mrnaQcFileUrl(item.id))
          if (seq !== this.detailQcSeq) return
          item.objectUrl = URL.createObjectURL(blob)
        }
        if (preview !== this.qcPreviewSeq) return
        const urls = this.detailQc.filter((file) => file.kind === item.kind && file.objectUrl).map((file) => file.objectUrl)
        this.qcPreview = { urls, index: urls.indexOf(item.objectUrl) }
      } catch (error) {
        if (seq !== this.detailQcSeq) return
        item.failed = true
        if (preview === this.qcPreviewSeq) notifyApiError(error, { messages: { default: '图片预览失败，请重试' } })
      } finally {
        item.loading = false
      }
    },
    stockInputValue(row, key) {
      if (key === 'locations') {
        return Array.isArray(row?.locations) ? row.locations.join('、') : String(row?.locations ?? row?.location_text ?? '')
      }
      return row?.[key] ?? ''
    },
    applyStock(row) {
      this.editingId = row.id
      this.editingRow = this.cloneSheetValue(row)
      if (!this.rowBaselines.has(row.id)) this.updateRowBaseline(row)
    },
    async openDrawer(row, _column, event) {
      if (event && this.workbenchRowClickIgnored?.(event)) return
      const selection = event?.view?.getSelection()
      if (selection && !selection.isCollapsed && selection.containsNode(event.target, true)) return
      if (!row?.id) return
      const seq = ++this.drawerSeq
      if (this.drawerVisible || this.isExcelMode || this.rowSaveChains?.size) {
        if (!await this.flushAllEdits() || seq !== this.drawerSeq || this.listDisposed) return
        row = this.list.find((item) => item.id === row.id)
        if (!row) return
      }
      this.closeCheckout()
      this.applyStock(row)
      this.drawerVisible = true
      this.loadDetailQc(row.id)
    },
    async createStock() {
      if (!this.canEdit || this.creating) return
      this.creating = true
      const seq = ++this.drawerSeq
      try {
        if (!await this.flushAllEdits() || seq !== this.drawerSeq) return
        const current = this.listRequest.peek()
        const saved = await saveMrnaStock({})
        ElMessage.success('已建一条空库存')
        if (!current() || seq !== this.drawerSeq) return
        this.listQuery.page = 1
        if (!await this.getList() || seq !== this.drawerSeq) return
        const fresh = this.list.find((item) => item.id === saved.id) || saved
        this.applyStock(fresh)
        this.drawerVisible = true
        this.loadDetailQc(fresh.id)
      } catch (error) {
        notifyApiError(error, { messages: { default: '入库失败' } })
      } finally {
        this.creating = false
      }
    },
    onDrawerChoice(key, value) {
      if (!this.editingRow || key !== 'mrna_category') return null
      this.editingRow[key] = value || null
      return this.saveManual(key)
    },
    saveManual(key) {
      return this.persistRow(this.editingRow, key)
    },
    async deleteRow(row) {
      if (!this.canManage || !row?.id || this.deletingId) return
      const seq = this.drawerSeq
      try {
        await ElMessageBox.confirm(
          `确认删除 ${row.library_no || row.target_name || '这一条'}？只删这一条库存。有出库记录时删不掉。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      if (seq !== this.drawerSeq) return
      this.deletingId = row.id
      try {
        if (!await this.flushEditorForAction(row)) return
        await deleteMrnaStock(row.id)
        this.discardDrawer(row.id)
        ElMessage.success('已删除')
        await this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        this.deletingId = null
      }
    },
    async askCheckout() {
      if (!this.canEdit || !this.editingRow?.id || this.checkoutVisible) return
      const row = this.editingRow
      const seq = this.drawerSeq
      if (!await this.flushEditorForAction(row) || seq !== this.drawerSeq || row !== this.editingRow) return
      this.checkoutVisible = true
    },
    closeCheckout() {
      if (this.checkoutSubmitting) return
      this.checkoutVisible = false
      this.checkoutQuantity = ''
      this.checkoutError = ''
    },
    async submitCheckout() {
      if (!this.canEdit || !this.checkoutVisible || this.checkoutSubmitting || !this.editingId) return
      const quantity = this.checkoutQuantity.trim()
      if (!/^(?:0|[1-9]\d*)(?:\.\d+)?$/.test(quantity) || !(Number(quantity) > 0)) {
        this.checkoutError = '出库量要写成大于 0 的数字'
        return
      }
      let saved = false
      this.checkoutSubmitting = true
      try {
        await submitMrnaCheckout({ stock_id: this.editingId, quantity })
        saved = true
        ElMessage.success('已提交审核')
      } catch (error) {
        notifyApiError(error, { messages: { default: '申请出库失败' } })
      } finally {
        this.checkoutSubmitting = false
        if (saved) this.closeCheckout()
      }
    },
    async downloadStockTemplate() {
      try {
        await downloadListExcel(downloadMrnaStockTemplate, 'mRNA批量入库.xlsx')
        this.showAdvancedOps = false
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载模板失败' } })
      }
    },
    async downloadCheckoutTemplate() {
      try {
        await downloadListExcel(downloadMrnaCheckoutTemplate, 'mRNA批量出库.xlsx')
        this.showAdvancedOps = false
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载模板失败' } })
      }
    },
    showImportResult(result, doneText) {
      const failed = result?.failed || []
      if (!failed.length) {
        this.showAdvancedOps = false
        ElMessage.success(`${doneText} ${result?.created || 0} 条`)
        return
      }
      const preview = failed.slice(0, 8).map((item) => `第${item.row}行 ${item.reason || ''}`).join('\n')
      ElMessageBox.alert(preview, `${doneText} ${result?.created || 0} 条，${failed.length} 行没写入`)
    },
    async uploadStockSheet(options) {
      if (!this.canEdit) return
      this.importingStock = true
      try {
        const result = await importMrnaStocks(options.file)
        options.onSuccess?.(result)
        this.showImportResult(result, '已入库')
        this.getList()
      } catch (error) {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '批量入库失败' } })
      } finally {
        this.importingStock = false
      }
    },
    async uploadCheckoutSheet(options) {
      if (!this.canEdit) return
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
      if (!this.canEdit || !this.qcKind || !this.qcBatchFiles.length || this.uploading) return
      this.uploading = true
      let done = 0
      const missed = []
      const kind = this.qcKind
      const text = this.qcBatchText
      const queue = [...this.qcBatchFiles]
      try {
        for (let idx = 0; idx < queue.length; idx += 1) {
          if (!this.canEdit) return
          const item = queue[idx]
          const raw = item?.raw
          if (!raw) {
            this.qcBatchFiles = queue.slice(idx + 1)
            continue
          }
          const saved = await uploadMrnaQc(raw, text, kind)
          ;(saved?.unmatched || []).forEach((code) => missed.push(`${raw.name}：${code}`))
          done += 1
          this.qcBatchFiles = queue.slice(idx + 1)
        }
        this.qcBatchFiles = []
        this.qcBatchVisible = false
        if (missed.length) {
          ElMessageBox.alert(missed.slice(0, 12).join('\n'), `已上传 ${done} 张，这些编号没对上`)
        } else {
          ElMessage.success(`已上传 ${done} 张`)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: done ? `已上传 ${done} 张，后面的失败` : '上传失败' } })
      } finally {
        this.uploading = false
        if (this.drawerVisible && this.editingRow?.id) this.loadDetailQc(this.editingRow.id)
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.lnp-page :deep(.ops-actions > .stock-ops) {
  display: flex;
  flex: 0 0 auto;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  width: auto;
  max-width: 100%;
}

.list-scope-hint {
  margin: 0 0 8px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
}

.list-data-table :deep(td.el-table__cell .cell) {
  overflow: hidden;
  line-height: 24px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.list-data-table :deep(td.num-col-cell .cell) {
  font-variant-numeric: tabular-nums;
}

.mrna-cat-pill {
  display: inline-block;
  max-width: 100%;
  padding: 1px 8px;
  overflow: hidden;
  font-size: 12px;
  line-height: 20px;
  color: var(--el-color-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
  background: var(--el-color-primary-light-9);
  border: 1px solid var(--el-color-primary-light-7);
  border-radius: 999px;
}

.target-name-cell {
  font-weight: 500;
  color: var(--el-text-color-primary);
}

.stock-total-num {
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.stock-total-num.is-alert {
  color: var(--el-color-warning-dark-2);
}

.cell-empty {
  color: var(--el-text-color-placeholder);
}

.mrna-kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 10px;
}

.mrna-kpi-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 10px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.mrna-kpi-card.is-alert {
  background: var(--el-color-warning-light-9);
  border-color: var(--el-color-warning-light-5);
}

.mrna-kpi-label {
  color: var(--el-text-color-secondary);
  font-size: 11px;
  line-height: 1.2;
}

.mrna-kpi-value {
  overflow: hidden;
  color: var(--el-text-color-primary);
  font-size: 15px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  line-height: 1.3;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mrna-kpi-card.is-alert .mrna-kpi-value {
  color: var(--el-color-warning-dark-2);
}

.mrna-kpi-value small {
  font-size: 11px;
  font-weight: 500;
  color: var(--el-text-color-secondary);
}

.qc-detail-card {
  margin-top: 10px;
  padding: 12px 14px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.qc-detail-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.qc-detail-title-wrap {
  display: inline-flex;
  gap: 8px;
  align-items: center;
}

.qc-detail-title {
  display: inline-flex;
  gap: 7px;
  align-items: center;
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 650;
  line-height: 1.3;
}

.qc-detail-title::before {
  flex-shrink: 0;
  width: 3px;
  height: 13px;
  background: var(--el-color-primary);
  border-radius: 2px;
  content: '';
}

.qc-count-badge {
  padding: 0 7px;
  font-size: 12px;
  font-weight: 600;
  line-height: 18px;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 999px;
}

.qc-detail-empty {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
  padding: 16px 12px;
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  background: var(--el-fill-color-lighter);
  border: 1px dashed var(--el-border-color-light);
  border-radius: 6px;
}

.qc-detail-groups {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.qc-detail-group {
  overflow: hidden;
  border: 1px solid var(--el-border-color-extra-light);
  border-radius: 6px;
}

.qc-detail-kind {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 10px;
  background: var(--el-fill-color-lighter);
  border-bottom: 1px solid var(--el-border-color-extra-light);
  font-size: 12px;
}

.qc-kind-label {
  font-weight: 600;
  color: var(--el-text-color-regular);
}

.qc-kind-count {
  color: var(--el-text-color-secondary);
}

.qc-detail-list {
  display: flex;
  flex-direction: column;
}

.qc-detail-file {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 10px;
  font-size: 13px;
  line-height: 1.4;
  background: var(--el-bg-color);
  transition: background-color 0.15s;
}

.qc-detail-file:hover {
  background: var(--el-color-primary-light-9);
}

.qc-detail-file + .qc-detail-file {
  border-top: 1px solid var(--el-border-color-extra-light);
}

.qc-file-main {
  display: flex;
  flex: 1;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.qc-img-tag {
  flex: none;
  padding: 1px 5px;
  font-size: 11px;
  font-weight: 600;
  line-height: 16px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border: 1px solid var(--el-color-primary-light-7);
  border-radius: 4px;
}

.qc-file-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.checkout-context {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 9px 12px;
  margin-bottom: 12px;
  font-size: 13px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.checkout-context-main {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  color: var(--el-text-color-regular);
}

.checkout-context-stock {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.checkout-context-stock strong {
  color: var(--el-color-primary);
  font-variant-numeric: tabular-nums;
}

.checkout-form,
.qc-batch-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.dialog-field-label {
  color: var(--el-text-color-regular);
  font-size: 13px;
  font-weight: 500;
}

.checkout-error {
  margin: 4px 0 0;
  color: var(--el-color-danger);
  font-size: 12px;
}

.qc-batch {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.qc-kind {
  width: 100%;
}

@media (max-width: 560px) {
  .mrna-kpi-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
