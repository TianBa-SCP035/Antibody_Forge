import type { RouteRecordRaw } from 'vue-router';

const DISCOVERY_WORKBENCH_TAB_GROUP = '/discovery/workbench';
const DISCOVERY_LEGACY_TAB_GROUP = '/discovery/legacy-workbench';
const DISCOVERY_PHAGE_TAB_GROUP = '/discovery/phage';
const DISCOVERY_NGS_TAB_GROUP = '/discovery/ngs';

const routes: RouteRecordRaw[] = [
  {
    meta: {
      authority: ['discovery.page.workbench', 'discovery.page.legacy_workbench', 'discovery.page.ngs'],
      featureCode: 'menu.discovery',
      icon: 'lucide:microscope',
      order: 15,
      title: '抗体发现',
    },
    name: 'Discovery',
    path: '/discovery',
    redirect: '/discovery/workbench',
    children: [
      {
        name: 'DiscoveryWorkbench',
        path: '/discovery/workbench',
        component: () => import('#/views/Discovery/workbench/DiscoveryWorkbench.vue'),
        meta: {
          authority: ['discovery.page.workbench'],
          featureCode: 'menu.discovery.workbench',
          fullPathKey: false,
          icon: 'lucide:layout-dashboard',
          keepAlive: true,
          order: 5,
          tabGroup: DISCOVERY_WORKBENCH_TAB_GROUP,
          title: '发现工作台',
        },
      },
      {
        name: 'DiscoveryLegacyWorkbench',
        path: '/discovery/legacy-workbench',
        component: () => import('#/views/Discovery/legacy/LegacyWorkbench.vue'),
        meta: {
          authority: ['discovery.page.legacy_workbench'],
          featureCode: 'menu.discovery.legacy_workbench',
          fullPathKey: false,
          icon: 'lucide:archive',
          keepAlive: true,
          order: 6,
          tabGroup: DISCOVERY_LEGACY_TAB_GROUP,
          title: '发现旧工作台',
        },
      },
      {
        name: 'DiscoveryPhage',
        path: '/discovery/phage',
        component: () => import('#/views/common/UnopenedPage.vue'),
        meta: {
          authority: ['discovery.page.workbench'],
          featureCode: 'menu.discovery.workbench',
          fullPathKey: false,
          icon: 'lucide:atom',
          keepAlive: true,
          order: 7,
          // 和发现工作台共用开关，排序号本来会写成 5，把这一页插到两个工作台中间。
          orderPinned: true,
          tabGroup: DISCOVERY_PHAGE_TAB_GROUP,
          title: '噬菌体',
        },
      },
      {
        name: 'DiscoveryNgs',
        path: '/discovery/ngs',
        component: () => import('#/views/Discovery/ngs/NgsList.vue'),
        meta: {
          authority: ['discovery.page.ngs'],
          featureCode: 'menu.discovery.ngs',
          fullPathKey: false,
          hideInMenu: true,
          icon: 'lucide:dna',
          keepAlive: true,
          order: 15,
          tabGroup: DISCOVERY_NGS_TAB_GROUP,
          title: 'NGS测序',
        },
      },
    ],
  },
];

export default routes;
