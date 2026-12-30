<script>
import { useUserStore } from '@vben/stores';
import { Connection, DataAnalysis, Edit, Grid, Plus } from '@element-plus/icons-vue';
import { ElButton, ElDialog, ElEmpty, ElMessage, ElRadioButton, ElRadioGroup, ElTable, ElTableColumn } from 'element-plus';

import {
  downloadPhageFile, fetchPhageWorkbench, handoffPhageDisplay, listPhageRecords,
  PHAGE_CREATE, PHAGE_EDIT, PHAGE_HANDOFF, PHAGE_PAGE,
} from '#/api/discoveryPhage';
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
import {
  libraryColumns, listColumns, phageColumns, phageColumnValues, phageDetailSections, phageDetailValue, phageGroups,
  phageHandoffFields, phageHandoffOptions, phageHeaderColumns, phageListRows, phageQuickFilterDefaults, phageRow, phageRows,
  phageStatusStats, phageStatusView, sourceColumns,
} from './phageColumns';
import PhageCreateDialog from './PhageCreateDialog.vue';
import PhageEditDialog from './PhageEditDialog.vue';

export default {
  name: 'DiscoveryPhage',
  components: {
    ElButton, ElDialog, ElEmpty, ElRadioButton, ElRadioGroup, ElTable, ElTableColumn,
    PhageCreateDialog, PhageEditDialog, WorkbenchDrawer, WorkbenchHeaderFilterChip, WorkbenchHeaderLabel, WorkbenchHeaderMenu,
    WorkbenchKeywordFilter, WorkbenchPageHeader, WorkbenchTableCard,
  },
  mixins: [workbenchHeaderMenuMixin],
  setup() {
    return {
      Edit, Plus, listColumns, phageDetailValue, phageHandoffOptions,
      handoffAppearance: {
        display: { icon: Connection, hint: '创建或补充工单' },
        ngs: { icon: DataAnalysis, hint: '预览测序数据' },
        monoclonal: { icon: Grid, hint: '预览送测样品' },
      },
      statusViews: [
        { key: '', label: '全部项目', hint: '全部主表', valueKey: 'all', tone: 'all' },
        { key: 'planned', label: '未开始项目', hint: '没有产生数据，或均为未开始', valueKey: 'planned', tone: 'planned' },
        { key: 'ongoing', label: '进行中项目', hint: '已有产生数据，且未结题', valueKey: 'ongoing', tone: 'ongoing' },
        { key: 'closed', label: '结题项目', hint: '产生数据均带项目结题', valueKey: 'closed', tone: 'completed' },
      ],
      userStore: useUserStore(),
      headerMenuColumns: phageHeaderColumns,
    };
  },
  data() {
    return {
      records: [],
      sources: [],
      libraries: [],
      orderViews: {},
      groups: [],
      upload: null,
      loading: false,
      createVisible: false,
      editingGroup: null,
      handoffRow: null,
      handoffTarget: '',
      handingOff: false,
      detailKey: null,
      workbenchData: null,
      detailMessage: '',
      listQuery: {
        ...phageQuickFilterDefaults, page: 1, limit: 20, sort_field: '', sort_dir: '', status_view: '',
      },
      total: 0,
    };
  },
  computed: {
    tableRows() {
      return this.groups.flatMap(group => group.displayRows);
    },
    detailIndex() {
      return this.tableRows.findIndex(row => row.key === this.detailKey);
    },
    detailEntry() {
      return this.tableRows[this.detailIndex] ?? null;
    },
    detailRow() {
      return this.detailEntry?.source ?? null;
    },
    detailSections() {
      return phageDetailSections(this.workbenchData ? EDITOR_SECTIONS : [], this.detailEntry);
    },
    canCreate() {
      return hasAccessCode(this.userStore.userInfo, PHAGE_PAGE) && hasAccessCode(this.userStore.userInfo, PHAGE_CREATE);
    },
    canEdit() {
      return hasAccessCode(this.userStore.userInfo, PHAGE_PAGE) && hasAccessCode(this.userStore.userInfo, PHAGE_EDIT);
    },
    canHandoff() {
      return hasAccessCode(this.userStore.userInfo, PHAGE_PAGE) && hasAccessCode(this.userStore.userInfo, PHAGE_HANDOFF);
    },
    handoffFields() {
      return this.handoffRow ? phageHandoffFields(this.handoffRow, this.handoffTarget) : [];
    },
    displayHandoffBlocked() {
      return this.handoffTarget === 'display' && this.handoffRow?.source.display_handoff_status === 'expanded';
    },
    statusStats() {
      return phageStatusStats(phageGroups(this.sources, this.libraries, this.records, this.orderViews));
    },
    quickFilters() {
      const { fields, loadValues, ...bindings } = this.quickFilterBind;
      const statuses = phageColumns.find(column => column.field === 'project_status').options;
      return {
        ...bindings,
        fields: fields.map(field => (
          field.key === 'project_status' ? { ...field, multiple: true } : field
        )),
        loadValues(key, options) {
          if (key !== 'project_status') return loadValues(key, options);
          const keyword = options?.keyword?.trim().toLowerCase() || '';
          return { items: statuses.filter(value => value.toLowerCase().includes(keyword)).map(value => ({ value })) };
        },
      };
    },
  },
  watch: {
    async detailRow(row, _previous, onCleanup) {
      this.workbenchData = null;
      this.detailMessage = '';
      if (!row) return;
      if (!hasAccessCode(this.userStore.userInfo, DISCOVERY_WORKBENCH_PAGE)) {
        this.detailMessage = '没有发现工作台查看权限，仅展示当前噬菌体记录的信息。';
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
    this.editingGroup = null;
    this.handoffRow = null;
    this.handoffTarget = '';
    this.detailKey = null;
  },
  methods: {
    async loadRecords() {
      this.loading = true;
      try {
        const { items, sources, libraries, order_views, upload } = await listPhageRecords();
        this.records = items.map(phageRow);
        this.sources = sources ?? [];
        this.libraries = libraries ?? [];
        this.orderViews = order_views ?? {};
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
    fullGroup(row) {
      // 编辑要展示完整来源，避免筛选后遗漏同组的其他文库或记录。
      return phageGroups(this.sources, this.libraries, this.records, this.orderViews)
        .find(item => item.source.id === (row.source_id ?? row.id));
    },
    editGroup(row) {
      if (!this.canEdit || !this.upload || this.loading) return;
      this.closeHeaderMenu();
      const group = this.fullGroup(row);
      if (!group) return;
      this.editingGroup = group;
    },
    applyEdits(records) {
      const current = this.detailEntry;
      const updated = new Map(records.map(record => [record.id, phageRow(record)]));
      this.records = this.records.map(row => {
        const next = updated.get(row.id);
        updated.delete(row.id);
        return next ?? row;
      });
      this.records.push(...updated.values());
      this.getList();
      if (!this.detailKey && current && !current.experiment) {
        // 首次添加产生数据后，空行会被同一建库（或未关联建库）的明细行替代。
        this.detailKey = this.tableRows.find(row => (
          row.source.id === current.source.id && row.library?.id === current.library?.id
        ))?.key ?? null;
      }
    },
    openForm() {
      this.createVisible = true;
    },
    openHandoff(row) {
      if (!row || !this.canHandoff || !this.upload || this.loading || this.handingOff) return;
      this.closeHeaderMenu();
      this.handoffTarget = '';
      this.handoffRow = row;
    },
    closeHandoff() {
      if (this.handingOff) return;
      this.handoffRow = null;
      this.handoffTarget = '';
    },
    async confirmHandoff() {
      if (!this.handoffFields.length || !this.canHandoff || !this.upload || this.loading
        || this.handingOff || this.displayHandoffBlocked) return;
      if (this.handoffTarget !== 'display') {
        this.closeHandoff();
        return;
      }
      const { source } = this.handoffRow;
      this.handingOff = true;
      try {
        const { created, library_order_id } = await handoffPhageDisplay(source.id, source.revision);
        this.handoffRow = null;
        this.handoffTarget = '';
        await this.loadRecords();
        ElMessage.success(`交接成功，${created ? '已新增' : '已关联'}噬菌体展示工单 ${library_order_id}`);
      } catch {
        // 请求拦截器显示错误。
      } finally {
        this.handingOff = false;
      }
    },
    toggleDetail(row) {
      this.detailKey = this.detailKey === row.key ? null : row.key;
    },
    shiftDetail(delta) {
      const next = this.tableRows[this.detailIndex + delta];
      if (next) this.detailKey = next.key;
    },
    addRecord() {
      this.loadRecords();
      this.resetFilters();
    },
    resetFilters() {
      this.clearHeaderFilters();
      Object.assign(this.listQuery, {
        ...phageQuickFilterDefaults, status_view: '', sort_field: '', sort_dir: '',
      });
      this.search();
    },
    buildQuery() {
      return this.buildHeaderQuery();
    },
    selectStatusView(key) {
      this.listQuery.status_view = key;
      this.getList(1);
    },
    filteredGroups(query, exceptField) {
      const isLibrary = key => libraryColumns.some(column => column.field === key);
      const isSource = key => sourceColumns.some(column => column.field === key);
      const filters = (query.field_filters ?? []).filter(item => item.field !== exceptField);
      const buildFilters = filters.filter(item => isLibrary(item.field));
      const sourceFilters = filters.filter(item => isSource(item.field));
      const statusFilters = filters.filter(item => item.field === 'project_status');
      const rowFilters = filters.filter(item => !isSource(item.field) && item.field !== 'project_status');
      const matchedSources = phageRows(this.sources, { field_filters: sourceFilters });
      const candidates = new Map();
      for (const group of phageGroups(matchedSources, this.libraries, this.records, this.orderViews)) {
        if (query.status_view && phageStatusView(group) !== query.status_view) continue;
        if (statusFilters.length && !phageRows(group.experiments, { field_filters: statusFilters }).length) continue;
        for (const row of phageListRows(group)) candidates.set(row.values, { row, group });
      }
      const visibleGroups = new Map();
      const matchedRows = phageRows([...candidates.keys()], { ...query, field_filters: rowFilters }, exceptField);
      for (const values of matchedRows) {
        const { row, group } = candidates.get(values);
        if (!visibleGroups.has(group.key)) {
          const builds = buildFilters.length ? phageRows(group.builds, { field_filters: buildFilters }) : group.builds;
          visibleGroups.set(group.key, { ...group, builds, displayRows: [] });
        }
        visibleGroups.get(group.key).displayRows.push(row);
      }
      return [...visibleGroups.values()];
    },
    fetchHeaderValues(query) {
      const groups = this.filteredGroups(query, query.field);
      const rows = groups.flatMap(group => group.displayRows.map(row => row.values));
      return phageColumnValues(rows, { ...query, field_filters: [] });
    },
    getList(page = this.listQuery.page, limit = this.listQuery.limit) {
      const groups = this.filteredGroups(this.buildQuery());
      this.total = groups.length;
      this.listQuery.limit = limit;
      this.listQuery.page = Math.min(page, Math.max(1, Math.ceil(this.total / limit)));
      const start = (this.listQuery.page - 1) * limit;
      this.groups = groups.slice(start, start + limit);
      if (this.detailKey && !this.detailEntry) this.detailKey = null;
    },
  },
};
</script>

<template>
  <div class="workbench-list-page">
    <WorkbenchPageHeader
      title="噬菌体"
      subtitle="按来源、文库和产生数据展开；分页和统计按来源计数"
      :total="total"
    >
      <ElButton v-if="canCreate" type="primary" :disabled="!upload" :icon="Plus" @click="openForm()">
        新增
      </ElButton>
    </WorkbenchPageHeader>

    <nav class="lifecycle-nav" aria-label="项目状态">
      <button
        v-for="item in statusViews"
        :key="item.key || 'all'"
        type="button"
        class="lifecycle-item"
        :class="[`stage-${item.tone}`, { 'is-active': listQuery.status_view === item.key }]"
        :aria-pressed="listQuery.status_view === item.key"
        :title="item.hint"
        @click="selectStatusView(item.key)"
      >
        <span class="stage-copy">
          <strong>{{ item.label }}</strong>
          <small>{{ item.hint }}</small>
        </span>
        <span class="stage-count">{{ statusStats[item.valueKey] }}</span>
      </button>
    </nav>
    <WorkbenchKeywordFilter
      class="phage-filters"
      v-bind="quickFilters"
      :show-keyword="false"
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
        :data="tableRows"
        :header-cell-class-name="headerCellClassName"
        class="list-data-table"
        row-key="key"
        size="large"
        max-height="max(220px, calc(100vh - 380px))"
        border
        stripe
        scrollbar-always-on
        show-overflow-tooltip
        @header-click="onTableHeaderClick"
      >
        <ElTableColumn
          v-for="column in listColumns"
          :key="column.field"
          :column-key="column.field"
          :label="column.label"
          :min-width="column.width + 16"
          :fixed="column.field === 'project_code'"
          :show-overflow-tooltip="!column.attachment"
        >
          <template #header>
            <WorkbenchHeaderLabel
              :label="column.label"
              v-bind="headerMenuStates[column.field]"
            />
          </template>
          <template #default="{ row }">
            <button
              v-if="['project_code', 'phage_code'].includes(column.field) && row.values[column.field]"
              type="button"
              class="list-code-text is-clickable"
              title="查看噬菌体详情"
              :aria-expanded="detailKey === row.key"
              @click.stop="toggleDetail(row)"
            >{{ row.values[column.field] }}</button>
            <div v-else-if="column.attachment && row.experiment?.files[column.field]?.length" class="file-links">
              <ElButton
                v-for="(name, index) in row.experiment.files[column.field]"
                :key="index"
                link
                type="primary"
                :title="name"
                @click.stop="download(row.experiment.id, column.field, index, name)"
              >{{ name }}</ElButton>
            </div>
            <template v-else>{{ row.values[column.field] || '—' }}</template>
          </template>
        </ElTableColumn>
        <ElTableColumn
          label="操作"
          fixed="right"
          align="center"
          class-name="action-column-cell"
          :show-overflow-tooltip="false"
          :width="82 + (canEdit ? 74 : 0) + (canHandoff ? 62 : 0)"
        >
          <template #default="{ row }">
            <div class="phage-actions">
              <ElButton type="primary" size="small" :aria-expanded="detailKey === row.key" @click.stop="toggleDetail(row)">
                详情
              </ElButton>
              <ElButton v-if="canEdit" class="phage-edit" type="primary" size="small" :icon="Edit" :disabled="!upload || loading" @click.stop="editGroup(row.source)">
                编辑
              </ElButton>
              <ElButton v-if="canHandoff" type="success" size="small" :disabled="!upload || loading || handingOff" @click.stop="openHandoff(row)">
                交接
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
    <ElDialog
      :model-value="!!handoffRow && canHandoff"
      title="交接"
      class="phage-handoff-dialog"
      width="min(644px, 94vw)"
      align-center
      destroy-on-close
      :close-on-click-modal="false"
      :close-on-press-escape="!handingOff"
      :show-close="!handingOff"
      @update:model-value="closeHandoff"
    >
      <template #header="{ titleId, titleClass }">
        <h2 :id="titleId" :class="titleClass" class="handoff-title">交接</h2>
        <p class="handoff-subtitle">选择交接去向，核对当前行的数据。</p>
      </template>
      <ElRadioGroup v-model="handoffTarget" class="handoff-options" aria-label="交接去向" :disabled="handingOff">
        <ElRadioButton
          v-for="option in phageHandoffOptions"
          :key="option.key"
          :value="option.key"
          class="handoff-option"
          :class="`handoff-${option.key}`"
        >
          <span class="handoff-icon" aria-hidden="true"><component :is="handoffAppearance[option.key].icon" /></span>
          <span class="handoff-option-copy">
            <strong>{{ option.label }}</strong>
            <small>{{ handoffAppearance[option.key].hint }}</small>
          </span>
        </ElRadioButton>
      </ElRadioGroup>
      <section v-if="handoffFields.length" class="handoff-preview" :class="`handoff-${handoffTarget}`">
        <h3>交接数据预览</h3>
        <dl class="handoff-fields">
          <div
            v-for="field in handoffFields"
            :key="field.key"
            class="handoff-field"
            :class="{ 'is-wide': ['remark', 'sequencing_qc'].includes(field.key) }"
          >
            <dt>{{ field.label }}</dt>
            <dd :class="{ 'is-empty': field.value === '—' }">{{ field.value }}</dd>
          </div>
        </dl>
        <p v-if="displayHandoffBlocked" class="handoff-notice">该历史记录无需交接至噬菌体展示。</p>
        <p v-else-if="handoffTarget !== 'display'" class="handoff-notice">当前仅预览，确定后不会提交交接。</p>
      </section>
      <template #footer>
        <ElButton :disabled="handingOff" @click="closeHandoff">取消</ElButton>
        <ElButton
          type="primary"
          class="handoff-confirm"
          :disabled="!handoffFields.length || loading || !upload || displayHandoffBlocked"
          :loading="handingOff"
          @click="confirmHandoff"
        >确定</ElButton>
      </template>
    </ElDialog>
    <WorkbenchDrawer
      :model-value="!!detailRow"
      size="560px"
      label-width="92px"
      title-mark
      :title="detailRow?.project_code || '噬菌体详情'"
      :row="detailRow"
      :sections="detailSections"
      :has-prev="detailIndex > 0"
      :has-next="detailIndex >= 0 && detailIndex < tableRows.length - 1"
      @update:model-value="detailKey = null"
      @shift="shiftDetail"
    >
      <template #actions>
        <ElButton v-if="canEdit" type="primary" plain size="small" :icon="Edit" :disabled="!upload || loading" @click="editGroup(detailRow)">
          编辑噬菌体记录
        </ElButton>
      </template>
      <template #before-fields>
        <p v-if="detailMessage" class="detail-message" role="status">{{ detailMessage }}</p>
      </template>
      <template #field="{ row, field, section }">
        <span class="drawer-readonly">{{ phageDetailValue(field.workbench ? workbenchData : section.data ?? row, field.key) }}</span>
      </template>
      <template #after-section="{ section }">
        <p v-if="section.emptyPanning" class="detail-message">暂无淘洗信息</p>
      </template>
    </WorkbenchDrawer>
    <PhageEditDialog
      v-if="canEdit && editingGroup && upload"
      :group="editingGroup"
      :can-create="canCreate"
      :upload="upload"
      :records="records"
      @saved="applyEdits"
      @closed="editingGroup = null"
    />
    <PhageCreateDialog
      v-if="canCreate"
      v-model="createVisible"
      @created="addRecord"
    />
  </div>
</template>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.lifecycle-nav {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 0 0 12px;
}
.lifecycle-item {
  --stage-color: #06b6d4;
  --stage-glow: #22d3ee;
  --stage-ink: #0e7490;
  --phage-ease-out: cubic-bezier(0.23, 1, 0.32, 1);
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  min-width: 0;
  min-height: 72px;
  padding: 13px 16px 13px 18px;
  overflow: hidden;
  border: 0;
  border-radius: 12px;
  background:
    linear-gradient(
      160deg,
      color-mix(in srgb, var(--stage-glow) 22%, var(--el-bg-color)) 0%,
      color-mix(in srgb, var(--stage-color) 14%, var(--el-bg-color)) 48%,
      color-mix(in srgb, var(--stage-color) 8%, var(--el-bg-color)) 100%
    );
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 86%),
    inset 0 0 0 1px color-mix(in srgb, var(--stage-color) 42%, transparent),
    0 8px 18px -8px color-mix(in srgb, var(--stage-glow) 48%, transparent),
    0 2px 6px -2px rgb(15 23 42 / 12%);
  color: var(--el-text-color-secondary);
  text-align: left;
  cursor: pointer;
  user-select: none;
  transition:
    transform 160ms var(--phage-ease-out),
    box-shadow 160ms var(--phage-ease-out),
    background-color 160ms ease,
    color 160ms ease;
}
.lifecycle-item::before {
  content: "";
  position: absolute;
  inset: 0 14px auto;
  height: 1px;
  background: linear-gradient(
    90deg,
    transparent,
    color-mix(in srgb, var(--stage-glow) 82%, white),
    transparent
  );
  pointer-events: none;
}
.lifecycle-item:focus-visible {
  outline: none;
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 82%),
    inset 0 0 0 1px var(--stage-color),
    0 0 0 3px color-mix(in srgb, var(--stage-glow) 28%, transparent),
    0 10px 22px -12px color-mix(in srgb, var(--stage-glow) 50%, transparent);
}
.lifecycle-item:active {
  transform: scale(0.98);
}
.lifecycle-item.is-active {
  color: var(--el-text-color-primary);
  background:
    linear-gradient(
      160deg,
      color-mix(in srgb, var(--stage-glow) 32%, var(--el-bg-color)) 0%,
      color-mix(in srgb, var(--stage-color) 22%, var(--el-bg-color)) 52%,
      color-mix(in srgb, var(--stage-color) 12%, var(--el-bg-color)) 100%
    );
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 90%),
    inset 0 0 0 1px color-mix(in srgb, var(--stage-color) 72%, transparent),
    0 0 0 3px color-mix(in srgb, var(--stage-glow) 18%, transparent),
    0 10px 22px -8px color-mix(in srgb, var(--stage-glow) 58%, transparent),
    0 3px 8px -3px rgb(15 23 42 / 14%);
}
.lifecycle-item.is-active:focus-visible {
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 84%),
    inset 0 0 0 1px var(--stage-color),
    0 0 0 3px color-mix(in srgb, var(--stage-glow) 28%, transparent),
    0 12px 26px -12px color-mix(in srgb, var(--stage-glow) 62%, transparent),
    0 3px 10px -4px rgb(15 23 42 / 16%);
}
.stage-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.stage-copy strong {
  color: var(--stage-ink);
  font-size: 13px;
  font-weight: 650;
}
.lifecycle-item.is-active .stage-copy strong {
  color: color-mix(in srgb, var(--stage-ink) 78%, var(--el-text-color-primary));
  font-weight: 700;
}
.stage-copy small {
  margin-top: 3px;
  overflow: hidden;
  color: color-mix(in srgb, var(--stage-ink) 62%, var(--el-text-color-secondary));
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.stage-count {
  color: var(--stage-color);
  font-size: 22px;
  font-variant-numeric: tabular-nums;
  font-weight: 720;
  letter-spacing: -0.03em;
  text-shadow: 0 0 14px color-mix(in srgb, var(--stage-glow) 38%, transparent);
}
.stage-all {
  --stage-color: #06b6d4;
  --stage-glow: #22d3ee;
  --stage-ink: #0e7490;
}
.stage-planned {
  --stage-color: #f59e0b;
  --stage-glow: #fbbf24;
  --stage-ink: #b45309;
}
.stage-ongoing {
  --stage-color: #00c896;
  --stage-glow: #2ee6b8;
  --stage-ink: #047857;
}
.stage-completed {
  --stage-color: #0284c7;
  --stage-glow: #7dd3fc;
  --stage-ink: #075985;
}
@media (hover: hover) and (pointer: fine) {
  .lifecycle-item:not(.is-active):hover {
    box-shadow:
      inset 0 1px 0 rgb(255 255 255 / 90%),
      inset 0 0 0 1px color-mix(in srgb, var(--stage-color) 58%, transparent),
      0 10px 20px -8px color-mix(in srgb, var(--stage-glow) 56%, transparent),
      0 3px 8px -3px rgb(15 23 42 / 14%);
  }
}
@media (max-width: 1100px) {
  .lifecycle-nav {
    grid-template-columns: repeat(4, minmax(148px, 1fr));
    overflow-x: auto;
  }
}
@media (prefers-reduced-motion: reduce) {
  .lifecycle-item {
    transition: box-shadow 150ms ease, background-color 150ms ease, color 150ms ease;
  }
  .lifecycle-item:active {
    transform: none;
  }
}
.phage-filters,
.phage-actions {
  --phage-ease-out: cubic-bezier(0.23, 1, 0.32, 1);
}

.phage-filters.has-fields :deep(.quick-field) {
  flex: 1 1 146px;
  width: auto;
  min-width: 0;
}

.phage-filters.has-fields :deep(.list-filter-actions) {
  flex: 1 0 auto;
  justify-content: flex-end;
  margin-inline-start: 0;
}

@media (max-width: 700px) {
  .phage-filters.has-fields :deep(.quick-field) {
    flex-basis: 132px;
  }
}

/* 科幻通透配色：冰青 / 琥珀金 / 荧光绿 / 激光红，避开厚重深蓝与深紫。 */
.phage-filters :deep(.quick-field:first-child),
.phage-actions .el-button--primary {
  --phage-accent: #06b6d4;
  --phage-glow: #22d3ee;
  --phage-ink: #0e7490;
}

.phage-filters :deep(.quick-field),
.phage-actions .phage-edit {
  --phage-accent: #f59e0b;
  --phage-glow: #fbbf24;
  --phage-ink: #b45309;
}

.phage-filters :deep(.quick-field + .quick-field),
.phage-actions .el-button--success {
  --phage-accent: #00c896;
  --phage-glow: #2ee6b8;
  --phage-ink: #047857;
}

.phage-filters :deep(.el-input__wrapper),
.phage-filters :deep(.el-select__wrapper) {
  --filter-ink: color-mix(in srgb, var(--phage-ink) 84%, var(--el-text-color-primary));
  --filter-placeholder: color-mix(in srgb, var(--phage-ink) 66%, var(--el-text-color-secondary));
  background: linear-gradient(
    135deg,
    color-mix(in srgb, var(--phage-accent) 7%, var(--el-bg-color)),
    color-mix(in srgb, var(--phage-glow) 3%, var(--el-bg-color))
  );
  border-radius: var(--list-chip-radius);
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 78%),
    inset 0 0 0 1px color-mix(in srgb, var(--phage-accent) 38%, transparent),
    0 2px 8px -3px color-mix(in srgb, var(--phage-glow) 28%, transparent);
  transition:
    background-color 160ms ease,
    box-shadow 160ms var(--phage-ease-out);
}

.phage-filters :deep(.el-input__inner),
.phage-filters :deep(.el-select__placeholder),
.phage-filters :deep(.el-select__input) {
  color: var(--filter-ink);
  font-weight: 600;
}

.phage-filters :deep(.el-input__inner::placeholder),
.phage-filters :deep(.el-select__placeholder.is-transparent) {
  color: var(--filter-placeholder);
  font-weight: 500;
}

.phage-filters :deep(.el-input__prefix),
.phage-filters :deep(.el-select__caret) {
  color: var(--phage-accent);
  transition: color 150ms ease, transform 180ms var(--phage-ease-out);
}

.phage-filters :deep(.is-header-filtered .el-select__wrapper) {
  background: linear-gradient(
    135deg,
    color-mix(in srgb, var(--phage-accent) 12%, var(--el-bg-color)),
    color-mix(in srgb, var(--phage-glow) 6%, var(--el-bg-color))
  );
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 80%),
    inset 0 0 0 1px color-mix(in srgb, var(--phage-accent) 72%, transparent),
    0 0 10px -2px color-mix(in srgb, var(--phage-glow) 34%, transparent);
}

.phage-filters :deep(.el-input__wrapper.is-focus),
.phage-filters :deep(.el-select__wrapper.is-focused) {
  background: var(--el-bg-color);
  box-shadow:
    inset 0 0 0 1px var(--phage-accent),
    0 0 0 3px color-mix(in srgb, var(--phage-glow) 22%, transparent),
    0 0 12px -2px color-mix(in srgb, var(--phage-glow) 40%, transparent);
}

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

:global(.phage-handoff-dialog.el-dialog) {
  --el-dialog-padding-primary: 22px;
  --el-dialog-border-radius: 18px;
}

:global(.phage-handoff-dialog .el-dialog__body) {
  max-height: 64dvh;
  overflow: auto;
  padding: 4px 2px;
}

.handoff-title {
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 24px;
  font-weight: 700;
  line-height: 1.25;
}

.handoff-subtitle {
  margin: 6px 24px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.handoff-display { --handoff-accent: #2867e9; --handoff-badge: #1549ba; }
.handoff-ngs { --handoff-accent: #db398d; --handoff-badge: #ac1762; }
.handoff-monoclonal { --handoff-accent: #ef9b27; --handoff-badge: #99500a; }

.handoff-options {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.handoff-option {
  --el-radio-button-checked-bg-color: var(--handoff-badge);
  --el-radio-button-checked-border-color: var(--handoff-badge);
  --el-radio-button-checked-text-color: #fff;
  position: relative;
  min-width: 0;
}

.handoff-option :deep(.el-radio-button__inner) {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 11px;
  width: 100%;
  height: 100%;
  padding: 14px;
  border: 1px solid color-mix(in srgb, var(--handoff-accent) 48%, var(--el-border-color));
  border-radius: 12px;
  background: color-mix(in srgb, var(--handoff-accent) 12%, var(--el-bg-color));
  color: var(--el-text-color-primary);
  text-align: left;
  white-space: normal;
  box-shadow: none;
  transition: background-color 140ms ease, border-color 140ms ease;
}

.handoff-option :deep(.el-radio-button__inner)::after {
  position: absolute;
  top: 14px;
  right: 14px;
  box-sizing: border-box;
  width: 16px;
  height: 16px;
  border: 1px solid color-mix(in srgb, var(--handoff-accent) 75%, var(--el-text-color-secondary));
  border-radius: 50%;
  content: '';
}

.handoff-option:not(.is-disabled, .is-active):hover :deep(.el-radio-button__inner) {
  border-color: var(--handoff-accent);
  background: color-mix(in srgb, var(--handoff-accent) 22%, var(--el-bg-color));
}

.handoff-option :deep(input:checked + .el-radio-button__inner) {
  border-color: var(--handoff-badge);
  background: var(--handoff-badge);
  color: #fff;
  box-shadow: none;
}

.handoff-option.is-active :deep(.el-radio-button__inner)::after {
  border: 5px solid var(--el-color-white);
  background: var(--handoff-badge);
}

.handoff-option:has(input:focus-visible) :deep(.el-radio-button__inner) {
  outline: 2px solid var(--el-text-color-primary);
  outline-offset: -4px;
}

.handoff-option.is-disabled { opacity: 0.72; }

.handoff-icon {
  display: grid;
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  place-items: center;
  border-radius: 9px;
  background: var(--handoff-badge);
  color: #fff;
}

.handoff-icon svg { width: 21px; height: 21px; }
.handoff-option-copy { display: grid; gap: 5px; }
.handoff-option-copy strong { font-size: 16px; line-height: 1.2; }
.handoff-option-copy small { color: var(--el-text-color-regular); font-size: 12px; line-height: 1.25; }
.handoff-option.is-active .handoff-icon { background: rgb(255 255 255 / 19%); }
.handoff-option.is-active .handoff-option-copy small { color: var(--el-color-white); }

.handoff-preview {
  margin-top: 16px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 12px;
  background: color-mix(in srgb, var(--handoff-accent) 7%, var(--el-bg-color));
  overflow: hidden;
}

.handoff-preview h3 {
  margin: 0;
  padding: 10px 14px;
  background: var(--handoff-badge);
  color: #fff;
  font-size: 16px;
  font-weight: 700;
  line-height: 1.4;
}

.handoff-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin: 0;
  padding: 10px;
}

.handoff-field {
  min-width: 0;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--handoff-accent) 25%, var(--el-border-color-light));
  border-radius: 7px;
  background: var(--el-bg-color);
}

.handoff-field.is-wide { grid-column: 1 / -1; }

.handoff-field dt {
  color: color-mix(in srgb, var(--el-text-color-primary) 84%, var(--handoff-badge));
  font-size: 14px;
  font-weight: 650;
  line-height: 1.4;
}

.handoff-field dd {
  margin: 3px 0 0;
  color: var(--el-text-color-primary);
  font-size: 16px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  line-height: 1.45;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.handoff-field dd.is-empty { color: var(--el-text-color-regular); font-weight: 400; }

.handoff-notice {
  margin: 0;
  padding: 2px 12px 10px;
  color: var(--el-text-color-regular);
  font-size: 13px;
}

.handoff-confirm.el-button--primary {
  --el-button-bg-color: #2357d1;
  --el-button-border-color: #2357d1;
  --el-button-hover-bg-color: #1846b7;
  --el-button-hover-border-color: #1846b7;
  min-width: 86px;
}

@media (max-width: 500px) {
  .handoff-options { grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .handoff-option :deep(.el-radio-button__inner) {
    flex-direction: row;
    align-items: center;
    gap: 10px;
    padding: 8px 40px 8px 10px;
  }
  .handoff-option :deep(.el-radio-button__inner)::after { top: calc(50% - 8px); }
}

@media (max-width: 360px) {
  .handoff-fields { grid-template-columns: minmax(0, 1fr); }
}

@media (prefers-reduced-motion: reduce) {
  .handoff-option :deep(.el-radio-button__inner) { transition: none; }
}

.phage-library + .phage-library {
  margin-top: 18px;
}

.library-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 32px;
  margin: 0 0 8px;
  font-size: 14px;
}

.library-summary div {
  display: flex;
  gap: 8px;
  min-width: 0;
}

.library-summary dt {
  flex-shrink: 0;
  color: var(--el-text-color-secondary);
}

.library-summary dd {
  margin: 0;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.handoff-content {
  overflow-wrap: anywhere;
}

.handoff-buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin: 18px 0 12px;
}

.handoff-buttons .el-button {
  flex: 1;
  margin: 0;
}

.display-preview {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(230px, 100%), 1fr));
  gap: 14px 20px;
  max-height: 55vh;
  margin: 0 0 16px;
  overflow-y: auto;
}

.display-preview div {
  display: flex;
  gap: 12px;
  line-height: 1.6;
}

.display-preview dt {
  flex: 0 0 4em;
  color: var(--el-text-color-secondary);
  text-align: right;
}

.display-preview dd {
  margin: 0;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.phage-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  justify-content: center;
}

.phage-actions .el-button {
  --el-button-bg-color: color-mix(in srgb, var(--phage-accent) 11%, var(--el-bg-color));
  --el-button-border-color: color-mix(in srgb, var(--phage-accent) 36%, transparent);
  --el-button-text-color: var(--phage-ink);
  --el-button-hover-bg-color: color-mix(in srgb, var(--phage-glow) 18%, var(--el-bg-color));
  --el-button-hover-border-color: color-mix(in srgb, var(--phage-accent) 72%, transparent);
  --el-button-hover-text-color: var(--phage-ink);
  --el-button-active-bg-color: color-mix(in srgb, var(--phage-accent) 24%, var(--el-bg-color));
  --el-button-active-border-color: var(--phage-accent);
  --el-button-active-text-color: var(--phage-ink);
  --el-button-disabled-bg-color: color-mix(in srgb, var(--phage-accent) 5%, var(--el-bg-color));
  --el-button-disabled-border-color: color-mix(in srgb, var(--phage-accent) 15%, transparent);
  --el-button-disabled-text-color: color-mix(in srgb, var(--phage-ink) 45%, var(--el-text-color-placeholder));
  background-image: linear-gradient(
    135deg,
    color-mix(in srgb, var(--phage-glow) 10%, transparent),
    transparent 65%
  );
  border-radius: var(--list-chip-radius);
  font-weight: 600;
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 78%),
    0 2px 8px -3px color-mix(in srgb, var(--phage-glow) 30%, transparent);
  transition:
    transform 150ms var(--phage-ease-out),
    background-color 150ms ease,
    border-color 150ms ease,
    color 150ms ease,
    box-shadow 150ms var(--phage-ease-out);
}

.phage-actions .el-button:not(.is-disabled):active {
  transform: scale(0.965);
  box-shadow: inset 0 1px 2px color-mix(in srgb, var(--phage-ink) 20%, transparent);
}

.phage-actions .el-button:not(.is-disabled):focus-visible {
  outline: none;
  box-shadow:
    0 0 0 2px var(--el-bg-color),
    0 0 0 4px color-mix(in srgb, var(--phage-glow) 55%, transparent);
}

.phage-actions .el-button.is-disabled {
  background-image: none;
  box-shadow: none;
}

.phage-actions .el-button + .el-button {
  margin-left: 0;
}

@media (hover: hover) and (pointer: fine) {
  .phage-filters :deep(.el-input__wrapper:not(.is-focus):hover),
  .phage-filters :deep(.el-select__wrapper:not(.is-focused):hover) {
    background: linear-gradient(
      135deg,
      color-mix(in srgb, var(--phage-accent) 10%, var(--el-bg-color)),
      color-mix(in srgb, var(--phage-glow) 5%, var(--el-bg-color))
    );
    box-shadow:
      inset 0 1px 0 rgb(255 255 255 / 84%),
      inset 0 0 0 1px color-mix(in srgb, var(--phage-accent) 68%, transparent),
      0 0 10px -2px color-mix(in srgb, var(--phage-glow) 38%, transparent);
  }

  .phage-actions .el-button:not(.is-disabled):hover {
    box-shadow:
      inset 0 1px 0 rgb(255 255 255 / 86%),
      0 0 12px -2px color-mix(in srgb, var(--phage-glow) 50%, transparent);
  }
}

@media (prefers-reduced-motion: reduce) {
  .phage-filters :deep(.el-input__wrapper),
  .phage-filters :deep(.el-select__wrapper),
  .phage-filters :deep(.el-input__prefix),
  .phage-filters :deep(.el-select__caret),
  .phage-actions .el-button {
    transition: background-color 150ms ease, border-color 150ms ease, box-shadow 150ms ease, color 150ms ease;
  }

  .phage-actions .el-button:not(.is-disabled):active {
    transform: none;
  }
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
</style>
