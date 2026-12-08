/** 检测方法种属。肿瘤只在 FACS；ELISA 段里的这两个字不当成选项。 */
export const METHOD_LIST = ['FACS', 'ELISA']
export const ELISA_SPECIES = ['人', '猴', '鼠', '狗', '猫', 'CHOS', '293']
export const FACS_SPECIES = [...ELISA_SPECIES, '肿瘤']
export const DEFAULT_SPECIES = ['人', '猴']

export function speciesListFor(method) {
  return method === 'FACS' ? FACS_SPECIES : ELISA_SPECIES
}

export function emptyItems() {
  return {
    FACS: { on: false, species: [...DEFAULT_SPECIES], plate: '' },
    ELISA: { on: false, species: [...DEFAULT_SPECIES], plate: '' },
  }
}

function speciesFromSuffix(method, suffix) {
  const list = speciesListFor(method)
  const text = String(suffix || '')
  const chosen = []
  const byLength = [...list].sort((a, b) => b.length - a.length)
  let index = 0
  while (index < text.length) {
    const matched = byLength.find((name) => text.slice(index).startsWith(name))
    if (!matched) {
      index += 1
      continue
    }
    chosen.push(matched)
    index += matched.length
  }
  return list.filter((name) => chosen.includes(name))
}

export function parseAssayMethodText(display) {
  const result = {}
  for (const part of String(display || '').split(' + ')) {
    const token = part.trim()
    if (!token) continue
    const upper = token.toUpperCase()
    for (const method of METHOD_LIST) {
      if (upper.startsWith(method)) {
        result[method] = speciesFromSuffix(method, token.slice(method.length))
        break
      }
    }
  }
  return result
}

export function formatAssayMethodText(items) {
  return METHOD_LIST
    .filter((method) => items[method].on)
    .map((method) => {
      const species = speciesListFor(method).filter((name) => items[method].species.includes(name))
      return `${method}${species.join('')}`
    })
    .join(' + ')
}

function parsePlate(value) {
  const trimmed = String(value || '').trim()
  if (!trimmed) return null
  const n = Number(trimmed)
  return Number.isNaN(n) ? null : n
}

export function fromModel(assayMethod, facsPlateCount, elisaPlateCount) {
  const speciesByMethod = parseAssayMethodText(assayMethod)
  const plates = { FACS: facsPlateCount, ELISA: elisaPlateCount }
  const items = emptyItems()
  for (const method of METHOD_LIST) {
    const selected = method in speciesByMethod || plates[method] != null
    if (!selected) continue
    items[method] = {
      on: true,
      species: [...(speciesByMethod[method] ?? [])],
      plate: plates[method] != null ? String(plates[method]) : '',
    }
  }
  return items
}

export function toModel(items) {
  const active = METHOD_LIST.filter((method) => items[method].on)
  if (!active.length) {
    return { assayMethod: '', facsPlateCount: null, elisaPlateCount: null }
  }
  return {
    assayMethod: formatAssayMethodText(items),
    facsPlateCount: items.FACS.on ? parsePlate(items.FACS.plate) : null,
    elisaPlateCount: items.ELISA.on ? parsePlate(items.ELISA.plate) : null,
  }
}
