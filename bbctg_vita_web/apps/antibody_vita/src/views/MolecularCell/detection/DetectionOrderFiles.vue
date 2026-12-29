<template>
  <section class="seq-files-card">
    <div class="seq-files-head">
      <div class="seq-files-title-group">
        <h3 class="seq-files-title">测序文件</h3>
        <span v-if="totalCount" class="seq-files-badge">{{ totalCount }} 份附件</span>
      </div>
      <div v-if="canEdit" class="seq-upload-bar">
        <input ref="files" hidden type="file" multiple @change="picked" />
        <input ref="folder" hidden type="file" multiple webkitdirectory @change="picked" />
        <ElButton v-if="hasTasks" link type="primary" size="small" @click="showTasks">上传任务</ElButton>
      </div>
    </div>
    <div v-if="canEdit" class="seq-drop" :class="{ hover: dragging, 'is-busy': busy }"
      @dragover.prevent="dragging = !busy" @dragleave.self="dragging = false" @drop.stop.prevent="dropped">
      <div class="drop-intro">
        <svg class="upload-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65"
          stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M4 17a5 5 0 0 1 1-9.5A7 7 0 0 1 18.6 8a4.6 4.6 0 0 1 1.4 9" />
          <path d="M12 21V10m-4 4 4-4 4 4" />
        </svg>
        <strong>{{ busy ? '正在处理，请稍候' : dragging ? '松开即可上传' : '拖入文件夹或文件' }}</strong>
      </div>
      <div class="drop-actions">
        <ElButton type="primary" :disabled="busy" @click="$refs.folder.click()">选择文件夹</ElButton>
        <ElButton :disabled="busy" @click="$refs.files.click()">选择文件</ElButton>
      </div>
      <div class="seq-upload-tip"><span>文件夹自动打包，ZIP / RAR 在共享目录自动展开</span><span>每包最多 3000 个文件，解压后不超过 500 MB</span></div>
    </div>
    <div v-if="!totalCount && !canEdit" class="seq-empty">暂无测序文件</div>

    <div v-if="totalCount" class="seq-list">
      <div v-for="group in groups.archives" :key="group.zip.id" class="seq-item is-archive">
        <div class="seq-item-main">
          <span class="seq-kind-tag is-zip">ZIP</span>
          <button
            type="button"
            class="file-name"
            :title="`点击查看包内文件：${group.zip.original_name}`"
            @click.stop="openArchive(group.zip)"
          >
            {{ group.zip.original_name }}
          </button>
          <span v-if="group.files.length" class="seq-member-chip">{{ group.files.length }} 个文件</span>
        </div>
        <span class="file-actions">
          <ElButton link type="primary" @click.stop="openArchive(group.zip)">{{ canEdit ? '查看 / 补传' : '查看' }}</ElButton>
          <ElButton link type="primary" @click.stop="downloadFile(group.zip)">下载</ElButton>
          <ElButton v-if="canEdit" link type="danger" :disabled="busy" @click.stop="removeFile(group.zip, true)">删除</ElButton>
        </span>
      </div>

      <div v-for="file in groups.loose" :key="file.id" class="seq-item">
        <div class="seq-item-main">
          <span class="seq-kind-tag" :class="`is-${file.file_kind || 'other'}`">{{ kindLabel(file.file_kind, file.original_name) }}</span>
          <button
            type="button"
            class="file-name"
            :title="canOnlinePreview(file) ? `点击在线预览：${file.original_name}` : `点击下载：${file.original_name}`"
            @click.stop="canOnlinePreview(file) ? openOnlinePreview(file) : downloadFile(file)"
          >
            {{ file.original_name }}
          </button>
        </div>
        <span class="file-actions">
          <ElButton v-if="canOnlinePreview(file)" link type="primary" @click.stop="openOnlinePreview(file)">预览</ElButton>
          <ElButton link type="primary" @click.stop="downloadFile(file)">下载</ElButton>
          <ElButton v-if="canEdit" link type="danger" :disabled="busy" @click.stop="removeFile(file)">删除</ElButton>
        </span>
      </div>
    </div>

    <ElDialog
      :model-value="Boolean(preview)"
      width="min(760px, 94vw)"
      append-to-body
      @update:model-value="previewId = null"
    >
      <template #header>
        <div class="archive-dialog-head">
          <div class="archive-dialog-title">
            <span class="seq-kind-tag is-zip">ZIP</span>
            <span class="archive-name" :title="preview?.zip.original_name">{{ preview?.zip.original_name || '压缩包' }}</span>
            <span v-if="preview" class="seq-files-badge">{{ preview.files.length }} 项</span>
          </div>
          <ElButton v-if="preview" size="small" type="primary" plain @click.stop="downloadFile(preview.zip)">下载整包</ElButton>
        </div>
      </template>
      <template v-if="preview">
        <div v-if="canEdit && pathsReady" class="supplement">
          <input ref="extraFiles" hidden type="file" multiple @change="supplement" />
          <input ref="extraFolder" hidden type="file" multiple webkitdirectory @change="supplement" />
          <select v-model="targetDir" :disabled="busy" aria-label="补传目标目录">
            <option disabled :value="null">选择补传目标目录</option>
            <option v-for="dir in directories" :key="dir" :value="dir">{{ dir || '包内根目录' }}</option>
          </select>
          <input v-model.trim="subDir" type="text" aria-label="新子目录" placeholder="可选新子目录，如 A/B" :disabled="busy" />
          <ElButton size="small" type="primary" :disabled="busy || targetDir === null"
            @click="$refs.extraFiles.click()">补传文件</ElButton>
          <ElButton size="small" :disabled="busy || targetDir === null"
            @click="$refs.extraFolder.click()">补传文件夹</ElButton>
          <small>同名文件夹只补内容，已有路径跳过。删除请在列表中单独操作。</small>
        </div>
        <div v-if="preview.files.length" class="archive-search">
          <input v-model="search" type="search" placeholder="搜索文件名或子目录" aria-label="搜索包内文件名或子目录"
            @input="changePage(1)" />
          <span aria-live="polite">{{ loadingPaths ? '读取目录中…' : '共 ' + filteredFiles.length + ' 个文件' }}</span>
        </div>
        <div v-if="filteredFiles.length" ref="memberList" class="archive-member-list">
          <div v-for="file in pageFiles" :key="file.id" class="seq-item">
            <div class="seq-item-main">
              <span class="seq-kind-tag" :class="`is-${file.file_kind || 'other'}`">{{ kindLabel(file.file_kind, file.original_name) }}</span>
              <div class="member-label" :title="memberPath(file)">
                <strong class="drawer-readonly">{{ file.original_name }}</strong>
                <span v-if="memberDirectory(file)">{{ memberDirectory(file) }}</span>
              </div>
            </div>
            <span class="file-actions">
              <ElButton v-if="canOnlinePreview(file)" link type="primary" @click.stop="openOnlinePreview(file)">预览</ElButton>
              <ElButton link type="primary" @click.stop="downloadFile(file)">下载</ElButton>
              <ElButton v-if="canEdit" link type="danger" :disabled="busy" @click.stop="removeFile(file)">删除</ElButton>
            </span>
          </div>
        </div>
        <div v-else-if="search.trim()" class="seq-empty">
          未找到匹配的文件
          <ElButton link type="primary" @click="search = ''; changePage(1)">清空搜索</ElButton>
        </div>
        <div v-else class="seq-empty">这个压缩包里没有列出文件</div>
        <div v-if="pageCount > 1" class="seq-pager">
          <ElButton size="small" :disabled="currentPage === 1" @click="changePage(currentPage - 1)">上一页</ElButton>
          <select :value="currentPage" aria-label="跳至指定页" @change="changePage(Number($event.target.value))">
            <option v-for="n in pageCount" :key="n" :value="n">第 {{ n }} / {{ pageCount }} 页</option>
          </select>
          <ElButton size="small" :disabled="currentPage === pageCount" @click="changePage(currentPage + 1)">下一页</ElButton>
        </div>
      </template>
    </ElDialog>

    <ElDialog
      :model-value="Boolean(onlineFile)"
      :title="onlineFile?.original_name || '文件预览'"
      width="min(920px, 95vw)"
      append-to-body
      destroy-on-close
      @update:model-value="onlineFile = null"
    >
      <FilePreviewer
        v-if="onlineFile"
        :key="onlineFile.id"
        :source-url="filePreviewUrl(onlineFile)"
        :file-name="onlineFile.original_name"
        :mime-type="onlineFile.mime_type || ''"
        height="min(68vh, 560px)"
      />
      <template #footer>
        <ElButton v-if="onlineFile" type="primary" plain @click="downloadFile(onlineFile)">下载原文件</ElButton>
        <ElButton @click="onlineFile = null">关闭</ElButton>
      </template>
    </ElDialog>
  </section>
</template>

<script>
import { ElButton, ElDialog, ElMessage, ElMessageBox } from 'element-plus'

import { captureDrop, planSupplement, scanFiles } from './sequenceFiles'
import { enqueue, queue, uploadDetectionFile } from './sequenceQueue'
import { notifyApiError } from '#/api/errors'
import {
  deleteDetectionFile,
  detectionFilePreviewUrl,
  downloadDetectionFile,
  sequencePaths,
} from '#/api/molecularDetection'
import { FilePreviewer } from '#/components/file-preview'
import { downloadBlob } from '#/utils/file-resource'
import { groupDetectionFiles, sequencingFiles } from './detectionFiles'

const FILE_KIND_LABELS = { abi: 'ABI', fast: 'FAST', table: '表格', clc: 'CLC', other: '其他' }
const ONLINE_PREVIEW_EXTS = new Set([
  'jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp',
  'xls', 'xlsx', 'csv', 'pdf', 'docx', 'ppt', 'pptx',
  'txt', 'seq', 'fa', 'fasta', 'md', 'log',
])

function extOf(name) {
  const text = String(name || '').toLowerCase()
  return text.includes('.') ? text.split('.').pop() : ''
}

export default {
  name: 'DetectionOrderFiles',
  components: { ElButton, ElDialog, FilePreviewer },
  props: {
    row: { type: Object, required: true },
    canEdit: Boolean,
  },
  emits: ['files-change'],
  data() {
    return {
      dragging: false, pathsReady: false, targetDir: null, subDir: '', paths: {}, page: 1, search: '', loadingPaths: false,
      busy: false, previewId: null, onlineFile: null, disposed: false, active: true, sessionSeq: 0,
    }
  },
  computed: {
    directories() {
      const paths = Object.values(this.paths)
      const root = this.preview?.zip.original_name.slice(0, -4)
      const wrapped = root && paths.length && paths.every(path => path.startsWith(root + '/'))
      const dirs = new Set(wrapped ? [root] : [''])
      for (const path of paths) {
        const parts = path.split('/')
        for (let i = 1; i < parts.length; i++) dirs.add(parts.slice(0, i).join('/'))
      }
      return [...dirs].sort()
    },
    previewStorage() {
      return this.preview?.zip.storage_path
    },
    hasTasks() {
      return queue.tasks.length > 0
    },
    filteredFiles() {
      const files = this.preview?.files || []
      const term = this.search.trim().toLowerCase()
      return term ? files.filter(file => this.memberPath(file).toLowerCase().includes(term)) : files
    },
    pageCount() {
      return Math.max(1, Math.ceil(this.filteredFiles.length / 100))
    },
    currentPage() {
      return Math.min(this.page, this.pageCount)
    },
    pageFiles() {
      return this.filteredFiles.slice((this.currentPage - 1) * 100, this.currentPage * 100)
    },
    groups() {
      return groupDetectionFiles(sequencingFiles(this.row.files))
    },
    totalCount() {
      return this.groups.archives.length + this.groups.loose.length
    },
    preview() {
      return this.groups.archives.find(group => group.zip.id === this.previewId)
    },
  },
  watch: {
    previewStorage(next, previous) {
      if (next && previous && next !== previous && this.preview) this.openArchive(this.preview.zip)
    },
    'row.id'(next, prev) {
      if (next !== prev) this.resetState()
    },
  },
  activated() {
    this.active = true
  },
  deactivated() {
    this.active = false
    this.resetState()
  },
  beforeUnmount() {
    this.disposed = true
    this.active = false
    this.resetState()
  },
  methods: {
    resetState() {
      this.dragging = false
      this.paths = {}
      this.pathsReady = false
      this.sessionSeq += 1
      this.previewId = null
      this.onlineFile = null
      this.busy = false
    },
    kindLabel(kind, name) {
      if (/\.rar$/i.test(name)) return 'RAR'
      return FILE_KIND_LABELS[kind] || kind || '文件'
    },
    canOnlinePreview(file) {
      return ONLINE_PREVIEW_EXTS.has(extOf(file?.original_name))
    },
    openOnlinePreview(file) {
      if (!file?.id) return
      this.onlineFile = file
    },
    filePreviewUrl(file) {
      return detectionFilePreviewUrl(file.id)
    },
    async changeFiles(row, request, message) {
      const seq = this.sessionSeq
      if (this.disposed || !this.active || !row?.id || this.row !== row || !this.canEdit || this.busy) return
      this.busy = true
      try {
        const saved = await request()
        if (this.disposed || !this.active || seq !== this.sessionSeq || this.row !== row || saved?.id !== row.id) return
        const next = { id: row.id, files: saved.files }
        if (saved && saved.display_status) next.display_status = saved.display_status
        this.$emit('files-change', next)
        return saved
      } catch (error) {
        if (!this.disposed && this.active && seq === this.sessionSeq && this.row === row) {
          notifyApiError(error, { messages: { default: message } })
        }
        throw error
      } finally {
        if (seq === this.sessionSeq) this.busy = false
      }
    },
    showTasks() {
      queue.folded = false
    },
    changePage(n) {
      this.page = n
      if (this.$refs.memberList) this.$refs.memberList.scrollTop = 0
    },
    memberDirectory(file) {
      const path = this.memberPath(file)
      return path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : ''
    },
    async openArchive(file) {
      this.search = ''
      this.pathsReady = false
      this.targetDir = null
      this.subDir = ''
      this.loadingPaths = true
      this.previewId = file.id
      this.page = 1
      this.paths = {}
      try {
        const paths = await sequencePaths(file.id)
        if (this.previewStorage === file.storage_path && this.previewId === file.id) {
          this.paths = paths
          this.pathsReady = true
        }
      } catch (error) {
        if (this.previewId === file.id) notifyApiError(error, { messages: { default: '未能读取目录，当前显示文件名' } })
      } finally {
        if (this.previewId === file.id) this.loadingPaths = false
      }
    },
    memberPath(file) {
      if (!this.paths || !this.previewId || !file.storage_path?.includes('/')) return file.original_name
      const index = Number(file.storage_path.split('/').pop().split('.')[0])
      return this.paths[index] || file.original_name
    },
    async supplement(event) {
      const files = Array.from(event.target.files)
      event.target.value = ''
      const row = this.row
      const zip = this.preview?.zip
      const target = this.targetDir
      if (!files.length || !zip || target === null || this.busy) return
      const seq = this.sessionSeq
      const existing = this.preview.files.map(file => this.memberPath(file))
      try {
        const batch = await scanFiles(files, () => {}, new AbortController().signal)
        if (this.subDir && this.subDir.split('/').some(part => !part || part === '.' || part === '..' || /[\\:*?"<>|]/.test(part))) {
          return ElMessage.warning('新子目录请用 / 分隔，不能使用空段或特殊字符')
        }
        const plan = planSupplement(batch, [target, this.subDir].filter(Boolean).join('/'), existing)
        if (!plan.rows.length) return ElMessage.info('没有新增文件，已有路径已跳过')
        const example = plan.rows[0].path
        await ElMessageBox.confirm(
          '将向 ' + zip.original_name + ' 新增 ' + plan.rows.length + ' 个文件，跳过 ' + plan.skipped +
          ' 个。首个文件路径为 ' + example + '。已有文件不会被修改或删除。',
          '核对补传路径', { confirmButtonText: '确认补传', cancelButtonText: '重新选择' },
        )
        if (seq !== this.sessionSeq || this.previewId !== zip.id || this.row !== row || !this.canEdit || this.busy) return
        await this.changeFiles(row, () => enqueue(row.id, plan, row.detection_order_id, zip.id), '补传失败')
      } catch (error) {
        if (error instanceof Error) ElMessage.error(error.message)
      }
    },
    picked(event) {
      const files = Array.from(event.target.files)
      event.target.value = ''
      if (files.length) this.uploadArchive({ file: files })
    },
    dropped(event) {
      this.dragging = false
      if (this.busy) {
        ElMessage.warning('当前操作尚未完成，请稍后再拖入文件。')
        return
      }
      const files = captureDrop(event.dataTransfer)
      if (files.length) this.uploadArchive({ file: files })
    },
    async uploadArchive({ file }) {
      const row = this.row
      if (Array.isArray(file) && this.groups.archives.length && file.some(item => item.isDirectory || item.webkitRelativePath)) {
        try {
          await ElMessageBox.confirm('这里会新建独立附件。要补到原目录，请取消并在原包点“查看 / 补传”。',
            '新建附件？', { confirmButtonText: '新建附件', cancelButtonText: '取消' })
        } catch {
          return
        }
      }
      return this.changeFiles(row, () => uploadDetectionFile(row.id, file, row.detection_order_id || ('检测单 ' + row.id)), '上传失败')
    },
    async removeFile(file, wholePackage = false) {
      if (!this.canEdit || this.busy) return
      const row = this.row
      const seq = this.sessionSeq
      const title = wholePackage ? '删除压缩包' : '删除文件'
      const filename = this.preview?.files.includes(file) ? this.memberPath(file) : file.original_name
      const message = wholePackage
        ? `删除 ${file.original_name}？包里列出的文件会一起删掉。`
        : `删除 ${filename}？`
      try {
        await ElMessageBox.confirm(message, title, { type: 'warning' })
      } catch {
        return
      }
      if (this.disposed || !this.active || seq !== this.sessionSeq || this.row !== row) return
      if (this.onlineFile?.id === file.id) this.onlineFile = null
      await this.changeFiles(row, () => deleteDetectionFile(file.id), '删除失败').catch(() => {})
    },
    async downloadFile(file) {
      const seq = this.sessionSeq
      const rowId = this.row?.id
      try {
        const blob = await downloadDetectionFile(file.id)
        if (this.disposed || !this.active || seq !== this.sessionSeq || this.row?.id !== rowId) return
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), file.original_name)
      } catch (error) {
        if (!this.disposed && this.active && seq === this.sessionSeq && this.row?.id === rowId) {
          notifyApiError(error, { messages: { default: '下载失败' } })
        }
      }
    },
  },
}
</script>

<style scoped>
.seq-files-card {
  container-type: inline-size;
  margin-top: 12px;
  padding: 12px 14px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.seq-files-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.seq-files-title-group {
  display: inline-flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.seq-files-title {
  display: inline-flex;
  gap: 7px;
  align-items: center;
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 650;
  line-height: 1.3;
}

.seq-files-title::before {
  flex-shrink: 0;
  width: 3px;
  height: 13px;
  background: var(--el-color-primary);
  border-radius: 2px;
  content: '';
}

.seq-files-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0 7px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 999px;
}

.seq-drop {
  display: grid;
  justify-items: center;
  gap: 11px;
  padding: 16px 10px 12px;
  border: 1px dashed var(--el-color-primary-light-5);
  border-radius: 9px;
  background: linear-gradient(110deg, var(--el-color-primary-light-9), var(--el-bg-color));
  transition: border-color 0.15s, box-shadow 0.15s;
}
.seq-drop.hover {
  border-color: var(--el-color-primary);
  box-shadow: inset 0 0 0 2px var(--el-color-primary-light-7);
}
.seq-drop.hover > * { pointer-events: none; }
.drop-intro, .drop-actions, .archive-search, .seq-pager {
  display: flex;
  align-items: center;
  gap: 10px;
}
.drop-intro { font-size: 14px; color: var(--el-text-color-primary); }
.upload-icon { width: 24px; height: 24px; color: var(--el-color-primary); }
.drop-actions { flex-wrap: wrap; justify-content: center; }
.drop-actions :deep(.el-button) { min-width: 116px; margin: 0; border-radius: 6px; }
.seq-upload-tip {
  color: var(--el-text-color-regular);
  font-size: 12px;
  line-height: 1.6;
  text-align: center;
}
.seq-upload-tip span { display: inline-block; }
.seq-upload-tip span + span::before { content: ' · '; white-space: pre; }
.supplement {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 12px;
  margin-bottom: 12px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}
.supplement input[type="text"] { flex: 1 1 145px; }
.supplement select { flex: 2 1 185px; }
.supplement select, .supplement input[type="text"] {
  min-width: 0;
  max-width: 100%;
  padding: 6px;
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
  color: var(--el-text-color-primary);
  background: var(--el-bg-color);
}
.supplement small { width: 100%; color: var(--el-text-color-regular); }
.supplement .el-button + .el-button { margin-left: 0; }
.archive-search { margin-bottom: 12px; color: var(--el-text-color-regular); font-size: 13px; }
.archive-search input, .seq-pager select {
  height: 32px;
  min-width: 0;
  padding: 0 10px;
  background: var(--el-bg-color);
  color: var(--el-text-color-regular);
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
}
.archive-search input { flex: 1; }
.archive-search input:focus, .seq-pager select:focus { outline: 2px solid var(--el-color-primary-light-5); }
.seq-pager { justify-content: center; margin-top: 12px; }
.seq-drop + .seq-list { margin-top: 12px; }

.seq-empty {
  padding: 16px 12px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  text-align: center;
  background: var(--el-fill-color-lighter);
  border: 1px dashed var(--el-border-color-light);
  border-radius: 6px;
}

.seq-list,
.archive-member-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.archive-member-list {
  max-height: min(48vh, 420px);
  padding-right: 4px;
  overflow-y: auto;
}

.seq-item {
  flex-shrink: 0;
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding: 7px 10px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-extra-light);
  border-radius: 6px;
  transition: border-color 0.15s, background-color 0.15s;
}

.seq-item:hover {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-7);
}

.seq-item.is-archive {
  background: var(--el-bg-color);
  border-color: var(--el-border-color-lighter);
}

.seq-item.is-archive:hover {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-6);
}

.seq-item-main {
  display: flex;
  flex: 1;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.seq-kind-tag {
  flex: none;
  padding: 1px 6px;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 4px;
}

.seq-kind-tag.is-zip {
  color: var(--el-color-warning-dark-2);
  background: var(--el-color-warning-light-9);
  border-color: var(--el-color-warning-light-5);
}

.seq-kind-tag.is-abi,
.seq-kind-tag.is-fast {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-7);
}

.seq-kind-tag.is-table {
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
  border-color: var(--el-color-success-light-5);
}

.seq-kind-tag.is-clc {
  color: var(--el-color-info-dark-2);
  background: var(--el-color-info-light-9);
  border-color: var(--el-color-info-light-5);
}

.seq-member-chip {
  flex: none;
  padding: 0 6px;
  font-size: 11px;
  line-height: 18px;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color);
  border-radius: 999px;
}

.file-actions {
  display: inline-flex;
  flex: none;
  gap: 6px;
  align-items: center;
}

.file-name {
  min-width: 0;
  padding: 0;
  overflow: hidden;
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  font: inherit;
  font-size: 13px;
  line-height: 1.4;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
}

.file-name:hover {
  text-decoration: underline;
}

.file-actions :deep(.el-button) { margin: 0; font-size: 13px; }
.member-label {
  display: grid;
  min-width: 0;
  gap: 2px;
}
.member-label span { font-size: 12px; color: var(--el-text-color-secondary); }
.member-label strong { color: var(--el-text-color-primary); font-weight: 500; }
.member-label > * {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.archive-dialog-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
  justify-content: space-between;
  padding-right: 24px;
}

.archive-dialog-title {
  display: inline-flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
  max-width: 100%;
}

.archive-name {
  overflow: hidden;
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@container (max-width: 430px) {
  .seq-upload-tip span { display: block; }
  .seq-upload-tip span + span::before { content: none; }
}
@container (max-width: 380px) {
  .seq-list .seq-item { flex-direction: column; align-items: stretch; gap: 4px; }
  .seq-list .file-actions { justify-content: flex-end; }
}
@media (max-width: 520px) {
  .archive-member-list .seq-item { flex-direction: column; align-items: stretch; gap: 4px; }
  .archive-member-list .file-actions { justify-content: flex-end; }
  .archive-dialog-title { max-width: 100%; }
}
</style>
