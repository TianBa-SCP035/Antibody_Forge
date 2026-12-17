import { hasAccessCode } from '#/utils/accessCode'

/** 总管理杨静。在职工号，不看显示名。超级管理员不算模块管理人。 */
export const TOTAL_ADMIN_JOB_NO = 'BJ1404'

function isTotalAdmin(userInfo: any): boolean {
  return String(userInfo?.jobNo || userInfo?.job_no || '').trim() === TOTAL_ADMIN_JOB_NO
}

export function isSuperuser(userInfo: any): boolean {
  return Boolean(userInfo?.isSuperuser || userInfo?.is_superuser)
}

export function canManageModule(userInfo: any, code: string): boolean {
  return canHold(userInfo, code)
}

/** 对应 require_managed_view，只用于查询入口和预览。 */
export function canViewManaged(userInfo: any, ...codes: string[]): boolean {
  return isSuperuser(userInfo) || canHold(userInfo, ...codes)
}

/** 总管理工号放行。超级管理员不放行。其余看有没有其中任一码。 */
export function canHold(userInfo: any, ...codes: string[]): boolean {
  return isTotalAdmin(userInfo) || canReviewAsHolder(userInfo, ...codes)
}

/** 对应 require_holder(..., include_total_admin=False)，审核动作需实际持码。 */
export function canReviewAsHolder(userInfo: any, ...codes: string[]): boolean {
  return !isSuperuser(userInfo) && hasAccessCode(userInfo, ...codes)
}

/** 菜单里给总管理工号用的身份标记，不是权限码。 */
export const TOTAL_ADMIN_MENU_MARK = `job.${TOTAL_ADMIN_JOB_NO}`

export const INBOUND_VIEW = 'molecular.library_inbound.view'
export const CELL_CHECKOUT_VIEW = 'molecular.cell_checkout.view'
export const MRNA_CHECKOUT_VIEW = 'molecular.mrna.checkout.view'
export const INBOUND_MANAGE = 'molecular.library_inbound.manage'
export const CHECKOUT_MANAGE = 'molecular.cell_checkout.manage'
export const LIBRARY_CHECKOUT_REVIEW = 'molecular.library.cell_checkout.review'
export const MRNA_REVIEW = 'molecular.mrna.checkout.review'
export const INBOUND_READ = [INBOUND_VIEW, INBOUND_MANAGE] as const
export const CELL_CHECKOUT_READ = [CELL_CHECKOUT_VIEW, LIBRARY_CHECKOUT_REVIEW, CHECKOUT_MANAGE] as const
export const MRNA_CHECKOUT_READ = [MRNA_CHECKOUT_VIEW, MRNA_REVIEW, CHECKOUT_MANAGE] as const
export const CHECKOUT_READ = [...new Set([...CELL_CHECKOUT_READ, ...MRNA_CHECKOUT_READ])]
const HOLDER_MENU_CODES = [INBOUND_MANAGE, CHECKOUT_MANAGE, LIBRARY_CHECKOUT_REVIEW, MRNA_REVIEW]

/** 超管按查看码进入这两页，不能用全码冒充管理人、审核人。 */
export function routeAccessRoles(userInfo: any, accessCodes: string[] = []): string[] {
  const roles = new Set([
    ...(userInfo?.roles ?? []),
    ...(userInfo?.accessCodes ?? []),
    ...accessCodes,
  ])
  // 独立站入口只认本次用户信息中的显式授权，不能沿用刷新前缓存的权限码。
  if (!hasAccessCode(userInfo, 'system.page.lingxi')) roles.delete('system.page.lingxi')
  if (isSuperuser(userInfo)) {
    HOLDER_MENU_CODES.forEach((code) => roles.delete(code))
    for (const code of [INBOUND_VIEW, CELL_CHECKOUT_VIEW, MRNA_CHECKOUT_VIEW]) roles.add(code)
  }
  roles.delete(TOTAL_ADMIN_MENU_MARK)
  if (isTotalAdmin(userInfo)) roles.add(TOTAL_ADMIN_MENU_MARK)
  return [...roles]
}
