<template>
  <div class="workbench-list-page lnp-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <AdvancedOpsBar v-model="showAdvancedOps">
      <template #actions>
        <ElButton v-if="viewMode !== 'excel'" @click="showAdvancedOps = false; openColumnPicker()">显示字段</ElButton>
        <ElButton @click="showAdvancedOps = false; resetSheetColumnOrder()">
          {{ viewMode === 'excel' ? '恢复默认列序' : '恢复默认列序和显示字段' }}
        </ElButton>
      </template>
    </AdvancedOpsBar>
    <WorkbenchPageHeader
      title="抗原 LNP-mRNA 下单"
      subtitle="点击记录查看详情。构建和线性日期记录后不可修改。"
      :total="total"
      :summary="total ? '' : '暂无数据'"
    >
      <ElButton v-if="canRecord" :loading="pulling" @click="pullOrders">从免疫方案带出</ElButton>
      <ElButton v-if="canEdit" type="primary" :icon="Plus" :loading="creating" @click="createOrder">手动新建</ElButton>
    </WorkbenchPageHeader>

    <WorkbenchKeywordFilter
      v-model="listQuery.keyword"
      v-model:advanced="showAdvancedOps"
      v-bind="quickFilterBind"
      advanced-title="高级操作"
      placeholder="下单号 / 关键词"
      title="搜索下单号、项目、靶点、种属、笼位"
      @search="handleFilter"
      @reset="reset"
    >
      <template #conditions>
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
      </template>
      <WorkbenchViewToggle
        :model-value="viewMode"
        @toggle="toggleViewMode"
        @reset-columns="resetSheetColumnOrder"
      />
    </WorkbenchKeywordFilter>

    <WorkbenchTableCard
      :query="listQuery"
      :total="total"
      @size-change="changePage(1, $event)"
      @current-change="changePage($event)"
    >
      <div ref="listTableBody" class="list-table-body" @mousedown.capture="rememberRowPress">
      <WorkbenchDataTable
        v-if="viewMode === 'workbench'"
        dock-horizontal-bar
        ref="workbenchTable"
        v-loading="loading"
        :height="listTableHeight"
        :storage-key="viewPrefsStorageKey"
        pin-first="lnp_order_id"
        :pin-last="canRecord ? 'actions' : ''"
        picker-hint="下单号固定在最前，操作列固定在最后。拖动其他字段可调序，点字段后的圆点切换字体颜色。Excel 列序和列宽单独保存。"
        :columns="workbenchColumns"
        :data="list"
        border
        stripe
        fit
        highlight-current-row
        size="large"
        class="list-data-table"
        row-key="id"
        :empty-text="hasListConditions ? '没有符合条件的 LNP 下单' : '还没有 LNP 下单'"
        :row-class-name="rowClassName"
        :header-menu-states="headerMenuStates"
        @header-menu="openHeaderMenu"
        @row-click="openDrawer"
      >
        <template #lnp_order_id="{ row }">
          <span class="list-code-text">{{ row.lnp_order_id || '—' }}</span>
        </template>
        <template #library_no="{ row }">
          <span class="list-code-text">{{ row.library_no || '—' }}</span>
        </template>
        <template #mrna_type="{ row }">
          <div class="mrna-cell mrna-list-cell" @click.capture="hasCellSelection($event) && $event.stopPropagation()" @click.stop>
            <ElPopover v-if="canEdit && row.id" :key="row.id" trigger="click" :trigger-keys="['Enter', 'NumpadEnter', 'Space']" placement="bottom-start" :width="220" :persistent="false">
              <template #reference>
                <span role="button" tabindex="0" class="mrna-trigger" :title="listMrnaCustom(row) || listMrnaChoice(row) || '编辑 mRNA 类型'">
                  {{ listMrnaCustom(row) || listMrnaChoice(row) || '选择类型' }}
                </span>
              </template>
              <div class="mrna-cell">
                <ElSelect
                  class="mrna-cell-control"
                  :model-value="listMrnaChoice(row)"
                  :teleported="false"
                  clearable
                  placeholder="选择mRNA类型"
                  @mousedown.capture="markMrnaSelect(row)"
                  @focus="markMrnaSelect(row)"
                  @visible-change="(visible) => onMrnaVisible(row, visible)"
                  @change="(value) => pickListMrna(row, value)"
                >
                  <ElOption v-for="item in mrnaTypes" :key="item" :label="item" :value="item" />
                  <ElOption label="其他" value="其他" />
                </ElSelect>
                <ElInput
                  v-if="listMrnaChoice(row) === '其他'"
                  class="mrna-cell-control"
                  :model-value="listMrnaCustom(row)"
                  clearable
                  placeholder="手填mRNA类型"
                  @update:model-value="(value) => setListMrnaCustom(row, value)"
                  @blur="saveListCustomMrna(row)"
                  @clear="saveListCustomMrna(row)"
                />
              </div>
            </ElPopover>
            <span v-else>{{ row.mrna_type || '—' }}</span>
            <span v-if="row.type_mismatch" class="type-mismatch">不一致</span>
          </div>
        </template>
        <template #lnp_prep_volume="{ row }">{{ showPrepVolume(row.lnp_prep_volume) }}</template>
        <template #status="{ row }">
          <div class="status-cell" @click.stop>
            <WorkbenchStatusEditor
              :value="row.status"
              :options="statuses"
              :editable="canEdit"
              :type="statusTone(row.status)"
              @change="(value) => saveStatus(row, value)"
            />
          </div>
        </template>
        <template #build_started_on="{ row }">
          <div class="stamp-cell" @click.stop>
            <ElButton
              v-if="canRecord && !row.build_started_on"
              class="list-table-action-btn"
              plain
              :disabled="isStamping(row, 'build_start')"
              @click="stamp(row, 'build_start')"
            >构建开始</ElButton>
            <span v-else class="stamp-done">{{ row.build_started_on || '—' }}</span>
          </div>
        </template>
        <template #build_finished_on="{ row }">
          <div class="stamp-cell" @click.stop>
            <ElButton
              v-if="canRecord && !row.build_finished_on"
              class="list-table-action-btn"
              plain
              :disabled="!row.build_started_on || isStamping(row, 'build_finish')"
              @click="stamp(row, 'build_finish')"
            >构建结束</ElButton>
            <span v-else class="stamp-done">{{ row.build_finished_on || '—' }}</span>
          </div>
        </template>
        <template #linear_started_on="{ row }">
          <div class="stamp-cell" @click.stop>
            <ElButton
              v-if="canRecord && !row.linear_started_on"
              class="list-table-action-btn"
              plain
              :disabled="linearStartBlocked(row) || isStamping(row, 'linear_start')"
              @click="stamp(row, 'linear_start')"
            >线性开始</ElButton>
            <span v-else class="stamp-done">{{ row.linear_started_on || '—' }}</span>
          </div>
        </template>
        <template #linear_finished_on="{ row }">
          <div class="stamp-cell" @click.stop>
            <ElButton
              v-if="canRecord && !row.linear_finished_on"
              class="list-table-action-btn"
              plain
              :disabled="!row.linear_started_on || isStamping(row, 'linear_finish')"
              @click="stamp(row, 'linear_finish')"
            >线性结束</ElButton>
            <span v-else class="stamp-done">{{ row.linear_finished_on || '—' }}</span>
          </div>
        </template>
        <template #remark="{ row }">
          <OrderListCell
            :model-value="String(row.remark ?? '')"
            label="备注"
            multiline
            detail="auto"
            :editable="canManage"
            :maxlength="1000"
            :detail-context="row.lnp_order_id || ''"
            :detail-session="detailSession"
            :save-detail="(value) => persistRowValue(row, 'remark', value)"
            @update:model-value="row.remark = $event"
            @commit="persistRow(row, 'remark')"
          />
        </template>
        <template v-if="canRecord" #actions="{ row }">
          <WorkbenchRowActionGroup>
            <ElButton
              class="list-table-action-btn"
              type="danger"
              plain
              :icon="Delete"
              title="删除这一张下单"
              :disabled="deletingId === row.id"
              @mousedown.stop
              @click.stop="deleteRow(row)"
            >删除</ElButton>
          </WorkbenchRowActionGroup>
        </template>
      </WorkbenchDataTable>
      <WorkbenchSheet
        v-else
        :empty-text="hasListConditions ? '没有符合条件的 LNP 下单' : '还没有 LNP 下单'"
        :actions-width="canRecord ? 176 : 96"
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
              v-if="canRecord"
              class="list-table-action-btn"
              type="danger"
              plain
              :icon="Delete"
              title="删除这一张下单"
              :disabled="deletingId === row.id"
              @click.stop="deleteRow(row)"
            >删除</ElButton>
          </WorkbenchRowActionGroup>
        </template>
        <template #cell-lnp_order_id="{ row }">
          <span class="list-code-text">{{ row.lnp_order_id || '—' }}</span>
        </template>
        <template #cell-library_no="{ row }">
          <span class="list-code-text">{{ row.library_no || '—' }}</span>
        </template>
        <template #cell-mrna_type="{ row }">
          <span>{{ row.mrna_type || '—' }}</span>
          <span v-if="row.type_mismatch" class="type-mismatch">不一致</span>
        </template>
        <template #cell-lnp_prep_volume="{ row }">{{ showPrepVolume(row.lnp_prep_volume) }}</template>
        <template #cell-status="{ row }">
          <WorkbenchStatusEditor :value="row.status" :type="statusTone(row.status)" :editable="false" />
        </template>
        <template #cell-build_started_on="{ row }">
          <div class="stamp-cell" @mousedown.stop @click.stop>
            <ElButton
              v-if="canRecord && !row.build_started_on"
              class="list-table-action-btn"
              plain
              :disabled="isStamping(row, 'build_start')"
              @click="stamp(row, 'build_start')"
            >构建开始</ElButton>
            <span v-else class="stamp-done">{{ row.build_started_on || '—' }}</span>
          </div>
        </template>
        <template #cell-build_finished_on="{ row }">
          <div class="stamp-cell" @mousedown.stop @click.stop>
            <ElButton
              v-if="canRecord && !row.build_finished_on"
              class="list-table-action-btn"
              plain
              :disabled="!row.build_started_on || isStamping(row, 'build_finish')"
              @click="stamp(row, 'build_finish')"
            >构建结束</ElButton>
            <span v-else class="stamp-done">{{ row.build_finished_on || '—' }}</span>
          </div>
        </template>
        <template #cell-linear_started_on="{ row }">
          <div class="stamp-cell" @mousedown.stop @click.stop>
            <ElButton
              v-if="canRecord && !row.linear_started_on"
              class="list-table-action-btn"
              plain
              :disabled="linearStartBlocked(row) || isStamping(row, 'linear_start')"
              @click="stamp(row, 'linear_start')"
            >线性开始</ElButton>
            <span v-else class="stamp-done">{{ row.linear_started_on || '—' }}</span>
          </div>
        </template>
        <template #cell-linear_finished_on="{ row }">
          <div class="stamp-cell" @mousedown.stop @click.stop>
            <ElButton
              v-if="canRecord && !row.linear_finished_on"
              class="list-table-action-btn"
              plain
              :disabled="!row.linear_started_on || isStamping(row, 'linear_finish')"
              @click="stamp(row, 'linear_finish')"
            >线性结束</ElButton>
            <span v-else class="stamp-done">{{ row.linear_finished_on || '—' }}</span>
          </div>
        </template>
      </WorkbenchSheet>
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />

    <WorkbenchDrawer
      v-model="drawerVisible"
      compact-detail
      size="min(560px, 100vw)"
      label-width="92px"
      title-mark
      :title="editingRow?.lnp_order_id || '抗原 LNP-mRNA 下单'"
      :meta="drawerMeta"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrev"
      :has-next="hasNext"
      :before-close="closeOrder"
      @shift="shiftEditor"
    >
      <template v-if="editingRow?.status" #title-side>
        <WorkbenchStatusEditor :value="editingRow.status" :type="statusTone(editingRow.status)" :editable="false" />
      </template>
      <template v-if="saveFailed" #actions>
        <div class="drawer-record-actions">
          <span class="unsaved-hint" role="status">有修改未保存</span>
          <ElButton size="small" :disabled="pendingSaves.size > 0" @click="discardDraft">放弃修改并刷新</ElButton>
        </div>
      </template>
      <template #field="{ field }">
        <div v-if="field.key === 'progress' && editingRow" class="drawer-progress">
          <div class="progress-step" :class="{ 'is-done': Boolean(editingRow.build_started_on) }">
            <template v-if="canRecord && !editingRow.build_started_on">
              <span class="progress-step-label">步骤 1</span>
              <ElButton
                class="list-table-action-btn"
                type="primary"
                plain
                :disabled="isStamping(editingRow, 'build_start')"
                @click="stamp(editingRow, 'build_start')"
              >构建开始</ElButton>
            </template>
            <span v-else class="stamp-done">构建开始 {{ display('build_started_on') }}</span>
          </div>
          <div class="progress-step" :class="{ 'is-done': Boolean(editingRow.build_finished_on) }">
            <template v-if="canRecord && !editingRow.build_finished_on">
              <span class="progress-step-label">步骤 2</span>
              <ElButton
                class="list-table-action-btn"
                plain
                :disabled="!editingRow.build_started_on || isStamping(editingRow, 'build_finish')"
                @click="stamp(editingRow, 'build_finish')"
              >构建结束</ElButton>
            </template>
            <span v-else class="stamp-done">构建结束 {{ display('build_finished_on') }}</span>
          </div>
          <div class="progress-step" :class="{ 'is-done': Boolean(editingRow.linear_started_on) }">
            <template v-if="canRecord && !editingRow.linear_started_on">
              <span class="progress-step-label">步骤 3</span>
              <ElButton
                class="list-table-action-btn"
                plain
                :disabled="linearStartBlocked(editingRow) || isStamping(editingRow, 'linear_start')"
                @click="stamp(editingRow, 'linear_start')"
              >线性开始</ElButton>
            </template>
            <span v-else class="stamp-done">线性开始 {{ display('linear_started_on') }}</span>
          </div>
          <div class="progress-step" :class="{ 'is-done': Boolean(editingRow.linear_finished_on) }">
            <template v-if="canRecord && !editingRow.linear_finished_on">
              <span class="progress-step-label">步骤 4</span>
              <ElButton
                class="list-table-action-btn"
                plain
                :disabled="!editingRow.linear_started_on || isStamping(editingRow, 'linear_finish')"
                @click="stamp(editingRow, 'linear_finish')"
              >线性结束</ElButton>
            </template>
            <span v-else class="stamp-done">线性结束 {{ display('linear_finished_on') }}</span>
          </div>
        </div>
        <span v-else-if="!canEdit" class="drawer-readonly">
          {{ display(field.key) }}
          <span v-if="field.key === 'mrna_type' && editingRow?.type_mismatch" class="type-mismatch">不一致</span>
        </span>
        <div v-else-if="field.key === 'lipid' && editingRow" class="lipid-editor">
          <ElSelect :model-value="lipidChoice" clearable placeholder="选择脂质体" @change="pickLipid">
            <ElOption v-for="item in lipidPresets" :key="item" :label="item" :value="item" />
            <ElOption label="其他" value="其他" />
          </ElSelect>
          <ElInput
            v-if="lipidChoice === '其他'"
            :model-value="lipidCustom"
            clearable
            placeholder="手填脂质体名称"
            @update:model-value="setCustomLipid"
            @keydown.enter="blurCustomInput"
            @blur="saveCustomLipid"
          />
        </div>
        <div v-else-if="field.key === 'mrna_type' && editingRow" class="mrna-cell">
          <ElSelect
            class="mrna-cell-control"
            :model-value="listMrnaChoice(editingRow)"
            clearable
            placeholder="选择mRNA类型"
            @mousedown.capture="markMrnaSelect(editingRow)"
            @focus="markMrnaSelect(editingRow)"
            @visible-change="(visible) => onMrnaVisible(editingRow, visible)"
            @change="(value) => pickListMrna(editingRow, value)"
          >
            <ElOption v-for="item in mrnaTypes" :key="item" :label="item" :value="item" />
            <ElOption label="其他" value="其他" />
          </ElSelect>
          <ElInput
            v-if="listMrnaChoice(editingRow) === '其他'"
            class="mrna-cell-control"
            :model-value="listMrnaCustom(editingRow)"
            clearable
            placeholder="手填mRNA类型"
            @update:model-value="(value) => setListMrnaCustom(editingRow, value)"
            @keydown.enter="blurCustomInput"
            @blur="saveListCustomMrna(editingRow)"
            @clear="saveListCustomMrna(editingRow)"
          />
          <span v-if="editingRow.type_mismatch" class="type-mismatch">不一致</span>
        </div>
        <WorkbenchDrawerField
          v-else-if="editingRow && editableKeys.has(field.key)"
          :field="field"
          :value="editingRow[field.key]"
          :kind="field.options ? 'select' : field.multiline ? 'textarea' : 'text'"
          :options="field.options"
          :filterable="field.key === 'status'"
          :clearable="field.key === 'project_level'"
          @input="editingRow[field.key] = $event"
          @change="editingRow[field.key] = $event; saveManual(field.key)"
          @blur="saveManual(field.key)"
        />
        <span v-else class="drawer-readonly">{{ display(field.key) }}</span>
      </template>
    </WorkbenchDrawer>
  </div>
</template>

<script>
import { Delete, Plus, View } from '@element-plus/icons-vue'
import { useUserStore } from '@vben/stores'
import {
  ElButton,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElPopover,
  ElSelect,
} from 'element-plus'

import AdvancedOpsBar from '#/components/AdvancedOpsBar.vue'
import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { notifyApiError } from '#/api/errors'
import { LNP_ORDER_EDIT, LNP_ORDER_PAGE, batchSaveLnpOrders, deleteLnpOrder, fetchLnpOrders, pullLnpOrders, saveLnpOrder, stampLnpOrder } from '#/api/molecularLnpOrder'
import {
  WorkbenchDrawer,
  WorkbenchDrawerField,
  WorkbenchDataTable,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderMenu,
  WorkbenchSheet,
  WorkbenchStatusEditor,
  WorkbenchViewToggle,
  workbenchExcelMixin,
  workbenchHeaderMenuMixin,
  useDrawerRouteGuard,
  workbenchRowClickMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { canHold, canManageModule } from '#/utils/molecularManage'
import OrderListCell, { useOrderListDetailSession } from '../OrderListCell.vue'
import { orderListHeaders } from '../orderListHeaders'
import { FIELDS, LNP_ORDER_VIEW_PREFS_KEY, SHEET_COLUMN_ORDER, SHEET_COLUMNS, SHEET_EDITABLE, WORKBENCH_COLUMNS } from './lnpOrderColumns.js'
import { showPrepVolume } from './prepVolumeText.js'

const HEADER_COLUMNS = {
  lnp_order_id: { label: '下单号', type: 'text', values: 'recent' },
  order_kind: { label: '类型', type: 'enum' },
  project_code: { label: '项目编号', type: 'text', values: 'recent', top: { query: 'project_code', kind: 'codes', viaHeader: true } },
  project_level: { label: '项目等级', type: 'enum' },
  target_name: { label: '靶点', type: 'text', values: 'all', search: 'target', top: { query: 'target_name', kind: 'contains', viaHeader: true } },
  owner_name: { label: '项目负责人', type: 'text', top: { query: 'owner_name', viaHeader: true } },
  status: { label: '状态', type: 'enum', top: { query: 'record_status', viaHeader: true } },
  build_started_on: { label: '构建开始', type: 'date' },
  build_finished_on: { label: '构建结束', type: 'date' },
  linear_started_on: { label: '线性开始', type: 'date' },
  linear_finished_on: { label: '线性结束', type: 'date' },
}
const KEYWORD_FIELDS = ['lnp_order_id', 'project_code', 'target_name', 'species', 'antigen_name', 'cage_position']
const STAMP_FIELDS = {
  build_start: 'build_started_on',
  build_finish: 'build_finished_on',
  linear_start: 'linear_started_on',
  linear_finish: 'linear_finished_on',
}

const EDITABLE = [
  'order_kind',
  'project_code',
  'target_name',
  'species',
  'project_level',
  'mrna_type',
  'single_amount',
  'immune_times',
  'cage_position',
  'lipid',
  'other_component',
  'status',
  'antigen_name',
  'gap_note',
]
const STATUSES = [
  '未开始',
  '策略构建中',
  '策略构建完成',
  '构建中',
  '构建完成',
  '有质粒',
  '线性中',
  '线性完成',
  'mRNA部分制备完成',
  'mRNA制备完成',
]
const LEVELS = ['普通', '加急']
const MRNA_TYPES = ['mRNA', 'mRNA加尾', 'mRNA-3340', 'mRNA加尾-3340', 'CircRNA', 'saRNA']
const LIPID_PRESETS = ['ALC', 'SM102', 'Z1', 'Z2']

export default {
  name: 'LnpOrderList',
  listFilterKey: 'lnpOrderList',
  mixins: [
    listTableLockMixin,
    listPageMixin,
    workbenchRowClickMixin,
    { mixins: [workbenchExcelMixin] },
    workbenchHeaderMenuMixin,
    orderListHeaders('lnp-order', HEADER_COLUMNS, {}, KEYWORD_FIELDS),
  ],
  workbenchFields: FIELDS,
  workbenchApi: {
    saveBatch: batchSaveLnpOrders,
    errors: { save: { default: '保存失败' } },
  },
  workbenchSheet: { columns: SHEET_COLUMNS, order: SHEET_COLUMN_ORDER },
  components: {
    AdvancedOpsBar,
    WorkbenchDataTable,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderMenu,
    ElButton,
    ElInput,
    ElOption,
    ElPopover,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchRowActionGroup,
    WorkbenchTableCard,
    ElSelect,
    WorkbenchDrawer,
    WorkbenchDrawerField,
    WorkbenchSheet,
    WorkbenchStatusEditor,
    WorkbenchViewToggle,
    OrderListCell,
  },
  setup() {
    useDrawerRouteGuard()
    const detailSession = useOrderListDetailSession()
    return { Delete, Plus, View, detailSession }
  },
  data() {
    return {
      loading: false,
      creating: false,
      pulling: false,
      deletingId: null,
      stamping: '',
      lipidCustom: '',
      lipidOther: false,
      listMrnaUi: {},
      mrnaQueued: {},
      pendingSaves: new Map(),
      saveFailed: false,
      navigationSeq: 0,
      mrnaSelectOpenId: null,
      mrnaBlurWaitingId: null,
      list: [],
      total: 0,
      drawerVisible: false,
      editingRow: null,
      manualSnapshot: {},
      editableKeys: new Set(EDITABLE),
      statuses: STATUSES,
      levels: LEVELS,
      mrnaTypes: MRNA_TYPES,
      lipidPresets: LIPID_PRESETS,
      excelRowSelectKey: 'id',
      sheetPinFirstKey: 'lnp_order_id',
      viewPrefsStorageKey: LNP_ORDER_VIEW_PREFS_KEY,
      showAdvancedOps: false,
      rowBaselines: new Map(),
    }
  },
  computed: {
    canEdit() {
      const info = useUserStore().userInfo
      return hasAccessCode(info, LNP_ORDER_PAGE) && (hasAccessCode(info, LNP_ORDER_EDIT) || this.canManage)
    },
    canManage() {
      return canManageModule(useUserStore().userInfo, 'molecular.lnp.manage')
    },
    canRecord() {
      return canHold(useUserStore().userInfo, 'molecular.lnp_order.manage', 'molecular.lnp.manage')
    },
    workbenchColumns() {
      const columns = Array.isArray(WORKBENCH_COLUMNS) ? WORKBENCH_COLUMNS : []
      return this.canRecord ? columns : columns.filter((column) => column.key !== 'actions')
    },
    lipidChoice() {
      if (this.lipidOther) return '其他'
      const lipid = String(this.editingRow?.lipid || '')
      if (!lipid) return ''
      if (this.lipidPresets.includes(lipid)) return lipid
      return '其他'
    },
    drawerMeta() {
      const row = this.editingRow
      if (!row) return ''
      return [row.order_kind, row.target_name, row.species].filter(Boolean).join(' · ')
    },
    editorSections() {
      return [
        {
          title: '工单信息',
          fields: [
            { key: 'library_no', label: '库编号' },
            { key: 'order_kind', label: '类型', options: ['常规', '冲击'] },
            { key: 'status', label: '状态', options: this.statuses },
            { key: 'project_code', label: '项目编号' },
            { key: 'project_level', label: '项目等级', options: this.levels },
            { key: 'target_name', label: '靶点' },
            { key: 'owner_name', label: '项目负责人' },
            { key: 'progress', label: '进度', wide: true },
          ],
        },
        {
          title: '下单详情',
          fields: [
            { key: 'species', label: '种属' },
            { key: 'mrna_type', label: 'mRNA类型' },
            { key: 'antigen_name', label: '抗原', wide: true, multiline: true },
            { key: 'cage_position', label: '笼位', wide: true, multiline: true },
          ],
        },
        {
          title: '数量与说明',
          fields: [
            { key: 'single_amount', label: '单次LNP需求量' },
            { key: 'immune_times', label: '免疫次数' },
            { key: 'mrna_total', label: 'mRNA需求总量' },
            { key: 'lnp_prep_volume', label: 'LNP定容体积' },
            { key: 'adjuvant_name', label: '佐剂' },
            { key: 'lipid', label: '脂质体' },
            { key: 'other_component', label: '其它添加组分', wide: true, multiline: true },
            { key: 'gap_note', label: '说明', wide: true, multiline: true },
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
    showPrepVolume,
    async prepareRouteLeave() {
      if (this.detailSession && !this.detailSession.canLeave()) return false
      if (this.creating || this.pulling || this.deletingId || this.stamping) {
        ElMessage.warning('操作正在处理，请完成后再切页')
        return false
      }
      if (this.saveFailed || !await this.flushViewEdits()) {
        ElMessage.warning('仍有修改未保存，请处理后再切页')
        return false
      }
      return true
    },
    finishRouteLeave() {
      this.showAdvancedOps = false
      this.navigationSeq += 1
      this.drawerVisible = false
      this.editingRow = null
      this.mrnaSelectOpenId = null
      this.mrnaBlurWaitingId = null
    },
    display(key) {
      const value = this.editingRow?.[key]
      if (key === 'lnp_prep_volume') return showPrepVolume(value)
      return value == null || value === '' ? '—' : value
    },
    rowClassName() {
      return ''
    },
    linearStartBlocked(row) {
      return Boolean(row?.build_started_on && !row?.build_finished_on)
    },
    isStamping(row, action) {
      return this.stamping === `${row?.id}:${action}`
    },
    statusTone(status) {
      const text = String(status || '')
      if (text === '有质粒') return 'warning'
      if (text.includes('完成')) return 'success'
      if (text.includes('中')) return 'primary'
      return 'info'
    },
    async changePage(page, limit = this.listQuery.limit) {
      const seq = ++this.navigationSeq
      if (!await this.flushViewEdits() || seq !== this.navigationSeq) return false
      Object.assign(this.listQuery, { page, limit })
      return this.getList({ flushEditor: false })
    },
    async getList(options = {}) {
      if (options.flushEditor !== false && !(await this.flushViewEdits())) return false
      const previous = this.list
      const loaded = await this.loadListPage(fetchLnpOrders, '加载 LNP 下单失败', options)
      if (loaded && this.sheetRange && (!options.silent || previous.some((row, index) => row.id !== this.list[index]?.id))) {
        this.clearSheetRange()
      }
      return loaded
    },
    onPageLoaded(data) {
      this.listQuery.page = data?.page || this.listQuery.page
      this.rememberBaselines()
      if (!this.pendingSaves.size) this.listMrnaUi = {}
      if (this.editingRow?.id) {
        const fresh = this.list.find((item) => item.id === this.editingRow.id)
        if (fresh) this.syncEditingOrder(fresh)
        else if (!this.dirtyKeys().length && !this.pendingSaves.size) {
          this.drawerVisible = false
          this.editingRow = null
        } else {
          ElMessage.warning('当前记录已不在列表中，仍保留未保存的修改')
        }
      }
    },
    updateListRow(order) {
      if (!order?.id) return
      if (this.viewMode === 'excel' && typeof this.patchExistingListRow === 'function') {
        this.patchExistingListRow(order)
        return
      }
      const index = this.list.findIndex((item) => item.id === order.id)
      if (index < 0) return
      this.list.splice(index, 1, { ...this.list[index], ...order })
    },
    hasCellSelection(event) {
      const selection = event?.view?.getSelection()
      return selection && !selection.isCollapsed && selection.containsNode(event.target, true)
    },
    async openDrawer(row, _column, event) {
      if (event && (this.workbenchRowClickIgnored(event) || this.hasCellSelection(event))) return
      const seq = ++this.navigationSeq
      if (this.drawerVisible && this.editingRow?.id === row.id) return
      const sheetBusy = this.pendingSheetOps?.size || this.sheetEditOriginal
      if (this.drawerVisible || this.pendingSaves?.size || sheetBusy) {
        if (!(await this.flushViewEdits()) || seq !== this.navigationSeq) return
        row = this.list.find((item) => item.id === row.id)
        if (!row) return
      }
      this.applyOrder(row)
      this.drawerVisible = true
    },
    async closeOrder(done) {
      const seq = ++this.navigationSeq
      if (!(await this.flushViewEdits()) || seq !== this.navigationSeq) return
      done()
      this.editingRow = null
    },
    discardDraft() {
      if (this.pendingSaves.size) return
      ++this.navigationSeq
      this.saveFailed = false
      this.drawerVisible = false
      this.editingRow = null
      this.listMrnaUi = {}
      this.getList()
    },
    dirtyKeys() {
      if (!this.canEdit || !this.editingRow) return []
      return EDITABLE.filter((key) => String(this.editingRow[key] ?? '') !== String(this.manualSnapshot[key] ?? ''))
    },
    async flushOrderEdits() {
      // 自定义输入框的 blur 可能还在等待下拉收起，不能在翻页时清空它的草稿。
      if (this.canEdit) {
        for (const row of this.list) {
          if (this.listMrnaUi[row.id]?.dirty) this.commitCustomMrna(row)
        }
        // 先等已失焦的保存；否则同一格失败后可能在切行时被无提示重发。
        if (this.pendingSaves.size && !await this.waitForSaves()) return false
        for (const key of this.dirtyKeys()) {
          if (key === 'lipid' && this.lipidOther) this.saveCustomLipid()
          else this.saveManual(key)
        }
      }
      return await this.waitForSaves() && !this.dirtyKeys().length
    },
    async waitForSaves() {
      while (this.pendingSaves.size) {
        const results = await Promise.all([...this.pendingSaves.values()])
        if (results.includes(false)) return false
      }
      return true
    },
    applyOrder(order) {
      const next = { ...order }
      this.editingRow = next
      this.saveFailed = false
      this.syncLipidChoice(next.lipid)
      this.manualSnapshot = Object.fromEntries(EDITABLE.map((key) => [key, next[key] ?? '']))
      this.updateListRow(next)
    },
    syncEditingOrder(order, savedKey = null, sentValue = undefined) {
      this.updateListRow(order)
      if (!this.editingRow || this.editingRow.sample || this.editingRow.id !== order.id) return
      const next = { ...this.editingRow, ...order }
      for (const key of EDITABLE) {
        const currentVal = this.editingRow[key] ?? ''
        const snapVal = this.manualSnapshot[key] ?? ''
        if (!(key in order)) continue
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
      if (next.lipid !== this.editingRow.lipid || (savedKey === 'lipid' && next.lipid === order.lipid)) {
        this.syncLipidChoice(next.lipid)
      }
      this.editingRow = next
    },
    shiftEditor(step) {
      const next = this.list[this.editorIndex + step]
      if (next) return this.openDrawer(next)
    },
    async pullOrders() {
      if (!this.canRecord || this.pulling) return
      this.pulling = true
      try {
        if (!(await this.flushViewEdits())) return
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
      if (!this.canEdit || this.creating) return
      this.creating = true
      const seq = ++this.navigationSeq
      try {
        if (!(await this.flushViewEdits()) || seq !== this.navigationSeq) return
        const saved = await saveLnpOrder({})
        await this.getList()
        if (seq !== this.navigationSeq || this.dirtyKeys().length) return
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
    saveManual(key) {
      const row = this.editingRow
      if (!this.canEdit || !row?.id || !this.editableKeys.has(key)) return
      return this.saveOrderField(row, key, row[key] ?? '')
    },
    saveOrderField(row, key, value, fromBaseline = false) {
      const allowed = key === 'remark' ? this.canManage : (this.canEdit && this.editableKeys.has(key))
      if (!allowed || !row?.id) return false
      const id = row.id
      const pending = this.pendingSaves.get(id)
      const drawer = this.editingRow?.id === id
      const snapshot = drawer ? this.manualSnapshot : row
      const confirmed = fromBaseline ? this.baselineValue(id, key) : undefined
      const unchanged = confirmed !== undefined ? confirmed : (snapshot[key] ?? '')
      if (pending?.field === key && pending.value === value) return pending
      if (!pending && confirmed === undefined && !fromBaseline && String(value) === String(unchanged)) return
      if (!pending && confirmed !== undefined && String(value) === String(confirmed)) return
      if (drawer && !fromBaseline) this.editingRow[key] = value
      // 同一行的响应包含整条记录。串行写入，让后一次修改以已确认的值为基线。
      const save = Promise.resolve(pending).then(async (previousOk) => {
        const current = this.list.find((item) => item.id === id) || row
        const live = fromBaseline ? this.baselineValue(id, key) : undefined
        const expected = live !== undefined ? live : ((drawer ? snapshot : current)[key] ?? '')
        if (String(value) === String(expected)) return previousOk !== false
        try {
          const saved = await saveLnpOrder({ id, [key]: value, _expected: { [key]: expected } })
          if (saved?.id !== id) throw new Error('保存结果与当前记录不匹配')
          this.noteBaseline(saved)
          const statusChanged = current.status !== saved.status
          if (!fromBaseline && drawer && snapshot === this.manualSnapshot) this.syncEditingOrder(saved, key, value)
          else this.syncEditingOrder(saved)
          if (key === 'mrna_type' && this.mrnaQueued[id] === value && this.listMrnaUi[id]?.custom === value) {
            this.clearListMrnaPending(id)
          }
          if (drawer && !this.dirtyKeys().length) this.saveFailed = false
          this.refreshAfterSave(...new Set(statusChanged ? [key, 'status'] : [key]))
          return previousOk !== false
        } catch (error) {
          if (fromBaseline) {
            const baseline = this.rowBaselines.get(id)
            if (baseline && key in baseline && this.list.includes(row)
              && !this.sheetEditRecordFor?.(row, key) && (row[key] ?? '') === value) {
              row[key] = baseline[key]
            }
          } else if (drawer && snapshot === this.manualSnapshot) this.saveFailed = true
          notifyApiError(error, { messages: { default: '保存失败' } })
          return false
        }
      }).finally(() => {
        if (this.pendingSaves.get(id) === save) this.pendingSaves.delete(id)
      })
      this.pendingSaves.set(id, Object.assign(save, { field: key, value }))
      return save
    },
    baselineValue(id, key) {
      const base = this.rowBaselines?.get(id)
      if (!base || !Object.prototype.hasOwnProperty.call(base, key)) return undefined
      return base[key] ?? ''
    },
    rememberBaselines() {
      if (!this.rowBaselines) return
      for (const row of this.list || []) {
        if (!row?.id || this.pendingSaves?.has(row.id)) continue
        this.rowBaselines.set(row.id, { ...row })
      }
    },
    noteBaseline(saved) {
      if (!saved?.id || !this.rowBaselines) return
      const prev = this.rowBaselines.get(saved.id) || {}
      this.rowBaselines.set(saved.id, { ...prev, ...saved })
    },
    async refreshAfterSave(...fields) {
      const { keyword, sort_field } = this.listQuery
      const affectsQuery = fields.some((key) => this.headerFilterState(key) || sort_field === key)
      const affectsKeyword = Boolean(keyword?.trim()) && fields.some((key) => KEYWORD_FIELDS.includes(key))
      if (!affectsQuery && !affectsKeyword) return
      return this.getList({ flushEditor: false })
    },
    async flushViewEdits() {
      if (typeof this.sheetEl === 'function' && typeof this.flushPendingSheetEdits === 'function'
        && !(await this.flushPendingSheetEdits())) return false
      return this.flushOrderEdits()
    },
    async toggleViewMode() {
      if (!(await this.flushViewEdits())) return
      this.navigationSeq += 1
      this.drawerVisible = false
      this.editingRow = null
      this.mrnaSelectOpenId = null
      this.mrnaBlurWaitingId = null
      this.viewMode = this.viewMode === 'excel' ? 'workbench' : 'excel'
    },
    async resetSheetColumnOrder() {
      if (this.viewMode !== 'excel') {
        this.$refs.workbenchTable?.resetColumnOrder()
        return
      }
      if (!(await this.flushViewEdits())) return
      this.resetSheetColumns()
    },
    sheetCellLockReason(_row, key) {
      if (!SHEET_EDITABLE.has(key)) return this.sheetReadonlyLockReason(key) || '这一列不能在表格里改'
      if (!this.canEdit) return '你没有编辑权限'
      return ''
    },
    sheetFormatter(column) {
      if (column.key === 'lnp_prep_volume') return this.formatSheetCellValue
      return workbenchExcelMixin.methods.sheetFormatter.call(this, column)
    },
    sheetDirectTextValue(row, key) {
      if (key === 'lnp_prep_volume') return showPrepVolume(row?.lnp_prep_volume)
      return workbenchExcelMixin.methods.sheetDirectTextValue.call(this, row, key)
    },
    coerceSheetValue(key, value, row) {
      if (key === 'mrna_type' || key === 'lipid') {
        const text = String(value ?? '').trim()
        if (text === '其他') return { ok: false, reason: key === 'mrna_type' ? 'mrna_other' : 'lipid_other' }
      }
      return workbenchExcelMixin.methods.coerceSheetValue.call(this, key, value, row)
    },
    sheetValidationExtraMessage(_key, reason) {
      if (reason === 'mrna_other') return 'mRNA类型请直接填写名称，不要写「其他」'
      if (reason === 'lipid_other') return '脂质体请直接填写名称，不要写「其他」'
      return ''
    },
    persistRow(row, key) {
      if (!row?.id) return null
      return this.saveOrderField(row, key, row[key] ?? '', true)
    },
    persistRowValue(row, key, value) {
      row[key] = value
      return this.persistRow(row, key)
    },
    saveSheetCells(cells, options) {
      const task = workbenchExcelMixin.methods.saveSheetCells.call(this, cells, options)
      if (this.pendingSheetOps) {
        this.pendingSheetOps.add(task)
        task.finally(() => this.pendingSheetOps.delete(task))
      }
      return task
    },
    applySheetPasteSaved(saved, fields) {
      this.noteBaseline(saved)
      this.patchExistingListRow?.(saved, fields)
      if (this.editingRow?.id === saved?.id) this.syncEditingOrder(saved)
    },
    listMrnaChoice(row) {
      const ui = this.listMrnaUi[row?.id]
      if (ui?.other) return '其他'
      const kind = String(row?.mrna_type || '')
      if (!kind) return ''
      if (this.mrnaTypes.includes(kind)) return kind
      return '其他'
    },
    listMrnaCustom(row) {
      const ui = this.listMrnaUi[row?.id]
      if (ui?.other) return ui.custom ?? ''
      const kind = String(row?.mrna_type || '')
      if (!kind || this.mrnaTypes.includes(kind)) return ''
      return kind
    },
    setListMrnaPending(id, custom) {
      this.listMrnaUi = { ...this.listMrnaUi, [id]: { other: true, custom } }
    },
    clearListMrnaPending(id) {
      if (!this.listMrnaUi[id]) return
      const next = { ...this.listMrnaUi }
      delete next[id]
      this.listMrnaUi = next
    },
    setListMrnaCustom(row, value) {
      if (!this.canEdit || !row?.id) return
      this.setListMrnaPending(row.id, value ?? '')
      this.listMrnaUi[row.id].dirty = true
    },
    markMrnaSelect(row) {
      if (!row?.id) return
      this.mrnaSelectOpenId = row.id
    },
    onMrnaVisible(row, visible) {
      if (!row?.id) return
      if (visible) {
        this.mrnaSelectOpenId = row.id
        return
      }
      if (this.mrnaSelectOpenId === row.id) this.mrnaSelectOpenId = null
      if (this.mrnaBlurWaitingId !== row.id) return
      this.mrnaBlurWaitingId = null
      if (this.listMrnaChoice(row) !== '其他') return
      this.commitCustomMrna(row)
    },
    pickListMrna(row, value) {
      if (!this.canEdit || !row?.id) return
      this.mrnaBlurWaitingId = null
      if (value === '其他') {
        const shown = String(row.mrna_type || '')
        const custom = this.mrnaTypes.includes(shown) ? '' : shown
        this.setListMrnaPending(row.id, custom)
        return
      }
      this.clearListMrnaPending(row.id)
      this.enqueueMrnaSave(row, value || '')
    },
    saveListCustomMrna(row) {
      if (!this.canEdit || !row?.id) return
      setTimeout(() => {
        if (this.mrnaSelectOpenId === row.id) {
          this.mrnaBlurWaitingId = row.id
          return
        }
        this.commitCustomMrna(row)
      }, 0)
    },
    commitCustomMrna(row) {
      if (!this.canEdit || !row?.id) return
      const ui = this.listMrnaUi[row.id]
      if (!ui?.dirty) return
      const text = String(ui.custom ?? '').trim()
      if (!text || this.mrnaTypes.includes(text)) this.clearListMrnaPending(row.id)
      else this.setListMrnaPending(row.id, text)
      this.enqueueMrnaSave(row, text)
    },
    enqueueMrnaSave(row, value) {
      if (!this.canEdit || !row?.id) return
      this.mrnaQueued[row.id] = value
      return this.saveOrderField(row, 'mrna_type', value)
    },
    blurCustomInput(event) {
      if (!event.isComposing && event.keyCode !== 229) event.target.blur()
    },
    syncLipidChoice(value) {
      const text = String(value ?? '')
      this.lipidOther = Boolean(text) && !this.lipidPresets.includes(text)
      this.lipidCustom = this.lipidOther ? text : ''
    },
    setCustomLipid(value) {
      if (!this.canEdit || !this.editingRow || !this.lipidOther) return
      this.lipidCustom = value ?? ''
      // 与普通输入共用行草稿，Esc 或切行即使先于 blur 也能补存。
      this.editingRow.lipid = this.lipidCustom
    },
    pickLipid(value) {
      if (!this.canEdit || !this.editingRow) return
      if (value === '其他') {
        const current = String(this.editingRow.lipid || '')
        this.lipidCustom = this.lipidPresets.includes(current) ? '' : current
        this.lipidOther = true
        return
      }
      this.lipidOther = false
      this.lipidCustom = ''
      this.editingRow.lipid = value || ''
      this.saveManual('lipid')
    },
    saveCustomLipid() {
      if (!this.canEdit || !this.editingRow || !this.lipidOther) return
      if (!this.lipidCustom && this.lipidPresets.includes(this.editingRow.lipid)) return
      const text = String(this.lipidCustom || '').trim()
      this.editingRow.lipid = text
      this.syncLipidChoice(text)
      return this.saveManual('lipid')
    },
    async deleteRow(row) {
      if (!this.canRecord || !row?.id || this.deletingId) return
      const seq = this.navigationSeq
      try {
        await ElMessageBox.confirm(
          `确认删除 ${row.lnp_order_id || '这一张'}？只删这一张下单，不能恢复。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      if (seq !== this.navigationSeq) return
      this.deletingId = row.id
      try {
        await deleteLnpOrder(row.id)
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
    async stamp(row, action) {
      if (!this.canRecord || !row?.id || this.stamping) return
      const key = `${row.id}:${action}`
      this.stamping = key
      try {
        if (!(await this.flushViewEdits())) return
        const saved = await stampLnpOrder({ id: row.id, action })
        this.noteBaseline(saved)
        this.syncEditingOrder(saved)
        return this.refreshAfterSave(STAMP_FIELDS[action], 'status')
      } catch (error) {
        notifyApiError(error, { messages: { default: '记录日期失败' } })
      } finally {
        if (this.stamping === key) this.stamping = ''
      }
    },
    saveStatus(row, value) {
      if (!this.canEdit || !row?.id) return
      return this.saveOrderField(row, 'status', value)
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

.stamp-cell {
  display: inline-flex;
  flex-wrap: nowrap;
  gap: 6px;
  align-items: center;
  justify-content: center;
  width: 100%;
  white-space: nowrap;
}

.drawer-progress {
  display: grid;
  width: 100%;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.progress-step {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 10px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.progress-step.is-done {
  background: var(--el-color-success-light-9);
  border-color: var(--el-color-success-light-5);
}

.progress-step-label {
  flex: none;
  font-size: 12px;
  font-weight: 500;
  color: var(--el-text-color-secondary);
}

.progress-step.is-done .progress-step-label {
  color: var(--el-color-success);
}

.drawer-progress :deep(.el-button) {
  margin-left: 0;
}

.drawer-record-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.unsaved-hint {
  color: var(--el-color-warning);
  font-size: 12px;
}

.lipid-editor,
.mrna-cell {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  min-width: 0;
}

.mrna-list-cell {
  flex-direction: row;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}

.mrna-list-cell > span:first-child {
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

.mrna-cell-control {
  width: 100%;
  max-width: 100%;
  min-width: 0;
}

.mrna-trigger {
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  color: var(--el-color-primary);
  cursor: pointer;
  user-select: text;
  font-size: 13px;
  font-weight: 500;
  line-height: 20px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stamp-done {
  color: var(--el-text-color-regular);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

@media (max-width: 520px) {
  .drawer-progress {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
