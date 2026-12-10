/** 合成列表负责人色块。空名字不上色；「无人问津」固定橙色，不进下面的调色板。同名稳定同色。 */
const UNCLAIMED_OWNER = '无人问津'
const TONES = Object.freeze([
  'rose',
  'teal',
  'blue',
  'violet',
  'green',
  'indigo',
  'cyan',
  'fuchsia',
  'sky',
  'crimson',
  'emerald',
  'purple',
  'lime',
])

export function ownerChipTone(value) {
  const name = String(value ?? '').trim()
  if (!name) return ''
  if (name === UNCLAIMED_OWNER) return 'unclaimed'
  let hash = 2166136261
  for (let i = 0; i < name.length; i += 1) {
    hash ^= name.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  return TONES[(hash >>> 0) % TONES.length]
}
