import assert from 'node:assert/strict'
import test from 'node:test'

import { canHold, canReviewAsHolder, CHECKOUT_HOLDERS, INBOUND_MANAGE, MRNA_REVIEW, routeAccessRoles, TOTAL_ADMIN_MENU_MARK } from '../utils/molecularManage.ts'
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
  const children = [{ path: '/molecular-cell/lnp-order' }, { path: '/molecular-cell/lnp-weekly' }]
  const parent = { path: '/molecular-cell/lnp', children }
  const other = { path: '/other', badge: 'NEW' }
  paintUnread([parent, other], { lnp_order: 3, mrna_library: 11, lnp_weekly: 2 })
  assert.equal(parent.badge, '5')
  assert.equal(children[0].badge, '3')
  assert.equal(other.badge, 'NEW')
  paintUnread([parent], {})
  for (const menu of [parent, ...children]) {
    assert.equal(menu.badge, undefined)
    assert.equal(menu.badgeType, undefined)
    assert.equal(menu.badgeVariants, undefined)
  }
})

test('路由、入口和审核动作区分管理人、总管理与超管', () => {
  for (const user of [
    { job_no: ' BJ1404 ' },
    { isSuperuser: true, accessCodes: [...CHECKOUT_HOLDERS, INBOUND_MANAGE] },
    { roles: [TOTAL_ADMIN_MENU_MARK], accessCodes: [] },
    { accessCodes: [MRNA_REVIEW] },
    { accessCodes: [INBOUND_MANAGE] },
  ]) {
    const roles = routeAccessRoles(user)
    const check = (codes) => codes.some((code) => roles.includes(code))
    assert.equal(canAccessRoutePath('/molecular-cell/library-inbound', routes, check), canHold(user, INBOUND_MANAGE))
    assert.equal(canAccessRoutePath('/molecular-cell/cell-checkout', routes, check), canHold(user, ...CHECKOUT_HOLDERS))
    assert.equal(canReviewAsHolder(user, MRNA_REVIEW), user.accessCodes?.[0] === MRNA_REVIEW)
  }
})
