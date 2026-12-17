function readBatch(reader) {
  return new Promise((resolve, reject) => {
    const all = []
    const read = () => {
      reader.readEntries((batch) => {
        if (!batch.length) {
          resolve(all)
          return
        }
        all.push(...batch)
        read()
      }, reject)
    }
    read()
  })
}

function readFile(entry) {
  return new Promise((resolve, reject) => entry.file(resolve, reject))
}

export function isOfficeName(name) {
  const lower = String(name || '').toLowerCase()
  return lower.endsWith('.xlsx') || lower.endsWith('.xls')
}

export function dropEntries(dataTransfer) {
  const entries = []
  for (const item of Array.from(dataTransfer?.items || [])) {
    if (item.kind && item.kind !== 'file') continue
    const entry = item.webkitGetAsEntry?.()
    if (entry) entries.push(entry)
  }
  return entries
}

export async function filesUnder(entry) {
  if (!entry) return []
  if (entry.isFile) {
    const file = await readFile(entry)
    return file?.size ? [file] : []
  }
  if (!entry.isDirectory) return []
  const children = await readBatch(entry.createReader())
  const files = []
  for (const child of children) {
    files.push(...await filesUnder(child))
  }
  return files
}

async function filesFromTransfer(dataTransfer) {
  const entries = dropEntries(dataTransfer)
  if (!entries.length) return Array.from(dataTransfer?.files || []).filter((file) => file?.size)
  const files = []
  for (const entry of entries) {
    files.push(...await filesUnder(entry))
  }
  return files
}

/** 亲和力报告：只留下 xls、xlsx。文件夹里的表格也收，其它格式记入 rejected。 */
export async function officeDrop(dataTransfer) {
  const files = await filesFromTransfer(dataTransfer)
  const accepted = []
  let rejected = 0
  for (const file of files) {
    if (isOfficeName(file?.name)) accepted.push(file)
    else rejected += 1
  }
  return { accepted, rejected }
}

/** 原始数据：每个顶层文件夹一批。散文件不进 folders，只把 loose 标上。 */
export async function rawFoldersFromTransfer(dataTransfer) {
  const entries = dropEntries(dataTransfer)
  if (!entries.length) {
    const loose = Array.from(dataTransfer?.files || []).some((file) => file)
    return { folders: [], loose }
  }
  const folders = []
  let loose = false
  for (const entry of entries) {
    if (entry.isDirectory) {
      folders.push({
        name: String(entry.name || '').trim() || '文件夹',
        files: await filesUnder(entry),
      })
    } else {
      loose = true
    }
  }
  return { folders, loose }
}
