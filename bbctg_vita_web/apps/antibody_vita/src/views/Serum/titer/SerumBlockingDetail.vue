<template>
  <div class="blocking-detail">
    <header class="detail-panel detail-overview">
      <el-button text :icon="ArrowLeft" :disabled="busy" @click="goBack">返回列表</el-button>
      <h1>阻断实验详情</h1>
      <span v-if="detail" class="detail-code">{{ detail.titer_order_id || `#${detail.id}` }}</span>
      <span v-if="busy" role="status">{{ uploading ? '上传中…' : '保存中…' }}</span>
      <span v-else-if="detail && !canEdit && !canUploadFiles">只读</span>
      <dl v-if="detail" class="detail-summary">
        <div><dt>项目编号</dt><dd>{{ detail.project_code || '—' }}</dd></div>
        <div><dt>实验号</dt><dd>{{ detail.experiment_id || '—' }}</dd></div>
        <div><dt>靶点</dt><dd>{{ detail.target_name || '—' }}</dd></div>
        <div><dt>采血日期</dt><dd>{{ detail.blood_collection_date || '—' }}</dd></div>
        <div><dt>免疫负责人</dt><dd>{{ detail.immune_owner || '—' }}</dd></div>
        <div><dt>效价负责人</dt><dd>{{ (Array.isArray(detail.titer_owners) ? detail.titer_owners.join('、') : detail.titer_owners) || '—' }}</dd></div>
        <div><dt>血清状态</dt><dd>{{ detail.serum_status || '—' }}</dd></div>
      </dl>
    </header>
    <div v-if="detailLoading" class="detail-panel" role="status">正在加载阻断记录…</div>
    <div v-else-if="loadError" class="detail-panel" role="alert">
      {{ loadError }}
      <el-button v-if="orderId" plain @click="loadDetail(orderId)">重新加载</el-button>
    </div>
    <template v-else-if="detail">
      <section class="detail-panel">
        <div class="section-head">
          <h2>结论</h2>
          <el-button v-if="canEdit && !conclusionsEditing" plain @click="beginConclusionsEdit">编辑结论</el-button>
          <el-button v-else-if="canEdit && conclusionsEditing" plain :disabled="saving" @click="addRow">加一行</el-button>
        </div>
        <template v-if="canEdit && conclusionsEditing">
          <el-table :data="conclusionRows" border size="large" class="list-data-table" empty-text="还没有结论">
            <el-table-column label="小鼠ID" min-width="180">
              <template #default="{ row }">
                <el-select v-if="mouseIds.length" v-model="row.mouse_id" filterable clearable placeholder="选择" :disabled="saving">
                  <el-option v-for="mouseId in mouseIds" :key="mouseId" :label="mouseId" :value="mouseId" />
                </el-select>
                <el-input v-else v-model="row.mouse_id" maxlength="128" clearable placeholder="填写小鼠ID" :disabled="saving" />
              </template>
            </el-table-column>
            <el-table-column label="阻断浓度" min-width="160">
              <template #default="{ row }">
                <el-input v-model="row.concentration" maxlength="128" clearable placeholder="手填" :disabled="saving" />
              </template>
            </el-table-column>
            <el-table-column label="阻断判定" width="120" align="center">
              <template #default="{ row }">
                <el-checkbox v-model="row.judged" :disabled="saving" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90" align="center">
              <template #default="{ $index }">
                <el-button link type="primary" :disabled="saving" @click="removeRow($index)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="section-actions">
            <el-button :disabled="saving" @click="cancelConclusionsEdit">取消</el-button>
            <el-button type="primary" :loading="saving" @click="saveConclusions">保存</el-button>
          </div>
        </template>
        <ul v-else-if="conclusionRows.length" class="conclusion-list">
          <li v-for="(row, index) in conclusionRows" :key="index">
            <span>小鼠ID：{{ row.mouse_id || '—' }}</span>
            <span>阻断浓度：{{ row.concentration || '—' }}</span>
            <span>阻断判定：{{ row.judged ? '是' : '否' }}</span>
          </li>
        </ul>
        <p v-else class="empty-text">还没有结论</p>
      </section>

      <section v-if="fileList.length || canUploadFiles" class="detail-panel">
        <h2>
          <button type="button" class="section-toggle" :aria-expanded="filesOpen" @click="filesOpen = !filesOpen">
            原始数据（{{ fileList.length }}）
          </button>
        </h2>
        <div v-if="filesOpen" class="section-body">
          <div v-if="fileList.length" class="raw-file-list">
            <button v-for="file in fileList" :key="file.id" type="button" class="raw-file" @click="downloadRaw(file)">
              {{ file.file_name }}
            </button>
          </div>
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
            拖拽或点击上传
          </el-upload>
        </div>
      </section>

      <section class="detail-panel">
        <h2>
          <button type="button" class="section-toggle" :aria-expanded="materialsOpen" @click="materialsOpen = !materialsOpen">
            实验材料{{ materialsEditing ? '（编辑中）' : '' }}
          </button>
        </h2>
        <div v-if="materialsOpen" class="section-body">
          <el-button v-if="canEdit && !materialsEditing" plain @click="beginMaterialsEdit">编辑材料</el-button>
          <div v-for="table in materialTables" :key="table.key" class="material-block">
            <div class="section-head">
              <h3>{{ table.title }}</h3>
              <el-button v-if="canEdit && materialsEditing" plain :disabled="savingMaterials" @click="addMaterialRow(table.key)">加一行</el-button>
            </div>
            <el-table :data="materials[table.key]" border size="large" class="list-data-table" empty-text="还没有">
              <el-table-column v-for="column in table.columns" :key="column.key" :label="column.label" min-width="140">
                <template #default="{ row }">
                  <el-input v-if="canEdit && materialsEditing" v-model="row[column.key]" :maxlength="column.max" clearable :disabled="savingMaterials" />
                  <span v-else>{{ row[column.key] }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="canEdit && materialsEditing" label="操作" width="90" align="center">
                <template #default="{ $index }">
                  <el-button link type="primary" :disabled="savingMaterials" @click="removeMaterialRow(table.key, $index)">删除</el-button>
                </template>
              </el-table-column>
            </el-table>
          </div>
          <div v-if="canEdit && materialsEditing" class="section-actions">
            <el-button :disabled="savingMaterials" @click="cancelMaterialsEdit">取消</el-button>
            <el-button type="primary" :loading="savingMaterials" @click="saveMaterials">保存</el-button>
          </div>
        </div>
      </section>

      <section class="detail-panel">
        <h2>
          <button type="button" class="section-toggle" :aria-expanded="boardOpen" @click="boardOpen = !boardOpen">
            阻断实验板管理
          </button>
        </h2>
        <div v-if="boardOpen" class="section-body">
          <div v-if="canEdit" class="section-head">
            <div>
              <el-checkbox :model-value="board.facs" :disabled="savingBoard" @change="toggleAssay('facs', $event)">FACS</el-checkbox>
              <el-checkbox :model-value="board.elisa" :disabled="savingBoard" @change="toggleAssay('elisa', $event)">ELISA</el-checkbox>
            </div>
            <div>
              <el-button plain :disabled="savingBoard" @click="addPlate('facs')">加 FACS 板</el-button>
              <el-button plain :disabled="savingBoard" @click="addPlate('elisa')">加 ELISA 板</el-button>
            </div>
          </div>
          <p v-else-if="!board.facs && !board.elisa" class="empty-text">还没有实验板</p>
          <template v-for="kind in boardKinds" :key="kind.key">
            <div v-if="board[kind.key]">
              <article v-for="(item, index) in board[kind.plates]" :key="`${kind.key}-${index}`" class="plate-block">
                <div class="section-head">
                  <h3>{{ kind.label }} 板 {{ index + 1 }}</h3>
                  <el-button v-if="canEdit" link type="danger" :disabled="savingBoard" @click="removePlate(kind.key, index)">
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
                  <h3>原始数据</h3>
                  <div v-if="filesFor(item).length" class="raw-file-list">
                    <button v-for="file in filesFor(item)" :key="file.id" type="button" class="raw-file" @click="downloadRaw(file)">
                      {{ file.file_name }}
                    </button>
                  </div>
                  <p v-else class="empty-text">还没有原始数据</p>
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
              <p v-if="!board[kind.plates].length" class="empty-text">还没有{{ kind.label }}板</p>
            </div>
          </template>
        </div>
      </section>
    </template>
  </div>
</template>

<script>
import { ArrowLeft } from '@element-plus/icons-vue';
import { ElButton, ElCheckbox, ElInput, ElMessage, ElMessageBox, ElOption, ElSelect, ElTable, ElTableColumn, ElUpload } from 'element-plus';
import { useUserStore } from '@vben/stores';

import { notifyApiError } from '#/api/errors';
import {
  fetchBlockingDetail, saveBlockingBoard, saveBlockingConclusions, saveBlockingMaterials, saveIndexFile,
} from '#/api/serum';
import { downloadFile } from '#/utils/file-resource';
import { canEditTiterOrderRecord, canManageSerumTiterFiles } from '#/utils/serumPermission';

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
  components: { ElButton, ElCheckbox, ElInput, ElOption, ElSelect, ElTable, ElTableColumn, ElUpload },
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
  },
};
</script>

<style scoped>
.blocking-detail {
  min-width: 0;
  min-height: 100%;
  padding: var(--list-page-padding);
  background: var(--list-page-bg);
  color: var(--el-text-color-regular);
  font-size: 14px;
}

.detail-panel {
  min-width: 0;
  margin-bottom: var(--list-page-gap);
  padding: 12px 16px;
  border: var(--list-surface-border);
  border-radius: var(--list-surface-radius);
  background: var(--list-surface-bg);
  box-shadow: var(--list-surface-shadow);
}

.detail-overview,
.section-head,
.raw-file-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
}

.section-head {
  justify-content: space-between;
  margin-bottom: 8px;
}

.blocking-detail h1,
.blocking-detail h2,
.blocking-detail h3 {
  margin: 0;
  color: var(--el-text-color-primary);
  font-weight: 600;
}

.blocking-detail h1 { font-size: var(--list-page-title-size); }
.blocking-detail h2 { font-size: 16px; }
.blocking-detail h3 { font-size: 14px; }

.detail-code,
.detail-summary dd,
.conclusion-list span,
.raw-file {
  overflow-wrap: anywhere;
}

.detail-summary {
  display: grid;
  flex-basis: 100%;
  min-width: 0;
  grid-template-columns: repeat(auto-fit, minmax(min(145px, 100%), 1fr));
  gap: 12px;
  margin: 4px 0 0;
}

.detail-summary dt,
.empty-text {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.detail-summary dd,
.empty-text {
  margin: 4px 0 0;
}

.conclusion-list {
  max-height: 36vh;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}

.conclusion-list li {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(180px, 100%), 1fr));
  gap: 6px 12px;
  padding: 8px 0;
}

.conclusion-list li + li {
  border-top: 1px solid var(--el-border-color-lighter);
}

.section-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 4px 0;
  border: 0;
  color: inherit;
  background: none;
  font: inherit;
  cursor: pointer;
}

.section-toggle::after {
  content: '';
  width: 8px;
  height: 8px;
  margin-right: 4px;
  border-right: 1px solid currentColor;
  border-bottom: 1px solid currentColor;
  transform: rotate(45deg);
}

.section-toggle[aria-expanded='true']::after {
  transform: rotate(225deg);
}

.section-body,
.section-actions,
.material-block,
.plate-block,
.plate-raw,
.raw-file-list + .raw-upload {
  margin-top: 12px;
}

.material-block,
.plate-scroll {
  min-width: 0;
  max-width: 100%;
  overflow-x: auto;
}

.blocking-plate {
  width: 100%;
  min-width: 1080px;
  border-collapse: collapse;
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

.plate-raw :deep(.el-select),
.plate-raw .raw-file-list {
  width: 100%;
  margin-top: 8px;
}

.raw-upload :deep(.el-upload-dragger) {
  padding: 16px;
}

.raw-file {
  max-width: 100%;
  padding: 4px 8px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--list-surface-radius);
  background: var(--el-bg-color);
  color: var(--el-color-primary);
  font-size: 13px;
  cursor: pointer;
}
</style>
