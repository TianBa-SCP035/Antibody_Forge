import { hasAccessCode } from '#/utils/accessCode'

/** 总管理杨静。在职工号，不看显示名。超级管理员不算模块管理人。 */
export const TOTAL_ADMIN_JOB_NO = 'BJ1404'

export function canManageModule(userInfo: any, code: string): boolean {
  if (!userInfo || typeof userInfo !== 'object') return false
  const job = String(userInfo.jobNo || userInfo.job_no || '').trim()
  if (job === TOTAL_ADMIN_JOB_NO) return true
  if (userInfo.isSuperuser || userInfo.is_superuser) return false
  return hasAccessCode(userInfo, code)
}

/** 总管理工号放行。超级管理员不放行。其余看有没有其中任一码。 */
export function canHold(userInfo: any, ...codes: string[]): boolean {
  if (!userInfo || typeof userInfo !== 'object') return false
  const job = String(userInfo.jobNo || userInfo.job_no || '').trim()
  if (job === TOTAL_ADMIN_JOB_NO) return true
  if (userInfo.isSuperuser || userInfo.is_superuser) return false
  return hasAccessCode(userInfo, ...codes)
}

/** 菜单里给总管理工号用的身份标记，不是权限码。 */
export const TOTAL_ADMIN_MENU_MARK = `job.${TOTAL_ADMIN_JOB_NO}`

const HOLDER_MENU_CODES = [
  'molecular.library_inbound.manage',
  'molecular.cell_checkout.manage',
  'molecular.library.cell_checkout.review',
  'molecular.mrna.checkout.review',
]

/** 组装进菜单的身份。超级管理员剥掉这两页的码；总管理工号补上身份标记。 */
export function routeAccessRoles(userInfo: any, accessCodes: string[] = []): string[] {
  const codes = [
    ...(userInfo?.roles ?? []),
    ...(userInfo?.accessCodes ?? []),
    ...accessCodes,
  ]
  const superuser = Boolean(userInfo?.isSuperuser || userInfo?.is_superuser)
  const stripped = superuser
    ? codes.filter((code) => !HOLDER_MENU_CODES.includes(code))
    : codes
  const job = String(userInfo?.jobNo || userInfo?.job_no || '').trim()
  if (job === TOTAL_ADMIN_JOB_NO && !stripped.includes(TOTAL_ADMIN_MENU_MARK)) {
    return [...stripped, TOTAL_ADMIN_MENU_MARK]
  }
  return stripped
}
