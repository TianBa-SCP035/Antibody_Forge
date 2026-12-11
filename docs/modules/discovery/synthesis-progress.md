# 抗体检测 · 合成与验证

> 跟踪算法挑选序列的合成下单、到货，以及流式结合与亲和力初筛验证和序列改造进度。一行对应一个合成与验证批次（含常规外送合成、内部转染、改亚型及序列改造）；详细的结合/亲和力数据分析在 One 系统完成，本模块只记录进度与初筛结论。NGS测序送合成会在这里新建一条常规合成、合成到货的工单。相关：[项目工作台共用约定](../workbench.md) · [发现工作台](./workbench.md) · [NGS测序](./ngs.md) · [千鼠万抗 · 靶点库](../atlas/target-library.md) · [认证与权限](../../auth-permissions.md)

## 1. 入口与权限

- **前端路由**：`/discovery/synthesis-progress`（组件 `src/views/Discovery/synthesis/SynthesisProgress.vue`；启用 `keepAlive`，切走超过 10 分钟再次进入时静默刷新）。
- **流式待检测**：菜单在抗体检测下、合成与验证旁边，路由 `/discovery/flow-pending`（路由名 `DiscoveryFlowPending`），仍是上面这个组件。权限和菜单开关不新登记，沿用 `discovery.page.synthesis_progress` 和 `menu.discovery.synthesis_progress`。这一页专门做流式，不另开工单。列表、表头取值、统计和导出在服务端只出流式状态为 `未检测`、`待检测`、`检测中`、`需重检`、`待做PPT`、`已完成`、`未检测（重检）`，以及旧值 `流式待检测`、`流式已完成`（请求体 `flow_pending: true`），这一页清不掉；`流式不适用` 和空的流式状态不进。不要求主状态是待检测或检测中。旧值不批量改库：这一页把 `流式待检测` 显示成 `未检测`，`流式已完成` 显示成 `已完成`。状态列只显示流式，没有亲和力那一格。未检测、待检测、检测中、需重检、待做PPT、已完成可以手选，颜色是未检测和待检测蓝、检测中橙、需重检黄、待做PPT浅绿、已完成深绿。`未检测（重检）` 不进下拉，由「重检」勾选写入。勾上后整行变红，状态写成 `未检测（重检）`，并只清掉计划检测日期，检测项目和肿瘤细胞系不动；取消勾选后红行去掉，状态回到 `未检测`，`flow_recheck_note` 留着。检测中、需重检、待做PPT 不自动跳转。填上计划检测日期后，这一页的流式状态写成 `待检测`，不改主状态；日期空着不因此改状态。上传 PPT（仍挂在本工单 `flow_ppt`）把 `flow_status` 写成 `已完成`，同时把主状态写成 `已完成`，去掉重检勾，并按终态把 `sort_order` 清空、重编其余未完成队列。检测中、待做PPT、需重检、未检测、待检测都不改主状态。只上传判表 Excel 不改成已完成。合成与验证不传 `flow_pending`。列表和页内 Excel 不显示亲和力日期、亲和力总结、亲和力人员、亲和力阳性率、原始数据、蛋白亲和力、负责人、亲和力状态；流式日期、流式结果、流式阳性率、功能实验和其余列留下，并多出重检勾选、备注、检测项目、肿瘤细胞系、是否有细胞和计划检测日期。检测项目在这一页按原文换行显示全文，行高跟着内容变，列宽仍跟合成与验证同一套；肿瘤细胞系手填。这一页操作列不放详情、认领、取消。流式阳性率只显示算出来的比例，没有流式结果文件就空着，不把挑选方式等别的字段显进来。工单批次、发货日期和其余共用列与合成与验证是同一条记录、同一字段、同一列宽。任意一行写下后，之后新建的工单自动带上这两项最近一次写下的内容，别的靶点也带，已经存在的工单不回填。是否有细胞是勾选，勾上显示绿色的「有」，不按靶点抄细胞信息。计划检测日期紧挨是否有细胞，用日历选。这四列有表头筛选。上传、编辑仍按原权限。两边读写同一张 `discovery_synthesis_order`。筛选记在 `synthesisFlowPending`，列偏好 `discoveryFlowPendingViewPrefs.v1`，Excel 列序 `discoveryFlowPendingSheetColumnOrder.v1`，和合成与验证分开。导出文件名是「流式待检测」，表里同样去掉上述亲和力列，流式状态按这一页的显示名写出。
- **默认顺序**：没点列头、也没按队列号排时。合成与验证有发货日期 `arrival_date` 的排前面，没有的排后面。同一边按靶点名称从小到大，再按 id 从小到大。日期只认 NULL，不和空字符串比，也不 CAST。流式待检测不套这套。`已完成` 和旧的 `流式已完成` 永远排在最后。没完成的按靶点名称归在一起；同一靶点里，没有流式日期的算没检测，这些按发货日期 `arrival_date` 从早到晚排在该靶点前面，没有发货日期的排在有发货日期的后面，已经写了流式日期但还没完成的再排在后面。发货日期用合成单已有的 `arrival_date`，不新造日期。日期只认 NULL，不和空字符串比，时间也不 CAST 成 DATETIME。点了列头就按那一列排，只在这次打开有效，关掉再进来回到各自的默认；队列号排序这次点了就按队列，关掉再进同样回到默认。导出没带 `sort_field` 时跟当前页走。新写上日期的时刻仍记在附件表一条内部记录（`file_kind = aff_touch`），不出现在文件列表，不参与阳性率，不改表结构，也不给旧单补名次。合成与验证的默认顺序不看这份时刻，也不看结果上传时间。
- **菜单**：侧栏父级「抗体检测」不新登记开关，权限用 `discovery.page.synthesis_progress`。合成与验证和流式待检测仍共用 `menu.discovery.synthesis_progress`。关掉抗体发现的 `menu.discovery` 不会藏这两页。
- **细胞系下单**：侧栏顶层入口，路由 `/cell-line-order`。权限沿用 `discovery.page.synthesis_progress`，不新登记菜单开关。页面只写还没开放，没有表单、保存或建表。
- **接口前缀**：`/api/discovery/synthesis-progress`。
- **权限控制**：多项编辑权限同时具备时取并集；超级管理员（`is_superuser`）具备除查看合成阳性率以外的全部权限。`已取消` 工单只给全部编辑（`edit`）或同时具备亲和力与流式权限的人看，其他人看不到，状态筛里也不给这一项。这两类人没在状态筛选里选「已取消」时，列表、统计和导出都不含 `status == '已取消'`；筛选项仍留着，选上才出现。浏览器里以前记住的筛选，第一次打开不把「已取消」当成已选。

| 权限代码 | 作用域 | 允许的操作与字段范围 |
|---|---|---|
| `discovery.page.synthesis_progress` | 查看与外部订单核对 | 访问页面；`/check_remote` 可能绑定 One 记录并回填本地字段；调用 `/list`、`/column_values`、`/options`、`/recorded_targets`、`/check_remote`、`/export_list`。不具 `edit` 时 `synthetic_corp`（合成公司）一律返回 `***`（列表、核对结果与候选、来源快照与差异、保存返回、导出），`options.synthetic_corps` 为空，按合成公司的筛选、表头筛选与排序被忽略，`/column_values` 取合成公司返回 403；具 `eng_edit` 时改造类工单（见下行）的合成公司保留原值，`options.synthetic_corps` 照常返回 |
| `discovery.synthesis_progress.edit` | 全部编辑（`full`） | 新建工单、抽屉「加单」、修改全部可写字段（含 `target_color` 靶点底色标记）、调整队列排序、「认领」按钮在负责人为空与 `无人问津` 间切换（标记为 `无人问津` 即开放 PM 认领）、删除未关联 One 的任意状态工单、采用外部来源最新值（`/adopt_source`）、手动触发 One 库全量同步（`/sync_now`） |
| `discovery.synthesis_progress.pm_edit` | PM 操作（`pm`） | 新建工单（`pm` 自动填本人，不可填 `owner`）、抽屉「加单」、认领 `无人问津` 批次（`/claim`，不限工单归属），认领后 7 天内可退回 `无人问津`，不能改给他人；负责人与 `pm` 都为空的批次「认领」即把 `pm` 设为本人；修改字段、调整队列排序（`/reorder`）、删除未关联 One 的 `待下单` 工单仅限归属本人的工单：`owner` 是具体人员时只归负责人，`owner` 为空或 `无人问津` 时归 `pm`；可编辑字段（`PM_EDIT_FIELDS`）：`priority`、`sort_order`、`order_kind`、`supply_mode`、`owner`（`无人问津` → 本人，或 7 天内本人 → `无人问津`）、`project_code`、`study_type`、`target_name`、`target_codes`、`mouse_strain`、`eng_type`、`eng_method`、`eng_parent_seq`、`eng_requirement`、`remark`、`transient_cell_line`、`tumor_cell_line`（不可改 `pm`、`experiment_id`、`target_type`、`status`、`eng_result`、合成订单及到货验证字段） |
| `discovery.synthesis_progress.eng_edit` | 改造实验员（`eng`） | 管全部改造类工单（不看下单人或负责人）：`order_kind == '改造'`，或 `supply_mode` 为 `内部转染` / `改亚型`。新建只能建这类工单，`order_sender` 自动填本人显示名（关联 One 后照常跟随 One），`pm` 默认本人、可改，不可填 `owner`；这类工单可修改除 `owner`、`target_color` 及亲和力 / 流式字段外的全部可写字段（`ENG_EDIT_FIELDS`，含 `status`、合成订单与到货字段、`synthetic_corp`），可调整队列排序（`/reorder`），可删除其中未关联 One 的任意状态工单；保存后不能把工单改成非改造类。不能认领，不能采用来源差异或手动同步 |
| `discovery.synthesis_progress.affinity_edit` | 亲和力实验员（`affinity`） | 仅可修改已有工单（不可新建）；可编辑字段（`AFFINITY_EDIT_FIELDS`）：`affinity_status`、`affinity_owner`、`affinity_result`、`affinity_date`、`report_reason`；可上传和删除列表上的亲和力结果 Excel 和原始数据文件夹。不能打回 `已完成` 工单（`检测中` 工单里单项完成仍可改回） |
| `discovery.synthesis_progress.flow_edit` | 流式实验员（`flow`） | 仅可修改已有工单（不可新建）；可编辑字段（`FLOW_EDIT_FIELDS`）：`flow_status`、`flow_date`、`flow_note`、`flow_recheck`、`flow_recheck_note`、`flow_detect_item`、`flow_tumor_line`、`flow_has_cell`、`flow_plan_date`；可上传和删除列表上的流式PPT、流式Excel。主状态 `已完成` 时，流式页的状态（含待检测）和重检勾选、备注仍可改，旧的 `流式待检测` / `流式已完成` / `流式不适用` 仍不可改。同时具备 `affinity_edit` 与 `flow_edit` 时，可在有未出原因时把亲和力标为已完成，可把 `已完成` 工单「打回待检测」（见第 3 节），可把任何未取消的工单改为 `已取消`（不能从 `已取消` 改回）；`status` 不能做其他修改 |
| `discovery.synthesis_progress.view_positive_rate` | 数据范围 | 只控制工作台「显示字段」和列表里的亲和力阳性率、流式阳性率，以及列表、批量保存、排序、文件列表/上传/删除返回里的 `affinity_positive_rate`、`flow_positive_rate`。不进角色包，不拿它拦整个列表。没有这个码时这两列不出现（Excel 本来也不画），接口不返回这两个键。超管不因超管身份放行，要个人 allow 且没有 deny |
| `serum.page.detail` | 跨模块跳转 | 点击行操作「详情」按 `experiment_id` 或 `project_code` 跳转免疫实验详情页（`/serum/detail?id=`） |

## 2. 数据与编号

主表为 `discovery_synthesis_order`，一行对应一个合成与验证批次。唯一约束：`uk_discovery_synthesis_order_id`（`synthesis_order_id`）、`uk_discovery_synthesis_order_source_one`（`source_one_type` + `source_one_id`）。

| 字段 | 含义 | 规则与取值 |
|---|---|---|
| `id` | 主键 ID | 数据库自增 `BigInteger` |
| `synthesis_order_id` | 系统单号 | 格式 `SYN-yyMMdd-XXXXXX`（6 位大写字母数字），创建时自动生成，保存时忽略传入值 |
| `source_one_type` / `source_one_id` | 外部来源标识 | `ngs`（`one_task_ngs_data_analyze.id`）或 `beacon`（`one_task_beacon_data_analyze.id`）；手填未关联记录为 `NULL` |
| `source_snapshot` | 外部来源快照 | JSON，保存最近一次 One 库同步或核对的 10 个字段值（见 §5） |
| `status` | 主状态 | 必填，默认 `待下单`；枚举：`待下单`、`待构建`、`构建中`、`构建完成`、`待转染`、`转染中`、`合成中`、`待检测`、`检测中`、`已完成`、`已取消`。后五个新状态只给从序列改造下到 A组的那张原单，表头筛选按这个顺序能看到；顶部统计块仍按原来的待下单、合成中、待测/检测中、已完成计数，不把旧单算进新状态 |
| `assay_only` | 交接指定检测项 | 可空，不回填，最长 16。只允许空、`流式`、`亲和力`。由质粒转染交接按检测备注整段原文写入，页面不能手改。状态列：`流式` 时不显示亲和力标签，`亲和力` 时不显示流式标签，不显示成不做 |
| `priority` / `sort_order` | 优先级与队列号 | 四档：`吉吉国王` > `非常紧急` > `加急` > `正常`（默认 `正常`）；未完成行 `sort_order` 为 `1..N`，终态（`已完成`/`已取消`）为 `NULL`，规则见 [项目工作台共用约定](../workbench.md) |
| `order_kind` | 订单性质 | 必填，默认 `常规合成`（「序列改造」视图下新建默认 `改造`）；枚举：`常规合成`、`改造` |
| `supply_mode` | 供应方式 | 必填，默认 `合成到货`；枚举：`合成到货`、`内部转染`、`改亚型` |
| `target_name` / `target_codes` | 靶点名称与编号 | `target_name` 最长 128；`target_codes` 为大写去重 JSON 数组，关联本地 `target.snum` |
| `target_type` | 靶点类型 | 最长 64；预设 13 项：`分泌型`、`I型跨膜`、`II型跨膜`、`III型跨膜`、`IV型跨膜`、`单次跨膜`、`多次穿膜`、`GPI锚定`、`细胞膜蛋白`、`外周膜蛋白`、`脂锚定蛋白`、`胞内蛋白`、`其他`。保存传入 `target_codes` 且未传 `target_type` 时，按首个编号查 `target` 表自动推导 |
| `target_color` | 靶点颜色标记 | 枚举：`yellow`、`orange`、`red`、`green`、`blue`、`purple`（空或 `none` 清空） |
| `mouse_strain` | 小鼠品系 | 最长 128；多选或自填，按预设顺序在前、自填在后以顿号 `、` 拼接 |
| `selection_method` | 挑选方式 | 最长 128；预设：`EYE`、`DS`、`DS_JX`、`DS_RH`、`JX_P`、`JX_C`、`RH_P`、`RH_C`、`D`、`D_JX`、`D_RH`、`D模型`、`D模型-3轮`、`P`，支持多选与自填，按预设顺序以顿号拼接；填入 `补挑` 时从挑选方式中去掉，并在当次未传 `is_rechoose` 时把它设为 `是` |
| `is_rechoose` | 是否补挑 | 可空；枚举：`是`、`否` |
| `synthesis_code` / `order_no` / `batch_label` | 转码 / 订单号 / 批次 | 送测转码（最长 64）、合成订单号（最长 64）、工单批次（最长 255）。`TRF-` 开头的订单号是转染与表达交接写入的转染工单号：只由交接写入，已有的不能修改或清空，也不能手填（见 §5 第 7 项） |
| `synthetic_corp` | 合成公司 | 最长 64；预设：`君跻`、`擎科`、`金斯瑞`、`内部`，支持自填。新建改造类工单（`改造` / `内部转染` / `改亚型`）未填时默认 `内部`；关联 One 后 `内部` 与空值一样由 One 回填 |
| `order_sender` | 下单人 | 最长 128；系统内不可编辑，由 One 同步，原样保存订单文件上传人（多为「中文名 英文名」），见第 5 节；具 `eng_edit` 的改造实验员新建工单时填本人显示名 |
| `synthetic_count` / `arrival_count` | 合成个数 / 发货个数 | 可选非负整数（`0` 合法，空为 `NULL`；Excel 输入自动剥离 `个`/`条`）。`arrival_count` 只取上清推送的在板蛋白数（按样品名去重），One 不再写入 |
| `synthetic_date` / `arrival_date` / `flow_date` / `affinity_date` | 合成日期 / 发货日期 / 流式日期 / 亲和力日期 | `YYYY-MM-DD`。`arrival_date` 页面称发货日期，指上清发货，只取合成公司上清板布局推送（见 §One 同步的快照字段说明），One 不再写入。保存时若清空 `affinity_date` 且当次请求未传 `affinity_result`，后端自动将 `affinity_result` 清空为 `NULL` |
| `affinity_status` | 亲和力检测状态 | 枚举：`亲和力待检测`、`亲和力检测中`、`亲和力已完成`、`亲和力不适用`（仅 `多次穿膜`，系统写入，不能手选）；验证前阶段为 `NULL` |
| `affinity_owner` | 亲和力人员 | 可多人，按填写顺序以 `、` 拼接（输入可用逗号、顿号、加号分隔，去重），拼接后最长 64；抽屉与 Excel 编辑左键单选、右键追加，Excel 粘贴逐个匹配人员；表头筛选按单个人名 |
| `affinity_result` | 亲和力总结 | 可空；枚举：`正常`、`阳性极少`、`全阴`。库字段仍是 `affinity_result`，选项和保存值不变。列表表头、显示字段、筛选、导出表头和抽屉都叫亲和力总结。日期格里的上传按钮仍叫亲和力结果，筛选仍按日期。Excel 粘贴旧表头「亲和力结果」仍写入这一列 |
| `report_reason` | 未出原因 | 最长 500，保留换行 |
| `flow_status` | 流式检测状态 | 合成与验证主表仍用 `流式待检测`、`流式已完成`、`流式不适用`；验证前阶段为 `NULL`。流式待检测页另可写成 `未检测`、`待检测`、`检测中`、`需重检`、`待做PPT`、`已完成`、`未检测（重检）`。这七个不会被按流式日期的自动推导改回 `流式待检测` 或 `流式已完成`。填上 `flow_plan_date` 且当次没有手选 `flow_status` 时写成 `待检测`。勾上重检只把 `flow_plan_date` 清空。上传流式 PPT 时主状态写成 `已完成`，并让这张单出队、重编其余队列。按结果文件回填日期时也不改 `flow_status`，所以打开列表或只上传判表不会把旧的 `流式待检测` 写成 `流式已完成`；手填 `flow_date` 仍按原规则改。已取消工单不能改流式状态，勾重检或上传 PPT 同样拒绝。不批量改旧行 |
| `flow_recheck` | 流式重检勾选 | `TINYINT(1)`，默认 0。勾上把 `flow_status` 写成 `未检测（重检）`，取消勾选且当前是这一态时回到 `未检测`。不占用 `flow_note` |
| `flow_recheck_note` | 流式重检备注 | 最长 500，保留换行。取消重检勾选时留着 |
| `flow_detect_item` | 检测项目 | 最长 200，手填。新建工单没填时，带上全表最近一次写下的非空值，不限靶点。已经存在的工单不回填 |
| `flow_tumor_line` | 肿瘤细胞系 | 最长 200，手填。新建时的带入规则和检测项目相同，两项各自取最近一次非空值。不是检测细胞同步，不按靶点抄细胞信息 |
| `flow_has_cell` | 是否有细胞 | `TINYINT(1)`，默认 0。勾上显示绿色的「有」。不按靶点抄细胞信息 |
| `flow_plan_date` | 计划检测日期 | `YYYY-MM-DD`，日历选择，紧挨是否有细胞。写上非空日期后，流式页状态变成 `待检测`，主状态不动；清空日期不因此改状态。勾上重检时这一列被清空 |
| `flow_note` | 流式说明 | 最长 500，保留换行 |
| `owner` | 负责人 | 最长 64；`无人问津` 是审核人标记的「可认领」状态，空值不可认领。仅具 `pm_edit` 新建工单时 `pm` 自动填为当前操作人姓名首词；新建 `改造` 单或保存将 `order_kind` 设为 `改造` 时，若 `pm` 为空同样自动填入。`owner` 保持请求值或空值 |
| `owner_claimed_at` | 负责人认领时间 | 不可直接写入；`owner` 变成具体人员（认领或直接修改）时记为当前时间，变为空或 `无人问津` 时清空。PM 退回 `无人问津` 须在此时间后 `CLAIM_RETURN_DAYS`（7）天内，为空视为已超期 |
| `remark` | 检测备注 | 最长 1000，保留换行 |
| `transient_cell_line` | 瞬转细胞系 | 最长 200，可空。空存 `NULL`，不回填。跟检测备注同一批人能改。列表上和 `tumor_cell_line` 合在检测备注右边的一列里，左边这一格 |
| `tumor_cell_line` | 肿瘤细胞系 | 最长 200，可空。空存 `NULL`，不回填。不是流式页的 `flow_tumor_line`。列表上在同一列的右边 |
| `eng_type` | 改造类型 | 最长 128；预设：`亲和力`、`人源化`、`去PTM`、`Tm`、`PI`、`亲水性`、`稳定性`、`CIC`、`HIC`、`Tagg`、`糖基化`、`氧化风险`、`脱酰胺风险`、`同家族交叉`、`VHH序列改造`、`改亚型`、`其他`，支持多选与自填，按预设顺序以顿号拼接 |
| `eng_method` | 改造方式 | 最长 128；预设：`AI`、`NGS姐妹克隆`、`理性设计`、`饱和突变`、`其他`，支持多选与自填，按预设顺序以顿号拼接 |
| `eng_parent_seq` / `eng_requirement` / `eng_result` | 改造详情字段 | 改造序列或母本（最长 500）、改造要求（最长 1000）、改造结果（最长 500），均保留换行 |
| `project_code` / `experiment_id` / `study_type` / `pm` | 项目串联字段 | 各最长 64；`experiment_id` 仅用于跨模块关联与搜索，前端表格与抽屉不展示该列 |
| `supernatant_checked_at` | 上清补查时间 | 只读；最近一次向合成公司查询上清板布局的时间（定时补查或抽屉里手动查询都会写），见 §7 |
| `created_by` / `created_at` / `updated_at` | 审计字段 | 创建人与创建/更新时间；序列化输出另附计算字段 `drift_fields` 与 `has_drift`，以及按订单号（不区分大小写）汇总的上清孔位 `supernatant`：`wells`（已收孔位数，含未合成）、`not_synthesized`（未合成个数）、`first_received_at`（首次接收时间） |

生产进程启动时，若 `discovery_synthesis_order` 还没有 `transient_cell_line`、`tumor_cell_line`，只加这两列（`VARCHAR(200)` 可空，紧挨检测备注）。已经有就不再加。local、test、prod 是同一个库，只在 `app_env=prod` 且 MySQL 上跑。先 `ALGORITHM=INSTANT` 且不带 LOCK，失败再 `ALGORITHM=INPLACE, LOCK=NONE`。失败只记日志，不打断启动。不回填旧单。

生产进程启动时，只在 `app_env=prod` 且 MySQL，对上 `id=3518`、系统单号 `SYN-261105-9YJJ1S`、订单号 `CN2611050004579`、当前 `status=待检测`、`flow_status=已完成` 这一行，才把 `flow_status` 改成 `流式已完成`、`status` 改成 `已完成`、`sort_order` 置空，并保留原来的 `updated_at`。对不上不改、不写审计；改到只记一条系统审计（操作名「合成单改已完成」）。不重编其他工单的排队，也不改下拉和流式页五态。

## 3. 状态与流转

### 自动推导与手动修改规则（`sync_derived_statuses`）

当新建工单，或保存请求未显式传入 `status` 且修改了 `AUTO_STATUS_FIELDS`（`order_no`、`supply_mode`、`arrival_date`、`affinity_owner`、`affinity_date`、`report_reason`、`flow_date`、`target_type`、`target_codes`、`affinity_status`、`flow_status`），或 One 库同步回填/采用 `order_no`、上清推送写入 `arrival_date` 时触发自动推导；若请求显式传入 `status`，直接保存人工指定的 `status`。

1. **手动切换实验子状态联动**：
   - 将 `affinity_status` 打回 `亲和力待检测` 时保留 `affinity_owner`（与整单打回一致，留作记录）。
   - 亲和力实验员（无全部编辑）将 `affinity_status` 设为 `亲和力检测中` 或填写 `affinity_date` 时，若 `affinity_owner` 为空且未同时传入，自动填为当前操作人姓名首词；已有人员时不覆盖也不追加，全部编辑权限操作不自动填。
   - 手动设置的 `affinity_status`、`flow_status` 与 `status` 会被保留，修改备注等普通字段不会将其覆盖回退。
   - 手动把 `status` 设为 `待检测` / `检测中` 时，为空的 `affinity_status` 设为 `亲和力待检测`（`多次穿膜` 为 `亲和力不适用`）、`flow_status` 设为 `流式待检测`（分泌型为 `流式不适用`），状态列随即显示实验状态胶囊；之后改订单号、供应方式或 One 回填不会退回合成阶段，只有清空验证数据后没有任何数据才会回去（见下一条）。
   - **没出报告 / 不做了**：全部编辑或同时具备亲和力、流式权限者可在有未出原因时把亲和力标为 `亲和力已完成`（结案、不出报告）；流式不做时把 `flow_status` 标为 `流式不适用`（细胞型也可）。两项都结束后整单自动完成。`多次穿膜` 不做亲和力，亲和力固定为 `亲和力不适用`，流式结束即整单完成。
   - **打回待检测**：把 `status` 从 `已完成` 手动改为 `待检测`（全部编辑等也可改为 `检测中`）即重做，`affinity_status` 与 `flow_status`（`流式不适用`、`多次穿膜` 的 `亲和力不适用` 除外）一并回到待检测，日期与人员保留作记录。
   - **VHH序列改造**：`eng_type` 按顿号、逗号或分号拆开后，有一项包含 `VHH序列改造` 的工单，状态下拉只有「待检测」「流式」「亲和力不适用」。待检测只把 `status` 写成待检测，不改两个子状态，也不自动补成待检测；流式只把 `flow_status` 写成 `流式待检测`，亲和力不适用只把 `affinity_status` 写成 `亲和力不适用`，主状态不是待检测或检测中时同时把 `status` 写成待检测。请求若把 `status` 改成待检测以外的主状态则拒绝，`flow_status` 允许写成 `流式待检测`，或流式页的 `未检测`、`待检测`、`检测中`、`需重检`、`待做PPT`、`已完成`、`未检测（重检）`，`affinity_status` 只允许写成 `亲和力不适用`；请求没改的字段保持原值。子状态已经是目标值时，主状态仍会补成待检测。之后的自动推导保留这两项；空着且没有对应日期的子状态不补成待检测，填了亲和力或流式日期仍按原规则写成已完成。主状态已经是待检测或检测中时，改订单号、靶点或 One 回填不会退回合成阶段，清空验证数据仍按原规则退回。手选的亲和力不适用也不把整单推成已完成。打开页面不回写，也不批量改已有工单。其它改造类型和筛选项不变。
   - **整单完成确认**：页面修改已有工单时，若保存会让 `status` 从非 `已完成` 自动推导为 `已完成`（填日期、改实验状态、粘贴等；请求里直接传 `status` 的手动修改不弹），接口不落库、返回 `{needs_confirm: true, message}`；前端弹窗确认后带 `confirm_complete: true` 重提，取消则不保存并刷新。无法打回的人，提示中会写明完成后不能再改回。新建与 One 同步不弹。
2. **验证前阶段**（`arrival_date`、`affinity_owner`、`affinity_date`、`report_reason`、`flow_date`、`affinity_status`、`flow_status` 均为空；或当次清空了其中的验证数据、清完后五项数据都为空，且检测中 / 已完成的子状态不是手动标的。清空 `arrival_date` 任何供应方式都适用；清空人员、日期、未出原因只适用于 `合成到货`（还没发货时误填的检测数据删干净就退回），`内部转染` / `改亚型` 手动推进的阶段不动。「手动标的」指 `亲和力检测中` 不是这次清掉 `affinity_owner` 带出的、`亲和力已完成` / `流式已完成` 不是这次清掉对应日期带出的；当次显式传了子状态时也不退回）：
   - `affinity_status` 与 `flow_status` 置为 `NULL`。
   - 若 `order_no` 非空，或 `supply_mode` 非空且不等于 `合成到货`（即 `内部转染` 或 `改亚型`），主状态推导为 `合成中`；否则为 `待下单`。改造类型含 `VHH序列改造`、且当前主状态已是 `待检测` 或 `检测中`、这次又不是清空验证数据时，主状态保持不变。
3. **验证阶段子状态推导**：
   - **亲和力子状态**：若 `target_type == '多次穿膜'`，强制设为 `亲和力不适用`。离开多次穿膜且当次未显式传 `affinity_status` 时，按下面的规则重算。
     - 已为 `亲和力已完成` 时保持（有未出原因即结案，改原因文字不影响）；当次未显式传 `affinity_status` 时有两种回退：原本没有未出原因、这次新填了（报告卡住）回到 `亲和力待检测`；清空了 `affinity_date` 且没有未出原因时回到 `亲和力检测中`（有 `affinity_owner`）或 `亲和力待检测`。
     - 否则若 `report_reason` 非空，设为 `亲和力待检测`（保留原 `affinity_owner`）。
     - 否则当 `affinity_status` 未设置，或当次未显式传 `affinity_status` 但修改了 `affinity_date` / `report_reason`、或在 `亲和力检测中` 时清空了 `affinity_owner` 时，按优先级推导：`affinity_date` 非空 → `亲和力已完成`；`affinity_owner` 非空 → `亲和力检测中`；其余 → `亲和力待检测`。
   - **流式子状态**：若 `target_type == '分泌型'`，强制设为 `流式不适用`；否则当 `flow_status` 未设置，或当次未显式传 `flow_status` 但修改了 `flow_date`（或从分泌型改为非分泌型且原为 `流式不适用`）时，有 `flow_date` 为 `流式已完成`，无则为 `流式待检测`。已经是 `未检测`、`待检测`、`检测中`、`需重检`、`待做PPT`、`已完成`、`未检测（重检）` 的，分泌型强制和按日期改写都不覆盖。
4. **验证阶段主状态推导**：只看两个子状态，不要求日期。
   - `affinity_status` 为 `亲和力已完成` / `亲和力不适用`，且 `flow_status` 为 `流式已完成` / `流式不适用` 时，主状态为 `已完成`。例外：`合成到货`（或供应方式为空）的工单没有 `arrival_date` 时，靠填日期推出的完成停在 `检测中`（多半是发货前误填，完成后实验员自己打不回），补上发货日期即自动完成；当次显式标子状态的照常完成，已是 `已完成` 的工单不受影响。
   - 否则若 `affinity_status` 为 `亲和力检测中`/`亲和力已完成`，或 `flow_status` 为 `流式已完成`，主状态为 `检测中`；其余为 `待检测`。
5. **终态与 A组中间状态保持规则**：
   - 当前主状态为 `已取消` 时，始终保持 `已取消`。
   - 当前主状态为 `已完成` 时跳过自动推导，改日期、未出原因、到货等都保持 `已完成`，实验子状态也不能单独修改（需先打回待检测）。流式页写入 `未检测`、`待检测`、`检测中`、`需重检`、`待做PPT`、`已完成`、`未检测（重检）` 或重检勾选时除外，主状态仍保持 `已完成`。上传流式 PPT 是另一条：主状态写成 `已完成`，并出队重编。唯一例外是要不要做的实验变了：分泌型与非分泌型之间（流式）、多次穿膜与其他类型之间（亲和力）。例如将 `已完成` 的分泌型工单改为 `I型跨膜` 会自动重开为 `检测中` 并重新入队；多次穿膜改去其他类型后要补亲和力。
   - 当前主状态为 `待构建`、`构建中`、`构建完成`、`待转染`、`转染中` 时，普通保存和外部同步都不覆盖这五个值，也不改亲和力、流式子状态。`待检测` 及以后仍按上面的规则推导。没有进过 A组的合成单不会被推导写成这五个状态。A组点结束把来源单写成 `构建完成`，已是 `待转染`、`转染中`、`待检测` 及以后的不退回。
   - `assay_only` 只允许空、`流式`、`亲和力`。空着时上面的推导不变。为 `流式` 时不把亲和力补成待检测，也不写成不适用，流式完成就能把主状态走完；为 `亲和力` 时对称。分泌型仍把流式写成不适用，多次穿膜仍把亲和力写成不适用，这两条不看 `assay_only`。

### 校验与错误规则

| HTTP 状态码 | 触发条件 | 错误信息 |
|---|---|---|
| `422` | 新建工单（无 `id`）时传入 `affinity_status` 或 `flow_status` | `请先创建工单，再修改实验状态` |
| `422` | 页面新建（`/save`、`/save_batch` 无 `id`）缺必填项：请求未选 `order_kind`/`supply_mode`，或 `mouse_strain`、`pm`、靶点（`target_name` 或 `target_codes`）为空；`改造` 单另需 `eng_type`、`eng_method`、`eng_parent_seq`、`eng_requirement`。One 自动建单与已有工单不校验 | `请先填写必填项：{缺少项}` |
| `422` | `status == '已取消'` 的工单传入 `affinity_status` 或 `flow_status` | `已取消工单不可修改实验状态` |
| `422` | `status == '已完成'` 的工单传入 `affinity_status` 或 `flow_status`（同一请求未改 `status`） | `工单已完成，不能再改实验状态；需要重新检测请先打回待检测` |
| `422` | `report_reason` 非空（含当次传入或原值未清空）时手动将 `affinity_status` 设为 `亲和力检测中`，或既无 `edit`、又未同时具备 `affinity_edit` 与 `flow_edit` 时设为 `亲和力已完成` | `请先清除未出报告原因，再修改亲和力状态` |
| `422` | 手动将 `affinity_status` 设为 `亲和力检测中` 但当前用户无法解析出姓名 | `无法识别当前亲和力人员姓名` |
| `422` | `target_type == '多次穿膜'`（含当次传入或原值）时手动传入 `affinity_status` | `多次穿膜靶点不需要亲和力实验` |
| `422` | 非多次穿膜时手动将 `affinity_status` 设为 `亲和力不适用` | `亲和力不适用只用于多次穿膜靶点` |
| `422` | `target_type == '分泌型'`（含当次传入或原值）时手动传入 `flow_status` | `分泌型靶点不需要流式实验` |
| `422` | 仅具 `pm_edit` 调用 `/claim`：负责人为空但已有 `pm` / 已被他人负责 / 本人认领超过 7 天 | `该批次尚未开放认领，标记为「无人问津」后才能认领` / `该批次已被 {cur_owner} 认领，不可重复认领` / `认领已超过 7 天，不能退回「无人问津」` |
| `422` | 具 `edit` 调用 `/claim` 时负责人已是具体人员 | `该批次已由 {cur_owner} 负责，如需调整请直接修改负责人` |
| `422` | 调用 `/reorder` 时任一记录处于终态或 `sort_order` 为空 | `终态记录不参与排序` |
| `422` | 调用 `/adopt_source` 时记录无 `source_snapshot` 或未指定有效可采用字段 | `该记录没有可用的外部来源快照` / `未指定可采用的来源字段` |
| `422` | 修改或清空 `TRF-` 开头的订单号；新建或修改时手填 `TRF-` 开头的订单号 | `订单号是转染与表达交接时写入的转染工单号，不能修改` / `TRF- 开头的订单号只能由转染与表达交接写入` |
| `422` | 删除已关联 One 订单（`source_one_id` 非空）的工单 | `该工单已关联 One 订单，不能删除；不再需要时请把状态改为「已取消」` |
| `403` | 无 `edit` 时修改、排序或删除不归本人的工单（有负责人看负责人，没有负责人或 `无人问津` 看 PM） | `该工单由 {owner} 负责，只有负责人可以操作` / `该工单还没有负责人，只有本人是 PM 时可以操作` |
| `403` | 无 `edit` 时新建工单传入 `owner`、把负责人改成认领/退回以外的值，或认领超过 7 天后退回 `无人问津` | `负责人需通过认领设置` / `负责人只能认领「无人问津」，或把本人负责的批次退回「无人问津」` / `认领已超过 7 天，不能退回「无人问津」` |
| `403` | 同时具备 `affinity_edit` 与 `flow_edit`（无 `edit`）时改 `status`，既不是把 `已完成` 打回 `待检测`，也不是把未取消的工单改为 `已取消` | `实验员只能把已完成的工单打回待检测，或把工单改为已取消` |
| `403` | 修改范围外字段，或仅具 `pm_edit` 删除非 `待下单` 工单 | `当前权限不可修改该字段` / `PM 权限只能删除待下单状态的工单` |
| `403` | 仅凭 `eng_edit` 新建、修改、排序或删除非改造类工单，或保存后工单不再是改造类 | `改造实验员只能操作改造、内部转染或改亚型的工单` |
| `404` | 指定 `id` 的记录不存在 | `合成与验证记录不存在` |

## 4. 页面操作

工作台 / Excel 双视图切换、`Shift` 拖列调序、右键「视图」重置列序、首列「序号 / 排序」优先级队列切换与拖拽排序、表头筛选菜单及 `WorkbenchColorMark` 底色标记遵循 [项目工作台共用约定](../workbench.md)。系统视图（工作台列表，不是 Excel）默认从左到右只显示序号、优先级、状态、靶点名称、靶点类型、小鼠品系、送测转码、工单批次、合成个数、合成日期、发货日期、亲和力日期、亲和力总结、流式日期、挑选方式、是否补挑，操作列仍在最后；其余数据列留在「显示字段」里默认不显示，列表视图偏好键为 `discoverySynthesisViewPrefs.v9`。检测备注右边另有一列「瞬转/肿瘤细胞系」，默认显示。格子分成两半，左边填瞬转细胞系，右边填肿瘤细胞系。两个输入都是 width 100%、min-width 0。已经存过的列偏好也把这一列插在检测备注后面，偏好键不升。流式待检测不显示这一列，也不改那一页的肿瘤细胞系。结果蓝框（待上传、查看、大小表）只缩在合成结果按钮上，不改全局操作按钮：日期格里高 17px、最小宽 43px、左右内边距 5px、字号 9px；单独一列的高 21px、最小宽 40px、左右内边距 7px、字号 9px。日期列最小宽 167，功能实验和原始数据列宽 88，蛋白亲和力列宽 120。亲和力日期格子里，日期在左、旁边是「亲和力结果」按钮（只收 xls、xlsx；没文件时是蓝色「待上传」，有上传权的人点它选文件，传上之后变成绿色「查看」，点开铺满当前列表页。查看页列出这一格里的全部 Excel，点文件名预览原表，看完还能继续上传，旧文件不覆盖。能上传的人可以删除，删光后回到「待上传」），紧跟着数据列「亲和力总结」（正常、阳性极少、全阴；筛选和导出表头也叫这一列，选项和保存的值不动），再右边是只读「亲和力阳性率」，再右边是「原始数据」（可以传好几个文件夹，每个文件夹另留；没文件夹时是蓝色「待上传」，传过之后是绿色「查看」。查看页一个文件夹一行，名字是文件夹名，旁边一个下载；点下载把这一夹里的文件打成一个 zip，zip 名用文件夹名，里面仍是原来的文件名。不列出夹里的每个文件，也不逐个预览，右侧不再留空文件夹提示。已经拆开存着的旧文件夹同样按这一夹收成一个包，不改库里的文件行；多个文件夹仍是多个包。删除这一行删掉整包。上传仍是选文件夹。下载走 `GET /api/discovery/synthesis-progress/files/raw-folder/{file_id}`，file_id 用这一夹里任意一个文件。权限和亲和力结果一样，不参与阳性率）；流式日期格子里，日期在左、旁边是「流式结果」按钮（这一格只画一个按钮：还没有 ppt、pptx、xls、xlsx 时是蓝色「待上传」，传过其中任一是绿色「查看」。点进去铺满当前列表页，版式和亲和力结果的查看页一样，左边固定两条、右边预览：一条叫「PPT」，只收 ppt、pptx；一条叫「判表 Excel」，只收 xls、xlsx。各自列出已有文件，点文件名在右边预览，看完还能继续上传，旧文件不覆盖，两种文件不混成一列。ppt、pptx 在预览里按幻灯片顺序逐页显示文字和图片。删光后回到「待上传」），再右边是只读「流式阳性率」；负责人右边是「功能实验」（没文件时是蓝色「待上传」，传上之后是绿色「查看」。查看页列出这一格里的全部文件，点文件名预览，旁边单独下载；可以传文件夹，也可以传 ppt、excel 和其他文件，多次上传都留着，看完还能继续上传文件或文件夹），紧跟着「蛋白亲和力」（格内一个蓝按钮「大小表」，格式不限；再传一份一起留着，不覆盖旧文件。原先记成 `affinity_bulk`、`affinity_small` 的文件仍在这一个口里预览和下载，新上传仍记成 `affinity_bulk`）。亲和力结果、流式结果这两个上传按钮收进对应日期格，工作台和 Excel 都不再单列，表头筛选仍是日期。显示字段里不再单独勾「亲和力结果（上传）」和「流式结果」，日期列勾上就带按钮。其余五列（亲和力阳性率、原始数据、流式阳性率、功能实验、蛋白亲和力）不计入上面的数据列，不进 Excel 导出，也不升偏好键。它们在工作台「显示字段」里默认勾上，列表上照旧显示；勾掉后记在 `discoverySynthesisViewPrefs.v9`，刷新还在。不和数据列「亲和力总结」并成一列，数据列保持原来的默认显示。这几列的位置每次打开都贴回原列旁边，显示字段里不能把它们拖走。文件仍记在 `discovery_synthesis_file`，`file_kind` 分别是 `affinity_excel`、`affinity_raw`、`flow_ppt`、`flow_excel`、`func_exp`、`affinity_bulk`、`affinity_small`（都不超过 16 字），和抽屉验证文件的 `abi` / `fast` / `table` / `clc` / `zip` / `other` 分开；同一口再传一份另留一行，不覆盖。亲和力日期没填时，按亲和力结果 Excel 里上传时间最新的那一天写入；流式日期没填时，按流式 PPT 和流式 Excel 里上传时间最新的那一天写入。格子里的日期如果正好是这些文件某一次的上传日，也改成最新的那一天；跟这些上传日都不同的手填日期不改。原始数据、功能实验、蛋白亲和力大小表不拿来填这两个日期。亲和力结果和流式 Excel 落盘前先走现有 DRM 解密，解不开不把密文存下来。从 2026-12-11 起，新上传亲和力结果 Excel 时，同一张工单还没有原始数据（`affinity_raw`），报告仍然保存，当次上传响应多返回 `raw_data_notice`（「亲和力报告已保存，这张单还没有原始数据，请补传。」），页面只给这次上传的人弹出这句；同单已有原始数据则不返回。不拒绝保存，不删报告。2026-12-11 之前已经传过报告、没有原始数据的旧单，打开或再保存别的字段不补这条提醒，也不回填。功能实验、蛋白亲和力点文件名在页面里预览，不直接下载，旁边另有下载；亲和力结果的「查看」另有下载，不点下载不会下文件。预览不了的格式沿用「该格式暂不支持直接预览，可以下载查看」。全部编辑（`edit`）可上传和删除这四组；流式实验员（`flow_edit`）还可上传和删除流式结果里的 PPT 和判表 Excel；亲和力实验员（`affinity_edit`）可以上传和删除亲和力结果，以及原始数据文件夹；功能实验和蛋白亲和力只有全部编辑能上传和删除；只有页面权限的人可以预览和下载。两个阳性率只读最新一份对应 Excel，不写回工单。流式在这份文件的全部工作表里找列：先找表头去掉首尾空白后正好是「人」的列，没有再用「人结合」，只数 √ 和 ×，别的字和空格子不算，分子是 √ 的个数，分母是 √ 与 × 的个数。某一张表对上了表头但分母是 0 时继续看后面的表。表头只在每张表的前 30 行里找。找不到表头、分母是 0 或文件打不开时流式阳性率留空。亲和力不写死列号：每张工作表各自找表头去掉首尾空白后正好是「Sample ID」的列（只在前 30 行里找），表头行不算。这一列去掉空白后以 h 或 H 开头的数据行是分母；这些行里同一行除 Sample ID 以外还有格子去掉空白后等于 positive 或 weak（忽略大小写）的算一行阳性，一行只算一次。各张表的分子、分母分别相加。不再按「人的亲和力」整列。显示为个数/分母（百分数，一位小数），例如 `3/10（30.0%）`。找不到 Sample ID、分母是 0 或文件打不开时亲和力阳性率留空。这两列和列表接口的这两个字段只给有 `discovery.synthesis_progress.view_positive_rate` 的人；该码只登记不进角色包，超管不因超管身份放行。亲和力结果和流式 Excel 上传时先 DRM 解密再存，解不开就不把密文存成成功文件；已经在盘上的密文，预览和下载时再解一次。流式 PPT 能解就解，解不了仍提示该格式暂不能直接预览。页面上的 Excel 预览按原工作簿显示：全部 sheet 用表名切换，原来的行列和空格子留着；xlsx 里的浮动图片和单元格图片画在原来的位置，不抽成没有图的结果表。只有亲和力结果 Excel（`affinity_excel`）里名字正好是「亲和力」的那张表例外：不沿用原表把行拉到一百多像素。行高按 16px 字号收到 40px，字和短横线在格子里水平垂直居中。落在同一格、且该格没有文字的浮动图改画进这一格，按格子宽高比缩放、居中、整图可见，不漂到旁边的列。格子里已有的文字（含 positive）留在原格，不换成图，也不盖住。同一文件的其他工作表、流式结果和其他模块的预览不改。阳性率仍只读这份 Excel，不看预览。Excel 默认列从左到右为序号、优先级、状态、靶点编号、项目编号、靶点名称、靶点类型、小鼠品系、订单号、送测转码、工单批次、合成个数、合成日期、发货个数、发货日期、亲和力日期、亲和力总结、流式日期、检测备注、瞬转细胞系、肿瘤细胞系、流式说明、未出原因、挑选方式、是否补挑、亲和力人员、负责人、合成公司、下单人、订单性质、供应方式、PM、课题类型、改造类型、改造方式、改造序列或母本、改造要求、改造结果，列序键为 `discoverySynthesisSheetColumnOrder.v13`。

### 顶部 5 个阶段视图（`STATUS_VIEWS` / `view_group`）

| 阶段编号 | 视图名称 | `view_group` 参数 | 统计键 `stats` | 筛选口径 |
|---|---|---|---|---|
| `00` | 全部批次 | `""`（不传） | `all` | 全部可见记录（含已完成；已取消要在状态筛选里选上，而且只有全部编辑或同时具备亲和力与流式权限的人能选、能看） |
| `01` | 合成中 | `synthesizing` | `synthesizing` | `status == '合成中'` |
| `02` | 待测 / 检测中 | `assay` | `assay` | `status IN ('待检测', '检测中')` |
| `03` | 已完成 | `completed` | `completed` | `status == '已完成'` |
| `04` | 序列改造 | `engineering` | `engineering` | `order_kind == '改造'` |

- 点击阶段视图卡片时，自动清空顶部 `status` 筛选和状态列的表头筛选条件。
- 已在「待测 / 检测中」视图时再点该卡片，弹出子状态分布：首行是整单「待检测」「检测中」两个等宽按钮，其下是亲和力（行：亲·待检、亲·测中、亲·不做、亲·完成）× 流式（列：流·待检、流·不做、流·完成）的交叉表，左上角斜线表头标明行列；格子是组合计数（如「亲和力已完成且流式待检测」），末列、末行是单项合计，点行名或合计都按单项筛，右下角总合计清空状态条件看全部；只统计主状态为待检测、检测中的批次。`亲·不做` 即 `亲和力不适用`，目前只有多次穿膜。计数取自 `/column_values` 的 `status_breakdown`（只供取值的虚拟列，在状态列取值外再按组合计数，跟随其他筛选，不含状态本身的顶部和表头条件）；点开即列出全部选项，数字取回后填入。左键只看该项（再点取消），右键追加或取消，写入顶部 `status` 筛选并清除状态列表头筛选；组合项各自要求两项都满足，多个组合之间取或。
- 后端 `POST /list` 另支持 `view_group = 'wait_order'`（`status == '待下单'`）与 `'cancelled'`（`status == '已取消'`），并在 `stats` 中返回对应计数。所有 `stats` 计数跟随当前关键字、顶部筛选和表头筛选，忽略 `view_group` 与 `quick_filter`。

### 右上角胶囊快捷筛选（`quick_filter`）

- **左键点击**：切换 `quick_filter = 'unassigned'`，只看 `status != '已取消' AND owner == '无人问津'` 的待认领批次（胶囊文案：`{stats.unassigned} 个批次无人问津待认领`），再次左键取消。
- **右键点击**：切换 `quick_filter = 'has_drift'`，只看本地值与外部来源快照不一致的批次（口径同 `has_drift` 与「变更」角标：`DRIFT_COMPARE_FIELDS` 两侧都有值且去空白后不相等；订单号本地 `CN`、来源 `GS` 不算差异）。胶囊文案：`{stats.has_drift} 个批次有变更`，再次右键取消。
- 快捷筛选生效时，筛选栏齿轮左侧显示「只看无人问津 ×」或「只看有变更 ×」提示，点击取消。

### 搜索、筛选与表头菜单

- **常驻筛选栏（7 项）**：`订单号`、`靶点`（远程搜索本表已录入靶点）、`靶点类型`（含顶部专属项 `非分泌型`，匹配 `target_type` 非空且不含 `"分泌"`）、`小鼠品系`、`负责人`（左键单选、右键追加）、`亲和力总结`、`合成日期区间`。
- **高级筛选区（齿轮展开，8 列 × 3 行）**：按列对齐，第 1 列为编号、第 2 列为人员（均左键单选、右键追加），第 6-8 列依次为发货、亲和力、流式（上行日期区间、下行文本说明）。不具 `edit` 时 `合成公司` 位置留空，其余位置不变。
  - 第 1 行：`项目编号`（同时匹配 `project_code` 与 `experiment_id`）、`PM`、`课题类型`、`优先级`、`状态`（按「主状态 / 亲和力 / 流式」分组共 12 项；主状态之间取或，选中子状态时只看 `status IN ('待检测', '检测中')` 的行，同时选亲和力和流式子状态时两者都要满足；另接受子状态分布弹窗写入的「亲和力X且流式Y」组合项，组合之间及与其他项之间取或）、`发货日期区间`、`亲和力日期区间`、`流式日期区间`。
  - 第 2 行：`工单批次`、`下单人`、`挑选方式`、`是否补挑`、`合成公司`、`检测备注`、`未出原因`、`流式说明`。
  - 第 3 行：`送测转码`、`亲和力人员`（按多人中任一人匹配）、`订单性质`、`供应方式`、`改造类型`、`改造方式`；右侧提供「重置全部筛选」按钮（右键点击「查询」按钮同样触发重置，保留阶段视图与队列排序模式）、「显示字段」（工作台视图）、「列表导出」。
- **匹配规则**：单号类（`order_no`、`synthesis_code`、`batch_label`、`project_code`）填单个词按包含匹配，用逗号、空格、分号或换行分隔多个词按精确值 `IN` 匹配；顿号多值字段（`mouse_strain`、`selection_method`、`eng_type`、`eng_method`）按拆分后包含某项匹配；文本说明（`remark`、`report_reason`、`flow_note`）按包含匹配。
- **表头筛选（`HEADER_MENU_COLUMNS`）**：除 `sort_order`、`actions` 外的 35 个业务列均开放表头菜单（单号类 `synthesis_code`/`order_no`/`batch_label`/`project_code` 为 `recent` 最近 200 项，长文本 `remark`/`report_reason`/`flow_note`/`eng_parent_seq`/`eng_requirement`/`eng_result` 为 `search` 输入后查询，其余为 `all`）。`status` 表头菜单在主状态后列出待检测/检测中行的亲和力、流式子状态及计数，选值与排除口径同顶部 `状态` 筛选，不列组合项，顶部条件含组合项时显示 `topOnly` 提示；`target_type` 表头菜单对 `非分泌型` 显示 `topOnly` 提示；`target_codes` 逐个编号列出，按含有任一编号匹配，未录编号（空数组）算空白。
- **批量标记靶点底色**：需 `edit` 权限。在 Excel 视图下框选多行后，点击 `靶点名称` 表头菜单中的颜色圆点或点击选中行内的色点，调用 `POST /save_batch` 批量更新选中行的 `target_color`。

### 状态胶囊、靶点角标与右侧抽屉

- **状态列胶囊（`SynthesisAssayStatusEditor.vue`）**：
  - 改造类型含 `VHH序列改造` 的工单，列表状态格、抽屉状态框和 Excel 状态格都不显示实验胶囊，下拉只有「待检测」「流式」「亲和力不适用」；当前主状态对不上这三项时，格子仍显示原来的状态文字。
  - 主状态为 `待检测` 或 `检测中` 时，工作台状态列与抽屉状态框显示实验状态胶囊；其余主状态显示主状态下拉标签。同时具备 `affinity_edit` 与 `flow_edit` 的人：`已完成` 工单的主状态标签只提供 `待检测`（打回）和 `已取消`，其余未取消工单只提供 `已取消`；`待检测` / `检测中` 工单显示实验状态胶囊，可经表格模式的状态格或已关联 One 工单的「取消」按钮改为已取消。
  - **非分泌型**：显示左右双拼胶囊 `亲·待测 / 亲·测中 / 亲·完成`（左弹下拉 `待测 / 测中 / 完成`）与 `流·待测 / 流·完成 / 流·不做`（右弹下拉 `待测 / 完成 / 不做`，`不做` 即 `流式不适用`）。
  - **分泌型**（`target_type == '分泌型'`）：显示单胶囊 `亲和力·待测 / 亲和力·测中 / 亲和力·完成`（右弹下拉 `亲和力·待测 / 亲和力·测中 / 亲和力·完成`）。
  - **多次穿膜**（`target_type == '多次穿膜'`）：只做流式，显示单胶囊 `流式·待测 / 流式·完成 / 流式·不做`。流式标为完成或不做后，整单自动归为 `已完成`。
  - 当 `report_reason` 非空时，亲和力胶囊只有全部编辑或同时具备亲和力、流式权限者可点，下拉只有 `待测 / 完成`（标为完成即结束、不出报告）；其他权限点击提示先清除未出原因。
- **靶点类型与右上角微角标**：工作台视图下 `target_type` 含 `"分泌"` 呈玫红色，其余非空值呈青碧色，支持行内点击切换；靶点单元格右上角按条件显示微角标：`改造`（`order_kind == '改造'`）、`转染`（`内部转染`）或 `亚型`（`改亚型`）、`变更`（`has_drift == true`，悬停显示差异详情）。
- **负责人色块**：工作台和 Excel 的负责人列，非空名字画成跟靶点类型一样的圆角色块（`OwnerChip.vue`），深色底白字，边框跟底色一致，明暗主题同一套。同一个人按名字取固定颜色，换行、刷新不变。`无人问津` 固定暖橙色底（`#dd6b20`），这个橙色不分配给其他人。空负责人不上色。认领和负责人是谁都不改。
- **整行字体**：工作台和 Excel 列表里，`affinity_result` 为 `全阴` 的行整行字为红色；`status` 为 `已取消` 的行整行字为蓝色；两者同时成立用蓝色。改这两个值后当前列表立刻变色，不重新打开页面。靶点底色标记保留。查看抽屉和其他模块不上色。上传列「亲和力结果」不参与判断。
- **编辑抽屉（520px 无遮罩）**：
  - 分区顺序：`1. 状态 / 归属` → `2. 改造信息`（仅 `order_kind == '改造'` 时展开） → `3. 项目信息` → `4. 合成订单` → `5. 到货与验证`。到货与验证里亲和力日期右边不再上传验证文件。已经传过的仍留在这里：显示名字，可以下载和删除；能改亲和力日期的人（`edit` 或 `affinity_edit`）才能删除，只读可以下载；没有文件时这一块不显示。压缩包外面只显示名字和下载，点名字再下里面的文件，记在 `discovery_synthesis_file`。列表上的功能实验、蛋白亲和力（大小表）是另一处入口，点文件名在页面里预览，不直接下载。亲和力结果、流式结果、原始数据不走这个弹窗：没文件时是蓝色「待上传」，传上之后是绿色「查看」，点开铺满当前列表页。文件种类与这里的验证文件分开，列表上的上传按钮保留。
  - 顶部工具栏含 `详情`、`认领`、`下单`（仅 `order_kind == '改造'` 且有 `molecular.group_a.place_from_synthesis`）、`删除`、`加单`、`全部采用`（`has_drift && canFullEdit` 时显示）及 `上一条 / 下一条`。
  - **删除 / 取消**：行操作与抽屉的删除按钮按工单自动切换：未关联 One 的显示「删除」，确认后删除；已关联 One 合成订单（`source_one_id` 非空）的显示「取消」，`edit`、`eng_edit`（限改造类工单）以及同时具备 `affinity_edit` 与 `flow_edit` 的人可用，确认后把 `status` 改为 `已取消`（已取消的不可再点）。确认弹窗用靶点与订单号 / 转码 / 批次描述工单，都没有时写「这条工单」。
  - **新建与「加单」**：右上角「新建工单」打开空白抽屉草稿（预选 `常规合成` + `合成到货`，「序列改造」视图下预选 `改造` + `合成到货`，仅有 `eng_edit` 的改造实验员在其他视图预选 `常规合成` + `内部转染`；PM 权限 `pm` 预填本人且不可改），必填项（订单性质、供应方式、小鼠品系、PM、靶点；改造单另加改造类型、改造方式、母本序列、改造要求）填齐后才真正保存，抽屉标题下提示还差哪些；中途关闭抽屉保留草稿，再点「新建工单」继续，状态、排序和检测字段要保存后才能填；草稿抽屉与普通抽屉布局一致，顶部详情/认领/删除/加单/上一条/下一条按钮置灰（提示「工单保存后才能操作」）。抽屉「加单」复制当前工单的项目、靶点、小鼠品系与改造需求等基础字段（`selection_method`、`is_rechoose`、`synthesis_code`、`batch_label` 也在复制之列；只复制当前权限新建时可填的字段，不复制 `owner`），必填齐全时直接保存，否则以草稿打开补填；保存后先刷新列表显示新行，再在后台触发 `check_remote` 尝试自动绑定 One 库同转码/批次的下一笔未关联订单（绑定成功另行提示）。Excel 视图下新建保存后关闭抽屉并选中新行；新行被当前筛选或表头排序挡住时自动清空筛选与表头排序后再定位。
  - **不可修改时的提示**：状态标签、实验状态胶囊、靶点类型、优先级、排序号及抽屉中不可编辑的字段仍可点击，点击后提示不能修改的原因（无权限、不归本人、需全部编辑权限、已完成不能回退等），Excel 视图双击或键入锁定单元格同样提示。
  - 不具 `edit` 时，高级筛选区和表头菜单不显示「合成公司」筛选，该列显示 `***`。
- **Excel 粘贴与导出**：Excel 粘贴支持标准列名与别名映射（`SHEET_HEADER_ALIASES`）及靶点名称/编号双向解析校验，通过 `POST /save_batch` 单事务保存；「列表导出」调用 `POST /export_list` 导出 39 列 Excel。

## 5. 跨模块联动 / 外部集成

工单在本系统创建，或由定时同步把 One 库新出现的订单自动建成新行（见第 6 项）。外部数据源为 One 库 `one_task_ngs_data_analyze`（关联 `one_task_ngs_task`）、`one_task_beacon_data_analyze`（关联 `one_task_beacon_task`）及 `orderhis`（当 `orderno` 为空但有 `refstr` 文件名时反查订单号与合成公司）；下单人按 `refstr` 文件名取订单文件上传人 `beacon_upload_file.uploaded_by`（ngs、beacon 的选中文件都记在这张表，One 已停用原 ngs 上传表 `fileinfoSelected`）。

1. **两段式加载与即时核对（`POST /check_remote`）**：
   - 首屏先由 `POST /list` 查本地主库立即渲染；随后前端异步调用 `POST /check_remote`（连接/读取超时各 1 秒，最多 500 行），或在单行修改 `order_no`、`synthesis_code`、`batch_label` 及打开抽屉时点查。One 库不可用时返回 `remote_available: false`，页面提示「外部订单库暂时连不上，当前数据未核对外部订单」。
2. **未绑定行的三轮自动匹配绑定**：
   - 对 `source_one_id` 为空且填有 `order_no`、`synthesis_code` 或 `batch_label` 的行，排除已被其他本地工单占用的 One 记录，且要求双方非空订单号兼容（相同，或 `CN`/`GS` 前缀互为别名且合成个数一致），依次按三轮匹配（同轮多候选优先选 `synthetic_count` 相同者，否则取 `id` 最大者）：
     1. `order_no` 精确匹配 `a.orderno`；
     2. `batch_label`（取 `|` 前主干及剥离 `_数字`/`_C数字` 后基础名）匹配 `t.projectid`、`t.projectcode` 或 `t.batchname`；
     3. `synthesis_code` 匹配 `t.synthesiscode` 或 `t.projectcode`（仅 `supply_mode = '合成到货'`；改亚型、内部转染与原合成共用转码，只按前两轮关联）。
3. **快照字段、自动回填与差异采用**：
   - `SNAPSHOT_STORED_FIELDS`（存入 `source_snapshot` 的 **8 个字段**）：`DRIFT_COMPARE_FIELDS` 加 `synthesis_code`、`batch_label`。
   - `DRIFT_COMPARE_FIELDS`（参与差异比对的 **6 个字段**）：`order_no`、`synthetic_corp`、`synthetic_count`、`synthetic_date`、`selection_method`、`is_rechoose`。
   - `synthetic_count` 取 `a.syntheticcount`，`synthetic_date` 取 `a.syntheticdate`，原样取，不做修正。
   - 发货日期 `arrival_date` 和发货个数 `arrival_count` 不从 One 取（One 的 `deliverydate`、`plasmidcounts`、`supernatantcounts` 记的是质粒），只由 [上清板布局接收](./supernatant-receive-api.md) 写入：某订单号收到孔位时，把订单号匹配（不区分大小写）、`合成到货`、未完成未取消的工单发货日期写成该订单第一批孔位的接收日期，发货个数写成该订单当前在板蛋白数（按样品名去重，不含未合成），发货日期变了就重新推导状态并在进入终态时重编队列。已完成、已取消的工单不改。两列仍可手动编辑；转染交接的工单照 §7 写入。
   - `selection_method` 取 One `a.selectmethod`（逗号、顿号或加号分隔，去掉 `补挑` 后按预设顺序以顿号拼接）；`is_rechoose` 在 `a.isrechooseorder = 'true'` 或 `selectmethod` 含 `补挑` 时为 `是`，`'false'` 时为 `否`，其他为空。
   - 本地为空的快照字段（或重新绑定时仍等于上一版快照自动填入值的字段）自动用 One 库值回填，触及 `order_no` 时自动推导状态并在进入终态时重编队列。
   - `order_sender` 不进快照、不比对差异，每次核对都直接改成 One 当前值（One 没有上传记录时清空）。
   - 本地已有非空值且与快照不一致时（本地 `CN` 与远端 `GS` 前缀订单号除外），不覆盖本地值，返回 `drift_fields` 与 `has_drift = true`；抽屉字段下显示「来源最新」横幅，由具备 `edit` 权限的用户点击「采用」或「全部采用」调用 `POST /adopt_source` 覆盖；采用了 `order_no` 时同样在队列锁内重新推导状态，进入终态即出队重编。
4. **本地重号提示与远端候选补全**：
   - `duplicates`（请求行数 ≤ 50 时返回）：检测当前行与本地其他工单在 `order_no`、`batch_label`、`synthesis_code` 上的重号（已绑定 One 的行前端仅提示 `order_no` 重号，未绑定行提示三项重号），抽屉横幅支持右键复制冲突编号。
   - `candidates`（单行点查 `len(rows) == 1` 时返回，最多 20 条）：返回同 `synthesis_code` 或同 `batch_label` 下尚未被占用的其他 One 库订单快照，供抽屉 `order_no`、`batch_label`、`synthesis_code` 输入框自动补全选择。
5. **修改订单号自动解绑（`_apply_fields`）**：
   - 已绑定 `source_one_id` 的工单在保存时修改了 `order_no`（含清空），后端自动将 `source_one_type` 与 `source_one_id` 置为 `NULL` 解除绑定并清空 `order_sender`；若解绑后 `order_no`、`synthesis_code`、`batch_label` 均为空，同时清空 `source_snapshot`。保存后前端立即调用 `check_remote` 按新值重新匹配。
   - `synthesis_code`、`batch_label` 允许与 One 不一致，修改后保持绑定；换绑其他 One 订单需改 `order_no`（抽屉输入框有 One 候选补全）。
6. **One 新订单自动建单（`collect_new_remote_orders`，随定时任务与 `/sync_now` 执行）**：
   - 范围：ngs 与 beacon 中 `a.created >= ONE_AUTO_CREATE_SINCE`（当前值为 `2026-11-01`）、未删除且未被本地工单关联的记录；早于该边界的订单不自动建单。
   - 跳过改造类批次：订单文件名（`refstr`）`_数字clones` 前的前缀（取不到时用 `t.projectcode`）按 `_` 拆分后第 5 段为 `M数字`（如 `23R037_RM_C_W_M1_20261102`）时不建，这类改造/改亚型/转染工单由人工先建空单，再经三轮匹配绑定。
   - 去重：有订单号的按订单号建一条，本地已有同订单号（不区分大小写）时不建；没有订单号的按文件只建一条 `待下单` 行，同文件已有订单号或已有记录在本地时不建。同文件先建了无订单号的 `待下单` 行、后来同文件另一条记录才下单时，改绑那一行（按上一版快照替换自动填入值）而不是再建。
   - 字段：快照 8 个字段与下单人取 One；`priority`、`pm`、`project_code`、`experiment_id`、`study_type`、`mouse_strain` 沿用同 `batch_label` 或同 `synthesis_code` 的最新本地行，`owner` 不沿用，留空待审核标记；靶点编号取 `t.target` 中的 `[20R147]`，没有时取文件前缀或转码开头的 `数字数字R数字数字数字`，单个编号时名称取靶点库，否则用 One 的名称，都取不到时沿用同批次行的靶点；仍无小鼠品系时按转码品系标记（如 `RMCW`）取本地同标记行中最多的品系。`created_by` 为 `One同步`，状态按订单号自动推导，并按优先级排到同优先级队尾。
   - 删除：已关联 One 的工单不能删除，只能改为 `已取消`；要彻底去掉需在 One 删除对应记录，否则下次同步会重新建出。
7. **转染与表达交接（`POST /api/molecular-cell/transfection/handoff_synthesis`）**：只收质粒转染。点交接就把转染单状态改成 `已完成`，不再要求点之前已经是 `已完成`；完成日期空着按手选 `已完成` 补今天。检测备注（转染单 `detection_remark`，不是 `remark`）去掉首尾空白后整段等于「只检测流式」或「只检测亲和力」时，把 `assay_only` 写成 `流式` 或 `亲和力`；多了字、两句都在、或只出现其中一个词，写成空。来自 A组且那张 A组有来源改造单时，不新建合成单，只把原来的序列改造单 `status` 改成 `待检测`（已取消的不改回去），并写上 `assay_only`，同时补上要做的检测子状态，避免之后保存被推导退回合成中。不改订单号。版布局仍写到转染工单号上。已经交接过的拒绝。没有这条来源时，新建一条 `常规合成` + `内部转染` 的工单，合成 / 发货个数取蛋白数，合成日期取转染日期，发货日期取完成日期，因此直接推导为 `待检测`，同样写 `assay_only`；按新建规则校验必填项、默认合成公司 `内部` 并排入队列，订单号写转染工单号（`TRF-YYMMDD-XXXXXX`，内部转染没有合成公司订单号）。同时把版布局写到该工单号的上清孔（完全一致沿用原孔，否则竖排并默认空出 G12、H12），合成与验证按订单号下载的就是这份；不走上清接收，不改发货日期和发货个数。PCR 转染不走这个接口，改交到检测与合成。转染模块按订单号反查是否已交接；序列改造原单这条路径不改订单号，改按该转染工单号上已经写过的孔反查原单号。所以交接后前后端都锁定不能再改转染类型、状态、日期和蛋白清单。新建出来的合成单可以删除，删除时挂在这个 `TRF-` 订单号上的孔一起删掉，之后转染工单可重新交接。这类订单号与 One 订单号不会相同，不影响 One 匹配。规则见 [转染与表达](../molecular-cell/transfection.md) §4。
8. **检测与合成的交接（`POST /api/molecular-cell/detection-synthesis/handoff_plasmid`）**：不走上面的转染交接。新建一条 `常规合成`，订单号写检测单号 `DET-`，从对应 PCR 转染单抄项目、课题类型、PM、靶点、小鼠品系、优先级和供应方式（空则 `内部转染`）。送测转码、合成个数、工单批次用弹窗里提交的，必填，不再按转染单或板号行数兜底。合成日期、发货日期留空。有订单号时按现有推导是 `合成中`。不要求转染单已完成，也不要求已导入蛋白。不改转染单状态和 `updated_at`。`DET-` 不是 `TRF-`，合成与验证里可以改。规则见 [检测与合成](../molecular-cell/detection-synthesis.md)。

## 6. 接口

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| `POST` | `/api/discovery/synthesis-progress/list` | `discovery.page.synthesis_progress` | 分页查询列表与顶部视图/胶囊统计（支持 `view_group`、`quick_filter`、`field_filters`、`sort_field`、`sort_dir`） |
| `POST` | `/api/discovery/synthesis-progress/column_values` | `discovery.page.synthesis_progress` | 表头筛选取值列表（支持 `field`、`value_keyword`、`value_limit`、`value_order`） |
| `GET` | `/api/discovery/synthesis-progress/options` | `discovery.page.synthesis_progress` | 获取下拉与校验选项：`statuses`、`affinity_statuses`、`flow_statuses`、`priorities`、`order_kinds`、`supply_modes`、`affinity_results`、`target_types`、`mouse_strains`、`selection_methods`（挑选方式）、`synthetic_corps`、`eng_types`、`eng_methods`、`owners`、`pms`、`order_senders`、`affinity_owners`（人名四项取各自字段出现过的人，多人字段拆成单个人名，按使用次数排序，`owners` 首项固定 `无人问津`） |
| `GET` | `/api/discovery/synthesis-progress/recorded_targets` | `discovery.page.synthesis_progress` | 顶部靶点筛选远程搜索本表已录入靶点（`keyword`、`limit` 默认 50、最大 200） |
| `POST` | `/api/discovery/synthesis-progress/check_remote` | `discovery.page.synthesis_progress` | 按本地行 `ids` 核对 One 库快照，返回 `updated_items`、`linked`、`updated`、`duplicates`、`candidates`、`remote_available` |
| `POST` | `/api/discovery/synthesis-progress/save` | `edit` / `pm_edit` / `eng_edit` / `affinity_edit` / `flow_edit` | 单条新增（无 `id`，需 `edit`、`pm_edit` 或 `eng_edit`，校验必填项）或按字段范围修改（有 `id`）；会使工单整单完成时需带 `confirm_complete: true`，否则返回 `needs_confirm` |
| `POST` | `/api/discovery/synthesis-progress/save_batch` | `edit` / `pm_edit` / `eng_edit` / `affinity_edit` / `flow_edit` | Excel 视图粘贴或批量颜色标记单事务保存（`items`）；整单完成确认同 `/save`（`confirm_complete` 与 `items` 同级） |
| `POST` | `/api/discovery/synthesis-progress/claim` | `edit` / `pm_edit` | `edit`：负责人在空与 `无人问津` 间切换；`pm_edit`：认领 `无人问津` 批次，或在认领 7 天内将本人批次退回 `无人问津`；负责人与 `pm` 都为空时把 `pm` 设为本人 |
| `POST` | `/api/discovery/synthesis-progress/reorder` | `edit` / `pm_edit` / `eng_edit` | 优先级队列拖拽排序（`moved_id`、`target_id`；`pm_edit` 仅可移动本人工单，`eng_edit` 仅可移动改造类工单） |
| `POST` | `/api/discovery/synthesis-progress/delete` | `edit` / `pm_edit` / `eng_edit` | 删除工单并重编队列（已关联 One 的工单不可删除；`pm_edit` 仅可删除本人的 `待下单` 工单，`eng_edit` 可删除改造类工单） |
| `POST` | `/api/discovery/synthesis-progress/adopt_source` | `discovery.synthesis_progress.edit` | 采用外部来源快照覆盖本地差异字段（`id`、可选 `fields`） |
| `POST` | `/api/discovery/synthesis-progress/sync_now` | `discovery.synthesis_progress.edit` | 手动立即执行一次定时同步（批量匹配与进度回填，再自动建单），返回 `linked`、`created`、`updated`、`unchanged`、`total` |
| `POST` | `/api/discovery/synthesis-progress/export_list` | `discovery.page.synthesis_progress` | 按当前筛选与排序导出 Excel（`.xlsx`） |
| `GET` | `/api/discovery/synthesis-progress/transfection_pairs?id=` | `discovery.page.synthesis_progress` | 订单号为 `TRF-` 转染工单号时，返回该单蛋白的重链、轻链配对；否则 `items` 为空 |
| `GET` | `/api/discovery/synthesis-progress/plate_layout?id=` | `discovery.page.synthesis_progress` | 按订单号下载合成公司上清板布局 Excel；还没收到返回 404「还没收到合成公司的上清板布局」，全部未合成返回 404「合成公司回复这单的样品都没合成出来，没有上板」 |
| `GET` | `/api/discovery/synthesis-progress/plate_layout/preview?id=` | `discovery.page.synthesis_progress` | 版布局预览：`plates`（每块板的 `plate_no` 与孔位明细 `wells`，按 A1→H1→A2…H12 补全 96 孔，无抗体名称的孔 `sample_name` 为一个反斜杠）、`missing`（未合成样品名）、`supernatant_checked_at`；没收到或全部未合成时 `plates` 为空，`message` 说明原因，不报错 |
| `POST` | `/api/discovery/synthesis-progress/plate_layout/query?id=` | `discovery.page.synthesis_progress` | 订单号不是 `TRF-` 转染工单号时，按订单号向合成公司查询上清板布局（改造、内部转染只要是外部送合的订单号也查），查到按 [上清板布局接收](./supernatant-receive-api.md) 入库；返回 `status`（`found` / `missing` 未发货 / `failed` / `unsupported` 没有查询接口或是转染交接单）、`message`、`wells`、`not_synthesized` 与刷新后的 `row` |

行操作在「删除 / 取消」前提供「配对」（仅转染交接单）。配对弹窗列出蛋白、重链、轻链，并可跳到转染表。`order_kind == '改造'` 的行（顶部「序列改造」卡）在认领和删除之间还有「下单」：有 `molecular.group_a.place_from_synthesis` 才显示。确认「把这张改造单交成一张 A组单？这张单会改成待构建，之后跟着 A 组和转染的状态走。」后调用 `POST /api/molecular-cell/group-a/handoff_synthesis`。来源单只改 `status`：下到 A组为 `待构建`，A组点开始为 `构建中`（已是 `构建完成`、`待转染`、`转染中`、`待检测` 的不退回），A组点结束为 `构建完成`（已是 `待转染`、`转染中`、`待检测` 及以后的不退回），交到转染后跟 `待转染`、`转染中`，转染点交接改为 `待检测` 且不再新开合成单。直接结题不改这张单。其它列不回写。规则见 [A组构建](../molecular-cell/group-a.md)。

抽屉里的「版布局」按钮在有合成公司订单号（不是 `TRF-` 转染工单号）、或已收到孔位时显示。质粒转染交接写入的孔也算已收到，下载内容和转染页导出的一致；这种 `TRF-` 单不能向合成公司刷新。改造单、内部转染单只要订单号是外部送合的，和合成到货一样能预览、刷新和下载。点击打开预览弹窗：
- 顶部一行写订单号、靶点、已收孔数、未合成个数和上次向合成公司查询的时间。
- 「布局」页每块板一个 8×12 网格，格子只写已有蛋白名称，悬停显示孔号、浓度、体积和接收时间，未合成的样品列在网格下方；「孔位明细」页按 A1→H1→A2…H12 列出全部 96 孔，没有抗体名称或没有上清记录的孔蛋白名称写一个反斜杠（\\），浓度、规格、体积、质粒量留空。
- 底部「刷新」（订单号不是 `TRF-`）当场向合成公司查询（最长约 90 秒），有更新就入库并刷新弹窗与抽屉；「下载 Excel」在有孔位时可用。发货日期和发货个数仍只写到 `合成到货` 工单，内部转染、改亚型不因这次查询改阶段。
- 打开时一个孔位都没收到，会自动向合成公司查一次。没查到按结果分别提示「应是还没发货」「这家合成公司还没有查询接口」「查询接口超时 / 连不上」等，不统一报下载失败。

下载的 Excel 参照合成公司孔板上清 COA：第一页「订单号布局表」首行为订单号与靶点，每块板一个「板号」行加 8×12 网格（表头黄色底），未合成的样品列在最后；第二页「孔位明细」按板、按 A1→H1→A2…H12 列出全部 96 孔。已有蛋白名称的孔保留浓度、规格、体积、质粒量；没有抗体名称或没有上清记录的孔，蛋白名称写一个反斜杠（\\），这几列留空。未合成的样品仍排在各板孔位之后，孔号列显示「未合成」，不填进空白孔。质控信息和图片不生成；不写合成公司名。

## 7. 定时任务

- **任务代码**：`job.discovery_synthesis_order_sync`（名称：「合成与验证外部订单同步」，实现：`jobs/synthesis_order_sync.py`）。
- **默认周期**：每隔 1 小时执行一次（`schedule: "interval", every: 1, unit: "hour"`，起始时间 `00:20`）。在系统管理页面修改任务开关或调度配置后，通过 `jobs/registry.py` 的 `apply_job_schedule` 立即生效，无需重启服务。
- **执行逻辑**：调用 `service.sync_from_one`，筛选本地主状态处于非终态（`待下单`、`合成中`、`待检测`、`检测中`）且已绑定 `source_one_id` 或 `supply_mode == '合成到货'` 的工单，以 3 秒连接超时、15 秒读取超时批量核对 One 库并回填合成与到货字段；随后按第 5 节第 6 项把 One 新订单建成新行。当环境未配置或无法连接 `ONE_DB_URL` 时自动跳过，运行日志记录为 `skipped`（「未配置 ONE_DB_URL，已跳过」）。

上清补查：
- **任务代码**：`job.discovery_supernatant_pull`（名称：「合成公司上清补查」，实现：`jobs/supernatant_pull.py`、`modules/supernatant_receive/query.py`）。
- **默认周期**：每隔 2 小时（起始 `00:50`）。
- **执行逻辑**：挑出未完成未取消、有合成公司订单号（`TRF-` 转染工单号除外，改造和内部转染的外部送合订单号同样补查）、合成公司配了查询接口（`SUPERNATANT_QUERY_URLS`）、合成日期为空或已过 7 天、且一个上清孔位都没收到的工单，按上次补查时间（没查过的优先）、合成日期排序，每次最多查 40 个订单号。查到的布局按推送同样入库，但已有发货日期的工单不改日期（补查拿不到实际发货日），发货日期和发货个数仍只写到 `合成到货`；没有布局的说明合成公司还没发货。每单查完都写 `supernatant_checked_at`。运行摘要为「补查 N 单：查到 x，未发货 y，失败 z」。未配查询地址或 `SUPERNATANT_RECEIVE_TOKEN` 时记为 skipped。
- 「未发货」与「未合成」的区分：查询没有布局为未发货；有布局但孔号为「未合成」的样品是合成失败，单独计数，不计入发货个数。
