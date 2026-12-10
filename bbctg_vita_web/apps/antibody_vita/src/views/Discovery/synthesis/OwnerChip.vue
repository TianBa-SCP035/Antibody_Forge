<template>
  <el-tag
    v-if="tone"
    class="list-status-tag owner-chip"
    :class="`owner-tone-${tone}`"
    effect="plain"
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
/* 负责人色块是按人区分的数据色，不跟主题色板走。 */
.el-tag.owner-chip {
  max-width: 100%;
  vertical-align: middle;
  pointer-events: none;
}
.el-tag.owner-chip .el-tag__content {
  overflow: hidden;
  text-overflow: ellipsis;
}
.el-tag.owner-chip.owner-tone-unclaimed { --el-tag-text-color: #dd6b20; --el-tag-bg-color: #fff7ed; --el-tag-border-color: #fdba74; color: #dd6b20; background-color: #fff7ed; border-color: #fdba74; } /* theme-ok */
.el-tag.owner-chip.owner-tone-rose { --el-tag-text-color: #be185d; --el-tag-bg-color: #fdf2f8; --el-tag-border-color: #f9a8d4; color: #be185d; background-color: #fdf2f8; border-color: #f9a8d4; } /* theme-ok */
.el-tag.owner-chip.owner-tone-teal { --el-tag-text-color: #0f766e; --el-tag-bg-color: #f0fdfa; --el-tag-border-color: #99f6e4; color: #0f766e; background-color: #f0fdfa; border-color: #99f6e4; } /* theme-ok */
.el-tag.owner-chip.owner-tone-blue { --el-tag-text-color: #1d4ed8; --el-tag-bg-color: #eff6ff; --el-tag-border-color: #93c5fd; color: #1d4ed8; background-color: #eff6ff; border-color: #93c5fd; } /* theme-ok */
.el-tag.owner-chip.owner-tone-violet { --el-tag-text-color: #6d28d9; --el-tag-bg-color: #f5f3ff; --el-tag-border-color: #c4b5fd; color: #6d28d9; background-color: #f5f3ff; border-color: #c4b5fd; } /* theme-ok */
.el-tag.owner-chip.owner-tone-green { --el-tag-text-color: #15803d; --el-tag-bg-color: #f0fdf4; --el-tag-border-color: #86efac; color: #15803d; background-color: #f0fdf4; border-color: #86efac; } /* theme-ok */
.el-tag.owner-chip.owner-tone-indigo { --el-tag-text-color: #4338ca; --el-tag-bg-color: #eef2ff; --el-tag-border-color: #a5b4fc; color: #4338ca; background-color: #eef2ff; border-color: #a5b4fc; } /* theme-ok */
.el-tag.owner-chip.owner-tone-cyan { --el-tag-text-color: #0e7490; --el-tag-bg-color: #ecfeff; --el-tag-border-color: #67e8f9; color: #0e7490; background-color: #ecfeff; border-color: #67e8f9; } /* theme-ok */
.el-tag.owner-chip.owner-tone-fuchsia { --el-tag-text-color: #a21caf; --el-tag-bg-color: #fdf4ff; --el-tag-border-color: #f0abfc; color: #a21caf; background-color: #fdf4ff; border-color: #f0abfc; } /* theme-ok */
.el-tag.owner-chip.owner-tone-sky { --el-tag-text-color: #0369a1; --el-tag-bg-color: #f0f9ff; --el-tag-border-color: #7dd3fc; color: #0369a1; background-color: #f0f9ff; border-color: #7dd3fc; } /* theme-ok */
.el-tag.owner-chip.owner-tone-crimson { --el-tag-text-color: #b91c1c; --el-tag-bg-color: #fef2f2; --el-tag-border-color: #fca5a5; color: #b91c1c; background-color: #fef2f2; border-color: #fca5a5; } /* theme-ok */
.el-tag.owner-chip.owner-tone-emerald { --el-tag-text-color: #047857; --el-tag-bg-color: #ecfdf5; --el-tag-border-color: #6ee7b7; color: #047857; background-color: #ecfdf5; border-color: #6ee7b7; } /* theme-ok */
.el-tag.owner-chip.owner-tone-purple { --el-tag-text-color: #7e22ce; --el-tag-bg-color: #faf5ff; --el-tag-border-color: #d8b4fe; color: #7e22ce; background-color: #faf5ff; border-color: #d8b4fe; } /* theme-ok */
.el-tag.owner-chip.owner-tone-lime { --el-tag-text-color: #3f6212; --el-tag-bg-color: #f7fee7; --el-tag-border-color: #bef264; color: #3f6212; background-color: #f7fee7; border-color: #bef264; } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-unclaimed { --el-tag-text-color: #f6ad55; --el-tag-bg-color: rgba(221, 107, 32, 0.22); --el-tag-border-color: rgba(246, 173, 85, 0.55); color: #f6ad55; background-color: rgba(221, 107, 32, 0.22); border-color: rgba(246, 173, 85, 0.55); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-rose { --el-tag-text-color: #f9a8d4; --el-tag-bg-color: rgba(190, 24, 93, 0.22); --el-tag-border-color: rgba(249, 168, 212, 0.45); color: #f9a8d4; background-color: rgba(190, 24, 93, 0.22); border-color: rgba(249, 168, 212, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-teal { --el-tag-text-color: #5eead4; --el-tag-bg-color: rgba(15, 118, 110, 0.28); --el-tag-border-color: rgba(153, 246, 228, 0.45); color: #5eead4; background-color: rgba(15, 118, 110, 0.28); border-color: rgba(153, 246, 228, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-blue { --el-tag-text-color: #93c5fd; --el-tag-bg-color: rgba(29, 78, 216, 0.28); --el-tag-border-color: rgba(147, 197, 253, 0.45); color: #93c5fd; background-color: rgba(29, 78, 216, 0.28); border-color: rgba(147, 197, 253, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-violet { --el-tag-text-color: #c4b5fd; --el-tag-bg-color: rgba(109, 40, 217, 0.28); --el-tag-border-color: rgba(196, 181, 253, 0.45); color: #c4b5fd; background-color: rgba(109, 40, 217, 0.28); border-color: rgba(196, 181, 253, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-green { --el-tag-text-color: #86efac; --el-tag-bg-color: rgba(21, 128, 61, 0.28); --el-tag-border-color: rgba(134, 239, 172, 0.45); color: #86efac; background-color: rgba(21, 128, 61, 0.28); border-color: rgba(134, 239, 172, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-indigo { --el-tag-text-color: #a5b4fc; --el-tag-bg-color: rgba(67, 56, 202, 0.28); --el-tag-border-color: rgba(165, 180, 252, 0.45); color: #a5b4fc; background-color: rgba(67, 56, 202, 0.28); border-color: rgba(165, 180, 252, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-cyan { --el-tag-text-color: #67e8f9; --el-tag-bg-color: rgba(14, 116, 144, 0.28); --el-tag-border-color: rgba(103, 232, 249, 0.45); color: #67e8f9; background-color: rgba(14, 116, 144, 0.28); border-color: rgba(103, 232, 249, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-fuchsia { --el-tag-text-color: #f0abfc; --el-tag-bg-color: rgba(162, 28, 175, 0.28); --el-tag-border-color: rgba(240, 171, 252, 0.45); color: #f0abfc; background-color: rgba(162, 28, 175, 0.28); border-color: rgba(240, 171, 252, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-sky { --el-tag-text-color: #7dd3fc; --el-tag-bg-color: rgba(3, 105, 161, 0.28); --el-tag-border-color: rgba(125, 211, 252, 0.45); color: #7dd3fc; background-color: rgba(3, 105, 161, 0.28); border-color: rgba(125, 211, 252, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-crimson { --el-tag-text-color: #fca5a5; --el-tag-bg-color: rgba(185, 28, 28, 0.28); --el-tag-border-color: rgba(252, 165, 165, 0.45); color: #fca5a5; background-color: rgba(185, 28, 28, 0.28); border-color: rgba(252, 165, 165, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-emerald { --el-tag-text-color: #6ee7b7; --el-tag-bg-color: rgba(4, 120, 87, 0.28); --el-tag-border-color: rgba(110, 231, 183, 0.45); color: #6ee7b7; background-color: rgba(4, 120, 87, 0.28); border-color: rgba(110, 231, 183, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-purple { --el-tag-text-color: #d8b4fe; --el-tag-bg-color: rgba(126, 34, 206, 0.28); --el-tag-border-color: rgba(216, 180, 254, 0.45); color: #d8b4fe; background-color: rgba(126, 34, 206, 0.28); border-color: rgba(216, 180, 254, 0.45); } /* theme-ok */
html.dark .el-tag.owner-chip.owner-tone-lime { --el-tag-text-color: #d9f99d; --el-tag-bg-color: rgba(63, 98, 18, 0.28); --el-tag-border-color: rgba(190, 242, 100, 0.45); color: #d9f99d; background-color: rgba(63, 98, 18, 0.28); border-color: rgba(190, 242, 100, 0.45); } /* theme-ok */
</style>
