import type { RouteRecordRaw } from 'vue-router';

import routes from './routes/modules/molecular-cell';

type BadgeMenu = {
  path?: string;
  badge?: string;
  badgeType?: 'dot' | 'normal';
  badgeVariants?: string;
  children?: BadgeMenu[];
};

// 列表的功能开关尾段即后端菜单键。详情页、隐藏页和父菜单不单独查询。
const keys = new Map<string, string>();
const prefix = 'menu.molecular_cell.';
// 这五页不再显示未读。父菜单合计也不再计入 mRNA 库。
const hiddenUnread = new Set(['primer', 'library', 'transfection', 'detection_synthesis', 'mrna_library']);
function indexRoutes(items: RouteRecordRaw[]) {
  for (const route of items) {
    if (route.meta?.hideInMenu) continue;
    if (route.children?.length) {
      indexRoutes(route.children);
      continue;
    }
    const code = route.meta?.featureCode;
    if (typeof code === 'string' && code.startsWith(prefix)) {
      keys.set(route.path, code.slice(prefix.length));
    }
  }
}
indexRoutes(routes);

export function unreadKey(path: string) {
  return keys.get(path);
}

export function paintUnread(menus: BadgeMenu[], counts: Record<string, number>) {
  for (const menu of menus) {
    if (menu.children?.length) paintUnread(menu.children, counts);
    const key = unreadKey(menu.path ?? '');
    if (!key && menu.path !== '/molecular-cell/lnp') continue;
    const count = key
      ? (hiddenUnread.has(key) ? 0 : Number(counts[key]) || 0)
      : (menu.children ?? []).reduce((sum, child) => {
          const childKey = unreadKey(child.path ?? '');
          if (!childKey || hiddenUnread.has(childKey)) return sum;
          return sum + (Number(counts[childKey]) || 0);
        }, 0);
    // 给没有角标的响应式菜单新增 undefined 属性，也会触发菜单树更新。
    const badge = count > 0 ? String(count) : undefined;
    const type = badge ? 'normal' : undefined;
    const variant = badge ? 'destructive' : undefined;
    if (menu.badge !== badge) menu.badge = badge;
    if (menu.badgeType !== type) menu.badgeType = type;
    if (menu.badgeVariants !== variant) menu.badgeVariants = variant;
  }
}
