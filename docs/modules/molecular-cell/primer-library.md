# 分子与细胞 · 引物库
> 维护引物与 Barcode 字典（含预置达普Barcode、UDP 及自建系列），供文库构建工单选配与测序读段核对。侧栏未读只给 `molecular.primer.manage` 和总管理杨静（工号 BJ1404），打开列表不清，0 不显示。相关：[文库构建](./library-construction.md) · [项目工作台共用约定](../workbench.md)

## 1. 入口与权限

列表和引物板模板均以 DRM 密文下载。模板仍由页面生成，提交系统后端加密后再保存；加密失败不会下载明文。

| 项目 | 值 |
|---|---|
| 页面路由 | `/molecular-cell/primer-library`（`PrimerLibrary.vue`；父路由 `/molecular-cell` 默认重定向至此） |
| 一级菜单开关 | `menu.molecular_cell` |
| 页面菜单开关 | `menu.molecular_cell.primer` |
| 接口前缀 | `/api/molecular-cell/library-orders/catalog` |

| 权限码 | 类型 | 允许的操作 |
|---|---|---|
| `molecular.page.primer` | `page` | 访问引物库页面；查询列表（`/list`）、表头筛选候选值（`/column_values`）、全选 ID（`/ids`）、导出 Excel（`/export`）及引物下拉选项（`/options`） |
| `molecular.primer.edit` | `action` | 单条新增与修改（`/save`）、批量改系列/改方向/启停（`/batch_update`）、Excel 批量导入（`/batch_save`）、引物板批量上传（`/plates/import`） |
| `molecular.primer.manage` | `action` | 单条删除和批量删除。只登记，不进角色包，不在这里授予 |
| `molecular.page.library`、`molecular.page.library_detail` | `page` | 在文库构建列表与质控详情页调用 `GET /catalog/options` 查询启用引物 |

## 2. 数据与编号

表：`molecular_primer_index_catalog`（唯一索引 `uk_molecular_primer_index_name (name)`）。

| 字段 | 含义 | 规则 |
|---|---|---|
| `id` | 主键 ID | 数据库自增主键 |
| `name` | 引物名称 | 必填，最长 128 字符，全局唯一 |
| `family` | 系列 | 必填，最长 32 字符；预置 `达普Barcode`（达普仪器）、`UDP`（其他仪器或步骤），支持输入新名称自建系列 |
| `direction` | 方向 | 必填，库内存储 `F`（正向）或 `R`（反向）；写入接口同时接受 `F`、`R`、`正向`、`反向` |
| `short_sequence` | 显示序列 | 必填，最长 64 字符；去除空白并转为大写，仅允许 `A`、`C`、`G`、`T`、`N`，允许不同引物重复 |
| `check_sequence`（派生） | 核对序列 | 不入库，由 `short_sequence` 取反向互补实时计算（`A↔T`、`C↔G`、`N↔N` 并反转），与测序文件读段方向一致 |
| `note` | 备注 | 可空，最长 500 字符，保留换行。只给 `molecular.primer.manage` 或总管理杨静（工号 BJ1404）。超级管理员不算管理人。有编辑权限的人看得到文字，弹窗不给输入框，保存时改了内容会拒绝。请求里没带备注不清空。导入时空备注不覆盖已有备注，写了不同内容才要管理人。内容和库里一样不算改。没有编辑码、只有管理人码时，只能改备注，不能新建，也不能改名称、序列、系列、方向和启停 |
| `active` | 状态 | 布尔值，默认 `true`（启用）；停用后不出现在 `/catalog/options` 选项中 |
| `version`、`homology_arm_1`、`homology_arm_2`、`source_file`、`source_row` | 版本、同源臂与来源信息 | 库表保留字段；页面弹窗与导入/导出不展示这些列，保存或导入未传非空值时保留库内原值 |
| `created_at`、`updated_at` | 创建与更新时间 | 数据库自动维护 |

**引用保护与停用规则**：
- 未被任何 `molecular_library_order` 引物引用字段（`h/k/l_forward/reverse_primer_id`、`i7_catalog_id`、`i5_catalog_id`）引用、也没有放在引物板上的引物可直接删除。
- 已被文库工单引用的引物禁止删除（单条删除返回 422 提示，批量删除自动跳过并返回跳过名单），只能停用；停用不影响工单上已保存的名称和序列快照。
- 已放在引物板孔上的引物同样不能删除，批量删除跳过；可以停用。停用后孔上仍显示该名称。

### 2.1 引物板

表：`molecular_primer_plate`（板名唯一）、`molecular_primer_plate_well`（同一块板的行+列唯一）。规格固定 8 行 `A`–`H`、12 列 `1`–`12`，不能改成别的规格。一块板一个名字，名字由使用人自定，例如 `板1`、`板2`。孔只存引物字典 ID，空孔不落行；打开时按 96 孔返回，空孔没有引物名。引物名必须是 `molecular_primer_index_catalog` 里已有的名称，不新建引物。不新造权限码：查看沿用 `molecular.page.primer`（文库构建列表和质控页也能读，方便按孔选），新建、改名、删板、改孔、批量上传沿用 `molecular.primer.edit`。

批量上传读第一张工作表。第 1 行从第 2 列起是板名，第 1 列第 1 格可空；第 1 列从第 2 行起必须是 `A1`、`A2`…`A12`、`B1`…`H12` 共 96 行。交叉格是该孔引物名，空格子表示这个孔没有名字。库里没有这块板名就新建一块 8×12；已有同名板按这张表覆盖整块孔（有字写入，空格子清掉）。同一张表板名重复、孔名缺了多了或顺序不对、引物名对不上引物库（与单孔保存同一套：去掉首尾空白后按名称精确匹配），整张表不写入。不回填旧板，也不改文库构建里按孔选引物。一次最多 100 块板。

## 3. 页面操作

公共表头筛选规则见 [../workbench.md](../workbench.md)「表头筛选」。

### 3.1 系列统计与筛选

- **系列统计块**：顶部展示「全部」及各系列统计卡片；预置系列 `达普Barcode`、`UDP` 始终占位，自建系列有数据时按名称排序展示。统计计数受名称、序列、备注、方向、状态等条件约束，不受顶部和表头的 `family`（系列）条件影响。点击系列卡片筛选对应系列（同时清除表头的系列条件）。
- **筛选栏**：支持名称、显示序列、核对序列（输入 `A/C/G/T/N` 串后按其反向互补匹配 `short_sequence`，含非碱基字符时结果为空）、备注、方向（正向/反向）、状态（启用/停用）。右键「查询」或点击「重置」清空全部筛选与表头条件。
- **表头筛选与排序**：名称、系列、方向、显示序列、备注、状态 6 列接入表头筛选菜单；核对序列为派生列，仅通过顶部筛选框过滤。默认按 `family, direction, name` 升序排列。

### 3.2 表格交互与单条维护

- **仅查看**：列表不显示写入口和操作列；保留引物板查看、全部筛选、划选复制和导出。双击不打开编辑弹窗。
- **序号列**：首列「序号」只是显示用的行号（`SHEET_ROW_NO_COLUMN`），和数据库无关，翻页后接着编号；固定在首列，点序号选整行，点表头全选。表格仍是 vxe 工作台，不换成 el-table。这一页传 `size="large"`，行高 48，正文字号 14，对齐转染大表。外壳默认仍是 small，别的 Excel 表不跟着放大。状态标签：启用绿色，停用灰色。
- **单元格划选复制**：表格用共用外壳 `WorkbenchSheet`（`#columns` 插槽自写选择列和数据列），混入只读划选层 `sheetSelectionMixin`，支持拖拽划选单元格、`Shift` 扩选、`Ctrl+A` 全选当页、`Ctrl+C` 复制、右键取消选中；登记表头菜单的列单击打开表头菜单，长按约 0.35 秒或拖向其他列才选中整列。按住 `Shift` 拖表头可调整列序，列序和列宽记在本地（`primerLibrarySheetColumnOrder`）。
- **单条新增与行操作**：有编辑权限才显示「新增」「编辑」「停用/启用」，点击「新增」「编辑」或双击业务单元格可打开弹窗（`PrimerEditorDialog.vue`），显示序列与核对序列两个输入框联动，填任一个即自动换算另一个。单条「删除」仅对有管理权限者显示；操作列宽度随可见按钮数量调整。

### 3.3 批量编辑（勾选模式）

有编辑权限才显示筛选栏齿轮。点击展开高级操作栏（`AdvancedOpsBar`），再点「批量编辑」进入勾选模式（收起高级操作栏自动退出勾选模式并清空选择）：

- **勾选方式**：表格左侧固定勾选列，支持左键单击、按住上下拖拽连选、`Shift` 范围连选；勾选列表头下拉菜单提供「当页全选」「全部全选」（调用 `POST /catalog/ids` 拉取当前筛选条件下的全部引物 ID）和「取消选择」。
- **批量操作**（均需二次确认，单次最多 5000 条 ID）：
  - **改系列**：选择已有系列或输入新系列名（最长 32 字符），调用 `POST /catalog/batch_update`；
  - **改方向**：选择正向（`F`）或反向（`R`），调用 `POST /catalog/batch_update`；
  - **停用 / 启用**：切换 `active` 状态，调用 `POST /catalog/batch_update`；
  - **删除**：仅在勾选模式中对有管理权限者显示，调用 `POST /catalog/batch_delete`，删除未被工单引用的记录并提示因工单引用而跳过的引物名称。

### 3.4 引物板

引物库分页沿用工作台跳页和换行布局，翻页保留原勾选范围。每次打开弹窗重新读取当前目录，写入中禁止关闭，点击遮罩不会误关。列表和文库弹窗共用同一网格，窄屏在网格内横向滚动。切换记录时先清空旧内容，只接收当前记录的响应。只读模式保留查看和模板下载，不显示新增、改名、删除和批量上传控件。

页头「引物板」打开弹窗。左边按板名列出已有板，可新建、改名、删除整块板（只删板和孔，不删引物库）。右边是 8×12 孔。点一个孔，从引物库已有名称里选一个，或清空。板名只用来认出是哪块板。

弹窗上方有「批量上传」和「下载模板」。模板是空表：第 1 列 96 个孔名，第 2 列表头空着填板名，多块板往右加列。上传失败时说明原因，不改已有板。

### 3.5 导入与导出

- **导出**：点击「导出」调用 `POST /catalog/export`，按当前筛选与排序导出 Excel，表头固定为：`名称`、`系列`、`方向`、`显示序列`、`核对序列`、`备注`、`状态`。
- **导入**（`PrimerImportDialog.vue`，仅对有编辑权限者显示）：
  - 支持拖入或选择 `.xlsx`、`.xls`、`.csv`（导出文件可直接再次导入），读取工作簿中第一行包含必填表头（`名称`、`系列`、`方向`，以及 `显示序列` 或 `核对序列` 至少一列）的工作表，单次最多 1000 条。
  - 每行显示序列为空而核对序列非空时，按核对序列取反向互补得到显示序列；预览表同时展示两者。
  - 前端逐行预检：校验名称非空与批次内不重复、系列非空且 `<= 32` 字符、方向为 `F`/`R`/`正向`/`反向`、显示序列与核对序列至少填一个且仅含 `A/C/G/T/N`；两者都填时，额外校验核对序列必须等于显示序列的反向互补；`状态` 列为 `0`/`false`/`停用`/`否` 时记为停用，其余记为启用。
  - 全部行校验通过后方可点击「导入」，调用 `POST /catalog/batch_save` 按 `name` 匹配新增或更新（单事务执行，任一行校验失败整批不写入）。

## 4. 跨模块联动

- 文库构建在抽屉、Excel 视图或质控详情页首次搜索引物时，调用 `GET /api/molecular-cell/library-orders/catalog/options?limit=2000` 拉取最多 2000 条启用（`active = true`）引物并缓存，之后在页面内按名称包含、显示序列包含（纯 `A/C/G/T/N` 时同时匹配反向互补）过滤；引物库每次加载列表时调用 `clearPrimerCatalogCache()` 清空前端缓存，保证文库构建页及时获取最新字典。
- 文库工单如何绑定引物字典 ID、快照序列及核对 `.seq`/`.ab1`/`.abi` 读段（含 `i5`/`i7` 同源臂拼接与反向互补比对）见 [文库构建](./library-construction.md) §2.3。

## 5. 接口

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| `GET` | `/api/molecular-cell/library-orders/catalog/options` | `molecular.page.library`、`molecular.page.library_detail` 或 `molecular.page.primer` | 搜索启用的引物/Index 字典（`query` 匹配名称包含、显示序列包含或纯 `A/C/G/T/N` 的反向互补包含；`family` 按系列过滤；`limit` 默认 100、上限 2000） |
| `POST` | `/api/molecular-cell/library-orders/catalog/list` | `molecular.page.primer` | 分页查询引物列表及系列统计（`stats.total`、`stats.families`） |
| `POST` | `/api/molecular-cell/library-orders/catalog/column_values` | `molecular.page.primer` | 获取表头筛选菜单候选值 |
| `POST` | `/api/molecular-cell/library-orders/catalog/save` | `molecular.primer.edit` | 单条新增或修改引物 |
| `POST` | `/api/molecular-cell/library-orders/catalog/ids` | `molecular.page.primer` | 按当前筛选条件返回全部匹配引物 ID（供跨页全选） |
| `POST` | `/api/molecular-cell/library-orders/catalog/batch_update` | `molecular.primer.edit` | 按勾选 ID 批量修改系列、方向或启停状态（单次最多 5000 条） |
| `POST` | `/api/molecular-cell/library-orders/catalog/batch_delete` | `molecular.primer.manage` | 按勾选 ID 批量删除引物（单次最多 5000 条，自动跳过已被文库工单使用的引物） |
| `POST` | `/api/molecular-cell/library-orders/catalog/delete` | `molecular.primer.manage` | 删除单条未被文库工单使用的引物 |
| `POST` | `/api/molecular-cell/library-orders/catalog/batch_save` | `molecular.primer.edit` | 按名称批量导入新增或更新引物（单次最多 1000 条，单事务） |
| `POST` | `/api/molecular-cell/library-orders/catalog/export` | `molecular.page.primer` | 按当前筛选与排序导出引物库 Excel |
| `GET` | `/api/molecular-cell/library-orders/catalog/plates` | `molecular.page.primer`、`molecular.page.library` 或 `molecular.page.library_detail` | 引物板名单（板名和已填孔数） |
| `GET` | `/api/molecular-cell/library-orders/catalog/plates/{id}` | 同上 | 一块板的 96 孔。空孔 `primer_name` 为空 |
| `POST` | `/api/molecular-cell/library-orders/catalog/plates/save` | `molecular.primer.edit` | 新建或改板名 |
| `POST` | `/api/molecular-cell/library-orders/catalog/plates/delete` | `molecular.primer.edit` | 删除整块板及其孔 |
| `POST` | `/api/molecular-cell/library-orders/catalog/plates/wells` | `molecular.primer.edit` | 改指定孔的引物名。空名字清空该孔。名字必须已在引物库 |
| `POST` | `/api/molecular-cell/library-orders/catalog/plates/import` | `molecular.primer.edit` | 按模板批量新建或覆盖引物板。校验失败整表不写 |
