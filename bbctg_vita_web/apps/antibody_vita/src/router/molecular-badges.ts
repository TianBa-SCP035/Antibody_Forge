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
      ? Number(counts[key]) || 0
      : (menu.children ?? []).reduce((sum, child) => {
          const childKey = unreadKey(child.path ?? '');
          return sum + (childKey ? Number(counts[childKey]) || 0 : 0);
        }, 0);
    menu.badge = count > 0 ? String(count) : undefined;
    menu.badgeType = count > 0 ? 'normal' : undefined;
    menu.badgeVariants = count > 0 ? 'destructive' : undefined;
  }
}
