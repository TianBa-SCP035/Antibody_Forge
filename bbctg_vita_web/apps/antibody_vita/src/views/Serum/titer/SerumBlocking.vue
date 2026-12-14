<template>
  <div class="blocking-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">阻断实验</h1>
        <p class="page-subtitle">只显示免疫方案选了测阻断、并且已经选鼠确定的效价工单。点一行看板、结论和实验材料；测序下到发现工作台。</p>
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
        empty-text="还没有选鼠确定的阻断实验"
        @row-click="openDetail"
      >
        <el-table-column label="项目编号" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="list-code-text is-clickable" @click.stop="openProject(row)">{{ row.project_code }}</span>
          </template>
        </el-table-column>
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
        <el-table-column label="测序" width="100" align="center">
          <template #default="{ row }">
            <el-button class="list-table-action-btn" type="warning" plain :icon="DataAnalysis" @click.stop="goSequencing(row)">
              测序
            </el-button>
          </template>
        </el-table-column>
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
          <el-button v-if="canEdit" plain @click="addRow">加一行</el-button>
        </div>
        <el-table :data="conclusionRows" border size="large" class="list-data-table" empty-text="还没有结论">
          <el-table-column label="小鼠ID" min-width="180">
            <template #default="{ row }">
              <el-select
                v-if="canEdit && mouseIds.length"
                v-model="row.mouse_id"
                filterable
                clearable
                placeholder="选择"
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

      <section class="conclusion-section">
        <h2 class="plate-title">实验材料</h2>
        <div class="material-grid">
        <div v-for="table in materialTables" :key="table.key" class="material-block">
          <div class="conclusion-head">
            <h3 class="material-title">{{ table.title }}</h3>
            <el-button v-if="canEdit" plain @click="addMaterialRow(table.key)">加一行</el-button>
          </div>
          <el-table :data="materials[table.key]" border size="large" class="list-data-table" empty-text="还没有">
            <el-table-column v-for="column in table.columns" :key="column.key" :label="column.label" min-width="140">
              <template #default="{ row }">
                <el-input v-if="canEdit" v-model="row[column.key]" :maxlength="column.max" clearable />
                <span v-else>{{ row[column.key] }}</span>
              </template>
            </el-table-column>
            <el-table-column v-if="canEdit" label="操作" width="90" align="center">
              <template #default="{ $index }">
                <el-button link type="primary" @click="removeMaterialRow(table.key, $index)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
        </div>
        <div v-if="canEdit" class="conclusion-actions">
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
import { DataAnalysis } from '@element-plus/icons-vue';
import { ElButton, ElCard, ElCheckbox, ElInput, ElMessage, ElOption, ElPagination, ElSelect, ElTable, ElTableColumn, ElUpload } from 'element-plus';
import { markRaw } from 'vue';
import { useUserStore } from '@vben/stores';

import {
  DISCOVERY_WORKBENCH_CREATED_KEY,
  DISCOVERY_WORKBENCH_EDIT,
  DISCOVERY_WORKBENCH_IMMUNE_EDIT,
  DISCOVERY_WORKBENCH_PAGE,
} from '#/api/discoveryWorkbench';
import { notifyApiError } from '#/api/errors';
import { fetchBlockingDetail, fetchBlockingList, saveBlockingBoard, saveBlockingConclusions, saveBlockingMaterials, saveIndexFile } from '#/api/serum';
import { hasAccessCode } from '#/utils/accessCode';
import { downloadFile } from '#/utils/file-resource';
import { canEditTiterOrderRecord, canManageSerumTiterFiles } from '#/utils/serumPermission';
import { handoffTiterToDiscovery } from '#/utils/titerDiscoveryHandoff';

import TiterMouseSelectWizard from './TiterMouseSelectWizard.vue';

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
    ElUpload,
    TiterMouseSelectWizard,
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
      board: emptyBoard(),
      boardKinds: BOARD_KINDS,
      fileList: [],
      savingBoard: false,
      mouseIds: [],
      conclusionRows: [],
      materials: emptyMaterials(),
      materialTables: MATERIAL_TABLES,
      savingMaterials: false,
      discoveryWizardVisible: false,
      discoverySubmitting: false,
      sequencingOrder: null,
      DataAnalysis: markRaw(DataAnalysis),
    };
  },
  computed: {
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
    openProject(row) {
      if (row?.project_id == null || row.project_id === '') return;
      this.$router.push({ path: '/serum/detail', query: { id: row.project_id } });
    },
    blankRow(mouseId = '') {
      return { mouse_id: mouseId, concentration: '', judged: false };
    },
    rowsFromDetail(data) {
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
        this.board = readBoard(data);
        this.fileList = Array.isArray(data?.files) ? data.files : [];
        this.mouseIds = data?.mouse_ids || [];
        this.conclusionRows = this.rowsFromDetail(data);
        this.materials = this.materialsFromDetail(data);
      } catch (error) {
        this.detail = null;
        notifyApiError(error, { messages: { default: '打开阻断详情失败' } });
      } finally {
        this.detailLoading = false;
      }
    },
    closeDetail() {
      this.detail = null;
      this.board = emptyBoard();
      this.fileList = [];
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
    async saveMaterials() {
      if (!this.detail?.id || !this.canEdit) return;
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
        this.materials = this.materialsFromDetail({ materials: saved });
        ElMessage.success('实验材料已保存');
      } catch (error) {
        notifyApiError(error, { messages: { default: '实验材料保存失败' } });
      } finally {
        this.savingMaterials = false;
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

.list-pagination {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
