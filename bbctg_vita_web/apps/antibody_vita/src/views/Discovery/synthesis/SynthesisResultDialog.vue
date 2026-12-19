<template>
  <el-dialog
    :model-value="modelValue"
    :title="title"
    width="min(920px, 94vw)"
    append-to-body
    destroy-on-close
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <div v-loading="loading" class="synthesis-result">
      <p v-if="headline" class="synthesis-result-title">{{ headline }}</p>
      <div class="synthesis-result-body">
        <div class="synthesis-result-list" :class="{ 'is-bulk': bulkDrop }">
          <section
            v-for="entry in slots"
            :key="entry.kind"
            class="synthesis-result-slot"
            :class="{ 'is-bulk': entry.kind === 'affinity_bulk' }"
          >
            <div class="synthesis-result-head">
              <div>
                <strong>{{ entry.label }}</strong>
                <p class="synthesis-result-hint">{{ canManage ? entry.hint : '点文件名在这里预览，旁边可以下载。' }}</p>
              </div>
              <div v-if="canManage && entry.kind !== 'affinity_bulk'" class="synthesis-result-uploads">
                <el-upload
                  :show-file-list="false"
                  multiple
                  :disabled="loading || removing || uploading || !row?.id"
                  :accept="entry.accept || undefined"
                  :before-upload="(file) => checkFormat(file, entry)"
                  :http-request="(options) => upload(options, entry.kind)"
                >
                  <el-button size="small" type="primary" :loading="uploading">上传文件</el-button>
                </el-upload>
                <el-button v-if="entry.directory" size="small" :disabled="loading || removing || uploading || !row?.id" @click="pickDirectory(entry.kind)">
                  上传文件夹
                </el-button>
              </div>
            </div>
            <div
              v-if="canManage && entry.kind === 'affinity_bulk'"
              class="synthesis-result-drop-wrap"
              :class="{ 'is-empty': !filesOf(entry).length && !loading }"
            >
              <button
                type="button"
                class="synthesis-result-drop"
                :class="{ 'is-over': dropOver }"
                :disabled="loading || removing || uploading || !row?.id"
                @click="pickBulkFile(entry.kind)"
                @dragenter.prevent="onBulkDragEnter"
                @dragover.prevent="onBulkDragOver"
                @dragleave.prevent="onBulkDragLeave"
                @drop.prevent="onBulkDrop($event, entry)"
                @dragend="resetBulkDrop"
              >
                <el-icon class="synthesis-result-drop-icon"><UploadFilled /></el-icon>
                <strong>{{ uploading ? '正在上传…' : '拖拽或点击上传' }}</strong>
                <span>格式不限，多份都留着</span>
              </button>
              <p v-if="!filesOf(entry).length && !loading" class="synthesis-result-hint">还没有文件。</p>
            </div>
            <p v-else-if="!filesOf(entry).length && !loading" class="synthesis-result-hint">还没有文件。</p>
            <div v-for="file in filesOf(entry)" :key="file.id" class="synthesis-result-row">
              <button
                type="button"
                class="synthesis-result-name"
                :class="{ 'is-active': previewFile?.id === file.id }"
                @click="previewFile = file"
              >
                {{ file.original_name }}
              </button>
              <span class="synthesis-result-actions">
                <button type="button" class="synthesis-result-link" @click="download(file)">下载</button>
                <button
                  v-if="canManage"
                  type="button"
                  class="synthesis-result-link is-danger"
                  :disabled="removing || uploading"
                  @click="remove(file)"
                >
                  删除
                </button>
              </span>
            </div>
          </section>
        </div>
        <div class="synthesis-result-view">
          <template v-if="previewFile">
            <div class="synthesis-result-view-head">
              <strong>{{ previewFile.original_name }}</strong>
              <button type="button" class="synthesis-result-link" @click="download(previewFile)">下载</button>
            </div>
            <FilePreviewer
              :key="previewFile.id"
              :source-url="previewUrl(previewFile)"
              :file-name="previewFile.original_name"
              :mime-type="previewFile.mime_type || ''"
              height="420px"
            />
          </template>
          <p v-else class="synthesis-result-hint">点文件名在这里预览。</p>
        </div>
      </div>
      <input
        ref="directoryInput"
        class="synthesis-result-directory"
        type="file"
        multiple
        webkitdirectory
        @change="onDirectory"
      />
      <input
        ref="bulkInput"
        class="synthesis-result-directory"
        type="file"
        multiple
        @change="onBulkPicked"
      />
    </div>
  </el-dialog>
</template>

<script>
import { UploadFilled } from '@element-plus/icons-vue'
import { ElButton, ElDialog, ElIcon, ElMessage, ElMessageBox, ElUpload } from 'element-plus'

import { notifyApiError } from '#/api/errors'
import {
  deleteSynthesisFile,
  downloadSynthesisFile,
  listSynthesisFiles,
  synthesisFilePreviewUrl,
  uploadSynthesisFile,
} from '#/api/discoverySynthesis'
import { FilePreviewer } from '#/components/file-preview'
import { downloadBlob } from '#/utils/file-resource'
import { slotShownKinds } from './synthesisColumns.js'

export default {
  name: 'SynthesisResultDialog',
  components: { ElButton, ElDialog, ElIcon, ElUpload, FilePreviewer, UploadFilled },
  props: {
    modelValue: { type: Boolean, default: false },
    row: { type: Object, default: null },
    canManage: { type: Boolean, default: false },
    title: { type: String, default: '' },
    slots: { type: Array, default: () => [] },
  },
  emits: ['update:modelValue', 'files'],
  data() {
    return {
      loading: false,
      removing: false,
      viewSeq: 0,
      uploading: false,
      pendingUploads: 0,
      files: [],
      previewFile: null,
      directoryKind: '',
      bulkKind: '',
      dropOver: false,
      dropDepth: 0,
      uploadChain: Promise.resolve(),
    }
  },
  computed: {
    visibleId() {
      return this.modelValue && this.row?.id
    },
    headline() {
      const row = this.row || {}
      return [row.target_name, row.order_no || row.synthesis_order_id || row.synthesis_code]
        .map((item) => String(item || '').trim())
        .filter(Boolean)
        .join(' · ')
    },
    bulkDrop() {
      return this.canManage && this.slots.some((entry) => entry.kind === 'affinity_bulk')
    },
  },
  watch: {
    slots() {
      this.previewFile = null
    },
    visibleId: { immediate: true, handler: 'open' },
  },
  beforeUnmount() {
    this.viewSeq++
  },
  methods: {
    filesOf(entry) {
      const kinds = new Set(slotShownKinds(entry))
      return this.files.filter((item) => kinds.has(item.file_kind))
    },
    previewUrl(file) {
      return synthesisFilePreviewUrl(file.id)
    },
    async open() {
      const seq = ++this.viewSeq
      const id = this.visibleId
      this.files = []
      this.directoryKind = ''
      this.bulkKind = ''
      this.previewFile = null
      this.resetBulkDrop()
      this.loading = false
      if (!id) return
      this.loading = true
      try {
        const saved = await listSynthesisFiles(id)
        if (seq === this.viewSeq && id === this.row?.id) this.applyFiles(saved)
      } catch (error) {
        if (seq === this.viewSeq) notifyApiError(error, { messages: { default: '结果文件加载失败' } })
      } finally {
        if (seq === this.viewSeq) this.loading = false
      }
    },
    applyFiles(saved) {
      const files = Array.isArray(saved) ? saved : (saved?.files || [])
      this.files = files
      this.$emit('files', {
        files,
        flow_positive_rate: saved?.flow_positive_rate || '',
        affinity_positive_rate: saved?.affinity_positive_rate || '',
      })
      if (this.previewFile && !files.some((item) => item.id === this.previewFile.id)) this.previewFile = null
    },
    checkFormat(file, entry) {
      if (!entry.accept || entry.accept.split(',').some((suffix) => file.name.toLowerCase().endsWith(suffix))) return true
      ElMessage.warning({ message: entry.hint, grouping: true })
      return false
    },
    upload(options, kind) {
      const rowId = this.row?.id
      const seq = this.viewSeq
      if (!this.canManage || this.loading || this.removing || !rowId || !kind) return Promise.resolve()
      this.pendingUploads += 1
      this.uploading = true
      const task = this.uploadChain.then(async () => {
        const saved = await uploadSynthesisFile(rowId, options.file, kind)
        if (seq === this.viewSeq && this.row?.id === rowId) this.applyFiles(saved)
        options.onSuccess?.(saved)
      }).catch((error) => {
        options.onError?.(error)
        notifyApiError(error, { messages: { default: '上传失败' } })
      }).finally(() => {
        this.pendingUploads -= 1
        this.uploading = this.pendingUploads > 0
      })
      this.uploadChain = task
      return task
    },
    pickDirectory(kind) {
      this.directoryKind = kind
      this.$refs.directoryInput?.click()
    },
    pickBulkFile(kind) {
      if (!this.canManage || this.loading || this.removing || this.uploading || !this.row?.id || kind !== 'affinity_bulk') return
      this.bulkKind = kind
      const input = this.$refs.bulkInput
      if (!input) return
      input.value = ''
      input.click()
    },
    onBulkPicked(event) {
      const files = [...(event.target.files || [])]
      event.target.value = ''
      if (files.length) this.sendBulkFiles(files, this.bulkKind)
    },
    resetBulkDrop() {
      this.dropOver = false
      this.dropDepth = 0
    },
    onBulkDragEnter() {
      if (!this.canManage || this.loading || this.removing || this.uploading || !this.row?.id) return
      this.dropDepth += 1
      this.dropOver = true
    },
    onBulkDragOver() {
      if (!this.canManage || this.loading || this.removing || this.uploading || !this.row?.id) return
      this.dropOver = true
    },
    onBulkDragLeave() {
      this.dropDepth = Math.max(0, this.dropDepth - 1)
      if (!this.dropDepth) this.dropOver = false
    },
    onBulkDrop(event, entry) {
      this.resetBulkDrop()
      if (!this.canManage || this.loading || this.removing || this.uploading || !this.row?.id) return
      const files = [...(event.dataTransfer?.files || [])]
      if (!files.length) {
        ElMessage.warning({ message: '请拖入文件', grouping: true })
        return
      }
      this.sendBulkFiles(files, entry?.kind)
    },
    sendBulkFiles(files, kind) {
      const entry = this.slots.find((slot) => slot.kind === kind)
      if (!entry || kind !== 'affinity_bulk' || !files.length) return
      for (const file of files) {
        if (!this.checkFormat(file, entry)) continue
        this.upload({ file }, kind)
      }
    },
    async onDirectory(event) {
      const picked = [...(event.target.files || [])]
      event.target.value = ''
      const kind = this.directoryKind
      const rowId = this.row?.id
      const seq = this.viewSeq
      if (!this.canManage || this.loading || this.removing || this.uploading || !rowId || !picked.length || !this.slots.some((slot) => slot.kind === kind && slot.directory)) return
      this.uploading = true
      let failed = 0
      let lastError = null
      try {
        for (const file of picked) {
          if (!file.size) continue
          try {
            const saved = await uploadSynthesisFile(rowId, file, kind)
            if (seq === this.viewSeq && this.row?.id === rowId) this.applyFiles(saved)
          } catch (error) {
            failed += 1
            lastError = error
          }
        }
      } finally {
        this.uploading = false
      }
      if (lastError) notifyApiError(lastError, { messages: { default: failed > 1 ? `${failed} 个文件没传上` : '上传失败' } })
    },
    async remove(file) {
      if (!this.canManage || !file?.id || this.removing || this.uploading) return
      const seq = this.viewSeq
      try {
        await ElMessageBox.confirm(`删除 ${file.original_name}？`, '删除文件', { type: 'warning' })
      } catch {
        return
      }
      if (!this.canManage || seq !== this.viewSeq || this.removing || this.uploading || !this.files.some((item) => item.id === file.id)) return
      this.removing = true
      try {
        const saved = await deleteSynthesisFile(file.id)
        if (seq === this.viewSeq) this.applyFiles(saved)
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        this.removing = false
      }
    },
    async download(file) {
      try {
        const blob = await downloadSynthesisFile(file.id)
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), file.original_name)
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载失败' } })
      }
    },
  },
}
</script>

<style scoped>
.synthesis-result {
  min-height: 280px;
}
.synthesis-result-title {
  margin: 0 0 12px;
  overflow-wrap: anywhere;
  font-weight: 600;
}
.synthesis-result-slot + .synthesis-result-slot {
  margin-top: 16px;
}
.synthesis-result-head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
}
.synthesis-result-uploads {
  display: flex;
  flex: none;
  gap: 8px;
}
.synthesis-result-hint {
  margin: 4px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.5;
}
.synthesis-result-body {
  display: grid;
  grid-template-columns: 320px minmax(0, 1fr);
  gap: 16px;
  min-height: 420px;
}
.synthesis-result-list,
.synthesis-result-view {
  min-width: 0;
}
.synthesis-result-list.is-bulk,
.synthesis-result-slot.is-bulk {
  display: flex;
  flex-direction: column;
  min-height: 420px;
}
.synthesis-result-drop-wrap {
  margin-top: 12px;
}
.synthesis-result-drop-wrap.is-empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: stretch;
  justify-content: center;
}
.synthesis-result-drop {
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  width: 100%;
  min-height: 128px;
  padding: 20px 16px;
  color: var(--el-color-primary);
  text-align: center;
  cursor: pointer;
  background: var(--el-color-primary-light-9);
  border: 1px dashed var(--el-color-primary-light-5);
  border-radius: var(--list-chip-radius);
}
.synthesis-result-drop:hover,
.synthesis-result-drop.is-over {
  background: var(--el-color-primary-light-8);
  border-color: var(--el-color-primary);
}
.synthesis-result-drop:disabled {
  cursor: not-allowed;
  opacity: 0.7;
}
.synthesis-result-drop strong {
  color: var(--el-color-primary);
  font-size: 18px;
  font-weight: 600;
  line-height: 1.4;
}
.synthesis-result-drop span {
  color: var(--el-text-color-secondary);
  font-size: 14px;
  line-height: 1.4;
}
.synthesis-result-drop-icon {
  margin-bottom: 4px;
  font-size: 28px;
}
.synthesis-result-view {
  padding-left: 16px;
  border-left: 1px solid var(--el-border-color-lighter);
}
.synthesis-result-row {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  justify-content: space-between;
  margin-top: 8px;
}
.synthesis-result-name,
.synthesis-result-link {
  padding: 0;
  color: var(--el-color-primary);
  font-size: 13px;
  line-height: 1.4;
  text-align: left;
  cursor: pointer;
  background: none;
  border: 0;
}
.synthesis-result-name {
  min-width: 0;
  word-break: break-all;
}
.synthesis-result-name.is-active {
  font-weight: 600;
  text-decoration: underline;
}
.synthesis-result-actions {
  display: inline-flex;
  flex: none;
  gap: 8px;
}
.synthesis-result-link.is-danger {
  color: var(--el-color-danger);
}
.synthesis-result-link:disabled {
  color: var(--el-text-color-disabled);
  cursor: not-allowed;
}
.synthesis-result-view-head {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 8px;
}
.synthesis-result-view-head strong {
  min-width: 0;
  overflow: hidden;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.synthesis-result-directory {
  display: none;
}
@media (max-width: 760px) {
  .synthesis-result-body {
    grid-template-columns: minmax(0, 1fr);
    min-height: 0;
  }
  .synthesis-result-list.is-bulk,
  .synthesis-result-slot.is-bulk {
    min-height: 280px;
  }
  .synthesis-result-view {
    padding: 12px 0 0;
    border-top: 1px solid var(--el-border-color-lighter);
    border-left: 0;
  }
}
</style>
