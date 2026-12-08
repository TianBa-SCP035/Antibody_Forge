/** 合成与验证操作列的「下单」：只有改造单，并且有下单权限，才显示。 */
export function showGroupAPlaceButton(row, hasPermission) {
  return Boolean(hasPermission && row?.id && String(row.order_kind || '').trim() === '改造')
}
