<template>
  <div class="workbench-list-page blocking-page" :class="{ 'is-list-table-locked': !detail && listTableLocked }">
    <WorkbenchPageHeader
      title="阻断实验"
      :subtitle="detail ? '' : '点击项目编号查看项目，点击行或「详情」查看阻断记录。'"
      :total="detail || loading || listFailed ? undefined : total"
    >
      <el-button v-if="detail" :disabled="saving || savingMaterials || savingBoard" @click="closeDetail">返回列表</el-button>
    </WorkbenchPageHeader>

    <div v-if="!detail" class="filter-strip list-filter-controls blocking-filters">
      <div class="filter-row">
        <el-input
          v-model="listQuery.project_code"
          v-bind="headerTop('project_code', '项目编号 / 实验号')"
          title="多个编号用逗号、顿号或空格分隔"
          :prefix-icon="Search"
          clearable
          @keyup.enter="handleFilter"
          @clear="handleFilter"
        />
        <WorkbenchTargetFilter
          v-model="listQuery.target_name"
          v-bind="headerTop('target_name', '靶点')"
          :search="fetchBlockingRecordedTargets"
          @change="handleFilter"
        />
        <ListFilterSelect v-model="listQuery.titer_owner" v-bind="headerTop('titer_owners', '效价负责人')" clearable filterable @change="handleFilter">
          <el-option v-for="name in ownerOptions" :key="name" :label="name" :value="name" />
        </ListFilterSelect>
        <el-date-picker
          v-model="listQuery.bloodCollectionRange"
          type="daterange"
          range-separator="至"
          start-placeholder="采血起始"
          end-placeholder="采血截止"
          value-format="YYYY-MM-DD"
          @change="handleFilter"
        />
      </div>
      <div class="filter-actions list-filter-actions">
        <button
          type="button"
          class="list-advanced-trigger"
          :class="{ 'is-active': showAdvancedFilters || advancedFilterCount }"
          :aria-expanded="showAdvancedFilters"
          :title="advancedFilterTitle"
          :aria-label="advancedFilterTitle"
          @click="showAdvancedFilters = !showAdvancedFilters"
        >
          <el-icon class="advanced-trigger-icon" :class="{ 'is-expanded': showAdvancedFilters }"><ArrowDown /></el-icon>
          <span v-if="advancedFilterCount" class="advanced-count">{{ advancedFilterCount }}</span>
        </button>
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
        <el-button class="list-filter-action-button" type="primary" :icon="Search" title="右键清空筛选" @click="handleFilter" @contextmenu.prevent="resetFilter">查询</el-button>
        <el-button class="list-filter-action-button" :icon="Refresh" @click="resetFilter">重置</el-button>
      </div>
      <div v-if="showAdvancedFilters" class="filter-row advanced-filters">
        <ListFilterSelect v-model="listQuery.assay_method" v-bind="headerTop('assay_method', '检测方法')" clearable filterable @change="handleFilter">
          <el-option label="FACS" value="__facs__" />
          <el-option label="ELISA" value="__elisa__" />
          <el-option label="FACS+ELISA" value="__facs_elisa__" />
          <el-option v-for="item in assayMethods" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
        <ListFilterSelect v-model="listQuery.immune_owner" v-bind="headerTop('immune_owner', '免疫负责人')" clearable filterable @change="handleFilter">
          <el-option v-for="name in immuneOwnerOptions" :key="name" :label="name" :value="name" />
        </ListFilterSelect>
        <ListFilterSelect v-model="listQuery.serum_status" v-bind="headerTop('serum_status', '血清状态')" clearable @change="handleFilter">
          <el-option v-for="item in serumStatusOptions" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
        <ListFilterSelect v-model="listQuery.priority" v-bind="headerTop('priority', '优先级')" clearable @change="handleFilter">
          <el-option v-for="item in priorityOptions" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
      </div>
      <span v-if="optionsFailed" role="alert" class="text-secondary">
        部分筛选选项加载失败。<el-button link type="primary" @click="loadOptions">重试</el-button>
      </span>
    </div>

    <div v-if="!detail && listFailed" class="filter-strip text-secondary" role="alert">
      阻断实验列表加载失败。
      <el-button plain :loading="loading" @click="getList">重新加载</el-button>
    </div>
    <WorkbenchTableCard
      v-show="!detail && !listFailed"
      class="table-card"
      :query="listQuery"
      :total="total"
      :page-sizes="[20, 50, 100, 200, 500]"
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <div ref="listTableBody" class="list-table-body">
      <el-table
        v-loading="loading"
        :height="listTableHeight"
        :data="list"
        row-key="id"
        border
        stripe
        fit
        highlight-current-row
        size="large"
        class="list-data-table blocking-list"
        style="width: 100%"
        :empty-text="loading ? '加载中…' : filtered ? '没有符合筛选条件的阻断记录' : '还没有选鼠确定的阻断实验'"
        :header-cell-class-name="headerCellClassName"
        @header-click="onTableHeaderClick"
        @row-click="openDetail"
      >
        <el-table-column column-key="project_code" prop="project_code" label="项目编号" fixed="left" align="left" min-width="132" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="项目编号" v-bind="headerMenuStates.project_code" /></template>
          <template #default="{ row }">
            <button
              v-if="row.project_code && row.project_id != null && row.project_id !== ''"
              type="button"
              class="list-code-text is-clickable"
              @click.stop="openProject(row)"
            >{{ row.project_code }}</button>
            <span v-else>{{ row.project_code || '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column column-key="target_name" prop="target_name" label="靶点" min-width="100" align="center" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="靶点" v-bind="headerMenuStates.target_name" /></template>
        </el-table-column>
        <el-table-column prop="cage_position" label="笼位" min-width="110" align="center" show-overflow-tooltip />
        <el-table-column column-key="blood_collection_date" prop="blood_collection_date" label="采血日期" width="120" align="center">
          <template #header><WorkbenchHeaderLabel label="采血日期" v-bind="headerMenuStates.blood_collection_date" /></template>
        </el-table-column>
        <el-table-column column-key="mouse_count" prop="mouse_count" label="只数" width="76" align="center">
          <template #header><WorkbenchHeaderLabel label="只数" v-bind="headerMenuStates.mouse_count" /></template>
        </el-table-column>
        <el-table-column column-key="assay_method" prop="assay_method" label="检测方法" min-width="120" align="center" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="检测方法" v-bind="headerMenuStates.assay_method" /></template>
        </el-table-column>
        <el-table-column column-key="facs_plate_count" prop="facs_plate_count" label="FACS" width="86" align="center">
          <template #header><WorkbenchHeaderLabel label="FACS" v-bind="headerMenuStates.facs_plate_count" /></template>
        </el-table-column>
        <el-table-column column-key="elisa_plate_count" prop="elisa_plate_count" label="ELISA" width="90" align="center">
          <template #header><WorkbenchHeaderLabel label="ELISA" v-bind="headerMenuStates.elisa_plate_count" /></template>
        </el-table-column>
        <el-table-column column-key="immune_owner" prop="immune_owner" label="免疫负责人" min-width="124" align="center" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="免疫负责人" v-bind="headerMenuStates.immune_owner" /></template>
        </el-table-column>
        <el-table-column column-key="titer_owners" label="效价负责人" min-width="124" align="center" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="效价负责人" v-bind="headerMenuStates.titer_owners" /></template>
          <template #default="{ row }">{{ ownersText(row) }}</template>
        </el-table-column>
        <el-table-column column-key="test_dates" label="检测日期" min-width="120" align="center" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="检测日期" v-bind="headerMenuStates.test_dates" /></template>
          <template #default="{ row }">{{ datesText(row) }}</template>
        </el-table-column>
        <el-table-column column-key="serum_status" prop="serum_status" label="血清状态" min-width="110" align="center" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="血清状态" v-bind="headerMenuStates.serum_status" /></template>
        </el-table-column>
        <el-table-column column-key="priority" prop="priority" label="优先级" width="98" align="center" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="优先级" v-bind="headerMenuStates.priority" /></template>
        </el-table-column>
        <el-table-column column-key="remark" prop="remark" label="备注" min-width="160" align="center" show-overflow-tooltip>
          <template #header><WorkbenchHeaderLabel label="备注" v-bind="headerMenuStates.remark" /></template>
        </el-table-column>
        <el-table-column label="操作" fixed="right" width="152" align="center" class-name="blocking-actions">
          <template #default="{ row }">
            <WorkbenchRowActionGroup>
              <el-button class="list-table-action-btn" type="primary" plain :icon="Document" @click.stop="openDetail(row)">详情</el-button>
              <el-button class="list-table-action-btn" type="warning" plain :icon="DataAnalysis" @click.stop="goSequencing(row)">测序</el-button>
            </WorkbenchRowActionGroup>
          </template>
        </el-table-column>
      </el-table>
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-if="!detail && !listFailed" v-bind="headerMenuBind" />

    <div v-if="detail" v-loading="detailLoading" class="detail-wrap">
      <section class="conclusion-section">
        <h2 class="plate-title">上传原始数据</h2>
        <el-upload
          class="raw-upload"
          action=""
          drag
          multiple
          :show-file-list="false"
          :disabled="!canUploadFiles"
          :http-request="uploadRawFile"
        >
          <div class="raw-upload-text">拖拽或点击上传</div>
        </el-upload>
        <div v-if="fileList.length" class="raw-file-list">
          <button
            v-for="file in fileList"
            :key="file.id"
            type="button"
            class="raw-file"
            @click="downloadRaw(file)"
          >
            {{ file.file_name }}
          </button>
        </div>
        <p v-else class="raw-empty">还没有原始数据</p>
      </section>

      <section class="conclusion-section">
        <div class="assay-checks">
          <el-checkbox :model-value="board.facs" :disabled="!canEdit || savingBoard" @change="toggleAssay('facs', $event)">
            FACS
          </el-checkbox>
          <el-checkbox :model-value="board.elisa" :disabled="!canEdit || savingBoard" @change="toggleAssay('elisa', $event)">
            ELISA
          </el-checkbox>
        </div>
      </section>

      <section class="plate-section">
        <div class="conclusion-head">
          <h2 class="plate-title">阻断实验板管理</h2>
          <div class="plate-actions">
            <el-button plain :disabled="!canEdit || savingBoard" @click="addPlate('facs')">加 FACS 板</el-button>
            <el-button plain :disabled="!canEdit || savingBoard" @click="addPlate('elisa')">加 ELISA 板</el-button>
          </div>
        </div>
        <template v-for="kind in boardKinds" :key="kind.key">
          <div v-if="board[kind.key]" class="assay-plates">
            <article v-for="(item, index) in board[kind.plates]" :key="`${kind.key}-${index}`" class="plate-block">
              <div class="conclusion-head">
                <h3 class="material-title">{{ kind.label }} 板 {{ index + 1 }}</h3>
                <el-button v-if="canEdit" link type="primary" :disabled="savingBoard" @click="removePlate(kind.key, index)">
                  删除
                </el-button>
              </div>
              <div class="plate-scroll">
                <table class="blocking-plate">
                  <thead>
                    <tr>
                      <th class="row-label" />
                      <th v-for="(column, columnIndex) in plate.columns" :key="columnIndex">{{ column.dilution }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in plate.rows" :key="`${kind.key}-${index}-${row.label}`">
                      <th class="row-label">{{ row.label }}</th>
                      <td v-for="(well, wellIndex) in row.wells" :key="`${row.label}-${wellIndex}`">{{ well.name }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div class="plate-raw">
                <h3 class="material-title">原始数据</h3>
                <div v-if="filesFor(item).length" class="raw-file-list">
                  <button
                    v-for="file in filesFor(item)"
                    :key="file.id"
                    type="button"
                    class="raw-file"
                    @click="downloadRaw(file)"
                  >
                    {{ file.file_name }}
                  </button>
                </div>
                <p v-else class="raw-empty">还没有原始数据</p>
                <el-select
                  v-if="canEdit"
                  v-model="item.file_ids"
                  multiple
                  filterable
                  collapse-tags
                  clearable
                  placeholder="选择这一块的原始数据"
                  :disabled="savingBoard"
                  @change="saveBoard"
                >
                  <el-option v-for="file in fileList" :key="file.id" :label="file.file_name" :value="file.id" />
                </el-select>
              </div>
            </article>
            <p v-if="!board[kind.plates].length" class="raw-empty">还没有{{ kind.label }}板</p>
          </div>
        </template>
      </section>

      <section class="conclusion-section">
        <div class="conclusion-head">
          <h2 class="plate-title">结论</h2>
          <el-button v-if="canEdit && !conclusionsEditing" plain @click="beginConclusionsEdit">编辑</el-button>
          <el-button v-else-if="conclusionsEditing" plain :disabled="saving" @click="addRow">加一行</el-button>
        </div>
        <el-table :data="conclusionRows" border size="large" class="list-data-table" empty-text="还没有结论">
          <el-table-column label="小鼠ID" min-width="180">
            <template #default="{ row }">
              <el-select
                v-if="conclusionsEditing && mouseIds.length"
                v-model="row.mouse_id"
                filterable
                clearable
                placeholder="选择"
                :disabled="saving"
              >
                <el-option v-for="mouseId in mouseIds" :key="mouseId" :label="mouseId" :value="mouseId" />
              </el-select>
              <el-input v-else-if="conclusionsEditing" v-model="row.mouse_id" maxlength="128" clearable placeholder="填写小鼠ID" :disabled="saving" />
              <span v-else>{{ row.mouse_id }}</span>
            </template>
          </el-table-column>
          <el-table-column label="阻断浓度" min-width="160">
            <template #default="{ row }">
              <el-input v-if="conclusionsEditing" v-model="row.concentration" maxlength="128" clearable placeholder="手填" :disabled="saving" />
              <span v-else>{{ row.concentration }}</span>
            </template>
          </el-table-column>
          <el-table-column label="阻断判定" width="120" align="center">
            <template #default="{ row }">
              <el-checkbox v-model="row.judged" :disabled="!conclusionsEditing || saving" />
            </template>
          </el-table-column>
          <el-table-column v-if="conclusionsEditing" label="操作" width="90" align="center">
            <template #default="{ $index }">
              <el-button link type="primary" :disabled="saving" @click="removeRow($index)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="conclusionsEditing" class="conclusion-actions">
          <el-button :disabled="saving" @click="cancelConclusionsEdit">取消</el-button>
          <el-button type="primary" :loading="saving" @click="saveConclusions">保存</el-button>
        </div>
      </section>

      <section class="conclusion-section">
        <div class="conclusion-head">
          <h2 class="plate-title">实验材料</h2>
          <el-button v-if="canEdit && !materialsEditing" plain @click="beginMaterialsEdit">编辑</el-button>
        </div>
        <div class="material-grid">
        <div v-for="table in materialTables" :key="table.key" class="material-block">
          <div class="conclusion-head">
            <h3 class="material-title">{{ table.title }}</h3>
            <el-button v-if="materialsEditing" plain :disabled="savingMaterials" @click="addMaterialRow(table.key)">加一行</el-button>
          </div>
          <el-table :data="materials[table.key]" border size="large" class="list-data-table" empty-text="还没有">
            <el-table-column v-for="column in table.columns" :key="column.key" :label="column.label" min-width="140">
              <template #default="{ row }">
                <el-input v-if="materialsEditing" v-model="row[column.key]" :maxlength="column.max" clearable :disabled="savingMaterials" />
                <span v-else>{{ row[column.key] }}</span>
              </template>
            </el-table-column>
            <el-table-column v-if="materialsEditing" label="操作" width="90" align="center">
              <template #default="{ $index }">
                <el-button link type="primary" :disabled="savingMaterials" @click="removeMaterialRow(table.key, $index)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
        </div>
        <div v-if="materialsEditing" class="conclusion-actions">
          <el-button :disabled="savingMaterials" @click="cancelMaterialsEdit">取消</el-button>
          <el-button type="primary" :loading="savingMaterials" @click="saveMaterials">保存</el-button>
        </div>
      </section>
    </div>

    <TiterMouseSelectWizard
      v-model="discoveryWizardVisible"
      :titer-order="sequencingOrder"
      title="抗体发现工单"
      subtitle="勾选本批要剖的鼠，确认后写入一条发现安排"
      footer-hint="至少选择一只小鼠"
      :require-selection="true"
      :confirming="discoverySubmitting"
      show-conclusion
      sort-mice-by-id
      @confirm="onDiscoveryWizardConfirm"
    />
  </div>
</template>

<script>
import { ArrowDown, DataAnalysis, Document, Refresh, Search } from '@element-plus/icons-vue';
import { ElButton, ElCheckbox, ElDatePicker, ElIcon, ElInput, ElMessage, ElMessageBox, ElOption, ElSelect, ElTable, ElTableColumn, ElUpload } from 'element-plus';
import { markRaw } from 'vue';
import { useUserStore } from '@vben/stores';

import {
  DISCOVERY_WORKBENCH_CREATED_KEY,
  DISCOVERY_WORKBENCH_EDIT,
  DISCOVERY_WORKBENCH_IMMUNE_EDIT,
  DISCOVERY_WORKBENCH_PAGE,
} from '#/api/discoveryWorkbench';
import ListFilterSelect from '#/components/ListFilterSelect.vue';
import {
  WorkbenchHeaderFilterChip, WorkbenchHeaderLabel, WorkbenchHeaderMenu, workbenchHeaderMenuMixin,
  WorkbenchPageHeader, WorkbenchRowActionGroup, WorkbenchTableCard, WorkbenchTargetFilter,
} from '#/components/workbench';
import { listPageMixin } from '#/utils/listPage';
import { listTableLockMixin } from '#/utils/listTableLock';
import { notifyApiError } from '#/api/errors';
import {
  fetchBlockingColumnValues, fetchBlockingDetail, fetchBlockingList, fetchBlockingMeta, fetchBlockingRecordedTargets,
  saveBlockingBoard, saveBlockingConclusions, saveBlockingMaterials, saveIndexFile,
} from '#/api/serum';
import { hasAccessCode } from '#/utils/accessCode';
import { downloadFile } from '#/utils/file-resource';
import { canEditTiterOrderRecord, canManageSerumTiterFiles } from '#/utils/serumPermission';
import { mergeTiterSerumStatusOptions } from '#/utils/serumProjectStatus';
import { handoffTiterToDiscovery } from '#/utils/titerDiscoveryHandoff';

import TiterMouseSelectWizard from './TiterMouseSelectWizard.vue';

function initialListQuery(limit = 20) {
  return {
    page: 1, limit, project_code: '', target_name: '', assay_method: '',
    titer_owner: '', immune_owner: '', serum_status: '', priority: '', bloodCollectionRange: [],
    sort_field: '', sort_dir: '',
  };
}

function splitProjectCodes(value) {
  return String(value || '').split(/[\s,，、]+/).filter(Boolean);
}

const BLOCKING_HEADER_COLUMNS = Object.freeze({
  project_code: { type: 'text', label: '项目编号', values: 'recent', top: { query: 'project_code', kind: 'codes' } },
  target_name: { type: 'text', label: '靶点', values: 'all', search: 'target', top: { query: 'target_name' } },
  blood_collection_date: { type: 'date', label: '采血日期', sortOnly: true },
  mouse_count: { type: 'number', label: '只数', values: 'all' },
  assay_method: {
    type: 'enum', label: '检测方法', values: 'all',
    top: { query: 'assay_method', topOnly: ['__facs__', '__elisa__', '__facs_elisa__'] },
  },
  facs_plate_count: { type: 'number', label: 'FACS', values: 'all' },
  elisa_plate_count: { type: 'number', label: 'ELISA', values: 'all' },
  immune_owner: { type: 'enum', label: '免疫负责人', values: 'all', top: { query: 'immune_owner' } },
  titer_owners: { type: 'csv', label: '效价负责人', values: 'all', top: { query: 'titer_owner' } },
  test_dates: { type: 'csv', label: '检测日期', values: 'all' },
  serum_status: { type: 'enum', label: '血清状态', values: 'all', top: { query: 'serum_status' } },
  priority: { type: 'enum', label: '优先级', values: 'all', top: { query: 'priority' } },
  remark: { type: 'text', label: '备注', values: 'search' },
});

const BOARD_KINDS = [
  { key: 'facs', plates: 'facs_plates', label: 'FACS' },
  { key: 'elisa', plates: 'elisa_plates', label: 'ELISA' },
];
const MATERIAL_TABLES = [
  {
    key: 'antigens',
    title: '抗原/细胞',
    columns: [
      { key: 'material_name', label: '抗原/细胞', max: 255 },
      { key: 'batch_no', label: '批次', max: 128 },
      { key: 'passage', label: '代次', max: 64 },
      { key: 'catalog_no', label: '货号', max: 128 },
      { key: 'lot_no', label: '批号', max: 128 },
      { key: 'amount', label: '使用量', max: 128 },
      { key: 'vendor', label: '厂家', max: 128 },
    ],
  },
  {
    key: 'pcs',
    title: 'PC信息',
    columns: [
      { key: 'pc_info', label: 'PC信息', max: 255 },
      { key: 'batch_no', label: '批次', max: 128 },
      { key: 'source', label: '来源', max: 128 },
    ],
  },
  {
    key: 'secondaries',
    title: '二抗',
    columns: [
      { key: 'antibody_name', label: '二抗', max: 255 },
      { key: 'catalog_no', label: '货号', max: 128 },
      { key: 'dilution', label: '稀释倍比', max: 128 },
    ],
  },
];

function emptyMaterials() {
  return { antigens: [], pcs: [], secondaries: [] };
}

function emptyBoard() {
  return { facs: false, elisa: false, facs_plates: [], elisa_plates: [] };
}

function readBoard(source) {
  const board = source?.board || source || {};
  const plates = (rows) => (Array.isArray(rows) ? rows : []).map((row) => ({
    file_ids: (Array.isArray(row?.file_ids) ? row.file_ids : [])
      .map((item) => Number(item))
      .filter((item) => Number.isFinite(item) && item > 0),
  }));
  return {
    facs: !!board.facs,
    elisa: !!board.elisa,
    facs_plates: plates(board.facs_plates),
    elisa_plates: plates(board.elisa_plates),
  };
}

export default {
  name: 'SerumBlocking',
  mixins: [listTableLockMixin, listPageMixin, workbenchHeaderMenuMixin],
  components: {
    ArrowDown,
    ElButton,
    ElCheckbox,
    ElDatePicker,
    ElIcon,
    ElInput,
    ElOption,
    ListFilterSelect,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
    WorkbenchPageHeader,
    WorkbenchRowActionGroup,
    WorkbenchTableCard,
    WorkbenchTargetFilter,
    ElSelect,
    ElTable,
    ElTableColumn,
    ElUpload,
    TiterMouseSelectWizard,
  },
  setup() {
    return { fetchBlockingRecordedTargets, userStore: useUserStore() };
  },
  data() {
    return {
      loading: false,
      detailLoading: false,
      saving: false,
      list: [],
      total: 0,
      listQuery: initialListQuery(),
      showAdvancedFilters: false,
      filtered: false,
      listFailed: false,
      optionsFailed: false,
      assayMethods: [],
      ownerOptions: [],
      immuneOwnerOptions: [],
      priorityOptions: [],
      serumStatusOptions: mergeTiterSerumStatusOptions(),
      Document: markRaw(Document),
      Refresh: markRaw(Refresh),
      Search: markRaw(Search),
      detail: null,
      plate: { columns: [], rows: [] },
      board: emptyBoard(),
      boardKinds: BOARD_KINDS,
      fileList: [],
      savingBoard: false,
      mouseIds: [],
      conclusionRows: [],
      conclusionsEditing: false,
      conclusionSnapshot: [],
      materials: emptyMaterials(),
      materialsEditing: false,
      materialsSnapshot: emptyMaterials(),
      materialTables: MATERIAL_TABLES,
      savingMaterials: false,
      detailRequestId: 0,
      discoveryWizardVisible: false,
      discoverySubmitting: false,
      sequencingOrder: null,
      DataAnalysis: markRaw(DataAnalysis),
    };
  },
  computed: {
    headerMenuColumns() {
      return BLOCKING_HEADER_COLUMNS;
    },
    advancedFilterCount() {
      return ['assay_method', 'immune_owner', 'serum_status', 'priority']
        .filter((key) => this.headerMenuStates[key].filtered).length;
    },
    advancedFilterTitle() {
      const action = this.showAdvancedFilters ? '收起更多筛选' : '展开更多筛选';
      return this.advancedFilterCount ? `${action}（已选 ${this.advancedFilterCount} 项）` : action;
    },
    currentUserInfo() {
      return this.userStore.userInfo || {};
    },
    canEdit() {
      return canEditTiterOrderRecord(this.currentUserInfo, this.detail || {});
    },
    canUploadFiles() {
      const detail = this.detail || {};
      return canManageSerumTiterFiles(this.currentUserInfo, {
        owner: detail.immune_owner,
        reviewer: detail.reviewer,
        titer_owners: detail.titer_owners,
      });
    },
  },
  created() {
    this.loadOptions();
    this.getList();
  },
  methods: {
    ownersText(row) {
      const owners = Array.isArray(row?.titer_owners) ? row.titer_owners : [];
      return owners.map((item) => String(item || '').trim()).filter(Boolean).join('、');
    },
    datesText(row) {
      if (row?.test_dates_display) return row.test_dates_display;
      const dates = Array.isArray(row?.test_dates) ? row.test_dates : [];
      return dates.map((item) => String(item || '').trim()).filter(Boolean).join('、');
    },
    async loadOptions() {
      this.optionsFailed = false;
      try {
        const meta = await fetchBlockingMeta();
        this.assayMethods = (meta.assay_methods || []).filter((name) => !['FACS', 'ELISA', 'FACS+ELISA'].includes(name));
        this.ownerOptions = meta.owners || [];
        this.immuneOwnerOptions = meta.immune_owners || [];
        this.priorityOptions = meta.priorities || [];
        this.serumStatusOptions = mergeTiterSerumStatusOptions(meta.serum_statuses);
      } catch {
        this.optionsFailed = true;
      }
    },
    headerTopState(key) {
      // 阻断列表还接受顿号，表头回显和实际提交须按相同的分隔符拆分。
      if (key === 'project_code') {
        const codes = splitProjectCodes(this.listQuery.project_code);
        if (!codes.length) return null;
        if (codes.length > 1) return { state: { values: codes } };
        return { state: { condition: { op: 'contains', value: codes[0] } } };
      }
      const state = workbenchHeaderMenuMixin.methods.headerTopState.call(this, key);
      if (key === 'assay_method' && state?.hint) {
        state.hint = state.hint.replaceAll('__facs__', 'FACS').replaceAll('__elisa__', 'ELISA').replaceAll('__facs_elisa__', 'FACS+ELISA');
      }
      return state;
    },
    buildQuery() {
      const { page, limit, project_code, bloodCollectionRange, ...choices } = this.listQuery;
      const filters = {};
      const codes = splitProjectCodes(project_code);
      if (codes.length > 1) filters.project_codes = codes;
      else if (codes.length) filters.project_code = codes[0];
      for (const [key, value] of Object.entries(choices)) {
        if (value?.length) filters[key] = value;
      }
      if (bloodCollectionRange?.length === 2) {
        [filters.blood_collection_start, filters.blood_collection_end] = bloodCollectionRange;
      }
      if (this.headerFilterCount) filters.field_filters = this.headerFilterPayload();
      return { page, limit, ...filters };
    },
    listPayload() {
      const query = this.buildQuery();
      this.filtered = Object.keys(query).some((key) => !['page', 'limit', 'sort_field', 'sort_dir'].includes(key));
      return query;
    },
    fetchHeaderValues(query) {
      if (query.field === 'project_code') delete query.project_codes;
      return fetchBlockingColumnValues(query);
    },
    resetFilter() {
      this.closeHeaderMenu();
      this.clearHeaderFilters();
      this.listQuery = initialListQuery(this.listQuery.limit);
      this.getList();
    },
    async getList() {
      const pending = this.loadListPage(fetchBlockingList, '加载阻断实验失败');
      const isLatest = this.listRequest.peek();
      const loaded = await pending;
      if (isLatest() && !this.listDisposed) this.listFailed = !loaded;
      return loaded;
    },
    openProject(row) {
      if (row?.project_id == null || row.project_id === '') return;
      this.$router.push({ path: '/serum/detail', query: { id: row.project_id } });
    },
    blankRow(mouseId = '') {
      return { mouse_id: mouseId, concentration: '', judged: false };
    },
    rowsFromDetail(data, includeDefaults = false) {
      const allowed = new Set((Array.isArray(data?.mouse_ids) ? data.mouse_ids : []).map((item) => String(item)));
      const saved = Array.isArray(data?.conclusions) ? data.conclusions : [];
      if (saved.length) {
        const rows = saved
          .map((row) => ({
            mouse_id: row.mouse_id || '',
            concentration: row.concentration || '',
            judged: !!row.judged,
          }))
          .filter((row) => !String(row.mouse_id || '').trim() || allowed.has(String(row.mouse_id)));
        if (rows.length) return rows;
      }
      if (!includeDefaults) return [];
      const mice = Array.isArray(data?.mouse_ids) ? data.mouse_ids : [];
      if (mice.length) return mice.map((mouseId) => this.blankRow(mouseId));
      return [this.blankRow()];
    },
    async openDetail(row) {
      if (!row?.id) return;
      const requestId = ++this.detailRequestId;
      this.detailLoading = true;
      this.saving = false;
      this.savingMaterials = false;
      this.detail = { id: row.id };
      this.plate = { columns: [], rows: [] };
      this.board = emptyBoard();
      this.fileList = [];
      this.mouseIds = [];
      this.conclusionsEditing = false;
      this.conclusionSnapshot = [];
      this.materialsEditing = false;
      this.materialsSnapshot = emptyMaterials();
      this.conclusionRows = [];
      this.materials = emptyMaterials();
      try {
        const data = await fetchBlockingDetail(row.id);
        if (requestId !== this.detailRequestId) return;
        this.detail = data?.order || null;
        this.plate = data?.plate || { columns: [], rows: [] };
        this.board = readBoard(data);
        this.fileList = Array.isArray(data?.files) ? data.files : [];
        this.mouseIds = data?.mouse_ids || [];
        this.conclusionRows = this.rowsFromDetail(data);
        this.materials = this.materialsFromDetail(data);
      } catch (error) {
        if (requestId !== this.detailRequestId) return;
        this.detail = null;
        notifyApiError(error, { messages: { default: '打开阻断详情失败' } });
      } finally {
        if (requestId === this.detailRequestId) this.detailLoading = false;
      }
    },
    async closeDetail() {
      if (this.saving || this.savingMaterials || this.savingBoard) return;
      if (this.conclusionsEditing || this.materialsEditing) {
        const requestId = this.detailRequestId;
        try {
          await ElMessageBox.confirm('返回列表将放弃正在编辑的结论或实验材料。', '放弃编辑？', {
            confirmButtonText: '放弃并返回', cancelButtonText: '继续编辑', type: 'warning',
          });
        } catch {
          return;
        }
        if (requestId !== this.detailRequestId) return;
      }
      this.detailRequestId += 1;
      this.detailLoading = false;
      this.detail = null;
      this.board = emptyBoard();
      this.fileList = [];
      this.mouseIds = [];
      this.conclusionRows = [];
      this.conclusionsEditing = false;
      this.conclusionSnapshot = [];
      this.materials = emptyMaterials();
      this.materialsEditing = false;
      this.materialsSnapshot = emptyMaterials();
      this.getList();
    },
    filesFor(item) {
      const ids = new Set(item?.file_ids || []);
      return this.fileList.filter((file) => ids.has(file.id));
    },
    async uploadRawFile(param) {
      if (!this.canUploadFiles) {
        ElMessage.warning('您没有权限上传效价文件');
        return;
      }
      const experimentId = this.detail?.experiment_id;
      if (!experimentId) {
        ElMessage.error('实验ID不存在，无法上传');
        return;
      }
      const formData = new FormData();
      formData.append('file', param.file);
      formData.append('experiment_id', experimentId);
      try {
        const saved = await saveIndexFile(formData);
        if (saved?.id && !this.fileList.some((item) => item.id === saved.id)) {
          this.fileList.push(saved);
        }
        ElMessage.success('上传成功');
      } catch (error) {
        notifyApiError(error, { messages: { default: '上传原始数据失败' } });
      }
    },
    async downloadRaw(file) {
      if (!this.detail?.id || !file?.id) return;
      try {
        await downloadFile(
          `/api/serum/titer/blocking/file/download?order_id=${this.detail.id}&id=${file.id}`,
          file.file_name || 'download',
        );
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载原始数据失败' } });
      }
    },
    async saveBoard() {
      if (!this.detail?.id || !this.canEdit) return false;
      this.savingBoard = true;
      try {
        const data = await saveBlockingBoard({
          id: this.detail.id,
          facs: !!this.board.facs,
          elisa: !!this.board.elisa,
          facs_plates: this.board.facs_plates.map((item) => ({ file_ids: item.file_ids || [] })),
          elisa_plates: this.board.elisa_plates.map((item) => ({ file_ids: item.file_ids || [] })),
        });
        this.board = readBoard(data);
        return true;
      } catch (error) {
        notifyApiError(error, { messages: { default: '板选择保存失败' } });
        return false;
      } finally {
        this.savingBoard = false;
      }
    },
    async toggleAssay(kind, checked) {
      if (!this.canEdit || this.savingBoard) return;
      const snapshot = JSON.parse(JSON.stringify(this.board));
      this.board[kind] = !!checked;
      const platesKey = `${kind}_plates`;
      if (checked && !this.board[platesKey].length) {
        this.board[platesKey].push({ file_ids: [] });
      }
      if (!(await this.saveBoard())) this.board = snapshot;
    },
    async addPlate(kind) {
      if (!this.canEdit || this.savingBoard) return;
      const snapshot = JSON.parse(JSON.stringify(this.board));
      this.board[kind] = true;
      this.board[`${kind}_plates`].push({ file_ids: [] });
      if (!(await this.saveBoard())) this.board = snapshot;
    },
    async removePlate(kind, index) {
      if (!this.canEdit || this.savingBoard) return;
      const snapshot = JSON.parse(JSON.stringify(this.board));
      this.board[`${kind}_plates`].splice(index, 1);
      if (!(await this.saveBoard())) this.board = snapshot;
    },
    addRow() {
      this.conclusionRows.push(this.blankRow());
    },
    removeRow(index) {
      this.conclusionRows.splice(index, 1);
    },
    beginConclusionsEdit() {
      if (!this.canEdit || this.conclusionsEditing) return;
      this.conclusionSnapshot = this.conclusionRows.map((row) => ({ ...row }));
      if (!this.conclusionRows.length) {
        this.conclusionRows = this.rowsFromDetail({ mouse_ids: this.mouseIds }, true);
      }
      this.conclusionsEditing = true;
    },
    cancelConclusionsEdit() {
      if (this.saving) return;
      this.conclusionRows = this.conclusionSnapshot.map((row) => ({ ...row }));
      this.conclusionSnapshot = [];
      this.conclusionsEditing = false;
    },
    async saveConclusions() {
      if (!this.detail?.id || !this.canEdit || !this.conclusionsEditing || this.saving) return;
      const requestId = this.detailRequestId;
      this.saving = true;
      try {
        const data = await saveBlockingConclusions({
          id: this.detail.id,
          rows: this.conclusionRows.map((row) => ({
            mouse_id: row.mouse_id || '',
            concentration: row.concentration || '',
            judged: !!row.judged,
          })),
        });
        if (requestId !== this.detailRequestId) return;
        const saved = data?.items || [];
        this.conclusionRows = saved.length
          ? saved.map((row) => ({
            mouse_id: row.mouse_id || '',
            concentration: row.concentration || '',
            judged: !!row.judged,
          }))
          : [];
        this.conclusionSnapshot = [];
        this.conclusionsEditing = false;
        ElMessage.success('结论已保存');
      } catch (error) {
        if (requestId === this.detailRequestId) notifyApiError(error, { messages: { default: '结论保存失败' } });
      } finally {
        if (requestId === this.detailRequestId) this.saving = false;
      }
    },
    materialsFromDetail(data) {
      const source = data?.materials || {};
      const next = emptyMaterials();
      for (const table of MATERIAL_TABLES) {
        const rows = Array.isArray(source[table.key]) ? source[table.key] : [];
        next[table.key] = rows.map((row) => this.blankMaterialRow(table, row));
      }
      return next;
    },
    blankMaterialRow(table, source = {}) {
      const row = {};
      for (const column of table.columns) row[column.key] = source[column.key] || '';
      return row;
    },
    addMaterialRow(key) {
      const table = MATERIAL_TABLES.find((item) => item.key === key);
      if (!table) return;
      this.materials[key].push(this.blankMaterialRow(table));
    },
    removeMaterialRow(key, index) {
      this.materials[key].splice(index, 1);
    },
    beginMaterialsEdit() {
      if (!this.canEdit || this.materialsEditing) return;
      this.materialsSnapshot = this.materialsFromDetail({ materials: this.materials });
      this.materialsEditing = true;
    },
    cancelMaterialsEdit() {
      if (this.savingMaterials) return;
      this.materials = this.materialsFromDetail({ materials: this.materialsSnapshot });
      this.materialsSnapshot = emptyMaterials();
      this.materialsEditing = false;
    },
    async saveMaterials() {
      if (!this.detail?.id || !this.canEdit || !this.materialsEditing || this.savingMaterials) return;
      const requestId = this.detailRequestId;
      this.savingMaterials = true;
      try {
        const payload = { id: this.detail.id };
        for (const table of MATERIAL_TABLES) {
          payload[table.key] = this.materials[table.key].map((row) => {
            const item = {};
            for (const column of table.columns) item[column.key] = row[column.key] || '';
            return item;
          });
        }
        const saved = await saveBlockingMaterials(payload);
        if (requestId !== this.detailRequestId) return;
        this.materials = this.materialsFromDetail({ materials: saved });
        this.materialsSnapshot = emptyMaterials();
        this.materialsEditing = false;
        ElMessage.success('实验材料已保存');
      } catch (error) {
        if (requestId === this.detailRequestId) notifyApiError(error, { messages: { default: '实验材料保存失败' } });
      } finally {
        if (requestId === this.detailRequestId) this.savingMaterials = false;
      }
    },
    goSequencing(row) {
      if (!hasAccessCode(this.currentUserInfo, DISCOVERY_WORKBENCH_EDIT, DISCOVERY_WORKBENCH_IMMUNE_EDIT)) {
        ElMessage.warning('您没有权限编辑抗体发现工作台');
        return;
      }
      if (!row?.experiment_id) {
        ElMessage.warning('缺少实验号');
        return;
      }
      this.sequencingOrder = row;
      this.discoveryWizardVisible = true;
    },
    async onDiscoveryWizardConfirm(selection) {
      if (this.discoverySubmitting) return;
      this.discoverySubmitting = true;
      try {
        const saved = await handoffTiterToDiscovery(selection);
        if (!saved?.id) {
          throw new Error('下发失败');
        }
        this.discoveryWizardVisible = false;
        if (!hasAccessCode(this.currentUserInfo, DISCOVERY_WORKBENCH_PAGE)) {
          ElMessage.success('已下发至抗体发现工作台');
          return;
        }
        try {
          sessionStorage.setItem(DISCOVERY_WORKBENCH_CREATED_KEY, JSON.stringify(saved));
        } catch {
          /* 暂存失败时仍可按 id 打开发现工作台。 */
        }
        await this.$router.push({
          path: '/discovery/workbench',
          query: { created: String(saved.id) },
        });
      } catch (error) {
        notifyApiError(error, { messages: { default: error?.message || '下发发现工作台失败' } });
      } finally {
        this.discoverySubmitting = false;
      }
    },
  },
};
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.blocking-filters {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: var(--list-page-gap) 15px;
  container-type: inline-size;
}

.filter-row {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) repeat(2, minmax(0, 1fr)) minmax(240px, 1.6fr);
  grid-column: 1;
  gap: var(--list-page-gap) 15px;
}

.filter-row :deep(.el-date-editor),
.filter-row :deep(.el-select),
.filter-row :deep(.el-input) {
  width: 100%;
  min-width: 0;
}

.blocking-filters .filter-actions {
  flex-wrap: wrap;
}

.blocking-filters .text-secondary {
  grid-column: 1 / -1;
}

.list-advanced-trigger {
  position: relative;
}

.advanced-trigger-icon {
  transition: transform 0.22s ease;
}

.advanced-trigger-icon.is-expanded {
  transform: rotate(180deg);
}

.advanced-count {
  position: absolute;
  top: -5px;
  right: -5px;
  min-width: 15px;
  font-size: 11px;
  line-height: 15px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-8);
  border-radius: 50%;
}

@container (max-width: 1060px) {
  .filter-row,
  .blocking-filters .filter-actions {
    grid-column: 1 / -1;
  }
}

@container (max-width: 740px) {
  .filter-row {
    grid-template-columns: minmax(0, 1fr) minmax(240px, 1fr);
  }
}

@container (max-width: 480px) {
  .filter-row {
    grid-template-columns: minmax(0, 1fr);
  }
}

.list-code-text {
  padding: 0;
  font-size: inherit;
  white-space: nowrap;
  background: none;
  border: 0;
}

.blocking-list :deep(.blocking-actions .cell) {
  padding-inline: 8px;
}

.blocking-list :deep(.el-table__row) {
  cursor: pointer;
}

.plate-section,
.conclusion-section {
  margin-bottom: var(--list-page-gap);
}

.plate-title {
  margin: 0 0 8px;
  color: var(--el-text-color-primary);
  font-size: 16px;
  font-weight: 600;
}

.plate-scroll {
  overflow-x: auto;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--list-surface-radius);
}

.blocking-plate {
  width: 100%;
  min-width: 1080px;
  border-collapse: collapse;
  color: var(--el-text-color-regular);
  font-size: 13px;
}

.blocking-plate th,
.blocking-plate td {
  padding: 8px 6px;
  border: 1px solid var(--el-border-color-lighter);
  text-align: center;
  white-space: nowrap;
}

.blocking-plate thead th,
.blocking-plate .row-label {
  background: var(--list-table-header-bg);
  color: var(--list-table-header-color);
  font-weight: var(--list-table-header-weight);
}

.conclusion-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.conclusion-actions {
  margin-top: 12px;
}

.assay-checks,
.plate-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.assay-plates + .assay-plates,
.plate-block + .plate-block {
  margin-top: 16px;
}

.plate-raw {
  margin-top: 12px;
}

.plate-raw :deep(.el-select) {
  width: 100%;
  margin-top: 8px;
}

.raw-upload {
  margin-bottom: 8px;
}

.raw-upload :deep(.el-upload),
.raw-upload :deep(.el-upload-dragger) {
  width: 100%;
}

.raw-upload :deep(.el-upload-dragger) {
  padding: 16px;
  background: var(--el-bg-color);
  border-color: var(--el-border-color-lighter);
}

.raw-upload-text {
  color: var(--el-text-color-regular);
  font-size: 13px;
}

.raw-file-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.raw-file {
  padding: 4px 8px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--list-surface-radius);
  background: var(--el-bg-color);
  color: var(--el-text-color-regular);
  font-size: 13px;
  cursor: pointer;
}

.raw-empty {
  margin: 8px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.material-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--list-page-gap);
  align-items: start;
}

.material-block {
  min-width: 0;
  overflow-x: auto;
}

@media (max-width: 1100px) {
  .material-grid {
    grid-template-columns: 1fr;
  }
}

.material-title {
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 600;
}

</style>
