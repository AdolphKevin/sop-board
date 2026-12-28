# 本仓真实验证手册：Flow Board

本页说明怎样经真实入口验收 `docs/sop/` 中的现行场景集。验收标准以 [docs/standard.md](standard.md) 为准，产品决定与取舍在 `.tw/decisions/`，用 `tw brief` 按任务读取。预期来自已确认的设计与场景，不来自当前实现的输出。实现者自检只用于交付准备，独立验收由未参与实现的执行者完成；两者分开留证，过程材料与证据都放在仓库外。

## 环境

- Python 3.10+、uv、Git、`lsof`、支持 POSIX 进程组的本机环境；Web 场景要 ego 浏览器（ego lite，`ego-browser` 在 PATH 上）。
- 被测版本用 `uv tool install <本仓检出>` 安装，或在检出目录用 `uv run sop-board …`。
- 不动本机正在用的版本时，把被测版本装到临时目录 `$V`，并把 `$V/bin` 放在 PATH 首位。会话读的是客户端里装的技能，所以 `agent` 入口还要把被测版本的技能链接进演示 app，并让会话只读项目设置：

  ```sh
  UV_TOOL_DIR=$V/tools UV_TOOL_BIN_DIR=$V/bin uv tool install <本仓检出>
  mkdir -p $T/app/.claude/skills && echo '.claude/' >> $T/app/.git/info/exclude
  ln -s $V/tools/sop-board/lib/python3.*/site-packages/sop_board/skills/sop-board $T/app/.claude/skills/sop-board
  cd $T/app && claude --setting-sources project
  ```
- 看板与命令都带上 `SOP_BOARD_HOME=<本轮的数据根目录>`：操作者姓名存在 `SOP_BOARD_HOME/operator`，不随 `--data` 走，不设时在演示看板改署名会改掉本机真实项目的署名。
- 每轮使用新的临时数据目录（`--data`）、新的演示仓库和空闲端口；留证后停止 `sop-board serve` 及其环境，用 `browser close` 结束本轮建的任务空间，再删除临时目录。
- 看板守护进程可以在用户终端或 agent 会话中启动。身份浏览器是 ego 里的任务空间，ego 窗口总是有界面；演示项目的身份资料 `sop-demo-merchant`、`sop-demo-merchant2` 须先由人在 ego 窗口里建立。

## 演示项目

场景集里的“演示项目”都由 `examples/demo-shop/` 生成：app（标准库 HTTP + SQLite 的退款接口与商家订单页）与 lib（退款规则）两个 Git 仓库，各有 origin 远端地址。每轮验收在新的临时目录生成：

```sh
python3 examples/demo-shop/make_demo.py $T              # 只生成 $T/app、$T/lib（ONB-01-P01 由会话自己 init）
python3 examples/demo-shop/make_demo.py $T --data $D    # 另外 init 为项目 demo，并把 data/ 模板装进 $D/demo
```

本机接入在配置完成且场景文件全部合格时一次登记已有场景。默认商城四条场景应为未执行。若有文件不合格，先打开看板，确认没有登记，修好后再读一次，核对整批登记和署名。

验收待审流程时，在新临时目录运行 `python3 examples/demo-shop/make_demo.py "$T" --data "$D" --with-pending`。接入完成后，生成器把 `materials/refund-extra.yaml` 中的两条场景插入 shop.yaml 的 SHOP-R1，保持未提交。SHOP-R1-P02 是签收第 7 天退回实付 45.50 元。SHOP-R1-P03 是下单距今 22 天、签收距今 2 天，配方用 `ordered_days=22` 与 `days=2`。验归位时另用默认生成的商城，接入后原样复制 refund-extra.yaml 到场景目录，避免同一编号出现两次。

验看板自动核对、写说明时，写场景的会话要做过一次 draft prepare 与 draft submit，看板才会接着做；只用生成器插入场景的演示项目不会自动开始。用不同会话编写与核对，留存场景核对目录里的 sop.md、rules/、findings.json，说明核对目录里的 sections/、findings.json，发布过的说明原文、处理说明及同意前后的状态。核对说明时，独立验收者自己逐行对照场景原文读一遍，不以核对会话的结论代替。分别从本机和 `--lan` 输出的非回环地址核对审阅页。浏览器宽屏与 420 像素截图、设置页三项保存结果与 HTTP 响应分开留证。验证核对能否找出第 7 天与按签收日计算的缺口时，使用默认四条场景，不加 `--with-pending`。

库存演示项目（local-environment.yaml 文件头）用 `--with-stock` 生成第三个仓库 stock（库存服务），“只搭商城”用同一份生成结果另登记一个只含 app、lib 的项目：

```sh
python3 examples/demo-shop/make_demo.py $G --with-stock --data $S                     # app、lib、stock 都登记
python3 examples/demo-shop/make_demo.py $G --with-stock --reuse --shop-only --local-only --data $T  # 只搭商城：只登记 app、lib，只要“本机”
```

演示商城给每个请求一个请求编号（`req-` 加 12 位十六进制）：每个响应（含不支持的方法等标准库处理的错误）的响应头 `X-Request-Id` 都带上它，接口的错误响应体另写在 `request_id`，商家订单页 `/orders` 页脚显示“请求编号 req-…”。商城日志每个请求一行，写时间、同一个编号、来源、请求行与状态码：本机环境在 `<数据目录>/env/<检出>/shop.log`，演示测试环境打在启动它的终端里。ACC-04 用它核对执行者把看到的编号写进 finding，开发拿编号能在日志里对上这一次请求。

场景里的简写对应演示项目的实际场景键：

| 简写 | 场景键 | 内容 |
| --- | --- | --- |
| shop#A | `SHOP-R1-P01` | API：签收 3 天的订单申请退款成功（应通过） |
| shop#X | `SHOP-R1-N01` | API：签收 8 天的订单申请退款被拒绝（本机的预埋缺陷让它失败，测试环境已修好） |
| shop#B | `SHOP-R1-N02` | API：已退款订单再次申请被拒绝（应通过） |
| shop#W | `SHOP-W1-P01` | Web：商家（身份 merchant）在订单页看到已退款订单的状态（应通过） |
| stock#K | `STOCK-O1-P01` | API：有库存时下单成功并扣减库存（库存演示项目） |
| stock#S | `STOCK-O1-N01` | API：库存查询不可用时下单返回降级提示，不生成订单（库存演示项目） |

两个数据目录登记了同一组仓库，命令都带 `--data`（`-p demo`）指定项目；两者要同时运行环境时，把其中一个 `config.yaml` 的 `environments.本机.adapter.ports` 改开（或生成时用 `--ports`），避免端口租约冲突。

### 可拉取的演示 Git 远端

验收线上口径、口径存疑、别的分支在改及团队经 MCP 查口径时，新建演示项目同时传入 `--origin-dir` 和 `--origin-port`。远端目录用单独的临时目录。端口选本轮验收端口段里空闲的一项，避开看板和演示服务。以下以空闲的 28890 为例。

```sh
python3 examples/demo-shop/make_demo.py "$T" --data "$D" --origin-dir "$R" --origin-port 28890
python3 -m http.server 28890 --bind 127.0.0.1 --directory "$R"
```

- 第二条是生成器打印的命令，在单独的终端前台运行。用 Ctrl-C 停止，即可模拟远端取不到。再运行同一命令恢复。
- 每个仓库在 `$R/demo-shop/<名>.git` 有一个裸仓库。origin 从 `http://127.0.0.1:28890/demo-shop/<名>.git` 拉取，推送走对应的本机裸仓库路径，登记的仓库身份是 `127.0.0.1/demo-shop/<名>`。首次生成已推送 main，之后每次推送会刷新 HTTP 拉取所需的信息。
- 在本机看板设置页「线上分支」选 `main`。场景里说的「合入线上分支」是在 `$T/app` 的 main 提交（来自其他分支的改动先合并），再运行 `git push origin main`。
- 这组选项用于新建。已按此方式生成的演示仓库，可用不带这组选项的 `--reuse` 另行登记。

### 资料仓库

验收资料的出处与变化（RUL-08）时，上面的生成命令再加 `--with-docs`。它另生成资料仓库 `$T/docs`（不登记进项目），`prd/` 下有演示 PRD、`decisions.md` 与 `other.md`，由同一个 HTTP 服务提供 origin。部分退款材料由测试者复制进场景目录；别人改资料用另一个副本 `$O`：

```sh
cp examples/demo-shop/materials/partial-refund.md examples/demo-shop/materials/partial.yaml "$T/app/docs/sop/"
git clone http://127.0.0.1:28890/demo-shop/docs.git "$O"
git -C "$O" config remote.origin.pushurl "$R/demo-shop/docs.git"
```

- 准备执行 `PARTIAL-R1-P01` 前，须先让该编号成为已同意。可以把示例文件提交并推到演示环境已声明的线上分支，刷新看板确认已读到。也可以由独立会话用 `draft check --sop partial-refund.md` 核对，处理批注，再在审阅页或经 `draft approve PARTIAL-R1-P01` 同意。只复制文件不会得到同意。
- 资料位置在本机设置页「产品资料」选仓库 `docs`（`$T/docs`）、分支 `main`、目录 `prd`。
- 看板按节奏取最新的资料（reference.md §9“资料的出处与变化”）。`sop prepare` 与 `run prepare` 距上一次取得满 15 秒再运行。`status` 与页面最多 5 分钟后才看得到别人的改动：初始状态要求资料已经变了的（RUL-08-P04、RUL-08-N01），先等 `sop-board status` 列出“资料变了”，再开会话或开始操作。
- Notion 测试库（RUL-08-P03、P05、N01）：由使用者在自己的工作区建一个只给验收用的库，照 rules.yaml 文件头放两条需求和两份方案，`PRD` 字段链到方案；再在 Notion 开发者门户建一个 OAuth 连接（内容权限 Read、Update、Insert content，重定向地址 `http://localhost:47290/notion/callback`）。连接的密钥填在设置页，登录与选中测试库由使用者在浏览器里完成。另一种接法是个人令牌：由使用者在 https://www.notion.so/developers/tokens 建，自己填在设置页；它看得到使用者能看的全部页面，“取消共享”那一步要改成让这个账号打不开那一页。
- 别人改 Notion 时直接在页面上改；看板距上一次取得满 15 秒才去取，命令行的 `status` 也是。登录得到的令牌在 `$SOP_BOARD_HOME/notion-oauth.json`，验收用自己的 `SOP_BOARD_HOME`，不动使用者平时用的那一份。
- 没有真实 Notion 时，环境变量 `SOP_BOARD_NOTION_API=http://127.0.0.1:<端口>` 可以把看板指向本机的模拟服务，只用于自检，不能当作验收证据。
- RUL-08-P02 的存疑在登记之后造：`sop-board doubt raise --rule 'partial-refund.md#R2' --title … --text …`，再用 `sop-board doubt decide <编号> --as 林审 --text <决定>` 记下决定。

### 两个环境与演示测试环境

演示配置声明两个环境：`本机`（adapter 拉起，基础端口 28080）与 `test`（`APP_URL`、`WEB_URL` 为 `http://127.0.0.1:28480`）。只要 `本机` 的项目（单环境项目、只搭商城、双机项目里加入产品之前的机器 B）生成时加 `--local-only`。

演示测试环境由测试者在终端启动，不归看板启停：

```sh
python3 examples/demo-shop/test_env.py $T     # 把 $T 的 app、lib 复制到 $T-test-env，修好预埋缺陷后在前台运行商城 28480
python3 examples/demo-shop/test_env.py $G     # 库存演示项目：另起库存服务 28490，商城经它下单
```

- 副本的 lib 里 `refundlib.can_apply` 改为 `<= APPLY_DAYS`，所以 shop#X（SHOP-R1-N01）在测试环境里通过、在本机环境里失败。副本每次启动时重建，数据库随之清空；演示仓库本身不改。
- 动手之前先核对，不合格时只报告、不删除任何文件：副本目录（`--dir`）与演示目录不能相同或互相包含；端口能绑定（不论占着端口的服务应答什么）；已有的副本目录须是本脚本建的（有归属标记 `.sop-board-test-env.json`）、归属同一个演示目录、记下的进程都已退出。同一副本目录同时只运行一个。
- 测试环境的商城每次启动随机生成自己的会话签名密钥：本机商城的登录 cookie（同一主机、不同端口，浏览器会一并带来）在这里验不过，两个环境各登录一次（ACC-02）。
- 商城的请求日志（每行带请求编号）打在这个终端里，用来核对入口探测与执行请求发到了哪个环境；终端输出的进程号用来核对看板没有启停它。Ctrl-C 停止。
- 启动看板和演示测试环境前，各自在终端设置 `DEMO_MERCHANT_PASSWORD`、`DEMO_MERCHANT2_PASSWORD`，取值自定，两处用相同的值。本机商城和测试环境的商城都继承启动者的环境变量。缺少某个变量时商城照常启动，对应账号无法登录。
- 数据配方 `seed-order` 在 `本机` 写本检出的演示 SQLite；写明可用环境 test 之后，在测试环境经 `APP_URL` 的 `POST /api/orders` 写订单。
- 现状命令 `orders`（`state.py`）只读列出本检出演示 SQLite 里的订单与退款状态，每轮准备时写进 brief 的「测试数据现状」；没有写可用环境，在 test 里写明本轮没有取得。它把 `DEMO_SEED_TOKEN` 写进输出，用来核对 brief 与 `state.jsonl` 遮蔽了凭据取值。
- 一台机器同一时刻只能跑一份演示测试环境（端口固定）；演示项目与库存演示项目轮流用，或用 `--port`、`--stock-port` 换端口并同步改 `environments.test.addresses`。

`--data` 时脚本合并 init 写入的 `repos`、`identities` 与 `data/config.yaml`（库存演示项目用 `with-stock/config.yaml`），复制 `env.py`、`worktree.py`、`seed.py`、`probe.py`、`state.py`；被测版本不在 PATH 上时加 `--sop-board "uv run --project <本仓检出> sop-board"`。启动看板守护进程时还要设置 `DEMO_SEED_TOKEN`，取值自定，供数据配方使用。验证运行时安装或缺失时，看板与 CLI 都设同一个临时 `SOP_BOARD_HOME`。

### 双机项目

onboarding.yaml 文件头的“双机项目”在一台机器上模拟两台：一个 docker 起的 PostgreSQL、两个 `SOP_BOARD_HOME`（各自的数据根目录、`machine.json` 与 `evidence/`）、同一份演示仓库的两个 clone。只操作为验收新建的容器与卷，用不常见的端口和带前缀的容器名，结束时删除。

```sh
# 共享库：ONB-04 用 PGPASSFILE
docker run -d --name sbv-pg -p 127.0.0.1:55432:5432 -e POSTGRES_USER=sopboard -e POSTGRES_DB=sopboard \
  -e POSTGRES_PASSWORD="$PW" -v sbv-pgdata:/var/lib/postgresql/data postgres:16
printf '127.0.0.1:55432:*:sopboard:%s\n' "$PW" > $T/pgpass && chmod 600 $T/pgpass && export PGPASSFILE=$T/pgpass
# 机器 A（操作者 林甲）与机器 B（操作者 周乙）
SOP_BOARD_HOME=$HA sop-board operator set 林甲
SOP_BOARD_HOME=$HB sop-board operator set 周乙
SOP_BOARD_HOME=$HA python3 examples/demo-shop/make_demo.py $TA --data $HA --shared-database 127.0.0.1:55432/sopboard/sopboard
SOP_BOARD_HOME=$HB python3 examples/demo-shop/make_demo.py $TB --clone-of $TA --project shop-b --ports 28300 --local-only --data $HB \
  --shared-database 127.0.0.1:55432/sopboard/sopboard     # B 只声明本机；加入产品时预填 test
SOP_BOARD_HOME=$HA sop-board init demo --new            # 在 $TA/app 运行；输出产品 ID
SOP_BOARD_HOME=$HB sop-board init shop-b --join <ID>     # 在 $TB/app 运行
SOP_BOARD_HOME=$HA sop-board serve demo --port <端口A> --lan
SOP_BOARD_HOME=$HB sop-board serve shop-b --port <端口B> --lan
```

- `--clone-of` 让 B 的仓库从 A 的仓库 clone：origin 保持演示地址（登记时核对的仓库身份），另有远端 `peer` 指向 A 的仓库；“A 提交并推送，B 拉取”就是在 A 提交、在 B 的仓库 `git pull peer main`。
- 两边的本机环境同时运行时用 `--ports` 错开 `environments.本机.adapter.ports`；两边的 test 都指向同一份演示测试环境。机器显示名在第一次需要时生成为“操作者@主机名”，所以先设操作者再登记。
- 两个看板用同一个 ego。任务空间按“sop-board <项目> <身份>”命名，两个数据根目录里的项目同名时会找回同一个任务空间：两边同时执行 Web 场景时给其中一边的项目换个名字，或让两边轮流用。
- “内网设备”在同一台机器上用 `--lan` 打印的实际非回环地址访问代替，记录里写明是替代做法。
- 共享库的只读查询：`psql -h 127.0.0.1 -p 55432 -U sopboard -d sopboard -c "…"`；停启共享库：`docker stop|start sbv-pg`。

## 第二段验收材料

### 入口探测与受阻原因

在被测实现的基础和库存演示项目中新建临时数据目录。两份生成配置都给 api、web 使用演示探测脚本 `probe.py`，分别检查当前检出的 `APP_URL` 和 `WEB_URL`。最小健康检查用 API 的 `GET /api/orders?id=probe` 与 Web 的 `GET /`，从真实响应核对可读的订单查询 JSON 或页面，无须登录、造数据或依赖库存。探测脚本的参数是入口名，放在项目数据目录，由生成器复制；示例声明为 `probe: [python3, probe.py, api]` 和 `probe_timeout: 10`。

- 令某个入口在环境“本机”不健康：在 `<数据目录>/env/<检出>/<入口>.probe-fail` 放一个空文件，再运行探测（标记只对本机起作用；测试环境的入口不健康用停掉演示测试环境代替）。脚本返回非零，输出含入口与检出以及标记 `demo probe unavailable`；移除本次创建的标记即可恢复。模拟超时用同目录 `<入口>.probe-slow`，令脚本等待超过 1 秒，设置探测超时为 1 秒；取证后移除标记。材料应让两个入口和两个检出的标记互不影响。用探测报告和地址变量证明用的是请求所属检出；隔离演示脚本的诊断输出可保留实际端口。
- ACC-03-P02 先只令 Web 入口不健康（只执行 API 场景并登记排除项），再在准备之前令两个入口都不健康（拒绝准备）。探测开关只控制探测结果，实际请求故障由隔离演示环境提供。
- 核对原因类别时，留存环境或业务阻点原始证据。前置数据失败可在独立终端用临时移除演示配方所需凭据的环境运行 `fixtures run`，按真实错误裁决。观察能力缺失用隔离演示场景要求的一项当前未提供的观察，记录确认的预期及缺口。场景有疑义用仓库外保存原文、只在临时演示仓库置入审核材料，取证期间保持该内容不变。外部依赖的连续重试可在完整库存演示中于每轮准备成功后使库存服务无响应，经商城下单入口观察依赖故障，复原库存后再开始新一轮。
- 等人处理可用受控演示入口要求测试者代为点击一次同意或提交仅在测试者手中可见的验证码，执行者抵达验证步骤即停止。此项验证需要真实出现人等条件；在替代材料里仅写入一条模拟行可自检 CLI 字段与队列，留证时写明替代范围。凭据取值不进入证据。每轮点名或自动选取前，记录场景原指纹、状态、待人处理编号及结果原因，避免旧记录影响连续计数。

### 裁决、退出和续跑

真人操作 CLI 时，按场景运行 `run begin`、用演示入口取证，再写唯一的结果行执行 `run verdict`。对本机暂记的场景重做时，保留先前输出及证据，重新开始，原子更新 JSONL 中该场景的一行后裁决。核对重做前进度有暂记、业务库和待人处理没有相应记录；有通过或失败后，重试原行核对编号，修改该行再裁决及再次开始均应被拒绝。为继续验证保留原始结论行。提交前后分别核对其余暂记项与业务库记录；`run wait --run N --timeout 1` 可读仍在执行的进度快照，保留退出码 3。用短 `scenario_timeout` 验超时，另记录未设置时 brief 的 900 秒。修好缺陷后的复验须另启未参与修复的会话。

- 自检续跑或收尾时可以在临时目录把测试启动器的 PATH 首位指向模拟 Claude 的可执行文件，守护进程以同一 PATH 启动。替身从传入的 `--session-id`、`SOP_BOARD_LAUNCH` 和收到的提示词认出本轮。按启动目录尝试序号执行当前步骤，记录每次开始、退出码及结果编号。调用真实 sop-board CLI，执行演示订单时也用真实演示入口取证。启看板前可设 `SOP_BOARD_RETRY_DELAY=1` 缩短间隔。各场景的退出模式写入脚本的临时参数或环境，勿改随包执行提示词。
- 续跑模式中，第一次准备后裁决 shop#A，开始 shop#B 并留下本轮唯一带前缀的测试订单，然后退出 0；第二次重复 prepare、先核对或还原该订单，遇到真实的前置数据阻点后暂记 shop#B 受阻，以非零退出；第三次准备取回原运行，恢复数据，重做 shop#B 并裁决余项，随后提交。第二次只有本机暂记，用它核对是否进入第三次续跑。无进展模式只写完整结果行并退出 0；上限模式使用库存演示项目和五条范围，前三次各登记一条结论，第三次另暂记 shop#W 未执行并留下 stock#K 的残行。核对放弃后未登记与未裁决分别计数，待人处理列出 shop#W 的类别及原因。主动停止模式让进程在一条结论已登记、另一条暂记后等待，从另一个终端经 `launch stop --launch N` 停止，再明确放弃运行。
- 独立验收真实客户端时，恢复到已登录的 Codex 或 Claude Code，记录启动对应的真实命令行、PID、会话记录和证据。用隔离演示项目的验证技能说明本轮停在第几条结果、哪次允许正常结束以及如何还原专用订单。正常退出须看到客户端实际退出码 0；需要非零退出时，验收者观察目标裁决完成后从独立终端结束该次启动的客户端进程，避开会取消续跑的 `launch stop`。演示验证技能仅控制测试断点和测试数据，依旧运行真实客户端、Flow Board 和演示入口。无法控制真实客户端分支时，把对应场景列为未执行，保留替身结果为实现者自检。
- 启动进度以 `launch status` 与 `run wait` 核对，统计以 `launch stats --launch N` 核对，逐条耗时从本机的开始及最终裁决时刻独立算出。并列保留 `attempts.json`、各次提示词、运行摘要及看板证据。只有在真实入口完整操作并核对用户看到的结果的结论才可计入独立验收。

### 活动文件

在主检出用 CLI 保持一个 prepared 运行，再在另一检出发起一个仍在运行或等待的启动，用 `activity --json` 查两个检出。隔离共享库容器停用期间复查，核对同一批活动仍可读且更新时间在推进。

核对过期、退出、缺失与无效格式时，只对没有守护进程运行的隔离临时数据目录使用快照副本。过期副本把时间调到 10 秒之前并写一个已知存活的测试进程号；退出副本用当前时间及已确认退出的进程号。保存文件、JSON 输出及实际退出码。正常停止后再查文件不存在且返回未知。脚本用 `activity` 判空闲时只认退出码 0。

## 入口

场景的 `verify` 引用以下入口：

| 入口 | 操作 | 观察 | 证据 |
| --- | --- | --- | --- |
| `cli` | 在临时项目中运行安装后的 `sop-board` 命令 | 标准输出、错误输出、退出码、监听地址与端口、数据目录与产品仓库中的文件 | 命令原文、完整输出、目录清单与文件摘要 |
| `api` | 用 curl 调用运行中的看板，分别从本机地址和 `--lan` 打印的实际非回环地址发出（地址变量 `SOP_BOARD_URL`） | 状态码、响应头与响应正文 | 请求与原样响应 |
| `web` | 用浏览器打开看板并按场景操作；内网访问用另一台机器上的浏览器（地址变量 `SOP_BOARD_URL`） | 页面显示的数值、列表与提示 | 截图 |
| `agent` | 在临时项目中新开 Codex 或 Claude Code 会话，用自然语言提出请求，按需回答 | 会话记录、数据目录与产品仓库中的文件、命令输出、`git status` | 会话记录导出、生成的文件（凭据脱敏）、命令输出 |

## 留证与结论

- HTML/JSON 自检与浏览器操作分开留证；交验收前，回环地址和实际非回环地址都要冒烟。
- 每条场景记录执行者、实现者、分支与场景指纹；actual 逐条写 expected 与 forbidden_effects 实际看到了什么，证据是截图与原样响应、输出。
- 如实区分通过、失败、受阻、跳过、未执行、未裁决；卡住另记原因类别、待人处理编号和解决说明。只通过了子集时，不写成整批完成。
- 真实模型、浏览器或沙箱外操作无法运行时，保留未执行范围；模拟材料逐项注明，不能当作独立验收。

## 设置接口的演示材料

只登记的演示项目：运行 `python3 examples/demo-shop/make_demo.py "$T/repos" --data "$D" --registered-only`。
生成器只用 init 写入 repos 和 identities，同时复制 env.py、worktree.py、seed.py、probe.py 与 state.py；完整的候选配置参考 examples/demo-shop/data/config.yaml。
设置接口契约见 reference.md“设置接口”。

设置页接入前的双机：按上文生成 A、B，但两条生成命令都省略 --shared-database，并且不运行 init --new/--join。
两边配置合格但未绑定共享库。让两边所有命令及看板的 PGPASSFILE 指向同一个空文件（权限 600）。
另起空 PostgreSQL；密码随机生成，只存临时文件，通过容器的 POSTGRES_PASSWORD_FILE 读入，不把取值放进命令行或证据。
测试者从临时文件取得密码，经共享库测试和接入接口提交；接口响应与截图中核对密码不出现。
验收者自行选择未被占用的容器名、卷名、数据库端口、看板端口与环境端口；结束时只清理自己创建的资源。

本机配置与 config.yaml.prev 含密码时为 600；不读取或修改 ~/.pgpass。
浏览器操作、真实 HTTP 自检与独立验收分别留证，按实际执行入口和执行者报告覆盖范围。

### 设置页（ONB-03）

用双环境演示项目启动 `serve demo --data "$D" --lan`，启动环境设好 DEMO_SEED_TOKEN、DEMO_MERCHANT_PASSWORD。浏览器操作用看板的身份浏览器（ego 任务空间），经 `sop-board browser do` 进行。

在本机设置页“验收环境”添加 test 环境的入口地址并保存，保存前后保留截图及不含凭据取值的请求、响应；核对 config.yaml 里只多了这个环境，工作台与 `status` 列出两个环境，`run prepare --env test` 可选。

内网权限用 --lan 实际打印的非回环地址：浏览器截图顶栏没有设置，页面直访与 GET/POST 设置接口均为 403 local-only，不带配置；另存跨源本机 POST 的 cross-origin 响应和配置摘要不变的证据。程序从临时文件读共享库密码与凭据取值，逐个搜索页面源码、设置响应、status 与 serve 输出、内网工作台 HTML 与 /api/board，只输出命中文件与计数。

### 共享库（ONB-04）

使用上面“双机项目”的材料：两个数据根目录、空 PostgreSQL、PGPASSFILE。A 运行 `init demo --new` 新建产品，经演示真实入口验收两条场景并提交；B 运行 `init shop-b --join <ID>` 加入，核对 B 的工作台与 `scenario show` 列出 A 的结论（分支、环境、产出机器），test 环境随产品定义预填到 B 的本机配置。停掉共享库容器（`docker stop sbv-pg`）后核对业务命令与看板页面写明连不上、本机的环境与浏览器命令照常；恢复后照常，期间的操作不补写。实现者自检如实登记，独立验收另由未参与实现者执行。真实 Codex/Claude 会话引导属于 ONB-01-P01，未新开客户端执行时明确记未执行。
