import { requestClient, skipGlobalErrorHandler } from '#/api/request'

// 普通列表和表头候选共用查询条件，候选的分页及本列条件由工作台与服务端去掉。
export function orderListHeaders(path, columns, defaults = {}, keywordFields) {
  const emptyQuery = (limit = 20) => ({
    page: 1, limit, keyword: '', sort_field: '', sort_dir: '', ...defaults,
  })
  return {
    data() {
      return { headerMenuColumns: columns, listQuery: emptyQuery() }
    },
    methods: {
      buildQuery() {
        return this.buildHeaderQuery()
      },
      listPayload() {
        return this.buildQuery()
      },
      fetchHeaderValues(query) {
        return requestClient.post(`/molecular-cell/${path}/column_values`, query, skipGlobalErrorHandler)
      },
      async refreshAfterSave(...fields) {
        const { keyword, sort_field } = this.listQuery
        const affectsQuery = fields.some((key) => this.headerFilterState(key) || sort_field === key)
        const affectsStats = fields.includes('status') && 'status' in defaults
        const affectsKeyword = keyword?.trim() && (!keywordFields || fields.some((key) => keywordFields.includes(key)))
        if (!affectsQuery && !affectsStats && !affectsKeyword) return

        // 保留页码和排序，让服务端重算总数、末页和状态卡。不要覆盖等待期间新输入的内容。
        const before = this.list
        const baselines = this.baselines
        // 这是保存队列内的重查，不能反过来等待本次保存结束。
        const refreshed = await this.getList({ flushEditor: false })
        if (!refreshed || !baselines) return
        const previous = new Map(before.map((row) => [row.id, row]))
        for (const row of this.list) {
          const draft = previous.get(row.id)
          if (!draft) continue
          for (const [key, value] of Object.entries(baselines[row.id] || {})) {
            if (this.shown(draft[key]) !== this.shown(value)) row[key] = draft[key]
          }
        }
      },
      reset() {
        this.closeHeaderMenu()
        this.clearHeaderFilters()
        this.listQuery = emptyQuery(this.listQuery.limit)
        return this.getList()
      },
    },
  }
}
