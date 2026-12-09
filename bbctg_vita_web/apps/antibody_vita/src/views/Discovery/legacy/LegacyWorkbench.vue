<template>
  <div class="legacy-workbench-page" :class="{ 'is-col-dragging': dragging }">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">发现旧工作台</h1>
        <p class="page-subtitle">只读。千鼠万抗 21–24 年 Beacon 上机表。表头可以拖动换顺序，刷新还在。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">共 {{ total }} 条</span>
      </div>
    </div>

    <div class="filter-strip">
      <ElInput
        v-model="listQuery.target_name"
        class="filter-field"
        clearable
        placeholder="靶点"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <ElInput
        v-model="listQuery.run_on"
        class="filter-field"
        clearable
        placeholder="上机日期"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <ElInput
        v-model="listQuery.mouse_type"
        class="filter-field"
        clearable
        placeholder="鼠型"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <ElInput
        v-model="listQuery.pm"
        class="filter-field"
        clearable
        placeholder="PM"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <ElButton type="primary" @click="handleFilter">查询</ElButton>
      <ElButton @click="reset">重置</ElButton>
    </div>

    <ElCard shadow="never" class="list-table-card">
      <ElTable
        :key="columnRenderKey"
        v-loading="loading"
        :data="list"
        size="small"
        stripe
        empty-text="还没有旧上机记录"
      >
        <ElTableColumn
          v-for="col in columns"
          :key="col.key"
          :prop="col.key"
          :label="col.label"
          :min-width="col.width"
          show-overflow-tooltip
        >
          <template #header>
            <span
              class="col-drag-handle"
              :class="{ 'is-over': dragging && dragOver === col.key }"
              :data-col-key="col.key"
              @mousedown="onHeaderMouseDown(col.key, $event)"
            >{{ col.label }}</span>
          </template>
        </ElTableColumn>
      </ElTable>
      <ElPagination
        v-show="total > 0"
        v-model:current-page="listQuery.page"
        v-model:page-size="listQuery.limit"
        :total="total"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        class="list-pagination"
        @size-change="handleFilter"
        @current-change="getList"
      />
    </ElCard>
  </div>
</template>

<script>
import {
  ElButton,
  ElCard,
  ElInput,
  ElPagination,
  ElTable,
  ElTableColumn,
} from 'element-plus'

import { notifyApiError } from '#/api/errors'
import { fetchLegacyWorkbenchList } from '#/api/discoveryLegacy'
import { createColumnOrder } from '#/components/workbench/columnOrder'

// 级别（grade）只留在库和接口里，列表不显示。校正板号默认在板号右边。
// 这台浏览器存过的旧列序里没有校正板号时，仍插在板号右边，不甩到末尾。
const COLUMNS = [
  { key: 'project_level', label: '项目等级', width: 96 },
  { key: 'target_name', label: '靶点', width: 88 },
  { key: 'run_on', label: '上机日期', width: 108 },
  { key: 'mouse_type', label: '鼠型', width: 120 },
  { key: 'screening_method', label: '筛选方式', width: 120 },
  { key: 'pm', label: 'PM', width: 88 },
  { key: 'mouse_count', label: '只数', width: 64 },
  { key: 'immune_antigen', label: '免疫用抗原', width: 140 },
  { key: 'mouse_id', label: '小鼠ID', width: 140 },
  { key: 'serum_titer', label: '血清效价', width: 100 },
  { key: 'boost_time', label: '冲击免疫时间', width: 120 },
  { key: 'titer_cell_provider', label: '效价冲击细胞提供人', width: 140 },
  { key: 'boost_method', label: '冲击免方式', width: 120 },
  { key: 'spleen_method', label: '脾脏处理方式', width: 120 },
  { key: 'run_cell_provider', label: '上机细胞/提供人', width: 130 },
  { key: 'screening_antigen', label: '筛选抗原', width: 120 },
  { key: 'positive_cell_count', label: '阳性细胞数', width: 110 },
  { key: 'plate_no', label: '板号', width: 110 },
  { key: 'corrected_plate_no', label: '校正板号', width: 120 },
  { key: 'rna', label: 'RNA', width: 88 },
  { key: 'cdna_stored', label: 'cDNA板是否已入库', width: 140 },
  { key: 'pcr_stored', label: 'PCR板是否已入库', width: 130 },
  { key: 'single_cell_owner', label: '单细胞负责人', width: 110 },
  { key: 'remark', label: '备注', width: 120 },
  { key: 'sequencing_uploaded', label: '测序结果是否上传', width: 140 },
]
const columnOrder = createColumnOrder('discoveryLegacyWorkbenchColumnOrder', COLUMNS, {
  placeMissingAfter: { corrected_plate_no: 'plate_no' },
})
const DRAG_THRESHOLD = 4

function emptyQuery() {
  return {
    page: 1,
    limit: 20,
    target_name: '',
    run_on: '',
    mouse_type: '',
    pm: '',
  }
}

export default {
  name: 'DiscoveryLegacyWorkbench',
  components: {
    ElButton,
    ElCard,
    ElInput,
    ElPagination,
    ElTable,
    ElTableColumn,
  },
  data() {
    return {
      columns: columnOrder.load(),
      list: [],
      total: 0,
      loading: false,
      listQuery: emptyQuery(),
      dragFrom: '',
      dragOver: '',
      dragOrigin: null,
      dragging: false,
    }
  },
  computed: {
    columnRenderKey() {
      return this.columns.map((col) => col.key).join(',')
    },
  },
  mounted() {
    this.getList()
  },
  beforeUnmount() {
    this.unbindHeaderDrag()
  },
  methods: {
    async getList() {
      this.loading = true
      try {
        const data = await fetchLegacyWorkbenchList({ ...this.listQuery })
        this.list = data?.items || []
        this.total = data?.total || 0
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载发现旧工作台失败' } })
      } finally {
        this.loading = false
      }
    },
    handleFilter() {
      this.listQuery.page = 1
      this.getList()
    },
    reset() {
      this.listQuery = emptyQuery()
      this.getList()
    },
    onHeaderMouseDown(key, event) {
      if (event.button !== 0) return
      event.preventDefault()
      this.dragFrom = key
      this.dragOrigin = { x: event.clientX, y: event.clientY }
      this.dragging = false
      this.dragOver = key
      window.addEventListener('mousemove', this.onHeaderMouseMove)
      window.addEventListener('mouseup', this.onHeaderMouseUp)
    },
    onHeaderMouseMove(event) {
      if (!this.dragFrom || !this.dragOrigin) return
      const dx = event.clientX - this.dragOrigin.x
      const dy = event.clientY - this.dragOrigin.y
      if (!this.dragging && Math.hypot(dx, dy) < DRAG_THRESHOLD) return
      this.dragging = true
      const hit = this.headerHit(event.clientX)
      if (hit) this.dragOver = hit
    },
    onHeaderMouseUp() {
      const from = this.dragFrom
      const to = this.dragOver
      const moved = this.dragging
      this.unbindHeaderDrag()
      if (!moved || !from || !to || from === to) return
      const next = columnOrder.move(this.columns, from, to)
      if (next === this.columns) return
      this.columns = next
      columnOrder.save(next)
    },
    unbindHeaderDrag() {
      window.removeEventListener('mousemove', this.onHeaderMouseMove)
      window.removeEventListener('mouseup', this.onHeaderMouseUp)
      this.dragFrom = ''
      this.dragOver = ''
      this.dragOrigin = null
      this.dragging = false
    },
    headerHit(clientX) {
      const nodes = this.$el?.querySelectorAll?.('.col-drag-handle[data-col-key]') || []
      let nearest = ''
      let best = Infinity
      for (const el of nodes) {
        const key = el.getAttribute('data-col-key') || ''
        if (!key) continue
        const rect = (el.closest('th') || el).getBoundingClientRect()
        if (rect.width <= 2) continue
        if (clientX >= rect.left && clientX <= rect.right) return key
        const dist = clientX < rect.left ? rect.left - clientX : clientX - rect.right
        if (dist < best) {
          best = dist
          nearest = key
        }
      }
      return nearest
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.header-actions,
.filter-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.filter-field {
  width: 160px;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}

.col-drag-handle {
  display: inline-block;
  cursor: grab;
  user-select: none;
}

.col-drag-handle.is-over {
  color: var(--el-color-primary);
}

.is-col-dragging,
.is-col-dragging .col-drag-handle {
  cursor: grabbing;
}
</style>
