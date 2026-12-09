<template>
  <div class="lnp-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">每周需求推送</h1>
        <p class="page-subtitle">当周 {{ weekStart || '—' }} 起。只带抗原是 LNP、而且这周有实际日期的。确认后不可改。浓度和项目负责人是示例，还没从方案写入。包封率、质控浓度、粒径仍空着。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">{{ total ? `共 ${total} 条` : '暂无数据，下面是示例行' }}</span>
        <ElButton size="small" type="primary" :loading="generating" @click="generate">生成当周清单</ElButton>
      </div>
    </div>

    <ElCard shadow="never" class="list-table-card">
      <ElTable
        v-loading="loading"
        :data="tableRows"
        size="small"
        stripe
        highlight-current-row
        empty-text="这周还没有 LNP 需求"
        :row-class-name="rowClassName"
        @row-click="openDrawer"
      >
        <ElTableColumn prop="dose_date" label="要打的日期" width="120" />
        <ElTableColumn prop="project_code" label="项目编号" min-width="110" />
        <ElTableColumn prop="target_name" label="靶点" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="species" label="种属" width="80" />
        <ElTableColumn prop="single_amount" label="单次免疫量" width="110" />
        <ElTableColumn prop="immune_times" label="免疫次数" width="88" />
        <ElTableColumn prop="lipid" label="脂质" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="cage_position" label="笼位" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="stock_location" label="库存位置" min-width="140" show-overflow-tooltip />
        <ElTableColumn label="项目负责人" min-width="220" show-overflow-tooltip>
          <template #default>
            <span>免疫方案上的免疫实验员</span>
            <span class="sample-tag">示例</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="浓度" min-width="168" show-overflow-tooltip>
          <template #default>
            <span>10ug/100ul</span>
            <span class="sample-tag">示例</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="包封率" width="80">
          <template #default>—</template>
        </ElTableColumn>
        <ElTableColumn label="质控浓度" width="90">
          <template #default>—</template>
        </ElTableColumn>
        <ElTableColumn label="粒径" width="72">
          <template #default>—</template>
        </ElTableColumn>
        <ElTableColumn prop="status" label="状态" width="88" />
      </ElTable>
      <ElPagination
        v-show="total > 0"
        v-model:current-page="listQuery.page"
        v-model:page-size="listQuery.limit"
        :total="total"
        :page-sizes="[50, 100, 200]"
        layout="total, sizes, prev, pager, next"
        class="list-pagination"
        @size-change="handleSize"
        @current-change="getList"
      />
    </ElCard>

    <WorkbenchDrawer
      v-model="drawerVisible"
      size="640px"
      label-width="108px"
      title-mark
      :title="editingRow?.project_code || '每周需求推送'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrev"
      :has-next="hasNext"
      @shift="shiftEditor"
    >
      <template #actions>
        <ElButton
          size="small"
          type="primary"
          :disabled="!canConfirm || editingRow?.sample || editingRow?.status === '已确认'"
          @click="confirmRow"
        >
          确认
        </ElButton>
      </template>
      <template #meta>
        <p v-if="editingRow" class="drawer-header-meta">
          {{ editingRow.status }}
          <template v-if="editingRow.confirmed_by"> · {{ editingRow.confirmed_by }}</template>
          <template v-if="editingRow.gap_note"> · {{ editingRow.gap_note }}</template>
        </p>
      </template>
      <template #field="{ field }">
        <div v-if="field.key === 'owner_name'" class="sample-value">
          <span>带免疫方案上的免疫实验员（方案页叫负责人）</span>
          <span class="sample-tag">示例，还没带出</span>
        </div>
        <div v-else-if="field.key === 'concentration'" class="sample-value">
          <span>10ug/100ul</span>
          <span class="sample-tag">剂量/注射体积原文拼接，不换算</span>
        </div>
        <span v-else-if="blankKeys.has(field.key)" class="blank-value">先空着</span>
        <span v-else>{{ display(field.key) }}</span>
      </template>
    </WorkbenchDrawer>
  </div>
</template>

<script>
import {
  ElButton,
  ElCard,
  ElMessage,
  ElPagination,
  ElTable,
  ElTableColumn,
} from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import {
  confirmLnpWeekly,
  fetchLnpWeekly,
  generateLnpWeekly,
  LNP_WEEKLY_CONFIRM,
} from '#/api/molecularLnpWeekly'
import { WorkbenchDrawer } from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'

export default {
  name: 'LnpWeekly',
  components: { ElButton, ElCard, ElPagination, ElTable, ElTableColumn, WorkbenchDrawer },
  data() {
    return {
      loading: false,
      generating: false,
      list: [],
      total: 0,
      weekStart: '',
      listQuery: { page: 1, limit: 100 },
      drawerVisible: false,
      editingRow: null,
      blankKeys: new Set(['qc_encapsulation', 'qc_concentration', 'qc_particle_size']),
    }
  },
  computed: {
    canConfirm() {
      return hasAccessCode(useUserStore().userInfo, LNP_WEEKLY_CONFIRM)
    },
    tableRows() {
      if (this.list.length) return this.list
      return [
        {
          sample: true,
          dose_date: '—',
          project_code: '示例行',
          target_name: '—',
          species: '—',
          single_amount: '—',
          immune_times: '—',
          lipid: '—',
          cage_position: '—',
          stock_location: '—',
          status: '示例',
          gap_note: '没有清单时用来看版式，不会入库',
        },
      ]
    },
    editorSections() {
      return [
        {
          title: '当周',
          fields: [
            { key: 'week_start', label: '当周周一' },
            { key: 'dose_date', label: '要打的日期' },
            { key: 'project_code', label: '项目编号' },
            { key: 'target_name', label: '靶点' },
            { key: 'species', label: '种属' },
            { key: 'antigen_name', label: '抗原', wide: true },
            { key: 'single_amount', label: '单次免疫量' },
            { key: 'immune_times', label: '免疫次数' },
            { key: 'lipid', label: '脂质' },
            { key: 'cage_position', label: '笼位', wide: true },
            { key: 'stock_location', label: '库存位置', wide: true },
          ],
        },
        {
          title: '从免疫方案带出（示例）',
          fields: [
            { key: 'owner_name', label: '项目负责人', wide: true },
            { key: 'concentration', label: '浓度', wide: true },
          ],
        },
        {
          title: '先空着',
          fields: [
            { key: 'qc_encapsulation', label: '包封率' },
            { key: 'qc_concentration', label: '质控浓度' },
            { key: 'qc_particle_size', label: '粒径' },
          ],
        },
      ]
    },
    editorIndex() {
      if (!this.editingRow || this.editingRow.sample) return -1
      return this.list.findIndex((item) => item.id === this.editingRow.id)
    },
    hasPrev() {
      return this.editorIndex > 0
    },
    hasNext() {
      return this.editorIndex >= 0 && this.editorIndex < this.list.length - 1
    },
  },
  created() {
    this.getList()
  },
  methods: {
    display(key) {
      const value = this.editingRow?.[key]
      return value == null || value === '' ? '—' : value
    },
    rowClassName({ row }) {
      return row?.sample ? 'is-sample-row' : ''
    },
    async getList() {
      this.loading = true
      try {
        const data = await fetchLnpWeekly({ ...this.listQuery })
        this.list = data?.items || []
        this.total = data?.total || 0
        this.weekStart = data?.week_start || ''
        if (this.editingRow?.sample) {
          if (this.list.length) {
            this.editingRow = null
            this.drawerVisible = false
          }
        } else if (this.editingRow) {
          const fresh = this.list.find((item) => item.id === this.editingRow.id)
          if (fresh) this.editingRow = { ...fresh }
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载每周需求失败' } })
      } finally {
        this.loading = false
      }
    },
    handleSize() {
      this.listQuery.page = 1
      this.getList()
    },
    openDrawer(row) {
      this.editingRow = { ...row }
      this.drawerVisible = true
    },
    shiftEditor(step) {
      const next = this.list[this.editorIndex + step]
      if (next) this.editingRow = { ...next }
    },
    async generate() {
      this.generating = true
      try {
        const result = await generateLnpWeekly({})
        ElMessage.success(`新增 ${result?.created || 0} 条，更新 ${result?.updated || 0} 条`)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '生成失败' } })
      } finally {
        this.generating = false
      }
    },
    async confirmRow() {
      if (!this.canConfirm || !this.editingRow || this.editingRow.sample || this.editingRow.status === '已确认') return
      const rowId = this.editingRow.id
      try {
        const saved = await confirmLnpWeekly(rowId)
        if (this.editingRow?.id === rowId) {
          this.editingRow = { ...saved }
        }
        ElMessage.success('已确认，之后不能再改')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '确认失败' } })
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.header-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}

.blank-value {
  color: var(--el-text-color-secondary);
}

.sample-tag {
  margin-left: 6px;
  color: var(--el-text-color-secondary);
}

.sample-value {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: baseline;
}

:deep(.is-sample-row) {
  --el-table-tr-bg-color: var(--el-fill-color-lighter);
}
</style>
