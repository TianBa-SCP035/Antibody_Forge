import type { RouteRecordRaw } from 'vue-router';

const DISCOVERY_WORKBENCH_TAB_GROUP = '/discovery/workbench';
const DISCOVERY_LEGACY_TAB_GROUP = '/discovery/legacy-workbench';
const DISCOVERY_NGS_TAB_GROUP = '/discovery/ngs';
const DISCOVERY_SYNTHESIS_TAB_GROUP = '/discovery/synthesis-progress';
const DISCOVERY_FLOW_PENDING_TAB_GROUP = '/discovery/flow-pending';

const routes: RouteRecordRaw[] = [
  {
    meta: {
      authority: ['discovery.page.workbench', 'discovery.page.legacy_workbench', 'discovery.page.ngs', 'discovery.page.synthesis_progress'],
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
        name: 'DiscoverySynthesisProgress',
        path: '/discovery/synthesis-progress',
        component: () => import('#/views/Discovery/synthesis/SynthesisProgress.vue'),
        meta: {
          authority: ['discovery.page.synthesis_progress'],
          featureCode: 'menu.discovery.synthesis_progress',
          fullPathKey: false,
          icon: 'lucide:list-checks',
          keepAlive: true,
          order: 10,
          tabGroup: DISCOVERY_SYNTHESIS_TAB_GROUP,
          title: '合成与验证',
        },
      },
      {
        name: 'DiscoveryFlowPending',
        path: '/discovery/flow-pending',
        component: () => import('#/views/Discovery/synthesis/SynthesisProgress.vue'),
        meta: {
          authority: ['discovery.page.synthesis_progress'],
          featureCode: 'menu.discovery.synthesis_progress',
          fullPathKey: false,
          icon: 'lucide:waves',
          keepAlive: true,
          order: 12,
          tabGroup: DISCOVERY_FLOW_PENDING_TAB_GROUP,
          title: '流式待检测',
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
