<template>
  <el-popover
    v-if="activated"
    v-model:visible="visible"
    placement="right"
    trigger="click"
    transition="el-zoom-in-left"
    :width="popoverWidth"
    :disabled="!editable"
    :teleported="true"
    @hide="scheduleDeactivate"
  >
    <div class="workbench-status-option-list">
      <button
        v-for="item in options"
        :key="item"
        type="button"
        class="workbench-status-option"
        :class="{ 'is-current': isChosen(item) }"
        @click.stop="choose(item)"
      >
        {{ item }}
      </button>
    </div>
    <template #reference>
      <span v-if="multiple" class="workbench-status-tags" :class="{ 'is-editable': editable }" @click.stop>
        <el-tag
          v-for="item in selectedItems"
          :key="item"
          class="list-status-tag workbench-status-tag"
          :class="[tagClass, toneClassOf(item)]"
          :type="tagTypeOf(item)"
          effect="plain"
          disable-transitions
        >
          {{ item }}
        </el-tag>
        <el-tag
          v-if="!selectedItems.length"
          class="list-status-tag workbench-status-tag"
          type="info"
          effect="plain"
          disable-transitions
        >
          —
        </el-tag>
      </span>
      <el-tag
        v-else
        class="list-status-tag workbench-status-tag"
        :class="[tagClass, toneClass, { 'is-editable': editable }]"
        :type="tagType"
        effect="plain"
        disable-transitions
        @click.stop
      >
        {{ displayValue }}
      </el-tag>
    </template>
  </el-popover>
  <span
    v-else-if="multiple"
    class="workbench-status-tags"
    :class="{ 'is-editable': editable }"
    @click.stop="activateAndOpen"
  >
    <el-tag
      v-for="item in selectedItems"
      :key="item"
      class="list-status-tag workbench-status-tag"
      :class="[tagClass, toneClassOf(item)]"
      :type="tagTypeOf(item)"
      effect="plain"
      disable-transitions
    >
      {{ item }}
    </el-tag>
    <el-tag
      v-if="!selectedItems.length"
      class="list-status-tag workbench-status-tag"
      type="info"
      effect="plain"
      disable-transitions
    >
      —
    </el-tag>
  </span>
  <el-tag
    v-else
    class="list-status-tag workbench-status-tag"
    :class="[tagClass, toneClass, { 'is-editable': editable }]"
    :type="tagType"
    effect="plain"
    disable-transitions
    @click.stop="activateAndOpen"
  >
    {{ displayValue }}
  </el-tag>
</template>

<script>
import { ElPopover, ElTag } from 'element-plus'

const EL_TAG_TYPES = ['primary', 'success', 'info', 'warning', 'danger']

export default {
  name: 'WorkbenchStatusEditor',
  components: { ElPopover, ElTag },
  props: {
    value: { type: [String, Number, Array], default: '' },
    options: { type: Array, default: () => [] },
    type: { type: String, default: 'info' },
    tones: { type: Object, default: () => ({}) },
    tagClass: { type: String, default: '' },
    editable: { type: Boolean, default: false },
    multiple: { type: Boolean, default: false },
    emitSame: { type: Boolean, default: false },
  },
  emits: ['change', 'locked'],
  data() {
    return { activated: false, visible: false, deactivateTimer: 0 }
  },
  computed: {
    displayValue() {
      return String(this.value ?? '').trim() || '—'
    },
    popoverWidth() {
      return this.multiple ? 148 : 132
    },
    selectedItems() {
      const raw = Array.isArray(this.value) ? this.value : String(this.value ?? '').split(',')
      const values = raw.map((item) => String(item).trim()).filter(Boolean)
      if (!this.options.length) return values
      const chosen = new Set(values)
      return this.options.filter((item) => chosen.has(item))
    },
    // el-tag 只认 5 种 type，其余色调（如 library）走 status-tone-* 样式。
    tagType() {
      return EL_TAG_TYPES.includes(this.type) ? this.type : 'info'
    },
    toneClass() {
      return EL_TAG_TYPES.includes(this.type) ? '' : `status-tone-${this.type}`
    },
  },
  watch: {
    editable(value) {
      if (!value) this.visible = false
    },
    visible(value) {
      if (!value) this.scheduleDeactivate()
    },
  },
  beforeUnmount() {
    if (this.deactivateTimer) clearTimeout(this.deactivateTimer)
  },
  methods: {
    activateAndOpen() {
      if (!this.editable) {
        this.$emit('locked')
        return
      }
      if (this.deactivateTimer) {
        clearTimeout(this.deactivateTimer)
        this.deactivateTimer = 0
      }
      this.activated = true
      this.$nextTick(() => {
        this.visible = true
      })
    },
    scheduleDeactivate() {
      if (this.deactivateTimer) clearTimeout(this.deactivateTimer)
      // 等 popover 退场动画结束后再卸载，避免残留 Popper / 选项 DOM
      this.deactivateTimer = window.setTimeout(() => {
        this.deactivateTimer = 0
        if (!this.visible) this.activated = false
      }, 220)
    },
    isChosen(item) {
      return this.multiple ? this.selectedItems.includes(item) : item === this.value
    },
    toneOf(item) {
      return this.tones?.[item] || this.type || 'info'
    },
    tagTypeOf(item) {
      const tone = this.toneOf(item)
      return EL_TAG_TYPES.includes(tone) ? tone : 'info'
    },
    toneClassOf(item) {
      const tone = this.toneOf(item)
      return EL_TAG_TYPES.includes(tone) ? '' : `status-tone-${tone}`
    },
    choose(value) {
      if (!this.multiple) {
        this.visible = false
        if (this.emitSame || value !== this.value) this.$emit('change', value)
        return
      }
      const selected = this.selectedItems
      const next = selected.includes(value)
        ? selected.filter((item) => item !== value)
        : this.options.filter((item) => item === value || selected.includes(item))
      this.$emit('change', next)
    },
  },
}
</script>

<style>
.workbench-status-tag.is-editable,
.workbench-status-tags.is-editable {
  cursor: pointer;
}
.workbench-status-tags {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 4px;
  max-width: 100%;
}
.el-tag.workbench-status-tag.status-tone-king {
  --el-tag-text-color: var(--vita-king-text);
  --el-tag-bg-color: var(--vita-king-bg);
  --el-tag-border-color: var(--vita-king-border);
  color: var(--vita-king-text);
  background-color: var(--vita-king-bg);
  border-color: var(--vita-king-border);
}
.el-tag.workbench-status-tag.status-tone-library {
  --el-tag-text-color: var(--vita-library-text);
  --el-tag-bg-color: var(--el-fill-color-blank);
  --el-tag-border-color: var(--vita-library-border);
  color: var(--vita-library-text);
  background-color: var(--el-fill-color-blank);
  border-color: var(--vita-library-border);
}
.workbench-status-option-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 2px;
}
.workbench-status-option {
  width: 100%;
  padding: 7px 10px;
  border: 0;
  border-radius: var(--list-inner-radius);
  background: transparent;
  color: var(--el-text-color-regular);
  font: inherit;
  line-height: 18px;
  text-align: left;
  cursor: pointer;
  transition: background-color .16s ease, color .16s ease;
}
.workbench-status-option:hover,
.workbench-status-option.is-current {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
}
.workbench-status-option.is-current {
  font-weight: 600;
}
</style>
