# 部署与运维

> 索引 [README.md](./README.md) · 仓库地图 [overview.md](./overview.md) · 权限 [auth-permissions.md](./auth-permissions.md)

GitHub 默认分支是 `main`，展示官网仍由 `main` 的 `website/` 发布。每次推送 `shift-f`，GitHub Actions 会把 `gh-pages` 快进到同一提交，保留原始提交历史供贡献统计；这个同步不发布网站。若 `gh-pages` 有独立提交导致无法快进，同步会报错，不会强推覆盖。

## 环境与端口

Linux 上会根据**仓库根的上一级目录名**自动判定环境（`core/config.py`）：上一级叫 `prod` → 生产，否则 → 测试。Windows 固定为本地。`APP_ENV` 可覆盖后端的环境识别，`VITA_SERVER_ENV_FILE` 只换 env 文件路径；`start_dev.sh`、看门狗和 `backup.sh` 仍按上一级目录名选端口和备份目录，手动覆盖时要一并核对。

后端实际监听端口写在 `config/<环境>/vita_server.env` 的 `PORT=`，请与下表一致（代码不会按目录自动改端口；`start_dev.sh` 也会按同一规则释放对应端口）。

| 环境 | 识别 | 端口 | Scheduler |
|------|------|------|-----------|
| local | Windows 默认 | 8888 | 关 |
| test | Linux，上级目录非 `prod` | 9527 | 关 |
| prod | Linux，上级目录为 `prod` | 8848 | 开 |

网站访问：test → `http://<主机>:9958`；prod → `http://<主机>:1314`（Nginx，见启动节）；本地开发 → `http://localhost:5555`。Linux 服务器查本机 IP：`hostname -I`

Linux：生产机请将仓库放在上级目录名为 `prod` 的路径下（如 `…/prod/Antibody_Forge`）；测试机放在非 `prod` 的上级目录即可（习惯用 `test`）。
Windows： 无需路径约定，固定环境为 local。

## 配置文件

各环境使用 `config/<local|test|prod>/vita_server.env`。首次使用把同目录模板 `vita_server.env.gitkeep` **复制**为 `vita_server.env`（模板保留在仓库里），只改复制出的文件，勿提交。

| 变量 | 含义 |
|------|------|
| `PORT` / `HOST` | 后端监听端口与地址 |
| `DATABASE_URL` | MySQL 连接串；prod 仍为默认值时拒绝启动 |
| `SECRET_KEY` | JWT 等签名密钥；prod 必须改掉默认值且不短于 32 位，否则拒绝启动 |
| `CORS_ORIGINS` | 允许的前端来源（逗号分隔）。经 Nginx 同域访问时可留空；不能填 `*` |
| `DEBUG` | 只在本地用；prod 开启会拒绝启动 |
| `LINGXI_PUBLIC_ORIGIN` | 可选灵汐独立站根地址（如 `https://lingxi.example.com`）。留空或不合法时关闭入口 |
| `REPOSITORY_ROOT` | 附件/日志根目录，默认 `repository` |
| `DETECTION_SHARED_DIR` | 检测与合成测序文件外挂共享目录（可选，如 `/data/Vita/detection_synthesis`）；留空则不同步 |
| `UPLOAD_MAX_MB` | 效价文件等页面上传的单文件上限，默认 50；文库结果文件另有固定上限（单文件 50MB、单次 500MB）。Nginx `client_max_body_size` 需不小于实际单次请求大小 |
| `ENABLE_SCHEDULER` | 是否强制开定时任务；prod 环境即使为 false 也会开 |
| `LABILLION_CALLBACK_TOKEN` / `LABILLION_CALLBACK_IPS` | 镁伽回调校验（可选）。令牌放请求头 `X-Callback-Token`（不收 URL 参数，免得进访问日志），IP 英文逗号分隔；留空不校验，两项都配则都要满足 |
| `ORDER_SYNC_TOKEN` / `ORDER_SYNC_IPS` / `ORDER_SYNC_MAX_MB` | 工单数据回传 `POST /api/order-experiment/sync` 的同类校验与 JSON 文件上限（默认 20MB） |
| `AFFINITY_RECEIVE_TOKEN` | 亲和力检测外部下单 `POST /api/discovery/affinity-detection/receive`。专用随机令牌必填，留空时接口返回 503；调用方通过 `X-Callback-Token` 传入。不校验来源 IP。变更配置后重启后端。 |
| `AFFINITY_OSS_BASE_URL` | 亲和力外部订单附件的 OSS 根地址。路径是完整 `http(s)` 地址时可留空；相对路径或 `oss://` 路径下载时拼到该地址。 |
| `FCS_SMB_HOST` / `FCS_SMB_PORT` / `FCS_SMB_SHARE` / `FCS_SMB_USER` / `FCS_SMB_PASSWORD` | 镁伽流式结果共享（SMB，只读下载回传引用的可视化图和热图，单文件上限同 `UPLOAD_MAX_MB`）；`HOST` 留空则不下载，回传核对照常、效价导入记「下载失败」。依赖 `smbprotocol`（已在 `requirements.txt`） |
| `SUPERNATANT_RECEIVE_TOKEN` / `SUPERNATANT_RECEIVE_IPS` | 上清板布局接收 `POST /api/protein-supernatant/receive` 的同类校验；对接合成公司后应配置令牌 |
| `SUPERNATANT_QUERY_URLS` | 合成公司上清板布局查询地址，`合成公司=地址`，英文分号分隔（如 `擎科=http://…/query-protein-clear-plate-layout-push`）；留空则不补查 |
| `SUPERNATANT_QUERY_TOKENS` | 各合成公司查询接口令牌，`合成公司=令牌`，英文分号分隔（君跻的查询令牌与推送令牌不同）；没配的沿用 `SUPERNATANT_RECEIVE_TOKEN` |
| `PROTEIN_GENE_API_URL` / `PROTEIN_GENE_API_KEY` | 蛋白基因名接口（李宗强，`POST {"protein_names":[...]}`，密钥放请求头 `X-API-Key`）；转染导入只填蛋白名称、转染表里又没有时按名称查重轻链。留空则只查转染表。分包统计复用这把密钥 |
| `ONE_AFFINITY_BIND_BASE_URL` | ONE 亲和力分包统计前缀，例如 `http://主机:端口/api/affinity-bind-search`。留空则每日任务跳过，页面单行刷新会提示未配置 |
| `YUNZHIJIA_*` | 云之家（可选） |
| `CELL_DB_URL` / `EMPLOYEE_DB_URL` / `ONE_DB_URL` | 外部只读库（可选），分别提供细胞库存、员工与靶点主数据、ONE 合成订单与交付进度及分包统计上机信息。上机信息需要读取 `one_task_ngs_task` |
| `LABILLION_BASE_URL` / `LABILLION_USERNAME` / `LABILLION_PASSWORD` / `LABILLION_PLATFORM_ID` | 镁伽 Labillion（可选；URL 留空则不推送。配了 URL 后用户名、密码和 `PUBLIC_API_BASE_URL` 必填。`PLATFORM_ID` 是登录后请求头 `Platform`） |
| `PUBLIC_API_BASE_URL` | 本系统对外 API 根，用于生成下发 Payload 的 `replyAddress` |
| `DRM_*` | 文件导出与下载必需。`DRM_ENABLED=true`，配置 `DRM_SERVER_HOST` / `DRM_SERVER_PORT` / `DRM_USER_ID` / `DRM_PASSWORD`，并开启系统功能开关 |

一般不用设：`VITA_SERVER_ENV_FILE`（改用别的 env 路径时）、`APP_ENV`（覆盖自动识别时）、`APP_NAME`（接口文档标题）。
首个账号无 env 捷径：须在 `sys_user` 建库（超管见 `vita-database.sql` 文末）；之后可在系统管理里增用户。登录方式：账号密码，或云之家 `openid` 绑定。

### 灵汐独立入口（可选）

LINGXI-Workspace 独立运行、单人独立登录。Vita 不负责启动、构建或代理灵汐，也不需要为此修改 CORS、数据库或前端环境变量。退出 Vita 不会退出灵汐。

1. 只在 Vita 后端设置 `LINGXI_PUBLIC_ORIGIN`，使用不同于 Vita 的 HTTPS origin，允许端口和根目录 `/`，不能包含用户名、密码、子路径、查询或片段。本机预览仅在 `APP_ENV=local` 且 `DEBUG=true` 时允许 `http://127.0.0.1:4318`，灵汐服务仅监听该回环地址。
2. 重启 Vita 后端，在「系统功能」确认 `menu.lingxi` 启用且显示，只给指定账号[显式授权](./auth-permissions.md#26-系统模块system) `system.page.lingxi`，超管也不例外。刷新菜单后通过 `/lingxi` 页面点击新标签页链接，在独立站登录。
3. 关闭或隐藏菜单可立即拒绝新的入口请求，也可清空地址并重启后端。Vita 只控制入口，独立站的访问及会话由灵汐管理。

## 数据库

1. 在 MySQL 中新建空库，并把 `DATABASE_URL` 指到该库。
2. 对空库执行 [vita-database.sql](./vita-database.sql)（建表 + 示例权限包和角色；权限点和功能开关默认值在代码里；详见脚本头注释）。
3. 首个超级管理员：按 SQL 文末注释生成 `password_hash` 并插入 `sys_user`。

细胞库、外部平台库为只读库，不在此脚本中创建；需要时再配 `CELL_DB_URL` / `EMPLOYEE_DB_URL`。外部平台库提供员工资料及 `xdida_platform_biocytogen.target` 靶点主数据，本系统分别同步到本地主库。

## 启动

仓库根两个脚本，默认 conda 环境 `Bender`，可用环境变量 `CONDA_ENV` 覆盖。

| 脚本 | 用途 |
|------|------|
| `start_dev.bat` | **Windows 本地**：后端 `8888` + Vite `5555` + 桌宠代理 `18765`，各开一个窗口 |
| `start_dev.sh` | **Linux test/prod**：构建前端 dist + nohup 起后端（带 `LD_LIBRARY_PATH`）和桌宠代理（prod `18765` / test `18766`）；不启 Vite |

| 命令 | 作用 |
|------|------|
| 不带参数 / `restart` / `start` | 补依赖 → 停掉旧进程 → 启动。Linux 先构建前端再停后端，构建期间旧后端照常服务，并顺带补齐 crontab 条目（同 `cron`）；`backend.nohup.log` 超过 50MB 时改名为 `.1` |
| `deploy`（仅 Linux，crontab 每分钟） | 跟踪分支有新提交就快进拉取，再走一遍 `restart`。手动 `stop` 之后不拉。本地有未提交改动、和远程分叉、或拉不下来时跳过，原因记在 `repository/logs/deploy.log` |
| `stop` | 只停止。Windows 关掉各窗口及其进程；Linux 先正常结束后端，10 秒未退出再强杀，同时停桌宠代理，并暂停看门狗 |
| `status` | 查看端口是否在监听；Linux 同时请求 `GET /api/health` |
| `ensure`（仅 Linux） | 看门狗：后端或桌宠代理没在监听就只启动它（不构建、不补依赖），各自 5 分钟内最多拉起一次；`stop` 后不拉起 |
| `cron`（仅 Linux） | 写入当前用户 crontab：每分钟 `ensure`、每分钟 `deploy`、每天 03:30 `backup.sh`，并列出条目；只改本仓库的条目，已存在则不动 |

补依赖（`ensure_deps.py`）：Python 只检查 `requirements.txt` 里的包是否已安装，不比对版本。前端只有在 `pnpm-lock.yaml` 指纹匹配，且前端根目录和 `apps/antibody_vita` 的直接依赖、Vite 入口均在本工作区内有效时才跳过安装。检查不通过时，先把本工作区各包的 `node_modules` 移到临时目录（链接只移动链接本身），再运行 `pnpm install --frozen-lockfile --prefer-offline`。复检通过才写指纹；安装或复检失败则恢复原依赖并中止，Linux 不会进入发布和后端重启步骤。不要将生产依赖链接到临时工作树。

### Windows 本地

首次：配好 `config/local/vita_server.env`（conda 环境、pnpm 需事先装好）。日常执行 `start_dev.bat`，停止用 `start_dev.bat stop`。健康检查：`GET /api/health`。

### Linux 服务器

1. 按「环境与端口」放置仓库；维护 `config/test|prod/vita_server.env`（`PORT`：9527 / 8848）。
2. 首次：本机已有 conda 环境和 `pnpm`。
3. 日常不用登录服务器。仓库跟踪哪个远程分支，就把代码推到那个分支；服务器每分钟拉取，有新提交就构建前端并重启。第一次仍要在服务器执行一次 `./start_dev.sh`（或 `./start_dev.sh cron`），把这条定时任务写进 crontab，并且这个用户要能免密 `git fetch`。停止 `./start_dev.sh stop`；查看 `./start_dev.sh status`。
4. 启动后脚本最多等 30 秒探活；启动失败（如 prod 配置检查不通过）会打印 `repository/logs/backend.nohup.log` 最后 30 行并以非零退出。桌宠代理起不来只打印 `repository/logs/pet-proxy.nohup.log` 末尾，不影响后端和退出码。
5. 托管、自动部署与备份无需再操作：`restart` 会写好 crontab。之后后端崩溃或服务器重启 1 分钟内自动拉起，远程有新提交 1 分钟内开始部署，每天自动备份（见「备份与恢复」）。`crontab -l` 可查看；不想要时 `crontab -e` 删掉带 `# antibody-forge:` 的行（下次 `restart` 会重新写入）。
6. 配置 Nginx 代理，对外 test `:9958`、prod `:1314`。

`start_dev.sh` 用 `VITA_WEB_DEPLOY=1` 将前端构建到应用目录下的 `.temp/web-dist`，构建成功后由 `scripts/deploy/publish-web.mjs` 先发布资源、最后原子替换 `dist/index.html`。旧页面仍可加载上一个版本的分包。带哈希的资源从首次退出当前构建起至少保留 24 小时，之后在下次发布时清理；退役时间记在 `.temp/retired-assets.json`。不要在服务器上手工清空 `dist` 或直接对线上目录运行普通构建。

## 备份与恢复

`backup.sh`（仓库根）读取当前环境 env 中的 `DATABASE_URL`，用 `mysqldump` 导出主库，备份 `config/` 运行配置，并同步 `repository/uploads`、`repository/order_sync`。由 crontab 每天 03:30 执行，也可随时手动 `./backup.sh`。日志：`repository/logs/backup.log`。

| 项 | 规则 |
|----|------|
| 位置 | `~/backups/antibody_forge/<环境>/`，环境为 `test` 或 `prod`（仓库外，同机两套环境互不干扰；可用 `BACKUP_DIR` 覆盖） |
| 数据库 | `db/daily/<库名>_<YYYYMMDD_HHMM>.sql.gz` 保留 14 天；周日另存 `db/weekly/` 保留 8 周 |
| 配置 | `config/latest/` 最新快照 + `config/daily/config_<YYYYMMDD_HHMM>.tar.gz`（`0600`）保留 14 天，仅单向备份不回写仓库 |
| 附件 | `files/uploads/`、`files/order_sync/` 增量同步，系统里删掉的文件在备份中保留 |
| 依赖 | `mysqldump`（缺少时 `sudo apt install -y default-mysql-client`）、`python3` |

主库在独立数据库服务器上，备份落在应用服务器，可防误删误改。需要防整机损坏时，再把 `~/backups/antibody_forge` 定期拷到 NAS 或另一台机器。

恢复（先恢复到新库核对，确认无误再切换或覆盖）：

```bash
mysql -h <主机> -u <账号> -p -e "CREATE DATABASE bbctg_vita_restore DEFAULT CHARSET utf8mb4"
gunzip < ~/backups/antibody_forge/prod/db/daily/bbctg_vita_<时间>.sql.gz | mysql -h <主机> -u <账号> -p bbctg_vita_restore
rsync -a ~/backups/antibody_forge/prod/files/uploads/ <仓库>/repository/uploads/
```

本地开发若不想连生产库，可用同样方式把最新备份导入本机 MySQL，再把 `config/local/vita_server.env` 的 `DATABASE_URL` 指向本机库。

## Nginx配置

仓库已带样例：`bbctg_vita_web/scripts/deploy/nginx-antibody-forge-sites-active.conf`（含 prod / test 两个 `server`，端口与反代如下）。

| 环境 | `listen`（网站） | `proxy_pass`（后端） | `root` |
|------|------------------|----------------------|--------|
| prod | `1314` | `http://127.0.0.1:8848/api/` | 该环境的 `…/apps/antibody_vita/dist` |
| test | `9958` | `http://127.0.0.1:9527/api/` | 同上，指向**本机该环境**的 dist |

桌宠单独反代：`/api/pet/` → prod `http://127.0.0.1:18765`、test `http://127.0.0.1:18766`（样例 conf 写在 `/api/` 之前，勿剥前缀）。代理由 `start_dev.sh` 随后端一起启动和看护，只听本机。Nginx 尚无 `/api/pet/` location 时，按样例在两个 `server` 里补入，再执行 `nginx -t` 并 reload。说明见 `docs/fatfish.md`。

未装 Nginx 时（Debian/Ubuntu）：
```bash
sudo apt update && sudo apt install -y nginx
```

在仓库根执行：
```bash
sudo cp bbctg_vita_web/scripts/deploy/nginx-antibody-forge-sites-active.conf \
  /etc/nginx/sites-available/antibody-forge.conf
```

然后编辑该文件：把两处 `root`（样例里有中文注释）改成本机仓库下的绝对路径 `…/bbctg_vita_web/apps/antibody_vita/dist`；`listen` / `proxy_pass` 一般不用改。
改完后：
```bash
sudo ln -sf /etc/nginx/sites-available/antibody-forge.conf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

访问：test `http://<主机>:9958`，prod `http://<主机>:1314`。

## 文件仓库

效价附件：`repository/uploads/titer_files/<experiment_id>/`，库内路径 `/titer_files/...`。运行用户需对 `repository/` 可写。

工单数据回传 JSON：`repository/order_sync/<YYYYMMDD>/`，库内路径 `/order_sync/...`；接口 `POST /api/order-experiment/sync`。回传导入的可视化图和热图存进效价附件目录。

临时目录：`repository/tmp/scheme_export/`（方案 PDF）、`repository/tmp/drm_download/`（下载加密临时文件）。

## 免疫方案 PDF 打印（Linux test/prod）

详情页「导出方案」：**左键** xlsx，**右键** xlsx→pdf 后浏览器打印。依赖 **LibreOffice headless**（非 pip）。

```bash
sudo apt update
sudo apt install -y libreoffice
# 可选：sudo apt install -y fonts-wqy-microhei
```

固定路径（`scheme_export.py`）：Linux `/usr/lib/libreoffice/program/soffice`；Windows `C:\Program Files\LibreOffice\program\soffice.exe`。未找到 → 打印接口 **503**，xlsx 导出不受影响。

## DRM（Linux）

1. 手动部署 `bbctg_vita_server/integrations/drm/`（`__init__.py` + `lib/`），不提交 Git。
2. env 配置 `DRM_SERVER_*` 等；系统管理开启「DRM 文件安全模块」。
3. 启动前 `LD_LIBRARY_PATH=…/integrations/drm/lib`（`start_dev.sh` 已配则可省略）。备选：`patchelf --set-rpath '$ORIGIN' libdrmedi.so`。
4. 加密归属人沿用 `DRM_ENCRYPT_OWNER_ID`（空时取 `DRM_USER_ID`），密级沿用 `DRM_ENCRYPT_SECRET_LEVEL_ID`（默认 1）。开关关闭、配置不全、SDK 不可用、格式不支持或无法确认密文时，导出和下载返回 503，不回退明文。上传自动解密沿用原规则。
5. 前后端配套更新，反向代理保留 `X-Vita-DRM` 响应头。用已授权的 DRM 客户端验证 Excel、CSV、PDF、ZIP、图片和回传 JSON 可打开；另验页面预览、打印和预览中的「下载原文件」。浏览器端解析的导入文件依赖终端 DRM 允许读取。

轮换 DRM 账号或密码时，逐台更新对应环境 `vita_server.env` 的 `DRM_USER_ID`、`DRM_PASSWORD`。建议给 `DRM_CONFIG_PATH` 指定新的可写目录，如 `repository/cache/drm/<轮换批次>/policy`，避免沿用旧策略缓存。相对路径按项目根目录解析，集成模块创建目录后将路径传给 SDK 的 `Authenticate`。环境文件和策略缓存不随 Git 部署。

重启后端后，用测试文件验证实际加解密结果和新目录中的策略文件。仅凭上传或下载成功不能判断 DRM 已生效。更换账号时，所有实例验证通过后再停用旧账号。

## 定时任务

| ID | 默认时间 | 作用 |
|----|----------|------|
| `employee_profile_sync` | 00:30 | 外部员工库 → 用户资料；**不改**已有用户的密码/角色/权限覆盖/超管；新建账号会写入随机初始密码 |
| `target_master_sync` | 00:45 | 外部平台 `target` → 本地主库 `target`；全量 upsert，源记录消失时仅停用 |
| `serum_auto_update_status` | 01:00 | 自动更新免疫实验状态 |
| `discovery_auto_update_status` | 01:15 | 自动推进已过期的抗体发现冲击免状态 |
| `labillion_status_sync` | 02:00 | 镁伽非终态流式工单状态批量同步；未配 `LABILLION_BASE_URL` 时 skip 并记日志 |
| `discovery_synthesis_order_sync` | 每隔 1 小时 | One 合成订单与交付进度同步，并把 One 新订单建成合成与验证工单；未配 `ONE_DB_URL` 时 skip 并记日志 |
| `discovery_supernatant_pull` | 每隔 2 小时 | 合成日期过了 7 天仍没收到上清推送的合成到货工单，向合成公司查询上清板布局并入库，每次最多 40 单；未配 `SUPERNATANT_QUERY_URLS` 或令牌时 skip |
| `lnp_weekly_push` | 每周一 09:00 | 刷新库里已有的未确认 LNP 行，不新建、不删除；已确认的不改。新行在免疫 LNP 下单中转确认后才写入，状态为已确认 |
| `discovery_package_statistics` | 03:10 | 按靶点补三种鼠型，向 ONE 拉取亲和力分包四项计数。未配 `ONE_AFFINITY_BIND_BASE_URL` 或清单失败时不改已有计数 |
| `discovery_package_progress` | 每 30 分钟，整点和半点 | 独立刷新已有分包行的 Vita 在途统计和 ONE 上机汇总。任一来源失败时保留其上次结果，另一路正常写入 |

分包在途统计批量写入使用 MySQL 8 的 `JSON_TABLE`。部署新版后端前，已有库须按 [建表定义](./vita-database.sql) 给 `target_project_statistics` 补齐从 `immune_ongoing_count` 到 `one_run_updated_at` 的 15 个字段。缺列会导致列表查询失败，`create_all` 不会给旧表补列。确认 `ONE_DB_URL` 可读 `one_task_ngs_task` 后，可在系统功能页立即执行「分包在途统计」完成首次回填，核对任务日志中的两路更新行数。

每个任务（含「立即执行」）运行前先取 MySQL `GET_LOCK`，取不到就跳过并记日志，所以即使误开了多个后端进程也不会重复执行；但仍建议只让一个进程开调度。

开关与时间存于 `sys_feature_flag` 的 `job.*`，在系统功能页修改后写库并立即重排调度，无需重启；调度未启动的进程只写库。启动时读不到开关（库连不上等）的任务一律不注册，日志记 `feature flag unreadable`；库恢复后重启服务，或在系统功能页保存一次该任务即可。系统功能页可对任一任务**立即执行**（不依赖调度是否启动），功能开关见 [auth-permissions.md](./auth-permissions.md) §7。

应用日志：`repository/logs/app.log`（单文件 10MB，保留 5 份轮转）。`start_dev.sh` 另写 `repository/logs/backend.nohup.log`（不轮转）。

## 生产上线检查

- `config/prod/vita_server.env`：`DATABASE_URL`、`SECRET_KEY`（≥32 位随机串）已填；`DEBUG` 未开；`CORS_ORIGINS` 只含实际前端地址或留空。启动日志若提示配置问题，按提示补齐后再启动。
- 调度：只在一个后端进程开（prod 默认开，test/local 默认关）。
- 外部接口：镁伽回调、工单数据回传按需配置令牌或 IP 白名单。经 Nginx 转发时，仅允许 Uvicorn 信任实际代理的地址，不要设置 `FORWARDED_ALLOW_IPS=*`。
- 亲和力检测 `POST /api/discovery/affinity-detection/receive` 必须配置 `AFFINITY_RECEIVE_TOKEN`，调用方在请求头 `X-Callback-Token` 中携带。未配置时接口返回 503。令牌不要提交到 Git。
- 首页天气由后端出站访问 `api.open-meteo.com`、`air-quality-api.open-meteo.com`，备用 `weather-api.site`；都不通时首页显示「天气不可用」，不影响其他功能。
- 索引命名：普通索引 `idx_<表>_<列>`，唯一键 `uk_<表>_<列>`。已有表改索引要手写 `ALTER`（`create_all` 不会给已存在的表加索引），只是改名用 `RENAME INDEX`，不要 `DROP` 后重建。
- 上传：Nginx `client_max_body_size` 不小于 `UPLOAD_MAX_MB`。文库批量上传一次请求后端最多收 500MB、990 个文件，样例 Nginx 与线上均配 500m；调小会让大批次被 Nginx 拒掉（413）。Nginx 按整个请求体计算，含 multipart 分隔和表单头，文件合计贴近 500MB 时也可能先被拒。

## 验收清单

- `crontab -l` 有本仓库的 `ensure` 与 `backup.sh` 两条；`~/backups/antibody_forge/<环境>/db/daily/` 有当天备份
- 无密钥、上传文件、`config/local|test|prod` 误提交
- env 中 `PORT` 与 Nginx `proxy_pass`、对外端口一致
- prod 定时任务已启；云之家/密码登录、血清与系统管理主链路可用
- Nginx 上传大小与 `/api` 反代、`Authorization` 正确
- Linux DRM：上传密文可解密，附件和导出文件均为密文，服务不可用时不会下载明文（日志无 `libhttpcomm.so` 等缺库错误）
- 免疫方案：左键 xlsx；已装 LibreOffice 时右键可打印 pdf
