<template>
  <div class="blocking-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">阻断实验</h1>
        <p class="page-subtitle">只显示效价实验列表里勾了阻断的工单。FACS 和 ELISA 用同一张板，下面填一份结论。</p>
      </div>
      <div class="header-actions">
        <span v-if="!detail" class="total-count text-secondary">共 {{ total }} 条</span>
        <el-button v-else @click="closeDetail">返回列表</el-button>
      </div>
    </div>

    <el-card v-if="!detail" shadow="never" class="table-card list-table-card">
      <el-table
        v-loading="loading"
        :data="list"
        row-key="id"
        border
        stripe
        size="large"
        class="list-data-table blocking-list"
        style="width: 100%"
        empty-text="还没有勾选阻断的效价工单"
        @row-click="openDetail"
      >
        <el-table-column prop="project_code" label="项目编号" min-width="120" show-overflow-tooltip />
        <el-table-column prop="target_name" label="靶点" min-width="100" align="center" show-overflow-tooltip />
        <el-table-column prop="cage_position" label="笼位" min-width="110" align="center" show-overflow-tooltip />
        <el-table-column prop="blood_collection_date" label="采血日期" min-width="115" align="center" />
        <el-table-column prop="mouse_count" label="只数" min-width="80" align="center" />
        <el-table-column prop="assay_method" label="检测方法" min-width="130" align="center" show-overflow-tooltip />
        <el-table-column prop="facs_plate_count" label="FACS" min-width="80" align="center" />
        <el-table-column prop="elisa_plate_count" label="ELISA" min-width="80" align="center" />
        <el-table-column prop="immune_owner" label="免疫负责人" min-width="105" align="center" show-overflow-tooltip />
        <el-table-column label="效价负责人" min-width="140" align="center" show-overflow-tooltip>
          <template #default="{ row }">{{ ownersText(row) }}</template>
        </el-table-column>
        <el-table-column label="检测日期" min-width="140" align="center" show-overflow-tooltip>
          <template #default="{ row }">{{ datesText(row) }}</template>
        </el-table-column>
        <el-table-column prop="serum_status" label="血清状态" min-width="100" align="center" show-overflow-tooltip />
        <el-table-column prop="priority" label="优先级" min-width="90" align="center" />
        <el-table-column prop="remark" label="备注" min-width="160" align="center" show-overflow-tooltip />
        <el-table-column prop="immune_operator_remark" label="免疫实验员备注" min-width="140" align="center" />
      </el-table>
      <el-pagination
        v-show="total > 0"
        v-model:current-page="listQuery.page"
        v-model:page-size="listQuery.limit"
        :total="total"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        class="list-pagination"
        @current-change="getList"
        @size-change="handleSizeChange"
      />
    </el-card>

    <div v-else v-loading="detailLoading" class="detail-wrap">
      <section v-for="section in plateSections" :key="section" class="plate-section">
        <h2 class="plate-title">{{ section }}</h2>
        <div class="plate-scroll">
          <table class="blocking-plate">
            <thead>
              <tr>
                <th class="row-label" />
                <th v-for="(column, index) in plate.columns" :key="index">{{ column.dilution }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in plate.rows" :key="row.label">
                <th class="row-label">{{ row.label }}</th>
                <td v-for="(well, index) in row.wells" :key="`${row.label}-${index}`">{{ well.name }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="conclusion-section">
        <div class="conclusion-head">
          <h2 class="plate-title">结论</h2>
          <el-button v-if="canEdit" plain @click="addRow">加一行</el-button>
        </div>
        <el-table :data="conclusionRows" border size="large" class="list-data-table" empty-text="还没有结论">
          <el-table-column label="小鼠ID" min-width="180">
            <template #default="{ row }">
              <el-select
                v-if="canEdit && mouseIds.length"
                v-model="row.mouse_id"
                filterable
                allow-create
                default-first-option
                clearable
                placeholder="选择或填写"
              >
                <el-option v-for="mouseId in mouseIds" :key="mouseId" :label="mouseId" :value="mouseId" />
              </el-select>
              <el-input v-else-if="canEdit" v-model="row.mouse_id" maxlength="128" clearable placeholder="填写小鼠ID" />
              <span v-else>{{ row.mouse_id }}</span>
            </template>
          </el-table-column>
          <el-table-column label="阻断浓度" min-width="160">
            <template #default="{ row }">
              <el-input v-if="canEdit" v-model="row.concentration" maxlength="128" clearable placeholder="手填" />
              <span v-else>{{ row.concentration }}</span>
            </template>
          </el-table-column>
          <el-table-column label="阻断判定" width="120" align="center">
            <template #default="{ row }">
              <el-checkbox v-model="row.judged" :disabled="!canEdit" />
            </template>
          </el-table-column>
          <el-table-column v-if="canEdit" label="操作" width="90" align="center">
            <template #default="{ $index }">
              <el-button link type="primary" @click="removeRow($index)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="canEdit" class="conclusion-actions">
          <el-button type="primary" :loading="saving" @click="saveConclusions">保存</el-button>
        </div>
      </section>
    </div>
  </div>
</template>

<script>
import { ElButton, ElCard, ElCheckbox, ElInput, ElMessage, ElOption, ElPagination, ElSelect, ElTable, ElTableColumn } from 'element-plus';
import { useUserStore } from '@vben/stores';

import { notifyApiError } from '#/api/errors';
import { fetchBlockingDetail, fetchBlockingList, saveBlockingConclusions } from '#/api/serum';
import { canEditTiterOrderRecord } from '#/utils/serumPermission';

const PLATE_SECTIONS = ['FACS', 'ELISA'];

export default {
  name: 'SerumBlocking',
  components: {
    ElButton,
    ElCard,
    ElCheckbox,
    ElInput,
    ElOption,
    ElPagination,
    ElSelect,
    ElTable,
    ElTableColumn,
  },
  setup() {
    return { userStore: useUserStore() };
  },
  data() {
    return {
      loading: false,
      detailLoading: false,
      saving: false,
      list: [],
      total: 0,
      listQuery: { page: 1, limit: 20 },
      detail: null,
      plate: { columns: [], rows: [] },
      plateSections: PLATE_SECTIONS,
      mouseIds: [],
      conclusionRows: [],
    };
  },
  computed: {
    canEdit() {
      return canEditTiterOrderRecord(this.userStore.userInfo || {}, this.detail || {});
    },
  },
  created() {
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
    async getList() {
      this.loading = true;
      try {
        const data = await fetchBlockingList({ ...this.listQuery });
        this.list = data?.items || [];
        this.total = data?.total || 0;
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载阻断实验失败' } });
      } finally {
        this.loading = false;
      }
    },
    handleSizeChange() {
      this.listQuery.page = 1;
      this.getList();
    },
    blankRow(mouseId = '') {
      return { mouse_id: mouseId, concentration: '', judged: false };
    },
    rowsFromDetail(data) {
      const saved = Array.isArray(data?.conclusions) ? data.conclusions : [];
      if (saved.length) {
        return saved.map((row) => ({
          mouse_id: row.mouse_id || '',
          concentration: row.concentration || '',
          judged: !!row.judged,
        }));
      }
      const mice = Array.isArray(data?.mouse_ids) ? data.mouse_ids : [];
      if (mice.length) return mice.map((mouseId) => this.blankRow(mouseId));
      return [this.blankRow()];
    },
    async openDetail(row) {
      if (!row?.id) return;
      this.detailLoading = true;
      this.detail = { id: row.id };
      try {
        const data = await fetchBlockingDetail(row.id);
        this.detail = data?.order || null;
        this.plate = data?.plate || { columns: [], rows: [] };
        this.mouseIds = data?.mouse_ids || [];
        this.conclusionRows = this.rowsFromDetail(data);
      } catch (error) {
        this.detail = null;
        notifyApiError(error, { messages: { default: '打开阻断详情失败' } });
      } finally {
        this.detailLoading = false;
      }
    },
    closeDetail() {
      this.detail = null;
      this.getList();
    },
    addRow() {
      this.conclusionRows.push(this.blankRow());
    },
    removeRow(index) {
      this.conclusionRows.splice(index, 1);
    },
    async saveConclusions() {
      if (!this.detail?.id || !this.canEdit) return;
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
        const saved = data?.items || [];
        this.conclusionRows = saved.length
          ? saved.map((row) => ({
            mouse_id: row.mouse_id || '',
            concentration: row.concentration || '',
            judged: !!row.judged,
          }))
          : [this.blankRow()];
        ElMessage.success('结论已保存');
      } catch (error) {
        notifyApiError(error, { messages: { default: '结论保存失败' } });
      } finally {
        this.saving = false;
      }
    },
  },
};
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.blocking-page {
  min-height: 100%;
  padding: var(--list-page-padding);
  background: var(--list-page-bg);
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

.list-pagination {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
