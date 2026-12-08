# 分子与细胞 · A组构建

> 改造单交接进来，或自己新建。直接结题不建下游单；交质粒转染新建一张 `质粒转染`。相关：[合成与验证](../discovery/synthesis-progress.md) · [转染与表达](./transfection.md)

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
| `molecular.group_a.handoff` | `action` | 从改造单交接、直接结题、交到质粒转染 |

能进页面的人就能新建和改手填字段。上面三个交接动作没有 `molecular.group_a.handoff` 会被拒绝。页面码补进已经有 `molecular.page.transfection` 或 `molecular.page.library` 的权限包。交接码只给杨静、王雅洁的个人特批；王雅洁另有一条页面码特批。不新建角色，不加给 `system.*`。

## 2. 两种下单

内部工单号 `group_a_order_id` 为 `AGR-YYMMDD-六位随机大写字母数字`，创建时生成，唯一，只读。系统订单号 `system_order_no` 手填，新建和交接都不自动填，可空，最长 64。

- **自己新建**：字段自己填，来源改造单为空。
- **从改造单交接**：只能选 `discovery_synthesis_order.order_kind = 改造`。同一张合成单只能交出一张 A组单，再点提示已经交过。不批量生成已有改造单。抄完不再跟着合成单改，也不改合成单本身和它的 `updated_at`。

交接原样抄：项目编号、小鼠品系、PM、靶点、靶点编号、改造类型、改造方式、改造要求、母本序列。不抄改造结果，表上没有 `eng_result`。

## 3. 手填和策略地址

可改：系统订单号、项目编号、小鼠品系、PM、靶点、靶点编号、改造类型、改造方式、改造要求、母本序列、策略地址。状态、内部工单号、来源改造单、转染单号不接受保存接口改写。

项目策略地址两种：

- `strategy_url`：只允许 `http` 或 `https`，页面上可点开。
- 策略表格：`xlsx`、`xls`、`csv`。只存文件，不解析。放在现有上传目录 `uploads/group_a/` 下。

## 4. 结题

一张进行中的单只能走一条。

- **直接结题**：状态改为 `已结题`。不建转染单，不建合成单。
- **交质粒转染**：新建 `transfection_type = 质粒转染`、状态 `待转染` 的转染单。订单号用现有 `TRF-` 生成。抄项目编号、靶点、靶点编号、小鼠品系、PM。不建 PCR 转染，不写上机日期，不写来源发现 ID。交完 A组单状态改为 `已交转染`，`transfection_order_id` 记下转染单号。同一张只能交一次。

不改质粒版布局、待出库、检测与合成。

## 5. 接口

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| `POST` | `/list` | 页面 | 分页列表。`keyword` 搜内部工单号、系统订单号、项目、靶点、PM、小鼠品系、转染单号、来源改造单号；`status` 为 `进行中`、`已结题` 或 `已交转染` |
| `GET` | `/engineering_orders` | 交接 | 还没交过的改造单，不含改造结果 |
| `POST` | `/save` | 页面 | 新建或改手填字段。不传 `system_order_no` 就留空 |
| `POST` | `/handoff_synthesis` | 交接 | 请求体 `synthesis_id` 为合成单主键 |
| `POST` | `/conclude` | 交接 | 直接结题 |
| `POST` | `/handoff_transfection` | 交接 | 交到质粒转染 |
| `POST` | `/files/upload` | 页面 | 表单字段 `order_id`、`file` |
| `POST` | `/files/delete` | 页面 | 按文件 ID 删除 |
| `GET` | `/files/{file_id}` | 页面 | 下载 |

保存和文件上传删除走页面权限，审计用 `audit_quiet`。三个交接接口记操作日志。
