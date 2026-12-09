# 发现旧工作台

> 抗体发现里单独的只读页，灌入千鼠万抗 21–24 年 Beacon 上机表。不写回发现工作台，不做编辑和交接。

## 1. 入口与权限

| 项目 | 值 |
|---|---|
| 页面路由 | `/discovery/legacy-workbench`（`LegacyWorkbench.vue`） |
| 菜单 | 抗体发现 → 发现旧工作台，开关 `menu.discovery.legacy_workbench` |
| 接口前缀 | `/api/discovery/legacy-workbench` |
| 页面权限 | `discovery.page.legacy_workbench`，只查 |

页面码加进 `discovery_admin`。不进 `visitor_readonly`，不给 `system.*`。

## 2. 数据

表 `discovery_legacy_workbench`。来源文件工作表「21-24年上机」。表头按原表顺序，共 25 列。源行号 `source_row_no` 记 Excel 行号。

另有 `corrected_plate_no`（校正板号，VARCHAR(500)，可空）。加列不回填，已有 1545 行这一列全空，页面只读展示，不往里写。`grade`（级别）仍在库里和列表接口里，页面不显示。

核对结果：表头在第 1 行，最后一条在第 1546 行，中间没有空行，非空数据 **1545** 行。任务书上的 1546 是末行号。按非空数据行灌入，空行不灌。表头少列、多列、改名，或行数不是 1545，都不插。表里已经有行就不再插。

日期按单元格原格式写成文本：`mm-dd-yy` 写成 `01-04-21`，`yyyy/mm/dd` 写成 `2020/12/30`。数字写成不带小数的原文。空单元格留空。无表头的第 26 列（个别格子是 1）不灌。

不写 `discovery_workbench`。

## 3. 列表

能按靶点、上机日期、鼠型、PM 筛选，都是包含匹配。默认按源行号从早到晚。只读，没有保存和交接。

列表显示「校正板号」，默认在「板号」右边，格子随接口返回，现有行是空的。不显示「级别」。库字段 `grade` 和接口返回都保留，数据不动。其余列默认仍按原表顺序。

表头按住拖动可调整列顺序，校正板号也在可拖列里。顺序记在当前浏览器（localStorage 键 `discoveryLegacyWorkbenchColumnOrder`），刷新还在。不写库，不改后端默认列顺序。已经存过的旧顺序里没有校正板号时，这一列仍插在板号右边，不追加到末尾；拖过并保存之后按保存的位置。

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| `POST` | `/list` | 页面 | 分页列表。不记操作日志 |

灌入记一条审计：`source=system`，`operator_name=九头虫（机器人）`，`affected_count` 为灌入行数。
