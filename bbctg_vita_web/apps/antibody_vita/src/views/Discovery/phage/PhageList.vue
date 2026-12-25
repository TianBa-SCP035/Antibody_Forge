<script>
import { useUserStore } from '@vben/stores';
import { Edit, Plus } from '@element-plus/icons-vue';
import {
  ElButton, ElDatePicker, ElDialog, ElEmpty, ElForm, ElFormItem, ElInput, ElMessage, ElMessageBox, ElOption, ElSelect,
  ElTable, ElTableColumn, ElUpload,
} from 'element-plus';

import {
  createPhageRecord, deletePhageLibrary, deletePhageRecord, downloadPhageFile, fetchPhageWorkbench, handoffPhageDisplay,
  listPhageRecords, relocatePhageExperiment, savePhageLibrary, updatePhageRecord,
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
  experimentColumns, experimentEditGroups, experimentViewGroups, hasExperiment, libraryColumns, listColumns, phageCodeAlertTitle, phageCodeConflict, phageColumns, phageColumnValues,
  phageDetailSections, phageDetailValue, phageDraft, phageFileDraft, phageGroups, phageHeaderColumns, phageRow, phageRows,
  phageStatusStats, phageStatusView, removedFileIndices, sourceColumns, splitProjectStatus,
} from './phageColumns';
import PhageCreateDialog from './PhageCreateDialog.vue';
import PhageEditDialog from './PhageEditDialog.vue';

export default {
  name: 'DiscoveryPhage',
  components: {
    ElButton, ElDatePicker, ElDialog, ElEmpty, ElForm, ElFormItem, ElInput, ElOption, ElSelect, ElTable, ElTableColumn, ElUpload,
    PhageCreateDialog, PhageEditDialog, WorkbenchDrawer, WorkbenchHeaderFilterChip, WorkbenchHeaderLabel, WorkbenchHeaderMenu,
    WorkbenchKeywordFilter, WorkbenchPageHeader, WorkbenchTableCard,
  },
  mixins: [workbenchHeaderMenuMixin],
  setup() {
    return {
      Edit, Plus, listColumns, sourceColumns, libraryColumns, experimentColumns, experimentViewGroups,
      experimentEditGroups: experimentEditGroups(), phageDetailValue, splitProjectStatus,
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
      groupDialog: null,
      libraryDrafts: [],
      librarySaving: false,
      experimentViewKey: null,
      experimentDrafts: [],
      editingExperimentId: null,
      experimentSaving: false,
      experimentSequence: 0,
      draggingExperimentId: null,
      dropLibraryKey: null,
      rows: [],
      upload: null,
      loading: false,
      createVisible: false,
      editingGroup: null,
      deleting: null,
      handingOff: false,
      detailId: null,
      workbenchData: null,
      detailMessage: '',
      listQuery: {
        page: 1, limit: 20, sort_field: '', sort_dir: '',
        target_name: '', mouse_strain: '', project_status: '', status_view: '',
      },
      total: 0,
    };
  },
  computed: {
    activeGroup() {
      return this.groupDialog && this.groups.find(group => group.key === this.groupDialog.key);
    },
    experimentView() {
      return this.experimentViewKey && this.groups.find(group => group.key === this.experimentViewKey);
    },
    experimentSections() {
      const group = this.experimentView;
      if (!group) return [];
      if (!group.builds.length) {
        return [{
          key: 'source', flat: true, library_code: '', effective_library_size: '', library_completed_at: '',
          records: group.experiments,
        }];
      }
      return group.entries;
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
    statusStats() {
      return phageStatusStats(phageGroups(this.sources, this.libraries, this.records, this.orderViews));
    },
    quickFilters() {
      const { fields, loadValues, ...bindings } = this.quickFilterBind;
      const statuses = phageColumns.find(column => column.field === 'project_status').options;
      return {
        ...bindings,
        fields: fields.filter(field => field.key !== 'target_name').map(field => (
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
    this.groupDialog = null;
    this.libraryDrafts = [];
    this.experimentViewKey = null;
    this.experimentDrafts = [];
    this.editingExperimentId = null;
    this.draggingExperimentId = null;
    this.dropLibraryKey = null;
    this.editingGroup = null;
    this.detailId = null;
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
    libraryMoment(value) {
      const text = String(value ?? '').trim();
      return /^\d{4}-\d{2}-\d{2}$/.test(text) ? `${text} 00:00:00` : text;
    },
    resetLibraryDrafts() {
      this.libraryDrafts = (this.activeGroup?.builds ?? []).filter(build => !build.readOnly).map(build => ({
        key: build.key,
        libraryId: build.id,
        library_code: build.library_code || '',
        effective_library_size: build.effective_library_size || '',
        library_completed_at: this.libraryMoment(build.library_completed_at),
        original: {
          library_code: build.library_code || '',
          effective_library_size: build.effective_library_size || '',
          library_completed_at: this.libraryMoment(build.library_completed_at),
        },
        isNew: false,
      }));
    },
    openGroup(key, mode) {
      this.closeHeaderMenu();
      if (mode.key === 'experiments') {
        this.groupDialog = null;
        this.libraryDrafts = [];
        this.experimentViewKey = key;
        this.experimentDrafts = [];
        this.editingExperimentId = null;
        this.draggingExperimentId = null;
        this.dropLibraryKey = null;
        return;
      }
      this.experimentViewKey = null;
      this.groupDialog = { key, mode };
      this.resetLibraryDrafts();
    },
    addLibraryDraft() {
      if (!this.canCreate || this.librarySaving) return;
      this.libraryDrafts.push({
        key: `new:${this.libraryDrafts.length + 1}:${Date.now()}`,
        libraryId: null,
        library_code: '',
        effective_library_size: '',
        library_completed_at: '',
        original: null,
        isNew: true,
      });
    },
    libraryGroup() {
      return this.activeGroup && this.fullGroup(this.activeGroup.source);
    },
    async saveLibraryDrafts() {
      const group = this.libraryGroup();
      if (!group || this.librarySaving) return;
      const codes = this.libraryDrafts.map(row => row.library_code.trim()).filter(Boolean);
      if (new Set(codes).size !== codes.length) {
        ElMessage.warning('建库编号不能重复');
        return;
      }
      this.librarySaving = true;
      try {
        for (const draft of this.libraryDrafts) {
          const current = this.libraryGroup();
          if (!current) return;
          const values = {
            library_code: draft.library_code.trim(),
            effective_library_size: draft.effective_library_size.trim(),
            library_completed_at: this.libraryMoment(draft.library_completed_at),
          };
          if (draft.isNew) {
            if (!this.canCreate) continue;
            if (!values.library_code && !values.effective_library_size && !values.library_completed_at) continue;
            if (!String(current.source.project_code ?? '').trim()) {
              ElMessage.warning('请填写来源');
              return;
            }
            const data = new FormData();
            data.append('payload', JSON.stringify({
              source_id: current.source.id,
              ...values,
            }));
            await createPhageRecord(data);
            await this.loadRecords();
            continue;
          }
          if (!this.canEdit) continue;
          if (draft.original
            && values.library_code === draft.original.library_code
            && values.effective_library_size === draft.original.effective_library_size
            && values.library_completed_at === draft.original.library_completed_at) continue;
          await savePhageLibrary({
            record_id: current.source.id,
            revision: current.source.revision,
            library_revisions: current.libraryRevisions,
            library_id: draft.libraryId,
            ...values,
          });
          await this.loadRecords();
        }
        this.resetLibraryDrafts();
        ElMessage.success('已保存文库构建数据');
      } catch {
        await this.loadRecords();
        this.resetLibraryDrafts();
      } finally {
        this.librarySaving = false;
      }
    },
    async removeLibraryDraft(draft, index) {
      if (draft.isNew) {
        this.libraryDrafts.splice(index, 1);
        return;
      }
      const group = this.libraryGroup();
      if (!group || !this.canDelete || this.librarySaving || this.loading) return;
      try {
        const confirmed = await ElMessageBox.confirm('是否删除该条文库构建数据？', '删除', {
          type: 'warning', confirmButtonText: '确定', cancelButtonText: '取消',
          confirmButtonClass: 'el-button--danger', closeOnClickModal: false,
        });
        if (confirmed !== 'confirm' || !this.canDelete) return;
      } catch {
        return;
      }
      this.librarySaving = true;
      try {
        await deletePhageLibrary(group.source.id, {
          revision: group.source.revision,
          library_revisions: group.libraryRevisions,
          library_id: draft.libraryId,
        });
        await this.loadRecords();
        if (this.activeGroup) this.resetLibraryDrafts();
        else this.groupDialog = null;
        ElMessage.success('已删除该条文库构建数据');
      } catch {
        // 请求失败时保留当前弹窗，接口错误由拦截器提示。
      } finally {
        this.librarySaving = false;
      }
    },
    originalRecord(id) {
      return this.records.find(row => row.id === id);
    },
    phageCodeConflictMessage(draft) {
      if (!draft) return '';
      const code = String(draft.values.phage_code ?? '').trim();
      const original = String(draft.record?.phage_code ?? '').trim();
      if (draft.record && code === original) return '';
      const sourceId = Number(draft.record?.source_id ?? this.experimentView?.source.id);
      const rows = [
        ...this.records,
        ...this.experimentDrafts
          .filter(item => item.key !== draft.key && (item.record || hasExperiment({ ...item.values, files: item.files })))
          .map(item => ({
            id: item.record?.id,
            source_id: item.record?.source_id ?? sourceId,
            phage_code: item.values?.phage_code,
          })),
      ];
      return phageCodeConflict(code, rows, draft.record?.id, sourceId);
    },
    alertPhageCodeConflict(draft) {
      const conflict = this.phageCodeConflictMessage(draft);
      if (!conflict) return false;
      void ElMessageBox.alert(conflict, phageCodeAlertTitle(conflict), { type: 'warning', confirmButtonText: '知道了' });
      return true;
    },
    experimentDraft(record) {
      return {
        key: ++this.experimentSequence,
        record,
        values: phageDraft(record),
        files: phageFileDraft(record?.files),
      };
    },
    startExperimentEdit(row) {
      if (!this.canEdit || !this.upload || this.experimentSaving) return;
      this.editingExperimentId = row.id;
      this.experimentDrafts = [
        ...this.experimentDrafts.filter(item => !item.record),
        this.experimentDraft(this.originalRecord(row.id) ?? row),
      ];
    },
    cancelExperimentEdit() {
      this.editingExperimentId = null;
      this.experimentDrafts = this.experimentDrafts.filter(item => !item.record);
    },
    addExperimentDraft(section) {
      if (!this.canCreate || !this.upload || this.experimentSaving) return;
      this.editingExperimentId = null;
      this.experimentDrafts.push({ ...this.experimentDraft(), sectionKey: section.key });
    },
    removeExperimentDraft(key) {
      this.experimentDrafts = this.experimentDrafts.filter(item => item.key !== key);
    },
    experimentPayload(draft, section) {
      const data = new FormData();
      const values = {};
      const removed = {};
      const original = phageDraft(draft.record);
      for (const { field, attachment } of experimentColumns) {
        if (!attachment) {
          const value = String(draft.values[field] ?? '').trim();
          if (!draft.record || value !== original[field]) values[field] = value;
          continue;
        }
        const files = draft.files[field] ?? [];
        const indices = removedFileIndices(draft.record?.files[field] ?? [], files);
        if (indices.length) removed[field] = indices;
        for (const { raw, uid } of files) {
          if (uid !== undefined && uid < 0) continue;
          if (!raw || !this.upload.extensions[field]?.some(ext => raw.name.toLowerCase().endsWith(ext))) {
            throw new Error(`附件格式不支持：${raw?.name ?? ''}`);
          }
          if (!raw.size || raw.size > this.upload.max_bytes) throw new Error(`附件为空或超出大小限制：${raw.name}`);
          data.append(field, raw);
        }
      }
      let record = draft.record && this.originalRecord(draft.record.id);
      if (!record) {
        const group = this.experimentView && this.fullGroup(this.experimentView.source);
        const build = group?.builds.find(item => item.key === section.key);
        const blank = (build?.records ?? group?.records ?? []).find(row => !hasExperiment(row) && (
          section.flat
            ? !row.library_code && !row.effective_library_size && !row.library_completed_at
            : true
        ));
        if (blank && !this.experimentDrafts.some(item => item.record?.id === blank.id)) record = this.originalRecord(blank.id);
        if (!record) {
          if (!this.canCreate) throw new Error('补充多条记录需要新增噬菌体记录权限');
          values.source_id = group?.source.id;
          if (build?.id) values.library_id = build.id;
        } else if (build?.id && !record.library_id) {
          values.library_id = build.id;
        }
      }
      if (record) {
        if (!Object.keys(values).length && !Object.keys(removed).length && !Array.from(data.keys()).length) return null;
        data.append('record_id', String(record.id));
        data.append('revision', record.revision);
        data.append('removed', JSON.stringify(removed));
      } else if (!Object.keys(values).some(key => !['source_id', 'library_id'].includes(key) && values[key])
        && !Array.from(data.keys()).length) {
        return null;
      }
      data.append('payload', JSON.stringify(values));
      return { data, record };
    },
    async saveExperiment(draft, section) {
      if (!this.upload || this.experimentSaving) return;
      let change;
      try {
        change = this.experimentPayload(draft, section);
      } catch (error) {
        ElMessage.warning(error.message);
        return;
      }
      if (!change) {
        this.editingExperimentId = null;
        this.removeExperimentDraft(draft.key);
        return;
      }
      if (this.alertPhageCodeConflict(draft)) return;
      this.experimentSaving = true;
      try {
        const saved = await (change.record ? updatePhageRecord(change.data) : createPhageRecord(change.data));
        this.applyEdits([saved]);
        this.editingExperimentId = null;
        this.removeExperimentDraft(draft.key);
        ElMessage.success('已保存噬菌体产生数据');
      } catch {
        // 请求拦截器显示错误，保留表单供重试。
      } finally {
        this.experimentSaving = false;
      }
    },
    statusChoices(row, options) {
      const current = row.values.project_status;
      return current && !options.includes(current) ? [current, ...options] : options;
    },
    startExperimentDrag(row, entry, event) {
      if (!this.canEdit || this.experimentSaving || entry.flat || this.editingExperimentId === row.id) {
        event.preventDefault();
        return;
      }
      this.draggingExperimentId = row.id;
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', String(row.id));
    },
    endExperimentDrag() {
      this.draggingExperimentId = null;
      this.dropLibraryKey = null;
    },
    allowLibraryDrop(entry, event) {
      if (!this.draggingExperimentId || entry.flat) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = 'move';
      this.dropLibraryKey = entry.key;
    },
    allowSourceDrop(event) {
      if (!this.draggingExperimentId) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = 'move';
      this.dropLibraryKey = 'source';
    },
    leaveLibraryDrop(entry, event) {
      if (event.currentTarget.contains(event.relatedTarget)) return;
      if (this.dropLibraryKey === entry.key) this.dropLibraryKey = null;
    },
    leaveSourceDrop(event) {
      if (event.currentTarget.contains(event.relatedTarget)) return;
      if (this.dropLibraryKey === 'source') this.dropLibraryKey = null;
    },
    async relocateExperiment(id, library) {
      const record = this.originalRecord(id);
      if (!record || !this.canEdit || this.experimentSaving) return;
      this.experimentSaving = true;
      try {
        const { updated } = await relocatePhageExperiment(record.id, {
          revision: record.revision,
          library_id: library?.id ?? null,
        });
        this.applyEdits(updated);
        ElMessage.success(library ? '已关联到该文库构建数据' : '已挂到当前来源下');
      } catch {
        // 请求拦截器显示错误。
      } finally {
        this.experimentSaving = false;
      }
    },
    async dropExperimentOnLibrary(entry) {
      const id = this.draggingExperimentId;
      this.draggingExperimentId = null;
      this.dropLibraryKey = null;
      if (!id || entry.flat) return;
      if (entry.key === 'unassigned') {
        await this.relocateExperiment(id, null);
        return;
      }
      if (!String(entry.library_code ?? '').trim()) {
        ElMessage.warning('该文库暂无建库编号，不能关联');
        return;
      }
      const record = this.originalRecord(id);
      if (record && String(record.library_code ?? '').trim() === String(entry.library_code).trim()) return;
      await this.relocateExperiment(id, entry);
    },
    async dropExperimentOnSource() {
      const id = this.draggingExperimentId;
      this.draggingExperimentId = null;
      this.dropLibraryKey = null;
      if (!id) return;
      const record = this.originalRecord(id);
      if (!record || (!record.library_code && !record.effective_library_size && !record.library_completed_at)) return;
      await this.relocateExperiment(id, null);
    },
    fullGroup(row) {
      // 编辑和删除都要展示完整来源，避免筛选后遗漏同组的其他文库或记录。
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
      const updated = new Map(records.map(record => [record.id, phageRow(record)]));
      this.records = this.records.map(row => {
        const next = updated.get(row.id);
        updated.delete(row.id);
        return next ?? row;
      });
      this.records.push(...updated.values());
      const detailKey = this.groups[this.detailIndex]?.key;
      this.getList();
      if (detailKey) this.detailId = this.groups.find(group => group.key === detailKey)?.source.id ?? null;
    },
    openForm() {
      this.createVisible = true;
    },
    async confirmDisplayHandoff(row) {
      if (!row || !this.canHandoff || !this.upload || this.handingOff) return;
      if (row.display_handoff_status === 'expanded') {
        ElMessage.info('该历史记录无需交接至噬菌体展示。');
        return;
      }
      const count = this.fullGroup(row)?.builds.length ?? 0;
      const message = count
        ? `当前已有${count}条文库构建数据，是否要交接到噬菌体展示？`
        : '是否要交接到噬菌体展示？';
      try {
        const confirmed = await ElMessageBox.confirm(message, '交接', {
          confirmButtonText: '确定', cancelButtonText: '取消', closeOnClickModal: false,
        });
        if (confirmed !== 'confirm') return;
      } catch {
        return;
      }
      await this.handoffDisplay(row);
    },
    async handoffDisplay(row) {
      if (!row || !this.canHandoff || this.handingOff || row.display_handoff_status === 'expanded') return;
      this.handingOff = true;
      try {
        const { created, library_order_id } = await handoffPhageDisplay(row.id, row.revision);
        await this.loadRecords();
        ElMessage.success(`交接成功，${created ? '已新增' : '已关联'}噬菌体展示工单 ${library_order_id}`);
      } catch {
        // 请求拦截器显示错误。
      } finally {
        this.handingOff = false;
      }
    },
    experimentHandoffTarget(row) {
      const tokens = splitProjectStatus(row?.project_status);
      if (tokens.includes('项目结题-送测单克隆')) return '单克隆';
      if (tokens.includes('项目结题-送测NGS')) return 'NGS';
      return '';
    },
    async confirmExperimentHandoff(row) {
      if (!row || !this.canHandoff || this.handingOff) return;
      const target = this.experimentHandoffTarget(row);
      if (!target) {
        ElMessage.warning('当前项目运行状态不能交接');
        return;
      }
      try {
        const confirmed = await ElMessageBox.confirm(`是否交接到${target}？`, '交接', {
          confirmButtonText: '确定', cancelButtonText: '取消', closeOnClickModal: false,
        });
        if (confirmed !== 'confirm') return;
      } catch {
        return;
      }
      ElMessage.info(`${target}交接逻辑尚未接入`);
    },
    async confirmExperimentDelete(row) {
      if (!row || !this.canDelete || this.deleting || this.loading) return;
      const group = this.fullGroup(row);
      if (!group) return;
      try {
        const confirmed = await ElMessageBox.confirm('是否要删除该条数据？', '删除', {
          type: 'warning', confirmButtonText: '确定', cancelButtonText: '取消',
          confirmButtonClass: 'el-button--danger', closeOnClickModal: false,
        });
        if (confirmed !== 'confirm' || !this.canDelete) return;
      } catch {
        return;
      }
      this.deleting = 'selected';
      try {
        const { removed_ids, updated } = await deletePhageRecord(group.source.id, {
          mode: 'selected', selected_ids: [row.id], revision: group.source.revision,
          library_revisions: group.libraryRevisions, experiment_revisions: group.experimentRevisions,
        });
        const removed = new Set(removed_ids);
        this.records = this.records.filter(item => !removed.has(item.id));
        this.applyEdits(updated);
        ElMessage.success('已删除该条噬菌体产生数据');
      } catch {
        // 请求失败时保留当前展示，接口错误由拦截器提示。
      } finally {
        this.deleting = null;
      }
    },
    toggleDetail(row) {
      this.detailId = this.detailId === row.id ? null : row.id;
    },
    async confirmSourceDelete() {
      const view = this.experimentView;
      if (!view || !this.canDelete || this.deleting || this.loading) return;
      const group = this.fullGroup(view.source);
      if (!group) return;
      try {
        const confirmed = await ElMessageBox.confirm('是否删除该来源及其下的所有记录', '删除', {
          type: 'warning', confirmButtonText: '确定', cancelButtonText: '取消',
          confirmButtonClass: 'el-button--danger', closeOnClickModal: false,
        });
        if (confirmed !== 'confirm' || !this.canDelete) return;
      } catch {
        return;
      }
      this.deleting = 'all';
      try {
        const { removed_ids, updated } = await deletePhageRecord(group.source.id, {
          mode: 'all', selected_ids: [], revision: group.source.revision,
          library_revisions: group.libraryRevisions, experiment_revisions: group.experimentRevisions,
        });
        const removed = new Set(removed_ids);
        this.records = this.records.filter(item => !removed.has(item.id));
        this.sources = this.sources.filter(item => item.id !== group.source.id);
        this.libraries = this.libraries.filter(item => item.source_id !== group.source.id);
        this.experimentViewKey = null;
        this.applyEdits(updated);
        ElMessage.success('已删除该来源及其下的所有记录');
      } catch {
        // 请求失败时保留当前展示，接口错误由拦截器提示。
      } finally {
        this.deleting = null;
      }
    },
    shiftDetail(delta) {
      const next = this.rows[this.detailIndex + delta];
      if (next) this.detailId = next.id;
    },
    addRecord() {
      this.loadRecords();
      this.resetFilters();
    },
    resetFilters() {
      this.clearHeaderFilters();
      Object.assign(this.listQuery, {
        target_name: '', mouse_strain: '', project_status: '', status_view: '', sort_field: '', sort_dir: '',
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
      const filters = (query.field_filters ?? []).filter(item => item.field !== exceptField);
      const buildFilters = filters.filter(item => isLibrary(item.field));
      const recordFilters = filters.filter(item => !isLibrary(item.field));
      const sourceFilters = recordFilters.filter(item => sourceColumns.some(column => column.field === item.field));
      const phageCodeFilters = recordFilters.filter(item => item.field === 'phage_code');
      const experimentFilters = recordFilters.filter(item => (
        !sourceColumns.some(column => column.field === item.field) && item.field !== 'phage_code'
      ));
      const matchedSources = phageRows(this.sources, { ...query, field_filters: sourceFilters });
      const matches = phageRows(this.records, { ...query, field_filters: experimentFilters });
      let groups = phageGroups(matchedSources, this.libraries, this.records, this.orderViews)
        .filter(group => !experimentFilters.length || group.experiments.some(row => matches.some(item => item.id === row.id)));
      if (recordFilters.some(item => item.field === 'project_status')) {
        const matchedKeys = new Set(groups.map(group => group.key));
        groups = phageGroups(matchedSources, this.libraries, this.records, this.orderViews)
          .filter(group => matchedKeys.has(group.key));
      }
      if (phageCodeFilters.length) {
        groups = groups.filter(group => phageRows([group], { field_filters: phageCodeFilters }).length);
      }
      if (buildFilters.length || isLibrary(query.sort_field)) {
        groups = groups.filter(group => {
          const empty = !group.builds.length;
          group.builds = phageRows(group.builds, { ...query, field_filters: buildFilters });
          return group.builds.length || (empty && phageRows([{}], { field_filters: buildFilters }).length);
        });
      }
      if (query.sort_field === 'phage_code' && !exceptField) {
        groups = phageRows(groups, { sort_field: 'phage_code', sort_dir: query.sort_dir });
      }
      if (query.status_view) {
        groups = groups.filter(group => {
          if (query.status_view === 'ongoing' && !group.experiments.length) return false;
          if (query.status_view === 'planned' && !group.experiments.length) return true;
          return phageStatusView(group) === query.status_view;
        });
      }
      return groups;
    },
    fetchHeaderValues(query) {
      const groups = this.filteredGroups(query, query.field);
      const builds = libraryColumns.some(column => column.field === query.field);
      const sourceField = sourceColumns.some(column => column.field === query.field);
      const rows = groups.flatMap(group => (
        builds ? group.builds : query.field === 'phage_code' ? [group] : sourceField ? [group.source] : group.records
      ));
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
      if (this.experimentViewKey && !this.experimentView) this.experimentViewKey = null;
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

    <template v-if="!experimentView">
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
          v-for="column in listColumns"
          :key="column.field"
          :column-key="column.field"
          :label="column.label"
          :min-width="column.width + 16"
          :fixed="column.field === 'phage_code'"
        >
          <template #header>
            <WorkbenchHeaderLabel
              :label="column.label"
              v-bind="headerMenuStates[column.field]"
            />
          </template>
          <template #default="{ row }">
            <button
              v-if="column.field === 'phage_code' && row.phage_code"
              type="button"
              class="list-code-text is-clickable"
              title="查看噬菌体详情"
              :aria-expanded="detailId === row.source.id"
              @click.stop="toggleDetail(row.source)"
            >{{ row.phage_code }}</button>
            <template v-else-if="column.field === 'phage_code'"></template>
            <template v-else>{{ row.source[column.field] || '—' }}</template>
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
              :aria-haspopup="mode.key === 'builds' ? 'dialog' : undefined"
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
          :width="84 + (canEdit ? 74 : 0) + (canHandoff ? 62 : 0)"
        >
          <template #default="{ row: { source: row, records } }">
            <div class="phage-actions">
              <ElButton type="primary" size="small" :aria-expanded="detailId === row.id" @click.stop="toggleDetail(row)">
                详情
              </ElButton>
              <ElButton v-if="canEdit" class="phage-edit" type="primary" size="small" :icon="Edit" :disabled="!upload || loading" @click.stop="editGroup(row)">
                编辑
              </ElButton>
              <ElButton v-if="canHandoff" type="success" size="small" :disabled="!upload || handingOff || records.length > 1" @click.stop="confirmDisplayHandoff(row)">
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
    </template>
    <div v-else class="phage-view">
      <div class="phage-view-bar">
        <ElButton @click="experimentViewKey = null">返回列表</ElButton>
        <p class="group-summary">
          来源：{{ experimentView.source.project_code || '—' }}　靶点：{{ experimentView.source.target_name || '—' }}
          　共 {{ experimentView.experiments.length }} 条
        </p>
      </div>
      <div
        v-if="canEdit && draggingExperimentId"
        class="phage-detach"
        :class="{ 'is-drop': dropLibraryKey === 'source' }"
        @dragover="allowSourceDrop"
        @dragleave="leaveSourceDrop"
        @drop.prevent="dropExperimentOnSource"
      >拖到这里，挂到当前来源下</div>
      <section
        v-for="(entry, i) in experimentSections"
        :key="entry.key"
        class="phage-master"
        :class="{ 'is-flat': entry.flat, 'is-drop': dropLibraryKey === entry.key }"
        @dragover="allowLibraryDrop(entry, $event)"
        @dragleave="leaveLibraryDrop(entry, $event)"
        @drop.prevent="dropExperimentOnLibrary(entry)"
      >
        <header v-if="!entry.flat">
          <strong v-if="entry.key === 'unassigned'">未关联建库的噬菌体产生数据</strong>
          <template v-else>
            <strong>文库构建数据 {{ i + 1 }}</strong>
            <span v-for="column in libraryColumns" :key="column.field">
              {{ column.label }}：{{ entry[column.field] || (column.field === 'library_code' ? '暂无编号' : '—') }}
            </span>
          </template>
          <ElButton
            v-if="canCreate"
            type="primary"
            plain
            size="small"
            :disabled="!upload || experimentSaving"
            @click="addExperimentDraft(entry)"
          >新增噬菌体产生数据</ElButton>
        </header>
        <div v-else-if="canCreate" class="phage-record-actions">
          <ElButton
            type="primary"
            plain
            size="small"
            :disabled="!upload || experimentSaving"
            @click="addExperimentDraft(entry)"
          >新增噬菌体产生数据</ElButton>
        </div>
        <p v-if="canEdit && !entry.flat" class="detail-message">
          {{ entry.key === 'unassigned' ? '可拖到文库构建数据中关联' : '可将产生数据拖到其他文库，或拖出后挂到当前来源下' }}
        </p>
        <p v-if="!entry.records.length && !experimentDrafts.some(item => item.sectionKey === entry.key)" class="detail-message">
          暂无噬菌体产生数据
        </p>
        <article
          v-for="(row, j) in entry.records"
          :key="row.id"
          :class="{ 'is-dragging': draggingExperimentId === row.id }"
          :draggable="canEdit && !entry.flat && editingExperimentId !== row.id"
          @dragstart="startExperimentDrag(row, entry, $event)"
          @dragend="endExperimentDrag"
        >
          <strong>噬菌体产生数据 {{ entry.flat || entry.key === 'unassigned' ? j + 1 : `${i + 1}.${j + 1}` }}</strong>
          <ElForm
            v-if="editingExperimentId === row.id"
            class="phage-edit-form"
            label-position="top"
            :disabled="experimentSaving"
            @submit.prevent
          >
            <section v-for="group in experimentEditGroups" :key="group.key" class="phage-field-group" :class="`is-${group.key}`">
              <p class="phage-field-group-title">{{ group.label }}</p>
              <div class="phage-field-grid">
                <ElFormItem v-for="column in group.columns" :key="column.field" :label="column.label">
                  <ElUpload
                    v-if="column.attachment"
                    v-model:file-list="experimentDrafts.find(item => item.record?.id === row.id).files[column.field]"
                    :accept="upload.extensions[column.field]?.join(',')"
                    :auto-upload="false"
                    :limit="upload.max_files"
                    :disabled="experimentSaving"
                    multiple
                  >
                    <ElButton>选择文件</ElButton>
                  </ElUpload>
                  <ElDatePicker
                    v-else-if="column.date || column.datetime"
                    v-model="experimentDrafts.find(item => item.record?.id === row.id).values[column.field]"
                    :type="column.datetime ? 'datetime' : 'date'"
                    :value-format="column.datetime ? 'YYYY-MM-DD HH:mm:ss' : 'YYYY-MM-DD'"
                    :placeholder="`请选择${column.label}`"
                  />
                  <ElSelect
                    v-else-if="column.options"
                    v-model="experimentDrafts.find(item => item.record?.id === row.id).values[column.field]"
                    clearable
                    :placeholder="`请选择${column.label}`"
                  >
                    <ElOption
                      v-for="option in statusChoices(experimentDrafts.find(item => item.record?.id === row.id), column.options || [])"
                      :key="option"
                      :label="option"
                      :value="option"
                    />
                  </ElSelect>
                  <ElInput
                    v-else
                    v-model="experimentDrafts.find(item => item.record?.id === row.id).values[column.field]"
                    clearable
                    :type="column.number ? 'number' : 'text'"
                    :maxlength="column.number ? undefined : (column.maxLength ?? 1000)"
                    :placeholder="`请输入${column.label}`"
                    @blur="column.field === 'phage_code' && alertPhageCodeConflict(experimentDrafts.find(item => item.record?.id === row.id))"
                  />
                </ElFormItem>
              </div>
            </section>
          </ElForm>
          <div v-else class="phage-field-groups">
            <section v-for="group in experimentViewGroups(row.project_status)" :key="group.key" class="phage-field-group" :class="`is-${group.key}`">
              <p class="phage-field-group-title">{{ group.label }}</p>
              <dl class="phage-fields">
                <div v-for="column in group.columns" :key="column.field">
                  <dt>{{ column.label }}</dt>
                  <dd>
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
                  </dd>
                </div>
              </dl>
            </section>
          </div>
          <div v-if="editingExperimentId === row.id" class="phage-record-actions">
            <ElButton :disabled="experimentSaving" @click="cancelExperimentEdit">取消</ElButton>
            <ElButton
              type="primary"
              :loading="experimentSaving"
              @click="saveExperiment(experimentDrafts.find(item => item.record?.id === row.id), entry)"
            >保存</ElButton>
          </div>
          <div v-else-if="canEdit || canHandoff || canDelete" class="phage-record-actions">
            <ElButton
              v-if="canEdit"
              type="primary"
              size="small"
              :disabled="!upload || experimentSaving"
              @click="startExperimentEdit(row)"
            >编辑</ElButton>
            <ElButton
              v-if="canHandoff"
              type="success"
              size="small"
              :disabled="handingOff"
              @click="confirmExperimentHandoff(row)"
            >交接</ElButton>
            <ElButton
              v-if="canDelete"
              type="danger"
              size="small"
              :disabled="loading || !!deleting"
              @click="confirmExperimentDelete(row)"
            >删除</ElButton>
          </div>
        </article>
        <article v-for="draft in experimentDrafts.filter(item => !item.record && item.sectionKey === entry.key)" :key="draft.key">
          <strong>新增噬菌体产生数据</strong>
          <ElForm class="phage-edit-form" label-position="top" :disabled="experimentSaving" @submit.prevent>
            <section v-for="group in experimentEditGroups" :key="group.key" class="phage-field-group" :class="`is-${group.key}`">
              <p class="phage-field-group-title">{{ group.label }}</p>
              <div class="phage-field-grid">
                <ElFormItem v-for="column in group.columns" :key="column.field" :label="column.label">
                  <ElUpload
                    v-if="column.attachment"
                    v-model:file-list="draft.files[column.field]"
                    :accept="upload.extensions[column.field]?.join(',')"
                    :auto-upload="false"
                    :limit="upload.max_files"
                    multiple
                  >
                    <ElButton>选择文件</ElButton>
                  </ElUpload>
                  <ElDatePicker
                    v-else-if="column.date || column.datetime"
                    v-model="draft.values[column.field]"
                    :type="column.datetime ? 'datetime' : 'date'"
                    :value-format="column.datetime ? 'YYYY-MM-DD HH:mm:ss' : 'YYYY-MM-DD'"
                    :placeholder="`请选择${column.label}`"
                  />
                  <ElSelect
                    v-else-if="column.options"
                    v-model="draft.values[column.field]"
                    clearable
                    :placeholder="`请选择${column.label}`"
                  >
                    <ElOption v-for="option in column.options" :key="option" :label="option" :value="option" />
                  </ElSelect>
                  <ElInput
                    v-else
                    v-model="draft.values[column.field]"
                    clearable
                    :type="column.number ? 'number' : 'text'"
                    :maxlength="column.number ? undefined : (column.maxLength ?? 1000)"
                    :placeholder="`请输入${column.label}`"
                    @blur="column.field === 'phage_code' && alertPhageCodeConflict(draft)"
                  />
                </ElFormItem>
              </div>
            </section>
          </ElForm>
          <div class="phage-record-actions">
            <ElButton :disabled="experimentSaving" @click="removeExperimentDraft(draft.key)">取消</ElButton>
            <ElButton type="primary" :loading="experimentSaving" @click="saveExperiment(draft, entry)">保存</ElButton>
          </div>
        </article>
      </section>
      <div v-if="canDelete" class="phage-view-actions">
        <ElButton type="danger" :disabled="loading || !!deleting" @click="confirmSourceDelete">删除</ElButton>
      </div>
    </div>
    <ElDialog
      :model-value="!!activeGroup"
      :title="groupDialog?.mode.label"
      width="min(920px, 94vw)"
      align-center
      destroy-on-close
      @update:model-value="groupDialog = null"
      @close="closeHeaderMenu"
    >
      <div v-if="activeGroup" class="phage-panel">
        <p class="group-summary">
          来源：{{ activeGroup.source.project_code || '—' }}　靶点：{{ activeGroup.source.target_name || '—' }}
          　共 {{ libraryDrafts.length }} 条
        </p>
        <ElTable
          :data="libraryDrafts"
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
            <template #default="{ row }">
              <ElDatePicker
                v-if="(canEdit || row.isNew) && column.datetime"
                v-model="row[column.field]"
                type="datetime"
                value-format="YYYY-MM-DD HH:mm:ss"
                :placeholder="`请选择${column.label}`"
                :disabled="librarySaving"
              />
              <ElInput
                v-else-if="canEdit || row.isNew"
                v-model="row[column.field]"
                :maxlength="column.maxLength ?? 64"
                :disabled="librarySaving || (!canEdit && !row.isNew)"
                :placeholder="`请输入${column.label}`"
              />
              <template v-else>{{ row[column.field] || '—' }}</template>
            </template>
          </ElTableColumn>
          <ElTableColumn v-if="canDelete || canCreate" label="操作" width="88" align="center" :show-overflow-tooltip="false">
            <template #default="{ row, $index }">
              <ElButton
                v-if="row.isNew || canDelete"
                link
                type="danger"
                :disabled="librarySaving"
                @click="removeLibraryDraft(row, $index)"
              >删除</ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </div>
      <template #footer>
        <ElButton v-if="canCreate" :disabled="librarySaving" @click="addLibraryDraft">新增</ElButton>
        <ElButton @click="groupDialog = null">关闭</ElButton>
        <ElButton v-if="canEdit || canCreate" type="primary" :loading="librarySaving" @click="saveLibraryDrafts">保存</ElButton>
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

.phage-filters :deep(.quick-field + .quick-field) {
  width: 176px;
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

.group-summary {
  margin: 0 0 14px;
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
}

.phage-view-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 16px;
  margin-bottom: 16px;
}

.phage-view-bar .group-summary {
  margin: 0;
}

.phage-master {
  overflow: hidden;
  padding: 0 0 14px;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  box-shadow: 0 8px 18px -14px color-mix(in srgb, #0f172a 28%, transparent);
}

.phage-master + .phage-master {
  margin-top: 18px;
}

.phage-master.is-flat {
  overflow: visible;
  padding: 8px 0 0;
  border: 0;
  background: transparent;
}

.phage-master.is-drop,
.phage-detach.is-drop {
  border-color: var(--el-color-primary-light-5);
  background: var(--el-color-primary-light-9);
}

.phage-detach {
  margin-bottom: 16px;
  padding: 10px 14px;
  color: var(--el-text-color-secondary);
  border: 1px dashed var(--el-border-color);
  border-radius: var(--el-border-radius-base);
}

.phage-master article[draggable='true'] {
  cursor: grab;
}

.phage-master article.is-dragging {
  opacity: 0.55;
}

.phage-edit-form {
  display: block;
}

.phage-field-group {
  padding: 8px 10px 10px;
  border: 1px solid color-mix(in srgb, #06b6d4 42%, transparent);
  border-radius: var(--el-border-radius-base);
  background: color-mix(in srgb, #06b6d4 20%, var(--el-bg-color));
  box-shadow:
    inset 0 1px 0 color-mix(in srgb, var(--el-bg-color) 50%, transparent),
    0 4px 10px -6px color-mix(in srgb, #06b6d4 48%, transparent);
}

.phage-field-group.is-ngs {
  border-color: color-mix(in srgb, #f59e0b 48%, transparent);
  background: color-mix(in srgb, #f59e0b 22%, var(--el-bg-color));
  box-shadow:
    inset 0 1px 0 color-mix(in srgb, var(--el-bg-color) 50%, transparent),
    0 4px 10px -6px color-mix(in srgb, #f59e0b 50%, transparent);
}

.phage-field-group.is-submit {
  border-color: color-mix(in srgb, #00c896 48%, transparent);
  background: color-mix(in srgb, #00c896 22%, var(--el-bg-color));
  box-shadow:
    inset 0 1px 0 color-mix(in srgb, var(--el-bg-color) 50%, transparent),
    0 4px 10px -6px color-mix(in srgb, #00c896 50%, transparent);
}

.phage-field-group + .phage-field-group {
  margin-top: 10px;
}

.phage-field-group-title {
  margin: 0 0 8px;
  color: #0e7490;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
}

.phage-field-group.is-ngs .phage-field-group-title {
  color: #b45309;
}

.phage-field-group.is-submit .phage-field-group-title {
  color: #047857;
}

.phage-field-grid,
.phage-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr));
  gap: 12px 16px;
}

.phage-edit-form .el-form-item {
  min-width: 0;
  margin-bottom: 0;
}

.phage-edit-form :deep(.el-date-editor),
.phage-edit-form :deep(.el-form-item__content > div) {
  width: 100%;
}

.phage-panel :deep(.el-date-editor),
.phage-panel :deep(.el-input) {
  width: 100%;
}

.phage-master header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 20px;
  margin: 0;
  padding: 12px 16px;
  overflow-wrap: anywhere;
  background: var(--el-fill-color);
  border-bottom: 1px solid var(--el-border-color);
}

.phage-master header strong {
  font-size: 15px;
  font-weight: 650;
  color: var(--el-text-color-primary);
}

.phage-master header span {
  color: var(--el-text-color-regular);
  font-size: 13px;
}

.phage-master > .detail-message,
.phage-master > .phage-record-actions {
  margin-left: 16px;
  margin-right: 16px;
}

.phage-master article {
  margin: 12px 14px 0;
  padding: 0 12px 12px;
  overflow: hidden;
  background: var(--el-bg-color);
  border: 1px solid color-mix(in srgb, #0e7490 32%, var(--el-border-color));
  border-radius: var(--el-border-radius-base);
  box-shadow: 0 8px 18px -12px color-mix(in srgb, #0f172a 42%, transparent);
}

.phage-master.is-flat article {
  margin-left: 0;
  margin-right: 0;
}

.phage-master article > strong {
  display: block;
  margin: 0 -12px 12px;
  padding: 9px 12px;
  background: color-mix(in srgb, #0e7490 14%, var(--el-fill-color-light));
  border-bottom: 1px solid color-mix(in srgb, #0e7490 22%, var(--el-border-color));
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 600;
}

.phage-record-actions,
.phage-view-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

.phage-view-actions {
  margin-top: 16px;
}

.phage-fields {
  gap: 10px 16px;
  margin: 0;
}

.phage-fields div {
  min-width: 0;
}

.phage-fields dt {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
}

.phage-fields dd {
  margin: 4px 0 0;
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
