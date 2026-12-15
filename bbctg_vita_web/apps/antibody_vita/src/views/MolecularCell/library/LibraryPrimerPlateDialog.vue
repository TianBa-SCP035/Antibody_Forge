<template>
  <ElDialog
    v-model="visible"
    title="按孔选引物"
    width="min(980px, 94vw)"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!busyKey"
    :show-close="!busyKey"
    @open="onOpen"
    @close="onClose"
  >
    <p class="plate-lead">
      已勾选 {{ rows.length }} 条，按勾选顺序一行一孔。板名不写入引物格。
      <span v-if="orderText">顺序：{{ orderText }}</span>
    </p>
    <div class="plate-picks">
      <ElSelect v-model="field" :disabled="!!busyKey" placeholder="要填的格子" @change="resetFill">
        <ElOption v-for="slot in slots" :key="slot.field" :label="slot.label" :value="slot.field" />
      </ElSelect>
      <ElSelect v-model="plateId" :disabled="!!busyKey" placeholder="选择引物板" filterable @change="loadPlate">
        <ElOption v-for="plate in plates" :key="plate.id" :label="plate.name" :value="plate.id" />
      </ElSelect>
    </div>
    <p class="plate-lead">
      没名字的孔是灰色，不能点。有名字还没点的是绿色，点中变红色。
      已写入 {{ filled }} / {{ rows.length }}。多出来的点击只变红，不写入。
    </p>
    <PrimerPlateGrid
      v-if="detail"
      mode="pick"
      :wells="detail.wells"
      :picked="picked"
      :busy-key="busyKey"
      @pick="onPick"
    />
    <p v-else-if="!plates.length" class="plate-lead">引物库里还没有板。需要有引物库编辑权限的人先建板。</p>
  </ElDialog>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'

import { ElDialog, ElMessage, ElOption, ElSelect } from 'element-plus'

import { notifyApiError } from '#/api/errors'
import { applyLibraryPrimerPlate } from '#/api/molecularLibrary'
import { fetchPrimerPlate, fetchPrimerPlates } from '#/api/primerCatalog'
import { createLatestRequest } from '#/utils/latestRequest'
import { PRIMER_PLATE_SLOTS } from './libraryColumns'
import PrimerPlateGrid from '../primer/PrimerPlateGrid.vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  rows: { type: Array, default: () => [] },
  buildType: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'applied'])

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value),
})
const slots = computed(() => PRIMER_PLATE_SLOTS[props.buildType] || [])
const orderText = computed(() => {
  const names = props.rows.map((row) => row.library_code || row.library_order_id || row.id)
  if (names.length <= 8) return names.join('、')
  return `${names.slice(0, 8).join('、')} 等 ${names.length} 条`
})

const plates = ref([])
const plateId = ref(null)
const detail = ref(null)
const field = ref('')
const filled = ref(0)
const picked = ref({})
const busyKey = ref('')
const request = createLatestRequest()

function onClose() {
  request.cancel()
  busyKey.value = ''
}
onBeforeUnmount(onClose)

function resetFill() {
  filled.value = 0
  picked.value = {}
  busyKey.value = ''
}

async function onOpen() {
  const isCurrent = request.begin()
  resetFill()
  field.value = slots.value[0]?.field || ''
  plates.value = []
  detail.value = null
  plateId.value = null
  try {
    const data = await fetchPrimerPlates()
    if (!isCurrent()) return
    plates.value = data?.items || []
  } catch (error) {
    if (!isCurrent()) return
    notifyApiError(error, { messages: { default: '加载引物板失败' } })
    return
  }
  if (plates.value.length) {
    plateId.value = plates.value[0].id
    await loadPlate()
  }
}

async function loadPlate() {
  const isCurrent = request.begin()
  picked.value = {}
  detail.value = null
  const id = plateId.value
  if (!id) return
  try {
    const result = await fetchPrimerPlate(id)
    if (isCurrent() && id === plateId.value) detail.value = result
  } catch (error) {
    if (!isCurrent() || id !== plateId.value) return
    notifyApiError(error, { messages: { default: '加载这块板失败' } })
  }
}

function wellKey(well) {
  return `${well.row}-${well.col}`
}

async function onPick(well) {
  if (!well?.primer_name || !field.value) return
  const key = wellKey(well)
  if (picked.value[key] || busyKey.value) return
  if (filled.value >= props.rows.length) {
    picked.value = { ...picked.value, [key]: true }
    ElMessage.info('勾选的行已经填完，这次点击不写入')
    return
  }
  const row = props.rows[filled.value]
  const isCurrent = request.peek()
  busyKey.value = key
  try {
    const result = await applyLibraryPrimerPlate({
      items: [{ id: row.id, field: field.value, primer_name: well.primer_name }],
    })
    if (!isCurrent()) return
    const saved = result?.items?.[0]
    if (!saved) throw new Error('没有写入')
    picked.value = { ...picked.value, [key]: true }
    filled.value += 1
    emit('applied', saved)
  } catch (error) {
    if (!isCurrent()) return
    notifyApiError(error, { messages: { default: '写入引物失败' } })
  } finally {
    if (isCurrent()) busyKey.value = ''
  }
}
</script>

<style scoped>
.plate-lead {
  margin: 0 0 10px;
  overflow-wrap: anywhere;
  color: var(--el-text-color-regular);
  font-size: 13px;
  line-height: 1.5;
}
.plate-picks {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}
.plate-picks .el-select {
  width: min(240px, 100%);
}
</style>
