<template>
  <div class="workbench-list-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <WorkbenchPageHeader
      title="细胞下单"
      subtitle="每日 16:00 截止，超过截止时间的订单次日处理"
      :summary="`共 ${total} 条`"
    >
      <template #center>
        <ElButton
          v-if="canCreate"
          class="order-create-btn"
          type="success"
          size="large"
          :icon="Plus"
          @click="openCreate"
        >
          下单
        </ElButton>
      </template>
      <ElButton class="order-refresh-btn" :icon="Refresh" :loading="loading" @click="getList()">
        刷新
      </ElButton>
      <ElButton
        class="order-export-btn"
        :class="{ 'is-ready': selectedRows.length }"
        :type="selectedRows.length ? 'primary' : 'default'"
        :icon="Download"
        :loading="exporting"
        :disabled="loading || !selectedRows.length"
        :title="selectedRows.length ? `导出已勾选的 ${selectedRows.length} 条` : '请先勾选要导出的订单'"
        @click="exportSelected"
      >
        导出{{ selectedRows.length ? `（${selectedRows.length}）` : '' }}
      </ElButton>
    </WorkbenchPageHeader>

    <WorkbenchKeywordFilter
      v-model="listQuery.keyword"
      class="order-filters"
      :show-keyword="false"
      v-bind="quickFilterBind"
      @search="handleFilter"
      @reset="reset"
    >
      <template #conditions>
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
      </template>
    </WorkbenchKeywordFilter>

    <WorkbenchTableCard
      :query="listQuery"
      :total="total"
      :page-sizes="pageSizes"
      @size-change="handleSizeChange"
      @current-change="!failed && handleCurrentChange($event)"
    >
      <div ref="listTableBody" class="list-table-body" @mousedown.capture="rememberRowPress">
        <ElTable
          ref="tableRef"
          v-loading="loading"
          :data="list"
          :height="listTableHeight"
          class="list-data-table"
          size="large"
          border
          stripe
          row-key="id"
          show-overflow-tooltip
          :row-class-name="rowClassName"
          :header-cell-class-name="headerCellClassName"
          @header-click="onTableHeaderClick"
          @row-click="onRowClick"
          @selection-change="onSelectionChange"
        >
          <ElTableColumn type="selection" width="44" fixed="left" />
          <ElTableColumn
            v-for="field in orderFields"
            :key="field.key"
            :column-key="field.key"
            :prop="field.key"
            :label="field.label"
            :min-width="field.width"
            :fixed="field.key === 'target' ? 'left' : false"
          >
            <template v-if="headerMenuColumns[field.key]" #header>
              <WorkbenchHeaderLabel :label="field.label" v-bind="headerMenuStates[field.key]" />
            </template>
            <template #default="{ row }">
              <span>{{ row[field.key] || '—' }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn
            v-if="canEdit || canDelete"
            label="操作"
            :width="canEdit && canDelete ? 168 : 108"
            fixed="right"
            align="center"
            class-name="action-column-cell"
            :show-overflow-tooltip="false"
          >
            <template #default="{ row }">
              <div class="order-row-actions">
                <ElButton
                  v-if="canEdit"
                  class="list-table-action-btn order-edit-btn"
                  plain
                  @click.stop="openEdit(row)"
                >
                  编辑
                </ElButton>
                <ElButton
                  v-if="canDelete"
                  class="list-table-action-btn order-delete-btn"
                  type="danger"
                  plain
                  :disabled="deletingId === row.id"
                  @click.stop="deleteOrder(row)"
                >
                  删除
                </ElButton>
              </div>
            </template>
          </ElTableColumn>
          <template #empty>
            <ElEmpty
              v-if="!loading"
              :description="failed ? '订单加载失败，请点击「刷新」重试' : emptyDescription"
            />
          </template>
        </ElTable>
      </div>
    </WorkbenchTableCard>

    <WorkbenchHeaderMenu v-bind="headerMenuBind" />

    <WorkbenchDrawer
      :visible="drawerVisible"
      class="compact-detail"
      :sections="ORDER_DRAWER_SECTIONS"
      :can-switch-prev="activeIndex > 0"
      :can-switch-next="activeIndex >= 0 && activeIndex < list.length - 1"
      @close="closeOrderDrawer"
      @switch="switchOrderRow"
    >
      <template v-if="activeRow" #header>
        <div class="drawer-head">
          <div class="drawer-title-row">
            <span class="drawer-order-title">{{ activeRow.project_no || '细胞下单详情' }}</span>
          </div>
          <small class="drawer-submeta">
            <span>靶点：{{ activeRow.target || '—' }}</span>
            <span>下单人：{{ activeRow.ordered_by || '—' }}</span>
            <span>登记：{{ activeRow.registration_date || '—' }}</span>
          </small>
        </div>
      </template>
      <template #field="{ field }">
        <div
          v-if="field.type === 'textarea'"
          class="drawer-readonly drawer-multiline"
          :class="{ 'is-empty': !activeRow?.[field.key] }"
          :title="activeRow?.[field.key] ? '点击复制全文' : ''"
          @click="copyFieldText(activeRow?.[field.key], field.label)"
        >{{ activeRow?.[field.key] || '—' }}</div>
        <span
          v-else
          class="drawer-readonly"
          :class="{ 'is-copyable': Boolean(activeRow?.[field.key]) }"
          :title="activeRow?.[field.key] ? '点击复制' : ''"
          @click="copyFieldText(activeRow?.[field.key], field.label)"
        >{{ activeRow?.[field.key] || '—' }}</span>
      </template>
    </WorkbenchDrawer>

    <CellLineOrderDialog
      v-if="canCreate || canEdit"
      v-model="dialogVisible"
      :order="editingOrder"
      @saved="onOrderSaved"
    />
  </div>
</template>

<script>
import { useUserStore } from '@vben/stores'
import { Download, Plus, Refresh } from '@element-plus/icons-vue'
import {
  ElButton,
  ElEmpty,
  ElMessage,
  ElMessageBox,
  ElTable,
  ElTableColumn,
} from 'element-plus'

import { notifyApiError } from '#/api/errors'
import {
  CELL_LINE_ORDER_CREATE,
  CELL_LINE_ORDER_DELETE,
  CELL_LINE_ORDER_EDIT,
  CELL_LINE_ORDER_PAGE,
  deleteCellLineOrder,
  fetchCellLineOrderColumnValues,
  queryCellLineOrders,
} from '#/api/cellLineOrders'
import {
  WorkbenchDrawer,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
  WorkbenchHeaderMenu,
  WorkbenchKeywordFilter,
  WorkbenchPageHeader,
  WorkbenchTableCard,
  workbenchHeaderMenuMixin,
  workbenchRowClickMixin,
} from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'
import { copyToClipboard } from '#/utils/clipboard'
import { excelTimestamp } from '#/utils/downloadExcel'
import { downloadGeneratedFile } from '#/utils/file-resource'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'

import CellLineOrderDialog from './CellLineOrderDialog.vue'
import {
  ORDER_DRAWER_SECTIONS,
  ORDER_HEADER_COLUMNS,
  ORDER_SELECT_OPTIONS,
  orderExportRows,
  orderFields,
  orderStatusStoredValue,
} from './orderFields'

function emptyQuery(limit = 20) {
  return {
    page: 1,
    limit,
    keyword: '',
    project_no: '',
    target: '',
    ordered_by: '',
    plasmid_status: '',
    basal_cell: '',
    experiment_status: '',
    sort_field: '',
    sort_dir: '',
  }
}

export default {
  name: 'CellLineOrders',
  components: {
    CellLineOrderDialog,
    ElButton,
    ElEmpty,
    ElTable,
    ElTableColumn,
    WorkbenchDrawer,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchTableCard,
  },
  mixins: [
    listTableLockMixin,
    listPageMixin,
    workbenchRowClickMixin,
    workbenchHeaderMenuMixin,
  ],
  setup() {
    return {
      ORDER_DRAWER_SECTIONS,
      Download,
      Plus,
      Refresh,
      orderFields,
      userStore: useUserStore(),
    }
  },
  data() {
    return {
      listFilterKey: 'cellLineOrders',
      headerMenuColumns: ORDER_HEADER_COLUMNS,
      listQuery: emptyQuery(),
      loading: false,
      failed: false,
      list: [],
      total: 0,
      dialogVisible: false,
      editingOrder: null,
      drawerVisible: false,
      activeId: null,
      selectedRows: [],
      exporting: false,
      deletingId: null,
    }
  },
  computed: {
    canCreate() {
      const user = this.userStore.userInfo
      return hasAccessCode(user, CELL_LINE_ORDER_PAGE) && hasAccessCode(user, CELL_LINE_ORDER_CREATE)
    },
    canDelete() {
      const user = this.userStore.userInfo
      return hasAccessCode(user, CELL_LINE_ORDER_PAGE) && hasAccessCode(user, CELL_LINE_ORDER_DELETE)
    },
    canEdit() {
      const user = this.userStore.userInfo
      return hasAccessCode(user, CELL_LINE_ORDER_PAGE) && hasAccessCode(user, CELL_LINE_ORDER_EDIT)
    },
    emptyDescription() {
      return this.canCreate ? '暂无订单，点击「下单」填写信息' : '暂无订单'
    },
    activeIndex() {
      if (!this.activeId) return -1
      return this.list.findIndex((item) => item.id === this.activeId)
    },
    activeRow() {
      return this.activeIndex >= 0 ? this.list[this.activeIndex] : null
    },
  },
  created() {
    this.restoreListFilters()
    this.listQuery.keyword = ''
    this.persistListFilters()
    this.getList()
  },
  activated() {
    if (this.isListDataStale()) this.getList({ silent: true })
  },
  deactivated() {
    this.closeOrderDrawer()
  },
  methods: {
    buildQuery() {
      const query = this.buildHeaderQuery()
      if (!query.field_filters) return query
      query.field_filters = query.field_filters.map((item) => {
        if (!ORDER_HEADER_COLUMNS[item.field]?.blankLabel || !Array.isArray(item.values)) return item
        return { ...item, values: item.values.map(orderStatusStoredValue) }
      })
      return query
    },
    listPayload() {
      return this.buildQuery()
    },
    fetchHeaderValues(query) {
      const options = ORDER_SELECT_OPTIONS[query.field]
      if (!options) return fetchCellLineOrderColumnValues(query)
      const keyword = String(query.value_keyword || '').trim()
      const blankLabel = ORDER_HEADER_COLUMNS[query.field]?.blankLabel
      const values = blankLabel ? [...options, ''] : options
      return Promise.resolve({
        items: values
          .filter((value) => !keyword || (value || blankLabel || '').includes(keyword))
          .map((value) => ({ value })),
      })
    },
    async getList(options) {
      if (this.listDisposed) return
      const ok = await this.loadListPage(queryCellLineOrders, '订单加载失败，请刷新列表', options)
      if (ok) {
        this.failed = false
        this.selectedRows = []
        this.$refs.tableRef?.clearSelection?.()
        if (this.drawerVisible && !this.activeRow) this.closeOrderDrawer()
      } else if (!options?.silent) {
        this.failed = true
      }
    },
    reset() {
      this.closeHeaderMenu()
      this.clearHeaderFilters()
      this.listQuery = emptyQuery(this.listQuery.limit)
      this.persistListFilters()
      this.getList()
    },
    onOrderCreated() {
      this.listQuery.page = 1
      this.getList()
    },
    onOrderSaved() {
      if (this.editingOrder) this.getList()
      else this.onOrderCreated()
      this.editingOrder = null
    },
    openCreate() {
      this.editingOrder = null
      this.dialogVisible = true
    },
    openEdit(row) {
      if (!this.canEdit || !row?.id) return
      this.editingOrder = row
      this.dialogVisible = true
    },
    onSelectionChange(rows) {
      this.selectedRows = rows || []
    },
    async deleteOrder(row) {
      if (!this.canDelete || !row?.id || this.deletingId) return
      try {
        const confirmed = await ElMessageBox.confirm('是否要删除该条数据？', '删除', {
          type: 'warning',
          confirmButtonText: '确定',
          cancelButtonText: '取消',
          confirmButtonClass: 'el-button--danger',
          closeOnClickModal: false,
        })
        if (confirmed !== 'confirm' || !this.canDelete) return
      } catch {
        return
      }
      this.deletingId = row.id
      try {
        await deleteCellLineOrder(row.id)
        ElMessage.success('已删除')
        if (this.activeId === row.id) this.closeOrderDrawer()
        await this.getList()
      } catch (error) {
        notifyApiError(error, { fallback: '删除失败，请重试' })
      } finally {
        this.deletingId = null
      }
    },
    async exportSelected() {
      if (this.loading || this.exporting) return
      if (!this.selectedRows.length) {
        ElMessage.warning('请先勾选要导出的订单')
        return
      }
      this.exporting = true
      try {
        const XLSX = await import('xlsx')
        const book = XLSX.utils.book_new()
        XLSX.utils.book_append_sheet(book, XLSX.utils.aoa_to_sheet(orderExportRows(this.selectedRows)), '细胞下单')
        const out = XLSX.write(book, { bookType: 'xlsx', type: 'array' })
        await downloadGeneratedFile(
          new Blob([out], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }),
          `细胞下单_${excelTimestamp()}.xlsx`,
        )
        ElMessage.success('导出成功')
      } catch (error) {
        notifyApiError(error, { fallback: '导出失败，请重试' })
      } finally {
        this.exporting = false
      }
    },
    rowClassName({ row }) {
      return this.drawerVisible && row?.id === this.activeId ? 'is-active-row' : ''
    },
    onRowClick(row, _column, event) {
      if (!row?.id || this.workbenchRowClickIgnored(event)) return
      this.activeId = row.id
      this.drawerVisible = true
    },
    closeOrderDrawer() {
      this.drawerVisible = false
      this.activeId = null
    },
    switchOrderRow(offset) {
      const next = this.list[this.activeIndex + offset]
      if (next?.id) this.activeId = next.id
    },
    async copyFieldText(value, label) {
      const text = String(value || '').trim()
      if (!text) return
      const ok = await copyToClipboard(text)
      if (ok) ElMessage.success(`已复制${label}`)
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>

<style scoped>
.drawer-head {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.drawer-title-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.drawer-order-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.drawer-submeta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.drawer-multiline {
  white-space: pre-wrap;
  word-break: break-word;
  cursor: pointer;
}

.drawer-multiline.is-empty {
  cursor: default;
}

.is-copyable {
  cursor: pointer;
}

.is-copyable:hover,
.drawer-multiline:not(.is-empty):hover {
  color: var(--el-color-primary);
}

:deep(.page-header-band) {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
}

:deep(.header-center) {
  justify-self: center;
}

:deep(.header-actions) {
  justify-self: end;
}

.order-create-btn.el-button {
  min-width: 168px;
  height: 40px;
  padding: 0 33px;
  font-size: 15px;
  font-weight: 600;
  border: none;
  box-shadow: 0 6px 16px color-mix(in srgb, var(--el-color-success) 26%, transparent);
  transition:
    transform 160ms cubic-bezier(0.23, 1, 0.32, 1),
    box-shadow 160ms ease,
    background-color 160ms ease;
}

.order-create-btn.el-button:hover,
.order-create-btn.el-button:focus-visible {
  box-shadow: 0 8px 18px color-mix(in srgb, var(--el-color-success) 32%, transparent);
}

.order-create-btn.el-button:active {
  transform: scale(0.97);
}

.order-refresh-btn.el-button,
.order-export-btn.el-button,
.order-edit-btn.el-button,
.order-delete-btn.el-button,
.order-filters :deep(.list-filter-action-button) {
  transition:
    transform 160ms cubic-bezier(0.23, 1, 0.32, 1),
    background-color 160ms ease,
    border-color 160ms ease,
    color 160ms ease,
    box-shadow 160ms ease;
}

.order-refresh-btn.el-button:active,
.order-export-btn.el-button:active:not(.is-disabled),
.order-edit-btn.el-button:active,
.order-delete-btn.el-button:active:not(.is-disabled),
.order-filters :deep(.list-filter-action-button:active) {
  transform: scale(0.97);
}

.order-refresh-btn.el-button {
  color: #0f5f73;
  background: color-mix(in srgb, #1a8a9a 12%, var(--el-bg-color));
  border-color: color-mix(in srgb, #1a8a9a 42%, var(--el-border-color));
}

.order-export-btn.el-button {
  color: #3d4d63;
  background: color-mix(in srgb, #5b7190 10%, var(--el-bg-color));
  border-color: color-mix(in srgb, #5b7190 36%, var(--el-border-color));
}

.order-export-btn.el-button.is-ready {
  color: #fff;
  background: #1d6fd8;
  border-color: #1d6fd8;
  box-shadow: 0 6px 14px color-mix(in srgb, #1d6fd8 28%, transparent);
}

.order-row-actions {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  justify-content: center;
}

.order-edit-btn.el-button {
  color: #0f5f73;
  background: color-mix(in srgb, #1a8a9a 12%, var(--el-bg-color));
  border-color: color-mix(in srgb, #1a8a9a 42%, var(--el-border-color));
}

.order-delete-btn.el-button {
  color: #9f1d1d;
  background: color-mix(in srgb, #dc4a3d 12%, var(--el-bg-color));
  border-color: color-mix(in srgb, #dc4a3d 38%, var(--el-border-color));
}

.order-filters {
  --order-ease-out: cubic-bezier(0.23, 1, 0.32, 1);
  background:
    linear-gradient(180deg, color-mix(in srgb, #1a8a9a 7%, var(--el-bg-color)) 0%, var(--el-bg-color) 100%);
  border-color: color-mix(in srgb, #1a8a9a 22%, var(--el-border-color-light));
  box-shadow: 0 8px 18px color-mix(in srgb, #1a4d6b 8%, transparent);
}

.order-filters :deep(.quick-field) {
  width: 148px;
}

.order-filters :deep(.quick-field:nth-child(1)) { --order-accent: #1d6fd8; --order-ink: #1558b0; }
.order-filters :deep(.quick-field:nth-child(2)) { --order-accent: #0f7a72; --order-ink: #0c5f59; }
.order-filters :deep(.quick-field:nth-child(3)) { --order-accent: #0b6f9c; --order-ink: #0a587c; }
.order-filters :deep(.quick-field:nth-child(4)) { --order-accent: #c56a12; --order-ink: #9a520c; }
.order-filters :deep(.quick-field:nth-child(5)) { --order-accent: #1f8a45; --order-ink: #176b35; }
.order-filters :deep(.quick-field:nth-child(6)) { --order-accent: #4b46c4; --order-ink: #3b379c; }

.order-filters :deep(.el-input__wrapper),
.order-filters :deep(.el-select__wrapper) {
  background: color-mix(in srgb, var(--order-accent, var(--el-color-primary)) 14%, var(--el-bg-color));
  border-radius: 8px;
  box-shadow:
    inset 0 1px 0 color-mix(in srgb, var(--el-bg-color) 70%, transparent),
    inset 0 0 0 1px color-mix(in srgb, var(--order-accent, var(--el-border-color)) 46%, var(--el-border-color));
  transition:
    background-color 160ms ease,
    box-shadow 160ms var(--order-ease-out);
}

.order-filters :deep(.el-input__inner),
.order-filters :deep(.el-select__placeholder),
.order-filters :deep(.el-select__selected-item) {
  color: var(--order-ink, var(--el-text-color-primary));
  font-weight: 600;
}

.order-filters :deep(.el-input__inner::placeholder),
.order-filters :deep(.el-select__placeholder.is-transparent) {
  color: color-mix(in srgb, var(--order-ink, var(--el-text-color-secondary)) 72%, var(--el-text-color-secondary));
  font-weight: 500;
}

.order-filters :deep(.el-select__caret),
.order-filters :deep(.el-input__clear),
.order-filters :deep(.el-select__clear) {
  color: var(--order-accent, var(--el-text-color-secondary));
}

.order-filters :deep(.el-input__wrapper:has(.el-input__inner:not(:placeholder-shown))),
.order-filters :deep(.el-select__wrapper:not(:has(.el-select__placeholder.is-transparent))),
.order-filters :deep(.is-header-filtered .el-input__wrapper),
.order-filters :deep(.is-header-filtered .el-select__wrapper) {
  background: color-mix(in srgb, var(--order-accent, var(--el-color-primary)) 22%, var(--el-bg-color));
  box-shadow:
    inset 0 1px 0 color-mix(in srgb, var(--el-bg-color) 62%, transparent),
    inset 0 0 0 1px color-mix(in srgb, var(--order-accent, var(--el-color-primary)) 68%, var(--el-border-color));
}

.order-filters :deep(.el-input__wrapper.is-focus),
.order-filters :deep(.el-select__wrapper.is-focused) {
  background: var(--el-bg-color);
  box-shadow:
    inset 0 0 0 1px var(--order-accent, var(--el-color-primary)),
    0 0 0 3px color-mix(in srgb, var(--order-accent, var(--el-color-primary)) 22%, transparent);
}

.order-filters :deep(.list-filter-action-button.el-button--primary) {
  color: #fff;
  background: #1d6fd8;
  border: none;
  box-shadow: 0 5px 12px color-mix(in srgb, #1d6fd8 26%, transparent);
}

.order-filters :deep(.list-filter-action-button:not(.el-button--primary)) {
  color: #0f5f73;
  background: color-mix(in srgb, #1a8a9a 12%, var(--el-bg-color));
  border-color: color-mix(in srgb, #1a8a9a 42%, var(--el-border-color));
}

.order-filters :deep(.wb-hf-chip) {
  height: 32px;
  color: #1558b0;
  background: color-mix(in srgb, #1d6fd8 14%, var(--el-bg-color));
  border-color: color-mix(in srgb, #1d6fd8 40%, var(--el-border-color));
  transition:
    transform 160ms cubic-bezier(0.23, 1, 0.32, 1),
    background-color 160ms ease;
}

.order-filters :deep(.wb-hf-chip:active) {
  transform: scale(0.97);
}

@media (max-width: 768px) {
  :deep(.page-header-band) {
    grid-template-columns: 1fr;
  }

  :deep(.header-center) {
    justify-self: center;
  }

  :deep(.header-actions) {
    justify-self: start;
  }
}

@media (hover: hover) and (pointer: fine) {
  .order-refresh-btn.el-button:hover {
    color: #0b4c5c;
    background: color-mix(in srgb, #1a8a9a 18%, var(--el-bg-color));
    border-color: color-mix(in srgb, #1a8a9a 56%, var(--el-border-color));
  }

  .order-export-btn.el-button:hover:not(.is-disabled):not(.is-ready) {
    color: #2b3b50;
    background: color-mix(in srgb, #5b7190 16%, var(--el-bg-color));
    border-color: color-mix(in srgb, #5b7190 48%, var(--el-border-color));
  }

  .order-export-btn.el-button.is-ready:hover,
  .order-filters :deep(.list-filter-action-button.el-button--primary:hover) {
    background: #1862c2;
    border-color: #1862c2;
  }

  .order-edit-btn.el-button:hover {
    color: #0b4c5c;
    background: color-mix(in srgb, #1a8a9a 18%, var(--el-bg-color));
    border-color: color-mix(in srgb, #1a8a9a 56%, var(--el-border-color));
  }

  .order-delete-btn.el-button:hover:not(.is-disabled) {
    color: #861616;
    background: color-mix(in srgb, #dc4a3d 18%, var(--el-bg-color));
    border-color: color-mix(in srgb, #dc4a3d 52%, var(--el-border-color));
  }

  .order-filters :deep(.el-input__wrapper:hover),
  .order-filters :deep(.el-select__wrapper:hover) {
    box-shadow:
      inset 0 1px 0 color-mix(in srgb, var(--el-bg-color) 70%, transparent),
      inset 0 0 0 1px color-mix(in srgb, var(--order-accent, var(--el-color-primary)) 62%, var(--el-border-color));
  }

  .order-filters :deep(.wb-hf-chip:hover) {
    background: color-mix(in srgb, #1d6fd8 22%, var(--el-bg-color));
  }
}

html.dark .order-refresh-btn.el-button,
html.dark .order-edit-btn.el-button,
html.dark .order-filters :deep(.list-filter-action-button:not(.el-button--primary)) {
  color: #7ed0dc;
}

html.dark .order-delete-btn.el-button {
  color: #f0a8a2;
}

html.dark .order-filters :deep(.quick-field:nth-child(1)) { --order-ink: #8cbcf5; }
html.dark .order-filters :deep(.quick-field:nth-child(2)) { --order-ink: #7dcdc6; }
html.dark .order-filters :deep(.quick-field:nth-child(3)) { --order-ink: #7eb8d4; }
html.dark .order-filters :deep(.quick-field:nth-child(4)) { --order-ink: #e0b07a; }
html.dark .order-filters :deep(.quick-field:nth-child(5)) { --order-ink: #86c99a; }
html.dark .order-filters :deep(.quick-field:nth-child(6)) { --order-ink: #aeaaf0; }

html.dark .order-filters :deep(.wb-hf-chip) {
  color: #8cbcf5;
}

@media (prefers-reduced-motion: reduce) {
  .order-create-btn.el-button,
  .order-create-btn.el-button:active,
  .order-refresh-btn.el-button,
  .order-export-btn.el-button,
  .order-edit-btn.el-button,
  .order-delete-btn.el-button,
  .order-refresh-btn.el-button:active,
  .order-export-btn.el-button:active,
  .order-edit-btn.el-button:active,
  .order-delete-btn.el-button:active,
  .order-filters :deep(.list-filter-action-button),
  .order-filters :deep(.list-filter-action-button:active),
  .order-filters :deep(.wb-hf-chip),
  .order-filters :deep(.wb-hf-chip:active) {
    transition: none;
    transform: none;
  }
}
</style>
