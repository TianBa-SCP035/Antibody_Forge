<template>
  <el-tag
    v-if="tone"
    class="list-status-tag owner-chip"
    :class="`owner-tone-${tone}`"
    effect="dark"
    disable-transitions
  >{{ label }}</el-tag>
</template>

<script>
import { ElTag } from 'element-plus'

import { ownerChipTone } from './ownerChip'

export default {
  name: 'OwnerChip',
  components: { ElTag },
  props: {
    value: { type: String, default: '' },
  },
  computed: {
    label() {
      return String(this.value ?? '').trim()
    },
    tone() {
      return ownerChipTone(this.value)
    },
  },
}
</script>

<style>
/* 负责人色块是按人区分的数据色，不跟主题色板走。明暗都是深色实底、白字，边框跟底色一致。 */
.el-tag.owner-chip {
  max-width: 100%;
  vertical-align: middle;
  pointer-events: none;
}
.el-tag.owner-chip .el-tag__content {
  overflow: hidden;
  text-overflow: ellipsis;
}
.el-tag.owner-chip.owner-tone-unclaimed { --el-tag-text-color: #fff; --el-tag-bg-color: #dd6b20; --el-tag-border-color: #dd6b20; color: #fff; background-color: #dd6b20; border-color: #dd6b20; } /* theme-ok */
.el-tag.owner-chip.owner-tone-rose { --el-tag-text-color: #fff; --el-tag-bg-color: #be185d; --el-tag-border-color: #be185d; color: #fff; background-color: #be185d; border-color: #be185d; } /* theme-ok */
.el-tag.owner-chip.owner-tone-teal { --el-tag-text-color: #fff; --el-tag-bg-color: #0f766e; --el-tag-border-color: #0f766e; color: #fff; background-color: #0f766e; border-color: #0f766e; } /* theme-ok */
.el-tag.owner-chip.owner-tone-blue { --el-tag-text-color: #fff; --el-tag-bg-color: #1d4ed8; --el-tag-border-color: #1d4ed8; color: #fff; background-color: #1d4ed8; border-color: #1d4ed8; } /* theme-ok */
.el-tag.owner-chip.owner-tone-violet { --el-tag-text-color: #fff; --el-tag-bg-color: #6d28d9; --el-tag-border-color: #6d28d9; color: #fff; background-color: #6d28d9; border-color: #6d28d9; } /* theme-ok */
.el-tag.owner-chip.owner-tone-green { --el-tag-text-color: #fff; --el-tag-bg-color: #15803d; --el-tag-border-color: #15803d; color: #fff; background-color: #15803d; border-color: #15803d; } /* theme-ok */
.el-tag.owner-chip.owner-tone-indigo { --el-tag-text-color: #fff; --el-tag-bg-color: #4338ca; --el-tag-border-color: #4338ca; color: #fff; background-color: #4338ca; border-color: #4338ca; } /* theme-ok */
.el-tag.owner-chip.owner-tone-cyan { --el-tag-text-color: #fff; --el-tag-bg-color: #0e7490; --el-tag-border-color: #0e7490; color: #fff; background-color: #0e7490; border-color: #0e7490; } /* theme-ok */
.el-tag.owner-chip.owner-tone-fuchsia { --el-tag-text-color: #fff; --el-tag-bg-color: #a21caf; --el-tag-border-color: #a21caf; color: #fff; background-color: #a21caf; border-color: #a21caf; } /* theme-ok */
.el-tag.owner-chip.owner-tone-sky { --el-tag-text-color: #fff; --el-tag-bg-color: #0369a1; --el-tag-border-color: #0369a1; color: #fff; background-color: #0369a1; border-color: #0369a1; } /* theme-ok */
.el-tag.owner-chip.owner-tone-crimson { --el-tag-text-color: #fff; --el-tag-bg-color: #b91c1c; --el-tag-border-color: #b91c1c; color: #fff; background-color: #b91c1c; border-color: #b91c1c; } /* theme-ok */
.el-tag.owner-chip.owner-tone-emerald { --el-tag-text-color: #fff; --el-tag-bg-color: #047857; --el-tag-border-color: #047857; color: #fff; background-color: #047857; border-color: #047857; } /* theme-ok */
.el-tag.owner-chip.owner-tone-purple { --el-tag-text-color: #fff; --el-tag-bg-color: #7e22ce; --el-tag-border-color: #7e22ce; color: #fff; background-color: #7e22ce; border-color: #7e22ce; } /* theme-ok */
.el-tag.owner-chip.owner-tone-lime { --el-tag-text-color: #fff; --el-tag-bg-color: #3f6212; --el-tag-border-color: #3f6212; color: #fff; background-color: #3f6212; border-color: #3f6212; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-unclaimed { --el-tag-text-color: #fff; --el-tag-bg-color: #dd6b20; --el-tag-border-color: #dd6b20; color: #fff; background-color: #dd6b20; border-color: #dd6b20; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-rose { --el-tag-text-color: #fff; --el-tag-bg-color: #be185d; --el-tag-border-color: #be185d; color: #fff; background-color: #be185d; border-color: #be185d; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-teal { --el-tag-text-color: #fff; --el-tag-bg-color: #0f766e; --el-tag-border-color: #0f766e; color: #fff; background-color: #0f766e; border-color: #0f766e; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-blue { --el-tag-text-color: #fff; --el-tag-bg-color: #1d4ed8; --el-tag-border-color: #1d4ed8; color: #fff; background-color: #1d4ed8; border-color: #1d4ed8; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-violet { --el-tag-text-color: #fff; --el-tag-bg-color: #6d28d9; --el-tag-border-color: #6d28d9; color: #fff; background-color: #6d28d9; border-color: #6d28d9; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-green { --el-tag-text-color: #fff; --el-tag-bg-color: #15803d; --el-tag-border-color: #15803d; color: #fff; background-color: #15803d; border-color: #15803d; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-indigo { --el-tag-text-color: #fff; --el-tag-bg-color: #4338ca; --el-tag-border-color: #4338ca; color: #fff; background-color: #4338ca; border-color: #4338ca; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-cyan { --el-tag-text-color: #fff; --el-tag-bg-color: #0e7490; --el-tag-border-color: #0e7490; color: #fff; background-color: #0e7490; border-color: #0e7490; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-fuchsia { --el-tag-text-color: #fff; --el-tag-bg-color: #a21caf; --el-tag-border-color: #a21caf; color: #fff; background-color: #a21caf; border-color: #a21caf; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-sky { --el-tag-text-color: #fff; --el-tag-bg-color: #0369a1; --el-tag-border-color: #0369a1; color: #fff; background-color: #0369a1; border-color: #0369a1; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-crimson { --el-tag-text-color: #fff; --el-tag-bg-color: #b91c1c; --el-tag-border-color: #b91c1c; color: #fff; background-color: #b91c1c; border-color: #b91c1c; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-emerald { --el-tag-text-color: #fff; --el-tag-bg-color: #047857; --el-tag-border-color: #047857; color: #fff; background-color: #047857; border-color: #047857; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-purple { --el-tag-text-color: #fff; --el-tag-bg-color: #7e22ce; --el-tag-border-color: #7e22ce; color: #fff; background-color: #7e22ce; border-color: #7e22ce; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-lime { --el-tag-text-color: #fff; --el-tag-bg-color: #3f6212; --el-tag-border-color: #3f6212; color: #fff; background-color: #3f6212; border-color: #3f6212; } /* theme-ok */
/* 全阴、已取消的整行字色写在 .el-tag 上，比上面的 tone 更具体。这里只把负责人色块的字压回白，别的格子仍红或蓝。 */
.table-card tr.is-synthesis-row-red > td .el-tag.list-status-tag.owner-chip,
.table-card tr.is-synthesis-row-blue > td .el-tag.list-status-tag.owner-chip,
html.dark .table-card tr.is-synthesis-row-red > td .el-tag.list-status-tag.owner-chip,
html.dark .table-card tr.is-synthesis-row-blue > td .el-tag.list-status-tag.owner-chip {
  --el-tag-text-color: #fff; /* theme-ok */
  color: #fff; /* theme-ok */
}
</style>
