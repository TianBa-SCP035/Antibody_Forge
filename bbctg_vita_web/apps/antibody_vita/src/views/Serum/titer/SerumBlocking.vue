<template>
  <div class="workbench-list-page blocking-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <WorkbenchPageHeader
      title="阻断实验"
      subtitle="点击项目编号查看项目，点击「详情」查看阻断记录。"
      :total="loading || listFailed ? undefined : total"
    />

    <div class="filter-strip list-filter-controls blocking-filters">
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

    <div v-if="listFailed" class="filter-strip text-secondary" role="alert">
      阻断实验列表加载失败。
      <el-button plain :loading="loading" @click="getList">重新加载</el-button>
    </div>
    <WorkbenchTableCard
      v-show="!listFailed"
      class="table-card"
      :query="listQuery"
      :total="total"
      :page-sizes="[20, 50, 100, 200, 500]"
      show-jumper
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
              <el-button
                class="list-table-action-btn" type="warning" plain :icon="DataAnalysis"
                :disabled="!canSequence || !row.experiment_id"
                :title="!canSequence ? '您没有权限编辑抗体发现工作台' : !row.experiment_id ? '缺少实验号' : ''"
                @click.stop="goSequencing(row)"
              >测序</el-button>
            </WorkbenchRowActionGroup>
          </template>
        </el-table-column>
      </el-table>
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-if="!listFailed" v-bind="headerMenuBind" />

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
import { ElButton, ElDatePicker, ElIcon, ElInput, ElMessage, ElOption, ElTable, ElTableColumn } from 'element-plus';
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
  fetchBlockingColumnValues, fetchBlockingList, fetchBlockingMeta, fetchBlockingRecordedTargets,
} from '#/api/serum';
import { hasAccessCode } from '#/utils/accessCode';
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

export default {
  name: 'SerumBlocking',
  listFilterKey: 'serumBlocking',
  mixins: [listTableLockMixin, listPageMixin, workbenchHeaderMenuMixin],
  components: {
    ArrowDown,
    ElButton,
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
    ElTable,
    ElTableColumn,
    TiterMouseSelectWizard,
  },
  setup() {
    return { fetchBlockingRecordedTargets, userStore: useUserStore() };
  },
  data() {
    return {
      loading: false,
      listPosition: null,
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
    canSequence() {
      return hasAccessCode(this.currentUserInfo, DISCOVERY_WORKBENCH_EDIT, DISCOVERY_WORKBENCH_IMMUNE_EDIT);
    },
  },
  created() {
    this.loadOptions();
    this.getList();
  },
  activated() {
    if (this.listPosition && !this.loading) this.getList();
  },
  methods: {
    readListPosition() {
      const wrap = this.$refs.listTableBody?.querySelector('.el-table__body-wrapper .el-scrollbar__wrap');
      return { pageTop: window.scrollY, top: wrap?.scrollTop || 0, left: wrap?.scrollLeft || 0 };
    },
    listFilterExtras() {
      return {
        showAdvancedFilters: this.showAdvancedFilters,
        listPosition: this.listPosition || this.readListPosition(),
      };
    },
    restoreListFilterExtras(state) {
      this.showAdvancedFilters = !!state.showAdvancedFilters;
      this.listPosition = state.listPosition || null;
    },
    onListTableBodyResumed() {
      const body = this.$refs.listTableBody;
      if (!this.listPosition || this.loading || !body?.isConnected || body.classList.contains('is-list-table-defer-body')) return;
      const wrap = body.querySelector('.el-table__body-wrapper .el-scrollbar__wrap');
      if (wrap) {
        wrap.scrollTop = this.listPosition.top;
        wrap.scrollLeft = this.listPosition.left;
      }
      if (this.listPosition.pageTop) window.scrollTo(0, this.listPosition.pageTop);
      this.listPosition = null;
    },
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
      if (!isLatest() || this.listDisposed) return loaded;
      this.listFailed = !loaded;
      if (loaded && this.listPosition) {
        await this.$nextTick();
        requestAnimationFrame(() => {
          if (isLatest() && this.$route.name === 'SerumBlocking') this.onListTableBodyResumed();
        });
      }
      return loaded;
    },
    openProject(row) {
      if (row?.project_id == null || row.project_id === '') return;
      this.$router.push({ path: '/serum/detail', query: { id: row.project_id } });
    },
    openDetail(row) {
      if (!row?.id) return;
      // 同组页签可能销毁列表，在跳转前记录仍在文档中的表格位置。
      this.listPosition = this.readListPosition();
      this.$router.push({ path: '/serum/blocking/detail', query: { id: row.id } });
    },
    goSequencing(row) {
      if (!this.canSequence) {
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
</style>
