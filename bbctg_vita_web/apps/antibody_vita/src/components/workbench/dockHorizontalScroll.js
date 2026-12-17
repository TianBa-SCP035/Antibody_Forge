/** 分子与细胞工作台列表的横向滚动条：贴在当前视野下沿，表尾已在视野里时贴在表下沿。 */
export const DOCK_HSCROLL_BAR = 10
export const DOCK_HSCROLL_GAP = 2
export const DOCK_HSCROLL_IDLE = 800
const MIN_TRACK = 48
const MIN_THUMB = 24

function clips(value) {
  return value === 'auto' || value === 'scroll' || value === 'hidden' || value === 'clip'
}

/** 从表格外侧的滚动/裁切祖先算出当前视野。不把表内部的滚动层算进去。 */
export function visibleClipRect(startEl, view) {
  const win = view || (typeof window === 'undefined' ? null : window)
  const clip = {
    top: 0,
    left: 0,
    bottom: win?.innerHeight || 0,
    right: win?.innerWidth || 0,
  }
  if (!win || !startEl) return clip
  let node = startEl.parentElement || null
  const body = win.document?.body || null
  while (node && node !== body) {
    const style = win.getComputedStyle?.(node)
    if (style && clips(style.overflowY)) {
      const rect = node.getBoundingClientRect()
      clip.top = Math.max(clip.top, rect.top)
      clip.bottom = Math.min(clip.bottom, rect.bottom)
    }
    if (style && clips(style.overflowX)) {
      const rect = node.getBoundingClientRect()
      clip.left = Math.max(clip.left, rect.left)
      clip.right = Math.min(clip.right, rect.right)
    }
    node = node.parentElement || null
  }
  return clip
}

/** 横条外框。表比视野长时贴视野下沿，表尾已在视野里时贴表下沿。 */
export function dockHorizontalFrame(table, clip, bar = DOCK_HSCROLL_BAR, gap = DOCK_HSCROLL_GAP) {
  if (!table || !clip) return null
  const left = Math.max(table.left, clip.left)
  const right = Math.min(table.right, clip.right)
  const width = right - left
  if (width < MIN_TRACK) return null
  const visibleTop = Math.max(table.top, clip.top)
  const visibleBottom = Math.min(table.bottom, clip.bottom)
  if (visibleBottom - visibleTop < bar + gap) return null
  return {
    top: Math.round(visibleBottom - bar - gap),
    left: Math.round(left),
    width: Math.round(width),
  }
}

/** 没有横向溢出时返回 null，调用方继续用表格自己的滚动条。 */
export function horizontalThumb(scrollWidth, clientWidth, scrollLeft, trackWidth, minThumb = MIN_THUMB) {
  const width = Number(scrollWidth) || 0
  const client = Number(clientWidth) || 0
  const track = Number(trackWidth) || 0
  const max = width - client
  if (max <= 1 || track < MIN_TRACK) return null
  const thumbWidth = Math.min(track, Math.max(minThumb, Math.round(track * client / width)))
  const room = Math.max(0, track - thumbWidth)
  const left = room === 0 ? 0 : Math.round(Math.min(max, Math.max(0, Number(scrollLeft) || 0)) / max * room)
  return { width: thumbWidth, left }
}

export function scrollLeftFromThumb(scrollWidth, clientWidth, trackWidth, thumbWidth, thumbLeft) {
  const max = (Number(scrollWidth) || 0) - (Number(clientWidth) || 0)
  const room = (Number(trackWidth) || 0) - (Number(thumbWidth) || 0)
  if (max <= 0 || room <= 0) return 0
  const left = Math.min(room, Math.max(0, Number(thumbLeft) || 0))
  return left / room * max
}
