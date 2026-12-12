# 免疫工作台

> 管理免疫项目开展前的筹备信息与方案，并在开展后关联正式免疫实验。相关：[项目工作台共用约定](../workbench.md)、[发现工作台](../discovery/workbench.md)

## 1. 入口与权限

前端路由为 `/serum/workbench`，方案路由为 `/serum/workbench/scheme?id=<工作台主键>`。菜单功能开关为 `menu.serum.workbench`。

| 权限码 | 范围 |
|---|---|
| `serum.page.workbench` | 查看页面、列表、详情、选项、靶点、表头取值和导出 |
| `serum.workbench.edit` | 编辑全部字段；新建、复制、删除、开展、下架和队列拖动 |
| `serum.workbench.draft_edit` | 新建和复制；维护、删除草稿；不能修改状态、审核人、审核结果和可否开展 |
| `serum.workbench.support_edit` | 编辑已有记录的“小鼠后勤”和“抗原”字段；填写抗原活性验证 |
| `serum.project.edit` / `serum.project.edit_all` | 开展时额外校验的正式项目编辑权限 |

抗原活性验证：`serum.page.workbench` 或 `serum.page.detail` 可查看，`serum.workbench.edit` 或 `serum.workbench.support_edit` 可填写，见 §4.1。

多项工作台编辑权限按字段范围合并。

## 2. 数据与编号

| 表 | 用途 |
|---|---|
| `serum_imm_workbench` | 工作台主记录 |
| `serum_imm_project` | 开展后的正式免疫项目 |
| `serum_imm_mouse` | 小鼠分组 |
| `serum_imm_antigen` | 免疫抗原 |
| `serum_antigen_check` | 免疫抗原活性验证：一条抗原记录（`antigen_row_id`）每个验证项目一行，存是否合格和结果图片 |
| `serum_imm_step` | 免疫步骤 |
| `serum_titer_target` | 效价标靶 |
| `serum_titer_pc` | 效价阳参 |

| 字段 | 含义 | 规则 |
|---|---|---|
| `experiment_id` | 实验号 | 工作台与正式项目内分别唯一 |
| `project_code` | 项目编号 | 保存时去除全部空白；开展必填 |
| `plan_status` | 工作台状态 | 默认 `草稿`；`已开展` 只能由开展操作写入 |
| `display_status` | 列表展示状态 | 未开展取 `plan_status`；开展后取正式项目 `project_status` |
| `can_start` | 开展条件标记 | `是` / `否`，与状态独立 |
| `priority` / `sort_order` | 优先级与队列位 | 规则见[共用约定](../workbench.md) |
| `species_cross` | 种属交叉 | `人`、`猴`、`鼠`、`狗`、`猫`、`空白`多选，英文逗号存储，接口收发数组 |
| `immuno_method` | 免疫方式 | `蛋白`、`DNA`、`LNP`、`细胞`、`混合`多选，英文逗号存储，接口收发数组 |
| `mouse_strain_category` / `mouse_strain` | 归类鼠型 / 小鼠品系 | 有小鼠分组时按分组顺序去重后用顿号展示（列表、详情、保存、排序和方案保存的返回都一样）；两组及以上时在工作台只读 |
| `mouse_remark` / `antigen_remark` / `remark` | 备注 | 保留换行，最长 255 字符 |
| `target_name` | 靶点名称 | 免疫工作台和正式免疫实验保存时整段转成大写，连字符和其他字符保留。`CD79b` 存成 `CD79B`，`Nectin-4` 存成 `NECTIN-4`。没有小写字母则原样保存。靶点编号、靶点类型、靶点大小不因为这次大小写转换而改。开展把工作台靶点名写入正式项目、下架写回工作台时同样转大写 |

生产进程启动时，若这两列仍有小写字母，整段改成大写并记一条系统审计（操作名「免疫实验靶点名改大写」）。没有小写则不再记。不改靶点编号，也不改其他模块的靶点名。工作台这次改写保留原来的 `updated_at`。

草稿号格式为 `SCP-YYYYMMDD-HHMMSS-XXXX`，`XXXX` 是 4 位大写字母或数字。首次保存时生成，冲突时重新分配。开展后的正式实验号为 `{project_code}{两位起始序号}`；后缀从 `01` 起选择空闲值，超过两位时按实际数字输出。

方案保存提交 `mouse_groups`、`antigens`、`steps`、`titer_targets`、`titer_pcs` 五个完整集合。子记录 ID 必须属于当前实验号，步骤引用的组别和抗原必须存在于同一份方案。`scheme_revision` 只覆盖方案页编辑的头字段和五类子表；版本不一致返回 `409`，页面提示后重载。

免疫步骤在注射体积右边有 `lnp_prep_volume`（LNP定容体积），正式项目编辑页和方案草稿都有这一列。手填，原文保存，可空，不换算、不补单位。采血行也有这一格，可以空着。旧步骤不填默认值。`injection_volume` 仍是注射体积。定容体积右边还有 `lipid_name`（脂质体）和 `other_component`（其它添加组分），两列都可空，旧步骤不填默认值。脂质体下拉预设 SM102、ALC，其它添加组分预设 AA氨基酸、ATP，都可以手输。非空的新名字在保存步骤时补进 `serum_imm_step_choice`，按种类加名字，不删已有选项。下拉接口 `GET /api/serum/step_choices` 有 `serum.page.edit`、`serum.page.detail`、`serum.page.workbench` 之一即可。这两列只存手填，不从抗原名括号里填。其它添加组分右边是 `rna_kind`（RNA种类）。下拉预设按顺序是 mRNA、mRNA加尾、mRNA-3340、mRNA加尾-3340、CircRNA、saRNA，可以手输新名字。空着就空着，不填默认值。非空的新名字在保存步骤或抗原时补进 `serum_imm_step_choice`，种类是 rna，不删已有选项。只写成横线的不进选项。超过 64 个字按脂质体同样截到 64 个字。不从抗原名、来源或备注里猜。库里已经写成 `mRNA-加尾` 的保持原字，不批量改成 `mRNA加尾`。生产进程启动时，若这列还不在，只加这一列；已经有就不再加。local、test、prod 是同一个库，只在 prod 跑。

抗原信息在佐剂来源右边也有这三列，字段同样是 `serum_imm_antigen.lnp_prep_volume`、`lipid_name`、`other_component`，VARCHAR(64)，可空，不回填旧抗原。正式项目编辑页和方案草稿都有。定容体积手填，原文保存，不换算、不补单位。脂质体和其它添加组分用步骤同一套下拉，预设仍是 SM102、ALC 和 AA氨基酸、ATP。手输的新名字在保存抗原或步骤时补进 `serum_imm_step_choice`，不删已有选项；只写成横线的不进选项。步骤里重新选中抗原时，把这三格从第一个非 N/A 的抗原抄到该步。只选 N/A 时，这三格写成横线，和剂量那几格一起。抗原上改了这三格，步骤里第一个非 N/A 抗原就是它的那些步跟着改。步骤上仍可手改。没有重新选抗原、抗原这三格也没改时，步骤保留原来手填的值，不批量清空。中转页、LNP 下单和每周推送仍读步骤上的值。抗原信息在其它添加组分右边还有 `rna_kind`（RNA种类），VARCHAR(64)，可空，不回填旧抗原。正式项目编辑页和方案草稿都有。下拉和步骤同一套六项预设，也可以手输，新名字同样进 `serum_imm_step_choice` 的 rna。选中抗原，或之后改抗原上的 RNA种类时，只填步骤上还空着的 `rna_kind`；步骤上已经有字就留下，不覆盖、不清空。抗原上也空着，步骤继续空着。只选 N/A，或阶段改成采血，不把步骤的 `rna_kind` 写成横线，也不动步骤上已经有的 RNA种类。生产启动时若抗原表还没有这列，只加一次，INSTANT 不写 LOCK，失败再试 INPLACE 且 LOCK=NONE，失败只记日志。

方案头有「是否测阻断实验」（`measure_blocking`），选项只有「是」和「否」。正式项目和方案草稿都有，开展时跟其它对齐字段一起抄到正式项目。没填按「否」。旧数据默认「否」，不改成「是」。效价实验列表只读显示，方案是「是」时红字「是」。只有这时，并且效价血清状态已经是已检测、已交接或已销毁，效价操作列才出现「阻断实验」。选中的小鼠按小鼠 ID 顺序写入样本位，最多 24 只，没排到的留空。超过 24 只不保存。方案改回「否」只离开阻断列表，不删结论和材料。生产启动时若这三列还不在，按同样的 INSTANT / INPLACE 方式补上。

归类鼠型和小鼠品系以小鼠分组为准：没有分组时，工作台保存写入 G1；只有一组时改这一组；两组及以上只能在方案页改。开展时正式项目取全部分组按顺序去重、顿号拼接，没有分组时用工作台的值。筛选命中分组里的值，没有分组时比工作台的值。

未开展记录保存时联动隐藏的方案头字段：改了靶点编号且未提交 `target_type`，按首个编号查靶点库推导靶点类型；改了靶点名称或小鼠品系且未提交项目名称，名称为空或仍是旧的自动名称时，重写为“{靶点}基于{品系}的抗体发现”，手改过的名称不变。

## 3. 状态与流转

| 展示分组 | 判定 |
|---|---|
| 计划中 | 未开展，且 `plan_status` 不是 `已取消` 或 `小鼠KO致死` |
| 进行中 | `plan_status=已开展`，正式项目未到终态 |
| 已完成 | 正式项目状态为 `结题` 或 `无效价处死` |
| 已取消 | 开展前状态为 `已取消` 或 `小鼠KO致死` |

全量编辑用户可把未开展记录设为 `草稿`、`筹备中`、`小鼠KO致死` 或 `已取消`。`已取消` 和 `小鼠KO致死` 不能开展。

开展要求项目编号和负责人，创建 `serum_imm_project`，初始 `project_status=规划中`，把五类方案子表切换到正式实验号，并将工作台设为 `已开展`。正式项目的对齐字段在工作台只读。

审核人 `reviewer` 也是对齐字段，工作台和免疫实验列表都只能从人员下拉中选择：未开展时在工作台维护，改审核结果会自动写入当前用户；开展时复制到正式项目，之后工作台显示正式项目的值，只能在免疫实验列表的“审核人”列修改，改审核结果不会覆盖该值。效价实验列表的“审核人”列只读取正式项目的值，不单独存储。

下架只接受正式状态 `规划中` 且没有效价工单、FACS 板或 ELISA 板的项目。操作把正式字段写回工作台，为方案分配新的草稿号，删除正式项目，并将工作台恢复为 `草稿`。

正式项目状态写入 `结题` 或 `无效价处死` 时，保存钩子把工作台行移出队列；离开终态时加入当前优先级档末尾。列表与导出不修改状态或队列。

## 4. 页面操作

关键字只搜索项目名称、项目编号、项目集编号和实验号。单个词按包含匹配，并按上述字段顺序计算相关性，再按 `id DESC`；多个词对这四类字段做精确匹配。

| 区域 | 控件 |
|---|---|
| 顶部 | 关键字、靶点、PM、课题类型、免疫方式、归类鼠型、小鼠运输、抗原到货 |
| 齿轮高级区 | 审核结果、开展条件、优先级、开展人、审核人、状态、种属交叉、小鼠品系、纯合/杂合、提供地区、代下扩繁、抗原来源、LNP 下单、冲击细胞、方案内容 |
| 表头 | 已登记业务列的取值、条件和排序；接口为 `POST /api/serum/workbench/column_values` |

“方案内容”看小鼠组、抗原、步骤、效价靶点、阳参五类子表是否至少有一条记录，不代表方案完整；方案页自动生成、尚未保存的 G1 不算。

状态卡为“全部项目、计划中、进行中、已完成、已取消”。点击切换 `view_group`，并清空顶部和表头的状态条件。卡片统计不看状态视图、状态和可开展条件（顶部和表头都不看），保留其他列表条件。绿色胶囊左键在“计划中且可开展”与未启用之间切换。

工作台和 Excel 交互、列序、显示字段、队列排序、靶点组件及 `_expected` 并发控制见[共用约定](../workbench.md)。工作台行内可编辑状态、小鼠运输、抗原到货、审核结果、可否开展和优先级。左键行打开无模态抽屉；再次点击同一行、右键任意行或点击表外关闭。

未开展行的操作为“方案、复制、删除”。开展入口位于方案页。已开展行的操作为“详情、复制、下架”；“详情”左键进入正式项目查看页，右键进入正式项目编辑页，分别校验对应页面和记录编辑权限。

复制会创建 `草稿`、`正常` 优先级和新的草稿号，并复制项目方案骨架及五类子表。小鼠号、笼位和步骤实际日期清空。删除仅适用于未开展且未关联正式项目的记录，并同时删除该草稿号下的方案子表。

“列表导出”沿用当前全部筛选。页面没有导入入口。

### 4.1 抗原活性验证

- 入口：方案页「抗原信息」表下方的“活性验证”一行（每条抗原一个判定标记），以及免疫实验详情里两张抗原表的“活性验证”列。点标记打开弹窗；新加的抗原要等方案自动保存拿到记录 ID 后才能点。
- 弹窗按 `SEC-HPLC`、`SDS-PAGE`、`ELISA`、`FACS`、`荧光` 五项分区：每项选“是否合格”（`是` / `否`，可清空），加结果图片（选文件，或弹窗打开后直接 Ctrl+V；粘到当前高亮的一项，点另一项再粘就是那一项，一次可粘多张。png/jpg/gif/webp/bmp，每项最多 12 张），点图片看原图，可缩放、在该项的几张图之间前后翻。改动立即保存。
- 抗原旁的标记：有一项判 `否` 显示“否”，已判的都合格显示“是”，都没判显示“未判定”；后面带“已判项数/5”。是否开展课题仍由人看结果后在工作台“可否开展”里定，系统不联动。
- 判定跟着抗原记录：方案保存保留原记录 ID，判定不丢；在方案里删掉抗原后判定不再显示。实验号变更（开展、改项目编号、下架）时随五类子表一起切换，删除工作台或正式项目时一并删除。复制工作台不复制判定。图片存 `uploads/serum_antigen_check/<抗原记录ID>/`。

## 5. 跨模块联动

开展后，工作台与正式免疫项目通过 `experiment_id` 关联。正式项目改项目编号时，后端生成新的实验号并同步关联记录。

发现工作台的效价下发读取正式免疫项目和效价数据；字段映射见[发现工作台 §5](../discovery/workbench.md#5-跨模块联动)。

## 6. 接口

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| POST | `/api/serum/workbench/list` | `serum.page.workbench` | 分页、筛选和状态统计 |
| POST | `/api/serum/workbench/column_values` | `serum.page.workbench` | 表头取值 |
| POST | `/api/serum/workbench/export_list` | `serum.page.workbench` | 按当前条件导出 |
| GET | `/api/serum/workbench/options` | `serum.page.workbench` | 编辑和筛选选项 |
| GET | `/api/serum/workbench/recorded_targets` | `serum.page.workbench` | 搜索本工作台已录入靶点 |
| GET | `/api/serum/workbench/detail` | `serum.page.workbench` | 主记录、方案子表和 `scheme_revision` |
| POST | `/api/serum/workbench/save` | 任一工作台编辑权限 | 新建或更新传入字段 |
| POST | `/api/serum/workbench/save_batch` | 任一工作台编辑权限 | 单事务批量保存 |
| POST | `/api/serum/workbench/save_scheme` | `serum.workbench.edit` 或 `serum.workbench.draft_edit` | 按 `scheme_revision` 保存完整草稿方案 |
| POST | `/api/serum/workbench/delete` | `serum.workbench.edit` 或 `serum.workbench.draft_edit` | 删除允许范围内的未开展记录 |
| POST | `/api/serum/workbench/start` | `serum.workbench.edit`，并具备 `serum.project.edit` 或 `serum.project.edit_all` | 开展为正式免疫项目 |
| POST | `/api/serum/workbench/unlist` | `serum.workbench.edit` | 下架正式项目 |
| POST | `/api/serum/workbench/copy` | `serum.workbench.edit` 或 `serum.workbench.draft_edit` | 复制为草稿 |
| POST | `/api/serum/workbench/reorder` | `serum.workbench.edit` | 将 `moved_id` 放到 `target_id` 的队列位 |
| GET | `/api/serum/workbench/antigen_check/summaries` | `serum.page.workbench` 或 `serum.page.detail` | 按 `experiment_id` 返回每条抗原的判定标记 |
| GET | `/api/serum/workbench/antigen_check/detail` | 同上 | 一条抗原五项的判定和图片 |
| GET | `/api/serum/workbench/antigen_check/image` | 同上 | 取结果图片 |
| POST | `/api/serum/workbench/antigen_check/save` | `serum.workbench.edit` 或 `serum.workbench.support_edit` | 保存一项的是否合格 |
| POST | `/api/serum/workbench/antigen_check/image/upload` | 同上 | 上传一项的结果图片 |
| POST | `/api/serum/workbench/antigen_check/image/remove` | 同上 | 去掉一张结果图片 |

## 7. 定时任务与外部集成

`job.serum_auto_update_status` 默认每天 01:00 根据免疫步骤日期更新正式项目状态，并可创建采血节点对应的效价工单。它跳过 `结题`、`无效价处死` 和 `加免中`，不修改工作台 `plan_status`。

## 8. 免疫LNP下单中转

菜单在免疫下，路由 `/serum/lnp-handoff`（路由名 `SerumLnpHandoff`），标题「免疫LNP下单中转」。不新登记页面权限和菜单开关，沿用 `serum.page.detail` 和 `menu.serum.list`。样式与免疫实验列表相同：大号表、浅底表头。

按自然周列出方案里抗原是 LNP、并且 `serum_imm_step.date_actual` 落在周一到周日的常规给药。没有实际日期的不进。`stage_name` 以「冲击」开头的不进自动列表。临时单也不进，仍在现有 LNP 下单页手填。这页不改下单页，也不做备注下单。新的冲击免不再从发现工作台或免疫方案自动生成 LNP 下单。已经写上的冲击单留着，不删、不改种属。筛选写成几号到几号，例如 `12.7-12.13`。第一次打开、没有记过时用今天所在自然周的周一，周六日也不切到下一周。登录期间记住所选的周，刷新或离开再回来仍是这一周，退出登录清掉。拉列表把记住的 `week_start` 传回去；接口回的 `week_start` 只是这一周的周一，不把已选的周改成今天。不只限新项目。

这页可以手填一行，不铺在表上方。周筛选留在页面上。点「加入」打开弹窗，里面是类型（常规或冲击，默认常规）、项目编号、靶点、种属、需求量、笼位。确定才提交，要先有项目编号；成功提示「已加入，确认后才进每周需求」，然后清空这几格、关掉弹窗并刷新列表。取消或关掉不提交。种属只存填写的内容，不从方案把多条 LNP 拼起来。手填没有剂量，定容浓度留空，也不写入 `molecular_lnp_weekly.concentration`。手填不带项目跳转，也不带 RNA种类、定容体积、佐剂、脂质体、其它添加组分。免疫负责人记成填写人。没点确认前记在每周表里、状态是待确认，每周需求列表和确认进度都不算它。确认后状态直接是已确认，才出现在每周需求推送。

列是类型、项目号、靶点、免疫种属、免疫总量、佐剂、LNP定容体积、免疫负责人、免疫只数、笼位、脂质体、其它添加组分、RNA种类。中转页不显示定容浓度，也不显示实验 ID。注射体积和定容浓度算法不动，仍是剂量和注射体积原文斜杠拼接，不写入 `molecular_lnp_weekly.concentration`。方案带出的行类型是常规。项目号用这一次给药步骤上的 `experiment_id` 对到 `serum_imm_project.id`，点开 `/serum/detail?id=`，和效价列表点项目号进的是同一条免疫实验。同一项目编号下还有别的实验，仍然点这一次给药自己的那条，不改去点别的实验。同一个实验对上多条血清项目时不猜，项目号保持文字。没有任何血清项目对上这个实验时也保持文字。手填的项目号保持文字，不对血清项目。同一天、同一个抗原跨了多个实验时，中转列表按实验各放一行，每行带自己的项目 id；这几行的来源键、免疫总量和其他写入字段仍是合并后的那一份。这个 id 只在中转列表里，不写入每周需求。免疫总量是这一天这个抗原的单次量。免疫只数是这一次已经数进单次量的鼠只数，只数或剂量对不上就留空。RNA种类显示这一步 `rna_kind` 的原文。没填，或同一次去空白后不一致，就留空。不从抗原名或备注里猜，也不另做一份名单。这一列只显示，不写入每周需求。手填行这几列留空。方案带出的免疫负责人按这一次给药对上的那个实验的 `owner` 带出，和项目号跳进的是同一条实验。同一项目编号下没出现在这次给药里的实验不参与。这一次对上多个实验，或这个实验对上多条负责人不同，留空。已经确认的每周行不改负责人。除操作列外，类型、项目号、靶点、免疫种属、免疫总量、佐剂、LNP定容体积、免疫负责人、免疫只数、笼位、脂质体、其它添加组分、RNA种类的表头都能筛选。用现成表头菜单，只在当前这一周已经列出的行里按该列已有的值勾选，空值单独留一项。不另加接口，筛选也不交给列表接口。

佐剂显示这一步的 `adjuvant_name`，例如 `ADDAVAX`。没填，或去掉首尾空格后只有横线，页面显示「无」，不写回 `adjuvant_name`。同一次给药佐剂对不上就留空，不显示「无」。LNP定容体积显示这一步的 `lnp_prep_volume`，同一次去空白后不一致就留空。脂质体和其它添加组分显示这一步手填的 `lipid_name`、`other_component`。没填，或同一次去空白后不一致，就留空。不从抗原名括号里猜，也不显示按括号猜出来的值。RNA种类同样只显示这一步上的原文，对不上或空着就留空。定容体积、佐剂、脂质体、其它添加组分、RNA种类在中转页只显示。新确认写入每周需求的 `lipid` 用这一步手填的脂质体，没填写空。已经确认的行不改单次免疫量、脂质、包封率、质控浓度、粒径、备注，也不把定容体积或 RNA种类写进 `concentration`。

免疫负责人只能确认负责人显示名等于自己的行。显示名是李婉绮的可以确认所有人。能确认的行可以勾选后一次批量确认；没有 `can_confirm` 的行不出现勾选，也不能确认。没有批量接口，逐条调用确认，全部结束后只刷新一次列表。某一条失败会点出哪一条，列表以这次刷新为准，刷新前不把失败行画成已确认。确认后按这份草稿写入 `molecular_lnp_weekly`，状态直接是已确认。没确认的不出现在每周需求推送，杨静、梁晓东和其他人一样。不使用、也不放宽 `molecular.lnp_weekly.confirm`。已经确认的行再点确认，不改单次免疫量、脂质、包封率、质控浓度、粒径、备注。

「导出」把当前这一周、表头筛完之后还留在列表上的行写成 Excel。列顺序是类型、项目号、靶点、免疫种属、免疫总量、佐剂、LNP定容体积、免疫负责人、免疫只数、笼位、脂质体、其它添加组分、RNA种类。操作列不导，实验 ID 不出现。权限仍是 `serum.page.detail`，不新加权限码。

| 方法 | 路径 | 权限 |
|---|---|---|
| POST | `/api/serum/lnp-handoff/list` | `serum.page.detail`。可传 `week_start`，不传就是当周。含本周手填行 |
| POST | `/api/serum/lnp-handoff/manual` | `serum.page.detail`，`audit_quiet`。手填类型、项目编号、靶点、种属、需求量、笼位。可带 `week_start` |
| POST | `/api/serum/lnp-handoff/confirm` | `serum.page.detail`，`audit_quiet`。body 带 `source_key`，可带 `week_start` |
| POST | `/api/serum/lnp-handoff/export` | `serum.page.detail`。body 带 `week_start` 和当前列表上的 `source_keys`。只导出这一周里这些键还在的行，顺序跟传入的键 |
