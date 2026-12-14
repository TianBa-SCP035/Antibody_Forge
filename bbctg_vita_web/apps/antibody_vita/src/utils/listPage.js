import { notifyApiError } from '#/api/errors'
import { createLatestRequest } from './latestRequest'
import { loadListFilters, saveListFilters } from './listFilterStorage'
import { shouldRefreshTabData } from './staleTabRefresh'

// 简单列表和非分页区块都用同一个请求序号；失效请求也不能报错或关掉新请求的加载动画。
export const listRequestMixin = {
  created() {
    this.listRequest = createLatestRequest()
    this.listDisposed = false
  },
  beforeUnmount() {
    this.listDisposed = true
    this.listRequest.cancel()
  },
  methods: {
    beginListRequest() {
      return this.listRequest.begin()
    },
    async loadLatestList(fetch, apply, message, { silent = false } = {}) {
      if (this.listDisposed) return false
      const isLatest = this.beginListRequest()
      if (!silent) this.loading = true
      try {
        const data = await fetch(isLatest)
        if (!isLatest()) return false
        apply(data)
        return true
      } catch (error) {
        if (isLatest()) notifyApiError(error, { messages: { default: message } })
        return false
      } finally {
        if (isLatest()) this.loading = false
      }
    },
  },
}

/**
 * 选项式列表页骨架：筛选暂存、只认最后一次列表请求、切回时判断数据是否过期、查询与翻页。
 *
 * 页面提供 listQuery（page、limit、sort_field、sort_dir 和各筛选项）与 getList()：
 * - 普通分页用 loadListPage；有额外保存步骤的页面可自行调用 beginListRequest、markListFetched。
 * - 要记住筛选就在组件选项里写 listFilterKey。listQuery（含排序、页码）和表头筛选自动存取，
 *   别的筛选（日期区间等）由 listFilterExtras() 返回、restoreListFilterExtras(state) 读回。
 *   离开页面时写入；刷新浏览器前再写一次，刷新后仍停在原来的筛选和页码。退出登录会清掉。
 * - 进页和切回时怎么拉数据各页不同，这里不自动拉；activated 里用 isListDataStale() 判断。
 */
export const listPageMixin = {
  mixins: [listRequestMixin],
  data() {
    return {
      tabDataFetchedAt: 0,
    }
  },
  created() {
    if (!this.$options.listFilterKey) return
    this.restoreListFilters()
    window.addEventListener('pagehide', this.persistListFilters)
  },
  deactivated() {
    this.persistListFilters()
  },
  beforeUnmount() {
    if (!this.$options.listFilterKey) return
    window.removeEventListener('pagehide', this.persistListFilters)
    this.persistListFilters()
  },
  methods: {
    // 普通分页只需传入列表接口。双视图编辑页仍由 workbenchCrudMixin 先补存。
    loadListPage(fetchPage, message, options) {
      const query = this.listPayload()
      return this.loadLatestList(
        async (isLatest) => {
          const data = await fetchPage(query)
          // 恢复筛选或删掉末页最后一项时，旧页码可能已越界。最多补查一次。
          const last = Math.max(1, Math.ceil(data?.total / query.limit))
          if (isLatest() && query.page > last && !data?.items?.length) {
            const pageData = data?.total ? await fetchPage({ ...query, page: last }) : data
            return { data: pageData, page: last }
          }
          return { data, page: query.page }
        },
        ({ data, page }) => {
          this.listQuery.page = page
          this.list = data?.items || []
          this.total = data?.total || 0
          this.onPageLoaded?.(data)
          this.markListFetched()
        },
        message,
        options,
      )
    },
    listPayload() {
      return { ...this.listQuery }
    },
    markListFetched() {
      this.tabDataFetchedAt = Date.now()
    },
    isListDataStale() {
      return shouldRefreshTabData(this.tabDataFetchedAt)
    },
    handleFilter() {
      this.listQuery.page = 1
      this.getList()
    },
    handleCurrentChange(page) {
      this.listQuery.page = page
      this.getList()
    },
    handleSizeChange(limit) {
      this.listQuery.limit = limit
      this.listQuery.page = 1
      this.getList()
    },
    listFilterExtras() {
      return {}
    },
    restoreListFilterExtras() {},
    persistListFilters() {
      const key = this.$options.listFilterKey
      if (!key) return
      const state = {
        ...this.listFilterExtras(),
        listQuery: { ...this.listQuery },
        headerFilters: this.headerFilters,
      }
      try {
        saveListFilters(key, state)
      } catch {
        // 浏览器禁用存储或空间不足时仍允许刷新、切页和关闭。
      }
    },
    restoreListFilters() {
      const key = this.$options.listFilterKey
      const state = key ? loadListFilters(key) : null
      if (!state) return
      if (state.listQuery && typeof state.listQuery === 'object') Object.assign(this.listQuery, state.listQuery)
      this.restoreHeaderFilters?.(state.headerFilters)
      this.restoreListFilterExtras(state)
    },
  },
}
