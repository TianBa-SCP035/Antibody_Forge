<template>
  <div class="group-b-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">B组抗原细胞系质粒构建</h1>
        <p class="page-subtitle">手工新建。列表点开始按改造类型开工，点完成只写结束时间。直接结题为已完成。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">共 {{ total }} 条</span>
        <ElButton v-if="canEdit" size="small" type="primary" @click="createOrder">新建</ElButton>
      </div>
    </div>

    <section class="workbench-panel">
      <div class="stats-strip">
        <button
          v-for="item in statusTiles"
          :key="item.status"
          type="button"
          class="stat-tile stat-tile-interactive"
          :class="[item.tone, { 'stat-tile-active': listQuery.status === item.status }]"
          @click="selectStatus(item.status)"
        >
          <span class="stat-copy">
            <span class="stat-label">{{ item.status }}</span>
            <small>{{ item.hint }}</small>
          </span>
          <strong class="stat-value">{{ stats[item.status] || 0 }}</strong>
        </button>
      </div>
    </section>

    <div class="filter-strip">
      <ElInput
        v-model="listQuery.keyword"
        class="filter-keyword"
        clearable
        placeholder="工单号、项目号、靶点、下单人"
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
        highlight-current-row
        empty-text="还没有 B组单"
        @row-click="openDrawer"
      >
        <ElTableColumn prop="group_b_order_id" label="内部工单号" min-width="148" />
        <ElTableColumn prop="project_code" label="项目号" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="target_name" label="靶点名称" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="ordered_by" label="下单人" width="96" show-overflow-tooltip />
        <ElTableColumn prop="order_date" label="下单日期" width="110" />
        <ElTableColumn prop="eng_type" label="改造类型" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="build_need_type" label="质粒构建需求类型" min-width="148" show-overflow-tooltip />
        <ElTableColumn prop="need_tag" label="标签" width="72" />
        <ElTableColumn prop="remark" label="备注" min-width="160" show-overflow-tooltip />
        <ElTableColumn prop="status" label="状态" min-width="120" />
        <ElTableColumn label="开始时间" width="112">
          <template #default="{ row }">
            <span v-if="canEdit && !row.start_date" @mousedown.stop @click.stop="stampListStart(row)">
              <ElButton size="small" type="warning" :disabled="isStamping(row, 'start_date')">开始</ElButton>
            </span>
            <span v-else>{{ row.start_date || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="结束时间" width="112">
          <template #default="{ row }">
            <span v-if="canEdit && !row.conclude_date" @mousedown.stop @click.stop="stampListFinish(row)">
              <ElButton size="small" type="success" :disabled="isStamping(row, 'conclude_date')">完成</ElButton>
            </span>
            <span v-else>{{ row.conclude_date || '' }}</span>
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

    <WorkbenchDrawer
      v-model="drawerVisible"
      size="640px"
      label-width="108px"
      title-mark
      :title="editingRow?.group_b_order_id || 'B组抗原细胞系质粒构建'"
      :row="editingRow"
      :sections="editorSections"
      :has-prev="hasPrev"
      :has-next="hasNext"
      @shift="shiftEditor"
    >
      <template #meta>
        <p v-if="editingRow" class="drawer-header-meta">{{ editingRow.status }}</p>
      </template>
      <template #actions>
        <ElButton v-if="canEdit" size="small" type="primary" :disabled="!canConclude" @click="confirmConclude">直接结题</ElButton>
      </template>
      <template #field="{ field }">
        <template v-if="canEdit && editableKeys.has(field.key)">
          <div v-if="dateKeys.has(field.key)" class="date-stamp-row">
            <ElDatePicker
              v-model="editingRow[field.key]"
              class="field-control"
              type="date"
              value-format="YYYY-MM-DD"
              clearable
              @change="saveManual(field.key)"
            />
            <ElButton
              v-if="stampKeys.has(field.key)"
              size="small"
              @click="stampToday(field.key)"
            >今天</ElButton>
          </div>
          <ElSelect
            v-else-if="field.key === 'eng_type'"
            v-model="editingRow.eng_type"
            class="field-control"
            clearable
            placeholder="合成或改造"
            @change="saveManual('eng_type')"
          >
            <ElOption label="合成" value="合成" />
            <ElOption label="改造" value="改造" />
          </ElSelect>
          <ElSelect
            v-else-if="field.key === 'need_tag'"
            v-model="editingRow.need_tag"
            class="field-control"
            clearable
            placeholder="是或否"
            @change="saveManual('need_tag')"
          >
            <ElOption label="是" value="是" />
            <ElOption label="否" value="否" />
          </ElSelect>
          <ElSelect
            v-else-if="field.key === 'build_need_type'"
            v-model="editingRow.build_need_type"
            class="field-control"
            clearable
            placeholder="报告、稳转或瞬转细胞系"
            @change="saveManual('build_need_type')"
          >
            <ElOption label="报告细胞系" value="报告细胞系" />
            <ElOption label="稳转细胞系" value="稳转细胞系" />
            <ElOption label="瞬转细胞系" value="瞬转细胞系" />
          </ElSelect>
          <ElInput
            v-else-if="field.key === 'eng_requirement' || field.key === 'remark'"
            v-model="editingRow[field.key]"
            type="textarea"
            :rows="3"
            maxlength="1000"
            @blur="saveManual(field.key)"
          />
          <ElInput
            v-else
            v-model="editingRow[field.key]"
            :maxlength="textLimit(field.key)"
            clearable
            @blur="saveManual(field.key)"
          />
        </template>
        <span v-else>{{ display(field.key) }}</span>
      </template>
    </WorkbenchDrawer>
  </div>
</template>

<script>
import {
  ElButton,
  ElCard,
  ElDatePicker,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
} from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import {
  concludeGroupBOrder,
  fetchGroupBList,
  GROUP_B_EDIT,
  saveGroupBOrder,
} from '#/api/molecularGroupB'
import { WorkbenchDrawer } from '#/components/workbench'
import { hasAccessCode } from '#/utils/accessCode'

const EDITABLE = [
  'project_code',
  'target_name',
  'eng_type',
  'need_tag',
  'eng_requirement',
  'plasmid_destination',
  'build_need_type',
  'remark',
  'start_date',
  'conclude_date',
]
const DATE_KEYS = new Set(['conclude_date'])
const STAMP_KEYS = new Set(['conclude_date'])
const LIMITS = {
  project_code: 64,
  target_name: 128,
  plasmid_destination: 255,
}

export default {
  name: 'GroupBList',
  components: {
    ElButton,
    ElCard,
    ElDatePicker,
    ElInput,
    ElOption,
    ElPagination,
    ElSelect,
    ElTable,
    ElTableColumn,
    WorkbenchDrawer,
  },
  data() {
    return {
      loading: false,
      list: [],
      total: 0,
      stats: {},
      listQuery: { page: 1, limit: 20, keyword: '', status: '' },
      drawerVisible: false,
      editingRow: null,
      manualSnapshot: {},
      stamping: {},
      editableKeys: new Set(EDITABLE),
      dateKeys: DATE_KEYS,
      stampKeys: STAMP_KEYS,
    }
  },
  computed: {
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, GROUP_B_EDIT)
    },
    canConclude() {
      return !!this.editingRow && this.editingRow.status !== '已完成'
    },
    statusTiles() {
      return [
        { status: '待开展', hint: '还没开始', tone: 'stat-blue' },
        { status: '质粒构建中', hint: '改造已开工', tone: 'stat-orange' },
        { status: '质粒合成中', hint: '合成已开工', tone: 'stat-teal' },
        { status: '已完成', hint: '直接结题', tone: 'stat-green' },
      ]
    },
    editorSections() {
      return [
        {
          title: '工单',
          fields: [
            { key: 'group_b_order_id', label: '内部工单号' },
            { key: 'status', label: '状态' },
            { key: 'project_code', label: '项目号' },
            { key: 'target_name', label: '靶点名称' },
            { key: 'ordered_by', label: '下单人' },
            { key: 'order_date', label: '下单日期' },
          ],
        },
        {
          title: '改造',
          fields: [
            { key: 'eng_type', label: '改造类型' },
            { key: 'need_tag', label: '是否需要标签' },
            { key: 'build_need_type', label: '质粒构建需求类型', wide: true, labelWidth: '148px' },
            { key: 'eng_requirement', label: '具体改造要求', wide: true },
            { key: 'plasmid_destination', label: '质粒去向', wide: true },
            { key: 'remark', label: '备注', wide: true },
            { key: 'conclude_date', label: '结题日期' },
          ],
        },
      ]
    },
    editorIndex() {
      if (!this.editingRow) return -1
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
    textLimit(key) {
      return LIMITS[key] || 128
    },
    shown(value) {
      return value == null || value === '' ? '' : String(value)
    },
    display(key) {
      const row = this.editingRow
      if (!row) return '—'
      const value = row[key]
      return value == null || value === '' ? '—' : value
    },
    async getList() {
      this.loading = true
      try {
        const data = await fetchGroupBList({ ...this.listQuery })
        this.list = data?.items || []
        this.total = data?.total || 0
        this.stats = data?.stats || {}
        if (this.editingRow) {
          const fresh = this.list.find((item) => item.id === this.editingRow.id)
          if (fresh) this.applyOrder(fresh, false)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载 B组抗原细胞系质粒构建失败' } })
      } finally {
        this.loading = false
      }
    },
    handleFilter() {
      this.listQuery.page = 1
      this.getList()
    },
    reset() {
      this.listQuery = { page: 1, limit: this.listQuery.limit, keyword: '', status: '' }
      this.getList()
    },
    selectStatus(status) {
      this.listQuery.status = this.listQuery.status === status ? '' : status
      this.handleFilter()
    },
    openDrawer(row) {
      this.applyOrder(row)
      this.drawerVisible = true
    },
    applyOrder(order, snapshot = true) {
      this.editingRow = { ...order }
      if (snapshot || !this.manualSnapshot) {
        this.manualSnapshot = Object.fromEntries(EDITABLE.map((key) => [key, this.shown(order[key])]))
      }
      const index = this.list.findIndex((item) => item.id === order.id)
      if (index >= 0) this.list.splice(index, 1, this.editingRow)
    },
    shiftEditor(step) {
      const next = this.list[this.editorIndex + step]
      if (next) this.applyOrder(next)
    },
    async createOrder() {
      if (!this.canEdit) return
      try {
        const saved = await saveGroupBOrder({})
        this.applyOrder(saved)
        this.drawerVisible = true
        ElMessage.success('已新建')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '新建失败' } })
      }
    },
    todayText() {
      const now = new Date()
      const month = String(now.getMonth() + 1).padStart(2, '0')
      const day = String(now.getDate()).padStart(2, '0')
      return `${now.getFullYear()}-${month}-${day}`
    },
    async stampToday(key) {
      const row = this.editingRow
      if (!this.canEdit || !row?.id || !this.stampKeys.has(key)) return
      row[key] = this.todayText()
      await this.saveManual(key)
    },
    isStamping(row, key) {
      return !!this.stamping[`${row?.id}:${key}`]
    },
    async stampListStart(row) {
      if (!this.canEdit || !row?.id || row.start_date) return
      const token = `${row.id}:start_date`
      if (this.stamping[token]) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const saved = await saveGroupBOrder({ id: row.id, mark_started: true })
        this.patchRow(saved)
        ElMessage.success(`已写成今天，状态为${saved.status}`)
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    async stampListFinish(row) {
      if (!this.canEdit || !row?.id || row.conclude_date) return
      const token = `${row.id}:conclude_date`
      if (this.stamping[token]) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const saved = await saveGroupBOrder({ id: row.id, conclude_date: this.todayText() })
        this.patchRow(saved)
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    patchRow(saved) {
      if (this.editingRow?.id === saved.id) {
        this.applyOrder(saved, false)
        this.manualSnapshot.start_date = this.shown(saved.start_date)
        this.manualSnapshot.conclude_date = this.shown(saved.conclude_date)
        return
      }
      const index = this.list.findIndex((item) => item.id === saved.id)
      if (index >= 0) this.list.splice(index, 1, { ...this.list[index], ...saved })
    },
    async saveManual(key) {
      const row = this.editingRow
      if (!this.canEdit || !row?.id) return
      const value = this.shown(row[key])
      if (value === this.shown(this.manualSnapshot[key])) return
      try {
        const saved = await saveGroupBOrder({ id: row.id, [key]: value })
        this.manualSnapshot[key] = this.shown(saved[key])
        this.applyOrder(saved, false)
      } catch (error) {
        row[key] = this.manualSnapshot[key] ?? ''
        notifyApiError(error, { messages: { default: '保存失败' } })
      }
    },
    async confirmConclude() {
      if (!this.canEdit || !this.editingRow || !this.canConclude) return
      try {
        await ElMessageBox.confirm('直接结题后这张单标成已完成。结题日期空着就填今天。', '直接结题', { type: 'warning' })
      } catch {
        return
      }
      try {
        const saved = await concludeGroupBOrder(this.editingRow.id)
        this.applyOrder(saved)
        ElMessage.success('已完成')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '结题失败' } })
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.stats-strip {
  grid-template-columns: repeat(4, minmax(148px, 1fr));
}

.header-actions,
.filter-strip {
  display: flex;
  gap: 8px;
  align-items: center;
}

.filter-keyword {
  width: 280px;
}

.list-pagination {
  justify-content: flex-end;
  margin-top: 8px;
}

.field-control {
  width: 100%;
}

.date-stamp-row {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
}

.date-stamp-row .field-control {
  flex: 1;
  width: auto;
}
</style>
