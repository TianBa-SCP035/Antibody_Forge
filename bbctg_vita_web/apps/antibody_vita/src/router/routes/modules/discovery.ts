import type { RouteRecordRaw } from 'vue-router';

const DISCOVERY_WORKBENCH_TAB_GROUP = '/discovery/workbench';
const DISCOVERY_LEGACY_TAB_GROUP = '/discovery/legacy-workbench';
const DISCOVERY_NGS_TAB_GROUP = '/discovery/ngs';
const SYNTHESIS_PATH = '/discovery/synthesis-progress';
const SYNTHESIS_ACCESS = {
  authority: ['discovery.page.synthesis_progress'],
  featureCode: 'menu.discovery.synthesis_progress',
};

const routes: RouteRecordRaw[] = [
  {
    meta: {
      authority: [
        'discovery.page.workbench',
        'discovery.page.phage',
        'discovery.page.legacy_workbench',
        'discovery.page.ngs',
      ],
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
        component: () => import('#/views/Discovery/phage/PhageList.vue'),
        meta: {
          authority: ['discovery.page.phage'],
          featureCode: 'menu.discovery.phage',
          fullPathKey: false,
          icon: 'lucide:hexagon',
          keepAlive: true,
          order: 7,
          tabGroup: '/discovery/phage',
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
          icon: 'lucide:dna',
          keepAlive: true,
          order: 15,
          tabGroup: DISCOVERY_NGS_TAB_GROUP,
          title: 'NGS测序',
        },
      },
    ],
  },
  {
    meta: {
      authority: [
        ...SYNTHESIS_ACCESS.authority,
        'discovery.page.package_stats',
        'discovery.page.affinity_detection',
        'discovery.page.flow_detection',
      ],
      featureCode: 'menu.antibody_detection',
      icon: 'lucide:test-tubes',
      order: 20,
      title: '抗体检测',
    },
    name: 'AntibodyDetection',
    path: '/antibody-detection',
    redirect: SYNTHESIS_PATH,
    children: [
      {
        name: 'DiscoverySynthesisProgress',
        path: SYNTHESIS_PATH,
        component: () => import('#/views/Discovery/synthesis/SynthesisProgress.vue'),
        meta: {
          ...SYNTHESIS_ACCESS,
          fullPathKey: false,
          icon: 'lucide:list-checks',
          keepAlive: true,
          order: 10,
          tabGroup: SYNTHESIS_PATH,
          title: '合成与验证',
        },
      },
      {
        name: 'DiscoveryPackageStats',
        path: '/discovery/package-stats',
        component: () => import('#/views/Discovery/packageStats/PackageStats.vue'),
        meta: {
          authority: ['discovery.page.package_stats'],
          featureCode: 'menu.discovery.package_stats',
          fullPathKey: false,
          icon: 'lucide:package',
          keepAlive: true,
          order: 11,
          tabGroup: '/discovery/package-stats',
          title: '分包统计',
        },
      },
      {
        name: 'DiscoveryAffinityDetection',
        path: '/discovery/affinity-detection',
        component: () => import('#/views/Discovery/affinityDetection/AffinityDetectionList.vue'),
        meta: {
          authority: ['discovery.page.affinity_detection'],
          featureCode: 'menu.discovery.affinity_detection',
          icon: 'lucide:magnet',
          order: 12,
          title: '亲和力检测',
        },
      },
      {
        name: 'DiscoveryFlowDetection',
        path: '/discovery/flow-detection',
        component: () => import('#/views/common/UnopenedPage.vue'),
        meta: {
          authority: ['discovery.page.flow_detection'],
          featureCode: 'menu.discovery.flow_detection',
          icon: 'lucide:waves',
          order: 13,
          previewOnly: true,
          title: '流式检测',
        },
      },
      {
        name: 'DiscoveryFlowPending',
        path: '/discovery/flow-pending',
        component: () => import('#/views/Discovery/synthesis/SynthesisProgress.vue'),
        props: { flowPending: true },
        meta: {
          ...SYNTHESIS_ACCESS,
          activePath: SYNTHESIS_PATH,
          fullPathKey: false,
          hideInMenu: true,
          icon: 'lucide:waves',
          keepAlive: true,
          tabGroup: '/discovery/flow-pending',
          title: '流式待检测',
        },
      },
      // 兼容已有收藏，不为旧分组或尚未开放的占位页生成菜单。
      {
        name: 'AntibodyAssay',
        path: '/antibody-assay',
        redirect: SYNTHESIS_PATH,
        meta: { ...SYNTHESIS_ACCESS, hideInMenu: true, title: '合成与验证' },
      },
      {
        name: 'CellLineOrder',
        path: '/cell-line-order',
        component: () => import('#/views/common/UnopenedPage.vue'),
        meta: { ...SYNTHESIS_ACCESS, hideInMenu: true, title: '细胞系下单' },
      },
    ],
  },
];

export default routes;
