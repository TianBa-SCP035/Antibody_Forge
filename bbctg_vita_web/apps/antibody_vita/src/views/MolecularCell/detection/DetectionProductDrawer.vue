<template>
  <component :is="embedded ? 'ProductSection' : 'ElDrawer'" v-bind="shellBind">
    <template #header="{ close, titleId }">
      <div class="drawer-header">
        <div class="drawer-heading">
          <h2 :id="titleId" class="drawer-title">{{ drawerTitle }}</h2>
          <p v-if="drawerMeta" class="drawer-header-meta">{{ drawerMeta }}</p>
        </div>
        <button type="button" class="drawer-close" aria-label="关闭" @click="close">×</button>
      </div>
    </template>
    <div v-if="embedded || canEdit" class="product-toolbar" :class="{ 'product-drawer-toolbar': !embedded }">
      <h3 v-if="embedded" class="product-title">{{ title }}</h3>
      <span v-if="canEdit" class="product-edit-actions">
        <ElButton v-if="!editing" size="small" type="primary" :disabled="loading || loadFailed" @click="beginEdit">编辑</ElButton>
        <template v-else>
          <ElButton size="small" :disabled="saving || Boolean(uploading) || orderFileUploading" @click="cancelEdit">取消</ElButton>
          <ElButton size="small" type="primary" :disabled="loading || loadFailed || saving || Boolean(uploading) || orderFileUploading" :loading="saving" @click="save">保存</ElButton>
        </template>
      </span>
    </div>
    <div v-if="!embedded && (targetDisplay || projectDisplay)" class="product-facts">
      <div v-if="targetDisplay" class="product-fact">
        <span class="product-fact-label">靶点</span>
        <span class="drawer-readonly">{{ targetDisplay }}</span>
      </div>
      <div v-if="projectDisplay" class="product-fact">
        <span class="product-fact-label">项目编号</span>
        <span class="drawer-readonly">{{ projectDisplay }}</span>
      </div>
    </div>
    <p v-if="!embedded" class="product-hint">手填在这张检测单上。不从效价带数据，也不写回效价。二维码编号手填，不生成码。</p>
    <p v-if="editing" class="product-hint">文件上传和删除即时生效，取消仅放弃未保存的修改。</p>
    <div v-if="loadFailed" class="product-load-error">
      <p>产物详情没有加载出来。</p>
      <ElButton size="small" @click="load">重试</ElButton>
    </div>
    <div v-else v-loading="loading" class="product-body">
      <div :class="{ 'product-top': embedded }">
        <section v-if="embedded" class="product-card">
          <h3 class="product-card-title">文件上传与预览</h3>
          <p class="product-card-sub">上传检测文件后自动解析吸光度结果</p>
          <div class="product-file-row">
            <ElUpload
              v-if="editing"
              v-loading="orderFileUploading"
              class="product-titer-upload"
              action=""
              drag
              multiple
              :show-file-list="false"
              :disabled="!row?.id || saving || orderFileUploading"
              :http-request="uploadOrderFile"
            >
              <div class="dragger-wrapper">
                <ElIcon class="upload-icon"><UploadFilled /></ElIcon>
                <div class="el-upload__text">拖拽或<em>点击</em>上传</div>
                <div class="el-upload__tip">效价数据&实验相关文件</div>
              </div>
            </ElUpload>
            <div class="product-file-list">
              <div v-for="file in previewFiles" :key="file.id" class="product-file-line">
                <button
                  type="button"
                  class="product-file-card"
                  @click="downloadOrderFile(file)"
                >
                  <span class="file-name-text" :title="file.original_name">{{ file.original_name }}</span>
                  <span class="file-meta-text">{{ fileDate(file) }}</span>
                </button>
                <span v-if="fileParsed(file)" class="parsed-tag">已解析</span>
                <ElButton v-if="canOnlinePreview(file)" link type="primary" size="small" @click="onlineOrderFile = file">预览</ElButton>
                <ElButton v-if="editing && file.product_upload" link type="danger" :disabled="saving || orderFileUploading" @click="removeOrderFile(file)">删除</ElButton>
              </div>
              <p v-if="!previewFiles.length" class="product-file-empty">暂无文件数据</p>
            </div>
          </div>
        </section>
        <section :class="{ 'product-card': embedded }">
          <template v-if="embedded">
            <h3 class="product-card-title detect-info-title">检测信息</h3>
          </template>
          <div class="product-pair">
        <section v-if="!embedded">
          <div class="section-head">
            <h3>产物检测靶标</h3>
            <ElButton v-if="editing" link type="primary" :disabled="loading || saving" @click="addTarget">加一行</ElButton>
          </div>
          <ElTable :data="targets" border size="small" empty-text="还没有靶标">
            <ElTableColumn label="名称" min-width="120">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.name" size="small" maxlength="128" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.name || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn label="类型" min-width="88">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.target_type" size="small" maxlength="64" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.target_type || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn label="种属" min-width="80">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.species" size="small" maxlength="64" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.species || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn label="批次" min-width="80">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.batch_no" size="small" maxlength="64" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.batch_no || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn v-if="!embedded" label="代次" min-width="72">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.passage" size="small" maxlength="64" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.passage || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn v-if="!embedded" label="细胞量" min-width="80">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.cell_amount" size="small" maxlength="64" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.cell_amount || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn v-if="!embedded" label="货号" min-width="80">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.catalog_no" size="small" maxlength="64" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.catalog_no || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn v-if="!embedded" label="来源" min-width="88">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.source" size="small" maxlength="128" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.source || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn v-if="editing" width="64" align="center">
              <template #default="{ $index }">
                <ElButton link type="danger" :disabled="saving" @click="targets.splice($index, 1)">删除</ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </section>
        <section>
          <div v-if="!embedded || editing" class="section-head">
            <h3 v-if="!embedded">阳性对照</h3>
            <ElButton v-if="editing" class="section-add" link type="primary" :disabled="loading || saving" @click="addControl">加一行</ElButton>
          </div>
          <ElTable :data="controls" border size="small" empty-text="还没有阳性对照">
            <ElTableColumn label="名称" min-width="120">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.name" size="small" maxlength="128" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.name || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn :label="embedded ? '货号/批次' : '货号批次'" min-width="110">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.catalog_batch" size="small" maxlength="128" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.catalog_batch || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn label="来源" min-width="88">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.source" size="small" maxlength="128" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.source || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn label="浓度" min-width="88">
              <template #default="{ row: item }">
                <ElInput v-if="editing" v-model="item.concentration" size="small" maxlength="64" :disabled="saving" />
                <span v-else class="drawer-readonly">{{ item.concentration || '—' }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn v-if="editing" width="64" align="center">
              <template #default="{ $index }">
                <ElButton link type="danger" :disabled="saving" @click="controls.splice($index, 1)">删除</ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </section>
      </div>
          <div v-if="embedded" class="detect-target-row">
            <span class="detect-target-label">检测靶标</span>
            <ElInput
              v-if="editing"
              :model-value="detectTargetText"
              size="small"
              maxlength="500"
              :disabled="saving || loading || loadFailed || !canFillDetectTarget"
              @update:model-value="setDetectTarget"
              @blur="commitDetectTarget"
            />
            <span v-else class="drawer-readonly detect-target-text">{{ detectTargetText }}</span>
          </div>
        </section>
      </div>

      <div v-if="embedded" class="section-head assay-head">
        <div class="assay-head-main">
          <div class="assay-title-row">
            <div class="assay-title-switch">产物结果</div>
            <div v-if="embeddedResultTabs.length" class="result-plate-tabs" role="tablist">
              <button
                v-for="tab in embeddedResultTabs"
                :key="tab.key"
                type="button"
                role="tab"
                :aria-selected="tab.key === activeResultKey"
                :class="{ active: tab.key === activeResultKey }"
                @click="selectResultTab(tab)"
              >{{ tab.label }}</button>
            </div>
            <div v-else-if="showEmbeddedElisa && showEmbeddedFacs" class="result-kind-switch">
              <button type="button" :class="{ active: assayView === 'elisa' }" @click="setAssayView('elisa')">ELISA</button>
              <button type="button" :class="{ active: assayView === 'facs' }" @click="setAssayView('facs')">FACS</button>
            </div>
          </div>
          <p v-if="(showEmbeddedElisa && assayView === 'elisa') || (showEmbeddedFacs && assayView === 'facs')" class="product-card-sub">对照板固定显示，检测板可切换查看。</p>
        </div>
      </div>

      <section v-if="embedded && showEmbeddedElisa && assayView === 'elisa'" class="assay-block">
        <div class="plate-pair">
          <section class="product-card plate-card">
            <div class="section-head">
              <h3>对照板 <span class="fixed-tag">固定</span></h3>
              <span class="well-badge">96 孔</span>
            </div>
            <div class="plate-meta">
              <template v-if="controlPlate && hasMatrix(controlPlate)">
                <p class="file-name">{{ controlPlate.original_name }}</p>
                <div v-if="sheetOptions(controlPlate).length > 1" class="sheet-switch">
                  <button
                    v-for="sheet in sheetOptions(controlPlate)"
                    :key="sheet.index"
                    type="button"
                    :class="{ active: currentSheet(controlPlate).index === sheet.index }"
                    @click="selectSheet(controlPlate, sheet.index)"
                  >{{ sheet.label }}</button>
                </div>
              </template>
              <template v-else>
                <p v-if="controlPlate && controlPlate.original_name" class="file-name">{{ controlPlate.original_name }}</p>
                <p class="empty-line">未导入</p>
              </template>
            </div>
            <div v-if="controlPlate && hasMatrix(controlPlate)" class="od-grid is-plain" :class="{ 'is-markable': canEdit }">
              <div class="od-row control-mark-row">
                <span></span>
                <span v-for="(mark, markIndex) in elisaControlPlateMarks" :key="'cf' + markIndex" class="control-mark">{{ mark.text }}</span>
              </div>
              <div class="od-row od-head">
                <span></span>
                <span v-for="column in 12" :key="'c' + column">{{ column }}</span>
              </div>
              <div v-for="(label, rowIndex) in plateRows" :key="'c' + label" class="od-row">
                <span class="od-label">{{ label }}</span>
                <span v-for="column in 12" :key="'c' + label + column" class="od-cell" :class="{ 'is-positive': embeddedPositive(controlPlate, rowIndex, column - 1) }" @mousedown.prevent="onWellMouseDown($event, controlPlate, rowIndex, column - 1)" @mouseenter="onWellMouseEnter(controlPlate, rowIndex, column - 1)">{{ formatOd(cellValue(controlPlate, rowIndex, column - 1)) }}</span>
              </div>
            </div>
            <div v-else class="plate-grid-slot"></div>
          </section>
          <section class="product-card plate-card">
            <div class="section-head">
              <h3>检测板</h3>
              <button v-if="editing" type="button" class="plate-add" :disabled="loading || saving || Boolean(uploading)" @click="addPlate">加板</button>
              <label v-if="activeDetection" class="well-badge well-total">
                <input
                  class="well-total-input"
                  inputmode="numeric"
                  autocomplete="off"
                  aria-label="总孔数"
                  :value="detectionWellText(activeDetection, activeDetectionIndex)"
                  @input="setDetectionWellTotal(activeDetection, activeDetectionIndex, $event.target.value)"
                  @blur="commitDetectionWellTotal(activeDetection, activeDetectionIndex)"
                >
                <span>孔</span>
              </label>
              <span v-else class="well-badge">96 孔</span>
            </div>
            <div class="plate-meta">
              <div v-if="editing && activeDetection && !activeDetection._fromFile" class="plate-fields">
                <ElUpload v-if="editing" :show-file-list="false" accept=".xlsx,.xls,.csv" :disabled="saving || Boolean(uploading)" :http-request="(options) => uploadElisa(activeDetection, options)">
                  <ElButton size="small" :disabled="saving || Boolean(uploading)" :loading="uploading === plateKey(activeDetection, 0)">上传 Excel</ElButton>
                </ElUpload>
                <ElButton v-if="activeDetection.has_file" size="small" @click="downloadElisa(activeDetection)">下载</ElButton>
                <ElButton v-if="editing && activeDetection.has_file" size="small" :disabled="saving || Boolean(uploading)" @click="clearElisa(activeDetection)">去掉 Excel</ElButton>
                <ElButton v-if="editing" size="small" type="danger" plain :disabled="saving || Boolean(uploading)" @click="removePlate(activeDetection)">删除此板</ElButton>
              </div>
              <template v-if="activeDetection && hasMatrix(activeDetection)">
                <p v-if="activeDetection.original_name" class="file-name">{{ activeDetection.original_name }}</p>
                <div v-if="sheetOptions(activeDetection).length > 1" class="sheet-switch">
                  <button
                    v-for="sheet in sheetOptions(activeDetection)"
                    :key="sheet.index"
                    type="button"
                    :class="{ active: currentSheet(activeDetection).index === sheet.index }"
                    @click="selectSheet(activeDetection, sheet.index)"
                  >{{ sheet.label }}</button>
                </div>
              </template>
              <template v-else>
                <p v-if="activeDetection && activeDetection.original_name" class="file-name">{{ activeDetection.original_name }}</p>
                <p class="empty-line">未导入</p>
              </template>
            </div>
            <div v-if="activeDetection && hasMatrix(activeDetection)" class="od-grid is-plain" :class="{ 'is-markable': canEdit }">
              <div class="od-row detection-mark-row" :class="{ 'has-marks': hasMarks(activeDetection) }">
                <span></span>
                <span v-for="(label, markIndex) in wellHeaders(activeDetection)" :key="'dm' + markIndex">{{ label }}</span>
              </div>
              <div class="od-row od-head">
                <span></span>
                <span v-for="column in 12" :key="'d' + column">{{ column }}</span>
              </div>
              <div v-for="(label, rowIndex) in plateRows" :key="'d' + label" class="od-row">
                <span class="od-label">{{ label }}</span>
                <span v-for="column in 12" :key="'d' + label + column" class="od-cell" :class="{ 'is-positive': embeddedPositive(activeDetection, rowIndex, column - 1) }" @mousedown.prevent="onWellMouseDown($event, activeDetection, rowIndex, column - 1)" @mouseenter="onWellMouseEnter(activeDetection, rowIndex, column - 1)">{{ formatOd(cellValue(activeDetection, rowIndex, column - 1)) }}</span>
              </div>
            </div>
            <div v-else class="plate-grid-slot"></div>
          </section>
        </div>
        <div class="summary-block">
          <div class="section-head">
            <div>
              <h3>结论（Excel 汇总表）</h3>
              <p class="product-card-sub">阳性是大于对照板两个 NC 平均的两倍</p>
            </div>
            <ElButton size="small" type="success" @click="exportSummary">导出 Excel</ElButton>
          </div>
          <div class="summary-sheet-wrap">
            <table class="summary-sheet">
              <tbody>
                <tr v-for="line in summarySheet" :key="line[0]">
                  <th scope="row">{{ line[0] }}</th>
                  <td v-for="(cell, cellIndex) in line.slice(1)" :key="cellIndex">{{ cell }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section v-if="!embedded" class="assay-block">
        <div class="section-head">
          <h3>ELISA 结果</h3>
          <ElButton v-if="editing" link type="primary" :disabled="loading || saving || Boolean(uploading)" @click="addPlate">加一板</ElButton>
        </div>
        <p v-if="!displayPlates.length" class="empty-line">还没有板。<template v-if="editing">加一板后可以填编号、免疫阶段、稀释度，并上传 Excel。</template></p>
        <ElTabs v-else v-model="activePlate" type="card">
          <ElTabPane v-for="(plate, index) in displayPlates" :key="plateKey(plate, index)" :name="plateKey(plate, index)" :label="plateLabel(plate, index)">
            <div v-if="plate._fromFile" class="plate-fields">
              <ElButton v-if="plate.has_file" size="small" @click="downloadElisa(plate)">下载</ElButton>
            </div>
            <div v-else class="plate-fields">
              <label>
                二维码编号
                <ElInput v-if="editing" v-model="plate.qr_code" size="small" maxlength="128" :disabled="saving" placeholder="手填" />
                <span v-else class="drawer-readonly">{{ plate.qr_code || '—' }}</span>
              </label>
              <label>
                免疫阶段
                <ElInput v-if="editing" v-model="plate.immune_stage" size="small" maxlength="64" :disabled="saving" placeholder="手填" />
                <span v-else class="drawer-readonly">{{ plate.immune_stage || '—' }}</span>
              </label>
              <ElUpload v-if="editing" :show-file-list="false" accept=".xlsx,.xls,.csv" :disabled="saving || Boolean(uploading)" :http-request="(options) => uploadElisa(plate, options)">
                <ElButton size="small" :disabled="saving || Boolean(uploading)" :loading="uploading === plateKey(plate, index)">上传 Excel</ElButton>
              </ElUpload>
              <ElButton v-if="plate.has_file" size="small" @click="downloadElisa(plate)">下载</ElButton>
              <ElButton v-if="editing && plate.has_file" size="small" :disabled="saving || Boolean(uploading)" @click="clearElisa(plate)">去掉 Excel</ElButton>
              <ElButton v-if="editing" size="small" type="danger" plain :disabled="saving || Boolean(uploading)" @click="removePlate(plate)">删除此板</ElButton>
            </div>
            <p v-if="plate.original_name" class="file-name">{{ plate.original_name }}</p>
            <p v-if="plate._parseError" class="parse-note">{{ plate._parseError }}</p>
            <div v-if="sheetOptions(plate).length > 1" class="sheet-switch">
              <button
                v-for="sheet in sheetOptions(plate)"
                :key="sheet.index"
                type="button"
                :class="{ active: currentSheet(plate).index === sheet.index }"
                @click="selectSheet(plate, sheet.index)"
              >
                {{ sheet.label }}
              </button>
            </div>
            <div class="od-wrap">
              <div class="od-grid" :class="{ 'has-data': hasMatrix(plate) }">
                <div class="od-row od-head">
                  <span></span>
                  <span v-for="column in 12" :key="column">{{ column }}</span>
                </div>
                <div v-if="embedded && hasMarks(plate)" class="od-row od-head">
                  <span></span>
                  <span v-for="(label, index) in wellHeaders(plate)" :key="'mark' + index">{{ label }}</span>
                </div>
                <div v-for="(label, rowIndex) in plateRows" :key="label" class="od-row">
                  <span class="od-label">{{ label }}</span>
                  <span
                    v-for="column in 12"
                    :key="label + column"
                    class="od-cell"
                    :class="{ 'is-positive': isPositive(plate, rowIndex, column - 1) }"
                  >{{ formatOd(cellValue(plate, rowIndex, column - 1)) }}</span>
                </div>
              </div>
              <div v-if="embedded || !plate._fromFile" class="dilution-col">
                <div class="dilution-title">稀释度</div>
                <div v-if="embedded && hasMarks(plate)" class="dilution-title"></div>
                <template v-for="(_label, rowIndex) in plateRows" :key="'d' + rowIndex">
                  <template v-if="!plate._fromFile">
                    <ElInput v-if="editing" v-model="plate.dilutions[rowIndex]" size="small" maxlength="32" :disabled="saving" />
                    <span v-else class="readonly-dilution drawer-readonly" :title="shownDilution(plate, rowIndex)">{{ shownDilution(plate, rowIndex) || '—' }}</span>
                  </template>
                  <span v-else class="readonly-dilution drawer-readonly" :title="shownDilution(plate, rowIndex)">{{ shownDilution(plate, rowIndex) || '—' }}</span>
                </template>
              </div>
            </div>
            <div v-if="embedded && hasMatrix(plate)" class="plate-conclusion">
              <div class="section-head">
                <h3>结论</h3>
                <ElButton size="small" @click="exportConclusion(plate)">导出</ElButton>
              </div>
              <ElTable :data="plateConclusions(plate)" border size="small" empty-text="还没有结论">
                <ElTableColumn prop="column" label="列" width="64" />
                <ElTableColumn prop="mark" label="标记" width="88" />
                <ElTableColumn prop="result" label="结论" min-width="120" />
              </ElTable>
            </div>
            <p v-if="!hasMatrix(plate)" class="empty-line">未导入吸光度。上传 Excel 后在这里预览。</p>
            <p v-else-if="currentSheet(plate).wavelength" class="empty-line">{{ currentSheet(plate).label }} · {{ currentSheet(plate).wavelength }} nm</p>
          </ElTabPane>
        </ElTabs>
      </section>

      <section v-if="!embedded || (showEmbeddedFacs && assayView === 'facs')" class="assay-block">
        <div class="section-head">
          <h3>FACS 结果</h3>
          <ElUpload v-if="editing" :show-file-list="false" accept=".xlsx,.xls,.csv,.png,.jpg,.jpeg,.gif,.webp,.pdf,.tif,.tiff,.fcs" :disabled="loading || loadFailed || saving || Boolean(uploading)" :http-request="uploadFacs">
            <ElButton size="small" :disabled="loading || loadFailed || saving || Boolean(uploading)" :loading="uploading === 'facs'">上传结果</ElButton>
          </ElUpload>
        </div>
        <p v-if="!embedded" class="empty-line">上传后可以查看和下载。这里不排板。</p>
        <p v-else class="empty-line">有编辑权限时点一孔或拖一块改阳性，松开后保存。</p>
        <div v-if="embedded && facsReads.length" class="plate-pair">
          <section v-for="panel in facsPanels" :key="panel.key" class="product-card plate-card">
            <div class="section-head">
              <h3>
                {{ panel.title }}
                <span v-if="panel.control" class="fixed-tag">固定</span>
              </h3>
              <span v-if="panel.control || !panel.heat" class="well-badge">96 孔</span>
              <label v-else class="well-badge well-total">
                <input
                  class="well-total-input"
                  inputmode="numeric"
                  autocomplete="off"
                  aria-label="总孔数"
                  :value="detectionWellText(facsWellPlate(panel.heat), 0)"
                  @input="setDetectionWellTotal(facsWellPlate(panel.heat), 0, $event.target.value)"
                  @blur="commitDetectionWellTotal(facsWellPlate(panel.heat), 0)"
                >
                <span>孔</span>
              </label>
            </div>
            <div class="plate-meta">
              <p v-if="panel.heat" class="file-name">{{ facsPlateLabel(panel.heat) }}</p>
              <p v-else class="empty-line">未导入</p>
            </div>
            <div class="facs-plate-slot">
              <div
                v-if="facsViewMode(panel.heat) === 'image'"
                class="facs-plate"
                :class="{ 'is-markable': canEdit }"
              >
                <img
                  :key="pairedImage(panel.heat).id"
                  :src="facsImageUrl(pairedImage(panel.heat))"
                  :alt="facsPlateLabel(panel.heat)"
                  :data-image-id="pairedImage(panel.heat).id"
                  draggable="false"
                  @load="onFacsImageLoad($event, pairedImage(panel.heat).id)"
                >
                <div
                  v-if="panel.control"
                  class="facs-control-marks"
                  :style="facsMarkStyle(pairedImage(panel.heat).id)"
                >
                  <span v-for="(mark, markIndex) in controlPlateMarks" :key="panel.key + 'mk' + markIndex" class="control-mark" :class="{ 'is-stack': mark.tag }">{{ mark.text }}<span v-if="mark.tag" class="control-mark-tag">{{ mark.tag }}</span></span>
                </div>
                <div
                  class="facs-well-grid"
                  :style="facsGridStyle(pairedImage(panel.heat).id)"
                  @mousemove="onFacsGridMove($event, panel.heat)"
                >
                  <div v-for="(label, rowIndex) in plateRows" :key="panel.key + '-' + label" class="facs-well-row">
                    <span
                      v-for="column in 12"
                      :key="panel.key + '-' + label + column"
                      class="facs-well"
                      :data-row="rowIndex"
                      :data-col="column - 1"
                      @mousedown.prevent="onWellMouseDown($event, heatmapPlate(panel.heat), rowIndex, column - 1)"
                    >
                      <span v-if="embeddedPositive(heatmapPlate(panel.heat), rowIndex, column - 1)" class="facs-check" aria-hidden="true">
                        <svg viewBox="0 0 24 24" focusable="false">
                          <path d="M5.2 12.8 9.6 17.4 18.8 6.6" />
                        </svg>
                      </span>
                    </span>
                  </div>
                </div>
              </div>
              <div
                v-else-if="facsViewMode(panel.heat) === 'grid'"
                class="od-grid is-plain"
                :class="{ 'is-markable': canEdit, 'has-data': facsHasMatrix(panel.heat) }"
              >
                <div class="od-row od-head">
                  <span></span>
                  <span v-for="column in 12" :key="panel.key + 'h' + column">{{ column }}</span>
                </div>
                <div v-for="(label, rowIndex) in plateRows" :key="panel.key + 'r' + label" class="od-row">
                  <span class="od-label">{{ label }}</span>
                  <span
                    v-for="column in 12"
                    :key="panel.key + 'c' + label + column"
                    class="od-cell"
                    :class="{ 'is-positive': embeddedPositive(heatmapPlate(panel.heat), rowIndex, column - 1) }"
                    @mousedown.prevent="onWellMouseDown($event, heatmapPlate(panel.heat), rowIndex, column - 1)"
                    @mouseenter="onWellMouseEnter(heatmapPlate(panel.heat), rowIndex, column - 1)"
                  >{{ formatFacs(facsCell(panel.heat, rowIndex, column - 1)) }}</span>
                </div>
              </div>
              <div v-else class="plate-grid-slot"></div>
            </div>
          </section>
        </div>
        <div v-if="embedded" class="summary-block">
          <div class="section-head">
            <div>
              <h3>结论（Excel 汇总表）</h3>
              <p class="product-card-sub">阳性是热图大于 15%</p>
            </div>
            <ElButton size="small" type="success" @click="exportFacsSummary">导出 Excel</ElButton>
          </div>
          <div class="summary-sheet-wrap">
            <table class="summary-sheet">
              <tbody>
                <tr v-for="line in facsSummarySheet" :key="line[0]">
                  <th scope="row">{{ line[0] }}</th>
                  <td v-for="(cell, cellIndex) in line.slice(1)" :key="cellIndex">{{ cell }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <template v-if="!embedded">
          <div v-for="file in facsReads" :key="'heat-' + file.file_id" class="facs-block">
            <div class="facs-row">
              <span class="drawer-readonly">{{ file.original_name }}</span>
            </div>
          </div>
        </template>
        <div v-for="file in facsFiles" :key="file.id" class="facs-block">
          <div class="facs-row">
            <span class="drawer-readonly">{{ file.original_name }}</span>
            <span class="facs-actions">
              <ElButton link type="primary" @click="viewFacs(file)">{{ isImage(file) ? '查看' : '下载' }}</ElButton>
              <ElButton v-if="editing" link type="danger" :disabled="saving || Boolean(uploading)" @click="removeFacs(file)">删除</ElButton>
            </span>
          </div>
          <div v-if="embedded" class="od-grid is-plain" :class="{ 'is-markable': canEdit, 'has-data': facsHasMatrix(file) }">
            <div class="od-row od-head">
              <span></span>
              <span v-for="column in 12" :key="'fh' + file.id + column">{{ column }}</span>
            </div>
            <div v-for="(label, rowIndex) in plateRows" :key="'fr' + file.id + label" class="od-row">
              <span class="od-label">{{ label }}</span>
              <span v-for="column in 12" :key="'fc' + file.id + label + column" class="od-cell" :class="{ 'is-positive': embeddedPositive(facsPlate(file), rowIndex, column - 1) }" @mousedown.prevent="onWellMouseDown($event, facsPlate(file), rowIndex, column - 1)" @mouseenter="onWellMouseEnter(facsPlate(file), rowIndex, column - 1)">{{ formatFacs(facsCell(file, rowIndex, column - 1)) }}</span>
            </div>
          </div>
        </div>
        <p v-if="!facsFiles.length && !facsReads.length" class="empty-line">还没有 FACS 结果。</p>
        <div v-if="embedded && !facsFiles.length && !facsReads.length" class="od-grid is-plain" :class="{ 'is-markable': canEdit }">
          <div class="od-row od-head">
            <span></span>
            <span v-for="column in 12" :key="'oh' + column">{{ column }}</span>
          </div>
          <div v-for="(label, rowIndex) in plateRows" :key="'or' + label" class="od-row">
            <span class="od-label">{{ label }}</span>
            <span v-for="column in 12" :key="'oc' + label + column" class="od-cell" :class="{ 'is-positive': embeddedPositive(orderFacsPlate, rowIndex, column - 1) }" @mousedown.prevent="onWellMouseDown($event, orderFacsPlate, rowIndex, column - 1)" @mouseenter="onWellMouseEnter(orderFacsPlate, rowIndex, column - 1)"></span>
          </div>
        </div>
      </section>
    </div>

    <ElDialog
      :model-value="previewVisible"
      :title="previewName || 'FACS 结果'"
      width="min(720px, 94vw)"
      append-to-body
      @update:model-value="onPreviewVisible"
      @closed="clearPreview"
    >
      <img v-if="previewUrl" :src="previewUrl" alt="FACS 结果" class="facs-preview" />
      <template #footer>
        <ElButton link type="primary" @click="downloadPreview">下载原文件</ElButton>
      </template>
    </ElDialog>

    <ElDialog
      :model-value="Boolean(onlineOrderFile)"
      :title="onlineOrderFile ? onlineOrderFile.original_name : '文件预览'"
      width="min(1080px, 94vw)"
      top="4vh"
      destroy-on-close
      append-to-body
      @update:model-value="(visible) => { if (!visible) onlineOrderFile = null }"
    >
      <div class="product-online-preview-stage">
        <FilePreviewer
          v-if="onlineOrderFile"
          :source-url="orderFilePreviewUrl(onlineOrderFile)"
          :file-name="onlineOrderFile.original_name"
          :mime-type="onlineOrderFile.mime_type || ''"
        />
      </div>
      <template #footer>
        <ElButton v-if="onlineOrderFile" type="primary" plain @click="downloadOrderFile(onlineOrderFile)">下载原文件</ElButton>
      </template>
    </ElDialog>
  </component>
</template>

<script>
import { UploadFilled } from '@element-plus/icons-vue'
import { ElButton, ElDialog, ElDrawer, ElIcon, ElInput, ElMessage, ElMessageBox, ElTabPane, ElTable, ElTableColumn, ElTabs, ElUpload } from 'element-plus'
import { h } from 'vue'

import { notifyApiError } from '#/api/errors'
import {
  clearDetectionElisa,
  deleteDetectionFacs,
  deleteDetectionFile,
  detectionFilePreviewUrl,
  downloadDetectionElisa,
  downloadDetectionFacs,
  downloadDetectionFile,
  fetchDetectionProduct,
  saveDetectionProduct,
  saveDetectionWellOverrides,
  saveDetectionWellTotal,
  saveDetectionDetectTarget,
  uploadDetectionElisa,
  uploadDetectionFacs,
  uploadDetectionFile,
} from '#/api/molecularDetection'
import { FilePreviewer } from '#/components/file-preview'
import { downloadBlob, downloadGeneratedFile, fetchFileBlob } from '#/utils/file-resource'
import { productDrawerMeta, productDrawerTitle } from './detectionColumns'
import { groupDetectionFiles } from './detectionFiles'
import { CONTROL_PLATE_MARKS, ELISA_CONTROL_PLATE_MARKS, FACS_POSITIVE_THRESHOLD, conclusionCsv, conclusionRows, controlMarkStyle, controlNcThreshold, detectionResultBook, displayDilutions, mergeWellOverrides, plateGridBox, platePairKey, positiveMask, readOverrides, resolvedMask, storedWellTotal, summaryRow, summarySheetRows, wellHeaders as sheetHeaders, wellTotal } from './productPlate'

const ProductSection = (_, { attrs, slots }) => h('section', attrs, slots.default?.())

const FACS_GRID_FALLBACK = { top: 10.6, left: 7.4, width: 90.6, height: 81.4 }

// 孔格盖在可视化图的 8×12 上。列号和行号在孔区外面，量进去就丢掉。
function measurePlateGrid(image) {
  const width = image?.naturalWidth || 0
  const height = image?.naturalHeight || 0
  if (width < 80 || height < 60 || typeof document === 'undefined') return null
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const context = canvas.getContext('2d', { willReadFrequently: true })
  if (!context) return null
  context.drawImage(image, 0, 0)
  let frame
  try {
    frame = context.getImageData(0, 0, width, height)
  } catch {
    return null
  }
  return plateGridBox(width, height, frame.data)
}

const PLATE_ROWS = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']
const DEFAULT_DILUTIONS = ['100', '500', '2500', '12500', '62500', '312500', '1562500', '']
const ONLINE_PREVIEW_EXTS = new Set([
  'jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp',
  'xls', 'xlsx', 'csv', 'pdf', 'docx', 'ppt', 'pptx',
  'txt', 'seq', 'fa', 'fasta', 'md', 'log',
])

function extensionOf(name) {
  const text = String(name || '').toLowerCase()
  return text.includes('.') ? text.split('.').pop() : ''
}

function blankTarget() {
  return { name: '', target_type: '', species: '', batch_no: '', passage: '', cell_amount: '', catalog_no: '', source: '' }
}

function blankControl() {
  return { name: '', catalog_batch: '', source: '', concentration: '' }
}

function dilutionsOf(value) {
  const rows = DEFAULT_DILUTIONS.slice()
  if (!Array.isArray(value)) return rows
  for (let index = 0; index < 8; index += 1) rows[index] = String(value[index] ?? '')
  return rows
}

export default {
  name: 'DetectionProductDrawer',
  components: {
    ElButton,
    ElDialog,
    ElDrawer,
    ElIcon,
    ElInput,
    ElTabPane,
    ElTable,
    ElTableColumn,
    ElTabs,
    ElUpload,
    FilePreviewer,
    ProductSection,
    UploadFilled,
  },
  props: {
    modelValue: { type: Boolean, default: false },
    row: { type: Object, default: null },
    openToken: { type: Number, default: 0 },
    canEdit: { type: Boolean, default: false },
    embedded: { type: Boolean, default: false },
  },
  emits: ['update:modelValue', 'order-change'],
  data() {
    return {
      loading: false,
      loadFailed: false,
      editing: false,
      saving: false,
      uploading: '',
      orderFileUploading: false,
      targets: [],
      controls: [],
      elisa: [],
      elisaReads: [],
      facsReads: [],
      facsFiles: [],
      facsImageUrls: {},
      facsPlateBoxes: {},
      facsImageFailed: {},
      facsActiveKey: '',
      activePlate: '',
      detectionWellTotals: {},
      detectTargetDrafts: {},
      assayView: 'elisa',
      activeResultKey: '',
      facsBoardOverrides: null,
      wellDrag: null,
      wellSaving: false,
      plateRows: PLATE_ROWS,
      localKey: 0,
      openSeq: 0,
      previewSeq: 0,
      active: true,
      discardConfirmPromise: null,
      savedSnapshot: '',
      contentVersion: '',
      wellTotalSaving: null,
      detectTargetSaving: null,
      productWriteTail: null,
      previewVisible: false,
      previewUrl: '',
      previewFileId: null,
      previewName: '',
      onlineOrderFile: null,
    }
  },
  computed: {
    title() {
      const name = this.row?.target_name || '靶点'
      return `${name} 产物实验详情`
    },
    drawerTitle() {
      return productDrawerTitle(this.row)
    },
    drawerMeta() {
      return productDrawerMeta(this.row)
    },
    targetDisplay() {
      return String(this.row?.target_name || '').trim()
    },
    projectDisplay() {
      const code = String(this.row?.project_code || '').trim()
      if (!code || code === this.drawerTitle) return ''
      return code
    },
    previewFiles() {
      return groupDetectionFiles(this.row?.files).preview.filter((file) => (
        file?.product_upload && file?.file_kind !== 'result_xlsx'
      ))
    },
    displayPlates() {
      const reads = (this.elisaReads || []).map((item) => ({
        id: `file-${item.file_id}`,
        _fromFile: true,
        file_id: item.file_id,
        _sheet: item._sheet,
        qr_code: '',
        immune_stage: '',
        dilutions: ['', '', '', '', '', '', '', ''],
        absorbance: item.absorbance,
        positive: item.positive,
        positive_overrides: item.positive_overrides,
        well_total: item.well_total ?? null,
        detect_target: item.detect_target || '',
        original_name: item.original_name || '',
        created_at: item.created_at || '',
        has_file: true,
        _parseError: item.absorbance?.matrix ? '' : '文件已保留，没解析出吸光度',
      }))
      const named = new Set(reads.filter((item) => item.absorbance?.matrix).map((item) => item.original_name))
      const manual = this.elisa.filter((plate) => !(plate.original_name && named.has(plate.original_name)))
      return [...reads, ...manual]
    },
    controlPlate() {
      const plates = this.displayPlates
      if (!Array.isArray(plates)) return null
      return plates.find((plate) => String(plate?.original_name || '').includes('对照板')) || null
    },
    controlPlateMarks() {
      return CONTROL_PLATE_MARKS
    },
    elisaControlPlateMarks() {
      return ELISA_CONTROL_PLATE_MARKS
    },
    detectionPlates() {
      const plates = this.displayPlates
      if (!Array.isArray(plates)) return []
      const controlIndex = plates.findIndex((plate) => String(plate?.original_name || '').includes('对照板'))
      if (controlIndex < 0) return plates
      return plates.filter((_, index) => index !== controlIndex)
    },
    activeDetection() {
      const plates = this.detectionPlates
      if (!plates.length) return null
      return plates.find((plate, index) => this.isActiveDetection(plate, index)) || plates[0]
    },
    activeDetectionIndex() {
      const plates = this.detectionPlates
      if (!plates.length) return -1
      const index = plates.findIndex((plate, itemIndex) => this.isActiveDetection(plate, itemIndex))
      return index >= 0 ? index : 0
    },
    summaryRows() {
      const line = (plateNo, plate, control, wells) => {
        const sheet = plate ? this.currentSheet(plate) : {}
        return summaryRow(plateNo, plate, {
          control,
          matrix: sheet?.matrix,
          positive: this.judgedMask(plate),
          wells,
        })
      }
      const rows = [line('对照板', this.controlPlate, true)]
      const plates = this.detectionPlates
      if (!plates.length) rows.push(line('板1', null, false))
      else plates.forEach((plate, index) => rows.push(line(`板${index + 1}`, plate, false, this.detectionWellText(plate, index))))
      return rows
    },
    summarySheet() {
      return summarySheetRows(this.summaryRows)
    },
    facsSummaryRows() {
      const line = (plateNo, heat, control) => {
        const plate = heat ? this.heatmapPlate(heat) : null
        return summaryRow(plateNo, heat ? { original_name: heat.original_name } : null, {
          control,
          matrix: heat?.matrix,
          positive: this.judgedMask(plate),
          wells: heat?.well_total,
        })
      }
      const rows = [line('对照板', this.facsControlRead, true)]
      const plates = this.facsDetectionReads || []
      if (!plates.length) rows.push(line('板1', null, false))
      else plates.forEach((heat, index) => rows.push(line(`板${index + 1}`, heat, false)))
      return rows
    },
    facsSummarySheet() {
      return summarySheetRows(this.facsSummaryRows)
    },
    orderFacsPlate() {
      return {
        _facs: true,
        _orderBoard: true,
        id: this.row?.id,
        positive: null,
        positive_overrides: this.facsBoardOverrides,
      }
    },
    productImageKey() {
      return (this.previewFiles || []).map((file) => file?.id).join(',')
    },
    facsControlRead() {
      return (this.facsReads || []).find((item) => this.isFacsControl(item)) || null
    },
    facsDetectionReads() {
      const control = this.facsControlRead
      return (this.facsReads || []).filter((item) => item !== control)
    },
    activeFacsDetection() {
      const plates = this.facsDetectionReads
      if (!plates.length) return null
      return plates.find((item) => this.isActiveFacs(item)) || plates[0]
    },
    facsPanels() {
      return [
        { key: 'control', title: '对照板', control: true, heat: this.facsControlRead },
        { key: 'detection', title: '检测板', control: false, heat: this.activeFacsDetection },
      ]
    },
    embeddedHasElisa() {
      return (this.displayPlates || []).some((plate) => this.hasMatrix(plate))
    },
    embeddedHasFacs() {
      return (this.facsReads || []).some((item) => this.facsHasMatrix(item) || Boolean(this.pairedImage(item)))
    },
    showEmbeddedElisa() {
      if (!this.embeddedHasFacs) return true
      return this.embeddedHasElisa
    },
    showEmbeddedFacs() {
      if (!this.embeddedHasElisa) return true
      return this.embeddedHasFacs
    },
    embeddedResultTabs() {
      const tabs = []
      if (this.showEmbeddedElisa) {
        ;(this.detectionPlates || []).forEach((plate, index) => {
          tabs.push({
            key: `elisa-${this.plateKey(plate, index)}`,
            kind: 'elisa',
            label: 'ELISA板' + String.fromCharCode(45) + (index + 1),
            index,
          })
        })
      }
      if (this.showEmbeddedFacs) {
        ;(this.facsDetectionReads || []).forEach((item, index) => {
          tabs.push({
            key: `facs-${item.file_id}`,
            kind: 'facs',
            label: 'FACS板' + String.fromCharCode(45) + (index + 1),
            index,
          })
        })
      }
      return tabs
    },
    currentDetectTargetPlate() {
      if (!this.embedded || !(this.embeddedResultTabs || []).length) return null
      if (this.assayView === 'facs') {
        const heat = this.activeFacsDetection
        if (!heat?.file_id || this.isFacsControl(heat)) return null
        return {
          _heatmap: true,
          file_id: heat.file_id,
          id: `file-${heat.file_id}`,
          detect_target: heat.detect_target || '',
          original_name: heat.original_name || '',
        }
      }
      const plate = this.activeDetection
      if (!plate || String(plate.original_name || '').includes('对照板')) return null
      return plate
    },
    canFillDetectTarget() {
      return Boolean(this.embedded && this.canEdit && this.editing && this.currentDetectTargetPlate)
    },
    detectTargetText() {
      const plate = this.currentDetectTargetPlate
      if (!plate) return ''
      const key = this.detectTargetKey(plate)
      if (Object.prototype.hasOwnProperty.call(this.detectTargetDrafts, key)) {
        return String(this.detectTargetDrafts[key] ?? '')
      }
      return String(plate.detect_target || '')
    },
    shellBind() {
      if (this.embedded) return { class: 'product-embedded' }
      return {
        modelValue: this.modelValue,
        class: 'workbench-drawer is-compact-detail product-drawer',
        title: this.drawerTitle,
        size: 'min(1080px, 100vw)',
        appendToBody: true,
        destroyOnClose: true,
        showClose: false,
        // 查看时允许切换列表；进入编辑后由抽屉确认放弃，不能点穿丢稿。
        modal: this.editing,
        modalClass: this.editing ? 'workbench-drawer-modal' : 'workbench-drawer-overlay',
        lockScroll: false,
        beforeClose: this.handleBeforeClose,
        'onUpdate:modelValue': (value) => this.$emit('update:modelValue', value),
      }
    },
  },
  mounted() {
    this.active = true
    this._onWellMouseUp = () => this.finishWellDrag(true)
    if (this.modelValue && this.row?.id) this.load()
  },
  activated() {
    this.active = true
  },
  deactivated() {
    this.active = false
    this.resetForClose()
    if (!this.embedded && this.modelValue) this.$emit('update:modelValue', false)
  },
  beforeUnmount() {
    this.active = false
    this.clearWellDrag()
    this.resetForClose()
  },
  watch: {
    canEdit(allowed) {
      if (!allowed && this.editing) {
        this.editing = false
        if (this.modelValue && this.row?.id) this.load()
      }
    },
    modelValue(visible) {
      if (visible) {
        if (this.row?.id) this.load()
      } else {
        this.resetForClose()
      }
    },
    openToken() {
      if (this.modelValue && this.row?.id) this.load()
    },
    row(next, prev) {
      if (!next?.id) {
        this.resetForClose()
        return
      }
      if (this.modelValue && next.id !== prev?.id) this.load()
    },
    productImageKey() {
      if (this.embedded && this.modelValue) this.ensureFacsImages()
    },
  },
  methods: {
    plateKey(plate, index) {
      return plate.id ? `p-${plate.id}` : `n-${plate._key || index}`
    },
    detectionWellText(plate, index) {
      if (!plate) return String(wellTotal())
      const key = this.plateKey(plate, index)
      if (Object.prototype.hasOwnProperty.call(this.detectionWellTotals, key)) {
        return String(this.detectionWellTotals[key] ?? '')
      }
      return String(wellTotal(plate.well_total))
    },
    setDetectionWellTotal(plate, index, raw) {
      if (!plate) return
      this.detectionWellTotals[this.plateKey(plate, index)] = String(raw ?? '').replace(/\D/g, '')
    },
    syncWellTotalSource(plate, stored) {
      if (!plate) return
      plate.well_total = stored
      if (plate.file_id != null) {
        const elisa = (this.elisaReads || []).find((item) => item.file_id === plate.file_id)
        if (elisa) elisa.well_total = stored
        const heat = (this.facsReads || []).find((item) => item.file_id === plate.file_id)
        if (heat) heat.well_total = stored
      }
      if (plate._fromFile || plate._heatmap) return
      const found = (this.elisa || []).find((item) => item === plate || (plate.id && item.id === plate.id))
      if (found) found.well_total = stored
    },
    async commitDetectionWellTotal(plate, index) {
      if (!plate || String(plate.original_name || '').includes('对照板')) return
      const key = this.plateKey(plate, index)
      if (!Object.prototype.hasOwnProperty.call(this.detectionWellTotals, key)) return
      const stored = storedWellTotal(this.detectionWellTotals[key])
      const previous = storedWellTotal(plate.well_total)
      delete this.detectionWellTotals[key]
      this.syncWellTotalSource(plate, stored)
      if (!this.embedded || !this.canEdit || stored === previous) return
      const ref = this.plateRef(plate)
      if (!ref?.id || (ref.kind !== 'product' && ref.kind !== 'elisa')) return
      const seq = this.openSeq
      const orderId = this.row?.id
      if (!orderId) return
      const task = this.enqueueProductWrite(() => this.persistDetectionWellTotal(plate, ref, stored, previous, seq, orderId))
      this.wellTotalSaving = task
      try {
        await task
      } finally {
        if (this.wellTotalSaving === task) this.wellTotalSaving = null
      }
    },
    async finishWellTotalSave() {
      const task = this.wellTotalSaving
      if (!task) return
      try {
        await task
      } catch {
        // 失焦保存自己已经提示过。
      }
    },
    enqueueProductWrite(work) {
      const prev = this.productWriteTail || Promise.resolve()
      const next = prev.then(() => work(), () => work())
      this.productWriteTail = next.then(() => undefined, () => undefined)
      return next
    },
    detectTargetKey(plate) {
      const ref = this.plateRef(plate)
      if (ref?.id) return `${ref.kind}-${ref.id}`
      return this.plateKey(plate, 0)
    },
    setDetectTarget(raw) {
      const plate = this.currentDetectTargetPlate
      if (!plate || !this.canFillDetectTarget) return
      this.detectTargetDrafts[this.detectTargetKey(plate)] = String(raw ?? '')
    },
    syncDetectTargetSource(plate, stored) {
      if (!plate) return
      const text = stored || ''
      plate.detect_target = text
      if (plate.file_id != null) {
        const elisa = (this.elisaReads || []).find((item) => item.file_id === plate.file_id)
        if (elisa) elisa.detect_target = text
        const heat = (this.facsReads || []).find((item) => item.file_id === plate.file_id)
        if (heat) heat.detect_target = text
      }
      if (plate._fromFile || plate._heatmap) return
      const found = (this.elisa || []).find((item) => item === plate || (plate.id && item.id === plate.id))
      if (found) found.detect_target = text
    },
    storedDetectTarget(plate) {
      if (!plate) return ''
      const key = this.detectTargetKey(plate)
      if (Object.prototype.hasOwnProperty.call(this.detectTargetDrafts, key)) {
        return String(this.detectTargetDrafts[key] ?? '').trim()
      }
      return String(plate.detect_target || '').trim()
    },
    async commitDetectTarget() {
      const plate = this.currentDetectTargetPlate
      if (!plate || String(plate.original_name || '').includes('对照板')) return
      const key = this.detectTargetKey(plate)
      if (!Object.prototype.hasOwnProperty.call(this.detectTargetDrafts, key)) return
      const stored = String(this.detectTargetDrafts[key] ?? '').trim()
      const previous = String(plate.detect_target || '').trim()
      delete this.detectTargetDrafts[key]
      this.syncDetectTargetSource(plate, stored)
      if (!this.embedded || !this.canEdit || stored === previous) return
      const ref = this.plateRef(plate)
      if (!ref?.id || (ref.kind !== 'product' && ref.kind !== 'elisa')) return
      const seq = this.openSeq
      const orderId = this.row?.id
      if (!orderId) return
      const task = this.enqueueProductWrite(() => this.persistDetectTarget(plate, ref, stored, previous, seq, orderId))
      this.detectTargetSaving = task
      try {
        await task
      } finally {
        if (this.detectTargetSaving === task) this.detectTargetSaving = null
      }
    },
    async finishDetectTargetSave() {
      const task = this.detectTargetSaving
      if (!task) return
      try {
        await task
      } catch {
        // 失焦保存自己已经提示过。
      }
    },
    async finishProductWrites() {
      await this.finishWellTotalSave()
      await this.commitDetectTarget()
      await this.finishDetectTargetSave()
      const tail = this.productWriteTail
      if (!tail) return
      try {
        await tail
      } catch {
        // 排队写入自己已经提示过。
      }
    },
    async persistDetectTarget(plate, ref, stored, previous, seq, orderId) {
      try {
        const result = await saveDetectionDetectTarget({
          id: ref.id,
          kind: ref.kind,
          detect_target: stored || null,
          content_version: this.contentVersion || undefined,
        })
        if (!this.active || seq !== this.openSeq || this.row?.id !== orderId) return
        this.noteVersion(result)
        if (String(plate.detect_target || '').trim() !== stored) return
        const saved = ref.kind === 'product'
          ? this.productFileDetectTarget(result, ref.id)
          : (result?.elisa || []).find((item) => item.id === ref.id)?.detect_target
        this.syncDetectTargetSource(plate, String(saved || '').trim())
      } catch (error) {
        if (this.active && seq === this.openSeq && this.row?.id === orderId && String(plate.detect_target || '').trim() === stored) {
          if (!this.isConflict(error)) this.syncDetectTargetSource(plate, previous)
          await this.noteSaveError(error, '检测靶标没有保存')
        }
      }
    },
    productFileDetectTarget(result, fileId) {
      const heat = (result?.facs_reads || []).find((item) => item.file_id === fileId)
      if (heat && Object.prototype.hasOwnProperty.call(heat, 'detect_target')) return heat.detect_target
      return (result?.elisa_reads || []).find((item) => item.file_id === fileId)?.detect_target
    },
    async persistDetectionWellTotal(plate, ref, stored, previous, seq, orderId) {
      try {
        const result = await saveDetectionWellTotal({
          id: ref.id,
          kind: ref.kind,
          well_total: stored,
          content_version: this.contentVersion || undefined,
        })
        if (!this.active || seq !== this.openSeq || this.row?.id !== orderId) return
        this.noteVersion(result)
        if (storedWellTotal(plate.well_total) !== stored) return
        const saved = ref.kind === 'product'
          ? this.productFileWellTotal(result, ref.id)
          : (result?.elisa || []).find((item) => item.id === ref.id)?.well_total
        this.syncWellTotalSource(plate, storedWellTotal(saved))
      } catch (error) {
        if (this.active && seq === this.openSeq && this.row?.id === orderId && storedWellTotal(plate.well_total) === stored) {
          if (!this.isConflict(error)) this.syncWellTotalSource(plate, previous)
          await this.noteSaveError(error, '总孔数没有保存')
        }
      }
    },
    plateLabel(plate, index) {
      if (plate?._fromFile || (this.embedded && plate?.original_name)) return plate.original_name || '表格'
      const manualIndex = this.elisa.indexOf(plate)
      return `板 ${manualIndex >= 0 ? manualIndex + 1 : index + 1}`
    },
    syncActivePlate() {
      const plates = this.embedded && Array.isArray(this.detectionPlates) ? this.detectionPlates : this.displayPlates
      if (!Array.isArray(plates)) return
      if (!plates.length) {
        this.activePlate = ''
        return
      }
      if (!plates.some((plate, index) => this.plateKey(plate, index) === this.activePlate)) {
        this.activePlate = this.plateKey(plates[0], 0)
      }
    },
    selectSheet(plate, index) {
      if (plate?._fromFile) {
        const found = (this.elisaReads || []).find((item) => item.file_id === plate.file_id)
        if (found) found._sheet = index
        return
      }
      plate._sheet = index
    },
    async refreshElisaReads(orderId, seq) {
      try {
        const data = await fetchDetectionProduct(orderId)
        if (!this.active || !this.modelValue || seq !== this.openSeq || this.row?.id !== orderId) return
        this.elisaReads = (data?.elisa_reads || []).map((item) => ({ ...item }))
        this.facsReads = (data?.facs_reads || []).map((item) => ({ ...item }))
        this.noteVersion(data)
        this.syncActivePlate()
        this.syncAssayView()
        this.ensureFacsImages()
      } catch {
        // 文件已经传上，吸光度等下次打开再解析。
      }
    },
    isActiveDetection(plate, index) {
      const plates = this.detectionPlates || []
      if (!plates.length) return false
      const keys = plates.map((item, itemIndex) => this.plateKey(item, itemIndex))
      const current = keys.includes(this.activePlate) ? this.activePlate : keys[0]
      return this.plateKey(plate, index) === current
    },
    selectDetection(plate, index) {
      this.activePlate = this.plateKey(plate, index)
    },
    fileParsed(file) {
      return (this.elisaReads || []).some((item) => item.file_id === file?.id && item.absorbance?.matrix)
    },
    async removeOrderFile(file) {
      if (!this.embedded || !this.canEdit || !this.editing || !this.row?.id || !file?.id || !file.product_upload || this.saving || this.orderFileUploading || this.uploading) return
      const orderId = this.row.id
      const seq = this.openSeq
      try {
        await ElMessageBox.confirm(`删除 ${file.original_name}？`, '删除文件', { type: 'warning' })
      } catch {
        return
      }
      if (!this.canEdit || !this.editing || seq !== this.openSeq || this.row?.id !== orderId || this.saving || this.orderFileUploading) return
      await this.finishProductWrites()
      if (!this.canEdit || !this.editing || seq !== this.openSeq || this.row?.id !== orderId || this.saving || this.orderFileUploading) return
      this.orderFileUploading = true
      try {
        const saved = await this.enqueueProductWrite(() => deleteDetectionFile(file.id))
        if (this.active && seq === this.openSeq && saved?.id === orderId && this.row?.id === orderId) {
          this.$emit('order-change', saved)
        }
        if (this.active && seq === this.openSeq && this.row?.id === orderId) await this.refreshElisaReads(orderId, seq)
      } catch (error) {
        if (this.active && seq === this.openSeq) notifyApiError(error, { messages: { default: '删除失败' } })
      } finally {
        if (seq === this.openSeq) this.orderFileUploading = false
      }
    },
    fileDate(file) {
      const raw = String(file?.created_at || '')
      return raw ? raw.split(' ')[0] : ''
    },
    resetForClose() {
      this.clearWellDrag()
      this.wellSaving = false
      this.openSeq = (this.openSeq || 0) + 1
      this.previewSeq = (this.previewSeq || 0) + 1
      this.previewVisible = false
      this.clearPreview()
      this.revokeFacsImages()
      this.assayView = 'elisa'
      this.activeResultKey = ''
      this.loading = false
      this.loadFailed = false
      this.editing = false
      this.saving = false
      this.uploading = ''
      this._fileUploadChain = null
      this.orderFileUploading = false
    },
    onPreviewVisible(visible) {
      if (visible) return
      this.previewSeq = (this.previewSeq || 0) + 1
      this.previewVisible = false
      this.clearPreview()
    },
    uploadOrderFile(options) {
      if (!this.embedded || !this.canEdit || !this.editing || !this.row?.id || this.saving) {
        options.onError?.(new Error('不能上传'))
        return
      }
      const seq = this.openSeq
      const orderId = this.row.id
      if (!this._fileUploadChain) this._fileUploadChain = Promise.resolve()
      this.orderFileUploading = true
      const run = this._fileUploadChain.then(async () => {
        if (!this.active || seq !== this.openSeq || this.row?.id !== orderId || !this.canEdit || !this.editing) return
        await this.finishProductWrites()
        if (!this.active || seq !== this.openSeq || this.row?.id !== orderId || !this.canEdit || !this.editing) return
        const saved = await this.enqueueProductWrite(() => uploadDetectionFile(orderId, options.file, 'product'))
        if (this.active && seq === this.openSeq && saved?.id === orderId && this.row?.id === orderId) {
          this.$emit('order-change', saved)
        }
        if (this.active && seq === this.openSeq && this.row?.id === orderId) await this.refreshElisaReads(orderId, seq)
        return saved
      })
      const last = run.then(() => {}, () => {})
      this._fileUploadChain = last
      return run.catch((error) => {
        if (this.active && seq === this.openSeq) notifyApiError(error, { messages: { default: '上传失败' } })
        throw error
      }).finally(() => {
        if (this._fileUploadChain === last) this.orderFileUploading = false
      })
    },
    async downloadOrderFile(file) {
      const seq = this.openSeq
      const orderId = this.row?.id
      try {
        const blob = await downloadDetectionFile(file.id)
        if (!this.active || !this.modelValue || seq !== this.openSeq || this.row?.id !== orderId) return
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), file.original_name || '文件')
      } catch (error) {
        if (this.active && this.modelValue && seq === this.openSeq && this.row?.id === orderId) {
          notifyApiError(error, { messages: { default: '下载失败' } })
        }
      }
    },
    serializeState() {
      const cleanRow = (item, keys) => keys.map((key) => String(item?.[key] ?? '').trim())
      const targetKeys = ['name', 'target_type', 'species', 'batch_no', 'passage', 'cell_amount', 'catalog_no', 'source']
      const controlKeys = ['name', 'catalog_batch', 'source', 'concentration']
      const targets = this.targets
        .map((item) => cleanRow(item, targetKeys))
        .filter((values) => values.some(Boolean))
      const controls = this.controls
        .map((item) => cleanRow(item, controlKeys))
        .filter((values) => values.some(Boolean))
      const elisa = this.elisa.map((plate) => ({
        id: plate.id || null,
        qr_code: String(plate.qr_code ?? '').trim(),
        immune_stage: String(plate.immune_stage ?? '').trim(),
        dilutions: dilutionsOf(plate.dilutions).map((item) => String(item ?? '').trim()),
      }))
      return JSON.stringify({ targets, controls, elisa })
    },
    isDirty() {
      if (!this.canEdit || !this.editing || this.loading || this.loadFailed) return false
      return this.serializeState() !== this.savedSnapshot
    },
    beginEdit() {
      if (!this.canEdit || this.loading || this.loadFailed || this.saving) return
      this.editing = true
    },
    async cancelEdit() {
      if (!this.editing || this.saving || this.uploading || this.orderFileUploading) return
      const seq = this.openSeq
      if (this.isDirty()) {
        try {
          await ElMessageBox.confirm('放弃当前未保存的产物实验修改？', '取消编辑', {
            type: 'warning',
            confirmButtonText: '放弃修改',
            cancelButtonText: '继续编辑',
          })
        } catch {
          return
        }
      }
      if (seq !== this.openSeq || !this.editing || this.saving || this.uploading || this.orderFileUploading) return
      this.editing = false
      await this.load()
    },
    async confirmDiscardChanges(
      message = '当前有未保存的靶标、阳性对照或 ELISA 板改动，确定放弃并关闭吗？',
      confirmButtonText = '放弃并关闭',
    ) {
      if (this.saving || this.uploading || this.orderFileUploading) return false
      if (!this.isDirty()) return true
      if (this.discardConfirmPromise) return this.discardConfirmPromise
      const seq = this.openSeq
      const task = ElMessageBox.confirm(message, '未保存改动', {
        type: 'warning',
        confirmButtonText,
        cancelButtonText: '继续编辑',
      })
        .then(() => seq === this.openSeq)
        .catch(() => false)
      this.discardConfirmPromise = task
      try {
        return await task
      } finally {
        if (this.discardConfirmPromise === task) this.discardConfirmPromise = null
      }
    },
    handleBeforeClose(done) {
      if (this.saving || this.uploading || this.orderFileUploading) return
      if (!this.isDirty()) {
        done()
        return
      }
      this.confirmDiscardChanges().then((confirmed) => {
        if (confirmed) done()
      })
    },
    applyProduct(data) {
      this.targets = (data?.targets || []).map((item) => ({ ...item }))
      this.controls = (data?.controls || []).map((item) => ({ ...item }))
      this.elisa = (data?.elisa || []).map((item) => ({
        ...item,
        dilutions: dilutionsOf(item.dilutions),
        _sheet: item._sheet,
        _parseError: '',
      }))
      this.elisaReads = (data?.elisa_reads || []).map((item) => ({ ...item }))
      this.facsReads = (data?.facs_reads || []).map((item) => ({ ...item }))
      this.facsFiles = data?.facs_files || []
      this.facsBoardOverrides = data?.facs_positive_overrides || null
      this.detectionWellTotals = {}
      this.detectTargetDrafts = {}
      this.syncActivePlate()
      this.savedSnapshot = this.serializeState()
      this.noteVersion(data)
      this.syncAssayView()
      this.ensureFacsImages()
    },
    syncAssayView() {
      if (!this.embedded) return
      if (this.assayView === 'elisa' && !this.showEmbeddedElisa && this.showEmbeddedFacs) this.assayView = 'facs'
      else if (this.assayView === 'facs' && !this.showEmbeddedFacs && this.showEmbeddedElisa) this.assayView = 'elisa'
      this.syncResultTab()
    },
    syncResultTab() {
      const tabs = this.embeddedResultTabs || []
      const current = tabs.find((tab) => tab.key === this.activeResultKey)
      if (current && current.kind === this.assayView) {
        this.applyResultPlate(current)
        return
      }
      const sameKind = tabs.find((tab) => tab.kind === this.assayView)
      if (sameKind) {
        this.activeResultKey = sameKind.key
        this.applyResultPlate(sameKind)
        return
      }
      const next = tabs[0]
      if (!next) {
        this.activeResultKey = ''
        return
      }
      this.activeResultKey = next.key
      this.assayView = next.kind
      this.applyResultPlate(next)
    },
    applyResultPlate(tab) {
      if (!tab) return
      if (tab.kind === 'elisa') {
        const plate = (this.detectionPlates || [])[tab.index]
        if (plate) this.selectDetection(plate, tab.index)
        return
      }
      const file = (this.facsDetectionReads || [])[tab.index]
      if (file) this.selectFacs(file)
    },
    async selectResultTab(tab) {
      if (!tab?.key) return
      await this.finishProductWrites()
      this.assayView = tab.kind
      this.activeResultKey = tab.key
      this.applyResultPlate(tab)
    },
    async setAssayView(kind) {
      if (kind !== 'elisa' && kind !== 'facs') return
      await this.finishProductWrites()
      this.assayView = kind
      this.activeResultKey = ''
    },
    mergePlateFileFields(plate, serverPlate, parseError = '') {
      if (!plate || !serverPlate) return
      Object.assign(plate, {
        absorbance: serverPlate.absorbance ?? null,
        original_name: serverPlate.original_name || '',
        mime_type: serverPlate.mime_type || '',
        byte_size: serverPlate.byte_size || 0,
        has_file: Boolean(serverPlate.has_file),
        positive_overrides: serverPlate.positive_overrides ?? null,
        well_total: storedWellTotal(serverPlate.well_total),
        detect_target: serverPlate.detect_target || plate.detect_target || '',
        _sheet: undefined,
        _parseError: parseError,
      })
      delete this.detectionWellTotals[this.plateKey(plate, 0)]
    },
    resetLocal() {
      this.targets = []
      this.controls = []
      this.elisa = []
      this.elisaReads = []
      this.facsReads = []
      this.facsFiles = []
      this.facsBoardOverrides = null
      this.revokeFacsImages()
      this.facsActiveKey = ''
      this.wellDrag = null
      this.activePlate = ''
      this.activeResultKey = ''
      this.detectionWellTotals = {}
      this.detectTargetDrafts = {}
      this.savedSnapshot = this.serializeState()
      this.contentVersion = ''
    },
    noteVersion(result) {
      const version = result?.content_version
      if (typeof version === 'string' && version) this.contentVersion = version
    },
    isConflict(error) {
      return error?.status === 409 || error?.response?.status === 409
    },
    async offerRefresh() {
      const seq = this.openSeq
      const orderId = this.row?.id
      try {
        await ElMessageBox.confirm(
          '记录已被其他用户修改。当前填写还留着，刷新后按最新内容再改。',
          '记录已变化',
          { type: 'warning', confirmButtonText: '刷新', cancelButtonText: '留下' },
        )
      } catch {
        return
      }
      if (orderId && this.row?.id === orderId && seq === this.openSeq && this.modelValue) await this.load()
    },
    async noteSaveError(error, fallback) {
      if (this.isConflict(error)) {
        await this.offerRefresh()
        return
      }
      notifyApiError(error, { messages: { default: fallback } })
    },
    scrollToEntryTop() {
      if (this.embedded || typeof this.$nextTick !== 'function' || typeof document === 'undefined') return
      this.$nextTick(() => {
        const body = document.querySelector('.el-drawer.product-drawer .el-drawer__body')
        if (body) body.scrollTop = 0
      })
    },
    async load() {
      this.openSeq = (this.openSeq || 0) + 1
      this.previewSeq = (this.previewSeq || 0) + 1
      const seq = this.openSeq
      this.previewVisible = false
      this.clearPreview()
      this.scrollToEntryTop()
      if (!this.row?.id) {
        this.loading = false
        this.loadFailed = false
        return
      }
      const orderId = this.row.id
      this.editing = false
      this.saving = false
      this.uploading = ''
      this.assayView = 'elisa'
      this.loading = true
      this.loadFailed = false
      this.resetLocal()
      try {
        const data = await fetchDetectionProduct(orderId)
        if (!this.active || seq !== this.openSeq || !this.modelValue || this.row?.id !== orderId) return
        this.applyProduct(data)
      } catch (error) {
        if (this.active && seq === this.openSeq && this.modelValue && this.row?.id === orderId) {
          this.loadFailed = true
          notifyApiError(error, { messages: { default: '加载产物详情失败' } })
        }
      } finally {
        if (seq === this.openSeq && this.row?.id === orderId) this.loading = false
      }
    },
    storedWellFor(plate) {
      const key = this.plateKey(plate, 0)
      if (Object.prototype.hasOwnProperty.call(this.detectionWellTotals, key)) {
        return storedWellTotal(this.detectionWellTotals[key])
      }
      return storedWellTotal(plate?.well_total)
    },
    payload(orderId = this.row?.id, elisa = this.elisa) {
      const payload = {
        id: orderId,
        targets: this.targets,
        controls: this.controls,
        elisa: elisa.map((plate) => {
          const body = {
            id: plate.id || undefined,
            qr_code: plate.qr_code,
            immune_stage: plate.immune_stage,
            dilutions: plate.dilutions,
          }
          if (!String(plate.original_name || '').includes('对照板')) {
            body.well_total = this.storedWellFor(plate)
            body.detect_target = this.storedDetectTarget(plate) || null
          }
          return body
        }),
      }
      if (this.contentVersion) payload.content_version = this.contentVersion
      return payload
    },
    async save() {
      if (!this.canEdit || !this.editing || !this.row?.id || this.loading || this.loadFailed || this.saving || this.uploading || this.orderFileUploading) return null
      const orderId = this.row?.id
      const seq = this.openSeq
      await this.finishProductWrites()
      if (!this.canEdit || !this.editing || seq !== this.openSeq || this.row?.id !== orderId || this.loading || this.loadFailed || this.saving || this.uploading || this.orderFileUploading) return null
      this.saving = true
      try {
        const saved = await saveDetectionProduct(this.payload(orderId))
        if (seq !== this.openSeq || this.row?.id !== orderId) return null
        this.applyProduct(saved)
        this.editing = false
        ElMessage.success('已保存')
        return saved
      } catch (error) {
        if (seq === this.openSeq) await this.noteSaveError(error, '保存失败')
        return null
      } finally {
        if (seq === this.openSeq) this.saving = false
      }
    },
    addTarget() {
      if (!this.editing || this.loading || this.saving) return
      this.targets.push(blankTarget())
    },
    addControl() {
      if (!this.editing || this.loading || this.saving) return
      this.controls.push(blankControl())
    },
    async addPlate() {
      if (!this.editing || this.loading || this.saving || this.uploading) return
      await this.finishProductWrites()
      if (!this.editing || this.loading || this.saving || this.uploading) return
      this.localKey += 1
      const plate = {
        id: null,
        _key: this.localKey,
        qr_code: '',
        immune_stage: '',
        dilutions: DEFAULT_DILUTIONS.slice(),
        absorbance: null,
        original_name: '',
        has_file: false,
        detect_target: '',
        _parseError: '',
      }
      this.elisa.push(plate)
      const key = this.plateKey(plate, this.elisa.length - 1)
      this.activePlate = key
      if (this.embedded) {
        this.assayView = 'elisa'
        this.activeResultKey = `elisa-${key}`
      }
    },
    async removePlate(plate) {
      const index = typeof plate === 'number' ? plate : this.elisa.indexOf(plate)
      if (index < 0 || index >= this.elisa.length) return
      if (!this.canEdit || !this.editing || !this.row?.id || this.loading || this.loadFailed || this.saving || this.uploading) return
      const orderId = this.row.id
      const seq = this.openSeq
      try {
        await ElMessageBox.confirm('删除这一板及其 Excel？这会同时保存当前表格的其他修改。', '删除此板', { type: 'warning' })
      } catch {
        return
      }
      if (!this.canEdit || !this.editing || seq !== this.openSeq || this.row?.id !== orderId || this.saving || this.uploading) return
      await this.finishProductWrites()
      if (!this.canEdit || !this.editing || seq !== this.openSeq || this.row?.id !== orderId || this.saving || this.uploading) return
      const next = this.elisa.filter((_, itemIndex) => itemIndex !== index)
      this.saving = true
      try {
        const saved = await saveDetectionProduct(this.payload(orderId, next))
        if (seq !== this.openSeq || this.row?.id !== orderId) return
        this.applyProduct(saved)
      } catch (error) {
        if (seq === this.openSeq) await this.noteSaveError(error, '删除失败')
      } finally {
        if (seq === this.openSeq) this.saving = false
      }
    },
    async uploadElisa(target, options) {
      const index = typeof target === 'number' ? target : this.elisa.indexOf(target)
      if (index < 0 || index >= this.elisa.length) return
      if (!this.canEdit || !this.editing || !this.row?.id || this.loading || this.loadFailed || this.saving || this.uploading) return
      const orderId = this.row.id
      const seq = this.openSeq
      let plate = this.elisa[index]
      if (!plate) return
      if (!plate.id) {
        try {
          await ElMessageBox.confirm('新记录尚未保存。先保存当前表格的全部修改，再上传文件？', '保存并上传', {
            confirmButtonText: '保存并上传',
            cancelButtonText: '取消',
          })
        } catch {
          return
        }
        if (!this.canEdit || !this.editing || seq !== this.openSeq || this.elisa[index] !== plate || this.saving || this.uploading) return
      }
      const key = this.plateKey(plate, index)
      this.uploading = key
      try {
        if (!plate.id) {
          await this.finishProductWrites()
          if (seq !== this.openSeq || this.row?.id !== orderId) return
          this.saving = true
          try {
            const saved = await saveDetectionProduct(this.payload(orderId))
            if (seq !== this.openSeq || this.row?.id !== orderId || !saved) return
            this.applyProduct(saved)
            plate = this.elisa[index]
          } finally {
            if (seq === this.openSeq) this.saving = false
          }
        }
        if (!plate?.id) throw new Error('板还没保存')
        const plateId = plate.id
        await this.finishProductWrites()
        if (seq !== this.openSeq || this.row?.id !== orderId) return
        const result = await uploadDetectionElisa(plateId, options.file, this.contentVersion)
        if (seq !== this.openSeq || this.row?.id !== orderId) return
        const currentPlate = this.elisa.find((item) => item.id === plateId) || this.elisa[index]
        this.mergePlateFileFields(currentPlate, result?.plate, result?.parse_error || '')
        this.noteVersion(result)
        options.onSuccess?.(result)
        if (result?.parse_error) ElMessage.warning(result.parse_error)
        else ElMessage.success('已上传')
      } catch (error) {
        options.onError?.(error)
        if (seq === this.openSeq) await this.noteSaveError(error, '上传失败')
      } finally {
        if (seq === this.openSeq && this.uploading === key) this.uploading = ''
      }
    },
    async clearElisa(plate) {
      if (!this.canEdit || !this.editing || !plate?.id || this.loading || this.loadFailed || this.saving || this.uploading) return
      const orderId = this.row?.id
      const seq = this.openSeq
      const plateId = plate.id
      try {
        await ElMessageBox.confirm('确定去掉这份 Excel？取消编辑不会恢复文件。', '去掉 Excel', { type: 'warning' })
      } catch {
        return
      }
      if (!this.canEdit || !this.editing || seq !== this.openSeq || this.row?.id !== orderId || this.saving || this.uploading) return
      await this.finishProductWrites()
      if (!this.canEdit || !this.editing || seq !== this.openSeq || this.row?.id !== orderId || this.saving || this.uploading) return
      this.saving = true
      try {
        const result = await clearDetectionElisa(plateId, this.contentVersion)
        if (seq !== this.openSeq || this.row?.id !== orderId) return
        const currentPlate = this.elisa.find((item) => item.id === plateId) || plate
        this.mergePlateFileFields(currentPlate, result?.plate || {}, '')
        this.noteVersion(result)
      } catch (error) {
        if (seq === this.openSeq) await this.noteSaveError(error, '去掉文件失败')
      } finally {
        if (seq === this.openSeq) this.saving = false
      }
    },
    async downloadElisa(plate) {
      if (plate?._fromFile) {
        await this.downloadOrderFile({ id: plate.file_id, original_name: plate.original_name })
        return
      }
      const seq = this.openSeq
      const orderId = this.row?.id
      try {
        const blob = await downloadDetectionElisa(plate.id)
        if (!this.active || !this.modelValue || seq !== this.openSeq || this.row?.id !== orderId) return
        downloadBlob(blob instanceof Blob ? blob : new Blob([blob]), plate.original_name || 'elisa.xlsx')
      } catch (error) {
        if (this.active && this.modelValue && seq === this.openSeq && this.row?.id === orderId) {
          notifyApiError(error, { messages: { default: '下载失败' } })
        }
      }
    },
    sheetOptions(plate) {
      const sheets = plate?.absorbance?.sheets
      return Array.isArray(sheets) ? sheets : []
    },
    currentSheet(plate) {
      const sheets = this.sheetOptions(plate)
      if (!sheets.length) return plate?.absorbance || {}
      return sheets.find((item) => item.index === plate._sheet) || sheets[0]
    },
    hasMatrix(plate) {
      const matrix = this.currentSheet(plate)?.matrix
      return Array.isArray(matrix) && matrix.some((row) => Array.isArray(row) && row.some((value) => value != null && value !== ''))
    },
    cellValue(plate, rowIndex, columnIndex) {
      const matrix = this.currentSheet(plate)?.matrix
      return matrix?.[rowIndex]?.[columnIndex]
    },
    formatOd(value) {
      if (value == null || value === '') return ''
      const number = Number(value)
      if (!Number.isFinite(number)) return ''
      return number.toFixed(4)
    },
    shownDilutions(plate) {
      return displayDilutions(plate?.dilutions, Boolean(plate?._fromFile))
    },
    shownDilution(plate, rowIndex) {
      return this.shownDilutions(plate)[rowIndex] || ''
    },
    wellHeaders(plate) {
      return sheetHeaders(this.currentSheet(plate))
    },
    hasMarks(plate) {
      return this.wellHeaders(plate).some(Boolean)
    },
    plateConclusions(plate) {
      const sheet = this.currentSheet(plate)
      return conclusionRows({
        headers: sheet?.headers,
        matrix: sheet?.matrix,
        positive: Array.isArray(sheet?.positive) ? sheet.positive : plate?.positive,
        dilutions: this.shownDilutions(plate),
      })
    },
    async exportConclusion(plate) {
      const rows = this.plateConclusions(plate)
      if (!rows.length) return
      const name = String(plate?.original_name || 'ELISA结论').replace(/[\\/:*?"<>|]/g, '_')
      try {
        await downloadGeneratedFile(new Blob([conclusionCsv(rows)], { type: 'text/csv;charset=utf-8' }), `${name}-结论.csv`)
      } catch (error) {
        notifyApiError(error, { messages: { default: '结论导出失败' } })
      }
    },
    plateUploadedAt(plate) {
      const direct = String(plate?.created_at || '').trim()
      if (direct) return direct
      const file = (this.row?.files || []).find((item) => String(item?.id) === String(plate?.file_id))
      return String(file?.created_at || '').trim()
    },
    async exportSummary() {
      const plates = this.detectionPlates || []
      if (!plates.length) {
        ElMessage.warning('没有检测板')
        return
      }
      try {
        const XLSX = await import('xlsx')
        const control = this.controlPlate ? this.currentSheet(this.controlPlate) : null
        const strain = this.row?.mouse_strain
        const book = detectionResultBook({
          plates: plates.map((plate) => ({
            original_name: plate?.original_name,
            matrix: this.currentSheet(plate)?.matrix,
            created_at: this.plateUploadedAt(plate),
            positive_overrides: plate?.positive_overrides,
            detect_target: plate?.detect_target,
            mouse_strain: strain,
            threshold: controlNcThreshold(control?.matrix, plate?.detect_target, strain),
          })),
          plateNos: this.row?.plate_nos,
          controls: this.controls,
          target: this.row?.target_name,
        })
        const workbook = XLSX.utils.book_new()
        for (const sheet of book.sheets) {
          XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet(sheet.rows), sheet.name)
        }
        const out = XLSX.write(workbook, { bookType: 'xlsx', type: 'array' })
        await downloadGeneratedFile(
          new Blob([out], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }),
          book.filename,
        )
      } catch (error) {
        notifyApiError(error, { messages: { default: '结论导出失败' } })
      }
    },
    async exportFacsSummary() {
      const plates = this.facsDetectionReads || []
      if (!plates.length) {
        ElMessage.warning('没有检测板')
        return
      }
      try {
        const XLSX = await import('xlsx')
        const book = detectionResultBook({
          plates: plates.map((heat) => ({
            original_name: heat?.original_name,
            matrix: heat?.matrix,
            created_at: this.plateUploadedAt({ file_id: heat?.file_id, created_at: heat?.created_at }),
            positive_overrides: heat?.positive_overrides,
            positive: this.judgedMask(this.heatmapPlate(heat)),
            detect_target: heat?.detect_target,
          })),
          plateNos: this.row?.plate_nos,
          controls: this.controls,
          threshold: FACS_POSITIVE_THRESHOLD,
          target: this.row?.target_name,
          facs: true,
        })
        const workbook = XLSX.utils.book_new()
        for (const sheet of book.sheets) {
          XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet(sheet.rows), sheet.name)
        }
        const out = XLSX.write(workbook, { bookType: 'xlsx', type: 'array' })
        await downloadGeneratedFile(
          new Blob([out], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }),
          book.filename,
        )
      } catch (error) {
        notifyApiError(error, { messages: { default: '结论导出失败' } })
      }
    },
    plateRef(plate) {
      if (plate?._orderBoard) return { kind: 'order', id: this.row?.id }
      if (plate?._heatmap) return { kind: 'product', id: plate.file_id }
      if (plate?._facs) return { kind: 'facs', id: plate.id }
      if (plate?._fromFile) return { kind: 'product', id: plate.file_id }
      if (plate?.id) return { kind: 'elisa', id: plate.id }
      return null
    },
    samePlate(plate, drag) {
      const ref = drag?.ref || this.plateRef(drag)
      const current = this.plateRef(plate)
      return Boolean(ref && current && ref.kind === current.kind && ref.id === current.id)
    },
    isFacsControl(heat) {
      if (!heat) return false
      if (String(heat.original_name || '').includes('对照板')) return true
      return String(this.pairedImage(heat)?.original_name || '').includes('对照板')
    },
    pairedImage(heat) {
      const key = platePairKey(heat?.original_name)
      if (!key) return null
      return (this.previewFiles || []).find((file) => this.isImage(file) && platePairKey(file.original_name) === key) || null
    },
    facsPlateLabel(heat) {
      const image = this.pairedImage(heat)
      if (image && !this.facsImageFailed[image.id]) return image.original_name || heat?.original_name || ''
      return heat?.original_name || ''
    },
    facsViewMode(heat) {
      if (!heat) return 'empty'
      const image = this.pairedImage(heat)
      if (!image || this.facsImageFailed[image.id]) return 'grid'
      if (this.facsImageUrls[image.id]) return 'image'
      return 'loading'
    },
    facsImageUrl(image) {
      return image ? this.facsImageUrls[image.id] || '' : ''
    },
    facsGridStyle(imageId) {
      const box = this.facsPlateBoxes[imageId]
      if (!box) return { visibility: 'hidden' }
      return {
        top: `${box.top}%`,
        left: `${box.left}%`,
        width: `${box.width}%`,
        height: `${box.height}%`,
      }
    },
    facsMarkStyle(imageId) {
      const box = this.facsPlateBoxes[imageId]
      if (!box) return { visibility: 'hidden' }
      return controlMarkStyle(box) || { visibility: 'hidden' }
    },
    isActiveFacs(file) {
      const plates = this.facsDetectionReads || []
      if (!file || !plates.length) return false
      const keys = plates.map((item) => `h-${item.file_id}`)
      const current = keys.includes(this.facsActiveKey) ? this.facsActiveKey : keys[0]
      return `h-${file.file_id}` === current
    },
    selectFacs(file) {
      if (!file) return
      this.facsActiveKey = `h-${file.file_id}`
    },
    onFacsImageLoad(event, imageId) {
      const box = measurePlateGrid(event?.target) || FACS_GRID_FALLBACK
      this.facsPlateBoxes = { ...this.facsPlateBoxes, [imageId]: box }
    },
    measureVisibleFacsImages() {
      const nodes = this.$el?.querySelectorAll?.('.facs-plate img') || []
      nodes.forEach((img) => {
        if (!img.complete || !img.naturalWidth) return
        const imageId = Number(img.dataset.imageId)
        if (!imageId || this.facsPlateBoxes[imageId]) return
        this.onFacsImageLoad({ target: img }, imageId)
      })
    },
    onFacsGridMove(event, heat) {
      if (!this.wellDrag || !heat) return
      const cell = event.target?.closest?.('.facs-well')
      if (!cell || !event.currentTarget?.contains(cell)) return
      const row = Number(cell.dataset.row)
      const column = Number(cell.dataset.col)
      if (!Number.isInteger(row) || !Number.isInteger(column)) return
      this.onWellMouseEnter(this.heatmapPlate(heat), row, column)
    },
    revokeFacsImages() {
      for (const url of Object.values(this.facsImageUrls || {})) {
        if (url) URL.revokeObjectURL(url)
      }
      this.facsImageUrls = {}
      this.facsPlateBoxes = {}
      this.facsImageFailed = {}
      this._facsImageGen = (this._facsImageGen || 0) + 1
      this._facsImageJobs = new Map()
    },
    ensureFacsImages() {
      if (!this.embedded) return
      const gen = this._facsImageGen || 0
      const openSeq = this.openSeq
      const orderId = this.row?.id
      const images = []
      const seen = new Set()
      for (const heat of this.facsReads || []) {
        const image = this.pairedImage(heat)
        if (!image?.id || seen.has(image.id)) continue
        seen.add(image.id)
        images.push(image)
      }
      const keep = {}
      for (const image of images) {
        if (this.facsImageUrls[image.id]) keep[image.id] = this.facsImageUrls[image.id]
      }
      let dropped = false
      for (const [id, url] of Object.entries(this.facsImageUrls || {})) {
        if (keep[id]) continue
        if (url) URL.revokeObjectURL(url)
        dropped = true
      }
      if (dropped || Object.keys(keep).length !== Object.keys(this.facsImageUrls || {}).length) {
        this.facsImageUrls = keep
      }
      if (!this._facsImageJobs) this._facsImageJobs = new Map()
      for (const image of images) {
        if (keep[image.id] || this.facsImageFailed[image.id] || this._facsImageJobs.has(image.id)) continue
        const token = {}
        this._facsImageJobs.set(image.id, token)
        fetchFileBlob(detectionFilePreviewUrl(image.id)).then((blob) => {
          if (this._facsImageJobs.get(image.id) === token) this._facsImageJobs.delete(image.id)
          if (!this.active || gen !== (this._facsImageGen || 0) || this.openSeq !== openSeq || this.row?.id !== orderId) return
          if (!(this.facsReads || []).some((heat) => this.pairedImage(heat)?.id === image.id)) return
          const body = blob instanceof Blob ? blob : new Blob([blob])
          const url = URL.createObjectURL(body)
          if (!this.active || gen !== (this._facsImageGen || 0) || this.openSeq !== openSeq || this.row?.id !== orderId) {
            URL.revokeObjectURL(url)
            return
          }
          const previous = this.facsImageUrls[image.id]
          if (previous) URL.revokeObjectURL(previous)
          this.facsImageUrls = { ...this.facsImageUrls, [image.id]: url }
          this.$nextTick(() => this.measureVisibleFacsImages())
        }).catch(() => {
          if (this._facsImageJobs.get(image.id) === token) this._facsImageJobs.delete(image.id)
          if (!this.active || gen !== (this._facsImageGen || 0) || this.openSeq !== openSeq || this.row?.id !== orderId) return
          this.facsImageFailed = { ...this.facsImageFailed, [image.id]: true }
        })
      }
    },
    heatmapPlate(file) {
      return {
        _heatmap: true,
        file_id: file?.file_id,
        positive: file?.positive,
        positive_overrides: file?.positive_overrides,
        original_name: file?.original_name,
      }
    },
    facsWellPlate(heat) {
      if (!heat?.file_id) return null
      return {
        _heatmap: true,
        file_id: heat.file_id,
        id: `file-${heat.file_id}`,
        well_total: heat.well_total ?? null,
        original_name: heat.original_name || '',
      }
    },
    productFileWellTotal(result, fileId) {
      const heat = (result?.facs_reads || []).find((item) => item.file_id === fileId)
      if (heat && Object.prototype.hasOwnProperty.call(heat, 'well_total')) return heat.well_total
      return (result?.elisa_reads || []).find((item) => item.file_id === fileId)?.well_total
    },
    facsPlate(file) {
      return {
        _facs: true,
        id: file?.id,
        positive: file?.positive,
        positive_overrides: file?.positive_overrides,
        original_name: file?.original_name,
      }
    },
    facsHasMatrix(file) {
      return Array.isArray(file?.matrix) && file.matrix.some((row) => Array.isArray(row) && row.some((value) => value != null && value !== ''))
    },
    facsCell(file, rowIndex, columnIndex) {
      return file?.matrix?.[rowIndex]?.[columnIndex]
    },
    formatFacs(value) {
      if (value == null || value === '') return ''
      const number = Number(value)
      if (!Number.isFinite(number)) return ''
      return String(Math.round(number * 10) / 10)
    },
    ruleMask(plate) {
      if (plate?._facs || plate?._heatmap) return Array.isArray(plate.positive) ? plate.positive : null
      const sheet = this.currentSheet(plate)
      const control = this.controlPlate ? this.currentSheet(this.controlPlate) : null
      return positiveMask(sheet?.matrix, controlNcThreshold(control?.matrix, plate?.detect_target, this.row?.mouse_strain))
    },
    judgedMask(plate) {
      if (!plate) return null
      return resolvedMask(this.ruleMask(plate), plate.positive_overrides)
    },
    clearWellDrag() {
      this.finishWellDrag(false)
    },
    finishWellDrag(commit) {
      if (typeof document !== 'undefined' && this._onWellMouseUp) {
        document.removeEventListener('mouseup', this._onWellMouseUp)
      }
      const drag = this.wellDrag
      this.wellDrag = null
      if (commit && drag) this.commitWellRect(drag)
    },
    onWellMouseDown(event, plate, rowIndex, columnIndex) {
      if (!this.embedded || !this.canEdit || this.wellSaving || event.button !== 0) return
      const ref = this.plateRef(plate)
      if (!ref?.id) return
      this.wellDrag = {
        ref,
        startRow: rowIndex,
        startCol: columnIndex,
        endRow: rowIndex,
        endCol: columnIndex,
        applyPositive: !this.embeddedPositive(plate, rowIndex, columnIndex),
      }
      if (typeof document !== 'undefined' && this._onWellMouseUp) {
        document.addEventListener('mouseup', this._onWellMouseUp)
      }
    },
    onWellMouseEnter(plate, rowIndex, columnIndex) {
      const drag = this.wellDrag
      if (!drag || !this.samePlate(plate, drag)) return
      drag.endRow = rowIndex
      drag.endCol = columnIndex
    },
    plateByRef(ref) {
      if (!ref) return null
      if (ref.kind === 'order') return this.orderFacsPlate
      if (ref.kind === 'facs') {
        const file = (this.facsFiles || []).find((item) => item.id === ref.id)
        return file ? this.facsPlate(file) : null
      }
      if (ref.kind === 'product') {
        const heat = (this.facsReads || []).find((item) => item.file_id === ref.id)
        if (heat) return this.heatmapPlate(heat)
        return (this.displayPlates || []).find((plate) => plate?._fromFile && plate.file_id === ref.id) || null
      }
      return (this.elisa || []).find((plate) => plate.id === ref.id) || null
    },
    writeOverrides(ref, wells) {
      const stored = wells && Object.keys(wells).length ? wells : null
      if (ref.kind === 'order') {
        this.facsBoardOverrides = stored
        return
      }
      if (ref.kind === 'facs') {
        const file = (this.facsFiles || []).find((item) => item.id === ref.id)
        if (file) file.positive_overrides = stored
        return
      }
      if (ref.kind === 'product') {
        const found = (this.elisaReads || []).find((item) => item.file_id === ref.id)
        if (found) found.positive_overrides = stored
        const heat = (this.facsReads || []).find((item) => item.file_id === ref.id)
        if (heat) heat.positive_overrides = stored
        return
      }
      const plate = (this.elisa || []).find((item) => item.id === ref.id)
      if (plate) plate.positive_overrides = stored
    },
    async commitWellRect(drag) {
      const plate = this.plateByRef(drag.ref)
      if (!plate || !this.embedded || !this.canEdit || !this.row?.id) return
      const r0 = Math.min(drag.startRow, drag.endRow)
      const r1 = Math.max(drag.startRow, drag.endRow)
      const c0 = Math.min(drag.startCol, drag.endCol)
      const c1 = Math.max(drag.startCol, drag.endCol)
      const previous = readOverrides(plate.positive_overrides)
      const next = mergeWellOverrides(this.ruleMask(plate), previous, r0, c0, r1, c1, drag.applyPositive)
      if (JSON.stringify(next) === JSON.stringify(previous)) return
      this.writeOverrides(drag.ref, next)
      const seq = this.openSeq
      const orderId = this.row.id
      await this.finishProductWrites()
      if (!this.active || seq !== this.openSeq || this.row?.id !== orderId) {
        this.writeOverrides(drag.ref, previous)
        return
      }
      this.wellSaving = true
      try {
        const result = await this.enqueueProductWrite(() => saveDetectionWellOverrides({
          id: drag.ref.id,
          kind: drag.ref.kind,
          wells: next,
          content_version: this.contentVersion || undefined,
        }))
        if (!this.active || seq !== this.openSeq || this.row?.id !== orderId) return
        this.noteVersion(result)
        this.facsBoardOverrides = result?.facs_positive_overrides || null
        const heat = drag.ref.kind === 'product'
          ? (result?.facs_reads || []).find((item) => item.file_id === drag.ref.id)
          : null
        this.writeOverrides(drag.ref, readOverrides(
          drag.ref.kind === 'order'
            ? result?.facs_positive_overrides
            : drag.ref.kind === 'product'
              ? (heat ? heat.positive_overrides : (result?.elisa_reads || []).find((item) => item.file_id === drag.ref.id)?.positive_overrides)
              : drag.ref.kind === 'facs'
                ? (result?.facs_files || []).find((item) => item.id === drag.ref.id)?.positive_overrides
                : (result?.elisa || []).find((item) => item.id === drag.ref.id)?.positive_overrides,
        ))
      } catch (error) {
        if (this.active && seq === this.openSeq && this.row?.id === orderId) {
          this.writeOverrides(drag.ref, previous)
          await this.noteSaveError(error, '阳性孔没有保存')
        }
      } finally {
        if (seq === this.openSeq) this.wellSaving = false
      }
    },
    isPositive(plate, rowIndex, columnIndex) {
      const sheet = this.currentSheet(plate)
      const mask = sheet && Array.isArray(sheet.positive) ? sheet.positive : plate?.positive
      return Boolean(mask?.[rowIndex]?.[columnIndex])
    },
    embeddedPositive(plate, rowIndex, columnIndex) {
      const drag = this.wellDrag
      if (drag && this.samePlate(plate, drag)) {
        const r0 = Math.min(drag.startRow, drag.endRow)
        const r1 = Math.max(drag.startRow, drag.endRow)
        const c0 = Math.min(drag.startCol, drag.endCol)
        const c1 = Math.max(drag.startCol, drag.endCol)
        if (rowIndex >= r0 && rowIndex <= r1 && columnIndex >= c0 && columnIndex <= c1) return drag.applyPositive
      }
      return Boolean(this.judgedMask(plate)?.[rowIndex]?.[columnIndex])
    },
    async uploadFacs(options) {
      if (!this.canEdit || !this.editing || !this.row?.id || this.loading || this.loadFailed || this.saving || this.uploading) return
      const orderId = this.row?.id
      const seq = this.openSeq
      await this.finishProductWrites()
      if (!this.canEdit || !this.editing || seq !== this.openSeq || this.row?.id !== orderId || this.saving || this.uploading) return
      this.uploading = 'facs'
      try {
        const result = await uploadDetectionFacs(orderId, options.file, this.contentVersion)
        if (seq !== this.openSeq || this.row?.id !== orderId) return
        if (result?.file) this.facsFiles.push(result.file)
        this.facsBoardOverrides = null
        this.noteVersion(result)
        options.onSuccess?.(result)
        ElMessage.success('已上传')
      } catch (error) {
        options.onError?.(error)
        if (seq === this.openSeq) await this.noteSaveError(error, '上传失败')
      } finally {
        if (seq === this.openSeq && this.uploading === 'facs') this.uploading = ''
      }
    },
    isImage(file) {
      const mime = String(file?.mime_type || '').toLowerCase()
      const name = String(file?.original_name || '')
      if (/\.tiff?$/i.test(name) || mime === 'image/tiff' || mime === 'image/x-tiff') return false
      return mime.startsWith('image/') || /\.(png|jpe?g|gif|webp)$/i.test(name)
    },
    async viewFacs(file) {
      const seq = this.openSeq
      const previewSeq = (this.previewSeq || 0) + 1
      this.previewSeq = previewSeq
      const orderId = this.row?.id
      try {
        const blob = await downloadDetectionFacs(file.id, this.isImage(file))
        if (!this.active || seq !== this.openSeq || previewSeq !== this.previewSeq || !this.modelValue || this.row?.id !== orderId) return
        const body = blob instanceof Blob ? blob : new Blob([blob])
        if (!this.isImage(file)) {
          downloadBlob(body, file.original_name || 'facs')
          return
        }
        this.clearPreview()
        this.previewFileId = file.id
        this.previewName = file.original_name || 'facs'
        this.previewUrl = URL.createObjectURL(body)
        this.previewVisible = true
      } catch (error) {
        if (this.active && seq === this.openSeq && previewSeq === this.previewSeq && this.modelValue && this.row?.id === orderId) {
          notifyApiError(error, { messages: { default: '查看失败' } })
        }
      }
    },
    canOnlinePreview(file) {
      return ONLINE_PREVIEW_EXTS.has(extensionOf(file?.original_name))
    },
    orderFilePreviewUrl(file) {
      return detectionFilePreviewUrl(file.id)
    },
    async downloadPreview() {
      const id = this.previewFileId
      if (!id) return
      try {
        const blob = await downloadDetectionFacs(id)
        if (id === this.previewFileId) downloadBlob(blob, this.previewName || 'facs')
      } catch (error) {
        notifyApiError(error, { messages: { default: '下载失败' } })
      }
    },
    clearPreview() {
      if (this.previewUrl) URL.revokeObjectURL(this.previewUrl)
      this.previewUrl = ''
      this.previewFileId = null
      this.previewName = ''
      this.onlineOrderFile = null
    },
    async removeFacs(file) {
      if (!this.canEdit || !this.editing || this.saving || this.uploading) return
      const orderId = this.row?.id
      const seq = this.openSeq
      try {
        await ElMessageBox.confirm(`删除 ${file.original_name}？`, '删除结果', { type: 'warning' })
      } catch {
        return
      }
      if (!this.canEdit || !this.editing || seq !== this.openSeq || this.row?.id !== orderId || this.saving || this.uploading) return
      await this.finishProductWrites()
      if (!this.canEdit || !this.editing || seq !== this.openSeq || this.row?.id !== orderId || this.saving || this.uploading) return
      this.saving = true
      try {
        const removed = await deleteDetectionFacs(file.id, this.contentVersion)
        if (seq !== this.openSeq || this.row?.id !== orderId) return
        this.facsFiles = this.facsFiles.filter((item) => item.id !== file.id)
        this.noteVersion(removed)
      } catch (error) {
        if (seq === this.openSeq) await this.noteSaveError(error, '删除失败')
      } finally {
        if (seq === this.openSeq) this.saving = false
      }
    },
  },
}
</script>

<style scoped>
:global(.el-drawer.product-drawer .el-drawer__header) {
  margin-bottom: 0;
  padding: 12px 16px 8px;
}

:global(.el-drawer.product-drawer .el-drawer__body) {
  padding: 4px 16px 16px;
}

.drawer-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
}

.drawer-heading {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  overflow-wrap: anywhere;
}

.drawer-title {
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 16px;
  font-weight: 650;
  line-height: 1.3;
}

.drawer-header-meta {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.drawer-close {
  flex-shrink: 0;
  width: 28px;
  height: 28px;
  margin: -2px 0 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--el-text-color-secondary);
  font-size: 20px;
  line-height: 1;
  cursor: pointer;
}

.drawer-close:hover {
  color: var(--el-text-color-primary);
}

.product-drawer-toolbar {
  position: sticky;
  top: -4px;
  z-index: 3;
  padding-block: 4px 8px;
  background: var(--el-bg-color);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.product-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 20px;
  margin: 0 0 8px;
  padding: 8px 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-fill-color-blank);
}

.product-fact {
  display: flex;
  gap: 8px;
  align-items: baseline;
  min-width: 0;
  max-width: 100%;
}

.product-fact-label {
  flex: none;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.product-embedded {
  margin: 4px 0 12px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.product-files {
  --product-file-card-w: 160px;
  --product-file-card-h: 151px;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin: 0 0 12px;
}

.product-titer-upload {
  flex: 0 0 var(--product-file-card-w);
  width: var(--product-file-card-w);
}

.product-titer-upload :deep(.el-upload-dragger) {
  box-sizing: border-box;
  width: var(--product-file-card-w);
  height: var(--product-file-card-h);
  padding: 6px 4px;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border: 1px dashed var(--el-border-color);
  border-radius: 10px;
  background: var(--el-fill-color-lighter);
}

.product-titer-upload :deep(.el-upload-dragger:hover) {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.dragger-wrapper {
  width: 100%;
  max-width: 100%;
  box-sizing: border-box;
  padding: 0 2px;
  text-align: center;
}

.upload-icon {
  margin-bottom: 6px;
  color: var(--el-color-primary-light-5);
  font-size: 32px;
}

.product-titer-upload :deep(.el-upload__text) {
  color: var(--el-text-color-regular);
  font-size: 13px;
  line-height: 1.3;
  white-space: nowrap;
}

.product-titer-upload :deep(.el-upload__text em) {
  color: var(--el-color-primary);
  font-style: normal;
  font-weight: 500;
}

.product-titer-upload :deep(.el-upload__tip) {
  margin-top: 4px;
  color: var(--el-text-color-secondary);
  font-size: 11px;
  line-height: 1.3;
  white-space: nowrap;
}

.product-file-preview {
  flex: 1;
  min-width: 0;
  margin-top: 0;
}

.product-file-preview-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 8px;
  color: var(--el-text-color-primary);
  font-size: 15px;
  font-weight: 650;
}

.product-file-preview-title .title-text {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.product-file-preview-title .el-icon {
  color: var(--el-color-primary);
}

.product-file-preview-title small {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  font-weight: 400;
}

.custom-file-badge {
  min-width: 22px;
  height: 22px;
  padding: 0 8px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 10px;
  background: var(--el-fill-color);
  color: var(--el-text-color-secondary);
  font-size: 13px;
  font-weight: 650;
  line-height: 20px;
  text-align: center;
}

.product-file-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.product-file-card {
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
  width: var(--product-file-card-w);
  height: var(--product-file-card-h);
  padding: 0;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-bg-color);
  color: inherit;
  font: inherit;
  text-align: left;
  appearance: none;
  cursor: pointer;
}

.product-file-card:hover {
  border-color: var(--el-color-primary);
}

.file-preview-area {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  height: 88px;
  background: var(--el-fill-color-light);
}

.file-icon-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.type-icon {
  color: var(--el-text-color-secondary);
  font-size: 36px;
}

.type-icon.excel-color { color: #217346; }
.type-icon.word-color { color: #2b579a; }
.type-icon.ppt-color { color: #d24726; }
.type-icon.pdf-color { color: #b30b00; }
.type-icon.zip-color { color: var(--el-color-warning); }

.ext-tag {
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--el-color-info);
  color: #fff;
  font-size: 12px;
  font-weight: 650;
}

.file-info-area {
  padding: 8px 10px 10px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.file-name-text {
  overflow: hidden;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 500;
  line-height: 20px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-meta-text {
  margin-top: 4px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 18px;
}

.product-file-empty {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.product-title {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 0;
  overflow-wrap: anywhere;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 650;
  line-height: 1.3;
}

.product-title::before {
  flex-shrink: 0;
  width: 3px;
  height: 13px;
  background: var(--el-color-primary);
  border-radius: 2px;
  content: '';
}

.product-hint,
.empty-line,
.file-name,
.parse-note,
.product-meta {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  overflow-wrap: anywhere;
}

p.product-hint {
  margin: 0 0 8px;
}

.product-toolbar,
.section-head,
.plate-fields,
.facs-row,
.sheet-switch {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.product-edit-actions {
  display: inline-flex;
  flex: none;
  align-items: center;
  margin-left: auto;
}

.product-load-error {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin: 4px 0 8px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.product-load-error p {
  margin: 0;
}

.product-toolbar,
.section-head {
  flex-wrap: wrap;
  justify-content: space-between;
  margin-bottom: 8px;
}

.section-head h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 650;
}

.section-head .section-add {
  margin-left: auto;
}

.product-pair {
  display: grid;
  grid-template-columns: minmax(0, 1.75fr) minmax(0, 1fr);
  gap: 16px;
}

.product-body {
  container-type: inline-size;
}

.product-pair > section {
  min-width: 0;
}

.assay-block {
  margin-top: 16px;
}

.plate-fields {
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.plate-fields label {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  min-width: 0;
  max-width: 100%;
  color: var(--el-text-color-regular);
  font-size: 13px;
}

.plate-fields :deep(.el-button) {
  flex: none;
}

.plate-fields .el-input {
  width: 160px;
}

.file-name,
.parse-note,
.empty-line {
  margin: 4px 0 8px;
}

.od-wrap {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.od-grid {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
  overflow-x: auto;
}

.od-row {
  display: grid;
  grid-template-columns: 22px repeat(12, minmax(52px, 1fr));
  gap: 1px;
}

.od-head,
.od-label,
.dilution-title {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 22px;
  text-align: center;
}

.control-mark-row,
.detection-mark-row {
  height: 22px;
  margin: 0;
}

.control-mark {
  box-sizing: border-box;
  height: 22px;
  min-width: 0;
  padding: 0 1px;
  overflow: hidden;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  background: var(--el-color-info-light-9);
  color: var(--el-text-color-regular);
  font-size: 11px;
  font-weight: 600;
  line-height: 20px;
  text-align: center;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.control-mark.is-stack {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0;
  padding: 0;
  font-size: 10px;
  line-height: 10px;
}

.control-mark-tag {
  min-width: 0;
}

.control-mark.is-stack .control-mark-tag {
  font-size: 10px;
  line-height: 10px;
}

.detection-mark-row {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 22px;
  text-align: center;
}

.detection-mark-row > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.od-cell {
  box-sizing: border-box;
  height: 22px;
  padding: 0 2px;
  overflow: hidden;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 2px;
  color: var(--el-text-color-primary);
  font-size: 11px;
  line-height: 20px;
  text-align: center;
}

.od-grid.has-data .od-cell:not(:empty) {
  background: var(--el-fill-color-light);
}

.od-grid.has-data .od-cell.is-positive {
  background: var(--el-color-danger-light-8);
  color: var(--el-color-danger);
  font-weight: 600;
}

.od-grid.is-plain .od-cell,
.od-grid.is-plain.has-data .od-cell:not(:empty) {
  background: var(--el-bg-color);
  color: var(--el-text-color-primary);
  font-weight: 400;
}

.od-grid.is-plain .od-cell.is-positive,
.od-grid.is-plain.has-data .od-cell.is-positive:not(:empty) {
  background: var(--el-color-danger-light-8);
  color: var(--el-color-danger);
  font-weight: 600;
}

.od-grid.is-markable .od-cell {
  cursor: pointer;
  user-select: none;
}

.facs-block + .facs-block {
  margin-top: 8px;
}

.dilution-col {
  display: flex;
  flex-direction: column;
  gap: 1px;
  width: 96px;
}

.dilution-col .el-input {
  height: 22px;
}

.readonly-dilution {
  height: 22px;
  overflow: hidden;
  color: var(--el-text-color-primary);
  font-size: 12px;
  line-height: 22px;
  text-align: center;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.assay-title-switch {
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 650;
  line-height: 32px;
}

.sheet-switch button {
  padding: 2px 8px;
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
  background: transparent;
  color: var(--el-text-color-regular);
  cursor: pointer;
  font-size: 12px;
}

.sheet-switch button.active {
  border-color: var(--el-color-primary);
  color: var(--el-color-primary);
}

.plate-conclusion {
  margin-top: 12px;
}

.sheet-switch {
  margin-bottom: 6px;
}

.facs-row {
  justify-content: space-between;
  align-items: flex-start;
  margin-top: 4px;
  font-size: 13px;
}

.facs-row > .drawer-readonly {
  min-width: 0;
}

.facs-actions {
  display: inline-flex;
  flex: none;
  gap: 8px;
  align-items: center;
}

.facs-preview {
  display: block;
  max-width: 100%;
  max-height: 70vh;
  margin: 0 auto;
}

.product-top,
.plate-pair {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}

.plate-pair {
  grid-template-rows: auto auto auto;
  column-gap: 12px;
  row-gap: 0;
  align-items: stretch;
}

.plate-pair > .plate-card {
  display: grid;
  grid-template-rows: subgrid;
  grid-row: span 3;
  row-gap: 0;
  min-width: 0;
  padding: 0;
}

.plate-pair > .plate-card > .section-head {
  margin-bottom: 0;
  padding: 12px 12px 8px;
}

.plate-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 0 12px;
}

.plate-pair > .plate-card > .od-grid,
.plate-pair > .plate-card > .plate-grid-slot,
.plate-pair > .plate-card > .facs-plate-slot {
  min-width: 0;
  padding: 0 12px 12px;
  overflow-x: hidden;
}

.facs-plate {
  position: relative;
  width: 100%;
}

.facs-plate img {
  display: block;
  width: 100%;
  height: auto;
  pointer-events: none;
  user-select: none;
}

.facs-control-marks {
  position: absolute;
  z-index: 2;
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  pointer-events: none;
}

.facs-control-marks .control-mark {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  font-size: 10px;
  line-height: 1.1;
}

.facs-control-marks .control-mark.is-stack {
  flex-direction: column;
  padding: 0;
  font-size: 7px;
  line-height: 7px;
}

.facs-control-marks .control-mark.is-stack .control-mark-tag {
  font-size: 7px;
  line-height: 7px;
}

.facs-well-grid {
  position: absolute;
  z-index: 1;
  display: flex;
  flex-direction: column;
  user-select: none;
}

.facs-well-row {
  display: flex;
  flex: 1;
  min-height: 0;
}

.facs-well {
  position: relative;
  flex: 1;
  min-width: 0;
  overflow: hidden;
  background: transparent;
}

.facs-plate.is-markable .facs-well {
  cursor: pointer;
}

.facs-plate.is-markable .facs-well:hover {
  background: rgba(240, 59, 59, 0.12);
}

.facs-check {
  position: absolute;
  top: 1px;
  right: 1px;
  width: 26px;
  height: 26px;
  pointer-events: none;
  line-height: 0;
}

.facs-check svg {
  display: block;
  width: 26px;
  height: 26px;
}

.facs-check path {
  fill: none;
  stroke: #6D28D9;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.product-top {
  margin-bottom: 12px;
  align-items: stretch;
}

.product-top > .product-card {
  align-self: stretch;
  box-sizing: border-box;
  height: auto;
}

.product-card {
  min-width: 0;
  padding: 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-bg-color);
}

.product-card .product-pair {
  grid-template-columns: minmax(0, 1fr);
}

.product-card-title {
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 650;
}

.detect-info-title {
  margin-bottom: 10px;
}

.detect-target-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  min-width: 0;
}

.detect-target-label {
  flex: none;
  color: var(--el-text-color-regular);
  font-size: 13px;
  line-height: 24px;
  white-space: nowrap;
}

.detect-target-row :deep(.el-input) {
  flex: 1;
  min-width: 0;
}

.detect-target-text {
  flex: 1;
  min-width: 0;
}

.product-card-sub {
  margin: 4px 0 10px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.5;
}

.product-file-row {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.product-file-list {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.product-file-line {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.product-file-list .product-file-card {
  display: flex;
  flex: 1;
  flex-direction: row;
  align-items: baseline;
  gap: 8px;
  width: auto;
  height: auto;
  min-width: 0;
  padding: 4px 0;
  border: 0;
  background: transparent;
}

.product-file-list .product-file-card:hover {
  border-color: transparent;
}

.product-file-list .file-name-text {
  flex: 1;
}

.product-file-list .file-meta-text {
  flex: none;
  margin-top: 0;
}

.parsed-tag,
.fixed-tag,
.well-badge {
  flex: none;
  padding: 0 8px;
  border-radius: 10px;
  font-size: 12px;
  font-weight: 500;
  line-height: 20px;
}

.parsed-tag {
  background: var(--el-color-success-light-9);
  color: var(--el-color-success);
}

.fixed-tag {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
}

.well-badge {
  margin-left: auto;
  border: 1px solid var(--el-border-color);
  color: var(--el-text-color-secondary);
}

.well-total {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  cursor: text;
}

.well-total-input {
  width: 4ch;
  margin: 0;
  padding: 0;
  border: 0;
  outline: none;
  background: transparent;
  color: inherit;
  font: inherit;
  line-height: inherit;
  text-align: right;
}

.assay-head {
  margin-top: 4px;
  justify-content: flex-start;
}

.assay-head-main {
  flex: 1;
  min-width: 0;
}

.assay-title-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: flex-end;
}

.result-plate-tabs {
  display: inline-flex;
  flex-wrap: wrap;
  max-width: 100%;
  border: 1px solid var(--el-border-color-light);
  border-bottom: none;
  border-radius: 4px 4px 0 0;
  background: var(--el-fill-color-light);
}

.result-plate-tabs button {
  height: 32px;
  margin: 0;
  padding: 0 16px;
  border: 0;
  border-left: 1px solid var(--el-border-color-light);
  border-bottom: 1px solid var(--el-border-color-light);
  background: transparent;
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 500;
  line-height: 32px;
  cursor: pointer;
}

.result-plate-tabs button:first-child {
  border-left: 0;
}

.result-plate-tabs button.active {
  border-bottom-color: var(--el-bg-color);
  background: var(--el-bg-color);
  color: var(--el-color-primary);
  font-weight: 600;
}

.result-plate-tabs button:hover {
  color: var(--el-color-primary);
}

.result-kind-switch {
  display: inline-flex;
  gap: 8px;
  align-items: center;
}

.result-kind-switch button {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--el-text-color-secondary);
  font: inherit;
  font-weight: 650;
  cursor: pointer;
}

.result-kind-switch button.active {
  color: var(--el-color-primary);
}

.plate-add {
  padding: 2px 8px;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  background: transparent;
  color: var(--el-text-color-regular);
  font-size: 12px;
  line-height: 20px;
  cursor: pointer;
}

.plate-add:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.plate-card .section-head h3 {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.plate-card .od-row {
  grid-template-columns: 18px repeat(12, minmax(0, 1fr));
}

.plate-card .od-row > span {
  min-width: 0;
}

.summary-block {
  margin-top: 16px;
  max-width: 100%;
}

.summary-sheet-wrap {
  max-width: 100%;
  overflow-x: auto;
}

.summary-sheet {
  width: max-content;
  margin-right: auto;
  border-collapse: collapse;
  background: var(--el-bg-color);
  color: var(--el-text-color-regular);
  font-size: 12px;
  text-align: left;
}

.summary-sheet th,
.summary-sheet td {
  padding: 6px 10px;
  border: 1px solid var(--el-border-color-lighter);
  font-weight: 400;
  text-align: left;
  white-space: nowrap;
}

.summary-sheet tr:first-child th,
.summary-sheet tr:first-child td {
  background: var(--el-fill-color-light);
  color: var(--el-text-color-primary);
  font-weight: 500;
}

.summary-block .product-card-sub {
  margin-bottom: 0;
}

.product-card .product-pair > section {
  overflow-x: auto;
}

@container (max-width: 1320px) {
  .product-pair {
    grid-template-columns: minmax(0, 1fr);
  }

  .product-top,
  .plate-pair {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }
}
.product-online-preview-stage {
  height: min(72vh, 760px);
  overflow: hidden;
  border-radius: 6px;
}
</style>
