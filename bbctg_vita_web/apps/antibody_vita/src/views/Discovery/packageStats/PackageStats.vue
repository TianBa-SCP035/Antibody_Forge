<template>
  <div class="workbench-list-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <WorkbenchPageHeader
      title="分包统计"
      subtitle="任务每 30 分钟汇总，悬停可看更新时间。各阶段可能重叠，不能相加估算包数。"
      :summary="summaryText"
    />

    <WorkbenchStatusTiles
      class="package-tiles" :items="statusTiles" :stats="tileStats" :active="listQuery.view" @select="setView"
    />
    <WorkbenchKeywordFilter
      v-model="keyword"
      class="package-filters"
      placeholder="靶点或靶点编号"
      @search="search"
      @reset="reset"
    >
      <template #conditions>
        <ElSelect v-model="listQuery.mouse_type" class="filter-select" clearable :value-on-clear="''" aria-label="鼠型" placeholder="全部鼠型" @change="search">
          <ElOption v-for="item in mouseOptions" :key="item" :label="item" :value="item" />
        </ElSelect>
        <ElSelect v-model="listQuery.view" class="filter-select filter-view" aria-label="统计范围" @change="search">
          <ElOption label="全部统计" value="all" />
          <ElOption label="任一类有缺口" value="gap" />
          <ElOption label="人数据包缺口" value="human" />
          <ElOption label="人&猴数据包缺口" value="dual" />
          <ElOption label="需联动" value="linkage" />
          <ElOption label="待统计" value="pending" />
        </ElSelect>
        <ElSelect v-model="listQuery.project_status" class="filter-select filter-status" clearable :value-on-clear="''" aria-label="课题状态" placeholder="全部课题状态" @change="search">
          <ElOption v-for="item in projectStatuses" :key="item" :label="item" :value="item" />
        </ElSelect>
        <div class="package-sort">
          <ElSelect v-model="listQuery.sort_field" aria-label="排序字段" @change="changeSort">
            <template #prefix>排序</template>
            <ElOption v-for="item in sortOptions" :key="item.key" :label="item.label" :value="item.key" />
          </ElSelect>
          <ElButton
            :title="listQuery.sort_dir === 'desc' ? '切换为升序' : '切换为降序'"
            @click="toggleSortDirection"
          >{{ listQuery.sort_dir === 'desc' ? '↓ 降序' : '↑ 升序' }}</ElButton>
        </div>
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
      </template>
    </WorkbenchKeywordFilter>

    <WorkbenchTableCard
      :query="listQuery" :total="total" :page-sizes="pageSizes"
      @size-change="handleSizeChange" @current-change="!loadFailed && handleCurrentChange($event)"
    >
      <div ref="listTableBody" class="list-table-body">
        <ElTable
          v-loading="loading"
          :height="listTableHeight"
          :data="list"
          size="large"
          border
          stripe
          row-key="id"
          class="list-data-table"
          :header-cell-class-name="headerCellClassName"
          @header-click="onTableHeaderClick"
        >
          <ElTableColumn label="PM反馈，请在这里填写" fixed align="center" label-class-name="pm-feedback-group">
            <ElTableColumn column-key="expedite" label="催加急" width="88" align="center">
              <template #header><WorkbenchHeaderLabel label="催加急" v-bind="headerMenuStates.expedite || {}" /></template>
              <template #default="{ row }">
                <span
                  class="expedite-mark"
                  :data-checked="row.expedite ? '1' : '0'"
                  :aria-label="row.expedite ? '已勾选催加急' : '未勾选催加急'"
                >{{ row.expedite ? '✓' : '' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn column-key="immune_reopen" label="没有功能抗体需要开免疫" width="220" label-class-name="pm-reopen">
              <template #header><WorkbenchHeaderLabel label="没有功能抗体需要开免疫" v-bind="headerMenuStates.immune_reopen || {}" /></template>
              <template #default="{ row }">
                <span v-if="row.immune_reopen" class="immune-reopen">{{ row.immune_reopen }}</span>
                <span v-else class="cell-caption">—</span>
              </template>
            </ElTableColumn>
            <ElTableColumn column-key="files" label="材料信息" width="200">
              <template #header><WorkbenchHeaderLabel label="材料信息" v-bind="headerMenuStates.files || {}" /></template>
              <template #default="{ row }">
                <div class="material-files">
                  <div v-for="file in (row.files || [])" :key="file.id" class="material-file">
                    <ElButton link type="primary" class="material-name" @click="downloadMaterial(file)">{{ file.original_name }}</ElButton>
                    <ElButton
                      v-if="canMaterial"
                      link
                      type="danger"
                      :disabled="materialBusy.has(row.id)"
                      @click="deleteMaterial(row, file)"
                    >删除</ElButton>
                  </div>
                  <span v-if="!(row.files || []).length && !canMaterial" class="cell-caption">—</span>
                  <label v-if="canMaterial" class="material-upload">
                    上传
                    <input
                      type="file"
                      multiple
                      hidden
                      :disabled="materialBusy.has(row.id)"
                      @change="uploadMaterial(row, $event)"
                    >
                  </label>
                </div>
              </template>
            </ElTableColumn>
            <ElTableColumn column-key="handler" label="处理人" width="148" align="center">
              <template #header><WorkbenchHeaderLabel label="处理人" v-bind="headerMenuStates.handler || {}" /></template>
              <template #default="{ row }">
                <ElSelect
                  v-if="canFill"
                  :key="row.id + '-' + handlerTick"
                  class="handler-select"
                  :model-value="row.handler || ''"
                  clearable
                  :value-on-clear="''"
                  size="small"
                  placeholder="未填"
                  aria-label="处理人"
                  :disabled="savingHandler.has(row.id)"
                  @change="saveHandler(row, $event)"
                >
                  <ElOption v-for="item in handlerOptions" :key="item" :label="item" :value="item" />
                </ElSelect>
                <span v-else>{{ row.handler || '—' }}</span>
              </template>
            </ElTableColumn>
          </ElTableColumn>
          <ElTableColumn column-key="name" label="靶点" width="176" fixed>
            <template #header>
              <span class="target-head">
                <button type="button" class="target-head-filter" @mousedown.stop @click.stop="openHeaderMenu('name', $event.currentTarget.closest('th'))">
                  <WorkbenchHeaderLabel label="靶点" v-bind="headerMenuStates.name || {}" />
                </button>
                <button type="button" class="target-head-filter" @mousedown.stop @click.stop="openHeaderMenu('target_type', $event.currentTarget.closest('th'))">
                  <WorkbenchHeaderLabel label="靶点类型" v-bind="headerMenuStates.target_type || {}" />
                </button>
              </span>
            </template>
            <template #default="{ row }">
              <div class="target-heading">
                <span class="target-name">{{ row.name }}</span>
                <ElTag
                  v-if="row.target_type"
                  :class="row.target_type.includes('分泌') ? 'target-tone-secreted' : 'target-tone-cell'"
                  size="small"
                  effect="plain"
                >{{ row.target_type }}</ElTag>
              </div>
              <div class="cell-caption">{{ row.snum }}</div>
            </template>
          </ElTableColumn>
          <ElTableColumn column-key="mouse_type" label="鼠型" width="64" align="center" fixed>
            <template #header><WorkbenchHeaderLabel label="鼠型" v-bind="headerMenuStates.mouse_type || {}" /></template>
            <template #default="{ row }"><span class="mouse-tag" :data-type="row.mouse_type">{{ row.mouse_type }}</span></template>
          </ElTableColumn>
          <ElTableColumn label="结合克隆数" align="center">
            <ElTableColumn column-key="human_binding_clone_count" label="人" width="60" align="center">
              <template #header><WorkbenchHeaderLabel label="人" v-bind="headerMenuStates.human_binding_clone_count || {}" /></template>
              <template #default="{ row }">{{ countText(row, 'human_binding_clone_count') }}</template>
            </ElTableColumn>
            <ElTableColumn column-key="human_monkey_binding_clone_count" label="人&猴" width="68" align="center">
              <template #header><WorkbenchHeaderLabel label="人&猴" v-bind="headerMenuStates.human_monkey_binding_clone_count || {}" /></template>
              <template #default="{ row }">{{ countText(row, 'human_monkey_binding_clone_count') }}</template>
            </ElTableColumn>
          </ElTableColumn>
          <ElTableColumn label="人数据包" align="center" label-class-name="pkg-human">
            <ElTableColumn column-key="human_existing_package_count" label="现有" width="56" align="center">
              <template #header><WorkbenchHeaderLabel label="现有" v-bind="headerMenuStates.human_existing_package_count || {}" /></template>
              <template #default="{ row }">{{ countText(row, 'human_existing_package_count') }}</template>
            </ElTableColumn>
            <ElTableColumn column-key="human_expected_package_count" label="预期" prop="human_expected_package_count" width="56" align="center">
              <template #header><WorkbenchHeaderLabel label="预期" v-bind="headerMenuStates.human_expected_package_count || {}" /></template>
            </ElTableColumn>
            <ElTableColumn column-key="human_package_gap" label="缺口" width="56" align="center">
              <template #header><WorkbenchHeaderLabel label="缺口" v-bind="headerMenuStates.human_package_gap || {}" /></template>
              <template #default="{ row }">
                <span v-if="row.counts_confirmed" class="gap-value" :class="gapClass(row.human_package_gap)">{{ row.human_package_gap }}</span>
                <span v-else class="cell-caption">—</span>
              </template>
            </ElTableColumn>
          </ElTableColumn>
          <ElTableColumn label="人&猴数据包" align="center" label-class-name="pkg-dual">
            <ElTableColumn column-key="human_monkey_existing_package_count" label="现有" width="56" align="center">
              <template #header><WorkbenchHeaderLabel label="现有" v-bind="headerMenuStates.human_monkey_existing_package_count || {}" /></template>
              <template #default="{ row }">{{ countText(row, 'human_monkey_existing_package_count') }}</template>
            </ElTableColumn>
            <ElTableColumn column-key="human_monkey_expected_package_count" label="预期" prop="human_monkey_expected_package_count" width="56" align="center">
              <template #header><WorkbenchHeaderLabel label="预期" v-bind="headerMenuStates.human_monkey_expected_package_count || {}" /></template>
            </ElTableColumn>
            <ElTableColumn column-key="human_monkey_package_gap" label="缺口" width="56" align="center">
              <template #header><WorkbenchHeaderLabel label="缺口" v-bind="headerMenuStates.human_monkey_package_gap || {}" /></template>
              <template #default="{ row }">
                <span v-if="row.counts_confirmed" class="gap-value" :class="gapClass(row.human_monkey_package_gap)">{{ row.human_monkey_package_gap }}</span>
                <span v-else class="cell-caption">—</span>
              </template>
            </ElTableColumn>
          </ElTableColumn>
          <ElTableColumn column-key="immune_info" label="进行中免疫" width="151">
            <template #header><WorkbenchHeaderLabel label="进行中免疫" v-bind="headerMenuStates.immune_info || {}" /></template>
            <template #default="{ row }">
              <div v-if="row.immune_info?.total" class="immune-info" :title="progressTimestamp(row)">
                <span class="immune-total">共 {{ row.immune_info.total }} 项</span>
                <ElTag
                  v-for="item in row.immune_info.statuses"
                  :key="item.status"
                  :type="getSerumProjectStatusTagType(item.status)"
                  size="small"
                  effect="plain"
                >
                  {{ item.status }} × {{ item.count }}
                </ElTag>
              </div>
              <span v-else class="cell-caption" :title="progressTimestamp(row)">{{ row.progress_updated_at ? '—' : '待更新' }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn column-key="one_run_info" label="上机任务" width="182">
            <template #header><WorkbenchHeaderLabel label="上机任务" v-bind="headerMenuStates.one_run_info || {}" /></template>
            <template #default="{ row }">
              <div v-if="row.one_run_info?.total" class="run-info" :title="runTimestamp(row)">
                <ElButton link type="primary" class="run-link" :loading="loadingRunId === row.id" @click="loadRuns(row)">
                  上机任务 {{ row.one_run_info.total }} 条 ›
                </ElButton>
                <div v-if="row.one_run_info.latest_beacon" class="run-date">
                  <span>最近 Beacon</span>{{ row.one_run_info.latest_beacon }}
                </div>
                <div v-if="row.one_run_info.latest_gm" class="run-date">
                  <span>最近测序</span>{{ row.one_run_info.latest_gm }}
                </div>
                <div v-if="row.one_run_info.highlight" class="run-highlight">
                  <ElTag :type="runTone(row.one_run_info.highlight.status)" size="small" effect="plain">
                    {{ row.one_run_info.highlight.status }} × {{ row.one_run_info.highlight.count }}
                  </ElTag>
                  <span v-if="row.one_run_info.statuses.length > 1" class="cell-caption">+{{ row.one_run_info.statuses.length - 1 }} 种</span>
                </div>
              </div>
              <span v-else class="cell-caption" :title="runTimestamp(row)">{{ row.one_run_updated_at ? '—' : '待更新' }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn column-key="production_info" label="转染、检测与合成" width="138" align="center">
            <template #header><WorkbenchHeaderLabel label="转染、检测与合成" v-bind="headerMenuStates.production_info || {}" /></template>
            <template #default="{ row }">
              <div v-if="row.production_info?.total" class="stage-counts" :title="progressTimestamp(row)">
                <div v-for="item in row.production_info.statuses" :key="item.status">
                  <span>{{ item.status }}</span><strong>{{ item.count }}</strong>
                </div>
              </div>
              <span v-else class="cell-caption" :title="progressTimestamp(row)">{{ row.progress_updated_at ? '—' : '待更新' }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn column-key="affinity_info" label="亲和力" width="110" align="center">
            <template #header><WorkbenchHeaderLabel label="亲和力" v-bind="headerMenuStates.affinity_info || {}" /></template>
            <template #default="{ row }">
              <div v-if="row.affinity_info?.total" class="stage-counts" :title="progressTimestamp(row)">
                <div v-for="item in row.affinity_info.statuses" :key="item.status">
                  <span>{{ item.status === '亲和力待检测' ? '待检测' : '检测中' }}</span><strong>{{ item.count }}</strong>
                </div>
              </div>
              <span v-else class="cell-caption" :title="progressTimestamp(row)">{{ row.progress_updated_at ? '—' : '待更新' }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn v-if="canFill" label="操作" width="148" fixed="right" align="center" class-name="action-column-cell">
            <template #default="{ row }">
              <div class="package-actions">
                <ElButton class="list-table-action-btn" type="primary" plain :disabled="refreshing.has(row.id) || savingHandler.has(row.id)" @click="edit(row)">编辑</ElButton>
                <ElButton v-if="canEdit" class="list-table-action-btn" :disabled="savingHandler.has(row.id)" :loading="refreshing.has(row.id)" aria-label="刷新统计" @click="refresh(row)">
                  <span v-if="!refreshing.has(row.id)">刷新</span>
                </ElButton>
              </div>
            </template>
          </ElTableColumn>
          <template #empty>
            <template v-if="loadFailed">
              统计加载失败，<ElButton link type="primary" @click="getList()">重试</ElButton>
            </template>
            <span v-else-if="!loading">当前筛选条件下没有匹配的组合</span>
          </template>
        </ElTable>
      </div>
    </WorkbenchTableCard>
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />

    <WorkbenchDrawer
      v-if="runRow"
      :model-value="true"
      :row="runRow"
      :navigation="false"
      :title="`上机任务 · ${runRow.name} · ${runRow.mouse_type}`"
      :meta="`${runRow.snum} · 实时查询 ${runDetail.total} 条，列表汇总 ${runRow.one_run_info.total} 条，按最近上机日期排序`"
      size="min(1160px, 96vw)"
      @update:model-value="closeRuns"
    >
      <template #before-fields>
        <div class="run-statuses">
          <ElTag v-for="item in runDetail.statuses" :key="item.status" :type="runTone(item.status)" effect="plain">
            {{ item.status }} × {{ item.count }}
          </ElTag>
        </div>
        <ElTable :data="runDetail.tasks" row-key="id" border stripe max-height="70vh">
          <ElTableColumn prop="id" label="任务 ID" width="84" fixed />
          <ElTableColumn label="Beacon 上机" width="120">
            <template #default="{ row }">{{ row.beacon_dates.join('、') || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="测序上机" width="118">
            <template #default="{ row }">{{ row.gm_dates.join('、') || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="挑选状态" width="154">
            <template #default="{ row }">
              <ElTag v-if="row.choosestate" :type="runTone(row.choosestate)" effect="plain" size="small">{{ row.choosestate }}</ElTag>
              <span v-else class="cell-caption">未填</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="可挑数量" width="92">
            <template #default="{ row }">{{ row.maychoosenum || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="类型" width="96">
            <template #default="{ row }">{{ row.datatype || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="项目 ID / 项目编号" min-width="248">
            <template #default="{ row }">
              <div>{{ row.projectid || '—' }}</div>
              <div class="cell-caption">{{ row.projectcode || '—' }}</div>
            </template>
          </ElTableColumn>
          <ElTableColumn label="送合成转码" min-width="160">
            <template #default="{ row }">{{ row.synthesiscode || '—' }}</template>
          </ElTableColumn>
        </ElTable>
      </template>
    </WorkbenchDrawer>

    <ElDialog
      v-if="editor && canFill"
      :model-value="true"
      title="编辑分包统计"
      width="min(520px, 94vw)"
      append-to-body
      :close-on-click-modal="!changed && !saving"
      :close-on-press-escape="!saving"
      :show-close="!saving"
      @close="cancelEdit"
    >
      <p class="edit-context">{{ editor.title }}</p>
      <ElForm label-position="top" :disabled="saving" @submit.prevent>
        <p class="pm-feedback-title">PM反馈，请在这里填写</p>
        <ElFormItem label="催加急">
          <ElCheckbox v-model="editor.draft.expedite" :true-value="1" :false-value="0" aria-label="催加急" />
        </ElFormItem>
        <ElFormItem label="没有功能抗体需要开免疫">
          <ElInput v-model="editor.draft.immune_reopen" type="textarea" :autosize="{ minRows: 3, maxRows: 7 }" />
        </ElFormItem>
        <ElFormItem label="处理人">
          <ElSelect v-model="editor.draft.handler" clearable :value-on-clear="''" placeholder="未填">
            <ElOption v-for="item in handlerOptions" :key="item" :label="item" :value="item" />
          </ElSelect>
        </ElFormItem>
        <div v-if="canEdit" class="package-edit-grid">
          <ElFormItem label="课题状态">
            <ElSelect v-model="editor.draft.project_status" clearable :value-on-clear="''" placeholder="未填">
              <ElOption v-for="item in projectStatuses" :key="item" :label="item" :value="item" />
            </ElSelect>
          </ElFormItem>
          <ElFormItem v-for="field in countFields" :key="field.key" :label="field.label" :error="countError(editor.draft[field.key])">
            <ElInputNumber v-model="editor.draft[field.key]" :min="0" :precision="0" :value-on-clear="0" :controls="false" :aria-label="field.label" />
          </ElFormItem>
        </div>
      </ElForm>
      <template #footer>
        <ElButton :disabled="saving" @click="cancelEdit">取消</ElButton>
        <ElButton type="primary" :disabled="!canSave" :loading="saving" @click="save">保存</ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<script>
import { ElButton, ElCheckbox, ElDialog, ElForm, ElFormItem, ElInput, ElInputNumber, ElMessage, ElOption, ElSelect, ElTable, ElTableColumn, ElTag } from 'element-plus'
import { useUserStore } from '@vben/stores'

import { notifyApiError } from '#/api/errors'
import WorkbenchDrawer from '#/components/workbench/WorkbenchDrawer.vue'
import {
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
  WorkbenchHeaderMenu,
  workbenchHeaderMenuMixin,
} from '#/components/workbench'
import WorkbenchKeywordFilter from '#/components/workbench/WorkbenchKeywordFilter.vue'
import WorkbenchPageHeader from '#/components/workbench/WorkbenchPageHeader.vue'
import WorkbenchStatusTiles from '#/components/workbench/WorkbenchStatusTiles.vue'
import WorkbenchTableCard from '#/components/workbench/WorkbenchTableCard.vue'
import { deletePackageMaterial, downloadPackageMaterial, fetchPackageRuns, fetchPackageStats, fetchPackageStatsColumnValues, PACKAGE_STATS_EDIT, PACKAGE_STATS_FEEDBACK, PACKAGE_STATS_MATERIAL, PACKAGE_STATS_PAGE, refreshPackageStats, savePackageStats, uploadPackageMaterial } from '#/api/discoveryPackageStats'
import { hasAccessCode } from '#/utils/accessCode'
import { downloadBlob } from '#/utils/file-resource'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { getSerumProjectStatusTagType } from '#/utils/serumProjectStatus'

const PAGE_SIZES = [20, 50, 100, 200]
const RUN_TONES = {
  可补未挑: 'danger',
  已上机未挑选: 'primary',
  可补已挑未出结果: 'warning',
  有挑选未出结果: 'warning',
}
const COUNT_FIELDS = [
  { key: 'human_expected_package_count', label: '人数据包预期' },
  { key: 'human_monkey_expected_package_count', label: '人&猴数据包预期' },
]
const SORT_OPTIONS = [
  { key: 'human_existing_package_count', label: '人现有包数' },
  { key: 'human_monkey_existing_package_count', label: '人&猴现有包数' },
  { key: 'human_package_gap', label: '人数据包缺口' },
  { key: 'human_monkey_package_gap', label: '人&猴数据包缺口' },
  ...COUNT_FIELDS,
  { key: 'human_binding_clone_count', label: '人结合克隆数' },
  { key: 'human_monkey_binding_clone_count', label: '人&猴结合克隆数' },
  { key: 'name', label: '靶点名称', text: true },
  { key: 'snum', label: '靶点编号', text: true },
  { key: 'mouse_type', label: '鼠型', text: true },
  { key: 'project_status', label: '课题状态', text: true },
]
function emptyQuery(limit = 50) {
  return {
    page: 1, limit, view: 'all', keyword: '', mouse_type: '', project_status: '',
    sort_field: SORT_OPTIONS[0].key, sort_dir: 'desc',
  }
}
const HEADER_MENU_COLUMNS = {
  expedite: { type: 'enum', label: '催加急', values: 'all' },
  immune_reopen: { type: 'text', label: '没有功能抗体需要开免疫', values: 'all' },
  files: { type: 'text', label: '材料信息', values: 'all' },
  handler: { type: 'enum', label: '处理人', values: 'all' },
  name: { type: 'text', label: '靶点', values: 'all', search: 'target' },
  mouse_type: { type: 'enum', label: '鼠型', values: 'all' },
  target_type: { type: 'enum', label: '靶点类型', values: 'all' },
  human_binding_clone_count: { type: 'text', label: '结合克隆数（人）', values: 'all' },
  human_monkey_binding_clone_count: { type: 'text', label: '结合克隆数（人&猴）', values: 'all' },
  human_existing_package_count: { type: 'text', label: '人数据包现有', values: 'all' },
  human_expected_package_count: { type: 'number', label: '人数据包预期', values: 'all' },
  human_package_gap: { type: 'text', label: '人数据包缺口', values: 'all' },
  human_monkey_existing_package_count: { type: 'text', label: '人&猴数据包现有', values: 'all' },
  human_monkey_expected_package_count: { type: 'number', label: '人&猴数据包预期', values: 'all' },
  human_monkey_package_gap: { type: 'text', label: '人&猴数据包缺口', values: 'all' },
  immune_info: { type: 'enum', label: '进行中免疫', values: 'all' },
  one_run_info: { type: 'enum', label: '上机任务', values: 'all' },
  production_info: { type: 'enum', label: '转染、检测与合成', values: 'all' },
  affinity_info: { type: 'enum', label: '亲和力', values: 'all' },
}
function emptySummary() {
  return { rows: 0, targets: 0, human_gap: 0, dual_gap: 0, human_existing: 0, human_expected: 0, dual_existing: 0, dual_expected: 0, linkage: 0 }
}
const PROJECT_STATUSES = ['可补挑的都补完', '不可补挑', '可补未挑', '可补已挑未出结果', '已上机未挑选']
const HANDLER_OPTIONS = ['张琳', '汪梦俊', '苏正凤', '纪鑫']
export default {
  name: 'PackageStats',
  mixins: [listTableLockMixin, listPageMixin, workbenchHeaderMenuMixin],
  listFilterKey: 'discoveryPackageStats',
  components: {
    ElButton,
    ElCheckbox,
    ElDialog,
    ElForm,
    ElFormItem,
    ElInput,
    ElInputNumber,
    ElOption,
    ElSelect,
    ElTable,
    ElTableColumn,
    ElTag,
    WorkbenchDrawer,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
    WorkbenchKeywordFilter,
    WorkbenchPageHeader,
    WorkbenchStatusTiles,
    WorkbenchTableCard,
  },
  data() {
    return {
      loading: false,
      loadFailed: false,
      list: [],
      runDetail: null,
      loadingRunId: null,
      detailVersion: 0,
      runRow: null,
      total: 0,
      listQuery: emptyQuery(),
      pageSizes: PAGE_SIZES,
      keyword: '',
      refreshing: new Set(),
      savingHandler: new Set(),
      materialBusy: new Set(),
      handlerOverrides: new Map(),
      handlerTick: 0,
      editor: null,
      saving: false,
      countFields: COUNT_FIELDS,
      sortOptions: SORT_OPTIONS,
      summary: emptySummary(),
      mouseOptions: ['RM', 'RL', 'RN'],
      projectStatuses: PROJECT_STATUSES,
      handlerOptions: HANDLER_OPTIONS,
      headerMenuColumns: HEADER_MENU_COLUMNS,
    }
  },
  computed: {
    canEdit() {
      const userInfo = useUserStore().userInfo || {}
      return hasAccessCode(userInfo, PACKAGE_STATS_PAGE) && hasAccessCode(userInfo, PACKAGE_STATS_EDIT)
    },
    canFill() {
      const userInfo = useUserStore().userInfo || {}
      return this.canEdit || (hasAccessCode(userInfo, PACKAGE_STATS_PAGE) && hasAccessCode(userInfo, PACKAGE_STATS_FEEDBACK))
    },
    canMaterial() {
      const userInfo = useUserStore().userInfo || {}
      return this.canFill || (hasAccessCode(userInfo, PACKAGE_STATS_PAGE) && hasAccessCode(userInfo, PACKAGE_STATS_MATERIAL))
    },
    changes() {
      if (!this.editor) return {}
      const { original, draft } = this.editor
      const patch = {}
      for (const key of Object.keys(original)) {
        const value = typeof draft[key] === 'string' ? draft[key].trim() : draft[key]
        if (value !== original[key]) patch[key] = value
      }
      return patch
    },
    changed() {
      return Object.keys(this.changes).length > 0
    },
    canSave() {
      return this.canFill && this.changed && !this.saving
        && (!this.canEdit || COUNT_FIELDS.every(({ key }) => !this.countError(this.editor.draft[key])))
    },
    summaryText() {
      if (this.loadFailed) return '加载失败'
      return this.listQuery.view === 'all'
        ? `${this.summary.targets} 个靶点 · ${this.total} 组`
        : `当前筛选 ${this.total} 组`
    },
    tileStats() {
      return {
        all: this.summary.rows,
        human: this.summary.human_gap,
        dual: this.summary.dual_gap,
        linkage: this.summary.linkage,
      }
    },
    statusTiles() {
      return [
        { status: 'all', label: '靶点 × 鼠型', hint: `覆盖 ${this.summary.targets} 个靶点`, tone: 'stat-slate' },
        { status: 'human', label: '人数据包缺口', hint: this.coverageNote(this.summary.human_existing, this.summary.human_expected), tone: 'stat-blue' },
        { status: 'dual', label: '人&猴数据包缺口', hint: this.coverageNote(this.summary.dual_existing, this.summary.dual_expected), tone: 'stat-purple' },
        { status: 'linkage', label: '需联动', hint: '已统计、有缺口且无可补挑', tone: 'stat-orange' },
      ]
    },
  },
  created() {
    if (!PAGE_SIZES.includes(this.listQuery.limit)) this.listQuery.limit = 50
    this.dropOwnerQuery()
    this.keyword = this.listQuery.keyword
    this.getList()
  },
  mounted() {
    this.activatePackageLeaveGuard()
  },
  activated() {
    this.activatePackageLeaveGuard()
    if (this.isListDataStale()) this.getList({ silent: true })
  },
  beforeRouteLeave() {
    if (this.saving || (this.canFill && this.changed)) {
      ElMessage.warning('请先保存或取消当前修改')
      return false
    }
  },
  deactivated() {
    this.deactivatePackageLeaveGuard()
    this.closeRuns()
    this.cancelEdit()
  },
  beforeUnmount() {
    this.deactivatePackageLeaveGuard()
  },
  watch: {
    canFill(allowed) {
      if (!allowed) this.editor = null
    },
  },
  methods: {
    getSerumProjectStatusTagType,
    activatePackageLeaveGuard() {
      if (this._stopPackageLeaveGuard || !this.$router?.beforeEach) return
      const activePath = this.$route?.path
      this._stopPackageLeaveGuard = this.$router.beforeEach((to, from) => {
        if (activePath && from.path !== activePath) return
        if (to.path === from.path) return
        return this.$options.beforeRouteLeave.call(this)
      })
    },
    deactivatePackageLeaveGuard() {
      if (!this._stopPackageLeaveGuard) return
      this._stopPackageLeaveGuard()
      this._stopPackageLeaveGuard = null
    },
    async getList(options) {
      if (this.listDisposed) return
      for (const id of [...this.handlerOverrides.keys()]) {
        if (!this.savingHandler.has(id)) this.handlerOverrides.delete(id)
      }
      const pending = this.loadListPage(fetchPackageStats, '加载分包统计失败', options)
      const current = this.listRequest.peek()
      if (await pending || !current()) return
      this.loadFailed = true
      this.closeRuns()
      this.list = []
      this.total = 0
      this.summary = emptySummary()
    },
    onPageLoaded(data) {
      this.loadFailed = false
      if (Array.isArray(data?.handlers) && data.handlers.length) {
        this.handlerOptions = data.handlers
      }
      this.summary = { ...emptySummary(), ...data?.summary }
      this.closeRuns()
      for (const { one_run_info: info } of this.list) {
        if (!info?.total) continue
        const states = new Map(info.statuses.map(item => [item.status, item]))
        info.highlight = states.get(Object.keys(RUN_TONES).find(status => states.has(status))) || info.statuses[0]
      }
      for (const [id, handler] of this.handlerOverrides) {
        const current = this.list.find(item => item.id === id)
        if (current) current.handler = handler
      }
    },
    progressTimestamp(row) {
      return row.progress_updated_at ? `Vita 统计于 ${row.progress_updated_at}` : 'Vita 在途统计尚未更新'
    },
    runTimestamp(row) {
      return row.one_run_updated_at ? `ONE 统计于 ${row.one_run_updated_at}` : 'ONE 上机统计尚未更新'
    },
    runTone(status) {
      return RUN_TONES[status] || 'info'
    },
    closeRuns() {
      this.detailVersion++
      this.loadingRunId = null
      this.runRow = null
      this.runDetail = null
    },
    async loadRuns(row) {
      if (this.loadingRunId === row.id) return
      this.closeRuns()
      const version = this.detailVersion
      const current = this.listRequest.peek()
      this.loadingRunId = row.id
      try {
        const data = await fetchPackageRuns([row.id])
        if (!current() || version !== this.detailVersion) return
        if (data.unconfigured) {
          ElMessage.warning('ONE 未配置，暂时无法读取实时明细')
          return
        }
        if (!data.items?.[row.id]) {
          ElMessage.warning('没有找到该分包记录，请重新查询')
          return
        }
        this.runDetail = data.items[row.id]
        this.runRow = row
      } catch (error) {
        if (current() && version === this.detailVersion) {
          notifyApiError(error, { messages: { default: '加载 ONE 上机明细失败，请重试' } })
        }
      } finally {
        if (version === this.detailVersion) this.loadingRunId = null
      }
    },
    listPayload() {
      return this.buildQuery()
    },
    buildQuery() {
      this.dropOwnerQuery()
      const payload = { ...this.listQuery }
      const fieldFilters = this.headerFilterPayload()
      if (fieldFilters.length) payload.field_filters = fieldFilters
      return payload
    },
    fetchHeaderValues(query) {
      return fetchPackageStatsColumnValues(query)
    },
    dropOwnerQuery() {
      if (!this.listQuery.sort_field || this.listQuery.sort_field === 'owner') {
        this.listQuery.sort_field = SORT_OPTIONS[0].key
        this.listQuery.sort_dir = 'desc'
      }
      delete this.listQuery.owner
    },
    search() {
      this.listQuery.keyword = this.keyword.trim()
      this.dropOwnerQuery()
      this.handleFilter()
    },
    changeSort(field) {
      this.listQuery.sort_field = field
      this.listQuery.sort_dir = SORT_OPTIONS.find(item => item.key === field)?.text ? 'asc' : 'desc'
      this.handleFilter()
    },
    toggleSortDirection() {
      this.listQuery.sort_dir = this.listQuery.sort_dir === 'desc' ? 'asc' : 'desc'
      this.handleFilter()
    },
    reset() {
      this.keyword = ''
      this.listQuery = emptyQuery(this.listQuery.limit)
      this.clearHeaderFilters()
      this.getList()
    },
    setView(view) {
      this.listQuery.view = this.listQuery.view === view ? 'all' : view
      this.search()
    },
    countText(row, key) {
      return row.counts_confirmed ? row[key] : '—'
    },
    gapClass(value) {
      return Number(value) > 0 ? 'missing' : 'ok'
    },
    coverageNote(existing, expected) {
      if (!expected) return '暂无可计算的预期包'
      return `已覆盖 ${existing} / ${expected}`
    },
    countError(value) {
      return Number.isSafeInteger(value) && value >= 0 ? '' : '请填写非负整数'
    },
    rejectHandler(handler) {
      if (!handler || this.handlerOptions.includes(handler)) return false
      ElMessage.warning(`处理人只能选${this.handlerOptions.join('、')}`)
      return true
    },
    edit(row) {
      if (!this.canFill || this.editor || this.refreshing.has(row.id) || this.savingHandler.has(row.id)) return
      const original = {
        expedite: row.expedite ? 1 : 0,
        immune_reopen: row.immune_reopen || '',
        handler: row.handler || '',
      }
      if (this.canEdit) {
        original.project_status = row.project_status || ''
        for (const { key } of COUNT_FIELDS) original[key] = row[key]
      }
      this.editor = {
        id: row.id,
        title: [row.name, row.snum, row.mouse_type].filter(Boolean).join(' · '),
        original,
        draft: { ...original },
      }
    },
    cancelEdit() {
      if (!this.saving) this.editor = null
    },
    async save() {
      if (!this.canSave) return
      const patch = { ...this.changes }
      delete patch.owner
      if (this.rejectHandler(patch.handler)) return
      this.saving = true
      try {
        await savePackageStats({ id: this.editor.id, ...patch })
        this.editor = null
        this.getList()
      } catch (error) {
        notifyApiError(error, { messages: { default: '保存分包统计失败' } })
      } finally {
        this.saving = false
      }
    },
    async saveHandler(row, value) {
      if (!this.canFill || this.savingHandler.has(row.id)) return
      const handler = String(value ?? '').trim()
      if (handler === (row.handler || '')) return
      if (this.rejectHandler(handler)) {
        this.handlerTick += 1
        return
      }
      this.savingHandler.add(row.id)
      try {
        const saved = await savePackageStats({ id: row.id, handler })
        const next = saved && typeof saved === 'object' && 'handler' in saved ? (saved.handler || '') : handler
        row.handler = next
        this.handlerOverrides.set(row.id, next)
        const listed = this.list.find(item => item.id === row.id)
        if (listed && listed !== row) listed.handler = next
      } catch (error) {
        this.handlerTick += 1
        notifyApiError(error, { messages: { default: '保存处理人失败' } })
      } finally {
        this.savingHandler.delete(row.id)
      }
    },
    applyMaterialFiles(row, files) {
      const next = Array.isArray(files) ? files : []
      row.files = next
      const listed = this.list.find(item => item.id === row.id)
      if (listed && listed !== row) listed.files = next
    },
    async uploadMaterial(row, event) {
      const input = event?.target
      const picked = [...(input?.files || [])]
      if (input) input.value = ''
      if (!this.canMaterial || !picked.length || this.materialBusy.has(row.id)) return
      this.materialBusy.add(row.id)
      try {
        let files = row.files || []
        for (const file of picked) {
          const saved = await uploadPackageMaterial(row.id, file)
          files = saved?.files || files
          this.applyMaterialFiles(row, files)
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '上传材料信息失败' } })
      } finally {
        this.materialBusy.delete(row.id)
      }
    },
    async deleteMaterial(row, file) {
      if (!this.canMaterial || !file?.id || this.materialBusy.has(row.id)) return
      this.materialBusy.add(row.id)
      try {
        const saved = await deletePackageMaterial(file.id)
        this.applyMaterialFiles(row, saved?.files)
      } catch (error) {
        notifyApiError(error, { messages: { default: '删除材料信息失败' } })
      } finally {
        this.materialBusy.delete(row.id)
      }
    },
    async downloadMaterial(file) {
      if (!file?.id) return
      try {
        const blob = await downloadPackageMaterial(file.id)
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), file.original_name)
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载材料信息失败' } })
      }
    },
    async refresh(row) {
      if (!this.canEdit || this.refreshing.has(row.id) || this.savingHandler.has(row.id) || this.editor?.id === row.id) return
      this.refreshing.add(row.id)
      try {
        const result = await refreshPackageStats(row.id)
        if (result?.progress?.errors?.length) ElMessage.warning(result.progress.errors.join('，'))
      } catch (error) {
        notifyApiError(error, { messages: { default: '刷新分包统计失败' } })
      } finally {
        this.refreshing.delete(row.id)
        // 单行响应不含汇总，且操作期间可能已切换查询范围。
        this.getList({ silent: true })
      }
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style scoped>
.workbench-list-page {
  container-type: inline-size;
}

.package-tiles {
  --tile-columns: repeat(4, minmax(0, 1fr));
}

.package-tiles :deep(.stat-value) {
  color: color-mix(in srgb, var(--stat-accent) 72%, var(--el-text-color-primary));
}

.filter-select {
  width: 118px;
  min-width: 0;
}

.filter-status {
  width: 164px;
}

.filter-view {
  width: 176px;
}

.package-sort {
  display: flex;
  gap: 4px;
  align-items: center;
  width: 296px;
  max-width: 100%;
  min-width: 0;
}

.package-sort .el-select {
  min-width: 0;
}

.package-sort .el-button {
  padding-inline: 10px;
}

.package-actions {
  display: inline-flex;
  gap: 6px;
  vertical-align: middle;
}

.package-actions .el-button + .el-button {
  margin-left: 0;
}

.edit-context {
  margin: 0 0 16px;
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
}

.package-edit-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(190px, 100%), 1fr));
  column-gap: 16px;
}

.package-edit-grid .el-input-number {
  width: 100%;
}

@container (max-width: 900px) {
  .package-tiles :deep(.stats-strip) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .package-tiles :deep(.stat-label),
  .package-tiles :deep(.stat-copy small) {
    white-space: normal;
  }
}

@container (max-width: 740px) {
  .package-sort {
    grid-column: span 2;
    width: 100%;
  }

  .package-filters {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .package-filters :deep(.filter-actions) {
    justify-content: flex-end;
  }

  .package-filters :deep(.filter-keyword),
  .package-filters :deep(.quick-field),
  .filter-select {
    width: 100%;
  }
}

@container (max-width: 555px) {
  .package-filters {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .package-filters :deep(.filter-keyword),
  .package-filters :deep(.filter-actions) {
    grid-column: 1 / -1;
  }
}

@container (max-width: 315px) {
  .package-sort {
    grid-column: 1 / -1;
  }

  .package-filters {
    grid-template-columns: minmax(0, 1fr);
  }
}

@container (max-width: 440px) {
  .package-tiles :deep(.stat-tile) {
    gap: 4px;
    padding: 8px 8px 8px 12px;
  }

  .package-tiles :deep(.stat-value) {
    font-size: 18px;
  }
}

.list-data-table {
  font-variant-numeric: tabular-nums;
}

.list-data-table :deep(.el-table__cell > .cell) {
  padding-inline: 8px;
}

.target-head {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 8px;
  align-items: center;
}

.target-head-filter {
  padding: 0;
  color: inherit;
  font: inherit;
  background: none;
  border: 0;
  cursor: pointer;
}

.target-heading {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 6px;
  align-items: center;
}

.target-name {
  color: var(--el-color-primary-dark-2);
  font-weight: 600;
  overflow-wrap: anywhere;
}

.el-tag.target-tone-secreted {
  color: #be185d;
  background: #fdf2f8;
  border-color: #f9a8d4;
}

.el-tag.target-tone-cell {
  color: #0f766e;
  background: #f0fdfa;
  border-color: #99f6e4;
}

html.dark .el-tag.target-tone-secreted {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
  border-color: var(--el-color-danger-light-7);
}

html.dark .el-tag.target-tone-cell {
  color: var(--vita-library-text);
  background: var(--vita-library-bg);
  border-color: var(--vita-library-border);
}

.cell-caption {
  color: var(--el-text-color-secondary);
  font-size: var(--list-caption-font-size);
  line-height: 18px;
}

.mouse-tag {
  display: inline-block;
  padding: 0 7px;
  color: var(--el-text-color-regular);
  font-size: var(--list-caption-font-size);
  font-weight: 600;
  line-height: 22px;
  background: var(--el-fill-color);
  border-radius: var(--list-inner-radius);
}

.mouse-tag[data-type="RM"] {
  color: #fff; /* theme-ok */
  background: #dc2626; /* theme-ok */
}

.mouse-tag[data-type="RL"] {
  color: #fff; /* theme-ok */
  background: #4b5563; /* theme-ok */
}

.mouse-tag[data-type="RN"] {
  color: #fff; /* theme-ok */
  background: #1e40af; /* theme-ok */
}

html.dark .mouse-tag[data-type="RM"] {
  color: #fff; /* theme-ok */
  background: #dc2626; /* theme-ok */
}

html.dark .mouse-tag[data-type="RL"] {
  color: #fff; /* theme-ok */
  background: #4b5563; /* theme-ok */
}

html.dark .mouse-tag[data-type="RN"] {
  color: #fff; /* theme-ok */
  background: #1e40af; /* theme-ok */
}

.gap-value {
  display: inline-block;
  min-width: 26px;
  padding: 0 4px;
  font-weight: 600;
  border-radius: var(--list-inner-radius);
}

.gap-value.missing {
  color: var(--el-color-danger-dark-2);
  background: var(--el-color-danger-light-9);
}

.gap-value.ok {
  color: var(--el-color-success-dark-2);
  background: var(--el-color-success-light-9);
}

.stage-counts {
  display: grid;
  gap: 3px;
  font-size: var(--list-caption-font-size);
  line-height: 20px;
}

.stage-counts > div {
  display: flex;
  justify-content: space-between;
  gap: 4px;
  align-items: baseline;
  color: var(--el-text-color-regular);
}

.stage-counts strong {
  color: var(--el-color-primary-dark-2);
  font-size: var(--el-font-size-base);
}

.run-info {
  display: grid;
  gap: 3px;
  justify-items: start;
}

.run-link {
  padding: 0;
  font-weight: 600;
}

.run-date {
  display: flex;
  justify-content: space-between;
  width: 100%;
  font-size: var(--list-caption-font-size);
  line-height: 18px;
}

.run-date span {
  color: var(--el-text-color-secondary);
}

.run-highlight,
.run-statuses {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.run-statuses {
  margin-bottom: 12px;
}

.immune-info {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}

.immune-total {
  margin-right: 2px;
  font-size: var(--list-caption-font-size);
  white-space: nowrap;
}

.immune-info .el-tag {
  max-width: 100%;
  height: auto;
  line-height: 18px;
  white-space: normal;
  overflow-wrap: anywhere;
}

.list-data-table :deep(thead.is-group th.pm-feedback-group) {
  font-size: 18px;
  font-weight: 700;
  color: var(--el-text-color-primary);
  background: var(--el-color-warning-light-9);
}

.list-data-table :deep(th.pm-reopen .cell) {
  white-space: normal;
  line-height: 1.35;
}

.handler-select {
  width: 100%;
}

.expedite-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  color: transparent;
  font-size: 12px;
  line-height: 1;
  vertical-align: middle;
  background: var(--el-fill-color-blank);
  border: 1px solid var(--el-border-color);
  border-radius: 2px;
}

.expedite-mark[data-checked="1"] {
  color: #fff;
  background: var(--el-color-primary);
  border-color: var(--el-color-primary);
}

.immune-reopen {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.4;
}

.material-files {
  display: grid;
  gap: 4px;
  justify-items: start;
}

.material-file {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  align-items: baseline;
  max-width: 100%;
}

.material-name {
  padding: 0;
  height: auto;
  white-space: normal;
  overflow-wrap: anywhere;
  text-align: left;
}

.material-upload {
  color: var(--el-color-primary);
  font-size: var(--list-caption-font-size);
  cursor: pointer;
}

.material-upload input:disabled {
  cursor: not-allowed;
}

.pm-feedback-title {
  margin: 0 0 12px;
  font-size: 18px;
  font-weight: 700;
}

.list-data-table :deep(thead.is-group th.pkg-human) {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary-dark-2);
}

.list-data-table :deep(thead.is-group th.pkg-dual) {
  background: color-mix(in srgb, var(--vita-king-bg) 65%, var(--list-surface-bg));
  color: var(--vita-king-text);
}
</style>
