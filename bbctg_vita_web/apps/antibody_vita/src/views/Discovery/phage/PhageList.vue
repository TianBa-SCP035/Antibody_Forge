<script>
import { useUserStore } from '@vben/stores';
import { Edit, InfoFilled, Plus } from '@element-plus/icons-vue';
import { ElButton, ElDialog, ElEmpty, ElIcon, ElMessage, ElMessageBox, ElTable, ElTableColumn, ElTooltip } from 'element-plus';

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
import { phageColumns, phageColumnValues, phageDetailSections, phageDetailValue, phageHeaderColumns, phageRow, phageRows } from './phageColumns';
import PhageCreateDialog from './PhageCreateDialog.vue';
import PhageDetectionDialog from './PhageDetectionDialog.vue';
import PhageNgsDialog from './PhageNgsDialog.vue';

export default {
  name: 'DiscoveryPhage',
  components: {
    ElButton, ElDialog, ElEmpty, ElIcon, ElTable, ElTableColumn, ElTooltip, InfoFilled,
    PhageCreateDialog, PhageDetectionDialog, PhageNgsDialog, WorkbenchDrawer, WorkbenchHeaderFilterChip, WorkbenchHeaderLabel, WorkbenchHeaderMenu,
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
      deletingId: null,
      expanding: false,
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
    async deleteRecord(row) {
      if (!this.canDelete || this.deletingId !== null || this.loading) return;
      this.deletingId = row.id;
      try {
        const label = [row.project_code, row.phage_code, row.target_name].filter(Boolean).join(' / ');
        const confirmed = await ElMessageBox.confirm(
          `确定删除噬菌体记录 #${row.id}${label ? `（${label}）` : ''} 吗？该记录及其附件将永久删除，已交接的工单不受影响。`,
          '删除噬菌体记录',
          { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消', closeOnClickModal: false },
        ).catch(() => false);
        if (!confirmed) return;
        await deletePhageRecord(row.id, row.revision);
        this.records = this.records.filter(item => item.id !== row.id);
        this.getList();
        ElMessage.success('已删除');
      } catch {
        // 接口错误由请求拦截器提示，保留原列表。
      } finally {
        this.deletingId = null;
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
          label="操作"
          fixed="right"
          align="center"
          class-name="action-column-cell"
          :show-overflow-tooltip="false"
          :width="84 + (canEdit ? 74 : 0) + (canCreate ? 82 : 0) + (canHandoff ? 62 : 0) + (canDelete ? 62 : 0)"
        >
          <template #default="{ row }">
            <div class="phage-actions">
              <ElButton type="primary" plain size="small" :aria-expanded="detailId === row.id" @click.stop="toggleDetail(row)">
                详情
              </ElButton>
              <ElButton v-if="canEdit" type="primary" plain size="small" :icon="Edit" :disabled="!upload" @click.stop="openForm(row)">
                编辑
              </ElButton>
              <ElButton v-if="canCreate" type="primary" plain size="small" :disabled="!upload" @click.stop="openForm(row, true)">
                记录展开
              </ElButton>
              <ElButton v-if="canHandoff" type="success" plain size="small" :disabled="!upload || handingOff" @click.stop="handoffRecord = row">
                交接
              </ElButton>
              <ElButton
                v-if="canDelete"
                type="danger"
                plain
                size="small"
                :loading="deletingId === row.id"
                :disabled="loading || deletingId !== null"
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
          <template v-if="handoffRecord.display_handoff_status === 'expanded'">展开记录无需交接至噬菌体展示。</template>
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
</style>
