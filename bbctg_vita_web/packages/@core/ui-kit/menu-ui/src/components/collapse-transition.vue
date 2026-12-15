<script lang="ts" setup>
defineOptions({
  name: 'CollapseTransition',
});

defineProps<{ opened: boolean }>();
</script>

<template>
  <div class="menu-collapse" :class="{ 'is-open': opened }" :inert="!opened">
    <slot></slot>
  </div>
</template>

<style scoped>
/* 不在点击帧读写高度；快速反向点击和嵌套展开都由当前轨道尺寸继续。 */
.menu-collapse {
  display: grid;
  grid-template-rows: 0fr;
  grid-template-columns: minmax(0, 1fr);
}

.menu-collapse.is-open {
  grid-template-rows: 1fr;
}

.menu-collapse > :slotted(ul) {
  min-height: 0;
  overflow: hidden;
}

@media (prefers-reduced-motion: no-preference) {
  .menu-collapse {
    transition: grid-template-rows 150ms cubic-bezier(0.22, 1, 0.36, 1);
  }
}
</style>
