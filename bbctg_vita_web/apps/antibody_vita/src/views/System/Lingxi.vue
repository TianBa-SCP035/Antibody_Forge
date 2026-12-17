<script setup lang="ts">
import { computed, ref, watch } from 'vue';

import { useAccessStore, useUserStore } from '@vben/stores';

import { ElButton, ElCard } from 'element-plus';

import { launchLingxiApi } from '#/api/core';
import { skipGlobalErrorHandler } from '#/api/request';
import { hasAccessCode } from '#/utils/accessCode';

defineOptions({ name: 'Lingxi' });

const accessStore = useAccessStore();
const userStore = useUserStore();
const origin = ref('');
const loading = ref(false);
const retry = ref(0);
const canLaunch = computed(() => Boolean(
  accessStore.accessToken && !accessStore.loginExpired &&
  accessStore.getMenuByPath('/lingxi') &&
  hasAccessCode(userStore.userInfo, 'system.page.lingxi'),
));

// 弹窗重登可能保留当前页面。立即清除旧地址，迟到的响应不能交给下一位用户。
watch(
  [canLaunch, () => accessStore.accessToken, () => userStore.userInfo?.id, retry],
  async ([allowed], _previous, onCleanup) => {
    origin.value = '';
    loading.value = allowed;
    if (!allowed) return;

    const controller = new AbortController();
    onCleanup(() => controller.abort());
    try {
      const result = await launchLingxiApi({ ...skipGlobalErrorHandler, signal: controller.signal });
      if (controller.signal.aborted) return;
      const url = new URL(result.origin);
      if (url.origin !== result.origin || url.origin === window.location.origin || url.port === '0') return;
      if (url.protocol === 'https:' || url.origin === 'http://127.0.0.1:4318') {
        origin.value = url.origin;
      }
    } catch {
      // 未取得有效地址时只提供重试，不回退到本地地址或上一次的结果。
    } finally {
      if (!controller.signal.aborted) loading.value = false;
    }
  },
  { immediate: true, flush: 'sync' },
);
</script>

<template>
  <div class="p-4">
    <ElCard class="mx-auto mt-6 max-w-lg" shadow="never">
      <h1 class="text-lg font-semibold">灵汐工作区</h1>
      <p class="mt-2 text-sm leading-6 text-foreground/70">
        灵汐使用独立账号登录，不共享 Vita 登录状态或业务数据。
      </p>
      <div class="mt-5 text-sm" aria-live="polite">
        <span v-if="!canLaunch">当前账号无法使用灵汐入口。</span>
        <span v-else-if="loading">正在获取入口…</span>
        <a
          v-else-if="origin"
          :href="origin"
          target="_blank"
          rel="noopener noreferrer"
          class="inline-flex rounded-md bg-primary px-4 py-2 text-primary-foreground hover:opacity-90"
        >在新标签页打开灵汐</a>
        <div v-else class="flex items-center gap-3">
          <span>灵汐入口暂不可用。</span>
          <ElButton @click="retry++">重试</ElButton>
        </div>
      </div>
    </ElCard>
  </div>
</template>
