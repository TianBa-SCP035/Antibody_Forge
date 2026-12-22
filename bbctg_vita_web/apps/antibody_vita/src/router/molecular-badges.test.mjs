import assert from 'node:assert/strict'
import test from 'node:test'

import {
  canHold, canReviewAsHolder, canViewManaged, CELL_CHECKOUT_READ, CELL_CHECKOUT_VIEW,
  CHECKOUT_MANAGE, CHECKOUT_READ, INBOUND_MANAGE, INBOUND_READ, INBOUND_VIEW,
  LIBRARY_CHECKOUT_REVIEW, MRNA_CHECKOUT_READ, MRNA_CHECKOUT_VIEW, MRNA_REVIEW,
  routeAccessRoles, TOTAL_ADMIN_PERMISSION,
} from '../utils/molecularManage.ts'
import { paintUnread, unreadKey } from './molecular-badges.ts'
import { canAccessRoutePath } from './routeAccess.ts'
import routes from './routes/modules/molecular-cell.ts'

test('真实菜单键来自功能开关，不为父级和详情页登记未读', () => {
  assert.equal(unreadKey('/molecular-cell/library-inbound'), 'library_inbound')
  assert.equal(unreadKey('/molecular-cell/library-construction'), 'library')
  assert.equal(unreadKey('/molecular-cell/cell-checkout'), 'cell_checkout')
  assert.equal(unreadKey('/molecular-cell/library-construction/result'), undefined)
  assert.equal(unreadKey('/molecular-cell/transfection/proteins'), undefined)
  assert.equal(unreadKey('/molecular-cell/lnp'), undefined)
})

test('父级只汇总可见子菜单，计数消失时清掉旧角标，不改其他菜单', () => {
  const children = [
    { path: '/molecular-cell/lnp-order' },
    { path: '/molecular-cell/mrna-library' },
    { path: '/molecular-cell/lnp-weekly' },
  ]
  const parent = { path: '/molecular-cell/lnp', children }
  const other = { path: '/other', badge: 'NEW' }
  const hidden = { path: '/molecular-cell/library-construction' }
  paintUnread([parent, other, hidden], {
    lnp_order: 3, mrna_library: 11, lnp_weekly: 2, library: 8, primer: 4,
  })
  assert.equal(parent.badge, '5')
  assert.equal(children[0].badge, '3')
  assert.equal(children[1].badge, undefined)
  assert.equal(children[2].badge, '2')
  assert.equal(hidden.badge, undefined)
  assert.equal(other.badge, 'NEW')
  paintUnread([parent], {})
  for (const menu of [parent, ...children]) {
    assert.equal(menu.badge, undefined)
    assert.equal(menu.badgeType, undefined)
    assert.equal(menu.badgeVariants, undefined)
  }
})

test('没有未读和未读数不变的菜单不会重复写入，变化时只更新对应角标', () => {
  const empty = Object.freeze({ path: '/molecular-cell/group-a' })
  const stable = Object.freeze({
    path: '/molecular-cell/lnp-order', badge: '3', badgeType: 'normal', badgeVariants: 'destructive',
  })
  const updated = { path: '/molecular-cell/lnp-weekly' }
  paintUnread([empty, stable, updated], { lnp_order: 3, lnp_weekly: 1 })
  assert.equal(updated.badge, '1')
})

test('路由、入口和审核动作区分管理人、总管理与超管', () => {
  for (const user of [
    { accessCodes: [TOTAL_ADMIN_PERMISSION] },
    { isSuperuser: true, accessCodes: [...CHECKOUT_READ, INBOUND_MANAGE, TOTAL_ADMIN_PERMISSION] },
    { is_superuser: true },
    { accessCodes: [CELL_CHECKOUT_VIEW] },
    { accessCodes: [MRNA_CHECKOUT_VIEW] },
    { accessCodes: [INBOUND_VIEW] },
    { job_no: ' BJ1404 ', accessCodes: [] },
    { accessCodes: [MRNA_REVIEW] },
    { accessCodes: [INBOUND_MANAGE] },
  ]) {
    const roles = routeAccessRoles(user)
    const check = (codes) => codes.some((code) => roles.includes(code))
    assert.equal(canAccessRoutePath('/molecular-cell/library-inbound', routes, check), canViewManaged(user, ...INBOUND_READ))
    assert.equal(canAccessRoutePath('/molecular-cell/cell-checkout', routes, check), canViewManaged(user, ...CHECKOUT_READ))
    assert.equal(canReviewAsHolder(user, MRNA_REVIEW), user.accessCodes?.[0] === MRNA_REVIEW)
  }
})

test('只读分区独立，超管全码不提供审核和管理人身份', () => {
  for (const [code, cell, mrna] of [
    [CELL_CHECKOUT_VIEW, true, false], [MRNA_CHECKOUT_VIEW, false, true],
    [INBOUND_VIEW, false, false], [CHECKOUT_MANAGE, true, true],
  ]) {
    const user = { accessCodes: [code] }
    assert.equal(canViewManaged(user, ...CELL_CHECKOUT_READ), cell)
    assert.equal(canViewManaged(user, ...MRNA_CHECKOUT_READ), mrna)
    assert.equal(canReviewAsHolder(user, LIBRARY_CHECKOUT_REVIEW, MRNA_REVIEW), false)
  }
  const admin = { isSuperuser: true, accessCodes: [...CHECKOUT_READ, ...INBOUND_READ] }
  assert.equal(canHold(admin, CHECKOUT_MANAGE, INBOUND_MANAGE), false)
  assert.equal(canReviewAsHolder(admin, LIBRARY_CHECKOUT_REVIEW, MRNA_REVIEW), false)
  assert.deepEqual(routeAccessRoles(admin).sort(), [CELL_CHECKOUT_VIEW, MRNA_CHECKOUT_VIEW, INBOUND_VIEW].sort())
})
