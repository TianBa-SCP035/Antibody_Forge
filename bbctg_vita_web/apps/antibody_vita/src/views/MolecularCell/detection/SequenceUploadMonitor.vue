<script setup>
import { computed, onBeforeUnmount, onMounted, watch } from 'vue'
import { useUserStore } from '@vben/stores'
import { ElButton, ElMessage, ElProgress } from 'element-plus'
import { active, cancelTask, dismiss, queue, retryTask } from './sequenceQueue'

const labels = {
  queued: '排队中', scanning: '扫描文件', packing: '自动打包', sending: '上传中',
  receiving: '服务器校验中', saving: '保存文件', committing: '正在提交', saved: '已保存',
  syncing: '同步共享目录', sync_failed: '同步失败', done: '已完成', failed: '上传失败',
  unknown: '待确认', cancelled: '已取消',
}
const finished = t => ['done', 'cancelled'].includes(t.state)
const attention = t => !active(t) && !finished(t)
const completed = computed(() => queue.tasks.filter(finished))
const running = computed(() => queue.tasks.filter(active))
const problems = computed(() => queue.tasks.filter(attention))
const ordered = computed(() => [
  ...running.value.filter(t => t.state !== 'queued'), ...problems.value,
  ...running.value.filter(t => t.state === 'queued').reverse(), ...completed.value,
])
const summary = computed(() => {
  const parts = []
  if (queue.folded && running.value.length === 1 && !problems.value.length) {
    const t = running.value[0]
    return labels[t.state] + (t.total ? ' ' + percent(t) + '%' : '')
  }
  if (running.value.length) parts.push(running.value.length + ' 项进行中')
  if (problems.value.length) parts.push(problems.value.length + ' 项需处理')
  return parts.join('，') || '本批任务已结束'
})
const percent = t => t.total ? Math.min(100, Math.floor(100 * t.done / t.total)) : 0
function size(n) {
  return n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.ceil(n / 1024) + ' KB'
}
function guard(event) {
  if (!running.value.length) return
  event.preventDefault()
  event.returnValue = ''
}
async function action(t, fn) {
  if (t.pending) return
  t.pending = true
  try { await fn(t) } catch { ElMessage.warning('操作未确认，请稍后重试') }
  finally { t.pending = false }
}
let timer
const user = useUserStore()
watch(() => user.userInfo?.username, () => [...queue.tasks].forEach(dismiss))
watch(() => [running.value.length, problems.value.length], ([count, errors], [, previous]) => {
  clearTimeout(timer)
  if (errors > previous) queue.folded = false
  if (!count && !errors && queue.tasks.length) {
    timer = setTimeout(() => { queue.folded = true }, 4000)
  }
})
onMounted(() => window.addEventListener('beforeunload', guard))
onBeforeUnmount(() => {
  clearTimeout(timer)
  window.removeEventListener('beforeunload', guard)
})
</script>

<template>
  <Teleport to="body">
    <aside v-if="queue.tasks.length" class="upload-monitor" :class="{ folded: queue.folded }" aria-label="测序上传任务">
      <button type="button" class="monitor-header" :aria-expanded="!queue.folded" @click="queue.folded = !queue.folded">
        <span class="monitor-icon" :class="{ warning: problems.length }">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M12 15V4m-5 5 5-5 5 5M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>
          </svg>
        </span>
        <strong>测序上传</strong>
        <small role="status">{{ summary }}</small>
        <span class="arrow" aria-hidden="true"></span>
      </button>
      <template v-if="!queue.folded">
        <div class="tasks">
          <article v-for="t in ordered" :key="t.id">
            <section>
              <strong :title="t.name">{{ t.name }}</strong>
              <span class="state" :class="{ warning: attention(t), success: t.state === 'done', muted: ['queued','cancelled'].includes(t.state) }">
                {{ labels[t.state] }}<template v-if="active(t) && t.total">&nbsp;{{ percent(t) }}%</template>
              </span>
            </section>
            <small>{{ t.label }}<template v-if="t.count"> · {{ t.count }} 个文件 · {{ size(t.bytes) }}</template></small>
            <small v-if="t.skipped">已跳过 {{ t.skipped }} 个隐藏或系统文件</small>
            <ElProgress v-if="active(t) && t.state !== 'queued'" :indeterminate="!t.total" :show-text="false"
              :percentage="t.total ? percent(t) : 100" />
            <p v-if="t.error">{{ t.error }}</p>
            <section>
              <small v-if="t.state === 'sending'">{{ size(t.done) }} / {{ size(t.total) }} · {{ size(t.speed || 0) }}/s</small>
              <small v-else-if="t.total && active(t)">{{ t.done }} / {{ t.total }}</small>
              <small v-else-if="t.state === 'syncing'">附件已保存，可继续工作</small>
              <span v-else></span>
              <div class="task-actions">
                <ElButton v-if="['queued','scanning','packing','sending','saving'].includes(t.state)" link :disabled="t.pending" @click="action(t, cancelTask)">取消</ElButton>
                <ElButton v-if="attention(t) && !t.reselect" link type="primary" :loading="t.pending" @click="action(t, retryTask)">
                  {{ t.state === 'unknown' ? '查询状态' : t.state === 'sync_failed' ? '重试同步' : '重试上传' }}
                </ElButton>
                <ElButton v-if="!active(t)" link :disabled="t.pending" @click="dismiss(t)">移除记录</ElButton>
              </div>
            </section>
          </article>
        </div>
        <footer v-if="running.length || completed.length">
          <small v-if="running.length">可以切换页面，请勿刷新或关闭浏览器</small>
          <ElButton v-if="completed.length" link type="primary" @click="completed.forEach(dismiss)">清除已结束</ElButton>
        </footer>
      </template>
    </aside>
  </Teleport>
</template>

<style scoped>
.upload-monitor {
  position: fixed;
  left: 18px;
  bottom: 18px;
  z-index: 4000;
  width: min(378px, calc(100vw - 36px));
  color: var(--el-text-color-primary);
  background: var(--el-bg-color-overlay);
  border: 1px solid var(--el-border-color-light);
  border-radius: 14px;
  box-shadow: 0 6px 32px rgb(22 39 74 / 16%);
  font-size: 14px;
  line-height: 1.5;
  text-align: left;
  overflow: hidden;
}
.folded { width: fit-content; max-width: calc(100vw - 36px); border-radius: 24px; }
.monitor-header, section, footer { display: flex; align-items: center; gap: 10px; }
section, footer { justify-content: space-between; }
.monitor-header {
  width: 100%; padding: 11px 16px; cursor: pointer; border: none;
  color: inherit; background: var(--el-fill-color-extra-light); font: inherit;
}
.monitor-header:hover { background: var(--el-fill-color-light); }
.monitor-icon {
  display: inline-flex; padding: 5px; border-radius: 9px;
  color: var(--el-color-primary); background: var(--el-color-primary-light-9);
}
.monitor-icon svg { width: 17px; height: 17px; }
.arrow { margin: 0 3px 4px auto; width: 8px; height: 8px; border: solid currentColor; border-width: 0 1.5px 1.5px 0; transform: rotate(45deg); }
.folded .arrow { transform: rotate(225deg); margin-bottom: -4px; }
article, footer { padding: 12px 16px; border-top: 1px solid var(--el-border-color-lighter); }
article { display: grid; gap: 7px; grid-template-columns: minmax(0, 1fr); }
strong { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
small { font-size: 12px; color: var(--el-text-color-regular); overflow-wrap: anywhere; }
.state { flex: none; border-radius: 5px; padding: 2px 7px; font-size: 12px; color: var(--el-color-primary); background: var(--el-color-primary-light-9); }
.warning, p { color: var(--el-color-danger); background: var(--el-color-danger-light-9); }
.success { color: var(--el-color-success-dark-2); background: var(--el-color-success-light-9); }
.muted { color: var(--el-text-color-regular); background: var(--el-fill-color-light); }
p { margin: 0; padding: 7px 9px; border-radius: 6px; font-size: 13px; overflow-wrap: anywhere; }
.task-actions { display: inline-flex; gap: 12px; flex-shrink: 0; }
.task-actions :deep(.el-button) { margin: 0; }
.monitor-header strong { flex-shrink: 0; }
.upload-monitor :deep(.el-button) { font-size: 12px; }
.tasks { max-height: min(52vh, 440px); overflow-y: auto; }
@media (max-width: 960px) {
  .upload-monitor { bottom: 10px; left: 10px; max-width: calc(100vw - 20px); }
  .tasks { max-height: 34vh; }
  .monitor-header { padding: 8px 12px; gap: 9px; }
  footer { flex-wrap: wrap; }
  article section { flex-wrap: wrap; row-gap: 4px; }
  article strong { max-width: calc(100% - 115px); }
  .task-actions { margin-left: auto; }
}
</style>
