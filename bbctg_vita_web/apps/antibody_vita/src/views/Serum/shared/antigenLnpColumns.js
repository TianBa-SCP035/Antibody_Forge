export function antigenRowIsLnp(row) {
  return row?.antigen_type === 'LNP'
}

export function schemeHasLnpAntigen(antigens) {
  return (antigens || []).some((row) => antigenRowIsLnp(row))
}
