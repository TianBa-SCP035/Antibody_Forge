import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const script = fileURLToPath(new URL('../../../../scripts/deploy/publish-web.mjs', import.meta.url))

test('发布保留旧分包，空构建不影响入口，过期只清理未复用的哈希资源', t => {
  const cwd = mkdtempSync(join(tmpdir(), 'vita-publish-'))
  t.after(() => rmSync(cwd, { recursive: true, force: true }))
  const stage = join(cwd, '.temp', 'web-dist')
  const live = join(cwd, 'dist')
  const history = join(cwd, '.temp', 'retired-assets.json')
  const publish = () => execFileSync(process.execPath, [script], { cwd, stdio: 'pipe' })
  const old = join('js', 'page-aaa11111.js')
  const reused = join('css', 'site-bbb22222.css')
  const next = join('js', 'page-ccc33333.js')
  mkdirSync(join(live, 'js'), { recursive: true })
  mkdirSync(join(live, 'css'), { recursive: true })
  mkdirSync(join(stage, 'js'), { recursive: true })
  mkdirSync(join(stage, 'css'), { recursive: true })
  writeFileSync(join(live, 'index.html'), 'old')
  writeFileSync(join(live, old), 'old js')
  writeFileSync(join(live, reused), 'css')
  writeFileSync(join(live, 'js', 'manual.js'), 'keep')
  writeFileSync(join(stage, 'index.html'), '')
  assert.throws(publish)
  assert.equal(readFileSync(join(live, 'index.html'), 'utf8'), 'old')
  writeFileSync(join(stage, next), 'new js')
  writeFileSync(join(stage, 'index.html'), 'new')
  publish()
  assert.equal(readFileSync(join(live, 'index.html'), 'utf8'), 'new')
  assert.equal(readFileSync(join(live, next), 'utf8'), 'new js')
  assert.equal(readFileSync(join(live, old), 'utf8'), 'old js')
  assert.ok(JSON.parse(readFileSync(history, 'utf8'))[old])
  writeFileSync(history, JSON.stringify({ [old]: 1, [reused]: 1 }))
  writeFileSync(join(stage, reused), 'css')
  writeFileSync(join(stage, 'index.html'), 'third')
  publish()
  assert.equal(existsSync(join(live, old)), false)
  assert.ok(existsSync(join(live, next)))
  assert.ok(existsSync(join(live, reused)))
  assert.ok(existsSync(join(live, 'js', 'manual.js')))
})
