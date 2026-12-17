<template>
  <section class="seq-files-card">
    <div class="seq-files-head">
      <div class="seq-files-title-group">
        <h3 class="seq-files-title">测序文件</h3>
        <span class="seq-files-badge">{{ totalCount }}</span>
      </div>
      <div v-if="canEdit" class="seq-upload-bar">
        <span class="seq-upload-tip">支持 zip 或单文件，多次上传并存</span>
        <ElUpload :show-file-list="false" :disabled="busy" :http-request="uploadArchive">
          <ElButton size="small" type="primary" plain :loading="busy">上传文件</ElButton>
        </ElUpload>
      </div>
    </div>

    <div v-if="!groups.archives.length && !groups.loose.length" class="seq-empty">
      暂无测序文件<template v-if="canEdit">，点击右上角「上传文件」添加压缩包或单文件</template>
    </div>

    <div v-else class="seq-list">
      <div v-for="group in groups.archives" :key="group.zip.id" class="seq-item is-archive">
        <div class="seq-item-main">
          <span class="seq-kind-tag is-zip">ZIP</span>
          <button
            type="button"
            class="file-name"
            :title="`点击查看包内文件：${group.zip.original_name}`"
            @click.stop="previewId = group.zip.id"
          >
            {{ group.zip.original_name }}
          </button>
          <span class="seq-member-chip">{{ group.files.length }} 项</span>
        </div>
        <span class="file-actions">
          <ElButton link type="primary" @click.stop="previewId = group.zip.id">查看包内</ElButton>
          <ElButton link type="primary" @click.stop="downloadFile(group.zip)">下载</ElButton>
          <ElButton v-if="canEdit" link type="danger" :disabled="busy" @click.stop="removeFile(group.zip, true)">删除压缩包</ElButton>
        </span>
      </div>

      <div v-for="file in groups.loose" :key="file.id" class="seq-item">
        <div class="seq-item-main">
          <span class="seq-kind-tag" :class="`is-${file.file_kind || 'other'}`">{{ kindLabel(file.file_kind) }}</span>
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
      width="min(680px, 94vw)"
      append-to-body
      @update:model-value="previewId = null"
    >
      <template #header>
        <div class="archive-dialog-head">
          <div class="archive-dialog-title">
            <span class="seq-kind-tag is-zip">ZIP</span>
            <span class="archive-name">{{ preview?.zip.original_name || '压缩包' }}</span>
            <span v-if="preview" class="seq-files-badge">{{ preview.files.length }} 项</span>
          </div>
          <ElButton v-if="preview" size="small" type="primary" plain @click.stop="downloadFile(preview.zip)">下载整包</ElButton>
        </div>
      </template>
      <template v-if="preview">
        <div v-if="preview.files.length" class="archive-member-list">
          <div v-for="file in preview.files" :key="file.id" class="seq-item">
            <div class="seq-item-main">
              <span class="seq-kind-tag" :class="`is-${file.file_kind || 'other'}`">{{ kindLabel(file.file_kind) }}</span>
              <span class="drawer-readonly" :title="file.original_name">{{ file.original_name }}</span>
            </div>
            <span class="file-actions">
              <ElButton v-if="canOnlinePreview(file)" link type="primary" @click.stop="openOnlinePreview(file)">预览</ElButton>
              <ElButton link type="primary" @click.stop="downloadFile(file)">下载</ElButton>
              <ElButton v-if="canEdit" link type="danger" :disabled="busy" @click.stop="removeFile(file)">删除</ElButton>
            </span>
          </div>
        </div>
        <div v-else class="seq-empty">这个压缩包里没有列出文件</div>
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
import { ElButton, ElDialog, ElMessageBox, ElUpload } from 'element-plus'

import { notifyApiError } from '#/api/errors'
import {
  deleteDetectionFile,
  detectionFilePreviewUrl,
  downloadDetectionFile,
  uploadDetectionFile,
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
  components: { ElButton, ElDialog, ElUpload, FilePreviewer },
  props: {
    row: { type: Object, required: true },
    canEdit: Boolean,
  },
  emits: ['files-change'],
  data() {
    return { busy: false, previewId: null, onlineFile: null, disposed: false, active: true, sessionSeq: 0 }
  },
  computed: {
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
      this.sessionSeq += 1
      this.previewId = null
      this.onlineFile = null
      this.busy = false
    },
    kindLabel(kind) {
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
    uploadArchive({ file }) {
      const row = this.row
      return this.changeFiles(row, () => uploadDetectionFile(row.id, file), '上传失败')
    },
    async removeFile(file, wholePackage = false) {
      if (!this.canEdit || this.busy) return
      const row = this.row
      const seq = this.sessionSeq
      const title = wholePackage ? '删除压缩包' : '删除文件'
      const message = wholePackage
        ? `删除 ${file.original_name}？包里列出的文件会一起删掉。`
        : `删除 ${file.original_name}？`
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

.seq-upload-bar {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.seq-upload-tip {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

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
  max-height: min(58vh, 420px);
  padding-right: 4px;
  overflow-y: auto;
}

.seq-item {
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

.seq-item-main .drawer-readonly {
  min-width: 0;
  overflow: hidden;
  font-size: 13px;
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
}

.archive-name {
  overflow: hidden;
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
