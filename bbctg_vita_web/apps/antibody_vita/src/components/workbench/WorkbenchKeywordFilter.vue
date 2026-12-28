<script setup>
import { Refresh, Search, Tools } from '@element-plus/icons-vue'
import { ElButton, ElIcon, ElInput, ElOption, ElSelect } from 'element-plus'
import { onBeforeUnmount, onDeactivated, ref } from 'vue'

import ListFilterSelect from '#/components/ListFilterSelect.vue'
import { createLatestRequest } from '#/utils/latestRequest'

const keyword = defineModel({ type: String, default: '' })
const advanced = defineModel('advanced', { type: Boolean, default: false })
const props = defineProps({
  placeholder: { type: String, default: '' },
  title: { type: String, default: '' },
  advancedTitle: { type: String, default: '' },
  showKeyword: { type: Boolean, default: true },
  fields: { type: Array, default: () => [] },
  loadValues: Function,
})
const emit = defineEmits(['search', 'reset', 'field-change'])

const options = ref([])
const activeKey = ref('')
const loading = ref(false)
const failed = ref(false)
const optionTerm = ref('')
const request = createLatestRequest()

function closeOptions() {
  request.cancel()
  activeKey.value = ''
  options.value = []
  loading.value = false
  failed.value = false
  optionTerm.value = ''
}
onDeactivated(closeOptions)
onBeforeUnmount(closeOptions)

async function fetchOptions(key, term = '') {
  if (activeKey.value !== key) return
  const current = request.begin()
  optionTerm.value = term.trim()
  options.value = []
  failed.value = false
  loading.value = true
  try {
    const data = await props.loadValues(key, { keyword: optionTerm.value, limit: 200 })
    if (current()) options.value = (data.items || []).filter(item => item.value != null && item.value !== '')
  } catch {
    if (current()) failed.value = true
  } finally {
    if (current()) loading.value = false
  }
}

function toggleOptions(key, visible) {
  if (!visible) {
    if (activeKey.value === key) closeOptions()
    return
  }
  activeKey.value = key
  fetchOptions(key)
}

function searchOnEnter(event) {
  if (event.key === 'Enter' && !event.isComposing && event.keyCode !== 229) emit('search')
}

function pasteCodes(field, event) {
  if (field.kind !== 'codes') return
  const text = event.clipboardData?.getData('text/plain')
  if (!text || !/[\r\n\t]/.test(text)) return
  // 单行输入框会把多行单号直接拼在一起，先保留分隔符。
  event.preventDefault()
  const input = event.target
  input.setRangeText(text.trim().replace(/[\r\n\t]+/g, ','), input.selectionStart, input.selectionEnd, 'end')
  emit('field-change', field.key, input.value)
}
</script>

<template>
  <div class="filter-strip list-filter-controls" :class="{ 'has-fields': fields.length }">
    <ElInput
      v-if="showKeyword"
      v-model="keyword"
      class="filter-keyword"
      clearable
      :title="title || placeholder"
      :prefix-icon="Search"
      :placeholder="placeholder"
      :aria-label="placeholder"
      @keydown="searchOnEnter"
      @clear="$emit('search')"
    />
    <template v-for="field in fields" :key="field.key">
      <ElInput
        v-if="field.kind"
        class="quick-field"
        :class="field.class"
        :model-value="field.value"
        :placeholder="field.placeholder"
        :aria-label="field.label"
        :title="field.class ? field.placeholder : field.kind === 'codes' ? `${field.label}：单个按包含查询，多个用逗号、空格或换行分隔，按完整编号匹配` : `${field.label}：包含查询`"
        clearable
        @paste="pasteCodes(field, $event)"
        @update:model-value="$emit('field-change', field.key, $event)"
        @keydown="searchOnEnter"
        @clear="$emit('search')"
      />
      <ElSelect
        v-else-if="field.options?.length"
        class="quick-field"
        :class="field.class"
        :model-value="Array.isArray(field.value) ? (field.value[0] || '') : (field.value || '')"
        :placeholder="field.placeholder"
        :aria-label="field.label"
        :title="`${field.label}：下拉选择`"
        clearable
        @update:model-value="$emit('field-change', field.key, $event || '')"
        @change="$emit('search')"
        @clear="$emit('search')"
      >
        <ElOption
          v-for="item in field.options"
          :key="item"
          :label="item"
          :value="item"
        />
      </ElSelect>
      <ElSelect
        v-else-if="field.multiple"
        class="quick-field"
        :class="field.class"
        multiple
        collapse-tags
        collapse-tags-tooltip
        :max-collapse-tags="1"
        :model-value="Array.isArray(field.value) ? field.value : (field.value ? [field.value] : [])"
        :placeholder="field.placeholder"
        :aria-label="field.label"
        :title="`${field.label}：可多选，命中任一所选值`"
        clearable
        filterable
        @visible-change="toggleOptions(field.key, $event)"
        @update:model-value="$emit('field-change', field.key, $event)"
        @change="$emit('search')"
      >
        <ElOption
          v-for="item in activeKey === field.key ? options : []"
          :key="item.value" :label="item.label || String(item.value)" :value="item.value"
        />
      </ElSelect>
      <ListFilterSelect
        v-else
        class="quick-field"
        :class="field.class"
        :model-value="field.value"
        :placeholder="field.placeholder"
        :aria-label="field.label"
        :title="field.class ? field.placeholder : `${field.label}：右键多选`"
        clearable filterable remote remote-show-suffix
        :remote-method="term => fetchOptions(field.key, term)"
        :loading="activeKey === field.key && loading"
        @visible-change="toggleOptions(field.key, $event)"
        @update:model-value="$emit('field-change', field.key, $event)"
        @change="$emit('search')"
      >
        <!-- 远程下拉初次没有选项；提供空态后 Element Plus 才会在点开时触发 visible-change。 -->
        <template #empty>
          {{ loading ? '加载中…' : failed ? '加载失败，请重新展开' : optionTerm ? '无匹配项' : '暂无候选' }}
        </template>
        <ElOption
          v-for="item in activeKey === field.key ? options : []"
          :key="item.value" :label="item.label || String(item.value)" :value="item.value"
        />
      </ListFilterSelect>
    </template>
    <slot name="conditions" />
    <div class="filter-actions list-filter-actions">
      <button
        v-if="advancedTitle"
        type="button"
        class="list-advanced-trigger"
        :class="{ 'is-active': advanced }"
        :aria-expanded="advanced"
        :title="advancedTitle"
        @click="advanced = !advanced"
      >
        <ElIcon><Tools /></ElIcon>
      </button>
      <ElButton
        class="list-filter-action-button"
        type="primary"
        :icon="Search"
        title="右键清空筛选"
        @click="$emit('search')"
        @contextmenu.prevent="$emit('reset')"
      >查询</ElButton>
      <ElButton class="list-filter-action-button" :icon="Refresh" @click="$emit('reset')">重置</ElButton>
      <slot />
    </div>
  </div>
</template>

<style scoped>
.filter-actions {
  flex-wrap: wrap;
  max-width: 100%;
  margin-inline-start: auto;
}

.filter-keyword {
  width: min(320px, 100%);
}

.has-fields .filter-keyword {
  width: 184px;
}

.quick-field {
  width: 136px;
}

@media (max-width: 700px) {
  .has-fields .filter-keyword {
    width: 100%;
  }

  .quick-field {
    flex: 1 1 130px;
    min-width: 0;
  }
}
</style>
