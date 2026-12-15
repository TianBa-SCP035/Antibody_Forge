<template>
  <div class="blocking-detail">
    <header class="detail-overview">
      <div class="detail-topbar">
        <el-button text :icon="ArrowLeft" class="back-button" :disabled="busy" @click="goBack">返回列表</el-button>
        <div class="topbar-identity">
          <h1 class="detail-title">阻断实验详情</h1>
          <span v-if="detail" class="detail-code" :title="detail.titer_order_id || `#${detail.id}`">
            {{ detail.titer_order_id || `#${detail.id}` }}
          </span>
        </div>
        <div v-if="detail && (detail.serum_status || detail.priority)" class="topbar-state">
          <span v-if="detail.serum_status" class="status-group">
            <span class="status-label">血清状态</span>
            <span class="status-badge" :class="`tone-${serumStatusTone}`">{{ detail.serum_status }}</span>
          </span>
          <span v-if="detail.priority" class="status-badge" :class="`tone-${priorityTone}`" title="优先级">
            {{ detail.priority }}
          </span>
        </div>
        <div class="topbar-right">
          <span v-if="busy" class="save-hint is-busy" role="status">
            <i />{{ uploading ? '上传中…' : '保存中…' }}
          </span>
          <span v-else-if="conclusionsEditing || materialsEditing" class="save-hint is-editing" role="status">
            <i />草稿未保存
          </span>
          <span v-else-if="detail && !canEdit && !canUploadFiles" class="save-hint is-readonly">
            <i />只读
          </span>
        </div>
      </div>

      <div v-if="detail" class="sample-strip">
        <div class="strip-label">
          <strong>记录概览</strong>
        </div>
        <dl class="detail-summary">
          <div>
            <dt>项目编号</dt>
            <dd class="is-code" :title="detail.project_code || '—'">{{ detail.project_code || '—' }}</dd>
          </div>
          <div>
            <dt>实验号</dt>
            <dd class="is-code" :title="detail.experiment_id || '—'">{{ detail.experiment_id || '—' }}</dd>
          </div>
          <div>
            <dt>靶点</dt>
            <dd :title="detail.target_name || '—'">{{ detail.target_name || '—' }}</dd>
          </div>
          <div>
            <dt>采血日期</dt>
            <dd class="is-num">{{ detail.blood_collection_date || '—' }}</dd>
          </div>
          <div>
            <dt>免疫负责人</dt>
            <dd :title="detail.immune_owner || '—'">{{ detail.immune_owner || '—' }}</dd>
          </div>
          <div>
            <dt>效价负责人</dt>
            <dd :title="ownersText">{{ ownersText }}</dd>
          </div>
        </dl>
      </div>
    </header>

    <div v-if="detailLoading" class="detail-section state-panel" role="status">
      <span class="state-dot" aria-hidden="true" />
      <span>正在加载阻断记录…</span>
    </div>
    <div v-else-if="loadError" class="detail-section state-panel is-error" role="alert">
      <span class="state-text">{{ loadError }}</span>
      <el-button v-if="orderId" size="small" plain @click="loadDetail(orderId)">重新加载</el-button>
    </div>

    <template v-else-if="detail">
      <section class="detail-section">
        <div class="section-bar is-open">
          <div class="section-title-group">
            <h2>结论</h2>
            <span v-if="conclusionRows.length" class="section-count">{{ conclusionRows.length }} 条</span>
            <span v-if="conclusionsEditing" class="editing-tag">编辑中</span>
          </div>
          <div class="section-bar-side">
            <el-button v-if="canEdit && !conclusionsEditing" size="small" plain @click="beginConclusionsEdit">编辑结论</el-button>
            <el-button v-else-if="canEdit && conclusionsEditing" size="small" plain :disabled="saving" @click="addRow">加一行</el-button>
          </div>
        </div>
        <div class="section-body">
          <template v-if="canEdit && conclusionsEditing">
            <div class="table-scroll">
              <el-table :data="conclusionRows" border size="small" class="list-data-table refined-edit-table" empty-text="还没有结论">
                <el-table-column label="小鼠ID" width="220">
                  <template #default="{ row }">
                    <el-select v-if="mouseIds.length" v-model="row.mouse_id" size="small" filterable clearable placeholder="选择小鼠ID" :disabled="saving">
                      <el-option v-for="mouseId in mouseIds" :key="mouseId" :label="mouseId" :value="mouseId" />
                    </el-select>
                    <el-input v-else v-model="row.mouse_id" size="small" maxlength="128" clearable placeholder="填写小鼠ID" :disabled="saving" />
                  </template>
                </el-table-column>
                <el-table-column label="阻断浓度" min-width="200">
                  <template #default="{ row }">
                    <el-input v-model="row.concentration" size="small" maxlength="128" clearable placeholder="手填" :disabled="saving" />
                  </template>
                </el-table-column>
                <el-table-column label="阻断判定" width="108" align="center">
                  <template #default="{ row }">
                    <el-checkbox v-model="row.judged" :disabled="saving" />
                  </template>
                </el-table-column>
                <el-table-column label="操作" width="84" align="center">
                  <template #default="{ $index }">
                    <el-button link type="primary" :disabled="saving" @click="removeRow($index)">删除</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </div>
            <div class="section-actions">
              <el-button size="small" :disabled="saving" @click="cancelConclusionsEdit">取消</el-button>
              <el-button size="small" type="primary" :loading="saving" @click="saveConclusions">保存</el-button>
            </div>
          </template>
          <div v-else-if="conclusionRows.length" class="conclusion-sheet">
            <div class="conclusion-sheet-head" aria-hidden="true">
              <span>序号</span>
              <span>小鼠ID</span>
              <span>阻断浓度</span>
              <span>阻断判定</span>
            </div>
            <ul class="conclusion-list">
              <li v-for="(row, index) in conclusionRows" :key="index" class="conclusion-row">
                <span class="conclusion-index">{{ index + 1 }}</span>
                <span class="conclusion-cell is-code" data-label="小鼠ID">{{ row.mouse_id || '—' }}</span>
                <span class="conclusion-cell" data-label="阻断浓度">{{ row.concentration || '—' }}</span>
                <span class="conclusion-cell is-judge" data-label="阻断判定">
                  <span class="judge-pill" :class="row.judged ? 'is-yes' : 'is-no'">{{ row.judged ? '是' : '否' }}</span>
                </span>
              </li>
            </ul>
          </div>
          <p v-else class="empty-text">还没有结论</p>
        </div>
      </section>

      <section v-if="fileList.length || canUploadFiles" class="detail-section">
        <div class="section-bar" :class="{ 'is-open': filesOpen }">
          <h2 class="section-heading-wrap">
            <button type="button" class="section-toggle" :aria-expanded="filesOpen" @click="filesOpen = !filesOpen">
              原始数据
              <span class="section-summary">{{ fileList.length ? `${fileList.length} 个文件` : '暂无文件' }}</span>
            </button>
          </h2>
        </div>
        <div v-if="filesOpen" class="section-body">
          <div class="raw-workspace" :class="{ 'has-both': canUploadFiles && fileList.length }">
            <el-upload
              v-if="canUploadFiles"
              class="raw-upload"
              action=""
              drag
              multiple
              :disabled="uploading > 0"
              :show-file-list="false"
              :http-request="uploadRawFile"
            >
              <div class="raw-upload-inner">
                <el-icon class="raw-upload-icon"><UploadFilled /></el-icon>
                <strong class="raw-upload-title">{{ uploading > 0 ? '正在上传…' : '拖拽或点击上传' }}</strong>
                <span class="raw-upload-hint">支持多选原始实验记录文件</span>
              </div>
            </el-upload>
            <div v-if="fileList.length" class="raw-file-grid">
              <div v-for="file in fileList" :key="file.id" class="raw-file-tile">
                <span class="file-ext-badge" :class="fileExtTone(file.file_name)">{{ fileExtLabel(file.file_name) }}</span>
                <div class="raw-file-copy">
                  <button type="button" class="raw-file" :title="file.file_name" @click="downloadRaw(file)">
                    {{ file.file_name }}
                  </button>
                  <small v-if="fileMetaText(file)" class="raw-file-meta">{{ fileMetaText(file) }}</small>
                </div>
                <span class="raw-file-download" aria-hidden="true">下载</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section class="detail-section">
        <div class="section-bar" :class="{ 'is-open': materialsOpen }">
          <h2 class="section-heading-wrap">
            <button type="button" class="section-toggle" :aria-expanded="materialsOpen" @click="materialsOpen = !materialsOpen">
              实验材料{{ materialsEditing ? '（编辑中）' : '' }}
              <span v-if="!materialsOpen" class="section-summary">{{ materialSummaryText }}</span>
            </button>
          </h2>
          <el-button v-if="materialsOpen && canEdit && !materialsEditing" size="small" plain @click="beginMaterialsEdit">编辑材料</el-button>
        </div>
        <div v-if="materialsOpen" class="section-body materials-body">
          <div class="material-grid">
            <div v-for="table in materialTables" :key="table.key" class="material-block" :class="{ 'is-wide': table.key === 'antigens' }">
              <div class="material-head">
                <div class="material-title-wrap">
                  <h3>{{ table.title }}</h3>
                  <span class="section-count">{{ materials[table.key].length }}</span>
                </div>
                <el-button v-if="canEdit && materialsEditing" size="small" plain :disabled="savingMaterials" @click="addMaterialRow(table.key)">加一行</el-button>
              </div>
              <div class="table-scroll">
                <el-table :data="materials[table.key]" border size="small" class="list-data-table refined-edit-table" empty-text="还没有">
                  <el-table-column v-for="column in table.columns" :key="column.key" :label="column.label" :min-width="column.minWidth || 96">
                    <template #default="{ row }">
                      <el-input v-if="canEdit && materialsEditing" v-model="row[column.key]" size="small" :maxlength="column.max" clearable :disabled="savingMaterials" />
                      <span v-else>{{ row[column.key] || '—' }}</span>
                    </template>
                  </el-table-column>
                  <el-table-column v-if="canEdit && materialsEditing" label="操作" width="68" align="center">
                    <template #default="{ $index }">
                      <el-button link type="primary" :disabled="savingMaterials" @click="removeMaterialRow(table.key, $index)">删除</el-button>
                    </template>
                  </el-table-column>
                </el-table>
              </div>
            </div>
          </div>
          <div v-if="canEdit && materialsEditing" class="section-actions">
            <el-button size="small" :disabled="savingMaterials" @click="cancelMaterialsEdit">取消</el-button>
            <el-button size="small" type="primary" :loading="savingMaterials" @click="saveMaterials">保存</el-button>
          </div>
        </div>
      </section>

      <section class="detail-section">
        <div class="section-bar" :class="{ 'is-open': boardOpen }">
          <h2 class="section-heading-wrap">
            <button type="button" class="section-toggle" :aria-expanded="boardOpen" @click="boardOpen = !boardOpen">
              阻断实验板管理
              <span v-if="!boardOpen" class="section-summary">{{ boardSummaryText }}</span>
            </button>
          </h2>
          <div v-if="boardOpen && canEdit" class="board-header-actions">
            <el-button size="small" plain :disabled="savingBoard" @click="addPlate('facs')">加 FACS 板</el-button>
            <el-button size="small" plain :disabled="savingBoard" @click="addPlate('elisa')">加 ELISA 板</el-button>
          </div>
        </div>
        <div v-if="boardOpen" class="section-body">
          <div v-if="canEdit" class="board-toolbar">
            <span class="toolbar-label">启用板型</span>
            <div class="assay-checks">
              <el-checkbox :model-value="board.facs" :disabled="savingBoard" @change="toggleAssay('facs', $event)">FACS</el-checkbox>
              <el-checkbox :model-value="board.elisa" :disabled="savingBoard" @change="toggleAssay('elisa', $event)">ELISA</el-checkbox>
            </div>
            <span v-if="!board.facs && !board.elisa" class="toolbar-hint">勾选板型或点击右上角按钮添加实验板</span>
          </div>
          <p v-else-if="!board.facs && !board.elisa" class="empty-text">还没有实验板</p>

          <div v-if="board.facs || board.elisa" class="plate-stack">
            <template v-for="kind in boardKinds" :key="kind.key">
              <div v-if="board[kind.key]" class="assay-group">
                <article v-for="(item, index) in board[kind.plates]" :key="`${kind.key}-${index}`" class="plate-block">
                  <div class="plate-head">
                    <div class="plate-title-group">
                      <span class="plate-kind-tag" :class="`is-${kind.key}`">{{ kind.label }}</span>
                      <h3>{{ kind.label }} 板 {{ index + 1 }}</h3>
                    </div>
                    <el-button v-if="canEdit" link type="danger" :disabled="savingBoard" @click="removePlate(kind.key, index)">
                      删除
                    </el-button>
                  </div>
                  <div class="plate-scroll">
                    <table class="blocking-plate">
                      <thead>
                        <tr>
                          <th class="row-label" />
                          <th
                            v-for="(column, columnIndex) in plate.columns"
                            :key="columnIndex"
                            :class="{ 'is-triplet-start': columnIndex > 0 && columnIndex % 3 === 0, 'is-control-col': columnIndex >= 9 }"
                          >
                            {{ column.dilution }}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="row in plate.rows" :key="`${kind.key}-${index}-${row.label}`">
                          <th class="row-label">{{ row.label }}</th>
                          <td
                            v-for="(well, wellIndex) in row.wells"
                            :key="`${row.label}-${wellIndex}`"
                            :class="wellCellClass(well, wellIndex)"
                          >
                            {{ well.name }}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <div class="plate-raw">
                    <div class="plate-raw-bar">
                      <div class="plate-raw-heading">
                        <h3>原始数据</h3>
                        <span class="section-count">{{ filesFor(item).length }}</span>
                      </div>
                      <el-select
                        v-if="canEdit"
                        v-model="item.file_ids"
                        size="small"
                        class="plate-file-select"
                        multiple
                        filterable
                        collapse-tags
                        collapse-tags-tooltip
                        clearable
                        placeholder="选择这一块的原始数据"
                        :disabled="savingBoard"
                        @change="saveBoard"
                      >
                        <el-option v-for="file in fileList" :key="file.id" :label="file.file_name" :value="file.id" />
                      </el-select>
                    </div>
                    <div v-if="filesFor(item).length" class="plate-file-chips">
                      <div v-for="file in filesFor(item)" :key="file.id" class="plate-file-chip">
                        <span class="file-ext-badge is-compact" :class="fileExtTone(file.file_name)">{{ fileExtLabel(file.file_name) }}</span>
                        <button type="button" class="raw-file" :title="file.file_name" @click="downloadRaw(file)">
                          {{ file.file_name }}
                        </button>
                      </div>
                    </div>
                    <p v-else class="empty-text is-compact">还没有原始数据</p>
                  </div>
                </article>
                <p v-if="!board[kind.plates].length" class="empty-text">还没有{{ kind.label }}板</p>
              </div>
            </template>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>

<script>
import { ArrowLeft, UploadFilled } from '@element-plus/icons-vue';
import {
  ElButton, ElCheckbox, ElIcon, ElInput, ElMessage, ElMessageBox, ElOption, ElSelect, ElTable, ElTableColumn, ElUpload,
} from 'element-plus';
import { useUserStore } from '@vben/stores';

import { notifyApiError } from '#/api/errors';
import {
  fetchBlockingDetail, saveBlockingBoard, saveBlockingConclusions, saveBlockingMaterials, saveIndexFile,
} from '#/api/serum';
import { downloadFile } from '#/utils/file-resource';
import { canEditTiterOrderRecord, canManageSerumTiterFiles } from '#/utils/serumPermission';
import { getSerumTiterStatusTagType, getTiterPriorityTone } from '#/utils/serumProjectStatus';

const BOARD_KINDS = [
  { key: 'facs', plates: 'facs_plates', label: 'FACS' },
  { key: 'elisa', plates: 'elisa_plates', label: 'ELISA' },
];
const MATERIAL_TABLES = [
  {
    key: 'antigens',
    title: '抗原/细胞',
    columns: [
      { key: 'material_name', label: '抗原/细胞', max: 255, minWidth: 132 },
      { key: 'batch_no', label: '批次', max: 128, minWidth: 90 },
      { key: 'passage', label: '代次', max: 64, minWidth: 72 },
      { key: 'catalog_no', label: '货号', max: 128, minWidth: 96 },
      { key: 'lot_no', label: '批号', max: 128, minWidth: 90 },
      { key: 'amount', label: '使用量', max: 128, minWidth: 84 },
      { key: 'vendor', label: '厂家', max: 128, minWidth: 96 },
    ],
  },
  {
    key: 'pcs',
    title: 'PC信息',
    columns: [
      { key: 'pc_info', label: 'PC信息', max: 255, minWidth: 128 },
      { key: 'batch_no', label: '批次', max: 128, minWidth: 92 },
      { key: 'source', label: '来源', max: 128, minWidth: 96 },
    ],
  },
  {
    key: 'secondaries',
    title: '二抗',
    columns: [
      { key: 'antibody_name', label: '二抗', max: 255, minWidth: 128 },
      { key: 'catalog_no', label: '货号', max: 128, minWidth: 92 },
      { key: 'dilution', label: '稀释倍比', max: 128, minWidth: 96 },
    ],
  },
];

function emptyMaterials() {
  return { antigens: [], pcs: [], secondaries: [] };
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

function emptyRecord() {
  return {
    detail: null,
    detailLoading: false,
    loadError: '',
    filesOpen: false,
    materialsOpen: false,
    boardOpen: false,
    plate: { columns: [], rows: [] },
    board: readBoard(),
    fileList: [],
    uploading: 0,
    savingBoard: false,
    mouseIds: [],
    conclusionRows: [],
    conclusionsEditing: false,
    conclusionSnapshot: [],
    saving: false,
    materials: emptyMaterials(),
    materialsEditing: false,
    materialsSnapshot: emptyMaterials(),
    savingMaterials: false,
  };
}

function parseId(value) {
  if (Array.isArray(value) || !/^[1-9]\d*$/.test(String(value))) return 0;
  return Number.isSafeInteger(Number(value)) ? Number(value) : 0;
}

export default {
  name: 'SerumBlockingDetail',
  components: {
    ElButton, ElCheckbox, ElIcon, ElInput, ElOption, ElSelect, ElTable, ElTableColumn, ElUpload, UploadFilled,
  },
  setup() {
    return { ArrowLeft, userStore: useUserStore() };
  },
  data() {
    return {
      ...emptyRecord(),
      boardKinds: BOARD_KINDS,
      materialTables: MATERIAL_TABLES,
      detailRequestId: 0,
      leaveConfirmation: null,
    };
  },
  computed: {
    orderId() {
      return this.$route.name === 'SerumBlockingDetail' ? parseId(this.$route.query.id) : null;
    },
    busy() {
      return this.uploading > 0 || this.saving || this.savingMaterials || this.savingBoard;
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
    ownersText() {
      const owners = this.detail?.titer_owners;
      if (Array.isArray(owners)) return owners.map((item) => String(item || '').trim()).filter(Boolean).join('、') || '—';
      return String(owners || '').trim() || '—';
    },
    serumStatusTone() {
      return this.detail?.serum_status ? getSerumTiterStatusTagType(this.detail.serum_status) : 'info';
    },
    priorityTone() {
      return getTiterPriorityTone(this.detail?.priority);
    },
    materialSummaryText() {
      const parts = MATERIAL_TABLES
        .map((table) => ({ title: table.title, count: this.materials[table.key]?.length || 0 }))
        .filter((item) => item.count > 0)
        .map((item) => `${item.title} ${item.count}`);
      return parts.length ? parts.join(' · ') : '未录入';
    },
    boardSummaryText() {
      const parts = BOARD_KINDS
        .filter((kind) => this.board[kind.key])
        .map((kind) => `${kind.label} ${this.board[kind.plates]?.length || 0} 块`);
      return parts.length ? parts.join(' · ') : '未启用板型';
    },
  },
  watch: {
    orderId: { immediate: true, handler: 'loadDetail' },
  },
  mounted() {
    // 工作台页签会包裹路由组件，不能依赖路由记录上的组件实例触发选项式守卫。
    this.removeLeaveGuard = this.$router.beforeEach(this.guardRoute);
    window.addEventListener('beforeunload', this.beforeUnload);
  },
  beforeUnmount() {
    this.detailRequestId += 1;
    this.removeLeaveGuard?.();
    window.removeEventListener('beforeunload', this.beforeUnload);
  },
  methods: {
    guardRoute(to, from) {
      if (from.name !== 'SerumBlockingDetail' || this.orderId === null) return true;
      if (to.name === from.name && parseId(to.query.id) === this.orderId) return true;
      return this.confirmLeave();
    },
    goBack() {
      if (this.busy) return;
      if (window.history.state?.back === '/serum/blocking') return this.$router.back();
      return this.$router.replace('/serum/blocking');
    },
    beforeUnload(event) {
      if (!this.busy && !this.conclusionsEditing && !this.materialsEditing) return;
      event.preventDefault();
      event.returnValue = '';
    },
    confirmLeave() {
      if (this.busy) {
        ElMessage.warning(this.uploading ? '正在上传，请稍后再离开' : '正在保存，请稍后再离开');
        return false;
      }
      if (!this.conclusionsEditing && !this.materialsEditing) return true;
      if (!this.leaveConfirmation) {
        const requestId = this.detailRequestId;
        this.leaveConfirmation = ElMessageBox.confirm('离开将放弃正在编辑的结论或实验材料。', '放弃编辑？', {
          confirmButtonText: '放弃并离开', cancelButtonText: '继续编辑', type: 'warning',
        }).then(
          () => requestId === this.detailRequestId && !this.busy,
          () => false,
        ).finally(() => { this.leaveConfirmation = null; });
      }
      return this.leaveConfirmation;
    },
    async loadDetail(id) {
      const requestId = ++this.detailRequestId;
      Object.assign(this, emptyRecord());
      if (id === null) return;
      if (!id) {
        this.loadError = '缺少有效的阻断记录编号。';
        return;
      }
      this.detailLoading = true;
      try {
        const data = await fetchBlockingDetail(id);
        if (requestId !== this.detailRequestId) return;
        if (Number(data?.order?.id) !== id) {
          this.loadError = '未找到对应的阻断记录。';
          return;
        }
        this.plate = data?.plate || { columns: [], rows: [] };
        this.board = readBoard(data);
        this.fileList = Array.isArray(data?.files) ? data.files : [];
        this.mouseIds = data?.mouse_ids || [];
        this.conclusionRows = this.rowsFromDetail(data);
        this.materials = this.materialsFromDetail(data);
        this.detail = data.order;
      } catch (error) {
        if (requestId !== this.detailRequestId) return;
        this.loadError = '阻断详情加载失败。';
        notifyApiError(error, { messages: { default: '打开阻断详情失败' } });
      } finally {
        if (requestId === this.detailRequestId) this.detailLoading = false;
      }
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
      const requestId = this.detailRequestId;
      const formData = new FormData();
      formData.append('file', param.file);
      formData.append('experiment_id', experimentId);
      this.uploading += 1;
      try {
        const saved = await saveIndexFile(formData);
        if (requestId !== this.detailRequestId) return;
        if (saved?.id && !this.fileList.some((item) => item.id === saved.id)) {
          this.fileList.push(saved);
        }
        ElMessage.success('上传成功');
      } catch (error) {
        if (requestId === this.detailRequestId) notifyApiError(error, { messages: { default: '上传原始数据失败' } });
      } finally {
        if (requestId === this.detailRequestId) this.uploading -= 1;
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
      if (!this.detail?.id || !this.canEdit || this.savingBoard) return false;
      const requestId = this.detailRequestId;
      this.savingBoard = true;
      try {
        const data = await saveBlockingBoard({
          id: this.detail.id,
          facs: !!this.board.facs,
          elisa: !!this.board.elisa,
          facs_plates: this.board.facs_plates.map((item) => ({ file_ids: item.file_ids || [] })),
          elisa_plates: this.board.elisa_plates.map((item) => ({ file_ids: item.file_ids || [] })),
        });
        if (requestId !== this.detailRequestId) return false;
        this.board = readBoard(data);
        return true;
      } catch (error) {
        if (requestId === this.detailRequestId) notifyApiError(error, { messages: { default: '板选择保存失败' } });
        return false;
      } finally {
        if (requestId === this.detailRequestId) this.savingBoard = false;
      }
    },
    async toggleAssay(kind, checked) {
      if (!this.canEdit || this.savingBoard) return;
      const requestId = this.detailRequestId;
      const snapshot = JSON.parse(JSON.stringify(this.board));
      this.board[kind] = !!checked;
      const platesKey = `${kind}_plates`;
      if (checked && !this.board[platesKey].length) {
        this.board[platesKey].push({ file_ids: [] });
      }
      if (!(await this.saveBoard()) && requestId === this.detailRequestId) this.board = snapshot;
    },
    async addPlate(kind) {
      if (!this.canEdit || this.savingBoard) return;
      const requestId = this.detailRequestId;
      const snapshot = JSON.parse(JSON.stringify(this.board));
      this.board[kind] = true;
      this.board[`${kind}_plates`].push({ file_ids: [] });
      if (!(await this.saveBoard()) && requestId === this.detailRequestId) this.board = snapshot;
    },
    async removePlate(kind, index) {
      if (!this.canEdit || this.savingBoard) return;
      const requestId = this.detailRequestId;
      const item = this.board[`${kind}_plates`]?.[index];
      if (!item) return;
      try {
        await ElMessageBox.confirm(`确定删除 ${kind.toUpperCase()} 板 ${index + 1} 及其文件关联？原始文件会保留。`, '删除确认', {
          confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning',
        });
      } catch {
        return;
      }
      if (requestId !== this.detailRequestId || this.savingBoard || !this.canEdit || this.board[`${kind}_plates`][index] !== item) return;
      const snapshot = JSON.parse(JSON.stringify(this.board));
      this.board[`${kind}_plates`].splice(index, 1);
      if (!(await this.saveBoard()) && requestId === this.detailRequestId) this.board = snapshot;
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
    fileExtLabel(filename) {
      const text = String(filename || '').trim();
      const dot = text.lastIndexOf('.');
      if (dot <= 0 || dot === text.length - 1) return 'FILE';
      return text.slice(dot + 1, dot + 6).toUpperCase();
    },
    fileExtTone(filename) {
      const ext = this.fileExtLabel(filename).toLowerCase();
      if (['xls', 'xlsx', 'csv'].includes(ext)) return 'is-excel';
      if (['doc', 'docx'].includes(ext)) return 'is-word';
      if (['ppt', 'pptx'].includes(ext)) return 'is-ppt';
      if (ext === 'pdf') return 'is-pdf';
      if (['zip', 'rar', '7z'].includes(ext)) return 'is-zip';
      if (['jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp', 'svg'].includes(ext)) return 'is-image';
      return '';
    },
    fileMetaText(file) {
      const date = String(file?.created_time || '').trim().split(' ')[0];
      const user = String(file?.upload_user || '').trim();
      const source = file?.source === 'mega' ? '镁伽' : '';
      return [source, date, user].filter(Boolean).join(' · ');
    },
    wellCellClass(well, wellIndex) {
      const name = String(well?.name || '').trim();
      return {
        'is-triplet-start': wellIndex > 0 && wellIndex % 3 === 0,
        'is-control-col': wellIndex >= 9,
        'is-empty': !name,
        'is-pc': name === 'PC',
        'is-nc': name === '无关血清' || name.startsWith('NC'),
      };
    },
  },
};
</script>

<style scoped>
.blocking-detail {
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: var(--list-page-gap);
  min-width: 0;
  min-height: 100%;
  padding: var(--list-page-padding);
  background: var(--list-page-bg);
  color: var(--el-text-color-regular);
  font-size: 14px;
}

.detail-overview,
.detail-section {
  min-width: 0;
  overflow: hidden;
  background: var(--list-surface-bg);
  border: var(--list-surface-border);
  border-radius: var(--list-surface-radius);
  box-shadow: var(--list-surface-shadow);
}

.blocking-detail h1,
.blocking-detail h2,
.blocking-detail h3 {
  margin: 0;
  color: var(--el-text-color-primary);
  font-weight: 600;
}

/* 顶栏：返回、标题单号、状态胶囊与保存提示 */
.detail-topbar {
  display: flex;
  gap: 14px;
  align-items: center;
  min-height: 60px;
  padding: 10px 18px;
  background: var(--el-bg-color);
}

.detail-overview .sample-strip {
  border-top: 1px solid var(--el-border-color-lighter);
}

.back-button {
  flex: none;
  height: 32px;
  padding: 0 14px 0 2px;
  color: var(--el-text-color-regular);
  border-right: 1px solid var(--el-border-color-light);
  border-radius: 0;
}

.back-button:hover:not(:disabled) {
  color: var(--el-color-primary);
  background: transparent;
}

.topbar-identity {
  display: flex;
  flex: 0 1 auto;
  flex-direction: column;
  min-width: 0;
}

.detail-title {
  font-size: var(--list-page-title-size);
  font-weight: var(--list-page-title-weight);
  line-height: 1.25;
}

.detail-code {
  margin-top: 3px;
  overflow: hidden;
  color: var(--el-text-color-secondary);
  font-size: var(--list-page-subtitle-size);
  font-variant-numeric: tabular-nums;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.topbar-state {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.status-group {
  display: inline-flex;
  gap: 6px;
  align-items: center;
}

.status-label {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.status-badge {
  display: inline-flex;
  align-items: center;
  height: 25px;
  padding: 0 9px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  border: 1px solid var(--el-border-color-light);
  border-radius: var(--list-chip-radius);
  background: var(--el-fill-color-light);
  color: var(--el-text-color-secondary);
}

.status-badge.tone-primary {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-7);
}

.status-badge.tone-success {
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
  border-color: var(--el-color-success-light-7);
}

.status-badge.tone-warning {
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
  border-color: var(--el-color-warning-light-7);
}

.status-badge.tone-danger {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
  border-color: var(--el-color-danger-light-7);
}

.status-badge.tone-king {
  color: var(--vita-king-text);
  background: var(--vita-king-bg);
  border-color: var(--vita-king-border);
}

.topbar-right {
  display: flex;
  flex: none;
  align-items: center;
  margin-left: auto;
}

.save-hint {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  min-height: 26px;
  padding: 3px 10px;
  font-size: 12px;
  line-height: 18px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 999px;
}

.save-hint i,
.state-dot {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.save-hint.is-busy {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-7);
}

.save-hint.is-busy i,
.state-dot {
  background: var(--el-color-primary);
}

.save-hint.is-editing {
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
  border-color: var(--el-color-warning-light-7);
}

.save-hint.is-editing i {
  background: var(--el-color-warning);
}

.save-hint.is-readonly {
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
  border-color: var(--el-border-color-light);
}

.save-hint.is-readonly i {
  background: var(--el-text-color-placeholder);
}

/* 记录概览条 */
.sample-strip {
  display: flex;
  gap: 16px;
  align-items: center;
  min-height: 54px;
  padding: 9px 18px;
  background: var(--el-fill-color-extra-light);
}

.strip-label {
  flex: none;
  padding-right: 16px;
  border-right: 1px solid var(--el-border-color-light);
}

.strip-label strong {
  display: block;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 600;
}

.detail-summary {
  display: grid;
  flex: 1;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 6px 18px;
  min-width: 0;
  margin: 0;
}

.detail-summary > div {
  min-width: 0;
}

.detail-summary dt {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.3;
}

.detail-summary dd {
  margin: 2px 0 0;
  overflow: hidden;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-summary dd.is-code,
.conclusion-cell.is-code {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-weight: 600;
}

.detail-summary dd.is-num,
.conclusion-index {
  font-variant-numeric: tabular-nums;
}

/* 加载与异常提示条 */
.state-panel {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 14px;
  align-items: center;
  min-height: 50px;
  padding: 12px 18px;
  color: var(--el-text-color-secondary);
}

.state-panel.is-error {
  justify-content: space-between;
  color: var(--el-color-danger);
  border-color: var(--el-color-danger-light-7);
}

.state-text {
  min-width: 0;
  overflow-wrap: anywhere;
}

/* 分区标题栏与内容体 */
.section-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
  justify-content: space-between;
  min-height: 46px;
  padding: 8px 16px;
  background: var(--el-bg-color);
  transition: background-color 0.16s ease;
}

.section-bar:not(.is-open):hover {
  background: var(--el-fill-color-extra-light);
}

.section-bar.is-open {
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.section-title-group,
.material-title-wrap,
.plate-title-group,
.plate-raw-heading {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.section-heading-wrap {
  display: flex;
  flex: 1 1 200px;
  min-width: 0;
}

.blocking-detail h2 {
  font-size: 15px;
}

.blocking-detail h3 {
  font-size: 13px;
}

.section-toggle {
  display: inline-flex;
  gap: 8px;
  align-items: center;
  width: 100%;
  padding: 4px 0;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  background: none;
  border: 0;
}

.section-toggle::before {
  flex: none;
  width: 6px;
  height: 6px;
  content: '';
  border-right: 1.5px solid var(--el-text-color-secondary);
  border-bottom: 1.5px solid var(--el-text-color-secondary);
  transform: rotate(-45deg);
  transition: transform 0.16s ease, border-color 0.16s ease;
}

.section-toggle:hover::before {
  border-color: var(--el-color-primary);
}

.section-toggle[aria-expanded='true']::before {
  transform: rotate(45deg);
}

.section-toggle:focus-visible,
.raw-file:focus-visible {
  outline: 2px solid var(--el-color-primary-light-5);
  outline-offset: 2px;
  border-radius: var(--list-inner-radius);
}

.section-bar-side,
.board-header-actions {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.section-bar-side :deep(.el-button + .el-button),
.board-header-actions :deep(.el-button + .el-button),
.section-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.section-summary {
  max-width: 55%;
  margin-left: auto;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  font-weight: 400;
  font-variant-numeric: tabular-nums;
  text-align: right;
  overflow-wrap: anywhere;
}

.section-count {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 7px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  font-weight: 500;
  background: var(--el-fill-color-light);
  border-radius: 999px;
}

.editing-tag {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 7px;
  color: var(--el-color-warning);
  font-size: 12px;
  font-weight: 500;
  background: var(--el-color-warning-light-9);
  border: 1px solid var(--el-color-warning-light-7);
  border-radius: 999px;
}

.section-body {
  padding: 14px 16px;
}

.empty-text {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.empty-text.is-compact {
  font-size: 12px;
}

/* 结论只读表式清单 */
.conclusion-sheet {
  overflow: hidden;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--list-mid-radius);
}

.conclusion-sheet-head,
.conclusion-row {
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr) minmax(0, 1fr) minmax(88px, 20%);
  gap: 8px 16px;
  align-items: center;
  padding: 0 14px;
}

.conclusion-sheet-head {
  height: 34px;
  background: var(--list-table-header-bg);
  color: var(--list-table-header-color);
  font-size: 12px;
  font-weight: var(--list-table-header-weight);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.conclusion-sheet-head span:last-child,
.conclusion-cell.is-judge {
  text-align: center;
}

.conclusion-list {
  max-height: 38vh;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}

.conclusion-row {
  min-height: 36px;
  padding-top: 6px;
  padding-bottom: 6px;
  font-size: 13px;
}

.conclusion-row + .conclusion-row {
  border-top: 1px solid var(--el-border-color-lighter);
}

.conclusion-row:hover {
  background: var(--el-fill-color-extra-light);
}

.conclusion-index {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.conclusion-cell {
  min-width: 0;
  overflow-wrap: anywhere;
}

.judge-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 34px;
  height: 22px;
  padding: 0 8px;
  font-size: 12px;
  font-weight: 600;
  border-radius: 999px;
}

.judge-pill.is-yes {
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
  border: 1px solid var(--el-color-success-light-7);
}

.judge-pill.is-no {
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-lighter);
}

/* 表格编辑与紧凑输入 */
.table-scroll,
.plate-scroll {
  min-width: 0;
  max-width: 100%;
  overflow-x: auto;
}

.refined-edit-table :deep(.el-select),
.refined-edit-table :deep(.el-input) {
  width: 100%;
}

.refined-edit-table :deep(.el-table__cell) {
  padding: 5px 0;
}

.section-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}

/* 原始数据上传与文件砖 */
.raw-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}

.raw-workspace.has-both {
  grid-template-columns: 236px minmax(0, 1fr);
}

.raw-upload :deep(.el-upload) {
  display: block;
  width: 100%;
}

.raw-upload :deep(.el-upload-dragger) {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  min-height: 92px;
  padding: 12px 14px;
  background: var(--el-color-primary-light-9);
  border: 1px dashed var(--el-color-primary-light-5);
  border-radius: var(--list-chip-radius);
  transition: background-color 0.16s ease, border-color 0.16s ease;
}

.raw-upload :deep(.el-upload-dragger:hover) {
  background: var(--el-color-primary-light-8);
  border-color: var(--el-color-primary);
}

.raw-upload-inner {
  display: flex;
  flex-direction: column;
  gap: 3px;
  align-items: center;
  text-align: center;
}

.raw-upload-icon {
  margin-bottom: 2px;
  color: var(--el-color-primary);
  font-size: 20px;
}

.raw-upload-title {
  color: var(--el-color-primary);
  font-size: 13px;
  font-weight: 600;
}

.raw-upload-hint {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.raw-file-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(230px, 100%), 1fr));
  gap: 8px;
}

.raw-file-tile {
  position: relative;
  display: grid;
  grid-template-columns: 40px minmax(0, 1fr) auto;
  gap: 10px;
  align-items: center;
  min-width: 0;
  padding: 8px 12px 8px 9px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: var(--list-chip-radius);
  transition: border-color 0.16s ease, background-color 0.16s ease;
}

.raw-file-tile:hover {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-5);
}

.file-ext-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 28px;
  padding: 0 5px;
  overflow: hidden;
  color: #fff;
  font: 600 10px/1 Arial, sans-serif;
  letter-spacing: 0.2px;
  background: #7f8a99;
  border-radius: var(--list-inner-radius);
}

.file-ext-badge.is-compact {
  height: 18px;
  padding: 0 4px;
  font-size: 9px;
}

.file-ext-badge.is-excel { background: #217346; }
.file-ext-badge.is-word { background: #2b579a; }
.file-ext-badge.is-ppt { background: #d24726; }
.file-ext-badge.is-pdf { background: #b30b00; }
.file-ext-badge.is-zip { background: #c8841c; }
.file-ext-badge.is-image { background: var(--el-color-primary); }

.raw-file-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.raw-file {
  max-width: 100%;
  padding: 0;
  overflow: hidden;
  color: var(--el-text-color-primary);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
  background: none;
  border: 0;
}

.raw-file-tile .raw-file::after,
.plate-file-chip .raw-file::after {
  position: absolute;
  inset: 0;
  content: '';
}

.raw-file-meta {
  overflow: hidden;
  color: var(--el-text-color-secondary);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.raw-file-download {
  color: var(--el-color-primary);
  font-size: 12px;
  font-weight: 500;
}

/* 实验材料三表分组（宽屏三列并排，中屏上一下二，小屏单列） */
.materials-body {
  container-type: inline-size;
}

.material-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.75fr) minmax(0, 1fr) minmax(0, 1fr);
  gap: var(--list-page-gap);
  align-items: start;
}

.material-block {
  min-width: 0;
  padding: 10px 12px 12px;
  background: var(--list-mid-bg);
  border: var(--list-mid-border);
  border-radius: var(--list-mid-radius);
}

.material-head {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  min-height: 28px;
  margin-bottom: 8px;
}

@container (max-width: 1220px) {
  .material-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .material-block.is-wide {
    grid-column: 1 / -1;
  }
}

@container (max-width: 720px) {
  .material-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* 阻断实验板管理 */
.board-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  align-items: center;
  padding: 8px 12px;
  background: var(--list-mid-bg);
  border: var(--list-mid-border);
  border-radius: var(--list-mid-radius);
}

.toolbar-label {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  font-weight: 600;
}

.assay-checks {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
}

.toolbar-hint {
  margin-left: auto;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.plate-stack,
.assay-group {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.board-toolbar + .plate-stack {
  margin-top: 12px;
}

.plate-block {
  min-width: 0;
  overflow: hidden;
  background: var(--el-bg-color);
  border: var(--list-mid-border);
  border-radius: var(--list-mid-radius);
}

.plate-head {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  min-height: 40px;
  padding: 6px 12px;
  background: var(--list-mid-bg);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.plate-kind-tag {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 7px;
  font-size: 11px;
  font-weight: 600;
  border-radius: var(--list-inner-radius);
}

.plate-kind-tag.is-facs {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.plate-kind-tag.is-elisa {
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
}

.blocking-plate {
  width: 100%;
  min-width: 1020px;
  border-collapse: collapse;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.blocking-plate th,
.blocking-plate td {
  padding: 7px 6px;
  text-align: center;
  white-space: nowrap;
  border: 1px solid var(--el-border-color-lighter);
}

.blocking-plate tr > :first-child {
  border-left: 0;
}

.blocking-plate tr > :last-child {
  border-right: 0;
}

.blocking-plate thead tr > th {
  border-top: 0;
}

.blocking-plate tbody tr:last-child > * {
  border-bottom: 0;
}

.blocking-plate thead th,
.blocking-plate .row-label {
  background: var(--list-table-header-bg);
  color: var(--list-table-header-color);
  font-weight: var(--list-table-header-weight);
}

.blocking-plate .row-label {
  position: sticky;
  left: 0;
  z-index: 1;
  width: 36px;
  min-width: 36px;
}

.blocking-plate .is-triplet-start {
  border-left-color: var(--el-border-color);
}

.blocking-plate thead .is-control-col {
  color: var(--el-text-color-secondary);
}

.blocking-plate td.is-empty {
  background: var(--el-fill-color-extra-light);
}

.blocking-plate td.is-pc {
  color: var(--el-color-success);
  font-weight: 600;
  background: var(--el-color-success-light-9);
}

.blocking-plate td.is-nc {
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-lighter);
}

.plate-raw {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  background: var(--list-mid-bg);
  border-top: 1px solid var(--el-border-color-lighter);
}

.plate-raw-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
  justify-content: space-between;
}

.plate-file-select {
  width: min(360px, 100%);
}

.plate-file-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.plate-file-chip {
  position: relative;
  display: inline-flex;
  gap: 6px;
  align-items: center;
  max-width: 100%;
  min-height: 28px;
  padding: 3px 10px 3px 6px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: var(--list-chip-radius);
  transition: border-color 0.16s ease, background-color 0.16s ease;
}

.plate-file-chip:hover {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-5);
}

.plate-file-chip .raw-file {
  color: var(--el-color-primary);
  font-size: 12px;
}

/* 中屏与小屏自适应 */
@media (max-width: 1120px) {
  .detail-summary {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 860px) {
  .detail-topbar {
    flex-wrap: wrap;
    gap: 8px 12px;
    padding: 10px 14px;
  }

  .sample-strip {
    flex-direction: column;
    gap: 8px;
    align-items: stretch;
    padding: 10px 14px;
  }

  .strip-label {
    padding-right: 0;
    border-right: 0;
  }

  .raw-workspace.has-both {
    grid-template-columns: minmax(0, 1fr);
  }

  .toolbar-hint {
    flex-basis: 100%;
    margin-left: 0;
  }
}

@media (max-width: 640px) {
  .blocking-detail {
    gap: 10px;
    padding: 10px;
  }

  .detail-summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px 12px;
  }

  .section-bar,
  .section-body {
    padding-right: 12px;
    padding-left: 12px;
  }

  .conclusion-sheet-head,
  .conclusion-index {
    display: none;
  }

  .conclusion-row {
    grid-template-columns: minmax(0, 1fr);
    gap: 4px;
    padding: 10px 12px;
  }

  .conclusion-cell.is-judge {
    text-align: left;
  }

  .conclusion-cell::before {
    color: var(--el-text-color-secondary);
    font-family: inherit;
    font-size: 12px;
    font-weight: 400;
    content: attr(data-label) '：';
  }

  .plate-file-select {
    width: 100%;
  }
}

@media (prefers-reduced-motion: reduce) {
  .section-bar,
  .section-toggle::before,
  .raw-upload :deep(.el-upload-dragger),
  .raw-file-tile,
  .plate-file-chip {
    transition: none;
  }
}
</style>
