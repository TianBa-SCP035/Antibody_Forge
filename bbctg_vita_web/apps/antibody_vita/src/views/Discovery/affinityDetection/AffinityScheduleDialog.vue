<script setup>
import { computed, ref } from 'vue'
import {
  ElButton, ElDatePicker, ElDialog, ElForm, ElFormItem, ElInput, ElMessage,
  ElOption, ElRadio, ElRadioGroup, ElSelect, ElTimePicker,
} from 'element-plus'

import { saveAffinitySchedule } from '#/api/discoveryAffinityDetection'
import { notifyApiError } from '#/api/errors'

const props = defineProps({
  statusOptions: { type: Array, required: true },
  hiddenStatuses: { type: Set, required: true },
})
const emit = defineEmits(['confirm'])
const visible = ref(false)
const saving = ref(false)
const draft = ref({})
const initialProjectStatus = ref('')
let currentRow
const ownerOptions = [
  '李紫燕', '徐佳乐', '都璐珩', '黄志诚', '王磊', '李天懿',
  '刘盼盼', '申钰', '谢名姣', '赵翊彤', '杨芯怡',
]
const fields = [
  { key: 'experiment_owner', label: '实验负责人', options: ownerOptions, filterable: true, multiple: true },
  { key: 'experimenter', label: '实验人员', options: ownerOptions, filterable: true, multiple: true },
  { key: 'notebook_no', label: '记录本号', maxlength: 128 },
  {
    key: 'experiment_project_category',
    label: '实验项目分类',
    options: ['T200', '8K', 'Fortebio', 'Carterra', '体外活性', 'Gator'],
    filterable: true,
  },
  { key: 'project_status', label: '项目状态', options: props.statusOptions },
]

const duration = computed(() => {
  const { startDate, startTime, endDate, endTime } = draft.value
  if (!startDate || !startTime || !endDate || !endTime) return null
  const minutes = (Date.parse(`${endDate}T${endTime}`) - Date.parse(`${startDate}T${startTime}`)) / 60000
  return Number((minutes / 60).toFixed(2))
})

function open(row) {
  currentRow = row
  const projectStatus = row.project_status ?? ''
  initialProjectStatus.value = props.hiddenStatuses.has(projectStatus.trim()) ? '' : projectStatus
  const [startDate, startTime] = (row.started_at || '').split(/[ T]/)
  const [endDate, endTime] = (row.ended_at || '').split(/[ T]/)
  draft.value = {
    ...Object.fromEntries(fields.map(({ key, multiple }) => [
      key, multiple ? (row[key] ?? '').split('、').filter(Boolean) : row[key] ?? '',
    ])),
    project_status: initialProjectStatus.value,
    startDate, startTime: startTime?.slice(0, 5),
    endDate, endTime: endTime?.slice(0, 5),
    repeat: row.repeat ?? false,
    remark: row.remark ?? '',
  }
  visible.value = true
}

async function confirm() {
  if (saving.value || !visible.value) return
  const { startDate, startTime, endDate, endTime, project_status, ...values } = draft.value
  if (duration.value === null && (startDate || startTime || endDate || endTime)) {
    ElMessage.warning('请完整选择实验开始和结束的日期、时间')
    return
  }
  if (duration.value !== null && !(duration.value > 0)) {
    ElMessage.warning('结束时间须晚于开始时间')
    return
  }
  saving.value = true
  try {
    const saved = await saveAffinitySchedule({
      id: currentRow.id,
      version: currentRow.version,
      ...Object.fromEntries(fields.filter(({ key }) => key !== 'project_status').map(({ key, multiple }) => [
        key, (multiple ? values[key].join('、') : values[key]) || null,
      ])),
      ...((project_status || '') !== initialProjectStatus.value ? { project_status: project_status || null } : {}),
      remark: values.remark || null,
      repeat: values.repeat,
      started_at: startDate ? `${startDate} ${startTime}` : null,
      ended_at: endDate ? `${endDate} ${endTime}` : null,
    })
    emit('confirm', currentRow, saved)
    visible.value = false
  } catch (error) {
    notifyApiError(error, { fallback: '排班保存失败' })
  } finally {
    saving.value = false
  }
}

defineExpose({ open })
</script>

<template>
  <ElDialog
    v-model="visible"
    title="实验安排"
    width="min(1240px, 96vw)"
    align-center
    destroy-on-close
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
  >
    <ElForm :disabled="saving" class="schedule-form" label-width="112px" label-suffix="：" @submit.prevent="confirm">
      <ElFormItem label="实验时间" class="wide">
        <div class="time-range">
          <div class="time-pair">
            <ElDatePicker v-model="draft.startDate" value-format="YYYY-MM-DD" placeholder="yyyy-MM-dd" aria-label="开始日期" />
            <ElTimePicker v-model="draft.startTime" format="HH:mm" value-format="HH:mm" placeholder="请选择开始时间" />
          </div>
          <div class="time-pair">
            <ElDatePicker v-model="draft.endDate" value-format="YYYY-MM-DD" placeholder="yyyy-MM-dd" aria-label="结束日期" />
            <ElTimePicker v-model="draft.endTime" format="HH:mm" value-format="HH:mm" placeholder="请选择结束时间" />
          </div>
          <span class="duration" aria-live="polite">预计时长：{{ duration > 0 ? duration : '—' }} h</span>
        </div>
      </ElFormItem>
      <ElFormItem v-for="field in fields" :key="field.key" :label="field.label">
        <ElSelect
          v-if="field.options"
          v-model="draft[field.key]"
          :filterable="field.filterable"
          :multiple="field.multiple"
          :collapse-tags="field.multiple"
          :collapse-tags-tooltip="field.multiple"
          placeholder="请选择"
          no-data-text="暂无可选项"
          clearable
        >
          <ElOption v-if="!field.multiple && field.options.length" label="请选择" value="" />
          <ElOption
            v-if="field.key === 'project_status' && initialProjectStatus && !field.options.includes(initialProjectStatus)"
            :label="initialProjectStatus"
            :value="initialProjectStatus"
          />
          <ElOption v-for="option in field.options" :key="option" :label="option" :value="option" />
        </ElSelect>
        <ElInput v-else v-model="draft[field.key]" :maxlength="field.maxlength || 255" />
      </ElFormItem>
      <ElFormItem label="是否重复" class="wide">
        <ElRadioGroup v-model="draft.repeat">
          <ElRadio :value="true">是</ElRadio>
          <ElRadio :value="false">否</ElRadio>
        </ElRadioGroup>
      </ElFormItem>
      <ElFormItem label="备注" class="wide">
        <ElInput v-model="draft.remark" maxlength="10000" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="confirm">确定</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.schedule-form {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  max-height: 65vh;
  padding-right: 6px;
  overflow-y: auto;
}

.schedule-form .el-form-item {
  min-width: 0;
  margin: 0;
}

.wide {
  grid-column: 1 / -1;
}

.time-range {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr)) auto;
  gap: 12px 24px;
  align-items: center;
  width: 100%;
}

.time-pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.time-pair :deep(.el-date-editor) {
  width: 100%;
  min-width: 0;
}

.duration {
  min-width: 150px;
  color: var(--el-text-color-regular);
}

@media (max-width: 1050px) {
  .time-range {
    grid-template-columns: 1fr;
  }

  .schedule-form {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .schedule-form {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 520px) {
  .time-pair {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
