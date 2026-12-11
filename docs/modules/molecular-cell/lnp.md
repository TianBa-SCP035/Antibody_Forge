# 分子与细胞 · LNP-mRNA抗原制备

> 第一版页面已有。每周推送的项目负责人从免疫方案 `serum_imm_project.owner` 写入。每周需求页所有人只看已确认。杨静、梁晓东仍在页面上方看本周还有谁没确认。未确认的旧行留在库里，不显示。确认码仍只能确认负责人是自己的未确认行。浓度仍是示例，样子是剂量和注射体积原文拼接，例如 `10ug/100ul`，不换算、不补单位，库里继续写空。下单页和每周页另显示方案步骤上的 LNP定容体积，只显示不入库；下单页同时显示佐剂，空或横线显示无。下单页的脂质体、其它添加组分和 RNA种类也只显示。脂质体和其它添加组分读方案步骤手填的 `lipid_name`、`other_component`，没填或对不上就空，不从抗原名括号里猜。RNA种类读 `rna_kind`，只可能是 saRNA、CircRNA、mRNA、mRNA-加尾，空着或对不上就空，不从名字猜。下单页上浓度和项目负责人仍是示例占位。包封率、质控浓度、粒径用每周页的批量上传写入。相关：[免疫方案](../immunology/workbench.md)

## 1. 入口与权限

| 页面 | 路由 | 页面权限 | 动作权限 |
|---|---|---|---|
| 抗原 LNP-mRNA 下单 | `/molecular-cell/lnp-order` | `molecular.page.lnp_order` | 无。查询、手建、从免疫方案带出都用页面权限 |
| mRNA 库 | `/molecular-cell/mrna-library` | `molecular.page.mrna_library` | 本页申请出库。审核在出库审核页的 mRNA 块，码仍是 `molecular.mrna.checkout.review`。这个码也能读细胞出库列表、导出和质控图，不能审核细胞 |
| 每周需求推送 | `/molecular-cell/lnp-weekly` | `molecular.page.lnp_weekly` | 所有人只看已确认。未确认的旧行不显示、不删除。`molecular.lnp_weekly.confirm` 只能确认负责人是自己的未确认行，确认后方案字段不可改。导出用页面权限。备注只给 `molecular.lnp.manage` 或总管理杨静（工号 BJ1404），超级管理员不算，确认码和页面权限都不能改备注。页面上没有备注输入框，接口会拒绝。确认码不进角色包，不给杨静、梁晓东加 |

三个页面不跟文库、转染平级。侧栏先是「LNP-mRNA抗原制备」（`menu.molecular_cell.lnp`，挂在分子与细胞下），再展开这三页。父菜单角标是这三页未读的合计。未读只给 LNP 模块管理人 `molecular.lnp.manage` 和总管理杨静（工号 BJ1404），打开列表不清，0 不显示。这三页目前没有开始、结束、删除、交接，未读会一直留着，直到以后有这类操作。清其中一页不影响另外两页。每周需求未读只数已确认的，待确认旧行不进角标。`molecular.lnp.manage` 不是 `molecular.lnp_weekly.confirm`。页面权限不写 `audit=`。保存、带出、生成、上传、申请出库走 `audit_quiet`。出库审核和每周确认是 action，记操作日志。

页面码应补进已经有 `molecular.page.transfection` 或 `molecular.page.library` 的权限包。审核码、确认码不进角色包，也不在这次写进生产库。

每周一 9:00 的定时任务 `job.lnp_weekly_push` 只刷新库里已有的未确认行，不新建、不删除。已确认的不改。阶段名以「冲击」开头的步骤不写入。临时单不从中转页进来，仍在下单页手填，这页不改下单页。新行要在免疫的「免疫LNP下单中转」确认后才出现，状态直接是已确认。

## 2. 抗原 LNP-mRNA 下单

下单号 `LNP-YYMMDD-六位`。状态依次是：未开始、策略构建中、策略构建完成、线性中、线性完成、mRNA部分制备完成、mRNA制备完成。列表是大号表（`size="large"`、有边框、`list-data-table`），表头浅底加粗。带「中」的是蓝色，带「完成」的是绿色，未开始是灰色。点一下仍弹出这七个，保存走现有编辑。示例行的「示例」是灰色，不能点。抽屉里的下拉还在。

从免疫方案带出时：

- 常规：一个项目号一张。单次量是该项目下每个抗原为 LNP 的鼠型，同一组多行的给药只数相加后再乘这一次的给药剂量。品系空着且只数不是数字的占位行跳过。品系有值但只数不是数字时，单次量留空，笼位仍拼上。步骤上的抗原号按中英文逗号拆开，只和同一个实验号里的抗原、组别对。各次单次量一致才填；对不上就空着，说明写在 `gap_note`，可以手建或手改。免疫次数是这些给药日期（没有日期就按阶段）的个数。
- 笼位取 `serum_imm_mouse.cage_position`，只取抗原名称或抗原类型含 LNP 的组。同一组多行的笼位去重后用顿号拼上。没有就空。
- 种属、靶点从这些 LNP 抗原和项目带出。多个靶点用 `&`。
- 冲击：发现工作台 `boost_antigen` 含 LNP 就出一张。量是 `discovery_workbench.mouse_count` 乘免疫方案里唯一的 LNP 给药剂量。剂量不止一个、只数为空、或对不上项目，单次量留空。主库没有单独的上机表，冲击按发现工作台这几个字段对。冲击单的免疫次数留空，可手填。
- `owner_name`、`concentration` 两列在库里仍不写。下单页列表和抽屉只摆示例：浓度显示 `10ug/100ul`，项目负责人写明带免疫方案上的免疫实验员（方案页叫负责人）。带出和保存都不接收这两格。抗原上的原液浓度不拿来当浓度。清单为空时表格放一行「示例行」，点开能看这两格，不会入库。
- 列表和抽屉另显示这一步对上的佐剂、LNP定容体积、脂质体、其它添加组分和 RNA种类。佐剂来自方案 `adjuvant_name`，没填或只有横线显示「无」，不写回方案。定容体积来自 `lnp_prep_volume`，脂质体来自 `lipid_name`，其它添加组分来自 `other_component`，RNA种类来自 `rna_kind`。同一项目的 LNP 步骤对不上就留空。这五格不入库，带出和保存都不写。没填脂质体、其它添加组分或 RNA种类就空着，不从抗原名括号里猜。浓度示例仍是 `10ug/100ul`，仍用剂量和注射体积原文斜杠拼接，不用定容体积，也不把 RNA种类写进 `concentration`。已确认的每周行不因为这列改写。
- 备注 `remark` 最长 1000，可空，保留换行。下单保存时只给 `molecular.lnp.manage` 或总管理杨静（工号 BJ1404）。超级管理员不算。页面没有这一格的输入框。内容和库里一样不算改。

## 3. mRNA 库

入库浓度手填。入库总量 = 浓度 × 单管体积 × 管数，三项都有才算。库存总量 = 入库总量 − 出库总量，剩余小于 600ug 为预警，等于 600 不预警。这是库存自己的浓度，不下单页那个还没定的公式。

项目编号 `project_code` 在库编号前面，可空。列表和手填能看能改。旧行不回填。同一批同一靶点仍只能一条，项目编号不参与这条规则。

位置：冰箱 4 层，每层 5 架，每架 20 格，每格 9×9。编号 `1-1-1-A1` 是第一层第一架第一格的 A1，孔按 A1…A9、B1 往后。接着上次最后位置放。同一批同一靶点必须连着，所以同靶点同批号只能有一条库存。只有一段连续空孔的个数大于待入库个数，才插进这段空孔；正好相等、或空孔不连成一段，就接到最后位置后面。管数不是整数时不自动占孔。只有这次改了管数或位置才重新占孔，改种属、批号、浓度不动已有孔。浓度、单管体积、管数缺一项时，入库总量清空，不再沿用旧乘积。

出库先在本页申请，审核通过才把出库量加进出库总量（已记入库总量时，若本次出库量大于当前剩余量则拒绝通过）。审核不在本页，在分子与细胞的「出库审核」（`/molecular-cell/cell-checkout`）里标题为「mRNA」的一块：出库单号、靶点名称、批号、出库量、状态、申请人，以及通过、驳回、导出。这块表是大号表、有边框。状态是彩色标签：待审核橙色，已通过绿色，已驳回灰色。页面表格不加库位置。导出末尾加一列「库位置」，值是接口已有的 `location_text`（顿号拼接）。列出接受 mRNA 库页面权限、mRNA 审核码、出库管理人码或工号 BJ1404，超级管理员不放行。导出只给 mRNA 审核码、出库管理人码或工号 BJ1404，并且只导出勾中的申请单，一张表，单和单之间空一行。通过和驳回仍只认审核码，接口还是 `POST /api/molecular-cell/mrna-library/checkout/review`。申请出库仍只要页面权限。

批量入库用页面权限。表头是项目编号、靶点名称、种属、批号、入库浓度、单管体积、管数。项目编号空着存 NULL。不读位置，也不读库编号，仍按连续空孔分配，同一批同一靶点只能一条。没写上的行在结果里列出，已经写入的留下。批量出库表头是靶点名称、批号、出库量，按靶点加批号找到库存后走现有出库申请，不直接扣库存，仍要审核通过。

库编号 `library_no` 放在靶点名称前面，可空，最长 64。手填，不自动编号，不进批量入库模板。去掉首尾空格后空着就存空；有字时必须以大写 M 开头，中间不能有空格，不能和另一条库存重复。空编号可以有多条。旧行不回填。入库抽屉和列表都能看能改。列表查询带上库编号。

列表有工作台和 Excel 两种视图，用现成的工作台表格切换。工作台表是大号表（`size="large"`、有边框、`list-data-table`），表头浅底加粗。库存预警是彩色标签：预警橙色，正常绿色。Excel 表尺寸不变，这一列同样是彩色标签。工作台就是原来的库存表，多一列库编号。点一行打开详情，库存字段下面是这一条已挂上的质控图。列表底部不再放流式图。Excel 能改抽屉里已经能改的字段，再加上库编号；库存位置在表格里改的是同一格，保存时仍写入 `locations`。校验和抽屉相同。没有 `molecular.page.mrna_library` 的不能改格子。

质检图存在 `molecular_mrna_qc_image`。`image_kind` 紧跟 `original_name`，可空，只允许 `mRNA胶图`、`线性胶图`、`mRNA转染流式结果`，别的拒绝。旧行不回填，空值按「mRNA转染流式结果」显示。新上传写入所选类型。页头「批量上传」位置不动，弹窗里仍是图类型、文字框和选择图片，三种都能选。不选类型时上传接口仍按「mRNA转染流式结果」记。

线性胶图和 mRNA胶图按文件名挂库编号：去掉扩展名，按 `-` 拆开，每段去掉首尾空格，整段和 `library_no` 相等才算对上。同一段出现多次只挂一条。对上的各记一条质检图，共用同一个文件，`stock_id` 指向对应库存，`match_status` 为已匹配。对不上的编号留在上传结果 `unmatched` 里，并另留一条 `stock_id` 为空、`match_status` 为待选择的记录，文件不删。有一段对不上，已经对上的仍留下。不新建关联表。

mRNA转染流式结果不按文件名。项目里没有识图库，不读图里的字。批量上传弹窗里的文字仍参与匹配：一行一个 mRNA，有批号就按靶点加批号匹配；没有批号只在靶点唯一时才挂上。匹配不上留「待选择」，`stock_id` 为空。列表底部不再手选。详情只列出 `stock_id` 对上这一条的图，按 mRNA胶图、线性胶图、mRNA转染流式结果分开，点缩略图打开原图。仍走 `match_stock`。`POST /qc/list` 可带 `stock_id`，只返回这一条；不带则仍是全部。

## 4. 每周需求

页上有年份、月份、周。周是自然周，周一到周日，选项写成几号到几号，例如 `12/7-12/13`。三个都不选就看当周。选了某周就按该周的 `week_start` 查。过完的周留着，可以再选出来看，不删历史周。

只收抗原是 LNP、并且 `serum_imm_step.date_actual` 落在这一周（周一到周日）的给药。没有实际日期的步骤不进这张清单。单次免疫量按这一天、这个抗原下的鼠型加总。免疫次数用方案里 LNP 给药的次数。新确认写入的脂质用这一步手填的 `lipid_name`，没填就空，不从抗原名括号里猜。已经确认的行保持原来的脂质。笼位只取这一次给药里抗原是 LNP 的组。能按靶点名称带出 mRNA 库的库存位置。

每周清单是大号表（`size="large"`、有边框、`list-data-table`），表头浅底加粗。状态标签点不开：已确认绿色，未确认和待确认橙色，其余灰色（含示例行的「示例」）。年份、月份、周的筛选仍在。

列表只出状态为已确认的行，杨静、梁晓东和其他人一样。这两个显示名在库里各只有一条（杨静 id 42、工号 BJ1404；梁晓东 id 863、工号 BJ2300）。未确认的不显示、不删除。其他人的排序仍是要打的日期、再按 id。

杨静和梁晓东这张已确认列表另排：冲击免在最前，行上标「冲击免」，底色和其他行分开。然后相同脂质放一起，再按相同靶点、相同种属。脂质用这一行已有的 `lipid`。新确认的来自方案步骤手填，已经确认的不改写。冲击免不新建状态，看这一行对应免疫步骤的 `stage_name` 是否以「冲击」开头，例如「冲击」「冲击免疫」。没有脂质的排在这一档（冲击免或普通）的后面；同一脂质、同一靶点里没有种属的排在该组后面。其他人的列表不标冲击免，也不换这个顺序。

生成时把对应免疫方案 `serum_imm_project.owner` 写入 `owner_name`。同一来源对上的方案负责人一致才写入，不一致或为空就空着。列表和抽屉显示这列真值，不再写「免疫方案上的免疫实验员」。浓度仍是示例 `10ug/100ul`，生成时写空。列表和抽屉另有 LNP定容体积，按当周这一步对上 `lnp_prep_volume` 才显示，对不上留空，不写入每周表。已有未确认行如果负责人还空着，生成或打开列表时补上，不等下周一。已确认的行不被重新生成改掉，打开时也不补负责人。定时任务和页面上的重新生成都不新建未确认行，也不删除库里已有的未确认行。阶段名以「冲击」开头的步骤不参与这次刷新。新的一周要在免疫的「免疫LNP下单中转」确认后才写入，状态直接是已确认，浓度仍写空。已确认行的单次免疫量、脂质、包封率、质控浓度、粒径、备注不被确认或重新生成改掉。

确认码仍是 `molecular.lnp_weekly.confirm`，不进角色包，不新建权限码，这次也不改生产库授权，不给杨静、梁晓东加这个码。没有这个码，批量确认和抽屉里的确认都点不了，接口也拒绝。有这个码，也只能确认 `owner_name` 与自己 `display_name` 相同、且还不是已确认的行。别人的行接口拒绝。批量确认一次处理当前这一周里自己负责且未确认的行，别人的行不动。抽屉单行确认同样只认自己的行。确认后这行不再被重新生成改掉。重新生成也不清空包封率、质控浓度、粒径。

只有杨静和梁晓东的页面上方有本周确认进度。还有哪些负责人名下存在未确认，就列出这些名字；负责人空着的未确认单独写「未填负责人」；都确认了就写「都确认了」。进度按这一周全部未确认算，不按他俩列表里看得到的行算。其他人没有这行字。

清单为空时表格放一行「示例行」，不会入库。备注 `remark` 最长 1000，可空，保留换行。每周 `/remark` 只给 `molecular.lnp.manage` 或总管理杨静（工号 BJ1404），页面权限和确认码都不能改。页面没有备注输入框。内容和库里一样不算改。重新生成不清空已写备注，已确认的行管理人也能改备注。

批量上传质控只在当前选中的这一周里对。要打的日期、项目编号、靶点、种属四列都要有值，并且这一周里只对上一条，才写包封率、质控浓度、粒径。少一列、任一列对不上、或同一周对上多行，整份不写，把这些行报出来。上传表里这三格有字才写，空单元格不覆盖已有值，也不改别的列。已确认的行也只许改这三列。

导出是交接单，用页面权限。列表第一列打钩：已导出的标「已导出」，不再是勾选框。全选和打开时的默认勾选都跳过已导出的，也只针对已确认的行。只导出已确认且当前勾上的行。表里是页面上原有的列，不加 LNP定容体积。浓度仍写成示例 `10ug/100ul`，另加一列交接日期，值是点击导出的当天，不用要打的日期。文件名和表内标题都是导出当天年月日连写加 `LNP-mRNA交接单`，例如 `20261210LNP-mRNA交接单`，文件名不加斜杠。导出成功后才把当天写入 `exported_on`；失败不写。mRNA浓度、mRNA量仍在表里，没算成或没对上就空着。

重新生成时，只有单次免疫量或脂质变了，才清掉这一行的 `mrna_amount` 和 `mrna_conc`。没变就留着。已确认的行整行不动。

得率计算在每周页，按钮「得率计算」，权限仍是 `molecular.page.lnp_weekly`，不另建权限码。弹窗按脂质分行：这一周清单上已有的脂质各一行，再加上已经存过、但不在本周的脂质。公式存在 `molecular_lnp_yield_formula`，脂质唯一，不预填。公式是由 mRNA 量算出 LNP 量的正向式子，只允许数字、小数点、加减乘除、括号和变量 `mRNA`，例如 `mRNA*0.05`、`(mRNA-1)*2`。能化成 `a*mRNA+b` 且 a 不为 0 才能保存和反推，`mRNA=(LNP-b)/a`。点计算只算当前选中的这一周。已知数是这一行的单次免疫量，当作 LNP 量。脂质用这一行已有的 `lipid`，去掉首尾空格后整段相等，不从抗原名再拆。算出的 mRNA 量写入 `mrna_amount`。除不尽、a 为 0、公式里有别的字、除以 0、没有这个脂质的公式、单次免疫量不是数字，这一行写成 NULL，并列出项目编号、靶点、要打的日期和原因。不合法的公式不保存。一条公式不合法，只让用到它的行留空，别的行照常写。

算完后同一个弹窗可以一键出库。只对这次 `mrna_amount` 有值的行。先按项目编号对 `molecular_mrna_stock.project_code`，去掉首尾空格后整段相等；项目编号空的不出。再按种属整段相等：这一行是人就只出种属为人的库存，是「人、猴」就只出种属也是「人、猴」的，不拆开。种属空着或对不上的不出，告诉她这一行。同一种属多批按批号文本升序，空批号排在最后，不用数字自然序。剩余量是入库总量减出库总量再扣掉当前待审核占用量；剩余小于等于 0，或总量算不出来，跳过这一批。这一批不够反推的 mRNA 量就继续下一批，每批只出 `min(剩余, 还差的量)`，分别走现有 `submit_checkout` 提一张待审核申请，申请人是当前用户。申请时不改 `outbound_total`，审核通过才扣，仍走 `review_checkout`。全部出完仍不够，差额告诉她，不多申请。只用了一批时，把那条库存的入库浓度写入 `mrna_conc`；用了多批，或一瓶都没对上，`mrna_conc` 为空。`mrna_amount` 仍是反推出来的总量。这次提的出库单号记在 `checkout_request_nos`。再点一键出库时，这些单里还有待审核的，整行不再提，并告诉她已经有待审核；已有已通过的出库单会先扣减已通过量，已满足反推量则不再提，部分通过后补库重试只补提剩余差额并保留原已通过单号。

## 5. 接口

| 方法 | 路径 | 权限 |
|---|---|---|
| POST | `/api/molecular-cell/lnp-order/list` | 页面 |
| POST | `/api/molecular-cell/lnp-order/save` | 页面，`audit_quiet` |
| POST | `/api/molecular-cell/lnp-order/pull` | 页面，`audit_quiet` |
| POST | `/api/molecular-cell/mrna-library/list` | 页面 |
| POST | `/api/molecular-cell/mrna-library/save` | 页面，`audit_quiet` |
| POST | `/api/molecular-cell/mrna-library/save-batch` | 页面，`audit_quiet`。Excel 多行一次保存，有一格不合法就整批不写 |
| GET | `/api/molecular-cell/mrna-library/import/template` | 页面 |
| POST | `/api/molecular-cell/mrna-library/import` | 页面，`audit_quiet`。批量入库 |
| POST | `/api/molecular-cell/mrna-library/checkout/list` | 页面或出库审核 |
| GET | `/api/molecular-cell/mrna-library/checkout/template` | 页面 |
| POST | `/api/molecular-cell/mrna-library/checkout/import` | 页面，`audit_quiet`。批量申请，不扣库存 |
| POST | `/api/molecular-cell/mrna-library/checkout/submit` | 页面，`audit_quiet` |
| POST | `/api/molecular-cell/mrna-library/checkout/review` | 出库审核 |
| POST | `/api/molecular-cell/mrna-library/export` | 页面或出库审核。末尾多一列库位置 |
| POST | `/api/molecular-cell/mrna-library/qc/list` | 页面。可带 `stock_id`，只返回这一条库存的图 |
| POST | `/api/molecular-cell/mrna-library/qc/upload` | 页面，`audit_quiet`。可带 `image_kind` |
| POST | `/api/molecular-cell/mrna-library/qc/assign` | 页面，`audit_quiet` |
| GET | `/api/molecular-cell/mrna-library/qc/{file_id}` | 页面。详情里打开这一张 |
| POST | `/api/molecular-cell/lnp-weekly/list` | 页面。可传 `week_start`，不传就是当周。所有人只返回已确认。杨静、梁晓东带 `progress`，其他人不带。顺手把未确认且负责人为空的行补上，补完也不在列表里 |
| POST | `/api/molecular-cell/lnp-weekly/generate` | 页面，`audit_quiet` |
| POST | `/api/molecular-cell/lnp-weekly/export` | 页面。 body 带 `ids`，只导出其中已确认的行。成功后写 `exported_on` |
| POST | `/api/molecular-cell/lnp-weekly/qc/import` | 页面，`audit_quiet`。四列对上才写质控，有问题整份不写 |
| POST | `/api/molecular-cell/lnp-weekly/remark` | 页面能进接口，`audit_quiet`。只认 `id` 和 `remark`。真改备注要 `molecular.lnp.manage` 或总管理杨静（工号 BJ1404） |
| POST | `/api/molecular-cell/lnp-weekly/yield/formulas` | 页面。当前周的脂质，加上已存但不在本周的公式 |
| POST | `/api/molecular-cell/lnp-weekly/yield/calculate` | 页面，`audit_quiet`。可带公式一并保存，再反推这一周的 mRNA 量 |
| POST | `/api/molecular-cell/lnp-weekly/yield/checkout` | 页面，`audit_quiet`。按项目编号和种属续批申请出库，不扣库存 |
| POST | `/api/molecular-cell/lnp-weekly/confirm` | 确认。只能确认负责人是自己的未确认行 |
| POST | `/api/molecular-cell/lnp-weekly/confirm-batch` | 批量确认当前周里自己负责且未确认的行。可传 `week_start`，不传就是当周 |

表是 `molecular_lnp_order`、`molecular_mrna_stock`、`molecular_mrna_checkout`、`molecular_mrna_qc_image`、`molecular_lnp_weekly`、`molecular_lnp_yield_formula`。语句在 `docs/vita-database.sql`。库存有 `project_code` 和 `library_no`。每周需求多 `mrna_amount`、`mrna_conc`、`checkout_request_nos`，另有可空日期 `exported_on`（交接单导出日期）。得率公式单独一张表。质检图另有 `image_kind`。`exported_on` 跟这批代码一起上，不提前改生产库。
