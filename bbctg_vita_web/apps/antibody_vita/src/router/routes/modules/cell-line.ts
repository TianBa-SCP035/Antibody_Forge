import type { RouteRecordRaw } from 'vue-router';

/**
 * 细胞系构建：本期仅前端列表骨架，暂不挂 authority / featureCode，登录用户默认可见。
 * 后端权限与功能开关就绪后再登记并补上 meta。
 */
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
          order: 15,
          title: '细胞查询',
        },
      },
    ],
  },
];

export default routes;
