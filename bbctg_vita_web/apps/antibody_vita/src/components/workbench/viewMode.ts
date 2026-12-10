import { WORKBENCH_VIEW_MODE_PREFIX } from '#/constants/storageKeys';

export const WORKBENCH_VIEW = 'workbench';
export const EXCEL_VIEW = 'excel';

// 同一标签页内先读内存，刷新后内存空了再读 sessionStorage。关掉标签页两者都没了。
const LAST_VIEW_MODES = new Map<string, string>();

export function coerceWorkbenchViewMode(value: unknown) {
  return value === EXCEL_VIEW || value === 'sheet' ? EXCEL_VIEW : WORKBENCH_VIEW;
}

export function readWorkbenchViewMode(name?: string) {
  if (!name) return undefined;
  if (LAST_VIEW_MODES.has(name)) return LAST_VIEW_MODES.get(name);
  try {
    const stored = sessionStorage.getItem(WORKBENCH_VIEW_MODE_PREFIX + name);
    if (stored) LAST_VIEW_MODES.set(name, stored);
    return stored || undefined;
  } catch {
    return undefined;
  }
}

export function writeWorkbenchViewMode(name: string | undefined, value: string) {
  if (!name) return;
  LAST_VIEW_MODES.set(name, value);
  try {
    sessionStorage.setItem(WORKBENCH_VIEW_MODE_PREFIX + name, value);
  } catch {
    // 写不进时这一页仍留在内存，刷新后回到工作台。
  }
}

export function clearWorkbenchViewModes() {
  LAST_VIEW_MODES.clear();
  try {
    Object.keys(sessionStorage)
      .filter((key) => key.startsWith(WORKBENCH_VIEW_MODE_PREFIX))
      .forEach((key) => sessionStorage.removeItem(key));
  } catch {
    // 存储不可用时内存已经清空。
  }
}
