# 为项目搭建 Flow Board

这份指引随 Flow Board（命令 `sop-board`）发行，Codex 与 Claude Code 共用，在开发者自己打开的会话里完成搭建。业务验收标准以 [docs/standard.md](https://github.com/AdolphKevin/sop-board/blob/main/docs/standard.md) 为准；测试账号的凭据只经环境变量传递。共享库密码由使用者在本机设置页保存，或由本机密码文件提供；会话不读取、不输出 config.yaml 的 `shared_database.password`、`notion.token`、`notion.client_secret` 与 `notion-oauth.json`。

## 1. 安装与登记

```sh
uv tool install <看板的本地检出或发行来源>
sop-board skills install          # 把 sop-board、regression-distill 链接到两个客户端
```

先读 sop-board 技能「先问清再动」的接入项，收到开发者的答复后登记项目。

### 接入边界

- **产品仓库只读**。只查看现有文件与 Git 状态（例如 `git --no-optional-locks status --short`）。不要在产品仓库写任何文件，连试探写入权限的临时文件也不要建。只运行不会往仓库写文件的命令，适配脚本的日志与临时文件放在看板数据目录。
- **凭据只核对变量名**。用 `sop-board check` 或只检查是否设置的方式（例如 `test -n "${APP_TOKEN:-}"`）核对。不要打印环境变量取值，也不要在回复里引用源码中的凭据取值。
- **通过命令确认数据位置**。数据根目录由命令按 `--data`、`SOP_BOARD_HOME` 选择。用 `init`、`status`、`check` 的输出确认项目与配置，别直接列出或读取数据根目录（包括 `~/.sop-board`）或其中的其他项目。按本指引把配置和适配写到 `init` 返回的本项目目录。

```sh
sop-board init <项目> <仓库目录>... [--data <根目录>]
```

仓库可分散在任何位置。init 逐个核对工作树根目录与 origin，全部合格才建立 `<根目录>/<项目>/`（缺省根目录 `~/.sop-board`），其中有 `project.json`、`config.yaml`、`board.sqlite3`。旧版数据目录直接拒绝，不迁移。本机状态格式为 8、业务记录仍为格式 7 或 8 时，按第 7 节原地升级业务记录库。本机操作者缺省取 `git config user.name`，需要时用 `sop-board operator set <姓名>` 设置一次，之后所有登记自动以它署名。

有 Web 入口时另需 ego 浏览器（ego lite）：确认 `ego-browser` 在 PATH 上。每个 Web 身份对应 ego 的一份资料，资料只能由人在 ego 窗口里建立；请开发者建好，把资料名称写进身份的 `profile`。多个身份可以共用一份资料（共享 cookie 与缓存），各自有独立的任务空间。

当前会话不能写数据目录时，Codex 用 `--add-dir <数据目录>`，Claude Code 用 `/add-dir <数据目录>`。

登记后即可按第 6 节启动看板，在本机看板顶栏的“设置”里逐项补全；也可由会话按下文直接编写 config.yaml 与适配脚本。配置尚不完整不妨碍启动看板。

## 2. 查清实际环境

沿用登记前已确认的环境。看板能在本机按检出拉起的环境写成 `本机`（声明 adapter）；已经部署好的测试、生产等环境只写各入口在那里的地址，启停归环境自己。

从仓库、启动配置、文档和开发者说明查清服务、依赖、启动顺序、端口与入口地址，用实际监听端口和服务响应交叉核对；已经部署好的环境向开发者确认各入口地址与账号。按标准第 2、3 节查清环境与依赖、可重复数据、执行与观察、证据、清理、账号类别：每次都要照做的写进入口说明（第 3 节），其余事实写成产品备注（第 5 节）。产品仓库已有验证手册时，入口说明可以引用它的章节。本机环境的每个服务记一句业务说明（测试同学和执行会话靠它把“库存查询不可用”这类场景起点对应到服务）以及能否在运行中单独停启，写 `environments.本机.adapter.services` 时照抄。

## 3. 写 config.yaml

```yaml
repos:                      # 别名 → main 检出的绝对路径（init 已写好）
  app: /absolute/app
  lib: /another/lib
identities:                 # 别名 → 规范化的 origin 身份（init 已写好，origin 变了即不合格）
  app: github.com/acme/app
  lib: github.com/acme/lib
scenarios: {repo: app, path: docs/sop, online_branch: main}   # 场景文件、业务 SOP 与 regression.yaml 所在目录；online_branch 可选：线上代码所在的分支，线上口径取自它
entries:
  api:
    surface: http
    address_env: APP_URL
    probe: [python3, probe.py, api]          # 可选：使用 APP_URL 做只读入口健康检查
    probe_timeout: 10                       # 可选：1～3600 秒，缺省 10
    operate: "按 app 仓库 docs/operations/verification.md 第 2 节 api 入口操作"
    observe: ["按同手册第 3 节核对响应与禁止副作用"]
    evidence: ["按同手册第 3 节保存原样响应（状态行、响应头与正文）"]
    isolation: "按同手册第 4 节准备隔离数据，留证后清理"
    credential_env: [APP_TOKEN]             # 可选：只写变量名
  web:
    surface: web
    address_env: WEB_URL
    operate: "按同手册第 2 节 web 入口操作"
    observe: ["按同手册第 3 节核对页面上显示的内容"]
    evidence: ["截图"]
    isolation: "按同手册第 4 节"
    identities: [{id: merchant, label: 商家, profile: shop-merchant, limits: {logins_per_day: 5}}]   # 可选：profile 是 ego 资料的名称或编号（可共用）；real: true 表示真实账号；不写 identities 时在入口上写 profile，供 default 身份
scenario_timeout: 900                     # 可选：停滞提醒（进行中的场景多久没有新裁决），1～86400 秒
environments:                               # 至少一个环境：名称 → 声明
  本机:                                      # 名称固定：看板按检出拉起的环境，只有它声明 adapter
    about: 看板在本机按检出拉起的商城
    adapter:
      env: [python3, env.py]                # 必填：按检出启动环境（相对数据目录的脚本）
      ports: [8000, 3000]                   # 环境监听的基础端口
      port_step: 100                        # 可选：每个检出的端口偏移步长；0（缺省）表示各检出共用端口、轮流使用
      worktree: [python3, worktree.py, create]  # 可选：sop-board checkout create 用它建立多仓 worktree
      cleanup: [python3, worktree.py, cleanup]
      ready_timeout: 180
      services:                             # 可选：环境里的服务，名称 → 业务说明与能否在运行中停启
        api: {about: 订单与退款接口, stoppable: false}
        search: {about: 商品搜索, stoppable: true}
      service_timeout: 60                   # 可选：env stop|start 等服务状态变为目标值的最长秒数（缺省 60）
  test:                                     # 已经部署好的环境：看板不启停，只用入口地址
    about: 团队测试环境
    addresses: {APP_URL: "https://api.test.example.com", WEB_URL: "https://shop.test.example.com"}   # 入口的 address_env → 地址
    credentials: {APP_TOKEN: TEST_APP_TOKEN}   # 可选：这个环境的账号不同时，凭据变量改取哪个环境变量的值
snapshot_exclude: {app: [docs/test-cases/, tests/]}   # 可选：不影响产品运行的材料
agents: {run: {runner: claude, model: sonnet}, default: {runner: codex}}   # 可选：看板启动无头会话用哪个代理
fixtures:                                   # 可选：前置数据配方与测试数据现状
  environment: 本机测试库
  scope: [测试订单]
  recipes:
    - {name: seed-order, title: 准备测试订单, params: {order_id: 订单号}, creates: [订单], run: [python3, seed.py]}   # 可加 environments: [本机, test]；不写时只在本机可用
  state:                                    # 可选：只读命令，准备运行时取得测试数据现状写进 brief（第 5 节）
    - {name: orders, title: 测试店铺的订单与退款状态, run: [python3, state.py]}   # 可加 timeout、entries、files、environments
```

只声明一个环境时，准备运行缺省用它；声明了多个时，`run prepare|launch` 与 `browser open --headed` 都要带 `--env <名称>`，用使用者说过的那个，这个分支还没验过时问一次。只有环境 `本机` 由看板停启服务；在别的环境里，起点要求依赖故障的场景记未执行。数据配方与临时写入（`fixtures.adhoc_environments`）写明可用的环境，没写的只在 `本机` 可用；配方、入口探测与启动的会话在别的环境里拿到 `SOP_ENVIRONMENT` 与该环境的入口地址变量：看板先去掉继承来的各入口地址变量与换了来源的凭据变量，再注入这个环境的值，所以探测与配方脚本只读本环境的地址，缺了就报错，不回落到本机的地址；运行准备时把地址与凭据来源固定下来，准备后再改配置只影响之后的运行。项目只验已经部署好的环境时可以不声明 `本机`，这时没有 adapter，看板不启停任何环境。

`snapshot_exclude` 只放不参与产品运行、但会写进仓库的文件，例如被测服务生成的缓存或日志：它们不计入产品快照，环境不会因此重启。`regression.yaml` 引用的测试文件会自动排除。

## 4. 写适配（环境“本机”）

只有环境 `本机` 需要适配。`adapter.env` 由看板守护进程按检出在前台运行，结束时收到 SIGTERM（整个进程组），须停止自己启动的服务。输入变量：

| 变量 | 含义 |
| --- | --- |
| `SOP_CHECKOUT` | 检出名称（main 或 worktree 名） |
| `SOP_REPO_<别名>` | 本检出各仓库目录（别名大写，`-` 换成 `_`） |
| `SOP_BASE_<别名>` | 登记的 main 仓库目录 |
| `SOP_PORT_OFFSET`、`SOP_PORTS` | 端口偏移，以及偏移后的端口 JSON 数组 |
| `SOP_ENV_LOG_DIR` | 本检出的日志目录 |

服务就绪后输出一行 `sop-board: ready`，可在同一行附 JSON 给出本检出的入口地址：`sop-board: ready {"APP_URL": "http://127.0.0.1:8100"}`。输出就绪即环境可用，不要求每个服务都在运行：本机暂时没搭的服务照常跳过，用不到它的场景照常执行。项目的服务无法换端口时保持 `port_step: 0`，看板会让检出轮流使用同一组端口，冲突时直接报告占用者。

**入口探测**：给需要检查的入口声明 `probe`。把只读命令写成 argv 数组，一个元素一个参数，从项目数据目录执行，不经过 shell。命令使用上表的检出变量及环境就绪行给出的实际地址；在别的环境里探测时拿到该环境声明的地址与 `SOP_ENVIRONMENT`，没有 `SOP_ENV_LOG_DIR`。选一个使用者实际会用的最小请求，健康退出 0，失败退出非零，输出简短的响应或错误线索。检查入口本身所需的依赖即可，保持数据、登录态和服务启停原样。用 `sop-board env up` 后的 `sop-board env probe <入口>` 核对每套检出的地址和响应。

声明了 `adapter.services` 时，适配还要按服务契约工作（没声明时只看整体就绪与否）：

- **上报状态**：每个声明的服务把状态写到 `SOP_ENV_LOG_DIR/services/<名称>.state`，内容是 JSON `{"state": "running|stopped|absent|crashed", "log": "<日志路径>"}`，状态变化时改写（先写临时文件再换名）。`absent` 表示本机没有搭建（例如这个检出没有登记对应仓库），`crashed` 表示意外退出，附日志路径。没有状态文件的服务显示“未上报”。
- **响应停启**：看板在同一目录写 `<名称>.request` 表示请求停止该服务，删除它表示请求启动。适配轮询这个目录（建议每 0.2～1 秒），停或启完成后改写状态文件；看板等状态变为 `stopped` 或 `running` 才返回，超过 `service_timeout` 返回 `service-timeout` 并撤回停止请求。只有 `stoppable: true` 的服务会收到请求。
- **意外退出**：服务意外退出时写 `crashed` 与日志路径，不自动重启；其他服务与整个环境照常运行。
- 看板在启动环境前与停止环境后清空 `services/` 目录。

`adapter.worktree` / `cleanup`（可选，须同时声明）沿用既有契约：输入 `SOP_TASK_DIR`、`SOP_FIX_BRANCH`、`SOP_REPOS`（逗号分隔）、`SOP_BASE_<别名>`，可选 `SOP_BASE_COMMITS`，清理时另有 `SOP_WORKTREES`。worktree 最后一行输出 `{"repos": {别名: 路径}, "env": {变量: 值}}`。不声明时用 `git worktree add`。开发者自己建的 worktree 不需要适配，在其中运行命令即自动识别为检出。

## 5. 写产品备注

执行会话只读 Flow Board 给的材料：场景、入口说明（`operate`、`observe`、`evidence`、`isolation`）与产品备注。入口说明写每次都要照做的操作与留证方法；其余要告诉执行者的事实写成产品备注，例如怎样登录、数据在入口上哪里看、请求编号或 trace ID 显示在哪里、哪些现象是已知噪声、哪些测试对象可以临时改：

```sh
sop-board note add --text "<一条事实>" [--entry <入口> | --file <场景文件>]
sop-board note list
```

备注按产品存在业务记录库，同一产品的各台机器共用，新成员加入产品后直接可用。执行会话会在运行中补充备注（标为未经人确认，确认前只下发 7 天）或报告某条与实际不符；`status` 与看板的「产品备注」页列出这些，由人在备注页或用 `note confirm|edit|remove` 处理。

测试数据现在怎样（哪个店铺连在哪个品牌、某账号属于哪些组织、当前编号）会被验收运行自己改掉，不写进备注：在 `fixtures.state` 声明只读命令，准备运行时看板按本轮用到的入口（`entries`）与场景文件（`files`）运行有关的几条，把输出写进 brief 的「测试数据现状」，执行者在一组开始前用 `sop-board fixtures state --run N` 重新取得。命令按项目自己的办法只读查询（只读账号、只读事务），输出只写执行者核对起点要用的对象与关系，凭据取值会被遮蔽；写好后在本机用 `sop-board fixtures state <名称>` 核对输出。备注里只写测试对象的名字和用途，例如“组织 A 是验收专用组织，可以临时改”。

## 6. 启动与核对

Claude Code 会话在后台运行 `sop-board serve <项目>`。Codex 会话在沙箱里时，由开发者在自己的终端启动；会话不要申请提权自行启动，因为会话结束时它启动的看板进程也会退出。向开发者说明原因并给出 `sop-board status --json` 的 `daemon.command` 中完整的启动命令（例如 `sop-board serve demo`）。等开发者回复已启动，再运行 `sop-board status --json` 确认 `daemon.running` 为 true，随后运行 `sop-board check`。

```sh
sop-board serve <项目> [--lan]   # 守护进程：网页、按检出的本机环境、浏览器、无头会话
sop-board stop|restart [项目]    # 停止看板；或换守护进程（ego 任务空间、会话与进行中的运行保留，环境重新拉起）
sop-board check                  # 配置、当前检出的本机环境就绪（列出没在运行的服务与缺失的入口地址，不算失败）与其他环境的入口地址、ego 浏览器与身份声明的资料
sop-board status
```

看板每个页面顶上写着现在看的是哪个迭代，点它换到别的迭代。首页只有三块：要使用者定的、AI 替他定的、结果。想查某条场景怎么验的看“工作台”，查规则原文看“业务 SOP”。给使用者看板地址时用 `status --json` 的 `home_url`，打开就是这个分支的首页。

`--lan` 让测试同学从内网访问：他们能查看、复测标注、回答要定的事、批注场景与说明、上传用例或 SOP；发起执行与沉淀、设置与撤销处置只在本机。

向开发者报告已验证的事实、推断及依据、待回答的问题、适配依赖的外部工具、已写的产品备注。按 sop-board 技能「每次都适用」逐条报告待执行场景。开发者确认后开始使用。

## 7. 多人共享验收记录（可选）

团队要共用验收记录时，各机器直连同一个 PostgreSQL；没有现成的，就在一台常驻机器上用 docker 起一个：

```sh
docker volume create sopboard-pgdata
docker run -d --name sopboard-pg --restart unless-stopped -p 5432:5432 \
  -e POSTGRES_USER=sopboard -e POSTGRES_DB=sopboard -e POSTGRES_PASSWORD="$SOPBOARD_PG_PASSWORD" \
  -v sopboard-pgdata:/var/lib/postgresql/data postgres:16
# 每日备份（crontab）：0 3 * * * pg_dump -h <主机> -U sopboard -d sopboard -Fc -f ~/sopboard-backups/sopboard-$(date +\%F).dump
```

每台机器：

1. 首选本机看板的“设置 → 共享记录库”：使用者填写主机、端口、库名、用户名与密码，点“测试连接”，再选择加入或新建产品。页面列出产品名称、创建人、有结果的场景数、最近写入时间与本机场景重合数，由使用者判断归属。
2. 设置页把密码保存在本机数据目录 config.yaml 的可选 `shared_database.password`，文件与上一份副本权限为 600；页面只显示“已保存”，可以重填或清除。会话不经手密码。使用者也可照旧省略 password，用 `~/.pgpass`（权限 600）或 `PGPASSFILE` 提供，工具不会抄入配置。
3. 已写好连接但尚未绑定时，运行 `sop-board init <项目>` 列出产品并以 `product-choice-required` 结束。问使用者加入哪个产品或新建，再运行 `init <项目> --join <ID>` 或 `--new [--product <名称>]`，用 status 核对。不要按 origin、目录名或重合数自行绑定。
4. 绑定提示的两件事照实告诉使用者：本机已有的结果不带入共享库；`regression.yaml` 引用、但本机没有登记的仓库别名。加入已有产品时，产品里有、本机还没有的入口与“本机”以外的环境（名称、业务说明、入口地址）预填进本机 config.yaml；`本机` 的 adapter 由本机自己写。
5. 看板以 `sop-board serve <项目> --lan` 启动，别的机器才能读取本机产出的证据。断开和重新接入也在本机设置页操作。

认证失败返回 `database-authentication`，请使用者在设置页改密码。连不上共享库时业务命令与页面返回 `database-unreachable`，`env`、`browser` 照常；表结构版本不符时返回 `database-version`。

业务记录库格式比当前版本旧时（`database-version`），用 `sop-board database upgrade --dry-run` 查看升级计划，确认后去掉 `--dry-run` 升级；命令随后整理本机状态（升级前准备的运行记为“本机”，升级前准备的沉淀标为放弃）。共享库由维护者核对各机器的看板和未提交运行后统一升级一次，其余机器换上新版后各自运行一次 `database upgrade` 整理本机状态。库比程序新时先更新 sop-board。产品仓库里旧版的 `regression.yaml`（version 1）按参考手册 §12 改写成格式 2。

## 8. 让全团队查线上口径（可选）

测试、产品、项目经理不执行场景，他们要的是线上代码现在实现的业务规则。做两件事：

1. 接入完成后，问使用者线上代码在场景仓库的哪个分支，写进 `scenarios.online_branch`（或本机设置页“线上分支”）。`sop-board rule list` 能列出规则即生效；返回 `online-branch-not-found` 时核对分支名与这个仓库能否 fetch。
2. 在一台常开、内网地址固定的机器上以 `sop-board serve <项目> --lan` 运行看板。看板的“线上口径”页列出 MCP 地址与各客户端的接入命令，把它发给团队成员；他们的 agent 就能查口径、查场景、提出口径存疑。口径存疑由人在这个页面署名决定，写回业务 SOP 的做法见随包技能的 references/rules.md。

## 9. 资料或规则单方面改了有提示（可选）

写业务 SOP 用的资料（PRD、原型说明、口径清单）放在单独的 Git 仓库里，或固定在某个分支上时，问使用者它在哪个仓库、分支和目录，写进 `sources`（或本机设置页“产品资料”）：

```yaml
sources: {repo: /absolute/docs, branch: main, path: prd}   # repo 是资料仓库在本机的副本，不写进 repos；path 省略时整个仓库都是资料
```

之后登记的业务 SOP 记下每份资料的出处，规则引用的资料原文由看板逐字核对。引用的那句话在资料里改了，或规则改了口径而资料里没有写时，`status`、`sop prepare`、`run prepare` 与看板的业务 SOP 页都会指出是哪条规则、哪句话。处理办法，以及已有的业务 SOP 怎样和资料对齐一次，见随包技能的 references/author-sop.md。资料要是文本（Markdown、HTML、代码都行），Word 和图片核对不了。看板只读取资料仓库，不改它。每台机器各填自己的副本。资料和代码放在同一个功能分支上一起改的，不用填。

团队把需求和方案写在 Notion 里的，请使用者在本机设置页“产品资料”连接一次，两种方式选一种，怎么拿到要填的内容页面上都写着：

- **个人令牌**：使用者在 Notion 里给自己建一个，填进来。他能看的页面都读得到，需求或方案由别人写、自己只能看时选这种。工作区不让普通成员建时，由管理员开。
- **登录**：填团队 Notion 连接的 ID 与密钥，在浏览器里登录并选中需求和方案所在的页面。要对这些页面有完整权限才选得了。

令牌、密钥与登录都由使用者自己填。连接只管能读到，用哪几份文档，在写业务 SOP 时给出需求链接：每个迭代各用各的，上线之后不再比较。Git 仓库和 Notion 可以都接。

## 交给开发者的产品仓库约定

把下列约定交给开发者，由开发者决定是否加入自己的 AGENTS.md。接入会话只在 Flow Board 数据目录登记和搭建，产品仓库里的文件（包括 AGENTS.md 与 CLAUDE.md）一律保持原样。

> 新需求写 SOP 或场景前，先核对已有 SOP 与场景的业务交叉，预期随之改变的已有场景一并修改。分几步实现时，开工前按事实定下每一步做完就验还是并到后面一起验，告诉使用者；推迟验收的步骤报告为未经独立验收；先前通过、但被后续步骤重做了实现的场景，交付时要么已沉淀且交付前由使用者确认项目自己的测试通过，要么在统一验收时列入范围重新执行。缺陷按项目自己的流程修复，修好后由未参与修复的会话重新执行场景（`sop-board run launch`）。宣布可以验收之前，运行 `sop-board status`，说明失败、受阻、跳过与未执行的场景数，由独立会话经真实入口执行（`sop-board run launch`）。另报由人验收和搁置的数量与清单，JSON 中对应 `counts.disposed` 与 `disposed`。场景文件在 `docs/sop/`，预期只随业务规则改变。资料没写明的口径，会改变用户平常看到的结果的和难以撤回的由使用者定，动手前一次问完，其余由 AI 按建议定并登记（`sop-board choice add`）。登记由本机操作者自动署名，不必询问确认人。
