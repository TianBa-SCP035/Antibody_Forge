<script setup>
const props = defineProps({
  deck: { type: Object, required: true },
})

function slideWidth(slide) {
  return slide?.width || props.deck?.width || 1
}

function slideHeight(slide) {
  return slide?.height || props.deck?.height || 1
}

function itemStyle(slide, item) {
  const width = slideWidth(slide)
  const height = slideHeight(slide)
  return {
    left: `${(item.x / width) * 100}%`,
    top: `${(item.y / height) * 100}%`,
    width: `${(item.w / width) * 100}%`,
    height: `${(item.h / height) * 100}%`,
    background: item.fill || 'transparent',
  }
}

function runStyle(slide, run) {
  const width = slideWidth(slide)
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
</script>

<template>
  <div class="ppt-deck">
    <section v-for="(slide, index) in deck.slides" :key="index" class="ppt-page">
      <p class="ppt-page-label">第 {{ index + 1 }} 页</p>
      <div class="ppt-stage">
        <div
          class="ppt-frame"
          :style="{
            background: slide.fill,
            '--slide-w': slideWidth(slide),
            '--slide-h': slideHeight(slide),
          }"
        >
          <div
            v-for="(item, itemIndex) in slide.items"
            :key="itemIndex"
            class="ppt-item"
            :class="item.type === 'text' ? `is-${item.valign || 'top'}` : ''"
            :style="itemStyle(slide, item)"
          >
            <img v-if="item.type === 'image'" :src="item.url" alt="" />
            <table v-else-if="item.type === 'table'">
              <tbody>
                <tr v-for="(row, rowIndex) in item.rows" :key="rowIndex">
                  <td v-for="(cell, cellIndex) in row" :key="cellIndex" :style="runStyle(slide, { size: 14 })">{{ cell }}</td>
                </tr>
              </tbody>
            </table>
            <div v-else-if="item.type === 'text'" class="ppt-text" :style="{ textAlign: item.align || 'left' }">
              <p
                v-for="(para, paraIndex) in item.paragraphs"
                :key="paraIndex"
                :style="{ textAlign: para.align || item.align || 'left' }"
              >
                <span v-for="(run, runIndex) in para.runs" :key="runIndex" :style="runStyle(slide, run)">{{ run.text }}</span>
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.ppt-deck {
  display: flex;
  flex: 1;
  flex-direction: column;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  overflow: auto;
  background: var(--el-fill-color-light);
}

.ppt-page {
  box-sizing: border-box;
  display: grid;
  flex: 0 0 100%;
  grid-template-rows: auto minmax(0, 1fr);
  width: 100%;
  min-height: 0;
  padding: 12px;
}

.ppt-page-label {
  margin: 0 0 6px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.ppt-stage {
  container-type: size;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
}

.ppt-frame {
  position: relative;
  box-sizing: border-box;
  /* 与 fitSlideFrame 同一算法：栏比幻灯片窄或矮时整页缩小，不放大超过画布，不裁四边 */
  width: min(calc(var(--slide-w) * 1px), 100cqw, calc(100cqh * var(--slide-w) / var(--slide-h)));
  height: min(calc(var(--slide-h) * 1px), 100cqh, calc(100cqw * var(--slide-h) / var(--slide-w)));
  overflow: hidden;
  border: 1px solid var(--el-border-color);
  container-type: size;
}

.ppt-item {
  position: absolute;
  overflow: visible;
}

.ppt-item img,
.ppt-item table {
  width: 100%;
  height: 100%;
}

.ppt-item img {
  display: block;
  object-fit: contain;
  object-position: center;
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
  overflow: visible;
  line-height: 1.15;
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
