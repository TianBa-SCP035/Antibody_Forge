<template>
  <h3 class="file-title">测序文件</h3>
  <div v-if="canEdit" class="file-row">
    <span>上传 zip 或单个文件，后缀不限。再传一份会一起留着。</span>
    <ElUpload :show-file-list="false" :disabled="busy" :http-request="uploadArchive">
      <ElButton size="small" :loading="busy">上传文件</ElButton>
    </ElUpload>
  </div>
  <p v-else-if="!groups.preview.length" class="file-hint">暂无文件</p>
  <div v-for="group in groups.archives" :key="group.zip.id" class="file-row">
    <button type="button" class="file-name" @click.stop="previewId = group.zip.id">
      {{ group.zip.original_name }}
    </button>
    <span class="file-actions">
      <ElButton link type="primary" @click.stop="downloadFile(group.zip)">下载</ElButton>
      <ElButton v-if="canEdit" link type="danger" :disabled="busy" @click.stop="removeFile(group.zip, true)">删除压缩包</ElButton>
    </span>
  </div>
  <div v-for="file in groups.loose" :key="file.id" class="file-row">
    <button type="button" class="file-name" @click.stop="downloadFile(file)">
      {{ kindLabel(file.file_kind) }} · {{ file.original_name }}
    </button>
    <ElButton v-if="canEdit" link type="danger" :disabled="busy" @click.stop="removeFile(file)">删除</ElButton>
  </div>
  <ElDialog
    :model-value="Boolean(preview)"
    width="min(520px, 94vw)"
    append-to-body
    @update:model-value="previewId = null"
  >
    <template #header>
      <span class="file-title">{{ preview?.zip.original_name || '压缩包' }}</span>
    </template>
    <template v-if="preview">
      <div v-for="file in preview.files" :key="file.id" class="file-row">
        <span class="drawer-readonly">{{ kindLabel(file.file_kind) }} · {{ file.original_name }}</span>
        <span class="file-actions">
          <ElButton link type="primary" @click.stop="downloadFile(file)">下载</ElButton>
          <ElButton v-if="canEdit" link type="danger" :disabled="busy" @click.stop="removeFile(file)">删除</ElButton>
        </span>
      </div>
      <p v-if="!preview.files.length" class="file-hint">这个压缩包里没有列出文件。</p>
    </template>
  </ElDialog>
</template>

<script>
import { ElButton, ElDialog, ElMessageBox, ElUpload } from 'element-plus'

import { notifyApiError } from '#/api/errors'
import { deleteDetectionFile, downloadDetectionFile, uploadDetectionFile } from '#/api/molecularDetection'
import { downloadBlob } from '#/utils/file-resource'
import { groupDetectionFiles, sequencingFiles } from './detectionFiles'

const FILE_KIND_LABELS = { abi: 'ABI', fast: 'fast', table: '表格', clc: 'CLC', other: '其他' }

export default {
  name: 'DetectionOrderFiles',
  components: { ElButton, ElDialog, ElUpload },
  props: {
    row: { type: Object, required: true },
    canEdit: Boolean,
  },
  emits: ['files-change'],
  data() {
    return { busy: false, previewId: null, disposed: false, active: true, sessionSeq: 0 }
  },
  computed: {
    groups() {
      return groupDetectionFiles(sequencingFiles(this.row.files))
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
      this.busy = false
    },
    kindLabel(kind) {
      return FILE_KIND_LABELS[kind] || kind || '文件'
    },
    async changeFiles(row, request, message) {
      const seq = this.sessionSeq
      if (this.disposed || !this.active || !row?.id || this.row !== row || !this.canEdit || this.busy) return
      this.busy = true
      try {
        const saved = await request()
        if (this.disposed || !this.active || seq !== this.sessionSeq || this.row !== row || saved?.id !== row.id) return
        this.$emit('files-change', { id: row.id, files: saved.files })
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
.file-title {
  margin: 0 0 8px;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 650;
  overflow-wrap: anywhere;
}
.file-hint {
  margin: 0;
  color: var(--el-text-color-secondary);
}
.file-row {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 6px;
}
.file-row > span {
  min-width: 0;
}
.file-actions {
  display: inline-flex;
  flex: none;
  gap: 4px;
  align-items: center;
}
.file-name {
  display: inline-block;
  max-width: 100%;
  min-width: 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  font: inherit;
  line-height: 1.4;
  text-align: left;
  white-space: normal;
  overflow-wrap: anywhere;
  cursor: pointer;
}
</style>
