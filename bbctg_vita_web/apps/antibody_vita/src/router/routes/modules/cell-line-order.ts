import type { RouteRecordRaw } from 'vue-router';

const routes: RouteRecordRaw[] = [
  {
    name: 'CellLineOrder',
    path: '/cell-line-order',
    component: () => import('#/views/common/UnopenedPage.vue'),
    meta: {
      // 顶层一个入口。沿用合成与验证的页面权限，不新登记开关。
      authority: ['discovery.page.synthesis_progress'],
      icon: 'lucide:hexagon',
      keepAlive: true,
      order: 40,
      title: '细胞系下单',
    },
  },
];

export default routes;
