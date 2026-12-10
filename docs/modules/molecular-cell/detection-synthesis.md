# 分子与细胞 · 检测与合成

> PCR 转染点交接后单独的一步。结题只结束这张检测单；交接在合成与验证新建工单，订单号用检测单号。侧栏未读只给 `molecular.detection_synthesis.manage` 和总管理杨静（工号 BJ1404），打开列表不清，0 不显示。相关：[转染与表达](./transfection.md) · [合成与验证](../discovery/synthesis-progress.md) · [发现工作台](../discovery/workbench.md)

## 1. 入口与权限

| 项目 | 值 |
|---|---|
| 页面路由 | `/molecular-cell/detection-synthesis`（`DetectionSynthesisList.vue`，菜单在转染与表达后面） |
| 一级菜单开关 | `menu.molecular_cell` |
| 页面菜单开关 | `menu.molecular_cell.detection_synthesis` |
| 接口前缀 | `/api/molecular-cell/detection-synthesis` |

| 权限码 | 类型 | 允许的操作 |
|---|---|---|
| `molecular.page.detection_synthesis` | `page` | 打开页面、查询列表、下载测序文件、查看产物实验详情并下载 ELISA / FACS 结果 |
| `molecular.detection_synthesis.edit` | `action` | 手填种属、合成亚型、项目缩写、备注、序列分析人；上传和删除测序文件；手填产物实验详情并上传结果。也能改进度 |
| `molecular.detection_synthesis.manage` | `action` | 送测日期、合成日期、结题、交接、删除整张检测单。只登记，不进角色包，不在这里授予 |
| `molecular.detection_synthesis.status_edit` | `action` | 只改进度 `source_status`。不进任何角色或权限包，个人特批另开。不能改其他字段，不能结题、交接、删除整张检测单、上传或删除文件 |

这个状态码只登记在权限点里，不写进角色和权限包。

删除整张检测单、结题、交接和开始日期用 `molecular.detection_synthesis.manage`。总管理杨静（工号 BJ1404）也能点。编辑码不够。测序文件的删除仍用编辑码。

已经有 `molecular.page.transfection` 的权限包加上页面码，已经有 `molecular.transfection.edit` 的权限包加上编辑码。

## 2. 什么时候建单

只有 PCR 转染点「交接」才建检测单。保存、批量保存、只填完成日期都不建。交接时转染单状态改为 `已完成`；完成日期空着会先补上，再按下面的条件建单：`transfection_type` 为 `PCR转染`、`finished_on` 有值、状态不是 `已取消`。质粒转染不建。同一张 PCR 只建一次，已有就不覆盖手填字段，也不改已经抄来的字段。之后转染单再改，不回写检测单；检测单也不改转染单的状态和 `updated_at`。

建单时抄一次：项目编号、靶点名称和编号、转染类型（固定 `PCR转染`）、上机日期、PM、鼠型。进度写在已有列 `source_status`，新建固定为「待检测」，不抄 PCR 当时的状态。有整页编辑或状态码的人可以改成「检测中」「检测完成」「已送测」或「可合成」。只有状态码时，保存里再带别的字段就拒绝，原来的值不动。不改 PCR 转染自己的状态，也不批量改已经建好的检测单。结题状态是另一列 `status`（进行中 / 结题 / 已合成；旧的已结题还留着），和这条进度分开。板号从这张 PCR 的 `pcr_rows` 里有字的 `plate_no` 按出现顺序去重拼出来，记在检测单的 `plate_nos`。来源发现 ID 从文库单 `molecular_library_order.source_discovery_id` 抄（`source_library_order_id` = `library_order_id`）。详情和列表都能点，记到发现工作台后打开。文库没有这个 ID 就空着。

列表顶部五格。进行中、结题、已合成、已结题仍按结题状态 `status` 计数和筛选，再点一次取消。可合成只数、只筛进度 `source_status` 为可合成的行；其余还是进行中、但进度不是可合成的单不进这一格。点回进行中仍是还没结题的单。点其中一格不改变另一格的数字。

列表有工作台视图和 Excel 视图。工作台表是大号表（`size="large"`、`list-data-table`），表头浅底加粗。进度仍是原来的彩色编辑：检测中和已送测蓝色，待检测橙色，检测完成和可合成绿色，其余灰色，仍可点选。结题状态是只读彩色标签：进行中蓝色，结题和已结题绿色，已合成橙色，其余灰色。顶部统计格口径不变。Excel 表尺寸不变，结题列同样是彩色标签，后面仍带结论文字。点项目编号只打开板号抽屉，内容是来源 PCR 转染单的 `pcr_rows`（板号、重链、轻链、数量），和转染页展开区同一套表格，只读，不回写，也不给检测单加列。点靶点打开产物实验详情，数据写在这张检测单上，不读效价表，也不写效价表。操作列是结题和交接。点这一行其他格子打开右侧抽屉，里面同样是结题、交接和测序文件。Excel 按同样的列做表格，板号、重链、轻链、数量不拆成单元格来改。列表接口把来源 PCR 的 `pcr_rows` 附在检测单上返回，另外带出转染单上的送测转码、工单批次、合成个数，只给交接弹窗预填。来源后来改了板号行，下次列表读到新的，检测单自己的 `plate_nos` 不跟着改。

单号 `DET-YYMMDD-XXXXXX`。

## 3. 点靶点：产物实验详情

全部手填，挂在当前检测单下。不从效价检测读历史，也不把这里的内容写进效价。

- **产物检测靶标**可多行。列：名称、类型、种属、批次、代次、细胞量、货号、来源。表 `molecular_detection_target`。
- **阳性对照**可多行。列：名称、货号批次、来源、浓度。表 `molecular_detection_control`。
- **ELISA**：多板用页签。每板手填二维码编号、免疫阶段、八行稀释度。新建板的稀释度先写成 100、500、2500、12500、62500、312500、1562500，最后一行空着，可以改。上传 Excel（xlsx、xls、csv）后按表里的吸光度做 8×12 预览，空孔留空。认不出吸光度时文件仍保存，可以下载原文件。不生成二维码。表 `molecular_detection_elisa`。
- **FACS**：上传结果文件后查看和下载。图片可在页里看，其他文件下载。不排效价那种板。表 `molecular_detection_facs_file`。接受 xlsx、xls、csv、png、jpg、jpeg、gif、webp、pdf、tif、tiff、fcs。

保存靶标和阳性对照时按当前表格整表重写。ELISA 板按编号保留，去掉的板连同 Excel 一起删。有编辑权限的人才能改，只读的人可以打开和下载。

## 4. 手填和文件

种属、合成亚型、项目缩写只在这一页改，可空，最长 64。进度 `source_status` 也在这一页改，只能是待检测、检测中、检测完成、已送测、可合成。送测日期 `test_sent_on`、合成日期 `synthesis_on`、备注 `remark` 可空，不回填。日期只收 `YYYY-MM-DD`，空着存空。备注最长 1000，换行保留，超长拒绝且不改原来的值。只改这三列不改进度，也不改结题状态。交接新建检测单时这三列留空，结题和交接也不写这三列。序列分析人 `sequence_analyst` 在备注后面，列表、Excel 和抽屉都能看到。有整页编辑码才能改，保存只带这一格，没带上的列保持原值。空着或只有空白存 NULL。最长 64，超长拒绝且不改原来的值。不回填。交接新建时留空，结题和交接也不写这一格。只有状态码的人改不了这一格。

列表上送测日期、合成日期各有一个「开始」。点开始把该列写成当天（北京时间），已经有日期再点仍写成当天。没有整页编辑码的人看不到这个按钮。备注有整页编辑码才能改，没有的人只读。序列分析人紧挨备注右边，规则一样。

测序文件可以上传 zip，也可以直接上传单个文件。zip 只接受未加密的普通 zip（存储或 deflate）。按后缀认类型：`abi`（`.ab1` `.abi`）、`fast`（`.fastq` `.fq` `.fasta` `.fa` `.fast`）、`table`（`.xlsx` `.xls` `.csv`）、`clc`（`.clc`），其他后缀写 `other`。单个文件同样认这四种，认不出写 `other`。不解析文件内容，也不在页里打开文件内容，下载就是查看。压缩包本身和包内每个文件各占 `molecular_detection_file` 一行：压缩包 `file_kind=zip`。目录、`__MACOSX`、`.` 开头的杂项跳过。同名（只看文件名）拒绝。空文件拒绝。再传一份另记一行，上一份留着。删压缩包会连这一包里列出的文件一起删；单独删某个文件只删那一行。压缩包外面只显示一行：名字旁边一个下载按钮，下的是这一整个 zip，有页面权限就能下，不要求编辑码。点压缩包名字打开预览，预览里列出包内文件，每个文件可以单独下载。外面不再铺包内文件。不是 zip 的单个上传文件仍在外面单独下载。删除压缩包留在外面这一行，仍只给能编辑的人。预览里能编辑的人仍可删除单个包内文件，只删那一行。文件放在现有上传目录 `uploads/detection_synthesis/` 下。

## 5. 结题和交接

结题和交接都要整页编辑码。只有状态码的人不能点。页面上的文案是「结题」和「交接」，不再放「直接结题」。删除另按下面的人放行。

- **结题**：检测单 `status` 改成 `结题`。不写结题方式，不建转染单，不建合成单，不改转染单。已经是 `结题` 再点拒绝。旧的 `已结题` 不改写成 `结题`，再点也拒绝，状态和 `updated_at` 都不动。已经交接过的再点结题也拒绝。
- **删除**：操作列在结题、交接旁边。点之前确认：只删这一张检测单，不删来源转染单，也不改转染状态。模块管理人和总管理杨静才渲染按钮。删掉 `molecular_detection_order` 这一行，以及它的测序文件、FACS 文件、ELISA、靶标、阳性对照。磁盘上这几份文件一并去掉。不改 `molecular_transfection_order`，也不删已经交出去的合成单。
- **交接**：先弹出页面，送测转码、合成个数、工单批次必填。弹窗可以带出对应 PCR 转染单上已有的值，以提交的为准；空着或个数不是正整数就拒绝，不建单。然后在合成与验证新建一张 `常规合成`。不建质粒转染单，不调用转染的 `handoff_to_synthesis`。订单号写检测单号 `DET-`，避免和转染交接出去的 `TRF-` 撞号。从对应 PCR 转染单抄 `project_code`、`study_type`、`pm`、`target_name`、`target_codes`、`target_type`、`mouse_strain`、`priority`。供应方式用转染单上的，空着写 `内部转染`。送测转码、合成个数、工单批次用弹窗里的，不再按板号行数或 1 去兜。不因为没导入蛋白拦住。合成日期、发货日期留空。交完检测单 `status` 改成 `已合成`，结题方式 `合成质粒`，记下合成单号。不改转染单状态，不改转染单的 `updated_at`。已经交接过的再点拒绝，不建第二张。已经结题或旧的已结题也不能再交接。

合成单状态仍按合成与验证现有规则推导，不另写状态。有订单号时是 `合成中`；供应方式不是合成到货、即使还没有订单号，也会是 `合成中`。这里始终写入订单号 `DET-`，所以这张单是 `合成中`。合成到货但已经有订单号时，现有推导同样是 `合成中`。

## 6. 接口

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| `POST` | `/list` | 页面 | 分页列表。每行附带只读 `pcr_rows`，以及转染单上的 `source_synthesis_code`、`source_batch_label`、`source_synthetic_count`。`keyword` 搜单号、项目、靶点、PM、来源发现 ID、转染单号；`status` 为 `进行中`、`结题`、`已合成` 或 `已结题`。`source_status` 只接受 `可合成`，按进度筛，不把其余进行中算进来。统计四格仍按 `status` 计，另给 `可合成` 的条数；点某一格时另一格的数字不跟着缩 |
| `POST` | `/save` | 编辑或状态码 | 整页编辑可写种属、合成亚型、项目缩写、送测日期、合成日期、备注、序列分析人，以及进度 `source_status`。只有状态码时请求里必须只带 `source_status`，再带别的可写字段就拒绝。请求里没带的字段保持原值。序列分析人空着存 NULL，最长 64，超长拒绝且不改原来的值 |
| `POST` | `/stamp` | 编辑 | 字段 `field` 为 `test_sent_on` 或 `synthesis_on`，写成当天。已有日期再点仍写成当天，不改进度和结题状态 |
| `POST` | `/conclude` | 编辑 | 结题，状态改成 `结题` |
| `POST` | `/handoff_plasmid` | 编辑 | 交接。必填 `synthesis_code`、`synthetic_count`、`batch_label` |
| `POST` | `/delete` | `molecular.detection_synthesis.manage` | 删除这一张检测单和子表。不删来源转染单，不改转染状态 |
| `POST` | `/files/upload` | 编辑 | 表单字段 `order_id`、`file`（一个 zip 或单个文件） |
| `POST` | `/files/delete` | 编辑 | 按文件 ID 删除 |
| `GET` | `/files/{file_id}` | 页面 | 下载测序文件 |
| `POST` | `/product` | 页面 | 当前检测单的产物实验详情 |
| `POST` | `/product/save` | 编辑 | 保存靶标、阳性对照和 ELISA 板信息 |
| `POST` | `/product/elisa/upload` | 编辑 | 表单字段 `plate_id`、`file` |
| `POST` | `/product/elisa/clear` | 编辑 | 去掉某一板的 Excel，板还在 |
| `GET` | `/product/elisa/{plate_id}/file` | 页面 | 下载 ELISA Excel |
| `POST` | `/product/facs/upload` | 编辑 | 表单字段 `order_id`、`file` |
| `POST` | `/product/facs/delete` | 编辑 | 删除一个 FACS 结果文件 |
| `GET` | `/product/facs/{file_id}` | 页面 | 下载 FACS 结果 |
