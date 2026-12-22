<script>
import { useUserStore } from '@vben/stores';
import { Edit, Plus } from '@element-plus/icons-vue';
import { ElButton, ElCheckbox, ElDialog, ElEmpty, ElMessage, ElMessageBox, ElTable, ElTableColumn } from 'element-plus';

import {
  deletePhageRecord, downloadPhageFile, fetchPhageWorkbench, handoffPhageDisplay, listPhageRecords,
  PHAGE_CREATE, PHAGE_DELETE, PHAGE_EDIT, PHAGE_HANDOFF, PHAGE_PAGE,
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
  experimentColumns, libraryColumns, phageColumns, phageColumnValues, phageDetailSections, phageDetailValue,
  phageGroups, phageHeaderColumns, phageRow, phageRows, phageViewRows, sourceColumns,
} from './phageColumns';
import PhageCreateDialog from './PhageCreateDialog.vue';
import PhageDetectionDialog from './PhageDetectionDialog.vue';
import PhageEditDialog from './PhageEditDialog.vue';
import PhageNgsDialog from './PhageNgsDialog.vue';

export default {
  name: 'DiscoveryPhage',
  components: {
    ElButton, ElCheckbox, ElDialog, ElEmpty, ElTable, ElTableColumn,
    PhageCreateDialog, PhageDetectionDialog, PhageEditDialog, PhageNgsDialog, WorkbenchDrawer, WorkbenchHeaderFilterChip, WorkbenchHeaderLabel, WorkbenchHeaderMenu,
    WorkbenchKeywordFilter, WorkbenchPageHeader, WorkbenchTableCard,
  },
  mixins: [workbenchHeaderMenuMixin],
  setup() {
    return {
      Edit, Plus, sourceColumns, libraryColumns, experimentColumns, phageDetailValue,
      userStore: useUserStore(),
      headerMenuColumns: phageHeaderColumns,
    };
  },
  data() {
    return {
      records: [],
      libraries: {},
      libraryHandoffs: {},
      groups: [],
      groupDialog: null,
      rows: [],
      upload: null,
      loading: false,
      createVisible: false,
      editingRecord: null,
      editingGroup: null,
      deleting: null,
      handoffRecord: null,
      handingOff: false,
      displayRecord: null,
      displayVisible: false,
      ngsRecord: null,
      ngsVisible: false,
      detectionRecord: null,
      detectionVisible: false,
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
    activeGroup() {
      if (this.groupDialog?.deletion) return this.groupDialog.group;
      return this.groupDialog && this.groups.find(group => group.key === this.groupDialog.key);
    },
    detailIndex() {
      return this.rows.findIndex(row => row.id === this.detailId);
    },
    detailRow() {
      return this.rows[this.detailIndex] ?? null;
    },
    detailSections() {
      return phageDetailSections(this.workbenchData ? EDITOR_SECTIONS : [], this.groups[this.detailIndex]);
    },
    canCreate() {
      return hasAccessCode(this.userStore.userInfo, PHAGE_PAGE) && hasAccessCode(this.userStore.userInfo, PHAGE_CREATE);
    },
    canEdit() {
      return hasAccessCode(this.userStore.userInfo, PHAGE_PAGE) && hasAccessCode(this.userStore.userInfo, PHAGE_EDIT);
    },
    canDelete() {
      return hasAccessCode(this.userStore.userInfo, PHAGE_PAGE) && hasAccessCode(this.userStore.userInfo, PHAGE_DELETE);
    },
    canHandoff() {
      return hasAccessCode(this.userStore.userInfo, PHAGE_PAGE) && hasAccessCode(this.userStore.userInfo, PHAGE_HANDOFF);
    },
    canHandoffLater() {
      return ['done', 'expanded'].includes(this.handoffRecord?.display_handoff_status) && !this.handingOff;
    },
    displayPreview() {
      const row = this.displayRecord;
      if (!row) return [];
      return [
        ['项目编号', row.project_code],
        ['靶点', row.target_name],
        ['靶点类型', row.target_type],
        ['PM', row.pm],
        ['小鼠品系', row.mouse_strain],
        ['上机日期', row.harvest_date],
        ['实验类型', row.experiment_type],
        ['实验目标', row.objective],
      ];
    },
    quickFilters() {
      const { fields, loadValues, ...bindings } = this.quickFilterBind;
      const statuses = phageColumns.find(column => column.field === 'project_status').options;
      return {
        ...bindings,
        fields: fields.filter(field => field.key !== 'target_name'),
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
    this.groupDialog = null;
    this.editingGroup = null;
    this.detailId = null;
    this.handoffRecord = null;
    this.displayVisible = false;
    this.displayRecord = null;
    this.ngsVisible = false;
    this.ngsRecord = null;
    this.detectionVisible = false;
    this.detectionRecord = null;
  },
  methods: {
    async loadRecords() {
      this.loading = true;
      try {
        const { items, libraries, library_handoffs, upload } = await listPhageRecords();
        this.records = items.map(phageRow);
        this.libraries = libraries ?? {};
        this.libraryHandoffs = library_handoffs ?? {};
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
    openGroup(key, mode) {
      this.closeHeaderMenu();
      this.groupDialog = { key, mode };
    },
    fullGroup(row) {
      // 编辑和删除都要展示完整来源，避免筛选后遗漏同组的其他文库或记录。
      return phageGroups(phageViewRows(this.records, this.libraries), this.libraries, this.libraryHandoffs)
        .find(item => item.records.some(record => record.id === row.id));
    },
    editGroup(row) {
      if (!this.canEdit || !this.upload || this.loading) return;
      this.closeHeaderMenu();
      const group = this.fullGroup(row);
      if (!group) return;
      if (!group.source.project_code || (!group.builds.length && group.records.length === 1)) {
        this.openForm(row);
        return;
      }
      this.editingGroup = group;
    },
    applyEdits(records) {
      const updated = new Map(records.map(record => [record.id, phageRow(record)]));
      this.records = this.records.map(row => {
        const next = updated.get(row.id);
        updated.delete(row.id);
        return next ?? row;
      });
      this.records.unshift(...Array.from(updated.values()).reverse());
      const detailKey = this.groups[this.detailIndex]?.key;
      this.getList();
      if (detailKey) this.detailId = this.groups.find(group => group.key === detailKey)?.source.id ?? null;
    },
    openForm(record = null) {
      this.editingRecord = record ? this.records.find(item => item.id === record.id) : null;
      this.createVisible = true;
    },
    openDisplayHandoff() {
      const row = this.handoffRecord;
      if (!row || !this.canHandoff || this.handingOff || row.display_handoff_status === 'expanded') return;
      this.displayRecord = row;
      this.handoffRecord = null;
    },
    async handoffDisplay() {
      const row = this.displayRecord;
      if (!this.displayVisible || !row || !this.canHandoff || this.handingOff || row.display_handoff_status === 'expanded') return;
      this.handingOff = true;
      try {
        const { record, created, library_order_id } = await handoffPhageDisplay(row.id, row.revision);
        const updated = phageRow(record);
        const index = this.records.findIndex(item => item.id === row.id);
        if (index !== -1) this.records[index] = updated;
        if (this.displayRecord === row) this.displayVisible = false;
        this.getList();
        ElMessage.success(`交接成功，${created ? '已新增' : '已关联'}噬菌体展示工单 ${library_order_id}`);
      } catch {
        // 请求拦截器显示错误，交接失败时不解锁后续入口。
      } finally {
        this.handingOff = false;
      }
    },
    openNgsHandoff() {
      if (!this.canHandoff || !this.canHandoffLater) return;
      this.ngsRecord = this.handoffRecord;
      this.handoffRecord = null;
    },
    openDetectionHandoff() {
      if (!this.canHandoff || !this.canHandoffLater) return;
      this.detectionRecord = this.handoffRecord;
      this.handoffRecord = null;
    },
    onHandoffClosed() {
      this.displayVisible = !!this.displayRecord;
      this.ngsVisible = !!this.ngsRecord;
      this.detectionVisible = !!this.detectionRecord;
    },
    toggleDetail(row) {
      this.detailId = this.detailId === row.id ? null : row.id;
    },
    deleteRecord(row) {
      if (!this.canDelete || this.deleting || this.loading) return;
      const group = this.fullGroup(row);
      if (!group) return;
      this.closeHeaderMenu();
      this.groupDialog = {
        group, deletion: true, selected: new Set(),
        mode: { key: 'experiments', label: '删除噬菌体数据' },
      };
    },
    async confirmDelete(mode) {
      const dialog = this.groupDialog;
      if (!dialog?.deletion || !this.canDelete || this.deleting || this.loading) return;
      const { group, selected } = dialog;
      const all = mode === 'all';
      if (!all && (mode !== 'selected' || !selected.size)) return;
      const ids = all ? [] : [...selected];
      const label = [group.source.project_code, group.source.target_name, group.source.target_type,
        group.source.pm, group.source.mouse_strain, group.source.harvest_date].filter(Boolean).join(' / ') || `#${group.source.id}`;
      const message = all
        ? `确定永久删除「${label}」当前主表、${group.builds.length} 条文库构建数据、${group.experiments.length} 条噬菌体产生数据及其附件？不影响上游工单。`
        : `确定永久删除「${label}」勾选的 ${ids.length} 条噬菌体产生数据及其附件？主表和文库构建数据将保留。`;
      this.deleting = mode;
      try {
        const confirmed = await ElMessageBox.confirm(message, all ? '删除当前来源的所有数据' : '删除勾选的产生数据', {
          type: 'warning', confirmButtonText: all ? '确认删除所有' : '确认删除勾选',
          confirmButtonClass: 'el-button--danger', cancelButtonText: '取消', closeOnClickModal: false,
        });
        if (confirmed !== 'confirm' || this.groupDialog !== dialog || !this.canDelete) return;
        const { removed_ids, updated } = await deletePhageRecord(group.source.id, {
          mode, selected_ids: ids, library_revisions: group.libraryRevisions,
          revisions: Object.fromEntries(group.records.map(item => [item.id, item.revision])),
        });
        const removed = new Set(removed_ids);
        this.records = this.records.filter(item => !removed.has(item.id));
        for (const id of removed) {
          delete this.libraries[id];
          delete this.libraryHandoffs[id];
        }
        this.groupDialog = null;
        this.applyEdits(updated);
        ElMessage.success(all ? '已删除当前来源的所有数据' : `已删除 ${ids.length} 条噬菌体产生数据`);
      } catch {
        // 取消确认或请求失败时保留勾选，接口错误由拦截器提示。
      } finally {
        this.deleting = null;
      }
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
    filteredGroups(query, exceptField) {
      const isLibrary = key => libraryColumns.some(column => column.field === key);
      const filters = (query.field_filters ?? []).filter(item => item.field !== exceptField);
      const buildFilters = filters.filter(item => isLibrary(item.field));
      const matches = phageRows(phageViewRows(this.records, this.libraries), {
        ...query, field_filters: filters.filter(item => !isLibrary(item.field)),
      });
      const groups = phageGroups(matches, this.libraries, this.libraryHandoffs);
      if (!buildFilters.length && !isLibrary(query.sort_field)) return groups;
      return groups.filter(group => {
        const empty = !group.builds.length;
        group.builds = phageRows(group.builds, { ...query, field_filters: buildFilters });
        return group.builds.length || (empty && phageRows([{}], { field_filters: buildFilters }).length);
      });
    },
    fetchHeaderValues(query) {
      const groups = this.filteredGroups(query, query.field);
      const builds = libraryColumns.some(column => column.field === query.field);
      const rows = groups.flatMap(group => builds ? group.builds : group.records);
      return phageColumnValues(rows, { ...query, field_filters: [] });
    },
    getList(page = this.listQuery.page, limit = this.listQuery.limit) {
      const groups = this.filteredGroups(this.buildQuery());
      this.total = groups.length;
      this.listQuery.limit = limit;
      this.listQuery.page = Math.min(page, Math.max(1, Math.ceil(this.total / limit)));
      const start = (this.listQuery.page - 1) * limit;
      this.groups = groups.slice(start, start + limit);
      this.rows = this.groups.map(group => group.source);
      if (this.groupDialog && !this.activeGroup) this.groupDialog = null;
      if (!this.detailRow) this.detailId = null;
    },
  },
};
</script>

<template>
  <div class="workbench-list-page">
    <WorkbenchPageHeader
      title="噬菌体"
      subtitle="按来源查看文库构建和噬菌体产生数据"
      :total="total"
    >
      <ElButton v-if="canCreate" type="primary" :disabled="!upload" :icon="Plus" @click="openForm()">
        新增
      </ElButton>
    </WorkbenchPageHeader>

    <WorkbenchKeywordFilter
      v-model="listQuery.target_name"
      class="phage-filters"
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
        :data="groups"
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
          v-for="column in sourceColumns"
          :key="column.field"
          :column-key="column.field"
          :label="column.label"
          :min-width="column.width + 16"
          :fixed="column.field === 'project_code'"
        >
          <template #header>
            <WorkbenchHeaderLabel
              :label="column.label"
              v-bind="headerMenuStates[column.field]"
            />
          </template>
          <template #default="{ row: { source: row } }">
            <button
              v-if="column.field === 'project_code' && row.project_code"
              type="button"
              class="list-code-text is-clickable"
              title="查看噬菌体详情"
              :aria-expanded="detailId === row.id"
              @click.stop="toggleDetail(row)"
            >{{ row.project_code }}</button>
            <template v-else>{{ row[column.field] || '—' }}</template>
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-for="mode in [{ key: 'builds', label: '文库构建数据' }, { key: 'experiments', label: '噬菌体产生数据' }]"
          :key="mode.key"
          :label="mode.label"
          min-width="148"
          align="center"
          :show-overflow-tooltip="false"
        >
          <template #default="{ row }">
            <ElButton
              link
              type="primary"
              :aria-label="`${mode.label}，${row[mode.key].length} 条`"
              aria-haspopup="dialog"
              @click.stop="openGroup(row.key, mode)"
            >
              {{ row[mode.key].length }} 条
            </ElButton>
          </template>
        </ElTableColumn>
        <ElTableColumn
          label="操作"
          fixed="right"
          align="center"
          class-name="action-column-cell"
          :show-overflow-tooltip="false"
          :width="84 + (canEdit ? 74 : 0) + (canHandoff ? 62 : 0) + (canDelete ? 62 : 0)"
        >
          <template #default="{ row: { source: row, records } }">
            <div class="phage-actions">
              <ElButton type="primary" size="small" :aria-expanded="detailId === row.id" @click.stop="toggleDetail(row)">
                详情
              </ElButton>
              <ElButton v-if="canEdit" class="phage-edit" type="primary" size="small" :icon="Edit" :disabled="!upload || loading" @click.stop="editGroup(row)">
                编辑
              </ElButton>
              <ElButton v-if="canHandoff" type="success" size="small" :disabled="!upload || handingOff || records.length !== 1" @click.stop="handoffRecord = row">
                交接
              </ElButton>
              <ElButton
                v-if="canDelete"
                type="danger"
                size="small"
                :disabled="loading || !!deleting"
                @click.stop="deleteRecord(row)"
              >
                删除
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
      v-if="canHandoff"
      :model-value="!!handoffRecord"
      title="交接"
      width="min(440px, 94vw)"
      align-center
      destroy-on-close
      :show-close="!handingOff"
      :close-on-click-modal="!handingOff"
      :close-on-press-escape="!handingOff"
      @update:model-value="handoffRecord = null"
      @closed="onHandoffClosed"
    >
      <div v-if="handoffRecord" class="handoff-content">
        <div>来源：{{ handoffRecord.project_code || '—' }}　靶点：{{ handoffRecord.target_name || '—' }}</div>
        <div class="handoff-buttons">
          <ElButton
            type="primary"
            :disabled="handoffRecord.display_handoff_status === 'expanded'"
            @click="openDisplayHandoff"
          >噬菌体展示</ElButton>
          <ElButton :disabled="!canHandoffLater" @click="openNgsHandoff">噬菌体NGS</ElButton>
          <ElButton :disabled="!canHandoffLater" @click="openDetectionHandoff">检测与合成</ElButton>
        </div>
        <div class="detail-message" role="status">
          <template v-if="handoffRecord.display_handoff_status === 'expanded'">该历史记录无需交接至噬菌体展示。</template>
          <template v-else-if="handoffRecord.display_handoff_status === 'done'">已交接至噬菌体展示，再次交接只补充工单空项。</template>
          <template v-else>请先交接至噬菌体展示。已关联的工单只补充空项。</template>
        </div>
      </div>
    </ElDialog>
    <ElDialog
      v-if="canHandoff && displayRecord"
      v-model="displayVisible"
      title="交接至噬菌体展示"
      width="min(600px, 94vw)"
      align-center
      destroy-on-close
      :show-close="!handingOff"
      :close-on-click-modal="false"
      :close-on-press-escape="!handingOff"
      @closed="displayRecord = null"
    >
      <dl class="display-preview">
        <div v-for="[label, value] in displayPreview" :key="label">
          <dt>{{ label }}</dt>
          <dd>{{ value || '—' }}</dd>
        </div>
      </dl>
      <p class="detail-message">已关联的工单只补充空项，不覆盖已有数据。靶点类型匹配后才填入靶点形式。</p>
      <template #footer>
        <ElButton :disabled="handingOff" @click="displayVisible = false">取消</ElButton>
        <ElButton type="primary" :loading="handingOff" @click="handoffDisplay">确定</ElButton>
      </template>
    </ElDialog>
    <ElDialog
      :model-value="!!activeGroup"
      :title="groupDialog?.mode.label"
      :width="groupDialog?.mode.key === 'builds' ? 'min(800px, 94vw)' : 'min(1500px, 94vw)'"
      align-center
      destroy-on-close
      :show-close="!deleting"
      :close-on-click-modal="!groupDialog?.deletion"
      :close-on-press-escape="!deleting"
      @update:model-value="groupDialog = null"
      @close="closeHeaderMenu"
    >
      <div v-if="activeGroup" class="phage-panel">
        <p class="group-summary">
          来源：{{ activeGroup.source.project_code || '—' }}　靶点：{{ activeGroup.source.target_name || '—' }}
          <template v-if="groupDialog.deletion">
            　靶点类型：{{ activeGroup.source.target_type || '—' }}　PM：{{ activeGroup.source.pm || '—' }}
            　小鼠品系：{{ activeGroup.source.mouse_strain || '—' }}　剖鼠日期：{{ activeGroup.source.harvest_date || '—' }}
          </template>
          <template v-else>　共 {{ activeGroup[groupDialog.mode.key].length }} 条</template>
        </p>
        <ElTable
          v-if="groupDialog.mode.key === 'builds'"
          :data="activeGroup.builds"
          row-key="key"
          class="list-data-table"
          empty-text="暂无文库构建数据"
          :header-cell-class-name="headerCellClassName"
          border
          @header-click="onTableHeaderClick"
        >
          <ElTableColumn
            v-for="column in libraryColumns"
            :key="column.field"
            :column-key="column.field"
            :label="column.label"
            :min-width="column.width + 16"
          >
            <template #header>
              <WorkbenchHeaderLabel :label="column.label" v-bind="headerMenuStates[column.field]" />
            </template>
            <template #default="{ row }">{{ row[column.field] || '—' }}</template>
          </ElTableColumn>
        </ElTable>
        <template v-else>
          <ElEmpty v-if="!activeGroup.entries.length" description="暂无文库构建数据和噬菌体产生数据" />
          <section v-for="entry in activeGroup.entries" :key="entry.key" class="phage-library">
            <p v-if="entry.key === 'unassigned'" class="library-summary">未关联建库的噬菌体产生数据</p>
            <dl v-else class="library-summary">
              <div v-for="column in libraryColumns" :key="column.field">
                <dt>{{ column.label }}</dt>
                <dd>{{ entry[column.field] || (column.field === 'library_code' ? '暂无编号' : '—') }}</dd>
              </div>
            </dl>
            <p v-if="!entry.records.length" class="detail-message">暂无噬菌体产生数据</p>
            <ElTable
              v-else
              :data="entry.records"
              row-key="id"
              class="list-data-table"
              :header-cell-class-name="headerCellClassName"
              border
              show-overflow-tooltip
              scrollbar-always-on
              @header-click="(...args) => !groupDialog?.deletion && onTableHeaderClick(...args)"
            >
              <ElTableColumn v-if="groupDialog.deletion" label="勾选" fixed="left" width="64" align="center">
                <template #default="{ row }">
                  <ElCheckbox
                    :aria-label="`勾选噬菌体产生数据 ${row.phage_code || row.id}`"
                    :model-value="groupDialog.selected.has(row.id)"
                    :disabled="!!deleting"
                    @change="checked => checked ? groupDialog.selected.add(row.id) : groupDialog.selected.delete(row.id)"
                  />
                </template>
              </ElTableColumn>
              <ElTableColumn
                v-for="column in experimentColumns"
                :key="column.field"
                :column-key="column.field"
                :label="column.label"
                :min-width="column.width + 16"
                :fixed="column.field === 'phage_code'"
              >
                <template #header>
                  <span v-if="groupDialog.deletion">{{ column.label }}</span>
                  <WorkbenchHeaderLabel v-else :label="column.label" v-bind="headerMenuStates[column.field]" />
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
                    >{{ name }}</ElButton>
                  </div>
                  <template v-else>{{ row[column.field] || '—' }}</template>
                </template>
              </ElTableColumn>
            </ElTable>
          </section>
        </template>
      </div>
      <template #footer>
        <div v-if="groupDialog?.deletion && canDelete" class="delete-actions">
          <span>当前来源全部明细：{{ activeGroup.builds.length }} 条文库，{{ activeGroup.experiments.length }} 条产生数据，已勾选 {{ groupDialog.selected.size }} 条</span>
          <ElButton :disabled="!!deleting" @click="groupDialog = null">取消</ElButton>
          <ElButton
            type="danger" plain :loading="deleting === 'selected'"
            :disabled="!groupDialog.selected.size || !!deleting" @click="confirmDelete('selected')"
          >删除勾选</ElButton>
          <ElButton type="danger" :loading="deleting === 'all'" :disabled="!!deleting" @click="confirmDelete('all')">删除所有</ElButton>
        </div>
        <ElButton v-else @click="groupDialog = null">关闭</ElButton>
      </template>
    </ElDialog>
    <PhageNgsDialog
      v-if="canHandoff && ngsRecord"
      v-model="ngsVisible"
      :record="ngsRecord"
      @closed="ngsRecord = null"
    />
    <PhageDetectionDialog
      v-if="canHandoff && detectionRecord"
      v-model="detectionVisible"
      :record="detectionRecord"
      @download="download"
      @closed="detectionRecord = null"
    />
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
      @saved="applyEdits"
      @closed="editingGroup = null"
    />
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
.phage-filters,
.phage-actions {
  --phage-ease-out: cubic-bezier(0.23, 1, 0.32, 1);
}

/* 科幻通透配色：冰青 / 琥珀金 / 荧光绿 / 激光红，避开厚重深蓝与深紫。 */
.phage-filters :deep(.filter-keyword),
.phage-actions .el-button--primary {
  --phage-accent: #06b6d4;
  --phage-glow: #22d3ee;
  --phage-ink: #0e7490;
}

/* 小鼠品系、项目运行状态按查询栏顺序配色。 */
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

.phage-actions .el-button--danger {
  --phage-accent: #ff2e63;
  --phage-glow: #ff5c8a;
  --phage-ink: #be123c;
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

.phage-panel {
  max-height: 65vh;
  overflow-y: auto;
}

.delete-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  row-gap: 8px;
}

.delete-actions span {
  margin-right: auto;
  color: var(--el-text-color-regular);
}

.group-summary {
  margin: 0 0 14px;
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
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

.phage-actions .el-button--danger {
  --el-button-hover-bg-color: var(--phage-accent);
  --el-button-hover-border-color: var(--phage-accent);
  --el-button-hover-text-color: #fff;
  --el-button-active-bg-color: color-mix(in srgb, var(--phage-accent) 88%, #000);
  --el-button-active-border-color: var(--el-button-active-bg-color);
  --el-button-active-text-color: #fff;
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

  .phage-actions .el-button--danger:not(.is-disabled):hover {
    background-image: linear-gradient(135deg, var(--phage-glow), var(--phage-accent));
    box-shadow:
      inset 0 1px 0 rgb(255 255 255 / 28%),
      0 0 14px -2px color-mix(in srgb, var(--phage-accent) 55%, transparent);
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
