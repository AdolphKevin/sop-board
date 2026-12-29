---
title: "验收的环境由使用者声明和指定，看板只用入口地址；声明的账号在哪个环境都由 AI 登录"
scope: ["self:src/sop_board/config.py", "self:src/sop_board/envs.py", "self:src/sop_board/gate.py", "self:src/sop_board/runs.py", "self:src/sop_board/entries.py", "self:src/sop_board/settings.py", "self:src/sop_board/definitions.py", "self:src/sop_board/browsers.py", "self:src/sop_board/launcher.py", "self:src/sop_board/cli.py", "self:docs/standard.md", "self:AGENTS.md"]
source: ["使用者决定（2026-12-01）"]
status: "accepted"
verified: {"self": {"commit": "f7420ec3882ef66314604ddd87ffa03eb0ad182b", "date": "2026-12-29"}}
tags: ["已定决策 33", "环境", "测试环境", "生产环境", "dev", "test", "prod", "--env", "adapter 可选", "入口地址", "账号", "生产账号", "声明的账号", "只读", "数据配方", "fixtures.adhoc", "服务停启"]
related: ["decisions/2026-12-01-primary-value-environments-and-facts.md", "decisions/2026-11-12-environment-by-product.md", "decisions/2026-11-13-one-environment-per-machine.md", "decisions/2026-11-11-declared-test-accounts.md", "decisions/2026-11-13-settings-config-password.md"]
---
# 验收的环境由使用者声明和指定，看板只用入口地址；声明的账号在哪个环境都由 AI 登录

背景见 decisions/2026-12-01-primary-value-environments-and-facts.md：原来 adapter 必填，入口地址只来自它的就绪行，测试环境与生产环境都验不了；本机还要复制一套已经部署好的环境（cw2 一套约 3.2 GB，外加 Kafka，Shopify Webhook 经 ngrok 进来）。

决定（使用者 2026-12-01）：

- 环境是使用者声明的名字（例如本机、dev、test、prod），写明各入口在这个环境里的地址。环境怎样搭起来由使用者负责，看板只用它的入口地址。
- adapter 由必填改为可选，属于声明它的那个环境：拉起、端口、服务状态与停启、检出之间轮流用照旧（decisions/2026-11-12-environment-by-product.md、decisions/2026-11-13-one-environment-per-machine.md）。代码快照只留给这个环境判断准备时要不要重启，`snapshot_exclude` 只用于这一判断。其他环境直接写入口地址，启停归环境自己；多个运行可以同时用，只按身份租约分开。
- `run prepare`、`run launch` 与 `browser open --headed` 增加 `--env <名称>`：只声明了一个环境时缺省用它，声明了多个时必填；使用者没说用哪个环境时，会话接着用这个分支上次验收的环境，发起后告诉他；从没验过才问一次（2026-12-29 改定，decisions/2026-12-29-people-decide-three-kinds-of-things.md）。场景取自发起运行的检出，用哪个分支的场景验哪个环境由使用者决定。入口探测按所选环境的地址运行；`browser open --headed` 只为 adapter 环境先拉起。人工标注可以选填环境。
- 账号与别的环境不同时，在环境里写明入口的凭据变量取哪个环境变量的值；取值仍只放在环境变量里。
- 环境声明了什么就能用什么，看板不按环境名另定规则：数据配方与临时写入（`fixtures.adhoc`）写明可用的环境，没写的只在有 adapter 的环境可用；服务停启只在声明了 `services` 的 adapter 环境可用。经真实入口、以账号权限能做的操作，包括临时改动的登记与恢复，在哪个环境都照常做。看板不能启停的环境（例如测试、生产）里，场景起点要求某个依赖故障时记未执行，原因写所选环境不能停启服务；换到声明了可停服务的 adapter 环境就能执行。
- 环境的名称、业务说明与非本机环境的入口地址随产品定义共享，新成员加入产品时预填；adapter 与本机地址仍是本机绑定。设置页在“验收环境”一行里查看与增改。
- **账号**：声明的账号不论在哪个环境都由 AI 直接登录，账号权限有什么就能做什么，像真实用户一样操作，不篡改数据。真实用户本人的账号与未声明的账号由人在 ego 窗口里登录；只发到本人设备的验证码由本人输入。AGENTS.md 安全边界改为“仅在声明的环境里、以声明账号的权限操作”。

## 备选
- 生产环境只读：使用者否决。AI 模拟真实用户，账号权限有什么就能做什么，不篡改数据即可。
- 每个环境一套状态与待执行队列：业务规则不因环境而变，换不换环境重验由使用者决定。
- 看板记录或核对环境里部署的版本：开发视角，使用者否决。

## 后果
- 默认不往生产写数据：数据配方没写可用环境时，只在有 adapter 的环境可用。
- 使用者的全局约定与 `docs/standard.md` 的账号口径同为这一条：声明的账号在声明的环境（含生产环境）里由 AI 以账号权限操作。
