<template>
  <CheckoutSection title="mRNA">
    <template #actions>
      <el-button :loading="exporting" @click="exportSheet">导出</el-button>
    </template>
    <WorkbenchTableCard
      :query="listQuery"
      :total="total"
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <el-table
        v-loading="loading"
        :data="list"
        row-key="id"
        size="large"
        border
        class="list-data-table"
        empty-text="还没有出库申请"
        @selection-change="onSelectionChange"
      >
        <el-table-column type="selection" width="48" align="center" reserve-selection />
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
        <el-table-column v-if="canReview" label="审核" width="144" align="center">
          <template #default="{ row }">
            <WorkbenchRowActionGroup v-if="row.status === '待审核'">
              <el-button
                size="small"
                type="primary"
                @click="review(row, '已通过')"
              >
                通过
              </el-button>
              <el-button
                size="small"
                @click="review(row, '已驳回')"
              >
                驳回
              </el-button>
            </WorkbenchRowActionGroup>
          </template>
        </el-table-column>
      </el-table>
    </WorkbenchTableCard>
  </CheckoutSection>
</template>

<script>
import { ElButton, ElMessage, ElTable, ElTableColumn, ElTag } from 'element-plus'

import WorkbenchRowActionGroup from '#/components/workbench/WorkbenchRowActionGroup.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import CheckoutSection from './CheckoutSection.vue'
import { listPageMixin } from '#/utils/listPage'
import { notifyApiError } from '#/api/errors'
import { exportMrnaCheckouts, fetchMrnaCheckouts, reviewMrnaCheckout } from '#/api/molecularMrna'
import { downloadListExcel } from '#/utils/downloadExcel'

const STATUS_TONES = { 待审核: 'warning', 已通过: 'success', 已驳回: 'info' }

export default {
  name: 'MrnaCheckoutReviewSection',
  props: {
    canReview: { type: Boolean, default: false },
  },
  mixins: [listPageMixin],
  components: {
    ElButton,
    CheckoutSection,
    WorkbenchRowActionGroup,
    WorkbenchTableCard,
    ElTable,
    ElTableColumn,
    ElTag,
  },
  data() {
    return {
      loading: false,
      exporting: false,
      selected: [],
      list: [],
      total: 0,
      listQuery: { page: 1, limit: 50 },
    }
  },
  created() {
    this.getList()
  },
  methods: {
    statusTone(status) {
      return STATUS_TONES[status] || 'info'
    },
    getList() {
      return this.loadListPage(fetchMrnaCheckouts, '加载出库审核失败')
    },
    async review(row, decision) {
      try {
        await reviewMrnaCheckout({ id: row.id, decision })
        ElMessage.success(decision)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '审核失败' } })
      }
    },
    onSelectionChange(rows) {
      this.selected = rows || []
    },
    exportSheet() {
      const ids = this.selected.map((row) => row.id)
      if (!ids.length) {
        ElMessage.warning('请先勾选申请单')
        return
      }
      if (this.exporting) return
      this.exporting = true
      downloadListExcel(() => exportMrnaCheckouts({ ids }), 'mRNA出库审核.xlsx')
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
