# 分子与细胞 · A组构建

> 自己新建，或从合成与验证的改造单下过来。直接结题不建下游单；交质粒转染新建一张 `质粒转染`。相关：[合成与验证](../discovery/synthesis-progress.md) · [转染与表达](./transfection.md)

## 1. 入口与权限

| 项目 | 值 |
|---|---|
| 页面路由 | `/molecular-cell/group-a`（`GroupAList.vue`，菜单在检测与合成后面） |
| 一级菜单开关 | `menu.molecular_cell` |
| 页面菜单开关 | `menu.molecular_cell.group_a` |
| 接口前缀 | `/api/molecular-cell/group-a` |

| 权限码 | 类型 | 允许的操作 |
|---|---|---|
| `molecular.page.group_a` | `page` | 打开页面、查询、新建、改手填字段、上传和下载策略表格 |
| `molecular.group_a.handoff` | `action` | 直接结题、交到质粒转染 |
| `molecular.group_a.place_from_synthesis` | `action` | 在合成与验证把改造单下到 A组 |

能进页面的人就能新建和改手填字段。直接结题、交质粒转染没有 `molecular.group_a.handoff` 会被拒绝。下单按钮和 `POST /handoff_synthesis` 只认 `molecular.group_a.place_from_synthesis`，不认交接码。页面码补进已经有 `molecular.page.transfection` 或 `molecular.page.library` 的权限包。交接码只给杨静、王雅洁的个人特批；王雅洁另有一条页面码特批。下单码不进角色权限包，另给彭湃、闫忠泽个人特批。不新建角色，不加给 `system.*`。

## 2. 两种下单

内部工单号 `group_a_order_id` 为 `AGR-YYMMDD-六位随机大写字母数字`，创建时生成，唯一，只读。系统订单号 `system_order_no` 手填，新建和交接都不自动填，可空，最长 64。紧跟其后四列都可空、不回填：原订单号 `source_order_no`（最长 64）、送测转码 `synthesis_code`（最长 64）、工单批次 `batch_label`（最长 255）、检测备注 `detection_remark`（最长 1000）。检测备注的来源是合成单已有的 `remark`（列注释仍是「备注」，没有另一列），页面文案写「检测备注」。

- **自己新建**：字段自己填，来源改造单为空。A组页不再提供从改造单交接。
- **从合成与验证下单**：合成与验证操作列的「下单」，只出现在 `order_kind = 改造` 的行（顶部「序列改造」卡 `view_group=engineering`）。确认「把这张改造单交成一张 A组单？这张单会改成待构建，之后跟着 A 组和转染的状态走。」后调用本模块 `POST /handoff_synthesis`。同一张合成单只能交出一张 A组单，再点提示已经交过。不批量生成已有改造单。抄进 A组的字段之后不再跟着合成单改。来源单只把 `status` 改成 `待构建`，其它字段不回写。

交接原样抄：项目编号、小鼠品系、PM、靶点、靶点编号、改造类型、改造方式、改造要求、母本序列，以及合成单的合成订单号 `order_no`、送测转码 `synthesis_code`、工单批次 `batch_label`，分别写入 `source_order_no`、`synthesis_code`、`batch_label`。合成单 `remark` 写入 `detection_remark`：空或整段空白存 NULL，有字则保留换行，不截断。空白的订单号、转码、批次也抄成空。不抄改造结果，表上没有 `eng_result`。这四项抄进 A组单后不再跟着合成单改。列表显示库存的 `source_order_no`，不用合成单实时的 `order_no` 盖掉。`source_synthesis_no` 仍从来源改造单取。手建的单这四格留空。已有行不回填。

## 3. 手填和策略地址

可改：系统订单号、原订单号、测转码、工单批次、检测备注、项目编号、小鼠品系、PM、靶点、靶点编号、改造类型、改造方式、改造要求、母本序列、策略地址、开始日期、结题日期。状态、内部工单号、来源改造单、转染单号不接受保存接口改写。

原订单号、测转码、工单批次、检测备注有 `molecular.page.group_a` 就能手填，不另加权限码。页面标签是原订单号、测转码、工单批次、检测备注；送测转码的列注释仍是「送测转码」。空着存 NULL。检测备注手填保留换行。超长拒绝，不改原来的值。只改这四列时不动状态、开始日期、结题日期。直接结题不写这四列。交质粒转染不改 A组单上的这四列。

主列表是大号表（`size="large"`、`list-data-table`），表头浅底加粗。状态是彩色标签，点不开。进行中是蓝色（primary），已结题、已交转染以及旧的结题、已完成是绿色（success）。状态文字不改。

`start_date`（开始日期）和 `conclude_date`（结题日期）是可空日期，列名与 B组相同，没有 `end_date`。旧单这两列空着，不回填。主列表在状态后面有「开始时间」「结束时间」，分别对应这两列。没填且未处于终态（`已结题`、`已交转染`）时，有 `molecular.page.group_a` 的人看到黄按钮「开始」，结束时间没填时看到绿按钮「完成」；点一下把对应空日期写成点击当天（`YYYY-MM-DD`），不改状态，不走直接结题，也不打开详情。已处于终态的工单不再显示「开始」按钮，接口也拒绝再点「开始」。已经有日期的格子只显示日期，不再显示按钮，也不会改掉已有日期。没有页面权限的人只看到日期或 `-`，没有按钮。详情里不再显示开始日期。结题日期仍在详情里，旁边的「今天」把 `conclude_date` 写成当天并保存，不改状态；再点一次仍写成当天。直接结题只改状态，不写这两列。

项目策略地址两种：

- `strategy_url`：只允许 `http` 或 `https`，页面上可点开。
- 策略表格：`xlsx`、`xls`、`csv`。只存文件，不解析。放在现有上传目录 `uploads/group_a/` 下。

## 4. 结题

一张进行中的单只能走一条。

- **直接结题**：状态改为 `已结题`。不写开始日期和结题日期，不建转染单，不建合成单，不改来源合成单状态。
- **交质粒转染**：新建 `transfection_type = 质粒转染`、状态 `待转染` 的转染单。订单号用现有 `TRF-` 生成。抄项目编号、靶点、靶点编号、小鼠品系、PM，并把 A组的 `source_order_no`、`synthesis_code`、`batch_label` 写入转染单同名列，把 `detection_remark` 原样写入转染单的 `detection_remark`（空白存 NULL，有字保留换行）。不写入转染单的 `remark`。不建 PCR 转染，不写上机日期，不写来源发现 ID。交完 A组单状态改为 `已交转染`，`transfection_order_id` 记下转染单号；有来源改造单时，那张单的 `status` 改成 `待转染`，其它列不动。同一张只能交一次。

点列表「开始」（保存带 `mark_started`）时，若这张 A组单有 `source_synthesis_order_id`，且原单还不是 `待转染`、`转染中`、`待检测`，把原单改成 `构建中`。已经在这三个状态的不退回去。不改原单其它列。旧单不回填，下次点开始、交转染时再按这个规则改。

不改质粒版布局、待出库、检测与合成。

## 5. 接口

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| `POST` | `/list` | 页面 | 分页列表。`keyword` 搜内部工单号、系统订单号、项目、靶点、PM、小鼠品系、转染单号、来源改造单号；`status` 为 `进行中`、`已结题` 或 `已交转染` |
| `POST` | `/save` | 页面 | 新建或改手填字段。不传 `system_order_no` 就留空 |
| `POST` | `/handoff_synthesis` | 下单 | 请求体 `synthesis_id` 为合成单主键。只要 `molecular.group_a.place_from_synthesis` |
| `POST` | `/conclude` | 交接 | 直接结题 |
| `POST` | `/handoff_transfection` | 交接 | 交到质粒转染 |
| `POST` | `/files/upload` | 页面 | 表单字段 `order_id`、`file` |
| `POST` | `/files/delete` | 页面 | 按文件 ID 删除 |
| `GET` | `/files/{file_id}` | 页面 | 下载 |

保存和文件上传删除走页面权限，审计用 `audit_quiet`。下单、直接结题、交质粒转染记操作日志。
