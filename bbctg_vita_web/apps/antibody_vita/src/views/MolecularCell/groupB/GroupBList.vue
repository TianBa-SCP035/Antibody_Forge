<template>
  <div class="group-b-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">B组抗原细胞系质粒构建</h1>
        <p class="page-subtitle">手工新建。格子里直接改。点开始按改造类型开工，点完成写成当天并结题，点结题把结束日期改成当天。结题和已完成之后这一行不能再改。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">共 {{ total }} 条</span>
        <ElButton v-if="canEdit" size="small" type="primary" :loading="creating" @click="createOrder">新建</ElButton>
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
        size="large"
        border
        stripe
        row-key="id"
        class="list-data-table"
        style="width: 100%"
        empty-text="还没有 B组单"
      >
        <ElTableColumn prop="group_b_order_id" label="内部工单号" min-width="148" />
        <ElTableColumn label="项目号" min-width="140">
          <template #default="{ row }">
            <ElInput
              v-if="openCell(row)"
              v-model="row.project_code"
              class="cell-control"
              size="small"
              maxlength="64"
              clearable
              @click.stop
              @blur="saveCell(row, 'project_code')"
              @clear="saveCell(row, 'project_code')"
            />
            <span v-else>{{ row.project_code || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="项目等级" width="120">
          <template #default="{ row }">
            <ElSelect
              v-if="openCell(row)"
              v-model="row.project_level"
              class="cell-control"
              size="small"
              clearable
              placeholder="普通或加急"
              @click.stop
              @change="saveCell(row, 'project_level')"
            >
              <ElOption label="普通" value="普通" />
              <ElOption label="加急" value="加急" />
            </ElSelect>
            <span v-else>{{ row.project_level || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="靶点名称" min-width="140">
          <template #default="{ row }">
            <ElInput
              v-if="openCell(row)"
              v-model="row.target_name"
              class="cell-control"
              size="small"
              maxlength="128"
              clearable
              @click.stop
              @blur="saveCell(row, 'target_name')"
              @clear="saveCell(row, 'target_name')"
            />
            <span v-else>{{ row.target_name || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="下单人" min-width="120">
          <template #default="{ row }">
            <ElInput
              v-if="openCell(row)"
              v-model="row.ordered_by"
              class="cell-control"
              size="small"
              maxlength="64"
              clearable
              @click.stop
              @blur="saveCell(row, 'ordered_by')"
              @clear="saveCell(row, 'ordered_by')"
            />
            <span v-else>{{ row.ordered_by || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="下单日期" width="150">
          <template #default="{ row }">
            <ElDatePicker
              v-if="openCell(row)"
              v-model="row.order_date"
              class="cell-control"
              size="small"
              type="date"
              value-format="YYYY-MM-DD"
              clearable
              @click.stop
              @change="saveCell(row, 'order_date')"
            />
            <span v-else>{{ row.order_date || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="改造类型" min-width="120">
          <template #default="{ row }">
            <ElSelect
              v-if="openCell(row)"
              v-model="row.eng_type"
              class="cell-control"
              size="small"
              clearable
              placeholder="合成或改造"
              @click.stop
              @change="saveCell(row, 'eng_type')"
            >
              <ElOption label="合成" value="合成" />
              <ElOption label="改造" value="改造" />
            </ElSelect>
            <span v-else>{{ row.eng_type || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="具体改造要求" min-width="180">
          <template #default="{ row }">
            <ElInput
              v-if="openDetail(row)"
              v-model="row.eng_requirement"
              class="cell-control"
              size="small"
              type="textarea"
              :autosize="{ minRows: 1, maxRows: 4 }"
              maxlength="1000"
              @click.stop
              @blur="saveCell(row, 'eng_requirement')"
            />
            <span v-else class="remark-text">{{ row.eng_requirement || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="质粒去向" min-width="160">
          <template #default="{ row }">
            <ElInput
              v-if="openDetail(row)"
              v-model="row.plasmid_destination"
              class="cell-control"
              size="small"
              maxlength="255"
              clearable
              @click.stop
              @blur="saveCell(row, 'plasmid_destination')"
              @clear="saveCell(row, 'plasmid_destination')"
            />
            <span v-else>{{ row.plasmid_destination || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="质粒构建需求类型" min-width="160">
          <template #default="{ row }">
            <ElSelect
              v-if="openCell(row)"
              v-model="row.build_need_type"
              class="cell-control"
              size="small"
              clearable
              placeholder="可空"
              @click.stop
              @change="saveCell(row, 'build_need_type')"
            >
              <ElOption label="报告细胞系" value="报告细胞系" />
              <ElOption label="稳转细胞系" value="稳转细胞系" />
              <ElOption label="瞬转细胞系" value="瞬转细胞系" />
            </ElSelect>
            <span v-else>{{ row.build_need_type || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="标签" width="110">
          <template #default="{ row }">
            <ElSelect
              v-if="openCell(row)"
              v-model="row.need_tag"
              class="cell-control"
              size="small"
              clearable
              placeholder="是或否"
              @click.stop
              @change="saveCell(row, 'need_tag')"
            >
              <ElOption label="是" value="是" />
              <ElOption label="否" value="否" />
            </ElSelect>
            <span v-else>{{ row.need_tag || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="状态" min-width="120" align="center" class-name="status-column-cell">
          <template #default="{ row }">
            <WorkbenchStatusEditor
              :value="row.status"
              :type="statusTone(row.status)"
              :editable="false"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="开始时间" width="112">
          <template #default="{ row }">
            <span v-if="canManage && !row.start_date && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampListStart(row)">
              <ElButton class="mol-round-action" round size="small" type="warning" :disabled="isStamping(row, 'start_date')">开始</ElButton>
            </span>
            <span v-else>{{ row.start_date || '-' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="结束时间" width="112">
          <template #default="{ row }">
            <span v-if="canManage && !row.conclude_date && !isTerminalStatus(row.status)" @mousedown.stop @click.stop="stampListFinish(row)">
              <ElButton class="mol-round-action" round size="small" type="success" :disabled="isStamping(row, 'conclude_date')">完成</ElButton>
            </span>
            <span v-else>{{ row.conclude_date || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="入库质粒名称" min-width="160">
          <template #default="{ row }">
            <ElInput
              v-if="openRemark(row)"
              v-model="row.inbound_plasmid_name"
              class="cell-control"
              size="small"
              maxlength="255"
              clearable
              @click.stop
              @blur="saveCell(row, 'inbound_plasmid_name')"
              @clear="saveCell(row, 'inbound_plasmid_name')"
            />
            <span v-else>{{ row.inbound_plasmid_name || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="备注" min-width="180">
          <template #default="{ row }">
            <ElInput
              v-if="openRemark(row)"
              v-model="row.remark"
              class="cell-control"
              size="small"
              type="textarea"
              :autosize="{ minRows: 1, maxRows: 4 }"
              maxlength="1000"
              @click.stop
              @blur="saveCell(row, 'remark')"
            />
            <span v-else class="remark-text">{{ row.remark || '' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="240" fixed="right" align="center">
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
  closeGroupBOrder,
  deleteGroupBOrder,
  fetchGroupBList,
  GROUP_B_EDIT,
  GROUP_B_PAGE,
  saveGroupBOrder,
} from '#/api/molecularGroupB'
import { WorkbenchStatusEditor } from '#/components/workbench'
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

export default {
  name: 'GroupBList',
  components: {
    ElButton,
    ElCard,
    ElDatePicker,
    ElInput,
    ElOption,
    ElPagination,
    GroupBRowActions,
    ElSelect,
    ElTable,
    ElTableColumn,
    WorkbenchStatusEditor,
  },
  data() {
    return {
      loading: false,
      creating: false,
      list: [],
      total: 0,
      stats: {},
      listQuery: { page: 1, limit: 20, keyword: '', status: '' },
      baselines: {},
      stamping: {},
    }
  },
  computed: {
    userInfo() {
      return useUserStore().userInfo || {}
    },
    canEditCells() {
      return hasAccessCode(this.userInfo, GROUP_B_PAGE, GROUP_B_EDIT)
    },
    canEdit() {
      return hasAccessCode(this.userInfo, GROUP_B_EDIT)
    },
    canManage() {
      return canManageModule(this.userInfo, 'molecular.group_b.manage')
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
    async getList() {
      this.loading = true
      try {
        const data = await fetchGroupBList({ ...this.listQuery })
        this.list = (data?.items || []).map((item) => this.normalizeRow(item))
        this.total = data?.total || 0
        this.stats = data?.stats || {}
        this.captureBaselines()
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
    saveCell(row, key) {
      this.$nextTick(() => this.commitCell(row, key))
    },
    async commitCell(row, key) {
      if (!row?.id || this.isTerminalStatus(row.status)) return
      const allowed = key === 'remark' || key === 'inbound_plasmid_name'
        ? this.canEditRemark
        : EDIT_ONLY_KEYS.has(key)
          ? this.canEdit
          : this.canEditCells
      if (!allowed) return
      const value = this.shown(row[key])
      const baseline = this.shown(this.baselines[row.id]?.[key])
      if (value === baseline) return
      try {
        const saved = await saveGroupBOrder({ id: row.id, [key]: value })
        this.patchRow(saved, key, value)
      } catch (error) {
        const current = this.list.find((item) => item.id === row.id) || row
        if (this.shown(current[key]) === value) {
          current[key] = this.baselines[row.id]?.[key] ?? ''
        }
        notifyApiError(error, { messages: { default: '保存失败' } })
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.group-b-page {
  position: relative;
  min-height: 100%;
  padding: var(--list-page-padding);
  background: var(--list-page-bg);
}

.stats-strip {
  grid-template-columns: repeat(3, minmax(160px, 1fr));
}

.list-table-card :deep(.status-column-cell .cell) {
  display: flex;
  align-items: center;
  justify-content: center;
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

.cell-control {
  width: 100%;
}

.remark-text {
  white-space: pre-wrap;
}
</style>
