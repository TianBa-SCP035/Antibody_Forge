import type { RouteRecordRaw } from 'vue-router';

/** 所有登录用户均可进入细胞系构建，不按角色或功能开关过滤。 */
const routes: RouteRecordRaw[] = [
  {
    name: 'CellLineConstruction',
    path: '/cell-line-construction',
    redirect: '/cell-line-construction/orders',
    meta: {
      icon: 'lucide:flask-conical',
      order: 55,
      title: '细胞系构建',
    },
    children: [
      {
        name: 'CellLineOrders',
        path: '/cell-line-construction/orders',
        component: () =>
          import('#/views/CellLineConstruction/CellLineOrders.vue'),
        meta: {
          icon: 'lucide:shopping-cart',
          keepAlive: true,
          order: 5,
          title: '细胞下单',
        },
      },
      {
        name: 'CellLineInventory',
        path: '/cell-line-construction/inventory',
        component: () =>
          import('#/views/CellLineConstruction/CellLineInventory.vue'),
        meta: {
          icon: 'lucide:warehouse',
          keepAlive: true,
          previewOnly: true,
          order: 10,
          title: '细胞盘库',
        },
      },
      {
        name: 'CellLineQuery',
        path: '/cell-line-construction/query',
        component: () =>
          import('#/views/CellLineConstruction/CellLineQuery.vue'),
        meta: {
          icon: 'lucide:search',
          keepAlive: true,
          previewOnly: true,
          order: 15,
          title: '细胞查询',
        },
      },
    ],
  },
];

export default routes;
