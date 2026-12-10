let pendingSynthesisOrderId = ''

/** 别的页面跳到合成与验证前记下要定位的系统单号，进页或切回时取走一次。 */
export function rememberSynthesisFocus(orderId) {
  pendingSynthesisOrderId = String(orderId || '').trim()
}

export function hasSynthesisFocus() {
  return Boolean(pendingSynthesisOrderId)
}

export function takeSynthesisFocus() {
  const orderId = pendingSynthesisOrderId
  pendingSynthesisOrderId = ''
  return orderId
}
