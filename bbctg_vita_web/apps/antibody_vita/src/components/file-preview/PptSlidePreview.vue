<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'

const props = defineProps({
  deck: { type: Object, required: true },
})

const pages = ref([])
let urls = []

function revoke() {
  urls.forEach((url) => URL.revokeObjectURL(url))
  urls = []
}

function rebuild() {
  revoke()
  const next = []
  pages.value = (props.deck?.slides || []).map((slide) => ({
    fill: slide.fill || '#FFFFFF',
    items: (slide.items || []).map((item) => {
      if (item.type !== 'image' || !item.bytes?.length) return item
      const { bytes: imageBytes, ...rest } = item
      const url = URL.createObjectURL(new Blob([imageBytes], { type: item.mime || 'application/octet-stream' }))
      next.push(url)
      return { ...rest, url }
    }),
  }))
  urls = next
}

function itemStyle(item) {
  const width = props.deck?.width || 1
  const height = props.deck?.height || 1
  return {
    left: `${(item.x / width) * 100}%`,
    top: `${(item.y / height) * 100}%`,
    width: `${(item.w / width) * 100}%`,
    height: `${(item.h / height) * 100}%`,
    background: item.fill || 'transparent',
  }
}

function runStyle(run) {
  const width = props.deck?.width || 1
  const size = run?.size || (18 * 96 / 72)
  return {
    color: run?.color || '#222222',
    fontFamily: run?.font || 'Microsoft YaHei, sans-serif',
    fontSize: `${(size / width) * 100}cqi`,
    fontStyle: run?.italic ? 'italic' : 'normal',
    fontWeight: run?.bold ? 700 : 400,
    whiteSpace: 'pre-wrap',
  }
}

watch(() => props.deck, rebuild, { immediate: true })
onBeforeUnmount(revoke)
</script>

<template>
  <div class="ppt-deck">
    <section v-for="(slide, index) in pages" :key="index" class="ppt-page">
      <p class="ppt-page-label">第 {{ index + 1 }} 页</p>
      <div
        class="ppt-frame"
        :style="{ aspectRatio: `${deck.width || 1} / ${deck.height || 1}`, background: slide.fill }"
      >
        <div
          v-for="(item, itemIndex) in slide.items"
          :key="itemIndex"
          class="ppt-item"
          :class="item.type === 'text' ? `is-${item.valign || 'top'}` : ''"
          :style="itemStyle(item)"
        >
          <img v-if="item.type === 'image'" :src="item.url" alt="" />
          <table v-else-if="item.type === 'table'">
            <tbody>
              <tr v-for="(row, rowIndex) in item.rows" :key="rowIndex">
                <td v-for="(cell, cellIndex) in row" :key="cellIndex" :style="runStyle({ size: 14 })">{{ cell }}</td>
              </tr>
            </tbody>
          </table>
          <div v-else class="ppt-text" :style="{ textAlign: item.align || 'left' }">
            <p
              v-for="(para, paraIndex) in item.paragraphs"
              :key="paraIndex"
              :style="{ textAlign: para.align || item.align || 'left' }"
            >
              <span v-for="(run, runIndex) in para.runs" :key="runIndex" :style="runStyle(run)">{{ run.text }}</span>
            </p>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.ppt-deck {
  flex: 1;
  width: 100%;
  min-width: 0;
  min-height: 0;
  overflow: auto;
  background: var(--el-fill-color-light);
}

.ppt-page {
  padding: 12px 12px 0;
}

.ppt-page:last-child {
  padding-bottom: 12px;
}

.ppt-page-label {
  margin: 0 0 6px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.ppt-frame {
  position: relative;
  width: 100%;
  overflow: hidden;
  border: 1px solid var(--el-border-color);
  container-type: size;
}

.ppt-item {
  position: absolute;
  overflow: hidden;
}

.ppt-item img,
.ppt-item table {
  width: 100%;
  height: 100%;
}

.ppt-item img {
  display: block;
  object-fit: fill;
}

.ppt-item table {
  border-collapse: collapse;
  table-layout: fixed;
}

.ppt-item td {
  border: 1px solid rgba(0, 0, 0, 0.28);
  vertical-align: top;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.ppt-text {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
  overflow: hidden;
}

.ppt-item.is-middle .ppt-text {
  justify-content: center;
}

.ppt-item.is-bottom .ppt-text {
  justify-content: flex-end;
}

.ppt-text p {
  margin: 0;
}
</style>
