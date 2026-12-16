<template>
  <ElDialog
    v-model="visible"
    title="引物板"
    width="min(980px, 94vw)"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!busy"
    :show-close="!busy"
    @open="onOpen"
    @close="onClose"
  >
    <div class="plate-tools" :inert="busy">
      <ElButton v-if="canEdit" :loading="uploading" @click="pickUpload">批量上传</ElButton>
      <ElButton :disabled="uploading" @click="downloadTemplate">下载模板</ElButton>
      <p v-if="canEdit" class="plate-hint">第 1 行从第 2 列起填板名，多块板往右加列。第 1 列是 A1 到 H12，空格子会清掉该孔。</p>
      <input
        ref="fileInput"
        class="plate-file"
        type="file"
        accept=".xlsx,.xls"
        @change="onUploadFile"
      />
    </div>
    <div class="plate-layout" :inert="busy">
      <aside class="plate-list">
        <div v-if="canEdit" class="plate-create">
          <ElInput
            v-model="newName"
            maxlength="64"
            placeholder="板名，例如板1"
            :disabled="!canEdit"
            @keyup.enter="createPlate"
          />
          <ElButton type="primary" :disabled="!canEdit || !newName.trim()" :loading="saving" @click="createPlate">
            新建
          </ElButton>
        </div>
        <button
          v-for="plate in plates"
          :key="plate.id"
          type="button"
          class="plate-item"
          :class="{ on: plate.id === currentId }"
          @click="openPlate(plate.id)"
        >
          <span>{{ plate.name }}</span>
          <small>{{ plate.filled }} 孔</small>
        </button>
        <p v-if="!plates.length" class="plate-empty">还没有引物板。规格固定 8 行 12 列。</p>
      </aside>
      <section v-if="detail" class="plate-board">
        <div v-if="canEdit" class="plate-head">
          <ElInput v-model="rename" maxlength="64" :disabled="!canEdit" />
          <ElButton :disabled="!canEdit || !rename.trim()" :loading="saving" @click="renamePlate">改名</ElButton>
          <ElButton :disabled="!canEdit" :loading="saving" @click="removePlate">删除这块板</ElButton>
        </div>
        <p v-if="canEdit" class="plate-hint">点一个孔，指定引物库里已有的引物。空着就是没填。</p>
        <strong v-else>{{ detail.name }}</strong>
        <PrimerPlateGrid mode="edit" :readonly="!canEdit" :wells="detail.wells" @pick="onEditWell" />
      </section>
      <p v-else class="plate-empty plate-board">{{ canEdit ? '选一块板，或左边新建。板名只用来认出是哪块板。' : '选择一块板查看。' }}</p>
    </div>
    <ElDialog
      v-model="wellVisible"
      :title="wellTitle"
      width="min(420px, 94vw)"
      append-to-body
      :close-on-click-modal="false"
      :close-on-press-escape="!savingWell"
      :show-close="!savingWell"
    >
      <ElSelect v-model="wellPrimer" :disabled="savingWell" filterable clearable placeholder="选择引物库里的引物" style="width: 100%">
        <ElOption v-for="item in primerOptions" :key="item.id" :label="item.name" :value="item.name" />
      </ElSelect>
      <template #footer>
        <ElButton :disabled="savingWell" @click="wellVisible = false">取消</ElButton>
        <ElButton type="primary" :disabled="!canEdit" :loading="savingWell" @click="saveWell">保存</ElButton>
      </template>
    </ElDialog>
  </ElDialog>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'

import {
  ElButton,
  ElDialog,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElSelect,
} from 'element-plus'

import { notifyApiError, resolveUserMessage } from '#/api/errors'
import {
  deletePrimerPlate,
  fetchPrimerPlate,
  fetchPrimerPlates,
  importPrimerPlates,
  savePrimerPlate,
  savePrimerPlateWells,
} from '#/api/primerCatalog'
import { downloadGeneratedFile } from '#/utils/file-resource'
import { createLatestRequest } from '#/utils/latestRequest'
import { loadPrimerCatalog } from '../library/primerCatalogOptions'

import PrimerPlateGrid from './PrimerPlateGrid.vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  canEdit: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue'])

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value),
})

const plates = ref([])
const currentId = ref(null)
const detail = ref(null)
const newName = ref('')
const rename = ref('')
const saving = ref(false)
const savingWell = ref(false)
const uploading = ref(false)
const fileInput = ref(null)
const wellVisible = ref(false)
const wellTarget = ref(null)
const wellPrimer = ref('')
const primers = ref([])
const busy = computed(() => saving.value || savingWell.value || uploading.value)
const dialogSession = createLatestRequest()
const plateRequest = createLatestRequest()

const wellTitle = computed(() => {
  const well = wellTarget.value
  return well ? `${well.row}${well.col} 的引物` : '引物'
})
const primerOptions = computed(() => {
  const items = primers.value.slice()
  const current = String(wellPrimer.value || '').trim()
  if (current && !items.some((item) => item.name === current)) {
    items.unshift({ id: `current-${current}`, name: current })
  }
  return items
})

function onClose() {
  dialogSession.cancel()
  plateRequest.cancel()
  saving.value = false
  savingWell.value = false
  uploading.value = false
  wellVisible.value = false
  wellTarget.value = null
  wellPrimer.value = ''
}
onBeforeUnmount(onClose)

function onOpen() {
  plates.value = []
  detail.value = null
  primers.value = []
  return loadPlates()
}

async function loadPlates() {
  const isCurrent = plateRequest.begin()
  let data
  try {
    data = await fetchPrimerPlates()
    if (!isCurrent()) return
    const catalog = await loadPrimerCatalog()
    if (!isCurrent()) return
    primers.value = catalog
  } catch (error) {
    if (!isCurrent()) return
    if (data) plates.value = data.items || []
    notifyApiError(error, { messages: { default: '加载引物板失败' } })
    return
  }
  plates.value = data?.items || []
  if (currentId.value && plates.value.some((plate) => plate.id === currentId.value)) {
    await openPlate(currentId.value)
    return
  }
  currentId.value = null
  detail.value = null
  if (plates.value.length) await openPlate(plates.value[0].id)
}

async function openPlate(id) {
  const isCurrent = plateRequest.begin()
  currentId.value = id
  detail.value = null
  try {
    const result = await fetchPrimerPlate(id)
    if (!isCurrent() || id !== currentId.value) return
    detail.value = result
    rename.value = detail.value?.name || ''
  } catch (error) {
    if (!isCurrent() || id !== currentId.value) return
    detail.value = null
    notifyApiError(error, { messages: { default: '加载这块板失败' } })
  }
}

async function createPlate() {
  if (!props.canEdit) {
    ElMessage.warning('您没有权限编辑引物库')
    return
  }
  const name = newName.value.trim()
  if (!name || busy.value) return
  const isCurrent = dialogSession.peek()
  saving.value = true
  try {
    const saved = await savePrimerPlate({ name })
    if (!isCurrent()) return
    newName.value = ''
    await loadPlates()
    if (isCurrent()) await openPlate(saved.id)
  } catch (error) {
    if (!isCurrent()) return
    notifyApiError(error, { messages: { default: '新建引物板失败' } })
  } finally {
    if (isCurrent()) saving.value = false
  }
}

async function renamePlate() {
  if (!props.canEdit || !detail.value || busy.value) return
  const name = rename.value.trim()
  if (!name || name === detail.value.name) return
  const isCurrent = dialogSession.peek()
  saving.value = true
  try {
    await savePrimerPlate({ id: detail.value.id, name })
    if (isCurrent()) await loadPlates()
  } catch (error) {
    if (!isCurrent()) return
    notifyApiError(error, { messages: { default: '改板名失败' } })
  } finally {
    if (isCurrent()) saving.value = false
  }
}

async function removePlate() {
  if (!props.canEdit || !detail.value || busy.value) return
  const isCurrent = dialogSession.peek()
  const id = detail.value.id
  try {
    await ElMessageBox.confirm(`删除引物板「${detail.value.name}」？孔上的引物名会一起去掉，引物库本身不删。`, '删除引物板', {
      type: 'warning',
      confirmButtonText: '删除',
    })
  } catch {
    return
  }
  if (!isCurrent() || !props.canEdit || detail.value?.id !== id || busy.value) return
  saving.value = true
  try {
    await deletePrimerPlate(id)
    if (!isCurrent()) return
    currentId.value = null
    detail.value = null
    await loadPlates()
  } catch (error) {
    if (!isCurrent()) return
    notifyApiError(error, { messages: { default: '删除引物板失败' } })
  } finally {
    if (isCurrent()) saving.value = false
  }
}

function onEditWell(well) {
  if (!props.canEdit) {
    ElMessage.warning('您没有权限编辑引物库')
    return
  }
  wellTarget.value = well
  wellPrimer.value = well.primer_name || ''
  wellVisible.value = true
}

function pickUpload() {
  if (!props.canEdit || uploading.value) {
    if (!props.canEdit) ElMessage.warning('您没有权限编辑引物库')
    return
  }
  fileInput.value?.click()
}

function cellText(value) {
  if (value == null) return ''
  return String(value).trim()
}

function localError(message) {
  const error = new Error(message)
  error.localSheet = true
  return error
}

async function readPlateSheet(file) {
  const lower = String(file.name || '').toLowerCase()
  if (!lower.endsWith('.xlsx') && !lower.endsWith('.xls')) {
    throw localError('请上传 Excel 文件')
  }
  let matrix = []
  try {
    const XLSX = await import('xlsx')
    const workbook = XLSX.read(await file.arrayBuffer(), { type: 'array' })
    const sheetName = workbook.SheetNames[0]
    if (!sheetName) throw localError('文件里没有表')
    const raw = XLSX.utils.sheet_to_json(workbook.Sheets[sheetName], {
      header: 1,
      defval: '',
      raw: false,
    })
    matrix = Array.isArray(raw) ? raw : []
  } catch (error) {
    if (error && error.localSheet) throw error
    throw localError('文件解析失败')
  }
  const rows = matrix.map((row) => (Array.isArray(row) ? row : []).map((cell) => cellText(cell)))
  if (!rows.length) throw localError('文件里没有内容')
  if (rows.length > 1000) {
    throw localError('孔名行数不对。模板从第 2 行起是 A1 到 H12，共 96 行。')
  }
  return rows
}

function importSummary(result) {
  const parts = []
  if (result.created) parts.push(`新建 ${result.created} 块`)
  if (result.updated) parts.push(`覆盖 ${result.updated} 块`)
  return parts.length ? parts.join('，') : '已按表写入'
}

async function onUploadFile(event) {
  const input = event?.target
  const file = input?.files?.[0]
  if (input) input.value = ''
  if (!file || busy.value) return
  if (!props.canEdit) {
    ElMessage.warning('您没有权限编辑引物库')
    return
  }
  const isCurrent = dialogSession.peek()
  uploading.value = true
  try {
    const rows = await readPlateSheet(file)
    if (!isCurrent()) return
    const result = await importPrimerPlates(rows)
    if (!isCurrent()) return
    const first = result?.items?.[0]
    if (first?.id) currentId.value = first.id
    await loadPlates()
    if (isCurrent()) ElMessage.success(importSummary(result || {}))
  } catch (error) {
    if (!isCurrent()) return
    const message = error?.localSheet
      ? error.message
      : resolveUserMessage(error, { messages: { default: '批量上传失败' } }).message
    await ElMessageBox.alert(message, '批量上传', {
      type: 'warning',
      confirmButtonText: '知道了',
    })
  } finally {
    if (isCurrent()) uploading.value = false
  }
}

async function downloadTemplate() {
  try {
    const XLSX = await import('xlsx')
    const rows = [['', '']]
    for (const row of 'ABCDEFGH') {
      for (let col = 1; col <= 12; col += 1) rows.push([`${row}${col}`, ''])
    }
    const sheet = XLSX.utils.aoa_to_sheet(rows)
    sheet['!cols'] = [{ wch: 8 }, { wch: 18 }]
    const book = XLSX.utils.book_new()
    XLSX.utils.book_append_sheet(book, sheet, '引物板')
    const bytes = XLSX.write(book, { type: 'array', bookType: 'xlsx' })
    await downloadGeneratedFile(new Blob([bytes]), '引物板模板.xlsx')
  } catch (error) {
    notifyApiError(error, { messages: { default: '下载模板失败' } })
  }
}

async function saveWell() {
  if (!props.canEdit || !detail.value || !wellTarget.value || busy.value) return
  const isCurrent = dialogSession.peek()
  savingWell.value = true
  try {
    const result = await savePrimerPlateWells({
      id: detail.value.id,
      wells: [{
        row: wellTarget.value.row,
        col: wellTarget.value.col,
        primer_name: wellPrimer.value || null,
      }],
    })
    if (!isCurrent()) return
    detail.value = result
    wellVisible.value = false
    const listed = plates.value.find((plate) => plate.id === detail.value.id)
    if (listed) {
      listed.filled = detail.value.wells.filter((well) => well.primer_name).length
    }
  } catch (error) {
    if (!isCurrent()) return
    notifyApiError(error, { messages: { default: '保存孔位失败' } })
  } finally {
    if (isCurrent()) savingWell.value = false
  }
}
</script>

<style scoped>
.plate-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.plate-tools .plate-hint {
  flex: 1 1 280px;
  margin: 0;
}
.plate-file {
  display: none;
}
.plate-layout {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 16px;
  min-height: 420px;
}
.plate-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 640px;
  overflow: auto;
}
.plate-create {
  display: flex;
  gap: 8px;
}
.plate-item {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  background: var(--el-fill-color-blank);
  text-align: left;
  cursor: pointer;
}
.plate-item.on {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}
.plate-head {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
}
@media (max-width: 760px) {
  .plate-layout {
    grid-template-columns: minmax(0, 1fr);
    min-height: 0;
  }
  .plate-list {
    max-height: 28vh;
  }
  .plate-head {
    flex-wrap: wrap;
  }
}
.plate-hint,
.plate-empty {
  margin: 0 0 8px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
</style>
