<template>
  <ElDialog v-model="visible" title="引物板" width="980px" append-to-body @open="loadPlates">
    <div class="plate-layout">
      <aside class="plate-list">
        <div class="plate-create">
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
        <div class="plate-head">
          <ElInput v-model="rename" maxlength="64" :disabled="!canEdit" />
          <ElButton :disabled="!canEdit || !rename.trim()" :loading="saving" @click="renamePlate">改名</ElButton>
          <ElButton :disabled="!canEdit" :loading="saving" @click="removePlate">删除这块板</ElButton>
        </div>
        <p class="plate-hint">点一个孔，指定引物库里已有的引物。空着就是没填。</p>
        <PrimerPlateGrid mode="edit" :wells="detail.wells" @pick="onEditWell" />
      </section>
      <p v-else class="plate-empty plate-board">选一块板，或左边新建。板名只用来认出是哪块板。</p>
    </div>
    <ElDialog v-model="wellVisible" :title="wellTitle" width="420px" append-to-body>
      <ElSelect v-model="wellPrimer" filterable clearable placeholder="选择引物库里的引物" style="width: 100%">
        <ElOption v-for="item in primerOptions" :key="item.id" :label="item.name" :value="item.name" />
      </ElSelect>
      <template #footer>
        <ElButton @click="wellVisible = false">取消</ElButton>
        <ElButton type="primary" :disabled="!canEdit" :loading="savingWell" @click="saveWell">保存</ElButton>
      </template>
    </ElDialog>
  </ElDialog>
</template>

<script setup>
import { computed, ref } from 'vue'

import {
  ElButton,
  ElDialog,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElSelect,
} from 'element-plus'

import { notifyApiError } from '#/api/errors'
import {
  deletePrimerPlate,
  fetchPrimerPlate,
  fetchPrimerPlates,
  savePrimerPlate,
  savePrimerPlateWells,
} from '#/api/primerCatalog'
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
const wellVisible = ref(false)
const wellTarget = ref(null)
const wellPrimer = ref('')
const primers = ref([])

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

async function loadPlates() {
  try {
    const data = await fetchPrimerPlates()
    plates.value = data?.items || []
    if (!primers.value.length) primers.value = await loadPrimerCatalog()
  } catch (error) {
    notifyApiError(error, { messages: { default: '加载引物板失败' } })
    return
  }
  if (currentId.value && plates.value.some((plate) => plate.id === currentId.value)) {
    await openPlate(currentId.value)
    return
  }
  currentId.value = null
  detail.value = null
  if (plates.value.length) await openPlate(plates.value[0].id)
}

async function openPlate(id) {
  currentId.value = id
  try {
    detail.value = await fetchPrimerPlate(id)
    rename.value = detail.value?.name || ''
  } catch (error) {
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
  if (!name) return
  saving.value = true
  try {
    const saved = await savePrimerPlate({ name })
    newName.value = ''
    await loadPlates()
    await openPlate(saved.id)
  } catch (error) {
    notifyApiError(error, { messages: { default: '新建引物板失败' } })
  } finally {
    saving.value = false
  }
}

async function renamePlate() {
  if (!props.canEdit || !detail.value) return
  const name = rename.value.trim()
  if (!name || name === detail.value.name) return
  saving.value = true
  try {
    await savePrimerPlate({ id: detail.value.id, name })
    await loadPlates()
  } catch (error) {
    notifyApiError(error, { messages: { default: '改板名失败' } })
  } finally {
    saving.value = false
  }
}

async function removePlate() {
  if (!props.canEdit || !detail.value) return
  try {
    await ElMessageBox.confirm(`删除引物板「${detail.value.name}」？孔上的引物名会一起去掉，引物库本身不删。`, '删除引物板', {
      type: 'warning',
      confirmButtonText: '删除',
    })
  } catch {
    return
  }
  saving.value = true
  try {
    await deletePrimerPlate(detail.value.id)
    currentId.value = null
    detail.value = null
    await loadPlates()
  } catch (error) {
    notifyApiError(error, { messages: { default: '删除引物板失败' } })
  } finally {
    saving.value = false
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

async function saveWell() {
  if (!props.canEdit || !detail.value || !wellTarget.value) return
  savingWell.value = true
  try {
    detail.value = await savePrimerPlateWells({
      id: detail.value.id,
      wells: [{
        row: wellTarget.value.row,
        col: wellTarget.value.col,
        primer_name: wellPrimer.value || null,
      }],
    })
    wellVisible.value = false
    const listed = plates.value.find((plate) => plate.id === detail.value.id)
    if (listed) {
      listed.filled = detail.value.wells.filter((well) => well.primer_name).length
    }
  } catch (error) {
    notifyApiError(error, { messages: { default: '保存孔位失败' } })
  } finally {
    savingWell.value = false
  }
}
</script>

<style scoped>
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
.plate-hint,
.plate-empty {
  margin: 0 0 8px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
</style>
