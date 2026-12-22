/** 产物 ELISA 热力表：稀释度、孔标记和结论。嵌入板按该板检测靶标选对照板两个 NC 孔，平均再乘 2 判。未嵌入的格子仍用服务端按表头 NC 算的掩码，页面不再打开未嵌入抽屉。 */

export const DEFAULT_DILUTIONS = ['100', '500', '2500', '12500', '62500', '312500', '1562500', '']

/** FACS 嵌入对照板列号上方的固定标记。空列留空框。第 8、9 列各一格，上面 PC1、下面 Tag。不看 Excel 表头，也不参与判阳。 */
export const CONTROL_PLATE_MARKS = [
  { text: '', span: 1 },
  { text: 'NC', span: 1 },
  { text: 'NC', span: 1 },
  { text: '', span: 1 },
  { text: 'ISO', span: 1 },
  { text: 'ISO', span: 1 },
  { text: '', span: 1 },
  { text: 'PC1', tag: 'Tag', span: 1 },
  { text: 'PC1', tag: 'Tag', span: 1 },
  { text: '', span: 1 },
  { text: 'PC2', span: 1 },
  { text: 'PC2', span: 1 },
]

/** ELISA 嵌入对照板列号上方的固定标记。位置与 FACS 同一套，第 8、9 列只写 PC1，不带 Tag。 */
export const ELISA_CONTROL_PLATE_MARKS = CONTROL_PLATE_MARKS.map((mark) => ({ text: mark.text, span: mark.span }))

/** 嵌入对照板参与阈值的列：第 2、3 列。ISO、PC 不进来。 */
const CONTROL_NC_COLUMNS = [1, 2]

/** 按检测靶标开头选对照板 NC 所在行。RABBIT、空靶标、human、cat、猫都看 A 行。 */
export function controlNcRow(detectTarget, mouseStrain) {
  if (String(mouseStrain || '').trim().toUpperCase() === 'RABBIT') return 0
  const text = String(detectTarget || '').trim()
  if (!text) return 0
  const folded = text.toLowerCase()
  if (folded.startsWith('cyno')) return 2
  if (folded.startsWith('mouse')) return 4
  if (folded.startsWith('dog')) return 6
  return 0
}

export function displayDilutions(value, fallback = false) {
  const blank = Array(8).fill('')
  if (!Array.isArray(value)) return fallback ? DEFAULT_DILUTIONS.slice() : blank
  const rows = Array.from({ length: 8 }, (_, index) => String(value[index] ?? ''))
  if (fallback && rows.every((item) => !String(item).trim())) return DEFAULT_DILUTIONS.slice()
  return rows
}

export function wellHeaders(parsed) {
  const headers = parsed?.headers
  return Array.from({ length: 12 }, (_, index) => String(headers?.[index] || '').trim())
}

export function conclusionRows({ headers, matrix, positive, dilutions }) {
  const marks = wellHeaders({ headers })
  const dils = displayDilutions(dilutions, true)
  const rows = []
  for (let column = 0; column < 12; column += 1) {
    const mark = marks[column]
    const hasValue = Array.isArray(matrix) && matrix.some((row) => {
      const value = Array.isArray(row) ? row[column] : null
      return value != null && value !== ''
    })
    if (!mark && !hasValue) continue
    let result = ''
    let hasPositive = false
    if (Array.isArray(positive)) {
      for (let rowIndex = 0; rowIndex < 8; rowIndex += 1) {
        if (!positive[rowIndex]?.[column]) continue
        hasPositive = true
        const dil = String(dils[rowIndex] || '').trim()
        if (dil) result = dil
      }
    }
    if (!result && hasPositive) result = '阳性'
    rows.push({
      column: String(column + 1),
      mark: mark || '样品',
      result: result || '阴性',
    })
  }
  return rows
}

function csvCell(value) {
  const text = String(value ?? '')
  if (/[",\n]/.test(text)) return `"${text.replace(/"/g, '""')}"`
  return text
}

export function conclusionCsv(rows) {
  const lines = ['列,标记,结论']
  for (const row of rows || []) lines.push([row.column, row.mark, row.result].map(csvCell).join(','))
  return `\uFEFF${lines.join('\n')}\n`
}

function isNumericWell(value) {
  if (typeof value === 'boolean' || value == null || value === '') return false
  if (typeof value === 'number') return Number.isFinite(value)
  if (typeof value === 'string' && value.trim()) return Number.isFinite(Number(value))
  return false
}

export function controlNcThreshold(matrix, detectTarget, mouseStrain) {
  const rowIndex = controlNcRow(detectTarget, mouseStrain)
  const row = Array.isArray(matrix?.[rowIndex]) ? matrix[rowIndex] : null
  if (!row) return null
  const values = []
  for (const column of CONTROL_NC_COLUMNS) {
    if (!isNumericWell(row[column])) continue
    values.push(Number(row[column]))
  }
  if (!values.length) return null
  return values.reduce((sum, value) => sum + value, 0) / values.length * 2
}

export function aboveThreshold(value, threshold) {
  if (!Number.isFinite(threshold) || !isNumericWell(value)) return false
  return Number(value) > threshold
}

export function positiveMask(matrix, threshold) {
  if (!Number.isFinite(threshold) || !Array.isArray(matrix)) return null
  return Array.from({ length: 8 }, (_, rowIndex) => (
    Array.from({ length: 12 }, (_, column) => aboveThreshold(matrix[rowIndex]?.[column], threshold))
  ))
}

const WELL_CODE = /^([A-H])([1-9]|1[0-2])$/

export function wellCode(rowIndex, columnIndex) {
  if (rowIndex < 0 || rowIndex > 7 || columnIndex < 0 || columnIndex > 11) return ''
  return `${PLATE_ROW_LABELS[rowIndex]}${columnIndex + 1}`
}

/** 只留被手改过的孔。键是孔号，值是改完是否阳性。 */
export function readOverrides(value) {
  const out = {}
  if (!value || typeof value !== 'object' || Array.isArray(value)) return out
  for (const [key, flag] of Object.entries(value)) {
    const match = WELL_CODE.exec(String(key).trim().toUpperCase())
    if (!match || typeof flag !== 'boolean') continue
    out[`${match[1]}${Number(match[2])}`] = flag
  }
  return out
}

export function applyWellOverrides(positive, overrides) {
  const map = readOverrides(overrides)
  if (!Array.isArray(positive)) return positive
  if (!Object.keys(map).length) return positive
  return positive.map((row, rowIndex) => {
    const values = Array.isArray(row) ? row : []
    return Array.from({ length: 12 }, (_, column) => {
      const code = wellCode(rowIndex, column)
      return Object.prototype.hasOwnProperty.call(map, code) ? map[code] : Boolean(values[column])
    })
  })
}

/** 没有手改时原样返回规则掩码（可以是 null）。有手改才把没点过的孔按规则补上。 */
export function resolvedMask(ruleMask, overrides) {
  const map = readOverrides(overrides)
  if (!Object.keys(map).length) return Array.isArray(ruleMask) ? ruleMask : null
  const base = Array.isArray(ruleMask)
    ? ruleMask
    : Array.from({ length: 8 }, () => Array(12).fill(false))
  return applyWellOverrides(base, map)
}

/** 矩形跟起始孔同一个方向。改回规则的孔从记录里删掉，不把没动过的孔写成死值。 */
export function mergeWellOverrides(ruleMask, existing, r0, c0, r1, c1, applyPositive) {
  const next = readOverrides(existing)
  const desired = Boolean(applyPositive)
  for (let row = r0; row <= r1; row += 1) {
    for (let column = c0; column <= c1; column += 1) {
      const code = wellCode(row, column)
      if (!code) continue
      const rule = Boolean(ruleMask?.[row]?.[column])
      if (desired === rule) delete next[code]
      else next[code] = desired
    }
  }
  return next
}

export function absorbanceCount(matrix) {
  let count = 0
  if (!Array.isArray(matrix)) return 0
  for (const row of matrix.slice(0, 8)) {
    const values = Array.isArray(row) ? row : []
    for (let column = 0; column < 12; column += 1) {
      if (isNumericWell(values[column])) count += 1
    }
  }
  return count
}

export function positiveCount(positive) {
  let count = 0
  if (!Array.isArray(positive)) return 0
  for (const row of positive.slice(0, 8)) {
    const values = Array.isArray(row) ? row : []
    for (let column = 0; column < 12; column += 1) {
      if (values[column]) count += 1
    }
  }
  return count
}

/** 嵌入检测板右上角填的总孔数。空着、0 或不是正整数都按 96。 */
export const DEFAULT_WELL_TOTAL = 96

export function wellTotal(value) {
  const text = String(value ?? '').trim()
  if (!/^\d+$/.test(text)) return DEFAULT_WELL_TOTAL
  const number = Number(text)
  if (!Number.isSafeInteger(number) || number < 1) return DEFAULT_WELL_TOTAL
  return number
}

/** 要写入库的总孔数。空着、0 或不是正整数存空，页面仍按 96 显示。 */
export function storedWellTotal(value) {
  const text = String(value ?? '').trim()
  if (!/^\d+$/.test(text)) return null
  const number = Number(text)
  if (!Number.isSafeInteger(number) || number < 1 || number > 2147483647) return null
  return number
}

export function summaryRow(plateNo, plate, { control = false, matrix, positive, wells } = {}) {
  const measured = absorbanceCount(matrix)
  const name = String(plate?.original_name || '').trim()
  const file = name || '未导入'
  // 没有吸光度，或没有按阈值算出的阳性掩码，都不能当成全阴。
  if (control || measured <= 0 || !Array.isArray(positive)) {
    return { plate: plateNo, file, positive: '—', rate: '—' }
  }
  const count = positiveCount(positive)
  const total = wellTotal(wells)
  const rate = `${((count / total) * 100).toFixed(1)}%`
  return { plate: plateNo, file, positive: String(count), rate }
}

function summaryFileLabel(file) {
  const name = String(file ?? '').trim()
  if (!name || name === '未导入') return '未导入'
  const label = name.replace(/\.(xlsx|xls|csv)$/i, '').trim()
  return label || '未导入'
}

/** 嵌入 ELISA 结论横表：第一行是文件名，阳性孔和阳性率在下面。对照板列仍由调用方排在前面。 */
export function summarySheetRows(rows) {
  const plate = ['板号']
  const positive = ['阳性孔']
  const rate = ['阳性率']
  for (const row of rows || []) {
    plate.push(summaryFileLabel(row?.file))
    positive.push(row?.positive ?? '—')
    rate.push(row?.rate ?? '—')
  }
  return [plate, positive, rate]
}

const PLATE_ROW_LABELS = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']
const SPECIES_KEYS = ['human', 'cyno', 'mouse', 'dog']
const POSITIVE_MARK = '√'
const NEGATIVE_MARK = '×'

function speciesKey(name) {
  const folded = String(name || '').toLowerCase()
  let best = null
  for (const word of SPECIES_KEYS) {
    const at = folded.indexOf(word)
    if (at < 0) continue
    if (!best || at < best.at) best = { word, at }
  }
  return best?.word || ''
}

/** 检测信息里含 human、cyno、mouse、dog 的名称。每种只留第一次出现的完整名称。 */
export function speciesHeaders(controls) {
  const seen = new Set()
  const headers = []
  for (const item of controls || []) {
    const name = String(item?.name ?? '').trim()
    const key = speciesKey(name)
    if (!key || seen.has(key)) continue
    seen.add(key)
    headers.push(name)
  }
  return headers
}

const FACS_LETTER_KEYS = { h: 'human', f: 'cyno', m: 'mouse', d: 'dog' }

/** h/f/m/d 紧挨靶点名。靶点这段要带大写或数字，避免把 Human、Mouse、dog 拆开。 */
function facsShortSegments(name) {
  const segments = []
  for (const match of String(name ?? '').matchAll(/(?:^|[^A-Za-z0-9])([hHfFmMdD])([A-Za-z0-9]+)/g)) {
    if (!/[A-Z0-9]/.test(match[2])) continue
    segments.push(`${match[1]}${match[2]}`)
  }
  return segments
}

function foldedCellName(name) {
  return String(name ?? '').replace(/[\s\-]/g, '').toUpperCase()
}

/** 去掉空格横线后正好是 CHO-S/CHOS 或 293/HEK293，且后面没有 h/f/m/d+靶点名。HEK293 不当成 h+靶点。 */
export function facsCellHeader(name) {
  const text = String(name ?? '').trim()
  if (!text) return ''
  const folded = foldedCellName(text)
  if (folded === 'CHOS') return 'CHO-S'
  if (folded === '293' || folded === 'HEK293') return '293'
  return ''
}

/** FACS 导出列表头。CHO-S-hTFR1- 取出 hTFR1，不用整段名称。h、f、m、d 各留第一次，f 与 cyno 同一种。单独的 CHO-S、293 另起列；带靶点名的 CHO-S-hTFR1 不另加 CHO-S。阳性对照和各板检测靶标都认。 */
export function facsSpeciesHeaders(controls, plates) {
  const seen = new Set()
  const headers = []
  const names = [
    ...(controls || []).map((item) => item?.name),
    ...(plates || []).map((item) => item?.detect_target),
  ]
  for (const name of names) {
    if (facsCellHeader(name)) continue
    for (const segment of facsShortSegments(name)) {
      const key = FACS_LETTER_KEYS[segment[0].toLowerCase()]
      if (!key || seen.has(key)) continue
      seen.add(key)
      headers.push(segment)
    }
  }
  for (const name of names) {
    const cell = facsCellHeader(name)
    if (!cell || seen.has(cell)) continue
    seen.add(cell)
    headers.push(cell)
  }
  return headers
}

function plateList(value) {
  if (!Array.isArray(value)) return []
  return value.map((item) => String(item ?? '').trim()).filter(Boolean)
}

function bcNumbers(text) {
  return [...String(text || '').matchAll(/BC-(\d+)/gi)].map((item) => item[1])
}

function plateStem(name) {
  let stem = summaryFileLabel(name)
  stem = stem.replace(/^(?:可视化图_|热图_)/, '').trim()
  stem = stem.replace(/_\d{6}$/, '')
  return stem
}

/** 文件名对上 plate_nos。先认 BC-数字，再认同靶点前缀和尾号，对不上就用去掉扩展名的文件名。 */
export function matchPlateLabel(fileName, plateNos) {
  const stem = summaryFileLabel(fileName)
  const plates = plateList(plateNos)
  const fileKeys = new Set(bcNumbers(stem))
  const matched = plates.filter((plate) => bcNumbers(plate).some((key) => fileKeys.has(key)))
  if (matched.length === 1) return matched[0]
  if (matched.length > 1) {
    const contained = matched.filter((plate) => stem.toLowerCase().includes(plate.toLowerCase()))
    return (contained.length === 1 ? contained : matched)[0]
  }
  const contained = plates.filter((plate) => stem.toLowerCase().includes(plate.toLowerCase()))
  if (contained.length === 1) return contained[0]
  if (contained.length > 1) return contained.sort((a, b) => b.length - a.length)[0]
  const parsed = parseSpeciesPlate(fileName)
  const identity = parsed
    ? { prefix: parsed.prefix, tail: parsed.tail }
    : parsePlateIdentity(plateStem(fileName))
  if (identity) {
    const hits = plates.filter((plate) => {
      const id = parsePlateIdentity(plate)
      return id && id.prefix.toLowerCase() === identity.prefix.toLowerCase() && id.tail === identity.tail
    })
    if (hits.length === 1) return hits[0]
    if (hits.length > 1) {
      const plain = hits.filter((plate) => !parseSpeciesPlate(plate))
      if (plain.length === 1) return plain[0]
    }
  }
  return stem || '未导入'
}

export function plateTailNumber(plateNo) {
  const match = String(plateNo ?? '').match(/(\d+)\s*$/)
  return match ? match[1] : String(plateNo ?? '').trim()
}

const SPECIES_BY_LETTER = { H: 'human', F: 'cyno', M: 'mouse', D: 'dog' }

/** 文件名里的种属字母：H 人、F 猴、M 鼠、D 狗。后面可以跟 BC、D、BS 这类板号段。热图名前缀和日期尾巴先去掉。 */
export function parseSpeciesPlate(name) {
  const stem = plateStem(name)
  const match = /^(.*)-([HFMD])-(.+)$/i.exec(stem)
  if (!match) return null
  const rest = match[3]
  const tailMatch = rest.match(/(\d+)\s*$/)
  if (!tailMatch) return null
  if (!/^(?:(?:BC|D|BS)-)?\d+$/i.test(rest)) return null
  const letter = match[2].toUpperCase()
  return {
    prefix: match[1],
    letter,
    species: SPECIES_BY_LETTER[letter],
    tail: tailMatch[1],
    stem,
  }
}

/** 板号拆成靶点前缀和尾数。BC、D、BS 和种属字母都不算前缀。 */
export function parsePlateIdentity(label) {
  const text = plateStem(label)
  const match = /^(.*)-(\d+)\s*$/.exec(text)
  if (!match) return null
  let prefix = match[1].replace(/-(?:BC|D|BS)$/i, '')
  prefix = prefix.replace(/-[HFMD]$/i, '')
  if (!prefix) return null
  return { prefix, tail: match[2] }
}

export function stripSpeciesLetter(name) {
  const parsed = parseSpeciesPlate(name)
  if (!parsed) return summaryFileLabel(name)
  return parsed.stem.replace(new RegExp(`-${parsed.letter}-`, 'i'), '-')
}

/** 同号 H/F 合成后对 plate_nos。对上唯一板号就用它，对不上用去掉种属字母后的名字。 */
export function matchMergedPlateLabel(prefix, tail, plateNos, stems) {
  const plates = plateList(plateNos)
  const hits = plates.filter((plate) => {
    const id = parsePlateIdentity(plate)
    return id && id.prefix.toLowerCase() === String(prefix || '').toLowerCase() && id.tail === String(tail)
  })
  if (hits.length === 1) return hits[0]
  if (hits.length > 1) {
    const plain = hits.filter((plate) => !parseSpeciesPlate(plate))
    if (plain.length === 1) return plain[0]
  }
  const names = (stems || []).map((item) => String(item ?? '').trim()).filter(Boolean)
  for (const stem of names) {
    const stripped = stripSpeciesLetter(stem)
    if (stripped) return stripped
  }
  return names[0] || '未导入'
}

export function uploadDayKey(value) {
  const match = String(value ?? '').trim().match(/^(\d{4})-(\d{2})-(\d{2})/)
  return match ? `${match[1]}${match[2]}${match[3]}` : ''
}

function earliestDay(values) {
  const days = (values || []).map(uploadDayKey).filter(Boolean).sort()
  return days[0] || ''
}

function safeFilePart(value) {
  const text = String(value ?? '').trim().replace(/[\\/:*?"<>|]/g, '_')
  return text || '靶点'
}

export function detectionExportFilename(day, target, tails) {
  const joined = (Array.isArray(tails) && tails.length ? tails : ['']).join('-')
  return `【${day || ''}】${safeFilePart(target)}_(${joined})_PCR检测.xlsx`
}

function excelSheetName(name, used) {
  const cleaned = String(name || '板').replace(/[:\\/?*[\]]/g, ' ').trim() || '板'
  const base = cleaned.length > 31 ? cleaned.slice(0, 31) : cleaned
  let candidate = base
  let serial = 2
  while (used.has(candidate)) {
    const suffix = `~${serial}`
    candidate = `${base.slice(0, Math.max(1, 31 - suffix.length))}${suffix}`
    serial += 1
  }
  used.add(candidate)
  return candidate
}

function plateRank(label, plates) {
  const index = plates.indexOf(label)
  return index === -1 ? plates.length : index
}

/** 热图自动阳性：大于 15 才算，等于不算。已经判好的掩码优先，没有掩码才按这个阈值重算。 */
export const FACS_POSITIVE_THRESHOLD = 15

function plateRuleMask(plate, fallbackThreshold, ruleMask) {
  if (ruleMask !== undefined) return Array.isArray(ruleMask) ? ruleMask : null
  if (plate && Object.prototype.hasOwnProperty.call(plate, 'positive')) {
    return Array.isArray(plate.positive) ? plate.positive : null
  }
  const threshold = plate && Object.prototype.hasOwnProperty.call(plate, 'threshold') ? plate.threshold : fallbackThreshold
  return positiveMask(plate?.matrix, threshold)
}

function plateSide(plate, fallbackThreshold) {
  if (!plate) return null
  return {
    matrix: plate.matrix,
    positive: resolvedMask(plateRuleMask(plate, fallbackThreshold), plate.positive_overrides),
  }
}

function wellMark(side, rowIndex, column) {
  if (!side || !isNumericWell(side.matrix?.[rowIndex]?.[column])) return ''
  return side.positive?.[rowIndex]?.[column] ? POSITIVE_MARK : NEGATIVE_MARK
}

/** 一块检测板里有数的孔。板号直接拼孔号。ELISA 跟标红，FACS 跟该板当前对勾。手改盖住单孔。传入阳性掩码就用那份，不再按阈值重判。传入 columnSources 时各列跟各自那块板，缺板或缺数的格子空着。 */
export function detectionWellRows(plateNo, matrix, threshold, headers, overrides, ruleMask, columnSources) {
  const names = Array.isArray(headers) ? headers : []
  const rows = [['编号', ...names]]
  if (Array.isArray(columnSources)) {
    const sides = columnSources.map((source) => plateSide(source, threshold))
    for (let rowIndex = 0; rowIndex < 8; rowIndex += 1) {
      for (let column = 0; column < 12; column += 1) {
        if (!sides.some((side) => side && isNumericWell(side.matrix?.[rowIndex]?.[column]))) continue
        rows.push([
          `${plateNo}${PLATE_ROW_LABELS[rowIndex]}${column + 1}`,
          ...names.map((_, index) => wellMark(sides[index], rowIndex, column)),
        ])
      }
    }
    return rows
  }
  const rule = Array.isArray(ruleMask)
    ? ruleMask
    : ruleMask === undefined
      ? positiveMask(matrix, threshold)
      : null
  const positive = resolvedMask(rule, overrides)
  for (let rowIndex = 0; rowIndex < 8; rowIndex += 1) {
    for (let column = 0; column < 12; column += 1) {
      if (!isNumericWell(matrix?.[rowIndex]?.[column])) continue
      const mark = positive?.[rowIndex]?.[column] ? POSITIVE_MARK : NEGATIVE_MARK
      rows.push([`${plateNo}${PLATE_ROW_LABELS[rowIndex]}${column + 1}`, ...names.map(() => mark)])
    }
  }
  return rows
}

function plateTailOf(plate, plateNos) {
  const parsed = parseSpeciesPlate(plate?.original_name)
  if (parsed) return parsed.tail
  const label = matchPlateLabel(plate?.original_name, plateNos)
  const identity = parsePlateIdentity(label) || parsePlateIdentity(plateStem(plate?.original_name))
  return identity ? identity.tail : plateTailNumber(label)
}

function plateIsCellLine(plate, want) {
  const folded = foldedCellName(plate?.detect_target)
  if (want === 'CHOS') return folded === 'CHOS'
  if (want === '293') return folded === '293' || folded === 'HEK293'
  return false
}

/** CHO-S、293 列跟检测靶标对得上的那块板。同尾号优先；对不上就空着，不抄靶点板。 */
function cellLinePlate(header, group, plates, plateNos) {
  const want = header === 'CHO-S' ? 'CHOS' : header === '293' ? '293' : ''
  if (!want) return null
  const pool = []
  const seen = new Set()
  for (const plate of [...(group.plates || []), ...(plates || [])]) {
    if (!plate || seen.has(plate) || !plateIsCellLine(plate, want)) continue
    seen.add(plate)
    pool.push(plate)
  }
  if (!pool.length) return null
  const tail = String(group.parsed?.tail || plateTailNumber(group.label) || '')
  const sameTail = pool.filter((plate) => plateTailOf(plate, plateNos) === tail)
  if (sameTail.length) return sameTail[0]
  return pool.length === 1 ? pool[0] : null
}

function columnSourcesFor(headers, group, facs, plates, plateNos) {
  if (!(headers || []).length) return group.plates || []
  if (!group.parsed) return (headers || []).map(() => group.plates[0])
  return (headers || []).map((name) => {
    if (facs) {
      const letter = String(name || '')[0]?.toLowerCase()
      const species = FACS_LETTER_KEYS[letter]
      if (species) return group.bySpecies[species] || null
      return cellLinePlate(name, group, plates, plateNos)
    }
    return group.bySpecies[speciesKey(name)] || null
  })
}

function groupSpeciesPlates(plates, plateNos, facs) {
  const listed = plates || []
  const sheetPlates = facs ? listed.filter((plate) => !facsCellHeader(plate?.detect_target)) : listed
  const source = sheetPlates.length ? sheetPlates : listed
  const groups = []
  const indexByKey = new Map()
  for (const [index, plate] of source.entries()) {
    const parsed = parseSpeciesPlate(plate?.original_name)
    const key = parsed ? `${parsed.prefix.toLowerCase()}::${parsed.tail}` : `solo:${index}`
    let group = indexByKey.get(key)
    if (!group) {
      group = { key, index, parsed, plates: [], bySpecies: {} }
      indexByKey.set(key, group)
      groups.push(group)
    }
    group.plates.push(plate)
    if (parsed && !group.bySpecies[parsed.species]) group.bySpecies[parsed.species] = plate
  }
  const known = plateList(plateNos)
  for (const group of groups) {
    if (group.parsed) {
      group.label = matchMergedPlateLabel(
        group.parsed.prefix,
        group.parsed.tail,
        known,
        group.plates.map((plate) => plate?.original_name),
      )
    } else {
      group.label = matchPlateLabel(group.plates[0]?.original_name, known)
    }
  }
  groups.sort((a, b) => plateRank(a.label, known) - plateRank(b.label, known) || a.index - b.index)
  return groups
}

/** 多块检测板合成一个文件。工作表按 plate_nos 的顺序，表名是完整板号。ELISA 用种属全称并跟标红，FACS 用短名并跟该板对勾；同号 H/F/M/D 合成一张，各种属列跟对应板。 */
export function detectionResultBook({ plates, plateNos, controls, threshold, target, facs } = {}) {
  const headers = facs ? facsSpeciesHeaders(controls, plates) : speciesHeaders(controls)
  const used = new Set()
  const groups = groupSpeciesPlates(plates, plateNos, facs)
  const sheets = groups.map((group) => ({
    name: excelSheetName(group.label, used),
    rows: detectionWellRows(
      group.label,
      null,
      threshold,
      headers,
      null,
      undefined,
      columnSourcesFor(headers, group, facs, plates, plateNos),
    ),
  }))
  return {
    filename: detectionExportFilename(
      earliestDay(groups.flatMap((group) => group.plates.map((plate) => plate?.created_at))),
      target,
      groups.map((group) => plateTailNumber(group.label)),
    ),
    sheets,
  }
}

/** 可视化图和热图配对：先去掉开头的「可视化图_」或「热图_」，再去掉扩展名。没有前缀的对照板图同样能对上。 */
export function platePairKey(name) {
  const stripped = String(name || '').trim().replace(/^(?:可视化图_|热图_)/, '')
  const dot = stripped.lastIndexOf('.')
  return (dot > 0 ? stripped.slice(0, dot) : stripped).trim()
}

function plateInk(red, green, blue, alpha) {
  if (alpha < 180) return false
  const max = Math.max(red, green, blue)
  const min = Math.min(red, green, blue)
  return max < 165 && max - min < 32
}

function plateColor(red, green, blue, alpha) {
  if (alpha < 180) return false
  const max = Math.max(red, green, blue)
  const min = Math.min(red, green, blue)
  return max > 70 && max - min > 28
}

function inkLineCenters(scores, minScore) {
  const centers = []
  let start = -1
  let peak = -1
  let peakScore = 0
  for (let index = 0; index <= scores.length; index += 1) {
    const hit = index < scores.length && scores[index] >= minScore
    if (hit) {
      if (start < 0) {
        start = index
        peak = index
        peakScore = scores[index]
      } else if (scores[index] > peakScore) {
        peak = index
        peakScore = scores[index]
      }
    } else if (start >= 0) {
      centers.push(peak)
      start = -1
      peakScore = 0
    }
  }
  const merged = []
  for (const center of centers) {
    if (!merged.length || center - merged[merged.length - 1] > 3) merged.push(center)
    else merged[merged.length - 1] = (merged[merged.length - 1] + center) / 2
  }
  return merged
}

function gapScore(lines) {
  if (!lines || lines.length < 2) return Infinity
  let total = 0
  for (let index = 1; index < lines.length; index += 1) total += lines[index] - lines[index - 1]
  const average = total / (lines.length - 1)
  if (average < 10) return Infinity
  let deviation = 0
  for (let index = 1; index < lines.length; index += 1) {
    deviation += Math.abs(lines[index] - lines[index - 1] - average)
  }
  return (deviation / (lines.length - 1)) / average
}

// 井框是两条挨得很近的黑线。孔距取偏大的那档间隔，远小于孔距的缝合成一条。
function mergeCloseCenters(centers) {
  if (!centers || centers.length < 4) return centers ? centers.slice() : []
  const gaps = []
  for (let index = 1; index < centers.length; index += 1) gaps.push(centers[index] - centers[index - 1])
  const sorted = gaps.slice().sort((left, right) => left - right)
  const pitch = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.75))]
  const limit = Math.min(pitch * 0.22, 16)
  if (!(limit > 1)) return centers.slice()
  const merged = [centers[0]]
  for (let index = 1; index < centers.length; index += 1) {
    const previous = merged[merged.length - 1]
    if (centers[index] - previous <= limit) merged[merged.length - 1] = (previous + centers[index]) / 2
    else merged.push(centers[index])
  }
  return merged
}

// 列号行在孔区上面，比一孔矮。取井顶线紧挨着的上一道横线，缝太大或太小就不当列号行。
function columnHeaderTop(centers, wellTop, pitch) {
  if (!(pitch > 0) || !Number.isFinite(wellTop)) return null
  const merged = mergeCloseCenters(centers)
  let above = null
  const slack = Math.max(2, pitch * 0.12)
  for (const line of merged) {
    if (line >= wellTop - slack) break
    above = line
  }
  if (above == null) return null
  const gap = wellTop - above
  if (gap < pitch * 0.18 || gap > pitch * 1.15) return null
  return above
}

function chooseWellLines(centers, cellCount, isLabelBand) {
  const marks = mergeCloseCenters(centers)
  const need = cellCount + 1
  let best = null
  for (let index = 0; index + need <= marks.length; index += 1) {
    const lines = marks.slice(index, index + need)
    const score = gapScore(lines)
    if (score > 0.12 || isLabelBand(lines[0], lines[1])) continue
    if (!best || score < best.score) best = { lines, score, index }
  }
  if (best) return best.lines
  for (let index = 0; index + need <= marks.length; index += 1) {
    const lines = marks.slice(index, index + need)
    const score = gapScore(lines)
    if (score > 0.12 || !isLabelBand(lines[0], lines[1])) continue
    const pitch = (lines[lines.length - 1] - lines[0]) / cellCount
    const next = marks[index + need]
    if (next == null || pitch < 10 || Math.abs(next - lines[lines.length - 1] - pitch) / pitch > 0.2) continue
    const shifted = [...lines.slice(1), next]
    if (gapScore(shifted) > 0.12 || isLabelBand(shifted[0], shifted[1])) continue
    return shifted
  }
  return null
}

// 贯通整格的横线和竖线是网格，不是字。剩下的墨水要聚成一团才算笔画。
function bandInk(read, x0, y0, x1, y1) {
  const left = Math.floor(x0)
  const top = Math.floor(y0)
  const right = Math.ceil(x1)
  const bottom = Math.ceil(y1)
  const spanX = right - left
  const spanY = bottom - top
  if (spanX < 2 || spanY < 2) return { colored: 0, dark: 0 }
  const rowInk = Array(spanY).fill(0)
  const colInk = Array(spanX).fill(0)
  let colored = 0
  for (let y = top; y < bottom; y += 1) {
    for (let x = left; x < right; x += 1) {
      const pixel = read(x, y)
      if (pixel === 'color') colored += 1
      else if (pixel === 'ink') {
        rowInk[y - top] += 1
        colInk[x - left] += 1
      }
    }
  }
  const rowCut = spanX * 0.45
  const colCut = spanY * 0.45
  let dark = 0
  let minX = spanX
  let maxX = -1
  let minY = spanY
  let maxY = -1
  for (let y = 0; y < spanY; y += 1) {
    if (rowInk[y] >= rowCut) continue
    for (let x = 0; x < spanX; x += 1) {
      if (colInk[x] >= colCut) continue
      if (read(left + x, top + y) !== 'ink') continue
      dark += 1
      if (x < minX) minX = x
      if (x > maxX) maxX = x
      if (y < minY) minY = y
      if (y > maxY) maxY = y
    }
  }
  if (!dark) return { colored, dark: 0 }
  const boxW = maxX - minX + 1
  const boxH = maxY - minY + 1
  const clustered = boxW >= 2 && boxH >= 2 && boxW <= spanX * 0.7 && boxH <= spanY * 0.7 && dark >= boxW * boxH * 0.2
  return { colored, dark: clustered ? dark : 0 }
}

function bandIsLabel(read, x0, y0, x1, y1, parts, splitRows) {
  const spanX = x1 - x0
  const spanY = y1 - y0
  if (spanX < 8 || spanY < 8) return false
  const padX = Math.max(1, Math.floor(spanX * 0.01))
  const padY = Math.max(1, Math.floor(spanY * 0.08))
  const ix0 = x0 + padX
  const ix1 = x1 - padX
  const iy0 = y0 + padY
  const iy1 = y1 - padY
  if (ix1 <= ix0 || iy1 <= iy0) return false
  let glyphs = 0
  let plots = 0
  for (let part = 0; part < parts; part += 1) {
    const px0 = splitRows ? ix0 : ix0 + Math.floor(((ix1 - ix0) * part) / parts)
    const px1 = splitRows ? ix1 : ix0 + Math.floor(((ix1 - ix0) * (part + 1)) / parts)
    const py0 = splitRows ? iy0 + Math.floor(((iy1 - iy0) * part) / parts) : iy0
    const py1 = splitRows ? iy0 + Math.floor(((iy1 - iy0) * (part + 1)) / parts) : iy1
    const ink = bandInk(read, px0, py0, px1, py1)
    if (ink.colored >= 4) plots += 1
    else if (ink.dark >= 6) glyphs += 1
  }
  return plots === 0 && glyphs >= Math.max(3, Math.ceil(parts * 0.3))
}

/**
 * 国产流式图的孔格。黑线格子是 8×12，列号在上面、行号在左边。
 * 双边框合成一条。贯通整格的网格线不算字，成团的字才是标签；有彩色点的孔不是标签。
 * 空孔不把正确窗口丢掉。量到标签那一行或那一列就丢掉，不把勾盖到列号和行号上。量不准返回 null。
 */
export function plateGridBox(width, height, data, debug) {
  const fail = (reason) => {
    if (debug) debug.reason = reason
    return null
  }
  if (width < 80 || height < 60 || !data || data.length < width * height * 4) return fail('size')
  const read = (x, y) => {
    if (x < 0 || y < 0 || x >= width || y >= height) return ''
    const offset = (y * width + x) * 4
    const red = data[offset]
    const green = data[offset + 1]
    const blue = data[offset + 2]
    const alpha = data[offset + 3]
    if (plateColor(red, green, blue, alpha)) return 'color'
    if (plateInk(red, green, blue, alpha)) return 'ink'
    return ''
  }
  const x0 = Math.floor(width * 0.2)
  const x1 = Math.floor(width * 0.96)
  const y0 = Math.floor(height * 0.14)
  const y1 = Math.floor(height * 0.92)
  const rowSpan = Math.max(1, x1 - x0)
  const colSpan = Math.max(1, y1 - y0)
  const rowScore = Array(height).fill(0)
  const colScore = Array(width).fill(0)
  for (let y = 0; y < height; y += 1) {
    let count = 0
    for (let x = x0; x < x1; x += 1) if (read(x, y) === 'ink') count += 1
    rowScore[y] = count
  }
  for (let x = 0; x < width; x += 1) {
    let count = 0
    for (let y = y0; y < y1; y += 1) if (read(x, y) === 'ink') count += 1
    colScore[x] = count
  }
  const horizontalCenters = inkLineCenters(rowScore, rowSpan * 0.5)
  const verticalCenters = inkLineCenters(colScore, colSpan * 0.5)
  if (horizontalCenters.length < 9 || verticalCenters.length < 13) {
    return fail(`lines:h${horizontalCenters.length}v${verticalCenters.length}`)
  }
  const spanX0 = verticalCenters[0]
  const spanX1 = verticalCenters[verticalCenters.length - 1]
  const spanY0 = horizontalCenters[0]
  const spanY1 = horizontalCenters[horizontalCenters.length - 1]
  const horizontal = chooseWellLines(horizontalCenters, 8, (start, end) => (
    bandIsLabel(read, spanX0, start, spanX1, end, 12, false)
  ))
  const vertical = chooseWellLines(verticalCenters, 12, (start, end) => (
    bandIsLabel(read, start, spanY0, end, spanY1, 8, true)
  ))
  if (!horizontal || !vertical) return fail(`span:h${horizontal ? 1 : 0}v${vertical ? 1 : 0}`)
  const cellWidth = (vertical[vertical.length - 1] - vertical[0]) / 12
  const cellHeight = (horizontal[horizontal.length - 1] - horizontal[0]) / 8
  const aspect = cellHeight ? cellWidth / cellHeight : 0
  if (aspect < 0.7 || aspect > 1.45) return fail(`aspect:${aspect.toFixed(2)}`)
  const headerTopPx = columnHeaderTop(horizontalCenters, horizontal[0], cellHeight)
  const box = {
    top: (horizontal[0] / height) * 100,
    left: (vertical[0] / width) * 100,
    width: ((vertical[vertical.length - 1] - vertical[0]) / width) * 100,
    height: ((horizontal[horizontal.length - 1] - horizontal[0]) / height) * 100,
    headerTop: headerTopPx == null ? null : (headerTopPx / height) * 100,
  }
  const right = 100 - box.left - box.width
  const bottom = 100 - box.top - box.height
  if (box.top < 1 || box.top > 20 || box.left < 0.5 || box.left > 16) {
    return fail(`edge:${box.top.toFixed(1)},${box.left.toFixed(1)}`)
  }
  if (box.width < 75 || box.width > 98 || box.height < 68 || box.height > 96) {
    return fail(`size:${box.width.toFixed(1)}x${box.height.toFixed(1)}`)
  }
  if (right < 0 || right > 12 || bottom < 0 || bottom > 16) {
    return fail(`margin:r${right.toFixed(1)}b${bottom.toFixed(1)}`)
  }
  if (debug) debug.reason = 'ok'
  return box
}

function roundPercent(value) {
  return Math.round(value * 100) / 100
}

/** 对照标记盖在图内、列号行上方，左右跟 8×12 孔对齐。没有列号行就按孔顶上沿估算，不另占一行。 */
export function controlMarkStyle(box) {
  if (!box || !Number.isFinite(box.left) || !Number.isFinite(box.width) || box.width <= 0) return null
  const cell = Number.isFinite(box.height) && box.height > 0 ? box.height / 8 : 0
  let line = null
  if (Number.isFinite(box.headerTop) && box.headerTop > 0 && (!Number.isFinite(box.top) || box.headerTop < box.top - 0.2)) {
    line = box.headerTop
  } else if (Number.isFinite(box.top) && box.top > 0) {
    line = box.top * 0.58
  }
  if (!(line > 0)) return null
  const bottom = Math.max(0, line - 0.25)
  const preferred = cell > 0 ? cell * 0.5 : bottom
  const height = Math.min(bottom, preferred)
  if (!(height >= 0.6)) return null
  return {
    top: `${roundPercent(Math.max(0, bottom - height))}%`,
    left: `${box.left}%`,
    width: `${box.width}%`,
    height: `${roundPercent(height)}%`,
  }
}
