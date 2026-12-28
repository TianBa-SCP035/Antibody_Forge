import type { RouteRecordRaw } from 'vue-router';

/** 任一子页有查看权限时显示细胞系构建，各页面使用独立开关。 */
const routes: RouteRecordRaw[] = [
  {
    name: 'CellLineConstruction',
    path: '/cell-line-construction',
    redirect: '/cell-line-construction/orders',
    meta: {
      authority: ['cell_line.page.order', 'cell_line.page.inventory', 'cell_line.page.query', 'cell_line.page.plasmid_library'],
      featureCode: 'menu.cell_line',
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
          authority: ['cell_line.page.order'],
          featureCode: 'menu.cell_line.order',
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
          authority: ['cell_line.page.inventory'],
          featureCode: 'menu.cell_line.inventory',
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
          authority: ['cell_line.page.query'],
          featureCode: 'menu.cell_line.query',
          icon: 'lucide:search',
          keepAlive: true,
          previewOnly: true,
          order: 15,
          title: '细胞查询',
        },
      },
      {
        name: 'CellLinePlasmidLibrary',
        path: '/cell-line-construction/plasmid-library',
        component: () =>
          import('#/views/CellLineConstruction/CellLinePlasmidLibrary.vue'),
        meta: {
          authority: ['cell_line.page.plasmid_library'],
          featureCode: 'menu.cell_line.plasmid_library',
          icon: 'lucide:database',
          keepAlive: true,
          previewOnly: true,
          order: 20,
          title: '质粒库数据',
        },
      },
    ],
  },
];

export default routes;
