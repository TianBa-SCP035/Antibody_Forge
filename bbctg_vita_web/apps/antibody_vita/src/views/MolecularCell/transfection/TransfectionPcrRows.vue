<template>
  <div
    ref="panelRef"
    class="pcr-panel"
    tabindex="-1"
    @copy="onCopy"
    @paste="onPaste"
    @mousedown.stop
    @click.stop
  >
    <div class="pcr-head">
      <h3 class="pcr-title">
        板号与重轻链
        <span class="pcr-count">{{ draft.length }}</span>
      </h3>
      <ElButton v-if="canEdit" link type="primary" size="small" :icon="Plus" @click="addRow">添加行</ElButton>
    </div>
    <ElTable class="pcr-table" :data="draft" size="small" max-height="360" :empty-text="emptyText">
      <ElTableColumn type="index" label="#" width="40" align="center" />
      <ElTableColumn
        v-for="(col, colIndex) in columns"
        :key="col.key"
        :label="col.label"
        :min-width="col.minWidth"
        :width="col.width"
      >
        <template #default="{ $index }">
          <div
            class="pcr-cell"
            :class="cellClass($index, colIndex)"
            :data-pcr-row="$index"
            :data-pcr-col="colIndex"
            @mousedown="onCellMouseDown($event, $index, colIndex)"
          >
            <ElInput
              :model-value="cellText($index, col.key)"
              size="small"
              :disabled="!canEdit"
              :maxlength="col.maxlength"
              @update:model-value="(value: string) => setCell($index, col.key, value)"
              @blur="commit"
            />
            <button
              v-if="canEdit && isFillHandle($index, colIndex)"
              type="button"
              class="pcr-fill-handle"
              title="拖拽填充"
              @mousedown.stop.prevent="onFillStart"
            />
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="canEdit" width="36" align="center">
        <template #default="{ $index }">
          <ElButton link type="danger" size="small" :icon="Delete" title="删除这一行" @click="removeRow($index)" />
        </template>
      </ElTableColumn>
    </ElTable>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue';

import { Delete, Plus } from '@element-plus/icons-vue';
import { ElButton, ElInput, ElMessage, ElTable, ElTableColumn } from 'element-plus';

import { clipboardCell, readClipboardGrid } from '#/components/workbench/clipboardGrid';

type ColKey = 'plate_no' | 'heavy_chain' | 'light_chain' | 'quantity';
type PcrRow = {
  heavy_chain: string;
  light_chain: string;
  plate_no: string;
  quantity: null | number | string;
};
type Cell = { r: number; c: number };
type Box = { r1: number; c1: number; r2: number; c2: number };

const MAX_ROWS = 500;
const columns: { key: ColKey; label: string; minWidth?: number; width?: number; maxlength?: number }[] = [
  { key: 'plate_no', label: '板号', minWidth: 100, maxlength: 64 },
  { key: 'heavy_chain', label: '重链', minWidth: 110, maxlength: 128 },
  { key: 'light_chain', label: '轻链', minWidth: 110, maxlength: 128 },
  { key: 'quantity', label: '数量', width: 74 },
];
const COL_KEYS = columns.map((col) => col.key);
const LIMITS: Partial<Record<ColKey, number>> = { plate_no: 64, heavy_chain: 128, light_chain: 128 };
const LABELS: Record<ColKey, string> = { plate_no: '板号', heavy_chain: '重链', light_chain: '轻链', quantity: '数量' };

const props = withDefaults(defineProps<{
  canEdit: boolean;
  emptyText?: string;
  orderId: number;
  rows?: PcrRow[];
}>(), {
  emptyText: '点「添加行」填写板号、重链、轻链和数量',
});
const emit = defineEmits<{ change: [rows: PcrRow[]] }>();

const panelRef = ref<HTMLElement | null>(null);
const draft = ref<PcrRow[]>([]);
const anchor = ref<Cell | null>(null);
const active = ref<Cell | null>(null);
const range = ref<Box | null>(null);
const fillTo = ref<number | null>(null);

let dragMode: 'select' | 'fill' | null = null;
let selectMoved = false;
let dropClick: (() => void) | null = null;

function blankRow(): PcrRow {
  return { plate_no: '', heavy_chain: '', light_chain: '', quantity: '' };
}

function isBlank(row: PcrRow) {
  return !row.plate_no?.trim() && !row.heavy_chain?.trim() && !row.light_chain?.trim() && !String(row.quantity ?? '').trim();
}

function clearSelection() {
  anchor.value = null;
  active.value = null;
  range.value = null;
  fillTo.value = null;
}

// 只在切换工单时从行数据重建草稿：保存回包晚到时不能盖掉正在填的下一行。
watch(
  () => props.orderId,
  () => {
    draft.value = (props.rows || []).map((row) => ({ ...blankRow(), ...row, quantity: row.quantity ?? '' }));
    clearSelection();
    stopDrag();
  },
  { immediate: true },
);

function filledRows(rows: PcrRow[]) {
  return rows
    .filter((row) => !isBlank(row))
    .map((row) => ({
      plate_no: row.plate_no.trim(),
      heavy_chain: row.heavy_chain.trim(),
      light_chain: row.light_chain.trim(),
      quantity: String(row.quantity ?? '').trim() === '' ? null : String(row.quantity).trim(),
    }));
}

function blockReason(rows: PcrRow[]) {
  if (filledRows(rows).length > MAX_ROWS) return `板号行最多 ${MAX_ROWS} 行`;
  for (let index = 0; index < rows.length; index += 1) {
    const row = rows[index];
    if (!row) continue;
    for (const key of ['plate_no', 'heavy_chain', 'light_chain'] as const) {
      const text = String(row[key] ?? '').trim();
      const limit = LIMITS[key] || 0;
      if (text.length > limit) return `第 ${index + 1} 行${LABELS[key]}不能超过 ${limit} 个字符`;
    }
    const quantity = String(row.quantity ?? '').trim();
    if (quantity !== '' && !/^\d+$/.test(quantity)) return `第 ${index + 1} 行数量必须是非负整数`;
  }
  return '';
}

function commit() {
  if (!props.canEdit) return;
  const reason = blockReason(draft.value);
  if (reason) {
    ElMessage.warning(reason);
    return;
  }
  emit('change', filledRows(draft.value));
}

function addRow() {
  if (draft.value.length >= MAX_ROWS) {
    ElMessage.warning(`板号行最多 ${MAX_ROWS} 行`);
    return;
  }
  draft.value.push(blankRow());
}

function removeRow(index: number) {
  const removed = draft.value.splice(index, 1)[0];
  clearSelection();
  if (removed && !isBlank(removed)) commit();
}

function cellText(rowIndex: number, key: ColKey) {
  return String(draft.value[rowIndex]?.[key] ?? '');
}

function setCell(rowIndex: number, key: ColKey, value: string) {
  const row = draft.value[rowIndex];
  if (row) row[key] = value;
}

function selectionBox(): Box | null {
  if (!range.value) return null;
  const { r1, c1, r2, c2 } = range.value;
  return {
    r1: Math.min(r1, r2),
    c1: Math.min(c1, c2),
    r2: Math.max(r1, r2),
    c2: Math.max(c1, c2),
  };
}

function inBox(rowIndex: number, colIndex: number, box: Box | null) {
  return !!box && rowIndex >= box.r1 && rowIndex <= box.r2 && colIndex >= box.c1 && colIndex <= box.c2;
}

function inFillPreview(rowIndex: number, colIndex: number) {
  const box = selectionBox();
  const end = fillTo.value;
  if (!box || end == null || colIndex < box.c1 || colIndex > box.c2) return false;
  if (end > box.r2) return rowIndex > box.r2 && rowIndex <= end;
  if (end < box.r1) return rowIndex < box.r1 && rowIndex >= end;
  return false;
}

function cellClass(rowIndex: number, colIndex: number) {
  return {
    'is-selected': inBox(rowIndex, colIndex, selectionBox()),
    'is-filling': inFillPreview(rowIndex, colIndex),
  };
}

function isFillHandle(rowIndex: number, colIndex: number) {
  const box = selectionBox();
  return !!box && rowIndex === box.r2 && colIndex === box.c2;
}

function cellFromPoint(x: number, y: number): Cell | null {
  const hit = document.elementFromPoint(x, y)?.closest?.('[data-pcr-row]');
  if (!(hit instanceof HTMLElement) || !panelRef.value?.contains(hit)) return null;
  const r = Number(hit.dataset.pcrRow);
  const c = Number(hit.dataset.pcrCol);
  if (!Number.isInteger(r) || !Number.isInteger(c)) return null;
  return { r, c };
}

function rowAtPointer(event: MouseEvent) {
  const hit = cellFromPoint(event.clientX, event.clientY);
  if (hit) return hit.r;
  const body = panelRef.value?.querySelector('.el-table__body-wrapper');
  if (!(body instanceof HTMLElement)) return null;
  const rect = body.getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right || !draft.value.length) return null;
  const rows = body.querySelectorAll('.el-table__body tbody tr');
  const firstRow = rows[0];
  const lastRow = rows[rows.length - 1];
  const first = firstRow instanceof HTMLElement ? firstRow.getBoundingClientRect() : null;
  const last = lastRow instanceof HTMLElement ? lastRow.getBoundingClientRect() : null;
  if (!first || !last) return null;
  const height = first.height || 32;
  if (event.clientY > last.bottom) {
    return draft.value.length - 1 + Math.max(1, Math.ceil((event.clientY - last.bottom) / height));
  }
  if (event.clientY < first.top) return 0;
  return null;
}

function swallowNextClick() {
  dropClick?.();
  const stop = (event: MouseEvent) => {
    event.preventDefault();
    event.stopPropagation();
    finish();
  };
  const finish = () => {
    window.removeEventListener('click', stop, true);
    if (dropClick === finish) dropClick = null;
  };
  dropClick = finish;
  window.addEventListener('click', stop, true);
  // 拖出填充柄后浏览器经常不派发 click，监听不能留到下一次点行。
  setTimeout(finish, 0);
}

function stopDrag() {
  dragMode = null;
  fillTo.value = null;
  window.removeEventListener('mousemove', onPointerMove);
  window.removeEventListener('mouseup', onPointerUp);
}

function onPointerMove(event: MouseEvent) {
  if (dragMode === 'select' && anchor.value) {
    const hit = cellFromPoint(event.clientX, event.clientY);
    if (!hit) return;
    if (hit.r !== anchor.value.r || hit.c !== anchor.value.c) {
      selectMoved = true;
      window.getSelection()?.removeAllRanges();
    }
    range.value = { r1: anchor.value.r, c1: anchor.value.c, r2: hit.r, c2: hit.c };
    return;
  }
  if (dragMode === 'fill') {
    const rowIndex = rowAtPointer(event);
    fillTo.value = rowIndex;
  }
}

function onPointerUp() {
  const mode = dragMode;
  const moved = selectMoved;
  const target = fillTo.value;
  stopDrag();
  if (mode === 'select' && moved) swallowNextClick();
  if (mode === 'fill') {
    swallowNextClick();
    applyFill(target);
  }
}

function onCellMouseDown(event: MouseEvent, rowIndex: number, colIndex: number) {
  if (event.button !== 0) return;
  if (!props.canEdit) panelRef.value?.focus();
  active.value = { r: rowIndex, c: colIndex };
  if (event.shiftKey && anchor.value) {
    range.value = { r1: anchor.value.r, c1: anchor.value.c, r2: rowIndex, c2: colIndex };
    return;
  }
  anchor.value = { r: rowIndex, c: colIndex };
  range.value = { r1: rowIndex, c1: colIndex, r2: rowIndex, c2: colIndex };
  dragMode = 'select';
  selectMoved = false;
  window.addEventListener('mousemove', onPointerMove);
  window.addEventListener('mouseup', onPointerUp);
}

function onFillStart() {
  if (!props.canEdit || !selectionBox()) return;
  dragMode = 'fill';
  fillTo.value = null;
  window.addEventListener('mousemove', onPointerMove);
  window.addEventListener('mouseup', onPointerUp);
}

function singleCellSelected() {
  const box = selectionBox();
  return !!box && box.r1 === box.r2 && box.c1 === box.c2;
}

function hasPartialTextSelection() {
  const el = document.activeElement;
  if (!(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) return false;
  return (el.selectionEnd ?? 0) > (el.selectionStart ?? 0);
}

function selectionTsv() {
  const box = selectionBox();
  if (!box) return '';
  const lines: string[] = [];
  for (let rowIndex = box.r1; rowIndex <= box.r2; rowIndex += 1) {
    const row = draft.value[rowIndex];
    if (!row) continue;
    const cells: string[] = [];
    for (let colIndex = box.c1; colIndex <= box.c2; colIndex += 1) {
      const key = COL_KEYS[colIndex];
      if (!key) continue;
      cells.push(clipboardCell(cellText(rowIndex, key)));
    }
    lines.push(cells.join('\t'));
  }
  return lines.join('\n');
}

function onCopy(event: ClipboardEvent) {
  if (singleCellSelected() && hasPartialTextSelection()) return;
  const text = selectionTsv();
  if (!text) return;
  event.preventDefault();
  event.clipboardData?.setData('text/plain', text);
}

function pastedGrid(grid: string[][]) {
  const rows = grid.map((row) => row.map((cell) => String(cell ?? '').replace(/\u00A0/g, ' ')));
  while (rows.length) {
    const last = rows[rows.length - 1];
    if (!last?.every((cell) => cell.trim() === '')) break;
    rows.pop();
  }
  return rows;
}

// 最后一组连续数字按步长增减，位数补零；这组数字后面可以还有文字。前后文字原样保留，不转大写。没有数字就原样返回。结果小于 0 返回 null，不是安全整数返回 undefined。
// 前缀必须停在非数字上。(.*)(\d+) 会在第一处能接上结尾时停住，D-09 只会拿到个位 9，加 1 变成 D-010。
function stepTrailing(value: unknown, delta: number) {
  const text = String(value ?? '').trim();
  if (!delta) return text;
  const matched = /^(.*\D)?(\d+)(\D*)$/.exec(text);
  const digits = matched?.[2];
  if (!matched || digits == null) return text;
  const start = Number(digits);
  const next = start + delta;
  if (!Number.isSafeInteger(start) || !Number.isSafeInteger(next)) return undefined;
  if (next < 0) return null;
  return (matched[1] ?? '') + String(next).padStart(digits.length, '0') + (matched[3] ?? '');
}

function writeCell(row: PcrRow, key: ColKey, value: null | number | string) {
  if (key === 'quantity') row.quantity = value;
  else if (key === 'plate_no') row.plate_no = String(value ?? '');
  else if (key === 'heavy_chain') row.heavy_chain = String(value ?? '');
  else row.light_chain = String(value ?? '');
}

function applyRows(next: PcrRow[], box: Box | null) {
  const reason = blockReason(next);
  if (reason) {
    ElMessage.warning(reason);
    return;
  }
  draft.value = next;
  if (box) {
    range.value = box;
    anchor.value = { r: box.r1, c: box.c1 };
    active.value = { r: box.r1, c: box.c1 };
  }
  commit();
}

function onPaste(event: ClipboardEvent) {
  if (!props.canEdit) return;
  const grid = pastedGrid(readClipboardGrid(event.clipboardData));
  if (!grid.length) return;
  event.preventDefault();
  const start = active.value || { r: 0, c: 0 };
  const endR = start.r + grid.length - 1;
  if (endR >= MAX_ROWS) {
    ElMessage.warning(`板号行最多 ${MAX_ROWS} 行`);
    return;
  }
  const next = draft.value.map((row) => ({ ...row }));
  while (next.length <= endR) next.push(blankRow());
  let maxCol = start.c;
  for (let rowOffset = 0; rowOffset < grid.length; rowOffset += 1) {
    const cells = grid[rowOffset];
    const row = next[start.r + rowOffset];
    if (!cells || !row) continue;
    for (let colOffset = 0; colOffset < cells.length; colOffset += 1) {
      const colIndex = start.c + colOffset;
      const key = COL_KEYS[colIndex];
      if (!key) break;
      writeCell(row, key, (cells[colOffset] ?? '').trim());
      maxCol = Math.max(maxCol, colIndex);
    }
  }
  applyRows(next, { r1: start.r, c1: start.c, r2: endR, c2: maxCol });
}

function applyFill(target: number | null) {
  const box = selectionBox();
  if (!props.canEdit || !box || target == null || (target >= box.r1 && target <= box.r2)) return;
  if (target < 0 || target >= MAX_ROWS) {
    ElMessage.warning(target >= MAX_ROWS ? `板号行最多 ${MAX_ROWS} 行` : '不能再往上填充');
    return;
  }
  const down = target > box.r2;
  const seedRow = down ? box.r2 : box.r1;
  const next = draft.value.map((row) => ({ ...row }));
  while (next.length <= target) next.push(blankRow());
  const start = down ? box.r2 + 1 : target;
  const end = down ? target : box.r1 - 1;
  for (let rowIndex = start; rowIndex <= end; rowIndex += 1) {
    const delta = down ? rowIndex - box.r2 : rowIndex - box.r1;
    const targetRow = next[rowIndex];
    const source = next[seedRow];
    if (!targetRow || !source) continue;
    for (let colIndex = box.c1; colIndex <= box.c2; colIndex += 1) {
      const key = COL_KEYS[colIndex];
      if (!key) continue;
      const seed = source[key];
      if (key === 'quantity') {
        writeCell(targetRow, key, seed ?? '');
        continue;
      }
      const stepped = stepTrailing(seed, delta);
      if (stepped == null) {
        ElMessage.warning(
          stepped === undefined
            ? `第 ${rowIndex + 1} 行${LABELS[key]}数字太大，填不了`
            : `第 ${rowIndex + 1} 行${LABELS[key]}数字不能小于 0`,
        );
        return;
      }
      writeCell(targetRow, key, stepped);
    }
  }
  applyRows(next, {
    r1: Math.min(box.r1, target),
    c1: box.c1,
    r2: Math.max(box.r2, target),
    c2: box.c2,
  });
}

onBeforeUnmount(() => {
  stopDrag();
  dropClick?.();
});
</script>

<style scoped>
.pcr-panel {
  margin: 0;
  outline: none;
}

.pcr-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.pcr-title {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 650;
  letter-spacing: 0.02em;
}

.pcr-title::before {
  flex-shrink: 0;
  width: 3px;
  height: 13px;
  background: var(--el-color-primary);
  border-radius: 2px;
  content: '';
}

.pcr-count {
  color: var(--el-text-color-secondary);
  font-weight: 500;
}

.pcr-table {
  width: 100%;
}

.pcr-table :deep(.el-table__header th) {
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-secondary);
  font-weight: 600;
}

.pcr-table :deep(.el-table__cell) {
  padding: 4px 0;
}

.pcr-cell {
  position: relative;
  width: 100%;
}

.pcr-cell.is-selected :deep(.el-input__wrapper),
.pcr-cell.is-filling :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--el-color-primary) inset;
}

.pcr-cell.is-filling :deep(.el-input__wrapper) {
  background: var(--el-color-primary-light-9);
}

.pcr-fill-handle {
  position: absolute;
  right: 2px;
  bottom: 2px;
  z-index: 3;
  width: 8px;
  height: 8px;
  padding: 0;
  cursor: crosshair;
  background: var(--el-color-primary);
  border: 1px solid var(--el-bg-color);
}
</style>
