import { reactive, shallowReactive } from 'vue'
import { extractApiError } from '#/api/errors'
import { fetchDetectionOrder, sequenceTask, uploadDetectionFile as send } from '#/api/molecularDetection'
import { MAX_BYTES, scanFiles, splitSelection } from './sequenceFiles'

export const queue = reactive({ folded: false, tasks: [] })
export const active = t => !['done', 'failed', 'cancelled', 'sync_failed', 'unknown'].includes(t.state)
const wait = () => new Promise(resolve => setTimeout(resolve, 1100))
let tail = Promise.resolve()

function taskId() {
  // 内网 HTTP 页面不能使用 randomUUID。
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('')
}

function packFiles(t, batch, signal) {
  const worker = new Worker(new URL('./sequencePack.worker.js', import.meta.url), { type: 'module' })
  return new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason), { once: true })
    worker.onmessage = ({ data }) => {
      if (data.error) reject(new Error(data.error))
      else if (data.file) resolve(data.file)
      else t.done = data.done
    }
    worker.onerror = () => reject(new Error('文件打包失败'))
    worker.postMessage(batch)
  }).finally(() => worker.terminate())
}

function apply(t, status) {
  if (!status || status.state === 'unknown') return
  Object.assign(t, status)
  if (status.state === 'sync_failed') t.error = '附件已保存。共享目录同步失败，只需重试同步。'
  if (status.state === 'failed') t.error = '服务器未能保存文件，请重试上传。'
}

async function watchSync(t) {
  while (t.state === 'syncing' || t.state === 'saved') {
    await wait()
    if (t.disposed) return
    try {
      const status = await sequenceTask(t.id)
      if (status.state === 'unknown') throw new Error()
      apply(t, status)
    } catch {
      t.state = 'unknown'
      t.error = '文件已保存，暂时无法确认共享同步状态'
    }
  }
}

function notify(t, saved) {
  if (!t.disposed && saved?.id === t.orderId) {
    window.dispatchEvent(new CustomEvent('vita-sequence-saved', { detail: {
      id: saved.id, files: saved.files, display_status: saved.display_status,
    } }))
  }
}

async function run(t) {
  if (t.disposed || t.state === 'cancelled') return
  const signal = t.controller.signal
  let poll
  try {
    t.state = 'scanning'
    const batch = t.archiveId ? t.entries : await scanFiles(t.entries, (count, bytes) => Object.assign(t, { count, bytes }), signal)
    signal.throwIfAborted()
    if (t.archiveId) {
      t.count = batch.rows.length
      t.bytes = batch.rows.reduce((total, row) => total + row.file.size, 0)
    }
    t.skipped = batch.skipped
    t.name = batch.pack ? batch.name + '.zip' : batch.rows[0].file.name
    t.state = 'packing'
    t.total = batch.rows.length
    const file = batch.pack ? await packFiles(t, batch, signal) : batch.rows[0].file
    if (file.size >= MAX_BYTES) throw new Error('打包后接近或超过 500 MB，请分批上传')
    signal.throwIfAborted()
    t.name = file.name
    t.state = 'sending'
    t.total = file.size
    t.done = 0
    const start = performance.now()
    let checking = false
    poll = setInterval(async () => {
      if (checking || t.disposed || !['sending', 'receiving', 'saving', 'committing'].includes(t.state)) return
      checking = true
      try {
        const status = await sequenceTask(t.id)
        if (poll && ['receiving', 'saving', 'committing'].includes(status.state)) apply(t, status)
      } catch { /* 进度查询失败不影响正在传输的请求 */ }
      finally { checking = false }
    }, 1200)
    const saved = await send(t.orderId, file, undefined, {
      id: t.id, archiveId: t.archiveId, signal,
      onProgress({ loaded, total }) {
        if (t.state !== 'sending') return
        t.done = loaded
        t.total = total || file.size
        t.speed = loaded * 1000 / Math.max(1, performance.now() - start)
        if (loaded >= t.total) Object.assign(t, { state: 'receiving', done: 0, total: 0 })
      },
    })
    if (t.disposed) return
    if (!batch.pack && file.name.toLowerCase().endsWith('.zip')) {
      const files = saved?.files || []
      const zip = [...files].reverse().find(f => f.file_kind === 'zip' && f.original_name === file.name)
      if (zip?.storage_path) {
        const prefix = zip.storage_path.slice(0, -4) + '/'
        t.count = files.filter(f => f.storage_path?.startsWith(prefix)).length || 1
      }
    }
    Object.assign(t, { entries: null, state: 'syncing', done: 0, total: 0 })
    notify(t, saved)
    void watchSync(t)
    return saved
  } catch (error) {
    if (signal.aborted || t.disposed || t.state === 'cancelled') {
      t.state = 'cancelled'
      t.entries = null
      return
    }
    const problem = extractApiError(error)
    const message = problem.backendMessage || error.message || '上传失败'
    if (['sending', 'receiving', 'saving', 'committing'].includes(t.state) && (problem.isNetworkError || problem.isTimeout || problem.httpStatus >= 500)) {
      t.state = 'unknown'
      t.error = '网络中断，请核对保存状态'
      return
    }
    t.reselect = ['scanning', 'packing'].includes(t.state) || [400, 413, 422].includes(problem.httpStatus)
    if (t.reselect) t.entries = null
    t.state = 'failed'
    t.error = t.reselect ? message.replace(/[。！]$/, '') + '。请调整后重新选择文件。' : message
  } finally {
    clearInterval(poll)
    poll = null
  }
}

export function uploadDetectionFile(orderId, entries, label) {
  // 已有 ZIP 单独保留，避免将多选的压缩包再嵌套进一个 ZIP。
  const batches = splitSelection(entries)
  const requests = batches.map(batch => enqueue(orderId, batch, label))
  return requests.at(-1)
}

export function enqueue(orderId, entries, label, archiveId) {
  const first = archiveId ? entries : entries[0]
  const name = first.webkitRelativePath?.split('/')[0] || first.name
  const t = shallowReactive({ orderId, label, entries, archiveId, name, id: taskId(),
    controller: new AbortController(), state: 'queued', done: 0, total: 0, count: 0, bytes: 0 })
  queue.tasks.unshift(t)
  queue.folded = window.matchMedia('(max-width: 960px)').matches
  tail = tail.then(() => run(t), () => run(t))
  return tail
}

export async function cancelTask(t) {
  if (['receiving', 'saving'].includes(t.state)) {
    const status = await sequenceTask(t.id, 'cancel')
    apply(t, status)
    if (status.state !== 'cancelled') return
  } else if (!['queued', 'scanning', 'packing', 'sending'].includes(t.state)) return
  t.controller.abort()
  t.entries = null
  t.state = 'cancelled'
}

export async function retryTask(t) {
  if (t.state === 'failed') {
    const entries = t.entries
    if (!entries) return
    dismiss(t)
    return enqueue(t.orderId, entries, t.label, t.archiveId)
  }
  const status = await sequenceTask(t.id, t.state === 'sync_failed' ? 'retry-sync' : undefined)
  if (status.state === 'unknown') {
    t.reselect = true
    t.entries = null
    t.error = '未查到任务，请先核对检测单附件，缺失时再重新选择文件。'
    return
  }
  t.error = ''
  apply(t, status)
  if (['saved', 'syncing', 'done', 'sync_failed'].includes(t.state)) {
    if (t.entries) {
      notify(t, await fetchDetectionOrder(t.orderId))
      t.entries = null
    }
    void watchSync(t)
  } else if (active(t)) {
    t.state = 'unknown'
    t.error = '服务器仍在处理，请稍后查询'
  }
}

export function dismiss(t) {
  t.disposed = true
  t.controller.abort()
  t.entries = null
  const index = queue.tasks.indexOf(t)
  if (index >= 0) queue.tasks.splice(index, 1)
}
