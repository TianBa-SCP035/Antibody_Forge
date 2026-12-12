<template>
  <span v-if="group" class="synthesis-result-slot" :class="{ 'is-date': withDate }">
    <span v-if="withDate" class="date-result-text">{{ dateText }}</span>
    <span
      class="synthesis-result-buttons"
      :class="{ 'has-weather': weather }"
      @mousedown.stop
      @click.stop
      @dblclick.stop
    >
    <template v-if="group.view === 'split'">
      <el-button
        class="list-table-action-btn"
        :type="hasFile ? 'success' : 'primary'"
        :plain="!hasFile"
        :title="group.label"
        @click="onSplit"
      >
        {{ hasFile ? '查看' : '待上传' }}
      </el-button>
    </template>
    <template v-else-if="group.view === 'toggle'">
      <el-button
        v-for="entry in group.slots"
        :key="entry.kind"
        class="list-table-action-btn"
        :type="fileOf(entry.kind) ? 'success' : 'primary'"
        :plain="!fileOf(entry.kind)"
        :title="entry.label"
        @click="onToggle(entry)"
      >
        {{ fileOf(entry.kind) ? '查看' : '待上传' }}
      </el-button>
    </template>
    <template v-else>
      <el-button
        v-for="entry in group.slots"
        :key="entry.kind"
        class="list-table-action-btn"
        type="primary"
        plain
        :title="entry.label"
        @click="onOpen"
      >
        {{ entry.label }}
      </el-button>
    </template>
      <button
        v-if="weather"
        type="button"
        class="flow-weather"
        :class="weather === 'cloud' ? 'is-cloud' : 'is-sun'"
        :title="weather === 'cloud' ? '已要求重新检测' : '重新检测'"
        @click.stop="onWeather"
      >
        <el-icon><Cloudy v-if="weather === 'cloud'" /><Sunny v-else /></el-icon>
      </button>
    </span>
  </span>
</template>

<script>
import { Cloudy, Sunny } from '@element-plus/icons-vue'
import { ElButton, ElIcon } from 'element-plus'

export default {
  name: 'SynthesisResultButtons',
  components: { ElButton, ElIcon, Cloudy, Sunny },
  props: {
    row: { type: Object, required: true },
    group: { type: Object, default: null },
    withDate: { type: Boolean, default: false },
    date: { type: [String, Number], default: '' },
    weather: { type: String, default: '' },
  },
  emits: ['split', 'toggle', 'open', 'weather'],
  computed: {
    dateText() {
      return this.date == null ? '' : String(this.date).trim()
    },
    hasFile() {
      return (this.group?.slots || []).some((entry) => this.fileOf(entry.kind))
    },
  },
  methods: {
    fileOf(kind) {
      return this.row?.[`${kind}_file`] || null
    },
    onSplit() {
      this.$emit('split', this.row, this.group)
    },
    onToggle(entry) {
      this.$emit('toggle', this.row, this.group, entry)
    },
    onOpen() {
      this.$emit('open', this.row, this.group)
    },
    onWeather() {
      this.$emit('weather')
    },
  },
}
</script>

<style scoped>
.synthesis-result-slot {
  display: inline-flex;
  flex: none;
  align-items: center;
  max-width: 100%;
}
.synthesis-result-buttons {
  position: relative;
  display: inline-flex;
  flex: none;
  gap: 4px;
  align-items: center;
}
.synthesis-result-buttons.has-weather {
  padding: 16px 16px 0 0;
}
.flow-weather {
  position: absolute;
  top: 0;
  right: -4px;
  z-index: 4;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 21px;
  height: 21px;
  padding: 0;
  color: var(--el-color-warning-dark-2);
  cursor: pointer;
  background: var(--el-color-warning-light-7);
  border: 0;
  border-radius: 50%;
  box-shadow: 0 0 0 2px var(--el-color-warning);
  line-height: 1;
}
.flow-weather.is-cloud {
  color: var(--el-color-white);
  background: var(--el-text-color-secondary);
  box-shadow: 0 0 0 2px var(--el-text-color-primary);
}
.flow-weather :deep(.el-icon) {
  font-size: 16px;
}
.synthesis-result-slot.is-date {
  gap: 6px;
  justify-content: center;
  vertical-align: middle;
}
.date-result-text {
  flex: none;
  min-width: 84px;
  line-height: 1.2;
  white-space: nowrap;
}
/* 只缩这一处结果蓝框，不改全局 list-table-action-btn。高度、字号、左右内边距、最小宽都是原来的三分之二。 */
.synthesis-result-buttons :deep(.el-button.list-table-action-btn) {
  height: 21px;
  min-height: 21px;
  min-width: 40px;
  padding: 0 7px;
  font-size: 9px;
  line-height: 1;
}
.synthesis-result-slot.is-date :deep(.el-button.list-table-action-btn) {
  height: 17px;
  min-height: 17px;
  min-width: 43px;
  padding: 0 5px;
  font-size: 9px;
  line-height: 1;
}
</style>
