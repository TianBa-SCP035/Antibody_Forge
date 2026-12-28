import assert from 'node:assert/strict'
import { readdirSync } from 'node:fs'
import { registerHooks } from 'node:module'
import { join } from 'node:path'
import test from 'node:test'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { createMemoryHistory, createRouter } from 'vue-router'

const { canAccessRoutePath } = await import('./routeAccess.ts')
const { setCachedFeatureFilter } = await import('./featureFilter.ts')

const modulesDir = fileURLToPath(new URL('./routes/modules', import.meta.url))
const moduleFiles = readdirSync(modulesDir).filter((file) => file.endsWith('.ts')).sort()
const allRoutes = []
for (const file of moduleFiles) {
  const mod = await import(pathToFileURL(join(modulesDir, file)).href)
  if (Array.isArray(mod.default)) {
    allRoutes.push(...mod.default)
  }
}

function checker(codes) {
  const set = new Set(codes)
  return (required) => required.some((code) => set.has(code))
}

test('已有起始路径按路由 meta.authority 精确校验权限', () => {
  const cases = [
    ['/serum/workbench', 'serum.page.workbench'],
    ['/serum/list', 'serum.page.list'],
    ['/serum/titer-orders', 'serum.page.titer_order'],
    ['/serum/blocking', 'serum.page.titer_order'],
    ['/serum/blocking/detail', 'serum.page.titer_order'],
    ['/discovery/workbench', 'discovery.page.workbench'],
    ['/discovery/phage', 'discovery.page.phage'],
    ['/discovery/ngs', 'discovery.page.ngs'],
    ['/antibody-assay', 'discovery.page.synthesis_progress'],
    ['/discovery/synthesis-progress', 'discovery.page.synthesis_progress'],
    ['/discovery/flow-pending', 'discovery.page.synthesis_progress'],
    ['/discovery/package-stats', 'discovery.page.package_stats'],
    ['/discovery/affinity-detection', 'discovery.page.affinity_detection'],
    ['/discovery/flow-detection', 'discovery.page.flow_detection'],
    ['/cell-line-order', 'discovery.page.synthesis_progress'],
    ['/molecular-cell/library-construction', 'molecular.page.library'],
    ['/molecular-cell/library-construction/result', 'molecular.page.library_detail'],
    ['/molecular-cell/cell-checkout', 'molecular.cell_checkout.manage'],
    ['/molecular-cell/library-inbound', 'molecular.library_inbound.manage'],
    ['/molecular-cell/primer-library', 'molecular.page.primer'],
    ['/molecular-cell/transfection', 'molecular.page.transfection'],
    ['/molecular-cell/transfection/proteins', 'molecular.page.transfection'],
    ['/mega-automation/flow-work-orders', 'mega.page.flow_work_order'],
    ['/mega-automation/flow-work-orders/sync-records', 'mega.page.flow_work_order'],
    ['/atlas/targets', 'atlas.page.target_library'],
  ]

  for (const [path, requiredCode] of cases) {
    assert.equal(canAccessRoutePath(path, allRoutes, checker([])), false, `${path} should deny empty permissions`)
    assert.equal(canAccessRoutePath(path, allRoutes, checker(['unrelated.code'])), false, `${path} should deny unrelated permissions`)
    assert.equal(canAccessRoutePath(path, allRoutes, checker([requiredCode])), true, `${path} should allow ${requiredCode}`)
    assert.equal(canAccessRoutePath(`${path}?tab=1`, allRoutes, checker([requiredCode])), true, `${path} with query should allow ${requiredCode}`)
  }
})

test('阻断详情与列表共用权限、菜单开关和页签，不生成新菜单或按 id 拆分实例', () => {
  const routes = allRoutes.find(route => route.name === 'Serum').children
  const list = routes.find(route => route.path === '/serum/blocking')
  const detail = routes.find(route => route.path === '/serum/blocking/detail')
  assert.equal(detail.name, 'SerumBlockingDetail')
  assert.equal(detail.meta.hideInMenu, true)
  assert.equal(detail.meta.keepAlive, true)
  assert.equal(detail.meta.fullPathKey, false)
  assert.equal(detail.meta.tabGroup, list.meta.tabGroup)
  assert.equal(detail.meta.activePath, list.path)
  assert.deepEqual(detail.meta.authority, list.meta.authority)
  assert.equal(detail.meta.featureCode, list.meta.featureCode)
  const access = checker(['serum.page.titer_order'])
  for (const code of ['menu.serum', 'menu.serum.titer_order']) {
    const features = {
      stateMap: new Map([[code, { code, enabled: false, visible: true }]]),
      treatMissingFeatureAsHidden: false,
    }
    assert.equal(canAccessRoutePath(`${detail.path}?id=3`, allRoutes, access, features), false)
  }
})

test('跨模块入口允许对应的动作权限进入目标页', () => {
  assert.equal(
    canAccessRoutePath(
      '/molecular-cell/cell-checkout',
      allRoutes,
      checker(['molecular.library.cell_checkout.review']),
    ),
    true,
  )
  assert.equal(
    canAccessRoutePath(
      '/molecular-cell/cell-checkout',
      allRoutes,
      checker(['molecular.mrna.checkout.review']),
    ),
    true,
  )
  assert.equal(
    canAccessRoutePath(
      '/molecular-cell/cell-checkout',
      allRoutes,
      checker(['molecular.total_admin']),
    ),
    true,
  )
  assert.equal(
    canAccessRoutePath(
      '/molecular-cell/cell-checkout',
      allRoutes,
      checker(['molecular.page.cell_checkout']),
    ),
    false,
  )
  assert.equal(
    canAccessRoutePath(
      '/molecular-cell/library-inbound',
      allRoutes,
      checker(['molecular.page.library']),
    ),
    false,
  )
  assert.equal(
    canAccessRoutePath(
      '/molecular-cell/library-inbound',
      allRoutes,
      checker(['molecular.total_admin']),
    ),
    true,
  )
  assert.equal(
    canAccessRoutePath('/serum/detail', allRoutes, checker(['serum.page.detail'])),
    true,
  )
  assert.equal(
    canAccessRoutePath('/serum/titer', allRoutes, checker(['serum.page.titer'])),
    true,
  )
  assert.equal(
    canAccessRoutePath('/serum/cell', allRoutes, checker(['serum.page.cell'])),
    true,
  )
})

test('/system 路由权限来自 system.ts 的路由记录', () => {
  const userPermCodes = [
    'system.page.user',
    'system.page.role',
    'system.page.permission',
    'system.page.operation_log',
  ]
  for (const code of userPermCodes) {
    assert.equal(canAccessRoutePath('/system/user-permission', allRoutes, checker([code])), true)
    assert.equal(canAccessRoutePath('/system', allRoutes, checker([code])), true)
  }
  assert.equal(canAccessRoutePath('/system/user-permission', allRoutes, checker(['system.page.feature'])), false)
  assert.equal(canAccessRoutePath('/system/features', allRoutes, checker(['system.page.feature'])), true)
  assert.equal(canAccessRoutePath('/system', allRoutes, checker(['system.page.feature'])), true)
  assert.equal(canAccessRoutePath('/system', allRoutes, checker([])), false)
})

test('细胞系构建各页单独授权，父级和子级菜单开关同时生效', () => {
  const pages = [['order', 'orders'], ['inventory', 'inventory'], ['query', 'query'], ['plasmid_library', 'plasmid-library']]
  const root = '/cell-line-construction'
  const flags = ['menu.cell_line', ...pages.map(([key]) => `menu.cell_line.${key}`)]
  const features = (disabled) => ({
    stateMap: new Map(flags.map(code => [code, { code, enabled: code !== disabled, visible: true }])),
    treatMissingFeatureAsHidden: true,
  })
  assert.equal(canAccessRoutePath(root, allRoutes, checker([])), false)
  for (const [key, path] of pages) {
    const access = checker([`cell_line.page.${key}`])
    assert.equal(canAccessRoutePath(root, allRoutes, access), true)
    assert.equal(canAccessRoutePath(`${root}/${path}`, allRoutes, checker([])), false)
    assert.equal(canAccessRoutePath(`${root}/${path}`, allRoutes, checker(['cell_line.order.create'])), false)
    assert.equal(canAccessRoutePath(`${root}/${path}`, allRoutes, access, features('menu.cell_line')), false)
    for (const [other, child] of pages) {
      assert.equal(canAccessRoutePath(`${root}/${child}`, allRoutes, access, features()), key === other)
      assert.equal(canAccessRoutePath(`${root}/${path}`, allRoutes, access, features(`menu.cell_line.${other}`)), key !== other)
    }
  }
})

test('无 authority 的公开路由与未知路径可访问', () => {
  assert.equal(canAccessRoutePath('/home', allRoutes, checker([])), true)
  assert.equal(canAccessRoutePath('/profile', allRoutes, checker([])), true)
  assert.equal(canAccessRoutePath('/custom/unknown', allRoutes, checker([])), true)
})

test('祖先路由的 authority 与子路由一并校验', () => {
  const mockRoutes = [
    {
      path: '/parent',
      meta: { authority: ['parent.view'] },
      children: [
        {
          path: '/parent/child',
          meta: { authority: ['child.view'] },
        },
      ],
    },
  ]
  assert.equal(canAccessRoutePath('/parent/child', mockRoutes, checker(['child.view'])), false)
  assert.equal(canAccessRoutePath('/parent/child', mockRoutes, checker(['parent.view', 'child.view'])), true)
})

test('抗体发现与抗体检测分栏排序，旧链接与占位页不另开菜单', async () => {
  const { filterRouteTree } = await import('./featureFilter.ts')
  const discovery = allRoutes.find((route) => route.name === 'Discovery')
  const detection = allRoutes.find((route) => route.name === 'AntibodyDetection')
  assert.equal(allRoutes.find(route => route.path === '/serum').meta.title, '小鼠免疫')
  assert.equal(discovery.meta.title, '抗体发现')
  assert.equal(detection.meta.title, '抗体检测')
  assert.ok(discovery.meta.order < detection.meta.order)
  assert.ok(!allRoutes.some(route => ['/antibody-assay', '/cell-line-order'].includes(route.path)))
  const filtered = filterRouteTree(
    [discovery, detection],
    new Map([
      ['menu.discovery', { code: 'menu.discovery', enabled: true, visible: true, sort_order: 15 }],
      ['menu.discovery.workbench', { code: 'menu.discovery.workbench', enabled: true, visible: true, sort_order: 5 }],
      ['menu.discovery.legacy_workbench', { code: 'menu.discovery.legacy_workbench', enabled: true, visible: true, sort_order: 6 }],
      ['menu.discovery.phage', { code: 'menu.discovery.phage', enabled: true, visible: true, sort_order: 7 }],
      ['menu.discovery.ngs', { code: 'menu.discovery.ngs', enabled: true, visible: true, sort_order: 15 }],
      ['menu.antibody_detection', { code: 'menu.antibody_detection', enabled: true, visible: true, sort_order: 20 }],
      ['menu.discovery.synthesis_progress', { code: 'menu.discovery.synthesis_progress', enabled: true, visible: true, sort_order: 10 }],
      ['menu.discovery.package_stats', { code: 'menu.discovery.package_stats', enabled: true, visible: true, sort_order: 11 }],
      ['menu.discovery.affinity_detection', { code: 'menu.discovery.affinity_detection', enabled: true, visible: true, sort_order: 12 }],
      ['menu.discovery.flow_detection', { code: 'menu.discovery.flow_detection', enabled: true, visible: true, sort_order: 13 }],
    ]),
    true,
  )
  const titles = group => group.children.filter(c => !c.meta.hideInMenu)
    .sort((a, b) => a.meta.order - b.meta.order).map(c => c.meta.title)
  assert.deepEqual(titles(filtered[0]), ['发现工作台', '发现旧工作台', '噬菌体', 'NGS测序'])
  assert.deepEqual(titles(filtered[1]), ['合成与验证', '分包统计', '亲和力检测', '流式检测'])
  const children = filtered[1].children
  assert.equal(canAccessRoutePath('/discovery', allRoutes, checker(['discovery.page.package_stats'])), false)
  assert.equal(canAccessRoutePath('/antibody-detection', allRoutes, checker(['discovery.page.ngs'])), false)
  assert.equal(canAccessRoutePath('/antibody-detection', allRoutes, checker(['discovery.page.package_stats'])), true)
  assert.equal(canAccessRoutePath('/discovery/package-stats', allRoutes, checker(['discovery.page.package_stats'])), true)
  assert.equal(canAccessRoutePath('/discovery/package-stats', allRoutes, checker(['discovery.page.ngs'])), false)
  assert.equal(children.find(c => c.path === '/antibody-assay').redirect, '/discovery/synthesis-progress')
  const synthesis = children.find(c => c.name === 'DiscoverySynthesisProgress')
  const pending = children.find(c => c.name === 'DiscoveryFlowPending')
  assert.equal(synthesis.props?.flowPending, undefined)
  assert.equal(pending.props.flowPending, true)
  assert.deepEqual(pending.meta.authority, synthesis.meta.authority)
  assert.equal(pending.meta.featureCode, synthesis.meta.featureCode)
  assert.equal(pending.meta.activePath, synthesis.path)
  const access = checker(['discovery.page.synthesis_progress'])
  for (const code of ['menu.antibody_detection', 'menu.discovery.synthesis_progress']) {
    const features = {
      stateMap: new Map([[code, { code, enabled: false, visible: true }]]),
      treatMissingFeatureAsHidden: false,
    }
    for (const path of ['/antibody-assay', '/discovery/synthesis-progress', '/discovery/flow-pending', '/cell-line-order']) {
      assert.equal(canAccessRoutePath(path, allRoutes, access, features), false, `${code} -> ${path}`)
    }
  }
  assert.equal(
    canAccessRoutePath('/cell-line-order', allRoutes, checker(['discovery.page.workbench'])),
    false,
  )
})

test('抗体检测：开关和角色筛完没有子项则隐藏，有分包统计时保留入口并改指向该页', async () => {
  const { filterRouteTree } = await import('./featureFilter.ts')
  const detection = allRoutes.find(route => route.name === 'AntibodyDetection')
  // 只解析工作区别名，实际执行路由筛选和侧栏菜单生成。
  const hooks = registerHooks({
    resolve(id, context, next) {
      if (id !== '@vben-core/shared/utils') return next(id, context)
      return { shortCircuit: true, url: new URL('../../../../packages/@core/base/shared/src/utils/tree.ts', import.meta.url).href }
    },
  })
  try {
    const { generateRoutesByFrontend } = await import('../../../../packages/utils/src/helpers/generate-routes-frontend.ts')
    const { generateMenus } = await import('../../../../packages/utils/src/helpers/generate-menus.ts')
    const flags = new Map([['menu.discovery.synthesis_progress', { enabled: false, visible: true }]])
    async function menuFor(role) {
      const routes = await generateRoutesByFrontend(filterRouteTree([detection], flags, false), [role])
      const router = createRouter({ history: createMemoryHistory(), routes })
      return { menus: generateMenus(routes, router), router }
    }
    assert.deepEqual((await menuFor('discovery.page.synthesis_progress')).menus, [])
    const { menus, router } = await menuFor('discovery.page.package_stats')
    assert.deepEqual(menus.map(menu => menu.path), ['/antibody-detection'])
    assert.deepEqual(menus[0].children.map(menu => menu.path), ['/discovery/package-stats'])
    assert.equal(router.resolve(menus[0].path).matched.at(-1).redirect, '/discovery/package-stats')
    for (const kind of ['affinity', 'flow']) {
      const role = `discovery.page.${kind}_detection`
      const path = `/discovery/${kind}-detection`
      const result = await menuFor(role)
      assert.deepEqual(result.menus[0].children.map(menu => menu.path), [path])
      assert.equal(result.router.resolve('/antibody-detection').matched.at(-1).redirect, path)
      assert.equal(Boolean(result.router.resolve(path).meta.previewOnly), kind === 'flow')
      assert.equal(canAccessRoutePath('/discovery/flow-pending', allRoutes, checker([role])), false)
      flags.set(`menu.discovery.${kind}_detection`, { enabled: false, visible: true })
      assert.deepEqual((await menuFor(role)).menus, [])
      flags.delete(`menu.discovery.${kind}_detection`)
    }
  } finally {
    hooks.deregister()
  }
})

test('抗体发现和抗体检测独立开关，关闭一栏不影响另一栏的原地址', () => {
  const access = checker(['discovery.page.ngs', 'discovery.page.package_stats', 'discovery.page.synthesis_progress'])
  for (const code of ['menu.discovery', 'menu.antibody_detection']) {
    const features = {
      stateMap: new Map([[code, { code, enabled: true, visible: false }]]),
      treatMissingFeatureAsHidden: false,
    }
    assert.equal(canAccessRoutePath('/discovery/ngs', allRoutes, access, features), code !== 'menu.discovery')
    for (const path of ['/discovery/package-stats', '/discovery/synthesis-progress', '/antibody-assay']) {
      assert.equal(canAccessRoutePath(path, allRoutes, access, features), code !== 'menu.antibody_detection')
    }
  }
})

test('噬菌体和发现工作台的查看权限、子菜单开关相互独立', () => {
  const phage = checker(['discovery.page.phage'])
  const workbench = checker(['discovery.page.workbench', 'discovery.workbench.edit'])
  const canOpen = (path, access, disabled) => canAccessRoutePath(path, allRoutes, access, {
    stateMap: new Map(['menu.discovery', 'menu.discovery.workbench', 'menu.discovery.phage']
      .map(code => [code, { code, enabled: code !== disabled, visible: true }])),
    treatMissingFeatureAsHidden: true,
  })
  assert.equal(canOpen('/discovery/phage', workbench), false)
  assert.equal(canOpen('/discovery/phage', checker(['discovery.phage.create'])), false)
  assert.equal(canOpen('/discovery/workbench', phage), false)
  assert.equal(canOpen('/discovery/phage', phage, 'menu.discovery.workbench'), true)
  assert.equal(canOpen('/discovery/workbench', workbench, 'menu.discovery.phage'), true)
  assert.equal(canOpen('/discovery/phage', phage, 'menu.discovery.phage'), false)
  assert.equal(canOpen('/discovery/phage', phage, 'menu.discovery'), false)
})

test('featureCode 过滤与路由生成的过滤行为一致', () => {
  const disabledChild = new Map([
    ['menu.serum', { code: 'menu.serum', enabled: true, visible: true }],
    ['menu.serum.workbench', { code: 'menu.serum.workbench', enabled: false, visible: true }],
  ])
  assert.equal(
    canAccessRoutePath('/serum/workbench', allRoutes, checker(['serum.page.workbench']), {
      stateMap: disabledChild,
      treatMissingFeatureAsHidden: false,
    }),
    false,
  )
  assert.equal(
    canAccessRoutePath('/serum/list', allRoutes, checker(['serum.page.list']), {
      stateMap: disabledChild,
      treatMissingFeatureAsHidden: false,
    }),
    true,
  )

  const hiddenParent = new Map([
    ['menu.serum', { code: 'menu.serum', enabled: true, visible: false }],
    ['menu.serum.list', { code: 'menu.serum.list', enabled: true, visible: true }],
  ])
  assert.equal(
    canAccessRoutePath('/serum/list', allRoutes, checker(['serum.page.list']), {
      stateMap: hiddenParent,
      treatMissingFeatureAsHidden: false,
    }),
    false,
  )

  assert.equal(
    canAccessRoutePath('/serum/list', allRoutes, checker(['serum.page.list']), {
      stateMap: new Map(),
      treatMissingFeatureAsHidden: true,
    }),
    false,
  )
})

test('首页起始路径校验走路由记录与缓存的功能开关', async () => {
  globalThis.__TEST_ACCESS_ROUTES__ = allRoutes
  const { canAccessStartPath } = await import('#/views/Home/home-data')
  setCachedFeatureFilter(
    new Map([
      ['menu.serum', { code: 'menu.serum', enabled: true, visible: true }],
      ['menu.serum.workbench', { code: 'menu.serum.workbench', enabled: false, visible: true }],
      ['menu.serum.list', { code: 'menu.serum.list', enabled: true, visible: true }],
    ]),
    false,
  )
  assert.equal(canAccessStartPath('/serum/workbench', checker(['serum.page.workbench'])), false)
  assert.equal(canAccessStartPath('/serum/list', checker(['serum.page.list'])), true)
  assert.equal(canAccessStartPath('/serum/list', checker([])), false)
  assert.equal(canAccessStartPath('/home', checker([])), true)
})
