export const MAX_BYTES = 500 * 1024 * 1024

// 在拖放事件结束前取得入口，避免浏览器清空 DataTransfer。
export function captureDrop(transfer) {
  const items = Array.from(transfer.items || [], item => item.webkitGetAsEntry?.() || item.getAsFile?.()).filter(Boolean)
  return items.length ? items : Array.from(transfer.files || [])
}

export function splitSelection(entries) {
  const archives = []
  const loose = []
  for (const entry of entries) {
    if (!entry.isDirectory && !entry.webkitRelativePath && /\.(zip|rar)$/i.test(entry.name)) {
      archives.push([entry])
    } else {
      loose.push(entry)
    }
  }
  if (loose.length) archives.push(loose)
  return archives
}

export async function scanFiles(entries, report, signal) {
  const rows = []
  const seen = new Set()
  let bytes = 0
  let skipped = 0
  const folder = entries.some(entry => entry.isDirectory || entry.webkitRelativePath)
  async function visit(entry, prefix = '') {
    signal.throwIfAborted()
    if (entry.isDirectory) {
      if (entry.name === '__MACOSX') return
      const reader = entry.createReader()
      while (true) {
        const batch = await new Promise((ok, fail) => reader.readEntries(ok, fail))
        if (!batch.length) break
        for (const child of batch) await visit(child, prefix + entry.name + '/')
      }
      return
    }
    const file = entry.isFile ? await new Promise((ok, fail) => entry.file(ok, fail)) : entry
    const path = prefix ? prefix + file.name : file.webkitRelativePath || file.name
    if (file.name.startsWith('.') || file.name === 'Thumbs.db' || path.includes('__MACOSX/')) {
      skipped++
      return
    }
    if (!file.size) throw new Error(path + ' 是空文件')
    if (file.name.length > 255 || path.split('/').some(x => !x || x === '..' || x === '.' || /[:\\]/.test(x))) {
      throw new Error('文件路径无效：' + path)
    }
    const key = path.toLowerCase()
    if (seen.has(key)) throw new Error('文件路径重复：' + path)
    seen.add(key)
    if (rows.length >= 3000) throw new Error('每批最多 3000 个文件，请分批上传')
    bytes += file.size
    if (bytes > MAX_BYTES) throw new Error('文件总大小超过 500 MB，请分批上传')
    rows.push({ file, path })
    report(rows.length, bytes)
  }
  for (const item of entries) await visit(item)
  if (!rows.length) throw new Error('没有可上传的文件')
  const root = rows[0].path.split('/')[0]
  const singleRoot = folder && rows.every(row => row.path.startsWith(root + '/'))
  return { rows, skipped, pack: folder || rows.length > 1, name: singleRoot ? root : '测序文件' }
}

// 目标是包内目录。选择同名文件夹时只取内容，避免 B/B；其余保留相对层级。
export function planSupplement(batch, target, existing) {
  const known = new Set(existing.map(path => path.toLowerCase()))
  const rows = []
  let skipped = batch.skipped
  for (const row of batch.rows) {
    const parts = row.path.split('/')
    if (target && parts.length > 1 && parts[0] === target.split('/').at(-1)) parts.shift()
    const path = [target, ...parts].filter(Boolean).join('/')
    if (known.has(path.toLowerCase())) {
      skipped++
      continue
    }
    rows.push({ ...row, path })
  }
  if (rows.length + existing.length > 3000) throw new Error('补传后每包最多 3000 个文件')
  return { rows, skipped, pack: true, name: '补传' }
}
