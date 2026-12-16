<script>
import { useUserStore } from '@vben/stores';
import { InfoFilled, Plus } from '@element-plus/icons-vue';
import { ElButton, ElEmpty, ElIcon, ElTable, ElTableColumn, ElTooltip } from 'element-plus';

import {
  DISCOVERY_WORKBENCH_EDIT,
  DISCOVERY_WORKBENCH_IMMUNE_EDIT,
} from '#/api/discoveryWorkbench';
import WorkbenchHeaderMenu from '#/components/workbench/WorkbenchHeaderMenu.vue';
import workbenchHeaderMenuMixin, {
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
} from '#/components/workbench/workbenchHeaderMenu';
import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue';
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue';
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue';
import { hasAccessCode } from '#/utils/accessCode';

import { phageColumns, phageColumnValues, phageHeaderColumns, phageRows } from './phageColumns';
import PhageCreateDialog from './PhageCreateDialog.vue';

export default {
  name: 'DiscoveryPhage',
  components: {
    ElButton, ElEmpty, ElIcon, ElTable, ElTableColumn, ElTooltip, InfoFilled,
    PhageCreateDialog, WorkbenchHeaderFilterChip, WorkbenchHeaderLabel, WorkbenchHeaderMenu,
    WorkbenchKeywordFilter, WorkbenchPageHeader, WorkbenchTableCard,
  },
  mixins: [workbenchHeaderMenuMixin],
  setup() {
    return {
      Plus, phageColumns, userStore: useUserStore(),
      headerMenuColumns: phageHeaderColumns,
    };
  },
  data() {
    return {
      records: [],
      rows: [],
      createVisible: false,
      listQuery: {
        page: 1, limit: 20, sort_field: '', sort_dir: '',
        target_name: '', mouse_strain: '', project_status: '',
      },
      total: 0,
    };
  },
  computed: {
    canCreate() {
      return hasAccessCode(this.userStore.userInfo, DISCOVERY_WORKBENCH_EDIT, DISCOVERY_WORKBENCH_IMMUNE_EDIT);
    },
    quickFilters() {
      const { fields, ...bindings } = this.quickFilterBind;
      return { ...bindings, fields: fields.filter(field => field.key !== 'target_name') };
    },
  },
  methods: {
    search() {
      this.closeHeaderMenu();
      this.getList(1);
    },
    addRecord(record) {
      this.records.unshift({ ...record, id: String(this.records.length + 1) });
      this.resetFilters();
    },
    resetFilters() {
      this.clearHeaderFilters();
      Object.assign(this.listQuery, {
        target_name: '', mouse_strain: '', project_status: '', sort_field: '', sort_dir: '',
      });
      this.search();
    },
    buildQuery() {
      return this.buildHeaderQuery();
    },
    fetchHeaderValues(query) {
      return phageColumnValues(this.records, query);
    },
    getList(page = this.listQuery.page, limit = this.listQuery.limit) {
      const matches = phageRows(this.records, this.buildQuery());
      this.total = matches.length;
      this.listQuery.limit = limit;
      this.listQuery.page = Math.min(page, Math.max(1, Math.ceil(this.total / limit)));
      const start = (this.listQuery.page - 1) * limit;
      this.rows = matches.slice(start, start + limit);
    },
  },
};
</script>

<template>
  <div class="workbench-list-page">
    <WorkbenchPageHeader
      title="噬菌体"
      subtitle="数据源尚未接入，新增记录仅在当前页面临时显示，刷新浏览器后清空"
      :total="total"
    >
      <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="createVisible = true">
        新增
      </ElButton>
    </WorkbenchPageHeader>

    <WorkbenchKeywordFilter
      v-model="listQuery.target_name"
      v-bind="quickFilters"
      :placeholder="headerTop('target_name', '靶点').placeholder"
      title="按靶点名称包含查询"
      @search="search"
      @reset="resetFilters"
    >
      <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
    </WorkbenchKeywordFilter>

    <WorkbenchTableCard
      :query="listQuery"
      :total="total"
      @current-change="getList($event)"
      @size-change="getList(1, $event)"
    >
      <ElTable
        :data="rows"
        :header-cell-class-name="headerCellClassName"
        class="list-data-table"
        row-key="id"
        size="large"
        max-height="max(220px, calc(100vh - 380px))"
        border
        stripe
        scrollbar-always-on
        show-overflow-tooltip
        @header-click="onTableHeaderClick"
      >
        <ElTableColumn
          v-for="column in phageColumns"
          :key="column.field"
          :column-key="column.field"
          :label="column.label"
          :label-class-name="column.tone && `phage-${column.tone}`"
          :min-width="column.width + 16"
          :fixed="column.field === 'project_code'"
        >
          <template #header>
            <WorkbenchHeaderLabel
              :label="column.label"
              v-bind="headerMenuStates[column.field]"
            />
            <ElTooltip v-if="column.hint" :content="column.hint" placement="top">
              <ElIcon class="header-hint" tabindex="0" :aria-label="column.hint" @click.stop>
                <InfoFilled />
              </ElIcon>
            </ElTooltip>
          </template>
          <template #default="{ row }">
            {{ row[column.field] || '—' }}
          </template>
        </ElTableColumn>
        <template #empty>
          <ElEmpty :description="hasListConditions ? '没有符合筛选条件的记录' : '暂无噬菌体记录'" />
        </template>
      </ElTable>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
    <PhageCreateDialog v-if="canCreate" v-model="createVisible" @created="addRecord" />
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.header-hint {
  color: var(--el-color-danger);
  vertical-align: middle;
  cursor: help;
}

.list-data-table :deep(th.phage-gold) {
  --el-table-header-bg-color: var(--el-color-warning-light-7);
}

.list-data-table :deep(th.phage-green) {
  --el-table-header-bg-color: var(--el-color-success-light-7);
}

.list-data-table :deep(th.phage-blue) {
  --el-table-header-bg-color: var(--el-color-primary-light-8);
}
</style>
