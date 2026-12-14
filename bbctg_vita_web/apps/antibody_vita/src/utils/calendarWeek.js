// 按本地日历取日期，不用 toISOString，避免零点换到前一天。
export function isoDate(day) {
  const month = String(day.getMonth() + 1).padStart(2, '0')
  const date = String(day.getDate()).padStart(2, '0')
  return `${day.getFullYear()}-${month}-${date}`
}

export function mondayOf(day) {
  const date = new Date(day.getFullYear(), day.getMonth(), day.getDate())
  date.setDate(date.getDate() + 1 - (date.getDay() || 7))
  return date
}

function parseDate(iso) {
  const [year, month, day] = String(iso || '').slice(0, 10).split('-').map(Number)
  if (!year || !month || !day) return null
  const date = new Date(year, month - 1, day)
  return date.getFullYear() === year && date.getMonth() === month - 1 && date.getDate() === day ? date : null
}

export function mondayKey(iso) {
  const date = parseDate(iso)
  return date ? isoDate(mondayOf(date)) : ''
}

export function weekRangeLabel(iso, separator = '/') {
  const start = parseDate(iso)
  if (!start) return String(iso || '')
  const end = new Date(start)
  end.setDate(end.getDate() + 6)
  const label = (date) => `${date.getMonth() + 1}${separator}${date.getDate()}`
  return `${label(start)}-${label(end)}`
}
