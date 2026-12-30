<template>
  <div class="app-container" :class="{ 'is-list-table-locked': listTableLocked }">
    <AdvancedOpsBar v-model="showAdvancedOps">
      <!-- 8 列 × 3 行，按列对齐：1 编号、2 人员、3-5 属性、6-8 到货/亲和力/流式（上行日期、下行说明） -->
      <!-- 第 1 行：项目与队列 + 三个日期区间 -->
      <el-input
        v-model="listQuery.project_code"
        clearable
        v-bind="headerTop('project_code', '项目编号')"
        title="多个项目编号或实验号用逗号、空格或换行分隔，按完整编号查找；只填一个时按包含查找"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <div class="ops-user-select">
        <UserSelect
          v-model="listQuery.pm"
          multi-gesture
          :options="optionLists.pm"
          v-bind="headerTop('pm', 'PM')"
          clearable
          @change="handleFilter"
        />
      </div>
      <ListFilterSelect
        v-model="listQuery.study_type"
        clearable
        v-bind="headerTop('study_type', '课题类型')"
        @change="handleFilter"
      >
        <el-option v-for="item in optionLists.study_type" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <ListFilterSelect
        v-model="listQuery.priority"
        clearable
        v-bind="headerTop('priority', '优先级')"
        @change="handleFilter"
      >
        <el-option v-for="item in optionLists.priority" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <ListFilterSelect
        v-model="listQuery.status"
        clearable
        v-bind="headerTop('status', '状态')"
        @change="handleFilter"
      >
        <el-option-group v-for="group in statusFilterGroups" :key="group.label" :label="group.label">
          <el-option v-for="item in group.options" :key="item" :label="item" :value="item" />
        </el-option-group>
      </ListFilterSelect>
      <el-date-picker
        v-model="arrivalDateRange"
        type="daterange"
        range-separator="至"
        v-bind="headerTop('arrival_date', '发货起始', 'startPlaceholder')"
        end-placeholder="到货截止"
        value-format="YYYY-MM-DD"
        @change="handleFilter"
      />
      <el-date-picker
        v-if="!flowPending"
        v-model="affinityDateRange"
        type="daterange"
        range-separator="至"
        v-bind="headerTop('affinity_date', '亲和力起始', 'startPlaceholder')"
        end-placeholder="亲和力截止"
        value-format="YYYY-MM-DD"
        @change="handleFilter"
      />
      <el-date-picker
        v-model="flowDateRange"
        type="daterange"
        range-separator="至"
        v-bind="headerTop('flow_date', '流式起始', 'startPlaceholder')"
        end-placeholder="流式截止"
        value-format="YYYY-MM-DD"
        @change="handleFilter"
      />

      <!-- 第 2 行：合成订单 + 三项文本说明 -->
      <el-input
        v-model="listQuery.batch_label"
        clearable
        v-bind="headerTop('batch_label', '工单批次')"
        title="多个工单批次用逗号、空格或换行分隔，按完整批次查找；只填一个时按包含查找"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <div class="ops-user-select">
        <UserSelect
          v-model="listQuery.order_sender"
          multi-gesture
          :options="optionLists.order_sender"
          v-bind="headerTop('order_sender', '下单人')"
          clearable
          @change="handleFilter"
        />
      </div>
      <ListFilterSelect
        v-model="listQuery.selection_method"
        clearable
        v-bind="headerTop('selection_method', '挑选方式')"
        @change="handleFilter"
      >
        <el-option v-for="item in optionLists.selection_method" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <ListFilterSelect
        v-model="listQuery.is_rechoose"
        clearable
        v-bind="headerTop('is_rechoose', '是否补挑')"
        @change="handleFilter"
      >
        <el-option v-for="item in optionLists.is_rechoose" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <ListFilterSelect
        v-if="canFullEdit"
        v-model="listQuery.synthetic_corp"
        clearable
        v-bind="headerTop('synthetic_corp', '合成公司')"
        @change="handleFilter"
      >
        <el-option v-for="item in optionLists.synthetic_corp" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <div v-else aria-hidden="true" />
      <el-input
        v-model="listQuery.remark"
        clearable
        v-bind="headerTop('remark', '检测备注')"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <el-input
        v-model="listQuery.report_reason"
        clearable
        v-bind="headerTop('report_reason', '未出原因')"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <el-input
        v-model="listQuery.flow_note"
        clearable
        v-bind="headerTop('flow_note', '流式说明')"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />

      <!-- 第 3 行：送测转码、亲和力人员、订单类型与序列改造 + 操作按钮 -->
      <el-input
        v-model="listQuery.synthesis_code"
        clearable
        v-bind="headerTop('synthesis_code', '送测转码')"
        title="多个送测转码用逗号、空格或换行分隔，按完整转码查找；只填一个时按包含查找"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <div v-if="!flowPending" class="ops-user-select">
        <UserSelect
          v-model="listQuery.affinity_owner"
          multi-gesture
          :options="optionLists.affinity_owner"
          v-bind="headerTop('affinity_owner', '亲和力人员')"
          clearable
          @change="handleFilter"
        />
      </div>
      <ListFilterSelect
        v-model="listQuery.order_kind"
        clearable
        v-bind="headerTop('order_kind', '订单性质')"
        @change="handleFilter"
      >
        <el-option v-for="item in optionLists.order_kind" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <ListFilterSelect
        v-model="listQuery.supply_mode"
        clearable
        v-bind="headerTop('supply_mode', '供应方式')"
        @change="handleFilter"
      >
        <el-option v-for="item in optionLists.supply_mode" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <ListFilterSelect
        v-model="listQuery.eng_type"
        clearable
        v-bind="headerTop('eng_type', '改造类型')"
        @change="handleFilter"
      >
        <el-option v-for="item in optionLists.eng_type" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <ListFilterSelect
        v-model="listQuery.eng_method"
        clearable
        v-bind="headerTop('eng_method', '改造方式')"
        @change="handleFilter"
      >
        <el-option v-for="item in optionLists.eng_method" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <template #actions>
        <el-button v-if="hasSecondaryFilters" @click="resetFilters">重置全部筛选</el-button>
        <el-button v-if="!isExcelMode" @click="openColumnPicker">显示字段</el-button>
        <el-button type="warning" :icon="Download" @click="handleListExport">列表导出</el-button>
      </template>
    </AdvancedOpsBar>

    <section class="workbench-console">
      <header class="console-header">
        <div class="console-brand">
          <div class="title-copy">
            <div class="view-heading">
              <h1 class="page-title">{{ pageTitle }}</h1>
              <el-button
                link
                type="primary"
                :disabled="isDraftEditing || draftSaving"
                :title="isDraftEditing ? '请先保存或取消当前草稿' : ''"
                @click="switchRecordView"
              >
                {{ flowPending ? '返回合成与验证' : '查看流式待检测' }}
              </el-button>
            </div>
            <p class="page-subtitle">{{ pageSubtitle }}</p>
          </div>
        </div>
        <div class="console-actions">
          <button
            type="button"
            class="ready-summary"
            :class="{ 'is-active': Boolean(listQuery.quick_filter) }"
            :aria-pressed="Boolean(listQuery.quick_filter)"
            :title="quickFilterTitle"
            @click="toggleQuickFilter('unassigned')"
            @contextmenu.prevent="toggleQuickFilter('has_drift')"
          >
            <span class="ready-dot" />
            <span v-if="listQuery.quick_filter === 'has_drift'">
              <strong>{{ stats.has_drift }}</strong> 个批次有变更
            </span>
            <span v-else>
              <strong>{{ stats.unassigned }}</strong> 个批次待认领
            </span>
          </button>
          <el-button
            v-if="canFullEdit"
            :loading="syncingNow"
            :icon="Refresh"
            title="按工单批次、送测转码或订单号向 One 系统拉取更新合成与到货信息"
            @click="handleSyncNow"
          >
            同步One数据
          </el-button>
          <el-button v-if="canCreate" type="primary" @click="handleCreate">
            新建工单
          </el-button>
        </div>
      </header>

      <nav class="lifecycle-nav" aria-label="合成进度视图">
        <button
          v-for="item in statusViews"
          :key="item.key || 'all'"
          :ref="item.key === 'assay' ? setAssayCardEl : undefined"
          type="button"
          class="lifecycle-item"
          :class="[`stage-${item.tone}`, { 'is-active': activeViewGroup === item.key }]"
          :aria-pressed="activeViewGroup === item.key"
          :aria-expanded="item.key === 'assay' ? assayBreakdownVisible : undefined"
          @keydown.esc="assayBreakdownVisible = false"
          :title="item.key === 'assay' ? `${item.hint}；选中后再点一次看子状态分布` : item.hint"
          @click="handleViewGroup(item.key)"
        >
          <span class="stage-marker">{{ item.step }}</span>
          <span class="stage-copy">
            <strong>{{ item.label }}</strong>
            <small>{{ item.hint }}</small>
          </span>
          <span class="stage-count">{{ stats[item.valueKey] || 0 }}</span>
        </button>
      </nav>
      <el-popover
        v-if="activeViewGroup === 'assay' && assayCardEl"
        v-model:visible="assayBreakdownVisible"
        :virtual-ref="assayCardEl"
        virtual-triggering
        trigger="click"
        placement="bottom"
        width="min(610px, calc(100vw - 24px))"
        transition="el-zoom-in-top"
      >
        <div
          v-loading="assayBreakdownSlow"
          class="assay-breakdown"
          :aria-busy="assayBreakdownLoading"
          @keydown.esc.stop="assayBreakdownVisible = false; assayCardEl?.focus()"
        >
          <div class="assay-breakdown-main">
            <button
              v-for="item in assayBreakdown.main"
              :key="item.value"
              type="button"
              class="assay-breakdown-chip"
              v-bind="assayPick(item)"
            >
              {{ item.label }}
              <strong :class="assayCountClass(item.value)">{{ assayCount(item.value) }}</strong>
            </button>
          </div>
          <div class="assay-breakdown-table" :style="{ '--flow-count': assayBreakdown.flows.length }">
            <span class="assay-breakdown-cell is-corner"><i>流式</i><i>亲和力</i></span>
            <button
              v-for="item in assayBreakdown.flows"
              :key="item.value"
              type="button"
              class="assay-breakdown-cell is-head"
              v-bind="assayPick(item)"
            >
              {{ item.label }}
            </button>
            <span class="assay-breakdown-cell is-head">合计</span>
            <template v-for="row in assayBreakdown.affinities" :key="row.value">
              <button type="button" class="assay-breakdown-cell is-head is-row-label" v-bind="assayPick(row)">{{ row.label }}</button>
              <button
                v-for="item in row.combos"
                :key="item.value"
                type="button"
                class="assay-breakdown-cell"
                :title="item.label"
                v-bind="assayPick(item)"
              >
                <strong :class="assayCountClass(item.value)">{{ assayCount(item.value) }}</strong>
              </button>
              <button type="button" class="assay-breakdown-cell is-total" v-bind="assayPick(row)">
                <strong :class="assayCountClass(row.value)">{{ assayCount(row.value) }}</strong>
              </button>
            </template>
            <span class="assay-breakdown-cell is-head is-row-label">合计</span>
            <button
              v-for="item in [...assayBreakdown.flows, assayBreakdown.all]"
              :key="item.value"
              type="button"
              class="assay-breakdown-cell is-total"
              :title="item.label"
              v-bind="assayPick(item)"
            >
              <strong :class="assayCountClass(item.value)">{{ assayCount(item.value) }}</strong>
            </button>
          </div>
          <p v-if="!assayBreakdownCounts && !assayBreakdownLoading" class="assay-breakdown-tip" role="alert">
            统计加载失败，<el-button link type="primary" @click="loadAssayBreakdown">重新加载</el-button>
          </p>
          <p v-else class="assay-breakdown-tip">按其他筛选条件统计，不受当前状态筛选限制。左键单选，右键追加或取消。</p>
        </div>
      </el-popover>
    </section>

    <div class="filter-panel">
      <div class="data-toolbar list-filter-controls">
        <div class="filter-strip">
          <el-input
            v-model="listQuery.order_no"
            class="filter-select"
            v-bind="headerTop('order_no', '订单号')"
            title="多个订单号用逗号、空格或换行分隔，按完整单号查找；只填一个时按包含查找"
            clearable
            @keyup.enter="handleFilter"
            @clear="handleFilter"
          />
          <WorkbenchTargetFilter
            v-model="listQuery.target_name"
            class="filter-select"
            v-bind="headerTop('target_name', '靶点')"
            :search="fetchSynthesisRecordedTargets"
            @change="handleFilter"
          />
          <ListFilterSelect
            v-model="listQuery.target_type"
            v-bind="headerTop('target_type', '靶点类型')"
            clearable
            class="filter-select"
            @change="handleFilter"
          >
            <el-option label="非分泌型" value="非分泌型" />
            <el-option v-for="item in optionLists.target_type" :key="item" :label="item" :value="item" />
          </ListFilterSelect>
          <ListFilterSelect
            v-model="listQuery.mouse_strain"
            v-bind="headerTop('mouse_strain', '小鼠品系')"
            clearable
            class="filter-select"
            @change="handleFilter"
          >
            <el-option v-for="item in optionLists.mouse_strain" :key="item" :label="item" :value="item" />
          </ListFilterSelect>
          <div v-if="!flowPending" class="filter-select">
            <UserSelect
              v-model="listQuery.owner"
              multi-gesture
              :options="optionLists.owner"
              v-bind="headerTop('owner', '负责人')"
              title="左键单选，右键追加"
              clearable
              @change="handleFilter"
            />
          </div>
          <ListFilterSelect
            v-if="!flowPending"
            v-model="listQuery.affinity_result"
            v-bind="headerTop('affinity_result', '亲和力总结')"
            clearable
            class="filter-select"
            @change="handleFilter"
          >
            <el-option v-for="item in optionLists.affinity_result" :key="item" :label="item" :value="item" />
          </ListFilterSelect>
          <el-date-picker
            v-model="syntheticDateRange"
            class="harvest-range"
            type="daterange"
            range-separator="至"
            v-bind="headerTop('synthetic_date', '合成起始', 'startPlaceholder')"
            end-placeholder="合成截止"
            value-format="YYYY-MM-DD"
            @change="handleFilter"
          />
        </div>
        <div class="data-view-controls list-filter-actions">
          <button
            v-if="listQuery.quick_filter"
            type="button"
            class="wb-hf-chip"
            title="右上角快捷筛选，点击取消"
            @click="toggleQuickFilter(listQuery.quick_filter)"
          >
            {{ listQuery.quick_filter === 'has_drift' ? '只看有变更' : '只看无人问津' }}
            <span class="wb-hf-chip-x">×</span>
          </button>
          <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
          <button
            type="button"
            class="list-advanced-trigger"
            :class="{ 'is-active': showAdvancedOps || hasAdvancedFilters }"
            :title="hasAdvancedFilters ? '高级筛选已启用' : '更多筛选与操作'"
            @click="showAdvancedOps = !showAdvancedOps"
          >
            <el-icon><Tools /></el-icon>
          </button>
          <el-button
            class="list-filter-action-button"
            type="primary"
            title="右键清空筛选与表头排序"
            @click="handleFilter"
            @contextmenu.prevent="resetFilters"
          >
            <el-icon><Search /></el-icon>
            <span>查询</span>
          </el-button>
          <WorkbenchViewToggle
            :model-value="viewMode"
            @toggle="toggleViewMode"
            @reset-columns="resetSheetColumnOrder"
          />
        </div>
      </div>
    </div>

    <WorkbenchTableCard
      class="table-card"
      :query="listQuery"
      :total="total"
      :page-sizes="[20, 50, 100, 200, 500]"
      show-jumper
      show-when-empty
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <div ref="listTableBody" class="list-table-body">
        <WorkbenchDataTable
          v-if="viewMode === 'workbench'"
          ref="workbenchTable"
          :height="listTableHeight"
          v-loading="loading"
          :storage-key="viewPrefsStorageKey"
          :columns="workbenchColumns"
          :data="list"
          border
          :stripe="flowPending"
          fit
          highlight-current-row
          size="large"
          class="list-data-table"
          :class="{ 'is-row-sortable': canDragRows, 'is-flow-pending': flowPending }"
          style="width: 100%;"
          row-key="id"
          :row-class-name="synthesisRowClassName"
          :cell-class-name="workbenchCellClassName"
          :header-menu-states="headerMenuStates"
          :place-after="resultPlaceAfter"
          :place-missing-after="flowPagePlaceMissing"
          :picker-hint="columnPickerHint"
          @header-menu="openHeaderMenu"
          @row-click="onWorkbenchRowClick"
          @row-contextmenu="onWorkbenchRowContextMenu"
          @reorder="scheduleSortable"
        >
          <template #header-sort_order>
            <WorkbenchSortHeader
              :label="sortColumnLabel"
              :title="sortHeaderTitle"
              :active="isQueueSorted"
              @toggle="toggleQueueSort"
            />
          </template>
          <template #sort_order="{ row, $index }">
            <WorkbenchSortCell
              v-model="row.sort_order"
              :text="formatSortColumn(row, $index)"
              :editing="sortEditingId === row.id"
              :locked="!canEditSortCell(row)"
              @start="onSortCellClick(row)"
              @finish="finishSortEdit(row)"
            />
          </template>
          <template #priority="{ row }">
            <WorkbenchPriorityCell
              :value="row.priority"
              :options="optionLists.priority"
              :editable="canEditField(row, 'priority')"
              :lock-reason="fieldLockReason(row, 'priority')"
              @change="(value) => persistRowValue(row, 'priority', value)"
            />
          </template>
          <template #status="{ row }">
            <WorkbenchStatusEditor
              v-if="flowPending"
              :value="flowPageStatusText(row.flow_status)"
              :options="flowPageStatusOptions"
              :type="flowPageStatusTone(row.flow_status)"
              :editable="canEditFlowPageStatus(row)"
              @change="(val) => onFlowPageStatusChange(row, val)"
              @locked="notifyLocked(fieldLockReason(row, 'flow_status'))"
            />
            <WorkbenchStatusEditor
              v-else-if="isVhhEng(row)"
              :value="vhhStatusLabel(row)"
              :options="vhhStatusOptions"
              :type="statusTone(vhhStatusLabel(row))"
              :editable="vhhStatusEditable(row)"
              @change="(val) => onVhhStatusChange(row, val)"
              @locked="notifyLocked(vhhStatusLockReason(row))"
            />
            <SynthesisAssayStatusEditor
              v-else-if="assayStatusBadges(row).length"
              :key="row.id"
              :badges="assayStatusBadges(row)"
              :editable="canEditAssayStatuses(row)"
              compact
              @change="(change) => updateAssayStatus(row, change)"
              @locked="(badge) => notifyLocked(badge.lockReason)"
            />
            <WorkbenchStatusEditor
              v-else
              :value="row.status"
              :options="mainStatusOptions(row)"
              :type="statusTone(row.status)"
              :editable="canEditField(row, 'status')"
              @change="(val) => persistRowValue(row, 'status', val)"
              @locked="notifyLocked(fieldLockReason(row, 'status'))"
            />
          </template>
          <template #flow_recheck="{ row }">
            <el-checkbox
              :model-value="Boolean(row.flow_recheck)"
              :disabled="!canEditField(row, 'flow_recheck')"
              @change="(val) => onFlowRecheckChange(row, val)"
              @click.stop
            />
          </template>
          <template v-for="key in flowTextKeys" :key="key" #[key]="{ row }">
            <el-input
              v-if="flowCell?.id === row.id && flowCell.key === key && canEditField(row, key)"
              v-model="flowCell.text"
              class="flow-cell-editor flow-text-editor"
              :class="{ 'flow-detect-text': key === 'flow_detect_item' }"
              :type="key === 'flow_detect_item' ? 'textarea' : 'text'"
              :autosize="key === 'flow_detect_item' ? { minRows: 1 } : false"
              :aria-label="workbenchField(key).label"
              size="small"
              @blur="commitFlowCell(row, key)"
              @keydown="onFlowCellKeydown"
              @click.stop
            />
            <button
              v-else-if="canEditField(row, key)"
              type="button"
              class="flow-cell-text"
              :class="{ 'is-empty': !row[key], 'is-multiline': key === 'flow_detect_item' }"
              :title="`${row[key] || workbenchField(key).label}（点击编辑）`"
              @click.stop="beginFlowCell(row, key)"
            >{{ row[key] || '填写' + workbenchField(key).label }}</button>
            <span v-else class="flow-cell-text" :class="{ 'is-multiline': key === 'flow_detect_item' }" :title="row[key]">{{ row[key] || '—' }}</span>
          </template>
          <template #flow_has_cell="{ row }">
            <span class="flow-has-cell" @click.stop>
              <el-checkbox
                :model-value="Boolean(row.flow_has_cell)"
                :disabled="!canEditField(row, 'flow_has_cell')"
                @change="(val) => persistRowValue(row, 'flow_has_cell', Boolean(val))"
              />
              <span v-if="row.flow_has_cell" class="flow-has-cell-yes">有</span>
            </span>
          </template>
          <template #header-assay_cell_lines>
            <span class="assay-cell-split assay-cell-head">
              <button
                type="button"
                class="assay-cell-head-filter"
                @mousedown.stop
                @click.stop="openHeaderMenu('transient_cell_line', $event.currentTarget)"
              >
                <WorkbenchHeaderLabel
                  label="瞬转细胞系"
                  v-bind="headerMenuStates.transient_cell_line || {}"
                />
              </button>
              <button
                type="button"
                class="assay-cell-head-filter"
                @mousedown.stop
                @click.stop="openHeaderMenu('tumor_cell_line', $event.currentTarget)"
              >
                <WorkbenchHeaderLabel
                  label="肿瘤细胞系"
                  v-bind="headerMenuStates.tumor_cell_line || {}"
                />
              </button>
            </span>
          </template>
          <template #assay_cell_lines="{ row }">
            <div class="assay-cell-split" @click.stop>
              <button
                type="button"
                class="assay-cell-line-text"
                :class="{ 'is-empty': !cellLinePreview(row.transient_cell_line) }"
                :title="row.transient_cell_line || ''"
                @click="openCellLineDialog(row, 'transient_cell_line')"
              >{{ cellLinePreview(row.transient_cell_line) || '瞬转细胞系' }}</button>
              <button
                type="button"
                class="assay-cell-line-text"
                :class="{ 'is-empty': !cellLinePreview(row.tumor_cell_line) }"
                :title="row.tumor_cell_line || ''"
                @click="openCellLineDialog(row, 'tumor_cell_line')"
              >{{ cellLinePreview(row.tumor_cell_line) || '肿瘤细胞系' }}</button>
            </div>
          </template>
          <template #flow_plan_date="{ row }">
            <div class="flow-plan-date-cell" :class="flowPlanCellTone(row)" :title="flowPlanCellText(row)" @click.stop>
              <el-date-picker
                class="flow-cell-editor flow-plan-date"
                :class="flowPlanCellTone(row)"
                :model-value="flowPlanPickerValue(row)"
                type="date"
                value-format="YYYY-MM-DD"
                format="YYYY-MM-DD"
                placeholder="计划检测"
                :disabled="!canEditPlanDate(row)"
                :disabled-date="flowPlanDateDisabled"
                @update:model-value="(val) => onFlowPlanDateChange(row, val)"
                @change="(val) => onFlowPlanDateChange(row, val)"
              />
              <span
                class="flow-plan-date-text"
                :class="{ 'is-empty': !flowPlanCellText(row) }"
              >{{ flowPlanCellSummary(row) || '计划检测' }}</span>
            </div>
          </template>
          <template #target_name="{ row }">
            <WorkbenchColorMark
              :value="row.target_color"
              :editable="canFullEdit"
              @change="(val) => onTargetColorChange(row, val)"
            />
            <span>{{ row.target_name || '' }}</span>
            <span v-if="targetCornerBadges(row).length" class="target-corner-badges">
              <i
                v-for="badge in targetCornerBadges(row)"
                :key="badge.text"
                class="target-corner-badge"
                :class="badge.cls"
                :title="badge.title"
              >{{ badge.text }}</i>
            </span>
          </template>
          <template #target_type="{ row }">
            <WorkbenchStatusEditor
              :value="row.target_type"
              :options="optionLists.target_type"
              :tag-class="targetTypeTone(row.target_type) ? `target-tone-${targetTypeTone(row.target_type)}` : ''"
              :editable="canEditField(row, 'target_type')"
              @change="(val) => { row.target_type = val; persistRow(row, 'target_type') }"
              @locked="notifyLocked(fieldLockReason(row, 'target_type'))"
            />
          </template>
          <template #tracking_number="{ row }">
            <el-button v-if="row.supply_mode === '合成到货' && row.order_no" link type="primary" @click.stop="openShipping(row)">
              {{ row.tracking_number?.split('、')[0] || '查看发货' }}
              <span v-if="row.tracking_number?.includes('、')">等{{ row.tracking_number.split('、').length }}单</span>
            </el-button>
          </template>
          <template #affinity_date="{ row }">
            <SynthesisResultButtons
              with-date
              :row="row"
              :date="row.affinity_date || ''"
              :group="embeddedResultGroup('affinity_date')"
              :can-manage="canUploadGroup(embeddedResultGroup('affinity_date'))"
              @split="openSplitResult"
              @toggle="onToggleSlot"
              @open="openResultFiles"
            />
          </template>
          <template #flow_date="{ row }">
            <SynthesisResultButtons
              with-date
              :row="row"
              :date="row.flow_date || ''"
              :group="embeddedResultGroup('flow_date')"
              :can-manage="canUploadGroup(embeddedResultGroup('flow_date'))"
              :weather="flowWeatherFor(row)"
              :can-change-weather="canEditField(row, 'flow_status', { allowCompletedFlowRedetect: true })"
              @split="openSplitResult"
              @toggle="onToggleSlot"
              @open="openResultFiles"
              @weather="onFlowWeather(row)"
            />
          </template>
          <template #owner="{ row }">
            <OwnerChip :value="row.owner" />
          </template>
          <template #actions="{ row }">
            <SynthesisRowActions
              :key="row.id"
              :row="row"
              :layout="rowActionLayout(row)"
              @record="openRecordDetail"
              :can-claim="canClaimRow(row)"
              :claim-title="claimButtonTitle(row)"
              :can-delete="canDeleteRow(row)"
              :delete-title="deleteButtonTitle(row)"
              @detail="openSerumProject"
              @claim="handleClaim"
              @delete="handleDelete"
              @pairing="openPairing"
              @place="placeGroupA"
            />
          </template>
          <template v-for="group in columnResultGroups" :key="group.key" #[group.key]="{ row }">
            <SynthesisResultButtons
              :row="row"
              :group="group"
              :can-manage="canUploadGroup(group)"
              @split="openSplitResult"
              @toggle="onToggleSlot"
              @open="openResultFiles"
            />
          </template>
          <template v-for="rate in resultRates" :key="rate.key" #[rate.key]="{ row }">
            <span class="result-rate">{{ rateText(row, rate) }}</span>
          </template>
        </WorkbenchDataTable>

        <WorkbenchSheet v-else :actions-width="actionColumnWidth" :row-class-name="synthesisRowClassName">
          <template #cell-status="{ row }">
            <WorkbenchStatusEditor
              :value="flowPageStatusText(row.flow_status)"
              :options="flowPageStatusOptions"
              :type="flowPageStatusTone(row.flow_status)"
              :editable="canEditFlowPageStatus(row)"
              @change="(val) => onFlowPageStatusChange(row, val)"
              @locked="notifyLocked(fieldLockReason(row, 'flow_status'))"
            />
          </template>
          <template #cell-flow_recheck="{ row }">
            <el-checkbox
              v-if="flowPending"
              :model-value="Boolean(row.flow_recheck)"
              :disabled="!canEditField(row, 'flow_recheck')"
              @change="(val) => onFlowRecheckChange(row, val)"
              @click.stop
            />
          </template>
          <template #cell-flow_has_cell="{ row }">
            <span v-if="flowPending" class="flow-has-cell" @click.stop>
              <el-checkbox
                :model-value="Boolean(row.flow_has_cell)"
                :disabled="!canEditField(row, 'flow_has_cell')"
                @change="(val) => persistRowValue(row, 'flow_has_cell', Boolean(val))"
              />
              <span v-if="row.flow_has_cell" class="flow-has-cell-yes">有</span>
            </span>
          </template>
          <template #cell-target_name="{ row }">
            <WorkbenchColorMark
              :value="row.target_color"
              :editable="canFullEdit"
              @change="(val) => onTargetColorChange(row, val)"
            />
            <span>{{ row.target_name || '' }}</span>
          </template>
          <template #cell-affinity_date="{ row }">
            <SynthesisResultButtons
              with-date
              :row="row"
              :date="row.affinity_date || ''"
              :group="embeddedResultGroup('affinity_date')"
              :can-manage="canUploadGroup(embeddedResultGroup('affinity_date'))"
              @split="openSplitResult"
              @toggle="onToggleSlot"
              @open="openResultFiles"
            />
          </template>
          <template #cell-transient_cell_line="{ row }">
            <button
              type="button"
              class="assay-cell-line-text"
              :class="{ 'is-empty': !cellLinePreview(row.transient_cell_line) }"
              :title="row.transient_cell_line || ''"
              @mousedown.stop
              @click.stop="openCellLineDialog(row, 'transient_cell_line')"
            >{{ cellLinePreview(row.transient_cell_line) || '瞬转细胞系' }}</button>
          </template>
          <template #cell-tumor_cell_line="{ row }">
            <button
              type="button"
              class="assay-cell-line-text"
              :class="{ 'is-empty': !cellLinePreview(row.tumor_cell_line) }"
              :title="row.tumor_cell_line || ''"
              @mousedown.stop
              @click.stop="openCellLineDialog(row, 'tumor_cell_line')"
            >{{ cellLinePreview(row.tumor_cell_line) || '肿瘤细胞系' }}</button>
          </template>
          <template #cell-flow_date="{ row }">
            <SynthesisResultButtons
              with-date
              :row="row"
              :date="row.flow_date || ''"
              :group="embeddedResultGroup('flow_date')"
              :can-manage="canUploadGroup(embeddedResultGroup('flow_date'))"
              :weather="flowWeatherFor(row)"
              :can-change-weather="canEditField(row, 'flow_status', { allowCompletedFlowRedetect: true })"
              @split="openSplitResult"
              @toggle="onToggleSlot"
              @open="openResultFiles"
              @weather="onFlowWeather(row)"
            />
          </template>
          <template #cell-owner="{ row }">
            <OwnerChip :value="row.owner" />
          </template>
          <template #actions="{ row }">
            <SynthesisRowActions
              :key="row.id"
              :row="row"
              :layout="rowActionLayout(row)"
              @record="openRecordDetail"
              :can-claim="canClaimRow(row)"
              :claim-title="claimButtonTitle(row)"
              :can-delete="canDeleteRow(row)"
              :delete-title="deleteButtonTitle(row)"
              @detail="openSerumProject"
              @claim="handleClaim"
              @delete="handleDelete"
              @pairing="openPairing"
              @place="placeGroupA"
            />
          </template>
        </WorkbenchSheet>
      </div>

    </WorkbenchTableCard>

    <WorkbenchHeaderMenu v-bind="headerMenuBind">
      <template v-if="headerMenuColumn?.key === 'target_name' && isExcelMode && selectedSheetRowsForColor().length > 1" #extra>
        <div class="wb-hm-sec">
          <div class="wb-hm-sec-hd">批量标记选中 {{ selectedSheetRowsForColor().length }} 行</div>
          <div class="wb-hm-colors">
            <button
              v-for="item in cellColorOptions"
              :key="item.key"
              type="button"
              class="wb-hm-color"
              :title="item.label"
              :style="{ '--swatch': item.swatch }"
              @click="applyBatchTargetColor(item.key); closeHeaderMenu()"
            />
            <button
              type="button"
              class="wb-hm-color is-none"
              title="清除选中行颜色"
              @click="applyBatchTargetColor(null); closeHeaderMenu()"
            />
          </div>
        </div>
      </template>
    </WorkbenchHeaderMenu>

    <WorkbenchDrawer
      v-model="drawerVisible"
      size="min(520px, 100vw)"
      :title="drawerTitle"
      :meta="drawerMeta"
      :row="editingRow"
      :sections="editorSections"
      :disabled="draftSaving"
      :required-keys="draftRequiredKeys"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      @shift="shiftEditor"
    >
      <template #actions>
        <SynthesisRowActions
          :key="editingRow.id"
          drawer
          :row="editingRow"
          :layout="rowActionLayout(editingRow, true)"
          :layout-title="plateLayoutTitle(editingRow)"
          :disabled="!editingRow.id"
          :disabled-title="DRAFT_ACTION_TITLE"
          :can-claim="canClaimRow(editingRow)"
          :claim-title="claimButtonTitle(editingRow)"
          :can-delete="canDeleteRow(editingRow)"
          :delete-title="deleteButtonTitle(editingRow)"
          @detail="openSerumProject"
          @claim="handleClaim"
          @delete="handleDelete"
          @pairing="openPairing"
          @place="placeGroupA"
          @layout="openPlateLayout"
          @duplicate="handleDuplicateTask"
          @adopt="handleAdoptAll"
        />
      </template>
      <template #field="{ field }">
        <el-button v-if="field.key === 'arrival_date' && editingRow.id && editingRow.order_no && editingRow.supply_mode === '合成到货'"
          link type="primary" @click="openShipping(editingRow)">发货信息</el-button>
        <div v-if="field.key === 'affinity_files'" class="affinity-files">
          <div v-for="group in affinityArchiveGroups" :key="group.zip.id" class="affinity-file-row">
            <span class="affinity-file-name" @click="openAffinityPreview(group)">{{ group.zip.original_name }}</span>
            <span class="affinity-file-actions">
              <span class="affinity-file-link" @click="downloadAffinityFile(group.zip)">下载</span>
              <span
                v-if="canManageAffinityFiles"
                class="affinity-file-link is-danger"
                @click="removeAffinityFile(group.zip, true)"
              >删除压缩包</span>
            </span>
          </div>
          <div v-for="file in affinityLooseFiles" :key="file.id" class="affinity-file-row">
            <span class="affinity-file-name" @click="downloadAffinityFile(file)">
              {{ affinityFileKindLabel(file.file_kind) }} · {{ file.original_name }}
            </span>
            <span
              v-if="canManageAffinityFiles"
              class="affinity-file-link is-danger"
              @click="removeAffinityFile(file)"
            >删除</span>
          </div>
        </div>
        <div v-else class="drawer-field-stack">
          <div class="drawer-control">
            <WorkbenchStatusEditor
              v-if="field.key === 'status' && flowPending"
              :value="flowPageStatusText(editingRow.flow_status)"
              :options="flowPageStatusOptions"
              :type="flowPageStatusTone(editingRow.flow_status)"
              :editable="canEditFlowPageStatus(editingRow)"
              @change="(val) => onFlowPageStatusChange(editingRow, val)"
              @locked="notifyLocked(fieldLockReason(editingRow, 'flow_status'))"
            />
            <WorkbenchStatusEditor
              v-else-if="field.key === 'status' && isVhhEng(editingRow)"
              :value="vhhStatusLabel(editingRow)"
              :options="vhhStatusOptions"
              :type="statusTone(vhhStatusLabel(editingRow))"
              :editable="vhhStatusEditable(editingRow)"
              @change="(val) => onVhhStatusChange(editingRow, val)"
              @locked="notifyLocked(vhhStatusLockReason(editingRow))"
            />
            <SynthesisAssayStatusEditor
              v-else-if="field.key === 'status' && assayStatusBadges(editingRow).length"
              :key="editingRow.id"
              :badges="assayStatusBadges(editingRow)"
              :editable="canEditAssayStatuses(editingRow)"
              @change="(change) => updateAssayStatus(editingRow, change)"
              @locked="(badge) => notifyLocked(badge.lockReason)"
            />
            <button
              v-else-if="field.key === 'transient_cell_line' || field.key === 'tumor_cell_line'"
              type="button"
              class="cell-line-open"
              @click="openCellLineDialog(editingRow, field.key)"
            >
              <span class="cell-line-open-text" :class="{ 'is-empty': !cellLinePreview(editingRow[field.key]) }">
                {{ cellLinePreview(editingRow[field.key]) || '一行一个细胞系' }}
              </span>
            </button>
            <el-autocomplete
              v-else-if="isCodeField(field.key)"
              v-model="editingRow[field.key]"
              style="width: 100%;"
              :debounce="0"
              :disabled="!canEditField(editingRow, field.key)"
              :fetch-suggestions="(q, cb) => fetchCodeSuggestions(field.key, q, cb)"
              @select="persistRow(editingRow, field.key)"
              @blur="persistRow(editingRow, field.key)"
            >
              <template #default="{ item }">
                <div class="code-suggest-row">
                  <span class="code-suggest-val">{{ item.value }}</span>
                  <span v-if="item.hint" class="code-suggest-hint">{{ item.hint }}</span>
                </div>
              </template>
            </el-autocomplete>
            <WorkbenchDrawerField v-else v-bind="drawerFieldBind(field)" />
            <span
              v-if="drawerLockReason(field)"
              class="drawer-lock-mask"
              @mouseenter="syncDrawerLockTitle($event, drawerLockReason(field))"
              @click="notifyLocked(drawerLockReason(field))"
            />
          </div>
          <div v-if="field.key === 'strategy_url' && strategyHref(editingRow?.strategy_url)" class="strategy-open-row">
            <a
              class="strategy-open-link"
              :href="strategyHref(editingRow.strategy_url)"
              target="_blank"
              rel="noopener noreferrer"
              @click.stop
            >打开策略地址</a>
          </div>

          <div
            v-if="fieldDrift(editingRow, field.key)"
            class="drift-banner"
            :title="`来源最新：${fieldDrift(editingRow, field.key).remote}（右键复制）`"
            @contextmenu.prevent="copyBannerCode(fieldDrift(editingRow, field.key).remote)"
          >
            <span class="drift-banner-text">
              来源最新：<strong>{{ fieldDrift(editingRow, field.key).remote }}</strong>
            </span>
            <button
              v-if="canFullEdit"
              type="button"
              class="drift-adopt-btn"
              @click="handleAdoptField(editingRow, field.key)"
            >
              采用
            </button>
          </div>
          <div
            v-if="fieldDuplicateWarning(editingRow, field.key)"
            class="drift-banner"
            :title="`${fieldDuplicateWarning(editingRow, field.key)}（右键复制编号）`"
            @contextmenu.prevent="copyDuplicateCode(editingRow, field.key)"
          >
            <span class="drift-banner-text">
              {{ fieldDuplicateWarning(editingRow, field.key) }}
            </span>
          </div>
        </div>
      </template>
    </WorkbenchDrawer>
    <SynthesisPairingDialog v-model="pairingVisible" :row="pairingRow" />
    <SynthesisResultDialog
      v-if="resultGroup"
      ref="resultDialog"
      :key="`${resultRow?.id}:${resultKind}`"
      v-model="resultVisible"
      :row="resultRow"
      :title="resultGroup.label"
      :slots="resultGroup.slots"
      :can-manage="canManageResultFiles"
      @files="onResultFiles"
    />
    <el-dialog v-model="shippingVisible" title="发货信息" width="min(620px, 94vw)" append-to-body>
      <div>订单号　{{ shippingRow?.order_no }}</div>
      <el-table v-loading="shippingLoading" :data="packages" empty-text="暂无发货记录" max-height="420">
        <el-table-column prop="send_out_date" label="发货日期" width="120" />
        <el-table-column prop="goods" label="货名" min-width="130" />
        <el-table-column label="快递单号（点击复制）" min-width="185">
          <template #default="{ row }">
            <el-button link type="primary" @click="copyBannerCode(row.tracking_number)">{{ row.tracking_number }}</el-button>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="shippingVisible = false">关闭</el-button>
        <el-button type="primary" :loading="shippingLoading" @click="loadShipping(true)">向合成公司查询</el-button>
      </template>
    </el-dialog>
    <SynthesisPlateLayoutDialog v-model="plateLayoutVisible" :row="plateLayoutRow" @refreshed="applySavedFields" />
    <el-dialog
      v-model="cellLineVisible"
      :title="cellLineField === 'tumor_cell_line' ? '肿瘤细胞系' : '瞬转细胞系'"
      width="min(420px, 94vw)"
      append-to-body
      :close-on-click-modal="false"
      @closed="cellLineRow = null"
    >
      <el-input
        v-model="cellLineDraft"
        type="textarea"
        :autosize="{ minRows: 8, maxRows: 14 }"
        :readonly="!canEditCellLineDialog || cellLineSaving"
        :placeholder="canEditCellLineDialog ? '一行一个细胞系，可以一次粘贴多行' : '暂无内容'"
      />
      <template #footer>
        <el-button @click="cellLineVisible = false">{{ canEditCellLineDialog ? '取消' : '关闭' }}</el-button>
        <el-button v-if="canEditCellLineDialog" :loading="cellLineSaving" type="primary" @click="submitCellLineDialog">确定</el-button>
      </template>
    </el-dialog>
    <input
      ref="officeInput"
      class="affinity-excel-picker"
      type="file"
      @change="onOfficePicked"
    />
    <input
      ref="rawFolderInput"
      class="affinity-excel-picker"
      type="file"
      multiple
      webkitdirectory
      @change="onRawFolderPicked"
    />
    <ElDialog
      :model-value="Boolean(resultStage)"
      :title="resultStageTitle || '附件预览'"
      :before-close="closeResultStage"
      :show-close="false"
      append-to-body
      destroy-on-close
      fullscreen
      @open-auto-focus="$refs.resultCloseButton?.focus()"
    >
    <div v-if="resultStage" class="affinity-excel-stage" :aria-busy="resultBusy">
      <div class="affinity-excel-stage-bar">
        <strong>{{ resultStageTitle }}</strong>
        <span class="affinity-excel-stage-actions">
          <button v-if="stageBrowseAll && canUploadStage" :disabled="resultBusy" type="button" class="affinity-file-link" @click="pickStageFile">上传文件</button>
          <button v-if="resultStage.entry?.directory && canUploadStage" :disabled="resultBusy" type="button" class="affinity-file-link" @click="pickRawFolder(resultStage)">上传文件夹</button>
          <button v-if="!resultStage.split && !resultStage.directory && canUploadStage" :disabled="resultBusy" type="button" class="affinity-file-link" @click="pickStageFile">再上传</button>
          <button v-if="!resultStage.split && !resultStage.directory && canUploadStage && resultStage.file" :disabled="resultBusy" type="button" class="affinity-file-link is-danger" @click="removeStageFile(resultStage.file)">删除</button>
          <button v-if="!resultStage.split && resultStage.file && !resultStage.directory" type="button" class="affinity-file-link" @click="downloadAffinityFile(resultStage.file)">下载</button>
          <button ref="resultCloseButton" type="button" class="affinity-file-link" @click="closeResultStage">关闭</button>
        </span>
      </div>
      <div class="affinity-excel-stage-body" :class="{ 'is-split': (resultStage.directory || resultStage.split) && !rawFolderStage }">
        <div v-if="resultStage.split" class="affinity-excel-stage-files">
          <section v-for="entry in resultStage.group.slots" :key="entry.kind" class="affinity-excel-stage-slot">
            <div class="affinity-excel-stage-slot-head">
              <strong>{{ entry.label }}</strong>
              <button v-if="canUploadStage" :disabled="resultBusy" type="button" class="affinity-file-link" @click="pickSplitFile(entry)">上传文件</button>
            </div>
            <div v-for="file in filesOfKind(entry.kind)" :key="file.id" class="affinity-excel-stage-file">
              <button
                type="button"
                class="synthesis-result-name"
                :class="{ 'is-active': resultStage.file?.id === file.id }"
                @click="resultStage.file = file"
              >{{ file.original_name }}</button>
              <button type="button" class="affinity-file-link" @click="downloadAffinityFile(file)">下载</button>
              <button v-if="canUploadStage" :disabled="resultBusy" type="button" class="affinity-file-link is-danger" @click="removeStageFile(file)">删除</button>
            </div>
            <p v-if="!filesOfKind(entry.kind).length" class="synthesis-result-hint">还没有文件。</p>
          </section>
        </div>
        <div v-else-if="stageBrowseAll" class="affinity-excel-stage-files" :class="{ 'is-affinity': resultStage.entry?.kind === 'affinity_excel' }">
          <button
            v-if="stageDropKind === 'affinity_excel'"
            type="button"
            class="affinity-drop is-affinity"
            :class="{ 'is-over': stageDropOver }"
            :disabled="resultBusy"
            @click="onStageDropClick"
            @dragenter.prevent="onStageDragEnter"
            @dragover.prevent="onStageDragOver"
            @dragleave.prevent="onStageDragLeave"
            @drop.prevent="onStageDrop"
            @dragend="resetStageDrop"
          >
            <el-icon class="affinity-drop-icon"><UploadFilled /></el-icon>
            <strong>{{ resultBusy ? '正在上传…' : '拖拽或点击上传' }}</strong>
            <span>只收 xls、xlsx，多份都留着</span>
          </button>
          <div v-for="file in stageFiles" :key="file.id" class="affinity-excel-stage-file">
            <button
              type="button"
              class="synthesis-result-name"
              :class="{ 'is-active': resultStage.file?.id === file.id }"
              @click="resultStage.file = file"
            >{{ file.original_name }}</button>
            <button type="button" class="affinity-file-link" @click="downloadAffinityFile(file)">下载</button>
            <button v-if="canUploadStage" :disabled="resultBusy" type="button" class="affinity-file-link is-danger" @click="removeStageFile(file)">删除</button>
          </div>
          <p v-if="!stageFiles.length" class="synthesis-result-hint">还没有文件。</p>
        </div>
        <div v-else-if="resultStage.directory" class="affinity-excel-stage-files is-folders">
          <button
            v-if="stageDropKind === 'affinity_raw'"
            type="button"
            class="affinity-drop is-raw"
            :class="{ 'is-over': stageDropOver }"
            :disabled="resultBusy"
            @click="onStageDropClick"
            @dragenter.prevent="onStageDragEnter"
            @dragover.prevent="onStageDragOver"
            @dragleave.prevent="onStageDragLeave"
            @drop.prevent="onStageDrop"
            @dragend="resetStageDrop"
          >
            <el-icon class="affinity-drop-icon"><UploadFilled /></el-icon>
            <strong>{{ resultBusy ? '正在上传…' : '拖拽或点击上传' }}</strong>
            <span>拖入文件夹，散文件不收</span>
          </button>
          <div v-for="folder in rawFolders" :key="folder.key" class="affinity-excel-stage-file">
            <span class="synthesis-raw-folder-name">{{ folder.label }}</span>
            <button type="button" class="affinity-file-link" @click="downloadRawFolder(folder)">下载</button>
            <button v-if="canUploadStage" :disabled="resultBusy" type="button" class="affinity-file-link is-danger" @click="removeStageFile(folder.files[0], folder.label)">删除</button>
          </div>
          <p v-if="!rawFolders.length" class="synthesis-result-hint">还没有文件夹。</p>
        </div>
        <FilePreviewer
          v-if="resultStage.file && !rawFolderStage"
          :key="resultStage.file.id"
          class="affinity-excel-stage-view"
          :source-url="resultStageUrl"
          :file-name="resultStage.file.original_name"
          :mime-type="resultStage.file.mime_type || ''"
          :fit-sheet="resultStage.file.file_kind === 'affinity_excel' ? 'affinity' : ''"
          height="100%"
        />
        <p v-else-if="!rawFolderStage" class="synthesis-result-hint">{{ resultBusy ? '正在处理附件…' : '点文件名在这里预览。' }}</p>
      </div>
    </div>
    </ElDialog>
    <ElDialog
      :model-value="Boolean(affinityArchivePreview)"
      :title="affinityArchivePreview ? affinityArchivePreview.zip.original_name : '压缩包'"
      width="min(520px, 94vw)"
      append-to-body
      @update:model-value="onAffinityPreviewVisible"
    >
      <div v-if="affinityArchivePreview">
        <div v-for="file in affinityArchivePreview.files" :key="file.id" class="affinity-file-row">
          <span>{{ affinityFileKindLabel(file.file_kind) }} · {{ file.original_name }}</span>
          <span class="affinity-file-actions">
            <span class="affinity-file-link" @click="downloadAffinityFile(file)">下载</span>
            <span
              v-if="canManageAffinityFiles"
              class="affinity-file-link is-danger"
              @click="removeAffinityFile(file)"
            >删除</span>
          </span>
        </div>
        <p v-if="!affinityArchivePreview.files.length" class="affinity-file-hint">这个压缩包里没有列出文件。</p>
      </div>
    </ElDialog>
  </div>
</template>

<script>
import {
  Download,
  Refresh,
  Search,
  Tools,
  UploadFilled,
} from '@element-plus/icons-vue'
import {
  ElAutocomplete,
  ElButton,
  ElCheckbox,
  ElDatePicker,
  ElDialog,
  ElTable,
  ElTableColumn,
  ElIcon,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElOptionGroup,
  ElPopover,
} from 'element-plus'
import { useUserStore } from '@vben/stores'

import AdvancedOpsBar from '#/components/AdvancedOpsBar.vue'
import ListFilterSelect from '#/components/ListFilterSelect.vue'
import {
  CELL_COLOR_OPTIONS,
  cellColorClass,
  fieldOptionLists,
  syncDrawerControlTooltip,
  uniqueTargetCodes,
  useDrawerRouteGuard,
  WorkbenchColorMark,
  WorkbenchDataTable,
  WorkbenchDrawer,
  WorkbenchDrawerField,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderLabel,
  WorkbenchHeaderMenu,
  WorkbenchPriorityCell,
  WorkbenchSheet,
  WorkbenchSortCell,
  WorkbenchSortHeader,
  WorkbenchTargetFilter,
  workbenchCrudMixin,
  workbenchDrawerMixin,
  workbenchExcelMixin,
  workbenchQueueSortMixin,
  workbenchTargetMixin,
  workbenchHeaderMenuMixin,
  WorkbenchStatusEditor,
  WorkbenchTableCard,
  WorkbenchViewToggle,
  WORKBENCH_VIEW,
} from '#/components/workbench'
import {
  adoptDiscoverySynthesisSource,
  checkRemoteDiscoverySynthesis,
  claimDiscoverySynthesis,
  deleteDiscoverySynthesis,
  deleteSynthesisFile,
  downloadSynthesisFile,
  downloadSynthesisRawFolder,
  exportDiscoverySynthesisList,
  fetchDiscoverySynthesisColumnValues,
  fetchDiscoverySynthesisList,
  fetchDiscoverySynthesisOptions,
  reorderDiscoverySynthesis,
  listSynthesisFiles,
  saveDiscoverySynthesis,
  synthesisFilePreviewUrl,
  saveDiscoverySynthesisBatch,
  uploadSynthesisFile,
  syncDiscoverySynthesisOrdersNow,
  fetchSynthesisRecordedTargets,
  SYNTHESIS_AFFINITY_EDIT,
  SYNTHESIS_EDIT,
  SYNTHESIS_ENG_EDIT,
  SYNTHESIS_CELL_LINE_EDIT,
  SYNTHESIS_FLOW_EDIT,
  SYNTHESIS_PM_EDIT,
  SYNTHESIS_VIEW_POSITIVE_RATE,
} from '#/api/discoverySynthesis'
import { notifyApiError } from '#/api/errors'
import { FilePreviewer } from '#/components/file-preview'
import { GROUP_A_PLACE, handoffGroupAFromSynthesis } from '#/api/molecularGroupA'
import { skipGlobalErrorHandler } from '#/api/request'
import { SERUM_PAGE_DETAIL } from '#/api/serum'
import { hasAccessCode } from '#/utils/accessCode'
import { downloadListExcel, excelTimestamp } from '#/utils/downloadExcel'
import { listPageMixin } from '#/utils/listPage'
import { createLatestRequest } from '#/utils/latestRequest'
import { loadListFilters, saveListFilters } from '#/utils/listFilterStorage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { fetchShipping } from '#/api/discoverySynthesis'
import { copyToClipboard } from '#/utils/clipboard'
import { downloadBlob } from '#/utils/file-resource'
import { WORKBENCH_PRIORITY_DEFAULT } from '#/utils/serumProjectStatus'
import { applyOptionLists } from '#/utils/optionLists'
import { uniqueNames } from '#/utils/userOptions'
import UserSelect from '#/components/UserSelect.vue'
import SynthesisAssayStatusEditor from './SynthesisAssayStatusEditor.vue'
import OwnerChip from './OwnerChip.vue'
import SynthesisPairingDialog from './SynthesisPairingDialog.vue'
import SynthesisResultButtons from './SynthesisResultButtons.vue'
import SynthesisResultDialog from './SynthesisResultDialog.vue'
import SynthesisPlateLayoutDialog from './SynthesisPlateLayoutDialog.vue'
import SynthesisRowActions from './SynthesisRowActions.vue'
import { officeDrop, rawFoldersFromTransfer } from './affinityStageDrop'
import { hasSynthesisFocus, takeSynthesisFocus } from './synthesisFocus'
import { openSerumProject } from '../openSerumProject'
import {
  AFFINITY_EDIT_FIELD_KEYS,
  AFFINITY_STATUS_OPTIONS,
  assayComboTerm,
  cancelledMode,
  CLAIM_RETURN_DAYS,
  CREATE_REQUIRED_FIELDS,
  DRAFT_LOCKED_FIELD_KEYS,
  EDITOR_SECTIONS,
  ENG_LOCKED_FIELD_KEYS,
  ENG_ROW_MESSAGE,
  ENGINEERING_EDITOR_SECTIONS,
  ENGINEERING_REQUIRED_FIELDS,
  FIELDS,
  CELL_LINE_EDIT_FIELD_KEYS,
  FLOW_EDIT_FIELD_KEYS,
  FLOW_PAGE_LIST_EXTRAS,
  FLOW_PAGE_ONLY_KEYS,
  FLOW_PAGE_STATUS_OPTIONS,
  FLOW_PENDING_DRAWER_HIDDEN_KEYS,
  FLOW_PENDING_HIDDEN_KEYS,
  FLOW_PENDING_SHEET_COLUMN_ORDER,
  FLOW_PENDING_SHEET_COLUMNS,
  FLOW_PENDING_VIEW_PREFS_KEY,
  flowPageStatusText,
  flowPageStatusTone,
  flowPositiveRateText,
  affinityAssayBadgeText,
  flowAssayBadgeText,
  flowDateWeather,
  flowPlanDateCellClass,
  flowPlanDateDisabled,
  flowPlanDateDisplay,
  flowPlanDateLocked as isFlowPlanDateLocked,
  flowPlanDateText,
  flowPlanDateToneClass,
  flowPlanNextMode,
  targetNameTone,
  cellLinePreview as formatCellLinePreview,
  normalizeCellLineText,
  withAssayCellLineColumn,
  withCancelledMode,
  withSynthesisPlanDate,
  withFlowAssayCellLines,
  withFlowPageColumns,
  flowPendingPlaceAfter,
  FLOW_FILTER_OPTIONS,
  FLOW_STATUS_OPTIONS,
  HEADER_MENU_COLUMNS,
  isEngineeringRow,
  isTransfectionOrderNo,
  isVhhSequenceEng,
  VHH_STATUS_OPTIONS,
  vhhStatusText,
  PM_EDIT_FIELD_KEYS,
  QUEUE_TERMINAL_STATUSES,
  SHEET_COLUMN_ORDER,
  SHEET_COLUMNS,
  SHEET_HEADER_ALIASES,
  STATUS_FILTER_GROUPS,
  STATUS_VIEWS,
  RESULT_GROUPS,
  RESULT_PLACE_AFTER,
  RESULT_RATES,
  RESULT_UPLOAD_KINDS,
  restoreCancelledFilters,
  syncCancelledScope,
  synthesisActionLayout,
  synthesisActionWidth,
  synthesisListRowClass,
  SYNTHESIS_VIEW_PREFS_KEY,
  TRANSFECTION_ORDER_NO_MESSAGE,
  withoutFlowPendingHidden,
  WORKBENCH_COLUMNS,
} from './synthesisColumns'

const RATE_KEYS = new Set(RESULT_RATES.map((rate) => rate.key))

function columnsForRates(canView) {
  if (canView) return WORKBENCH_COLUMNS
  return WORKBENCH_COLUMNS.filter((column) => !RATE_KEYS.has(column.key))
}

function placeAfterForRates(canView) {
  if (canView) return RESULT_PLACE_AFTER
  const place = {}
  for (const [key, anchor] of Object.entries(RESULT_PLACE_AFTER)) {
    if (RATE_KEYS.has(key)) continue
    place[key] = anchor === 'affinity_positive_rate' ? 'affinity_result' : anchor
  }
  return place
}

const BADGE_TEXT = Object.freeze({
  亲和力待检测: '待测',
  亲和力检测中: '测中',
  亲和力已完成: '完成',
  亲和力不适用: '不做',
  流式待检测: '待测',
  流式已完成: '完成',
  流式不适用: '不做',
})
const badgeOptions = (values) =>
  Object.freeze(values.filter((value) => BADGE_TEXT[value]).map((value) => ({ value, label: BADGE_TEXT[value] })))
const AFFINITY_BADGE_OPTIONS = badgeOptions(AFFINITY_STATUS_OPTIONS)
const FLOW_BADGE_OPTIONS = badgeOptions(FLOW_STATUS_OPTIONS)
const FIELD_LABELS = Object.freeze({
  ...Object.fromEntries(Object.values(FIELDS).map((field) => [field.key, field.label])),
  target: '靶点',
  affinity_status: '亲和力状态',
  flow_status: '流式状态',
})
/** 选项接口里的名单字段 -> optionLists 的字段键。 */
const NAME_OPTION_SOURCES = {
  owners: 'owner',
  pms: 'pm',
  order_senders: 'order_sender',
  affinity_owners: 'affinity_owner',
}
const COMPLETED_ASSAY_MESSAGE = '工单已完成，不能再改实验状态；需要重新检测请先打回待检测'
const ASSAY_MAIN_STATUS_MESSAGE = '实验员只能把已完成的工单打回待检测，或把工单改为已取消'
const ASSAY_STATUS_KEYS = new Set(['affinity_status', 'flow_status'])
const DRAFT_ACTION_TITLE = '工单保存后才能操作'
const UNCLAIMED_OWNER = '无人问津'
function badgeTone(status) {
  if (status?.endsWith('已完成') || status === '流式不适用' || status === '亲和力不适用') return 'done'
  if (status?.endsWith('检测中')) return 'run'
  return 'wait'
}
const breakdownItem = (value, label, tone = badgeTone(value)) => ({ value, label, tone })
const FLOW_TONES = { '流-待测': 'wait', '流-完成': 'done', '流·不做': 'skip' }
const ASSAY_FLOW_ITEMS = FLOW_FILTER_OPTIONS.map(value => breakdownItem(value, value, FLOW_TONES[value] || 'run'))
/** 子弹窗：整单一排按钮，其下亲和力（行）× 流式（列）交叉表，格子是两项同时满足的组合，末行末列是合计。 */
const ASSAY_BREAKDOWN = Object.freeze({
  main: [breakdownItem('待检测', '待检测'), breakdownItem('检测中', '检测中')],
  flows: ASSAY_FLOW_ITEMS,
  affinities: [
    breakdownItem('亲和力待检测', '亲·待检'),
    breakdownItem('亲和力检测中', '亲·测中'),
    breakdownItem('亲和力不适用', '亲·不做', 'skip'),
    breakdownItem('亲和力已完成', '亲·完成'),
  ].map((row) => ({
    ...row,
    combos: ASSAY_FLOW_ITEMS.map((flow) =>
      breakdownItem(assayComboTerm(row.value, flow.value), `${row.label} 且 ${flow.label}`, 'combo'),
    ),
  })),
  all: breakdownItem('', '全部待检测、检测中', 'all'),
})

function emptyQuery() {
  return {
    page: 1,
    limit: 20,
    keyword: '',
    order_no: '',
    synthesis_code: '',
    target_name: '',
    target_type: '',
    mouse_strain: '',
    selection_method: '',
    affinity_result: '',
    owner: '',
    pm: '',
    order_sender: '',
    affinity_owner: '',
    is_rechoose: '',
    status: '',
    priority: '',
    order_kind: '',
    supply_mode: '',
    synthetic_corp: '',
    study_type: '',
    project_code: '',
    eng_type: '',
    eng_method: '',
    batch_label: '',
    flow_note: '',
    report_reason: '',
    remark: '',
    view_group: '',
    quick_filter: '',
    sort_field: '',
    sort_dir: '',
  }
}

let flowPlanSheetEditRender = null

export default {
  name: 'DiscoverySynthesisProgress',
  // 视图属于各自的缓存实例。用全局 $route 推断会把离开页的筛选写到目标视图。
  props: { flowPending: Boolean },
  mixins: [
    workbenchExcelMixin,
    workbenchQueueSortMixin,
    workbenchDrawerMixin,
    workbenchCrudMixin,
    workbenchTargetMixin,
    listPageMixin,
    workbenchHeaderMenuMixin,
    listTableLockMixin,
  ],
  listFilterKey: 'synthesisProgress',
  workbenchFields: FIELDS,
  workbenchApi: {
    list: fetchDiscoverySynthesisList,
    save: saveDiscoverySynthesis,
    saveBatch: saveDiscoverySynthesisBatch,
    remove: deleteDiscoverySynthesis,
    export: exportDiscoverySynthesisList,
    exportName: '合成进度',
    columnValues: fetchDiscoverySynthesisColumnValues,
    reorder: reorderDiscoverySynthesis,
    errors: { load: { default: '加载合成与验证列表失败' } },
  },
  workbenchSheet: { columns: SHEET_COLUMNS, order: SHEET_COLUMN_ORDER, aliases: SHEET_HEADER_ALIASES },
  components: {
    FilePreviewer,
    AdvancedOpsBar,
    ElAutocomplete,
    ElButton,
    ElCheckbox,
    ElDatePicker,
    ElDialog,
    ElTable,
    ElTableColumn,
    ElIcon,
    ElInput,
    UploadFilled,
    ElOption,
    ElOptionGroup,
    ElPopover,
    ListFilterSelect,
    OwnerChip,
    Search,
    UserSelect,
    SynthesisAssayStatusEditor,
    SynthesisPairingDialog,
    SynthesisPlateLayoutDialog,
    SynthesisResultButtons,
    SynthesisResultDialog,
    SynthesisRowActions,
    Tools,
    WorkbenchColorMark,
    WorkbenchDataTable,
    WorkbenchDrawer,
    WorkbenchDrawerField,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderLabel,
    WorkbenchHeaderMenu,
    WorkbenchPriorityCell,
    WorkbenchSheet,
    WorkbenchSortCell,
    WorkbenchSortHeader,
    WorkbenchStatusEditor,
    WorkbenchTableCard,
    WorkbenchTargetFilter,
    WorkbenchViewToggle,
  },
  setup() {
    useDrawerRouteGuard()
    const userStore = useUserStore()
    return {
      DRAFT_ACTION_TITLE,
      Download,
      fetchSynthesisRecordedTargets,
      flowPageStatusText,
      flowPageStatusTone,
      Refresh,
      userStore,
      vhhStatusOptions: VHH_STATUS_OPTIONS,
    }
  },
  data() {
    return {
      loading: false,
      placingGroupA: false,
      syncingNow: false,
      list: [],
      total: 0,
      stats: {
        all: 0,
        wait_order: 0,
        synthesizing: 0,
        assay: 0,
        completed: 0,
        engineering: 0,
        cancelled: 0,
        unassigned: 0,
        has_drift: 0,
      },
      showAdvancedOps: false,
      draftRow: null,
      draftSaving: false,
      syntheticDateRange: [],
      arrivalDateRange: [],
      flowDateRange: [],
      affinityDateRange: [],
      affinityPreviewZipId: null,
      affinityFileRequest: 0,
      removingAffinity: false,
      cellLineVisible: false,
      cellLineSaving: false,
      cellLineField: '',
      cellLineDraft: '',
      cellLineRow: null,
      planDateHold: null,
      listQuery: emptyQuery(),
      optionLists: {
        ...fieldOptionLists(FIELDS),
        owner: [],
        pm: [],
        order_sender: [],
        affinity_owner: [],
      },
      statusViews: STATUS_VIEWS,
      flowTextKeys: ['flow_recheck_note', 'flow_detect_item', 'flow_tumor_line'],
      flowCell: null,
      assayCardEl: null,
      assayBreakdownVisible: false,
      assayBreakdown: ASSAY_BREAKDOWN,
      assayBreakdownRequest: createLatestRequest(),
      assayBreakdownCounts: null,
      assayBreakdownLoading: false,
      assayBreakdownSlow: false,
      pairingVisible: false,
      pairingRow: null,
      resultVisible: false,
      resultRow: null,
      resultKind: '',
      resultStage: null,
      resultSession: 0,
      resultBusy: false,
      pendingSlot: null,
      pendingFolder: null,
      stageDropOver: false,
      stageDragDepth: 0,
      shippingVisible: false,
      shippingLoading: false,
      shippingRow: null,
      shippingRequest: 0,
      packages: [],
      plateLayoutVisible: false,
      plateLayoutRow: null,
      headerMenuColumns: HEADER_MENU_COLUMNS,
      cellColorOptions: CELL_COLOR_OPTIONS,
      remoteDuplicatesById: {},
      remoteCandidatesById: {},
      remoteUnavailableWarned: false,
      listLoaded: false,
    }
  },
  computed: {
    actionColumnWidth() {
      return synthesisActionWidth(this.list, this.rowActionLayout)
    },
    pageTitle() {
      return this.flowPending ? '流式待检测' : '合成与验证'
    },
    pageSubtitle() {
      return this.flowPending
        ? '按流式状态查看同一批工单，筛选和显示字段单独保存。'
        : '跟踪算法挑选序列的合成到货，以及流式结合与亲和力实验验证进度。'
    },
    viewPrefsStorageKey() {
      return this.flowPending ? FLOW_PENDING_VIEW_PREFS_KEY : SYNTHESIS_VIEW_PREFS_KEY
    },
    canFullEdit() {
      return hasAccessCode(this.userStore.userInfo, SYNTHESIS_EDIT)
    },
    canPmEdit() {
      return hasAccessCode(this.userStore.userInfo, SYNTHESIS_PM_EDIT)
    },
    canEngEdit() {
      return hasAccessCode(this.userStore.userInfo, SYNTHESIS_ENG_EDIT)
    },
    canAffinityEdit() {
      return hasAccessCode(this.userStore.userInfo, SYNTHESIS_AFFINITY_EDIT)
    },
    canFlowEdit() {
      return hasAccessCode(this.userStore.userInfo, SYNTHESIS_FLOW_EDIT)
    },
    canCellLineEdit() {
      return hasAccessCode(this.userStore.userInfo, SYNTHESIS_CELL_LINE_EDIT)
    },
    canViewPositiveRate() {
      return hasAccessCode(this.userStore.userInfo, SYNTHESIS_VIEW_POSITIVE_RATE)
    },
    flowPageStatusOptions() {
      const options = this.flowPending
        ? FLOW_PAGE_STATUS_OPTIONS
        : FLOW_PAGE_STATUS_OPTIONS.filter((item) => item !== '待检测')
      return options.map((item) => (item === '需重检' ? '流-重测' : item))
    },
    flowPagePlaceMissing() {
      if (!this.flowPending) return { assay_cell_lines: 'remark', flow_plan_date: 'assay_cell_lines' }
      return {
        transient_cell_line: 'remark',
        tumor_cell_line: 'transient_cell_line',
        flow_recheck: 'status',
        flow_recheck_note: 'flow_recheck',
        flow_detect_item: 'flow_recheck_note',
        flow_tumor_line: 'flow_detect_item',
        flow_has_cell: 'flow_tumor_line',
        flow_plan_date: 'flow_has_cell',
      }
    },
    assayCellLineMinWidth() {
      let need = 220
      for (const row of this.list || []) {
        need = Math.max(
          need,
          this.cellLineSidePx(row?.transient_cell_line) + this.cellLineSidePx(row?.tumor_cell_line) + 12,
        )
      }
      return need
    },
    workbenchColumns() {
      const columns = columnsForRates(this.canViewPositiveRate)
      const visible = this.flowPending ? withoutFlowPendingHidden(columns) : columns
      const lined = this.flowPending
        ? withFlowAssayCellLines(withFlowPageColumns(visible, FLOW_PAGE_LIST_EXTRAS))
        : visible
      const linedReady = this.flowPending ? lined : withAssayCellLineColumn(lined)
      const ready = this.flowPending ? linedReady : withSynthesisPlanDate(linedReady, 'assay_cell_lines')
      return ready.map((column) => {
        if (column.key === 'actions') return { ...column, width: this.actionColumnWidth }
        if (!this.flowPending && column.key === 'status') return { ...column, minWidth: 144 }
        if (!this.flowPending && column.key === 'assay_cell_lines') return { ...column, minWidth: this.assayCellLineMinWidth }
        return column
      })
    },
    resultPlaceAfter() {
      const place = placeAfterForRates(this.canViewPositiveRate)
      return this.flowPending ? flowPendingPlaceAfter(place) : place
    },
    columnPickerHint() {
      if (this.flowPending) {
        const rate = this.canViewPositiveRate ? '和流式阳性率' : ''
        return `勾选列表里要显示的列。流式日期勾上就带上传按钮。功能实验${rate}可以单独关掉，不进 Excel。拖动可调序，序号和操作固定，贴在原列旁的结果列不能拖走。点圆点切换字体颜色，只对自己生效。`
      }
      const rates = this.canViewPositiveRate ? '和阳性率' : ''
      return `勾选列表里要显示的列。亲和力日期、流式日期勾上就带上传按钮。其余结果列${rates}可以单独关掉，不进 Excel。拖动可调序，序号和操作固定，贴在原列旁的结果列不能拖走。点圆点切换字体颜色，只对自己生效。`
    },
    canManageAffinityFiles() {
      const row = this.editingRow
      return Boolean(row?.id) && this.canEditField(row, 'affinity_date')
    },
    canEditCellLineDialog() {
      return Boolean(this.cellLineRow) && this.canEditField(this.cellLineRow, this.cellLineField)
    },
    canUploadAffinityExcel() {
      return this.canFullEdit || this.canAffinityEdit
    },
    canUploadStage() {
      const group = this.resultStage?.group
      if (!group) return false
      return this.canUploadGroup(group)
    },
    resultStageTitle() {
      const stage = this.resultStage
      if (!stage) return ''
      return stage.file?.original_name || stage.entry?.label || (stage.split ? stage.group?.label : '') || ''
    },
    resultStageUrl() {
      const id = this.resultStage?.file?.id
      return id ? synthesisFilePreviewUrl(id) : ''
    },
    stageBrowseAll() {
      return this.resultStage?.entry?.browse === 'all'
    },
    stageDropKind() {
      const kind = this.resultStage?.entry?.kind
      if (!this.canUploadStage) return ''
      if (kind === 'affinity_excel' || kind === 'affinity_raw') return kind
      return ''
    },
    rawFolderStage() {
      const stage = this.resultStage
      return Boolean(stage?.directory && !stage.split && stage.entry?.browse !== 'all')
    },
    stageFiles() {
      const kind = this.resultStage?.entry?.kind
      if (!kind || !this.stageBrowseAll) return []
      return (this.resultStage?.files || []).filter((item) => item.file_kind === kind)
    },
    rawFolders() {
      const files = (this.resultStage?.files || []).filter((item) => item.file_kind === 'affinity_raw')
      const groups = []
      const byKey = new Map()
      files.forEach((file) => {
        const parts = String(file.storage_path || '').split('/').filter(Boolean)
        const grouped = parts[0] === 'synthesis_progress' && parts.length >= 5
        const key = grouped ? `${parts[2]}/${parts[3]}` : `file-${file.id}`
        const label = grouped ? parts[3] : '文件夹'
        if (!byKey.has(key)) {
          const folder = { key, label, files: [] }
          byKey.set(key, folder)
          groups.push(folder)
        }
        byKey.get(key).files.push(file)
      })
      return groups
    },
    canManageResultFiles() {
      const group = this.resultGroup
      if (!this.resultRow?.id || !group) return false
      if (group.manage === 'shared') return this.canFullEdit || this.canPmEdit || this.canAffinityEdit || this.canFlowEdit
      if (group.manage === 'affinity') return this.canFullEdit || this.canAffinityEdit
      if (group.manage === 'flow') return this.canFullEdit || this.canFlowEdit
      return this.canFullEdit
    },
    affinityExcelPreviewUrl() {
      return this.resultStageUrl
    },
    columnResultGroups() {
      return RESULT_GROUPS.filter((group) => !group.embed && !(this.flowPending && FLOW_PENDING_HIDDEN_KEYS.has(group.key)))
    },
    resultRates() {
      const rates = this.canViewPositiveRate ? RESULT_RATES : []
      if (!this.flowPending) return rates
      return rates.filter((rate) => !FLOW_PENDING_HIDDEN_KEYS.has(rate.key))
    },
    resultGroup() {
      return RESULT_GROUPS.find((group) => group.key === this.resultKind) || null
    },
    drawerAffinityFiles() {
      return (this.editingRow?.files || []).filter((item) => !RESULT_UPLOAD_KINDS.has(item.file_kind))
    },
    affinityArchiveGroups() {
      const files = this.drawerAffinityFiles
      return files.filter((item) => item.file_kind === 'zip').map((zip) => {
        const prefix = String(zip.storage_path || '').replace(/\.zip$/i, '/')
        const inner = files.filter((item) => item.file_kind !== 'zip' && String(item.storage_path || '').startsWith(prefix))
        return { zip, files: inner }
      })
    },
    affinityLooseFiles() {
      const files = this.drawerAffinityFiles
      const grouped = new Set()
      this.affinityArchiveGroups.forEach((group) => {
        grouped.add(group.zip.id)
        group.files.forEach((file) => grouped.add(file.id))
      })
      return files.filter((item) => !grouped.has(item.id))
    },
    affinityArchivePreview() {
      const id = this.affinityPreviewZipId
      if (id == null) return null
      return this.affinityArchiveGroups.find((group) => group.zip.id === id) || null
    },
    canAssayMainEdit() {
      return this.canAffinityEdit && this.canFlowEdit
    },
    statusFilter() {
      return this.statusTerms.length ? { values: this.statusTerms } : this.headerFilters.status
    },
    statusFilterGroups() {
      return this.flowPending
        ? STATUS_FILTER_GROUPS.filter((group) => group.label !== '流式')
        : STATUS_FILTER_GROUPS
    },
    canEdit() {
      return this.canFullEdit || this.canPmEdit || this.canEngEdit || this.canAffinityEdit || this.canFlowEdit || this.canCellLineEdit
    },
    canCreate() {
      return this.canFullEdit || this.canPmEdit || this.canEngEdit
    },
    canClaim() {
      return this.canFullEdit || this.canPmEdit
    },
    canPlaceGroupA() {
      return hasAccessCode(this.userStore.userInfo, GROUP_A_PLACE)
    },
    currentPersonName() {
      const info = this.userStore.userInfo || {}
      const raw = String(info.realName || info.display_name || info.username || '').trim()
      return raw ? raw.split(/\s+/)[0] : ''
    },
    canViewSerumProject() {
      return hasAccessCode(this.userStore.userInfo, SERUM_PAGE_DETAIL)
    },
    activeViewGroup() {
      return this.listQuery.view_group || ''
    },
    statusTerms() {
      const status = this.listQuery.status
      return (Array.isArray(status) ? status : [status]).filter(Boolean)
    },
    quickFilterTitle() {
      if (this.listQuery.quick_filter === 'has_drift') {
        return '当前只看和 One 来源不一致的批次。右键取消；左键改看无人问津待认领。'
      }
      if (this.listQuery.quick_filter === 'unassigned') {
        return '当前只看负责人为无人问津的待认领批次。再点取消；右键改看有变更的批次。'
      }
      return '左键只看无人问津待认领；右键只看有变更的批次。'
    },
    editorSections() {
      const sections = this.editingRow?.order_kind === '改造' ? ENGINEERING_EDITOR_SECTIONS : EDITOR_SECTIONS
      const hideFiles = !this.drawerAffinityFiles.length
      return sections.map((section) => ({
        ...section,
        fields: section.fields.filter((field) => {
          const key = field.key || field
          if (hideFiles && key === 'affinity_files') return false
          if (!this.flowPending && key !== 'flow_plan_date' && FLOW_PAGE_ONLY_KEYS.has(key)) return false
          return !(this.flowPending && FLOW_PENDING_DRAWER_HIDDEN_KEYS.has(key))
        }),
      })).filter((section) => section.fields.length)
    },
    isDraftEditing() {
      return Boolean(this.draftRow && this.editingRow === this.draftRow)
    },
    draftRequiredKeys() {
      if (!this.isDraftEditing) return new Set()
      const keys = CREATE_REQUIRED_FIELDS.map(([key]) => key)
      if (this.draftRow.order_kind === '改造') keys.push(...ENGINEERING_REQUIRED_FIELDS.map(([key]) => key))
      return new Set(keys)
    },
    drawerTitle() {
      const row = this.editingRow
      if (!row) return '工单详情'
      if (!row.id) return ['新建工单', String(row.target_name || '').trim()].filter(Boolean).join(' · ')
      const target = String(row.target_name || '').trim()
      const orderNo = String(row.order_no || '').trim()
      const synCode = String(row.synthesis_code || '').trim()
      if (target && orderNo) return `${target} · ${orderNo}`
      return target || orderNo || synCode || '工单详情'
    },
    drawerMeta() {
      const row = this.editingRow
      if (!row) return ''
      if (!row.id) {
        const missing = this.draftMissingFields(row)
        if (missing.length) return `填完必填项后自动保存，还差：${missing.join('、')}`
        return this.draftTypeError(row) || '正在保存…'
      }
      return [
        row.synthesis_order_id,
        row.synthesis_code,
        this.formatCodesText(row.target_codes),
        this.editingIndex < 0 ? '当前筛选结果外' : '',
      ]
        .filter(Boolean)
        .join(' · ')
    },
    hasAdvancedFilters() {
      return Boolean(
        this.listQuery.batch_label ||
          this.listQuery.synthesis_code ||
          this.listQuery.project_code ||
          this.listQuery.pm ||
          this.listQuery.order_sender ||
          this.listQuery.affinity_owner ||
          this.listQuery.is_rechoose ||
          this.listQuery.study_type ||
          this.listQuery.priority ||
          this.listQuery.order_kind ||
          this.listQuery.supply_mode ||
          this.listQuery.selection_method ||
          this.listQuery.status ||
          this.listQuery.synthetic_corp ||
          this.listQuery.eng_type ||
          this.listQuery.eng_method ||
          this.listQuery.flow_note ||
          this.listQuery.report_reason ||
          this.listQuery.remark ||
          this.arrivalDateRange?.length ||
          this.flowDateRange?.length ||
          this.affinityDateRange?.length,
      )
    },
    hasSecondaryFilters() {
      return Boolean(
        this.listQuery.keyword ||
          this.listQuery.order_no ||
          this.listQuery.target_name ||
          this.listQuery.target_type ||
          this.listQuery.mouse_strain ||
          this.listQuery.owner ||
          this.listQuery.affinity_result ||
          this.syntheticDateRange?.length ||
          this.headerFiltering ||
          this.hasAdvancedFilters,
      )
    },
  },
  created() {
    if (this.flowPending) this.rebuildSheetColumns()
    // 筛选已由 mixin 恢复；高级筛选和表头都会同步触发查询，先让阶段和快捷筛选跟上。
    this.$watch(
      () => this.statusFilter,
      (filter) => syncCancelledScope(this.listQuery, filter),
      { immediate: true, flush: 'sync' },
    )
    if (!this.canFullEdit) {
      this.headerMenuColumns = Object.freeze(
        Object.fromEntries(Object.entries(HEADER_MENU_COLUMNS).filter(([key]) => key !== 'synthetic_corp')),
      )
    }
    this.loading = true
    this.loadOptions()
    const remembered = hasSynthesisFocus() && !this.flowPending
    const listing = remembered ? this.openRememberedSynthesis() : this.getList()
    listing.finally(() => {
      this.listLoaded = true
    })
  },
  mounted() {
    this.$nextTick(() => this.restoreAffinityResultColumn())
  },
  watch: {
    activeViewGroup(group) {
      if (group !== 'assay') this.assayBreakdownVisible = false
    },
    assayBreakdownVisible(open) {
      if (open) {
        this.loadAssayBreakdown()
      } else {
        this.assayBreakdownRequest.cancel()
        this.assayBreakdownSlow = false
        this.assayBreakdownLoading = false
      }
    },
    viewMode() {
      this.$nextTick(() => this.restoreAffinityResultColumn())
    },
  },
  activated() {
    if (hasSynthesisFocus() && !this.flowPending) {
      this.openRememberedSynthesis()
      return
    }
    if (this.listLoaded && this.isListDataStale()) this.getList()
  },
  methods: {
    beginFlowCell(row, key) {
      if (!this.flowPending || !row.id || !this.canEditField(row, key)) return
      const original = row[key] ?? ''
      this.flowCell = { id: row.id, key, original, text: original }
      this.$nextTick(() => this.$el.querySelector('.flow-text-editor :is(input, textarea)')?.focus())
    },
    onFlowCellKeydown(event) {
      if (event.isComposing || event.keyCode === 229) return
      if (event.key === 'Escape') {
        event.stopPropagation()
        this.flowCell = null
      } else if (event.key === 'Enter' && (event.target.tagName !== 'TEXTAREA' || event.ctrlKey || event.metaKey)) {
        event.preventDefault()
        event.target.blur()
      }
    },
    commitFlowCell(row, key) {
      const cell = this.flowCell
      if (!cell || cell.id !== row.id || cell.key !== key) return
      this.flowCell = null
      if (cell.text === cell.original || !this.canEditField(row, key)) return
      if ((row[key] ?? '') !== cell.original) {
        ElMessage.warning('该字段已更新，请核对后重新编辑')
        return
      }
      return this.persistRowValue(row, key, cell.text)
    },
    flushDrawer() {
      if (this.flowCell && document.activeElement?.closest('.flow-text-editor')) document.activeElement.blur()
      return workbenchDrawerMixin.methods.flushDrawer.call(this)
    },
    rowActionLayout(row, drawer = false) {
      return synthesisActionLayout(row, {
        flowPending: this.flowPending,
        canClaim: this.canClaim,
        canPlace: this.canPlaceGroupA,
        // 有相应权限但本单状态受限时，保留原禁用提示。
        showDelete: this.canFullEdit || this.engCoversRow(row) || (row.source_one_id ? this.canAssayMainEdit : this.canPmEdit),
        drawer,
        showLayout: drawer && this.showPlateLayout(row),
        canCreate: this.canCreate,
        canFullEdit: this.canFullEdit,
      })
    },
    onSheetKeydownCapture(event) {
      // 操作按钮的空格键交给按钮/下拉菜单，不能触发表格键入编辑。
      if (event.target?.closest?.('.synthesis-row-actions')) return
      workbenchExcelMixin.methods.onSheetKeydownCapture.call(this, event)
    },
    async switchRecordView() {
      if (this.isDraftEditing || this.draftSaving || !await this.flushAllEdits()) return
      this.persistListFilters()
      await this.$router.push({ name: this.flowPending ? 'DiscoverySynthesisProgress' : 'DiscoveryFlowPending' })
    },
    async openRecordDetail(row) {
      if (await this.flushAllEdits()) this.openDrawer(row)
    },
    listFilterStorageKey() {
      return this.flowPending ? 'synthesisFlowPending' : 'synthesisProgress'
    },
    persistListFilters() {
      const key = this.listFilterStorageKey()
      if (!key) return
      // 列头排序只在本次打开有效，重新进入使用各视图的服务端默认顺序。
      saveListFilters(key, {
        ...this.listFilterExtras(),
        listQuery: { ...this.listQuery, sort_field: '', sort_dir: '' },
        headerFilters: this.headerFilters,
      })
    },
    restoreListFilters() {
      const key = this.listFilterStorageKey()
      const state = key ? loadListFilters(key) : null
      if (!state) return
      if (state.listQuery && typeof state.listQuery === 'object') {
        Object.assign(this.listQuery, state.listQuery, { sort_field: '', sort_dir: '' })
      }
      this.restoreHeaderFilters?.(state.headerFilters)
      restoreCancelledFilters(this.listQuery, this.headerFilters)
      this.restoreListFilterExtras(state)
    },
    sheetColumnStore() {
      if (this.flowPending) return FLOW_PENDING_SHEET_COLUMN_ORDER
      return this.$options.workbenchSheet?.order || null
    },
    availableSheetColumns() {
      if (this.flowPending) return FLOW_PENDING_SHEET_COLUMNS
      return withSynthesisPlanDate(this.$options.workbenchSheet?.columns || [], 'tumor_cell_line')
    },
    usesSheetCellSlot(column) {
      return column?.key !== 'status' || this.flowPending
    },
    strategyHref(value) {
      const raw = String(value || '').trim()
      if (!raw) return ''
      const scheme = raw.replace(/[\t\n\r]/g, '').replace(/^[\u0000-\u001F\u0020]+/, '')
      if (/^(javascript|data|vbscript):/i.test(scheme)) return ''
      if (/^[a-z][a-z\d+.-]*:/i.test(scheme) || scheme.startsWith('//') || scheme.startsWith('/')) return raw
      if (/^[a-z\d][\w.-]*\.[a-z]{2,}(?:[/:?#]|$)/i.test(scheme)) return `https://${raw}`
      return raw
    },
    async handleListExport() {
      const api = this.$options.workbenchApi
      const name = this.flowPending ? '流式待检测' : api.exportName
      try {
        await downloadListExcel(() => api.export(this.buildQuery()), `${name}_${excelTimestamp()}.xlsx`)
      } catch (error) {
        notifyApiError(error, { messages: api.errors?.export || { default: '列表导出失败' } })
      }
    },
    restoreAffinityResultColumn() {
      const mark = 'discoverySynthesisShowAffinityResult.v1'
      try {
        if (localStorage.getItem(mark)) return
      } catch {
        return
      }
      const table = this.$refs.workbenchTable
      if (!table) return
      const hidden = table.hiddenKeys || []
      if (hidden.includes('affinity_result')) {
        table.hiddenKeys = hidden.filter((key) => key !== 'affinity_result')
        table.persistColumns()
      }
      try {
        localStorage.setItem(mark, '1')
      } catch {
        /* 记不住就下次再试 */
      }
    },
    savedFieldKeys(fields) {
      const keys = new Set(fields)
      if (keys.has('target_codes') || keys.has('target_name')) {
        keys.add('target_codes')
        keys.add('target_name')
        keys.add('target_type')
      }
      if (keys.has('order_kind')) {
        keys.add('owner')
        keys.add('pm')
      }
      if (keys.has('owner')) {
        keys.add('owner_claimed_at')
      }
      if (keys.has('affinity_date')) {
        keys.add('affinity_result')
      }
      if (keys.has('order_no') || keys.has('synthesis_code') || keys.has('batch_label')) {
        keys.add('source_one_id')
        keys.add('source_one_type')
        keys.add('order_no')
        keys.add('synthesis_code')
        keys.add('batch_label')
      }
      keys.add('status')
      keys.add('affinity_status')
      keys.add('affinity_owner')
      keys.add('flow_status')
      keys.add('flow_recheck')
      keys.add('flow_recheck_note')
      keys.add('flow_detect_item')
      keys.add('flow_tumor_line')
      keys.add('flow_has_cell')
      keys.add('flow_plan_date')
      keys.add('flow_plan_date_next')
      keys.add('flow_plan_history')
      keys.add('flow_redetect')
      keys.add('sort_order')
      keys.add('drift_fields')
      keys.add('has_drift')
      keys.add('target_tb_cell')
      return keys
    },
    canClaimRow(row) {
      if (!this.canClaim || !row?.id) return false
      const owner = String(row.owner || '').trim()
      if (this.canFullEdit) return !owner || owner === '无人问津'
      return (
        owner === '无人问津' ||
        (!owner && !String(row.pm || '').trim()) ||
        (Boolean(this.currentPersonName) && owner === this.currentPersonName && this.canReturnClaim(row))
      )
    },
    canReturnClaim(row) {
      const claimedAt = Date.parse(String(row?.owner_claimed_at || '').replace(' ', 'T'))
      return Number.isFinite(claimedAt) && Date.now() - claimedAt <= CLAIM_RETURN_DAYS * 86400000
    },
    pmOwnerChoices(row) {
      const base = (row?.id && this.rowBaselines.get(row.id)) || row || {}
      const owner = String(base.owner || '').trim()
      const me = this.currentPersonName
      if (!me) return []
      if (owner === '无人问津' || (owner === me && this.canReturnClaim(base))) return [me, '无人问津']
      return []
    },
    claimButtonTitle(row) {
      if (!this.canClaim) return '您没有权限认领合成结果'
      const owner = String(row?.owner || '').trim()
      if (this.canFullEdit) {
        if (!owner) return '标记为无人问津，开放 PM 认领'
        if (owner === '无人问津') return '取消无人问津标记'
        return `该批次已由 ${owner} 负责，如需调整请直接修改负责人`
      }
      if (owner === '无人问津') return '认领该批次合成结果'
      if (!owner) {
        return String(row?.pm || '').trim()
          ? '该批次尚未开放认领，标记为「无人问津」后才能认领'
          : '该批次没有 PM 和负责人，认领后 PM 设为本人'
      }
      if (this.currentPersonName && owner === this.currentPersonName) {
        return this.canReturnClaim(row)
          ? '将该批次改回无人问津'
          : `认领已超过 ${CLAIM_RETURN_DAYS} 天，不能退回「无人问津」`
      }
      return `该批次已被 ${owner} 认领，不可重复认领`
    },
    claimedOwner(row) {
      const base = (row?.id && this.rowBaselines.get(row.id)) || row || {}
      const owner = String(base.owner || '').trim()
      return owner === '无人问津' ? '' : owner
    },
    pmOwnsRow(row) {
      if (!row?.id) return true
      const base = this.rowBaselines.get(row.id) || row
      const me = this.currentPersonName
      return Boolean(me) && me === (this.claimedOwner(base) || String(base.pm || '').trim())
    },
    pmOwnershipReason(row) {
      const owner = this.claimedOwner(row)
      if (owner) return `该工单由 ${owner} 负责，只有负责人可以操作`
      return '该工单还没有负责人，只有本人是 PM 时可以操作'
    },
    canSetOnCreate(fieldKey, draft) {
      if (DRAFT_LOCKED_FIELD_KEYS.has(fieldKey)) return false
      if (fieldKey === 'synthesis_remark') return this.canCreate
      if (this.canFullEdit) return true
      // 兼有 PM 权限时，非改造类工单按 PM 新建，改造实验员的字段要等选成改造类才放开
      const engDraft = this.canEngEdit && (!this.canPmEdit || isEngineeringRow(draft))
      if (engDraft && !ENG_LOCKED_FIELD_KEYS.has(fieldKey)) return true
      return this.canPmEdit && PM_EDIT_FIELD_KEYS.has(fieldKey) && fieldKey !== 'owner'
    },
    engCoversRow(row) {
      return this.canEngEdit && isEngineeringRow((row?.id && this.rowBaselines.get(row.id)) || row)
    },
    canEditField(row, fieldKey, options) {
      if (fieldKey === 'tracking_number' || (fieldKey === 'arrival_date' && row?.shipping_date)) return false
      if (row && !row.id) return this.canSetOnCreate(fieldKey, row)
      if (fieldKey === 'synthesis_remark') return Boolean(row?.id)
      if (fieldKey === 'synthesis_order_id' || fieldKey === 'order_sender') {
        return false
      }
      if (fieldKey === 'order_no' && isTransfectionOrderNo(row?.order_no)) return false
      if (fieldKey === 'sort_order' && this.isQueueTerminalRow(row)) {
        return false
      }
      if (fieldKey === 'flow_plan_date' && row?.id && this.flowPlanDateLocked(row) && !flowPlanNextMode(row)) {
        return false
      }
      if (ASSAY_STATUS_KEYS.has(fieldKey) && this.isCompletedRow(row)) {
        const flowPageStatus = this.flowPending && fieldKey === 'flow_status'
        const sunOnCompleted = Boolean(options?.allowCompletedFlowRedetect) && fieldKey === 'flow_status'
        if (!flowPageStatus && !sunOnCompleted) return false
      }
      if (this.canFullEdit) return true
      if (!ENG_LOCKED_FIELD_KEYS.has(fieldKey) && this.engCoversRow(row)) return true
      if (this.canPmEdit && PM_EDIT_FIELD_KEYS.has(fieldKey)) {
        if (fieldKey === 'owner') return this.pmOwnerChoices(row).length > 0
        if (this.pmOwnsRow(row)) return true
      }
      if (this.canCellLineEdit && CELL_LINE_EDIT_FIELD_KEYS.has(fieldKey)) return true
      if (this.canAffinityEdit && AFFINITY_EDIT_FIELD_KEYS.has(fieldKey)) return true
      if (this.canFlowEdit && FLOW_EDIT_FIELD_KEYS.has(fieldKey)) return true
      if (fieldKey === 'status' && this.canAssayMainEdit) return this.savedStatus(row) !== '已取消'
      return false
    },
    savedStatus(row) {
      const base = (row?.id && this.rowBaselines.get(row.id)) || row
      return String(base?.status || '').trim()
    },
    isCompletedRow(row) {
      return this.savedStatus(row) === '已完成'
    },
    /** 待做PPT、需重检可改。完成不能改。其它状态有流式日期也不能改。 */
    flowPlanDateLocked(row) {
      return isFlowPlanDateLocked(row)
    },
    /** 双权限实验员：已完成可打回待检测，未取消的都可改为已取消。 */
    mainStatusOptions(row) {
      if (this.canFullEdit || this.engCoversRow(row)) return this.optionLists.status
      const status = this.savedStatus(row)
      const reachable = status === '已完成' ? ['待检测', '已取消'] : ['已取消']
      return this.optionLists.status.filter((item) => item === status || reachable.includes(item))
    },
    deleteBlockReason(row) {
      if (row?.source_one_id) {
        if (String(row.status || '').trim() === '已取消') return '工单已取消'
        const canCancel = this.canEditField(row, 'status') && this.mainStatusOptions(row).includes('已取消')
        return canCancel ? '' : '已关联 One 合成订单，不能删除；你没有取消该工单的权限'
      }
      if (this.canFullEdit || this.engCoversRow(row)) return ''
      if (this.canPmEdit) {
        if (!this.pmOwnsRow(row)) return this.pmOwnershipReason(row)
        return String(row?.status || '').trim() === '待下单' ? '' : 'PM 权限只能删除待下单状态的工单'
      }
      return this.canEngEdit ? ENG_ROW_MESSAGE : '您没有权限删除合成与验证工单'
    },
    canDeleteRow(row) {
      return !this.deleteBlockReason(row)
    },
    deleteButtonTitle(row) {
      const reason = this.deleteBlockReason(row)
      if (reason) return reason
      return row?.source_one_id ? '已关联 One 合成订单，不能删除，可改为「已取消」' : '删除该工单'
    },
    rowConfirmSubject(row) {
      const label = [
        String(row?.target_name || '').trim(),
        String(row?.order_no || row?.synthesis_code || row?.batch_label || '').trim(),
      ]
        .filter(Boolean)
        .join(' · ')
      return label ? `工单「${label}」` : '这条工单'
    },
    fieldLockReason(row, key) {
      if (!row || this.canEditField(row, key)) return ''
      if (key === 'tracking_number' || (key === 'arrival_date' && row.shipping_date)) return '由合成公司发货记录提供'
      const label = FIELD_LABELS[key] || '该字段'
      if (key === 'synthesis_order_id' || key === 'order_sender') return `「${label}」由系统自动生成，不能修改`
      if (key === 'order_no' && isTransfectionOrderNo(row.order_no)) return TRANSFECTION_ORDER_NO_MESSAGE
      if (key === 'sort_order' && this.isQueueTerminalRow(row)) return '已结束的记录不在队列里，不能改排序'
      if (key === 'flow_plan_date' && this.flowPlanDateLocked(row)) {
        return '流式已完成，计划检测日期不能修改；请先点太阳重新检测'
      }
      if (!row.id && DRAFT_LOCKED_FIELD_KEYS.has(key)) return `工单保存后才能填写「${label}」`
      if (!this.canEdit) return '你没有编辑合成与验证的权限'
      if (ASSAY_STATUS_KEYS.has(key) && this.isCompletedRow(row)) return COMPLETED_ASSAY_MESSAGE
      if (key === 'pm' && this.canPmEdit) {
        return row.id && !String(row.pm || '').trim() && !String(row.owner || '').trim()
          ? '没有 PM 和负责人时，点「认领」可把 PM 设为本人'
          : 'PM 由新建人自动填写，不能修改'
      }
      if (key === 'owner' && this.canPmEdit) {
        return row.id ? this.claimButtonTitle(row) : '负责人需在工单保存后通过认领设置'
      }
      if (key === 'owner' && this.canEngEdit) return '负责人通过认领设置，改造实验员不能修改'
      if (row.id && this.canPmEdit && PM_EDIT_FIELD_KEYS.has(key)) return this.pmOwnershipReason(row)
      if (row.id && this.canEngEdit && !ENG_LOCKED_FIELD_KEYS.has(key)) return ENG_ROW_MESSAGE
      if (key === 'status') {
        if (this.canAssayMainEdit) return ASSAY_MAIN_STATUS_MESSAGE
        if (row.status === '已完成' && (this.canAffinityEdit || this.canFlowEdit)) {
          return '工单已完成；需要重新检测请联系有全部编辑权限或同时有亲和力、流式权限的同事打回待检测'
        }
        return '状态随合成、到货和检测进度自动变化，只有全部编辑或同时有亲和力、流式权限的人可以手动修改'
      }
      if (key === 'target_type') return '靶点类型只有全部编辑权限可以修改'
      return `你没有修改「${label}」的权限`
    },
    drawerFieldBind(field) {
      const bind = workbenchDrawerMixin.methods.drawerFieldBind.call(this, field)
      if (field?.key === 'flow_plan_date') bind.disabledDate = flowPlanDateDisabled
      return bind
    },
    sheetEditRender(column) {
      const render = workbenchExcelMixin.methods.sheetEditRender.call(this, column)
      if (column?.key !== 'flow_plan_date' || !render?.props) return render
      if (!flowPlanSheetEditRender) {
        flowPlanSheetEditRender = Object.freeze({
          name: render.name,
          props: Object.freeze({
            ...render.props,
            disabledMethod: (params) => flowPlanDateDisabled(params instanceof Date ? params : params?.date),
          }),
        })
      }
      return flowPlanSheetEditRender
    },
    drawerLockReason(field) {
      const row = this.editingRow
      if (!row) return ''
      if (field.key === 'affinity_files' || CELL_LINE_EDIT_FIELD_KEYS.has(field.key)) return ''
      if (field.type === 'target_codes') return '靶点编号随「靶点」自动带出，请修改靶点'
      if (field.key === 'status' && this.isVhhEng(row)) {
        return this.vhhStatusEditable(row) ? '' : this.vhhStatusLockReason(row)
      }
      if (field.key === 'status' && this.assayStatusBadges(row).length) return ''
      return this.fieldLockReason(row, field.key)
    },
    notifyLocked(reason) {
      if (reason) ElMessage.info({ message: reason, grouping: true })
    },
    syncDrawerLockTitle(event, reason) {
      const mask = event.currentTarget
      const control = mask.parentElement?.querySelector('.el-input, .el-select')
      if (control) syncDrawerControlTooltip({ target: control })
      const value = control?.getAttribute('title')
      mask.title = value ? `${value}\n${reason}` : reason
    },
    openSerumProject(row) {
      return openSerumProject(this, row, String(row?.experiment_id || row?.project_code || '').trim(), '请先填写项目编号')
    },
    openPairing(row) {
      if (!row?.id) return
      this.pairingRow = row
      this.pairingVisible = true
    },
    showPlateLayout(row) {
      if (!row?.id || !String(row.order_no || '').trim()) return false
      return !isTransfectionOrderNo(row.order_no) || Number(row.supernatant?.wells) > 0
    },
    plateLayoutTitle(row) {
      const wells = Number(row?.supernatant?.wells) || 0
      return wells ? `已收到 ${wells} 孔，点击预览和下载` : '还没收到合成公司的上清板布局，点击查看'
    },
    openShipping(row) {
      this.shippingRow = row
      this.packages = []
      this.shippingVisible = true
      this.loadShipping(false)
    },
    async loadShipping(refresh) {
      const request = ++this.shippingRequest
      this.shippingLoading = true
      try {
        const res = await fetchShipping(this.shippingRow.id, refresh)
        if (request !== this.shippingRequest || !this.shippingVisible) return
        this.packages = refresh ? res.records : res
        if (refresh) {
          this.applySavedFields(res.row)
          ElMessage.info(res.message)
        }
      } catch {
        // 请求客户端统一提示错误
      } finally {
        if (request === this.shippingRequest) this.shippingLoading = false
      }
    },
    openPlateLayout(row) {
      if (!this.showPlateLayout(row)) return
      this.plateLayoutRow = row
      this.plateLayoutVisible = true
    },
    async placeGroupA(row) {
      if (this.placingGroupA || !this.canPlaceGroupA || String(row?.order_kind || '').trim() !== '改造' || !row?.id) return
      try {
        await ElMessageBox.confirm(
          '把这张改造单交成一张 A组单？这张单会改成待构建，之后跟着 A 组和转染的状态走。',
          '下单',
          { type: 'warning', confirmButtonText: '下单', cancelButtonText: '再想想' },
        )
      } catch {
        return
      }
      this.placingGroupA = true
      try {
        await handoffGroupAFromSynthesis(row.id)
        ElMessage.success('已下到 A组，系统订单号请手填')
      } catch (error) {
        notifyApiError(error, { messages: { default: '下单失败' } })
      } finally {
        this.placingGroupA = false
      }
    },
    async handleClaim(row) {
      if (!row?.id) return
      if (!this.canClaimRow(row)) {
        ElMessage.warning(this.claimButtonTitle(row))
        return
      }
      const claimAsPm = !this.canFullEdit && !String(row.owner || '').trim()
      if (claimAsPm) {
        try {
          await ElMessageBox.confirm(
            `认领后${this.rowConfirmSubject(row)}的 PM 设为你本人，之后不能自行取消或改给他人，确认认领吗？`,
            '认领为 PM',
            { type: 'warning', confirmButtonText: '确认认领', cancelButtonText: '再想想' },
          )
        } catch {
          return
        }
      }
      if (!(await this.flushEditorForAction(row))) return
      try {
        const saved = await claimDiscoverySynthesis(row.id)
        this.applySavedFields(saved, ['owner', 'pm'])
        if (this.canFullEdit) {
          ElMessage.success(saved?.owner === '无人问津' ? '已标记为无人问津' : '已取消无人问津标记')
        } else if (claimAsPm) {
          ElMessage.success(`已设为 PM：${saved?.pm || ''}`)
        } else {
          ElMessage.success(
            saved?.owner === '无人问津' ? '已改回无人问津' : `已认领：${saved?.owner || ''}`,
          )
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '认领失败' } })
      }
    },
    releaseDrawerRow() {
      this.releaseDraftEditor()
    },
    onDrawerOpened(row) {
      this.affinityPreviewZipId = null
      this.loadAffinityFiles(row)
      if ((row.synthesis_code || row.batch_label) && !(String(row.id) in this.remoteCandidatesById)) {
        this.scheduleRemoteCheck([row])
      }
    },
    affinityFileKindLabel(kind) {
      return { abi: 'ABI', fast: 'fast', table: '表格', clc: 'CLC', other: '其他' }[kind] || kind || '其他'
    },
    async loadAffinityFiles(row) {
      const target = row || this.editingRow
      if (!target?.id) return
      const request = ++this.affinityFileRequest
      try {
        const saved = await listSynthesisFiles(target.id)
        if (request === this.affinityFileRequest && this.editingRow === target) target.files = saved?.files || []
      } catch (error) {
        if (request !== this.affinityFileRequest || this.editingRow !== target) return
        notifyApiError(error, { messages: { default: '验证文件加载失败' } })
      }
    },
    async removeAffinityFile(file, wholePackage = false) {
      const row = this.editingRow
      if (this.removingAffinity || !this.canManageAffinityFiles || !row?.files?.includes(file)) return
      const title = wholePackage ? '删除压缩包' : '删除文件'
      const message = wholePackage
        ? `删除 ${file.original_name}？包里列出的文件会一起删掉。`
        : `删除 ${file.original_name}？`
      this.removingAffinity = true
      try {
        await ElMessageBox.confirm(message, title, { type: 'warning' })
        if (row !== this.editingRow || !this.canManageAffinityFiles || !row.files.includes(file)) return
        const request = ++this.affinityFileRequest
        const saved = await deleteSynthesisFile(file.id)
        if (request !== this.affinityFileRequest || row !== this.editingRow) return
        if (wholePackage && this.affinityPreviewZipId === file.id) this.affinityPreviewZipId = null
        row.files = saved?.files || []
      } catch (error) {
        if (row !== this.editingRow || error === 'cancel' || error === 'close') return
        notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        this.removingAffinity = false
      }
    },
    prepareRouteLeave() {
      const dialog = this.$refs.resultDialog
      if (this.cellLineSaving || dialog?.uploading || dialog?.pendingUploads || dialog?.removing) {
        ElMessage.warning('操作正在处理，请完成后再切页')
        return false
      }
      if (this.cellLineVisible && this.cellLineDraft !== String(this.cellLineRow?.[this.cellLineField] || '')) {
        ElMessage.warning('请先确定或取消当前弹窗中的修改')
        return false
      }
      return true
    },
    finishRouteLeave() {
      this.assayBreakdownRequest.cancel()
      this.assayBreakdownVisible = false
      this.pairingVisible = false
      this.shippingVisible = false
      this.shippingRequest++
      this.plateLayoutVisible = false
      this.cellLineVisible = false
      this.resultVisible = false
      this.affinityPreviewZipId = null
      this.affinityFileRequest++
      this.closeResultStage()
    },
    openResultFiles(row, group) {
      if (!row?.id || !group?.key) return
      this.closeResultStage()
      this.resultRow = row
      this.resultKind = group.key
      this.resultVisible = true
    },
    embeddedResultGroup(dateKey) {
      return RESULT_GROUPS.find((group) => group.embed === dateKey) || null
    },
    slotFile(row, kind) {
      return row?.[`${kind}_file`] || null
    },
    groupHasFile(row, group) {
      return (group?.slots || []).some((entry) => this.slotFile(row, entry.kind))
    },
    filesOfKind(kind) {
      if (!kind) return []
      return (this.resultStage?.files || []).filter((item) => item.file_kind === kind)
    },
    canUploadGroup(group) {
      if (!group) return false
      if (group.manage === 'shared') return this.canFullEdit || this.canPmEdit || this.canAffinityEdit || this.canFlowEdit
      if (group.manage === 'affinity') return this.canFullEdit || this.canAffinityEdit
      if (group.manage === 'flow') return this.canFullEdit || this.canFlowEdit
      return this.canFullEdit
    },
    latestOf(files, kind) {
      const matches = (files || []).filter((item) => item?.file_kind === kind && item.id)
      if (!matches.length) return null
      const file = matches.reduce((best, item) => (Number(item.id) > Number(best.id) ? item : best))
      return {
        id: file.id,
        original_name: file.original_name || '',
        mime_type: file.mime_type || '',
        file_kind: file.file_kind,
        storage_path: file.storage_path || '',
      }
    },
    applyResultFiles(row, saved) {
      const files = Array.isArray(saved) ? saved : (saved?.files || [])
      if (!row) return files
      row.flow_positive_rate = saved?.flow_positive_rate || ''
      row.affinity_positive_rate = saved?.affinity_positive_rate || ''
      ;['affinity_date', 'flow_date', 'status', 'affinity_status', 'flow_status'].forEach((key) => {
        if (saved && Object.prototype.hasOwnProperty.call(saved, key)) row[key] = saved[key] || ''
      })
      ;['affinity_excel', 'flow_ppt', 'flow_excel', 'affinity_raw', 'func_exp'].forEach((kind) => {
        row[`${kind}_file`] = this.latestOf(files, kind)
      })
      if (this.editingRow?.id && this.editingRow.id === row.id) {
        this.affinityFileRequest++
        this.editingRow.files = files
        this.editingRow.flow_positive_rate = row.flow_positive_rate
        this.editingRow.affinity_positive_rate = row.affinity_positive_rate
        ;['affinity_date', 'flow_date', 'status', 'affinity_status', 'flow_status'].forEach((key) => {
          if (saved && Object.prototype.hasOwnProperty.call(saved, key)) this.editingRow[key] = row[key]
        })
        ;['affinity_excel', 'flow_ppt', 'flow_excel', 'affinity_raw', 'func_exp'].forEach((kind) => {
          this.editingRow[`${kind}_file`] = row[`${kind}_file`]
        })
      }
      if (this.resultStage?.row?.id === row.id) this.resultStage.files = files
      return files
    },
    openSplitResult(row, group) {
      if (!row?.id || !group?.slots?.length) return
      if (!this.groupHasFile(row, group) && !this.canUploadGroup(group)) return
      return this.openResultStage(row, group, null)
    },
    pickSplitFile(entry) {
      const stage = this.resultStage
      if (this.resultBusy || !stage?.split || !stage.row?.id || !entry || !this.canUploadGroup(stage.group)) return
      this.pendingSlot = { row: stage.row, group: stage.group, entry }
      this.pickOfficeInput(entry)
    },
    onToggleSlot(row, group, entry) {
      if (!row?.id || !entry) return
      if (this.slotFile(row, entry.kind)) return this.openResultStage(row, group, entry)
      if (!this.canUploadGroup(group)) return
      if (entry.kind === 'affinity_excel' || entry.kind === 'affinity_raw') return this.openResultStage(row, group, entry)
      if (entry.browse === 'all' && entry.directory) return this.openResultStage(row, group, entry)
      if (this.resultBusy) return
      this.closeResultStage()
      if (entry.directory) return this.pickRawFolder({ row, group, entry })
      this.pendingSlot = { row, group, entry }
      this.pickOfficeInput(entry)
    },
    pickOfficeInput(entry) {
      const input = this.$refs.officeInput
      if (!input) return
      input.accept = entry?.accept || ''
      input.value = ''
      input.click()
    },
    async openResultStage(row, group, entry) {
      this.closeResultStage()
      const session = this.resultSession
      const directory = Boolean(entry?.directory) || entry?.browse === 'all'
      this.resultStage = {
        row,
        group,
        entry,
        split: !entry,
        file: directory || !entry ? null : this.slotFile(row, entry.kind),
        files: [],
        directory,
      }
      if (!directory && entry) return
      this.resultBusy = true
      try {
        const saved = await listSynthesisFiles(row.id)
        if (session === this.resultSession) this.applyResultFiles(row, saved)
      } catch (error) {
        if (session !== this.resultSession) return
        notifyApiError(error, { messages: { default: '结果文件加载失败' } })
      } finally {
        if (session === this.resultSession) this.resultBusy = false
      }
    },
    closeResultStage() {
      // 同一工单也可连续开不同附件。关闭后旧请求不能重开窗口或操作下一次预览。
      this.resultSession++
      this.resultBusy = false
      this.pendingSlot = null
      this.pendingFolder = null
      this.resultStage = null
      this.stageDropOver = false
      this.stageDragDepth = 0
    },
    resetStageDrop() {
      this.stageDropOver = false
      this.stageDragDepth = 0
    },
    onStageDragEnter() {
      this.stageDragDepth += 1
      this.stageDropOver = true
    },
    onStageDragOver() {
      this.stageDropOver = true
    },
    onStageDragLeave() {
      this.stageDragDepth = Math.max(0, this.stageDragDepth - 1)
      if (!this.stageDragDepth) this.stageDropOver = false
    },
    onStageDropClick() {
      const stage = this.resultStage
      if (this.resultBusy || !stage?.row?.id || !this.canUploadGroup(stage.group)) return
      if (stage.entry?.kind === 'affinity_raw') {
        this.pickRawFolder(stage)
        return
      }
      if (stage.entry?.kind === 'affinity_excel') this.pickStageFile()
    },
    async onStageDrop(event) {
      this.resetStageDrop()
      const stage = this.resultStage
      if (this.resultBusy || !stage?.row?.id || !this.canUploadGroup(stage.group)) return
      const kind = stage.entry?.kind
      if (kind !== 'affinity_excel' && kind !== 'affinity_raw') return
      try {
        if (kind === 'affinity_excel') await this.dropAffinityReports(event, stage)
        else await this.dropAffinityRawFolders(event, stage)
      } catch (error) {
        notifyApiError(error, { messages: { default: '上传失败' } })
      }
    },
    async dropAffinityReports(event, stage) {
      const { accepted, rejected } = await officeDrop(event.dataTransfer)
      if (!accepted.length) {
        ElMessage.warning(stage.entry?.hint || '这个文件格式不对')
        return
      }
      if (rejected) ElMessage.warning(stage.entry?.hint || '这个文件格式不对')
      const session = this.resultSession
      this.resultBusy = true
      try {
        for (const file of accepted) {
          if (session !== this.resultSession) return
          await this.commitOfficeFile(stage, file, session, this.resultStage?.file)
        }
      } finally {
        if (session === this.resultSession) this.resultBusy = false
      }
    },
    async dropAffinityRawFolders(event, stage) {
      const { folders, loose } = await rawFoldersFromTransfer(event.dataTransfer)
      const usable = folders.filter((folder) => folder.files.length)
      if (!usable.length) {
        ElMessage.warning(folders.length ? '文件夹里没有文件' : '请拖入文件夹，散文件不收')
        return
      }
      if (loose) ElMessage.warning('散文件不收，请拖文件夹')
      const session = this.resultSession
      this.resultBusy = true
      try {
        for (const folder of usable) {
          if (session !== this.resultSession) return
          await this.sendRawFolder(stage, folder.files, folder.name, session)
        }
      } finally {
        if (session === this.resultSession) this.resultBusy = false
      }
    },
    pickStageFile() {
      const stage = this.resultStage
      if (this.resultBusy || !stage?.row?.id || !this.canUploadGroup(stage.group)) return
      this.pendingSlot = stage
      this.pickOfficeInput(stage.entry)
    },
    pickRawFolder(stage) {
      const input = this.$refs.rawFolderInput
      if (this.resultBusy || !input || !stage?.entry?.directory || !this.canUploadGroup(stage.group)) return
      this.pendingFolder = { row: stage.row, group: stage.group, entry: stage.entry }
      input.value = ''
      input.click()
    },
    async onOfficePicked(event) {
      const file = event.target.files?.[0]
      event.target.value = ''
      const stage = this.pendingSlot
      this.pendingSlot = null
      const row = stage?.row
      const entry = stage?.entry
      if (this.resultBusy || !file || !row?.id || !entry || !this.canUploadGroup(stage.group)) return
      const accept = String(entry.accept || '').split(',').map((item) => item.trim().toLowerCase()).filter(Boolean)
      const name = String(file.name || '').toLowerCase()
      if (accept.length && !accept.some((suffix) => name.endsWith(suffix))) {
        ElMessage.warning(entry.hint || '这个文件格式不对')
        return
      }
      const session = this.resultSession
      const previousFile = this.resultStage?.file
      this.resultBusy = true
      try {
        await this.commitOfficeFile(stage, file, session, previousFile)
      } finally {
        if (session === this.resultSession) this.resultBusy = false
      }
    },
    async commitOfficeFile(stage, file, session, previousFile) {
      const row = stage.row
      const entry = stage.entry
      try {
        const saved = await uploadSynthesisFile(row.id, file, entry.kind)
        if (session !== this.resultSession) return
        this.applyResultFiles(row, saved)
        if (entry.kind === 'affinity_excel' && saved?.raw_data_notice) {
          ElMessage.warning(saved.raw_data_notice)
        }
        const latest = this.slotFile(row, entry.kind)
        const browseAll = entry.browse === 'all'
        if (!this.resultStage) {
          this.resultStage = {
            row,
            group: stage.group,
            entry,
            file: latest,
            files: saved?.files || [],
            directory: browseAll,
          }
        } else if (latest && this.resultStage.file === previousFile) {
          this.resultStage.file = latest
        }
      } catch (error) {
        if (session !== this.resultSession) return
        notifyApiError(error, { messages: { default: '上传失败' } })
      }
    },
    async onRawFolderPicked(event) {
      const picked = [...(event.target.files || [])]
      event.target.value = ''
      const stage = this.pendingFolder
      this.pendingFolder = null
      const row = stage?.row
      if (this.resultBusy || !row?.id || !stage.entry?.directory || !this.canUploadGroup(stage.group) || !picked.length) return
      const folderName = String(picked.find((file) => file.webkitRelativePath)?.webkitRelativePath || '').split('/')[0] || '文件夹'
      const session = this.resultSession
      this.resultBusy = true
      try {
        await this.sendRawFolder(stage, picked, folderName, session)
      } finally {
        if (session === this.resultSession) this.resultBusy = false
      }
    },
    async sendRawFolder(stage, picked, folderName, session) {
      const row = stage.row
      const kind = stage.entry.kind
      const batch = [...crypto.getRandomValues(new Uint8Array(8))].map((item) => item.toString(16).padStart(2, '0')).join('')
      let failed = 0
      let lastError = null
      let saved = null
      for (const file of picked) {
        if (!file.size) continue
        try {
          saved = kind === 'affinity_raw'
            ? await uploadSynthesisFile(row.id, file, kind, { batch, folderName })
            : await uploadSynthesisFile(row.id, file, kind)
          if (session === this.resultSession) this.applyResultFiles(row, saved)
        } catch (error) {
          failed += 1
          lastError = error
        }
      }
      if (session !== this.resultSession) return
      if (lastError) notifyApiError(lastError, { messages: { default: failed > 1 ? `${failed} 个文件没传上` : '上传失败' } })
      if (!this.resultStage && this.slotFile(row, stage.entry.kind)) {
        this.resultStage = { row, group: stage.group, entry: stage.entry, file: null, files: saved?.files || [], directory: true }
      }
    },
    async removeStageFile(file, folderLabel) {
      const stage = this.resultStage
      if (this.resultBusy || !this.canUploadStage || !file?.id || !stage?.row?.id) return
      const single = !stage.split && !stage.directory
      if (single ? stage.file !== file : !stage.files.includes(file)) return
      this.resultBusy = true
      try {
        await ElMessageBox.confirm(`删除 ${folderLabel || file.original_name}？`, folderLabel ? '删除文件夹' : '删除文件', { type: 'warning' })
        if (stage !== this.resultStage || !this.canUploadStage) return
        const saved = await deleteSynthesisFile(file.id)
        if (stage !== this.resultStage) return
        this.applyResultFiles(stage.row, saved)
        const kind = stage.entry?.kind
        if (single) stage.file = this.slotFile(stage.row, kind)
        else if (stage.file?.id === file.id) stage.file = null
        if (kind && !this.slotFile(stage.row, kind)) this.closeResultStage()
      } catch (error) {
        if (stage !== this.resultStage || error === 'cancel' || error === 'close') return
        notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        if (stage === this.resultStage) this.resultBusy = false
      }
    },
    onResultFiles(payload) {
      if (this.resultVisible) this.applyResultFiles(this.resultRow, payload)
    },
    openAffinityPreview(group) {
      this.affinityPreviewZipId = group?.zip?.id ?? null
    },
    onAffinityPreviewVisible(open) {
      if (!open) this.affinityPreviewZipId = null
    },
    async downloadAffinityFile(file) {
      try {
        const blob = await downloadSynthesisFile(file.id)
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), file.original_name)
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载失败' } })
      }
    },
    async downloadRawFolder(folder) {
      const file = folder?.files?.[0]
      if (!file?.id) return
      try {
        const blob = await downloadSynthesisRawFolder(file.id)
        const label = folder.label || '文件夹'
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), `${label}.zip`)
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载失败' } })
      }
    },
    async saveRowField(row, field, options = {}) {
      if (field === 'status' && this.isVhhEng(row) && VHH_STATUS_OPTIONS.includes(String(row.status || '').trim())) {
        return this.commitVhhStatusChoice(row, String(row.status || '').trim())
      }
      if (!row || !this.canEditField(row, field)) return
      if (!this.normalizeDrawerValue(row, field)) return
      if (!row.id) return row === this.draftRow ? this.commitDraft() : undefined
      const fields = [field]
      if (!options.force && this.rowFieldsUnchanged(row, fields)) return
      const saved = await this.submitRowFields(row, fields, {
        save: (payload) => this.saveConfirmingCompletion(saveDiscoverySynthesis, payload),
        reload: { skipRemoteCheck: true },
      })
      if (saved && (field === 'order_no' || field === 'synthesis_code' || field === 'batch_label')) {
        this.scheduleRemoteCheck([saved], { triggerFields: [field] })
      }
      return saved
    },
    async saveConfirmingCompletion(save, payload) {
      const result = await save(payload)
      if (!result?.needs_confirm) return result
      try {
        await ElMessageBox.confirm(result.message, '整单完成确认', {
          type: 'warning',
          confirmButtonText: '确认完成',
          cancelButtonText: '再想想',
        })
      } catch {
        ElMessage.info('已取消，本次修改未保存')
        return null
      }
      return save({ ...payload, confirm_complete: true })
    },
    statusTone(value) {
      if (value === '流式' || value === '亲和力不适用') return 'warning'
      if (value === '已取消') return 'info'
      if (value === '已完成' || value === '构建完成') return 'success'
      if (value === '待检测' || value === '检测中') return 'warning'
      if (value === '合成中' || value === '构建中' || value === '转染中') return 'primary'
      if (value === '待构建' || value === '待转染') return 'warning'
      return 'info'
    },
    isVhhEng(row) {
      return isVhhSequenceEng(row?.eng_type)
    },
    vhhStatusLabel(row) {
      return vhhStatusText(row)
    },
    /** 三项分别看主状态、流式、亲和力的原有编辑权。已完成仍可选后两项，保存时由后端把主状态补成待检测。 */
    canEditVhhChoice(row, choice) {
      if (!row?.id) return false
      const status = this.savedStatus(row)
      if (status === '已取消') return choice === '待检测' && (this.canFullEdit || this.engCoversRow(row))
      if (choice === '待检测') {
        if (this.canFullEdit || this.engCoversRow(row)) return true
        return this.canAssayMainEdit && (status === '已完成' || status === '待检测')
      }
      if (choice === '流式') return this.canFullEdit || this.canFlowEdit
      if (choice === '亲和力不适用') return this.canFullEdit || this.canAffinityEdit
      return false
    },
    vhhStatusEditable(row) {
      return VHH_STATUS_OPTIONS.some((item) => this.canEditVhhChoice(row, item))
    },
    vhhChoiceField(choice) {
      if (choice === '流式') return 'flow_status'
      if (choice === '亲和力不适用') return 'affinity_status'
      return 'status'
    },
    vhhStatusLockReason(row) {
      return this.fieldLockReason(row, 'status')
    },
    vhhChoiceLockReason(row, choice) {
      const field = this.vhhChoiceField(choice)
      if (this.savedStatus(row) === '已取消' && field !== 'status') return '已取消工单不可修改实验状态'
      return this.fieldLockReason(row, field)
    },
    onVhhStatusChange(row, choice) {
      if (!VHH_STATUS_OPTIONS.includes(choice)) return
      if (!this.canEditVhhChoice(row, choice)) {
        this.notifyLocked(this.vhhChoiceLockReason(row, choice))
        return
      }
      return this.commitVhhStatusChoice(row, choice)
    },
    async commitVhhStatusChoice(row, choice) {
      const baseline = (row?.id && this.rowBaselines.get(row.id)) || {}
      const restore = {
        status: baseline.status ?? row.status,
        flow_status: baseline.flow_status ?? row.flow_status,
        affinity_status: baseline.affinity_status ?? row.affinity_status,
      }
      if (!this.canEditVhhChoice(row, choice)) {
        row.status = restore.status
        this.notifyLocked(this.vhhChoiceLockReason(row, choice))
        return
      }
      const field = this.vhhChoiceField(choice)
      if (choice === '待检测') row.status = '待检测'
      else row.status = restore.status
      if (choice === '流式') row.flow_status = '流式待检测'
      if (choice === '亲和力不适用') row.affinity_status = '亲和力不适用'
      const saved = await this.submitRowFields(row, [field], {
        applyFields: [field, 'status'],
        save: (payload) => this.saveConfirmingCompletion(saveDiscoverySynthesis, payload),
        reload: { skipRemoteCheck: true },
      })
      if (!saved) {
        row.status = restore.status
        row.flow_status = restore.flow_status
        row.affinity_status = restore.affinity_status
      }
      return saved
    },
    assayStatusBadges(row) {
      if (this.flowPending) return []
      const mainStatus = String(row?.status || '').trim()
      const flowNeedsRedo = String(row?.flow_status || '').trim() === '需重检'
      if (!row || (!['待检测', '检测中'].includes(mainStatus) && !flowNeedsRedo)) return []
      const targetType = String(row.target_type || '').trim()
      const flowSkip = targetType === '分泌型'
      const affinitySkip = targetType === '多次穿膜'
      const assayOnly = flowSkip || affinitySkip ? '' : String(row.assay_only || '').trim()
      const hideAffinity = affinitySkip || assayOnly === '流式'
      const hideFlow = flowSkip || assayOnly === '亲和力'
      const solo = flowSkip || affinitySkip || hideAffinity || hideFlow
      const badges = []
      const affLabel = !hideAffinity && BADGE_TEXT[row.affinity_status]
      if (affLabel) {
        const lockReason = this.assayLockReason(row, 'affinity_status')
        const hasReason = Boolean(String(row.report_reason || '').trim())
        const options = (
          hasReason
            ? AFFINITY_BADGE_OPTIONS.filter((option) => option.value !== '亲和力检测中')
            : AFFINITY_BADGE_OPTIONS
        ).filter((option) => option.value !== '亲和力不适用')
        badges.push({
          key: 'affinity',
          kind: '亲和力',
          full: row.affinity_status,
          text: affinityAssayBadgeText(row.affinity_status, solo, row.flow_status),
          options,
          tone: badgeTone(row.affinity_status),
          editable: !lockReason,
          lockReason,
        })
      }
      const flowText = !hideFlow && flowAssayBadgeText(row.flow_status, solo)
      if (flowText) {
        const lockReason = this.assayLockReason(row, 'flow_status')
        badges.push({
          key: 'flow',
          kind: '流式',
          full: row.flow_status,
          text: flowText,
          options: FLOW_BADGE_OPTIONS,
          tone: badgeTone(row.flow_status),
          editable: !lockReason,
          lockReason,
        })
      }
      return badges
    },
    assayLockReason(row, key) {
      if (!this.canEditAssayStatuses(row) || !this.canEditField(row, key)) return this.fieldLockReason(row, key)
      const canCloseWithReason = this.canFullEdit || this.canAssayMainEdit
      if (key === 'affinity_status' && !canCloseWithReason && String(row.report_reason || '').trim()) {
        return '请先清除未出原因，再修改亲和力状态'
      }
      return ''
    },
    canEditAssayStatuses(row) {
      if (!(this.canFullEdit || this.canAffinityEdit || this.canFlowEdit) || !row?.id) return false
      return String(row.status || '').trim() !== '已取消'
    },
    async updateAssayStatus(row, change) {
      if (!this.canEditAssayStatuses(row) || !change?.key || !change?.value) return
      const field = change.key === 'affinity' ? 'affinity_status' : 'flow_status'
      if (!this.canEditField(row, field)) return
      row[field] = change.value
      if (await this.persistRow(row, field)) ElMessage.success('实验状态已更新')
    },
    targetTypeTone(value) {
      const text = String(value || '').trim()
      return text ? (text.includes('分泌') ? 'secreted' : 'cell') : ''
    },
    drawerSelectClass(field, row) {
      return field.key === 'status' ? `status-select status-tone-${this.statusTone(row?.status)}` : ''
    },
    /** 主状态按行限定可选项；PM 只能在本人和无人问津之间认领负责人。 */
    fieldOptions(field, row) {
      if (row && field.key === 'status' && this.isVhhEng(row)) return this.vhhStatusOptions
      if (row && field.key === 'status') return this.mainStatusOptions(row)
      if (row && field.key === 'owner' && !this.canFullEdit && this.canPmEdit) return this.pmOwnerChoices(row)
      return this.optionLists[field.key] ?? field.options ?? []
    },
    fieldDrift(row, key) {
      return (row?.drift_fields || []).find((item) => item.field === key) || null
    },
    fieldDuplicateWarning(row, key) {
      if (!row?.id || !['order_no', 'batch_label', 'synthesis_code'].includes(key)) return ''
      if (key !== 'order_no' && row.source_one_id) return ''
      const val = String(row[key] || '').trim()
      if (!val) return ''
      const matches = this.remoteDuplicatesById[String(row.id)]?.[key]
      if (!matches?.length) return ''
      return `已存在：${matches.join('、')}`
    },
    copyDuplicateCode(row, key) {
      const matches = this.remoteDuplicatesById[String(row?.id)]?.[key]
      if (!matches?.length) return
      const codes = matches.map((item) => String(item || '').trim()).filter(Boolean)
      if (!codes.length) return
      const joined = codes.join('\n')
      const msg = codes.length > 1 ? `已复制 ${codes.length} 个编号（换行分隔）` : `已复制：${codes[0]}`
      this.copyBannerCode(joined, msg)
    },
    async copyBannerCode(text, customMessage) {
      const val = String(text ?? '').trim()
      if (!val) return
      if (await copyToClipboard(val)) ElMessage.success(customMessage || `已复制：${val}`)
      else ElMessage.warning('复制失败，请手动复制')
    },
    isCodeField(key) {
      return key === 'order_no' || key === 'batch_label' || key === 'synthesis_code'
    },
    fetchCodeSuggestions(key, _query, cb) {
      const row = this.editingRow
      if (!row?.id) return cb([])
      const curVal = String(row[key] || '').trim().toUpperCase()
      const curBatch = String(row.batch_label || '').split('|')[0].trim().toUpperCase()
      const cands = [...(this.remoteCandidatesById[String(row.id)] || [])]
      if (key === 'order_no' && curBatch) {
        cands.sort((a, b) => {
          const aMatch = String(a.batch_label || '').toUpperCase() === curBatch ? 0 : 1
          const bMatch = String(b.batch_label || '').toUpperCase() === curBatch ? 0 : 1
          return aMatch - bMatch
        })
      }
      const seen = new Set()
      const list = []
      for (const cand of cands) {
        const val = String(cand[key] || '').trim()
        if (!val || val.toUpperCase() === curVal || seen.has(val.toUpperCase())) continue
        seen.add(val.toUpperCase())
        const hintParts = []
        if (key !== 'order_no' && cand.order_no) hintParts.push(cand.order_no)
        if (key !== 'batch_label' && cand.batch_label) hintParts.push(cand.batch_label)
        if (cand.synthetic_count) hintParts.push(`${cand.synthetic_count}个`)
        if (cand.synthetic_date) hintParts.push(cand.synthetic_date)
        list.push({ value: val, hint: hintParts.join(' · ') })
      }
      cb(list)
    },
    driftSummaryText(row) {
      return (row?.drift_fields || [])
        .map((item) => `${item.label}：${item.current} → ${item.remote}`)
        .join('\n')
    },
    async handleAdoptField(row, key) {
      if (!this.canFullEdit || !row?.id) return
      try {
        const saved = await adoptDiscoverySynthesisSource(row.id, [key])
        this.applySavedFields(saved)
        ElMessage.success('已采用来源最新值')
      } catch (error) {
        notifyApiError(error, { messages: { default: '采用失败' } })
      }
    },
    async handleAdoptAll(row) {
      if (!this.canFullEdit || !row?.id) return
      try {
        const saved = await adoptDiscoverySynthesisSource(row.id)
        this.applySavedFields(saved)
        ElMessage.success('已全部采用来源最新值')
      } catch (error) {
        notifyApiError(error, { messages: { default: '采用失败' } })
      }
    },
    async handleSyncNow() {
      if (!this.canFullEdit || this.syncingNow) return
      this.syncingNow = true
      try {
        const res = await syncDiscoverySynthesisOrdersNow()
        if (res?.skipped) {
          ElMessage.info(res.message || '未配置外部 One 库连接')
          return
        }
        const linked = Number(res?.linked || 0)
        const created = Number(res?.created || 0)
        const updated = Number(res?.updated || 0)
        ElMessage.success(`同步完成：新建 ${created} 条，新关联 ${linked} 条，更新 ${updated} 条`)
        if (linked > 0 || created > 0 || updated > 0) {
          await this.getList({ flushEditor: false, skipRemoteCheck: true })
        }
      } catch (error) {
        notifyApiError(error, { messages: { default: '同步 One 订单失败' } })
      } finally {
        this.syncingNow = false
      }
    },
    scheduleRemoteCheck(rows, { triggerFields } = {}) {
      const targetRows = (rows || []).filter(
        (row) =>
          row?.id &&
          (row.source_one_id || row.order_no || row.synthesis_code || row.batch_label),
      )
      const ids = targetRows.map((row) => row.id)
      if (!ids.length) return Promise.resolve(null)
      const sameList = this.listRequest.peek()
      return checkRemoteDiscoverySynthesis(ids)
        .then((res) => {
          if (!sameList()) return null
          if (res?.remote_available === false) {
            if (!this.remoteUnavailableWarned) ElMessage.warning('外部订单库暂时连不上，本次未核对外部订单')
            this.remoteUnavailableWarned = true
          } else if (res) {
            this.remoteUnavailableWarned = false
          }
          if (res?.duplicates && typeof res.duplicates === 'object') {
            const nextDups = { ...this.remoteDuplicatesById }
            ids.forEach((id) => {
              delete nextDups[String(id)]
            })
            Object.assign(nextDups, res.duplicates)
            this.remoteDuplicatesById = nextDups
          }
          if (res?.candidates && typeof res.candidates === 'object' && ids.length === 1) {
            const singleKey = String(ids[0])
            this.remoteCandidatesById = {
              ...this.remoteCandidatesById,
              [singleKey]: res.candidates[singleKey] || [],
            }
          }
          const updated = res?.updated_items || []
          updated.forEach((saved) => {
            this.applySavedFields(saved)
          })
          if (!this.drawerVisible && triggerFields?.length && targetRows.length === 1) {
            const current = updated[0] || targetRows[0]
            for (const f of triggerFields) {
              const warn = this.fieldDuplicateWarning(current, f)
              if (warn) {
                ElMessage.warning(warn)
                break
              }
            }
          }
          return res
        })
        .catch(() => {
          /* Phase 2 remote check fails silently so Phase 1 UI stays smooth */
          return null
        })
    },
    async openRememberedSynthesis() {
      if (this.$route.name !== 'DiscoverySynthesisProgress') return
      const orderId = takeSynthesisFocus()
      if (!orderId) return
      this.viewMode = WORKBENCH_VIEW
      this.closeDrawer()
      this.listQuery = { ...emptyQuery(), keyword: orderId }
      this.syntheticDateRange = []
      this.arrivalDateRange = []
      this.flowDateRange = []
      this.affinityDateRange = []
      this.clearHeaderFilters()
      await this.getList()
      const row = this.list.find((item) => String(item.synthesis_order_id || '').trim() === orderId)
      if (!row) {
        ElMessage.warning('未找到对应的合成单')
        return
      }
      if (!(this.drawerVisible && this.editingId === row.id)) this.openDrawer(row)
    },
    buildQuery() {
      const payload = { ...this.listQuery }
      if (!payload.view_group) delete payload.view_group
      if (!payload.quick_filter) delete payload.quick_filter
      if (!payload.status) delete payload.status
      if (!payload.priority) delete payload.priority
      if (!payload.order_kind) delete payload.order_kind
      if (!payload.supply_mode) delete payload.supply_mode
      if (!payload.sort_field) delete payload.sort_field
      if (!payload.sort_dir) delete payload.sort_dir
      if (Array.isArray(this.syntheticDateRange) && this.syntheticDateRange.length === 2) {
        payload.synthetic_date_start = this.syntheticDateRange[0]
        payload.synthetic_date_end = this.syntheticDateRange[1]
      }
      if (Array.isArray(this.arrivalDateRange) && this.arrivalDateRange.length === 2) {
        payload.arrival_date_start = this.arrivalDateRange[0]
        payload.arrival_date_end = this.arrivalDateRange[1]
      }
      if (Array.isArray(this.flowDateRange) && this.flowDateRange.length === 2) {
        payload.flow_date_start = this.flowDateRange[0]
        payload.flow_date_end = this.flowDateRange[1]
      }
      if (Array.isArray(this.affinityDateRange) && this.affinityDateRange.length === 2) {
        payload.affinity_date_start = this.affinityDateRange[0]
        payload.affinity_date_end = this.affinityDateRange[1]
      }
      const fieldFilters = this.headerFilterPayload()
      if (fieldFilters.length) payload.field_filters = fieldFilters
      if (this.flowPending) payload.flow_pending = true
      return payload
    },
    async loadOptions() {
      try {
        const data = await fetchDiscoverySynthesisOptions(skipGlobalErrorHandler)
        for (const [source, key] of Object.entries(NAME_OPTION_SOURCES)) {
          this.optionLists[key] = uniqueNames(data?.[source] || [])
        }
        applyOptionLists(this.optionLists, data, {
          synthetic_corps: 'synthetic_corp',
          target_types: 'target_type',
          selection_methods: 'selection_method',
          eng_types: 'eng_type',
          eng_methods: 'eng_method',
          statuses: 'status',
          priorities: 'priority',
          order_kinds: 'order_kind',
          supply_modes: 'supply_mode',
          affinity_results: 'affinity_result',
          mouse_strains: 'mouse_strain',
        })
      } catch (error) {
        notifyApiError(error, { messages: { default: '加载合成进度选项失败' } })
      }
    },
    onListLoaded(data, { skipRemoteCheck = false } = {}) {
      workbenchCrudMixin.methods.onListLoaded.call(this, data)
      if (!skipRemoteCheck) this.scheduleRemoteCheck(this.list)
    },
    setAssayCardEl(el) {
      if (el && el !== this.assayCardEl) this.assayCardEl = el
    },
    /** 重开时筛选范围可能已改变，不用上一次的结果占位。 */
    async loadAssayBreakdown() {
      const current = this.assayBreakdownRequest.begin()
      this.assayBreakdownCounts = null
      this.assayBreakdownLoading = true
      this.assayBreakdownSlow = false
      const slowTimer = setTimeout(() => {
        if (current()) this.assayBreakdownSlow = true
      }, 300)
      try {
        const query = this.buildQuery()
        delete query.page
        delete query.limit
        delete query.status
        if (query.field_filters) query.field_filters = query.field_filters.filter(item => item.field !== 'status')
        const data = await this.fetchHeaderValues({ ...query, field: 'status_breakdown' })
        if (!current()) return
        this.assayBreakdownCounts = Object.fromEntries((data?.items || []).map((item) => [item.value, item.count]))
      } catch (error) {
        if (current()) notifyApiError(error, { messages: { default: '子状态统计加载失败' } })
      } finally {
        clearTimeout(slowTimer)
        if (current()) {
          this.assayBreakdownLoading = false
          this.assayBreakdownSlow = false
        }
      }
    },
    /** 总合计的 value 为空：左右键都清空状态条件看全部。 */
    assayPick(item) {
      const active = item.value ? this.statusTerms.includes(item.value) : !this.statusFilter
      return {
        class: [`tone-${item.tone}`, { 'is-active': active }],
        'aria-pressed': active,
        'aria-label': `${item.label} ${this.assayCount(item.value)}`,
        onClick: () => this.pickAssayBreakdown(item.value),
        onContextmenu: (event) => {
          event.preventDefault()
          this.pickAssayBreakdown(item.value, Boolean(item.value))
        },
      }
    },
    /** 空值是右下角总合计：整单待检测加检测中。 */
    assayCount(value) {
      const counts = this.assayBreakdownCounts
      if (!counts) return ''
      return value ? counts[value] || 0 : (counts['待检测'] || 0) + (counts['检测中'] || 0)
    },
    assayCountClass(value) {
      return { 'is-pending': !this.assayBreakdownCounts, 'is-zero': !this.assayCount(value) }
    },
    pickAssayBreakdown(value, append = false) {
      const terms = this.statusTerms
      const picked = terms.includes(value)
      let next = !value || (picked && terms.length === 1) ? [] : [value]
      if (append) next = picked ? terms.filter((term) => term !== value) : [...terms, value]
      this.dropHeaderFilter('status')
      this.listQuery.status = next.length > 1 ? next : next[0] || ''
      if (!append) this.assayBreakdownVisible = false
      this.handleFilter()
    },
    handleViewGroup(key) {
      if (key === 'assay' && this.activeViewGroup === 'assay') return
      this.listQuery.status = ''
      this.dropHeaderFilter('status')
      this.listQuery.view_group = key || ''
      this.handleFilter()
    },
    toggleQuickFilter(value) {
      this.listQuery.quick_filter = this.listQuery.quick_filter === value ? '' : value
      if (this.listQuery.quick_filter === 'unassigned' && cancelledMode(this.statusFilter) !== 'hide') {
        const filter = withCancelledMode(this.statusFilter, 'hide')
        this.listQuery.status = ''
        this.dropHeaderFilter('status')
        if (filter && !this.headerWriteTop('status', filter)) this.headerFilters.status = filter
      }
      this.handleFilter()
    },
    /** 清空全部筛选和表头排序；统计块视图和队列排序是视图模式，保留。 */
    resetFilters() {
      this.listQuery = {
        ...emptyQuery(),
        limit: this.listQuery.limit,
        view_group: this.listQuery.view_group,
        sort_field: this.isQueueSorted ? 'sort_order' : '',
      }
      this.syntheticDateRange = []
      this.arrivalDateRange = []
      this.flowDateRange = []
      this.affinityDateRange = []
      this.clearHeaderFilters()
      this.getList()
    },
    listFilterExtras() {
      return {
        syntheticDateRange: this.syntheticDateRange,
        arrivalDateRange: this.arrivalDateRange,
        flowDateRange: this.flowDateRange,
        affinityDateRange: this.affinityDateRange,
      }
    },
    restoreListFilterExtras(state) {
      if (Array.isArray(state.syntheticDateRange)) this.syntheticDateRange = state.syntheticDateRange
      if (Array.isArray(state.arrivalDateRange)) this.arrivalDateRange = state.arrivalDateRange
      if (Array.isArray(state.flowDateRange)) this.flowDateRange = state.flowDateRange
      if (Array.isArray(state.affinityDateRange)) this.affinityDateRange = state.affinityDateRange
    },
    isQueueTerminalRow(row) {
      return QUEUE_TERMINAL_STATUSES.includes(String(row?.status || '').trim())
    },
    releaseDraftEditor() {
      if (!this.isDraftEditing) return
      this.editingRow = null
      if (this.draftMissingFields(this.draftRow).length) {
        ElMessage.info('必填项还没填完，草稿已保留，再点「新建工单」可继续')
      } else if (this.draftTypeError(this.draftRow)) {
        ElMessage.info(`${this.draftTypeError(this.draftRow)}，草稿已保留，再点「新建工单」可继续`)
      }
    },
    draftTypeError(row) {
      if (this.canFullEdit || this.canPmEdit || !this.canEngEdit || isEngineeringRow(row)) return ''
      return '改造实验员只能新建改造、内部转染或改亚型的工单'
    },
    newDraft(values = {}) {
      const engineering = this.listQuery.view_group === 'engineering'
      const engOnly = this.canEngEdit && !this.canFullEdit && !this.canPmEdit
      return {
        id: null,
        status: '待下单',
        priority: WORKBENCH_PRIORITY_DEFAULT,
        order_kind: engineering ? '改造' : '常规合成',
        supply_mode: engOnly && !engineering ? '内部转染' : '合成到货',
        owner: '',
        pm: this.canFullEdit && !engineering ? '' : this.currentPersonName,
        target_name: '',
        target_codes: [],
        drift_fields: [],
        ...values,
      }
    },
    openDraft(draft) {
      if (this.editingId) this.closeDrawer()
      this.draftRow = draft
      this.editingId = null
      this.editingRow = draft
      this.drawerVisible = true
    },
    draftMissingFields(row) {
      if (!row) return []
      const filled = (key) =>
        key === 'target'
          ? Boolean(String(row.target_name || '').trim() || uniqueTargetCodes(row.target_codes).length)
          : Boolean(String(row[key] ?? '').trim())
      const required =
        row.order_kind === '改造' ? [...CREATE_REQUIRED_FIELDS, ...ENGINEERING_REQUIRED_FIELDS] : CREATE_REQUIRED_FIELDS
      return required.filter(([key]) => !filled(key)).map(([, label]) => label)
    },
    draftPayload(draft) {
      const payload = {}
      ;[...Object.keys(FIELDS), 'experiment_id'].forEach((key) => {
        if (!this.canEditField(draft, key)) return
        if (key === 'target_codes') {
          const codes = uniqueTargetCodes(draft.target_codes)
          if (codes.length) payload.target_codes = codes
          return
        }
        const value = draft[key]
        if (value !== null && value !== undefined && String(value).trim() !== '') payload[key] = value
      })
      return payload
    },
    async commitDraft({ success = '工单已保存', linked = '已新建', failed = '新建工单失败' } = {}) {
      const draft = this.draftRow
      if (!draft || this.draftSaving || this.draftMissingFields(draft).length || this.draftTypeError(draft)) {
        return null
      }
      this.draftSaving = true
      try {
        const saved = await saveDiscoverySynthesis(this.draftPayload(draft))
        if (this.draftRow === draft) this.draftRow = null
        if (this.editingRow === draft && !this.isExcelMode) {
          this.editingId = saved.id
          this.editingRow = saved
          this.updateRowBaseline(this.editingRow)
          this.listQuery.page = this.queuePageOf(saved)
          await this.getList({ flushEditor: false, skipRemoteCheck: true })
        } else {
          if (this.editingRow === draft) this.closeDrawer()
          await this.revealCreatedRow(saved, { skipRemoteCheck: true })
        }
        ElMessage.success(success)
        if (saved?.id && (saved.synthesis_code || saved.batch_label)) {
          this.scheduleRemoteCheck([saved]).then((res) => {
            const fresh = res?.updated_items?.find((item) => item.id === saved.id)
            if (res?.linked > 0 && fresh?.order_no) {
              ElMessage.success(`${linked}，并自动关联下一笔订单：${fresh.order_no}`)
            }
          })
        }
        return saved
      } catch (error) {
        notifyApiError(error, { messages: { default: failed } })
        return null
      } finally {
        this.draftSaving = false
      }
    },
    targetCornerBadges(row) {
      if (!row) return []
      const list = []
      if (row.order_kind === '改造') {
        list.push({ text: '改造', cls: 'is-eng', title: '序列改造批次' })
      }
      if (row.supply_mode === '内部转染') {
        list.push({ text: '转染', cls: 'is-internal', title: '供应方式：内部转染' })
      } else if (row.supply_mode === '改亚型') {
        list.push({ text: '亚型', cls: 'is-isotype', title: '供应方式：改亚型' })
      }
      if (row.has_drift) {
        list.push({ text: '变更', cls: 'is-drift', title: this.driftSummaryText(row) })
      }
      return list
    },
    synthesisRowClassName({ row }) {
      const base = synthesisListRowClass(row, this.editingId)
      if (this.flowPending && row?.flow_recheck) return `${base} is-synthesis-row-red`.trim()
      return base
    },
    canEditFlowPageStatus(row) {
      return Boolean(row?.id) && this.canEditField(row, 'flow_status')
    },
    cellLinePreview(value) {
      return formatCellLinePreview(value)
    },
    cellLineSidePx(value) {
      const text = formatCellLinePreview(value)
      if (!text) return 88
      let widest = 88
      for (const line of text.split('\n')) {
        let px = 12
        for (const ch of line) px += ch.charCodeAt(0) > 255 ? 12 : 7
        widest = Math.max(widest, px)
      }
      return widest
    },
    openCellLineDialog(row, field) {
      if (!row || !CELL_LINE_EDIT_FIELD_KEYS.has(field)) return
      this.cellLineRow = row
      this.cellLineField = field
      this.cellLineDraft = String(row[field] || '')
      this.cellLineVisible = true
    },
    async submitCellLineDialog() {
      const row = this.cellLineRow
      const field = this.cellLineField
      if (!row || !field || !this.cellLineVisible || this.cellLineSaving) return
      if (!this.canEditField(row, field)) {
        this.notifyLocked(this.fieldLockReason(row, field))
        return
      }
      const text = normalizeCellLineText(this.cellLineDraft)
      const label = field === 'tumor_cell_line' ? '肿瘤细胞系' : '瞬转细胞系'
      if (text.length > 200) {
        ElMessage.warning(`${label}不能超过 200 个字符`)
        return
      }
      row[field] = text
      if (!row.id) {
        this.cellLineVisible = false
        return
      }
      this.cellLineSaving = true
      try {
        const saved = await this.persistRow(row, field, { force: true })
        if (!saved || row !== this.cellLineRow || field !== this.cellLineField) return
        this.cellLineVisible = false
        await this.getList({ flushEditor: false, silent: true, skipRemoteCheck: true })
      } finally {
        this.cellLineSaving = false
      }
    },
    flowWeatherFor(row) {
      if (this.flowPending || !row?.id) return ''
      return flowDateWeather(row)
    },
    async onFlowWeather(row) {
      if (!row?.id || this.flowPending) return
      if (flowDateWeather(row) !== 'sun') return
      if (!this.canEditField(row, 'flow_status', { allowCompletedFlowRedetect: true })) {
        this.notifyLocked(this.fieldLockReason(row, 'flow_status'))
        return
      }
      try {
        await ElMessageBox.confirm('是不是要重新检测？', '重新检测', {
          type: 'warning',
          confirmButtonText: '确定',
          cancelButtonText: '取消',
        })
      } catch {
        return
      }
      row.flow_redetect = true
      row.flow_status = '流式待检测'
      row.flow_date = ''
      return this.submitRowFields(row, ['flow_status', 'flow_date', 'flow_redetect'], {
        save: (payload) => this.saveConfirmingCompletion(saveDiscoverySynthesis, payload),
        reload: { skipRemoteCheck: true },
      })
    },
    onFlowPageStatusChange(row, value) {
      const stored = value === '流-重测' ? '需重检' : value
      if (!FLOW_PAGE_STATUS_OPTIONS.includes(stored)) return
      if (!this.canEditFlowPageStatus(row)) {
        this.notifyLocked(this.fieldLockReason(row, 'flow_status'))
        return
      }
      row.flow_status = stored
      row.flow_recheck = false
      return this.persistRow(row, 'flow_status')
    },
    flowPlanCellTone(row) {
      if (this.flowPending) return ''
      return flowPlanDateToneClass(row)
    },
    flowPlanCellText(row) {
      return flowPlanDateDisplay(row)
    },
    flowPlanCellSummary(row) {
      const dates = this.flowPlanCellText(row).split(' / ')
      if (dates.length <= 2) return dates.join(' / ')
      return dates.slice(-2).join(' / ') + '（共' + dates.length + '次）'
    },
    flowPlanPickerValue(row) {
      if (flowPlanNextMode(row)) return flowPlanDateText(row?.flow_plan_date_next)
      return flowPlanDateText(row?.flow_plan_date)
    },
    canEditPlanDate(row) {
      return this.canEditField(row, flowPlanNextMode(row) ? 'flow_plan_date_next' : 'flow_plan_date')
    },
    persistRow(row, field, options) {
      if (field === 'flow_plan_date' && row?.id && flowPlanNextMode(row)) {
        const baseline = this.rowBaselines.get(row.id)
        row.flow_plan_date_next = flowPlanDateText(row.flow_plan_date)
        row.flow_plan_date = baseline?.flow_plan_date ?? ''
        return workbenchDrawerMixin.methods.persistRow.call(this, row, 'flow_plan_date_next', options)
      }
      return workbenchDrawerMixin.methods.persistRow.call(this, row, field, options)
    },
    flowPlanDateDisabled,
    async onFlowPlanDateChange(row, value) {
      const nextMode = flowPlanNextMode(row)
      if (!row?.id || !this.canEditPlanDate(row)) return
      const text = flowPlanDateText(value)
      const held = this.planDateHold
      if (!text && held && held.id === row.id && held.text && Date.now() - held.at < 500) return
      const field = nextMode ? 'flow_plan_date_next' : 'flow_plan_date'
      if (flowPlanDateText(row[field]) === text) return
      row[field] = text
      if (text) this.planDateHold = { id: row.id, text, at: Date.now() }
      const saved = await this.persistRow(row, field)
      if (!saved) return saved
      const kept = flowPlanDateText(saved[field])
      row[field] = kept || text
      if (nextMode) {
        row.flow_plan_date = flowPlanDateText(saved.flow_plan_date) || row.flow_plan_date
        if (saved.flow_status) row.flow_status = saved.flow_status
      }
      return saved
    },
    onFlowRecheckChange(row, checked) {
      if (!row?.id || !this.canEditField(row, 'flow_recheck')) return
      const on = Boolean(checked)
      row.flow_recheck = on
      if (on) {
        row.flow_status = '未检测（重检）'
      } else if (row.flow_status === '未检测（重检）') {
        row.flow_status = '未检测'
      }
      return this.persistRow(row, 'flow_recheck')
    },
    rateText(row, rate) {
      const text = String(row?.[rate.key] ?? '').trim()
      if (this.flowPending && rate.key === 'flow_positive_rate') return flowPositiveRateText(text)
      return text
    },
    workbenchCellClassName({ row, column }) {
      const key = column?.property || column?.columnKey || ''
      if (key === 'target_name') return cellColorClass(targetNameTone(row))
      if (key === 'flow_plan_date') return flowPlanDateCellClass(row, { colored: !this.flowPending })
      return ''
    },
    selectedSheetRowsForColor(clickedRow = null) {
      if (!this.canFullEdit || !this.isExcelMode || !this.sheetRange) return []
      const range = this.normalizedSheetRange()
      if (!range || range.r2 <= range.r1) return []
      const rows = this.list.slice(range.r1, range.r2 + 1).filter((r) => r?.id)
      if (clickedRow && !rows.some((r) => r.id === clickedRow.id)) return []
      return rows
    },
    async applyBatchTargetColor(color, rows = this.selectedSheetRowsForColor()) {
      if (!await this.flushPendingSheetEdits() || !await this.awaitRowSaves()) return
      const nextColor = color || null
      const changed = rows.filter((r) => (r.target_color || null) !== nextColor)
      if (!changed.length) return
      const items = changed.map((r) => this.rowSavePayload({ ...r, target_color: nextColor }, ['target_color']))
      try {
        const res = await saveDiscoverySynthesisBatch({ items })
        ;(res?.items || []).forEach((saved) => this.applySavedFields(saved, ['target_color']))
        ElMessage.success(`已批量更新 ${changed.length} 行靶点颜色`)
      } catch (error) {
        notifyApiError(error, { messages: { default: '批量更新颜色失败' } })
        await this.getList({ flushEditor: false, silent: true, skipRemoteCheck: true })
      }
    },
    onTargetColorChange(row, color) {
      const batchRows = this.selectedSheetRowsForColor(row)
      if (batchRows.length > 1) {
        return this.applyBatchTargetColor(color, batchRows)
      }
      row.target_color = color
      return this.persistRow(row, 'target_color')
    },
    async handleCreate() {
      if (!this.canCreate) {
        ElMessage.warning('您没有权限新建合成与验证工单')
        return
      }
      if (!(await this.flushPendingSheetEdits())) return
      if (this.isDraftEditing) return
      this.openDraft(this.draftRow || this.newDraft())
    },
    async handleDuplicateTask(row) {
      if (!this.canCreate || !row?.id) return
      if (!(await this.flushEditorForAction(row))) return
      const source = this.editingRow?.id === row.id ? this.editingRow : row
      const baseKeys = [
        'priority',
        'order_kind',
        'supply_mode',
        'pm',
        'project_code',
        'experiment_id',
        'study_type',
        'target_name',
        'target_codes',
        'target_type',
        'mouse_strain',
        'eng_type',
        'eng_method',
        'eng_parent_seq',
        'eng_requirement',
        'remark',
        'selection_method',
        'is_rechoose',
        'synthesis_code',
        'batch_label',
      ]
      const values = {}
      baseKeys.forEach((key) => {
        const val = source[key]
        if (!this.canSetOnCreate(key, source)) {
          return
        }
        if (Array.isArray(val)) {
          if (val.length) values[key] = [...val]
        } else if (val !== null && val !== undefined && String(val).trim() !== '') {
          values[key] = val
        }
      })
      const draft = this.newDraft(values)
      const missing = this.draftMissingFields(draft)
      const typeError = this.draftTypeError(draft)
      if (missing.length || typeError) {
        this.openDraft(draft)
        ElMessage.info(missing.length ? `已复制基础信息，还需填写：${missing.join('、')}` : typeError)
        return
      }
      this.draftRow = draft
      await this.commitDraft({
        success: '已复制基础与改造信息生成新单，请填写新订单信息',
        linked: '已加单',
        failed: '加单失败',
      })
    },
    /** 已关联 One 合成订单的工单不能删，删除按钮改为取消工单。 */
    handleDelete(row) {
      if (row.source_one_id) return this.handleCancelOrder(row)
      return workbenchCrudMixin.methods.handleDelete.call(this, row)
    },
    deleteConfirmText(row) {
      return `确认删除${this.rowConfirmSubject(row)}？删除后不可恢复。`
    },
    async handleCancelOrder(row) {
      const blockReason = this.deleteBlockReason(row)
      if (blockReason) {
        ElMessage.warning(blockReason)
        return
      }
      try {
        await ElMessageBox.confirm(
          `${this.rowConfirmSubject(row)}已关联 One 合成订单，不能删除。确认改为「已取消」吗？取消后移出排队，之后仍可在状态里改回。`,
          '取消工单',
          { type: 'warning', confirmButtonText: '改为已取消', cancelButtonText: '再想想' },
        )
      } catch {
        return
      }
      if (!(await this.flushEditorForAction(row))) return
      if (await this.persistRowValue(row, 'status', '已取消')) ElMessage.success('工单已取消')
    },
    formatCodesText(value) {
      return uniqueTargetCodes(value).join(',')
    },
    sheetChoiceSelectOptions(column, row) {
      if (column?.key === 'owner' && !this.canFullEdit && this.canPmEdit) {
        return this.pmOwnerChoices(row).map((item) => ({ label: item, value: item }))
      }
      return workbenchExcelMixin.methods.sheetChoiceSelectOptions.call(this, column, row)
    },
    expandSheetPasteFields(row, fields) {
      if (fields?.has?.('flow_plan_date') && flowPlanNextMode(row)) {
        const live = this.list.find((item) => item.id === row.id)
        row.flow_plan_date_next = flowPlanDateText(row.flow_plan_date)
        row.flow_plan_date = live?.flow_plan_date
        fields.delete('flow_plan_date')
        fields.add('flow_plan_date_next')
      }
      if (!fields?.has?.('status') || !this.isVhhEng(row)) return
      const choice = String(row.status || '').trim()
      if (!VHH_STATUS_OPTIONS.includes(choice)) return
      const baseline = (row.id && this.rowBaselines.get(row.id)) || {}
      if (choice === '流式') {
        row.status = baseline.status
        row.flow_status = '流式待检测'
        fields.delete('status')
        fields.add('flow_status')
      } else if (choice === '亲和力不适用') {
        row.status = baseline.status
        row.affinity_status = '亲和力不适用'
        fields.delete('status')
        fields.add('affinity_status')
      }
    },
    formatStatusCell({ row }) {
      if (this.isVhhEng(row)) return this.vhhStatusLabel(row)
      const badges = this.assayStatusBadges(row)
      return badges.length
        ? badges.map((item) => item.text).join('  ')
        : row.status
    },
    sheetCellLockReason(row, key) {
      if (!row?.id) return '记录还没保存'
      if (key === 'status' && this.isVhhEng(row)) {
        return this.vhhStatusEditable(row) ? '' : this.vhhStatusLockReason(row)
      }
      const fixed = this.sheetSortLockReason(row, key) || this.sheetReadonlyLockReason(key)
      return fixed || this.fieldLockReason(row, key)
    },
    sheetCellClassName({ row, column }) {
      const classes = []
      if (column?.field === 'target_name') {
        classes.push(cellColorClass(targetNameTone(row)))
      }
      if (column?.field === 'status') {
        const text = this.isVhhEng(row) ? this.vhhStatusLabel(row) : row?.status
        classes.push(`sheet-tone-${this.statusTone(text)}`)
      }
      if (column?.field === 'target_type' && row?.target_type) {
        classes.push(`sheet-tone-${this.targetTypeTone(row.target_type)}`)
      }
      if (column?.field === 'affinity_date' || column?.field === 'flow_date') {
        classes.push('date-result-column')
      }
      if (column?.field === 'transient_cell_line' || column?.field === 'tumor_cell_line') {
        classes.push('cell-line-sheet')
      }
      if (column?.field === 'flow_plan_date') {
        classes.push(flowPlanDateCellClass(row, { colored: !this.flowPending }))
      }
      return classes.join(' ')
    },
    sheetFormatter(column) {
      if (column.key === 'status') return this.formatStatusCell
      if (column.key === 'flow_plan_date') return ({ row }) => this.flowPlanCellText(row)
      return this.sheetTypeFormatter(column)
    },
    coerceSheetValue(key, text, row) {
      if (key === 'owner' && !this.canFullEdit && this.canPmEdit && !String(text ?? '').trim()) {
        return { ok: false, reason: 'empty' }
      }
      if (this.workbenchField(key)?.type === 'int' && typeof text === 'string') {
        return this.coerceSheetField(key, text.replace(/个|条/g, ''), row)
      }
      return this.coerceSheetField(key, text, row)
    },
    async saveSheetPasteItems(entries) {
      return this.saveConfirmingCompletion(saveDiscoverySynthesisBatch, { items: entries.map(({ payload }) => payload) })
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchConsole.css"></style>
<style src="#/components/workbench/workbenchDrawer.css"></style>

<style scoped>
.app-container {
  --plan-ppt-bg: #f8fdfb; /* theme-ok */
  --plan-done-bg: #f9fcfe; /* theme-ok */
  position: relative;
  min-height: 100%;
  padding: var(--list-page-padding);
  background-color: var(--list-page-bg);
}
html.dark .app-container {
  --plan-ppt-bg: var(--el-color-success-light-9);
  --plan-done-bg: var(--el-color-primary-light-9);
}
/* 主列表保持普通行底色；标色单元格保留自己的底色，待检测视图仍用默认交互。 */
.table-card :deep(.el-table.list-data-table:not(.is-flow-pending)) {
  --el-table-current-row-bg-color: var(--el-table-tr-bg-color);
  --el-table-row-hover-bg-color: var(--el-table-tr-bg-color);
}
.table-card :deep(.el-table.list-data-table:not(.is-flow-pending) td[class*="wb-cell-color-"]) {
  --wb-cell-bg-hover: var(--wb-cell-bg);
}
.view-heading {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  align-items: center;
}
.lifecycle-nav {
  grid-template-columns: repeat(5, minmax(0, 1fr));
}
.filter-select {
  flex: 1 1 100px;
  min-width: 100px;
}
.filter-strip :deep(.harvest-range) {
  flex: 1 1 140px;
  width: auto;
  min-width: 100px;
}
.table-card :deep(.el-tag.target-tone-secreted) { color: #be185d; background: #fdf2f8; border-color: #f9a8d4; }
.table-card :deep(.el-tag.target-tone-cell) { color: #0f766e; background: #f0fdfa; border-color: #99f6e4; }
.sheet-wrap :deep(.sheet-tone-secreted) { color: #be185d; }
.sheet-wrap :deep(.sheet-tone-cell) { color: #0f766e; }
.table-card :deep(.el-tag.workbench-status-tag.status-tone-flow-wait) {
  color: #1d4ed8;
  background: var(--el-color-primary-light-9);
  border-color: #93c5fd;
}
.table-card :deep(.el-tag.workbench-status-tag.status-tone-flow-run) {
  color: #c2410c;
  background: var(--el-color-warning-light-9);
  border-color: #fdba74;
}
.table-card :deep(.el-tag.workbench-status-tag.status-tone-flow-need) {
  color: #a16207;
  background: #fefce8;
  border-color: #facc15;
}
.table-card :deep(.el-tag.workbench-status-tag.status-tone-flow-ppt) {
  color: #3f6212;
  background: #f7fee7;
  border-color: #bef264;
}
.table-card :deep(.el-tag.workbench-status-tag.status-tone-flow-done) {
  color: #14532d;
  background: #dcfce7;
  border-color: #166534;
}
.table-card :deep(.el-tag.workbench-status-tag.status-tone-flow-recheck) {
  color: #b91c1c;
  background: var(--el-color-danger-light-9);
  border-color: #fca5a5;
}
.flow-has-cell {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.flow-has-cell-yes {
  color: var(--el-color-success);
  font-weight: 600;
}
.list-data-table.is-flow-pending :deep(.flow-cell-editor) {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  --el-date-editor-width: 100%;
}
.flow-cell-text {
  display: block;
  width: 100%;
  min-height: 24px;
  padding: 2px 4px;
  overflow: hidden;
  line-height: 20px;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  background: transparent;
  border: 0;
  border-radius: var(--el-border-radius-base);
}
.flow-cell-text.is-multiline {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.flow-cell-text.is-empty {
  color: var(--el-text-color-placeholder);
}
button.flow-cell-text:hover,
button.flow-cell-text:focus-visible {
  color: var(--el-color-primary);
  cursor: text;
  background: var(--el-fill-color-light);
}
.list-data-table.is-flow-pending :deep(.el-date-editor.flow-plan-date) {
  --el-date-editor-width: 100%;
  width: 100% !important;
  max-width: 100%;
  min-width: 0 !important;
}
.list-data-table.is-flow-pending :deep(td.flow-detect-column .cell) {
  white-space: pre-wrap;
  overflow: visible;
  text-overflow: clip;
  line-height: normal;
}
.flow-detect-text :deep(textarea) {
  min-height: 22px !important;
  line-height: 20px;
  padding: 2px 6px;
  resize: none;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.table-card :deep(td.flow-plan-column) {
  position: relative;
  padding: 0 !important;
  vertical-align: middle;
}
.table-card :deep(td.flow-plan-column > .cell) {
  position: static;
  height: 100%;
  padding: 0 !important;
  overflow: visible;
  line-height: normal;
}
.flow-plan-date-cell {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: auto;
  min-width: 0;
  height: auto;
}
.flow-plan-date-cell :deep(.flow-plan-date) {
  position: absolute;
  inset: 0;
  width: 100% !important;
  max-width: none;
  height: 100% !important;
  margin: 0;
}
.flow-plan-date-cell :deep(.el-input),
.flow-plan-date-cell :deep(.el-input__wrapper) {
  width: 100%;
  height: 100%;
  box-shadow: none !important;
}
.flow-plan-date-cell :deep(.el-input__prefix) {
  display: none;
}
.flow-plan-date-cell :deep(.el-input__suffix) {
  position: absolute;
  top: 50%;
  right: 2px;
  background: transparent;
  transform: translateY(-50%);
}
.flow-plan-date-cell :deep(.el-input__inner),
.flow-plan-date-cell :deep(.el-input__inner::placeholder) {
  color: transparent;
  -webkit-text-fill-color: transparent;
}
.flow-plan-date-text {
  position: relative;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  padding: 0;
  pointer-events: none;
  color: var(--el-text-color-primary);
  font-size: 13px;
  line-height: 1.3;
  white-space: normal;
  text-align: center;
  overflow: hidden;
  flex-wrap: wrap;
  align-content: safe center;
}
.flow-plan-date-text.is-empty {
  color: var(--el-text-color-placeholder);
}
.flow-plan-date-cell.is-plan-ppt,
.flow-plan-date-cell.is-plan-ppt :deep(.el-input__wrapper),
.sheet-wrap :deep(.vxe-body--row > .vxe-body--column.flow-plan-column.is-plan-ppt) {
  background-color: var(--plan-ppt-bg) !important;
}
.flow-plan-date-cell.is-plan-done,
.flow-plan-date-cell.is-plan-done :deep(.el-input__wrapper),
.sheet-wrap :deep(.vxe-body--row > .vxe-body--column.flow-plan-column.is-plan-done) {
  background-color: var(--plan-done-bg) !important;
}
.sheet-wrap :deep(.vxe-body--column.flow-plan-column) {
  color: var(--el-text-color-primary);
}
.sheet-wrap :deep(.vxe-body--column.flow-plan-column .vxe-cell) {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 0 !important;
}
/* 全阴整行红字，已取消整行蓝字。只改字色，靶点底色标记不动。 */
.table-card :deep(tr.is-synthesis-row-red > td),
.table-card :deep(tr.is-synthesis-row-red > td .cell),
.table-card :deep(tr.is-synthesis-row-red > td .el-tag),
.table-card :deep(tr.is-synthesis-row-red .target-corner-badge),
.table-card :deep(.vxe-body--row.is-synthesis-row-red > .vxe-body--column),
.table-card :deep(.vxe-body--row.is-synthesis-row-red > .vxe-body--column .vxe-cell) {
  --el-tag-text-color: var(--el-color-danger);
  color: var(--el-color-danger);
}
.table-card :deep(tr.is-synthesis-row-blue > td),
.table-card :deep(tr.is-synthesis-row-blue > td .cell),
.table-card :deep(tr.is-synthesis-row-blue > td .el-tag),
.table-card :deep(tr.is-synthesis-row-blue .target-corner-badge),
.table-card :deep(.vxe-body--row.is-synthesis-row-blue > .vxe-body--column),
.table-card :deep(.vxe-body--row.is-synthesis-row-blue > .vxe-body--column .vxe-cell) {
  --el-tag-text-color: var(--el-color-primary);
  color: var(--el-color-primary);
}
.assay-breakdown {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.assay-breakdown-main {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.assay-breakdown-chip {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  height: 32px;
  color: var(--el-text-color-regular);
  font-size: 12px;
  background: var(--el-fill-color-light);
  border: 1px solid transparent;
  border-radius: 6px;
  cursor: pointer;
}
.assay-breakdown-chip strong { font-size: 14px; }
.assay-breakdown-chip:hover { border-color: var(--el-color-primary-light-5); }
.assay-breakdown-chip.is-active {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary);
}
.assay-breakdown-table {
  display: grid;
  grid-template-columns: 76px repeat(var(--flow-count), minmax(70px, 1fr)) 54px;
  gap: 1px;
  overflow-x: auto;
  background: var(--el-border-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}
.assay-breakdown-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 0;
  height: 30px;
  padding: 0 6px;
  color: var(--el-text-color-regular);
  font-size: 12px;
  white-space: nowrap;
  background: var(--el-bg-color);
  border: 0;
  border-radius: 0;
}
button.assay-breakdown-cell { cursor: pointer; }
button.assay-breakdown-cell:hover { background: var(--el-fill-color); }
.assay-breakdown-cell.is-head {
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
}
.assay-breakdown-cell.is-total { background: var(--el-fill-color-lighter); }
.assay-breakdown-cell.is-corner,
.assay-breakdown-cell.is-row-label {
  position: sticky;
  left: 0;
  z-index: 1;
  border-right: 1px solid var(--el-border-color-lighter);
}
.assay-breakdown-cell.is-corner {
  background: linear-gradient(
    to top right,
    var(--el-fill-color-light) calc(50% - 0.5px),
    var(--el-border-color) 50%,
    var(--el-fill-color-light) calc(50% + 0.5px)
  );
}
.assay-breakdown-cell.is-corner i {
  position: absolute;
  color: var(--el-text-color-secondary);
  font-size: var(--list-caption-font-size);
  font-style: normal;
  line-height: 1;
}
.assay-breakdown-cell.is-corner i:first-child { top: 4px; right: 6px; }
.assay-breakdown-cell.is-corner i:last-child { bottom: 4px; left: 6px; }
.assay-breakdown strong {
  font-variant-numeric: tabular-nums;
  transition: opacity 0.2s;
}
.assay-breakdown .tone-wait strong { color: var(--el-color-warning); }
.assay-breakdown .tone-run strong { color: var(--el-color-primary); }
.assay-breakdown .tone-done strong { color: var(--el-color-success); }
.assay-breakdown .tone-skip strong { color: var(--el-color-primary-light-3); }
.assay-breakdown strong.is-zero { color: var(--el-text-color-placeholder); }
.assay-breakdown strong.is-pending { opacity: 0; }
.assay-breakdown-cell.is-active,
.assay-breakdown-cell.is-active:hover {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  box-shadow: inset 0 0 0 1px var(--el-color-primary);
}
.assay-breakdown-tip {
  margin: 0;
  color: var(--el-text-color-placeholder);
  font-size: var(--list-caption-font-size);
  line-height: 16px;
}
.table-card :deep(.status-column-cell .cell) {
  padding-right: 4px;
  padding-left: 4px;
}
.target-corner-badges {
  position: absolute;
  top: 2px;
  right: 3px;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  pointer-events: none;
}
.target-corner-badge {
  padding: 0 3.5px;
  font-size: var(--list-caption-font-size);
  font-style: normal;
  font-weight: 500;
  line-height: 13px;
  white-space: nowrap;
  border-radius: 3px;
}
.target-corner-badge.is-eng {
  color: #6b21a8;
  background: #f5eeff;
  border: 1px solid #dfd0f7;
}
.target-corner-badge.is-internal {
  color: #0958d9;
  background: var(--el-color-primary-light-9);
  border: 1px solid #c9e0ff;
}
.target-corner-badge.is-isotype {
  color: #006d75;
  background: #e6fffb;
  border: 1px solid #b5f5ec;
}
.target-corner-badge.is-drift {
  color: #d46b08;
  background: #fff7e6;
  border: 1px solid #ffd591;
}
.drawer-field-stack {
  display: flex;
  flex-direction: column;
  width: 100%;
  min-width: 0;
}
.drawer-control {
  position: relative;
  width: 100%;
  min-width: 0;
}
.drawer-lock-mask {
  position: absolute;
  inset: 0;
  z-index: 2;
  cursor: not-allowed;
}
.drift-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  margin-top: 3px;
  padding: 2px 7px;
  border-radius: 5px;
  background: #fff4e5;
  color: #b76e00;
  font-size: 11.5px;
  line-height: 18px;
}
.drift-banner-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.drift-adopt-btn {
  padding: 1px 8px;
  border: 1px solid #f59e0b;
  border-radius: 4px;
  background: var(--el-bg-color);
  color: #b76e00;
  font-size: var(--list-caption-font-size);
  cursor: pointer;
  flex-shrink: 0;
}
.drift-adopt-btn:hover {
  background: #fef3c7;
}
.code-suggest-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 12px;
}
.code-suggest-val {
  color: var(--el-text-color-primary);
  font-weight: 500;
}
.code-suggest-hint {
  color: var(--el-text-color-secondary);
  font-size: var(--list-caption-font-size);
  overflow: hidden;
  text-overflow: ellipsis;
}
@media (max-width: 1100px) {
  .lifecycle-nav {
    grid-template-columns: repeat(5, minmax(130px, 1fr));
    overflow-x: auto;
  }
}

html.dark .table-card :deep(.el-tag.target-tone-secreted) {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
  border-color: var(--el-color-danger-light-7);
}

html.dark .table-card :deep(.el-tag.target-tone-cell) {
  color: var(--vita-library-text);
  background: var(--vita-library-bg);
  border-color: var(--vita-library-border);
}

html.dark .target-corner-badge.is-eng {
  color: var(--vita-king-text);
  background: var(--vita-king-bg);
  border-color: var(--vita-king-border);
}

html.dark .target-corner-badge.is-internal {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-7);
}

html.dark .target-corner-badge.is-isotype {
  color: var(--vita-library-text);
  background: var(--vita-library-bg);
  border-color: var(--vita-library-border);
}

html.dark .target-corner-badge.is-drift {
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
  border-color: var(--el-color-warning-light-7);
}
html.dark .table-card :deep(tr.is-synthesis-row-red > td),
html.dark .table-card :deep(tr.is-synthesis-row-red > td .cell),
html.dark .table-card :deep(tr.is-synthesis-row-red > td .el-tag),
html.dark .table-card :deep(tr.is-synthesis-row-red .target-corner-badge),
html.dark .table-card :deep(.vxe-body--row.is-synthesis-row-red > .vxe-body--column) {
  color: var(--el-color-danger);
}
html.dark .table-card :deep(tr.is-synthesis-row-blue > td),
html.dark .table-card :deep(tr.is-synthesis-row-blue > td .cell),
html.dark .table-card :deep(tr.is-synthesis-row-blue > td .el-tag),
html.dark .table-card :deep(tr.is-synthesis-row-blue .target-corner-badge),
html.dark .table-card :deep(.vxe-body--row.is-synthesis-row-blue > .vxe-body--column) {
  color: var(--el-color-primary);
}

html.dark .drift-banner {
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
}

html.dark .drift-adopt-btn {
  color: var(--el-color-warning);
  border-color: var(--el-color-warning);
}

html.dark .drift-adopt-btn:hover {
  background: var(--el-color-warning-light-9);
}

.affinity-files {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}
.affinity-file-hint {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
}
.affinity-file-row {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  justify-content: space-between;
  overflow-wrap: anywhere;
}
.affinity-file-name,
.affinity-file-link {
  color: var(--el-color-primary);
  font-size: 12px;
  line-height: 1.4;
  cursor: pointer;
}
.affinity-file-name {
  min-width: 0;
  text-align: left;
  word-break: break-all;
}
.affinity-file-actions {
  display: inline-flex;
  flex: none;
  gap: 6px;
}
.affinity-file-link.is-danger {
  color: var(--el-color-danger);
}
:deep(.result-upload-column .cell),
:deep(.date-result-column .cell) {
  display: flex;
  align-items: center;
  justify-content: center;
  padding-left: 6px;
  padding-right: 6px;
}
.sheet-wrap :deep(.vxe-table--render-default .vxe-body--column.date-result-column.col--ellipsis > .vxe-cell),
.sheet-wrap :deep(.vxe-table--render-default .vxe-body--column.date-result-column.col--ellipsis > .vxe-cell > .vxe-cell--wrapper) {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
  text-overflow: clip;
  white-space: nowrap;
}
.sheet-wrap :deep(.vxe-body--column.date-result-column > .vxe-cell > .vxe-cell--wrapper) {
  flex: 1;
}
:deep(.result-rate-column .cell) {
  padding-left: 6px;
  padding-right: 6px;
}
.result-rate {
  white-space: nowrap;
}
.affinity-excel-picker {
  display: none;
}
.affinity-excel-upload-hit {
  flex: 1;
  align-self: stretch;
  min-width: 28px;
  min-height: 28px;
  padding: 0;
  cursor: pointer;
  background: transparent;
  border: 0;
}
.affinity-excel-stage {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--el-bg-color);
}
.affinity-excel-stage .affinity-file-link {
  flex: none;
  padding: 3px 0;
  background: transparent;
  border: none;
}
.affinity-excel-stage .affinity-file-link:disabled {
  color: var(--el-text-color-disabled);
  cursor: not-allowed;
}
.affinity-excel-stage-bar {
  display: flex;
  flex: none;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.affinity-excel-stage-bar strong {
  min-width: 0;
  overflow: hidden;
  font-size: 14px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.affinity-excel-stage-actions {
  display: inline-flex;
  flex: none;
  flex-wrap: wrap;
  max-width: 100%;
  gap: 12px;
}
.affinity-excel-stage-view {
  flex: 1;
  min-width: 0;
  min-height: 0;
}
.affinity-excel-stage-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}
.affinity-excel-stage-body.is-split {
  flex-direction: row;
}
.affinity-excel-stage-files {
  box-sizing: border-box;
  flex: none;
  width: 320px;
  max-width: 100%;
  padding: 12px 16px;
  overflow: auto;
  border-right: 1px solid var(--el-border-color-lighter);
}
.affinity-excel-stage-files.is-folders {
  display: flex;
  flex: 1;
  flex-direction: column;
  width: auto;
  border-right: 0;
}
.affinity-excel-stage-files.is-folders:not(:has(.affinity-excel-stage-file)) {
  justify-content: center;
}
.affinity-drop {
  position: sticky;
  top: 0;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 3px;
  align-items: center;
  justify-content: center;
  width: 100%;
  min-height: 92px;
  margin: 0 0 12px;
  padding: 12px 14px;
  color: var(--el-color-primary);
  text-align: center;
  cursor: pointer;
  background: var(--el-color-primary-light-9);
  border: 1px dashed var(--el-color-primary-light-5);
  border-radius: var(--list-chip-radius);
}
.affinity-drop:hover,
.affinity-drop.is-over {
  background: var(--el-color-primary-light-8);
  border-color: var(--el-color-primary);
}
.affinity-drop:disabled {
  cursor: not-allowed;
  opacity: 0.7;
}
.affinity-drop strong {
  color: var(--el-color-primary);
  font-size: 13px;
  font-weight: 600;
}
.affinity-drop span {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.affinity-drop-icon {
  margin-bottom: 2px;
  font-size: 20px;
}
.affinity-drop.is-raw {
  box-sizing: border-box;
  gap: 8px;
  width: min(440px, calc(100% - 48px));
  min-height: 136px;
  margin: 24px auto 16px clamp(24px, 18vw, 280px);
  padding: 24px;
}
.affinity-excel-stage-files.is-folders:not(:has(.affinity-excel-stage-file)) .affinity-drop.is-raw {
  margin-top: 0;
  margin-bottom: 12px;
}
.affinity-drop.is-raw strong {
  font-size: 18px;
}
.affinity-drop.is-raw span {
  font-size: 14px;
}
.affinity-drop.is-raw .affinity-drop-icon {
  margin-bottom: 4px;
  font-size: 28px;
}
.affinity-excel-stage-files.is-affinity {
  align-self: stretch;
  min-height: 0;
}
.affinity-excel-stage-files.is-affinity:not(:has(.affinity-excel-stage-file)) {
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.affinity-drop.is-affinity {
  gap: 8px;
  min-height: 128px;
  padding: 20px 16px;
}
.affinity-excel-stage-files.is-affinity:not(:has(.affinity-excel-stage-file)) .affinity-drop.is-affinity {
  margin-bottom: 12px;
}
.affinity-drop.is-affinity strong {
  font-size: 18px;
  line-height: 1.4;
}
.affinity-drop.is-affinity span {
  font-size: 14px;
  line-height: 1.4;
}
.affinity-drop.is-affinity .affinity-drop-icon {
  margin-bottom: 4px;
  font-size: 28px;
}
.affinity-excel-stage-files.is-folders .synthesis-result-hint {
  box-sizing: border-box;
  width: min(440px, calc(100% - 48px));
  margin-left: clamp(24px, 18vw, 280px);
  text-align: center;
}
@media (max-width: 720px) {
  .affinity-excel-stage-bar {
    flex-wrap: wrap;
    gap: 4px;
  }
  .affinity-excel-stage-body.is-split {
    flex-direction: column;
  }
  .affinity-excel-stage-body.is-split .affinity-excel-stage-files {
    width: 100%;
    max-height: 38%;
    border-right: 0;
    border-bottom: 1px solid var(--el-border-color-lighter);
  }
  .affinity-drop.is-raw,
  .affinity-excel-stage-files.is-folders .synthesis-result-hint {
    width: calc(100% - 32px);
    margin-left: 16px;
    margin-right: 16px;
  }
}
.synthesis-raw-folder-name {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  line-height: 1.4;
  word-break: break-all;
}
.affinity-excel-stage-slot + .affinity-excel-stage-slot {
  margin-top: 16px;
}
.affinity-excel-stage-slot-head {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
}
.affinity-excel-stage-slot-head strong {
  font-size: 13px;
}
.affinity-excel-stage-file {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  margin-top: 8px;
}
.synthesis-result-name {
  min-width: 0;
  padding: 0;
  color: var(--el-color-primary);
  font-size: 13px;
  line-height: 1.4;
  text-align: left;
  word-break: break-all;
  cursor: pointer;
  background: none;
  border: 0;
}
.synthesis-result-name.is-active {
  font-weight: 600;
  text-decoration: underline;
}
.synthesis-result-hint {
  margin: 8px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.assay-cell-split {
  display: flex;
  width: 100%;
  min-width: 0;
  gap: 4px;
}
.assay-cell-head {
  overflow: visible;
  font-size: 12px;
  line-height: 1.2;
}
.assay-cell-head-filter {
  display: inline-flex;
  flex: 1 1 auto;
  align-items: center;
  justify-content: center;
  min-width: max-content;
  padding: 0;
  color: inherit;
  font: inherit;
  cursor: pointer;
  background: transparent;
  border: 0;
}
.assay-cell-head-filter:hover :deep(.wb-hf-caret),
.assay-cell-head-filter.is-open :deep(.wb-hf-caret) {
  opacity: 1;
}
.list-data-table :deep(th.assay-cell-line-column .cell),
.list-data-table :deep(th.flow-plan-column .cell) {
  overflow: visible;
  text-overflow: clip;
}
.list-data-table :deep(td.assay-cell-line-column .cell) {
  width: max-content;
  max-width: none;
  overflow: visible;
  line-height: normal;
  text-overflow: clip;
  white-space: normal;
}
.assay-cell-line-text {
  display: block;
  flex: 0 0 auto;
  width: max-content;
  max-width: none;
  height: auto;
  padding: 2px 6px;
  overflow: visible;
  color: inherit;
  font-size: 12px;
  line-height: 1.35;
  text-align: left;
  text-overflow: clip;
  white-space: pre;
  cursor: pointer;
  background: transparent;
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
}
.assay-cell-line-text.is-empty,
.cell-line-open-text.is-empty {
  color: var(--el-text-color-placeholder);
}
.cell-line-open {
  width: 100%;
  min-width: 0;
  padding: 4px 8px;
  text-align: left;
  cursor: pointer;
  background: var(--el-fill-color-blank);
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
}
.cell-line-open-text {
  display: block;
  overflow: visible;
  font-size: 12px;
  line-height: 1.35;
  text-overflow: clip;
  white-space: pre-line;
}
.strategy-open-row {
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.4;
}
.strategy-open-link {
  color: var(--el-color-primary);
  text-decoration: none;
}
.strategy-open-link:hover {
  text-decoration: underline;
}
.sheet-wrap :deep(.vxe-body--column.cell-line-sheet) {
  height: auto !important;
}
.sheet-wrap :deep(.vxe-body--column.cell-line-sheet > .vxe-cell),
.sheet-wrap :deep(.vxe-body--column.cell-line-sheet > .vxe-cell > .vxe-cell--wrapper) {
  height: auto !important;
  max-height: none !important;
  overflow: visible !important;
  white-space: pre !important;
}
.affinity-excel-stage :deep(.preview-sheet td) {
  max-width: none;
  font-size: 13px;
  white-space: nowrap;
}
.affinity-excel-stage :deep(.preview-excel-cell.is-fit .preview-excel-cell-image) {
  width: 100%;
  height: 100%;
  max-width: none;
  max-height: none;
  object-fit: contain;
  object-position: center;
}
</style>
