<template>
  <div class="library-order-page" :class="{ 'is-list-table-locked': listTableLocked }">
    <AdvancedOpsBar v-model="showAdvancedOps">
      <template v-if="showAdvancedOps">
        <el-input
          v-model="listQuery.source_project_code"
          clearable
          v-bind="headerTop('source_project_code', '项目编号')"
          title="多个编号用逗号、空格或换行分隔，按完整编号查找；只填一个时按包含查找"
          @keyup.enter="handleFilter"
          @clear="handleFilter"
        />
        <el-input
          v-model="listQuery.library_batch_no"
          clearable
          v-bind="headerTop('library_batch_no', '库批次号')"
          title="多个批号用逗号、空格或换行分隔，按完整批号查找；只填一个时按包含查找"
          @keyup.enter="handleFilter"
          @clear="handleFilter"
        />
        <ListFilterSelect
          :model-value="listQuery.build_type"
          clearable
          v-bind="headerTop('build_type', '建库类型')"
          @change="onBuildTypeFilter"
        >
          <el-option v-for="item in optionLists.build_type" :key="item.value" :label="item.label" :value="item.value" />
        </ListFilterSelect>
        <UserSelect v-model="listQuery.pm" multi-gesture :options="optionLists.pm" v-bind="headerTop('pm', 'PM')" clearable @change="handleFilter" />
        <ListFilterSelect v-model="listQuery.study_type" clearable filterable v-bind="headerTop('study_type', '课题类型')" @change="handleFilter">
          <el-option v-for="item in optionLists.study_type" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
        <ListFilterSelect v-model="listQuery.sample_type" clearable v-bind="headerTop('sample_type', '样品类型')" @change="handleFilter">
          <el-option v-for="item in optionLists.sample_type" :key="item.value" :label="item.label" :value="item.value" />
        </ListFilterSelect>
        <ListFilterSelect v-model="listQuery.mouse_strain" clearable v-bind="headerTop('mouse_strain', '小鼠品系')" @change="handleFilter">
          <el-option v-for="item in optionLists.mouse_strain" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
        <ListFilterSelect
          v-model="listQuery.cell_type"
          clearable
          filterable
          allow-create
          default-first-option
          v-bind="headerTop('cell_type', '细胞类型')"
          @change="handleFilter"
        >
          <el-option v-for="item in optionLists.cell_type" :key="item" :label="item" :value="item" />
        </ListFilterSelect>
        <el-input v-model="listQuery.source_discovery_id" clearable v-bind="headerTop('source_discovery_id', '来源发现 ID')" @keyup.enter="handleFilter" @clear="handleFilter" />
        <el-input v-model="listQuery.notebook_no" clearable v-bind="headerTop('notebook_no', '实验记录本号')" @keyup.enter="handleFilter" @clear="handleFilter" />
        <el-input v-model="listQuery.group_name" clearable v-bind="headerTop('group_name', '分组名')" @keyup.enter="handleFilter" @clear="handleFilter" />
        <el-input v-model="listQuery.mouse_nos" clearable v-bind="headerTop('mouse_nos', '鼠号')" @keyup.enter="handleFilter" @clear="handleFilter" />
        <el-input v-model="listQuery.remark" clearable v-bind="headerTop('remark', '备注')" @keyup.enter="handleFilter" @clear="handleFilter" />
        <el-date-picker
          v-model="startedRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          v-bind="headerTop('started_at', '开始日起', 'startPlaceholder')"
          end-placeholder="开始日止"
          @change="handleFilter"
        />
        <el-date-picker
          v-model="finishedRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          v-bind="headerTop('finished_at', '完成日起', 'startPlaceholder')"
          end-placeholder="完成日止"
          @change="handleFilter"
        />
      </template>
      <template #actions>
        <el-button v-if="!isExcelMode" @click="openColumnPicker">显示字段</el-button>
        <el-button type="warning" :icon="Download" @click="handleListExport">列表导出</el-button>
        <el-button v-if="canManageFiles" type="primary" :icon="Upload" @click="resultUploadVisible = true">批量质检上传</el-button>
      </template>
    </AdvancedOpsBar>

    <WorkbenchPageHeader
      title="文库构建"
      subtitle="按实际建库工艺安排任务，记录必要来源、产物与质控信息。"
      :summary="`共 ${total} 条工单`"
    >
      <div v-if="canOpenInboundRecords() || canOpenCheckoutReview()" class="action-pair">
        <el-button v-if="canOpenInboundRecords()" @click="openInboundRecords">NGS入库记录</el-button>
        <el-button v-if="canOpenCheckoutReview()" :icon="Stamp" @click="openCheckoutReview">出库审核</el-button>
      </div>
      <div v-if="canEdit || canNgs" class="action-pair">
        <el-button
          v-if="canEdit"
          :disabled="!scopesReady || loading || Boolean(batchAction)"
          :loading="batchAction === 'inbound'"
          title="仅处理勾选的待入库工单"
          @click="inboundSelected"
        >一键入库</el-button>
        <el-button
          v-if="canNgs"
          :disabled="!scopesReady || loading || Boolean(batchAction)"
          :loading="batchAction === 'ngs'"
          title="提交前核对勾选的工单"
          @click="handoffSelectedNgs"
        >一键交NGS</el-button>
        <el-button
          v-if="canEdit && showPrimerPlateButton"
          :disabled="!scopesReady || loading || Boolean(batchAction)"
          title="按勾选的同类工单填写当前单元格"
          @click="openPrimerPlate"
        >
          按孔选引物
        </el-button>
        <el-button
          v-if="canEdit"
          :icon="Upload"
          :disabled="!scopesReady || loading || Boolean(batchAction)"
          title="按靶点和建库编号改已有工单，不新建"
          @click="infoUploadVisible = true"
        >批量上传信息</el-button>
      </div>
      <el-button v-if="canEdit" :icon="Box" title="按建库编号筛选结果申请出库，不按勾选项" @click="openBatchCheckout">一键出库</el-button>
      <el-button v-if="canEdit" type="primary" :icon="Plus" @click="handleCreate">新建</el-button>
    </WorkbenchPageHeader>

    <section class="workbench-panel">
      <div class="stats-strip">
        <button
          v-for="item in typeSheets"
          :key="item.statKey"
          type="button"
          :aria-pressed="activeStatKey === item.statKey"
          :title="item.hint"
          class="stat-tile stat-tile-interactive"
          :class="[item.tone, { 'stat-tile-active': activeStatKey === item.statKey }]"
          @click="selectType(item)"
        >
          <span class="stat-copy">
            <span class="stat-label">{{ item.label }}</span>
            <small class="text-hint">{{ item.hint }}</small>
          </span>
          <strong class="stat-value">{{ stats[item.statKey] || 0 }}</strong>
        </button>
      </div>
    </section>

    <div class="filter-strip list-filter-controls">
      <el-input
        v-model="listQuery.library_code"
        class="filter-item filter-keyword"
        clearable
        v-bind="headerTop('library_code', '建库编号')"
        title="多个编号用逗号、空格或换行分隔，按完整编号查找；只填一个时按包含查找"
        :prefix-icon="Search"
        @keyup.enter="handleFilter"
        @clear="handleFilter"
      />
      <ListFilterSelect v-model="listQuery.status" class="filter-item" clearable v-bind="headerTop('status', '状态')" @change="handleFilter">
        <el-option v-for="item in optionLists.status" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <ListFilterSelect v-model="listQuery.priority" class="filter-item" clearable v-bind="headerTop('priority', '优先级')" @change="handleFilter">
        <el-option v-for="item in optionLists.priority" :key="item" :label="item" :value="item" />
      </ListFilterSelect>
      <UserSelect
        v-model="listQuery.owner"
        class="filter-item"
        multi-gesture
        :options="optionLists.owner"
        v-bind="headerTop('owner', '负责人')"
        clearable
        @change="handleFilter"
      />
      <ListFilterSelect v-model="listQuery.sample_source" class="filter-item" clearable v-bind="headerTop('sample_source', '样品来源')" @change="handleFilter">
        <el-option v-for="item in optionLists.sample_source" :key="item.value" :label="item.label" :value="item.value" />
      </ListFilterSelect>
      <WorkbenchTargetFilter
        v-model="listQuery.target_name"
        class="filter-item"
        v-bind="headerTop('target_name', '靶点')"
        :search="fetchLibraryRecordedTargets"
        @change="handleFilter"
      />
      <el-date-picker
        v-model="instrumentRange"
        class="filter-range"
        type="daterange"
        value-format="YYYY-MM-DD"
        range-separator="至"
        v-bind="headerTop('instrument_on', '上机日起', 'startPlaceholder')"
        end-placeholder="上机日止"
        @change="handleFilter"
      />
      <div class="filter-actions list-filter-actions">
        <WorkbenchHeaderFilterChip v-bind="headerChipBind" />
        <button
          type="button"
          class="list-advanced-trigger"
          :class="{ 'is-active': showAdvancedOps || hasAdvancedFilters }"
          :title="hasAdvancedFilters ? '高级筛选已启用' : '高级操作'"
          @click="showAdvancedOps = !showAdvancedOps"
        >
          <el-icon><Tools /></el-icon>
        </button>
        <el-button
          class="list-filter-action-button"
          type="primary"
          :icon="Search"
          title="右键清空筛选"
          @click="handleFilter"
          @contextmenu.prevent="resetFilters"
        >查询</el-button>
        <el-button class="list-filter-action-button" :icon="Refresh" @click="resetFilters">重置</el-button>
        <WorkbenchViewToggle
          :model-value="viewMode"
          @toggle="toggleViewMode"
          @reset-columns="resetSheetColumnOrder"
        />
      </div>
    </div>

    <WorkbenchTableCard
      class="table-card"
      :query="listQuery"
      :total="total"
      :page-sizes="[20, 50, 100, 200, 500]"
      show-jumper
      @size-change="handleSizeChange"
      @current-change="handleCurrentChange"
    >
      <div ref="listTableBody" class="list-table-body">
      <WorkbenchDataTable
        v-if="viewMode === 'workbench'"
        dock-horizontal-bar
        ref="workbenchTable"
        :height="listTableHeight"
        v-loading="loading"
        :storage-key="viewPrefsStorageKey"
        pin-first="source_project_code"
        :columns="workbenchColumns"
        :data="list"
        border
        stripe
        fit
        highlight-current-row
        size="large"
        class="list-data-table"
        style="width: 100%"
        row-key="id"
        selectable
        :header-menu-states="headerMenuStates"
        @selection-change="onSelectionChange"
        :row-class-name="workbenchRowClassName"
        @header-menu="openHeaderMenu"
        @row-click="onWorkbenchRowClick"
        @row-contextmenu="onWorkbenchRowContextMenu"
      >
        <template #source_project_code="{ row }">
          <span
            v-if="row.source_discovery_id"
            class="list-code-text is-clickable"
            title="查看来源发现安排"
            @click.stop="openSourceDiscovery(row.source_discovery_id)"
          >{{ row.source_project_code }}</span>
          <span v-else class="list-code-text">{{ row.source_project_code }}</span>
        </template>
        <template #priority="{ row }">
          <WorkbenchPriorityCell
            :value="row.priority"
            :options="optionLists.priority"
            :editable="canEditRow(row)"
            @change="(value) => persistRowValue(row, 'priority', value)"
          />
        </template>
        <template #status="{ row }">
          <WorkbenchStatusEditor
            :value="row.status"
            :options="optionLists.status"
            :type="statusTone(row.status)"
            :editable="canEditRow(row)"
            @change="(value) => persistRowValue(row, 'status', value)"
          />
        </template>
        <template #received_on="{ row }">
          <WorkbenchInlineDatePicker
            v-model="row.received_on"
            class="inline-date"
            :disabled="!canEditRow(row)"
            @change="persistRow(row, 'received_on')"
          />
        </template>
        <template #actions="{ row }">
          <LibraryRowActions
            :row="row"
            :can-edit="canManageRow(row)"
            :can-handoff="canManageRow(row)"
            :can-ngs="canManageRow(row)"
            :can-view="canViewDetail"
            @qc="openResult"
            @handoff="handleDownstreamHandoff"
            @delete="handleDelete"
          />
        </template>
      </WorkbenchDataTable>

      <WorkbenchSheet
        v-else
        :row-class-name="workbenchRowClassName"
        :actions-width="288"
        @checkbox-change="onSheetCheckbox"
        @checkbox-all="onSheetCheckbox"
      >
        <template #column="{ column }">
          <VxeColumn
            :field="column.key"
            :title="sheetColumnTitle(column)"
            :width="sheetColumnWidth(column)"
            :min-width="column.minWidth || 150"
            :edit-render="sheetCustomEditRender"
          >
            <template #edit="{ row }">
              <div v-if="sheetEditSource === 'dblclick'" class="sheet-picker-editor">
                <span class="sheet-picker-editor__value">{{ sheetPickerDisplayValue(row, column) }}</span>
                <VxeSelect
                  v-model="row[column.key]"
                  class-name="sheet-grid-editor sheet-picker-control"
                  filterable
                  remote
                  clearable
                  :options="sheetCatalogSelectOptions"
                  :popup-config="sheetCatalogPopupConfig"
                  :remote-config="sheetCatalogRemoteConfig"
                  empty-text="输入名称或序列"
                  @visible-change="onSheetPickerVisibleChange"
                />
              </div>
              <VxeInput
                v-else
                :model-value="sheetDirectTextValue(row, column.key)"
                class-name="sheet-grid-editor"
                @update:model-value="setSheetDirectValue(row, column.key, $event)"
              />
            </template>
          </VxeColumn>
        </template>
        <template #actions="{ row }">
          <div @mousedown.stop @click.stop>
            <LibraryRowActions
              show-detail
              :row="row"
              :can-edit="canManageRow(row)"
              :can-handoff="canManageRow(row)"
              :can-ngs="canManageRow(row)"
              :can-view="canViewDetail"
              @detail="openRecordDetail"
              @qc="openResult"
              @handoff="handleDownstreamHandoff"
              @delete="handleDelete"
            />
          </div>
        </template>
        <template #range-overlay>
          <button
            v-if="showLibraryCodeFillHandle"
            type="button"
            class="library-code-fill-handle"
            title="往上或往下拖，按末尾数字递增填充建库编号"
            aria-label="往上或往下拖，按末尾数字递增填充建库编号"
            @mousedown.stop.prevent="onLibraryCodeFillStart"
          />
        </template>
      </WorkbenchSheet>
      </div>

    </WorkbenchTableCard>

    <WorkbenchDrawer
      v-model="drawerVisible"
      size="560px"
      label-width="92px"
      title-mark
      :title="drawerTitle"
      :row="editingRow"
      :sections="editorSections"
      :disabled="!canEditRow(editingRow) && !canManageRow(editingRow)"
      :has-prev="hasPrevEditor"
      :has-next="hasNextEditor"
      @shift="shiftEditor"
    >
      <template #meta>
        <div v-if="drawerHeaderFacts.length" class="drawer-header-facts">
          <span
            v-for="fact in drawerHeaderFacts"
            :key="fact.key"
            :class="{ 'is-type': fact.key === 'type' }"
          >
            {{ fact.text }}
          </span>
        </div>
      </template>
      <template #actions>
        <LibraryRowActions
          :row="editingRow"
          :can-edit="canManageRow(editingRow)"
          :can-handoff="canManageRow(editingRow)"
          :can-ngs="canManageRow(editingRow)"
          :can-view="canViewDetail"
          @qc="openResult"
          @handoff="handleDownstreamHandoff"
          @delete="handleDelete"
        />
        <el-button
          v-if="editingRow.build_type === BUILD_PHAGE_DISPLAY"
          class="list-table-action-btn"
          type="primary"
          plain
          :icon="Histogram"
          :disabled="!canEditRow(editingRow)"
          :title="canEditRow(editingRow) ? '库容计算' : '您没有权限修改库容'"
          @click="openCapacity(editingRow)"
        >
          库容计算
        </el-button>
        <el-button
          v-if="canEditRow(editingRow) && editingRow.source_discovery_id"
          class="list-table-action-btn"
          type="primary"
          plain
          :icon="Box"
          title="把来源发现安排在库的冻存细胞提交出库申请"
          @click="openRowCheckout(editingRow)"
        >
          冻存出库
        </el-button>
      </template>
      <template #field="{ field }">
                <div v-if="field.type === 'primer-matrix'" class="primer-matrix">
                  <span />
                  <span class="primer-matrix-heading">正向引物</span>
                  <span class="primer-matrix-heading">反向引物</span>
                  <span class="primer-matrix-heading">浓度 ng/ul</span>
                  <template v-for="primer in field.rows" :key="primer.chain">
                    <strong class="primer-chain">{{ primer.chain }}</strong>
                    <el-select
                      v-model="editingRow[primer.forward.key]"
                      allow-create
                      clearable
                      filterable
                      no-data-text="输入名称或序列"
                      :loading="catalogLoading"
                      :filter-method="filterCatalog"
                      :disabled="!canEditRow(editingRow)"
                      @change="(value) => onCatalogChange(editingRow, primer.forward, value)"
                    >
                      <el-option v-for="item in catalogOptions" :key="item.id" :label="item.name" :value="item.name" />
                    </el-select>
                    <el-select
                      v-model="editingRow[primer.reverse.key]"
                      allow-create
                      clearable
                      filterable
                      no-data-text="输入名称或序列"
                      :loading="catalogLoading"
                      :filter-method="filterCatalog"
                      :disabled="!canEditRow(editingRow)"
                      @change="(value) => onCatalogChange(editingRow, primer.reverse, value)"
                    >
                      <el-option v-for="item in catalogOptions" :key="item.id" :label="item.name" :value="item.name" />
                    </el-select>
                    <el-input
                      v-model="editingRow[primer.concentrationKey]"
                      :disabled="!canEditRow(editingRow)"
                      @blur="persistRow(editingRow, primer.concentrationKey)"
                    />
                  </template>
                </div>
                <div
                  v-else-if="field.type === 'source-link'"
                  class="source-link"
                  :class="{ 'is-link': Boolean(editingRow[field.key]) }"
                  @click="openSourceDiscovery(editingRow[field.key])"
                >
                  <el-input :model-value="editingRow[field.key] || '手工创建'" readonly>
                    <template v-if="editingRow[field.key]" #suffix>
                      <span class="source-link-action">查看</span>
                    </template>
                  </el-input>
                </div>
                <el-select
                  v-else-if="field.type === 'catalog-select'"
                  v-model="editingRow[field.key]"
                  allow-create
                  clearable
                  filterable
                  no-data-text="输入名称或序列"
                  :loading="catalogLoading"
                  :filter-method="filterCatalog"
                  style="width: 100%"
                  :disabled="!canEditRow(editingRow)"
                  @change="(value) => onCatalogChange(editingRow, field, value)"
                >
                  <el-option
                    v-for="item in catalogOptions"
                    :key="item.id"
                    :label="item.name"
                    :value="item.name"
                  >
                    <span>{{ item.name }}</span>
                    <span v-if="item.short_sequence" class="catalog-sequence">{{ item.short_sequence }}</span>
                  </el-option>
                </el-select>
                <WorkbenchLineInput
                  v-else-if="field.type === 'plate-list'"
                  :model-value="plateDraft"
                  placeholder="一行一个板号"
                  :disabled="!canEditRow(editingRow)"
                  @update:model-value="onPlateDraftInput"
                  @blur="persistRow(editingRow, 'plate_nos')"
                />
                <span v-else-if="field.key === 'remark' && !canManageRow(editingRow)" class="remark-text">{{ editingRow.remark || '' }}</span>
                <WorkbenchDrawerField v-else v-bind="drawerFieldBind(field)" />
      </template>
    </WorkbenchDrawer>
    <el-dialog v-model="createVisible" title="新增文库工单" width="640px" append-to-body>
      <div class="create-rows">
        <section v-for="row in createRows" :key="row.method" class="create-row">
          <div class="create-name" :class="`tone-${row.tone}`">{{ row.method }}</div>
          <div class="create-picks">
            <button
              v-for="pick in row.picks"
              :key="pick.id"
              type="button"
              class="create-chip"
              :class="[`tone-${row.tone}`, { on: createPick === pick.id }]"
              :title="pick.hint || ''"
              @click="createPick = pick.id"
            >
              {{ pick.label }}
            </button>
          </div>
        </section>
      </div>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :disabled="!createPick" :loading="creating" @click="confirmCreate">创建</el-button>
      </template>
    </el-dialog>
    <el-dialog v-model="capacityVisible" title="库容计算" width="min(420px, 94vw)" append-to-body :close-on-click-modal="false">
      <div v-if="capacityHasInitial" class="capacity-form">
        <div class="capacity-label">连接率（0.8 表示 80%）</div>
        <el-input v-model="capacityForm.rate" placeholder="例如 0.8" />
      </div>
      <div v-else class="capacity-form">
        <div class="capacity-label">板号</div>
        <el-input v-model="capacityForm.plate" placeholder="例如 2" />
        <div class="capacity-label">这一板菌落数</div>
        <el-input v-model="capacityForm.current" placeholder="例如 100" />
        <div class="capacity-label">上一板菌落数</div>
        <el-input v-model="capacityForm.previous" placeholder="例如 80" />
      </div>
      <template #footer>
        <el-button @click="capacityVisible = false">取消</el-button>
        <el-button type="primary" @click="confirmCapacity">写入</el-button>
      </template>
    </el-dialog>
    <LibraryResultUploadDialog v-model="resultUploadVisible" @uploaded="getList" />
    <LibraryCellCheckoutDialog
      v-model="checkoutVisible"
      :selection="checkoutSelection"
      :headline="checkoutHeadline"
      @submitted="onCheckoutSubmitted"
    />
    <LibraryPrimerPlateDialog
      v-model="primerPlateVisible"
      :rows="primerPlateRows"
      :build-type="primerPlateType"
      @applied="onPrimerPlateApplied"
    />
    <LibraryInfoUploadDialog v-model="infoUploadVisible" @applied="getList" />
    <WorkbenchHeaderMenu v-bind="headerMenuBind" />
  </div>
</template>

<script>
import { Box, Download, Histogram, Plus, Refresh, Search, Stamp, Tools, Upload } from '@element-plus/icons-vue'
import {
  ElButton,
  ElDatePicker,
  ElDialog,
  ElIcon,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElSelect,
} from 'element-plus'
import { VxeInput, VxeSelect } from 'vxe-pc-ui'
import { VxeColumn } from 'vxe-table'
import { useUserStore } from '@vben/stores'
import { h } from 'vue'

import {
  batchSaveLibraryOrders,
  deleteLibraryOrder,
  exportLibraryOrderList,
  fetchLibraryOrderColumnValues,
  fetchLibraryOrderList,
  fetchLibraryOrderOptions,
  handoffLibraryOrdersToNgs,
  handoffLibraryToPhage,
  inboundLibraryOrders,
  saveLibraryOrder,
  fetchLibraryRecordedTargets,
  LIBRARY_CREATED_KEY,
  LIBRARY_EDIT,
  LIBRARY_FILE_MANAGE,
  LIBRARY_PAGE_DETAIL,
} from '#/api/molecularLibrary'
import {
  handoffLibraryToTransfection,
  TRANSFECTION_LIBRARY_HANDOFF,
  TRANSFECTION_PAGE,
} from '#/api/molecularTransfection'
import { handoffLibraryToNgs, NGS_LIBRARY_HANDOFF, NGS_PAGE } from '#/api/discoveryNgs'
import { notifyApiError } from '#/api/errors'
import { dateBreakRowClass } from '#/components/workbench/dateBreakRowClass'
import AdvancedOpsBar from '#/components/AdvancedOpsBar.vue'
import ListFilterSelect from '#/components/ListFilterSelect.vue'
import {
  fieldOptionLists,
  uniqueTargetCodes,
  WorkbenchDataTable,
  WorkbenchDrawer,
  WorkbenchDrawerField,
  WorkbenchHeaderFilterChip,
  WorkbenchHeaderMenu,
  WorkbenchInlineDatePicker,
  WorkbenchLineInput,
  WorkbenchPriorityCell,
  WorkbenchPageHeader,
  WorkbenchTableCard,
  WorkbenchSheet,
  workbenchCrudMixin,
  workbenchDrawerMixin,
  workbenchExcelMixin,
  workbenchHeaderMenuMixin,
  workbenchTargetMixin,
  WorkbenchStatusEditor,
  WorkbenchViewToggle,
  WorkbenchTargetFilter,
} from '#/components/workbench'
import UserSelect from '#/components/UserSelect.vue'
import LibraryCellCheckoutDialog from './LibraryCellCheckoutDialog.vue'
import LibraryInfoUploadDialog from './LibraryInfoUploadDialog.vue'
import LibraryPrimerPlateDialog from './LibraryPrimerPlateDialog.vue'
import LibraryResultUploadDialog from './LibraryResultUploadDialog.vue'
import LibraryRowActions from './LibraryRowActions.vue'
import { listPageMixin } from '#/utils/listPage'
import { listTableLockMixin } from '#/utils/listTableLock'
import { hasAccessCode } from '#/utils/accessCode'
import { canHold, canViewManaged, CELL_CHECKOUT_READ, CHECKOUT_READ, INBOUND_READ, isSuperuser } from '#/utils/molecularManage'
import { rememberDiscoveryFocus } from '#/views/Discovery/workbench/discoveryFocus'
import { getSerumUserName } from '#/utils/serumPermission'
import { applyOptionLists } from '#/utils/optionLists'
import { uniqueNames } from '#/utils/userOptions'
import {
  BUILD_PHAGE_DISPLAY,
  BUILD_PHAGE_NGS,
  BUILD_PLASMA_NGS,
  BUILD_PLATE,
  PRIMER_PLATE_SLOTS,
  buildTypeLabel,
  buildTypeOptions,
  CATALOG_NAME_FIELDS,
  FIELDS,
  handoffRowsInScope,
  HEADER_MENU_COLUMNS,
  inBuildTypeScope,
  isIndexFieldRecorded,
  isSheetFieldApplicable,
  LIBRARY_VIEW_PREFS_KEY,
  libraryFieldOptions,
  optionsForBuild,
  orderEditorSections,
  plateNumbersFromText,
  plateNumbersText,
  SAMPLE_SOURCE_OPTIONS,
  SHEET_COLUMN_ORDER,
  SHEET_COLUMNS,
  sheetColumnOrderForBuild,
  sheetColumnsForBuild,
  workbenchColumnsForBuild,
  STAT_TILES,
  stampQcFields,
  statusTone,
  typeGroup,
} from './libraryColumns'
import { filterPrimerCatalog, loadPrimerCatalog } from './primerCatalogOptions'
import {
  effectiveLibrarySize,
  hasInitialLibrarySize,
  initialLibrarySize,
} from './phageDisplay'

const PHAGE_SAMPLE_REQUIRED = {
  received_on: '质粒交接日期',
  plasmid_handoff_person: '质粒交接人',
  source_project_code: '项目编号',
  mouse_strain: '小鼠品系',
  target_name: '靶点',
  study_type: '课题类型',
  pm: 'PM',
  priority: '优先级',
  sample_batch: '样品批次',
  sample_concentration: '样品浓度',
  positive_rate: '阳性率',
  sample_qc: '质控结论',
}

function emptyQuery() {
  return {
    page: 1,
    limit: 20,
    build_type: '',
    library_code: '',
    source_project_code: '',
    library_batch_no: '',
    target_name: '',
    study_type: '',
    status: '',
    priority: '',
    pm: '',
    owner: '',
    sample_source: '',
    sample_type: '',
    cell_type: '',
    mouse_strain: '',
    source_discovery_id: '',
    notebook_no: '',
    group_name: '',
    mouse_nos: '',
    remark: '',
    instrument_on_start: '',
    instrument_on_end: '',
    started_at_start: '',
    started_at_end: '',
    finished_at_start: '',
    finished_at_end: '',
    sort_field: '',
    sort_dir: '',
  }
}

function libraryCodeSeries(seed, count) {
  const text = String(seed || '').trim().toUpperCase()
  const matched = text.match(/^(.*?)(\d+)$/)
  if (!matched || count < 1) return null
  const prefix = matched[1]
  const width = matched[2].length
  const start = Number(matched[2])
  if (!Number.isSafeInteger(start)) return null
  const codes = []
  for (let step = 1; step <= count; step += 1) {
    const next = start + step
    if (!Number.isSafeInteger(next) || next < 0) return null
    const code = `${prefix}${String(next).padStart(width, '0')}`
    if (code.length > FIELDS.library_code.max) return null
    codes.push(code)
  }
  return codes
}

const INDEX_LINKED_KEYS = ['i7_catalog_id', 'i7_name', 'i7_sequence', 'i5_catalog_id', 'i5_name', 'i5_sequence']
const DERIVED_FIELDS = ['status', 'started_at', 'finished_at']
const PEOPLE_FIELDS = ['pm', 'owner', 'qc_owner']
const OPTION_SOURCES = {
  statuses: 'status',
  priorities: 'priority',
  qc_results: 'qc_result',
  cell_types: 'cell_type',
  mouse_strains: 'mouse_strain',
}
const ROW_OPTION_REASONS = { sample_source: 'source', sample_type: 'plasma' }

/** 保存一个字段后后端会联动改写的字段，回包时一起回填。 */
function linkedFields(field) {
  if (field === 'target_codes' || field === 'target_name') return ['target_codes', 'target_name']
  const catalog = CATALOG_NAME_FIELDS[field]
  if (catalog) return [field, catalog.idKey, ...(catalog.sequenceKey ? [catalog.sequenceKey] : [])]
  if (field === 'mouse_strain') return [field, 'sample_type']
  if (field === 'index_mode') return [field, ...INDEX_LINKED_KEYS]
  // 混管 H/K/L 保存阳性细胞数时，后端可能把全角冒号前的打管名写入分组名，回包要一起回填。
  if (field === 'positive_cell_count') return [field, 'group_name']
  return [field]
}

export default {
  name: 'LibraryConstructionList',
  mixins: [
    workbenchExcelMixin,
    workbenchDrawerMixin,
    workbenchCrudMixin,
    workbenchTargetMixin,
    listPageMixin,
    workbenchHeaderMenuMixin,
    listTableLockMixin,
  ],
  listFilterKey: 'libraryConstructionList',
  workbenchFields: FIELDS,
  workbenchApi: {
    list: fetchLibraryOrderList,
    save: saveLibraryOrder,
    saveBatch: batchSaveLibraryOrders,
    remove: deleteLibraryOrder,
    export: exportLibraryOrderList,
    exportName: '文库构建',
    columnValues: fetchLibraryOrderColumnValues,
    errors: { load: { default: '加载文库工单失败' } },
  },
  workbenchSheet: { columns: SHEET_COLUMNS, order: SHEET_COLUMN_ORDER },
  components: {
    AdvancedOpsBar,
    ListFilterSelect,
    WorkbenchDrawer,
    WorkbenchDrawerField,
    WorkbenchHeaderFilterChip,
    WorkbenchHeaderMenu,
    WorkbenchLineInput,
    WorkbenchSheet,
    WorkbenchTargetFilter,
    ElButton,
    ElDatePicker,
    ElDialog,
    ElIcon,
    ElInput,
    ElOption,
    ElSelect,
    LibraryCellCheckoutDialog,
    LibraryInfoUploadDialog,
    LibraryPrimerPlateDialog,
    LibraryResultUploadDialog,
    LibraryRowActions,
    UserSelect,
    Tools,
    WorkbenchDataTable,
    WorkbenchInlineDatePicker,
    WorkbenchPriorityCell,
    WorkbenchPageHeader,
    WorkbenchTableCard,
    WorkbenchStatusEditor,
    WorkbenchViewToggle,
    VxeColumn,
    VxeInput,
    VxeSelect,
  },
  setup() {
    return { Box, BUILD_PHAGE_DISPLAY, Download, fetchLibraryRecordedTargets, Histogram, Plus, Refresh, Search, Stamp, Upload }
  },
  data() {
    return {
      optionLists: { ...fieldOptionLists(FIELDS), pm: [], owner: [], qc_owner: [] },
      buildTypeScope: null,
      buildTypeEditScope: null,
      buildTypeManageScope: [],
      phageNgsSampleOnly: false,
      scopesReady: false,
      excelRowSelectKey: 'id',
      sheetCheckbox: true,
      selectedRows: [],
      checkedOrder: [],
      batchAction: '',
      primerPlateVisible: false,
      primerPlateRows: [],
      primerPlateType: '',
      infoUploadVisible: false,
      showAdvancedOps: false,
      loading: false,
      list: [],
      total: 0,
      stats: Object.fromEntries(STAT_TILES.map((item) => [item.statKey, 0])),
      listQuery: emptyQuery(),
      headerMenuColumns: HEADER_MENU_COLUMNS,
      instrumentRange: [],
      startedRange: [],
      finishedRange: [],
      plateDraft: '',
      catalogQuery: '',
      primerCatalog: [],
      catalogLoading: false,
      consumingCreated: false,
      createVisible: false,
      creating: false,
      capacityVisible: false,
      capacityHasInitial: false,
      capacityRow: null,
      capacityForm: { plate: '', current: '', previous: '', rate: '' },
      resultUploadVisible: false,
      checkoutVisible: false,
      checkoutSelection: null,
      checkoutHeadline: '',
      createPick: '',
      listLoaded: false,
      libraryCodeFill: null,
    }
  },
  computed: {
    catalogOptions() {
      return filterPrimerCatalog(this.primerCatalog, this.catalogQuery)
    },
    canEdit() {
      return hasAccessCode(useUserStore().userInfo, LIBRARY_EDIT)
    },
    canEditSheet() {
      return this.canEdit || (this.scopesReady && this.buildTypeManageScope?.length !== 0)
    },
    showPrimerPlateButton() {
      const type = this.listQuery.build_type
      const types = Array.isArray(type) ? type : (type ? [type] : [])
      if (!types.length) return true
      return types.some((item) => PRIMER_PLATE_SLOTS[item])
    },
    showLibraryCodeFillHandle() {
      if (!this.canEdit || !this.isExcelMode) return false
      const range = this.normalizedSheetRange()
      if (!range || range.c1 !== range.c2) return false
      if (this.sheetColumns[range.c1]?.key !== 'library_code') return false
      return Boolean(this.libraryCodeFill) || range.r1 === range.r2
    },
    canViewDetail() {
      return hasAccessCode(useUserStore().userInfo, LIBRARY_PAGE_DETAIL)
    },
    canManage() {
      const info = useUserStore().userInfo
      return !isSuperuser(info) && canHold(
        info,
        'molecular.library.manage',
        'molecular.library.manage_type.plate_single_cell',
        'molecular.library.manage_type.phage_display',
      )
    },
    canNgs() {
      return this.canManage && this.scopesReady && this.buildTypeManageScope?.length !== 0
    },
    canViewNgs() {
      return hasAccessCode(useUserStore().userInfo, NGS_PAGE)
    },
    canViewTransfection() {
      return hasAccessCode(useUserStore().userInfo, TRANSFECTION_PAGE)
    },
    canManageFiles() {
      return hasAccessCode(useUserStore().userInfo, LIBRARY_FILE_MANAGE)
    },
    activeType() {
      return this.listQuery.build_type || ''
    },
    viewPrefsStorageKey() {
      const type = this.activeType
      const sample = this.phageNgsSampleOnly && type === BUILD_PHAGE_NGS ? '.sample' : ''
      return type ? `${LIBRARY_VIEW_PREFS_KEY}.${type}${sample}` : LIBRARY_VIEW_PREFS_KEY
    },
    activeStatKey() {
      const type = this.activeType
      if (type === BUILD_PLASMA_NGS && ['nano', 'lite'].includes(this.listQuery.sample_type)) {
        return `${BUILD_PLASMA_NGS}:${this.listQuery.sample_type}`
      }
      return type
    },
    hasAdvancedFilters() {
      const keys = [
        'pm',
        'study_type',
        'sample_type',
        'mouse_strain',
        'cell_type',
        'source_project_code',
        'library_batch_no',
        'source_discovery_id',
        'notebook_no',
        'group_name',
        'mouse_nos',
        'remark',
      ]
      return keys.some((key) => String(this.listQuery[key] || '').trim())
        || Boolean(this.startedRange?.length)
        || Boolean(this.finishedRange?.length)
    },
    typeSheets() {
      const tones = ['stat-blue', 'stat-purple', 'stat-orange', 'stat-red', 'stat-slate']
      return STAT_TILES
        .map((item, index) => ({ ...item, tone: tones[index % tones.length] }))
        .filter((item) => inBuildTypeScope(this.buildTypeScope, item.value))
    },
    sheetCatalogSelectOptions() {
      const options = this.catalogOptions.map((item) => ({
        label: item.short_sequence ? `${item.name} ${item.short_sequence}` : item.name,
        value: item.name,
      }))
      return options
    },
    sheetCatalogRemoteConfig() {
      return Object.freeze({
        autoLoad: false,
        queryMethod: this.querySheetCatalogOptions,
      })
    },
    workbenchColumns() {
      return workbenchColumnsForBuild(this.activeType, { sampleOnly: this.phageNgsSampleOnly })
    },
    createRows() {
      return this.scopesReady ? handoffRowsInScope(this.buildTypeEditScope) : []
    },
    createPicks() {
      return this.createRows.flatMap((row) => row.picks)
    },
    drawerTitle() {
      const row = this.editingRow
      if (!row) return '文库构建工单'
      if (this.phageNgsSampleOnly && typeGroup(row.build_type) === BUILD_PHAGE_NGS) {
        return row.source_project_code || buildTypeLabel(row.build_type) || '噬菌体 NGS'
      }
      return row.library_order_id || '系统工单号待生成'
    },
    drawerHeaderFacts() {
      const row = this.editingRow
      if (!row) return []
      const typeText = buildTypeLabel(row.build_type) || '类型待定'
      if (this.phageNgsSampleOnly && typeGroup(row.build_type) === BUILD_PHAGE_NGS) {
        return [{ key: 'type', text: typeText }]
      }
      const targets = uniqueTargetCodes(row.target_codes)
      const targetText = [row.target_name, targets.join('、')].filter(Boolean).join(' · ')
      return [
        { key: 'type', text: typeText },
        { key: 'target', text: targetText || '靶点待关联' },
      ]
    },
    editorSections() {
      return orderEditorSections(typeGroup(this.editingRow?.build_type), this.editingRow, {
        sampleOnly: this.phageNgsSampleOnly,
      })
    },
  },
  created() {
    this.rebuildSheetColumns()
    this.sheetColumnWidths = this.sheetColumnStore()?.loadWidths() || {}
    this.loadSheetColumnColors()
    this.loadOptionLists()
    this.getList({ flushEditor: false }).finally(() => {
      this.listLoaded = true
      this.consumeCreatedQuery()
    })
  },
  activated() {
    if (this.listLoaded && this.isListDataStale()) {
      this.getList({ flushEditor: false })
    }
    this.consumeCreatedQuery()
  },
  beforeUnmount() {
    this.stopLibraryCodeFill()
  },
  deactivated() {
    this.stopLibraryCodeFill()
  },
  watch: {
    '$route.query.created'() {
      this.consumeCreatedQuery()
    },
    'listQuery.build_type'() {
      this.rebuildTypeSheet()
    },
    phageNgsSampleOnly() {
      this.rebuildTypeSheet()
    },
  },
  methods: {
    rebuildTypeSheet() {
      this.clearSheetRange()
      this.rebuildSheetColumns()
      this.sheetColumnWidths = this.sheetColumnStore()?.loadWidths() || {}
      this.loadSheetColumnColors()
      this.sheetLayoutVersion += 1
    },
    onListLoaded(data) {
      if (data && Object.prototype.hasOwnProperty.call(data, 'phage_ngs_sample_only')) {
        this.phageNgsSampleOnly = Boolean(data.phage_ngs_sample_only)
      }
      if (!this.$data.stats) return
      this.stats = Object.fromEntries(Object.keys(this.stats).map((key) => [key, data?.stats?.[key] || 0]))
    },
    workbenchRowClassName({ row, rowIndex }) {
      return dateBreakRowClass({
        list: this.list,
        row,
        rowIndex,
        field: 'instrument_on',
        editingId: this.editingId,
      })
    },
    statusTone,
    async filterCatalog(query = '') {
      this.catalogQuery = String(query || '')
      if (!this.catalogQuery.trim() || this.primerCatalog.length) return
      this.catalogLoading = true
      try {
        this.primerCatalog = await loadPrimerCatalog()
      } catch (error) {
        this.primerCatalog = []
        notifyApiError(error, { messages: { default: '加载引物与 Index 字典失败，请稍后重试' } })
      } finally {
        this.catalogLoading = false
      }
    },
    onCatalogChange(row, field, value) {
      if (!row) return
      row[field.key] = value || null
      // 名称没变也要存：后端按名称回绑字典 ID（纯文本同名条目选字典时才会带上 id）。
      return this.persistRow(row, field.key, { force: true })
    },
    canEditRow(row) {
      return this.scopesReady && this.canEdit && Boolean(row?.build_type)
        && inBuildTypeScope(this.buildTypeEditScope, row.build_type)
    },
    canManageRow(row) {
      return this.scopesReady && Boolean(row?.build_type)
        && inBuildTypeScope(this.buildTypeManageScope, row.build_type)
    },
    canEditField(row, key) {
      if (key === 'remark') return this.canManageRow(row) && isSheetFieldApplicable(row?.build_type, key)
      if (!this.canEditRow(row)) return false
      if (key === 'fridge_location') return false
      if (key === 'build_type') return !this.activeType && row?.status === '待处理'
      return true
    },
    sheetCellLockReason(row, key) {
      const label = this.sheetColumnLabel(key)
      if (key === 'remark') {
        if (!this.canManageRow(row)) return '你没有权限修改备注'
        if (!isSheetFieldApplicable(row?.build_type, key)) {
          return `${buildTypeLabel(row.build_type) || '当前建库类型'}没有「${label}」`
        }
        return ''
      }
      if (!this.canEditRow(row)) return '你没有编辑权限'
      if (key === 'fridge_location') return '库位置由一键入库写入'
      if (!this.canEditField(row, key)) {
        return this.activeType ? '按建库类型筛选时不能改建库类型' : '只有待处理的工单能改建库类型'
      }
      if (!isSheetFieldApplicable(row?.build_type, key)) {
        return `${buildTypeLabel(row.build_type) || '当前建库类型'}没有「${label}」`
      }
      if (!isIndexFieldRecorded(row?.build_type, row?.index_mode, key)) {
        return `当前 Barcode 方式不填写「${label}」`
      }
      if (key === 'plate_nos' && Array.isArray(row?.plate_nos) && row.plate_nos.length > 1) {
        return '单元格只能写一行，多个板号请在详情里修改'
      }
      return this.sheetReadonlyLockReason(key)
    },
    async onBuildTypeFilter(value) {
      if (this.isExcelMode && !await this.flushPendingSheetEdits()) return
      const terms = Array.isArray(value) ? value.filter(Boolean) : (value ? [value] : [])
      const next = terms.length <= 1 ? (terms[0] || '') : terms
      const leavingPlasma = this.listQuery.build_type === BUILD_PLASMA_NGS
        && next !== BUILD_PLASMA_NGS
        && ['nano', 'lite'].includes(this.listQuery.sample_type)
      this.listQuery.build_type = next
      if (leavingPlasma) this.listQuery.sample_type = ''
      if (terms.length === 1 && this.listQuery.sample_source) {
        const allowed = optionsForBuild(SAMPLE_SOURCE_OPTIONS, terms[0])
          .some((item) => item.value === this.listQuery.sample_source)
        if (!allowed) this.listQuery.sample_source = ''
      }
      this.handleFilter()
    },
    async selectType(tile) {
      if (this.isExcelMode && !await this.flushPendingSheetEdits()) return
      const active = this.activeStatKey === tile.statKey
      const leavingPlasma = this.listQuery.build_type === BUILD_PLASMA_NGS && Boolean(this.listQuery.sample_type)
      if (active) {
        this.listQuery.build_type = ''
        if (tile.sampleType) this.listQuery.sample_type = ''
      } else {
        this.listQuery.build_type = tile.value
        if (tile.sampleType) this.listQuery.sample_type = tile.sampleType
        else if (leavingPlasma) this.listQuery.sample_type = ''
      }
      this.handleFilter()
    },
    onLibraryCodeFillStart() {
      const range = this.normalizedSheetRange()
      if (!range || !this.showLibraryCodeFillHandle) return
      this.libraryCodeFill = { rowIndex: range.r1, colIndex: range.c1 }
      window.addEventListener('mousemove', this.onLibraryCodeFillMove)
      window.addEventListener('mouseup', this.onLibraryCodeFillEnd)
    },
    onLibraryCodeFillMove(event) {
      const fill = this.libraryCodeFill
      if (!fill) return
      const hit = this.hitSheetCell(event.target)
      if (!hit || hit.colIndex !== fill.colIndex) return
      this.setSheetRange({
        r1: fill.rowIndex,
        c1: fill.colIndex,
        r2: hit.rowIndex,
        c2: fill.colIndex,
      })
    },
    stopLibraryCodeFill() {
      window.removeEventListener('mousemove', this.onLibraryCodeFillMove)
      window.removeEventListener('mouseup', this.onLibraryCodeFillEnd)
      this.libraryCodeFill = null
    },
    async onLibraryCodeFillEnd() {
      const fill = this.libraryCodeFill
      const endIndex = this.sheetRange?.r2
      this.stopLibraryCodeFill()
      if (!fill) return
      if (endIndex == null || endIndex === fill.rowIndex) {
        this.setSheetRange({
          r1: fill.rowIndex,
          c1: fill.colIndex,
          r2: fill.rowIndex,
          c2: fill.colIndex,
        })
        return
      }
      await this.fillLibraryCodes(fill.rowIndex, endIndex, fill.colIndex)
    },
    /** 从种子格往拖动方向逐格加 1：默认新工单在上，从最近的编号往上拖，编号就和创建先后一致。 */
    async fillLibraryCodes(startIndex, endIndex, colIndex) {
      if (!await this.flushPendingSheetEdits() || !await this.awaitRowSaves()) {
        this.setSheetRange({ r1: startIndex, c1: colIndex, r2: startIndex, c2: colIndex })
        return
      }
      const column = this.sheetColumns[colIndex]
      const seedRow = this.list[startIndex]
      if (!seedRow || column?.key !== 'library_code') return
      const targets = endIndex > startIndex
        ? this.list.slice(startIndex + 1, endIndex + 1)
        : this.list.slice(endIndex, startIndex).reverse()
      if (targets.some((row) => this.isSheetCellLocked(row, 'library_code'))) {
        ElMessage.warning('选中的建库编号有不能修改的格子，本次未填充')
        this.setSheetRange({ r1: startIndex, c1: colIndex, r2: startIndex, c2: colIndex })
        return
      }
      const codes = libraryCodeSeries(seedRow.library_code, targets.length)
      if (!codes) {
        ElMessage.warning('建库编号末尾要有数字才能填充')
        this.setSheetRange({ r1: startIndex, c1: colIndex, r2: startIndex, c2: colIndex })
        return
      }
      const overwritten = targets.filter((row, index) => row.library_code && row.library_code !== codes[index]).length
      if (overwritten) {
        try {
          await ElMessageBox.confirm(
            `其中 ${overwritten} 行已有建库编号，填充后会被改掉。`,
            '覆盖确认',
            { type: 'warning', confirmButtonText: '覆盖' },
          )
        } catch {
          this.setSheetRange({ r1: startIndex, c1: colIndex, r2: startIndex, c2: colIndex })
          return
        }
      }
      try {
        const saved = await batchSaveLibraryOrders({
          items: targets.map((row, index) => this.rowSavePayload({ ...row, library_code: codes[index] }, ['library_code'])),
        })
        const savedById = new Map((saved?.items || []).map((item) => [item.id, item]))
        targets.forEach((row) => {
          const item = savedById.get(row.id)
          if (item) this.applySavedFields(item, ['library_code'])
        })
        ElMessage.success(`已填充 ${targets.length} 个建库编号`)
        this.setSheetRange({ r1: startIndex, c1: colIndex, r2: endIndex, c2: colIndex })
      } catch (error) {
        notifyApiError(error, { messages: { default: '建库编号填充失败' } })
        await this.getList({ flushEditor: false, silent: true })
        this.setSheetRange({ r1: startIndex, c1: colIndex, r2: startIndex, c2: colIndex })
      }
    },
    resetFilters() {
      this.listQuery = { ...emptyQuery(), limit: this.listQuery.limit }
      this.instrumentRange = []
      this.startedRange = []
      this.finishedRange = []
      this.clearHeaderFilters()
      this.persistListFilters()
      this.getList()
    },
    listFilterExtras() {
      return {
        instrumentRange: this.instrumentRange,
        startedRange: this.startedRange,
        finishedRange: this.finishedRange,
      }
    },
    restoreListFilterExtras(state) {
      if (Array.isArray(state.instrumentRange)) this.instrumentRange = state.instrumentRange
      if (Array.isArray(state.startedRange)) this.startedRange = state.startedRange
      if (Array.isArray(state.finishedRange)) this.finishedRange = state.finishedRange
    },
    buildQuery() {
      const [instrumentStart, instrumentEnd] = this.instrumentRange || []
      const [startedStart, startedEnd] = this.startedRange || []
      const [finishedStart, finishedEnd] = this.finishedRange || []
      const payload = {
        ...this.listQuery,
        instrument_on_start: instrumentStart || '',
        instrument_on_end: instrumentEnd || '',
        started_at_start: startedStart || '',
        started_at_end: startedEnd || '',
        finished_at_start: finishedStart || '',
        finished_at_end: finishedEnd || '',
      }
      const fieldFilters = this.headerFilterPayload()
      if (fieldFilters.length) payload.field_filters = fieldFilters
      return payload
    },
    fieldOptions(field, row) {
      return (row && libraryFieldOptions(field, row)) ?? this.optionLists[field.key] ?? field.options ?? []
    },
    async loadOptionLists() {
      this.scopesReady = false
      try {
        const data = await fetchLibraryOrderOptions()
        const edit = data?.build_type_edit_scope
        const manage = data?.build_type_manage_scope
        if (edit !== null && !Array.isArray(edit)) throw new Error('缺少编辑范围')
        this.buildTypeScope = data?.build_type_scope ?? null
        this.buildTypeEditScope = edit
        this.buildTypeManageScope = manage === null || Array.isArray(manage) ? manage : []
        if (data && Object.prototype.hasOwnProperty.call(data, 'phage_ngs_sample_only')) {
          this.phageNgsSampleOnly = Boolean(data.phage_ngs_sample_only)
        }
        this.scopesReady = true
        this.optionLists.build_type = buildTypeOptions(this.buildTypeScope)
        const people = uniqueNames(data?.people || [])
        PEOPLE_FIELDS.forEach((key) => { this.optionLists[key] = people })
        applyOptionLists(this.optionLists, data, OPTION_SOURCES)
      } catch (error) {
        notifyApiError(error, { messages: { default: '文库选项加载失败，请刷新重试' } })
      }
    },
    sheetColumnStore() {
      return sheetColumnOrderForBuild(this.activeType, { sampleOnly: this.phageNgsSampleOnly })
    },
    availableSheetColumns() {
      return sheetColumnsForBuild(this.activeType, { sampleOnly: this.phageNgsSampleOnly })
    },
    onDrawerRowSynced(row) {
      this.plateDraft = plateNumbersText(row?.plate_nos)
    },
    sampleCellBlock(row, field) {
      if (!this.phageNgsSampleOnly || row?.build_type !== BUILD_PHAGE_NGS) return ''
      const keys = this.drawerValueKeys(field).filter((key) => PHAGE_SAMPLE_REQUIRED[key])
      if (keys.length !== 1) return ''
      if (String(row[keys[0]] ?? '').trim()) return ''
      return `请填写${PHAGE_SAMPLE_REQUIRED[keys[0]]}`
    },
    restoreSampleCell(row, field) {
      const baseline = this.rowBaselines?.get(row.id)
      this.drawerValueKeys(field).forEach((key) => {
        if (!baseline || !(key in baseline)) return
        const previous = baseline[key]
        row[key] = previous
        const listRow = this.list.find((item) => item.id === row.id)
        if (listRow && listRow !== row) listRow[key] = previous
        if (this.editingRow?.id === row.id && this.editingRow !== row) this.editingRow[key] = previous
      })
    },
    async saveRowField(row, field, { force = false } = {}) {
      if (!row?.id) return
      if (field === 'remark' ? !this.canManageRow(row) : !this.canEditRow(row)) return
      if (!this.normalizeDrawerValue(row, field)) return
      const blocked = this.sampleCellBlock(row, field)
      if (blocked) {
        this.restoreSampleCell(row, field)
        ElMessage.warning(blocked)
        return
      }
      const valueKeys = this.drawerValueKeys(field)
      if (!force && this.rowFieldsUnchanged(row, valueKeys)) return
      const qcFields = field === 'qc_result'
        ? stampQcFields(row, getSerumUserName(useUserStore().userInfo))
        : []
      const fields = [...valueKeys, ...qcFields]
      return this.submitRowFields(row, fields, {
        messages: { default: CATALOG_NAME_FIELDS[field] ? '保存引物或Index失败' : '保存失败' },
        // 建库类型会联动清空不适用字段，因此需整行回填。
        applyFields: field === 'build_type' ? null : fields,
      })
    },
    savedFieldKeys(fields) {
      return new Set([...fields.flatMap(linkedFields), ...DERIVED_FIELDS])
    },
    onPlateDraftInput(value) {
      if (!this.editingRow) return
      this.plateDraft = value
      this.editingRow.plate_nos = plateNumbersFromText(value)
    },
    openSourceDiscovery(discoveryId) {
      const id = String(discoveryId || '').trim()
      if (!id) return
      rememberDiscoveryFocus(id)
      this.$router.push({ name: 'DiscoveryWorkbench' })
    },
    async openRecordDetail(row) {
      if (!await this.flushAllEdits()) return
      const current = this.list.find(item => item.id === row.id)
      if (current) this.openDrawer(current)
    },
    openResult(row) {
      if (!this.canViewDetail) {
        ElMessage.warning('您没有权限查看文库详情')
        return
      }
      this.$router.push({ path: '/molecular-cell/library-construction/result', query: { id: row.id } })
    },
    deleteBlockReason(row) {
      if (!this.canManageRow(row)) return '您没有权限删除工单'
      return ''
    },
    async handleDownstreamHandoff(row) {
      if (row.build_type === BUILD_PHAGE_DISPLAY) {
        return this.handoffToPhage(row)
      }
      if (row.build_type !== BUILD_PLATE) {
        return this.handoffToNgs(row)
      }
      if (!this.canManageRow(row)) {
        ElMessage.warning('您没有权限交接文库工单')
        return
      }
      try {
        await ElMessageBox.confirm(
          `把 ${row.library_code || row.library_order_id} 交接到转染与表达？会新建一条 PCR 转染工单，带上项目、靶点、PM、小鼠品系和板号；交接后这条文库工单不能删除。`,
          '交接确认',
          { type: 'warning', confirmButtonText: '交接' },
        )
      } catch {
        return
      }
      if (!await this.flushEditorForAction(row)) return
      let created
      try {
        created = await handoffLibraryToTransfection(row.id)
      } catch (error) {
        notifyApiError(error, { messages: { default: '交接失败' } })
        return
      }
      const code = created.transfection_order_id
      if (!this.canViewTransfection) {
        ElMessage.success(`已交接为转染工单 ${code}`)
        return
      }
      try {
        await ElMessageBox.confirm(`已交接为转染工单 ${code}，现在去转染与表达查看？`, '交接成功', {
          type: 'success',
          confirmButtonText: '去查看',
          cancelButtonText: '留在本页',
        })
      } catch {
        return
      }
      this.$router.push({ name: 'TransfectionList', query: { order: code } })
    },
    async openCapacity(row) {
      if (!this.canEditRow(row)) {
        ElMessage.warning('您没有权限修改库容')
        return
      }
      if (!await this.flushEditorForAction(row)) return
      const fresh = this.list.find((item) => item.id === row.id) || row
      this.capacityRow = fresh
      this.capacityHasInitial = hasInitialLibrarySize(fresh.initial_library_size)
      this.capacityForm = { plate: '', current: '', previous: '', rate: '' }
      this.capacityVisible = true
    },
    async confirmCapacity() {
      const row = this.capacityRow
      if (!this.capacityVisible || !this.canEditRow(row)) return
      if (!this.capacityHasInitial) {
        const result = initialLibrarySize(
          this.capacityForm.plate,
          this.capacityForm.current,
          this.capacityForm.previous,
        )
        if (result.error) {
          ElMessage.warning(result.error)
          return
        }
        this.capacityVisible = false
        await this.persistRowValue(row, 'initial_library_size', result.text)
        return
      }
      const result = effectiveLibrarySize(row.initial_library_size, this.capacityForm.rate)
      if (result.error) {
        ElMessage.warning(result.error)
        return
      }
      this.capacityVisible = false
      await this.persistRowValue(row, 'effective_library_size', result.text)
    },
    async handoffToPhage(row) {
      if (!this.canManageRow(row)) {
        ElMessage.warning('您没有权限交接文库工单')
        return
      }
      if (!await this.flushEditorForAction(row)) return
      const fresh = this.list.find(item => item.id === row.id) || row
      if (fresh.build_type !== BUILD_PHAGE_DISPLAY) {
        ElMessage.warning('建库类型已变化，请重新交接')
        return
      }
      try {
        await ElMessageBox.confirm(
          `把 ${fresh.library_code || fresh.library_order_id} 交接到抗体发现 · 噬菌体？按项目编号「${fresh.source_project_code || '—'}」和靶点「${fresh.target_name || '—'}」匹配，只更新文库构建数据。`,
          '交接确认',
          { type: 'warning', confirmButtonText: '交接', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      try {
        const { created } = await handoffLibraryToPhage(fresh.id)
        ElMessage.success(`已${created ? '新增' : '更新'}噬菌体文库构建数据`)
      } catch (error) {
        notifyApiError(error, { messages: { default: '交接失败' } })
      }
    },
    async handoffToNgs(row) {
      if (!this.canManageRow(row)) {
        ElMessage.warning('您没有权限交接文库工单')
        return
      }
      if (!await this.flushEditorForAction(row)) return
      const fresh = this.list.find((item) => item.id === row.id) || row
      if (fresh.build_type === BUILD_PHAGE_DISPLAY) {
        ElMessage.warning('建库类型已变化，请重新交接')
        return
      }
      const notice = '会新建一条测序单，带上建库编号、项目、靶点、PM 和小鼠品系'
      if (!String(fresh.fridge_location || '').trim()) {
        ElMessage.warning('还没有库位置，不能交到 NGS')
        return
      }
      const label = fresh.library_code || fresh.library_order_id
      try {
        await ElMessageBox.confirm(
          `把 ${label} 交接到 NGS测序？${notice}。同一文库可以多次交接。`,
          '交接确认',
          { type: 'warning', confirmButtonText: '交接', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
      if (!await this.flushEditorForAction(row)) return
      let created
      try {
        created = await handoffLibraryToNgs(row.id)
      } catch (error) {
        notifyApiError(error, { messages: { default: '交接失败' } })
        return
      }
      await this.getList()
      const code = created.ngs_run_id
      const message = `已交接为测序单 ${code}`
      if (!this.canViewNgs) {
        ElMessage.success(message)
        return
      }
      try {
        await ElMessageBox.confirm(`${message}，现在去 NGS测序查看？`, '交接成功', {
          type: 'success',
          confirmButtonText: '去查看',
          cancelButtonText: '留在本页',
        })
      } catch {
        return
      }
      this.$router.push({ name: 'DiscoveryNgs', query: { run: code } })
    },
    canOpenCheckoutReview() {
      return canViewManaged(useUserStore().userInfo, ...CHECKOUT_READ) && this.$router.hasRoute('CellCheckoutReview')
    },
    canOpenInboundRecords() {
      return canViewManaged(useUserStore().userInfo, ...INBOUND_READ) && this.$router.hasRoute('LibraryInbound')
    },
    openCheckoutReview() {
      if (!this.canOpenCheckoutReview()) return
      this.$router.push({ name: 'CellCheckoutReview' })
    },
    openInboundRecords() {
      if (!this.canOpenInboundRecords()) return
      this.$router.push({ name: 'LibraryInbound' })
    },
    onSelectionChange(rows) {
      this.selectedRows = rows || []
      this.rememberCheckedOrder(rows)
    },
    onSheetCheckbox(payload) {
      this.rememberCheckedOrder(payload?.records || [])
    },
    rememberCheckedOrder(rows) {
      const nextIds = []
      const seen = new Set()
      for (const row of rows || []) {
        const id = row?.id
        if (id == null || seen.has(id)) continue
        seen.add(id)
        nextIds.push(id)
      }
      const nextSet = new Set(nextIds)
      const kept = this.checkedOrder.filter((id) => nextSet.has(id))
      const keptSet = new Set(kept)
      for (const id of nextIds) {
        if (!keptSet.has(id)) kept.push(id)
      }
      this.checkedOrder = kept
    },
    orderedSelectedRows() {
      const rows = this.selectedOrderRows()
      const byId = new Map(rows.map((row) => [row.id, row]))
      const ordered = []
      const seen = new Set()
      for (const id of this.checkedOrder) {
        const row = byId.get(id)
        if (!row || seen.has(row.id)) continue
        ordered.push(row)
        seen.add(row.id)
      }
      for (const row of rows) {
        if (!seen.has(row.id)) ordered.push(row)
      }
      return ordered
    },
    openPrimerPlate() {
      if (!this.canEdit) {
        ElMessage.warning('您没有权限编辑文库工单')
        return
      }
      const rows = this.orderedSelectedRows()
      if (!rows.length) {
        ElMessage.info('先勾选库')
        return
      }
      const types = [...new Set(rows.map((row) => row.build_type))]
      if (types.length !== 1 || !PRIMER_PLATE_SLOTS[types[0]]) {
        ElMessage.warning('按孔选引物只用于同一种：混管 H/K/L、混管 Barcode、外周血 BCR、噬菌体 NGS')
        return
      }
      if (rows.some((row) => !this.canEditRow(row))) {
        ElMessage.warning('您没有权限编辑这个建库类型')
        return
      }
      if (this.phageNgsSampleOnly && types[0] === BUILD_PHAGE_NGS) {
        ElMessage.warning('样品权限不能改噬菌体 NGS 的引物')
        return
      }
      this.primerPlateType = types[0]
      this.primerPlateRows = rows.map((row) => ({
        id: row.id,
        build_type: row.build_type,
        library_code: row.library_code || row.library_order_id,
      }))
      this.primerPlateVisible = true
    },
    onPrimerPlateApplied(saved) {
      if (!saved?.id || !saved.field) return
      const targets = [this.list, this.selectedRows]
      for (const rows of targets) {
        const row = (rows || []).find((item) => item.id === saved.id)
        if (!row) continue
        row[saved.field] = saved.primer_name
        const link = CATALOG_NAME_FIELDS[saved.field]
        if (link) row[link.idKey] = saved.catalog_id
      }
    },
    selectedOrderRows() {
      if (this.isExcelMode) {
        return this.sheetEl('table')?.getCheckboxRecords?.() || []
      }
      return this.selectedRows
    },
    clearOrderSelection() {
      this.selectedRows = []
      this.checkedOrder = []
      this.$refs.workbenchTable?.clearSelection?.()
      this.sheetEl('table')?.clearCheckboxRow?.()
    },
    skippedText(title, done, skipped) {
      const lines = [`${title} ${done} 条。`]
      skipped.forEach((item) => lines.push(item.reason))
      return lines.join('\n')
    },
    inboundSelected() {
      return this.runOrderBatch('inbound')
    },
    handoffSelectedNgs() {
      return this.runOrderBatch('ngs')
    },
    async runOrderBatch(action) {
      if (this.batchAction || this.loading || !this.scopesReady) return
      const inbound = action === 'inbound'
      const title = inbound ? '一键入库' : '一键交NGS'
      const ids = [...new Set(this.selectedOrderRows().map((row) => row.id))]
      if (!ids.length) {
        ElMessage.info('请先勾选要处理的工单')
        return
      }
      const checkedRows = () => {
        const currentIds = new Set(this.selectedOrderRows().map((row) => row.id))
        const page = new Map(this.list.map((row) => [row.id, row]))
        const rows = ids.map((id) => page.get(id))
        if (this.loading || ids.length !== currentIds.size || ids.some((id) => !id || !currentIds.has(id) || !page.has(id))) {
          ElMessage.warning('勾选范围已变化，请重新核对')
          return null
        }
        if (rows.some((row) => inbound ? !this.canEditRow(row) : !this.canNgs || !this.canManageRow(row))) {
          ElMessage.warning('勾选中包含无权操作的工单，请重新选择')
          return null
        }
        return rows
      }
      this.batchAction = action
      try {
        if (!checkedRows() || !await this.flushAllEdits()) return
        const rows = checkedRows()
        if (!rows) return
        const labels = rows.map((row) => [row.library_order_id || `ID ${row.id}`, row.library_code].filter(Boolean).join(' · '))
        await ElMessageBox.confirm(h('div', [
          h('p', `仅提交当前勾选的 ${ids.length} 条工单，确认${inbound ? '入库' : '交到 NGS'}？`),
          h('div', { style: { maxHeight: '40vh', overflow: 'auto', overflowWrap: 'anywhere' } },
            labels.map((label) => h('div', label))),
        ]), title, { type: 'warning', confirmButtonText: inbound ? '确认入库' : '确认交接', closeOnClickModal: false })
        if (!checkedRows()) return
        const result = inbound ? await inboundLibraryOrders(ids) : await handoffLibraryOrdersToNgs(ids)
        this.clearOrderSelection()
        await this.getList()
        const skipped = result?.skipped || []
        const done = (inbound ? result?.inbound : result?.handed)?.length || 0
        const message = this.skippedText(inbound ? '已入库' : '已交接', done, skipped)
        if (skipped.length) await ElMessageBox.alert(message, title, { confirmButtonText: '知道了' })
        else ElMessage.success(message)
      } catch (error) {
        if (error === 'cancel' || error === 'close') return
        notifyApiError(error, { messages: { default: inbound ? '入库失败' : '交接失败' } })
      } finally {
        this.batchAction = ''
      }
    },
    onCheckoutSubmitted() {
      if (canViewManaged(useUserStore().userInfo, ...CELL_CHECKOUT_READ)) {
        this.openCheckoutReview()
      }
    },
    openRowCheckout(row) {
      this.checkoutSelection = { order_ids: [row.id] }
      this.checkoutHeadline = [row.library_code || row.library_order_id, row.source_project_code, row.target_name]
        .filter(Boolean)
        .join(' · ')
      this.checkoutVisible = true
    },
    openBatchCheckout() {
      if (!this.canEdit) {
        ElMessage.warning('您没有权限申请冻存细胞出库')
        return
      }
      const code = String(this.listQuery.library_code || '').trim()
      if (!code) {
        ElMessage.info('先在「建库编号」里筛选，再一键出库')
        return
      }
      const filters = this.buildQuery()
      delete filters.page
      delete filters.limit
      this.checkoutSelection = { filters }
      this.checkoutHeadline = `建库编号：${code}`
      this.checkoutVisible = true
    },
    deleteConfirmText(row) {
      return `确认删除 ${row.library_code || row.library_order_id || '这条工单'}？工单及其独占质检文件将一并删除，且无法恢复。`
    },
    handleCreate() {
      if (!this.canEdit) {
        ElMessage.warning('您没有权限新建文库工单')
        return
      }
      const matched = this.createPicks.filter((item) => {
        if (item.buildType !== this.activeType) return false
        return !item.sampleType || item.sampleType === this.listQuery.sample_type
      })
      this.createPick = (matched[0] || this.createPicks[0])?.id || ''
      this.createVisible = true
    },
    async confirmCreate() {
      if (this.creating) return
      const pick = this.createPicks.find((item) => item.id === this.createPick)
      if (!pick) {
        ElMessage.warning('请选择类型')
        return
      }
      this.creating = true
      try {
        const saved = await saveLibraryOrder({
          build_type: pick.buildType,
          sample_source: pick.source,
          ...(pick.sampleType ? { sample_type: pick.sampleType } : {}),
        })
        this.createVisible = false
        if (this.isExcelMode) {
          this.listQuery.page = 1
          await this.getList({ flushEditor: false })
          return
        }
        await this.getList({ flushEditor: false })
        this.openDrawer(saved)
      } catch (error) {
        notifyApiError(error, { messages: { default: '新建失败' } })
      } finally {
        this.creating = false
      }
    },
    async consumeCreatedQuery() {
      if (this.$route.name !== 'LibraryConstructionList' || this.consumingCreated) return
      const raw = this.$route.query.created
      const id = Number(Array.isArray(raw) ? raw[0] : raw)
      if (!Number.isSafeInteger(id) || id <= 0) return
      this.consumingCreated = true
      try {
        const cachedRaw = sessionStorage.getItem(LIBRARY_CREATED_KEY)
        sessionStorage.removeItem(LIBRARY_CREATED_KEY)
        const nextQuery = { ...this.$route.query }
        delete nextQuery.created
        await this.$router.replace({ path: this.$route.path, query: nextQuery })
        await this.getList({ flushEditor: false })
        const row = this.list.find((item) => item.id === id)
        if (row) {
          this.openDrawer(row)
          return
        }
        if (cachedRaw) {
          try {
            const cached = JSON.parse(cachedRaw)
            if (cached?.id === id) this.openDrawer(cached)
          } catch {
            /* 缓存无效时仅使用列表数据。 */
          }
        }
      } finally {
        this.consumingCreated = false
      }
    },
    isSheetCustomColumn(column) {
      return column.edit === 'catalog'
    },
    sheetCellValue(row, key) {
      return key === 'plate_nos' ? plateNumbersText(row.plate_nos) : row[key]
    },
    sheetFormatter(column) {
      return column.key === 'plate_nos' ? this.formatSheetCellValue : this.sheetTypeFormatter(column)
    },
    querySheetCatalogOptions({ searchValue }) {
      return this.filterCatalog(searchValue)
    },
    normalizeSheetSequence(key, text) {
      const raw = String(text ?? '').replace(/\s+/g, '').toUpperCase()
      if (!raw) return { ok: true, value: null }
      if (raw.length > this.sheetStringMax[key]) return { ok: false, reason: 'length' }
      return /^[ACGTRYSWKMBDHVN]+$/.test(raw) ? { ok: true, value: raw } : { ok: false, reason: 'sequence' }
    },
    coerceSheetValue(key, text, row) {
      if (key === 'plate_nos') {
        return { ok: true, value: plateNumbersFromText(Array.isArray(text) ? text.join('\n') : text) }
      }
      if (key === 'i7_sequence' || key === 'i5_sequence') return this.normalizeSheetSequence(key, text)
      if (key === 'library_code') return this.coerceSheetField(key, String(text ?? '').toUpperCase(), row)
      const result = this.coerceSheetField(key, text, row)
      if (result.reason === 'option' && this.coerceSheetField(key, text).ok) {
        if (
          key === 'sample_type'
          && row?.build_type
          && row.build_type !== BUILD_PLASMA_NGS
          && row.build_type !== BUILD_PHAGE_NGS
        ) {
          return { ok: false, reason: 'phagePlasmid' }
        }
        if (ROW_OPTION_REASONS[key]) return { ok: false, reason: ROW_OPTION_REASONS[key] }
      }
      return result
    },
    sheetPasteIdentityKey() {
      return 'library_order_id'
    },
    sheetPasteLockedReason(row, key) {
      if (!isSheetFieldApplicable(row?.build_type, key)) return 'inapplicable'
      if (!isIndexFieldRecorded(row?.build_type, row?.index_mode, key)) return 'index'
      return 'locked'
    },
    expandSheetPasteFields(row, fields) {
      if (fields.has('qc_result')) {
        stampQcFields(row, getSerumUserName(useUserStore().userInfo)).forEach((key) => fields.add(key))
      }
    },
    applySheetPasteSaved(saved, fields = []) {
      this.applySavedFields(saved, fields.includes('build_type') ? undefined : fields)
    },
    sheetValidationExtraMessage(_key, reason, label) {
      if (reason === 'sequence') return `${label}只能包含 IUPAC 碱基字符`
      if (reason === 'index') return `当前 Barcode 方式不填写「${label}」`
      if (reason === 'plasma') return '浆细胞 NGS 的样品类型只能是 Nano 或 Lite'
      if (reason === 'phagePlasmid') return '噬菌体质粒只用于噬菌体 NGS'
      if (reason === 'source') return '样品来源与当前建库类型不匹配'
      if (reason === 'inapplicable') return `当前建库类型没有「${label}」`
      return ''
    },
  },
}
</script>

<style scoped src="#/components/workbench/workbenchPanel.css"></style>
<style src="#/components/workbench/workbenchDrawer.css"></style>
<style scoped>
.capacity-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.capacity-label {
  color: var(--el-text-color-regular);
}
.capacity-form .capacity-label:not(:first-child) {
  margin-top: 4px;
}
.remark-text {
  white-space: pre-wrap;
  word-break: break-word;
}

.table-card :deep(tr.is-date-break > td) {
  border-top: 1px solid var(--el-text-color-placeholder);
}
.library-code-fill-handle {
  position: absolute;
  right: -5px;
  bottom: -5px;
  z-index: 1;
  width: 8px;
  height: 8px;
  padding: 0;
  pointer-events: auto;
  cursor: crosshair;
  background: var(--el-color-primary);
  border: 1px solid var(--el-bg-color);
}

.library-order-page {
  position: relative;
  min-height: 100%;
  padding: var(--list-page-padding);
  background: var(--list-page-bg);
}

.workbench-panel {
  container-type: inline-size;
}

.stats-strip {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

@container (max-width: 760px) {
  .stats-strip {
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr));
  }
}

.filter-item {
  flex: 1 1 100px;
  min-width: 100px;
}

.filter-keyword {
  flex: 2 1 150px;
  min-width: 100px;
}

.catalog-sequence {
  float: right;
  margin-left: 16px;
  color: var(--el-text-color-secondary);
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
}

.filter-strip :deep(.filter-range) {
  flex: 1 1 200px;
  width: auto;
  min-width: 100px;
}

.filter-actions {
  flex: 0 0 auto;
  flex-wrap: wrap;
  max-width: 100%;
  margin-left: auto;
}

.table-card :deep(.status-column-cell .cell),
.table-card :deep(.action-column-cell .cell),
.table-card :deep(.date-column-cell .cell) {
  display: flex;
  align-items: center;
  justify-content: center;
}

.table-card :deep(.date-column-cell .cell) {
  padding: 4px 10px;
  overflow: hidden;
}

.table-card :deep(td.wb-pre-line .cell),
.table-card :deep(td.wb-pre-line .wb-cell-clip) {
  white-space: pre-line;
  overflow: visible;
  text-overflow: clip;
}

.inline-select,
.inline-date {
  width: 100%;
  max-width: 100%;
}

.inline-date {
  --el-date-editor-width: 100%;
}

.inline-select :deep(.el-select__wrapper) {
  min-height: 28px;
  padding: 0 8px;
}

.drawer-header-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 10px;
  align-items: center;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 20px;
}

.drawer-header-facts span {
  white-space: nowrap;
}

.drawer-header-facts .is-type {
  padding: 0 7px;
  color: #4e5969;
  font-weight: 500;
  line-height: 20px;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-light);
  border-radius: 5px;
}

.source-link.is-link {
  cursor: pointer;
}

/* 只读用户的抽屉整组禁用，禁用的输入框吃掉点击，点击要落到外层 div 上 */
.source-link.is-link :deep(.el-input) {
  pointer-events: none;
}

.source-link-action {
  color: var(--el-color-primary);
  font-size: 12px;
  font-weight: 600;
}

.primer-matrix {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) minmax(0, 1fr) 72px;
  gap: 8px;
  align-items: center;
  width: 100%;
}

.primer-matrix-heading {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 20px;
  text-align: center;
}

.primer-chain {
  color: var(--el-text-color-regular);
  font-size: 13px;
  text-align: center;
}

.create-rows {
  border-top: 1px solid var(--el-border-color-lighter);
}

.create-row {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  min-height: 52px;
  padding: 8px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.create-name {
  font-size: 14px;
  font-weight: 600;
}

.create-name.tone-primary { color: var(--el-color-primary); }
.create-name.tone-success { color: var(--el-color-success); }
.create-name.tone-warning { color: var(--el-color-warning); }
.create-name.tone-purple { color: #7c5cf0; }

.create-picks {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.create-chip {
  height: 30px;
  padding: 0 12px;
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
  background: var(--el-fill-color-blank);
  color: var(--el-text-color-regular);
  font-size: 13px;
  cursor: pointer;
}

.create-chip.on.tone-primary {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
}

.create-chip.on.tone-success {
  border-color: var(--el-color-success);
  background: var(--el-color-success-light-9);
  color: var(--el-color-success);
}

.create-chip.on.tone-warning {
  border-color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
  color: var(--el-color-warning);
}

.create-chip.on.tone-purple {
  border-color: #7c5cf0;
  background: color-mix(in srgb, var(--el-bg-color) 90%, #7c5cf0);
  color: #7c5cf0;
}

html.dark .drawer-header-facts .is-type {
  color: var(--el-text-color-regular);
}

</style>
