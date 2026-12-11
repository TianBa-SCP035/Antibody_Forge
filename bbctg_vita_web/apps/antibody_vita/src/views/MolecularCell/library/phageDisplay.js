/** 噬菌体展示：库容是临时算出来写进现有文本列，交接前核对必填。 */

const PHAGE_HANDOFF_FIELDS = [
  ['library_code', '建库编号'],
  ['rna_location', 'RNA位置'],
  ['cdna_location', 'cDNA位置'],
  ['library_location', '文库位置'],
  ['initial_library_size', '初始库容'],
  ['effective_library_size', '有效库容'],
  ['qc_result', '质检结论'],
  ['qc_owner', '质检人'],
  ['notebook_no', '实验记录本号'],
]

export function phageHandoffGaps(row) {
  return PHAGE_HANDOFF_FIELDS
    .filter(([key]) => !String(row?.[key] ?? '').trim())
    .map(([, label]) => label)
}

export function hasInitialLibrarySize(value) {
  return parseLibrarySize(value) !== null
}

export function parseLibrarySize(value) {
  const raw = String(value ?? '').trim().replace(/,/g, '')
  if (!raw) return null
  const scientific = /^([+-]?\d+(?:\.\d+)?)[eE]([+-]?\d+)$/.exec(raw)
  if (scientific) {
    const parsed = Number(scientific[1]) * 10 ** Number(scientific[2])
    return Number.isFinite(parsed) ? parsed : null
  }
  if (/^[+-]?\d+(?:\.\d+)?$/.test(raw)) {
    const parsed = Number(raw)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

export function formatLibrarySize(value) {
  if (!Number.isFinite(value)) return ''
  if (value === 0) return '0'
  if (value < 0) return ''
  const match = /^(\d(?:\.\d+)?)e([+-]\d+)$/i.exec(value.toExponential(2))
  if (!match) return ''
  const coef = match[1].replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')
  const power = Number(match[2])
  const sign = power < 0 ? '-' : '+'
  return `${coef}E${sign}${String(Math.abs(power)).padStart(2, '0')}`
}

function readCount(value, label) {
  const text = String(value ?? '').trim()
  if (!/^\d+(?:\.\d+)?$/.test(text)) return { error: `${label}要是非负数` }
  return { value: Number(text) }
}

/** 1.1×(A_n+0.1×A_{n-1})/2×3.1×10^(n+1)，从左到右乘除。 */
export function initialLibrarySize(plate, current, previous) {
  const plateText = String(plate ?? '').trim()
  if (!/^\d+$/.test(plateText)) return { error: '板号要是非负整数' }
  const currentCount = readCount(current, '这一板菌落数')
  if (currentCount.error) return currentCount
  const previousCount = readCount(previous, '上一板菌落数')
  if (previousCount.error) return previousCount
  const plateNo = Number(plateText)
  const value = 1.1 * (currentCount.value + 0.1 * previousCount.value) / 2 * 3.1 * 10 ** (plateNo + 1)
  const text = formatLibrarySize(value)
  if (!text) return { error: '算不出初始库容' }
  return { text }
}

export function effectiveLibrarySize(initialText, rateText) {
  const initial = parseLibrarySize(initialText)
  if (initial == null) return { error: '初始库容不是数，没法算有效库容' }
  const rateRaw = String(rateText ?? '').trim()
  if (!/^\d+(?:\.\d+)?$/.test(rateRaw)) return { error: '连接率按小数填，0.8 表示 80%' }
  const rate = Number(rateRaw)
  if (!(rate > 0 && rate <= 1)) return { error: '连接率填 0 到 1 之间的小数（不含 0），0.8 表示 80%' }
  const text = formatLibrarySize(initial * rate)
  if (!text) return { error: '算不出有效库容' }
  return { text }
}
