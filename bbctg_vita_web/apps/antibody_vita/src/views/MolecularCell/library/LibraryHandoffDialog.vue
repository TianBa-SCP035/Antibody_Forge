<template>
  <el-dialog
    :model-value="modelValue"
    title="交接至文库构建"
    :width="showPlasmaGroups ? 'min(960px, 94vw)' : 'min(720px, 94vw)'"
    append-to-body
    draggable
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @close="close"
  >
    <div v-loading="loading" class="handoff-body" :inert="loading || saving">
      <div class="handoff-meta">
        <div class="meta-title">
          <strong>{{ preview.project_code || '未填项目编号' }}</strong>
          <span>{{ preview.target_name || '未填靶点' }}</span>
        </div>
        <div class="meta-line">
          <span v-for="item in metaItems" :key="item.label">
            {{ item.label }}
            <b :class="{ empty: !item.value }">{{ item.value || '未填' }}</b>
          </span>
        </div>
      </div>
      <p v-if="!loading && !methodNames.length" class="muted method-hint">未标筛选方式，下面四行仍可直接选</p>
      <p v-else-if="!loading" class="muted method-hint">只交接已标的筛选方式，其余路线不能选</p>

      <div v-if="existing.length" class="handoff-existing">
        <span class="existing-label">已有</span>
        <button
          v-for="item in existing"
          :key="item.id"
          type="button"
          class="existing-link"
          :disabled="!canOpenRecord(item)"
          @click="openExisting(item)"
        >
          {{ item.library_code || item.library_order_id }}
          {{ existingLabel(item) }}
          <em>{{ sourceLabel(item.sample_source) }}</em>
          <span>{{ item.status }}</span>
        </button>
      </div>

      <div class="handoff-rows">
        <section
          v-for="row in rows"
          :key="row.method"
          class="handoff-row"
        >
          <div class="row-name" :class="`tone-${row.tone}`">{{ row.method }}</div>
          <div class="row-picks">
            <button
              v-for="pick in row.picks"
              :key="pick.id"
              type="button"
              class="handoff-chip"
              :class="[`tone-${row.tone}`, { on: selectedIds.includes(pick.id) && pickOpen(row, pick) }]"
              :disabled="!pickOpen(row, pick)"
              :title="pickTitle(row, pick)"
              @click="toggle(row, pick)"
            >
              {{ pickLabel(pick) }}
              <em v-if="alreadyHas(pick)">已有</em>
            </button>
          </div>
        </section>
      </div>

      <div v-if="showCellGroups" class="cell-groups">
        <div class="cell-groups-head">
          <span class="cell-groups-title">
            按组分行下单
            <em>已选 {{ checkedCellGroups.length }} / {{ cellGroups.length }} 组</em>
          </span>
          <div class="cell-groups-actions">
            <button type="button" class="link-btn" @click="setAllCellGroups(true)">全选</button>
            <button type="button" class="link-btn" @click="setAllCellGroups(false)">全不选</button>
          </div>
        </div>
        <div class="cell-groups-list">
          <div v-for="group in cellGroups" :key="group.key" class="cell-group-row">
            <el-checkbox v-model="group.checked" />
            <el-input
              v-model="group.text"
              size="small"
              maxlength="255"
              placeholder="该组阳性细胞数"
              :disabled="!group.checked"
            />
          </div>
        </div>
      </div>

      <div v-if="showPlasmaGroups" class="cell-groups plasma-groups">
        <div class="cell-groups-head">
          <span class="cell-groups-title">
            冻存信息
            <em>已选 {{ checkedPlasmaGroups.length }} / {{ plasmaGroups.length }} 组</em>
          </span>
          <div class="cell-groups-actions">
            <button type="button" class="link-btn" @click="setAllPlasmaGroups(true)">全选</button>
            <button type="button" class="link-btn" @click="setAllPlasmaGroups(false)">全不选</button>
          </div>
        </div>
        <el-table :data="plasmaGroups" size="small" max-height="240" empty-text="没有浆细胞冻存记录" class="plasma-table">
          <el-table-column width="42" align="center">
            <template #default="{ row }">
              <el-checkbox v-model="row.checked" />
            </template>
          </el-table-column>
          <el-table-column prop="frozen_on" label="冻存日期" width="108" />
          <el-table-column prop="cell_kind" label="细胞类型" width="88" />
          <el-table-column prop="remark" label="备注" min-width="140" show-overflow-tooltip />
          <el-table-column prop="tube_count" label="管数" width="64" align="center" />
          <el-table-column prop="cell_count" label="细胞量" width="90" />
          <el-table-column prop="box_location" label="位置" min-width="100" show-overflow-tooltip />
        </el-table>
      </div>

      <div v-if="showWholeCellGroups" class="cell-groups plasma-groups">
        <div class="cell-groups-head">
          <span class="cell-groups-title">
            按冻存组别交接全细胞
            <em>已选 {{ checkedWholeCellGroups.length }} / {{ wholeCellGroups.length }} 组</em>
          </span>
          <div class="cell-groups-actions">
            <button type="button" class="link-btn" @click="setAllWholeCellGroups(true)">全选</button>
            <button type="button" class="link-btn" @click="setAllWholeCellGroups(false)">全不选</button>
          </div>
        </div>
        <div class="cell-groups-list">
          <div v-for="group in wholeCellGroups" :key="group.id" class="cell-group-row">
            <el-checkbox v-model="group.checked" />
            <span class="plasma-group-label">{{ group.label }}</span>
            <span class="muted">
              {{ group.cell_count || '未填细胞量' }}
              <template v-if="group.tube_count">，{{ group.tube_count }} 管</template>
              <template v-if="group.box_location">，{{ group.box_location }}</template>
            </span>
          </div>
        </div>
      </div>

      <p v-if="needsInstrumentDate && !preview.instrument_on" class="gate-hint">
        孔板、打管、浆细胞直测、全细胞直测和噬菌体展示需要先在发现台填写剖鼠日期，交接后写入上机日期。
      </p>
    </div>
    <template #footer>
      <el-button :disabled="saving" @click="close">取消</el-button>
      <el-button type="primary" :disabled="!canSubmit" :loading="saving" @click="confirm">
        创建并继续
      </el-button>
    </template>
  </el-dialog>
</template>

<script>
import { ElButton, ElCheckbox, ElDialog, ElInput, ElMessage, ElTable, ElTableColumn } from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import {
  fetchLibraryOrdersByDiscovery,
  handoffLibraryOrders,
  LIBRARY_CREATED_KEY,
  LIBRARY_PAGE,
} from '#/api/molecularLibrary'
import { hasAccessCode } from '#/utils/accessCode'

import { handoffPickOpen } from './handoffPick'
import {
  buildTypeLabel,
  handoffRowsInScope,
  pickNeedsInstrumentDate,
  sampleSourceLabel,
} from './libraryColumns'

// 只给发现台实验员看的叫法；文库构建页仍用工艺原名。
const HANDOFF_LABELS = {
  'dapu-tube': '打管加 Barcode',
  'dapu-tube-barcode': '打管',
}
const DAPU_TUBE_PICK_IDS = ['dapu-tube', 'dapu-tube-barcode']
const PLASMA_TABLE_PICK_IDS = ['plasma-nano', 'plasma-lite', 'plasma-direct']
const WHOLE_CELL_GROUP_PICK_IDS = ['phage-display', 'whole-cell-direct']

export default {
  name: 'LibraryHandoffDialog',
  components: {
    ElButton,
    ElCheckbox,
    ElDialog,
    ElInput,
    ElTable,
    ElTableColumn,
  },
  props: {
    modelValue: { type: Boolean, default: false },
    discoveryRow: { type: Object, default: null },
  },
  emits: ['update:modelValue', 'created'],
  data() {
    return {
      loading: false,
      saving: false,
      preview: {},
      existing: [],
      buildTypeEditScope: [],
      loadedDiscoveryId: null,
      selectedIds: [],
      cellGroups: [],
      plasmaGroups: [],
      wholeCellGroups: [],
      loadRequestId: 0,
    }
  },
  computed: {
    activeDiscoveryId() {
      return this.modelValue ? this.discoveryRow?.id : null
    },
    canOpenLibrary() {
      return hasAccessCode(useUserStore().userInfo, LIBRARY_PAGE)
    },
    methodNames() {
      return String(this.preview.screening_methods || '')
        .split(/[,，]/)
        .map((item) => item.trim())
        .filter(Boolean)
    },
    metaItems() {
      return [
        { label: '课题类型', value: this.preview.study_type },
        { label: '小鼠品系', value: this.preview.mouse_strain },
        { label: '优先级', value: this.preview.priority },
        { label: '上机日期', value: this.preview.instrument_on },
        { label: '阳性细胞', value: this.preview.positive_cell_count },
      ]
    },
    rows() {
      return handoffRowsInScope(this.buildTypeEditScope)
    },
    picks() {
      return this.rows.flatMap((row) => row.picks)
    },
    selectedPicks() {
      return this.picks.filter((item) => this.selectedIds.includes(item.id) && this.pickOpen(this.rowOf(item), item))
    },
    needsInstrumentDate() {
      return this.selectedPicks.some((item) => pickNeedsInstrumentDate(item))
    },
    hasDapuTubeSelected() {
      return this.selectedIds.some((id) => DAPU_TUBE_PICK_IDS.includes(id))
    },
    hasPlasmaSelected() {
      return this.selectedIds.some((id) => PLASMA_TABLE_PICK_IDS.includes(id))
    },
    hasWholeCellGroupSelected() {
      return this.selectedIds.some((id) => WHOLE_CELL_GROUP_PICK_IDS.includes(id))
    },
    showCellGroups() {
      return this.cellGroups.length >= 1 && this.hasDapuTubeSelected
    },
    showPlasmaGroups() {
      return this.plasmaGroups.length >= 1 && this.hasPlasmaSelected
    },
    showWholeCellGroups() {
      return this.wholeCellGroups.length >= 1 && this.hasWholeCellGroupSelected
    },
    checkedCellGroups() {
      return this.cellGroups.filter((item) => item.checked)
    },
    checkedPlasmaGroups() {
      return this.plasmaGroups.filter((item) => item.checked)
    },
    checkedWholeCellGroups() {
      return this.wholeCellGroups.filter((item) => item.checked)
    },
    canSubmit() {
      return (
        !this.saving
        && !this.loading
        && Boolean(this.activeDiscoveryId)
        && this.loadedDiscoveryId === this.activeDiscoveryId
        && this.selectedPicks.length > 0
        && !(this.needsInstrumentDate && !this.preview.instrument_on)
        && (!this.showCellGroups || this.checkedCellGroups.length > 0)
        && (!this.showPlasmaGroups || this.checkedPlasmaGroups.length > 0)
        && (!this.showWholeCellGroups || this.checkedWholeCellGroups.length > 0)
      )
    },
  },
  watch: {
    activeDiscoveryId: {
      immediate: true,
      handler() {
        this.load()
      },
    },
  },
  beforeUnmount() {
    this.loadRequestId += 1
  },
  methods: {
    sourceLabel: sampleSourceLabel,
    pickLabel(pick) {
      return HANDOFF_LABELS[pick.id] || pick.label
    },
    existingLabel(item) {
      const pick = this.pickFor(item.build_type, item.sample_source)
      return (pick && HANDOFF_LABELS[pick.id]) || buildTypeLabel(item.build_type)
    },
    alreadyHas(pick) {
      return this.existing.some((item) => {
        if (item.status === '已取消' || item.build_type !== pick.buildType) return false
        if (pick.id === 'phage-ngs') return true
        if (item.sample_source !== pick.source) return false
        return !pick.sampleType || item.sample_type === pick.sampleType
      })
    },
    rowOf(pick) {
      return this.rows.find((entry) => entry.picks.includes(pick)) || null
    },
    pickOpen(row, pick) {
      return handoffPickOpen(this.methodNames, row?.method, pick?.id)
    },
    pickTitle(row, pick) {
      if (this.pickOpen(row, pick)) return pick.hint || ''
      if (pick.id === 'both-plate' && this.methodNames.includes(row.method)) {
        return '需要同时标达普和 Beacon'
      }
      return '这条安排未标该筛选方式'
    },
    toggle(row, pick) {
      if (!this.pickOpen(row, pick)) return
      if (this.selectedIds.includes(pick.id)) {
        this.selectedIds = this.selectedIds.filter((item) => item !== pick.id)
        return
      }
      let next = [...this.selectedIds]
      if (pick.id === 'both-plate') {
        next = next.filter((item) => item !== 'dapu-plate' && item !== 'beacon-plate')
      } else if (pick.id === 'dapu-plate' || pick.id === 'beacon-plate') {
        next = next.filter((item) => item !== 'both-plate')
      }
      next.push(pick.id)
      this.selectedIds = next
    },
    close() {
      if (this.saving) return
      this.loadedDiscoveryId = null
      this.$emit('update:modelValue', false)
    },
    async load() {
      const requestId = ++this.loadRequestId
      const id = this.activeDiscoveryId
      this.saving = false
      this.loadedDiscoveryId = null
      this.buildTypeEditScope = []
      this.selectedIds = []
      this.cellGroups = []
      this.plasmaGroups = []
      this.wholeCellGroups = []
      this.preview = {}
      this.existing = []
      this.loading = false
      if (!id) return
      this.loading = true
      try {
        const data = await fetchLibraryOrdersByDiscovery({ discovery_workbench_id: id })
        if (requestId !== this.loadRequestId || id !== this.activeDiscoveryId) return
        const edit = data?.build_type_edit_scope
        if (edit !== null && !Array.isArray(edit)) throw new Error('缺少编辑范围')
        this.preview = data?.discovery || {}
        this.existing = data?.items || []
        this.buildTypeEditScope = edit
        this.plasmaGroups = (data?.plasma_cell_groups || []).map((item) => ({
          ...item,
          checked: true,
        }))
        this.wholeCellGroups = (data?.whole_cell_groups || []).map((item) => ({
          ...item,
          checked: true,
        }))
        const suggestions = data?.suggested_items || []
        const ids = []
        suggestions.forEach((item) => {
          const pick = this.pickFor(item.build_type, item.sample_source)
          if (!pick || ids.includes(pick.id) || !this.pickOpen(this.rowOf(pick), pick)) return
          ids.push(pick.id)
        })
        this.selectedIds = ids
        const lines = String(this.preview.positive_cell_count || '')
          .split(/\r?\n/)
          .map((line) => line.trim())
          .filter(Boolean)
        this.cellGroups = lines.map((text, index) => ({
          key: index + 1,
          checked: true,
          text,
        }))
        this.loadedDiscoveryId = id
      } catch (error) {
        if (requestId !== this.loadRequestId || id !== this.activeDiscoveryId) return
        notifyApiError(error, { messages: { default: '加载交接信息失败' } })
        this.close()
      } finally {
        if (requestId === this.loadRequestId) this.loading = false
      }
    },
    pickFor(buildType, source) {
      return this.picks.find((item) => item.buildType === buildType && item.source === source)
    },
    canOpenRecord(row) {
      return Boolean(row?.id && this.canOpenLibrary && this.$router.hasRoute('LibraryConstructionList'))
    },
    openExisting(row) {
      if (this.loading || this.saving || !this.canOpenRecord(row)) return
      this.close()
      this.$router.push({
        path: '/molecular-cell/library-construction',
        query: { created: row.id },
      })
    },
    setAllCellGroups(checked) {
      this.cellGroups.forEach((item) => {
        item.checked = checked
      })
    },
    setAllPlasmaGroups(checked) {
      this.plasmaGroups.forEach((item) => {
        item.checked = checked
      })
    },
    setAllWholeCellGroups(checked) {
      this.wholeCellGroups.forEach((item) => {
        item.checked = checked
      })
    },
    async confirm() {
      if (!this.canSubmit) return
      const requestId = this.loadRequestId
      const id = this.loadedDiscoveryId
      this.saving = true
      try {
        const items = []
        this.selectedPicks.forEach((pick) => {
          if (!this.pickOpen(this.rowOf(pick), pick)) return
          const base = {
            build_type: pick.buildType,
            sample_source: pick.source,
            ...(pick.sampleType ? { sample_type: pick.sampleType } : {}),
          }
          if (this.showCellGroups && DAPU_TUBE_PICK_IDS.includes(pick.id)) {
            this.checkedCellGroups.forEach((group) => {
              items.push({
                ...base,
                positive_cell_count: group.text.trim(),
              })
            })
          } else if (this.plasmaGroups.length > 0 && PLASMA_TABLE_PICK_IDS.includes(pick.id)) {
            const groups = this.showPlasmaGroups ? this.checkedPlasmaGroups : this.plasmaGroups
            groups.forEach((group) => {
              const payload = {
                ...base,
                plasma_cell_group_id: group.id,
              }
              // 浆细胞量只进浆细胞 NGS。直测仍用发现台阳性细胞数，不拿冻存细胞量覆盖。
              if (pick.id !== 'plasma-direct') {
                payload.positive_cell_count = group.cell_count || undefined
              }
              items.push(payload)
            })
          } else if (this.wholeCellGroups.length > 0 && WHOLE_CELL_GROUP_PICK_IDS.includes(pick.id)) {
            const groups = this.showWholeCellGroups ? this.checkedWholeCellGroups : this.wholeCellGroups
            groups.forEach((group) => {
              items.push({
                ...base,
                whole_cell_group_id: group.id,
              })
            })
          } else {
            items.push(base)
          }
        })
        if (!items.length) return
        const result = await handoffLibraryOrders({
          discovery_workbench_id: id,
          items,
        })
        if (requestId !== this.loadRequestId || id !== this.activeDiscoveryId) return
        const created = result?.items || []
        const phageCount = result?.phage_created_count
        ElMessage.success(`已创建 ${created.length} 条建库工单${phageCount ? `，新增 ${phageCount} 条噬菌体记录` : ''}`)
        this.$emit('created', created)
        this.saving = false
        this.close()
        if (this.canOpenRecord(created[0])) {
          sessionStorage.setItem(LIBRARY_CREATED_KEY, JSON.stringify(created[0]))
          this.$router.push({
            path: '/molecular-cell/library-construction',
            query: { created: created[0].id },
          })
        }
      } catch (error) {
        if (requestId !== this.loadRequestId || id !== this.activeDiscoveryId) return
        notifyApiError(error, { messages: { default: '交接失败' } })
      } finally {
        if (requestId === this.loadRequestId) this.saving = false
      }
    },
  },
}
</script>

<style scoped>
.handoff-body {
  min-height: min(280px, 50vh);
  max-height: 60vh;
  overflow: auto;
  overflow-wrap: anywhere;
}

.handoff-meta {
  padding: 12px 14px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-fill-color-light);
}

.meta-title {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px 12px;
}

.meta-title strong {
  color: var(--el-text-color-primary);
  font-size: 16px;
  font-weight: 600;
}

.meta-title span {
  color: var(--el-text-color-regular);
  font-size: 14px;
}

.meta-line {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 18px;
  margin-top: 8px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.6;
}

.meta-line > span {
  display: flex;
  align-items: baseline;
  white-space: nowrap;
}

.meta-line b {
  margin-left: 4px;
  color: var(--el-text-color-primary);
  font-weight: 500;
  white-space: pre-line;
}

.meta-line b.empty {
  color: var(--el-text-color-placeholder);
  font-weight: 400;
}

.method-hint {
  margin: 8px 0 0;
}

.muted {
  color: var(--el-text-color-placeholder);
  font-size: 12px;
}

.handoff-existing {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
}

.existing-label {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.existing-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 8px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 4px;
  background: var(--el-fill-color-blank);
  color: var(--el-text-color-regular);
  font-size: 12px;
  cursor: pointer;
}

.existing-link em,
.handoff-chip em {
  color: var(--el-text-color-secondary);
  font-style: normal;
}

.handoff-rows {
  margin-top: 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.handoff-row {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
  min-height: 52px;
  padding: 8px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.row-name {
  padding-top: 5px;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}

.row-name.tone-primary { color: var(--el-color-primary); }
.row-name.tone-success { color: var(--el-color-success); }
.row-name.tone-warning { color: var(--el-color-warning); }
.row-name.tone-purple { color: #7c5cf0; }

.row-picks {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding-top: 1px;
}

.handoff-chip {
  height: 30px;
  padding: 0 12px;
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
  background: var(--el-fill-color-blank);
  color: var(--el-text-color-regular);
  font-size: 13px;
  cursor: pointer;
}

.handoff-chip.on.tone-primary {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
}

.handoff-chip.on.tone-success {
  border-color: var(--el-color-success);
  background: var(--el-color-success-light-9);
  color: var(--el-color-success);
}

.handoff-chip.on.tone-warning {
  border-color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
  color: var(--el-color-warning);
}

.handoff-chip.on.tone-purple {
  border-color: #7c5cf0;
  background: color-mix(in srgb, var(--el-bg-color) 90%, #7c5cf0);
  color: #7c5cf0;
}

.existing-link:disabled,
.handoff-chip:disabled,
.handoff-chip.on.tone-primary:disabled,
.handoff-chip.on.tone-success:disabled,
.handoff-chip.on.tone-warning:disabled,
.handoff-chip.on.tone-purple:disabled {
  border-color: var(--el-border-color-lighter);
  background: var(--el-fill-color-light);
  color: var(--el-text-color-placeholder);
  cursor: not-allowed;
}

.handoff-chip em {
  margin-left: 6px;
  font-size: 12px;
}

.cell-groups {
  margin-top: 14px;
  padding: 10px 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-fill-color-light);
}

.cell-groups-head {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.cell-groups-title {
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 500;
}

.cell-groups-title em {
  margin-left: 6px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  font-style: normal;
  font-weight: 400;
}

.cell-groups-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.link-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  font-size: 12px;
  cursor: pointer;
}

.link-btn:hover {
  opacity: 0.8;
}

.plasma-table {
  width: 100%;
  background: var(--el-bg-color);
}

.cell-groups-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cell-group-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

@media (max-width: 560px) {
  .cell-group-row {
    flex-wrap: wrap;
  }
  .cell-group-row .el-input {
    flex: 1;
    min-width: 0;
  }
  .meta-line > span {
    min-width: 0;
    white-space: normal;
  }
}

.gate-hint {
  margin: 12px 0 0;
  color: var(--el-color-warning);
  font-size: 12px;
}
</style>
