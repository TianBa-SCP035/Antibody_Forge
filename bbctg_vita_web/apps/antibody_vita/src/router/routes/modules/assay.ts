import type { RouteRecordRaw } from 'vue-router';

const DISCOVERY_SYNTHESIS_TAB_GROUP = '/discovery/synthesis-progress';
const DISCOVERY_FLOW_PENDING_TAB_GROUP = '/discovery/flow-pending';

const routes: RouteRecordRaw[] = [
  {
    meta: {
      // 不新登记开关。没登记的 featureCode 会把整组藏掉。子页仍用原来的合成开关。
      authority: ['discovery.page.synthesis_progress'],
      icon: 'lucide:flask-conical',
      order: 20,
      title: '抗体检测',
    },
    name: 'AntibodyAssay',
    path: '/antibody-assay',
    redirect: '/discovery/synthesis-progress',
    children: [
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
          hideInMenu: true,
          icon: 'lucide:waves',
          keepAlive: true,
          order: 12,
          tabGroup: DISCOVERY_FLOW_PENDING_TAB_GROUP,
          title: '流式待检测',
        },
      },
    ],
  },
];

export default routes;
