import { onScopeDispose, ref, shallowRef, watch } from 'vue'

export function textPreview(text, note = '') {
  const limit = 200_000
  if (text.length <= limit) return { text, note }
  return {
    text: `${text.slice(0, limit)}\n\n……内容过长，仅显示前 ${limit.toLocaleString()} 个字符`,
    note: note ? `${note}；内容已截断` : '',
  }
}

export function slidePreview(deck, createUrl) {
  if (!deck) return null
  return {
    ...deck,
    slides: deck.slides.map((slide) => ({
      fill: slide.fill || '#FFFFFF',
      width: slide.width,
      height: slide.height,
      items: slide.items.map((item) => {
        if (item.type !== 'image' || !item.bytes?.length) return item
        const { bytes, ...rest } = item
        return { ...rest, url: createUrl(bytes, item.mime) }
      }),
    })),
  }
}

export function useFilePreview(source, load, onLoadingChange) {
  const preview = shallowRef({})
  const loading = ref(false)
  const errorMessage = ref('')

  function setLoading(value) {
    loading.value = value
    onLoadingChange(value)
  }

  watch(source, async (file, _, onCleanup) => {
    preview.value = {}
    errorMessage.value = ''
    if (!file) {
      setLoading(false)
      return
    }

    // 每次预览独占一组 URL，切换、卸载或解析中途失败时一并释放。
    const controller = new AbortController()
    const { signal } = controller
    const urls = []
    function createUrl(data, mime = 'application/octet-stream') {
      signal.throwIfAborted()
      const blob = data instanceof Blob ? data : new Blob([data], { type: mime })
      const url = URL.createObjectURL(blob)
      urls.push(url)
      return url
    }
    function revokeUrls() {
      urls.forEach((url) => URL.revokeObjectURL(url))
      urls.length = 0
    }
    onCleanup(() => {
      controller.abort()
      revokeUrls()
    })

    setLoading(true)
    try {
      const result = await load(file, { signal, createUrl })
      if (!signal.aborted) preview.value = result
    } catch (error) {
      revokeUrls()
      if (!signal.aborted && error?.name !== 'AbortError') {
        errorMessage.value = error?.message || '文件预览失败'
      }
    } finally {
      if (!signal.aborted) setLoading(false)
    }
  }, { immediate: true })

  onScopeDispose(() => {
    if (loading.value) setLoading(false)
  })
  return { preview, loading, errorMessage }
}
