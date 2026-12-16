<script>
import { useUserStore } from '@vben/stores';
import { Edit, InfoFilled, Plus } from '@element-plus/icons-vue';
import { ElButton, ElEmpty, ElIcon, ElMessage, ElTable, ElTableColumn, ElTooltip } from 'element-plus';

import { downloadPhageFile, fetchPhageWorkbench, listPhageRecords, PHAGE_CREATE, PHAGE_EDIT, PHAGE_PAGE } from '#/api/discoveryPhage';
import { DISCOVERY_WORKBENCH_PAGE } from '#/api/discoveryWorkbench';
import WorkbenchDrawer from '#/components/workbench/WorkbenchDrawer.vue';
import WorkbenchHeaderMenu from '#/components/workbench/WorkbenchHeaderMenu.vue';
import workbenchHeaderMenuMixin, {
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
} from '#/components/workbench/workbenchHeaderMenu';
import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue';
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue';
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue';
import { hasAccessCode } from '#/utils/accessCode';

import { EDITOR_SECTIONS } from '../workbench/discoveryColumns';
import { phageColumns, phageColumnValues, phageDetailSections, phageDetailValue, phageHeaderColumns, phageRow, phageRows } from './phageColumns';
import PhageCreateDialog from './PhageCreateDialog.vue';

export default {
  name: 'DiscoveryPhage',
  components: {
    ElButton, ElEmpty, ElIcon, ElTable, ElTableColumn, ElTooltip, InfoFilled,
    PhageCreateDialog, WorkbenchDrawer, WorkbenchHeaderFilterChip, WorkbenchHeaderLabel, WorkbenchHeaderMenu,
    WorkbenchKeywordFilter, WorkbenchPageHeader, WorkbenchTableCard,
  },
  mixins: [workbenchHeaderMenuMixin],
  setup() {
    return {
      Edit, Plus, phageColumns, phageDetailValue, userStore: useUserStore(),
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
      expanding: false,
      detailId: null,
      workbenchData: null,
      detailMessage: '',
      listQuery: {
        page: 1, limit: 20, sort_field: '', sort_dir: '',
        target_name: '', mouse_strain: '', project_status: '',
      },
      total: 0,
    };
  },
  computed: {
    detailIndex() {
      return this.rows.findIndex(row => row.id === this.detailId);
    },
    detailRow() {
      return this.rows[this.detailIndex] ?? null;
    },
    detailSections() {
      return phageDetailSections(this.workbenchData ? EDITOR_SECTIONS : []);
    },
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
  watch: {
    async detailRow(row, _previous, onCleanup) {
      this.workbenchData = null;
      this.detailMessage = '';
      if (!row) return;
      if (!hasAccessCode(this.userStore.userInfo, DISCOVERY_WORKBENCH_PAGE)) {
        this.detailMessage = '没有发现工作台查看权限，仅展示当前记录的建库信息。';
        return;
      }
      let current = true;
      onCleanup(() => { current = false; });
      this.detailMessage = '正在加载发现工作台信息…';
      try {
        const { item, message } = await fetchPhageWorkbench(row.id);
        if (!current) return;
        this.workbenchData = item;
        this.detailMessage = message || '';
      } catch {
        if (current) this.detailMessage = '发现工作台信息加载失败，请重新打开详情。';
      }
    },
  },
  mounted() {
    this.loadRecords();
  },
  activated() {
    if (!this.loading) this.loadRecords();
  },
  deactivated() {
    this.detailId = null;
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
    openForm(record = null, expanding = false) {
      this.editingRecord = record;
      this.expanding = expanding;
      this.createVisible = true;
    },
    toggleDetail(row) {
      this.detailId = this.detailId === row.id ? null : row.id;
    },
    shiftDetail(delta) {
      const next = this.rows[this.detailIndex + delta];
      if (next) this.detailId = next.id;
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
      if (this.expanding) ElMessage.success('已保存为新记录');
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
      if (!this.detailRow) this.detailId = null;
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
            <button
              v-if="column.field === 'project_code' && row.project_code"
              type="button"
              class="list-code-text is-clickable"
              title="查看噬菌体详情"
              :aria-expanded="detailId === row.id"
              @click.stop="toggleDetail(row)"
            >{{ row.project_code }}</button>
            <div v-else-if="column.attachment && row.files[column.field]?.length" class="file-links">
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
        <ElTableColumn
          v-if="canEdit || canCreate"
          label="操作"
          fixed="right"
          align="center"
          class-name="action-column-cell"
          :show-overflow-tooltip="false"
          :width="canEdit && canCreate ? 178 : 100"
        >
          <template #default="{ row }">
            <div class="phage-actions">
              <ElButton v-if="canEdit" type="primary" plain size="small" :icon="Edit" :disabled="!upload" @click.stop="openForm(row)">
                编辑
              </ElButton>
              <ElButton v-if="canCreate" type="primary" plain size="small" :disabled="!upload" @click.stop="openForm(row, true)">
                记录展开
              </ElButton>
            </div>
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
    <WorkbenchDrawer
      :model-value="!!detailRow"
      size="560px"
      label-width="92px"
      title-mark
      :title="detailRow?.project_code || '噬菌体详情'"
      :row="detailRow"
      :sections="detailSections"
      :has-prev="detailIndex > 0"
      :has-next="detailIndex >= 0 && detailIndex < rows.length - 1"
      @update:model-value="detailId = null"
      @shift="shiftDetail"
    >
      <template #actions>
        <ElButton v-if="canEdit" type="primary" plain size="small" :icon="Edit" :disabled="!upload" @click="openForm(detailRow)">
          编辑噬菌体记录
        </ElButton>
      </template>
      <template #before-fields>
        <p v-if="detailMessage" class="detail-message" role="status">{{ detailMessage }}</p>
      </template>
      <template #field="{ row, field, section }">
        <span class="drawer-readonly">{{ phageDetailValue(section.workbench ? workbenchData : row, field.key) }}</span>
      </template>
    </WorkbenchDrawer>
    <PhageCreateDialog
      v-if="(canCreate || canEdit) && upload"
      v-model="createVisible"
      :record="editingRecord"
      :expanding="expanding"
      :upload="upload"
      @created="addRecord"
      @updated="updateRecord"
    />
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.detail-message {
  margin: 8px 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.list-code-text {
  padding: 0;
  background: none;
  border: 0;
}

.phage-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  justify-content: center;
}

.phage-actions .el-button + .el-button {
  margin-left: 0;
}

.file-links {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  max-width: 100%;
}

.file-links .el-button {
  max-width: 100%;
  margin: 0;
}

.file-links .el-button :deep(span) {
  display: block;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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
