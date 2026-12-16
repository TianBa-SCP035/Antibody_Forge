<template>
  <div class="primer-plate-grid" :class="{ 'is-pick': mode === 'pick' }">
    <div class="plate-corner" />
    <div v-for="col in columns" :key="`h-${col}`" class="plate-col-no">{{ col }}</div>
    <template v-for="row in rowLabels" :key="row">
      <div class="plate-row-no">{{ row }}</div>
      <button
        v-for="well in wellsOf(row)"
        :key="`${well.row}-${well.col}`"
        type="button"
        class="plate-well"
        :data-well="wellKey(well)"
        :class="wellClass(well)"
        :title="wellTitle(well)"
        :disabled="isDisabled(well)"
        @pointerdown="onPointerDown(well, $event)"
        @pointerenter="onPointerEnter(well)"
        @pointerleave="onPointerLeave(well)"
        @click="onClick(well)"
      >
        <span>{{ well.primer_name || '' }}</span>
      </button>
    </template>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount } from 'vue'

const props = defineProps({
  wells: { type: Array, default: () => [] },
  mode: { type: String, default: 'edit' },
  readonly: Boolean,
  picked: { type: Object, default: () => ({}) },
  busyKey: { type: String, default: '' },
})
const emit = defineEmits(['pick', 'drag-pick'])

let drag = null
let swallowClick = false
let swallowTimer = 0

const rowLabels = computed(() => {
  const labels = []
  for (const well of props.wells) {
    if (well?.row && !labels.includes(well.row)) labels.push(well.row)
  }
  return labels
})
const columns = computed(() => {
  const numbers = []
  for (const well of props.wells) {
    if (well?.col && !numbers.includes(well.col)) numbers.push(well.col)
  }
  return numbers
})

function wellsOf(row) {
  return props.wells.filter((well) => well.row === row)
}
function wellKey(well) {
  return `${well.row}-${well.col}`
}
function isPicked(well) {
  return Boolean(props.picked[wellKey(well)])
}
function isDisabled(well) {
  return props.readonly || (props.mode === 'pick' && (!well.primer_name || Boolean(props.busyKey)))
}
function wellClass(well) {
  if (props.mode !== 'pick') {
    return well.primer_name ? 'is-filled' : 'is-blank'
  }
  if (!well.primer_name) return 'is-empty'
  if (isPicked(well)) return 'is-picked'
  return 'is-ready'
}
function wellTitle(well) {
  const where = `${well.row}${well.col}`
  if (!well.primer_name) return `${where} 空`
  if (props.mode === 'pick' && isPicked(well)) return `${where} ${well.primer_name} 已选`
  return `${where} ${well.primer_name}`
}
function endDragListen() {
  globalThis.removeEventListener?.('pointerup', onPointerUp)
  globalThis.removeEventListener?.('pointercancel', onPointerUp)
}
function armSwallowClick() {
  swallowClick = true
  clearTimeout(swallowTimer)
  swallowTimer = setTimeout(() => {
    swallowClick = false
  }, 0)
}
function releasedOn(event, well) {
  if (!event || event.type === 'pointercancel' || event.button !== 0) return false
  const target = event.target
  const el = target?.closest?.('[data-well]') || target?.parentElement?.closest?.('[data-well]')
  return el?.dataset?.well === wellKey(well)
}
function onPointerDown(well, event) {
  if (props.mode !== 'pick' || event?.button !== 0 || isDisabled(well)) return
  event.preventDefault?.()
  endDragListen()
  drag = { well, moved: false }
  globalThis.addEventListener?.('pointerup', onPointerUp)
  globalThis.addEventListener?.('pointercancel', onPointerUp)
}
function onPointerLeave(well) {
  if (props.mode !== 'pick' || !drag || drag.moved) return
  if (wellKey(well) !== wellKey(drag.well)) return
  drag.moved = true
  emit('drag-pick', drag.well)
}
function onPointerEnter(well) {
  if (props.mode !== 'pick' || !drag || isDisabled(well)) return
  if (!drag.moved) {
    if (wellKey(well) === wellKey(drag.well)) return
    drag.moved = true
    emit('drag-pick', drag.well)
  }
  emit('drag-pick', well)
}
function onPointerUp(event) {
  const current = drag
  drag = null
  endDragListen()
  if (!current || props.mode !== 'pick') return
  if (current.moved || !releasedOn(event, current.well)) {
    if (current.moved) armSwallowClick()
    return
  }
  armSwallowClick()
  emit('pick', current.well)
}
function onClick(well) {
  if (swallowClick) {
    swallowClick = false
    return
  }
  if (isDisabled(well)) return
  emit('pick', well)
}
onBeforeUnmount(() => {
  clearTimeout(swallowTimer)
  endDragListen()
  drag = null
})
</script>

<style scoped>
.primer-plate-grid {
  display: grid;
  grid-template-columns: 28px repeat(12, minmax(44px, 1fr));
  max-width: 100%;
  overflow-x: auto;
  gap: 4px;
  align-items: stretch;
}
.primer-plate-grid.is-pick {
  user-select: none;
  touch-action: none;
}
.plate-corner,
.plate-col-no,
.plate-row-no {
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.plate-well {
  min-height: 46px;
  padding: 2px;
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
  background: var(--el-fill-color-blank);
  color: var(--el-text-color-primary);
  font-size: 12px;
  line-height: 1.2;
  word-break: break-all;
  cursor: pointer;
}
.plate-well:disabled {
  cursor: not-allowed;
}
.plate-well.is-blank {
  background: var(--el-fill-color-light);
}
.plate-well.is-filled {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-5);
}
.plate-well.is-empty {
  background: #d9d9d9;
  color: #8c8c8c;
  border-color: #d9d9d9;
}
.plate-well.is-ready {
  background: var(--el-color-success);
  color: #fff;
  border-color: var(--el-color-success);
}
.plate-well.is-picked {
  background: var(--el-color-danger);
  color: #fff;
  border-color: var(--el-color-danger);
}
</style>
