---
title: "一台机器一套本机环境，多个 Agent 轮流和并行使用"
scope: ["self:src/sop_board/envs.py", "self:src/sop_board/gate.py", "self:src/sop_board/browsers.py", "self:src/sop_board/runs.py", "self:src/sop_board/server.py", "self:src/sop_board/launcher.py", "self:src/sop_board/cli.py", "self:src/sop_board/prompts/run.md", "self:src/sop_board/skills/**"]
source: ["使用者决定（2026-11-13，原已定决策 28）", "使用者决定（2026-12-01，已定决策 33）"]
status: "accepted"
tags: ["已定决策 28", "环境", "并行验收", "排队", "--wait", "--identity", "port_step", "env-busy", "scenario-in-run", "env-shared", "stop", "restart", "重启", "身份", "身份租约", "浏览器", "worktree", "多套环境", "Docker", "本机库格式"]
related: ["decisions/2026-11-12-environment-by-product.md", "decisions/2026-11-26-ego-identity-browser.md", "decisions/2026-11-11-browser-handover.md", "decisions/2026-11-14-unattended-hardening.md", "decisions/2026-12-01-primary-value-environments-and-facts.md"]
---
# 一台机器一套本机环境，多个 Agent 轮流和并行使用

背景：同一台机器上几个 Agent 在不同 worktree 并行开发同一产品，验收时互相挡住：看板一停就停掉全部环境、浏览器和它启动的会话；`port_step: 0` 时别的检出直接 `env-busy`，要有人去 `env down` 别人的环境；同一检出只能有一个 prepared 运行，一次运行租下入口的全部身份；浏览器按 检出×身份 各一份，换检出就要把真实账号重新登录一遍。

使用者认定（2026-11-13）一台机器多开环境是伪需求：大多数电脑的内存撑不起；要更多并行就加机器、加人，多台机器已能共享验收记录。要的是一套环境让多个 Agent 轮流用、并行用，互不打断。

决定：

- **停止与重启**：`stop` 正常停止看板。`restart` 换一个守护进程而不打断进行中的工作：浏览器租约、启动的会话与 prepared 的运行都保留。环境不跨重启保留，新进程重新拉起它；这期间每个 prepared 运行记一条“环境随看板重启中断”，执行者等环境就绪后重做期间失败的场景，不记失败或受阻。会话输出由随会话存活的转写进程遮蔽后写日志，会话不依赖守护进程存活。
- **轮流用**：`port_step: 0` 时环境由当前检出的 prepared 运行占住；没有运行在用就是空闲，别的检出要用时守护进程停掉它、为那个检出拉起。`run prepare --wait <秒>` 在守护进程内存里按到达先后排队；有别的检出在等时，占用的检出不能插队开始新运行。工作台的“验收环境和统计”显示环境属于谁、谁在用、谁在等。
- **并行用**：一套环境上可以有多个 prepared 的运行，按身份分开（`--identity`）；身份租约整机独占，一个身份同一时刻只给一个运行或一位真人。`--scope pending` 跳过别的运行里的场景，点名的场景在别的运行里返回 `scenario-in-run`。停服务要独占环境（`env-shared`）；环境要因代码变化重启时，等这套环境上没有别的运行。
- **只属于 adapter 环境**：排队、轮流与环境重启只对声明了 adapter 的环境。其他环境的启停归环境自己，多个运行可以同时用，只按身份租约分开（decisions/2026-12-01-primary-value-environments-and-facts.md）。
- **身份浏览器各检出共用**：每个身份一个 ego 任务空间，真人每个身份只登录一次，哪个检出的运行拿到租约就用它。交给与上一次不同的检出时，绕过缓存重新载入它已打开的页面，避免把上一个检出的前端资源当成本检出的代码（decisions/2026-11-26-ego-identity-browser.md）。
- **真人窗口先拉起环境**：`browser open --headed` 不带 `--url` 时，本检出的 adapter 环境没在运行就先拉起并等就绪，再打开第一个 Web 入口（使用者 2026-11-13：窗口曾因环境没在运行停在空白页）。共用端口而环境正由别的检出运行时直接用它的地址。
- **本机库格式与业务记录分开**：本机库升格式不影响共享库；旧本机库按 `project-format` 拒读，移走后重建，不写迁移。

## 备选
- 每个检出各起一套环境（含 Docker Compose）：cw2 一套约 3.2 GB，另加 Kafka 约 1.2 GB，16 GB 的机器已在大量使用 swap；Kafka 主题名是代码常量、消费组写死，每套都要单独的 Kafka；定时任务的锁与雪花 ID 节点号靠共享 Redis 协调，不能每套各用一个；前端访问后端与 Shopify Webhook 都经唯一的 ngrok 入口。Docker 只解决端口。
- 槽位池、按身份转发流量的浏览器代理：服务于一台机器多套环境，随之不做。
- 环境跨看板重启保留：要另起转写进程并认回进程组；cw2 热缓存下几十秒就能重新拉起，不值得。
- 持久保存的排队：会把环境分给已经离开的会话。

## 后果
- 并行上限是这套环境里的身份数；检出交替排队时环境反复切换。要更多并行就加机器。
- `port_step` 不为 0 时各检出各一套环境，只按身份排队；适合演示项目这类轻量产品，真实产品一般设为 0。
- 不做：看板“AI 重跑”同一检出启动多个会话；跨机器排队；多台机器共用测试账号时的互相干扰。

## 放弃过的做法
- 结论随合并带回：快照干净、执行期间产品没变、各仓库提交已是本检出 HEAD 祖先的结论算“已并入”，比本分支最近结论更晚时算本分支的；验收前先提交
  放弃原因：状态不再按分支归属，取当前内容上最新的结论并标出分支、环境与时间
  重新考虑的条件：状态恢复按分支归属
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：已并入、结论随合并带回、merged、祖先提交、验收前先提交
- 身份浏览器是按身份一份 profile 的 Chrome for Testing，缺省调试端口 `9400 + 身份序号`，换检出时经调试协议清空 HTTP 缓存
  放弃原因：身份浏览器换成 ego 任务空间，没有 profile 目录与调试端口；清整份资料的缓存会波及共用资料的身份与使用者自己的标签页
  重新考虑的条件：重新由看板启动浏览器进程
  来源：decisions/2026-11-26-ego-identity-browser.md
  关键词：profile 目录、调试端口、清空 HTTP 缓存、Chrome for Testing
- 浏览器按 检出×身份 各一份 profile；同一检出只能有一个 prepared 运行；`port_step: 0` 时直接返回 `env-busy`
  放弃原因：换检出要重新登录真实账号，几个 Agent 互相挡住
  重新考虑的条件：一台机器只有一个 Agent 验收
  来源：使用者决定（2026-11-13）
  关键词：按检出分开的 profile、一个 prepared 运行、env-busy 不排队、env down 别人的环境
