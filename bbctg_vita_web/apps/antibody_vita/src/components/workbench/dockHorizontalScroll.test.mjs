import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  dockHorizontalFrame,
  horizontalThumb,
  scrollLeftFromThumb,
  visibleClipRect,
} from './dockHorizontalScroll.js'

const table = { top: 120, bottom: 1800, left: 40, right: 1040 }
const clip = { top: 0, bottom: 800, left: 0, right: 1280 }

test('表比视野长时横条贴在视野下沿，表尾已在视野里时贴在表下沿', () => {
  const docked = dockHorizontalFrame(table, clip)
  assert.deepEqual(docked, { top: 788, left: 40, width: 1000 })
  const fitted = dockHorizontalFrame({ ...table, bottom: 640 }, clip)
  assert.equal(fitted.top, 628)
  assert.equal(dockHorizontalFrame({ top: -400, bottom: -10, left: 40, right: 1040 }, clip), null)
  assert.equal(dockHorizontalFrame({ ...table, top: 900, bottom: 1400 }, clip), null)
  assert.equal(dockHorizontalFrame({ ...table, left: 10, right: 40 }, clip), null)
})

test('没有横向溢出时不造滚动条，拖动拇指能换回滚动位置', () => {
  assert.equal(horizontalThumb(200, 200, 0, 400), null)
  assert.equal(horizontalThumb(201, 200, 0, 400), null)
  const thumb = horizontalThumb(1000, 250, 0, 400)
  assert.equal(thumb.width, 100)
  assert.equal(thumb.left, 0)
  const end = horizontalThumb(1000, 250, 750, 400)
  assert.equal(end.left, 300)
  assert.equal(scrollLeftFromThumb(1000, 250, 400, thumb.width, 150), 375)
  assert.equal(scrollLeftFromThumb(200, 200, 400, 100, 10), 0)
})

test('视野裁切只看表格外面的滚动层', () => {
  const body = { parentElement: null }
  const scroller = {
    parentElement: body,
    style: { overflowY: 'auto', overflowX: 'visible' },
    getBoundingClientRect: () => ({ top: 48, bottom: 720, left: 0, right: 1200 }),
  }
  const page = {
    parentElement: scroller,
    style: { overflowY: 'visible', overflowX: 'visible' },
    getBoundingClientRect: () => ({ top: 48, bottom: 2000, left: 0, right: 1200 }),
  }
  const win = {
    innerHeight: 900,
    innerWidth: 1400,
    document: { body },
    getComputedStyle: (node) => node.style,
  }
  assert.deepEqual(visibleClipRect(page, win), { top: 48, bottom: 720, left: 0, right: 1400 })
})

test('只有分子与细胞工作台列表打开贴底横条，竖向滚动条规则不动', () => {
  const table = readFileSync(new URL('./WorkbenchDataTable.vue', import.meta.url), 'utf8')
  assert.match(table, /dockHorizontalBar: \{ type: Boolean, default: false \}/)
  const hide = table.slice(table.indexOf('.workbench-data-table.is-dock-hscroll'), table.indexOf(':global(.wb-dock-hscroll)'))
  assert.match(hide, /el-scrollbar__bar\.is-horizontal/)
  assert.doesNotMatch(hide, /is-vertical/)
  const on = [
    '../../views/MolecularCell/groupA/GroupAList.vue',
    '../../views/MolecularCell/groupB/GroupBList.vue',
    '../../views/MolecularCell/detection/DetectionSynthesisList.vue',
    '../../views/MolecularCell/library/LibraryConstructionList.vue',
    '../../views/MolecularCell/transfection/TransfectionList.vue',
    '../../views/MolecularCell/referenceDrug/ReferenceDrugList.vue',
    '../../views/MolecularCell/lnp/LnpOrderList.vue',
  ]
  for (const path of on) {
    const source = readFileSync(new URL(path, import.meta.url), 'utf8')
    assert.match(source, /<WorkbenchDataTable[\s\S]*?\bdock-horizontal-bar\b/)
  }
  for (const path of [
    '../../views/Discovery/workbench/DiscoveryWorkbench.vue',
    '../../views/Serum/workbench/SerumWorkbench.vue',
    '../../views/MolecularCell/lnp/LnpWeekly.vue',
    '../../views/MolecularCell/primer/PrimerLibrary.vue',
  ]) {
    const source = readFileSync(new URL(path, import.meta.url), 'utf8')
    assert.doesNotMatch(source, /dock-horizontal-bar/)
  }
})
