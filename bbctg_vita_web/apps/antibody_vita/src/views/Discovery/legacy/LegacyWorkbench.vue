<template>
  <div class="legacy-workbench-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">发现旧工作台</h1>
        <p class="page-subtitle">只读。千鼠万抗 21–24 年 Beacon 上机表，列和单元格按原表保留。</p>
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
        v-loading="loading"
        :data="list"
        size="small"
        stripe
        empty-text="还没有旧上机记录"
      >
        <ElTableColumn
          v-for="col in columns"
          :key="col.prop"
          :prop="col.prop"
          :label="col.label"
          :min-width="col.width"
          show-overflow-tooltip
        />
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

const COLUMNS = [
  { prop: 'project_level', label: '项目等级', width: 96 },
  { prop: 'target_name', label: '靶点', width: 88 },
  { prop: 'grade', label: '级别', width: 72 },
  { prop: 'run_on', label: '上机日期', width: 108 },
  { prop: 'mouse_type', label: '鼠型', width: 120 },
  { prop: 'screening_method', label: '筛选方式', width: 120 },
  { prop: 'pm', label: 'PM', width: 88 },
  { prop: 'mouse_count', label: '只数', width: 64 },
  { prop: 'immune_antigen', label: '免疫用抗原', width: 140 },
  { prop: 'mouse_id', label: '小鼠ID', width: 140 },
  { prop: 'serum_titer', label: '血清效价', width: 100 },
  { prop: 'boost_time', label: '冲击免疫时间', width: 120 },
  { prop: 'titer_cell_provider', label: '效价冲击细胞提供人', width: 140 },
  { prop: 'boost_method', label: '冲击免方式', width: 120 },
  { prop: 'spleen_method', label: '脾脏处理方式', width: 120 },
  { prop: 'run_cell_provider', label: '上机细胞/提供人', width: 130 },
  { prop: 'screening_antigen', label: '筛选抗原', width: 120 },
  { prop: 'positive_cell_count', label: '阳性细胞数', width: 110 },
  { prop: 'plate_no', label: '板号', width: 110 },
  { prop: 'rna', label: 'RNA', width: 88 },
  { prop: 'cdna_stored', label: 'cDNA板是否已入库', width: 140 },
  { prop: 'pcr_stored', label: 'PCR板是否已入库', width: 130 },
  { prop: 'single_cell_owner', label: '单细胞负责人', width: 110 },
  { prop: 'remark', label: '备注', width: 120 },
  { prop: 'sequencing_uploaded', label: '测序结果是否上传', width: 140 },
]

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
      columns: COLUMNS,
      list: [],
      total: 0,
      loading: false,
      listQuery: emptyQuery(),
    }
  },
  mounted() {
    this.getList()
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
</style>
