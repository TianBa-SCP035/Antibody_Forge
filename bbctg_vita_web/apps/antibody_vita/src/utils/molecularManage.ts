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
