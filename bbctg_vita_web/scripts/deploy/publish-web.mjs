import {
  existsSync, mkdirSync, readdirSync, readFileSync, renameSync, statSync, unlinkSync, writeFileSync,
} from 'node:fs'
import { dirname, join } from 'node:path'

// 在应用目录运行。构建目录与 dist 在同一个文件系统，单个文件以 rename 原子替换。
const stage = '.temp/web-dist'
const live = 'dist'
const history = '.temp/retired-assets.json'
const entry = 'index.html'
const retention = 24 * 60 * 60 * 1000
const now = Date.now()
const index = statSync(join(stage, entry))
if (!index.isFile() || !index.size) throw new Error('构建入口无效，取消发布')

const files = new Set(readdirSync(stage, { recursive: true }))
const previous = existsSync(history) ? JSON.parse(readFileSync(history, 'utf8')) : {}
const retired = {}
mkdirSync(live, { recursive: true })
for (const name of files) {
  if (name === entry || !statSync(join(stage, name)).isFile()) continue
  const target = join(live, name)
  mkdirSync(dirname(target), { recursive: true })
  renameSync(join(stage, name), target)
}
renameSync(join(stage, entry), join(live, entry))

// 只清理由 Vite 生成的带哈希资源。保留时间从不再被新包引用时起算，而不是从构建时起算。
for (const name of readdirSync(live, { recursive: true })) {
  if (files.has(name)) continue
  const asset = /^(\w+)[/\\][^/\\]+-[\w-]{8}\.(\w+)(?:\.(?:br|gz))?$/.exec(name)
  if (!asset) continue
  const [, folder, ext] = asset
  if (folder !== ext && !(folder === 'jse' && ext === 'js')) continue
  if (!statSync(join(live, name)).isFile()) continue
  const since = previous[name] ?? now
  if (now - since >= retention) {
    unlinkSync(join(live, name))
  } else {
    retired[name] = since
  }
}
writeFileSync(`${history}.tmp`, JSON.stringify(retired))
renameSync(`${history}.tmp`, history)
