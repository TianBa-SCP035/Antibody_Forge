export const RESULT_XLSX_KIND = 'result_xlsx'

export function isResultExcelFile(file) {
  return file?.file_kind === RESULT_XLSX_KIND
}

export function resultExcelFile(files) {
  const list = Array.isArray(files) ? files : []
  return list.find(file => isResultExcelFile(file)) || null
}

// 产物实验详情传上去的不进测序文件。交接生成的检测结果excel也不进。预览仍用原来的整份列表。
export function sequencingFiles(files) {
  const list = Array.isArray(files) ? files : []
  return list.filter(file => !file?.product_upload && !isResultExcelFile(file))
}

// 两种详情和产物预览共用同一套归组；旧附件没有路径时仍可单独下载。
export function groupDetectionFiles(files) {
  const list = Array.isArray(files) ? files : []
  const inside = new Set()
  const archives = list.filter(file => file.file_kind === 'zip').map((zip) => {
    const path = String(zip.storage_path || '')
    const prefix = path.replace(/\.zip$/i, '/')
    const children = list.filter(file => file.file_kind !== 'zip' && prefix && file.storage_path?.startsWith(prefix))
    children.forEach(file => inside.add(file.id))
    return { zip, files: children }
  })
  const preview = list.filter(file => !inside.has(file.id))
  return { archives, preview, loose: preview.filter(file => file.file_kind !== 'zip') }
}
