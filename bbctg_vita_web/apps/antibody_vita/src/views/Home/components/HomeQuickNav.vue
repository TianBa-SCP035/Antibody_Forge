<script setup lang="ts">
import { computed, ref, watch } from 'vue';

import { preferences } from '@vben/preferences';
import { useRouter } from 'vue-router';

import { IconifyIcon as Icon } from '@vben/icons';
import { useAccessStore, useUserStore } from '@vben/stores';
import { ElButton, ElDialog, ElMessage } from 'element-plus';

import { HOME_QUICK_NAV_STORAGE_KEY } from '#/constants/storageKeys';
import { $t } from '#/locales';
import { routeAccessRoles } from '#/utils/molecularManage';

import {
  canAccessStartPath,
  createAccessChecker,
  defaultQuickNavChoices,
  getLocalizedQuickNavPresets,
  HOME_QUICK_NAV_SLOTS,
  loadUserStartPagePath,
  quickNavSlotPath,
  quickNavSlots,
  saveUserStartPagePath,
  type QuickNavChoice,
  type QuickNavSlot,
} from '../home-data';

defineOptions({ name: 'HomeQuickNav' });

const router = useRouter();
const accessStore = useAccessStore();
const userStore = useUserStore();
const checkRoute = computed(() =>
  createAccessChecker(routeAccessRoles(userStore.userInfo, accessStore.accessCodes)),
);

function loadChoices(): null | QuickNavChoice[] {
  try {
    const raw = localStorage.getItem(HOME_QUICK_NAV_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed) || !parsed.length) return null;
    return parsed.slice(0, HOME_QUICK_NAV_SLOTS).map((choice) => {
      if (typeof choice === 'string') return choice;
      if (typeof choice?.url === 'string' || typeof choice?.presetId === 'string') return choice;
      return null;
    });
  } catch {
    return null;
  }
}

function isSlotEmpty(slot: QuickNavSlot) {
  return !slot.presetId;
}

const localizedPresets = computed(() => {
  void preferences.app.locale;
  if (!accessStore.isAccessChecked) return [];
  return getLocalizedQuickNavPresets(
    accessStore.accessMenus,
    checkRoute.value,
    accessStore.accessRoutes.some((route) => route.name === 'Profile'),
  );
});

const saved = ref(loadChoices());
const choices = computed(() => saved.value ?? defaultQuickNavChoices(localizedPresets.value));
const slots = computed(() => quickNavSlots(choices.value, localizedPresets.value));
const customizeVisible = ref(false);
const draftChoices = ref<QuickNavChoice[]>([]);
const draft = computed(() => quickNavSlots(draftChoices.value, localizedPresets.value));
const dragPresetId = ref<string | null>(null);
const draftStartPagePath = ref<string | null>(null);

watch(customizeVisible, (open) => {
  dragPresetId.value = null;
  if (open) {
    draftChoices.value = [...choices.value];
    draftStartPagePath.value = loadUserStartPagePath();
  }
});

function openCustomize() {
  customizeVisible.value = true;
}

function closeCustomize() {
  customizeVisible.value = false;
}

function availablePath(slot: QuickNavSlot) {
  const path = quickNavSlotPath(slot);
  if (!path || !localizedPresets.value.some((item) => item.url === path)) return null;
  return canAccessStartPath(path, checkRoute.value) ? path : null;
}

function isSlotStartPage(index: number) {
  const path = quickNavSlotPath(draft.value[index]!);
  return !!path && path === draftStartPagePath.value;
}

function toggleSlotStartPage(index: number) {
  const slot = draft.value[index];
  if (!slot || isSlotEmpty(slot)) return;

  const path = availablePath(slot);
  if (!path) {
    ElMessage.warning($t('page.home.startPageNoPermission'));
    return;
  }

  if (draftStartPagePath.value === path) {
    draftStartPagePath.value = null;
    return;
  }

  draftStartPagePath.value = path;
}

function saveCustomize() {
  const path = draftStartPagePath.value;
  const paths = draft.value.map(availablePath);
  saved.value = draft.value.map((slot, i) => {
    if (!paths[i]) return null;
    const choice = draftChoices.value[i];
    return choice && typeof choice === 'object' ? choice : slot.presetId ?? null;
  });
  try {
    localStorage.setItem(HOME_QUICK_NAV_STORAGE_KEY, JSON.stringify(saved.value));
  } catch {
    /* 本地存储不可用不影响当前快捷导航。 */
  }
  saveUserStartPagePath(path && paths.includes(path) ? path : null);
  closeCustomize();
  ElMessage.success($t('page.home.quickNavSaveSuccess'));
}

function resetDraftToDefault() {
  draftChoices.value = defaultQuickNavChoices(localizedPresets.value);
  draftStartPagePath.value = null;
}

function assignPreset(index: number, id: string | null) {
  if (id !== null) {
    const preset = localizedPresets.value.find((item) => item.presetId === id);
    if (!preset || !availablePath(preset)) return;
  }
  draftChoices.value[index] = id;
  if (!draft.value.some((slot) => quickNavSlotPath(slot) === draftStartPagePath.value)) {
    draftStartPagePath.value = null;
  }
}

function onSlotDrop(index: number) {
  if (dragPresetId.value) assignPreset(index, dragPresetId.value);
  dragPresetId.value = null;
}

function onPresetClick(id: string) {
  const emptyIndex = draft.value.findIndex(isSlotEmpty);
  assignPreset(emptyIndex === -1 ? 0 : emptyIndex, id);
}

function onActivate(slot: QuickNavSlot) {
  if (slot.disabled) return;
  if (isSlotEmpty(slot)) {
    openCustomize();
    return;
  }
  const path = availablePath(slot);
  if (!path) {
    ElMessage.warning($t('page.home.noPermission'));
    return;
  }
  router.push(path);
}
</script>

<template>
  <div class="home-surface overflow-hidden">
    <div
      class="flex items-center justify-between gap-2 border-b border-border/60 px-4 py-3"
    >
      <div class="flex min-w-0 items-center gap-2">
        <span
          class="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"
        >
          <Icon icon="lucide:layout-grid" class="size-4" />
        </span>
        <h2 class="truncate text-base font-semibold">
          {{ $t('page.home.quickNav') }}
        </h2>
      </div>
      <button
        type="button"
        class="inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs text-foreground/55 transition-colors hover:bg-muted hover:text-foreground"
        @click="openCustomize"
      >
        <Icon icon="lucide:settings" class="size-3.5" />
        {{ $t('page.home.quickNavCustomize') }}
      </button>
    </div>

    <div class="grid grid-cols-3 gap-2.5 p-3">
      <button
        v-for="(slot, index) in slots"
        :key="index"
        type="button"
        :disabled="slot.disabled || (!localizedPresets.length && isSlotEmpty(slot))"
        class="flex min-h-[6.75rem] flex-col items-center justify-center gap-2 rounded-xl border border-border/55 bg-background px-2 py-3 text-center transition-all enabled:hover:border-primary/30 enabled:hover:shadow-sm disabled:cursor-not-allowed"
        :class="
          isSlotEmpty(slot)
            ? 'border-dashed bg-muted/10 hover:border-border/55 hover:shadow-none'
            : ''
        "
        @click="onActivate(slot)"
      >
        <template v-if="isSlotEmpty(slot)">
          <span
            class="flex size-11 items-center justify-center rounded-xl bg-muted/40 text-foreground/25"
          >
            <Icon icon="lucide:plus" class="size-5" />
          </span>
          <span class="text-xs text-foreground/40">{{ $t('page.home.slotEmpty') }}</span>
        </template>
        <template v-else>
          <span
            class="flex size-11 items-center justify-center rounded-xl"
            :class="slot.iconClass || 'bg-muted text-foreground/60'"
          >
            <Icon v-if="slot.icon" :icon="slot.icon" class="size-5" />
          </span>
          <div class="min-w-0 w-full">
            <p class="truncate text-sm font-semibold leading-tight">
              {{ slot.title }}
            </p>
            <p
              v-if="slot.subtitle"
              class="mt-1 line-clamp-2 text-[11px] leading-snug text-foreground/45"
            >
              {{ slot.subtitle }}
            </p>
          </div>
        </template>
      </button>
    </div>
  </div>

  <ElDialog
    v-model="customizeVisible"
    :title="$t('page.home.quickNavCustomizeTitle')"
    width="560px"
    class="home-quick-nav-dialog"
    destroy-on-close
    align-center
  >
    <section class="qn-section">
      <p class="qn-dialog-hint">{{ $t('page.home.quickNavCustomizeHint') }}</p>
      <div class="qn-slot-grid">
        <div
          v-for="(slot, index) in draft"
          :key="`slot-${index}`"
          class="qn-slot"
          :class="[
            isSlotEmpty(slot) ? 'qn-slot--empty' : 'qn-slot--filled',
            isSlotStartPage(index) ? 'qn-slot--default' : '',
          ]"
          @dragover.prevent
          @drop="onSlotDrop(index)"
        >
          <button
            v-if="!isSlotEmpty(slot)"
            type="button"
            class="qn-slot-remove"
            :title="$t('page.home.quickNavRemoveSlot')"
            @click.stop="assignPreset(index, null)"
          >
            <Icon icon="lucide:x" class="size-3.5" />
          </button>

          <button
            v-if="!isSlotEmpty(slot)"
            type="button"
            class="qn-slot-body"
            :title="
              isSlotStartPage(index)
                ? $t('page.home.startPageUnsetHint')
                : $t('page.home.startPageSetHint')
            "
            @click.stop="toggleSlotStartPage(index)"
          >
            <span
              v-if="isSlotStartPage(index)"
              class="qn-default-badge"
            >
              <Icon icon="lucide:check" class="size-2.5" />
              {{ $t('page.home.startPageBadge') }}
            </span>
            <span class="qn-chip-icon" :class="slot.iconClass">
              <Icon :icon="slot.icon!" class="size-4" />
            </span>
            <p class="qn-slot-label">{{ slot.title }}</p>
          </button>

          <template v-else>
            <Icon icon="lucide:plus" class="size-4 text-foreground/30" />
            <span class="qn-slot-placeholder">{{ $t('page.home.quickNavDropHere') }}</span>
          </template>
        </div>
      </div>
    </section>

    <section v-if="localizedPresets.length" class="qn-section qn-section--last">
      <p class="mb-2 text-xs font-medium text-foreground/45">
        {{ $t('page.home.quickNavPaletteLabel') }}
      </p>
      <div class="qn-palette-grid">
        <button
          v-for="preset in localizedPresets"
          :key="preset.presetId"
          type="button"
          draggable="true"
          class="qn-palette-item"
          @click="onPresetClick(preset.presetId)"
          @dragstart="dragPresetId = preset.presetId"
          @dragend="dragPresetId = null"
        >
          <span class="qn-chip-icon shrink-0" :class="preset.iconClass">
            <Icon :icon="preset.icon" class="size-4" />
          </span>
          <span class="qn-palette-title min-w-0 flex-1">{{ preset.title }}</span>
        </button>
      </div>
    </section>

    <template #footer>
      <div class="flex w-full flex-wrap items-center gap-2">
        <ElButton text type="info" @click="resetDraftToDefault">
          {{ $t('page.home.quickNavReset') }}
        </ElButton>
        <div class="flex-1" />
        <ElButton @click="closeCustomize">{{ $t('page.home.actionCancel') }}</ElButton>
        <ElButton type="primary" @click="saveCustomize">
          {{ $t('page.home.actionSave') }}
        </ElButton>
      </div>
    </template>
  </ElDialog>
</template>

<style scoped>
.qn-section {
  margin-bottom: 1.25rem;
}

.qn-section--last {
  margin-bottom: 0;
}

.qn-dialog-hint {
  margin-bottom: 0.75rem;
  font-size: 0.75rem;
  line-height: 1.4;
  color: hsl(var(--foreground) / 0.5);
}

.qn-chip-icon {
  display: flex;
  width: 2.25rem;
  height: 2.25rem;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 0.5rem;
}

.qn-slot-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.5rem;
}

.qn-slot {
  position: relative;
  display: flex;
  height: 5.75rem;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.375rem;
  padding: 0.5rem 0.375rem;
  border-radius: 0.75rem;
  text-align: center;
  transition:
    border-color 0.15s,
    box-shadow 0.15s,
    background 0.15s;
}

.qn-slot--empty {
  border: 1px dashed hsl(var(--border));
  background: hsl(var(--muted) / 0.2);
}

.qn-slot--filled {
  border: 1px solid hsl(var(--border) / 0.7);
  background: hsl(var(--background));
}

.qn-slot--default {
  border-color: hsl(var(--primary) / 0.55);
  background: hsl(var(--primary) / 0.05);
  box-shadow: 0 0 0 1px hsl(var(--primary) / 0.15);
}

.qn-slot-body {
  display: flex;
  width: 100%;
  height: 100%;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.375rem;
  padding: 0.25rem;
  border-radius: 0.5rem;
  cursor: pointer;
}

.qn-slot-body:hover {
  background: hsl(var(--muted) / 0.25);
}

.qn-default-badge {
  position: absolute;
  top: 0.375rem;
  left: 0.375rem;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  gap: 0.125rem;
  padding: 0.125rem 0.375rem;
  border-radius: 9999px;
  font-size: 0.5625rem;
  font-weight: 600;
  line-height: 1;
  color: hsl(var(--primary));
  background: hsl(var(--primary) / 0.12);
}

.qn-slot-remove {
  position: absolute;
  top: 0.3125rem;
  right: 0.3125rem;
  z-index: 2;
  display: flex;
  width: 1.375rem;
  height: 1.375rem;
  align-items: center;
  justify-content: center;
  border: 1px solid hsl(var(--border) / 0.9);
  border-radius: 0.375rem;
  background: hsl(var(--background));
  color: hsl(var(--foreground) / 0.7);
  box-shadow: 0 1px 2px rgb(0 0 0 / 6%);
}

.qn-slot-remove:hover {
  border-color: hsl(0 72% 51% / 0.45);
  background: hsl(0 72% 51% / 0.08);
  color: hsl(0 72% 45%);
}

.qn-slot-label {
  display: -webkit-box;
  overflow: hidden;
  width: 100%;
  padding: 0 0.25rem;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  font-size: 0.6875rem;
  font-weight: 500;
  line-height: 1.25;
}

.qn-slot-placeholder {
  font-size: 0.625rem;
  color: hsl(var(--foreground) / 0.38);
}

.qn-palette-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.5rem;
  max-height: 15rem;
  overflow-y: auto;
  padding: 0.125rem 0.25rem 0.125rem 0;
  scrollbar-width: thin;
}

.qn-palette-grid::-webkit-scrollbar {
  width: 4px;
}

.qn-palette-grid::-webkit-scrollbar-thumb {
  border-radius: 4px;
  background: hsl(var(--border));
}

.qn-palette-item {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-height: 3rem;
  padding: 0.5rem 0.625rem;
  border: 1px solid hsl(var(--border) / 0.6);
  border-radius: 0.75rem;
  background: hsl(var(--background));
  text-align: left;
  transition:
    border-color 0.15s,
    background 0.15s;
}

.qn-palette-item:hover {
  border-color: hsl(var(--primary) / 0.3);
  background: hsl(var(--muted) / 0.3);
}

.qn-palette-title {
  display: block;
  font-size: 0.75rem;
  font-weight: 500;
  line-height: 1.25;
}
</style>
