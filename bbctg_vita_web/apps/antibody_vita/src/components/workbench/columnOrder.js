const MIN_COLUMN_WIDTH = 40
const MAX_COLUMN_WIDTH = 1200

/** 个人设置的列字体颜色，只给固定色板；样式见 WorkbenchDataTable 的 wb-text-*。 */
export const COLUMN_TEXT_COLORS = [
  { value: 'red', label: '红' },
  { value: 'orange', label: '橙' },
  { value: 'green', label: '绿' },
  { value: 'blue', label: '蓝' },
  { value: 'purple', label: '紫' },
]
const TEXT_COLOR_VALUES = new Set(COLUMN_TEXT_COLORS.map((item) => item.value))

export function columnTextClass(color) {
  return TEXT_COLOR_VALUES.has(color) ? `wb-text-colored wb-text-${color}` : ''
}

function sanitizeColors(colors) {
  const result = {}
  if (!colors || typeof colors !== 'object') return result
  for (const [key, value] of Object.entries(colors)) {
    if (key && TEXT_COLOR_VALUES.has(value)) result[key] = value
  }
  return result
}

function applyPlaceAfter(ordered, placeAfter) {
  let next = ordered
  for (const [key, anchor] of Object.entries(placeAfter || {})) {
    if (!key || !anchor || key === anchor) continue
    const from = next.findIndex((column) => column.key === key)
    const at = next.findIndex((column) => column.key === anchor)
    if (from < 0 || at < 0 || from === at + 1) continue
    const copy = [...next]
    const [column] = copy.splice(from, 1)
    const anchorAt = copy.findIndex((item) => item.key === anchor)
    copy.splice(anchorAt + 1, 0, column)
    next = copy
  }
  return next
}

export function createColumnOrder(
  storageKey,
  defaultColumns,
  { pinFirstKey, pinLastKey, defaultHidden = [], placeMissingAfter = {}, placeAfter = {} } = {},
) {
  function isPinned(key) {
    return key === pinFirstKey || key === pinLastKey
  }

  function applyPins(ordered) {
    const next = [...ordered]
    if (pinFirstKey) {
      const index = next.findIndex((column) => column.key === pinFirstKey)
      if (index > 0) next.unshift(...next.splice(index, 1))
    }
    if (pinLastKey) {
      const index = next.findIndex((column) => column.key === pinLastKey)
      if (index >= 0 && index < next.length - 1) {
        next.push(...next.splice(index, 1))
      }
    }
    return next
  }

  function merge(cachedKeys) {
    const remaining = new Map(defaultColumns.map((column) => [column.key, column]))
    const ordered = []
    for (const key of cachedKeys || []) {
      const column = remaining.get(String(key || ''))
      if (!column) continue
      ordered.push(column)
      remaining.delete(column.key)
    }
    // 缓存里没有的新列默认追加到末尾。placeMissingAfter 指定锚点时，锚点已经排进去就贴在它右边。
    for (const column of defaultColumns) {
      if (!remaining.has(column.key)) continue
      const anchor = placeMissingAfter[column.key]
      const at = anchor ? ordered.findIndex((item) => item.key === anchor) : -1
      if (at >= 0) ordered.splice(at + 1, 0, column)
      else ordered.push(column)
      remaining.delete(column.key)
    }
    // placeAfter 把已有列贴到锚点右边，其余已保存顺序不动。
    return applyPins(applyPlaceAfter(ordered, placeAfter))
  }

  function move(columns, fromKey, toKey) {
    if (!fromKey || fromKey === toKey || isPinned(fromKey) || isPinned(toKey)) {
      return columns
    }
    const next = [...columns]
    const from = next.findIndex((column) => column.key === fromKey)
    const to = next.findIndex((column) => column.key === toKey)
    if (from < 0 || to < 0) return columns
    const [column] = next.splice(from, 1)
    next.splice(to, 0, column)
    return applyPins(next)
  }

  function readStore() {
    try {
      const raw = JSON.parse(localStorage.getItem(storageKey) || 'null')
      if (Array.isArray(raw)) return { order: raw, hidden: undefined, widths: {} }
      if (raw && typeof raw === 'object') {
        return {
          order: Array.isArray(raw.order) ? raw.order : (Array.isArray(raw.keys) ? raw.keys : []),
          hidden: Array.isArray(raw.hidden) ? raw.hidden : undefined,
          widths: sanitizeWidths(raw.widths),
          colors: sanitizeColors(raw.colors),
        }
      }
    } catch {
      /* 本地设置不可读时使用默认列配置。 */
    }
    return null
  }

  function write(store) {
    try {
      localStorage.setItem(storageKey, JSON.stringify(store))
    } catch {
      /* 持久化失败不影响当前列配置。 */
    }
  }

  function sanitizeWidths(widths) {
    const result = {}
    if (!widths || typeof widths !== 'object') return result
    const known = new Set(defaultColumns.map((column) => column.key))
    for (const [key, value] of Object.entries(widths)) {
      const width = Math.round(Number(value))
      if (known.has(key) && width >= MIN_COLUMN_WIDTH) {
        result[key] = Math.min(width, MAX_COLUMN_WIDTH)
      }
    }
    return result
  }

  function sanitizeHidden(hidden) {
    const known = new Set(defaultColumns.map((column) => column.key))
    return [...new Set(
      (hidden || [])
        .map((key) => String(key || ''))
        .filter((key) => key && known.has(key) && !isPinned(key)),
    )]
  }

  function load() {
    return merge(readStore()?.order || [])
  }

  function hiddenKeys(store) {
    if (!store) return sanitizeHidden(defaultHidden)
    const seen = new Set((store.order || []).map((key) => String(key || '')))
    const storedHidden = sanitizeHidden(store.hidden || [])
    const unseen = sanitizeHidden(defaultHidden).filter((key) => !seen.has(key))
    return sanitizeHidden([...storedHidden, ...unseen])
  }

  function loadHidden() {
    return hiddenKeys(readStore())
  }

  function loadWidths() {
    return readStore()?.widths || {}
  }

  function loadColors() {
    return readStore()?.colors || {}
  }

  // 工作台一次恢复整份偏好，Excel 仍可按需单独读列宽或共用的颜色。
  function loadPreferences() {
    const store = readStore()
    return {
      orderedColumns: merge(store?.order),
      hiddenKeys: hiddenKeys(store),
      columnWidths: store?.widths || {},
      columnColors: store?.colors || {},
    }
  }

  function save(columns, hidden, colors) {
    const stored = readStore()
    write({
      order: (columns || []).map((column) => column.key),
      hidden: sanitizeHidden(
        hidden !== undefined ? hidden : (Array.isArray(stored?.hidden) ? stored.hidden : defaultHidden),
      ),
      widths: stored?.widths || {},
      colors: colors === undefined ? stored?.colors || {} : sanitizeColors(colors),
    })
  }

  // 只调了列宽或颜色时不写 order/hidden，免得把默认列序和显示字段固化下来。
  function saveWidth(key, width) {
    const stored = readStore()
    write({ ...stored, widths: sanitizeWidths({ ...stored?.widths, [key]: width }) })
  }

  function saveColors(colors) {
    write({ ...readStore(), colors: sanitizeColors(colors) })
  }

  function clear() {
    try {
      localStorage.removeItem(storageKey)
    } catch {
      /* 清理失败不影响恢复默认列配置。 */
    }
  }

  return { clear, load, loadColors, loadHidden, loadPreferences, loadWidths, merge, move, save, saveColors, saveWidth }
}
