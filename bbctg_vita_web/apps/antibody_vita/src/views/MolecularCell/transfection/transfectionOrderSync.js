/** 空串、null、只有空白、空数组都不算手填，导入回写时采用服务端值。 */
export function isBlankOrderDraft(value) {
  if (value == null) return true
  if (typeof value === 'string') return value.trim() === ''
  if (Array.isArray(value)) return value.length === 0
  return false
}

/** 抽屉控件键对应的数据列。靶点选择器的键是 target，名称和编号分开判断。 */
const DRAWER_DATA_KEYS = {
  target: ['target_name', 'target_codes'],
}

function draftDataKeys(fieldKey) {
  return DRAWER_DATA_KEYS[fieldKey] || [fieldKey]
}

/**
 * 蛋白导入或整批删除返回整份工单后，写回列表行、开着的抽屉和基线。
 * 相对旧基线，空草稿采用服务端值，免得关抽屉时把空字符串再存回去；
 * 手填且和旧基线不同的非空值留在抽屉里，基线仍记服务端值，之后的保存会提交手填。
 * 靶点选择器的控件键是 target，名称在 target_name、编号在 target_codes，分开看：
 * 只手填了名称时，编号仍采用服务端刚补上的，不会把空编号留在抽屉里再被补存写回去。
 * 返回工单里没有的键保留旧基线，避免整份替换丢掉没带回的列。
 */
export function applyProteinOrderChange(host, order) {
  if (!order?.id) return
  host.patchExistingListRow(order)
  if (host.editingId === order.id && host.editingRow) {
    const baseline = host.rowBaselines.get(order.id)
    const keep = new Set()
    for (const field of host.drawerFieldDefs || []) {
      if (typeof host.canEditField === 'function' && !host.canEditField(host.editingRow, field.key)) continue
      for (const key of draftDataKeys(field.key)) {
        if (!baseline || isBlankOrderDraft(host.editingRow[key])) continue
        if (host.drawerComparable(key, host.editingRow) !== host.drawerComparable(key, baseline)) keep.add(key)
      }
    }
    Object.keys(order).forEach((key) => {
      if (key === 'id' || keep.has(key)) return
      host.editingRow[key] = order[key] == null ? order[key] : JSON.parse(JSON.stringify(order[key]))
    })
    host.onDrawerRowSynced?.(host.editingRow)
  }
  const previous = host.rowBaselines.get(order.id) || {}
  host.updateRowBaseline({ ...previous, ...order })
}

/**
 * 靶点名称不在抽屉字段键里（控件键是 target，基线里没有这一键），
 * 补存扫不到手填名称。名称和基线不同时，把 target_codes 算进脏字段，
 * 补存会按这一对把名称和编号一起提交。两边都是空的不算脏。
 */
export function dirtyFieldsKeepingTargetName(host, row, dirty) {
  const current = row || host.editingRow
  const baseline = current?.id != null ? host.rowBaselines.get(current.id) : null
  if (!baseline || !current) return dirty
  const bothBlank = isBlankOrderDraft(current.target_name) && isBlankOrderDraft(baseline.target_name)
  const differs = host.drawerComparable('target_name', current) !== host.drawerComparable('target_name', baseline)
  if (!differs || bothBlank || dirty.includes('target_codes') || dirty.includes('target_name')) return dirty
  return [...dirty, 'target_codes']
}
