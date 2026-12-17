<template>
  <div
    ref="wrap"
    class="workbench-data-table"
    :class="{ 'is-column-moving': Boolean(drag), 'has-row-expand': hasRowExpand, 'is-dock-hscroll': dockHorizontalBar && hscrollFrame }"
  >
    <el-table
      ref="table"
      v-bind="tableAttrs"
      :header-cell-class-name="headerCellClassName"
      @header-click="onHeaderClick"
      @header-dragend="onHeaderDragEnd"
    >
      <el-table-column
        v-if="selectable"
        type="selection"
        width="46"
        align="center"
        fixed="left"
        :resizable="false"
      />
      <el-table-column
        v-if="hasRowExpand"
        column-key="__wb_expand_trigger"
        width="36"
        align="center"
        fixed="left"
        class-name="wb-expand-trigger-col"
        :resizable="false"
      >
        <template #default="scope">
          <div
            v-if="canExpandRow(scope.row, scope.$index)"
            class="wb-expand-cell"
            @mousedown.stop="onExpandAreaMouseDown"
            @click.stop
            @dblclick.stop
          >
            <button
              type="button"
              class="wb-expand-btn"
              :class="{ 'is-expanded': isRowExpanded(scope.row) }"
              :aria-expanded="isRowExpanded(scope.row)"
              :aria-label="expandTriggerLabel(scope.row, isRowExpanded(scope.row))"
              :title="expandTriggerLabel(scope.row, isRowExpanded(scope.row))"
              @click.stop="onExpandTriggerClick(scope.row, $event)"
            >
              <el-icon class="wb-expand-icon"><ArrowRight /></el-icon>
            </button>
          </div>
        </template>
      </el-table-column>
      <el-table-column
        v-if="hasRowExpand"
        type="expand"
        width="1"
        class-name="wb-row-expand-col"
        :resizable="false"
      >
        <template #default="scope">
          <div
            class="wb-row-expand"
            @mousedown.stop="onExpandAreaMouseDown"
            @click.stop
            @dblclick.stop
          >
            <slot name="expand" v-bind="scope" />
          </div>
        </template>
      </el-table-column>
      <el-table-column
        v-for="col in displayColumns"
        :key="col.key"
        :column-key="col.key"
        :prop="col.prop"
        :label="col.label"
        :width="columnWidth(col)"
        :min-width="col.minWidth"
        :align="col.align || 'center'"
        :class-name="[col.className, columnTextClass(columnColors[col.key])].filter(Boolean).join(' ')"
        :fixed="col.fixed"
        :resizable="col.key !== 'actions' && col.resizable !== false"
        :show-overflow-tooltip="col.keepLineBreaks ? false : col.showOverflowTooltip"
      >
        <template #header>
          <div
            class="wb-col-hd"
            :class="{ 'is-movable': isMovable(col.key), 'has-menu': Boolean(headerMenuStates?.[col.key]) }"
            :data-col-key="isAnchored(col.key) ? undefined : col.key"
            @mousedown="onHeaderMouseDown($event, col)"
          >
            <WorkbenchHeaderLabel
              v-if="headerMenuStates?.[col.key]"
              :label="col.label"
              v-bind="headerMenuStates[col.key]"
            />
            <slot v-else :name="'header-' + col.key" :column="col">{{ col.label }}</slot>
          </div>
        </template>
        <template #default="scope">
          <slot v-if="$slots[col.key]" :name="col.key" v-bind="scope" />
          <span
            v-else-if="col.keepLineBreaks"
            class="wb-cell-clip"
            @mouseenter="showBreakTip($event, scope.row, col)"
            @mouseleave="hideBreakTip"
          >{{ cellText(scope.row, col) }}</span>
          <template v-else>{{ cellText(scope.row, col) }}</template>
        </template>
      </el-table-column>
    </el-table>
    <WorkbenchBreakTooltip ref="breakTipRef" />
    <div ref="dropLine" class="wb-col-drop-line" aria-hidden="true" />
    <div ref="ghost" class="wb-col-ghost" aria-hidden="true" />
    <el-dialog
      v-model="pickerOpen"
      class="wb-col-picker-dialog"
      title="显示字段"
      width="720px"
      append-to-body
      align-center
      destroy-on-close
      :modal="false"
      :lock-scroll="false"
    >
      <p class="wb-col-picker-hint">{{ pickerHint }}</p>
      <el-checkbox-group v-model="visibleDraft" class="wb-col-picker">
        <div
          v-for="col in orderDraft"
          :key="col.key"
          class="wb-col-picker-item"
          :class="[columnTextClass(colorDraft[col.key]), { 'is-pinned': isPinned(col.key), 'is-anchored': isAnchored(col.key), 'is-dragging': pickerDragFrom === col.key }]"
          :draggable="isMovable(col.key)"
          @dragstart="onPickerDragStart($event, col)"
          @dragover.prevent="onPickerDragOver(col)"
          @dragend="onPickerDragEnd"
        >
          <el-checkbox
            :label="col.key"
            :disabled="isPinned(col.key)"
          >
            {{ col.pickerLabel || col.label }}
          </el-checkbox>
          <button
            v-if="!isPinned(col.key)"
            type="button"
            class="wb-col-color-dot"
            title="老登模式~！启动~~！！"
            @click="cycleColor(col.key)"
          />
        </div>
      </el-checkbox-group>
      <template #footer>
        <el-button @click="pickerOpen = false">取消</el-button>
        <el-button type="primary" @click="applyColumnPicker">确定</el-button>
      </template>
    </el-dialog>
    <Teleport to="body">
      <div
        v-if="dockHorizontalBar && hscrollFrame"
        v-show="hscrollAwake"
        class="wb-dock-hscroll"
        role="scrollbar"
        aria-orientation="horizontal"
        aria-label="横向滚动"
        :style="hscrollStyle"
        @mouseenter="onDockBarEnter"
        @mouseleave="onDockBarLeave"
        @mousedown="onDockTrackDown"
      >
        <div
          class="wb-dock-hscroll-thumb"
          :style="hscrollThumbStyle"
          @mousedown.stop="onDockThumbDown"
        />
      </div>
    </Teleport>
  </div>
</template>

<script>
import { defineComponent, h } from 'vue'
import { ArrowDown, ArrowRight, Calendar } from '@element-plus/icons-vue'
import { ElButton, ElCheckbox, ElCheckboxGroup, ElDatePicker, ElDialog, ElIcon, ElOption, ElSelect, ElTable, ElTableColumn, ElTooltip } from 'element-plus'

import { COLUMN_TEXT_COLORS, columnTextClass, createColumnOrder } from './columnOrder'
import {
  DOCK_HSCROLL_IDLE,
  dockHorizontalFrame,
  horizontalThumb,
  scrollLeftFromThumb,
  visibleClipRect,
} from './dockHorizontalScroll'
import './shiftHeld'
import { WorkbenchHeaderLabel } from './workbenchHeaderMenu'

export const WorkbenchInlineSelect = defineComponent({
  name: 'WorkbenchInlineSelect',
  props: {
    modelValue: { type: [String, Number], default: '' },
    options: { type: Array, default: () => [] },
    disabled: { type: Boolean, default: false },
  },
  emits: ['update:modelValue', 'change'],
  data() {
    return { active: false }
  },
  methods: {
    open(event) {
      event?.stopPropagation?.()
      event?.preventDefault?.()
      if (this.disabled) return
      if (this.active) return
      this.active = true
      this.$nextTick(() => {
        const ins = this.$refs.selectRef
        if (!ins) return
        ins.expanded = true
        ins.focus?.()
      })
    },
    onKeydown(event) {
      if (this.disabled) return
      if (event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar') {
        this.open(event)
      }
    },
    onVisibleChange(visible) {
      if (!visible) {
        this.active = false
      }
    },
  },
  render() {
    if (this.active && !this.disabled) {
      return h(
        ElSelect,
        {
          ref: 'selectRef',
          modelValue: this.modelValue,
          'onUpdate:modelValue': (val) => this.$emit('update:modelValue', val),
          size: 'small',
          disabled: this.disabled,
          onClick: (e) => e.stopPropagation(),
          onChange: (val) => this.$emit('change', val),
          onVisibleChange: this.onVisibleChange,
        },
        () =>
          (this.options || []).map((item) =>
            h(ElOption, { key: item, label: item, value: item }),
          ),
      )
    }
    return h(
      'div',
      {
        class: ['el-select el-select--small inline-cell-preview', { 'is-disabled': this.disabled }],
        style: { cursor: this.disabled ? 'not-allowed' : 'pointer' },
        role: this.disabled ? undefined : 'button',
        tabindex: this.disabled ? -1 : 0,
        onClick: this.open,
        onKeydown: this.onKeydown,
      },
      [
        h(
          'div',
          { class: ['el-select__wrapper', { 'is-disabled': this.disabled }] },
          [
            h('div', { class: 'el-select__selection' }, [
              h('div', { class: 'el-select__selected-item el-select__placeholder' }, [
                h('span', null, String(this.modelValue ?? '')),
              ]),
            ]),
            h('div', { class: 'el-select__suffix' }, [
              h(ElIcon, { class: 'el-select__caret el-select__icon' }, () => h(ArrowDown)),
            ]),
          ],
        ),
      ],
    )
  },
})

export const WorkbenchInlineDatePicker = defineComponent({
  name: 'WorkbenchInlineDatePicker',
  props: {
    modelValue: { type: [String, Object], default: '' },
    placeholder: { type: String, default: '' },
    disabled: { type: Boolean, default: false },
    title: { type: String, default: '' },
    valueFormat: { type: String, default: 'YYYY-MM-DD' },
  },
  emits: ['update:modelValue', 'change'],
  data() {
    return { active: false, panelOpen: false }
  },
  methods: {
    open(event) {
      event?.stopPropagation?.()
      event?.preventDefault?.()
      if (this.disabled) return
      if (!this.active) {
        this.active = true
        this.$nextTick(() => {
          const ins = this.$refs.pickerRef
          ins?.handleOpen?.()
          ins?.focus?.()
        })
      }
    },
    onKeydown(event) {
      if (this.disabled) return
      if (event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar') {
        this.open(event)
      }
    },
    onVisibleChange(visible) {
      this.panelOpen = Boolean(visible)
      if (!visible) {
        this.active = false
      }
    },
  },
  render() {
    if (this.disabled) return h('span', { title: this.title || undefined }, String(this.modelValue || '—'))
    if (this.active) {
      return h(ElDatePicker, {
        ref: 'pickerRef',
        modelValue: this.modelValue,
        'onUpdate:modelValue': (val) => this.$emit('update:modelValue', val),
        type: 'date',
        size: 'small',
        valueFormat: this.valueFormat,
        placeholder: this.placeholder,
        disabled: this.disabled,
        title: this.title || undefined,
        onClick: (e) => e.stopPropagation(),
        onChange: (val) => {
          this.$emit('change', val)
          if (!this.panelOpen) this.active = false
        },
        onVisibleChange: this.onVisibleChange,
      })
    }
    const text = String(this.modelValue || '')
    return h(
      'div',
      {
        class: 'el-date-editor el-date-editor--date el-input el-input--small el-input--prefix el-input--suffix inline-cell-preview',
        style: { cursor: 'pointer' },
        role: 'button',
        tabindex: 0,
        title: this.title || undefined,
        onClick: this.open,
        onKeydown: this.onKeydown,
      },
      [
        h(
          'div',
          { class: 'el-input__wrapper' },
          [
            h('span', { class: 'el-input__prefix' }, [
              h('span', { class: 'el-input__prefix-inner' }, [
                h(ElIcon, { class: 'el-input__icon' }, () => h(Calendar)),
              ]),
            ]),
            h(
              'span',
              {
                class: 'el-input__inner',
                style: {
                  display: 'inline-block',
                  width: '100%',
                  textAlign: 'left',
                  color: text ? 'var(--el-input-text-color, var(--el-text-color-regular))' : 'var(--el-text-color-placeholder)',
                },
              },
              text || this.placeholder,
            ),
          ],
        ),
      ],
    )
  },
})

const WorkbenchBreakTooltip = defineComponent({
  name: 'WorkbenchBreakTooltip',
  data() {
    return {
      visible: false,
      triggerRef: null,
      text: '',
    }
  },
  methods: {
    show(targetEl, text) {
      this.triggerRef = targetEl
      this.text = text
      this.visible = true
    },
    hide() {
      if (this.visible) this.visible = false
    },
  },
  render() {
    return h(
      ElTooltip,
      {
        visible: this.visible,
        virtualRef: this.triggerRef,
        virtualTriggering: true,
        placement: 'top',
        popperClass: 'wb-cell-tooltip',
      },
      {
        content: () => h('span', { class: 'wb-cell-tooltip-text' }, this.text),
      },
    )
  },
})

export default {
  name: 'WorkbenchDataTable',
  components: { ArrowRight, ElButton, ElCheckbox, ElCheckboxGroup, ElDialog, ElIcon, ElTable, ElTableColumn, WorkbenchBreakTooltip, WorkbenchHeaderLabel },
  inheritAttrs: false,
  props: {
    columns: { type: Array, required: true },
    storageKey: { type: String, required: true },
    pinFirst: { type: String, default: 'sort_order' },
    pinLast: { type: String, default: 'actions' },
    placeMissingAfter: { type: Object, default: () => ({}) },
    placeAfter: { type: Object, default: () => ({}) },
    // 贴在某一数据列右边的操作按钮列。不进列序、显隐和本地偏好。
    anchorColumns: { type: Array, default: () => [] },
    headerMenuStates: { type: Object, default: null },
    selectable: { type: Boolean, default: false },
    expand: { type: [Boolean, Object], default: false },
    // 默认关闭。分子与细胞列表打开后，左右滚动条贴在当前视野下沿；表尾已在视野里时贴在表下沿。指针停住后隐藏，再移动才显示。竖向滚动条不动。
    dockHorizontalBar: { type: Boolean, default: false },
    pickerHint: {
      type: String,
      default: '与 Excel 相同的字段。拖动可调序，序号和操作固定。点字段后的圆点切换字体颜色，只对自己生效。',
    },
  },
  emits: ['reorder', 'header-menu', 'expand-toggle'],
  data() {
    return {
      orderedColumns: [],
      hiddenKeys: [],
      columnWidths: {},
      columnColors: {},
      colorDraft: {},
      pickerOpen: false,
      visibleDraft: [],
      orderDraft: [],
      pickerDragFrom: '',
      drag: null,
      hscrollFrame: null,
      hscrollThumb: null,
      hscrollAwake: false,
      hscrollOverBar: false,
    }
  },
  computed: {
    hasRowExpand() {
      return Boolean(this.expand && this.$slots.expand)
    },
    activeExpandKeys() {
      if (!this.hasRowExpand) return undefined
      if (Array.isArray(this.expand?.keys)) return this.expand.keys
      const fallback = this.$attrs['expand-row-keys'] ?? this.$attrs.expandRowKeys
      return Array.isArray(fallback) ? fallback : []
    },
    tableAttrs() {
      if (!this.hasRowExpand) return this.$attrs
      return { ...this.$attrs, expandRowKeys: this.activeExpandKeys }
    },
    anchoredKeys() {
      const keys = new Set(this.anchorColumns?.map((item) => item?.key))
      for (const column of this.columns) {
        if (column.anchored) keys.add(column.key)
      }
      return keys
    },
    visibleColumns() {
      const hidden = new Set(this.hiddenKeys)
      return this.orderedColumns.filter((column) => this.isPinned(column.key) || !hidden.has(column.key))
    },
    displayColumns() {
      return this.placeAnchorColumn(this.visibleColumns)
    },
    hscrollStyle() {
      const frame = this.hscrollFrame
      if (!frame) return null
      return {
        top: `${frame.top}px`,
        left: `${frame.left}px`,
        width: `${frame.width}px`,
      }
    },
    hscrollThumbStyle() {
      const thumb = this.hscrollThumb
      if (!thumb) return null
      return {
        width: `${thumb.width}px`,
        transform: `translateX(${thumb.left}px)`,
      }
    },
  },
  created() {
    this.reloadColumns()
  },
  mounted() {
    this.$nextTick(() => {
      this.layoutExpandPanel()
      if (this.dockHorizontalBar) this.bindDockHScroll()
    })
  },
  updated() {
    this.layoutExpandPanel()
    if (this.dockHorizontalBar) this.scheduleDockLayout()
  },
  watch: {
    storageKey() {
      this.reloadColumns()
    },
    columns() {
      this.reloadColumns()
    },
    hasRowExpand() {
      this.$nextTick(() => this.layoutExpandPanel())
    },
    activeExpandKeys() {
      this.$nextTick(() => this.layoutExpandPanel())
    },
    dockHorizontalBar(on) {
      if (on) this.bindDockHScroll()
      else this.unbindDockHScroll()
    },
  },
  beforeUnmount() {
    this.unbindDrag()
    this.clearExpandDragGuard()
    this.unbindDockHScroll()
    this.expandObserver?.disconnect()
    if (this.expandFrame) cancelAnimationFrame(this.expandFrame)
  },
  methods: {
    clearSelection() {
      this.$refs.table?.clearSelection?.()
    },
    columnOrder() {
      return createColumnOrder(this.storageKey, this.columns, {
        pinFirstKey: this.pinFirst,
        pinLastKey: this.pinLast,
        placeMissingAfter: this.placeMissingAfter,
        placeAfter: this.placeAfter,
        defaultHidden: this.columns
          .filter((column) => !this.isPinned(column.key) && column.defaultVisible !== true)
          .map((column) => column.key),
      })
    },
    persistColumns(colors) {
      this.columnOrder().save(this.orderedColumns, this.hiddenKeys, colors)
    },
    reloadColumns() {
      Object.assign(this, this.columnOrder().loadPreferences())
    },
    columnWidth(col, saved = this.columnWidths[col.key]) {
      if (col.key === 'actions' || !saved) return col.width
      return col.enforceMinWidth ? Math.max(saved, col.minWidth) : saved
    },
    resetColumnOrder() {
      this.columnOrder().clear()
      this.reloadColumns()
      this.$emit('reorder', this.orderedColumns)
    },
    formatPlain(value) {
      if (Array.isArray(value)) return value.filter(Boolean).join('、')
      if (value == null) return ''
      return String(value)
    },
    cellText(row, column) {
      const value = row[column.prop || column.key]
      return column.format ? column.format(value) : this.formatPlain(value)
    },
    showBreakTip(event, row, column) {
      const text = this.cellText(row, column)
      const el = event.currentTarget
      if (!text) return
      if (!text.includes('\n') && el.scrollWidth <= el.clientWidth + 1) return
      this.$refs.breakTipRef?.show?.(el, text)
    },
    hideBreakTip() {
      this.$refs.breakTipRef?.hide?.()
    },
    openColumnPicker() {
      this.orderDraft = [...this.orderedColumns]
      this.visibleDraft = this.visibleColumns.map((column) => column.key)
      this.colorDraft = { ...this.columnColors }
      this.pickerDragFrom = ''
      this.pickerOpen = true
    },
    columnTextClass,
    cycleColor(key) {
      const values = ['', ...COLUMN_TEXT_COLORS.map((item) => item.value)]
      const next = values[(values.indexOf(this.colorDraft[key] || '') + 1) % values.length]
      const { [key]: _, ...rest } = this.colorDraft
      this.colorDraft = next ? { ...rest, [key]: next } : rest
    },
    applyColumnPicker() {
      const visible = new Set(this.visibleDraft)
      const merged = this.columnOrder().merge(this.orderDraft.map((column) => column.key))
      this.orderedColumns = merged
      this.hiddenKeys = merged
        .filter((column) => !this.isPinned(column.key) && !visible.has(column.key))
        .map((column) => column.key)
      this.columnColors = this.colorDraft
      this.persistColumns(this.columnColors)
      this.pickerOpen = false
      this.$emit('reorder', this.orderedColumns)
    },
    onPickerDragStart(event, column) {
      if (!this.isMovable(column.key) || event.target?.closest?.('.el-checkbox__input')) {
        event.preventDefault()
        return
      }
      this.pickerDragFrom = column.key
      event.dataTransfer.effectAllowed = 'move'
      event.dataTransfer.setData('text/plain', column.key)
    },
    onPickerDragOver(column) {
      if (!this.pickerDragFrom || !this.isMovable(column.key)) return
      const next = this.columnOrder().move(this.orderDraft, this.pickerDragFrom, column.key)
      if (next !== this.orderDraft) this.orderDraft = next
    },
    onPickerDragEnd() {
      this.pickerDragFrom = ''
    },
    isPinned(key) {
      return key === this.pinFirst || key === this.pinLast
    },
    isAnchored(key) {
      return this.anchoredKeys.has(key)
    },
    isMovable(key) {
      return !this.isPinned(key) && !this.isAnchored(key)
    },
    placeAnchorColumn(columns) {
      const extras = (this.anchorColumns || []).filter((item) => item?.key && item.after)
      if (!extras.length) return columns
      let next = columns
      extras.forEach((extra) => {
        if (next.some((column) => column.key === extra.key)) return
        const column = {
          key: extra.key,
          label: extra.label || '',
          width: extra.width,
          minWidth: extra.minWidth,
          className: extra.className || '',
          align: extra.align || 'center',
          resizable: false,
          showOverflowTooltip: false,
        }
        const visibleAt = next.findIndex((item) => item.key === extra.after)
        let insertAt = next.length
        if (visibleAt >= 0) {
          insertAt = visibleAt + 1
        } else {
          const anchorIndex = this.orderedColumns.findIndex((item) => item.key === extra.after)
          if (anchorIndex >= 0) {
            insertAt = 0
            for (let index = anchorIndex - 1; index >= 0; index -= 1) {
              const at = next.findIndex((item) => item.key === this.orderedColumns[index].key)
              if (at >= 0) {
                insertAt = at + 1
                break
              }
            }
          }
        }
        const copy = [...next]
        copy.splice(insertAt, 0, column)
        next = copy
      })
      return next
    },
    rowIdentity(row) {
      if (!row) return undefined
      const rowKey = this.$attrs['row-key'] ?? this.$attrs.rowKey ?? 'id'
      return typeof rowKey === 'function' ? rowKey(row) : row[rowKey]
    },
    canExpandRow(row, index) {
      if (!this.hasRowExpand || !row) return false
      const fn = typeof this.expand === 'object'
        ? (this.expand?.expandable || this.expand?.rowExpandable)
        : null
      return typeof fn === 'function' ? Boolean(fn(row, index)) : true
    },
    isRowExpanded(row) {
      const key = this.rowIdentity(row)
      if (key == null) return false
      const target = String(key)
      return (this.activeExpandKeys || []).some((item) => String(item) === target)
    },
    expandTriggerLabel(row, expanded) {
      const label = typeof this.expand === 'object' ? this.expand?.label : ''
      if (typeof label === 'function') return label(row, expanded)
      if (typeof label === 'string' && label) return `${expanded ? '收起' : '展开'}${label}`
      return expanded ? '收起明细' : '展开明细'
    },
    onExpandTriggerClick(row, event) {
      event?.stopPropagation?.()
      if (!this.canExpandRow(row)) return
      this.$emit('expand-toggle', row, !this.isRowExpanded(row))
    },
    onExpandAreaMouseDown(event) {
      if (typeof window === 'undefined') return
      this.clearExpandDragGuard()
      if (event.button !== 0) return
      const onUp = () => {
        cancel()
        const swallow = (clickEvent) => {
          const target = clickEvent.target
          if (!(target instanceof Element) || !target.closest('.wb-row-expand, .wb-expand-cell')) {
            clickEvent.stopPropagation()
            clickEvent.preventDefault()
          }
          cleanup()
        }
        const cleanup = () => {
          window.removeEventListener('click', swallow, true)
          clearTimeout(timer)
          if (this.expandDragCleanup === cleanup) this.expandDragCleanup = null
        }
        const timer = setTimeout(cleanup, 0)
        this.expandDragCleanup = cleanup
        window.addEventListener('click', swallow, true)
      }
      const cancel = () => {
        window.removeEventListener('mouseup', onUp, true)
        window.removeEventListener('mousedown', cancel, true)
        window.removeEventListener('contextmenu', cancel, true)
        window.removeEventListener('blur', cancel)
        if (this.expandDragCleanup === cancel) this.expandDragCleanup = null
      }
      this.expandDragCleanup = cancel
      window.addEventListener('mouseup', onUp, true)
      window.addEventListener('mousedown', cancel, true)
      window.addEventListener('contextmenu', cancel, true)
      window.addEventListener('blur', cancel)
    },
    clearExpandDragGuard() {
      this.expandDragCleanup?.()
      this.expandDragCleanup = null
    },
    // Element Plus 固定列采用同表 sticky 单元格，展开行整列横跨主表；将展开区钉在横向滚动视口左缘并限制在可视宽度内。
    layoutExpandPanel() {
      if (!this.hasRowExpand || this.expandLayoutLock) return
      const wrap = this.$refs.wrap
      if (!wrap) return
      this.expandLayoutLock = true
      try {
        const tableEl = this.$refs.table?.$el || wrap.querySelector(':scope > .el-table')
        const body = tableEl?.querySelector(':scope > .el-table__inner-wrapper > .el-table__body-wrapper')
          || wrap.querySelector('.el-table__body-wrapper')
        const scrollWrap = body?.querySelector(':scope > .el-scrollbar > .el-scrollbar__wrap') || body
        const visible = Math.max(0, Math.floor(scrollWrap?.clientWidth || body?.clientWidth || 0))
        const nextWidth = `${visible}px`
        if (visible > 0 && wrap.style.getPropertyValue('--wb-expand-width').trim() !== nextWidth) {
          wrap.style.setProperty('--wb-expand-width', nextWidth)
        }
        const mainCell = body?.querySelector(':scope > .el-scrollbar > .el-scrollbar__wrap > .el-scrollbar__view > .el-table__body > tbody > tr > .el-table__expanded-cell')
          || body?.querySelector('.el-table__expanded-cell')
        if (typeof ResizeObserver === 'undefined') return
        if (!this.expandObserver) {
          this.expandObserver = new ResizeObserver(() => this.scheduleExpandLayout())
        }
        const watch = [wrap, body, scrollWrap, mainCell].filter(Boolean)
        const prev = this.expandWatching || []
        if (watch.length === prev.length && watch.every((el, index) => el === prev[index])) return
        this.expandObserver.disconnect()
        this.expandWatching = watch
        watch.forEach((el) => this.expandObserver.observe(el))
      } finally {
        this.expandLayoutLock = false
      }
    },
    scheduleExpandLayout() {
      if (this.expandFrame) return
      this.expandFrame = requestAnimationFrame(() => {
        this.expandFrame = 0
        this.layoutExpandPanel()
      })
    },
    headerCellClassName({ column }) {
      return this.headerMenuStates?.[column.columnKey] ? 'wb-hf-cell' : ''
    },
    onHeaderClick(column, event) {
      if (event.shiftKey || this.drag || !this.headerMenuStates?.[column.columnKey]) return
      this.$emit('header-menu', column.columnKey, event.target.closest('th'))
    },
    onHeaderDragEnd(newWidth, _oldWidth, column) {
      const key = column?.columnKey
      const requested = Math.round(Number(newWidth))
      // 操作列由当前角色和可见动作定宽，旧缓存或拖拽不能遮住按钮。
      if (!key || key === 'actions' || !requested || this.isAnchored(key)) return
      const col = this.columns.find(item => item.key === key)
      const width = col ? this.columnWidth(col, requested) : requested
      // Element Plus 先改内部列宽再发事件；连续拖到下限时，绑定值不变也要还原。
      if (width > requested) {
        column.width = width
        column.realWidth = width
      }
      this.columnWidths = { ...this.columnWidths, [key]: width }
      this.columnOrder().saveWidth(key, width)
    },
    onHeaderMouseDown(event, column) {
      if (event.button !== 0 || !event.shiftKey || !this.isMovable(column.key)) return
      if (event.target?.closest?.('button, input, textarea, .el-button')) return
      event.preventDefault()
      this.drag = { from: column.key, to: column.key }
      this.markSourceColumn(column.key)
      this.paint(event)
      window.addEventListener('mousemove', this.onHeaderMouseMove)
      window.addEventListener('mouseup', this.onHeaderMouseUp)
    },
    collectHeaders() {
      const wrap = this.$refs.wrap
      if (!wrap) return []
      const byKey = new Map()
      for (const el of wrap.querySelectorAll('.wb-col-hd[data-col-key]')) {
        const key = el.getAttribute('data-col-key') || ''
        if (!key || !this.isMovable(key)) continue
        const rect = el.getBoundingClientRect()
        if (rect.width <= 2) continue
        const prev = byKey.get(key)
        if (!prev || rect.width > prev.rect.width) byKey.set(key, { key, rect })
      }
      return [...byKey.values()].sort((a, b) => a.rect.left - b.rect.left)
    },
    headerHit(clientX) {
      const headers = this.collectHeaders()
      if (!headers.length) return ''
      let nearest = headers[0]
      let best = Infinity
      for (const item of headers) {
        if (clientX >= item.rect.left && clientX <= item.rect.right) return item.key
        const dist = clientX < item.rect.left
          ? item.rect.left - clientX
          : clientX - item.rect.right
        if (dist < best) {
          best = dist
          nearest = item
        }
      }
      return nearest.key
    },
    onHeaderMouseMove(event) {
      if (!this.drag) return
      const key = this.headerHit(event.clientX)
      if (key) this.drag.to = key
      this.paint(event)
    },
    onHeaderMouseUp() {
      const move = this.drag
      this.unbindDrag()
      if (!move || move.from === move.to) return
      const order = this.columnOrder()
      const next = order.move(this.orderedColumns, move.from, move.to)
      if (next === this.orderedColumns) return
      const fixed = order.merge(next.map((column) => column.key))
      const same = fixed.length === this.orderedColumns.length
        && fixed.every((column, index) => column.key === this.orderedColumns[index].key)
      if (same) return
      this.orderedColumns = fixed
      this.persistColumns()
      this.$emit('reorder', fixed)
    },
    unbindDrag() {
      window.removeEventListener('mousemove', this.onHeaderMouseMove)
      window.removeEventListener('mouseup', this.onHeaderMouseUp)
      this.drag = null
      this.markSourceColumn('')
      this.paint()
    },
    markSourceColumn(key) {
      const wrap = this.$refs.wrap
      wrap?.querySelectorAll('th.is-column-from').forEach((el) => {
        el.classList.remove('is-column-from')
      })
      if (!key || !wrap) return
      wrap.querySelector(`[data-col-key="${key}"]`)?.closest('th')?.classList.add('is-column-from')
    },
    paint(event) {
      const wrap = this.$refs.wrap
      const line = this.$refs.dropLine
      const ghost = this.$refs.ghost
      if (!this.drag || !wrap || !line || !ghost) {
        if (line) line.style.display = 'none'
        if (ghost) ghost.style.display = 'none'
        return
      }
      const wrapRect = wrap.getBoundingClientRect()
      if (event) {
        ghost.textContent = this.orderedColumns.find((column) => column.key === this.drag.from)?.label || ''
        ghost.style.display = 'block'
        ghost.style.transform = `translate3d(${event.clientX - wrapRect.left + 12}px, ${event.clientY - wrapRect.top + 16}px, 0)`
      }
      const to = wrap.querySelector(`[data-col-key="${this.drag.to}"]`)?.closest('th')
      if (!to) return
      const fromIndex = this.orderedColumns.findIndex((column) => column.key === this.drag.from)
      const toIndex = this.orderedColumns.findIndex((column) => column.key === this.drag.to)
      const rect = to.getBoundingClientRect()
      const insertRight = toIndex === fromIndex
        ? Boolean(event && event.clientX > (rect.left + rect.right) / 2)
        : toIndex > fromIndex
      line.style.display = 'block'
      line.style.height = `${Math.max(0, wrapRect.bottom - rect.top)}px`
      line.style.transform = `translate3d(${(insertRight ? rect.right : rect.left) - wrapRect.left}px, ${rect.top - wrapRect.top}px, 0)`
    },
    bindDockHScroll() {
      if (this._hscrollBound || !this.dockHorizontalBar || typeof window === 'undefined') return
      this._hscrollBound = true
      this._onDockPointerMove = (event) => {
        if (event.pointerType === 'touch') return
        this.wakeDockHScroll()
        this.scheduleDockLayout()
      }
      this._onDockScroll = () => this.scheduleDockLayout()
      window.addEventListener('pointermove', this._onDockPointerMove, { passive: true })
      window.addEventListener('scroll', this._onDockScroll, true)
      window.addEventListener('resize', this._onDockScroll)
      if (typeof ResizeObserver !== 'undefined') {
        this._hscrollObserver = new ResizeObserver(() => this.scheduleDockLayout())
        const el = this.$refs.table?.$el
        if (el) this._hscrollObserver.observe(el)
      }
      this.scheduleDockLayout()
    },
    unbindDockHScroll() {
      if (typeof window !== 'undefined') {
        if (this._onDockPointerMove) window.removeEventListener('pointermove', this._onDockPointerMove)
        if (this._onDockScroll) {
          window.removeEventListener('scroll', this._onDockScroll, true)
          window.removeEventListener('resize', this._onDockScroll)
        }
      }
      this._hscrollObserver?.disconnect()
      this._hscrollObserver = null
      this._hscrollWrap?.removeEventListener('scroll', this.onDockWrapScroll)
      this._hscrollWrap = null
      this.stopDockDrag()
      if (this._hscrollIdle) clearTimeout(this._hscrollIdle)
      if (this._hscrollFrame) cancelAnimationFrame(this._hscrollFrame)
      this._hscrollBound = false
      this._hscrollIdle = 0
      this._hscrollFrame = 0
      this.hscrollFrame = null
      this.hscrollThumb = null
      this.hscrollAwake = false
      this.hscrollOverBar = false
    },
    scheduleDockLayout() {
      if (!this.dockHorizontalBar || this._hscrollFrame) return
      this._hscrollFrame = requestAnimationFrame(() => {
        this._hscrollFrame = 0
        this.layoutDockHScroll()
      })
    },
    dockScrollWrap() {
      const tableEl = this.$refs.table?.$el
      return tableEl?.querySelector?.('.el-table__body-wrapper .el-scrollbar__wrap') || null
    },
    layoutDockHScroll() {
      if (!this.dockHorizontalBar) {
        if (this.hscrollFrame) this.hscrollFrame = null
        return
      }
      const tableEl = this.$refs.table?.$el
      if (tableEl && (!tableEl.isConnected || tableEl.getClientRects().length === 0)) {
        if (this.hscrollFrame) this.hscrollFrame = null
        return
      }
      const wrap = this.dockScrollWrap()
      if (wrap !== this._hscrollWrap) {
        this._hscrollWrap?.removeEventListener('scroll', this.onDockWrapScroll)
        this._hscrollWrap = wrap
        if (wrap) {
          this._hscrollLeft = wrap.scrollLeft
          wrap.addEventListener('scroll', this.onDockWrapScroll, { passive: true })
        }
      }
      const observer = this._hscrollObserver
      if (observer && tableEl && this._hscrollObserved !== tableEl) {
        observer.disconnect()
        observer.observe(tableEl)
        this._hscrollObserved = tableEl
      }
      if (!tableEl || !wrap) {
        if (this.hscrollFrame) this.hscrollFrame = null
        return
      }
      const frame = dockHorizontalFrame(tableEl.getBoundingClientRect(), visibleClipRect(tableEl))
      const thumb = frame
        ? horizontalThumb(wrap.scrollWidth, wrap.clientWidth, wrap.scrollLeft, frame.width)
        : null
      const nextFrame = thumb ? frame : null
      if (!this.sameDockBox(this.hscrollFrame, nextFrame)) this.hscrollFrame = nextFrame
      if (!this.sameDockBox(this.hscrollThumb, thumb)) this.hscrollThumb = thumb
    },
    sameDockBox(prev, next) {
      if (prev === next) return true
      if (!prev || !next) return false
      return prev.top === next.top && prev.left === next.left && prev.width === next.width
    },
    onDockWrapScroll() {
      const wrap = this._hscrollWrap
      if (!wrap) return
      if (wrap.scrollLeft !== this._hscrollLeft) {
        this._hscrollLeft = wrap.scrollLeft
        this.wakeDockHScroll()
      }
      this.scheduleDockLayout()
    },
    wakeDockHScroll() {
      if (!this.dockHorizontalBar) return
      this.hscrollAwake = true
      this.armDockIdle()
    },
    armDockIdle() {
      if (this._hscrollIdle) clearTimeout(this._hscrollIdle)
      this._hscrollIdle = setTimeout(() => {
        this._hscrollIdle = 0
        if (this._hscrollDragging || this.hscrollOverBar) return
        this.hscrollAwake = false
      }, DOCK_HSCROLL_IDLE)
    },
    onDockBarEnter() {
      this.hscrollOverBar = true
      this.wakeDockHScroll()
    },
    onDockBarLeave() {
      this.hscrollOverBar = false
      if (!this._hscrollDragging) this.armDockIdle()
    },
    onDockTrackDown(event) {
      if (event.button !== 0 || event.target !== event.currentTarget) return
      const wrap = this._hscrollWrap
      const frame = this.hscrollFrame
      const thumb = this.hscrollThumb
      if (!wrap || !frame || !thumb) return
      const local = event.clientX - frame.left - thumb.width / 2
      wrap.scrollLeft = scrollLeftFromThumb(wrap.scrollWidth, wrap.clientWidth, frame.width, thumb.width, local)
      this.wakeDockHScroll()
    },
    onDockThumbDown(event) {
      if (event.button !== 0) return
      event.preventDefault()
      const wrap = this._hscrollWrap
      const frame = this.hscrollFrame
      const thumb = this.hscrollThumb
      if (!wrap || !frame || !thumb) return
      this.stopDockDrag()
      this._hscrollDragging = true
      this.hscrollAwake = true
      const originX = event.clientX
      const originLeft = wrap.scrollLeft
      const max = Math.max(0, wrap.scrollWidth - wrap.clientWidth)
      const room = Math.max(1, frame.width - thumb.width)
      const onMove = (ev) => {
        wrap.scrollLeft = Math.min(max, Math.max(0, originLeft + (ev.clientX - originX) * max / room))
      }
      const onUp = () => this.stopDockDrag()
      this._hscrollDragMove = onMove
      this._hscrollDragUp = onUp
      window.addEventListener('pointermove', onMove)
      window.addEventListener('pointerup', onUp)
    },
    stopDockDrag() {
      if (this._hscrollDragMove) window.removeEventListener('pointermove', this._hscrollDragMove)
      if (this._hscrollDragUp) window.removeEventListener('pointerup', this._hscrollDragUp)
      const wasDragging = this._hscrollDragging
      this._hscrollDragMove = null
      this._hscrollDragUp = null
      this._hscrollDragging = false
      if (wasDragging) this.armDockIdle()
    },
  },
}
</script>

<style scoped>
.workbench-data-table {
  position: relative;
  width: 100%;
}

.workbench-data-table.is-dock-hscroll :deep(.el-table__body-wrapper .el-scrollbar__bar.is-horizontal) {
  display: none !important;
}

:global(.wb-dock-hscroll) {
  position: fixed;
  z-index: 30;
  box-sizing: border-box;
  height: 10px;
  padding: 2px 0;
  pointer-events: auto;
  user-select: none;
}

:global(.wb-dock-hscroll-thumb) {
  height: 6px;
  border-radius: 4px;
  background: var(--el-text-color-secondary);
  opacity: 0.45;
  cursor: pointer;
}

:global(.wb-dock-hscroll-thumb:hover) {
  opacity: 0.7;
}

.workbench-data-table.is-column-moving {
  user-select: none;
}

.workbench-data-table.has-row-expand :deep(.wb-expand-trigger-col) {
  padding: 0;
}

.workbench-data-table.has-row-expand :deep(.wb-expand-trigger-col .cell) {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  overflow: visible;
}

.wb-expand-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
}

.wb-expand-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  color: var(--el-text-color-regular);
  cursor: pointer;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-light);
  border-radius: 5px;
  transition:
    color 0.16s ease,
    background-color 0.16s ease,
    border-color 0.16s ease;
}

.wb-expand-btn:hover,
.wb-expand-btn.is-expanded {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-5);
}

.wb-expand-btn:focus-visible {
  color: var(--el-color-primary);
  outline: 2px solid var(--el-color-primary-light-5);
  outline-offset: 1px;
}

.wb-expand-icon {
  font-size: 12px;
  transition: transform 0.18s ease;
}

.wb-expand-btn.is-expanded .wb-expand-icon {
  transform: rotate(90deg);
}

.workbench-data-table.has-row-expand :deep(.el-table__expand-column) {
  width: 0 !important;
  min-width: 0 !important;
  padding: 0 !important;
  border-right: none !important;
  border-left: none !important;
}

.workbench-data-table.has-row-expand :deep(.el-table__expand-column .cell),
.workbench-data-table.has-row-expand :deep(.el-table__expand-icon) {
  display: none;
  width: 0;
  padding: 0;
  overflow: hidden;
}

.workbench-data-table.has-row-expand :deep(td.el-table__cell.el-table__expanded-cell) {
  padding: 0;
  background-color: var(--el-fill-color-lighter) !important;
}

.wb-row-expand {
  position: sticky;
  left: 0;
  z-index: 1;
  box-sizing: border-box;
  width: var(--wb-expand-width, 100%);
  max-width: 100%;
  padding: 8px 14px 10px 36px;
  overflow-x: auto;
}

@media (max-width: 640px) {
  .wb-row-expand {
    padding-left: 12px;
  }
}

.wb-cell-clip {
  display: block;
  width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.wb-col-hd {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 22px;
  cursor: default;
}

.wb-col-hd.has-menu {
  cursor: pointer;
}

.workbench-data-table.is-column-moving .wb-col-hd {
  cursor: grabbing;
}

.workbench-data-table :deep(th.is-column-from) {
  opacity: 0.4;
}

.wb-col-drop-line {
  position: absolute;
  top: 0;
  left: -1px;
  z-index: 11;
  display: none;
  width: 2px;
  pointer-events: none;
  background: var(--el-color-primary);
  box-shadow: 0 0 0 1px var(--el-color-primary-light-7);
}

.wb-col-ghost {
  position: absolute;
  top: 0;
  left: 0;
  z-index: 12;
  display: none;
  max-width: 200px;
  padding: 6px 10px;
  overflow: hidden;
  pointer-events: none;
  color: var(--el-color-primary);
  font-size: 13px;
  font-weight: 650;
  line-height: 1.3;
  white-space: nowrap;
  text-overflow: ellipsis;
  background: var(--el-bg-color);
  border: 1px solid var(--el-color-primary-light-5);
  border-radius: 4px;
  box-shadow: 0 6px 16px rgb(15 23 42 / 12%);
}
</style>

<style>
.wb-col-picker-dialog {
  border-radius: 8px;
  box-shadow: 0 12px 36px rgb(15 23 42 / 16%);
}

.wb-col-picker-dialog .el-dialog__body {
  padding: 8px 16px 4px;
}

.wb-col-picker-hint {
  margin: 0 0 10px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
}

.wb-col-picker {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(128px, 1fr));
  gap: 2px 8px;
}

.wb-col-picker-item {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  cursor: grab;
}
.wb-col-picker-item .el-checkbox {
  flex: 1;
  min-width: 0;
}

.wb-col-color-dot {
  flex: none;
  width: 12px;
  height: 12px;
  margin-right: 6px;
  padding: 0;
  border: 1px dashed var(--el-border-color-darker);
  border-radius: 50%;
  background: transparent;
  cursor: pointer;
}

.wb-text-colored .wb-col-color-dot {
  border: 0;
  background: var(--wb-text);
}

.wb-text-red { --wb-text: var(--el-color-danger); }
.wb-text-orange { --wb-text: var(--el-color-warning); }
.wb-text-green { --wb-text: var(--el-color-success); }
.wb-text-blue { --wb-text: var(--el-color-primary); }
.wb-text-purple { --wb-text: #7c5cf0; }
html.dark .wb-text-purple { --wb-text: #a78bfa; }

td.wb-text-colored,
.wb-col-picker-item.wb-text-colored .el-checkbox .el-checkbox__label {
  color: var(--wb-text);
}

.wb-col-picker-item.is-pinned,
.wb-col-picker-item.is-anchored {
  cursor: default;
}

.wb-col-picker-item.is-dragging {
  opacity: 0.4;
}

.wb-col-picker-item .el-checkbox {
  margin-right: 0;
  height: 30px;
  overflow: hidden;
}

.wb-col-picker-item .el-checkbox__label {
  overflow: hidden;
  font-size: 13px;
  text-overflow: ellipsis;
}
</style>

<style>
.wb-cell-tooltip-text {
  display: block;
  max-width: 480px;
  line-height: 1.5;
  white-space: pre-line;
}
</style>
