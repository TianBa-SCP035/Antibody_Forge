<template>
  <div
    ref="wrap"
    class="workbench-data-table"
    :class="{ 'is-column-moving': Boolean(drag), 'has-row-expand': Boolean($slots.expand) }"
  >
    <el-table
      ref="table"
      v-bind="$attrs"
      :header-cell-class-name="headerCellClassName"
      @header-click="onHeaderClick"
      @header-dragend="onHeaderDragEnd"
    >
      <el-table-column
        v-if="$slots.expand"
        type="expand"
        width="1"
        class-name="wb-row-expand-col"
        :resizable="false"
      >
        <template #default="scope">
          <div class="wb-row-expand" @click.stop @mousedown.stop>
            <slot name="expand" v-bind="scope" />
          </div>
        </template>
      </el-table-column>
      <el-table-column
        v-if="selectable"
        type="selection"
        width="46"
        align="center"
        fixed="left"
        :resizable="false"
      />
      <el-table-column
        v-for="col in displayColumns"
        :key="col.key"
        :column-key="col.key"
        :prop="col.prop"
        :label="col.label"
        :width="columnWidths[col.key] || col.width"
        :min-width="col.minWidth"
        :align="col.align || 'center'"
        :class-name="[col.className, columnTextClass(columnColors[col.key])].filter(Boolean).join(' ')"
        :fixed="col.fixed"
        :resizable="col.resizable !== false"
        :show-overflow-tooltip="col.keepLineBreaks ? false : col.showOverflowTooltip"
      >
        <template #header>
          <div
            class="wb-col-hd"
            :class="{ 'is-movable': !isPinned(col.key) && !isAnchored(col.key), 'has-menu': Boolean(headerMenuStates?.[col.key]) }"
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
        <template v-if="$slots[col.key]" #default="scope">
          <slot :name="col.key" v-bind="scope" />
        </template>
        <template v-else #default="{ row }">
          <span
            v-if="col.keepLineBreaks"
            class="wb-cell-clip"
            @mouseenter="showBreakTip($event, row, col)"
            @mouseleave="hideBreakTip"
          >{{ cellText(row, col) }}</span>
          <template v-else>{{ cellText(row, col) }}</template>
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
          :draggable="!isPinned(col.key) && !isAnchored(col.key)"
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
  </div>
</template>

<script>
import { defineComponent, h } from 'vue'
import { ArrowDown, Calendar } from '@element-plus/icons-vue'
import { ElButton, ElCheckbox, ElCheckboxGroup, ElDatePicker, ElDialog, ElIcon, ElOption, ElSelect, ElTable, ElTableColumn, ElTooltip } from 'element-plus'

import { COLUMN_TEXT_COLORS, columnTextClass, createColumnOrder } from './columnOrder'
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
    if (this.active && !this.disabled) {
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
        class: [
          'el-date-editor el-date-editor--date el-input el-input--small el-input--prefix el-input--suffix inline-cell-preview',
          { 'is-disabled': this.disabled },
        ],
        style: { cursor: this.disabled ? 'not-allowed' : 'pointer' },
        role: this.disabled ? undefined : 'button',
        tabindex: this.disabled ? -1 : 0,
        title: this.title || undefined,
        onClick: this.open,
        onKeydown: this.onKeydown,
      },
      [
        h(
          'div',
          { class: ['el-input__wrapper', { 'is-disabled': this.disabled }] },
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
  components: { ElButton, ElCheckbox, ElCheckboxGroup, ElDialog, ElTable, ElTableColumn, WorkbenchBreakTooltip, WorkbenchHeaderLabel },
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
    pickerHint: {
      type: String,
      default: '与 Excel 相同的字段。拖动可调序，序号和操作固定。点字段后的圆点切换字体颜色，只对自己生效。',
    },
  },
  emits: ['reorder', 'header-menu'],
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
    }
  },
  computed: {
    displayColumns() {
      const hidden = new Set(this.hiddenKeys)
      const columns = this.orderedColumns.filter((column) => this.isPinned(column.key) || !hidden.has(column.key))
      return this.placeAnchorColumn(columns)
    },
  },
  created() {
    this.reloadColumns()
  },
  mounted() {
    this.$nextTick(() => this.layoutExpandPanel())
  },
  updated() {
    this.layoutExpandPanel()
  },
  watch: {
    storageKey() {
      this.reloadColumns()
    },
    columns() {
      this.reloadColumns()
    },
  },
  beforeUnmount() {
    this.unbindDrag()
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
    persistColumns() {
      this.columnOrder().save(this.orderedColumns, this.hiddenKeys)
    },
    reloadColumns() {
      const order = this.columnOrder()
      this.orderedColumns = order.load()
      this.hiddenKeys = order.loadHidden()
      this.columnWidths = order.loadWidths()
      this.columnColors = order.loadColors()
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
      this.visibleDraft = this.orderDraft
        .filter((column) => this.isPinned(column.key) || !this.hiddenKeys.includes(column.key))
        .map((column) => column.key)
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
      this.persistColumns()
      this.columnColors = this.colorDraft
      this.columnOrder().saveColors(this.columnColors)
      this.pickerOpen = false
      this.$emit('reorder', this.orderedColumns)
    },
    onPickerDragStart(event, column) {
      if (this.isPinned(column.key) || this.isAnchored(column.key) || event.target?.closest?.('.el-checkbox__input')) {
        event.preventDefault()
        return
      }
      this.pickerDragFrom = column.key
      event.dataTransfer.effectAllowed = 'move'
      event.dataTransfer.setData('text/plain', column.key)
    },
    onPickerDragOver(column) {
      if (!this.pickerDragFrom || this.isPinned(column.key) || this.isAnchored(column.key)) return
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
      if ((this.anchorColumns || []).some((item) => item?.key === key)) return true
      return (this.columns || []).some((column) => column?.key === key && column.anchored)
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
    // 展开区只在主表里排版。右侧固定列会再画一份，藏掉并撑到同样高，避免挡住内容、也避免下面的操作列错位。
    layoutExpandPanel() {
      if (!this.$slots.expand || this.expandLayoutLock) return
      const wrap = this.$refs.wrap
      if (!wrap) return
      this.expandLayoutLock = true
      try {
        const body = wrap.querySelector('.el-table__body-wrapper')
        const fixedRight = wrap.querySelector('.el-table__fixed-right')
        const fixedLeft = wrap.querySelector('.el-table__fixed:not(.el-table__fixed-right)')
        const bodyWidth = body?.clientWidth || 0
        let right = fixedRight?.getBoundingClientRect().width || 0
        let left = fixedLeft && fixedLeft !== fixedRight ? fixedLeft.getBoundingClientRect().width || 0 : 0
        if (left + right >= bodyWidth) {
          left = 0
          if (right >= bodyWidth) right = 0
        }
        const visible = Math.max(0, bodyWidth - right - left)
        const nextWidth = `${Math.floor(visible)}px`
        if (visible > 0 && wrap.style.getPropertyValue('--wb-expand-width').trim() !== nextWidth) {
          wrap.style.setProperty('--wb-expand-width', nextWidth)
        }
        const mainCell = wrap.querySelector('.el-table__body-wrapper .el-table__expanded-cell')
        const fixedCells = [...wrap.querySelectorAll('.el-table__fixed-right .el-table__expanded-cell, .el-table__fixed:not(.el-table__fixed-right) .el-table__expanded-cell')]
        const height = Math.round(mainCell?.getBoundingClientRect().height || 0)
        fixedCells.forEach((fixedCell) => {
          if (!height || Math.abs((parseFloat(fixedCell.style.height) || 0) - height) <= 1) return
          fixedCell.style.height = `${height}px`
          if (fixedCell.parentElement) fixedCell.parentElement.style.height = `${height}px`
        })
        if (typeof ResizeObserver === 'undefined') return
        if (!this.expandObserver) {
          this.expandObserver = new ResizeObserver(() => this.scheduleExpandLayout())
        }
        const watch = [body, fixedRight, fixedLeft, mainCell].filter(Boolean)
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
      const width = Math.round(Number(newWidth))
      if (!key || !width || this.isAnchored(key)) return
      this.columnWidths = { ...this.columnWidths, [key]: width }
      this.columnOrder().saveWidth(key, width)
    },
    onHeaderMouseDown(event, column) {
      if (event.button !== 0 || !event.shiftKey || this.isPinned(column.key) || this.isAnchored(column.key)) return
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
        if (!key || this.isPinned(key) || this.isAnchored(key)) continue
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
      const next = this.columnOrder().move(this.orderedColumns, move.from, move.to)
      if (next === this.orderedColumns) return
      const fixed = this.columnOrder().merge(next.map((column) => column.key))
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
  },
}
</script>

<style scoped>
.workbench-data-table {
  position: relative;
  width: 100%;
}

.workbench-data-table.is-column-moving {
  user-select: none;
}

.workbench-data-table.has-row-expand :deep(.el-table__expand-column) {
  width: 0 !important;
  min-width: 0 !important;
  padding: 0 !important;
  border: none !important;
}

.workbench-data-table.has-row-expand :deep(.el-table__expand-column .cell),
.workbench-data-table.has-row-expand :deep(.el-table__expand-icon) {
  display: none;
  width: 0;
  padding: 0;
  overflow: hidden;
}

.workbench-data-table.has-row-expand :deep(.el-table__expanded-cell) {
  padding: 0;
  background: var(--el-fill-color-lighter);
}

.wb-row-expand {
  position: sticky;
  left: 0;
  z-index: 2;
  box-sizing: border-box;
  width: var(--wb-expand-width, 100%);
  max-width: 100%;
  padding: 8px 12px 10px;
}

.workbench-data-table.has-row-expand :deep(.el-table__fixed-right .wb-row-expand),
.workbench-data-table.has-row-expand :deep(.el-table__fixed .wb-row-expand) {
  display: none !important;
}

.workbench-data-table.has-row-expand :deep(.el-table__fixed-right .el-table__expanded-cell),
.workbench-data-table.has-row-expand :deep(.el-table__fixed .el-table__expanded-cell) {
  padding: 0 !important;
  pointer-events: none;
  background: var(--el-fill-color-lighter) !important;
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
