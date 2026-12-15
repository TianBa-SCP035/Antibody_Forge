/** 首页纯前端数据与常量；界面文案位于 locales/page.json 的 page.home.*。 */

import type { MenuRecordRaw } from '@vben/types';
import type { RouteRecordRaw } from 'vue-router';

import { computed } from 'vue';

import { preferences } from '@vben/preferences';

import { HOME_START_PAGE_STORAGE_KEY } from '#/constants/storageKeys';
import { $t } from '#/locales';
import { getCachedFeatureFilter } from '#/router/featureFilter';
import { canAccessRoutePath } from '#/router/routeAccess';
import { accessRoutes } from '#/router/routes';

const HOME_WEEK_DAYS_ZH = ['一', '二', '三', '四', '五', '六', '日'] as const;
const HOME_WEEK_DAYS_EN = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] as const;

export function getHomeWeekDayLabels(locale: string): string[] {
  return locale === 'en-US' ? [...HOME_WEEK_DAYS_EN] : [...HOME_WEEK_DAYS_ZH];
}

export interface HomeAnnouncement {
  content: string;
  id: string;
  pinned?: boolean;
  publishedAt: string;
  title: string;
}

export function getHomeAnnouncements(): HomeAnnouncement[] {
  return [
    {
      id: '1',
      title: $t('page.home.mockAnnAdminTitle'),
      content: $t('page.home.mockAnnAdminContent'),
      publishedAt: $t('page.home.mockAnnAdminDate'),
      pinned: true,
    },
    {
      id: '3',
      title: $t('page.home.mockAnnFatfishTitle'),
      content: $t('page.home.mockAnnFatfishContent'),
      publishedAt: new Date().toISOString().slice(0, 10),
    },
    {
      id: '2',
      title: $t('page.home.mockAnnWelcomeTitle'),
      content: $t('page.home.mockAnnWelcomeContent'),
      publishedAt: new Date().toISOString().slice(0, 10),
    },
  ];
}

export interface HomeMessage {
  category?: string;
  date: string;
  id: string;
  summary: string;
  title: string;
  unread?: boolean;
}

export function getHomeMessages(): HomeMessage[] {
  return [
    {
      id: 'msg-1',
      title: $t('page.home.mockMsgWelcomeTitle'),
      summary: $t('page.home.mockMsgWelcomeSummary'),
      date: $t('page.home.mockMsgWelcomeDate'),
      category: $t('page.home.mockMsgWelcomeCategory'),
      unread: false,
    },
  ];
}

export const HOME_QUICK_NAV_SLOTS = 6;


/** 对外展示站（GitHub Pages），首页品牌名与「使用提示」底部外链 */
export const HOME_SHOWCASE_SITE_URL =
  'https://tianba-scp035.github.io/Antibody_Forge/';

export interface QuickNavSlot {
  comingSoon?: boolean;
  disabled?: boolean;
  external?: boolean;
  icon?: string;
  iconClass?: string;
  presetId?: string;
  subtitle?: string;
  title: string;
  url?: string;
}

export type QuickNavChoice = null | QuickNavSlot | string;

interface QuickNavPresetDef {
  icon: string;
  iconClass: string;
  id: string;
  subtitleKey: string;
  titleKey: string;
  url: string;
}

export interface QuickNavPresetView extends QuickNavSlot {
  icon: string;
  presetId: string;
  url: string;
}

// 原有预设保留 ID、文案和图标，不决定哪些业务页面可选。
const homeQuickNavPresetDefs: QuickNavPresetDef[] = [
  {
    id: 'serum-workbench',
    titleKey: 'page.home.presetSerumWorkbenchTitle',
    subtitleKey: 'page.home.presetSerumWorkbenchSubtitle',
    icon: 'lucide:layout-dashboard',
    iconClass: 'bg-blue-500/15 text-blue-600',
    url: '/serum/workbench',
  },
  {
    id: 'serum-list',
    titleKey: 'page.home.presetSerumTitle',
    subtitleKey: 'page.home.presetSerumSubtitle',
    icon: 'lucide:flask-conical',
    iconClass: 'bg-sky-500/15 text-sky-600',
    url: '/serum/list',
  },
  {
    id: 'titer-order-list',
    titleKey: 'page.home.presetTiterOrderTitle',
    subtitleKey: 'page.home.presetTiterOrderSubtitle',
    icon: 'lucide:clipboard-list',
    iconClass: 'bg-indigo-500/15 text-indigo-600',
    url: '/serum/titer-orders',
  },
  {
    id: 'discovery-workbench',
    titleKey: 'page.home.presetDiscoveryWorkbenchTitle',
    subtitleKey: 'page.home.presetDiscoveryWorkbenchSubtitle',
    icon: 'lucide:microscope',
    iconClass: 'bg-teal-500/15 text-teal-600',
    url: '/discovery/workbench',
  },
  {
    id: 'discovery-synthesis',
    titleKey: 'page.home.presetDiscoverySynthesisTitle',
    subtitleKey: 'page.home.presetDiscoverySynthesisSubtitle',
    icon: 'lucide:list-checks',
    iconClass: 'bg-orange-500/15 text-orange-600',
    url: '/discovery/synthesis-progress',
  },
  {
    id: 'discovery-ngs',
    titleKey: 'page.home.presetDiscoveryNgsTitle',
    subtitleKey: 'page.home.presetDiscoveryNgsSubtitle',
    icon: 'lucide:dna',
    iconClass: 'bg-violet-500/15 text-violet-600',
    url: '/discovery/ngs',
  },
  {
    id: 'primer-library',
    titleKey: 'page.home.presetPrimerLibraryTitle',
    subtitleKey: 'page.home.presetPrimerLibrarySubtitle',
    icon: 'lucide:flask-conical',
    iconClass: 'bg-emerald-500/15 text-emerald-600',
    url: '/molecular-cell/primer-library',
  },
  {
    id: 'library-construction',
    titleKey: 'page.home.presetLibraryConstructionTitle',
    subtitleKey: 'page.home.presetLibraryConstructionSubtitle',
    icon: 'lucide:library',
    iconClass: 'bg-lime-500/15 text-lime-600',
    url: '/molecular-cell/library-construction',
  },
  {
    id: 'transfection',
    titleKey: 'page.home.presetTransfectionTitle',
    subtitleKey: 'page.home.presetTransfectionSubtitle',
    icon: 'lucide:test-tubes',
    iconClass: 'bg-teal-500/15 text-teal-600',
    url: '/molecular-cell/transfection',
  },
  {
    id: 'flow-work-order-list',
    titleKey: 'page.home.presetFlowWorkOrderTitle',
    subtitleKey: 'page.home.presetFlowWorkOrderSubtitle',
    icon: 'lucide:workflow',
    iconClass: 'bg-orange-500/15 text-orange-600',
    url: '/mega-automation/flow-work-orders',
  },
  {
    id: 'target-library',
    titleKey: 'page.home.presetTargetLibraryTitle',
    subtitleKey: 'page.home.presetTargetLibrarySubtitle',
    icon: 'lucide:database',
    iconClass: 'bg-cyan-500/15 text-cyan-600',
    url: '/atlas/targets',
  },
  {
    id: 'profile',
    titleKey: 'page.home.presetProfileTitle',
    subtitleKey: 'page.home.presetProfileSubtitle',
    icon: 'lucide:users',
    iconClass: 'bg-emerald-500/15 text-emerald-600',
    url: '/profile',
  },
  {
    id: 'system',
    titleKey: 'page.home.presetSystemTitle',
    subtitleKey: 'page.home.presetSystemSubtitle',
    icon: 'lucide:shield',
    iconClass: 'bg-violet-500/15 text-violet-600',
    url: '/system/user-permission',
  },
];

const defaultQuickNavPresetIds = [
  'serum-list',
  'discovery-synthesis',
  'system',
  'titer-order-list',
  'profile',
  'target-library',
];

// 权限过滤后目录可能只剩 children: []。用原始路由确认它确实是页面，
// 也避免把 canAccessRoutePath 默认放行的未知路径当成可用入口。
const pagePaths = new Set<string>();
function indexPages(routes: RouteRecordRaw[]) {
  for (const route of routes) {
    if (route.meta?.previewOnly) continue;
    if (route.meta?.hideInMenu && route.name !== 'Profile') continue;
    if (route.children?.length) {
      indexPages(route.children);
    } else if (route.component && !route.redirect && !route.path.includes(':')) {
      pagePaths.add(route.path);
    }
  }
}
indexPages(accessRoutes);

export function getLocalizedQuickNavPresets(
  menus: MenuRecordRaw[],
  hasAccessByCodes: (codes: string[]) => boolean,
  hasProfile: boolean,
): QuickNavPresetView[] {
  const result: QuickNavPresetView[] = [];
  const seen = new Set<string>();
  function collect(items: MenuRecordRaw[], parentName = '') {
    for (const menu of items) {
      if (menu.show === false || menu.disabled) continue;
      if (menu.children?.length) {
        collect(menu.children, menu.name);
        continue;
      }
      const url = menu.path;
      if (!menu.name || url === '/home' || seen.has(url) || !pagePaths.has(url)) continue;
      if (url === '/profile' && !hasProfile) continue;
      if (!canAccessStartPath(url, hasAccessByCodes)) continue;
      seen.add(url);
      const def = homeQuickNavPresetDefs.find((preset) => preset.url === url);
      result.push({
        presetId: def?.id ?? url,
        url,
        title: def ? $t(def.titleKey) : menu.name,
        subtitle: def ? $t(def.subtitleKey) : parentName,
        icon: def?.icon ?? (typeof menu.icon === 'string' ? menu.icon : 'lucide:layout-grid'),
        iconClass: def?.iconClass ?? 'bg-primary/10 text-primary',
      });
    }
  }
  collect(menus);
  // 个人中心是头像菜单的独立入口，只有本次实际注册了该页面才保留。
  if (hasProfile && !menus.some((item) => item.path === '/profile')) {
    collect([{ path: '/profile', name: $t('page.auth.profile') }]);
  }
  return result;
}

export function defaultQuickNavChoices(presets: QuickNavPresetView[]): QuickNavChoice[] {
  const available = presets.map((preset) => preset.presetId);
  const ids = defaultQuickNavPresetIds.filter((id) => available.includes(id));
  return [...new Set([...ids, ...available])].slice(0, HOME_QUICK_NAV_SLOTS);
}

export function quickNavSlots(
  choices: QuickNavChoice[],
  presets: QuickNavPresetView[],
): QuickNavSlot[] {
  return Array.from({ length: HOME_QUICK_NAV_SLOTS }, (_, i) => {
    const choice = choices[i];
    if (!choice) return { title: '' };
    const custom = typeof choice === 'object' ? choice : null;
    const id = typeof choice === 'string' ? choice : choice.presetId;
    const path = custom?.url ? quickNavSlotPath(custom) : normalizeInternalPath(typeof id === 'string' ? id : '');
    const preset = presets.find((item) =>
      custom?.url ? item.url === path : item.presetId === id || item.url === path,
    );
    if (!preset || custom?.comingSoon || custom?.external || custom?.disabled) {
      return { title: '', disabled: true };
    }
    return {
      ...preset,
      title: custom?.title || preset.title,
      subtitle: custom?.subtitle ?? preset.subtitle,
    };
  });
}

/** 好书推荐「阅读摘录」固定外链（B 站） */
export const HOME_FEATURED_READ_URL =
  'https://www.bilibili.com/video/BV1GJ411x7h7/?spm_id_from=333.337.search-card.all.click';

export function getHomeFeaturedPick() {
  return {
    title: $t('page.home.featuredTitle'),
    author: $t('page.home.featuredAuthor'),
    quote: $t('page.home.featuredQuote'),
    likes: 128,
  };
}

export interface HomeScheduleItem {
  id: string;
  subtitle?: string;
  time: string;
  title: string;
}

export const homeScheduleByDate: Record<string, HomeScheduleItem[]> = {};

export const homePlatformTips = [
  'page.home.tip1',
  'page.home.tip2',
  'page.home.tip3',
] as const;

export function normalizeInternalPath(input: string): string {
  const trimmed = input.trim();
  if (!trimmed || /^https?:\/\//i.test(trimmed) || trimmed.startsWith('//')) {
    return '';
  }
  const path = (trimmed.startsWith('/') ? trimmed : `/${trimmed}`).replace(/\/+$/, '');
  return path === '/antibody-assay' ? '/discovery/synthesis-progress' : path;
}

export function loadUserStartPagePath(): string | null {
  try {
    const raw = localStorage.getItem(HOME_START_PAGE_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { path?: string };
    const path = normalizeInternalPath(String(parsed?.path ?? ''));
    return path || null;
  } catch {
    /* 本地存储不可用时不使用自定义起始页。 */
  }
  return null;
}

export function saveUserStartPagePath(path: string | null) {
  try {
    if (!path) {
      localStorage.removeItem(HOME_START_PAGE_STORAGE_KEY);
      return;
    }
    localStorage.setItem(
      HOME_START_PAGE_STORAGE_KEY,
      JSON.stringify({ path: normalizeInternalPath(path) }),
    );
  } catch {
    /* 本地存储不可用不影响当前起始页。 */
  }
}

export function canAccessStartPath(
  path: string,
  hasAccessByCodes: (codes: string[]) => boolean,
): boolean {
  const target = normalizeInternalPath(path);
  if (!pagePaths.has(target)) return false;
  return canAccessRoutePath(
    target,
    accessRoutes,
    hasAccessByCodes,
    getCachedFeatureFilter(),
  );
}

export function resolveUserStartPath(
  serverHomePath: string | undefined,
  hasAccessByCodes: (codes: string[]) => boolean,
): string {
  const fallback = serverHomePath || preferences.app.defaultHomePath;
  const custom = loadUserStartPagePath();
  if (!custom) return fallback;
  // 首次登录时开关尚未加载，先走首页，守卫生成授权菜单后会重新解析偏好。
  if (!getCachedFeatureFilter() && custom !== '/profile' && custom !== '/home') return fallback;
  if (!canAccessStartPath(custom, hasAccessByCodes)) return fallback;
  return custom;
}

/** 快捷导航格子对应的站内路径（外链/占位/即将上线返回 null） */
export function quickNavSlotPath(slot: QuickNavSlot): string | null {
  if (slot.comingSoon || slot.disabled) return null;
  const url = typeof slot.url === 'string' ? slot.url.trim() : '';
  if (!url || slot.external || /^https?:\/\//i.test(url) || url.startsWith('//')) {
    return null;
  }
  const path = normalizeInternalPath(url);
  return path || null;
}

export function createAccessChecker(
  accessCodes: string[],
): (codes: string[]) => boolean {
  const set = new Set(accessCodes);
  return (codes: string[]) => codes.some((code) => set.has(code));
}

export function getHomeGreeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return $t('page.home.greetingMorning');
  if (hour < 18) return $t('page.home.greetingAfternoon');
  return $t('page.home.greetingEvening');
}

/** 模拟数据随语言切换自动更新。 */
export function useHomeLocalizedMocks() {
  const announcements = computed(() => {
    void preferences.app.locale;
    return getHomeAnnouncements();
  });
  const messages = computed(() => {
    void preferences.app.locale;
    return getHomeMessages();
  });
  const featuredPick = computed(() => {
    void preferences.app.locale;
    return getHomeFeaturedPick();
  });
  return { announcements, featuredPick, messages };
}
