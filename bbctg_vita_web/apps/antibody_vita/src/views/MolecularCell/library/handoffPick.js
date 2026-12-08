/** 发现台交接按钮是否可点。筛选方式为空时四行都可选；有筛选方式时只开放对应行。Beacon+达普打板还要同时标达普和 Beacon。 */
export function handoffPickOpen(methodNames, rowMethod, pickId) {
  const names = Array.isArray(methodNames) ? methodNames : []
  if (!names.length) return true
  if (!names.includes(rowMethod)) return false
  if (pickId !== 'both-plate') return true
  return names.includes('达普') && names.includes('Beacon')
}
