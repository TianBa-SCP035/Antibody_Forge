import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { strToU8, zipSync } from 'fflate'

import { fitSlideFrame, readPptSlides } from './pptSlides.js'

const PNG = Uint8Array.from(Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
  'base64',
))

function xml(text) {
  return strToU8(text)
}

function joined(slide) {
  return (slide?.items || []).flatMap((item) => {
    if (item.type === 'table') return item.rows.flat()
    if (item.type !== 'text') return []
    return item.paragraphs.flatMap((para) => para.runs.map((run) => run.text))
  }).join('\n')
}

function samplePptx() {
  return zipSync({
    'ppt/presentation.xml': xml(`<?xml version="1.0"?>
      <p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
        <p:sldSz cx="9144000" cy="6858000"/>
        <p:sldIdLst>
          <p:sldId id="256" r:id="rId2"/>
          <p:sldId id="257" r:id="rId3"/>
        </p:sldIdLst>
      </p:presentation>`),
    'ppt/_rels/presentation.xml.rels': xml(`<?xml version="1.0"?>
      <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
        <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide2.xml"/>
        <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>
      </Relationships>`),
    'ppt/theme/theme1.xml': xml(`<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
      <a:themeElements><a:clrScheme>
        <a:accent1><a:srgbClr val="445566"/></a:accent1>
      </a:clrScheme></a:themeElements>
    </a:theme>`),
    'ppt/slides/slide2.xml': xml(`<?xml version="1.0"?>
      <p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
        <p:cSld>
          <p:spTree>
            <p:sp>
              <p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
              <p:txBody><a:p><a:r><a:t>继承标题</a:t></a:r></a:p></p:txBody>
            </p:sp>
            <p:sp>
              <p:spPr><a:xfrm><a:off x="95250" y="190500"/><a:ext cx="381000" cy="190500"/></a:xfrm></p:spPr>
              <p:txBody>
                <a:bodyPr anchor="ctr"/>
                <a:p>
                  <a:pPr algn="ctr">
                    <a:defRPr sz="1800" b="1">
                      <a:solidFill><a:srgbClr val="112233"/></a:solidFill>
                      <a:latin typeface="Calibri"/>
                    </a:defRPr>
                  </a:pPr>
                  <a:r>
                    <a:rPr sz="1800" b="1"><a:solidFill><a:srgbClr val="112233"/></a:solidFill></a:rPr>
                    <a:t>先看</a:t>
                  </a:r>
                  <a:r>
                    <a:rPr><a:solidFill><a:schemeClr val="accent1"/></a:solidFill></a:rPr>
                    <a:t>色</a:t>
                  </a:r>
                </a:p>
              </p:txBody>
            </p:sp>
            <p:pic>
              <p:blipFill><a:blip r:embed="rIdImg"/></p:blipFill>
              <p:spPr><a:xfrm><a:off x="0" y="190500"/><a:ext cx="381000" cy="381000"/></a:xfrm></p:spPr>
            </p:pic>
            <p:pic>
              <p:nvPicPr><p:nvPr><p:ph type="pic" idx="1"/></p:nvPr></p:nvPicPr>
              <p:blipFill><a:blip r:embed="rIdImg"/></p:blipFill>
              <p:spPr><a:xfrm><a:off x="190500" y="381000"/><a:ext cx="95250" cy="95250"/></a:xfrm></p:spPr>
            </p:pic>
            <p:grpSp>
              <p:grpSpPr>
                <a:xfrm>
                  <a:off x="952500" y="952500"/>
                  <a:ext cx="952500" cy="952500"/>
                  <a:chOff x="0" y="0"/>
                  <a:chExt cx="952500" cy="952500"/>
                </a:xfrm>
              </p:grpSpPr>
              <p:sp>
                <p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="190500" cy="190500"/></a:xfrm></p:spPr>
                <p:txBody><a:p><a:r><a:t>组内</a:t></a:r></a:p></p:txBody>
              </p:sp>
            </p:grpSp>
            <p:graphicFrame>
              <p:xfrm><a:off x="0" y="0"/><a:ext cx="952500" cy="381000"/></p:xfrm>
              <a:graphic><a:graphicData>
                <a:tbl><a:tr><a:tc><a:txBody><a:p><a:r><a:t>细胞</a:t></a:r></a:p></a:txBody></a:tc></a:tr></a:tbl>
              </a:graphicData></a:graphic>
            </p:graphicFrame>
          </p:spTree>
        </p:cSld>
      </p:sld>`),
    'ppt/slides/_rels/slide2.xml.rels': xml(`<Relationships>
      <Relationship Id="rIdLayout" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
      <Relationship Id="rIdImg" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/photo.png"/>
    </Relationships>`),
    'ppt/slideLayouts/slideLayout1.xml': xml(`<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
      <p:cSld>
        <p:bg><p:bgPr><a:solidFill><a:srgbClr val="EEEEEE"/></a:solidFill></p:bgPr></p:bg>
        <p:spTree>
        <p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="95250" y="95250"/><a:ext cx="952500" cy="190500"/></a:xfrm></p:spPr>
          <p:txBody><a:p><a:r><a:t>母版标题</a:t></a:r></a:p></p:txBody></p:sp>
        <p:pic>
          <p:blipFill><a:blip r:embed="rId1"/></p:blipFill>
          <p:spPr><a:xfrm><a:off x="285750" y="381000"/><a:ext cx="142875" cy="142875"/></a:xfrm></p:spPr>
        </p:pic>
        <p:pic>
          <p:nvPicPr><p:nvPr><p:ph type="pic" idx="9"/></p:nvPr></p:nvPicPr>
          <p:blipFill><a:blip r:embed="rId1"/></p:blipFill>
          <p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="47625" cy="47625"/></a:xfrm></p:spPr>
        </p:pic>
      </p:spTree></p:cSld>
    </p:sldLayout>`),
    'ppt/slideLayouts/_rels/slideLayout1.xml.rels': xml(`<Relationships>
      <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/photo.png"/>
    </Relationships>`),
    'ppt/slides/slide1.xml': xml(`<?xml version="1.0"?>
      <p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">
        <p:cSld>
          <p:bg><p:bgPr><a:solidFill><a:srgbClr val="ABCDEF"/></a:solidFill></p:bgPr></p:bg>
          <p:spTree>
            <mc:AlternateContent>
              <mc:Choice Requires="a14">
                <p:sp>
                  <p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="95250" cy="95250"/></a:xfrm></p:spPr>
                  <p:txBody><a:p><a:r><a:t>不要</a:t></a:r></a:p></p:txBody>
                </p:sp>
              </mc:Choice>
              <mc:Fallback>
                <p:sp>
                  <p:spPr><a:xfrm><a:off x="0" y="952500"/><a:ext cx="190500" cy="95250"/></a:xfrm></p:spPr>
                  <p:txBody><a:p><a:r><a:t>要</a:t></a:r></a:p></p:txBody>
                </p:sp>
              </mc:Fallback>
            </mc:AlternateContent>
            <p:pic>
              <p:blipFill><a:blip r:embed="rIdEmf"/></p:blipFill>
              <p:spPr><a:xfrm><a:off x="76200" y="76200"/><a:ext cx="114300" cy="114300"/></a:xfrm></p:spPr>
            </p:pic>
            <p:graphicFrame>
              <p:xfrm><a:off x="952500" y="0"/><a:ext cx="190500" cy="190500"/></p:xfrm>
              <a:graphic><a:graphicData><c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" r:id="rIdChart"/></a:graphicData></a:graphic>
            </p:graphicFrame>
          </p:spTree>
        </p:cSld>
      </p:sld>`),
    'ppt/slides/_rels/slide1.xml.rels': xml(`<Relationships>
      <Relationship Id="rIdEmf" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/plot.emf"/>
      <Relationship Id="rIdChart" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart" Target="../charts/chart1.xml"/>
    </Relationships>`),
    'ppt/charts/chart1.xml': xml(`<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
      <c:chart>
        <c:title><c:tx><c:rich><a:p><a:r><a:t>滴度</a:t></a:r></a:p></c:rich></c:tx></c:title>
        <c:ser><c:tx><c:v>样本</c:v></c:tx></c:ser>
      </c:chart>
    </c:chartSpace>`),
    'ppt/media/photo.png': PNG,
    'ppt/media/plot.emf': Uint8Array.from([1, 2, 3, 4, ...PNG]),
  })
}

test('pptx 按幻灯片顺序保留文字、图片、表格和图表', () => {
  const deck = readPptSlides(samplePptx())
  assert.ok(deck)
  assert.deepEqual([deck.width, deck.height], [960, 720])
  assert.equal(deck.slides.length, 2)
  assert.equal(deck.slides[0].fill, '#EEEEEE')
  assert.equal(deck.slides[1].fill, '#ABCDEF')
  assert.match(joined(deck.slides[0]), /先看/)
  assert.doesNotMatch(joined(deck.slides[0]), /母版标题/)
  assert.match(joined(deck.slides[1]), /要/)
  assert.match(joined(deck.slides[1]), /滴度/)
  assert.match(joined(deck.slides[1]), /样本/)
  assert.doesNotMatch(joined(deck.slides[1]), /不要/)

  const title = deck.slides[0].items.find((item) => item.type === 'text' && item.paragraphs.some((para) => para.runs.some((run) => run.text === '先看')))
  assert.equal(title.align, 'center')
  assert.equal(title.valign, 'middle')
  assert.deepEqual({ x: title.x, y: title.y, w: title.w, h: title.h }, { x: 10, y: 20, w: 40, h: 20 })
  assert.equal(title.paragraphs[0].align, 'center')
  assert.equal(title.paragraphs[0].runs[0].bold, true)
  assert.equal(title.paragraphs[0].runs[0].size, 24)
  assert.equal(title.paragraphs[0].runs[0].color, '#112233')
  assert.equal(title.paragraphs[0].runs[0].font, 'Calibri')
  assert.equal(title.paragraphs[0].runs[1].text, '色')
  assert.equal(title.paragraphs[0].runs[1].color, '#445566')

  const photo = deck.slides[0].items.find((item) => item.type === 'image' && item.y === 20)
  assert.equal(photo.mime, 'image/png')
  assert.deepEqual(photo.bytes, PNG)
  assert.deepEqual({ x: photo.x, y: photo.y, w: photo.w, h: photo.h }, { x: 0, y: 20, w: 40, h: 40 })
  const logo = deck.slides[0].items.find((item) => item.type === 'image' && item.x === 30)
  assert.deepEqual(logo.bytes, PNG)
  assert.deepEqual({ x: logo.x, y: logo.y, w: logo.w, h: logo.h }, { x: 30, y: 40, w: 15, h: 15 })
  const placed = deck.slides[0].items.find((item) => item.type === 'image' && item.x === 20 && item.y === 40)
  assert.deepEqual(placed.bytes, PNG)
  assert.deepEqual({ x: placed.x, y: placed.y, w: placed.w, h: placed.h }, { x: 20, y: 40, w: 10, h: 10 })
  assert.equal(deck.slides[0].items.some((item) => item.type === 'image' && item.w === 5), false)

  const inherited = deck.slides[0].items.find((item) => item.type === 'text' && joined({ items: [item] }) === '继承标题')
  assert.deepEqual({ x: inherited.x, y: inherited.y, w: inherited.w, h: inherited.h }, { x: 10, y: 10, w: 100, h: 20 })
  const grouped = deck.slides[0].items.find((item) => item.type === 'text' && joined({ items: [item] }) === '组内')
  assert.deepEqual({ x: grouped.x, y: grouped.y, w: grouped.w, h: grouped.h }, { x: 100, y: 100, w: 20, h: 20 })
  const table = deck.slides[0].items.find((item) => item.type === 'table')
  assert.deepEqual(table.rows, [['细胞']])
  assert.deepEqual({ x: table.x, y: table.y, w: table.w, h: table.h }, { x: 0, y: 0, w: 100, h: 40 })
  assert.deepEqual(table.cols, [])
  assert.equal(table.cells[0][0].text, '细胞')

  const plot = deck.slides[1].items.find((item) => item.type === 'image')
  assert.equal(plot.mime, 'image/png')
  assert.deepEqual(plot.bytes, PNG)
  assert.deepEqual({ x: plot.x, y: plot.y, w: plot.w, h: plot.h }, { x: 8, y: 8, w: 12, h: 12 })
  const kept = deck.slides[1].items.find((item) => item.type === 'text' && joined({ items: [item] }) === '要')
  assert.deepEqual({ x: kept.x, y: kept.y, w: kept.w, h: kept.h }, { x: 0, y: 100, w: 20, h: 10 })
})

function rec(type, payload, ver = 0, instance = 0) {
  const body = Buffer.isBuffer(payload) ? payload : Buffer.from(payload)
  const header = Buffer.alloc(8)
  header.writeUInt16LE((ver & 0xF) | ((instance & 0xFFF) << 4), 0)
  header.writeUInt16LE(type & 0xFFFF, 2)
  header.writeUInt32LE(body.length, 4)
  return Buffer.concat([header, body])
}

function anchor16(top, left, right, bottom) {
  const buf = Buffer.alloc(8)
  buf.writeInt16LE(top, 0)
  buf.writeInt16LE(left, 2)
  buf.writeInt16LE(right, 4)
  buf.writeInt16LE(bottom, 6)
  return buf
}

function shapeText(text, anchor) {
  const textbox = rec(0xF00D, rec(0x0FA0, Buffer.from(text, 'utf16le')), 0xF, 0)
  return rec(0xF004, Buffer.concat([rec(0xF010, anchor), textbox]), 0xF, 0)
}

function shapeImage(anchor) {
  const body = Buffer.alloc(6)
  body.writeUInt16LE(0x4104, 0)
  body.writeUInt32LE(1, 2)
  return rec(0xF004, Buffer.concat([rec(0xF010, anchor), rec(0xF00B, body, 3, 1)]), 0xF, 0)
}

function makeSlide(text, withImage) {
  const shapes = [shapeText(text, anchor16(576, 576, 3456, 1728))]
  if (withImage) shapes.push(shapeImage(anchor16(0, 0, 576, 576)))
  const patriarch = rec(0xF004, rec(0xF009, Buffer.alloc(16), 1, 0), 0xF, 0)
  const spgr = rec(0xF003, Buffer.concat([patriarch, ...shapes]), 0xF, 0)
  return rec(0x03EE, rec(0x040C, rec(0xF002, spgr, 0xF, 0), 0xF, 0), 0xF, 0)
}

function documentRecord() {
  const atom = Buffer.alloc(8)
  atom.writeInt32LE(5760, 0)
  atom.writeInt32LE(4320, 4)
  const persists = Buffer.concat([2, 3].map((id) => {
    const body = Buffer.alloc(20)
    body.writeUInt32LE(id, 0)
    return rec(0x03F3, body)
  }))
  const blipBody = Buffer.concat([Buffer.alloc(16), Buffer.from([0xFF]), Buffer.from(PNG)])
  const blip = rec(0xF01E, blipBody, 0, 0x6E0)
  const head = Buffer.alloc(36)
  head[0] = 6
  head[1] = 6
  head.writeUInt32LE(blip.length, 20)
  head.writeUInt32LE(1, 24)
  head.writeUInt32LE(0xFFFFFFFF, 28)
  const fbse = rec(0xF007, Buffer.concat([head, blip]), 2, 6)
  const group = rec(0x040B, rec(0xF000, rec(0xF001, fbse, 0xF, 1), 0xF, 0), 0xF, 0)
  return rec(0x03E8, Buffer.concat([
    rec(0x03E9, atom),
    rec(0x0FF0, persists, 0xF, 0),
    group,
  ]), 0xF, 0)
}

function buildBinaryPpt() {
  const slideJia = makeSlide('甲', true)
  const slideYi = makeSlide('乙', false)
  const document = documentRecord()
  const offsetPersist = 36
  const persistLen = 8 + 4 + 12
  const offsetDoc = offsetPersist + persistLen
  const offsetYi = offsetDoc + document.length
  const offsetJia = offsetYi + slideYi.length
  const user = Buffer.alloc(28)
  user.writeUInt32LE(256, 0)
  user.writeUInt32LE(offsetPersist, 12)
  user.writeUInt32LE(1, 16)
  const persist = Buffer.alloc(16)
  persist.writeUInt32LE((3 << 20) | 1, 0)
  ;[offsetDoc, offsetJia, offsetYi].forEach((offset, index) => persist.writeUInt32LE(offset, 4 + index * 4))
  const stream = Buffer.concat([
    rec(0x0FF5, user),
    rec(0x1772, persist),
    document,
    slideYi,
    slideJia,
  ])
  const current = Buffer.alloc(12)
  current.writeUInt32LE(0x14, 0)
  current.writeUInt32LE(0, 8)
  return buildCfb([
    { name: 'Current User', data: rec(0x0FF6, current) },
    { name: 'PowerPoint Document', data: stream },
  ])
}

function writeDir(buf, index, name, type, start, size) {
  const off = index * 128
  const encoded = Buffer.from(name, 'utf16le')
  encoded.copy(buf, off, 0, Math.min(encoded.length, 62))
  buf.writeUInt16LE(encoded.length + 2, off + 64)
  buf.writeUInt8(type, off + 66)
  buf.writeUInt32LE(0xFFFFFFFF, off + 68)
  buf.writeUInt32LE(0xFFFFFFFF, off + 72)
  buf.writeUInt32LE(0xFFFFFFFF, off + 76)
  buf.writeUInt32LE(start >>> 0, off + 116)
  buf.writeUInt32LE(size >>> 0, off + 120)
}

function buildCfb(files) {
  const sectorSize = 512
  const miniSize = 64
  const cutoff = 4096
  const miniParts = []
  const regular = []
  files.forEach((file) => {
    const data = Buffer.from(file.data)
    if (data.length < cutoff) {
      const start = miniParts.reduce((sum, part) => sum + part.sectors, 0)
      const sectors = Math.max(1, Math.ceil(data.length / miniSize))
      miniParts.push({ name: file.name, data, sectors, start, size: data.length })
    } else {
      regular.push({ name: file.name, data })
    }
  })
  const miniStream = miniParts.length
    ? Buffer.concat(miniParts.map((part) => {
      const padded = Buffer.alloc(part.sectors * miniSize)
      part.data.copy(padded)
      return padded
    }))
    : Buffer.alloc(0)
  const miniFat = Buffer.alloc(sectorSize, 0xFF)
  let cursor = 0
  miniParts.forEach((part) => {
    for (let i = 0; i < part.sectors; i += 1) {
      miniFat.writeUInt32LE(i + 1 < part.sectors ? cursor + 1 : 0xFFFFFFFE, cursor * 4)
      cursor += 1
    }
  })
  const miniStreamSectors = Math.ceil(miniStream.length / sectorSize)
  let nextSector = 3 + miniStreamSectors
  regular.forEach((file) => {
    file.sectors = Math.ceil(file.data.length / sectorSize)
    file.start = nextSector
    nextSector += file.sectors
  })
  const fat = Buffer.alloc(sectorSize, 0xFF)
  fat.writeUInt32LE(0xFFFFFFFD, 0)
  fat.writeUInt32LE(0xFFFFFFFE, 4)
  fat.writeUInt32LE(0xFFFFFFFE, 8)
  for (let i = 0; i < miniStreamSectors; i += 1) {
    fat.writeUInt32LE(i + 1 < miniStreamSectors ? 4 + i : 0xFFFFFFFE, (3 + i) * 4)
  }
  regular.forEach((file) => {
    for (let i = 0; i < file.sectors; i += 1) {
      fat.writeUInt32LE(i + 1 < file.sectors ? file.start + i + 1 : 0xFFFFFFFE, (file.start + i) * 4)
    }
  })
  const dir = Buffer.alloc(sectorSize, 0)
  const entries = [
    { name: 'Root Entry', type: 5, start: miniStreamSectors ? 3 : 0xFFFFFFFE, size: miniStream.length },
    ...miniParts.map((part) => ({ name: part.name, type: 2, start: part.start, size: part.size })),
    ...regular.map((file) => ({ name: file.name, type: 2, start: file.start, size: file.data.length })),
  ]
  entries.forEach((entry, index) => writeDir(dir, index, entry.name, entry.type, entry.start, entry.size))
  const header = Buffer.alloc(sectorSize, 0)
  Buffer.from([0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1]).copy(header)
  header.writeUInt16LE(0x003E, 0x18)
  header.writeUInt16LE(0x0003, 0x1A)
  header.writeUInt16LE(0xFFFE, 0x1C)
  header.writeUInt16LE(9, 0x1E)
  header.writeUInt16LE(6, 0x20)
  header.writeUInt32LE(1, 0x2C)
  header.writeUInt32LE(1, 0x30)
  header.writeUInt32LE(cutoff, 0x38)
  header.writeUInt32LE(2, 0x3C)
  header.writeUInt32LE(1, 0x40)
  header.writeUInt32LE(0xFFFFFFFE, 0x44)
  header.writeUInt32LE(0, 0x48)
  header.writeUInt32LE(0, 0x4C)
  for (let i = 1; i < 109; i += 1) header.writeUInt32LE(0xFFFFFFFF, 0x4C + i * 4)
  const parts = [header, fat, dir, miniFat]
  if (miniStreamSectors) {
    const padded = Buffer.alloc(miniStreamSectors * sectorSize)
    miniStream.copy(padded)
    parts.push(padded)
  }
  regular.forEach((file) => {
    const padded = Buffer.alloc(file.sectors * sectorSize)
    file.data.copy(padded)
    parts.push(padded)
  })
  return Buffer.concat(parts)
}

test('旧版 ppt 按页读出文字和图片，不跟文件里的物理顺序走', () => {
  const deck = readPptSlides(buildBinaryPpt())
  assert.ok(deck)
  assert.deepEqual([deck.width, deck.height], [960, 720])
  assert.deepEqual(deck.slides.map((slide) => joined(slide)), ['甲', '乙'])
  const text = deck.slides[0].items.find((item) => item.type === 'text')
  assert.deepEqual({ x: text.x, y: text.y, w: text.w, h: text.h }, { x: 96, y: 96, w: 480, h: 192 })
  const image = deck.slides[0].items.find((item) => item.type === 'image')
  assert.equal(image.mime, 'image/png')
  assert.deepEqual(image.bytes, PNG)
  assert.deepEqual({ x: image.x, y: image.y, w: image.w, h: image.h }, { x: 0, y: 0, w: 96, h: 96 })
  assert.equal(deck.slides[1].items.some((item) => item.type === 'image'), false)
})

test('旧版 ppt 的 FAT 链不完整时不预览', () => {
  const bytes = Buffer.from(buildBinaryPpt())
  bytes.writeUInt32LE(110, 0x2C)
  assert.equal(readPptSlides(bytes), null)
})

test('旧版 ppt 超过 109 个 FAT 扇区时仍能读到后面的页', () => {
  const deck = readPptSlides(buildDifatPpt())
  assert.ok(deck)
  assert.deepEqual(deck.slides.map((slide) => joined(slide)), ['大'])
})

function buildDifatPpt() {
  const sectorSize = 512
  const fatsect = 0xFFFFFFFD
  const difsect = 0xFFFFFFFC
  const end = 0xFFFFFFFE
  const dataStart = 109 * (sectorSize / 4)
  const dataSectors = 8
  const last = dataStart + dataSectors - 1
  const file = Buffer.alloc((last + 2) * sectorSize)
  const at = (index) => (index + 1) * sectorSize
  Buffer.from([0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1]).copy(file)
  file.writeUInt16LE(0x003E, 0x18)
  file.writeUInt16LE(0x0003, 0x1A)
  file.writeUInt16LE(0xFFFE, 0x1C)
  file.writeUInt16LE(9, 0x1E)
  file.writeUInt16LE(6, 0x20)
  file.writeUInt32LE(110, 0x2C)
  file.writeUInt32LE(110, 0x30)
  file.writeUInt32LE(4096, 0x38)
  file.writeUInt32LE(end, 0x3C)
  file.writeUInt32LE(111, 0x44)
  file.writeUInt32LE(1, 0x48)
  for (let i = 0; i < 109; i += 1) file.writeUInt32LE(i, 0x4C + i * 4)
  for (let sector = 0; sector <= 108; sector += 1) file.fill(0xFF, at(sector), at(sector) + sectorSize)
  for (let i = 0; i <= 109; i += 1) file.writeUInt32LE(fatsect, at(0) + i * 4)
  file.writeUInt32LE(end, at(0) + 110 * 4)
  file.writeUInt32LE(difsect, at(0) + 111 * 4)
  file.fill(0xFF, at(109), at(109) + sectorSize)
  for (let i = 0; i < dataSectors - 1; i += 1) file.writeUInt32LE(dataStart + i + 1, at(109) + i * 4)
  file.writeUInt32LE(end, at(109) + (dataSectors - 1) * 4)
  file.fill(0xFF, at(111), at(111) + sectorSize)
  file.writeUInt32LE(109, at(111))
  file.writeUInt32LE(end, at(111) + sectorSize - 4)
  const dir = Buffer.alloc(sectorSize)
  writeDir(dir, 0, 'Root Entry', 5, end, 0)
  writeDir(dir, 1, 'PowerPoint Document', 2, dataStart, dataSectors * sectorSize)
  dir.copy(file, at(110))
  makeSlide('大', false).copy(file, at(dataStart + 1))
  return file
}

test('预览栏比幻灯片窄或矮时整页缩小，不裁四边', () => {
  const deck = readPptSlides(samplePptx())
  const narrow = fitSlideFrame(400, 800, deck.width, deck.height)
  assert.ok(narrow.scale < 1)
  assert.ok(narrow.scale === 400 / deck.width)
  assert.ok(narrow.width <= 400)
  assert.ok(narrow.height <= 800)
  assert.ok(Math.abs(narrow.width / narrow.height - deck.width / deck.height) < 1e-9)
  assert.ok(Math.abs(narrow.width - deck.width * narrow.scale) < 1e-6)
  assert.ok(Math.abs(narrow.height - deck.height * narrow.scale) < 1e-6)

  const short = fitSlideFrame(1000, 200, deck.width, deck.height)
  assert.ok(short.scale < 1)
  assert.ok(short.scale === 200 / deck.height)
  assert.ok(short.width <= 1000)
  assert.ok(short.height <= 200)
  assert.ok(Math.abs(short.width / short.height - deck.width / deck.height) < 1e-9)

  const roomy = fitSlideFrame(2000, 2000, deck.width, deck.height)
  assert.equal(roomy.scale, 1)
  assert.deepEqual([roomy.width, roomy.height], [deck.width, deck.height])

  for (const slide of deck.slides) {
    const width = slide.width || deck.width
    const height = slide.height || deck.height
    for (const item of slide.items) {
      if (item.x < 0 || item.y < 0 || item.x + item.w > width + 1 || item.y + item.h > height + 1) {
        throw new Error(`SLIDE_ITEM_OUT ${item.type} ${item.x},${item.y},${item.w},${item.h} slide ${width}x${height}`)
      }
      assert.ok((item.x + item.w) * narrow.scale <= narrow.width + 1)
      assert.ok((item.y + item.h) * narrow.scale <= narrow.height + 1)
    }
  }
})

test('预览组件按幻灯片宽高整页容纳，不再压进栏宽后裁切', () => {
  const source = readFileSync(new URL('./PptSlidePreview.vue', import.meta.url), 'utf8')
  assert.match(source, /--slide-w/)
  assert.match(source, /--slide-h/)
  assert.match(source, /slideWidth\(slide\)/)
  assert.match(source, /100cqw/)
  assert.match(source, /aspect-ratio:\s*var\(--slide-w\)\s*\/\s*var\(--slide-h\)/)
  assert.match(source, /object-fit:\s*contain/)
  assert.match(source, /\.ppt-text \{[\s\S]*overflow:\s*visible/)
  assert.match(source, /item\.cols/)
  assert.match(source, /whiteSpace:\s*nowrap \? 'nowrap'/)
  assert.doesNotMatch(source, /overflow-wrap:\s*anywhere/)
  assert.doesNotMatch(source, /flex:\s*0 0 100%/)
  assert.doesNotMatch(source, /size:\s*14\s*\}/)
  const fill = source.match(/object-fit:\s*fill/)
  if (fill) throw new Error(`PPT_PREVIEW_STILL_FILLS ${fill[0]}`)
})

function decoratedPptx() {
  return zipSync({
    'ppt/presentation.xml': xml(`<?xml version="1.0"?>
      <p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
        <p:sldSz cx="12192000" cy="6858000"/>
        <p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>
      </p:presentation>`),
    'ppt/_rels/presentation.xml.rels': xml(`<Relationships>
      <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>
    </Relationships>`),
    'ppt/theme/theme1.xml': xml(`<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
      <a:themeElements>
        <a:clrScheme>
          <a:dk1><a:srgbClr val="000000"/></a:dk1>
          <a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>
        </a:clrScheme>
        <a:fontScheme>
          <a:majorFont><a:latin typeface="Arial"/><a:ea typeface="微软雅黑"/></a:majorFont>
          <a:minorFont><a:latin typeface="Arial"/><a:ea typeface="微软雅黑"/></a:minorFont>
        </a:fontScheme>
      </a:themeElements>
    </a:theme>`),
    'ppt/slides/slide1.xml': xml(`<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
      <p:cSld><p:spTree>
        <p:sp>
          <p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="322506" y="-156953"/><a:ext cx="9584891" cy="914401"/></a:xfrm></p:spPr>
          <p:txBody>
            <a:bodyPr/>
            <a:lstStyle/>
            <a:p><a:r><a:rPr><a:solidFill><a:srgbClr val="00B2A9"/></a:solidFill><a:latin typeface="+mn-lt"/></a:rPr><a:t>Binding results:CHO-K1-hTSPAN8(T)-EGFP</a:t></a:r></a:p>
          </p:txBody>
        </p:sp>
        <p:graphicFrame>
          <p:xfrm><a:off x="8153400" y="941613"/><a:ext cx="4076700" cy="5418180"/></p:xfrm>
          <a:graphic><a:graphicData>
            <a:tbl><a:tr><a:tc><a:txBody><a:p><a:r><a:t>Ab.161</a:t></a:r></a:p></a:txBody></a:tc></a:tr></a:tbl>
          </a:graphicData></a:graphic>
        </p:graphicFrame>
      </p:spTree></p:cSld>
    </p:sld>`),
    'ppt/slides/_rels/slide1.xml.rels': xml(`<Relationships>
      <Relationship Id="rIdLayout" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
    </Relationships>`),
    'ppt/slideLayouts/slideLayout1.xml': xml(`<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
      <p:cSld><p:spTree>
        <p:sp>
          <p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="630748" y="-4150"/><a:ext cx="8881745" cy="913448"/></a:xfrm></p:spPr>
          <p:txBody>
            <a:bodyPr/>
            <a:lstStyle><a:lvl1pPr><a:defRPr sz="2600" b="1"><a:solidFill><a:srgbClr val="1B67B2"/></a:solidFill></a:defRPr></a:lvl1pPr></a:lstStyle>
            <a:p><a:r><a:t>ENTER YOUR TITLE HERE</a:t></a:r></a:p>
          </p:txBody>
        </p:sp>
        <p:sp>
          <p:spPr>
            <a:xfrm><a:off x="0" y="0"/><a:ext cx="311085" cy="913448"/></a:xfrm>
            <a:solidFill><a:srgbClr val="00B1A9"/></a:solidFill>
          </p:spPr>
        </p:sp>
        <p:sp>
          <p:spPr><a:xfrm><a:off x="423544" y="6362065"/><a:ext cx="3017239" cy="276999"/></a:xfrm><a:noFill/></p:spPr>
          <p:txBody>
            <a:bodyPr/>
            <a:p><a:r><a:rPr sz="1200"><a:solidFill><a:schemeClr val="bg1"><a:lumMod val="65000"/></a:schemeClr></a:solidFill></a:rPr><a:t>CONFIDENTIAL AND PROPRIETARY</a:t></a:r></a:p>
          </p:txBody>
        </p:sp>
        <p:sp>
          <p:spPr><a:xfrm><a:off x="5596380" y="6361924"/><a:ext cx="999241" cy="485005"/></a:xfrm><a:noFill/></p:spPr>
          <p:txBody>
            <a:bodyPr anchor="ctr"/>
            <a:p><a:fld type="slidenum"><a:rPr><a:solidFill><a:srgbClr val="1B67B2"/></a:solidFill></a:rPr><a:t>‹#›</a:t></a:fld></a:p>
          </p:txBody>
        </p:sp>
        <p:pic>
          <p:blipFill><a:blip r:embed="rIdLogo"/></p:blipFill>
          <p:spPr><a:xfrm><a:off x="9477553" y="6102128"/><a:ext cx="2403297" cy="633318"/></a:xfrm></p:spPr>
        </p:pic>
      </p:spTree></p:cSld>
    </p:sldLayout>`),
    'ppt/slideLayouts/_rels/slideLayout1.xml.rels': xml(`<Relationships>
      <Relationship Id="rIdMaster" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>
      <Relationship Id="rIdLogo" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/logo.png"/>
    </Relationships>`),
    'ppt/slideMasters/slideMaster1.xml': xml(`<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
      <p:cSld><p:spTree>
        <p:sp>
          <p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="608400" y="608400"/><a:ext cx="10969200" cy="705600"/></a:xfrm></p:spPr>
          <p:txBody><a:bodyPr anchor="ctr"/><a:p><a:r><a:t>母版标题</a:t></a:r></a:p></p:txBody>
        </p:sp>
      </p:spTree></p:cSld>
      <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
      <p:txStyles>
        <p:titleStyle><a:lvl1pPr><a:defRPr sz="3600"/></a:lvl1pPr></p:titleStyle>
      </p:txStyles>
    </p:sldMaster>`),
    'ppt/media/logo.png': PNG,
  })
}

test('版式色条页脚页码会画上，标题完整且越界表格不裁', () => {
  const deck = readPptSlides(decoratedPptx())
  assert.ok(deck)
  assert.equal(deck.slides.length, 1)
  const slide = deck.slides[0]
  const text = joined(slide)
  assert.match(text, /Binding results:CHO-K1-hTSPAN8\(T\)-EGFP/)
  assert.match(text, /CONFIDENTIAL AND PROPRIETARY/)
  assert.match(text, /^1$/m)
  assert.doesNotMatch(text, /母版标题/)
  assert.doesNotMatch(text, /ENTER YOUR TITLE HERE/)
  assert.doesNotMatch(text, /‹#›/)

  const title = slide.items.find((item) => item.type === 'text' && joined({ items: [item] }).includes('Binding results'))
  assert.equal(title.valign, 'middle')
  assert.equal(title.paragraphs[0].runs[0].size, 34.666666666666664)
  assert.equal(title.paragraphs[0].runs[0].bold, true)
  assert.equal(title.paragraphs[0].runs[0].color, '#00B2A9')
  assert.equal(title.paragraphs[0].runs[0].font, 'Arial')
  assert.ok(title.y >= 0)
  assert.ok(title.y + title.h <= slide.height + 1)

  const bar = slide.items.find((item) => item.type === 'shape' && item.fill === '#00B1A9')
  assert.ok(bar)
  assert.ok(bar.x >= 0 && bar.y >= 0)

  const footer = slide.items.find((item) => item.type === 'text' && joined({ items: [item] }).includes('CONFIDENTIAL'))
  assert.equal(String(footer.paragraphs[0].runs[0].color).toLowerCase(), '#a6a6a6')
  assert.ok(footer.y + footer.h <= slide.height + 1)

  const pageNo = slide.items.find((item) => item.type === 'text' && joined({ items: [item] }) === '1')
  assert.equal(pageNo.valign, 'middle')
  assert.equal(pageNo.paragraphs[0].runs[0].color, '#1B67B2')

  const logo = slide.items.find((item) => item.type === 'image')
  assert.ok(logo)
  const table = slide.items.find((item) => item.type === 'table')
  assert.ok(table.x + table.w <= slide.width + 1)
  assert.ok(slide.width >= 1284)
  assert.ok(slide.height >= 720)
})

function sampleTablePptx() {
  const header = (text) => `<a:tc><a:txBody><a:bodyPr/><a:p><a:pPr algn="ctr"/><a:r><a:rPr sz="1400" b="1"/><a:t>${text}</a:t></a:r></a:p></a:txBody><a:tcPr anchor="ctr"/></a:tc>`
  const data = (text) => `<a:tc><a:txBody><a:bodyPr/><a:p><a:pPr algn="ctr"/><a:r><a:rPr sz="1200"/><a:t>${text}</a:t></a:r></a:p></a:txBody><a:tcPr anchor="ctr"/></a:tc>`
  const rows = [
    `<a:tr h="301901">${header('No.')}${header('Clone Name')}${header('Lot.')}</a:tr>`,
    ...Array.from({ length: 20 }, (_, index) => {
      const no = String(index + 1).padStart(2, '0')
      return `<a:tr h="255669">${data(`Ab.${no}`)}${data(`20R497_RMBKS1AAB42U_h1.0`)}${data('20261214')}</a:tr>`
    }),
  ]
  return zipSync({
    'ppt/presentation.xml': xml(`<?xml version="1.0"?>
      <p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
        <p:sldSz cx="12192000" cy="6858000"/>
        <p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>
      </p:presentation>`),
    'ppt/_rels/presentation.xml.rels': xml(`<Relationships>
      <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>
    </Relationships>`),
    'ppt/slides/slide1.xml': xml(`<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
      <p:cSld><p:spTree>
        <p:graphicFrame>
          <p:xfrm><a:off x="0" y="941613"/><a:ext cx="4038599" cy="5418180"/></p:xfrm>
          <a:graphic><a:graphicData>
            <a:tbl>
              <a:tblGrid>
                <a:gridCol w="582335"/>
                <a:gridCol w="2498322"/>
                <a:gridCol w="957942"/>
              </a:tblGrid>
              ${rows.join('')}
            </a:tbl>
          </a:graphicData></a:graphic>
        </p:graphicFrame>
      </p:spTree></p:cSld>
    </p:sld>`),
  })
}

test('样品表保留列宽、行高和格子字号，20 行都在', () => {
  const deck = readPptSlides(sampleTablePptx())
  assert.ok(deck)
  const table = deck.slides[0].items.find((item) => item.type === 'table')
  assert.equal(table.rows.length, 21)
  assert.deepEqual(table.rows[0], ['No.', 'Clone Name', 'Lot.'])
  assert.equal(table.rows[19][0], 'Ab.19')
  assert.equal(table.rows[20][0], 'Ab.20')
  assert.equal(table.rows[20][1], '20R497_RMBKS1AAB42U_h1.0')
  assert.deepEqual(table.cols, [61, 262, 101])
  assert.equal(table.rowHeights[0], 32)
  assert.equal(table.rowHeights[1], 27)
  assert.equal(table.cells[0][1].size, 14 * 96 / 72)
  assert.equal(table.cells[0][1].bold, true)
  assert.equal(table.cells[0][1].align, 'center')
  assert.equal(table.cells[1][1].size, 12 * 96 / 72)
  assert.equal(table.cells[1][1].valign, 'middle')
  assert.ok(table.cols[1] > table.cols[0] * 3)
})

test('不是演示文稿时不预览', () => {
  assert.equal(readPptSlides(Uint8Array.from([1, 2, 3, 4, 5, 6, 7, 8])), null)
  assert.equal(readPptSlides(zipSync({ 'hello.txt': strToU8('hi') })), null)
})
