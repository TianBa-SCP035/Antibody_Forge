<template>
  <div class="workbench-list-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <WorkbenchPageHeader
      title="细胞下单"
      subtitle="每日 16:00 截止，超过截止时间的订单次日处理"
      :summary="`共 ${total} 条`"
    >
      <ElButton :icon="Refresh" :loading="loading" @click="getList()">
        刷新
      </ElButton>
      <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="dialogVisible = true">
        下单
      </ElButton>
    </WorkbenchPageHeader>

    <WorkbenchKeywordFilter
      v-model="listQuery.keyword"
      placeholder="靶点 / 项目编号 / 下单人 / 细胞 / 质粒 / 检测需求 / 备注"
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
        >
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
            <span v-if="activeRow.category" class="drawer-category-chip">{{ activeRow.category }}</span>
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

    <CellLineOrderDialog v-if="canCreate" v-model="dialogVisible" @created="onOrderCreated" />
  </div>
</template>

<script>
import { useUserStore } from '@vben/stores'
import { Plus, Refresh } from '@element-plus/icons-vue'
import {
  ElButton,
  ElEmpty,
  ElMessage,
  ElTable,
  ElTableColumn,
} from 'element-plus'

import {
  CELL_LINE_ORDER_CREATE,
  CELL_LINE_ORDER_PAGE,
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
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'

import CellLineOrderDialog from './CellLineOrderDialog.vue'
import {
  ORDER_DRAWER_SECTIONS,
  ORDER_HEADER_COLUMNS,
  orderFields,
} from './orderFields'

function emptyQuery(limit = 20) {
  return {
    page: 1,
    limit,
    keyword: '',
    project_no: '',
    target: '',
    ordered_by: '',
    category: '',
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
      drawerVisible: false,
      activeId: null,
    }
  },
  computed: {
    canCreate() {
      const user = this.userStore.userInfo
      return hasAccessCode(user, CELL_LINE_ORDER_PAGE) && hasAccessCode(user, CELL_LINE_ORDER_CREATE)
    },
    emptyDescription() {
      return this.canCreate ? '暂无订单，点击右上角「下单」填写信息' : '暂无订单'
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
      return this.buildHeaderQuery()
    },
    listPayload() {
      return this.buildQuery()
    },
    fetchHeaderValues(query) {
      return fetchCellLineOrderColumnValues(query)
    },
    async getList(options) {
      if (this.listDisposed) return
      const ok = await this.loadListPage(queryCellLineOrders, '订单加载失败，请刷新列表', options)
      if (ok) {
        this.failed = false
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

.drawer-category-chip {
  padding: 1px 8px;
  font-size: 12px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border: 1px solid var(--el-color-primary-light-7);
  border-radius: 999px;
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
</style>
