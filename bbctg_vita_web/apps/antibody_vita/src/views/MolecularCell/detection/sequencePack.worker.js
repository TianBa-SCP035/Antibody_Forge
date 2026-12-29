import { Zip, ZipPassThrough } from 'fflate'

self.onmessage = async ({ data: { rows, name } }) => {
  try {
    const chunks = []
    const zip = new Zip((error, chunk, final) => {
      if (error) throw error
      chunks.push(chunk)
      if (final) self.postMessage({ file: new File(chunks, name + '.zip', { type: 'application/zip' }) })
    })
    for (const [index, row] of rows.entries()) {
      const entry = new ZipPassThrough(row.path)
      zip.add(entry)
      for (let offset = 0; offset < row.file.size; offset += 1024 * 1024) {
        const end = Math.min(offset + 1024 * 1024, row.file.size)
        entry.push(new Uint8Array(await row.file.slice(offset, end).arrayBuffer()), end === row.file.size)
      }
      if (index % 10 === 0 || index + 1 === rows.length) self.postMessage({ done: index + 1 })
    }
    zip.end()
  } catch (error) {
    self.postMessage({ error: error.message || '打包失败，请检查文件是否被移动' })
  }
}
