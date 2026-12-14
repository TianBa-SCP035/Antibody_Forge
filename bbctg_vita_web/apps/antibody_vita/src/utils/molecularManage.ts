import { hasAccessCode } from '#/utils/accessCode'

/** 总管理杨静。在职工号，不看显示名。超级管理员不算模块管理人。 */
export const TOTAL_ADMIN_JOB_NO = 'BJ1404'

function isTotalAdmin(userInfo: any): boolean {
  return String(userInfo?.jobNo || userInfo?.job_no || '').trim() === TOTAL_ADMIN_JOB_NO
}

function isSuperuser(userInfo: any): boolean {
  return Boolean(userInfo?.isSuperuser || userInfo?.is_superuser)
}

export function canManageModule(userInfo: any, code: string): boolean {
  return canHold(userInfo, code)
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

export const INBOUND_MANAGE = 'molecular.library_inbound.manage'
export const CHECKOUT_MANAGE = 'molecular.cell_checkout.manage'
export const LIBRARY_CHECKOUT_REVIEW = 'molecular.library.cell_checkout.review'
export const MRNA_REVIEW = 'molecular.mrna.checkout.review'
export const CHECKOUT_HOLDERS = [
  CHECKOUT_MANAGE,
  LIBRARY_CHECKOUT_REVIEW,
  MRNA_REVIEW,
] as const
const HOLDER_MENU_CODES = new Set([INBOUND_MANAGE, ...CHECKOUT_HOLDERS])

/** 组装进菜单的身份。超级管理员剥掉这两页的码；总管理工号补上身份标记。 */
export function routeAccessRoles(userInfo: any, accessCodes: string[] = []): string[] {
  const roles = new Set([
    ...(userInfo?.roles ?? []),
    ...(userInfo?.accessCodes ?? []),
    ...accessCodes,
  ])
  if (isSuperuser(userInfo)) HOLDER_MENU_CODES.forEach((code) => roles.delete(code))
  roles.delete(TOTAL_ADMIN_MENU_MARK)
  if (isTotalAdmin(userInfo)) roles.add(TOTAL_ADMIN_MENU_MARK)
  return [...roles]
}
