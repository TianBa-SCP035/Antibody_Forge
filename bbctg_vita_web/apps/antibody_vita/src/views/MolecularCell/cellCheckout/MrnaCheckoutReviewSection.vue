<template>
  <section class="checkout-block">
    <div class="block-head">
      <h3 class="block-title">mRNA</h3>
      <el-button size="small" :loading="exporting" @click="exportSheet">导出表格</el-button>
    </div>
    <el-card shadow="never" class="checkout-card list-table-card">
      <el-table v-loading="loading" :data="rows" size="large" border class="list-data-table" empty-text="还没有出库申请">
        <el-table-column prop="request_no" label="出库单号" min-width="148" />
        <el-table-column prop="target_name" label="靶点名称" min-width="110" show-overflow-tooltip />
        <el-table-column prop="batch_no" label="批号" width="100" />
        <el-table-column prop="quantity" label="出库量" width="90" />
        <el-table-column label="状态" width="108" align="center">
          <template #default="{ row }">
            <el-tag class="list-status-tag" :type="statusTone(row.status)" effect="plain">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="applicant" label="申请人" width="100" show-overflow-tooltip />
        <el-table-column label="审核" width="160">
          <template #default="{ row }">
            <el-button
              v-if="row.status === '待审核'"
              size="small"
              type="primary"
              @click="review(row, '已通过')"
            >
              通过
            </el-button>
            <el-button
              v-if="row.status === '待审核'"
              size="small"
              @click="review(row, '已驳回')"
            >
              驳回
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-show="total > 0"
        v-model:current-page="query.page"
        v-model:page-size="query.limit"
        :total="total"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        class="list-pagination"
        @size-change="resetPage"
        @current-change="load"
      />
    </el-card>
  </section>
</template>

<script>
import { ElButton, ElCard, ElMessage, ElPagination, ElTable, ElTableColumn, ElTag } from 'element-plus'

import { notifyApiError } from '#/api/errors'
import { exportMrnaCheckouts, fetchMrnaCheckouts, reviewMrnaCheckout } from '#/api/molecularMrna'
import { downloadListExcel } from '#/utils/downloadExcel'

export default {
  name: 'MrnaCheckoutReviewSection',
  components: {
    ElButton,
    ElCard,
    ElPagination,
    ElTable,
    ElTableColumn,
    ElTag,
  },
  data() {
    return {
      loading: false,
      exporting: false,
      rows: [],
      total: 0,
      query: { page: 1, limit: 50 },
    }
  },
  created() {
    this.load()
  },
  methods: {
    statusTone(status) {
      if (status === '待审核') return 'primary'
      if (status === '已通过') return 'success'
      if (status === '已驳回') return 'danger'
      return 'info'
    },
    async load() {
      this.loading = true
      try {
        const data = await fetchMrnaCheckouts({ ...this.query })
        this.rows = data?.items || []
        this.total = data?.total || 0
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载出库审核失败' } })
      } finally {
        this.loading = false
      }
    },
    resetPage() {
      this.query.page = 1
      this.load()
    },
    async review(row, decision) {
      try {
        await reviewMrnaCheckout({ id: row.id, decision })
        ElMessage.success(decision)
        this.load()
      } catch (error) {
        notifyApiError(error, { messages: { default: '审核失败' } })
      }
    },
    exportSheet() {
      if (this.exporting) return
      this.exporting = true
      downloadListExcel(() => exportMrnaCheckouts({}), 'mRNA出库审核.xlsx')
        .catch((error) => {
          notifyApiError(error, { messages: { default: '导出失败' } })
        })
        .finally(() => {
          this.exporting = false
        })
    },
  },
}
</script>

<style scoped>
.checkout-block {
  margin-bottom: 18px;
}

.block-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.block-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.checkout-card {
  border-radius: 8px;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}
</style>
