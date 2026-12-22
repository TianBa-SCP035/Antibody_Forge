import assert from 'node:assert/strict'
import test from 'node:test'

import { strToU8, zipSync } from 'fflate'

import {
  AFFINITY_FONT_PX,
  AFFINITY_ROW_PX,
  AFFINITY_TEXT_SCALE,
  AFFINITY_CHART_MIN_PX,
  AFFINITY_CHART_ROW_PX,
  PREVIEW_FONT_PX,
  affinityChartWidth,
  affinityResultChoices,
  affinityTextWidth,
  filterAffinityResultRows,
  anchorBox,
  dispimgId,
  analyteDisplayText,
  layoutAffinityPictures,
  layoutAnalyteColumn,
  layoutFitHeaderRange,
  previewSheetMode,
  readExcelPictures,
  useAffinitySheetLayout,
} from './excelPictures.js'

const PNG = Uint8Array.from(Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
  'base64',
))

function xml(text) {
  return strToU8(text)
}

function sampleWorkbook() {
  return zipSync({
    'xl/workbook.xml': xml(`<?xml version="1.0"?>
      <workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
        <sheets>
          <sheet name="结果" sheetId="1" r:id="rId1"/>
          <sheet name="图" sheetId="2" r:id="rId2"/>
        </sheets>
      </workbook>`),
    'xl/_rels/workbook.xml.rels': xml(`<?xml version="1.0"?>
      <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
        <Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/>
        <Relationship Id="rId2" Type="worksheet" Target="worksheets/sheet2.xml"/>
      </Relationships>`),
    'xl/worksheets/sheet1.xml': xml('<worksheet/>'),
    'xl/worksheets/_rels/sheet1.xml.rels': xml(`<?xml version="1.0"?>
      <Relationships>
        <Relationship Id="rId1" Type="vmlDrawing" Target="../drawings/vmlDrawing1.vml"/>
      </Relationships>`),
    'xl/drawings/vmlDrawing1.vml': xml(`<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:o="urn:schemas-microsoft-com:office:office">
      <v:shape style="position:absolute;margin-left:10pt;margin-top:20pt;width:30pt;height:40pt">
        <v:imagedata r:id="rId1" o:relid="rId1"/>
      </v:shape>
    </xml>`),
    'xl/drawings/_rels/vmlDrawing1.vml.rels': xml(`<Relationships>
      <Relationship Id="rId1" Type="image" Target="../media/legacy.png"/>
    </Relationships>`),
    'xl/worksheets/sheet2.xml': xml('<worksheet><sheetData><row r="3"><c r="B3" vm="1"><v>0</v></c></row></sheetData></worksheet>'),
    'xl/metadata.xml': xml(`<metadata>
      <valueMetadata count="1"><bk><rc t="1" v="0"/></bk></valueMetadata>
    </metadata>`),
    'xl/richData/rdrichvaluestructure.xml': xml(`<rvStructures>
      <s t="_localImage"><k n="_rvRel:LocalImageIdentifier" t="i"/><k n="CalcOrigin" t="i"/></s>
    </rvStructures>`),
    'xl/richData/rdrichvalue.xml': xml('<rvData><rv s="0"><v>0</v><v>1</v></rv></rvData>'),
    'xl/richData/richValueRel.xml': xml(`<richValueRels xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <rel r:id="rId1"/>
    </richValueRels>`),
    'xl/richData/_rels/richValueRel.xml.rels': xml(`<Relationships>
      <Relationship Id="rId1" Type="image" Target="../media/cell-placed.png"/>
    </Relationships>`),
    'xl/worksheets/_rels/sheet2.xml.rels': xml(`<Relationships>
      <Relationship Id="rId1" Type="drawing" Target="../drawings/drawing1.xml"/>
    </Relationships>`),
    'xl/drawings/drawing1.xml': xml(`<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <xdr:twoCellAnchor>
        <xdr:from><xdr:col>1</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>2</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
        <xdr:to><xdr:col>3</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>6</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>
        <xdr:pic><xdr:blipFill><a:blip r:embed="rId1"/></xdr:blipFill></xdr:pic>
      </xdr:twoCellAnchor>
      <xdr:oneCellAnchor>
        <xdr:from><xdr:col>0</xdr:col><xdr:colOff>9525</xdr:colOff><xdr:row>0</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
        <xdr:ext cx="19050" cy="19050"/>
        <xdr:pic><a:blip r:embed="rId2"/></xdr:pic>
      </xdr:oneCellAnchor>
    </xdr:wsDr>`),
    'xl/drawings/_rels/drawing1.xml.rels': xml(`<Relationships>
      <Relationship Id="rId1" Type="image" Target="../media/float.png"/>
      <Relationship Id="rId2" Type="image" Target="../media/skip.emf"/>
    </Relationships>`),
    'xl/cellimages.xml': xml(`<etc:cellImages xmlns:etc="http://www.wps.cn/officeDocument/2017/etCustomData" xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <etc:cellImage><xdr:pic>
        <xdr:nvPicPr><xdr:cNvPr id="1" name="ID_ABC"/></xdr:nvPicPr>
        <xdr:blipFill><a:blip r:embed="rId1"/></xdr:blipFill>
      </xdr:pic></etc:cellImage>
    </etc:cellImages>`),
    'xl/_rels/cellimages.xml.rels': xml(`<Relationships>
      <Relationship Id="rId1" Type="image" Target="media/cell.png"/>
    </Relationships>`),
    'xl/media/float.png': PNG,
    'xl/media/legacy.png': PNG,
    'xl/media/cell.png': PNG,
    'xl/media/cell-placed.png': PNG,
    'xl/media/skip.emf': Uint8Array.from([1, 2, 3]),
  })
}

test('xlsx 里的浮动图、旧式图和单元格图按原表读出来', () => {
  const book = readExcelPictures(sampleWorkbook())
  assert.deepEqual(Object.keys(book.bySheet), ['结果', '图'])
  assert.equal(book.bySheet['结果'].anchors.length, 1)
  assert.equal(book.bySheet['结果'].anchors[0].extX, 30 * 12700)
  assert.equal(book.bySheet['结果'].anchors[0].extY, 40 * 12700)
  assert.equal(book.bySheet['结果'].anchors[0].mime, 'image/png')
  assert.deepEqual(book.bySheet['结果'].anchors[0].bytes, PNG)
  assert.equal(book.bySheet['图'].anchors.length, 1)
  assert.equal(book.bySheet['图'].anchors[0].fromCol, 1)
  assert.equal(book.bySheet['图'].anchors[0].fromRow, 2)
  assert.equal(book.bySheet['图'].anchors[0].toCol, 3)
  assert.equal(book.bySheet['图'].anchors[0].toRow, 6)
  assert.equal(book.bySheet['图'].cells.B3.mime, 'image/png')
  assert.deepEqual(book.bySheet['图'].cells.B3.bytes, PNG)
  assert.equal(book.bySheet['图'].cellImages.ID_ABC.mime, 'image/png')
  assert.deepEqual(book.bySheet['图'].cellImages.ID_ABC.bytes, PNG)
})

test('不是 xlsx 的内容不报错', () => {
  assert.deepEqual(readExcelPictures(Uint8Array.from([1, 2, 3])).bySheet, {})
})

test('单元格公式里的图片编号和锚点像素', () => {
  assert.equal(dispimgId('_xlfn.DISPIMG("ID_ABC",1)'), 'ID_ABC')
  assert.equal(dispimgId('阳性'), '')
  const box = anchorBox({
    fromCol: 1,
    fromColOff: 0,
    fromRow: 2,
    fromRowOff: 0,
    toCol: 3,
    toColOff: 0,
    toRow: 6,
    toRowOff: 0,
    extX: 0,
    extY: 0,
  }, [72, 72, 72, 72], [22, 22, 22, 22, 22, 22, 22], 0, 0)
  assert.deepEqual(box, { left: 108, top: 66, width: 144, height: 88 })
})

test('只有亲和力结果里的亲和力、样品信息和实验计划表才改预览', () => {
  assert.equal(useAffinitySheetLayout('affinity', '亲和力'), true)
  assert.equal(useAffinitySheetLayout('affinity', 'Sample information'), false)
  assert.equal(useAffinitySheetLayout('', '亲和力'), false)
  assert.equal(previewSheetMode('affinity', '亲和力'), 'chart')
  assert.equal(previewSheetMode('affinity', 'Experimental plan'), 'plan')
  assert.equal(previewSheetMode('affinity', 'Sample information'), 'sample')
  assert.equal(previewSheetMode('affinity', 'sample information'), 'sample')
  assert.equal(previewSheetMode('', 'Experimental plan'), '')
  assert.equal(previewSheetMode('', 'Sample information'), '')
  assert.equal(AFFINITY_FONT_PX, 16)
})

test('实验计划的分析物名称换行且不改浓度列', () => {
  const laid = layoutAnalyteColumn([
    { row: 0, col: 1, text: 'Name of analyte' },
    { row: 0, col: 2, text: 'Concentration' },
    { row: 1, col: 1, text: 'hCD3E-His cynoCD3E-His' },
    { row: 1, col: 2, text: '10 nM' },
  ], [72, 60, 70], [20, 20], 0, 0)
  assert.equal(laid.wrapCol, 1)
  assert.ok(laid.colWidths[1] > 60)
  assert.ok(laid.colWidths[1] <= 280)
  assert.equal(laid.colWidths[2], 70)
  assert.ok(laid.rowHeights[1] > 20)
  assert.ok(laid.rowHeights[1] < 200)
  const paired = layoutAnalyteColumn([
    { row: 0, col: 1, text: 'Name of analyte' },
    { row: 1, col: 1, text: 'hCD3E-His、cynoCD3E-His' },
    { row: 1, col: 2, text: '10 nM' },
  ], [72, 60, 70], [20, 20], 0, 0)
  assert.equal(analyteDisplayText('hCD3E-His、cynoCD3E-His'), 'hCD3E-His、\ncynoCD3E-His')
  assert.equal(paired.wrapCol, 1)
  assert.equal(paired.colWidths[2], 70)
  assert.ok(paired.colWidths[1] < 280)
  assert.ok(paired.rowHeights[1] > 40)
  assert.ok(paired.rowHeights[1] < 200)
})

test('亲和力表单格图放大到能看清曲线，文字列不跟着撑开', () => {
  const anchor = {
    fromCol: 7,
    fromColOff: 19050,
    fromRow: 1,
    fromRowOff: 19050,
    toCol: 7,
    toColOff: 2572106,
    toRow: 1,
    toRowOff: 1600421,
    extX: 0,
    extY: 0,
  }
  const laid = layoutAffinityPictures([anchor], Array(9).fill(80), [40, 170], 0, 0)
  assert.equal(laid.floatAnchors.length, 0)
  assert.equal(laid.cellAnchors.length, 1)
  assert.equal(laid.cellAnchors[0].col, 7)
  assert.equal(laid.cellAnchors[0].row, 1)
  assert.equal(laid.colWidths[7], affinityChartWidth(anchor))
  assert.ok(laid.colWidths[7] >= AFFINITY_CHART_MIN_PX)
  assert.equal(laid.colWidths[0], Math.round(80 * AFFINITY_TEXT_SCALE))
  assert.equal(laid.rowHeights[1], AFFINITY_CHART_ROW_PX)
  assert.equal(laid.rowHeights[0], AFFINITY_ROW_PX)
  assert.ok(laid.rowHeights[1] > 170)
  const spanned = layoutAffinityPictures([{
    fromCol: 1,
    fromColOff: 0,
    fromRow: 2,
    fromRowOff: 0,
    toCol: 3,
    toColOff: 0,
    toRow: 6,
    toRowOff: 0,
    extX: 0,
    extY: 0,
  }], [72, 72, 72, 72], [22, 22, 22, 22, 22, 22, 22], 0, 0)
  assert.equal(spanned.cellAnchors.length, 0)
  assert.equal(spanned.floatAnchors.length, 1)
})

test('亲和力表只加宽 Ligand Name 到 kd，曲线列和 Result 不动', () => {
  const texts = [
    { row: 0, col: 0, text: 'Ligand Name' },
    { row: 0, col: 1, text: 'Capture level' },
    { row: 0, col: 2, text: 'Analyte Set Name' },
    { row: 0, col: 3, text: 'Association' },
    { row: 0, col: 4, text: 'kd' },
    { row: 0, col: 5, text: 'Result diagram' },
    { row: 0, col: 6, text: 'Result' },
    { row: 1, col: 0, text: 'ANPEP-Ligand-01' },
    { row: 1, col: 2, text: 'hANPEP-His' },
    { row: 1, col: 4, text: '1.23E-09' },
    { row: 1, col: 6, text: 'Negative' },
  ]
  const before = [80, 80, 80, 80, 80, 420, 90]
  const laid = layoutFitHeaderRange(texts, before, 0, 0, 'ligand name', 'kd', AFFINITY_FONT_PX)
  assert.ok(laid[0] > before[0])
  assert.ok(laid[1] > before[1])
  assert.ok(laid[2] > before[2])
  assert.ok(laid[3] > before[3])
  assert.ok(laid[4] > before[4])
  assert.ok(laid[1] >= affinityTextWidth('Capture level', AFFINITY_FONT_PX))
  assert.ok(laid[2] >= affinityTextWidth('Analyte Set Name', AFFINITY_FONT_PX))
  assert.ok(laid[3] >= affinityTextWidth('Association', AFFINITY_FONT_PX))
  assert.ok(laid[0] >= affinityTextWidth('ANPEP-Ligand-01', AFFINITY_FONT_PX))
  assert.equal(laid[5], 420)
  assert.equal(laid[6], 90)
})

test('亲和力表真实表头加宽到最右侧 kd，前面的 KD 不提前收住', () => {
  const texts = [
    { row: 0, col: 0, text: 'Ligand Name' },
    { row: 0, col: 1, text: 'Capture level(RU)' },
    { row: 0, col: 2, text: 'Analyte Set Name' },
    { row: 0, col: 3, text: 'Association(RU)' },
    { row: 0, col: 4, text: 'KD' },
    { row: 0, col: 5, text: 'ka (1/Ms)' },
    { row: 0, col: 6, text: 'kd (1/s)' },
    { row: 0, col: 7, text: 'Result diagram' },
    { row: 0, col: 8, text: 'Result' },
    { row: 1, col: 0, text: '001-20R503_RMBKS1AABR4I' },
    { row: 1, col: 4, text: '1.23E-09' },
    { row: 1, col: 5, text: '2.34E+05' },
    { row: 1, col: 6, text: '3.45E-04' },
    { row: 1, col: 8, text: 'Negative' },
  ]
  const before = [80, 80, 80, 80, 80, 80, 80, 420, 90]
  const laid = layoutFitHeaderRange(texts, before, 0, 0, 'ligand name', 'kd', AFFINITY_FONT_PX)
  assert.ok(laid[0] >= affinityTextWidth('001-20R503_RMBKS1AABR4I', AFFINITY_FONT_PX))
  assert.ok(laid[1] >= affinityTextWidth('Capture level(RU)', AFFINITY_FONT_PX))
  assert.ok(laid[4] >= affinityTextWidth('KD', AFFINITY_FONT_PX))
  assert.ok(laid[5] >= affinityTextWidth('ka (1/Ms)', AFFINITY_FONT_PX))
  assert.ok(laid[6] >= affinityTextWidth('kd (1/s)', AFFINITY_FONT_PX))
  assert.ok(laid[5] > before[5])
  assert.ok(laid[6] > before[6])
  assert.equal(laid[7], 420)
  assert.equal(laid[8], 90)
})

test('样品信息表只加宽 Serial number 到 mole', () => {
  const texts = [
    { row: 0, col: 0, text: 'Serial number' },
    { row: 0, col: 1, text: 'Sensor type' },
    { row: 0, col: 2, text: 'Sample ID' },
    { row: 0, col: 3, text: 'mole' },
    { row: 0, col: 4, text: 'Note' },
    { row: 1, col: 0, text: '06 000 4728' },
    { row: 1, col: 3, text: '1.00E-07' },
    { row: 1, col: 4, text: 'keep' },
  ]
  const before = [72, 72, 72, 72, 72]
  const laid = layoutFitHeaderRange(texts, before, 0, 0, 'serial number', 'mole', PREVIEW_FONT_PX)
  assert.ok(laid[0] > before[0])
  assert.ok(laid[1] > before[1])
  assert.ok(laid[2] > before[2])
  assert.ok(laid[3] > before[3])
  assert.ok(laid[0] >= affinityTextWidth('Serial number', PREVIEW_FONT_PX))
  assert.ok(laid[3] >= affinityTextWidth('1.00E-07', PREVIEW_FONT_PX))
  assert.equal(laid[4], 72)
  const missed = layoutFitHeaderRange(texts, before, 0, 0, 'ligand name', 'kd', PREVIEW_FONT_PX)
  assert.deepEqual(missed, before)
})

test('样品信息表真实末列 molecular weight 也完整加宽', () => {
  const texts = [
    { row: 0, col: 0, text: 'Serial number ' },
    { row: 0, col: 1, text: 'Simple ID' },
    { row: 0, col: 2, text: 'Item number' },
    { row: 0, col: 3, text: 'Conc（mg/ml）' },
    { row: 0, col: 4, text: 'Name of analyte' },
    { row: 0, col: 8, text: 'Batch number' },
    { row: 0, col: 9, text: 'molecular weight' },
    { row: 1, col: 0, text: '1' },
    { row: 1, col: 1, text: '001-20R503_RMBKS1AABR4I_h1.0' },
    { row: 1, col: 9, text: '44340' },
  ]
  const before = [72, 72, 72, 72, 72, 72, 72, 72, 72, 72]
  const laid = layoutFitHeaderRange(texts, before, 0, 0, 'serial number', 'mole', PREVIEW_FONT_PX)
  assert.ok(laid[0] >= affinityTextWidth('Serial number', PREVIEW_FONT_PX))
  assert.ok(laid[1] >= affinityTextWidth('001-20R503_RMBKS1AABR4I_h1.0', PREVIEW_FONT_PX))
  assert.ok(laid[4] >= affinityTextWidth('Name of analyte', PREVIEW_FONT_PX))
  assert.ok(laid[9] >= affinityTextWidth('molecular weight', PREVIEW_FONT_PX))
  const chinese = layoutFitHeaderRange([
    { row: 0, col: 0, text: 'Serial number' },
    { row: 0, col: 1, text: 'Simple ID' },
    { row: 0, col: 2, text: '分子量（Da）' },
  ], [72, 72, 72], 0, 0, 'serial number', 'mole', PREVIEW_FONT_PX)
  assert.ok(chinese[2] >= affinityTextWidth('分子量（Da）', PREVIEW_FONT_PX))
})

test('Result 列按格子原文筛选，别的字对不上', () => {
  const rows = [
    { number: 1, cells: [{ col: 0, text: 'Ligand Name' }, { col: 8, text: 'Result' }] },
    { number: 2, cells: [{ col: 8, text: 'Negative' }] },
    { number: 3, cells: [{ col: 8, text: 'Positive' }] },
    { number: 4, cells: [{ col: 8, text: 'Negative' }] },
  ]
  assert.deepEqual(affinityResultChoices(rows, 8, 1), ['Negative', 'Positive'])
  assert.equal(filterAffinityResultRows(rows, 8, 1, []).length, 4)
  assert.deepEqual(filterAffinityResultRows(rows, 8, 1, ['Negative']).map((row) => row.number), [1, 2, 4])
  assert.deepEqual(filterAffinityResultRows(rows, 8, 1, ['negative']).map((row) => row.number), [1])
})
