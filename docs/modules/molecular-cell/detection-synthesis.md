# 分子与细胞 · 检测与合成

> PCR 转染点交接后单独的一步。直接结题只结束这张检测单；合成质粒在合成与验证新建工单，订单号用检测单号。相关：[转染与表达](./transfection.md) · [合成与验证](../discovery/synthesis-progress.md) · [发现工作台](../discovery/workbench.md)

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
| `molecular.detection_synthesis.edit` | `action` | 手填种属、合成亚型、项目缩写、送测日期、合成日期、备注；上传和删除测序文件；直接结题；合成质粒；手填产物实验详情并上传结果 |

已经有 `molecular.page.transfection` 的权限包加上页面码，已经有 `molecular.transfection.edit` 的权限包加上编辑码。

## 2. 什么时候建单

只有 PCR 转染点「交接」才建检测单。保存、批量保存、只填完成日期都不建。交接时转染单状态改为 `已完成`；完成日期空着会先补上，再按下面的条件建单：`transfection_type` 为 `PCR转染`、`finished_on` 有值、状态不是 `已取消`。质粒转染不建。同一张 PCR 只建一次，已有就不覆盖手填字段，也不改已经抄来的字段。之后转染单再改，不回写检测单；检测单也不改转染单的状态和 `updated_at`。

建单时抄一次：项目编号、靶点名称和编号、转染类型（固定 `PCR转染`）、上机日期、PM、鼠型。进度写在已有列 `source_status`，新建固定为「待检测」，不抄 PCR 当时的状态。有编辑权限的人可以改成「检测中」「检测完成」「已送测」或「可合成」。不改 PCR 转染自己的状态，也不批量改已经建好的检测单。结题仍是 `status`（进行中 / 已结题），和这条进度分开。板号从这张 PCR 的 `pcr_rows` 里有字的 `plate_no` 按出现顺序去重拼出来，记在检测单的 `plate_nos`。来源发现 ID 从文库单 `molecular_library_order.source_discovery_id` 抄（`source_library_order_id` = `library_order_id`）。详情和列表都能点，记到发现工作台后打开。文库没有这个 ID 就空着。

列表有工作台视图和 Excel 视图。点项目编号只打开板号抽屉，内容是来源 PCR 转染单的 `pcr_rows`（板号、重链、轻链、数量），和转染页展开区同一套表格，只读，不回写，也不给检测单加列。点靶点打开产物实验详情，数据写在这张检测单上，不读效价表，也不写效价表。点这一行其他格子打开右侧抽屉：直接结题、合成质粒、测序文件。Excel 按同样的列做表格，板号、重链、轻链、数量不拆成单元格来改。列表接口把来源 PCR 的 `pcr_rows` 附在检测单上返回；来源后来改了板号行，下次列表读到新的，检测单自己的 `plate_nos` 不跟着改。

单号 `DET-YYMMDD-XXXXXX`。

## 3. 点靶点：产物实验详情

全部手填，挂在当前检测单下。不从效价检测读历史，也不把这里的内容写进效价。

- **产物检测靶标**可多行。列：名称、类型、种属、批次、代次、细胞量、货号、来源。表 `molecular_detection_target`。
- **阳性对照**可多行。列：名称、货号批次、来源、浓度。表 `molecular_detection_control`。
- **ELISA**：多板用页签。每板手填二维码编号、免疫阶段、八行稀释度。新建板的稀释度先写成 100、500、2500、12500、62500、312500、1562500，最后一行空着，可以改。上传 Excel（xlsx、xls、csv）后按表里的吸光度做 8×12 预览，空孔留空。认不出吸光度时文件仍保存，可以下载原文件。不生成二维码。表 `molecular_detection_elisa`。
- **FACS**：上传结果文件后查看和下载。图片可在页里看，其他文件下载。不排效价那种板。表 `molecular_detection_facs_file`。接受 xlsx、xls、csv、png、jpg、jpeg、gif、webp、pdf、tif、tiff、fcs。

保存靶标和阳性对照时按当前表格整表重写。ELISA 板按编号保留，去掉的板连同 Excel 一起删。有编辑权限的人才能改，只读的人可以打开和下载。

## 4. 手填和文件

种属、合成亚型、项目缩写只在这一页改，可空，最长 64。进度 `source_status` 也在这一页改，只能是待检测、检测中、检测完成、已送测、可合成。送测日期 `test_sent_on`、合成日期 `synthesis_on`、备注 `remark` 可空，不回填。日期只收 `YYYY-MM-DD`，空着存空。备注最长 1000，换行保留，超长拒绝且不改原来的值。交接新建检测单时这三列留空，结题也不写这三列。页面按钮由页面做。

测序文件改成上传一个 zip，只接受未加密的普通 zip（存储或 deflate）。包里仍是这四种，按后缀认类型：`abi`（`.ab1` `.abi`）、`fast`（`.fastq` `.fq` `.fasta` `.fa` `.fast`）、`table`（`.xlsx` `.xls` `.csv`）、`clc`（`.clc`）。不解析、不预览内容，下载就是查看。压缩包本身和包内每个文件各占 `molecular_detection_file` 一行：压缩包 `file_kind=zip`，包内文件按上面的类型写。目录、`__MACOSX`、`.` 开头的杂项跳过；其他后缀整包拒绝。同名（只看文件名）拒绝。再传一个 zip 另记一行，上一包和包里的文件都留着。删压缩包会连这一包里列出的文件一起删；单独删某个文件只删那一行。文件放在现有上传目录 `uploads/detection_synthesis/` 下。

## 5. 结题

两条都可以，一张检测单只能走一条，走完状态是 `已结题`。

- **直接结题**：检测单标成已结题，结题方式 `直接结题`。不建转染单，不建合成单。
- **合成质粒**：在合成与验证新建一张 `常规合成`。不建质粒转染单，不调用转染的 `handoff_to_synthesis`。订单号写检测单号 `DET-`，避免和转染交接出去的 `TRF-` 撞号。从对应 PCR 转染单抄 `project_code`、`study_type`、`pm`、`target_name`、`target_codes`、`target_type`、`mouse_strain`、`synthesis_code`、`batch_label`、`priority`。供应方式用转染单上的，空着写 `内部转染`。合成个数：转染单有 `synthetic_count` 就用它，没有就用这张 PCR 有板号的行数，再没有写 1。不因为没导入蛋白拦住。合成日期、发货日期留空。交完检测单标已结题，结题方式 `合成质粒`，记下合成单号。不改转染单状态，不改转染单的 `updated_at`。

合成单状态仍按合成与验证现有规则推导。有订单号、没有发货日期时是 `合成中`。

## 6. 接口

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| `POST` | `/list` | 页面 | 分页列表。每行附带只读 `pcr_rows`（来源 PCR 的板号、重链、轻链、数量）。`keyword` 搜单号、项目、靶点、PM、来源发现 ID、转染单号；`status` 为 `进行中` 或 `已结题` |
| `POST` | `/save` | 编辑 | 只写种属、合成亚型、项目缩写、送测日期、合成日期、备注，以及进度 `source_status`（待检测 / 检测中 / 检测完成 / 已送测 / 可合成）。请求里没带的字段保持原值 |
| `POST` | `/conclude` | 编辑 | 直接结题 |
| `POST` | `/handoff_plasmid` | 编辑 | 合成质粒交到合成与验证 |
| `POST` | `/files/upload` | 编辑 | 表单字段 `order_id`、`file`（一个 zip） |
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
