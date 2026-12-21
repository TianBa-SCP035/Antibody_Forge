import { strFromU8, unzipSync } from 'fflate'

const EMU_PER_PX = 9525
const MASTER_PER_PX = 6
const THEME_NAMES = ['dk1', 'lt1', 'dk2', 'lt2', 'accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6', 'hlink', 'folHlink']
const SHOWABLE = {
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  gif: 'image/gif',
  bmp: 'image/bmp',
  webp: 'image/webp',
  svg: 'image/svg+xml',
}

export function fitSlideFrame(panelWidth, panelHeight, slideWidth, slideHeight) {
  const sw = Math.max(1, Number(slideWidth) || 1)
  const sh = Math.max(1, Number(slideHeight) || 1)
  const pw = Number(panelWidth)
  const ph = Number(panelHeight)
  if (!(pw > 0) || !(ph > 0)) return { width: sw, height: sh, scale: 1 }
  const scale = Math.min(1, pw / sw, ph / sh)
  return { width: sw * scale, height: sh * scale, scale }
}

export function readPptSlides(input) {
  try {
    const bytes = input instanceof Uint8Array ? input : new Uint8Array(input || [])
    if (bytes.length < 8) return null
    if (bytes[0] === 0x50 && bytes[1] === 0x4B) return readPptx(bytes)
    if (bytes[0] === 0xD0 && bytes[1] === 0xCF && bytes[2] === 0x11 && bytes[3] === 0xE0) return readBinaryPpt(bytes)
  } catch {
    return null
  }
  return null
}

function readPptx(bytes) {
  const files = readZip(bytes)
  const presPath = [...files.keys()].find((key) => key === 'ppt/presentation.xml')
  if (!presPath) return null
  const presXml = xmlOf(files, presPath)
  const size = slideSize(presXml)
  const presRels = readRels(xmlOf(files, relsPath(presPath)))
  const theme = readTheme(files)
  const clrMap = readClrMap(files)
  const root = elementChildren(presXml).find((el) => el.local === 'presentation')
  const list = elementChildren(root?.inner || '').find((el) => el.local === 'sldIdLst')
  const slides = []
  let slideNo = 0
  for (const el of elementChildren(list?.inner || '')) {
    if (el.local !== 'sldId') continue
    const rel = presRels[relAttr(el, 'id')]
    if (!rel?.target) continue
    slideNo += 1
    const slide = readSlide(files, resolveTarget(presPath, rel.target), theme, clrMap, size, slideNo)
    if (slide) slides.push(slide)
  }
  if (!slides.length) return null
  return { width: size.width, height: size.height, slides }
}

function readSlide(files, part, theme, clrMap, size, slideNo) {
  const raw = xmlOf(files, part)
  if (!raw) return null
  const xml = preferFallback(raw)
  const rels = readRels(xmlOf(files, relsPath(part)))
  const chain = ancestorChain(files, part, rels)
  const placeholders = new Map()
  const looks = new Map()
  const styles = { title: {}, body: {}, other: {} }
  ;[...chain].reverse().forEach((item) => {
    placeholderMap(item.xml).forEach((xfrm, key) => placeholders.set(key, xfrm))
    placeholderLooks(item.xml, { theme, clrMap }).forEach((look, key) => {
      looks.set(key, mergeLook(looks.get(key), look))
    })
    const tx = readTextStyles(item.xml, { theme, clrMap })
    if (tx.title.run || tx.title.align) styles.title = mergeLook(styles.title, tx.title)
    if (tx.body.run || tx.body.align) styles.body = mergeLook(styles.body, tx.body)
    if (tx.other.run || tx.other.align) styles.other = mergeLook(styles.other, tx.other)
  })
  const ctx = {
    files, part, rels, theme, clrMap, skipPlaceholder: false, placeholders, looks, styles, slideNo,
  }
  const items = []
  if (!/showMasterSp="0"/.test(xml)) {
    chain.forEach((item) => {
      walkShapes(item.xml, { ...ctx, part: item.part, rels: item.rels, skipPlaceholder: true }, items)
    })
  }
  const bg = hasBg(xml) ? { xml, part, rels } : chain.find((item) => hasBg(item.xml))
  if (bg) items.push(...backgroundImage(bg.xml, { ...ctx, part: bg.part, rels: bg.rels }, size))
  walkShapes(xml, ctx, items)
  const fitted = fitSlideCanvas(size, items)
  return {
    fill: bg ? (slideFill(bg.xml, theme, clrMap) || '#FFFFFF') : '#FFFFFF',
    width: fitted.width,
    height: fitted.height,
    items: fitted.items,
  }
}

function fitSlideCanvas(size, items) {
  let minX = 0
  let minY = 0
  let maxX = size.width
  let maxY = size.height
  items.forEach((item) => {
    minX = Math.min(minX, item.x)
    minY = Math.min(minY, item.y)
    maxX = Math.max(maxX, item.x + item.w)
    maxY = Math.max(maxY, item.y + item.h)
  })
  const dx = minX < 0 ? -minX : 0
  const dy = minY < 0 ? -minY : 0
  if (dx || dy) {
    items.forEach((item) => {
      item.x += dx
      item.y += dy
    })
  }
  return {
    width: Math.max(1, maxX + dx),
    height: Math.max(1, maxY + dy),
    items,
  }
}

function ancestorChain(files, part, rels) {
  const chain = []
  const seen = new Set([part])
  let currentPart = part
  let currentRels = rels
  for (let depth = 0; depth < 2; depth += 1) {
    const hint = depth === 0 ? /slideLayout/i : /slideMaster/i
    const next = Object.values(currentRels).find((rel) => hint.test(`${rel.target} ${rel.type}`))
    if (!next?.target) break
    const nextPart = resolveTarget(currentPart, next.target)
    if (!nextPart || seen.has(nextPart)) break
    seen.add(nextPart)
    const nextXml = preferFallback(xmlOf(files, nextPart))
    if (!nextXml) break
    const nextRels = readRels(xmlOf(files, relsPath(nextPart)))
    chain.push({ part: nextPart, rels: nextRels, xml: nextXml })
    if (/showMasterSp="0"/.test(nextXml)) break
    currentPart = nextPart
    currentRels = nextRels
  }
  return chain
}

function backgroundImage(xml, ctx, size) {
  const cut = xml.search(/<(?:[A-Za-z_][\w.-]*:)?spTree\b/)
  const head = cut >= 0 ? xml.slice(0, cut) : ''
  const embed = head.match(/\b(?:[A-Za-z_][\w.-]*:)?embed="([^"]+)"/)
  if (!embed) return []
  const image = loadMedia(ctx.files, ctx.part, ctx.rels, embed[1])
  if (!image) return []
  return [{ type: 'image', x: 0, y: 0, w: size.width, h: size.height, ...image }]
}

function walkShapes(xml, ctx, into) {
  shapeElements(xml).forEach((el) => pushShape(el, ctx, [], into))
}

function shapeElements(xml) {
  const roots = elementChildren(xml)
  const sld = roots.find((el) => el.local === 'sld' || el.local === 'sldLayout' || el.local === 'sldMaster')
  const scope = sld ? elementChildren(sld.inner) : roots
  const host = scope.find((el) => el.local === 'cSld') || scope.find((el) => el.local === 'spTree')
  const tree = host?.local === 'spTree'
    ? host
    : elementChildren(host?.inner || '').find((el) => el.local === 'spTree')
  const children = tree ? elementChildren(tree.inner) : roots
  return children.filter(isShape)
}

function isShape(el) {
  return ['sp', 'pic', 'cxnSp', 'grpSp', 'graphicFrame'].includes(el.local)
}

function pushShape(el, ctx, groups, into) {
  if (el.local === 'grpSp') {
    const frame = shapeXfrm(el.inner)
    const next = frame ? groups.concat([frame]) : groups
    elementChildren(el.inner).filter(isShape).forEach((child) => pushShape(child, ctx, next, into))
    return
  }
  if (ctx.skipPlaceholder && isPlaceholder(el.inner)) return
  const box = shapeBox(el, ctx, groups)
  if (!box) return
  if (el.local === 'graphicFrame') {
    const table = readTable(el.inner, ctx)
    if (table) into.push({ type: 'table', ...box, ...table })
    const chart = readChart(el.inner, ctx)
    if (chart) into.push({ type: 'text', ...box, ...chart })
    return
  }
  const fill = solidFillOf(el.inner, ctx)
  if (fill) into.push({ type: 'shape', ...box, fill })
  const image = imageIn(el.inner, ctx)
  if (image) into.push({ type: 'image', ...box, ...image })
  const body = elementChildren(el.inner).find((child) => child.local === 'txBody')
  ctx.phKey = placeholderKey(el.inner)
  const text = readTextBody(body, ctx)
  ctx.phKey = ''
  if (text) into.push({ type: 'text', ...box, ...text })
}

function solidFillOf(inner, ctx) {
  const spPr = elementChildren(inner).find((child) => child.local === 'spPr')
  if (!spPr) return ''
  const kids = elementChildren(spPr.inner)
  if (kids.some((child) => child.local === 'noFill')) return ''
  const solid = kids.find((child) => child.local === 'solidFill')
  return solid ? resolveColor(solid.raw, ctx.theme, ctx.clrMap) : ''
}

function shapeXfrm(inner) {
  for (const el of elementChildren(inner)) {
    if (el.local === 'xfrm') return parseXfrm(el)
    if (el.local === 'spPr' || el.local === 'grpSpPr') {
      const xfrm = elementChildren(el.inner).find((child) => child.local === 'xfrm')
      if (xfrm) return parseXfrm(xfrm)
    }
  }
  return null
}

function parseXfrm(el) {
  const children = elementChildren(el.inner)
  const off = children.find((child) => child.local === 'off')
  const ext = children.find((child) => child.local === 'ext')
  const chOff = children.find((child) => child.local === 'chOff')
  const chExt = children.find((child) => child.local === 'chExt')
  return {
    x: num(attr(off, 'x')),
    y: num(attr(off, 'y')),
    w: num(attr(ext, 'cx')),
    h: num(attr(ext, 'cy')),
    chx: num(attr(chOff, 'x')),
    chy: num(attr(chOff, 'y')),
    chw: num(attr(chExt, 'cx')) || num(attr(ext, 'cx')) || 1,
    chh: num(attr(chExt, 'cy')) || num(attr(ext, 'cy')) || 1,
  }
}

function applyFrames(xfrm, groups) {
  if (!xfrm || !(xfrm.w > 0) || !(xfrm.h > 0)) return null
  let { x, y, w, h } = xfrm
  for (let i = groups.length - 1; i >= 0; i -= 1) {
    const group = groups[i]
    const sx = group.chw ? group.w / group.chw : 1
    const sy = group.chh ? group.h / group.chh : 1
    x = group.x + (x - group.chx) * sx
    y = group.y + (y - group.chy) * sy
    w *= sx
    h *= sy
  }
  if (!(w > 0) || !(h > 0)) return null
  return {
    x: Math.round(x / EMU_PER_PX),
    y: Math.round(y / EMU_PER_PX),
    w: Math.max(1, Math.round(w / EMU_PER_PX)),
    h: Math.max(1, Math.round(h / EMU_PER_PX)),
  }
}

function readTextBody(el, ctx) {
  if (!el) return null
  const look = inheritedLook(ctx)
  const bodyPr = elementChildren(el.inner).find((child) => child.local === 'bodyPr')
  const anchor = attr(bodyPr, 'anchor') || look.anchor
  const valign = anchor === 'ctr' ? 'middle' : anchor === 'b' ? 'bottom' : 'top'
  const lstStyle = elementChildren(el.inner).find((child) => child.local === 'lstStyle')
  const lstLvl = elementChildren(lstStyle?.inner || '').find((child) => child.local === 'lvl1pPr')
  const lstRun = runStyle(elementChildren(lstLvl?.inner || '').find((child) => child.local === 'defRPr'), ctx)
  const paragraphs = []
  for (const para of elementChildren(el.inner).filter((child) => child.local === 'p')) {
    const pPr = elementChildren(para.inner).find((child) => child.local === 'pPr')
    const base = {
      ...look.run,
      ...lstRun,
      ...runStyle(elementChildren(pPr?.inner || '').find((child) => child.local === 'defRPr'), ctx),
    }
    const runs = []
    for (const child of elementChildren(para.inner)) {
      if (child.local === 'br') runs.push({ ...base, text: '\n' })
      if (child.local !== 'r' && child.local !== 'fld') continue
      const style = { ...base, ...runStyle(elementChildren(child.inner).find((item) => item.local === 'rPr'), ctx) }
      const raw = elementChildren(child.inner)
        .filter((item) => item.local === 't')
        .map((item) => decodeXml(item.inner))
        .join('')
      const text = child.local === 'fld' && attr(child, 'type') === 'slidenum'
        ? String(ctx.slideNo || raw || '')
        : raw
      if (text) runs.push({ ...style, text })
    }
    paragraphs.push({ align: alignOf(attr(pPr, 'algn') || attr(lstLvl, 'algn') || look.align), runs })
  }
  if (!paragraphs.some((para) => para.runs.some((run) => run.text))) return null
  return { valign, align: paragraphs[0]?.align || look.align || 'left', paragraphs }
}

function inheritedLook(ctx) {
  const key = ctx?.phKey || ''
  const [type] = key.split(':')
  const styleKey = (type === 'title' || type === 'ctrTitle')
    ? 'title'
    : (type === 'body' || type === 'subTitle' || type === 'obj' || type === 'dt' || type === 'ftr' || type === 'sldNum')
      ? 'body'
      : 'other'
  const fromStyle = key ? (ctx.styles?.[styleKey] || {}) : (ctx.styles?.other || {})
  const fromPh = key ? (ctx.looks?.get(key) || inheritedAlias(ctx.looks, key) || {}) : {}
  return {
    anchor: fromPh.anchor || fromStyle.anchor || '',
    align: fromPh.align || fromStyle.align || '',
    run: { ...(fromStyle.run || {}), ...(fromPh.run || {}) },
  }
}

function inheritedAlias(looks, key) {
  if (!key || !looks) return null
  const [type, idx] = key.split(':')
  const alias = { ctrTitle: 'title', title: 'ctrTitle', subTitle: 'body' }[type]
  return alias ? looks.get(`${alias}:${idx}`) || null : null
}

function mergeLook(prev, next) {
  return {
    anchor: next?.anchor || prev?.anchor || '',
    align: next?.align || prev?.align || '',
    run: { ...(prev?.run || {}), ...(next?.run || {}) },
  }
}

function runStyle(el, ctx) {
  if (!el) return {}
  const style = {}
  const sz = Number(attr(el, 'sz'))
  if (sz > 0) style.size = (sz / 100) * 96 / 72
  if (el.attrs.b === '1' || el.attrs.b === 'true') style.bold = true
  if (el.attrs.i === '1' || el.attrs.i === 'true') style.italic = true
  const solid = elementChildren(el.inner).find((child) => child.local === 'solidFill')
  const color = solid ? resolveColor(`${solid.raw}`, ctx.theme, ctx.clrMap) : ''
  if (color) style.color = color
  const font = attr(elementChildren(el.inner).find((child) => child.local === 'ea'), 'typeface')
    || attr(elementChildren(el.inner).find((child) => child.local === 'latin'), 'typeface')
  if (font) style.font = resolveTypeface(font, ctx.theme)
  return style
}

function resolveTypeface(name, theme) {
  const key = {
    '+mj-lt': 'majorLatin',
    '+mj-ea': 'majorEa',
    '+mn-lt': 'minorLatin',
    '+mn-ea': 'minorEa',
  }[name]
  return (key && theme?.[key]) || name
}

function emuPx(value) {
  return Math.max(0, Math.round(num(value) / EMU_PER_PX))
}

function cellAnchor(tc) {
  const tcPr = elementChildren(tc.inner).find((el) => el.local === 'tcPr')
  const anchor = attr(tcPr, 'anchor')
  if (anchor === 'ctr') return 'middle'
  if (anchor === 'b') return 'bottom'
  return 'top'
}

function readTableCell(tc, ctx) {
  const body = elementChildren(tc.inner).find((el) => el.local === 'txBody')
  const text = readTextBody(body, ctx)
  const run = text?.paragraphs.flatMap((para) => para.runs).find((item) => item.text) || {}
  return {
    text: text ? text.paragraphs.map((para) => para.runs.map((item) => item.text).join('')).join('\n') : '',
    size: run.size,
    bold: run.bold,
    italic: run.italic,
    color: run.color,
    font: run.font,
    align: text?.align || 'left',
    valign: cellAnchor(tc),
  }
}

function readTable(inner, ctx) {
  const tbl = findDescendant(inner, 'tbl')
  if (!tbl) return null
  const grid = elementChildren(tbl.inner).find((el) => el.local === 'tblGrid')
  const cols = elementChildren(grid?.inner || '')
    .filter((el) => el.local === 'gridCol')
    .map((el) => Math.max(1, emuPx(attr(el, 'w'))))
  const rows = []
  const cells = []
  const rowHeights = []
  for (const tr of elementChildren(tbl.inner).filter((el) => el.local === 'tr')) {
    const height = emuPx(attr(tr, 'h'))
    rowHeights.push(height > 0 ? height : 0)
    const line = elementChildren(tr.inner).filter((el) => el.local === 'tc').map((tc) => readTableCell(tc, ctx))
    cells.push(line)
    rows.push(line.map((cell) => cell.text))
  }
  if (!rows.some((row) => row.some(Boolean))) return null
  return { rows, cells, cols, rowHeights }
}

function readChart(inner, ctx) {
  const chart = findDescendant(inner, 'chart')
  const rel = ctx.rels[relAttr(chart, 'id')]
  if (!rel?.target) return null
  const xml = xmlOf(ctx.files, resolveTarget(ctx.part, rel.target))
  if (!xml) return null
  const title = collectText(findDescendant(xml, 'title')?.inner || '')
  const names = findAll(xml, 'ser').map((ser) => collectText(elementChildren(ser.inner).find((el) => el.local === 'tx')?.inner || '')).filter(Boolean)
  const lines = [title, ...names].filter(Boolean)
  if (!lines.length) return null
  return {
    valign: 'top',
    align: 'left',
    paragraphs: lines.map((line) => ({
      align: 'left',
      runs: [{ text: line, size: 16, color: '#222222' }],
    })),
  }
}

function imageIn(inner, ctx) {
  const blip = findDescendant(inner, 'blip')
  return loadMedia(ctx.files, ctx.part, ctx.rels, relAttr(blip, 'embed'))
}

function loadMedia(files, part, rels, embedId) {
  const rel = rels?.[embedId]
  if (!rel?.target) return null
  const path = resolveTarget(part, rel.target)
  const bytes = files.get(path)
  if (!bytes?.length) return null
  const mime = SHOWABLE[extOf(path)]
  if (mime) return { bytes, mime }
  return extractBitmap(bytes)
}

function readBinaryPpt(bytes) {
  const streams = readOleStreams(bytes)
  const doc = streamByName(streams, 'PowerPoint Document')
  if (!doc) return null
  const payloads = orderedSlidePayloads(doc, streamByName(streams, 'Current User'))
  if (!payloads.length) return null
  const images = collectBlips(doc, streamByName(streams, 'Pictures'))
  const master = slideMasterSize(doc)
  return {
    width: Math.max(1, Math.round((master.cx || 5760) * 96 / 576)),
    height: Math.max(1, Math.round((master.cy || 4320) * 96 / 576)),
    slides: payloads.map((payload) => ({
      fill: '#FFFFFF',
      items: shapesInSlide(payload, images),
    })),
  }
}

function orderedSlidePayloads(doc, currentUser) {
  const edit = currentEditOffset(currentUser)
  if (edit == null) return scanSlides(doc)
  const { map, docId } = persistMapAndDoc(doc, edit)
  const document = recordAt(doc, map.get(docId))
  if (!document || document.type !== 0x03E8) return scanSlides(doc)
  const payloads = []
  slidePersistIds(document.payload).forEach((id) => {
    const slide = recordAt(doc, map.get(id))
    if (slide?.type === 0x03EE) payloads.push(slide.payload)
  })
  return payloads.length ? payloads : scanSlides(doc)
}

function currentEditOffset(currentUser) {
  if (!currentUser?.length) return null
  const atom = readRecords(currentUser).find((rec) => rec.type === 0x0FF6)
  if (!atom || atom.payload.length < 12) return null
  return u32(atom.payload, 8)
}

function persistMapAndDoc(doc, editOffset) {
  const map = new Map()
  const seen = new Set()
  let offset = editOffset
  let docId = 0
  let first = true
  while (offset >= 0 && offset + 8 <= doc.length && !seen.has(offset) && seen.size < 64) {
    seen.add(offset)
    const rec = recordAt(doc, offset)
    if (!rec || rec.type !== 0x0FF5 || rec.payload.length < 20) break
    if (first) {
      docId = u32(rec.payload, 16)
      first = false
    }
    const directory = recordAt(doc, u32(rec.payload, 12))
    if (directory?.type === 0x1772) addPersist(map, directory.payload)
    const prev = u32(rec.payload, 8)
    if (!prev) break
    offset = prev
  }
  return { map, docId }
}

function addPersist(map, payload) {
  let pos = 0
  while (pos + 4 <= payload.length) {
    const info = u32(payload, pos)
    pos += 4
    const startId = info & 0xFFFFF
    const count = info >>> 20
    if (!count || count > 4096 || pos + count * 4 > payload.length) break
    for (let i = 0; i < count; i += 1) {
      const id = startId + i
      if (!map.has(id)) map.set(id, u32(payload, pos))
      pos += 4
    }
  }
}

function slidePersistIds(payload) {
  const ids = []
  const walk = (data) => {
    readRecords(data).forEach((rec) => {
      if (rec.type === 0x03F3 && rec.payload.length >= 4) {
        ids.push(u32(rec.payload, 0))
        return
      }
      if (rec.ver === 0xF && rec.type !== 0x040C && rec.type !== 0x040B) walk(rec.payload)
    })
  }
  walk(payload)
  return ids
}

function scanSlides(doc) {
  return readRecords(doc).filter((rec) => rec.type === 0x03EE).map((rec) => rec.payload)
}

function slideMasterSize(doc) {
  const atom = findRecord(doc, 0x03E9)
  if (!atom || atom.payload.length < 8) return { cx: 5760, cy: 4320 }
  return { cx: i32(atom.payload, 0) || 5760, cy: i32(atom.payload, 4) || 4320 }
}

function collectBlips(doc, pictures) {
  const store = findRecord(doc, 0xF001)
  if (!store) return []
  return readRecords(store.payload)
    .filter((rec) => rec.type === 0xF007)
    .map((rec) => imageFromFbse(rec.payload, pictures))
}

function imageFromFbse(payload, pictures) {
  if (payload.length < 36) return null
  const nameBytes = (payload[33] || 0) * 2
  const offset = Math.min(payload.length, 36 + nameBytes)
  const embedded = extractBitmap(payload.subarray(offset)) || extractBitmap(payload.subarray(36))
  if (embedded) return embedded
  const foDelay = u32(payload, 28)
  if (!pictures || foDelay === 0xFFFFFFFF || foDelay >= pictures.length) return null
  return extractBitmap(pictures.subarray(foDelay))
}

function shapesInSlide(payload, images) {
  return collectShapes(payload, images)
}

function collectShapes(data, images) {
  const items = []
  readRecords(data).forEach((rec) => {
    if (rec.type === 0xF003) items.push(...parseSpgr(rec.payload, null, images))
    else if (rec.ver === 0xF) items.push(...collectShapes(rec.payload, images))
  })
  return items
}

function parseSpgr(payload, parent, images) {
  const records = readRecords(payload)
  let index = 0
  let frame = parent
  if (records[0]?.type === 0xF004 && readRecords(records[0].payload).some((rec) => rec.type === 0xF009)) {
    frame = composeGroup(records[0], parent) || parent
    index = 1
  }
  const items = []
  for (let i = index; i < records.length; i += 1) {
    const rec = records[i]
    if (rec.type === 0xF004) items.push(...shapeItems(rec, parent ? frame : null, images))
    else if (rec.type === 0xF003) items.push(...parseSpgr(rec.payload, frame, images))
  }
  return items
}

function composeGroup(sp, parent) {
  const kids = readRecords(sp.payload)
  const spgr = kids.find((rec) => rec.type === 0xF009)
  if (!spgr || spgr.payload.length < 16) return parent || null
  const onSlide = anchorOf(kids, parent)
  if (!onSlide) return parent || null
  const chLeft = i32(spgr.payload, 0)
  const chTop = i32(spgr.payload, 4)
  return {
    chLeft,
    chTop,
    chWidth: (i32(spgr.payload, 8) - chLeft) || 1,
    chHeight: (i32(spgr.payload, 12) - chTop) || 1,
    x: onSlide.left,
    y: onSlide.top,
    w: onSlide.right - onSlide.left,
    h: onSlide.bottom - onSlide.top,
  }
}

function shapeItems(record, transform, images) {
  const kids = readRecords(record.payload)
  const box = boxPx(anchorOf(kids, transform))
  if (!box) return []
  const items = []
  const blip = blipIndex(kids.find((rec) => rec.type === 0xF00B))
  if (blip > 0 && images[blip - 1]) {
    items.push({ type: 'image', ...box, bytes: images[blip - 1].bytes, mime: images[blip - 1].mime })
  }
  const text = kids
    .filter((rec) => rec.type === 0xF00D)
    .map((rec) => textFrom(rec.payload))
    .filter(Boolean)
    .join('\n')
  if (text) {
    items.push({
      type: 'text',
      ...box,
      valign: 'top',
      align: 'left',
      paragraphs: text.split('\n').map((line) => ({
        align: 'left',
        runs: [{ text: line, size: 18 * 96 / 72, color: '#222222' }],
      })),
    })
  }
  return items
}

function anchorOf(kids, transform) {
  const child = kids.find((rec) => rec.type === 0xF00F)
  const client = kids.find((rec) => rec.type === 0xF010)
  if (child && transform) return mapRect(rectChild(child.payload), transform)
  if (client) return rectClient(client.payload)
  if (child) return rectChild(child.payload)
  return null
}

function rectClient(payload) {
  if (!payload || payload.length < 8) return null
  if (payload.length >= 16) {
    const top = i32(payload, 0)
    const left = i32(payload, 4)
    const right = i32(payload, 8)
    const bottom = i32(payload, 12)
    if (right > left && bottom > top) return { left, top, right, bottom }
  }
  const top = i16(payload, 0)
  const left = i16(payload, 2)
  const right = i16(payload, 4)
  const bottom = i16(payload, 6)
  if (right > left && bottom > top) return { left, top, right, bottom }
  return null
}

function rectChild(payload) {
  if (!payload || payload.length < 16) return null
  const left = i32(payload, 0)
  const top = i32(payload, 4)
  const right = i32(payload, 8)
  const bottom = i32(payload, 12)
  if (right <= left || bottom <= top) return null
  return { left, top, right, bottom }
}

function mapRect(rect, frame) {
  if (!rect || !frame) return rect
  const sx = frame.w / frame.chWidth
  const sy = frame.h / frame.chHeight
  return {
    left: frame.x + (rect.left - frame.chLeft) * sx,
    top: frame.y + (rect.top - frame.chTop) * sy,
    right: frame.x + (rect.right - frame.chLeft) * sx,
    bottom: frame.y + (rect.bottom - frame.chTop) * sy,
  }
}

function boxPx(rect) {
  if (!rect) return null
  const x = Math.round(rect.left / MASTER_PER_PX)
  const y = Math.round(rect.top / MASTER_PER_PX)
  const w = Math.round((rect.right - rect.left) / MASTER_PER_PX)
  const h = Math.round((rect.bottom - rect.top) / MASTER_PER_PX)
  if (w < 1 || h < 1) return null
  return { x, y, w, h }
}

function blipIndex(fopt) {
  if (!fopt) return 0
  let found = 0
  let pos = 0
  for (let i = 0; i < fopt.instance && pos + 6 <= fopt.payload.length; i += 1) {
    const pid = u16(fopt.payload, pos) & 0x3FFF
    const op = u32(fopt.payload, pos + 2)
    pos += 6
    if (pid === 260) found = op
  }
  return found
}

function textFrom(payload) {
  const parts = []
  readRecords(payload).forEach((rec) => {
    if (rec.type === 0x0FA0) parts.push(decodeUtf16(rec.payload))
    else if (rec.type === 0x0FA8) parts.push(new TextDecoder('windows-1252').decode(rec.payload))
  })
  return normalizePptText(parts.join('\n'))
}

function normalizePptText(text) {
  return String(text || '').replace(/\u0000/g, '').replace(/\r\n/g, '\n').replace(/[\r\v]/g, '\n').replace(/\n+$/g, '')
}

function readOleStreams(bytes) {
  const sectorShift = u16(bytes, 0x1E)
  if (sectorShift < 6 || sectorShift > 12 || bytes.length < 512) return new Map()
  const sectorSize = 1 << sectorShift
  const miniSize = 1 << (u16(bytes, 0x20) || 6)
  const cutoff = u32(bytes, 0x38)
  const fat = readFat(bytes, sectorSize)
  if (!fat) return new Map()
  const entries = readDirectory(bytes, sectorSize, fat)
  const root = entries.find((entry) => entry.type === 5) || entries[0]
  const miniStream = root?.size ? readChain(bytes, fat, root.start, root.size, sectorSize) : new Uint8Array()
  const miniFat = readMiniFat(bytes, sectorSize, fat)
  const streams = new Map()
  entries.forEach((entry) => {
    if (entry.type !== 2 || !entry.size) return
    const data = cutoff > 0 && entry.size < cutoff
      ? readMiniChain(miniStream, miniFat, entry.start, entry.size, miniSize)
      : readChain(bytes, fat, entry.start, entry.size, sectorSize)
    if (entry.name) streams.set(entry.name, data)
  })
  return streams
}

function readFat(bytes, sectorSize) {
  const count = u32(bytes, 0x2C)
  if (!count || count > 0x100000 || count * sectorSize > bytes.length) return null
  const sectorIds = []
  for (let i = 0; i < 109 && sectorIds.length < count; i += 1) {
    const id = u32(bytes, 0x4C + i * 4)
    if (id > 0xFFFFFFFA) return null
    sectorIds.push(id)
  }
  let difat = u32(bytes, 0x44)
  const difatLimit = u32(bytes, 0x48)
  const seen = new Set()
  const slots = Math.floor(sectorSize / 4) - 1
  let walked = 0
  while (sectorIds.length < count) {
    if (slots < 1 || difat > 0xFFFFFFFA || seen.has(difat)) return null
    if (difatLimit && walked >= difatLimit) return null
    seen.add(difat)
    walked += 1
    const sector = sectorBytes(bytes, sectorSize, difat)
    if (sector.length < sectorSize) return null
    const take = Math.min(slots, count - sectorIds.length)
    for (let i = 0; i < take; i += 1) {
      const id = u32(sector, i * 4)
      if (id > 0xFFFFFFFA) return null
      sectorIds.push(id)
    }
    difat = u32(sector, slots * 4)
  }
  const fat = []
  for (const id of sectorIds) {
    const sector = sectorBytes(bytes, sectorSize, id)
    if (sector.length < sectorSize) return null
    for (let i = 0; i + 4 <= sector.length; i += 4) fat.push(u32(sector, i))
  }
  return fat
}

function readDirectory(bytes, sectorSize, fat) {
  const blob = readChainSectors(bytes, fat, u32(bytes, 0x30), sectorSize, 64)
  const entries = []
  for (let off = 0; off + 128 <= blob.length; off += 128) {
    const nameLen = u16(blob, off + 64)
    const type = blob[off + 66]
    if (!type || nameLen < 2) continue
    entries.push({
      name: decodeUtf16(blob.subarray(off, off + Math.min(nameLen, 64) - 2)).replace(/\u0000/g, ''),
      type,
      start: u32(blob, off + 116),
      size: u32(blob, off + 120),
    })
  }
  return entries
}

function readMiniFat(bytes, sectorSize, fat) {
  const start = u32(bytes, 0x3C)
  const count = u32(bytes, 0x40)
  if (!count || start > 0xFFFFFFFA) return []
  const blob = readChainSectors(bytes, fat, start, sectorSize, count)
  const mini = []
  const limit = Math.min(blob.length, count * sectorSize)
  for (let i = 0; i + 4 <= limit; i += 4) mini.push(u32(blob, i))
  return mini
}

function readChain(bytes, fat, start, size, sectorSize) {
  const out = new Uint8Array(size)
  let index = start
  let written = 0
  const seen = new Set()
  while (index <= 0xFFFFFFFA && written < size && !seen.has(index)) {
    seen.add(index)
    const chunk = sectorBytes(bytes, sectorSize, index)
    const n = Math.min(chunk.length, size - written)
    if (n > 0) out.set(chunk.subarray(0, n), written)
    written += n
    index = fat[index]
  }
  return out
}

function readMiniChain(miniStream, miniFat, start, size, miniSize) {
  const out = new Uint8Array(size)
  let index = start
  let written = 0
  const seen = new Set()
  while (index <= 0xFFFFFFFA && written < size && !seen.has(index)) {
    seen.add(index)
    const begin = index * miniSize
    const n = Math.min(miniSize, size - written, Math.max(0, miniStream.length - begin))
    if (n > 0) out.set(miniStream.subarray(begin, begin + n), written)
    written += Math.min(miniSize, size - written)
    index = miniFat[index]
  }
  return out
}

function readChainSectors(bytes, fat, start, sectorSize, cap) {
  const chunks = []
  let index = start
  const seen = new Set()
  while (index <= 0xFFFFFFFA && chunks.length < cap && !seen.has(index)) {
    seen.add(index)
    const chunk = sectorBytes(bytes, sectorSize, index)
    if (!chunk.length) break
    chunks.push(chunk)
    index = fat[index]
  }
  const out = new Uint8Array(chunks.reduce((sum, chunk) => sum + chunk.length, 0))
  let written = 0
  chunks.forEach((chunk) => {
    out.set(chunk, written)
    written += chunk.length
  })
  return out
}

function sectorBytes(bytes, sectorSize, index) {
  const start = (index + 1) * sectorSize
  if (start < 0 || start >= bytes.length) return new Uint8Array()
  return bytes.subarray(start, Math.min(bytes.length, start + sectorSize))
}

function streamByName(streams, name) {
  if (!streams || !name) return null
  if (streams.has(name)) return streams.get(name)
  const key = [...streams.keys()].find((item) => item.toLowerCase() === name.toLowerCase())
  return key ? streams.get(key) : null
}

function findRecord(data, type) {
  for (const rec of readRecords(data)) {
    if (rec.type === type) return rec
    if (rec.ver === 0xF) {
      const found = findRecord(rec.payload, type)
      if (found) return found
    }
  }
  return null
}

function recordAt(data, offset) {
  if (!Number.isInteger(offset) || offset < 0 || offset + 8 > data.length) return null
  const length = u32(data, offset + 4)
  if (length > data.length - (offset + 8)) return null
  return readRecords(data, offset, offset + 8 + length)[0] || null
}

function readRecords(data, start = 0, end = data.length) {
  const records = []
  let pos = start
  while (pos + 8 <= end) {
    const word = u16(data, pos)
    const length = u32(data, pos + 4)
    if (length > end - (pos + 8)) break
    records.push({
      ver: word & 0xF,
      instance: (word >> 4) & 0xFFF,
      type: u16(data, pos + 2),
      payload: data.subarray(pos + 8, pos + 8 + length),
    })
    pos += 8 + length
  }
  return records
}

function slideSize(xml) {
  const tag = String(xml || '').match(/<(?:[A-Za-z_][\w.-]*:)?sldSz\b[^>]*>/)
  const box = tag ? attrs(tag[0]) : {}
  return {
    width: Math.max(1, Math.round((Number(box.cx) || 12192000) / EMU_PER_PX)),
    height: Math.max(1, Math.round((Number(box.cy) || 6858000) / EMU_PER_PX)),
  }
}

function slideFill(xml, theme, clrMap) {
  const cut = xml.search(/<(?:[A-Za-z_][\w.-]*:)?spTree\b/)
  const head = cut >= 0 ? xml.slice(0, cut) : xml
  const bg = head.match(/<(?:[A-Za-z_][\w.-]*:)?bg\b[\s\S]*$/)
  if (!bg) return '#FFFFFF'
  return resolveColor(bg[0], theme, clrMap) || '#FFFFFF'
}

function readTheme(files) {
  const path = [...files.keys()].find((key) => /ppt\/theme\/theme\d+\.xml$/.test(key))
  const xml = path ? xmlOf(files, path) : ''
  const theme = {}
  THEME_NAMES.forEach((name) => {
    const block = xml.match(new RegExp(`<(?:[A-Za-z_][\\w.-]*:)?${name}\\b[^>]*>([\\s\\S]*?)</(?:[A-Za-z_][\\w.-]*:)?${name}>`))
    if (!block) return
    const srgb = block[1].match(/\bval="([0-9A-Fa-f]{6})"/)
    const last = block[1].match(/\blastClr="([0-9A-Fa-f]{6})"/)
    theme[name] = (srgb || last)?.[1] || ''
  })
  theme.majorLatin = themeFont(xml, 'majorFont', 'latin')
  theme.majorEa = themeFont(xml, 'majorFont', 'ea')
  theme.minorLatin = themeFont(xml, 'minorFont', 'latin')
  theme.minorEa = themeFont(xml, 'minorFont', 'ea')
  return theme
}

function themeFont(xml, group, face) {
  const block = String(xml || '').match(new RegExp(`<(?:[A-Za-z_][\\w.-]*:)?${group}\\b[^>]*>([\\s\\S]*?)</(?:[A-Za-z_][\\w.-]*:)?${group}>`))
  if (!block) return ''
  const tag = block[1].match(new RegExp(`<(?:[A-Za-z_][\\w.-]*:)?${face}\\b[^>]*>`))
  return tag ? (attrs(tag[0]).typeface || '') : ''
}

function readClrMap(files) {
  const path = [...files.keys()].find((key) => /ppt\/slideMasters\/slideMaster\d+\.xml$/.test(key))
  const tag = path ? xmlOf(files, path).match(/<(?:[A-Za-z_][\w.-]*:)?clrMap\b[^>]*>/) : null
  return tag ? attrs(tag[0]) : {}
}

function resolveColor(xml, theme, clrMap) {
  const source = String(xml || '')
  const srgb = source.match(/<(?:[A-Za-z_][\w.-]*:)?srgbClr\b[^>]*\bval="([0-9A-Fa-f]{6})"/)
  if (srgb) return applyLum(`#${srgb[1]}`, source)
  const scheme = source.match(/<(?:[A-Za-z_][\w.-]*:)?schemeClr\b[^>]*\bval="([^"]+)"/)
  if (!scheme) return ''
  const alias = { tx1: 'dk1', bg1: 'lt1', tx2: 'dk2', bg2: 'lt2' }
  const mapped = clrMap?.[scheme[1]] || alias[scheme[1]] || scheme[1]
  const hex = theme?.[mapped] || theme?.[scheme[1]] || ''
  return hex ? applyLum(`#${hex}`, source) : ''
}

function applyLum(hex, xml) {
  const lumMod = String(xml || '').match(/<(?:[A-Za-z_][\w.-]*:)?lumMod\b[^>]*\bval="(\d+)"/)
  const lumOff = String(xml || '').match(/<(?:[A-Za-z_][\w.-]*:)?lumOff\b[^>]*\bval="(\d+)"/)
  if (!lumMod && !lumOff) return hex
  const raw = hex.replace('#', '')
  const mod = lumMod ? Number(lumMod[1]) / 100000 : 1
  const off = lumOff ? Number(lumOff[1]) / 100000 : 0
  const channel = (start) => {
    const value = Math.round(parseInt(raw.slice(start, start + 2), 16) * mod + 255 * off)
    return Math.max(0, Math.min(255, value)).toString(16).padStart(2, '0')
  }
  return `#${channel(0)}${channel(2)}${channel(4)}`
}

function readZip(buffer) {
  const files = new Map()
  Object.entries(unzipSync(new Uint8Array(buffer))).forEach(([path, bytes]) => {
    files.set(normalizePath(path), bytes)
  })
  return files
}

function xmlOf(files, path) {
  const bytes = files.get(normalizePath(path))
  return bytes ? strFromU8(bytes) : ''
}

function relsPath(part) {
  return normalizePath(part).replace(/([^/]+)$/, '_rels/$1.rels')
}

function resolveTarget(sourcePart, target) {
  const raw = decodeXml(target).replaceAll('\\', '/')
  if (raw.startsWith('/')) return normalizePath(raw)
  const dir = normalizePath(sourcePart).split('/').slice(0, -1)
  raw.split('/').forEach((part) => {
    if (part === '..') dir.pop()
    else if (part && part !== '.') dir.push(part)
  })
  return dir.join('/')
}

function readRels(xml) {
  const root = elementChildren(xml).find((el) => el.local === 'Relationships')
  const found = {}
  elementChildren(root?.inner || xml).forEach((el) => {
    if (el.local !== 'Relationship') return
    const id = el.attrs.Id || el.attrs.id
    if (!id) return
    found[id] = { target: el.attrs.Target || el.attrs.target || '', type: el.attrs.Type || el.attrs.type || '' }
  })
  return found
}

function preferFallback(xml) {
  return replaceTag(stripNoise(xml), 'AlternateContent', (inner) => {
    const normalized = inner.includes('AlternateContent') ? preferFallback(inner) : inner
    const fallback = elementChildren(normalized).find((el) => el.local === 'Fallback')
    if (fallback) return fallback.inner
    const choice = elementChildren(normalized).find((el) => el.local === 'Choice')
    return choice ? choice.inner : ''
  })
}

function replaceTag(xml, local, map) {
  let out = ''
  let cursor = 0
  const re = new RegExp(`<((?:[A-Za-z_][\\w.-]*:)?)(${local})\\b([^>]*)>`, 'g')
  let match = re.exec(xml)
  while (match) {
    if (/\/\s*$/.test(match[3] || '')) {
      match = re.exec(xml)
      continue
    }
    const close = findClose(xml, match[1] + match[2], re.lastIndex)
    if (!close) break
    out += xml.slice(cursor, match.index)
    out += map(xml.slice(re.lastIndex, close.index))
    cursor = close.end
    re.lastIndex = close.end
    match = re.exec(xml)
  }
  return out + xml.slice(cursor)
}

function elementChildren(xml) {
  const items = []
  const source = String(xml || '')
  const re = /<((?:[A-Za-z_][\w.-]*:)?)([A-Za-z_][\w.-]*)\b([^>]*)>/g
  let match = re.exec(source)
  while (match) {
    const tail = match[3] || ''
    const selfClose = /\/\s*$/.test(tail)
    if (selfClose) {
      items.push({ local: match[2], attrs: attrs(match[0]), inner: '', raw: match[0] })
      match = re.exec(source)
      continue
    }
    const close = findClose(source, match[1] + match[2], re.lastIndex)
    if (!close) break
    items.push({
      local: match[2],
      attrs: attrs(match[0]),
      inner: source.slice(re.lastIndex, close.index),
      raw: source.slice(match.index, close.end),
    })
    re.lastIndex = close.end
    match = re.exec(source)
  }
  return items
}

function findClose(source, qname, from) {
  const token = qname.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const re = new RegExp(`<(/?)${token}\\b([^>]*)>`, 'g')
  re.lastIndex = from
  let depth = 1
  let match = re.exec(source)
  while (match) {
    const selfClose = match[1] !== '/' && /\/\s*$/.test(match[2] || '')
    if (!selfClose) depth += match[1] === '/' ? -1 : 1
    if (depth === 0) return { index: match.index, end: re.lastIndex }
    match = re.exec(source)
  }
  return null
}

function findDescendant(xml, local) {
  for (const el of elementChildren(xml)) {
    if (el.local === local) return el
    const found = findDescendant(el.inner, local)
    if (found) return found
  }
  return null
}

function findAll(xml, local) {
  const found = []
  elementChildren(xml).forEach((el) => {
    if (el.local === local) found.push(el)
    found.push(...findAll(el.inner, local))
  })
  return found
}

function collectText(xml) {
  const texts = findAll(xml, 't').map((el) => decodeXml(el.inner)).filter(Boolean)
  if (texts.length) return texts.join('')
  const value = findDescendant(xml, 'v')
  return value ? decodeXml(value.inner) : ''
}

function isPlaceholder(inner) {
  return /<(?:[A-Za-z_][\w.-]*:)?ph\b/.test(inner || '')
}

function placeholderKey(inner) {
  const tag = String(inner || '').match(/<(?:[A-Za-z_][\w.-]*:)?ph\b[^>]*>/)
  if (!tag) return ''
  const box = attrs(tag[0])
  return `${box.type || 'body'}:${box.idx || '0'}`
}

function placeholderMap(xml) {
  const map = new Map()
  shapeElements(xml).forEach((el) => {
    if (el.local === 'grpSp') return
    const key = placeholderKey(el.inner)
    const xfrm = shapeXfrm(el.inner)
    if (key && xfrm) map.set(key, xfrm)
  })
  return map
}

function placeholderLooks(xml, ctx) {
  const map = new Map()
  shapeElements(xml).forEach((el) => {
    if (el.local === 'grpSp') return
    const key = placeholderKey(el.inner)
    if (!key) return
    const look = textLook(el.inner, ctx)
    if (look.anchor || look.align || Object.keys(look.run).length) map.set(key, look)
  })
  return map
}

function readTextStyles(xml, ctx) {
  const styles = { title: { run: {} }, body: { run: {} }, other: { run: {} } }
  const root = elementChildren(xml).find((el) => el.local === 'sldMaster' || el.local === 'sldLayout' || el.local === 'sld')
  const host = root || { inner: xml }
  const tx = elementChildren(host.inner).find((el) => el.local === 'txStyles')
  if (!tx) return styles
  styles.title = styleLook(elementChildren(tx.inner).find((el) => el.local === 'titleStyle'), ctx)
  styles.body = styleLook(elementChildren(tx.inner).find((el) => el.local === 'bodyStyle'), ctx)
  styles.other = styleLook(elementChildren(tx.inner).find((el) => el.local === 'otherStyle'), ctx)
  return styles
}

function styleLook(el, ctx) {
  if (!el) return { run: {} }
  const lvl = elementChildren(el.inner).find((child) => child.local === 'lvl1pPr')
  return {
    align: attr(lvl, 'algn') ? alignOf(attr(lvl, 'algn')) : '',
    run: runStyle(elementChildren(lvl?.inner || '').find((child) => child.local === 'defRPr'), ctx),
  }
}

function textLook(inner, ctx) {
  const body = elementChildren(inner).find((child) => child.local === 'txBody')
  if (!body) return { run: {} }
  const bodyPr = elementChildren(body.inner).find((child) => child.local === 'bodyPr')
  const lst = elementChildren(body.inner).find((child) => child.local === 'lstStyle')
  const lvl = elementChildren(lst?.inner || '').find((child) => child.local === 'lvl1pPr')
  return {
    anchor: attr(bodyPr, 'anchor') || '',
    align: attr(lvl, 'algn') ? alignOf(attr(lvl, 'algn')) : '',
    run: runStyle(elementChildren(lvl?.inner || '').find((child) => child.local === 'defRPr'), ctx),
  }
}

function shapeBox(el, ctx, groups) {
  const own = shapeXfrm(el.inner)
  if (own) return applyFrames(own, groups)
  if (groups.length) return null
  return applyFrames(inheritedXfrm(ctx.placeholders, placeholderKey(el.inner)), [])
}

function inheritedXfrm(placeholders, key) {
  if (!key || !placeholders) return null
  if (placeholders.has(key)) return placeholders.get(key)
  const [type, idx] = key.split(':')
  const alias = { ctrTitle: 'title', title: 'ctrTitle', subTitle: 'body' }[type]
  return alias ? placeholders.get(`${alias}:${idx}`) || null : null
}

function hasBg(xml) {
  const cut = String(xml || '').search(/<(?:[A-Za-z_][\w.-]*:)?spTree\b/)
  const head = cut >= 0 ? xml.slice(0, cut) : ''
  return /<(?:[A-Za-z_][\w.-]*:)?bg\b/.test(head)
}

function stripNoise(xml) {
  return String(xml || '').replace(/<!--[\s\S]*?-->/g, '').replace(/<\?[\s\S]*?\?>/g, '')
}

function decodeXml(value) {
  return String(value || '')
    .replace(/&#x([0-9A-Fa-f]+);/g, (_, hex) => String.fromCodePoint(parseInt(hex, 16)))
    .replace(/&#(\d+);/g, (_, dec) => String.fromCodePoint(Number(dec)))
    .replaceAll('&lt;', '<')
    .replaceAll('&gt;', '>')
    .replaceAll('&quot;', '"')
    .replaceAll('&apos;', "'")
    .replaceAll('&amp;', '&')
}

function attrs(tag) {
  const found = {}
  const pattern = /([A-Za-z_][\w:.-]*)="([^"]*)"/g
  let match = pattern.exec(tag)
  while (match) {
    found[match[1]] = decodeXml(match[2])
    match = pattern.exec(tag)
  }
  return found
}

function attr(el, name) {
  if (!el?.attrs) return ''
  if (el.attrs[name] != null && el.attrs[name] !== '') return el.attrs[name]
  const key = Object.keys(el.attrs).find((item) => item === name || item.endsWith(`:${name}`))
  return key ? el.attrs[key] : ''
}

function relAttr(el, name) {
  if (!el?.attrs) return ''
  const key = Object.keys(el.attrs).find((item) => item.endsWith(`:${name}`))
  if (key && el.attrs[key]) return el.attrs[key]
  return el.attrs[name] || ''
}

function alignOf(value) {
  if (value === 'ctr') return 'center'
  if (value === 'r') return 'right'
  if (value === 'just') return 'justify'
  return 'left'
}

function extOf(path) {
  return normalizePath(path).split('.').pop().toLowerCase()
}

function extractBitmap(bytes) {
  if (!bytes?.length) return null
  const png = extractMarked(bytes, [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A], [0x49, 0x45, 0x4E, 0x44], 8, 'image/png')
  const jpeg = extractJpeg(bytes)
  const gif = bytes[0] === 0x47 && bytes[1] === 0x49 && bytes[2] === 0x46 ? { bytes, mime: 'image/gif' } : null
  const bmp = extractBmp(bytes)
  return [png, jpeg, gif, bmp].filter(Boolean).sort((a, b) => b.bytes.length - a.bytes.length)[0] || null
}

function extractMarked(bytes, startSig, endSig, endExtra, mime) {
  const start = indexOf(bytes, startSig)
  if (start < 0) return null
  const end = indexOf(bytes, endSig, start + startSig.length)
  if (end < 0 || end + endExtra > bytes.length) return null
  return { bytes: bytes.slice(start, end + endExtra), mime }
}

function extractJpeg(bytes) {
  const start = indexOf(bytes, [0xFF, 0xD8, 0xFF])
  if (start < 0) return null
  for (let i = start + 2; i < bytes.length - 1; i += 1) {
    if (bytes[i] === 0xFF && bytes[i + 1] === 0xD9) {
      return { bytes: bytes.slice(start, i + 2), mime: 'image/jpeg' }
    }
  }
  return null
}

function extractBmp(bytes) {
  const start = indexOf(bytes, [0x42, 0x4D])
  if (start < 0 || start + 6 > bytes.length) return null
  const size = u32(bytes, start + 2)
  if (size < 14 || start + size > bytes.length) return null
  return { bytes: bytes.slice(start, start + size), mime: 'image/bmp' }
}

function indexOf(bytes, sig, from = 0) {
  for (let i = from; i <= bytes.length - sig.length; i += 1) {
    let found = true
    for (let j = 0; j < sig.length; j += 1) {
      if (bytes[i + j] !== sig[j]) {
        found = false
        break
      }
    }
    if (found) return i
  }
  return -1
}

function normalizePath(path) {
  return String(path || '').replaceAll('\\', '/').replace(/^\/+/, '')
}

function num(value) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

function u16(bytes, offset) {
  return bytes[offset] | (bytes[offset + 1] << 8)
}

function u32(bytes, offset) {
  return (bytes[offset] | (bytes[offset + 1] << 8) | (bytes[offset + 2] << 16) | (bytes[offset + 3] << 24)) >>> 0
}

function i16(bytes, offset) {
  const value = u16(bytes, offset)
  return value & 0x8000 ? value - 0x10000 : value
}

function i32(bytes, offset) {
  return u32(bytes, offset) | 0
}

function decodeUtf16(bytes) {
  return new TextDecoder('utf-16le').decode(bytes)
}
