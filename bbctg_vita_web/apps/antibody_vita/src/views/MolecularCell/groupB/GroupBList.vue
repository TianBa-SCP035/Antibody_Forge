<template>
  <div class="workbench-list-page group-b-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <WorkbenchPageHeader
      title="B组抗原细胞系质粒构建"
      :subtitle="canEdit || canManage ? '短文本回车或失焦保存，Esc 取消。长文本在详情中保存。结题和已完成的工单只读。' : '只读，可查询和复制工单内容。'"
      :total="total"
    >
      <ElButton v-if="canEdit" type="primary" :icon="Plus" :loading="creating" @click="createOrder">新建</ElButton>
    </WorkbenchPageHeader>

    <WorkbenchStatusTiles
      :items="statusTiles"
      :stats="stats"
      :active="listQuery.status"
      @select="selectStatus"
    />

    <WorkbenchKeywordFilter
      v-model="listQuery.keyword"
      v-bind="quickFilterBind"
      placeholder="工单号 / 关键词"
      title="搜索内部工单号、项目号、靶点名称、下单人、改造类型、质粒去向"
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
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <div ref="listTableBody" class="list-table-body">
        <ElTable
          v-loading="loading"
          :height="listTableHeight"
          :data="list"
          size="large"
          border
          stripe
          row-key="id"
          class="list-data-table"
          style="width: 100%"
          :empty-text="hasListConditions ? '没有符合条件的 B组单' : '还没有 B组单'"
          :header-cell-class-name="headerCellClassName"
          @header-click="onTableHeaderClick"
        >
        <ElTableColumn column-key="group_b_order_id" prop="group_b_order_id" label="内部工单号" min-width="152" show-overflow-tooltip>
          <template #header>
            <WorkbenchHeaderLabel label="内部工单号" v-bind="headerMenuStates.group_b_order_id" />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="project_code" label="项目号" min-width="140">
          <template #header>
            <WorkbenchHeaderLabel label="项目号" v-bind="headerMenuStates.project_code" />
          </template>
          <template #default="{ row }">
            <OrderListCell
              v-model="row.project_code"
              label="项目号"
              :editable="openCell(row)"
              :maxlength="64"
              @commit="commitCell(row, 'project_code')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="project_level" label="项目等级" width="120">
          <template #header>
            <WorkbenchHeaderLabel label="项目等级" v-bind="headerMenuStates.project_level" />
          </template>
          <template #default="{ row }">
            <OrderListCell
              v-model="row.project_level"
              label="项目等级"
              :editable="openCell(row)"
              :options="['普通', '加急']"
              @commit="commitCell(row, 'project_level')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="target_name" label="靶点名称" min-width="140">
          <template #header>
            <WorkbenchHeaderLabel label="靶点名称" v-bind="headerMenuStates.target_name" />
          </template>
          <template #default="{ row }">
            <OrderListCell
              v-model="row.target_name"
              label="靶点名称"
              :editable="openCell(row)"
              :maxlength="128"
              @commit="commitCell(row, 'target_name')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="ordered_by" label="下单人" min-width="120">
          <template #header>
            <WorkbenchHeaderLabel label="下单人" v-bind="headerMenuStates.ordered_by" />
          </template>
          <template #default="{ row }">
            <OrderListCell
              v-model="row.ordered_by"
              label="下单人"
              :editable="openCell(row)"
              :maxlength="64"
              @commit="commitCell(row, 'ordered_by')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="order_date" label="下单日期" width="150">
          <template #header>
            <WorkbenchHeaderLabel label="下单日期" v-bind="headerMenuStates.order_date" />
          </template>
          <template #default="{ row }">
            <OrderListCell
              v-model="row.order_date"
              label="下单日期"
              :editable="openCell(row)"
              date
              @commit="commitCell(row, 'order_date')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="改造类型" min-width="120">
          <template #default="{ row }">
            <OrderListCell
              v-model="row.eng_type"
              label="改造类型"
              :editable="openCell(row)"
              :options="['合成', '改造']"
              @commit="commitCell(row, 'eng_type')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="具体改造要求" min-width="180">
          <template #default="{ row }">
            <OrderListCell
              v-model="row.eng_requirement"
              label="具体改造要求"
              :editable="openDetail(row)"
              detail
              :detail-context="`内部工单号 ${row.group_b_order_id || '—'}`"
              :detail-session="detailSession"
              :save-detail="(value) => commitCell(row, 'eng_requirement', value)"
              :maxlength="1000"
              @commit="commitCell(row, 'eng_requirement')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="质粒去向" min-width="160">
          <template #default="{ row }">
            <OrderListCell
              v-model="row.plasmid_destination"
              label="质粒去向"
              :editable="openDetail(row)"
              detail="auto"
              :detail-context="`内部工单号 ${row.group_b_order_id || '—'}`"
              :detail-session="detailSession"
              :save-detail="(value) => commitCell(row, 'plasmid_destination', value)"
              :maxlength="255"
              @commit="commitCell(row, 'plasmid_destination')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="质粒构建需求类型" min-width="160">
          <template #default="{ row }">
            <OrderListCell
              v-model="row.build_need_type"
              label="质粒构建需求类型"
              :editable="openCell(row)"
              :options="['报告细胞系', '稳转细胞系', '瞬转细胞系']"
              @commit="commitCell(row, 'build_need_type')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="标签" width="110">
          <template #default="{ row }">
            <OrderListCell
              v-model="row.need_tag"
              label="标签"
              :editable="openCell(row)"
              :options="['是', '否']"
              @commit="commitCell(row, 'need_tag')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="status" label="状态" min-width="120" align="center" class-name="status-column-cell">
          <template #header>
            <WorkbenchHeaderLabel label="状态" v-bind="headerMenuStates.status" />
          </template>
          <template #default="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="start_date" label="开始时间" width="112">
          <template #header>
            <WorkbenchHeaderLabel label="开始时间" v-bind="headerMenuStates.start_date" />
          </template>
          <template #default="{ row }">
            <span v-if="canManage && !row.start_date && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampListStart(row)">
              <ElButton class="list-table-action-btn" plain type="warning" :disabled="isStamping(row, 'start_date')">开始</ElButton>
            </span>
            <span v-else>{{ row.start_date || '-' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="conclude_date" label="结束时间" width="112">
          <template #header>
            <WorkbenchHeaderLabel label="结束时间" v-bind="headerMenuStates.conclude_date" />
          </template>
          <template #default="{ row }">
            <span v-if="canManage && !row.conclude_date && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampListFinish(row)">
              <ElButton class="list-table-action-btn" plain type="success" :disabled="isStamping(row, 'conclude_date')">完成</ElButton>
            </span>
            <span v-else>{{ row.conclude_date || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="入库质粒名称" min-width="160">
          <template #default="{ row }">
            <OrderListCell
              v-model="row.inbound_plasmid_name"
              label="入库质粒名称"
              :editable="openRemark(row)"
              detail="auto"
              :detail-context="`内部工单号 ${row.group_b_order_id || '—'}`"
              :detail-session="detailSession"
              :save-detail="(value) => commitCell(row, 'inbound_plasmid_name', value)"
              :maxlength="255"
              @commit="commitCell(row, 'inbound_plasmid_name')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn column-key="remark" label="备注" min-width="180">
          <template #header>
            <WorkbenchHeaderLabel label="备注" v-bind="headerMenuStates.remark" />
          </template>
          <template #default="{ row }">
            <OrderListCell
              v-model="row.remark"
              label="备注"
              :editable="openRemark(row)"
              detail
              :detail-context="`内部工单号 ${row.group_b_order_id || '—'}`"
              :detail-session="detailSession"
              :save-detail="(value) => commitCell(row, 'remark', value)"
              :maxlength="1000"
              @commit="commitCell(row, 'remark')"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="showActions" label="操作" width="172" fixed="right" align="center" :resizable="false" class-name="action-column-cell">
          <template #default="{ row }">
            <GroupBRowActions
              v-if="!isTerminalStatus(row.status)"
              :row="row"
              :can-edit="canManage"
              @close="handleClose"
              @delete="handleDelete"
            />
          </template>
        </ElTableColumn>
      </ElTable>
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
  </div>
</template>

<script>
import { Plus } from '@element-plus/icons-vue'
import {
  ElButton,
  ElMessage,
  ElMessageBox,
  ElTable,
  ElTableColumn,
} from 'element-plus'
import { useUserStore } from '@vben/stores'

import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchStatusTiles from '#/components/workbench/WorkbenchStatusTiles.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { notifyApiError } from '#/api/errors'
import {
  closeGroupBOrder,
  deleteGroupBOrder,
  fetchGroupBList,
  GROUP_B_EDIT,
  saveGroupBOrder,
} from '#/api/molecularGroupB'
import {
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
  WorkbenchHeaderMenu,
  WorkbenchStatusEditor,
  workbenchHeaderMenuMixin,
} from '#/components/workbench'
import { orderListHeaders } from '../orderListHeaders'
import OrderListCell, { useOrderListDetailSession } from '../OrderListCell.vue'
import GroupBRowActions from './GroupBRowActions.vue'
import { hasAccessCode } from '#/utils/accessCode'
import { canManageModule } from '#/utils/molecularManage'

const CELL_KEYS = [
  'project_code',
  'project_level',
  'target_name',
  'ordered_by',
  'order_date',
  'eng_type',
  'eng_requirement',
  'plasmid_destination',
  'build_need_type',
  'need_tag',
  'inbound_plasmid_name',
  'remark',
]
const TEXT_KEYS = [
  'project_code',
  'project_level',
  'target_name',
  'ordered_by',
  'eng_type',
  'eng_requirement',
  'plasmid_destination',
  'build_need_type',
  'need_tag',
  'inbound_plasmid_name',
  'remark',
]
const EDIT_ONLY_KEYS = new Set(['eng_requirement', 'plasmid_destination'])

const HEADER_COLUMNS = {
  group_b_order_id: { label: '内部工单号', type: 'text', values: 'recent' },
  project_code: { label: '项目号', type: 'text', values: 'recent', top: { query: 'project_code', kind: 'codes', viaHeader: true } },
  project_level: { label: '项目等级', type: 'enum' },
  target_name: { label: '靶点名称', type: 'text', values: 'recent', top: { query: 'target_name', kind: 'contains', viaHeader: true } },
  ordered_by: { label: '下单人', type: 'text', top: { query: 'ordered_by', viaHeader: true } },
  order_date: { label: '下单日期', type: 'date' },
  status: { label: '状态', type: 'enum', top: { query: 'status', topOnly: ['进行中', '已完成'] } },
  start_date: { label: '开始时间', type: 'date' },
  conclude_date: { label: '结束时间', type: 'date' },
  remark: { label: '备注', type: 'text', values: 'recent' },
}

export default {
  name: 'GroupBList',
  listFilterKey: 'groupBList',
  mixins: [listTableLockMixin, listPageMixin, workbenchHeaderMenuMixin, orderListHeaders('group-b', HEADER_COLUMNS, { status: '' })],
  components: {
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
    ElButton,
    OrderListCell,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchStatusTiles,
    WorkbenchTableCard,
    GroupBRowActions,
    ElTable,
    ElTableColumn,
    WorkbenchStatusEditor,
  },
  setup() {
    return { Plus, detailSession: useOrderListDetailSession() }
  },
  data() {
    return {
      loading: false,
      creating: false,
      list: [],
      total: 0,
      stats: {},
      baselines: {},
      stamping: {},
    }
  },
  computed: {
    userInfo() {
      return useUserStore().userInfo || {}
    },
    canEditCells() {
      return this.canEdit
    },
    canEdit() {
      return hasAccessCode(this.userInfo, GROUP_B_EDIT)
    },
    canManage() {
      return canManageModule(this.userInfo, 'molecular.group_b.manage')
    },
    showActions() {
      return this.canManage && this.list.some((row) => !this.isTerminalStatus(row.status))
    },
    canEditRemark() {
      return this.canManage
    },
    statusTiles() {
      return [
        { status: '待开展', hint: '还没开始', tone: 'stat-gray' },
        { status: '进行中', hint: '质粒构建中和质粒合成中', tone: 'stat-blue' },
        { status: '已完成', hint: '结题和旧的已完成', tone: 'stat-green' },
      ]
    },
  },
  created() {
    this.getList()
  },
  methods: {
    shown(value) {
      return value == null || value === '' ? '' : String(value)
    },
    normalizeRow(item) {
      const row = { ...item }
      for (const key of TEXT_KEYS) {
        if (row[key] == null) row[key] = ''
      }
      return row
    },
    captureBaselines() {
      const next = {}
      for (const row of this.list) {
        next[row.id] = Object.fromEntries(CELL_KEYS.map((key) => [key, this.shown(row[key])]))
      }
      this.baselines = next
    },
    getList() {
      return this.loadListPage(
        async (query) => this.detailSession.afterDetail(await fetchGroupBList(query)),
        '加载 B组抗原细胞系质粒构建失败',
      )
    },
    onPageLoaded(data) {
      this.listQuery.page = data?.page || this.listQuery.page
      this.list = this.list.map((item) => this.normalizeRow(item))
      this.stats = data?.stats || {}
      this.captureBaselines()
    },
    headerWriteTop(key, state) {
      // 卡片按组合状态筛选，表头按行上的原值筛选，尤其不能把「已完成」写回卡片。
      if (key === 'status') return false
      return workbenchHeaderMenuMixin.methods.headerWriteTop.call(this, key, state)
    },
    selectStatus(status) {
      this.listQuery.status = this.listQuery.status === status ? '' : status
      this.handleFilter()
    },
    async createOrder() {
      if (!this.canEdit || this.creating) return
      this.creating = true
      try {
        await saveGroupBOrder({})
        ElMessage.success('已新建')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '新建失败' } })
      } finally {
        this.creating = false
      }
    },
    isTerminalStatus(status) {
      return status === '结题' || status === '已完成'
    },
    openCell(row) {
      return this.canEditCells && !this.isTerminalStatus(row && row.status)
    },
    openDetail(row) {
      return this.canEdit && !this.isTerminalStatus(row && row.status)
    },
    openRemark(row) {
      return this.canEditRemark && !this.isTerminalStatus(row && row.status)
    },
    statusTone(status) {
      if (status === '质粒构建中' || status === '质粒合成中') return 'primary'
      if (status === '结题' || status === '已完成') return 'success'
      return 'info'
    },
    isStamping(row, key) {
      return !!this.stamping[`${row?.id}:${key}`]
    },
    async stampListStart(row) {
      if (!this.canManage || !row?.id || row.start_date || this.isTerminalStatus(row.status)) return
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
    async handleClose(row) {
      if (!row?.id) return
      if (row.status === '结题') {
        ElMessage.info('这张单已经结题')
        return
      }
      if (row.status === '已完成') {
        ElMessage.warning('这是旧的已完成，不能改成结题')
        return
      }
      if (!this.canManage) {
        ElMessage.warning('您没有权限结题')
        return
      }
      const token = `${row.id}:close`
      if (this.stamping[token]) return
      try {
        await ElMessageBox.confirm(
          `把 ${row.group_b_order_id} 标成结题？结束日期写成今天，只改这一张。`,
          '结题',
          { type: 'warning', confirmButtonText: '结题' },
        )
      } catch {
        return
      }
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const saved = await closeGroupBOrder(row.id)
        this.patchRow(saved)
        ElMessage.success('已结题，结束日期写成今天')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '结题失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    async handleDelete(row) {
      if (!row?.id) return
      if (!this.canManage) {
        ElMessage.warning('您没有权限删除工单')
        return
      }
      const token = `${row.id}:delete`
      if (this.stamping[token]) return
      try {
        await ElMessageBox.confirm(
          `确认删除 ${row.group_b_order_id}？只删这一张，不能恢复。`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      this.stamping = { ...this.stamping, [token]: true }
      try {
        await deleteGroupBOrder(row.id)
        ElMessage.success('已删除')
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        const next = { ...this.stamping }
        delete next[token]
        this.stamping = next
      }
    },
    async stampListFinish(row) {
      if (!this.canManage || !row?.id || row.conclude_date || this.isTerminalStatus(row.status)) return
      const token = `${row.id}:conclude_date`
      if (this.stamping[token]) return
      this.stamping = { ...this.stamping, [token]: true }
      try {
        const saved = await saveGroupBOrder({ id: row.id, mark_finished: true })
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
    patchRow(saved, savedKey = null, sentValue = undefined) {
      const normalized = this.normalizeRow(saved)
      const current = this.list.find((item) => item.id === normalized.id)
      if (!current) return
      const nextBase = { ...(this.baselines[normalized.id] || {}) }
      for (const linked of ['status', 'start_date', 'conclude_date', 'updated_at']) {
        if (linked in normalized) current[linked] = normalized[linked]
      }
      if (savedKey) {
        if (savedKey in normalized) {
          nextBase[savedKey] = this.shown(normalized[savedKey])
          if (sentValue === undefined || this.shown(current[savedKey]) === this.shown(sentValue)) {
            current[savedKey] = normalized[savedKey]
          }
        }
      } else {
        for (const key of CELL_KEYS) {
          if (!(key in normalized)) continue
          if (this.shown(current[key]) === this.shown(nextBase[key])) {
            current[key] = normalized[key]
            nextBase[key] = this.shown(normalized[key])
          }
        }
      }
      this.baselines = {
        ...this.baselines,
        [normalized.id]: nextBase,
      }
    },
    async commitCell(row, key, detailValue) {
      if (!row?.id || this.isTerminalStatus(row.status)) return false
      const allowed = key === 'remark' || key === 'inbound_plasmid_name'
        ? this.canEditRemark
        : EDIT_ONLY_KEYS.has(key)
          ? this.canEdit
          : this.canEditCells
      if (!allowed) return false
      const currentValue = this.shown(row[key])
      const value = detailValue ?? currentValue
      const baseline = this.shown(this.baselines[row.id]?.[key])
      if (value === baseline) return true
      try {
        const saved = await saveGroupBOrder({ id: row.id, [key]: value })
        this.patchRow(saved, key, currentValue)
        if (detailValue !== undefined) {
          // 列表回包等详情关闭，保存结果先交还给编辑框。
          this.refreshAfterSave(key)
          return true
        }
        return this.refreshAfterSave(key)
      } catch (error) {
        const current = this.list.find((item) => item.id === row.id) || row
        if (detailValue === undefined && this.shown(current[key]) === value) {
          current[key] = this.baselines[row.id]?.[key] ?? ''
        }
        notifyApiError(error, { messages: { default: '保存失败' } })
        return false
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
