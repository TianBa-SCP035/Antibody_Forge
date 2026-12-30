# 项目总览

> 产品介绍与能力范围见 [根目录 README](../README.md)。
> 本文是**仓库地图**：顶层目录、当前模块路由、少量易踩坑的设计要点。
> 后端目录与接口约定见 [backend-structure.md](./backend-structure.md)。

## 技术栈

FastAPI · SQLAlchemy · Vue 3 / Vben Admin · MySQL

## 仓库结构

```text
Antibody_Forge/
├── bbctg_vita_server/     # 后端（内部见 backend-structure.md）
├── bbctg_vita_web/        # 前端 monorepo（业务 app: apps/antibody_vita；其余为 Vben 基础包）
├── config/                # 各环境 vita_server.env（真实文件不入库，模板 *.gitkeep 入库）
├── pet-proxy/             # 桌宠「大肥鱼」的本机代理，见 fatfish.md
├── repository/            # 上传、回传、日志等运行时文件（gitignore）
├── docs/                  # 文档
├── .github/workflows/     # CI：quality.yml 测试与构建
├── start_dev.bat / .sh    # 启停脚本（restart / stop / status；Linux 另有看门狗与 cron 安装），见 deploy.md
├── backup.sh              # Linux：数据库与附件备份，见 deploy.md「备份与恢复」
└── ensure_deps.py         # 启动脚本调用：补齐缺失的 Python / 前端依赖
```

## 快速启动

Windows 在仓库根运行 `start_dev.bat`；Linux test/prod 运行 `./start_dev.sh`。首次运行需先准备环境配置和数据库，完整步骤见 [deploy.md](./deploy.md)。

改功能时直接做完。表结构由 Agent 当轮打进主库，代码推到服务器正在跟踪的分支后自动部署。约定见 [README.md](./README.md#开发约定)。

## 模块路由

下表只列当前存在的真实路径；字段、状态和接口细节见 [模块文档索引](./README.md#模块文档)。

| 模块 | 前端 | 后端 | 说明 |
|------|------|------|------|
| 认证 | `/auth/login`、`/auth/yunzhijia` | `/api/auth`、`/api/user/info` | 密码 / 云之家 ticket |
| 千鼠万抗 · 靶点库 | `/atlas/targets` | `/api/atlas/targets/list` | 本地靶点主数据分页搜索与详情浏览 |
| 小鼠免疫 | `/serum/workbench`、`/serum/list`、`/serum/detail`、`/serum/edit` 等 | `/api/serum`、`/api/serum/workbench` | 免疫工作台（开做前准备）、实验列表、笼位、方案导出 |
| 免疫LNP下单中转 | `/serum/lnp-handoff` | `/api/serum/lnp-handoff/*` | 免疫方案本周 LNP 给药待确认中转，确认后写入抗原 LNP 下单与每周需求（已确认）；沿用 `serum.page.detail` 与 `menu.serum.list` |
| 抗体发现 · 发现工作台 | `/discovery/workbench` | `/api/discovery/workbench` | 剖鼠取细胞与筛选安排；工作台 / Excel |
| 抗体发现 · 发现旧工作台 | `/discovery/legacy-workbench` | `/api/discovery/legacy-workbench` | 千鼠万抗 21–24 年 Beacon 上机表。工作台 / Excel；有编辑权限才能改已有行的格子 |
| 抗体发现 · 噬菌体 | `/discovery/phage` | `/api/discovery/phage` | 来源、文库构建数据、产生数据分表保存，按主键关联。弹窗新增来源六项并可追加多条文库构建数据、列表筛选。文库构建数据弹窗可增删改，产生数据展示页可新增和修改；没有文库时产生数据直接挂在来源下。点击来源编号或操作栏「详情」可打开同一详情抽屉，来源为空时仍可点「详情」 |
| 抗体发现 · NGS测序 | `/discovery/ngs` | `/api/discovery/ngs` | 文库构建之后的测序上机，送合成后进入合成与验证 |
| 抗体检测 · 合成与验证 | `/discovery/synthesis-progress` | `/api/discovery/synthesis-progress` | 合成订单、到货及流式/亲和力初筛验证跟踪；One 库同步与比对 |
| 抗体检测 · 分包统计 | `/discovery/package-stats` | `/api/discovery/package-stats` | 按靶点和鼠型查看人、人&猴数据包和在途任务。每天拉取分包计数，每 30 分钟保存 Vita 在途汇总和 ONE 上机任务总数。单行刷新同步更新两类统计，可编辑预期，以及钉在最左边的 PM 反馈（催加急、没有功能抗体需要开免疫、处理人可在格子里下拉）。另有只登记的填写码，只能改这三项反馈。页面不显示、不筛选、也不提交负责人 |
| 抗体检测 · 亲和力检测 | `/discovery/affinity-detection` | `/api/discovery/affinity-detection` | 标题下的统计栏显示全部和各项目状态的记录数，按其他筛选条件跨页统计，点击状态可筛选列表。主表显示靶点名称、项目集编号、实验项目编号、创建人、实验类型、下单时间、备注、附件、开始时间、结束时间、实验员和实验项目分类，按新增时间倒序分页。主表的附件列可直接下载订单附件。右侧操作列默认收起，保留「操作」表头，点击小箭头展开整列，点击双箭头收起。展开后每行直接显示详情及有权限的排班、上传按钮。「详情」可查看订单信息、实验安排与结果（含记录本号）、记录信息，并可下载订单附件、实验结果和原始数据。详情不显示使用机器。支持按靶点名称、实验类型、项目级别、项目状态、实验负责人、实验人员、PM、创建人、实验记录本号和下单时间范围条件查询。实验负责人和实验人员使用相同的 11 人名单：筛选时选一个名字即可匹配包含该人员的记录，排班时可搜索、多选或清空。页面不再提供本地新增。[外部下单](./backend-structure.md#亲和力检测外部下单)通过 `/receive` 发送 JSON，保留上游创建人；实验项目编号已存在则更新该单，否则新建。订单附件通过 `files` 对象或数组传 `fileName` 和 `filePath`，文件名仅支持压缩包、Excel、Word 和 PDF。「开始排班」可保存起止时间、实验负责人、实验人员、记录本号、项目分类、项目状态、是否重复和备注。排班状态可选执行中、暂停、完成、终止、待开展、不开展。起止时间成对填写或一并清空，预计时长按小时计算。项目分类可选 T200、8K、Fortebio、Carterra、体外活性、Gator。是否重复默认否，仅作标记。「上传实验结果」弹窗分为实验结果和原始数据两个上传区，均可多选 ZIP、Excel、Word 文件，确认后一起保存新增和移除。订单附件、实验结果、原始数据各最多 20 个，页面上传单文件上限为 50 MB，受服务端上传配置约束。点击文件名通过 `/files/{file_id}` 加密下载；订单附件按保存的 OSS 路径去 OSS 取文件，实验结果和原始数据读取本地磁盘。订单和排班保存在 `discovery_affinity_detection`，文件信息存入 `discovery_affinity_file`，已移除的结果和原始数据保留原件但不可下载。排班及上传保存时校验记录版本，冲突须刷新 |
| 抗体检测 · 流式检测 | `/discovery/flow-detection` | 暂无 | 独立查看权限和菜单开关。只显示未开放提示，不参与首页快捷导航或登录起始页选择 |
| 抗体检测 · 流式待检测 | `/discovery/flow-pending` | `/api/discovery/synthesis-progress` | 在合成与验证页内切换，可直接返回。共用工单、权限和菜单开关，独立保存筛选；不显示亲和力列和负责人，不单列菜单 |
| 分子与细胞 · 引物库 | `/molecular-cell/primer-library` | `/api/molecular-cell/library-orders/catalog` | 引物的查看、编辑、导入导出 |
| 分子与细胞 · 文库构建 | `/molecular-cell/library-construction`、`/molecular-cell/library-construction/result` | `/api/molecular-cell/library-orders` | 建库工单、胶图与质检文件；发现交接 |
| 分子与细胞 · NGS入库记录 | `/molecular-cell/library-inbound` | `/api/molecular-cell/library-orders`（`/inbound*`） | 文库一键入库批次、库批次号传图（推进待交接）与入库记录维护；`molecular.library_inbound.view`、入库管理人、`molecular.total_admin` 或超级管理员可见 |
| 分子与细胞 · 出库审核 | `/molecular-cell/cell-checkout` | 细胞走文库出库接口，mRNA 走出库审核原接口 | 同一页两块：mRNA、细胞。各分区查看码、出库管理人、对应审核码、`molecular.total_admin` 或超级管理员可见列表与导出；通过和驳回须实持对应审核码，超级管理员不替代审核人，也不显示管理人角标。出库管理人或细胞审核人在这一页能看见混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite 的申请，文库构建仍按 `molecular.library.closed_types.*` 控制 |
| 分子与细胞 · 转染与表达 | `/molecular-cell/transfection`、`/molecular-cell/transfection/proteins` | `/api/molecular-cell/transfection` | 转染工单与转染表；文库单细胞孔板交接进来；结题只改本单；PCR 交到检测与合成，质粒交到合成与验证 |
| 分子与细胞 · 检测与合成 | `/molecular-cell/detection-synthesis` | `/api/molecular-cell/detection-synthesis` | PCR 转染点交接后的检测单；产物详情嵌在发现工作台整屏详情里；直接结题，或把合成质粒交到合成与验证 |
| 分子与细胞 · A组抗体改造 | `/molecular-cell/group-a` | `/api/molecular-cell/group-a` | 自己新建，或从合成与验证的改造单下过来；直接结题，或交到质粒转染 |
| 分子与细胞 · B组抗原细胞系质粒构建 | `/molecular-cell/group-b` | `/api/molecular-cell/group-b` | 列表直接改。点完成写成结题。右侧结题只改状态，删除只删本单。不交细胞系，不对接外部系统 |
| 分子与细胞 · 对照药合成 | `/molecular-cell/reference-drug` | `/api/molecular-cell/reference-drug` | 下单后等待合成，填开始时间变为合成中，点完成入库；列表无结题。六列模板上传，勾选下载列序不跟列表走 |
| 分子与细胞 · LNP-mRNA抗原制备 · 抗原 LNP-mRNA 下单 | `/molecular-cell/lnp-order` | `/api/molecular-cell/lnp-order` | 手填下单，或从免疫方案带出常规单；列表与详情不显示浓度列 |
| 分子与细胞 · LNP-mRNA抗原制备 · mRNA 库 | `/molecular-cell/mrna-library` | `/api/molecular-cell/mrna-library` | 入库位置、库存预警、质控图挂接。出库审核在出库审核页 |
| 分子与细胞 · LNP-mRNA抗原制备 · 每周需求推送 | `/molecular-cell/lnp-weekly` | `/api/molecular-cell/lnp-weekly` | 当周 LNP 给药清单，确认后不可改 |
| 效价数据 | `/serum/titer` | `/api/serum/titer` | 靶点、FACS、ELISA、附件（下载和统计导出强制 DRM 加密） |
| 效价实验列表 | `/serum/titer-orders` | `/api/serum/titer/order/*` | 项目编号固定在最左侧。右侧常用操作为「工单」→ 镁伽流式、「测序」→ 发现工作台、「数据」→ 效价数据；「更多操作」可编辑效价工单、查看关联流式工单。「血清状态」右边的「是否测阻断」只读显示免疫方案的是/否。只有方案为「是」且血清状态为已检测、已交接或已销毁时，该列和「更多操作」才显示「阻断实验」。顶部「快捷操作」可筛选未填日期、已填日期但未改为已检测，打开负责人统计或清除表格选区 |
| 阻断实验 | `/serum/blocking`、`/serum/blocking/detail` | `/api/serum/titer/blocking/*` | 小鼠免疫里，紧挨效价实验列表。免疫方案 `measure_blocking` 为「是」，并且在效价列表选鼠确定后才进入。选中的小鼠按小鼠ID顺序写入样本位，最多 24 只，没排到的留空，最右三列仍是无关血清、PC、三种 NC。方案改回「否」只离开列表，不删工单和已填结论。详情顶上按效价工单同一套 `serum_file` 上传原始数据。下面勾选 FACS 或 ELISA，勾了才显示对应的板，没勾不显示。板区标题是「阻断实验板管理」，右上角是「加 FACS 板」「加 ELISA 板」。每块板上面是 Excel 板布局，下面是挂到这块板上的原始数据。勾选和每块板的文件记在 `serum_titer_order.blocking_board`，旧单不回填。结论的小鼠 ID 只列出这次选中做阻断的鼠，靶点里没选的不出现。实验材料仍是抗原/细胞、PC、二抗三张，并排。列表「测序」与效价实验列表同一套，下到发现工作台。项目编号都可点进这张效价单实验 ID 对应的那一个免疫项目，地址是 `/serum/detail?id=` 该项目 id。实验 ID 只在后台用来一对一查找，页面上仍显示项目编号。没有对应项目时不跳，也不按项目编号另找一个。点项目编号不打开阻断详情。权限 `serum.page.titer_order`，菜单开关 `menu.serum.titer_order` |
| 镁伽流式工单 | `/mega-automation/flow-work-orders`（含 `/detail`） | `/api/mega-automation` | 铺板、校验、下发；Labillion 集成见 flow-work-order 文档 |
| 细胞系构建 · 细胞下单 | `/cell-line-construction/orders` | `GET`、`POST /api/cell-line-construction/orders`、`POST /orders/list`、`POST /orders/column_values`、`POST /orders/{id}/update`、`POST /orders/{id}/delete` | 查看列表需 `cell_line.page.order`，下单还需 `cell_line.order.create`，删除还需 `cell_line.order.delete`，编辑还需 `cell_line.order.edit`。默认最新下单在前。支持项目编号 / 靶点 / 下单人 / 质粒状态 / 基底细胞 / 实验状态快捷筛选、表头取值筛选与三态排序，点行打开只读详情抽屉（支持上下条切换与多行检测需求复制）。按 `sort_field` 和 `sort_dir` 对全部匹配订单排序后分页，空值置后，同值按最新下单在前。下单后恢复默认排序。列表和表单不展示类别、需求日期和转感染系统。备注前是基底细胞和实验状态。质粒状态、基底细胞和实验状态在编辑和查询时都是下拉：质粒状态可选质粒大提中、质粒大提完成或——，基底细胞可选 CHO-S、CHO-K1、KOP293（旧记录的 SHO-K1 按 CHO-K1 显示和筛选），实验状态可选实验开始、实验中止、实验完成或——。实验状态选「——」后，编辑保存会清空该字段，查询只匹配未填写的记录。介绍文字后的「下单」只填写检测需求及以前的列，靶点、下单人、细胞名称、需求量、质粒名称必填，项目编号和检测需求可空，登记日期和下单人默认取北京当天和当前用户。有 `cell_line.order.edit` 时操作列显示「编辑」，只补质粒状态及以后的列。列表可多选，勾选后「导出」变为醒目颜色，点「导出」把勾选行按当前列写成 Excel。有删除权限时操作列可删单条。16 点截止仅作提示，不自动改期。记录存入 `cell_line_order` |
| 细胞系构建 · 盘库、查询与质粒库 | `/cell-line-construction/inventory`、`/cell-line-construction/query`、`/cell-line-construction/plasmid-library` | 暂无 | 侧栏预览入口分别需要 `cell_line.page.inventory`、`cell_line.page.query`、`cell_line.page.plasmid_library`，各自有独立菜单开关。页面显示「尚未开放」，不显示模拟统计数。预览页不参与首页快捷导航和登录起始页选择，已保存的起始页失效时使用默认首页 |
| 工单数据回传 | 无前端 | `/api/order-experiment` | 设备 JSON → 落盘并记 `order_sync` |
| 上清板布局接收 | 无独立页面，在合成与验证抽屉里预览版布局 | `/api/protein-supernatant` | 擎科、君跻推送上清板布局 → `synthesis_supernatant_well`（一孔一行）；定时任务与版布局弹窗向两家查询接口补查 |
| 细胞库存 | `/serum/cell` | `/api/serum/cell_inventory` | 外部库只读 |
| 系统管理 | `/system/user-permission`、`/system/features` | `/api/system` | 用户、角色、权限、日志、功能开关 |
| 首页 / 个人中心 | `/home`、`/profile` | （复用认证接口） | 非业务主链路 |

前端业务请求统一走 `/api`（开发时由 Vite 代理到后端）。

## 设计要点

- **切页**：同一帧内连续点菜单或页签，只跳到最后一次选择的页面。新页加载中重新点击当前页菜单，立即结束进度条和遮罩，不提示已取消页面的迟到错误。切页异常时结束进度，不自动刷新；只有页面脚本或样式加载失败才提示先保存再刷新。成功进入带角标的页面后立即同步角标，同一菜单树已有查询在进行时不重复发送。
- **目录入口**：菜单开关和角色筛选后，「抗体检测」没有可见子页时不显示；仅剩「分包统计」时，目录跳转到该页。
- **菜单**：结构由前端路由 `meta` 维护，不把菜单树落库；`sys_feature_flag` 控制功能/任务开关（见 [auth-permissions.md](./auth-permissions.md)）。分子与细胞看得见的子菜单另有未读角标，记在 `molecular_menu_pending`（菜单、工单、清掉的时间）。只给该模块管理人和分子总管理（`molecular.total_admin`）显示。编辑和查看是 0，0 不显示。历史工单没有这一行，不计入。打开列表不清。引物库、文库构建、转染与表达、检测与合成、mRNA 库不显示未读。入库记录按 batch_key 去重，同一批算 1；该库批次已有图片的行不计入，这一批还有没图的未清行时数字不减完；上线后新传图会记下已清，删图不把未读加回来；已经有图的旧行靠计数排除，不改未读行。出库审核里 mRNA 已通过即不计，细胞须已通过且申请单上有整批质控图才不计。A 组、B 组、对照药仍是点开始即清。LNP 下单点构建开始即清，状态是有质粒的改成点线性开始才清。每周需求只计已确认且尚未正式导出的行，下载副本不清。LNP-mRNA抗原制备的数字是抗原下单和每周需求未读的合计，不再计入 mRNA 库。已经满足条件的旧行靠计数排除，不在启动时回填。
- **鉴权模型**：RBAC + 权限包 + 个人覆盖；组织字段不参与鉴权；权限点、功能开关默认值在各模块 `permissions.py` 登记，写接口的权限和操作日志名称写在路由上（详见权限文档）。

## 定时任务

共 9 个，实现位于 `bbctg_vita_server/jobs/`；任务清单、默认时间与启用条件见 [deploy.md](./deploy.md)「定时任务」。
