# 认证与权限

本文说明 Antibody Forge 的**完整权限逻辑**：数据模型、生效规则、前后端分工，以及血清业务的**项目负责人**二次校验。

## 1. 模型总览

权限采用 **RBAC + 权限包 + 个人覆盖**，与 `sys_user` 上的部门/组别等组织字段**解耦**。

`require`、`require_managed_view` 和 `require_holder` 共用权限码登记与审计校验。普通权限用 `UserContext.allows()`；管理台查询、预览和导出用 `can_view_managed()`，允许超管查看。管理人操作用 `holds()`，总管理权限码只在 `HOLDER_ADMIN_PERMISSIONS` 登记的模块（`molecular` 对应 `molecular.total_admin`）内生效；审核动作与检测整屏操作指定 `include_total_admin=False`，必须实际持有对应权限码。首页快捷入口、登录起始页与侧栏均用 `routeAccessRoles` 构造菜单身份。

入库记录和出库审核的菜单、入口和未读查询沿用对应页面的查看条件，不依赖旧页面码。只读用户、仅持审核码的用户和超管不因可见获得管理人角标。父菜单只汇总当前可见的子菜单，切换账号后重新计算。LNP 父菜单合计抗原下单和每周需求，不计入 mRNA 库。

```mermaid
erDiagram
  sys_user ||--o{ sys_user_role : has
  sys_role ||--o{ sys_user_role : assigned
  sys_role ||--o{ sys_role_permission_bundle : grants
  sys_permission_bundle ||--o{ sys_role_permission_bundle : linked
  sys_permission_bundle ||--o{ sys_permission_bundle_item : contains
  sys_user ||--o{ sys_user_permission_override : exception

  sys_user {
    bigint id PK
    boolean is_superuser
  }
  sys_role {
    string code UK
    string status
  }
  sys_permission_bundle {
    string code UK
  }
  sys_permission_bundle_item {
    string permission_code
  }
  sys_user_permission_override {
    string effect
  }
```

| 表 | 作用 |
|----|------|
| `sys_user` | 账号；`is_superuser`  bypass 常规权限汇总 |
| `sys_role` | 角色（示例：`guest`、`operator`、`system_admin`；生产可完全自定义） |
| `sys_permission_bundle` | 权限包，便于按岗位批量授权 |
| `sys_permission_bundle_item` | 包 ↔ 权限码多对多 |
| `sys_user_role` | 用户 ↔ 角色 |
| `sys_role_permission_bundle` | 角色 ↔ 权限包 |
| `sys_user_permission_override` | 个人例外：`allow` / `deny` |
| `sys_feature_flag` | 菜单/功能/任务开关的管理员覆盖值（**非** RBAC，见 §7） |
| `sys_operation_log` | 操作日志摘要 |
| `sys_operation_log_item` | 操作日志实体/字段明细 |

**权限点不在库里**：每个模块在自己的 `permissions.py` 用 `page()` / `action()` / `data()` 声明权限点（名称、类型、资源、403 文案），`modules/registry.py` 汇总成 `PERMISSIONS`；权限管理页、有效权限、操作日志动作名都读它。授权表里代码已不登记的权限码运行时忽略。

DDL 与示例权限包、角色见 [vita-database.sql](./vita-database.sql)。

## 2. 权限点编码约定

格式：`<模块>.<资源类别>.<动作>`，例如 `serum.project.edit`。

| `type` | 含义 | 典型用途 |
|--------|------|----------|
| `page` | 页面级 | 控制路由 `meta.authority`、能否进入某页 |
| `action` | 操作级 | 控制按钮显隐；后端写接口及少量读接口用 `require(...)` 检查 |
| `data` | 数据范围 | 不放行接口，由模块按它收窄能看、能改的数据（能不能改仍看 `action` 权限），如文库构建按建库类型限定（见 [library-construction.md](./modules/molecular-cell/library-construction.md) §1） |

### 2.1 血清模块（`serum.*`）

| 权限码 | 类型 | 说明 |
|--------|------|------|
| `serum.page.workbench` | page | 免疫工作台（查看） |
| `serum.workbench.edit` | action | 免疫工作台全部编辑，供管理员使用 |
| `serum.workbench.draft_edit` | action | 新建、复制及维护草稿；只能编辑/删除“草稿”，不能改状态、审核结果、是否可开展、审核人，不能开展或下架 |
| `serum.workbench.support_edit` | action | 只编辑“小鼠后勤”和“抗原”字段，并可填写抗原活性验证；不能新增、复制、删除、开展、下架或修改其他分区 |
| `serum.page.list` | page | 免疫实验列表 |
| `serum.page.detail` | page | 详情页、免疫 LNP 下单中转列表与导出 |
| `serum.lnp_handoff.edit` | action | 中转手填和确认（`serum.project.edit` 或 `serum.project.edit_all` 同样可操作），均须同时具 `serum.page.detail` |
| `serum.page.edit` | page | 编辑页 |
| `serum.page.titer` | page | 效价数据页 |
| `serum.page.titer_order` | page | 效价实验列表、阻断实验（同一权限，不另登记） |
| `serum.page.cell` | page | 细胞及库存页 |
| `serum.project.create` | action | 新建项目 |
| `serum.project.edit` | action | 编辑**本人负责**项目 |
| `serum.project.edit_all` | action | 编辑**任意**项目（含改负责人） |
| `serum.project.delete` | action | 删除项目 |
| `serum.status.update` | action | 快速改状态（§4.2） |
| `serum.status.auto_update` | action | 批量自动更新状态 |
| `serum.mouse.export` | action | 导出小鼠免疫数据 |
| `serum.cage.update` | action | 更新笼位 |
| `serum.titer.edit` | action | 编辑效价（免疫负责人、效价负责人，或 `edit_all`） |
| `serum.titer.edit_all` | action | 编辑任意项目效价 |
| `serum.file.manage` | action | 效价附件增删改 |
| `serum.cell.view` | action | 细胞库存数据（进页面还需 `serum.page.cell`） |
| `serum.cell.prep_status.update` | action | 更新任意项目制备状态（细胞库存页） |
| `serum.titer_order.edit` | action | 新建/编辑效价工单（含批次信息：笼位、采血、只数、检测方法等）；对已有工单提交空载荷或未知字段也要求此权限，避免借保存接口读取工单 |
| `serum.titer_order.delete` | action | 删除效价工单 |
| `serum.titer_order.owner.edit` | action | 编辑效价负责人列 |
| `serum.titer_order.record.edit` | action | 编辑检测日期、备注、效价小结、实验记录本（需为效价或免疫负责人，或 `record.edit_all`）；血清状态、检测优先级仅需本权限。阻断选鼠确定、阻断结论和实验材料与检测记录相同，需本权限且为效价或免疫负责人，或 `record.edit_all`。是否测阻断只在免疫方案里改 |
| `serum.titer_order.record.edit_all` | action | 编辑任意工单检测记录字段（含效价小结） |

### 2.2 镁伽模块（`mega.*`）

| 权限码 | 类型 | 说明 |
|--------|------|------|
| `mega.page.flow_work_order` | page | 流式工单总览与详情 |
| `mega.flow_work_order.edit` | action | 保存、校验、删除、作废工单 |
| `mega.flow_work_order.dispatch` | action | 发送、撤回/停止/继续、确认执行、完成/失败及设备暂停确认等调度操作 |

**Labillion 回调** `POST /api/mega-automation/labillion/callback` **无需登录**（镁伽服务器推送）；路由不挂权限依赖，进入业务处理后恒返回 HTTP 200。来源校验可选：配置 `LABILLION_CALLBACK_TOKEN`（请求头 `X-Callback-Token`）或 `LABILLION_CALLBACK_IPS` 后，不满足的请求返回 401 / 403，不进业务处理；设备回传 `POST /api/order-experiment/sync` 同理，对应 `ORDER_SYNC_TOKEN` / `ORDER_SYNC_IPS`。实现见 `modules/auth/external.py`，配置说明见 [deploy.md](./deploy.md)。

**亲和力检测外部下单** `POST /api/discovery/affinity-detection/receive` 校验请求头 `X-Callback-Token`（`AFFINITY_RECEIVE_TOKEN` 未配置时拒绝接收），无需登录，也不校验来源 IP。操作审计为「接收亲和力检测订单」。上游传入的 `created_by` 是业务创建人，不代表登录身份；实验项目编号已存在则更新该单，否则新建。请求使用 `application/json`，附件通过 `files` 对象或数组传 `fileName` 和 `filePath`，下载时再按路径去 OSS 取文件。接收令牌不授予列表、下载、排班或上传实验结果权限。页面本地新增已关闭，`/create` 拒绝建单。

**主动状态同步** `POST .../sync-labillion-status` 使用 `mega.page.flow_work_order`（与详情只读同级），供详情页进入时拉取镁伽最新状态；不登记人员权限动作映射，审计操作名为「同步镁伽状态」，实际数据变化仍由通用审计自动记录。

**手动执行定时任务** `POST /api/system/features/jobs/run` 需 `system.feature.manage`；body `{ "job_code": "job.xxx" }`。后台线程执行，结果记入 `sys_job_run_log` 与操作日志。

镁伽接口**无**项目负责人式行级归属，仅按上述权限点鉴权。

### 2.3 千鼠万抗（`atlas.*`）

| 权限码 | 类型 | 说明 |
|--------|------|------|
| `atlas.page.target_library` | page | 靶点库列表与详情浏览 |

靶点库为只读模块；列表与详情接口均使用该页面权限，没有写接口和操作日志。

### 2.4 抗体发现与抗体检测（`discovery.*`）

| 权限码 | 类型 | 说明 |
|--------|------|------|
| `discovery.page.workbench` | page | 发现工作台，不含噬菌体 |
| `discovery.page.phage` | page | 噬菌体列表、筛选和附件下载。独立授权，不继承发现工作台权限 |
| `discovery.phage.create` | action | 新增噬菌体来源记录，并可同时写入文库构建数据，须同时拥有 `discovery.page.phage`。也可在文库构建数据弹窗新增文库，或在产生数据展示页、编辑弹窗追加噬菌体产生数据；没有文库构建数据时仍可追加，新记录直接挂在该来源下。追加产生数据还须有 `discovery.phage.edit` 才能改已有记录。不自动加入已有权限包 |
| `discovery.phage.edit` | action | 编辑任一噬菌体记录、文库构建数据和附件，须同时拥有 `discovery.page.phage`。也可拖动噬菌体产生数据，改挂到有建库编号的文库下，或拖出后挂回当前来源。与新增权限分开，不自动加入已有权限包 |
| `discovery.phage.delete` | action | 删除一条文库构建数据并保留其下产生数据，或删除产生数据展示页中的单条噬菌体产生数据及附件，或删除当前主表行及其全部文库构建明细、产生数据和附件。须同时拥有 `discovery.page.phage`。独立授权，不随编辑权限授予，不删除关联工单 |
| `discovery.phage.handoff` | action | 须同时拥有 `discovery.page.phage`。可新建或补充噬菌体展示工单、提交噬菌体 NGS 样品表单，或为当前记录独立建检测单并复制质控附件。文库交接遵循建库类型编辑范围和样品权限。单独授权并记录交接审计，不授予检测与合成页面编辑权 |
| `discovery.page.legacy_workbench` | page | 发现旧工作台列表。加进 discovery_admin，不进 visitor_readonly，不给 system.* |
| `discovery.legacy_workbench.edit` | action | 编辑发现旧工作台：改已有行上页面显示的格子（工作台 12 列，Excel 为除级别外的全部列，含校正板号）。不能新建、删除、改级别、源行号和主键。只登记权限目录，不进权限包 |
| `discovery.workbench.edit` | action | 发现工作台全部编辑：新增、保存、删除、排序安排，可交接文库 |
| `discovery.workbench.immune_edit` | action | 发现工作台免疫编辑：可新增、保存其他字段（含血清效价）、删除、冻存和既往筛选，可从效价下发。不能改状态、优先级、负责人、排序、筛选抗原、阳性细胞数、板号，不能排序，不能交接文库 |
| `discovery.page.ngs` | page | NGS测序列表 |
| `discovery.ngs.edit` | action | NGS测序编辑：新建、保存、删除、送合成；也可从文库构建交接 |
| `discovery.page.package_stats` | page | 分包统计。有这个码能看见并打开页面、拉列表，也能看和下载材料信息 |
| `discovery.package_stats.edit` | action | 编辑分包统计的预期包数、课题状态、PM 反馈（催加急、没有功能抗体需要开免疫、处理人；处理人可在列表格子里下拉）以及单行刷新（同时须具 `discovery.page.package_stats`）。也能上传、删除材料信息。页面不改负责人 |
| `discovery.package_stats.feedback` | action | 填写分包统计PM反馈。只登记，不进默认只读包。须同时具 `discovery.page.package_stats`。只能改催加急、没有功能抗体需要开免疫、处理人；处理人可在列表格子里下拉（候选动态取持有 `discovery.package_stats.edit` 的在职账号，空库回退默认名单），可清空。也能上传、删除材料信息。不能改预期包数、课题状态、负责人，不能单行刷新。已有 `discovery.package_stats.edit` 的人行为不变 |
| `discovery.package_stats.material` | action | 上传分包统计材料信息。只登记，不进角色包。须同时具 `discovery.page.package_stats`。只能上传、删除材料信息，不能填催加急、没有功能抗体需要开免疫、处理人，不能改预期、课题状态，不能单行刷新 |
| `discovery.page.affinity_detection` | page | 查看亲和力检测列表、年月统计和排班，加密下载订单附件、实验结果、原始数据。以下三项操作均须同时具备此权限 |
| `discovery.affinity_detection.create` | action | 原页面新增权限。本地新增已关闭，接口拒绝建单 |
| `discovery.affinity_detection.schedule` | action | 保存亲和力检测排班、记录本号、实验项目分类、项目状态和备注 |
| `discovery.affinity_detection.result` | action | 上传或移除当前订单的实验结果和原始数据，不可移除订单附件 |
| `discovery.page.flow_detection` | page | 查看流式检测预览页，不授予「流式待检测」访问权限 |
| `discovery.page.synthesis_progress` | page | 合成与验证列表与外部订单比对 |
| `discovery.synthesis_progress.edit` | action | 合成与验证全部编辑：新增、保存、批量粘贴、把负责人标记为「无人问津」（或取消标记）、删除、采用来源变更及手动同步合成订单；只有此权限能看到全部合成公司（其他人看到 `***`，改造实验员只能看到改造类工单的） |
| `discovery.synthesis_progress.pm_edit` | action | PM操作合成与验证：新建工单（PM 自动填本人且不可改，负责人不可填）、认领「无人问津」合成结果（不限工单归属），认领 7 天内可改回「无人问津」，不能改给他人；仅限归属本人的工单（有负责人时只归负责人，负责人为空或「无人问津」时归 PM）可编辑项目与改造需求字段（项目编号、课题类型、靶点、小鼠品系、优先级、排序、订单性质、供应方式、改造类型/方式/母本/要求、备注）、调整排序及删除待下单工单；不能改 PM、实验号、靶点类型 |
| `discovery.synthesis_progress.eng_edit` | action | 改造实验员操作合成与验证：只管改造、内部转染、改亚型的工单。可新建这类工单（下单人填本人，PM 默认本人可改，负责人不可填），可修改其中除负责人、靶点底色、亲和力与流式外的全部字段（含状态、合成订单与到货信息、合成公司），可调整排序、删除未关联 One 的工单；能看到这类工单的合成公司。不能认领 |
| `discovery.synthesis_progress.affinity_edit` | action | 亲和力操作合成与验证：在状态列往返修改亲和力实验状态（待检测/检测中/已完成），并编辑亲和力人员、亲和力结果、亲和力日期、未出原因（填亲和力日期时亲和力人员为空会自动填本人）；不能打回已完成的工单 |
| `discovery.synthesis_progress.flow_edit` | action | 流式操作合成与验证：在状态列往返修改流式实验状态（待检测/已完成/不做），并编辑流式日期、流式说明；不能打回已完成的工单。与亲和力权限同时具备时，可在有未出原因时把亲和力标为已完成（结案），也可把已完成的工单打回待检测重做，或把任何未取消的工单改为已取消（不能从已取消改回） |
| `discovery.synthesis_progress.view_positive_rate` | data | 查看合成阳性率。只登记，不进默认角色包。按有效权限列表判断，超管默认可看，个人显式 deny 时隐藏 |

合成与验证的「功能实验」和「蛋白亲和力（大小表）」附件：全部编辑（`edit`）、PM（`pm_edit`）、亲和力实验员（`affinity_edit`）、流式实验员（`flow_edit`）任一权限均可上传和删除，不限工单归属或上传人。亲和力结果和原始数据仍限全部编辑或亲和力实验员，流式结果仍限全部编辑或流式实验员。

写接口 `POST /api/discovery/workbench/save`、`/save_batch`、`/delete`、`/reorder`，`/api/discovery/legacy-workbench/save`、`/batch_save`，`/api/discovery/ngs/save`、`/batch_save`、`/delete`、`/handoff_library`、`/handoff_synthesis`，以及 `/api/discovery/synthesis-progress/save`、`/save_batch`、`/claim`、`/reorder`、`/delete`、`/adopt_source`、`/sync_now` 在路由上用 `require(..., audit=)` 声明操作日志名称。字段与规则见 [modules/discovery/workbench.md](./modules/discovery/workbench.md)、[modules/discovery/ngs.md](./modules/discovery/ngs.md) 与 [modules/discovery/synthesis-progress.md](./modules/discovery/synthesis-progress.md)。两个一级菜单的权限码和开关均在 `modules/discovery/permissions.py` 登记。发现旧工作台列表不记操作日志；`/save` 与 `/batch_save` 记操作日志。详见 [modules/discovery/legacy-workbench.md](./modules/discovery/legacy-workbench.md)。不写入示例角色/权限包；超级管理员走 `is_superuser`，其他人在系统管理里按需授权。选靶点 / 人名时复用公共选项接口 `GET /api/options/targets` 与 `/api/options/users`：能打开任一业务页面（系统管理以外的 page 类权限）即可访问，新模块的页面权限自动包含在内。

### 2.5 分子与细胞（`molecular.*`）

| 权限码 | 类型 | 说明 |
|--------|------|------|
| `molecular.page.library` | page | 文库构建列表与字典查询 |
| `molecular.library.edit` | action | 文库工单新建、保存、取消、Excel、一键入库及申请冻存细胞出库。删除和交接要 `molecular.library.manage`（或按类型的管理人码） |
| `molecular.library.phage_ngs.sample` | action | 无 `molecular.library.type.phage_ngs` 时可新建噬菌体 NGS，并只读写样品 12 项（逐格必填，新建默认抗体发现与噬菌体质粒）。不进角色包 |
| `molecular.total_admin` | action | 分子与细胞总管理人：持有者在 `molecular` 模块内具备各子模块管理人权限及红点角标（审核等显式设置 `include_total_admin=False` 的动作除外）；超管不自动继承，禁止放入共享权限包 |
| `molecular.library.manage` | action | 文库构建模块管理人：删除、备注、把单细胞孔板交到转染、单行/一键交 NGS。不进角色包。没有按类型管理人码时，范围跟类型码走 |
| `molecular.library.manage_type.plate_single_cell` | action | 只管理单细胞孔板（删除、交接转染、备注仅落在单细胞孔板）。不进角色包，总管理 `molecular.total_admin` 不按这个码收窄 |
| `molecular.library.manage_type.phage_display` | action | 只管理噬菌体展示（删除、交接、备注仅落在噬菌体展示）。文库构建侧栏不显示未读。不进角色包。查看和普通工单编辑仍按类型码走，不影响其他已授权类型的普通内容编辑。总管理 `molecular.total_admin` 不按这个码收窄 |
| `molecular.library_inbound.view` | action | 查看 NGS 入库记录与图片，不受 `molecular.library.type.*` 建库类型范围收窄（保密四类仍按 `closed_types.*` 控制），不可传图、删单张图和删除入库记录 |
| `molecular.cell_checkout.view` | action | 查看、导出细胞出库记录和预览质控图，不含冻存位置，不受 `molecular.library.type.*` 建库类型范围收窄。混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite 按 `molecular.library.closed_types.*` 控制，只有查看码看不到未授权的这四类申请 |
| `molecular.mrna.checkout.view` | action | 查看、导出 mRNA 出库记录，单独持有不含库位置 |
| `molecular.library_inbound.manage` | action | 入库记录查看、传图、删单张图和删除入库记录；总管理 `molecular.total_admin` 同权。超管仅凭身份只能查看 |
| `molecular.cell_checkout.manage` | action | 出库审核两个分区都能查看、导出；总管理 `molecular.total_admin` 及超管也可查看、导出。在出库审核页还能看见混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite 的申请，文库构建不因此放开。审核仍只认各自实持的审核码；细胞冻存位置只给超管或细胞审核人 |
| `molecular.library.cell_checkout.review` | action | 库管出库审核与质控：审核出库申请、保存出库细胞质控与图片，以及发现工作台留存细胞直接出库。在出库审核页还能看见并审核混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite 的申请，文库构建不因此放开。只认实持该审核码的持有人 |
| `molecular.library.type.all` | data | 全部建库类型（不限范围）：与任意单项 `molecular.library.type.*` 多角色叠加时保持全类型不收窄 |
| `molecular.library.type.plate_single_cell` | data | 限定单细胞孔板：配了其中几种的人只能看、改这些类型（改仍需编辑或质检权限），多个类型码正向取并集；一个都没配或持有 `molecular.library.type.all` 的不限 |
| `molecular.library.type.pooled_bcr` | data | 限定混管 H/K/L：规则同上，多个类型权限点一起配时范围取并集 |
| `molecular.library.type.pooled_barcode` | data | 限定混管 Barcode：规则同上 |
| `molecular.library.type.peripheral_blood_bcr` | data | 限定外周血 BCR：规则同上 |
| `molecular.library.type.plasma_ngs` | data | 限定浆细胞 NGS：规则同上 |
| `molecular.library.type.phage_display` | data | 限定噬菌体展示：规则同上 |
| `molecular.library.type.phage_ngs` | data | 限定噬菌体 NGS：规则同上 |
| `molecular.library.closed_types.view` | data | 查看四类保密文库（混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite）；禁止放入共享权限包，仅限个人特批 |
| `molecular.library.closed_types.edit` | data | 编辑与交接四类保密文库（含浆细胞其他样品类型）；禁止放入共享权限包，仅限个人特批 |
| `molecular.page.library_detail` | page | 质控详情、文件列表与下载 |
| `molecular.library.file.manage` | action | 质检文件，以及质检结论、质检人、质检日期、质检说明 |
| `molecular.page.primer` | page | 引物库 |
| `molecular.primer.edit` | action | 新增、修改、停用、改系列、改方向和批量导入引物。删除要 `molecular.primer.manage` |
| `molecular.primer.manage` | action | 引物库模块管理人：删除。不进角色包 |
| `molecular.page.transfection` | page | 转染与表达和转染表查询 |
| `molecular.transfection.edit` | action | 转染工单新建、编辑，导入和删除蛋白清单。转染日期、完成日期、删除、结题、交接要 `molecular.transfection.manage`。文库单交过来要 `molecular.library.manage` |
| `molecular.page.detection_synthesis` | page | 检测与合成查询、测序文件下载、产物实验详情查看和结果下载。发现工作台页面码也能看某一张检测单整屏详情和产物实验详情并下载 ELISA / FACS，不能打开检测列表。整屏不展示手填和测序文件 |
| `molecular.transfection.manage` | action | 转染与表达模块管理人：开始、结束、删除、结题、交接。不进角色包 |
| `molecular.detection_synthesis.edit` | action | 普通字段与测序文件编辑，不含管理备注 |
| `molecular.detection_synthesis.status_edit` | action | 实持该码可改检测单进度（待检测/检测中/检测完成）、整屏检测单结题/交接及产物实验详情操作。总管理不自动继承 |
| `molecular.detection_synthesis.handoff` | action | 检测与合成列表结题与交接（`molecular.detection_synthesis.manage` 或 `molecular.total_admin` 同样可操作） |
| `molecular.detection_synthesis.manage` | action | 检测与合成模块管理人：开始、结束、备注、列表结题/交接与删除。不进角色包 |
| `molecular.page.group_a` | page | A组抗体改造查询、策略表格下载 |
| `molecular.group_a.edit` | action | 新建、改手填字段、上传策略表格。须有页面码和此码或原模块管理能力；不自动授予 |
| `molecular.group_a.manage` | action | A组抗体改造模块管理人：开始、结束、直接结题、删除、交到质粒转染。不进角色包 |
| `molecular.group_a.place_from_synthesis` | action | 合成与验证里把改造单下到 A组 |
| `molecular.page.group_b` | page | B组抗原细胞系质粒构建查询，不含编辑 |
| `molecular.group_b.edit` | action | 手工新建、修改普通字段。不授予管理动作和管理备注权限 |
| `molecular.group_b.manage` | action | B组构建模块管理人：开始、结束、结题、删除。不进角色包 |
| `molecular.page.reference_drug` | page | 对照药合成查询、下载六列模板、下载勾选行 |
| `molecular.reference_drug.edit` | action | 下单、按模板上传、编辑普通字段。修改下单人需同时具备本模块管理能力（`molecular.reference_drug.manage` 或 `molecular.total_admin`） |
| `molecular.reference_drug.manage` | action | 对照药合成模块管理人：开始、结束、结题、删除、备注；配合 `edit` 可改下单人。不进角色包 |
| `molecular.lnp_order.manage` | action | 抗原 LNP 下单管理人：从免疫方案带出、四个进度日期、备注、未读角标及删除本页下单。不进角色包 |
| `molecular.mrna_library.manage` | action | mRNA 库管理人：备注及删除库存记录。不进角色包 |
| `molecular.lnp_weekly.manage` | action | 每周需求推送管理人：已确认汇总进度视图、备注、未读角标、驳回、删除及页头得率计算/回库/批量上传。不进角色包 |
| `molecular.lnp_weekly.reject` | action | 驳回每周 LNP 已确认需求（退回待确认，不含删除、备注与管理角标） |
| `molecular.page.lnp_order` | page | 抗原 LNP-mRNA 下单查询 |
| `molecular.lnp_order.edit` | action | 新建、修改；需本页访问权限，本页管理能力可代替编辑码。记日期和从免疫方案带出不认这个码 |
| `molecular.page.mrna_library` | page | mRNA 库查询、下载模板；不含审核 |
| `molecular.mrna_library.edit` | action | 入库、修改、申请出库、上传质控图；需本页访问权限，本页管理能力可代替编辑码。删除不认这个码 |
| `molecular.mrna.checkout.review` | action | 进入出库审核页的 mRNA 块（列出、导出、通过、驳回），不授予细胞块列表、导出、质控和图片权限。不进默认角色权限包 |
| `molecular.page.lnp_weekly` | page | 查看当周清单、下载副本；不登记导出。页头不提供查看公式和回库预览 |
| `molecular.lnp_weekly.edit` | action | 生成和刷新、正式导出、批量上传、计算、申请出库、确认回库；需本页访问权限，本页管理能力可代替编辑码。页头的得率计算、回库、批量上传不单靠这个码显示 |
| `molecular.lnp_weekly.confirm` | action | 免疫实验员确认当周 LNP 需求，确认后不可改 |

各模块的开始、结束、删除、交接只给上表里的模块管理人，以及分子总管理（`molecular.total_admin`）。编辑码点不了这些按钮。这些管理人码不进共享角色包。

未读记在 `molecular_menu_pending`，只给该模块管理人和分子总管理（`molecular.total_admin`），编辑和查看不显示，0 不显示。打开列表 `POST /api/molecular-cell/menu-unread/view` 仍是 `audit_quiet`，不清数字。登记和清理均按菜单、单据种类、单据 ID 匹配，同一事务重复登记只记一次。引物库、文库构建、转染与表达、检测与合成、mRNA 库不返回未读。每周需求只把已确认且 `exported_on` 为空的行算进角标，正式导出写下首次日期时清掉这一行，下载副本不清，已经导出的旧行靠计数条件排除。NGS 入库记录按 `batch_key` 去重，同一批算 1；该库批次已有图片的行不计入，这一批还有没图的未清行时数字不减完；删图不把未读加回来。批次为空、仅含空格或找不到关联入库记录时逐行计数。出库审核里 mRNA 已通过不计入，细胞须已通过且申请单整批质控图都在才不计入。LNP 下单点了构建开始不计入，状态是有质粒的点了线性开始才不计入。已经满足条件的旧行靠计数排除。

[文库构建](./modules/molecular-cell/library-construction.md) 的 `/api/molecular-cell/library-orders` 写接口在路由上声明操作日志名称，包括单据、出库审核及质控、文件和目录的写入。`/catalog/export` 虽用 POST，仍按页面权限检查，不记操作日志。路径预检 `/files/preflight` 和候选查询 `/cell_checkout/candidates` 使用 `audit_quiet()`，目录查询和全选 ID 也不记操作日志。取消通过 `/save` 更新状态。仅改质检结论、质检人、质检日期、质检说明时，`/save` 也接受 `molecular.library.file.manage`；`/batch_save` 要求每条都满足该条件。`POST /handoff` 与 `GET /by-discovery` 同时接受 `discovery.workbench.edit`。

[转染与表达](./modules/molecular-cell/transfection.md) 和 [检测与合成](./modules/molecular-cell/detection-synthesis.md) 的保存、批量保存、删除、结题、交接及文件变更记录操作日志，查询、导出和下载不记操作日志。转染 `/handoff_library` 在路由依赖之后还会检查文库管理能力和类型范围，仅有普通编辑码不够。

[A组抗体改造](./modules/molecular-cell/group-a.md) 的普通保存和附件变更要求页面权限，另须 `molecular.group_a.edit` 或 A 组管理能力，审计走 `audit_quiet`。开始、完成、结题、删除和交出仍要求管理能力；`/handoff_synthesis` 单独检查 `molecular.group_a.place_from_synthesis`。

[B组构建](./modules/molecular-cell/group-b.md) 与 [对照药合成](./modules/molecular-cell/reference-drug.md) 的页面码不授予普通编辑，新建和普通字段修改分别需要 `molecular.group_b.edit` 和 `molecular.reference_drug.edit`。仅修改已有记录的管理字段时按对应管理能力检查，不要求普通编辑码。管理备注、结题和删除不能只凭编辑码操作。对照药下单人另有人员限制；`/import` 要编辑权限；`/list`、`/export`、`GET /template` 按页面权限，不记日志，导出仅限勾选的 `ids`。

权限码和菜单开关在 `modules/molecular_cell/permissions.py` 登记，附加角色见 §2.8。不因角色含转染或文库页面就自动授予检测编辑或 [LNP](./modules/molecular-cell/lnp.md) 页面。出库审核和每周确认不进角色包。已录入靶点搜索用本模块的 `GET /api/molecular-cell/library-orders/recorded_targets`；选靶点 / 人名用公共选项接口 `GET /api/options/targets` 与 `/api/options/users`。

**分子与细胞授权口径**：先按岗位核对可进入的页面，再核对普通编辑、管理字段、专项动作和数据范围。菜单开关只负责显示。工作台、抽屉和 Excel 共用同一套权限，不分配“Excel 编辑”码。普通用户的有效码为启用角色包的已登记权限与个人允许的并集，再扣掉个人拒绝。核对时区分重复授权和缺失授权；删除包内权限不会取消仍生效的个人允许。

- A 组与 LNP 下单沿用页面权限加编辑或本模块管理能力。B 组、对照药的管理能力不替代普通编辑码；对照药的下单人仍受原名单限制。检测的单独状态编辑不授予其他字段。LNP 共享管理和每周单独管理不互相替代。
- 单格、粘贴、清空和撤回按各页可写字段判断；批量保存只更新已有行，按行校验权限、状态和原值，权限或原值不符不写入整批。动作按钮、附件、审核不作为可粘贴字段。管理人角标、实际持码审核和按类型范围分别判断，不从菜单是否可见推断。

### 2.6 系统模块（`system.*`）

| 权限码 | 类型 | 说明 |
|--------|------|------|
| `system.page.user` | page | 用户管理页 |
| `system.page.role` | page | 角色管理页 |
| `system.page.permission` | page | 权限管理页 |
| `system.page.operation_log` | page | 操作日志页 |
| `system.page.feature` | page | 系统功能页 |
| `system.page.lingxi` | page | 独立顶级入口 `/lingxi`，不授予系统管理、业务数据或灵汐站内权限 |
| `system.user.manage` | action | 用户增删改、重置密码、批量角色 |
| `system.role.manage` | action | 角色 CRUD |
| `system.permission.manage` | action | 权限包、权限点、个人覆盖 |
| `system.operation_log.view` | action | 查看操作日志 |
| `system.feature.manage` | action | 修改功能开关、定时任务配置；手动执行定时任务（查看用 `page.feature`） |

**page 与 action**：`page.*` 管进路由；各 Tab 及其读写接口靠对应的 `manage` / `view` action。

**灵汐**：仅向指定使用人显式分配 `system.page.lingxi`（个人允许或角色权限包）。进入页面时，Vita 通过无请求体的 `POST /api/lingxi/launch` 核对登录、页面权限、`menu.lingxi` 的启用和显示状态及后端地址。成功仅返回 `{"code":0,"data":{"origin":"https://lingxi.example.com"}}`；未登录返回 401，无权或未开放返回 403。沿用操作审计 `system.lingxi.launch`（获取入口，不代表灵汐登录成功）。点击链接才打开新标签页，不携带 Vita 登录信息、来源页或业务参数。灵汐单独登录、退出。

### 2.7 权限包与角色（示例种子）

`docs/vita-database.sql` 文末的权限包 / 角色仅为空库示例；新增页面只加权限点，不要改现网角色/权限包。

新模块可先设置一个路由查看权限和一个全部编辑权限；二者长期保留，需要时再按操作拆分更细权限。

示例三档（角色 code 与权限包 code 相同，1:1 绑定）：

| 角色 / 包 code | 名称 | 大致范围 |
|----------------|------|----------|
| `guest` | 访客 | 血清 / 镁伽普通页面只读及 `serum.cell.view`；另含用户、角色、权限、系统功能四个 `system.page.*`，因没有对应 action，只能只读查看系统功能页；不含操作日志权限 |
| `operator` | 业务员 | 血清 + 镁伽日常编辑；工作台默认使用草稿编辑和实验保障权限，无工作台全部编辑、`edit_all`、`auto_update`、删工单等管理权限 |
| `system_admin` | 系统管理 | 原有 10 个系统管理权限点，不含灵汐入口 |

**超级管理员**不走上表：`sys_user.is_superuser=TRUE` 默认拥有除需显式授权的灵汐入口外的登记码，但不自动成为业务管理人或审核人。超级管理员账号的编辑资料、重置密码、删除、批量设置角色、个人权限覆盖，以及任何人的超级管理员开关与四类高敏/总管特批码（`BUNDLE_FORBIDDEN_CODES`：`molecular.total_admin`、`molecular.library.closed_types.view`、`molecular.library.closed_types.edit`、`discovery.synthesis_progress.view_positive_rate`），只有超级管理员能变更；非超级管理员也不能授予或移除超出自身权限范围的 `system.*` 角色。员工离职同步（`employment_status=resigned`）会自动清空角色绑定、个人权限覆盖并关闭 `is_superuser`。

实际授权流程：**给用户分配角色** → 角色绑权限包 → 展开为权限点；另可对单用户设置 `allow` / `deny` 覆盖（保存新特批时默认保留已有条目的独立备注）。

### 2.8 现网标准角色与权限包约定（24 角色 × 24 `pkg_*` 权限包）

现网按业务域与菜单顺序（`10 ~ 240`）维护 24 个标准权限包（`common / serum / discovery / molecular / cell_line / system`）与 24 个岗位角色（如 `base_viewer`、`qa_inspector`、`pm_standard`、`serum_*`、`discovery_*`、`detection_*`、`mol_*`、`molecular_admin`、`cell_inventory_operator`、`system_admin`），不在包名重复加模块括号前缀，也不在角色描述写入具体人名：

- 共享权限包禁止放入 `BUNDLE_FORBIDDEN_CODES` 四类高敏与总管码；各模块 `.manage` 管理人码按实际负责人个人特批授予。
- 普通账号的文库类型码（`molecular.library.type.*`）取正向并集；若持有 `molecular.library.type.all` 则始终不收窄开放类型范围，配齐七种即为全部七种，多角色叠加不会因交集缩权。
- 批量设置角色支持覆盖或追加；角色接管已有个人允许后应及时清理冗余个人覆盖，保留审计记录与其余特批。

### 2.9 细胞系构建（`cell_line.*`）

在「系统管理 → 用户权限」按权限包或个人权限分配，四个页面独立授权，不自动加入已有角色或权限包。

- `cell_line.page.order`：查看细胞下单列表及详情，允许 `GET /api/cell-line-construction/orders`、`POST /api/cell-line-construction/orders/list` 和 `POST /api/cell-line-construction/orders/column_values`。列表不按下单人或创建人过滤。有查看权限即可勾选并导出当前列表里的订单。
- `cell_line.order.create`：同时拥有细胞下单查看权限时，显示「下单」按钮并允许 `POST /api/cell-line-construction/orders`。下单只填写检测需求及以前的列，项目编号可留空。允许代填下单人，创建人取当前登录账号，审计操作为「细胞下单」。
- `cell_line.order.edit`：同时拥有细胞下单查看权限时，显示操作列「编辑」并允许 `POST /api/cell-line-construction/orders/{id}/update`。编辑只补质粒状态及以后的列。审计操作为「编辑细胞订单」。
- `cell_line.order.delete`：同时拥有细胞下单查看权限时，显示操作列「删除」并允许 `POST /api/cell-line-construction/orders/{id}/delete`。审计操作为「删除细胞订单」。
- `cell_line.page.inventory`：查看细胞盘库预览页。
- `cell_line.page.query`：查看细胞查询预览页。
- `cell_line.page.plasmid_library`：查看质粒库数据预览页。

## 3. 后端：权限如何计算

实现：`bbctg_vita_server/modules/auth/permissions.py`。

```mermaid
flowchart TD
  U[sys_user] --> SU{is_superuser?}
  SU -->|是| ALL[默认码加显式授予的灵汐入口，扣除允许禁止且已禁止的码]
  ALL --> CTX
  SU -->|否| R[用户 active 角色]
  R --> B[角色绑定的 active 权限包]
  B --> P[包内已登记权限码并集]
  P --> O[合并 allow 覆盖]
  O --> M[减去 deny 覆盖]
  M --> CTX[UserContext.permissions]
```

规则摘要：

1. **超级管理员**（`is_superuser=true`）：`EXPLICIT_PERMISSION_CODES` 中的 `system.page.lingxi` 仍需显式授权，其余登记码默认拥有。仅 `SUPERUSER_DENIABLE_CODES` 中的 `discovery.synthesis_progress.view_positive_rate`、`system.page.lingxi` 接受个人 deny；有效权限列表与 `allows()` 同步。管理人和审核人的实持校验不使用全码兜底。
2. **普通用户**：`角色 → 权限包 → 权限码` 去重；只统计 `status=active` 的角色和包，代码已不登记的权限码忽略。
3. **个人覆盖**：`allow` 并入集合，`deny` 从集合移除（deny 优先）。
4. **组织字段**（部门、组别、职位等）不参与上述计算。

校验 API：

```python
@router.post("/save", dependencies=[require("x.edit", audit="保存某某")])  # 路由声明：有任一权限码即放行，否则 403
context: UserContext = Depends(get_user_context)                         # 按数据判断时在函数体里用
context.allows("a", "b")   # 判断
context.require("a")       # 无权限则 HTTP 403
```

同一请求里路由的 `require` 和函数体共用一次权限计算（`get_user_context` 是请求级依赖）。登录后上下文通过 `build_user_context` 生成，并在 `/api/user/info`、`/api/auth/codes` 下发给前端（`permissions` 与 `accessCodes` 内容相同）。`/api/user/info` 的 `avatar` 按 `sys_user.avatar` 解析：未设置时按用户 ID 和当天日期从站内 `/avatars/avatar-01.gif` 到 `avatar-15.gif` 随机一张，当天刷新不变；`text` 返回空串，前端显示姓名文字（不参与随机）；其余为用户选的站内动图、上传图片或外部链接。`avatarSetting` 是原始设置，`builtinAvatars` 是站内动图列表，个人中心点头像可更换。

## 4. 后端：接口鉴权与业务规则

### 4.1 认证入口

| 方式 | 路由 | 说明 |
|------|------|------|
| 账号密码 | `POST /api/auth/login` | 校验 `password_hash`，写登录日志 |
| 云之家 | `GET /api/auth/yunzhijia?ticket=` | `openid` 绑定 `sys_user`；未绑定且未开启 `feature.yunzhijia_auto_provision` 则 403 |
| 当前用户 | `Depends(get_current_user)` | 解析 JWT `sub` → 用户 id，`status=active` |

JWT 由 `SECRET_KEY` 签名；所有业务路由默认需携带 `Authorization: Bearer <token>`。

**无需权限点**的接口（仍需登录）：

- `PUT /api/auth/user/profile` — 个性名片
- `PUT /api/auth/user/avatar` — 本人头像设置（`avatar` 传空串、`text`、站内动图地址、本人上传地址或 http(s) 链接）
- `POST /api/auth/user/avatar/upload` — 上传本人头像图片或动图（≤5MB），存 `uploads/avatars/`，换头像时删掉旧上传文件
- `POST /api/auth/user/change_password` — 设置/修改本人密码（≥6 位，不需原密码）

`GET /api/auth/avatar/{文件名}` 不需登录，供 `<img>` 直接加载上传的头像；文件名带用户 ID 和随机串。

### 4.2 血清：权限 + 项目负责人

部分接口在权限检查之后还有**数据归属**判断（`serum/routes.py`、`titer/routes.py`）：

| 场景 | 规则 |
|------|------|
| 免疫工作台查看 | `serum.page.workbench` |
| 免疫工作台全部编辑 | `serum.workbench.edit`（无项目负责人二次校验） |
| 工作台草稿维护 | `serum.workbench.draft_edit`；按草稿状态和字段白名单校验，可保存草稿方案 |
| 工作台实验保障 | `serum.workbench.support_edit`；按“小鼠后勤”和“抗原”字段白名单校验，不限制项目状态 |
| 抗原活性验证 | 查看：`serum.page.workbench` 或 `serum.page.detail`；填写判定、上传/删除图片：`serum.workbench.edit` 或 `serum.workbench.support_edit`，不看项目负责人和状态 |
| 工作台开展 | `serum.workbench.edit`，外加 `serum.project.edit` 或 `serum.project.edit_all`（此时尚无正式项目，不校验负责人） |
| 靶点搜索 | `serum.page.edit` 或 `serum.page.workbench` |
| 保存项目（有 id） | 当前负责人或审核人且不改负责人 → `serum.project.edit`；否则 `serum.project.edit_all` |
| 新建项目 | `serum.project.create`；无 `edit_all` 时只能把自己设为 `owner` |
| 改实验记录本 / 审核人 | 与方案编辑相同：`serum.project.edit_all`，或 `serum.project.edit` 且为项目负责人或审核人 |
| 改笼位 | `serum.cage.update` + 项目负责人或 `edit_all` |
| 改状态 | 项目负责人：`status.update` 或 `titer.edit`；非负责人：`status.update`+`edit_all`，或 `titer.edit`+`titer.edit_all` |
| 鼠号分组查询 / 鼠号明细保存 | `serum.project.edit` / `edit_all` / `serum.titer.edit` / `titer.edit_all` **任一**；有意不校验项目负责人，因为效价工单的选鼠向导（`TiterMouseSelectWizard`）也给效价负责人用 |
| 导出免疫方案（Excel/PDF） | `serum.page.detail` |
| 细胞库存 | `serum.cell.view`（页面还需 `page.cell`） |
| 改制备状态 | `serum.cell.prep_status.update` |
| 效价只读 | `serum.page.detail` 或 `serum.page.titer` |
| 效价写 | 对应 action + 项目负责人、效价负责人或 `titer.edit_all` |
| 效价工单（批次/删除/负责人） | 对应 `titer_order.*` action，无归属校验 |
| 效价工单（检测记录） | 检测日期 / 备注 / 小结：`record.edit` + 负责人或 `record.edit_all`；血清状态 / 检测优先级：仅 `record.edit` |
| 阻断实验 | 列表和详情：`serum.page.titer_order`。选鼠确定、保存结论、保存实验材料、保存板选择：`record.edit` + 效价或免疫负责人，或 `record.edit_all`。上传原始数据仍走效价文件 `serum.file.manage`，文件存在 `serum_file`，不另开权限。详情里下载这一单的原始数据用页面权限，并且文件必须属于这张单的实验。是否测阻断写在免疫方案，不另开权限。方案改回「否」只离开列表，不删结论和材料。列表测序与效价实验列表同一套：`discovery.workbench.edit` 或 `immune_edit` |
| 自动更新状态 | `serum.status.auto_update` |

负责人匹配：用户 `username` / `display_name`（前端下发为 `realName`）与项目 `owner` 字符串比对（含姓名首段别名）。项目审核人 `reviewer` 与项目负责人同权：上表“项目负责人”“免疫负责人”均包含审核人，但审核人不能改负责人。

> **安全边界**：前端按钮隐藏不能代替后端校验；所有写接口以路由的 `require(...)`、函数体里的 `context.require(...)` 及上述归属逻辑为准。

### 4.3 镁伽：仅权限点鉴权

流式工单读写与调度（`mega_automation/routes.py`）分别校验 `mega.page.flow_work_order`、`mega.flow_work_order.edit`、`mega.flow_work_order.dispatch`，无额外数据归属判断。

## 5. 前端：三层控制

```mermaid
flowchart LR
  subgraph L1["层 1：登录"]
    JWT[JWT accessToken]
  end
  subgraph L2["层 2：路由"]
    AUTH[meta.authority]
    FEAT[meta.featureCode]
  end
  subgraph L3["层 3：控件"]
    SP[serumPermission.ts / src/api/*.ts + hasAccessCode]
  end
  JWT --> AUTH
  JWT --> SP
  FEAT --> Menu[菜单显隐]
  AUTH --> Route[可访问路由/403]
  SP --> Btn[按钮样式与点击]
```

### 5.1 路由与菜单（层 2）

- **访问模式**：`accessMode: 'frontend'`（`bbctg_vita_web` 默认配置）。
- 登录后拉取用户信息与权限码，用**角色 + 权限码**匹配 `meta.authority` 过滤路由。
- 路由 `meta.authority` 声明进入页面所需的**任一**权限码（OR 关系）。
- `meta.featureCode` 对应 `sys_feature_flag`：控制菜单是否显示、排序；与 RBAC 正交。拉取失败时隐藏受控菜单项。
- 父级路由需配置 `authority`（如 `/system`），否则子路由全被过滤后仍可能出现空目录。

路由定义位置：`bbctg_vita_web/apps/antibody_vita/src/router/routes/modules/*.ts`。下文前端路径均相对 `bbctg_vita_web/apps/antibody_vita/src/`。

### 5.2 按钮与交互（层 3）

血清页使用 `utils/serumPermission.ts`，大体与 §4.2 对齐，例如：

- `canAccessWorkbench` → `serum.page.workbench`
- `canEditWorkbench` → `serum.workbench.edit`
- `canEditWorkbenchDraft` → `serum.workbench.draft_edit`
- `canEditWorkbenchSupport` → `serum.workbench.support_edit`
- 工作台开展按钮 → `canEditWorkbench` 且 `hasSerumProjectEditPermission`（`project.edit` 或 `edit_all`）
- `canEditSerumProject` → `edit_all` 或（`project.edit` 且 owner）
- `canUpdateSerumStatus` → `status.update` 且（owner 或 `edit_all`）；**比后端略严**（后端负责人还可凭 `titer.edit` 改状态，见 §4.2）
- `canEditSerumTiter` → `titer.edit` 且（owner、效价负责人或 `titer.edit_all`）

各业务模块的权限码常量放在对应的 `src/api/*.ts`。例如镁伽流式工单常量位于 `api/megaAutomation.ts`，页面通过 `hasAccessCode` 判断 `FLOW_WORK_ORDER_EDIT` 与 `FLOW_WORK_ORDER_DISPATCH`。`utils/serumPermission.ts` 只保留血清模块需要结合项目负责人等数据判断的业务规则。

系统管理页各 Tab 按 `system.*.manage` / `operation_log.view` 显隐。权限点列表、权限包里的权限点、个人覆盖都按模块收起，展开后按页面列出，可按名称或权限码搜索。

无权限时多为 `no-permission-btn` 样式，而非路由级 403。

### 5.3 个人中心

`/profile` 无 `authority`，凡已登录用户可访问。

### 5.4 系统首页（门户）

- **`/home`** 为系统级默认落地页（`defaultHomePath`、`build_user_info` 的 `homePath`）；**不设 `meta.authority`**，凡已登录用户可访问（含零角色账号）。
- 首页快捷导航按当前账号已授权的侧栏菜单顺序列出可进入的页面，另保留头像菜单的个人中心。原有预设优先使用首页的多语言标题和图标，新增入口使用菜单名称和图标。目录、隐藏详情、禁用项、未开放页和指回首页的公告不作为候选。六个位置沿用本机保存的预设 ID、顺序和空位；新增菜单用路径标识，失效入口不可点击，可在自定义配置中替换。
- 用户可将有效入口设为登录后默认页（`HOME_START_PAGE_STORAGE_KEY`）。快捷导航和默认页偏好只存浏览器 `localStorage`，不落库；旧 `/antibody-assay` 按「合成与验证」校验，未设置或权限、功能开关不再允许时用服务端 `homePath`。
- 首页的公告、便签等为前端静态数据或 `localStorage`（`views/Home/home-data.ts`）；天气走 `GET /api/home/weather`（登录即可读取），由后端 `integrations/weather.py` 先查 Open-Meteo、失败再查 weather-api.site，结果全站共用 30 分钟；天气图标随前端打包（`views/Home/assets/meteocons`），浏览器不访问外网。

路由与页面：`router/routes/modules/home.ts`、`views/Home/`。

## 6. 操作审计

主库 ORM 写入会自动记操作日志；新模块一般不必写审计代码。系统管理页看摘要与字段明细。

- **谁在记**：HTTP 写请求由审计中间件带上用户、路径和权限动作名；实体变化由 `AuditedSession` 在事务提交时写入。
- **记什么**：`sys_operation_log` 一条请求/事务的摘要；`sys_operation_log_item` 每个实体的变更。编辑展开 JSON 到变化路径；新建和删除只记表字段快照，大 JSON 记规模不展开孔位。
- **何时显式调用**：登录、设备回调等没有实体变化的事件用 `write_operation_log()`；与 ORM 变化同事务时会合并明细。
- **不记**：`GET`、标准只读后缀和用 `audit_quiet(...)` 声明的查询/导出型 `POST`。声明了操作名的写接口若成功但没有字段变化，仍记一条操作头（无明细，变更列显示 `-`）。密码、token、secret、cookie、私钥等只记“已变化”。
- **事务**：SAVEPOINT 归入根事务；只有根事务提交成功才算日志已持久化。
- **容量**：单事务最多 200 个实体、每实体 500 处变化；超限截断详情，不限制日志表总量。启动时校验审计表字段并缓存数据库注释。

操作名和资源分类由各模块的 `routes.py` 在路由依赖中声明；`modules/system/audit_routes.py` 提供 `audit`、`audit_quiet`、`permission_action` 与 `route_audit`。每个写接口必须有一种声明，标准只读后缀（`/list`、`/column_values`、`/export_list`、`/export`、`/stats`）除外：

- `require(code, audit="操作名")`：权限检查和操作名一起声明，操作类型、资源取自权限点；
- `audit(...)`：权限要按数据在函数体里判断，或不走权限点（登录、设备回调）时单独声明；
- `audit_quiet(...)`：查询、核对类 `POST`，没有数据变化不记日志。

`main.py` 通过 `FastAPI(dependencies=[Depends(bind_route_audit)])` 注册全局依赖；`audit_middleware.py` 中的 `bind_route_audit` 在路由匹配后绑定该路由的审计声明。同一路由可以声明多个权限动作，并在运行时调用 `audit_context.py` 的 `use_audit_action(code)` 缩小到实际动作；文库工单保存接口据此把只修改质检结论的请求记为 `molecular.library.file.manage`。

同一路由若同时挂 create/edit，以是否插入了对应主资源为准，避免已有项目加子记录被标成新建。`main.py` 启动时用 `api_routes()` 检查未分类写路由并记录警告；测试通过 `modules/system/audit_coverage.py` 与 `api_routes()` 检查每个写路由都有声明，并核对登记路径与实际服务路径一致。

## 7. 功能开关（`sys_feature_flag`）

与 RBAC 分离，用于运行时配置（菜单显隐、部分业务能力、定时任务开关）。编码、名称、分类、默认值和默认排序由各模块 `permissions.py` 的 `menu()` / `feature()` / `job()` 登记；库里只存管理员改过的启用、显示、排序和配置（排序为空时用登记值），没登记的编码忽略。读写逻辑见 `modules/system/features.py`。

| category | code | 作用 |
|----------|------|------|
| `menu` | `menu.atlas`、`menu.atlas.target_library` | 千鼠万抗侧栏 |
| `menu` | `menu.serum`、`menu.serum.workbench`、`menu.serum.list`、`menu.serum.titer_order` | 小鼠免疫侧栏。阻断实验菜单复用 `menu.serum.titer_order` |
| `menu` | `menu.discovery`、`menu.discovery.workbench`、`menu.discovery.legacy_workbench` | 抗体发现总开关及两个工作台。默认依次为发现工作台、发现旧工作台、噬菌体、NGS测序 |
| `menu` | `menu.discovery.phage` | 噬菌体独立子菜单，受父开关 `menu.discovery` 控制。打开菜单不授予查看或新增权限 |
| `menu` | `menu.discovery.ngs` | 抗体发现下的 NGS测序。分子与细胞的 NGS 入库记录不归这个开关 |
| `menu` | `menu.antibody_detection` | 抗体检测总开关，独立于抗体发现。子菜单父级以代码登记为准，不受已保存的旧父级影响 |
| `menu` | `menu.discovery.synthesis_progress` | 抗体检测下的合成与验证。流式待检测和旧分组链接不单列菜单，沿用同一权限与开关 |
| `menu` | `menu.discovery.package_stats` | 抗体检测下的分包统计，排在合成与验证下面，打开 `/discovery/package-stats` |
| `menu` | `menu.discovery.affinity_detection`、`menu.discovery.flow_detection` | 分别控制「抗体检测」下的亲和力检测和流式检测，两个入口独立授权 |
| `menu` | `menu.molecular_cell`、`menu.molecular_cell.library`、`menu.molecular_cell.cell_checkout`、`menu.molecular_cell.primer`、`menu.molecular_cell.transfection`、`menu.molecular_cell.detection_synthesis`、`menu.molecular_cell.group_a`、`menu.molecular_cell.group_b`、`menu.molecular_cell.reference_drug`、`menu.molecular_cell.lnp`、`menu.molecular_cell.lnp_order`、`menu.molecular_cell.mrna_library`、`menu.molecular_cell.lnp_weekly` | 分子与细胞侧栏。LNP 下的三页挂在 `menu.molecular_cell.lnp`（LNP-mRNA抗原制备）下 |
| `menu` | `menu.mega_automation`、`menu.mega_automation.flow_work_orders` | 镁伽自动化侧栏 |
| `menu` | `menu.cell_line`、`menu.cell_line.order`、`menu.cell_line.inventory`、`menu.cell_line.query`、`menu.cell_line.plasmid_library` | 细胞系构建总开关和细胞下单、细胞盘库、细胞查询、质粒库数据四个独立子开关。开关不授予页面和操作权限 |
| `menu` | `menu.lingxi` | 灵汐独立顶级入口。`LINGXI_PUBLIC_ORIGIN` 为空、无效或开关读取失败时关闭并隐藏。功能配置不指定目标地址 |
| `menu` | `menu.system`、`menu.system.user_permission`、`menu.system.features` | 系统管理侧栏 |
| `feature` | `feature.drm_file_security` | DRM 上传解密 / 导出及下载强制加密。请求时读库，关闭或未配置时暂停文件下载和导出；开启还需 env 与 SDK，不改变业务权限 |
| `feature` | `feature.yunzhijia_auto_provision` | 云之家登录自动开户（请求时读库，立即生效） |
| `job` | `job.employee_profile_sync`、`job.target_master_sync`、`job.serum_auto_update_status`、`job.discovery_auto_update_status`、`job.mega_labillion_status_sync`、`job.discovery_synthesis_order_sync`、`job.discovery_supernatant_pull`、`job.lnp_weekly_push`、`job.discovery_package_statistics` | 定时任务开关与执行时间；各任务作用与默认时间见 [deploy.md](./deploy.md)「定时任务」 |

**定时任务页（系统功能）**：启用开关与执行时间改完即写库，并立即重排正在运行的调度，无需重启。「立即执行」随时可点，直接调对应 job 函数，local 未开 scheduler 也可用。

有效配置接口：`GET /api/system/features/effective`（前端 `getSystemEffectiveFeaturesApi`），登录即可读，只返回菜单与功能开关（不含定时任务和 cron 细节）。系统状态 `GET /api/system/features/system_status`（服务器时间、环境、调度是否在跑）需要 `system.page.feature`。定时任务执行前取 MySQL `GET_LOCK`，多进程同时触发时只有一个真正执行，其余只在应用日志里记一条跳过。

## 8. 端到端流程（登录后访问血清列表）

```mermaid
sequenceDiagram
  participant U as 用户
  participant FE as 前端
  participant BE as 后端
  participant DB as MySQL

  U->>FE: 密码/云之家登录
  FE->>BE: POST /auth/login 或 GET /auth/yunzhijia
  BE->>DB: 校验用户
  BE-->>FE: accessToken
  FE->>BE: GET /user/info + GET /auth/codes
  BE->>DB: build_user_context
  BE-->>FE: roles, permissions/accessCodes
  FE->>FE: generateAccess 过滤路由与菜单
  U->>FE: 打开 /serum/list
  FE->>BE: POST /serum/list + Bearer
  BE->>BE: require(serum.page.list)
  BE-->>FE: 列表数据
```

## 9. 初始化

1. 执行 [vita-database.sql](./vita-database.sql)（含示例权限包和角色；权限点、功能开关默认值在代码里，不用插入）。
2. 按文件文末注释创建首个超管：`is_superuser=TRUE`，**不绑角色**；在 `bbctg_vita_server` 目录生成 `password_hash` 后执行 `INSERT`。
3. 云之家用户绑定 `openid`，或在系统功能中开启「云之家自动创建用户」允许自动开户。
4. 部署与验收见 [deploy.md](./deploy.md)。

## 10. 代码索引

|  Concern | 路径 |
|----------|------|
| 权限点与功能开关登记 | `bbctg_vita_server/modules/<模块>/permissions.py`，汇总在 `modules/registry.py` |
| 有效权限与路由权限声明 | `bbctg_vita_server/modules/auth/permissions.py` |
| 写接口审计声明 | 各模块 `routes.py`；声明工具与解析在 `bbctg_vita_server/modules/system/audit_routes.py` |
| 写操作审计 | `bbctg_vita_server/modules/system/audit.py`（入口）、`audit_session.py`、`audit_middleware.py`、`audit_config.py` |
| 功能开关 | `bbctg_vita_server/modules/system/features.py` |
| 系统管理 API | `bbctg_vita_server/modules/system/routes.py` |
| 血清 API | `bbctg_vita_server/modules/immunology/serum/routes.py` |
| 效价 API | `bbctg_vita_server/modules/immunology/titer/routes.py` |
| 细胞库存 API | `bbctg_vita_server/modules/immunology/cell/routes.py` |
| 抗体发现 API | `bbctg_vita_server/modules/discovery/workbench/routes.py` |
| 文库构建 API | `bbctg_vita_server/modules/molecular_cell/library_orders/routes.py` |
| 引物库 API | `bbctg_vita_server/modules/molecular_cell/primer_catalog/routes.py` |
| 转染与表达 API | `bbctg_vita_server/modules/molecular_cell/transfection/routes.py` |
| 镁伽 API | `bbctg_vita_server/modules/mega_automation/routes.py` |
| 认证 | `bbctg_vita_server/modules/auth/` |
| 路由守卫 | `bbctg_vita_web/apps/antibody_vita/src/router/guard.ts` |
| 系统首页 | `bbctg_vita_web/apps/antibody_vita/src/views/Home/` |
| 血清前端权限 | `bbctg_vita_web/apps/antibody_vita/src/utils/serumPermission.ts` |
| 前端权限码常量 | `bbctg_vita_web/apps/antibody_vita/src/api/*.ts` |
| 前端通用权限判断 | `bbctg_vita_web/apps/antibody_vita/src/utils/accessCode.ts` |
| ORM 模型 | `bbctg_vita_server/models/system.py` |
