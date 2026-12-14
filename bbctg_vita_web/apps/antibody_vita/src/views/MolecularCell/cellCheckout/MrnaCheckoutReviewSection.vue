<template>
  <CheckoutSection
    title="mRNA"
    :status="listQuery.status"
    :loading="loading"
    :loaded="loaded"
    :exporting="exporting"
    :selected-count="selected.length"
    @filter="setStatus"
    @export="exportSheet"
    @refresh="getList"
  >
    <WorkbenchTableCard
      v-loading="loading"
      :query="listQuery"
      :total="total"
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <el-table
        :data="list"
        row-key="id"
        size="large"
        border
        class="list-data-table"
        :empty-text="loading ? '加载中…' : listQuery.status ? '当前状态下暂无出库申请' : '暂无出库申请'"
        @selection-change="onSelectionChange"
      >
        <el-table-column type="selection" width="48" align="center" />
        <el-table-column prop="request_no" label="出库单号" min-width="180" show-overflow-tooltip />
        <el-table-column prop="target_name" label="靶点名称" min-width="110" show-overflow-tooltip />
        <el-table-column prop="batch_no" label="批号" min-width="120" show-overflow-tooltip />
        <el-table-column prop="quantity" label="出库量" width="100" show-overflow-tooltip />
        <el-table-column label="状态" width="108" align="center">
          <template #default="{ row }">
            <el-tag class="list-status-tag" :type="statusTone(row.status)" effect="plain">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="applicant" label="申请人" width="100" show-overflow-tooltip />
        <el-table-column v-if="showActions" label="操作" width="172" align="center" fixed="right">
          <template #default="{ row }">
            <WorkbenchRowActionGroup v-if="row.status === '待审核'">
              <el-button
                class="list-table-action-btn"
                type="success"
                plain
                :icon="Check"
                :disabled="reviewing[row.id]"
                @click="review(row, '已通过')"
              >
                通过
              </el-button>
              <el-button
                class="list-table-action-btn"
                plain
                :icon="Close"
                :disabled="reviewing[row.id]"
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
import { Check, Close } from '@element-plus/icons-vue'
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
  setup() {
    return { Check, Close }
  },
  data() {
    return {
      loading: false,
      loaded: false,
      exporting: false,
      reviewing: {},
      selected: [],
      list: [],
      total: 0,
      listQuery: { page: 1, limit: 50, status: '' },
    }
  },
  computed: {
    showActions() {
      return this.canReview && this.list.some((row) => row.status === '待审核')
    },
  },
  created() {
    this.getList()
  },
  methods: {
    statusTone(status) {
      return STATUS_TONES[status] || 'info'
    },
    setStatus(status) {
      this.listQuery.status = status
      this.total = 0
      this.handleFilter()
    },
    getList() {
      this.loaded = false
      this.selected = []
      this.list = []
      return this.loadListPage(fetchMrnaCheckouts, '加载出库审核失败')
    },
    onPageLoaded(data) {
      this.listQuery.page = data?.page ?? this.listQuery.page
      this.loaded = true
    },
    async review(row, decision) {
      if (this.reviewing[row.id]) return
      this.reviewing[row.id] = true
      try {
        await reviewMrnaCheckout({ id: row.id, decision })
        ElMessage.success(decision)
        await this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '审核失败' } })
      } finally {
        delete this.reviewing[row.id]
      }
    },
    onSelectionChange(rows) {
      this.selected = rows || []
    },
    exportSheet() {
      if (!this.loaded || this.loading || this.exporting) return
      const ids = this.selected.filter((row) => this.list.includes(row)).map((row) => row.id)
      if (!ids.length) {
        ElMessage.warning('请先勾选申请单')
        return
      }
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
