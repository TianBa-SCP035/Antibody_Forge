<script>
import { useUserStore } from '@vben/stores';
import { Edit, InfoFilled, Plus } from '@element-plus/icons-vue';
import { ElButton, ElEmpty, ElIcon, ElMessage, ElTable, ElTableColumn, ElTooltip } from 'element-plus';

import { downloadPhageFile, listPhageRecords, PHAGE_CREATE, PHAGE_EDIT, PHAGE_PAGE } from '#/api/discoveryPhage';
import WorkbenchHeaderMenu from '#/components/workbench/WorkbenchHeaderMenu.vue';
import workbenchHeaderMenuMixin, {
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
} from '#/components/workbench/workbenchHeaderMenu';
import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue';
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue';
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue';
import { hasAccessCode } from '#/utils/accessCode';

import { phageColumns, phageColumnValues, phageHeaderColumns, phageRow, phageRows } from './phageColumns';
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
      Edit, Plus, phageColumns, userStore: useUserStore(),
      headerMenuColumns: phageHeaderColumns,
    };
  },
  data() {
    return {
      records: [],
      rows: [],
      upload: null,
      loading: false,
      createVisible: false,
      editingRecord: null,
      listQuery: {
        page: 1, limit: 20, sort_field: '', sort_dir: '',
        target_name: '', mouse_strain: '', project_status: '',
      },
      total: 0,
    };
  },
  computed: {
    canCreate() {
      return hasAccessCode(this.userStore.userInfo, PHAGE_PAGE) && hasAccessCode(this.userStore.userInfo, PHAGE_CREATE);
    },
    canEdit() {
      return hasAccessCode(this.userStore.userInfo, PHAGE_PAGE) && hasAccessCode(this.userStore.userInfo, PHAGE_EDIT);
    },
    quickFilters() {
      const { fields, ...bindings } = this.quickFilterBind;
      return { ...bindings, fields: fields.filter(field => field.key !== 'target_name') };
    },
  },
  mounted() {
    this.loadRecords();
  },
  activated() {
    if (!this.loading) this.loadRecords();
  },
  methods: {
    async loadRecords() {
      this.loading = true;
      try {
        const { items, upload } = await listPhageRecords();
        this.records = items.map(phageRow);
        this.upload = upload;
        this.getList();
      } catch {
        this.upload = null;
      } finally {
        this.loading = false;
      }
    },
    async download(id, field, index, name) {
      try {
        await downloadPhageFile(id, field, index, name);
      } catch (error) {
        ElMessage.error(error.message || '附件下载失败');
      }
    },
    search() {
      this.closeHeaderMenu();
      this.getList(1);
    },
    openForm(record = null) {
      this.editingRecord = record;
      this.createVisible = true;
    },
    updateRecord(record) {
      const index = this.records.findIndex(item => item.id === record.id);
      if (index !== -1) this.records[index] = phageRow(record);
      this.getList();
      ElMessage.success('已保存');
    },
    addRecord(record) {
      this.records.unshift(phageRow(record));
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
      subtitle="噬菌体记录与质控附件"
      :total="total"
    >
      <ElButton v-if="canCreate" type="primary" :disabled="!upload" :icon="Plus" @click="openForm()">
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
            <div v-if="column.attachment && row.files[column.field]?.length" class="file-links">
              <ElButton
                v-for="(name, index) in row.files[column.field]"
                :key="index"
                link
                type="primary"
                :title="name"
                @click.stop="download(row.id, column.field, index, name)"
              >
                {{ name }}
              </ElButton>
            </div>
            <template v-else>{{ row[column.field] || '—' }}</template>
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="canEdit" label="操作" fixed="right" align="center" width="100">
          <template #default="{ row }">
            <ElButton type="primary" plain size="small" :icon="Edit" :disabled="!upload" @click.stop="openForm(row)">
              编辑
            </ElButton>
          </template>
        </ElTableColumn>
        <template #empty>
          <span v-if="loading">加载中…</span>
          <ElButton v-else-if="!upload" link type="primary" @click="loadRecords">加载失败，点击重试</ElButton>
          <ElEmpty v-else :description="hasListConditions ? '没有符合筛选条件的记录' : '暂无噬菌体记录'" />
        </template>
      </ElTable>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
    <PhageCreateDialog
      v-if="(canCreate || canEdit) && upload"
      v-model="createVisible"
      :record="editingRecord"
      :upload="upload"
      @created="addRecord"
      @updated="updateRecord"
    />
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.file-links {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.file-links .el-button {
  max-width: 100%;
  margin: 0;
  white-space: normal;
  overflow-wrap: anywhere;
}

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
