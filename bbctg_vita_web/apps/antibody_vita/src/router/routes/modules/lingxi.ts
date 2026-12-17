import type { RouteRecordRaw } from 'vue-router';

const routes: RouteRecordRaw[] = [
  {
    name: 'Lingxi',
    path: '/lingxi',
    component: () => import('#/views/System/Lingxi.vue'),
    meta: {
      authority: ['system.page.lingxi'],
      featureCode: 'menu.lingxi',
      icon: 'lucide:external-link',
      keepAlive: false,
      order: 85,
      previewOnly: true, // 只作为侧栏入口，不占用 Vita 首页快捷位或起始页。
      title: '灵汐',
    },
  },
];

export default routes;
