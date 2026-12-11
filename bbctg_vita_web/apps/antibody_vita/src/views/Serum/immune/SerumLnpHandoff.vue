<template>
  <div class="lnp-handoff-page">
    <div class="page-header-band">
      <div class="title-group">
        <h1 class="page-title">免疫LNP下单中转</h1>
        <p class="page-subtitle">正在看 {{ weekLabel(weekStart) }}。只列方案里有实际日期的常规 LNP。冲击和临时单不在这页。确认后才出现在每周需求推送。</p>
      </div>
      <div class="header-actions">
        <span class="total-count">{{ total ? `共 ${total} 条` : '这一周没有' }}</span>
      </div>
    </div>

    <div class="filter-strip">
      <ElSelect v-model="weekStart" class="week-pick" placeholder="周" @change="getList">
        <ElOption v-for="item in weeks" :key="item.start" :label="item.label" :value="item.start" />
      </ElSelect>
    </div>

    <ElCard shadow="never" class="list-table-card">
      <ElTable
        v-loading="loading"
        :data="rows"
        size="large"
        border
        stripe
        class="list-data-table"
        empty-text="这一周没有 LNP 免疫"
      >
        <ElTableColumn label="项目号" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">
            <span
              v-if="row.project_id != null && row.project_id !== ''"
              class="list-code-text is-clickable"
              @click="openProject(row)"
            >{{ row.project_code }}</span>
            <span v-else>{{ row.project_code }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="target_name" label="靶点" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="species" label="免疫种属" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="single_amount" label="免疫总量" min-width="100" />
        <ElTableColumn prop="prepared_concentration" label="定容浓度" min-width="130" show-overflow-tooltip />
        <ElTableColumn prop="adjuvant_name" label="佐剂" min-width="100" show-overflow-tooltip />
        <ElTableColumn prop="lnp_prep_volume" label="LNP定容体积" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="owner_name" label="免疫负责人" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="mouse_count" label="免疫只数" width="96" />
        <ElTableColumn prop="cage_position" label="笼位" min-width="120" show-overflow-tooltip />
        <ElTableColumn prop="lipid" label="脂质体" min-width="110" show-overflow-tooltip />
        <ElTableColumn prop="other_component" label="其它添加组分" min-width="130" show-overflow-tooltip />
        <ElTableColumn prop="rna_kind" label="RNA种类" min-width="120" show-overflow-tooltip />
        <ElTableColumn label="操作" width="96" align="center">
          <template #default="{ row }">
            <ElButton
              v-if="row.can_confirm"
              size="small"
              plain
              :loading="confirmingKey === row.source_key"
              @click="confirmRow(row)"
            >
              确认
            </ElButton>
            <span v-else-if="row.confirmed" class="done-text">已确认</span>
          </template>
        </ElTableColumn>
      </ElTable>
    </ElCard>
  </div>
</template>

<script>
import {
  ElButton,
  ElCard,
  ElMessage,
  ElOption,
  ElSelect,
  ElTable,
  ElTableColumn,
} from 'element-plus'

import { notifyApiError } from '#/api/errors'
import { confirmSerumLnpHandoff, fetchSerumLnpHandoff } from '#/api/serumLnpHandoff'

function isoDate(day) {
  const month = String(day.getMonth() + 1).padStart(2, '0')
  const date = String(day.getDate()).padStart(2, '0')
  return `${day.getFullYear()}-${month}-${date}`
}

function mondayOf(day) {
  const date = new Date(day.getFullYear(), day.getMonth(), day.getDate())
  const dow = date.getDay()
  const delta = dow === 0 ? -6 : 1 - dow
  date.setDate(date.getDate() + delta)
  return date
}

function weekLabel(iso) {
  if (!iso) return ''
  const [year, month, day] = String(iso).slice(0, 10).split('-').map(Number)
  if (!year || !month || !day) return String(iso)
  const start = new Date(year, month - 1, day)
  const end = new Date(year, month - 1, day + 6)
  return `${start.getMonth() + 1}.${start.getDate()}-${end.getMonth() + 1}.${end.getDate()}`
}

function buildWeeks() {
  const current = mondayOf(new Date())
  const start = new Date(current)
  start.setDate(start.getDate() - 16 * 7)
  const weeks = []
  for (let index = 0; index < 24; index += 1) {
    const cursor = new Date(start)
    cursor.setDate(start.getDate() + index * 7)
    const iso = isoDate(cursor)
    weeks.push({ start: iso, label: weekLabel(iso) })
  }
  return weeks
}

export default {
  name: 'SerumLnpHandoff',
  components: {
    ElButton,
    ElCard,
    ElOption,
    ElSelect,
    ElTable,
    ElTableColumn,
  },
  data() {
    const current = isoDate(mondayOf(new Date()))
    return {
      weekStart: current,
      weeks: buildWeeks(),
      rows: [],
      total: 0,
      loading: false,
      confirmingKey: '',
    }
  },
  created() {
    this.getList()
  },
  methods: {
    weekLabel,
    async getList() {
      this.loading = true
      try {
        const data = await fetchSerumLnpHandoff({ week_start: this.weekStart })
        this.rows = data?.items || []
        this.total = data?.total || 0
        if (data?.week_start) this.weekStart = data.week_start
      } catch (error) {
        notifyApiError(error, { messages: { default: '列表加载失败' } })
      } finally {
        this.loading = false
      }
    },
    openProject(row) {
      if (row?.project_id == null || row.project_id === '') return
      this.$router.push({ path: '/serum/detail', query: { id: row.project_id } })
    },
    async confirmRow(row) {
      if (!row?.can_confirm || !row.source_key) return
      this.confirmingKey = row.source_key
      try {
        await confirmSerumLnpHandoff({
          source_key: row.source_key,
          week_start: this.weekStart,
        })
        ElMessage.success('已确认')
        await this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '确认失败' } })
      } finally {
        this.confirmingKey = ''
      }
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

.week-pick {
  width: 148px;
}

.done-text {
  color: var(--el-text-color-secondary);
}
</style>
