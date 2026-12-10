import { useAccessStore } from '@vben/stores';

import {
  fetchMolecularMenuUnread,
  markMolecularMenuRead,
  type MenuUnreadCounts,
} from '#/api/molecularMenuUnread';

/** 看得见的列表。打开列表不清未读。数字只给该模块管理人和总管理，0 不显示。文库质控、转染表不在这里。 */
const PATH_TO_KEY: Record<string, string> = {
  '/molecular-cell/primer-library': 'primer',
  '/molecular-cell/library-construction': 'library',
  '/molecular-cell/library-inbound': 'library_inbound',
  '/molecular-cell/cell-checkout': 'cell_checkout',
  '/molecular-cell/transfection': 'transfection',
  '/molecular-cell/detection-synthesis': 'detection_synthesis',
  '/molecular-cell/group-a': 'group_a',
  '/molecular-cell/group-b': 'group_b',
  '/molecular-cell/reference-drug': 'reference_drug',
  '/molecular-cell/lnp-order': 'lnp_order',
  '/molecular-cell/mrna-library': 'mrna_library',
  '/molecular-cell/lnp-weekly': 'lnp_weekly',
};

const LNP_PARENT = '/molecular-cell/lnp';
const LNP_CHILD_KEYS = ['lnp_order', 'mrna_library', 'lnp_weekly'] as const;

type BadgeMenu = {
  path?: string;
  badge?: string;
  badgeType?: 'dot' | 'normal';
  badgeVariants?: string;
  children?: BadgeMenu[];
};

let ticket = 0;
let lastFetch = 0;

function paint(counts: MenuUnreadCounts) {
  const accessStore = useAccessStore();
  const walk = (menus: BadgeMenu[]) => {
    for (const menu of menus) {
      const key = menu.path ? PATH_TO_KEY[menu.path] : undefined;
      if (menu.path === LNP_PARENT) {
        const total = LNP_CHILD_KEYS.reduce((sum, child) => sum + (Number(counts[child]) || 0), 0);
        setBadge(menu, total);
      } else if (key) {
        setBadge(menu, Number(counts[key]) || 0);
      }
      if (menu.children?.length) walk(menu.children);
    }
  };
  walk(accessStore.accessMenus as BadgeMenu[]);
}

function setBadge(menu: BadgeMenu, count: number) {
  if (count > 0) {
    menu.badge = String(count);
    menu.badgeType = 'normal';
    menu.badgeVariants = 'destructive';
    return;
  }
  menu.badge = undefined;
  menu.badgeType = undefined;
  menu.badgeVariants = undefined;
}

export async function syncMolecularMenuUnread(path: string) {
  const accessStore = useAccessStore();
  if (!accessStore.accessToken || !accessStore.isAccessChecked) return;

  const key = PATH_TO_KEY[path];
  const now = Date.now();
  if (!key && now - lastFetch < 20000) return;

  const mine = ++ticket;
  try {
    const counts = key
      ? await markMolecularMenuRead(key)
      : await fetchMolecularMenuUnread();
    if (mine !== ticket) return;
    lastFetch = Date.now();
    paint(counts || {});
  } catch {
    // 角标拿不到不影响进页面。
  }
}
