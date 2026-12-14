const DASHES = new Set(['-', '—', '－', '–', '―', '﹣'])

function isDash(text) {
  return text.length > 0 && [...text].every((char) => DASHES.has(char))
}

/** 每周页和下单列表、详情的 LNP定容体积只改显示。空和横线仍是空；已带 ug/ul 的保持；纯数字/数字才补单位。 */
export function showPrepVolume(value) {
  if (value == null) return '—'
  const text = String(value)
  const trimmed = text.trim()
  if (!trimmed || isDash(trimmed)) return '—'
  if (/^\d+(?:\.\d+)?ug\/\d+(?:\.\d+)?ul$/.test(trimmed)) return trimmed
  const bare = trimmed.match(/^(\d+(?:\.\d+)?)\s*\/\s*(\d+(?:\.\d+)?)$/)
  if (bare) return `${bare[1]}ug/${bare[2]}ul`
  return text
}
