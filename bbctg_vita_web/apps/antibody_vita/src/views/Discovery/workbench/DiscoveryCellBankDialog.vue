<template>
  <el-dialog
    :model-value="modelValue"
    title="留存细胞冻存入库"
    width="min(960px, 94vw)"
    append-to-body
    destroy-on-close
    @update:model-value="$emit('update:modelValue', $event)"
    @open="onOpen"
    @closed="closePreview"
  >
    <p class="bank-meta">{{ headline }}</p>
    <el-form v-if="canEdit" label-width="88px" class="bank-form" :disabled="saving || importing || confirming">
      <el-row :gutter="12">
        <el-col :span="8">
          <el-form-item label="细胞类型">
            <el-select v-model="form.cell_kind" filterable allow-create default-first-option placeholder="脾细胞">
              <el-option v-for="item in cellKinds" :key="item" :label="item" :value="item" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="冻存日期">
            <el-date-picker v-model="form.frozen_on" type="date" value-format="YYYY-MM-DD" placeholder="日期" style="width: 100%" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="管数">
            <el-input v-model="form.tube_count" placeholder="管数" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="细胞量">
            <el-input v-model="form.cell_count" placeholder="如 1e7/管" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="体积">
            <el-input v-model="form.volume" placeholder="如 1 mL" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="冻存位置">
            <el-input v-model="form.box_location" placeholder="盒位" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="操作人">
            <el-input v-model="form.operator" placeholder="操作人" />
          </el-form-item>
        </el-col>
        <el-col :span="16">
          <el-form-item label="鼠号">
            <el-input v-model="form.mouse_nos" placeholder="留存的鼠号" />
          </el-form-item>
        </el-col>
        <el-col :span="24">
          <el-form-item label="备注">
            <el-input v-model="form.remark" placeholder="备注" />
          </el-form-item>
        </el-col>
      </el-row>
      <div v-if="canEdit" class="bank-actions">
        <input ref="importInput" type="file" accept=".xlsx" class="bank-file-input" @change="onImportFile" />
        <el-button :loading="importing" @click="triggerImport">批量导入 Excel</el-button>
        <el-button type="primary" :loading="saving" @click="save">{{ form.id ? '保存修改' : '入库' }}</el-button>
        <el-button @click="resetForm">{{ form.id ? '取消修改' : '清空' }}</el-button>
      </div>
    </el-form>
    <el-table v-loading="loading" :data="items" size="small" max-height="280" empty-text="还没有冻存记录">
      <el-table-column prop="frozen_on" label="冻存日期" width="110" />
      <el-table-column prop="cell_kind" label="细胞类型" width="100" />
      <el-table-column prop="remark" label="备注" min-width="140" show-overflow-tooltip />
      <el-table-column prop="tube_count" label="管数" width="70" align="center" />
      <el-table-column prop="cell_count" label="细胞量" width="90" />
      <el-table-column prop="box_location" label="位置" min-width="100" show-overflow-tooltip />
      <el-table-column prop="operator" label="操作人" width="90" />
      <el-table-column label="出库人" width="90" show-overflow-tooltip>
        <template #default="{ row: record }">
          <span v-if="record.checkout_request_no" class="bank-pending" :title="`文库构建出库申请 ${record.checkout_request_no}`">审核中</span>
          <span v-else>{{ record.checked_out_by }}</span>
        </template>
      </el-table-column>
      <el-table-column v-if="canEdit || canCheckout" label="操作" width="150" align="center">
        <template #default="{ row: record }">
          <template v-if="!record.checkout_request_no">
            <el-button v-if="canEdit" link type="primary" @click="edit(record)">修改</el-button>
            <el-button
              link
              type="primary"
              :disabled="!canCheckout"
              :title="canCheckout ? '' : '仅库管可出库'"
              @click="checkout(record)"
            >
              出库
            </el-button>
            <el-button v-if="canEdit" link type="danger" @click="remove(record)">删除</el-button>
          </template>
        </template>
      </el-table-column>
    </el-table>
    <el-dialog
      :model-value="previewVisible"
      title="确认导入冻存记录"
      width="min(1080px, 94vw)"
      append-to-body
      destroy-on-close
      @update:model-value="onPreviewVisible"
      @opened="applyDefaultSelection"
    >
      <p class="bank-meta">{{ headline }} · {{ previewHint }}</p>
      <el-table
        ref="previewTable"
        :data="previewRows"
        size="small"
        max-height="420"
        row-key="index"
        empty-text="没有可导入的行"
        @selection-change="previewSelected = $event"
      >
        <el-table-column type="selection" width="42" />
        <el-table-column prop="index" label="序号" width="60" align="center" />
        <el-table-column prop="target" label="靶点" min-width="90" show-overflow-tooltip />
        <el-table-column prop="strain" label="鼠型" min-width="80" show-overflow-tooltip />
        <el-table-column prop="frozen_on" label="冻存日期" width="110" />
        <el-table-column prop="cell_kind" label="细胞类型" width="90" />
        <el-table-column prop="cell_count" label="细胞量" width="80" />
        <el-table-column prop="tube_count" label="管数" width="64" align="center" />
        <el-table-column prop="box_location" label="冻存位置" min-width="110" show-overflow-tooltip />
        <el-table-column prop="remark" label="备注" min-width="120" show-overflow-tooltip />
        <el-table-column label="说明" min-width="150" show-overflow-tooltip>
          <template #default="{ row: previewRow }">
            <span v-if="previewNote(previewRow)" class="bank-pending">{{ previewNote(previewRow) }}</span>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="closePreview">取消</el-button>
        <el-button type="primary" :disabled="!previewSelected.length" :loading="confirming" @click="confirmImport">
          确认导入{{ previewSelected.length ? `（${previewSelected.length} 条）` : '' }}
        </el-button>
      </template>
    </el-dialog>
  </el-dialog>
</template>

<script>
import {
  ElButton,
  ElCol,
  ElDatePicker,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElRow,
  ElSelect,
  ElTable,
  ElTableColumn,
} from 'element-plus'

import { notifyApiError } from '#/api/errors'
import {
  checkoutDiscoveryCellBank,
  deleteDiscoveryCellBank,
  fetchDiscoveryCellBank,
  importDiscoveryCellBank,
  previewDiscoveryCellBank,
  saveDiscoveryCellBank,
} from '#/api/discoveryWorkbench'

const CELL_KINDS = ['脾细胞', '淋巴结', '骨髓', 'PBMC', '血浆细胞', '全细胞', '浆细胞', '流穿液', '其他']

function today() {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

export default {
  name: 'DiscoveryCellBankDialog',
  components: {
    ElButton,
    ElCol,
    ElDatePicker,
    ElDialog,
    ElForm,
    ElFormItem,
    ElInput,
    ElOption,
    ElRow,
    ElSelect,
    ElTable,
    ElTableColumn,
  },
  props: {
    modelValue: { type: Boolean, default: false },
    row: { type: Object, default: null },
    canEdit: { type: Boolean, default: false },
    canCheckout: { type: Boolean, default: false },
  },
  emits: ['update:modelValue'],
  data() {
    return {
      cellKinds: CELL_KINDS,
      items: [],
      loading: false,
      saving: false,
      importing: false,
      confirming: false,
      previewVisible: false,
      requestSeq: 0,
      previewOwner: null,
      pendingFile: null,
      previewRows: [],
      previewLayout: '',
      previewTarget: '',
      previewSelected: [],
      form: {
        id: null,
        cell_kind: '脾细胞',
        mouse_nos: '',
        tube_count: '',
        cell_count: '',
        volume: '',
        box_location: '',
        frozen_on: '',
        operator: '',
        remark: '',
      },
    }
  },
  watch: {
    'row.id'() {
      if (this.modelValue) this.onOpen()
    },
    modelValue(visible) {
      if (!visible) this.requestSeq++
    },
  },
  computed: {
    headline() {
      const row = this.row || {}
      return [row.project_code, row.target_name, row.discovery_id].filter(Boolean).join(' · ') || '未选择安排'
    },
    previewHint() {
      if (this.previewLayout === 'header') return '确认后写入当前这条安排。'
      const target = String(this.previewTarget || '').replace(/\s+/g, '')
      if (!target) return '当前安排没有靶点名，请自己勾选要导入的行。'
      return '对不上当前靶点的不会写入这条安排，请到对应那一行再点冻存导入。'
    },
  },
  methods: {
    emptyForm() {
      return {
        id: null,
        cell_kind: '脾细胞',
        mouse_nos: this.row?.mouse_nos || '',
        tube_count: '',
        cell_count: '',
        volume: '',
        box_location: '',
        frozen_on: today(),
        operator: '',
        remark: '',
      }
    },
    edit(record) {
      this.form = {
        id: record.id,
        cell_kind: record.cell_kind || '脾细胞',
        mouse_nos: record.mouse_nos || '',
        tube_count: record.tube_count ?? '',
        cell_count: record.cell_count || '',
        volume: record.volume || '',
        box_location: record.box_location || '',
        frozen_on: record.frozen_on || '',
        operator: record.operator || '',
        remark: record.remark || '',
      }
    },
    resetForm() {
      this.form = this.emptyForm()
    },
    onOpen() {
      this.closePreview()
      this.items = []
      this.resetForm()
      this.load()
    },
    async load() {
      const seq = ++this.requestSeq
      const id = this.row?.id
      if (!id) {
        this.loading = false
        this.items = []
        return
      }
      this.loading = true
      try {
        const data = await fetchDiscoveryCellBank(id)
        if (seq === this.requestSeq) this.items = data?.items || []
      } catch (error) {
        if (seq === this.requestSeq) notifyApiError(error, { messages: { default: '冻存记录加载失败' } })
      } finally {
        if (seq === this.requestSeq) this.loading = false
      }
    },
    async save() {
      if (!this.canEdit || !this.row?.id || this.saving) return
      this.saving = true
      const editing = Boolean(this.form.id)
      const id = this.row.id
      try {
        await saveDiscoveryCellBank({
          workbench_id: id,
          ...this.form,
          tube_count: this.form.tube_count === '' ? null : this.form.tube_count,
        })
        if (this.row?.id !== id || !this.modelValue) return
        ElMessage.success(editing ? '已保存' : '已入库')
        this.resetForm()
        await this.load()
      } catch (error) {
        notifyApiError(error, { messages: { default: editing ? '保存冻存记录失败' : '冻存入库失败' } })
      } finally {
        this.saving = false
      }
    },
    async checkout(record) {
      if (!this.canCheckout || !record?.id) return
      let name = ''
      try {
        const result = await ElMessageBox.prompt('填写出库人', '出库', {
          inputValue: record.checked_out_by || '',
          inputPlaceholder: '出库人',
          confirmButtonText: '出库',
        })
        name = String(result.value || '').trim()
      } catch {
        return
      }
      if (!name) {
        ElMessage.warning('请填写出库人')
        return
      }
      try {
        await checkoutDiscoveryCellBank(record.id, name)
        ElMessage.success('已出库')
        await this.load()
      } catch (error) {
        notifyApiError(error, { messages: { default: '出库失败' } })
      }
    },
    triggerImport() {
      if (!this.canEdit || this.importing) return
      this.$refs.importInput?.click()
    },
    async onImportFile(event) {
      const input = event?.target
      const file = input?.files?.[0]
      if (input) input.value = ''
      if (!this.canEdit || !file || !this.row?.id || this.importing) return
      const id = this.row.id
      const seq = this.requestSeq
      this.importing = true
      try {
        const res = await previewDiscoveryCellBank(id, file)
        if (!this.modelValue || !this.canEdit || id !== this.row?.id || seq !== this.requestSeq) return
        const rows = res?.rows || []
        if (!rows.length) {
          ElMessage.warning('Excel 中没有可导入的行')
          return
        }
        this.pendingFile = file
        this.previewOwner = id
        this.previewRows = rows
        this.previewLayout = res?.layout || ''
        this.previewTarget = res?.target_name || ''
        this.previewSelected = []
        this.previewVisible = true
      } catch (error) {
        notifyApiError(error, { messages: { default: '批量导入失败' } })
      } finally {
        this.importing = false
      }
    },
    onPreviewVisible(open) {
      this.previewVisible = open
      if (!open) {
        this.pendingFile = null
        this.previewOwner = null
        this.previewRows = []
        this.previewSelected = []
      }
    },
    closePreview() {
      this.onPreviewVisible(false)
    },
    rowCheckedByDefault(row) {
      if (this.previewLayout === 'header') return true
      const target = String(this.previewTarget || '').replace(/\s+/g, '')
      if (!target) return false
      return !!row?.matches_target
    },
    previewNote(row) {
      if (this.previewLayout !== 'label' || row?.matches_target) return ''
      const selected = this.previewSelected.some((item) => item.index === row.index)
      return selected ? '' : '不会写入当前这条'
    },
    async applyDefaultSelection() {
      await this.$nextTick()
      const table = this.$refs.previewTable
      if (!table) return
      this.previewRows.forEach((row) => {
        if (this.rowCheckedByDefault(row)) table.toggleRowSelection(row, true)
      })
    },
    async confirmImport() {
      if (!this.canEdit || !this.row?.id || !this.pendingFile || !this.previewSelected.length || this.confirming) return
      if (!this.previewVisible || this.previewOwner !== this.row.id) return
      const id = this.previewOwner
      this.confirming = true
      const indexes = this.previewSelected.map((row) => row.index)
      try {
        const res = await importDiscoveryCellBank(id, this.pendingFile, indexes)
        if (!this.modelValue || id !== this.row?.id) return
        ElMessage.success(`已导入 ${res?.imported ?? 0} 条冻存记录`)
        this.closePreview()
        await this.load()
      } catch (error) {
        notifyApiError(error, { messages: { default: '批量导入失败' } })
      } finally {
        this.confirming = false
      }
    },
    async remove(record) {
      if (!this.canEdit || !record?.id) return
      try {
        await ElMessageBox.confirm('删除这条冻存记录？删除后不可恢复。', '确认', { type: 'warning' })
      } catch {
        return
      }
      try {
        await deleteDiscoveryCellBank(record.id)
        ElMessage.success('已删除')
        await this.load()
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除冻存记录失败' } })
      }
    },
  },
}
</script>

<style scoped>
.bank-meta {
  margin: 0 0 12px;
  overflow-wrap: anywhere;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.bank-form :deep(.el-select),
.bank-form :deep(.el-input) {
  width: 100%;
}
.bank-pending {
  color: var(--el-color-warning);
}
.bank-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  margin-bottom: 12px;
}
.bank-file-input {
  display: none;
}
@media (max-width: 760px) {
  .bank-form :deep(.el-col) {
    flex-basis: 100%;
    max-width: 100%;
  }
}
</style>
