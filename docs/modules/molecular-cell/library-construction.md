# 分子与细胞 · 文库构建
> 承接上游发现交接或手工创建的建库任务，记录各工艺关键数据、产物位置与内部胶图/引物质控。文库构建侧栏不显示未读。NGS入库记录和出库审核的未读只给该模块管理人和分子总管理（`molecular.total_admin`），打开列表不清，0 不显示。入库记录按同一次点击的 batch_key 去重，同一批算 1；该库批次已有图片的行不计入，这一批还有没图的未清行时数字不减完；batch_key 为空的仍按行计；删图不把未读加回来。出库审核里细胞须已通过且申请单上有整批质控图才不计，只通过没传图或只传图没通过都还计；mRNA 已通过即不计。文库质控不标。相关：[引物库](./primer-library.md) · [转染与表达](./transfection.md) · [NGS测序](../discovery/ngs.md) · [发现工作台](../discovery/workbench.md) · [项目工作台共用约定](../workbench.md)

## 1. 入口与权限

NGS 入库记录、细胞出库、mRNA 出库各有独立的查看码，三个码都不进默认角色包。超级管理员可读三块及相应位置，但系统返回的全码不算实持管理码或审核码，不授予管理操作、审核操作或管理人角标。只有查看码或审核码、没有管理身份时也不显示角标。

出库管理人默认只计细胞未读，另持 mRNA 审核码的管理人及总管理同时计入 mRNA 未读。未读计数不授予审核权限。

出库审核初次进入只加载一次，切回时重新读取；快速切换状态或翻页只接收最后一次响应。同一缩略图的并发读取合并，移出列表或关闭页面时释放预览资源。通用附件预览切换文件时取消旧任务，旧文件的错误、图片或加载状态不影响当前文件。

| 项目 | 值 |
|---|---|
| 列表路由 | `/molecular-cell/library-construction`（`LibraryConstructionList.vue`） |
| 质控详情路由 | `/molecular-cell/library-construction/result?id=`（`LibraryConstructionResult.vue`，隐藏菜单，与列表共用标签页组） |
| 一级菜单开关 | `menu.molecular_cell` |
| 列表菜单开关 | `menu.molecular_cell.library` |
| 接口前缀 | `/api/molecular-cell/library-orders` |

| 权限码 | 类型 | 允许的操作 |
|---|---|---|
| `molecular.page.library` | `page` | 访问文库构建列表；查询列表（`/list`）、表头筛选值（`/column_values`）、已录入靶点（`/recorded_targets`）、下拉枚举（`/options`）、启用引物选项（`/catalog/options`）及导出列表（`/export_list`） |
| `molecular.page.library_detail` | `page` | 访问文库质控详情页；查询工单质检文件与测序包（`/files/list`）、下载或在线预览文件（`/files/download`）、查询下拉枚举（`/options`）及启用引物选项（`/catalog/options`） |
| `molecular.library.edit` | `action` | 新建、编辑、取消工单（`/save`、`/batch_save`），发现交接查询与创建（`/by-discovery`、`/handoff`），冻存细胞出库申请（`/cell_checkout/candidates`、`/cell_checkout/submit`），以及文库一键入库（`/inbound`）。候选与提交返回只向超级管理员或实持细胞审核码的人下发冻存位置。删除工单和交接要 `molecular.library.manage`。NGS 入库记录的列表、传图和删除不认这个码 |
| `molecular.library.phage_ngs.sample` | `action` | 没有 `molecular.library.type.phage_ngs` 时可以新建噬菌体 NGS。列表、Excel、抽屉和详情只进出这些样品项：质粒交接日期（`received_on`）、质粒交接人、项目编号、小鼠品系、靶点、课题类型、PM、优先级、样品批次、样品浓度、阳性率、质控结论（`sample_qc`），另有 `id`、`build_type`。靶点编号 `target_codes` 随靶点保存，不单独成列。文库样品（片段大小、文库位置、文库浓度）不返回、写不进。新建没传实验类型写成 `抗体发现`，没传样品类型写成 `噬菌体质粒`，这两列不在样品页上显示。样品权限下这 12 格必填：一次只提交当前这一格时，这一格有内容就只更新这一格，别的格空着不拒绝，没提交的已有内容不清空；这一格是空的或只有空白则拒绝并提示这一格。已有工单一次改多格，只拒绝这次提交里空着的格子。新建一次把整张提交上来时，12 格有空的不能建成，并提示缺哪些。全量页不强制。已有噬菌体 NGS 类型码或超级管理员仍看全部，表头仍是交接日期、质控，不带这两个默认。噬菌体展示和其他类型不收成这些项。不进角色包 |
| `molecular.library.manage` | `action` | 文库构建模块管理人：删除工单、单细胞孔板交到转染、一键交 NGS。只登记，不进角色包。没有下面的按类型管理人码时，能管的类型跟类型码一样：一个类型码都没有或持 `molecular.library.type.all` 就全部能管 |
| `molecular.library.manage_type.plate_single_cell` | `action` | 只管理单细胞孔板（开始、结束、备注、删除、交接转染仅落在单细胞孔板）。不进角色包，分子总管理 `molecular.total_admin` 不按这个码收窄 |
| `molecular.library.manage_type.phage_display` | `action` | 只管理噬菌体展示。不进角色包。有这个码的人：开始、结束、备注、删除、交接只落在噬菌体展示；文库构建侧栏不显示未读；查看、普通工单内容修改和质检文件仍按原来的类型码。分子总管理 `molecular.total_admin` 不按这个码收窄 |
| `molecular.library_inbound.view` | `action` | 查看权限范围内的 NGS 入库记录和附图，不能传图或删除 |
| `molecular.library_inbound.manage` | `action` | 入库管理人和分子总管理（`molecular.total_admin`）可查记录、看图、传图、删单张图和删除入库记录。在 NGS 入库记录页还能看、传、删混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite，以及浆细胞样品类型空着或不是 Nano/Lite 的入库记录。文库构建不因此放开。只登记，不进角色包 |
| `molecular.cell_checkout.view` | `action` | 查看细胞出库列表、导出勾选的申请单、查看整批和明细质控图，不含冻存位置。混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite 按 `molecular.library.closed_types.*` 收窄 |
| `molecular.mrna.checkout.view` | `action` | 查看 mRNA 出库列表、导出勾选的申请单。单独持此码不含库位置 |
| `molecular.cell_checkout.manage` | `action` | 出库管理人和分子总管理（`molecular.total_admin`）可读两个出库分区、勾选导出和查看细胞质控图，含 mRNA 库位置，不单凭管理身份提供细胞冻存位置或审核权。在出库审核页还能看见混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite 的申请。文库构建不因此放开。只登记，不进角色包 |
| `molecular.library.cell_checkout.review` | `action` | 可读细胞块（含冻存位置）、勾选导出和查看质控图。实持此码才能审核细胞出库、保存明细质控结论和说明、上传或删除质控图、在发现工作台直接出库。在出库审核页还能看见并审核混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite 的申请。文库构建不因此放开。不授予 mRNA 分区权限 |
| `molecular.mrna.checkout.review` | `action` | 可读 mRNA 块（含库位置）和勾选导出，实持此码才能审核 mRNA 出库。不授予细胞列表、导出、质控图或操作权限 |
| `molecular.library.file.manage` | `action` | 质检文件预检与上传（`/files/preflight`、`/files/upload_batch`）、文件改名/标最终/框选区域（`/files/update`）、删除文件或测序包（`/files/delete`）；更新已有工单且仅修改质检结论四字段（`qc_result`、`qc_owner`、`qc_on`、`qc_note`）时，`/save` 与 `/batch_save` 亦接受本权限 |
| `discovery.workbench.edit` | `action` | 在发现工作台查询已交接工单并发起交接创建（`/by-discovery`、`/handoff`） |
| `molecular.library.type.all` | `data` | 全部建库类型（不限范围）：多角色叠加时保持全类型不收窄 |
| `molecular.library.type.plate_single_cell` | `data` | 限定单细胞孔板：见下方「按建库类型限定数据范围」 |
| `molecular.library.type.pooled_bcr` | `data` | 限定混管 H/K/L：规则同上 |
| `molecular.library.type.pooled_barcode` | `data` | 限定混管 Barcode：规则同上 |
| `molecular.library.type.peripheral_blood_bcr` | `data` | 限定外周血 BCR：规则同上 |
| `molecular.library.type.plasma_ngs` | `data` | 限定浆细胞 NGS：规则同上 |
| `molecular.library.type.phage_display` | `data` | 限定噬菌体展示：规则同上 |
| `molecular.library.type.phage_ngs` | `data` | 限定噬菌体 NGS：规则同上 |
| `molecular.library.closed_types.view` | `data` | 查看四类保密文库（混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite）；禁止放入共享权限包，仅限个人特批 |
| `molecular.library.closed_types.edit` | `data` | 编辑与交接四类保密文库（含浆细胞其他样品类型）；禁止放入共享权限包，仅限个人特批 |

**按建库类型限定数据范围**：七种建库类型各对应一个 `molecular.library.type.<build_type>`，登记在 `modules/molecular_cell/permissions.py` 的 `LIBRARY_SCOPE_TYPES`，名称与建库类型标签一致。类型权限点只划查看范围、不放行接口。普通工单编辑和质检文件范围跟查看类型码一致；有按类型管理人码（如单细胞孔板或噬菌体展示管理人码）时，管理人动作（删除、交接、备注）只落在对应已授权管理类型并集，不影响其它已授权类型的普通内容编辑。文库构建侧栏不显示未读。分子总管理（`molecular.total_admin`）不按管理类型码收窄。噬菌体展示单行交接到抗体发现对应来源下的文库构建数据，不交到 NGS。

- 一个都没配或持有 `molecular.library.type.all` 的人不限；配了其中几种的人只能看、改这几种（多个取正向并集，角色和个人覆盖合并计算；配齐七种即为全部七种）。超级管理员不受限。只配类型权限点 = 只能查看这些类型；再加编辑或质检权限 = 只能在这些类型里编辑或管质检。
- 混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite 由专属高敏个人特批码 `molecular.library.closed_types.view` / `molecular.library.closed_types.edit` 控制（禁止放入共享权限包）。普通页面码、编辑码、`molecular.library.manage`、类型码都不能把这四类放开。持有 `closed_types.edit` 可看可改（含新建、保存、删除、质检、入库、交到 NGS 及浆细胞空或非 Nano/Lite 样品类型）；仅持 `closed_types.view` 只看，不能改、不能建、不能删、不能交接。超级管理员不收窄。未授权者列表、详情、导出、已录入靶点、统计块和接口都看不到这四类；改、删、交到 NGS 按不存在或无权限拒绝。持有 `molecular.library_inbound.manage` 的人只在 NGS 入库记录页能看、传图和删除这四类；持有 `molecular.cell_checkout.manage` 或 `molecular.library.cell_checkout.review` 的人只在出库审核页能看见这四类申请（实持细胞审核码的人还能审核、保存质控和改质控图）；文库构建主表与出库候选不因此放开。
- 有 `molecular.library.phage_ngs.sample`、又没有噬菌体 NGS 类型码的人，查看范围之外多看见噬菌体 NGS。列表、保存、导出和 `/files/list` 对这一类只返回上面这些样品项；详情不带质检文件。噬菌体展示仍按类型码返回完整工单。用看不见的字段（文库样品、建库编号、样品类型等）筛选或排序时，噬菌体 NGS 不进入结果。小鼠品系、靶点、课题类型、PM、优先级可以筛。
- 范围由路由按权限算出、不取自请求，文库构建主表、详情、质检、交接、一键入库及出库申请候选/提交均按 `molecular.library.type.*` 收窄：列表、统计、表头筛选值、导出、已录入靶点只含范围内类型；冻存细胞出库申请只取范围内工单。**NGS 入库记录页（含入库记录列表、看图、传图、删图、删记录与侧栏未读）与出库审核页（含细胞出库列表、导出、审核、质控与图片）不受 `molecular.library.type.*` 建库类型范围收窄**，避免兼任库管/出库审核的实验员因文库仅开放部分类型而看不到其它类型的出入库记录。来源工单属于看不见的混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite 时，整张申请不列、不能审核；出库审核页对持出库管理人码或细胞审核码的人放开这四类，NGS 入库记录页对持入库管理人码的人放开这四类，文库构建主表与申请候选仍按 `molecular.library.closed_types.*` 控制。七种类型码都配上时工单范围为全部七种，持有 `molecular.library.type.all` 时工单范围不限。范围外的已有工单与文件（详情、质检文件列表、下载、保存、删除、文件改名/标最终/删除、质检页上传）按「不存在」处理（404）；新建、交接或把工单改成范围外的类型返回 403。
- 批量质检上传先按全部工单匹配文件名再收窄，匹配到范围外工单的文件跳过并提示「建库编号 X 不在你可查看的建库类型内」，不会改挂到别的工单。
- 测序包是多张工单共看的文件夹：包里还关联范围外工单时，不往该包追加文件（另存新包），也不能在文件夹预览里删除其中的文件；解除本工单与包的关联不受影响。
- 发现交接查询（`/by-discovery`）只返回范围内的已有工单与建议；建议按全部已有工单计算，范围外已建过的类型不会被重复建议。
- `/options` 与 `/by-discovery` 返回 `build_type_scope`（`null` 为不限，`[]` 为空范围，否则为范围内类型列表）：列表页只显示范围内的统计块。另有 `build_type_edit_scope`、`/options` 还有 `build_type_manage_scope`，规则相同。新建和发现交接弹窗、行内修改、质检改动按编辑范围；删除、交接和工单备注（含详情）按管理范围。范围未加载或缺失时不按查看范围放开写操作。发现交接切换来源会清空旧选择，当前来源加载完成后才可提交，旧响应不影响新窗口。
- 典型配法：只看某一种建库类型 = `molecular.page.library` + `molecular.page.library_detail` + 对应类型权限点；只编辑该类型 = 再加 `molecular.library.edit`（需要管质检再加 `molecular.library.file.manage`）。多个类型权限点一起配，范围取并集。只进页面审核出库、不看工单 = `molecular.page.library` + `molecular.library.cell_checkout.review` + 全部七个类型权限点。

## 2. 数据与编号

### 2.1 工单主表 `molecular_library_order`

一张工单对应一个建库批次，不设独立草稿表。

| 字段 | 含义 | 规则 |
|---|---|---|
| `id` | 主键 ID | 数据库自增主键 |
| `library_order_id` | 系统工单号 | 创建时生成，格式 `LIB-yyMMdd-XXXXXX`（6 位大写字母或数字），全局唯一，保存时只读保护 |
| `library_code` | 建库编号 | 实验员业务编号，自动转大写，最长 64 字符；非空值全局唯一（唯一键 `uk_molecular_library_order_library_code`），留空存 NULL，允许多个工单留空；批量保存可以互换编号。非噬菌体工单可保存 `D` 加数字，如 `D111`。噬菌体展示新建或改这一格时必须是 `S` 加数字，如 `S111`；没改这一格的旧号不符合也不拒绝整张保存 |
| `source_discovery_id` | 来源发现 ID | 发现交接时写入 `discovery_id`，手工创建为空；保存时只读保护，非空时可在抽屉/详情或工作台视图的项目编号上点击跳回发现工作台 |
| `source_project_code`、`study_type`、`pm` | 项目快照 | 项目编号（最长 64）、课题类型（固定枚举）、PM（最长 64）；不保存来源实验号 |
| `target_name`、`target_codes` | 靶点与靶点编号 | 关联靶点库主数据，`target_codes` 为 JSON 字符串数组 |
| `mouse_strain` | 小鼠品系 | 支持多选预设品系或自填；固定选项按预设顺序排在前面，自填项接在后面，以顿号 `、` 拼接（最长 128 字符） |
| `sample_type` | 样品类型 | `nano`（`Nano`）、`lite`（`Lite`）、`rnvm_blood`（`RNVM眼眶血`）、`phage`（`噬菌体`）、`phage_plasmid`（`噬菌体质粒`）。列类型仍是 `VARCHAR(32)`。`plasma_ngs` 仅允许 `nano`、`lite` 或空，选噬菌体质粒会拒绝。噬菌体质粒只出现在噬菌体 NGS 的下拉里。修改 `mouse_strain` 且未显式提交 `sample_type` 时，除噬菌体 NGS 外按首个品系自动推导（见 §6）。噬菌体 NGS 不按品系改样品类型。旧单不回填 |
| `build_type` | 建库类型 | 必填，7 种工艺枚举（见 §2.2）；仅 `待处理` 状态可修改，修改后自动清空不适用于新类型的专属字段及不匹配的 `sample_source` |
| `sample_source` | 样品来源 | 按 `build_type` 校验可选范围（见 §2.2） |
| `status`、`priority` | 状态与优先级 | 状态见 §3；优先级为 `正常`、`加急`、`非常紧急`、`吉吉国王`（新建默认 `正常`，列表默认按 `id` 倒序） |
| `owner`、`plasmid_handoff_person`、`notebook_no`、`library_batch_no` | 负责人、质粒交接人、实验记录本号、建库批号 | 最长 64 字符。`plasmid_handoff_person` 可空、无默认、不回填，只给噬菌体 NGS 显示和保存，其他建库类型保存时清空；样品权限可填，全量噬菌体 NGS 的列表、抽屉和导出也显示。不改 `owner` 的名字。`library_batch_no` 仅噬菌体展示和噬菌体 NGS 使用 |
| `received_on`、`instrument_on`、`blood_collected_on`、`started_at`、`finished_at`、`qc_on` | 实验与排程日期 | `DATE`（`YYYY-MM-DD`） |
| `positive_cell_count`、`fragment_size_bp` | 阳性细胞数、片段大小 | 自由文本（这一列最长 1000 字符，片段大小 64 字符），按实验员原文保存并保留换行；抽屉与详情页并排时两框同高。列名按建库类型：`plasma_ngs` 为浆细胞数量，`phage_display` 为全细胞数量，`pooled_bcr`、`pooled_barcode`、`plate_single_cell`、`peripheral_blood_bcr` 仍为阳性细胞数。分类型列表、抽屉、详情指标和表头用这个名字；未限定类型或多种类型混在一张表导出时，表头仍是阳性细胞数。混管 H/K/L 在交接、页面新建和保存时，新写入的阳性细胞数若含全角冒号「：」，按行拆：这一行有全角冒号就以该行第一个拆开，前段去首尾空格写入分组名（已有内容不覆盖），后段去首尾空格留在阳性细胞数；这一行没有全角冒号（只有半角冒号也算没有）则整行去首尾空格写入分组名，阳性细胞数不加这一行；空行跳过，两边各自用换行拼回。整段没有全角冒号则不拆。发现台原文不改，旧单不回填 |
| `plate_nos` | 板号 | JSON 字符串数组；一行一个板号，行内原样保留（逗号、点号等不当分隔符），去首尾空格、空行和重复行。抽屉/详情输入框不自动折行，长行左右滚动；Excel 视图只能直接改空或单个板号的单元格，多个板号在抽屉/详情里改；导出按行写在同一单元格 |
| `cell_type` | 细胞类型 | 最长 64 字符；`plasma_ngs` 与 `phage_display` 限定为 `全细胞`、`浆细胞`、`流穿液`（`plasma_ngs` 为空时默认写入 `浆细胞`）。噬菌体展示发现下发时按细胞原文拆：`全细胞 5E8`、`浆细胞 4.2E8` 写成对应类型和数量；`流穿液` 只写类型、数量空。原文不是这三个词开头时类型留空、数量留原文。已经只是数量的不把数量清掉。请求里已经写了数量时，不拿冻存组别的细胞类型覆盖 |
| `target_forms` | 靶点形式 | 仅 `phage_display` 使用，单选：`多穿`、`分泌`、`I型`、`II型`。发现下发时按靶点库 `infer_target_type` 的结构标签写入：多次穿膜→多穿，分泌型→分泌，I型跨膜→I型，II型跨膜→II型。III型跨膜、IV型跨膜、单次跨膜、胞内蛋白、GPI锚定、外周膜蛋白、脂锚定蛋白、细胞膜蛋白、其他，以及没有结构标签的，留空。请求里已经带了靶点形式不覆盖。旧单不回填 |
| `source_experiment_type`、`project_goal` | 实验类型、实验目标 | 仅 `phage_display` 与 `phage_ngs` 使用；实验类型单选 `抗体发现` 或 `亲和力改造`，实验目标最长 1000 字符（保留换行） |
| `immunization_stage` | 免疫阶段 | 仅 `peripheral_blood_bcr` 使用，最长 64 字符 |
| `rna_location`、`cdna_location`、`library_location` | 材料与产物位置 | 最长 255 字符（`library_location` 保留换行）。`library_location` 不再把状态推进为已完成或待交接。混管 H/K/L 一键入库时，已填引物的链把库位置按换行写入这一列，格式是链别加大写建库编号再加冒号和孔位，例如 `HC716:3-4-4-G6` |
| `fridge_location` | 库位置 | 最长 64。一键入库写入，保存接口不改。编号规则同 mRNA 冰箱：4 层、每层 5 架、每架 20 格、每格 9×9，如 `1-1-1-A1`。分配时把 `3-4-4-G5` 和已有库位置、以及旧 `library_location` 里能拆出的同样式孔位都当成已占，从最靠后的下一个孔往后排，不回填前面的空孔。混管 H/K/L 分行后的整段不超过 64 字时，库位置和文库位置写成同一段；列表和 Excel 按换行显示 |
| `library_batch_no` | 库批次号 | 已有列，七种建库类型都能手填，空着存空。页面称库批次号 |
| `build_remark` | 建库备注 | 最长 1000，保留换行，空着存空。不写入 `remark` |
| `cdna_concentration`、`library_concentration`、`initial_library_size`、`effective_library_size` | 浓度与库容 | 最长 64 字符，按实验员原文保存。只看混管 H/K/L 时，cDNA 浓度、H 浓度、K 浓度、L 浓度表头加上 `ng/ul`，这一类型不显示文库浓度列，字段仍保留。只看混管 Barcode 时，文库浓度表头加上 `ng/ul`，列仍在 |
| `h/k/l_forward/reverse_primer_id`、`h/k/l_forward/reverse_primer_name`、`h/k/l_primer_concentration` | H/K/L 引物与浓度 | 仅 `pooled_bcr` 使用；保存引物字典 ID、名称快照（最长 128）及浓度文本（最长 64） |
| `index_mode`、`i7_catalog_id`、`i7_name`、`i7_sequence`、`i5_catalog_id`、`i5_name`、`i5_sequence` | Barcode 方式与 i7/i5 | 仅 `pooled_barcode`、`phage_ngs`、`peripheral_blood_bcr` 使用。`index_mode` 可选 `none`（`不加 Barcode`）、`single_i7`（`i7`）、`single_i5`（`i5`）、`dual`（`双端 i7 + i5`），切换时自动清空未启用端字段；序列最长 64 字符，仅允许 IUPAC 碱基字符（`ACGTRYSWKMBDHVN`） |
| `qc_result`、`qc_owner`、`qc_on`、`qc_note` | 质控结果 | `qc_result` 可选 `待判定`、`通过`、`不通过`；前端选择非空 `qc_result` 时，若 `qc_owner`、`qc_on` 为空则自动补当前用户姓名与当天日期；`qc_note` 最长 1000 字符（保留换行） |
| `group_name` | 分组名 | 最长 1000 字符，保留换行。仅混管 H/K/L、混管 Barcode、浆细胞 NGS（Nano 与 Lite 同一列）、噬菌体展示、噬菌体 NGS 可填；单细胞孔板和外周血 BCR 保存时清空。改这一列不改 `remark`。浆细胞 Nano、Lite、浆细胞直测和全细胞直测交接都把冻存备注整段写入分组名，不拆斜杠。混管 H/K/L 和达普打管不拿冻存备注填分组名。外来样品不按冻存组拆单。混管 H/K/L 新写入阳性细胞数时，打管名按该字段的全角冒号规则按行写入本列 |
| `mouse_nos` | 鼠号 | 最长 1000 字符，保留换行。仅单细胞孔板可填；其余建库类型保存时清空。发现台交接孔板时原样写入（发现台已是「品系-抗原类型：鼠号」，品系空则是「抗原类型：鼠号」），不另拼前缀，不改顿号和冒号，不写入 `remark` 或 `group_name`。旧单不回填 |
| `remark` | 备注 | 最长 1000 字符，保留换行。只给 `molecular.library.manage`、`molecular.library.manage_type.plate_single_cell`（仅单细胞孔板）、`molecular.library.manage_type.phage_display`（仅噬菌体展示）或分子总管理（`molecular.total_admin`）。超级管理员不算管理人。有编辑权限的人看得到文字，页面不给输入框，保存时改了内容会拒绝。内容和库里一样不算改。建库备注 `build_remark` 仍按编辑权限，不走这条。没有编辑码、只有管理人码时，可以只改工单备注 |
| `created_by`、`created_at`、`updated_at` | 审计字段 | 创建人（保存时只读保护）、创建与更新时间 |

### 2.2 建库类型与专属字段（Profile）

| `build_type` | 显示名 | 允许的 `sample_source` | 专属字段 |
|---|---|---|---|
| `plate_single_cell` | 单细胞孔板 | `beacon`（Beacon）、`dapu_plate`（达普打板）、`beacon_dapu`（Beacon+达普打板） | `instrument_on`、`positive_cell_count`、`plate_nos`、`cdna_location`、`mouse_nos` |
| `pooled_bcr` | 混管 H/K/L | `dapu_tube`（达普打管） | `group_name`、`instrument_on`、`positive_cell_count`、`rna_location`、`cdna_location`、`library_location`、`cdna_concentration`、`library_concentration`、`fragment_size_bp`、H/K/L 正反向引物及浓度 |
| `pooled_barcode` | 混管 Barcode | `dapu_tube`（达普打管）、`plasma_direct`（浆细胞直测，不经试剂盒挑选）、`whole_cell_direct`（全细胞直测）、`external_sample`（外来样品） | `group_name`、`instrument_on`、`positive_cell_count`、`rna_location`、`cdna_location`、`library_location`、`cdna_concentration`、`library_concentration`、`fragment_size_bp`、`index_mode` 及 i7/i5 字段 |
| `peripheral_blood_bcr` | 外周血 BCR | `retro_orbital_blood`（眼眶血）、`other_blood`（其他外周血） | `blood_collected_on`、`immunization_stage`、`positive_cell_count`、`rna_location`、`cdna_location`、`library_location`、`cdna_concentration`、`library_concentration`、`fragment_size_bp`、`index_mode` 及 i7/i5 字段 |
| `plasma_ngs` | 浆细胞 NGS | `spleen_grind`（脾脏研磨） | `group_name`、`instrument_on`、`positive_cell_count`、`cell_type`（默认 `浆细胞`）、`rna_location`、`cdna_location`、`library_location`、`library_concentration`、`fragment_size_bp`；`sample_type` 仅限 `nano` 或 `lite` |
| `phage_display` | 噬菌体展示 | `direct`（细胞/核酸） | `group_name`、`source_experiment_type`、`project_goal`、`instrument_on`、`positive_cell_count`（页面称全细胞数量）、`library_batch_no`、`cell_type`、`target_forms`、`rna_location`、`cdna_location`、`library_location`、`initial_library_size`、`effective_library_size` |
| `phage_ngs` | 噬菌体 NGS | `phage_display`（噬菌体展示产物）、`phage_panning`（噬菌体筛选产物） | `group_name`、`source_experiment_type`、`project_goal`、`library_batch_no`、`library_location`、`library_concentration`、`fragment_size_bp`、`plasmid_handoff_person`、`index_mode` 及 i7/i5 字段 |

### 2.3 引物引用与测序文件核对

引物与 Index 字典维护见 [引物库](./primer-library.md)。

- **工单关联引物**：引物下拉的加载、缓存和搜索规则见 [引物库](./primer-library.md)。粘贴或输入引物名称时，若与某条启用引物名称完全一致，后端自动写入对应字典 ID（i7/i5 同时带出 `short_sequence`）；不匹配字典的名称按手填文本保存并清空字典 ID。
- **按孔选引物**（只这四种，别的建库类型没有这个按钮）：先勾选同一种工单，点「按孔选引物」，选当前要填的那一格和一块引物板。96 孔里没引物名的是灰色不能点，有名字还没点的是绿色。点一下有名字的孔只变红，再点同一个孔取消并变回绿色，这时不请求、不写入。也可以在有名字的孔上按住鼠标拖过，经过的有名字的孔按经过先后变红；空孔跳过，已经选中的孔拖过时不取消。松开鼠标结束拖选，拖出格子再回来只算真正经过的有名字的孔。选孔顺序是经过先后，不按孔位重排，也不改勾选行的顺序。点「确定」才按选中先后写入勾选行的这一格：第 1 个选中孔写入勾选顺序第 1 行，只写到勾选行数；多出来的孔保持红色，确定时不带上。取消后再点按新的点击顺序排，被取消的孔不再占位。没点确定就关掉、换板或换「要填的格子」，都不写入，并清掉已选。板名不进格子。
  - `pooled_bcr`：写入已有的 `h/k/l_forward_primer_name` 或 `h/k/l_reverse_primer_name`，并带上对应字典 ID。不改浓度。
  - `pooled_barcode`、`peripheral_blood_bcr`、`phage_ngs`：写入已有的 `i5_name` 或 `i7_name`，并带上 `i5_catalog_id` / `i7_catalog_id`。不改 `i5_sequence`、`i7_sequence`，也不改 `index_mode`。
  - 不写 `library_location`，不改完成日期和状态。这条不走普通保存，所以不会因为文库位置把完成日期写成今天。样品权限不能改噬菌体 NGS 的引物。混管 H/K/L 和混管 Barcode 仍只对持有 `molecular.library.closed_types.edit` 的用户可改，仅持 `molecular.library.closed_types.view` 只看，其他人看不见这两类。
- **批量上传信息**（有 `molecular.library.edit` 才看得到，和按孔选引物同一档权限，不另建权限码）：页头点「批量上传信息」打开一张可粘贴的表，不下载模板、不传 Excel。列顺序是靶点、建库编号、RNA位置、cDNA位置、cDNA浓度、片段大小、H浓度、K浓度、L浓度、文库浓度、库批次号（建库批次就是这一列）、建库备注。不写工单备注 `remark`。只有靶点和建库编号必填。点「确认」才写入，关掉不写，空行跳过。靶点和建库编号去掉首尾空格后要和已有工单整段相等，只对上一张才写；一张都没有或对上多张，这一行整行不写，结果里带第几行、靶点、建库编号，以及没对上还是对上多张。其余对上的行照常写入。对上的行只改填了字的格子，空格子不覆盖。不新建工单，不改 `status`、`finished_at`、`started_at`。H、K、L 浓度只写 `pooled_bcr`；别的类型这三格有字也不写，这一行其余填了的格子仍写，并提示这三格没写。接口是 `POST /upload_info`，不走会改状态的 `batch_save`。一次最多 500 行。看不见的工单按没对上，看得见但不能改的不写。
  - 这张表可以划选一片格子整批复制、整批粘贴，不限整列。从 Excel 复制一片或一列，贴到选中格子的左上角，按格子落下。第一列起点且首行是「靶点」「建库编号」时仍去掉表头。单格粘贴仍进当前输入框。
  - 选中格子后拖右下角填充柄往下填。建库编号按末尾数字等宽递增，规则与 Excel 视图的建库编号拖拽填充相同（如 `C098` → `C099`、`C100`）；末尾没有数字则提示不能填充，本次不写。其它列把选区最下一格原样填下去。填充只改这张草稿表，仍要点确认才写入。主列表 Excel 的复制粘贴和建库编号拖拽填充不动。
- **需核对的工单范围**：
  - `pooled_bcr`：核对已关联字典 ID（`*_primer_id`）的 `hF`、`hR`、`kF`、`kR`、`lF`、`lR` 引物；
  - `pooled_barcode`、`phage_ngs`、`peripheral_blood_bcr`：按 `index_mode` 核对已填写序列的 `i5`（`single_i5` / `dual`）和 `i7`（`single_i7` / `dual`）；
  - 其余建库类型、`index_mode = none` 或未配置引物的方向不核对。
- **方向与链别识别**：
  - 文件名含独立标记 `M13F`（前后非字母或数字）对应正向（`i5` 或 `hF/kF/lF`），含 `M13R` 对应反向（`i7` 或 `hR/kR/lR`）；同时含 `M13F` 与 `M13R` 或均未含时不核对。
  - `pooled_bcr` 仅认建库编号开头的 `H`/`K`/`L` 链前缀（如 `HC223` 识别为建库编号 `C223`、H 链；`HD111` 识别为建库编号 `D111`、H 链）；无链前缀的文件仅关联工单，不核对 H/K/L 引物。这条不被噬菌体规则改掉。
  - 噬菌体展示批量胶图：`S111`、`HS111`、`KS111` 都归到建库编号 `S111`。只剥紧贴在 `S`+数字前面的一个 `H` 或 `K`，不剥 `L`（`LS111` 不归到 `S111`）。末尾的 `R`、`M`、`RM` 只当轻重链标记，不参与归号（`S111RM` 仍是 `S111`）；对不上链别仍只按编号挂工单，不拒绝上传。`.clc` 仍跟引物质检文件放在一起，状态只看有没有这个后缀，不拿它做引物匹配。
- **序列拼装与比对规则**：
  - 取引物显示序列的反向互补作为核对序列 `body`。
  - 正向（`F` / `i5`）拼装期待串：`ACCGAGATCTACAC` + `body` + `ACACTCTTTCC`；反向（`R` / `i7`）拼装期待串：`GGCATACGAGAT` + `body` + `GTGACTGGAGTT`。
  - 在读段碱基中按精确子串匹配（`N` 按字面字符，不做模糊错配）：

| 状态码 | 判定条件 | 接口显示文案（`sequence_check`） |
|---|---|---|
| `matched` | 命中期待串 | `<目标> 匹配` |
| `matched_rc` | 命中期待串的反向互补 | `<目标> 匹配-反补` |
| `arm_only` | 左右同源臂按正向顺序命中，且两臂间存在与 `body` 等长但序列不同的片段 | `<目标> 引物错误` |
| `arm_only_rc` | 左右同源臂按反向互补顺序命中，且两臂间存在与 `body` 等长但序列不同的片段 | `<目标> 引物错误-反补` |
| `not_found` | 未命中期待串及上述同源臂对 | `<目标> 同源臂未匹配` |
| `trace_only` | `.ab1`/`.abi` 无法解析出判读碱基 | 无文案（不作结论） |

  - `<目标>` 在 Barcode 工单中为 `i5`、`i7`，在混管 H/K/L 工单中为 `H链 i5`、`H链 i7`、`K链 i5`、`K链 i7`、`L链 i5`、`L链 i7`（正向引物核 i5 端同源臂，反向引物核 i7 端）。
  - 读段有效碱基数 `<= 400` bp 时，状态码追加 `_short` 后缀，显示文案追加 `-过短`。
  - `.ab1`/`.abi` 能读出 `PBAS2`/序列碱基时按上表生成核对文案，但**不参与**工单状态的自动质检判定（自动判定仅依据 `.seq`）。

## 3. 状态与流转

`status` 共 10 档：`待处理`（新建默认）、`建库中`、`待质检`、`质检待确认`、`质检通过`、`待入库`、`已完成`、`待交接`、`质检不通过`、`已取消`。

### 3.1 状态刷新规则（`_advance_order_status`）

状态有十档，在原九档上增加 `待交接`。打开列表不批量推状态，也不对旧工单一次性重算。只在保存这一行、上传质检时按下面的规则推这一行。一键入库不改状态，仍是 `待入库`，也不写成 `已完成`。

工单保存、批量保存、上传/改名/切换最终标记/删除质检文件，以及打开质控详情页重核序列状态发生变化时，按以下优先级刷新状态：

1. **已取消保护**：当前为 `已取消` 时保持不变（除非当次保存显式修改 `status`）。
2. **人工质检结论优先**：
   - `qc_result = 不通过` → `质检不通过`；
   - `qc_result = 通过` → 库批次号、建库编号和位置条件都齐了为 `待入库`，差一项为 `质检通过`。不因为 `library_location` 或 `fridge_location` 有字就变成 `已完成` 或 `待交接`。
3. **手工状态与终态保护**：当次请求显式传入 `status`，或当前状态已为 `质检不通过` 时，不执行后面的自动推导。`已完成`、`待交接`、`已取消` 一开始就返回，不被自动规则拉回去。`待交接` 由入库记录里对应库批次上传图片写入；一键入库和传图都不写 `已完成`。状态下拉仍可以手工改。
4. **实验事实自动推导**（仅统计未被同名「最终」版本替代的文件）：
   - 已有测序文件（`.ab1`/`.abi`/`.seq`），且任一已配置引物方向在 `.seq` 中出现 `not_found` / `arm_only` / `arm_only_rc`，或所有已配置方向均匹配但存在 `<= 400` bp 的 `.seq` → `质检待确认`；
   - 胶图与测序文件均存在，且每个已配置引物方向均有匹配 `.seq`、无失败或过短 `.seq`（未配置引物的工单只需胶图与测序文件齐备）→ 与人工通过相同：条件齐了是 `待入库`，否则 `质检通过`；
   - 已有胶图或测序文件之一 → `待质检`；
   - 位置条件齐了 → `待质检`；
   - 建库编号有字且当前是 `待处理` → `建库中`。只填了 cDNA、还没有建库编号，仍停在 `待处理`。
   - 以上均不满足且原状态为 `待质检`、`质检待确认`、`质检通过`、`待入库` → 有建库编号则回 `建库中`，否则回 `待处理`。已经是 `建库中` 的不因这次保存打回去。

噬菌体展示不走上面这套引物读段推导，也不进入 `待入库`。只在保存这一行、上传或删除质检文件时推这一行，打开列表不推。优先级：

1. `已取消` 保持。`已完成`、`已取消` 不被自动规则拉回去。请求里显式带了 `status` 时，质检结论仍按下面第 2 条盖掉；没有质检结论时保留这次手选的状态，不用后面的文件和位置推导。显式选成 `待交接` 时保持 `待交接`。
2. 质检结论 `不通过` → `质检不通过`。`通过` 且建库编号、RNA 位置、cDNA 位置都有，胶图和 `.clc` 都在 → `待交接`。`通过` 但前面不齐 → `质检通过`，不进 `待入库`。
3. 胶图和 `.clc` 都在、还没走到通过 → `质检待确认`。不用 `.seq` 引物匹配。
4. RNA 位置和 cDNA 位置都有字 → `待质检`。
5. 建库编号有字 → `建库中`。

填了通过或不通过且 `qc_on` 还空，写今天。已有日期不覆盖，清空结论也不擦日期。只对噬菌体展示。

位置条件：混管 H/K/L 要 cDNA 位置和 cDNA 浓度都有字才到 `待质检`；其余类型要 RNA 位置和 cDNA 位置都有字。胶图和测序仍用原来的质检判定，人工判定仍可以，通过显示 `质检通过`。噬菌体展示除外，见上。

自动推导不会将状态直接改为 `质检不通过`。`已完成` 和 `待交接` 不因填写 `library_location` 或新库位置而自动出现。

### 3.2 开始与完成日期补填（`_stamp_work_dates`）

保存工单时：
- `started_at` 为空且 `rna_location` 或 `cdna_location` 非空 → 自动填入当天日期；
- `finished_at` 为空且 `library_location` 非空 → 自动填入当天日期。噬菌体展示不因文库位置写完成时间，也不再因交到 NGS 写完成时间；
- 已有日期保持不变，清空位置不会撤回已填日期。

## 4. 页面操作

工作台 / Excel 双视图切换、列序持久化、高级操作「显示字段」及公共表头筛选规则见 [../workbench.md](../workbench.md)。选中一种建库类型时，列表和「显示字段」只出现该类型有的字段；列的显示、顺序、列宽和字体颜色按类型分开保存，改一种不影响其他类型。未选类型时仍是全部字段，也单独保存。相邻两行的上机日期不同时，行与行之间用一条浅灰细线分开。

点查询旁的「重置」或右键「查询」清空普通、高级、表头条件及排序，回到第一页，保留当前视图和每页条数。仅有类型管理权时，Excel 的粘贴、清空和撤回只作用于管理范围内可改的备注。

### 4.1 列表、筛选与行操作

- **统计块**：顶部展示 8 个统计块（单细胞孔板、混管 H/K/L、混管 Barcode、外周血 BCR、浆细胞 Nano、浆细胞 Lite、噬菌体展示、噬菌体 NGS），每行 4 列，窄屏自动换行。点击统计块切换 `build_type`（浆细胞 Nano/Lite 同时带入 `sample_type`）；统计计数不受顶部和表头的 `build_type`、`sample_type` 条件影响。
- **筛选条件**：
  - 常驻筛选：建库编号、状态、优先级、负责人、样品来源、靶点（调用 `GET /recorded_targets`）、上机日起止。
  - 高级筛选（齿轮）：项目编号、库批次号、建库类型、PM、课题类型、样品类型、小鼠品系、细胞类型、来源发现 ID、实验记录本号、分组名、鼠号、备注、开始日起止、完成日起止。
  - 建库编号、项目编号、库批次号、来源发现 ID 填单个值时按包含匹配，用逗号、顿号、空格、制表符或换行分隔多个值时按精确值匹配（单次最多 500 个）。
  - 表头筛选覆盖除 `target_codes`（靶点编号）和 `actions`（操作）外的全部列；`plate_nos` 按 JSON 数组包含匹配。
  - 右键「查询」清空全部筛选与表头条件。筛选条件、排序与页码保存在浏览器存储中，从质控详情页返回时恢复。
- **勾选与一键入库**：列表首列可勾选，表头勾选当前页。`molecular.library.edit` 点「一键入库」只处理勾中的行。已有库位置、或状态不是 `待入库` 的跳过并说明。成功的行分配新库位置，状态仍是 `待入库`，不写成 `已完成` 或 `待交接`，并写一条 NGS 入库记录，入库日期是点击当天。没传图片就一直待入库。除混管 H/K/L 外，每行仍只分一个孔，写入 `fridge_location`，不改 `library_location`。混管 H/K/L 以已填的 H/K/L 引物为准：这条链的正向或反向引物有字才占一个孔，没填的链不占、也不写空行；顺序是 H、然后 K、然后 L。每行写成「链别 + 大写建库编号 + 冒号 + 孔位」，换行放进 `library_location`。整段不超过 64 字时 `fridge_location` 写同一段，超过则库位置只留孔位。没填任何一条链的引物时，仍只分一个孔，不改 `library_location`。列表和 Excel 的库位置、文库位置按换行显示。
- **接收噬菌体记录**：「抗体发现 → 噬菌体」的「交接 → 噬菌体展示」按内部工单号补充原展示工单的空项，保留工单已有值。无对应工单时新建并记未读，保存一对一关联，不按项目编号合并。重复交接仍指向同一工单；历史状态为 `expanded` 的来源不能走此入口。交接字段见[发现工作台](../discovery/workbench.md#1-入口与权限)。
- **接收噬菌体 NGS 样品**：「抗体发现 → 噬菌体」的「交接 → 噬菌体NGS」沿用本模块 12 项样品表单，完成展示交接或历史状态为 `expanded` 的记录可以填写。确认后按样品新建规则创建工单并记未读，不覆盖展示工单。
- **一键交 NGS**：`molecular.library.manage`。编辑码留在路由依赖里，处理前仍要管理人。噬菌体展示跳过并说明「下游还没开通」，不建测序单、不改工单状态。其余类型没有新库位置的不交并说明。有库位置的走原来的交接，文库工单状态不改。噬菌体 NGS 仍交进噬菌体库。单细胞孔板、已取消仍不能交。同一张仍可以交多次。单细胞孔板交转染不看库位置。
- **NGS入库记录**：分子与细胞菜单、文库构建旁边，路由 `/molecular-cell/library-inbound`。持 `molecular.library_inbound.view` 的人、入库管理人、分子总管理（`molecular.total_admin`）和超级管理员可查范围内的记录和附图；只有入库管理人和总管理可传图、删除。入库管理人在这一页还能看到并操作混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite，浆细胞样品类型空着或不是 Nano/Lite 的入库记录同样可以看、传、删；库批次号那一行传图成功后，这些仍是待入库、还没交到转染或 NGS 的工单改为待交接。文库构建不因此放开，四类 `closed_types.*` 权限不变。只有 `molecular.page.library` 进不去。列表先展示批次摘要，列为入库日期、入库批次、条数、附件数和历史标记；同一天的不同入库批次各占一组，不合并。所有组默认收起，只能点明确的「明细」展开当前组，点「收起」关闭，点另一组会替换当前展开组；点击普通单元格、附件名以外的区域或操作按钮不会误展开。明细紧跟在所选批次下方，只渲染当前一组。明细区先列附件，再展示建库编号、库位置、库批次号、入库日期，没有状态列，不上色。库位置格子按换行显示；混管 H/K/L 显示文库位置里的分行，没有这种分行时仍显示库位置。附件名称只在展开后渲染，点名称才读取预览；同一页面会话里重复打开同一张图复用已读取内容，多图不预加载。「本次入库附件」和每个库批次号那一行，已上传图片的文件名右边有 ×，点文件名仍预览，点 × 不预览，先问「删除这张图片？」，确认后只去掉这一张图片记录和它自己的文件，不删入库批次、不删入库行、不清库位置、不改工单状态；删掉某库批次最后一张图也不把待交接退回待入库。原有位置不加 ×。只有能上传、能删除整批的人看得到 ×。上传成功刷新本组后保持展开，迟到附件按最新列表出现。日期分组下面，这一次入库再按库批次号每一批一行，图只挂在这一次的这一行，不跟别的日期或另一次点击串在一起；传图不限入库当天，看图和上传都要这次入库里有自己权限范围内的工单，没填库批次号的在这一次里合成一行。旧 `library_location` 里能拆出孔位、并且还没有 NGS 入库记录的，按完成日期显示并标成「原有位置」，不写新入库记录、不改旧行、不补库批次号，也不上传、整批删除或行删除；已经有入库记录的不再重复放进原有位置。原有位置的库位置按文库位置原文换行显示，HC/KC 这类前缀留着，不抽出孔位再用顿号或逗号拼接。库批次号那一行上传图片成功后，对上的、仍是待入库、并且还没交到转染或 NGS 的工单才改为待交接；已取消不动，也不写成已完成。同一次点击里另一个库批次号不动；不传图就一直待入库，删图片不把待交接退回待入库。「删除整批」只放在展开区的批次标题旁，单行删除只放展开明细的「操作」列。有入库管理人码或 `molecular.total_admin` 的人可以删除一整批（同一次点击的 `batch_key`）或其中一行，删前确认文案明确日期、入库批次和实际条数。待入库、已完成或待交接、并且还没交到转染或 NGS 的工单，删掉入库记录后回到待入库，库位置清空，库批次号和文库位置不动，可以再一键入库；孔仍从最后一个已占孔往后排，不回填空孔。已交接、已取消以及其它状态这一行不删，并说明原因。这一行是该库批次号在这次入库里的最后一行时，收掉这一行的库批次图片；整批都删掉时，这一批已有的图片一并收掉。未读角标按 batch_key 去重，同一批算 1，空的 batch_key 仍按行计；该库批次上传了图片的行不计入，这一批还有没图的未清行时数字先不减完；删除只清掉被删的那几行，删图不把未读加回来。
  - 入库记录页头提示按批次查询，展开「明细」查看建库编号、库位置和附件。关键词可跨组查询入库日期、入库批次、建库编号或库批次号，筛选栏提供入库日期区间与库批次号条件，可按日期、编号和批次组合定位；关键词与库批次号组合时按同一行匹配（关键词命中入库日期或入库批次时仍要求组内存在对应库批次号子行），命中后展示完整分组并在明细表用「命中」标记和浅底标明具体子行。日期区间含起止当日，同日多组均可命中，历史无入库日期分组在限定日期区间时不计入、清空或重置后恢复显示。按组分页，默认每页 10 组，可选 10 / 20 / 50，分页器明确显示总组数并支持跳页；查询、重置（清空全部条件）、换页或修改每页条数会收起明细并回到合理页码，刷新保留当前筛选并修正越界页码。只读用户不显示整批删除和行删除操作；原有位置始终只读。加载失败提示刷新重试，与暂无记录、未命中筛选分开显示。窄屏下筛选控件自动折行占满宽度，允许摘要表和明细表各自横向查看，固定操作不会盖住内容。
- **行内编辑与抽屉**：工作台视图默认展示项目编号、靶点、建库类型、样品来源、样品类型、建库编号、库批次号、库位置、负责人、状态、优先级、操作；单细胞孔板再默认带出可编辑的鼠号。混管 H/K/L、混管 Barcode、浆细胞 NGS、噬菌体展示、噬菌体 NGS 再默认带出可编辑的分组名。行内可直接修改 `priority`、`status`、`received_on`。项目编号用列表统一的蓝色编号样式；有来源发现 ID 的工单点击编号跳回发现工作台并定位该安排（同抽屉里的来源发现 ID），手工创建的不可点。项目编号可能对应多个免疫实验，不跳免疫详情。左键点行打开右侧无遮罩抽屉（支持「上一条 / 下一条」切换，字段修改后自动保存）。有样品权限并选中噬菌体 NGS 时，工作台和 Excel 只留样品列加操作列（交接日期叫质粒交接日期，质控叫质控结论），抽屉只留「噬菌体样品」这一块，靶点用靶点库选择，不留实验类型和样品类型，不留空列。换到噬菌体展示或其他类型后列恢复完整。未选类型时表格仍是全部列，噬菌体 NGS 行在裁掉的列上是空的。
- **关联记录**：交接弹窗仅在有查看权限且目标路由可用时允许跳到已有工单。按孔选择弹窗点遮罩不关闭，写入中禁用关闭，重开后不接收上一轮的回包。
- **页头**：记录和审核入口与勾选操作分组显示，只显示有权限的按钮。「NGS入库记录」和「出库审核」还需对应路由已注册，单独关闭其中一个菜单不影响另一个入口。一键入库和一键交 NGS 仅提交当前页勾选项，提交前逐行检查编辑或管理范围，并列出数量、工单号和已填的建库编号供确认。勾选变化、超出权限、取消确认或待保存修改未能保存时不提交；确认和提交期间不能重复操作。一键出库仍按建库编号筛选结果办理，不按勾选项。
- **操作列（`LibraryRowActions.vue`）**：工作台每行固定「质检、交接、删除」（240px），点行打开工单抽屉。Excel 每行固定「详情、质检、交接、删除」（288px），点「详情」先保存当前编辑，成功后打开同一抽屉。两种视图的操作列均固定在右侧，宽度不随当前页的工单类型变化。「库容计算」只在噬菌体展示工单的抽屉顶部独立显示。无权限的按钮保留悬停提示，禁用且不触发操作。抽屉里另有「冻存出库」，见 §4.5：

| 按钮 | 权限 | 行为 |
|---|---|---|
| **质检** | `molecular.page.library_detail` | 跳转 `/molecular-cell/library-construction/result?id=<id>` |
| **库容计算** | `molecular.library.edit` | 只出现在噬菌体展示。弹窗临时填，不落板号和菌落数。初始库容为空或不是数字时收板号 n、这一板菌落数 Aₙ、上一板菌落数 Aₙ₋₁，按 `1.1×(Aₙ+0.1×Aₙ₋₁)/2×3.1×10^(n+1)` 从左到右乘除，写成科学计数短文本进 `initial_library_size`，不写有效库容。已有可解析数字初始库容时只收连接率（0 到 1 之间的小数，不含 0，0.8 表示 80%），有效库容 = 初始库容 × 连接率，写入 `effective_library_size`，不改初始库容 |
| **交接** | `molecular.library.manage` 或对应类型管理人 | 单细胞孔板确认后调用 `POST /api/molecular-cell/transfection/handoff_library` 新建一条 PCR 转染工单，见 [转染与表达](./transfection.md) §4。噬菌体展示确认后单条交接到「抗体发现 → 噬菌体 → 文库构建数据」，不建测序单，不改工单状态。混管、外周血、浆细胞 NGS、噬菌体 NGS 确认后交到 NGS测序，同一文库可多次交接。噬菌体 NGS 仍进噬菌体库。「一键交 NGS」遇到噬菌体展示跳过并说明 |
| **删除** | `molecular.library.manage` | 二次确认后调用 `POST /delete`，删除工单并清理无其他工单引用的独占质检文件与测序包，以及这条工单的入库记录；这一批没有别的工单时再删入库图片。已交接为转染或 NGS 测序工单的不能删除，存在待审核冻存细胞出库申请的不能删除 |

### 4.2 新建、Excel 批量编辑与导出

- **新建工单**：点击「新建」弹窗按达普、Beacon、噬菌体、NGS 四行选择工艺（自动写入 `build_type`、`sample_source` 及浆细胞 `sample_type`）。工作台视图创建后打开该行抽屉；Excel 视图创建后刷新到第 1 页，不打开抽屉。发现安排交接浆细胞 NGS 时，弹窗会读取该安排下 `cell_kind = 浆细胞` 的冻存记录；存在一个及以上冻存组且选中浆细胞 Nano、Lite 或浆细胞直测时，显示同一张冻存信息表，列依次为冻存日期、细胞类型、备注、管数、细胞量、位置，每行可勾选，保留全选和全不选，默认全勾，可取消部分组后再提交（一组取消后不能提交）。位置只在这张表里显示，出库申请仍按库管权限隐藏冻存位置。Nano 和 Lite 按所选组分别建工单，组别写入工单备注并带出细胞量。浆细胞直测（`pooled_barcode` + `plasma_direct`）也按勾选行各建一单，备注整段写入分组名，不把冻存细胞量写入阳性细胞数。全细胞直测（`pooled_barcode` + `whole_cell_direct`）在有全细胞冻存组时，显示与噬菌体展示相同的「按冻存组别交接全细胞」，按勾选组各建一单，备注整段写入分组名，不把全细胞量写入阳性细胞数；没有全细胞组时不显示该块，仍可交接。外来样品不弹冻存表，一次建一张混管 Barcode。混管 H/K/L 和达普打管仍按阳性细胞数分行，不拿冻存备注填分组名。浆细胞交接把冻存备注整段写入分组名，不拆斜杠；备注仍写原来那整段。没有冻存备注时分组名留空。交接到 NGS 时，有分组名就整段写入测序单 `group_name`；分组名为空时，浆细胞仍把备注整段写入测序单分组名，不写入测序单备注。没有冻存组时不显示该块。噬菌体展示同样读取该安排下 `cell_kind = 全细胞` 的冻存记录；有一组及以上且选中噬菌体展示时，显示「按冻存组别交接全细胞」，默认全勾，按勾选组各建一单。细胞原文按上面的规则拆进细胞类型和全细胞数量：组别是全细胞、数量是 `5E8` 时写成细胞类型全细胞、数量 `5E8`；数量原文本身是 `全细胞 5E8` 或 `浆细胞 4.2E8` 时按词拆开；`流穿液` 只写细胞类型。备注整段同时写入 `group_name` 和 `remark`，不按斜杠拆开，也不清空备注。没有全细胞组时不显示、不阻断。请求没带组别且只有一组全细胞时，用这一组的细胞类型和细胞量，不写分组名；两组及以上没选组则留空不猜；请求里已经带了全细胞数量的不覆盖，并且数量原文不是以全细胞、浆细胞、流穿液开头时细胞类型留空。靶点形式按靶点库推，请求里已经带了就不覆盖。旧单不回填。
- **Excel 视图与批量粘贴**：
  - 未限定 `build_type` 时展示全部 59 个业务列，每行不适用于自身 `build_type` 或 `index_mode` 的单元格锁定只读；选中单一建库类型后仅展示公共列与该类型适用列。鼠号只出现在单细胞孔板。分组名只出现在混管 H/K/L、混管 Barcode、浆细胞 NGS、噬菌体展示、噬菌体 NGS。质粒交接人只出现在噬菌体 NGS。
  - 列表导出的表头与 Excel 视图列名完全一致。粘贴内容带「系统工单号」表头时按单号匹配当前页工单（含不存在或重复单号则整批拒绝）；不带该表头时从当前选中单元格起粘贴。只读或不适用单元格若粘贴值与现值相同则忽略，不同则整批拒绝。校验通过后调用 `POST /batch_save` 单事务保存（单次最多 500 条）。
- **建库编号拖拽填充**：Excel 视图下选中单个 `library_code` 单元格，上下拖动右下角填充柄，按种子编号末尾数字等宽递增填充（如 `C098` → `C099`、`C100`）；若目标行已有编号则先弹窗确认覆盖，确认后调用 `POST /batch_save` 整批保存。

### 4.3 批量质检上传（`LibraryResultUploadDialog.vue`）

高级操作栏点击「批量质检上传」（需 `molecular.library.file.manage`）：
1. 支持拖入文件、文件夹、`.zip` 压缩包，或左键选文件、右键选文件夹；`.zip` 在前端自动展开。
2. 选入后先调用无状态预检接口 `POST /files/preflight`（仅传相对路径列表，不上传文件内容），按拆包与编号规则返回可接收文件下标（`accepted_indexes`）及各组匹配摘要。
3. 点击「上传」仅提交通过预检的文件至 `POST /files/upload_batch`（不传 `order_id`），后端落盘并跨工单关联后返回各工单最新质检状态，点击工单建库编号可新标签页打开对应质控详情页。

### 4.4 质控详情页（`LibraryConstructionResult.vue`）

- **页头**：展示系统工单号、建库类型与靶点、状态与优先级点选器（需 `molecular.library.edit`）、建库编号/负责人/起止日期，以及缺项告警胶囊（`同源臂未匹配`、`引物错误`、`读段过短`、`引物未齐`、`缺测序`、`缺胶图`、`缺 RNA`、`缺 cDNA`）。
- **左侧文件轨**：顶部上传块支持拖入或选择文件/文件夹/`.zip`（附带当前 `order_id` 调用 `POST /files/upload_batch`）。下方依次展示：胶图、成对排序的测序文件（同包或同为散件的同名 `.ab1`/`.abi` 与 `.seq` 按上传先后两两配对）、其他单文件、测序包文件夹。同类文件内标「最终」的排在前面；同名文件已有「最终」版本时，其余同名文件变淡显示且不参与质检。
- **中间预览台**：
  - **胶图查看器**：支持滚轮缩放（20%–800%）、左键平移、左右旋转 90°、适应/填充窗口、全屏、亮度/对比度调节（20%–320%）、反相、增强（亮度 190%、对比度 150%）、复位，以及 `Shift + 左键` 框选质检区域（单文件最多 20 个选区，支持点击标签改名，最长 24 字符）。
  - **测序包双栏浏览器**：左侧按包内相对路径逐级浏览目录，右侧预览选中文件并标注「已关联」或「仅保存」。
  - **序列与峰图预览（`SeqReadPreview.vue`、`AbiTracePreview.vue`）**：显示读段方向胶囊（`正向/反向 · i5 端/i7 端`，`i5` 端直接命中为正向、反补命中为反向，`i7` 端相反）与碱基数（`<= 400 bp` 标红）。打开时按核对结果自动填入搜索串并高亮定位（完全匹配填整段期待串，`arm_only` 填 `左臂......右臂`，反补命中自动开启「反补」状态按钮）；点击方向胶囊循环切换「完整引物 → 两侧同源臂 → 左臂 → 右臂」，搜索框用 `.` 或 `。` 分隔两段时按成对区间查找。峰图无自身核对结果时沿用同包同名 `.seq` 的核对状态。
  - **通用预览（`FilePreviewer.vue`）**：支持图片、文本（`.seq`/`.txt`/`.fa`/`.fasta`/`.md`/`.log`）、表格（`.xls`/`.xlsx`/`.csv`；xlsx 保留各 sheet、空格子，以及单元格图片和浮动图片）、`.pdf`、`.docx`、视频（`.mp4`/`.webm`/`.ogg`/`.ogv`/`.mov`）、演示文稿（`.ppt`/`.pptx`，按幻灯片顺序逐页显示文字、图片和表格；样品表按原列宽一行显示，页高按幻灯片比例）在线预览，其余格式下载查看。
  - 表格默认每个工作表最多预览 5000 行、200 列。实际内容超出时，在表格上方提示已显示的单元格范围；下载原文件不受预览上限影响。
- **右侧工单检查器**：分「质检判读」「样品信息」「建库记录」三个标签页；修改 `qc_result`、`qc_owner`、`qc_on`、`qc_note` 需 `molecular.library.edit` 或 `molecular.library.file.manage`，修改其余字段需 `molecular.library.edit`。下拉、日期、人员、靶点改完即存。备注、质检说明、板号、引物浓度，以及同页其他只在失焦保存的文本，离开输入框时保存；点到页面空白（含不抢焦点的区域）、切换这三个页签、返回列表、换工单或离开页面时，先让正在输入的框失焦，再把和基线不同的文本补存，并等这次保存结束。不逐字提交。输入法组字还没上屏时不把半截字存下去，已经敲定的部分仍按基线补存。没改过的字段不重复提交。样品权限打开噬菌体 NGS 时，页头不显示状态、优先级、建库编号和负责人，左侧文件轨和预览台不出现，检查器只留「噬菌体样品」这些项（交接日期叫质粒交接日期，质控叫质控结论），不显示实验类型和样品类型。噬菌体展示详情仍是完整页。

### 4.5 冻存细胞出库与审核

冻存细胞是发现工作台「冻存」登记的留存细胞（`discovery_cell_bank`，见 [发现工作台](../discovery/workbench.md)），文库工单按 `source_discovery_id` 找到对应发现安排的冻存记录。可出库 = 未出库、且不在待审核申请单里。`plasma_ngs` 只列出 `cell_kind = 浆细胞`，`phage_display` 只列出 `cell_kind = 全细胞`，其余建库类型仍列出全部未出库细胞。同一发现安排对应多张工单时，一条冻存记录只出现一次，每张工单只贡献自己类型对应的细胞，重叠的记在先选中的那张工单上。

- **申请**（`LibraryCellCheckoutDialog.vue`）：抽屉顶部「冻存出库」只取本工单（需 `molecular.library.edit`，且只在有来源发现 ID 的工单上显示）；页头「一键出库」要求已填「建库编号」筛选，按当前全部筛选条件（不分页，最多 500 张工单）取工单。弹窗列出可出库记录并默认全选，可取消勾选；提交后整批生成一张申请单（`CKO-yyMMdd-XXXXXX`），申请人取当前用户、申请日期取当天、数量为冻存记录条数。提交时任一记录已出库或已在审核中，整批拒绝并刷新。
- **审核与库管质控**（独立页面 `/molecular-cell/cell-checkout`，`CellCheckoutReviewPage.vue`）：审核页已注册且能看任一分区时显示菜单和文库构建页头「出库审核」。审核页标题下按当前账号显示可见分区、可审核的范围或仅可查看和导出的提示。冻存细胞出库申请提交成功后，仅在审核页已注册且能查看细胞分区时自动跳转。旧 `molecular.page.cell_checkout`、文库构建页面码和 mRNA 库页面码都不能单独进入。各分区的查看码或审核码只开放对应分区；出库管理人、分子总管理（`molecular.total_admin`）和超级管理员可看两块。两块都在申请单上打钩，导出只含勾中的申请单，一张表，单和单之间空一行，没勾先提示。
  - 细胞列表、勾选导出和整批图、明细图读取权限相同。通过、驳回、保存质控、上传和删除质控图须实持细胞审核码。持出库管理人码或细胞审核码的人在这一页能看见混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite 的申请；只有查看码的人仍按文库 `closed_types.*` 规则过滤。文库构建不因此放开。冻存位置仍只给超级管理员或实持细胞审核码的人。mRNA 库页面码仍可查询本库出库记录，不授予审核页或导出权限；mRNA 库位置及审核规则见 [mRNA 库](./lnp.md) §3。
  - 明细默认展示质控结论和说明。审核人点「编辑」后在弹窗里修改，点「保存」才提交；切换选项、失焦、取消均不写入。图片预览和上传仍独立于文字编辑。
  - mRNA（默认全部）和细胞（默认待审核）独立按状态筛选、刷新和分页，默认每页 50 张。切状态回第一页，换页、改每页条数和刷新清空勾选；「导出选中」仅导出本分区当前页勾选的申请。加载失败时显示刷新提示，不保留上次的可操作行。无可审核记录时，mRNA 隐藏操作列，细胞仅保留明细入口。
  - 细胞块主表和展开明细均为大号表、有边框。申请单状态是彩色标签：待审核橙色，已通过绿色，已驳回灰色。细胞块按 `全部`、`待审核`（默认）、`已通过`、`已驳回` 查询，服务端按筛选结果分页，不截断到最近 200 张。展示申请单号、状态、申请人、申请日期、明细条数、审核人、审核时间、审核备注；默认收起，只点展开箭头或「明细」查看内容，普通行点击、拖选复制和勾选不触发展开。通过或驳回须确认，确认期间刷新列表或切换分区状态后原确认作废。明细字段（建库编号、靶点、上机日期、鼠型、样品来源、细胞类型、细胞数、管数、冻存位置、备注及库管质控；其中**冻存位置仅对超级管理员或实持 `molecular.library.cell_checkout.review` 的人展示、下发和导出**）。展开后、明细表上方是「整批质控图」：申请单 `qc_images` 最多 1 张，可上传、粘贴、替换、删除（再上传换掉旧图），落盘于 `{REPOSITORY_ROOT}/uploads/cell_checkout_qc/batch/{request_id}/`，权限与明细质控图相同。合格/不合格仍只按每条明细勾，申请单没有结论字段。明细上的图不删、仍最多 12 张，上传入口文案是「本条另附图」，不是必填；已经传过的还能看。明细图落盘于 `{REPOSITORY_ROOT}/uploads/cell_checkout_qc/{item_id}/`。没有细胞审核码的人只读展示整批图和明细质控。操作列按钮放在一行。
- **通过**：审核前会校验申请明细对应的冻存记录仍存在且未出库；任一记录已出库或已删除，整张申请单保持待审核并拒绝通过。校验通过后写出库人 = 申请人、出库日期 = 审核当天；**驳回**可填原因（最长 500 字），记录回到可出库。只能审核 `待审核` 的申请单。
- 冻存记录在待审核申请单里时，发现工作台冻存弹窗的出库人显示「审核中」，不能直接出库或删除；且发现工作台的直接出库同样仅限实持 `molecular.library.cell_checkout.review` 的库管操作。

| 表 | 说明 |
|---|---|
| `molecular_cell_checkout_request` | 申请单：`request_no`（唯一）、`status`（`待审核`/`已通过`/`已驳回`）、`applicant`、`applied_on`、`item_count`、`reviewer`、`reviewed_at`、`review_note`、`qc_images`（整批质控图，`[{file,name}]`，最多 1 张） |
| `molecular_cell_checkout_item` | 明细：`request_id`、`cell_bank_id`、`library_order_id`，以及建库编号、发现安排号、靶点、上机日期、小鼠品系、样品来源（显示名）、细胞类型、细胞量、管数、冻存位置、备注快照，及库管质控 `qc_result`、`qc_note`、`qc_images` |

## 5. 文件与存储

### 5.1 存储表与物理路径

物理文件保存在 `{REPOSITORY_ROOT}/uploads/` 下。上传时先写入 `library_results/.tmp/` 临时文件并执行 DRM 解密（若启用），再按实际落盘内容计算 `byte_size` 与 `sha256`。

结果文件、整包、质控图和入库图下载时对临时副本做 DRM 加密校验，不改变库存原件和哈希。页面预览和缩略图与下载分开，预览内容不用于下载。

| 表 / 对象 | 唯一约束与外键 | 物理路径（相对 `uploads/`） | 说明 |
|---|---|---|---|
| `molecular_library_result_package` | `signature` 唯一；`owner_order_id` 外键关联 `molecular_library_order.id` | `library_results/sequencing/{YYYY}/{MM}/{包名}--{signature前8位}/` | 测序结果归档包；记录 `original_name`、`signature`、`storage_prefix`、`owner_order_id` |
| `molecular_library_result_file`（包内文件） | `package_id` 外键关联 `molecular_library_result_package.id` | `library_results/sequencing/{YYYY}/{MM}/{包名}--{signature前8位}/{包内相对路径}` | 保留包内原始目录结构，不跨包去重 |
| `molecular_library_result_file`（包外胶图） | `dedupe_key`（`gel:<sha256>`）唯一 | `library_results/gels/{YYYY}/{MM}/{sha256}{ext}` | 包外图片（`.jpg`/`.jpeg`/`.png`/`.bmp`/`.webp`/`.gif`）按内容哈希去重复用 |
| `molecular_library_result_file`（包外其他单文件） | 无 `package_id`、无 `dedupe_key` | `library_results/others/{YYYY}/{library_order_id}/{文件名}` | 包外 `.ab1`/`.abi`/`.seq` 及质检页上传的其他单文件 |
| `molecular_library_result_link` | `(file_id, order_id)` 唯一；外键关联文件与工单 | 引用 `molecular_library_result_file.storage_path` | 工单级文件视图：存 `original_name`、`is_final_qc`、`qc_regions`、`sequence_status`、`sequence_target` |

- **大小与数量限制**：单文件不超过 `50MB`（`MAX_FILE_BYTES`），单次上传最多 `990` 个文件（`MAX_UPLOAD_FILES`，留余量给框架“一次请求最多 1000 个文件 / 1000 个字段”的默认上限）且总大小不超过 `500MB`（`MAX_BATCH_BYTES`）。
- **文件类型推导（`result_kind`）**：按 `original_name` 扩展名实时计算——图片为 `胶图`；`.ab1`/`.abi`/`.seq`/`.clc`/`.fasta`/`.fa` 为 `引物质检文件`；`.xlsx`/`.xls`/`.csv`/`.ppt`/`.pptx` 为 `PCR检测报告`；其余为 `其他`。

### 5.2 拆包、匹配与删除规则

- **目录拆包与 `.zip` 展开**：路径中含 `测序结果`、`测序合格结果`、`完成` 标记目录时，以其上一层目录为一包（标记目录在最外层时以自身为一包）；无标记目录时，每个顶层文件夹为一包；无文件夹层级的文件为零散文件。`.zip` 在前端解压（过滤 `__MACOSX`、`.DS_Store`、`Thumbs.db`），若无唯一顶层目录或唯一顶层目录即标记目录，自动补一层压缩包名目录后按同一规则拆包。
- **包指纹与只增不改**：`signature` 由首次建包时的规范化包名与排序后的 `(包内相对路径, sha256, byte_size)` 生成。同名文件夹重传时，若原包全部文件在重传内容中路径与 `sha256` 均一致，则沿用原包（不改 `signature`）并仅追加新文件；若原包任一文件缺失或内容变化，则另存新包。
- **建库编号识别与关联**：
  - **测序文件（`.ab1`/`.abi`/`.seq`）**：包内 `拼接结果`、`去载体序列` 子目录中的文件仅归档，不参与匹配；其余测序文件去掉开头可选链字母 `H`/`K`/`L` 后，按工单已填 `library_code` 做最长前缀匹配（编号后须为结尾或分隔符 `-_()（）. `），唯一匹配工单时建立 `molecular_library_result_link` 并执行引物核对。
  - **包外胶图**：识别文件名中所有形如 `[HKL]?[NLCXD]\d+`（前无紧邻字母/数字）的建库编号（去掉链前缀），可同时关联多个唯一匹配的工单；包内图片仅作为随包文件保存，不识别为胶图。
  - **入口差异**：列表批量上传的测序包可跨工单关联，无任何文件唯一匹配工单的包或零散非图片/非测序文件直接跳过；质检页上传的测序包在 `owner_order_id` 为空时认领归属当前工单，且仅关联属于当前工单的测序文件（若包已归属其他工单且无文件匹配当前工单则拒绝）；质检页上传的零散文件仅挂当前工单（明确含其他工单编号时拒绝，无建库编号的普通文件保留在当前工单）。
- **最终标记与删除**：
  - 同一工单内同名文件（忽略大小写）最多一份 `is_final_qc = true`，设置新最终文件时自动取消同名其余文件的最终标记。
  - 删除工单文件关联（传 `link_id`）：仅解除当前工单关联；包内文件仍留在包中，包外文件在无其他工单引用时同步删除物理记录与磁盘文件。
  - 测序包预览内删除文件（传 `file_id` + `order_id`）：解除该文件与所有工单的关联，并删除物理记录与磁盘文件。
  - 移除测序包（传 `package_id` + `order_id`）：解除当前工单对该包内文件的关联及 `owner_order_id` 归属；当该包无任何工单关联且 `owner_order_id` 为空时，删除包记录、包内文件记录及磁盘目录。

## 6. 跨模块联动

发现工作台行操作「交接」（`LibraryHandoffDialog.vue`）调用 `GET /by-discovery` 与 `POST /handoff` 批量创建建库工单（`已完成`、`已取消` 的发现安排不可交接）：

- **工艺矩阵与预选**：
  - `达普` 行：单细胞孔板（`dapu_plate`）、混管 H/K/L（`dapu_tube`，交接弹窗显示为「打管加 Barcode」）、混管 Barcode（`dapu_tube`，交接弹窗显示为「打管」）。这三个按钮只有筛选方式含「达普」时可选，只标 NGS 时不可选；
  - `Beacon` 行：单细胞孔板（`beacon`）、Beacon+达普打板（`beacon_dapu`，与两侧单独的单细胞孔板互斥）；
  - `噬菌体` 行：噬菌体展示（`direct`）、噬菌体测序（`phage_ngs`，默认 `phage_panning`）；
  - `NGS` 行：眼眶血（`retro_orbital_blood`）、其他外周血（`other_blood`）、浆细胞 Nano（`plasma_ngs` + `spleen_grind` + `nano`）、浆细胞 Lite（`plasma_ngs` + `spleen_grind` + `lite`）、浆细胞直测（`pooled_barcode` + `plasma_direct`，样品类型按品系推导）、全细胞直测（`pooled_barcode` + `whole_cell_direct`，样品类型按品系推导）、外来样品（`pooled_barcode` + `external_sample`，样品类型按品系推导）。
  - 发现安排已填 `screening_methods` 时仅开放对应行（`Beacon+达普打板` 需同时标 `达普` 与 `Beacon`），未填时四行均可选。当对应 `build_type` 尚无非取消工单时：同时含 `Beacon` 与 `达普` 预选 `Beacon+达普打板`，仅含 `Beacon` 预选 `Beacon` 单细胞孔板，含 `噬菌体` 预选 `噬菌体展示`，其余不预选。
- **字段携带与品系推导样品类型**：
  - 新工单写入 `source_discovery_id = discovery_id`，并携带发现安排的 `project_code → source_project_code`、`study_type`、`target_name`、`target_codes`、`pm`、`mouse_strain`、`priority`；不复制发现台负责人和归类鼠型。
  - **首个品系推导 `sample_type`**（交接与工单编辑共用，噬菌体 NGS 除外）：`mouse_strain` 按预设品系在前、自填在后以顿号拼接；未显式指定 `sample_type` 时，仅根据拼接后的**第一个**品系推导。噬菌体 NGS 不按品系改样品类型，发现台交接也不给它带这个默认。样品权限新建噬菌体 NGS 时，没传实验类型写成 `抗体发现`，没传样品类型写成 `phage_plasmid`（噬菌体质粒）；全量新建不写这两个默认。
    - `RL`、`RLB/C`、`RLSJL`、`RLKO`、`RLCKO`、`RLDF` → `lite`（`Lite`）；
    - `RN`、`RNKO`、`RNVR`、`RNVM`、`RNVMKO`、`RNDF` → `nano`（`Nano`）；
    - 其余品系（如 `RM`、`RMB/C`、`RMSJL`、`RMKO`、`RMCKO` 及自填项）不自动推导或覆盖已有 `sample_type`。手动修改 `sample_type` 不会反向改动 `mouse_strain`。
  - **上机日期与细胞数**：`plate_single_cell`、`pooled_bcr`、`pooled_barcode`、`phage_display` 四类交接时必须先在发现台填写 `harvest_date`（剖鼠日期），交接后写入 `instrument_on`；混管 Barcode 里只有外来样品 `external_sample` 不卡剖鼠日期，有日期仍写入 `instrument_on`。`plasma_ngs` 有 `harvest_date` 时亦写入 `instrument_on`，无日期不阻断交接。`plate_single_cell`、`pooled_bcr`、`pooled_barcode`、`plasma_ngs`、`peripheral_blood_bcr` 自动复制 `positive_cell_count`；`items` 单项可传 `positive_cell_count` 覆盖来源值，支持同一 `build_type + sample_source` 按组分行一次建多单（交接弹窗选中达普「打管」或「打管加 Barcode」且来源 `positive_cell_count` 有一行及以上时，显示「按组分行下单」供勾选和编辑，提交按勾选组各带该组阳性细胞数（一行也走勾选组，不掉进不按组拆的提交）；没有行时不显示、不按组拆）。`plate_single_cell` 按行复制发现台 `plate_nos`（一行一个板号，行内原样），其余类型不带板号。`plate_single_cell` 把发现台 `mouse_nos` 原样写入工单鼠号（保留换行，超过 1000 字截断），不写入备注和分组名；其余建库类型不写 `mouse_nos`。已有孔板工单不回填。`phage_display` 不复制发现台阳性细胞数；有全细胞冻存组时按组把 `cell_count` 写入 `positive_cell_count`，备注整段写入 `group_name`，`remark` 同样保留整段，不按「 / 」拆分。没有全细胞组不阻断交接，这一列留空。请求没带组别且只有一组全细胞时，用这一组的 `cell_count`，不写分组名；两组及以上没选组则留空不猜；请求里已经带了全细胞数量的不覆盖。浆细胞量只写入浆细胞 NGS，不写入达普打管、浆细胞直测或全细胞直测的阳性细胞数。全细胞直测也不把全细胞冻存量写入阳性细胞数。浆细胞 Nano、Lite、浆细胞直测和全细胞直测交接把冻存备注整段写入分组名，不拆斜杠；备注仍写原来那整段。没有冻存备注时分组名留空，不拿鼠号或组别占位去填。混管 H/K/L 和达普打管不拿冻存备注填分组名。混管 H/K/L 交接写入的阳性细胞数若含全角冒号，按阳性细胞数字段那条按行拆成分组名和细胞数，发现台原文不改。旧单不回填。按单一 `build_type` 导出时，`plasma_ngs` 的该列表头为浆细胞数量，`phage_display` 为全细胞数量；未筛选类型或多种类型混导时表头仍为阳性细胞数。
- **发现状态推进与删除保护**：
  - 交接创建包含 `phage_display` 且发现安排处于 `规划中`、`待冲击`、`待剖鼠`、`待建库` 时，发现状态优先推进为 `待噬菌体`。否则，这一批全部是单细胞孔板且样品来源为 Beacon、达普打板或 Beacon+达普打板（弹窗提示「Beacon与达普同时打板」），并且处于 `规划中`、`待冲击`、`待剖鼠` 时，推进为 `单细胞`。同一批里还有别的工艺，或当前已是 `待建库`、`待噬菌体`、`单细胞`、`待测序`、`已完成`、`已取消`，都不改成单细胞，也不批量改旧行；早期状态的其余交接仍推进为 `待建库`。发现状态多选时用英文逗号按选项顺序拼接，交接只替换上面这些早期状态，其它选中状态留着；带了 `待测序`、`已完成` 或 `已取消` 则不改。整段仍是单个状态时按上面整段推进。文库构建完成不会自动将发现安排推进为 `待测序`。
  - 只要 `molecular_library_order` 中存在 `source_discovery_id = discovery_id` 的工单（含 `已取消`），发现工作台即禁止删除该发现安排，需先删除关联的建库工单。

单细胞孔板工单向下游交接到转染与表达（未取消即可，不要求质检结论；一条只交接一次），字段携带见 [转染与表达](./transfection.md) §4。其余测序类工单（未取消即可）向下游交接到 NGS测序，一条文库可以交接多次，字段携带见 [NGS测序](../discovery/ngs.md)。六种带分组名的工艺把 `group_name` 整段带到测序单分组名；单细胞孔板和外周血不带。

## 7. 接口

引物库 `/api/molecular-cell/library-orders/catalog/*` 接口见 [引物库](./primer-library.md)。

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| `GET` | `/api/molecular-cell/library-orders/options` | `molecular.page.library` 或 `molecular.page.library_detail` | 获取状态、优先级、质检结论、细胞类型、小鼠品系及本表已有人员选项 |
| `GET` | `/api/molecular-cell/library-orders/recorded_targets` | `molecular.page.library` | 远程搜索本表已录入靶点（`keyword`、`limit` 默认 50、上限 200） |
| `POST` | `/api/molecular-cell/library-orders/list` | `molecular.page.library` | 分页查询工单列表与建库类型统计（`stats`） |
| `POST` | `/api/molecular-cell/library-orders/column_values` | `molecular.page.library` | 获取表头筛选菜单候选值 |
| `GET` | `/api/molecular-cell/library-orders/by-discovery` | `discovery.workbench.edit` 或 `molecular.library.edit` | 按 `discovery_workbench_id` 或 `discovery_id` 查询发现交接预览、已有建库工单及预选建议 |
| `POST` | `/api/molecular-cell/library-orders/save` | `molecular.library.edit`（有 `id` 且仅改 `qc_result`、`qc_owner`、`qc_on`、`qc_note` 时也接受 `molecular.library.file.manage`） | 单条新建或更新工单（取消工单亦通过本接口更新 `status`） |
| `POST` | `/api/molecular-cell/library-orders/batch_save` | `molecular.library.edit`（每条均仅改上述 4 个质检字段时也接受 `molecular.library.file.manage`） | 批量事务更新已有工单（单次最多 500 条，任一条失败整批回滚） |
| `POST` | `/api/molecular-cell/library-orders/upload_info` | `molecular.library.edit` | 按靶点和建库编号批量补已有工单的位置、浓度、片段、库批次号和建库备注。只写填了字的格子，不新建，不改状态和完成日期。对不上的行跳过，不整批回滚。一次最多 500 行 |
| `POST` | `/api/molecular-cell/library-orders/export_list` | `molecular.page.library` | 按当前筛选与排序导出工单 Excel |
| `POST` | `/api/molecular-cell/library-orders/handoff` | `discovery.workbench.edit` 或 `molecular.library.edit` | 从发现工作台交接批量创建建库工单并更新发现状态 |
| `POST` | `/api/molecular-cell/library-orders/delete` | `molecular.library.manage` | 删除工单并清理无其他工单引用的独占质检文件与测序包（已交接为转染/NGS 或存在待审核出库申请的不能删除） |
| `POST` | `/api/molecular-cell/library-orders/inbound` | `molecular.library.edit` | 勾选工单一键入库，写入库位置和 NGS 入库记录，状态仍是待入库，不写成已完成 |
| `POST` | `/api/molecular-cell/library-orders/handoff_phage` | `molecular.library.manage` 或 `molecular.library.manage_type.phage_display`，限管理范围 | 传一张展示工单的 `id`。来源项目编号和靶点均非空且与噬菌体来源、靶点一致时，按已有工单关联或唯一来源定位，将建库编号、有效库容、完成日期写入独立明细。同一工单重交更新原明细。已取消、未匹配或来源不唯一且无关联时拒绝，不创建主记录 |
| `POST` | `/api/molecular-cell/library-orders/handoff_ngs` | `molecular.library.manage` | 勾选后一键交到 NGS测序。噬菌体展示跳过并说明下游还没开通。其余类型没有库位置的跳过。噬菌体 NGS 仍交进噬菌体库 |
| `POST` | `/api/molecular-cell/library-orders/inbound_records` | `molecular.library_inbound.view`、`molecular.library_inbound.manage`、总管理或超级管理员 | 查询权限范围内的 NGS 入库记录，按入库日期分界，含原有位置。入库管理人在这一页还能看到混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite，以及浆细胞样品类型空着或不是 Nano/Lite 的记录 |
| `GET` | `/api/molecular-cell/library-orders/inbound_images/{image_id}` | 同 `inbound_records` | 查看附图，仍须本次入库中有查看范围内的工单。入库管理人对上面这四类和浆细胞其它样品同样可看 |
| `POST` | `/api/molecular-cell/library-orders/inbound_images` | 实持 `molecular.library_inbound.manage` 或 `molecular.total_admin` | 上传入库图片，不限当天。库批次号那一行上传成功才把对上的、还没交接的待入库工单改为待交接，入库管理人操作这四类时同样改；表头补传不改状态，删图片不退回 |
| `POST` | `/api/molecular-cell/library-orders/inbound_image_delete` | 实持 `molecular.library_inbound.manage` 或 `molecular.total_admin` | 按图片 id 只删这一张入库图片和它自己的文件。不删入库批次、不删入库行、不清库位置、不改工单状态；删掉某库批次最后一张图也不把待交接退回待入库 |
| `POST` | `/api/molecular-cell/library-orders/inbound_delete` | 实持 `molecular.library_inbound.manage` 或 `molecular.total_admin` | 删除一整批或一行入库记录，入库管理人可删这四类和浆细胞其它样品。待入库、已完成或待交接且未交接的工单回到待入库并清空库位置（混管 H/K/L 一键入库自动写入的分链 `library_location` 一并清空，不回落成原有位置）；已交接或已取消不删 |
| `POST` | `/api/molecular-cell/library-orders/cell_checkout/candidates` | `molecular.library.edit` | 按 `order_ids` 或 `filters`（须含建库编号）列出可出库冻存记录；仅 `molecular.library.cell_checkout.review` 或超级管理员可看到冻存位置 |
| `POST` | `/api/molecular-cell/library-orders/cell_checkout/submit` | `molecular.library.edit` | 同上选择条件加 `cell_bank_ids`，生成一张待审核申请单；返回明细的冻存位置权限同候选 |
| `GET` / `POST` | `/api/molecular-cell/library-orders/cell_checkout/list` | `molecular.cell_checkout.view`、`molecular.library.cell_checkout.review`、`molecular.cell_checkout.manage`、总管理或超级管理员 | 按 `status` 列出申请单及明细（含质控结论、说明与图片列表）。传 `page` 或 `limit` 时按筛选结果分页，默认每页 50 张，最多 200 张；两者都不传时兼容旧调用，只返回最近 200 张。冻存位置只向超级管理员或实持细胞审核码的人下发 |
| `POST` | `/api/molecular-cell/library-orders/cell_checkout/export` | 与列表相同 | 只导出勾中的申请单，一张表，单和单之间空一行。冻存位置列权限同列表 |
| `POST` | `/api/molecular-cell/library-orders/cell_checkout/review` | 须实持 `molecular.library.cell_checkout.review` | `id`、`approve`、`note`：通过（写出库）或驳回 |
| `POST` | `/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc` | `molecular.library.cell_checkout.review` | 保存单条出库明细的库管质控结论（`合格`/`不合格`/清空）与说明 |
| `POST` | `/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images` | `molecular.library.cell_checkout.review` | 上传单条出库明细的另附图（最多 12 张，不是必填） |
| `DELETE` | `/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images/{file_name}` | `molecular.library.cell_checkout.review` | 删除单条出库明细的指定质控图片 |
| `GET` | `/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images/{file_name}` | 与列表相同 | 读取出库明细的质控图片供预览 |
| `POST` | `/api/molecular-cell/library-orders/cell_checkout/requests/{request_id}/qc_images` | `molecular.library.cell_checkout.review` | 上传申请单整批质控图（只留 1 张，再上传替换旧图） |
| `DELETE` | `/api/molecular-cell/library-orders/cell_checkout/requests/{request_id}/qc_images/{file_name}` | `molecular.library.cell_checkout.review` | 删除申请单整批质控图 |
| `GET` | `/api/molecular-cell/library-orders/cell_checkout/requests/{request_id}/qc_images/{file_name}` | 与列表相同 | 读取申请单整批质控图供预览 |
| `POST` | `/api/molecular-cell/library-orders/files/list` | `molecular.page.library_detail` | 查询指定 `order_id` 的工单信息、已配置引物序列、质检文件及测序包（打开时自动按最新规则重核序列） |
| `POST` | `/api/molecular-cell/library-orders/files/upload_batch` | `molecular.library.file.manage` | 批量上传文件或测序包（`order_id` 可选：传则挂当前工单，不传则按预检跨工单关联） |
| `POST` | `/api/molecular-cell/library-orders/files/preflight` | `molecular.library.file.manage` | 列表批量上传前的无状态路径与建库编号预检 |
| `POST` | `/api/molecular-cell/library-orders/files/delete` | `molecular.library.file.manage` | 删除工单文件关联（`link_id`）、测序包内物理文件（`file_id` + `order_id`）或移除测序包（`package_id` + `order_id`） |
| `POST` | `/api/molecular-cell/library-orders/files/update` | `molecular.library.file.manage` | 更新工单文件显示名（`original_name`，保持扩展名）、最终质检标记（`is_final_qc`）或胶图框选区域（`qc_regions`） |
| `GET` | `/api/molecular-cell/library-orders/files/download` | `molecular.page.library_detail` | 按 `id`（关联 ID）或 `file_id`（包内物理文件 ID）下载文件、获取图片缩略图（`thumb=true`）、在线预览（`preview=true`）或解析 ABI/AB1 峰图 JSON |
