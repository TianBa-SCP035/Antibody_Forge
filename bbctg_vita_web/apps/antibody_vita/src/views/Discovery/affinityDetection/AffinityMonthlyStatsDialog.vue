<script setup>
import { computed, ref, shallowRef } from 'vue'
import { onClickOutside } from '@vueuse/core'
import { ElButton, ElPopover } from 'element-plus'

import { getAffinityMonthlyStats } from '#/api/discoveryAffinityDetection'

const visible = ref(false)
const anchor = shallowRef(null)
const panel = ref(null)
const loading = ref(false)
const failed = ref(false)
const label = ref('')
const stats = ref(null)
const years = [2025, 2026, 2027, 2028, 2029]
const months = Array.from({ length: 12 }, (_, index) => index + 1)
let query = {}
let requestId = 0

const matrix = computed(() => {
  const counts = new Map(years.map(year => [year, Array(12).fill(0)]))
  const monthTotals = Array(12).fill(0)
  let total = 0
  for (const { year, month, count } of stats.value ?? []) {
    const values = counts.get(year)
    if (!values) continue
    values[month - 1] = count
    monthTotals[month - 1] += count
    total += count
  }
  const rows = Array.from(counts, ([year, values]) => ({
    year, values, total: values.reduce((sum, count) => sum + count, 0),
  }))
  return { rows, monthTotals, total }
})

async function load() {
  const id = ++requestId
  stats.value = null
  failed.value = false
  loading.value = true
  try {
    const data = await getAffinityMonthlyStats(query)
    if (id === requestId && visible.value) stats.value = data.months
  } catch {
    if (id === requestId && visible.value) failed.value = true
  } finally {
    if (id === requestId) loading.value = false
  }
}

function open(statusLabel, filters, card) {
  if (visible.value && anchor.value === card) {
    close()
    return
  }
  anchor.value = card
  label.value = statusLabel
  query = filters
  visible.value = true
  return load()
}

function close(restoreFocus = false) {
  visible.value = false
  if (restoreFocus) anchor.value?.focus({ preventScroll: true })
}

const popoverContent = computed(() => panel.value?.closest('.el-popover'))
onClickOutside(popoverContent, () => close(), { ignore: [anchor] })

defineExpose({ open, close, visible })
</script>

<template>
  <ElPopover
    v-if="anchor"
    :visible="visible"
    :virtual-ref="anchor"
    virtual-triggering
    trigger="click"
    role="dialog"
    placement="bottom"
    :offset="8"
    :persistent="false"
    :title="`${label} · 年月统计`"
    width="min(650px, calc(100vw - 24px))"
    @after-enter="panel?.focus({ preventScroll: true })"
  >
    <div ref="panel" class="stats-panel" tabindex="-1" @keydown.esc.stop="close(true)">
      <p v-if="loading" class="stats-message" role="status">正在加载统计…</p>
      <div v-else-if="failed" class="stats-message" role="alert">
        统计加载失败，<ElButton type="primary" link @click="load">重新加载</ElButton>
      </div>
      <div v-else-if="stats" class="stats-overflow">
        <table class="monthly-table" aria-label="按下单年份和月份统计记录">
          <thead>
            <tr>
              <th scope="col">年份</th>
              <th v-for="month in months" :key="month" scope="col">{{ month }}月</th>
              <th scope="col">合计</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in matrix.rows" :key="row.year">
              <th scope="row">{{ row.year }}年</th>
              <td v-for="(value, month) in row.values" :key="month">{{ value }}</td>
              <td class="year-total">{{ row.total }}</td>
            </tr>
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">合计</th>
              <td v-for="(total, month) in matrix.monthTotals" :key="month">{{ total }}</td>
              <td class="grand-total">{{ matrix.total }}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <p class="stats-note">按下单时间统计，无记录显示为 0。</p>
    </div>
  </ElPopover>
</template>

<style scoped>
.stats-panel:focus {
  outline: none;
}

.stats-note {
  margin: 6px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.stats-message {
  margin: 0;
  padding: 8px 0;
  color: var(--el-text-color-secondary);
}

.stats-overflow {
  overflow-x: auto;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.monthly-table {
  width: 100%;
  min-width: 500px;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
  color: var(--el-text-color-regular);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.monthly-table th,
.monthly-table td {
  box-sizing: border-box;
  height: 26px;
  padding: 0 3px;
  border-right: 1px solid var(--el-border-color-lighter);
  border-bottom: 1px solid var(--el-border-color-lighter);
  text-align: center;
}

.monthly-table th:first-child {
  width: 58px;
}

.monthly-table tr > :last-child {
  width: 50px;
  border-right: 0;
}

.monthly-table th,
.monthly-table tfoot td,
.year-total {
  background: var(--el-fill-color-light);
  font-weight: 600;
}

.monthly-table tfoot > tr > * {
  border-bottom: 0;
}

.monthly-table .grand-total {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
}
</style>
