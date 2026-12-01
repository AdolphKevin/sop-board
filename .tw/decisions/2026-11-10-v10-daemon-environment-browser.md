---
title: "看板守护进程管网页、adapter 环境、ego 浏览器代理与无头会话；看板不启动浏览器进程"
scope: ["self:src/sop_board/server.py", "self:src/sop_board/daemon.py", "self:src/sop_board/envs.py", "self:src/sop_board/browsers.py", "self:src/sop_board/launcher.py", "self:src/sop_board/cli.py", "self:src/sop_board/skills/**"]
source: ["使用者批准（2026-11-10，原已定决策 6、12）", "使用者决定（2026-12-01，原已定决策 33）"]
status: "accepted"
tags: ["已定决策 6", "已定决策 12", "看板守护进程", "serve", "daemon-not-running", "Codex 沙箱", "CODEX_SANDBOX", "SOP_BOARD_HOME", "adapter", "环境", "端口偏移", "port_step", "浏览器", "ego", "Chrome for Testing", "Playwright 崩溃", "WebKit"]
related: ["decisions/2026-11-10-v10-rewrite.md", "decisions/2026-11-13-one-environment-per-machine.md", "decisions/2026-11-26-ego-identity-browser.md", "decisions/2026-12-01-primary-value-environments-and-facts.md"]
---
# 看板守护进程管网页、adapter 环境、ego 浏览器代理与无头会话；看板不启动浏览器进程

背景：v10 重写（decisions/2026-11-10-v10-rewrite.md）要解决两个浏览器问题。v9 只做 CDP 接管，身份就是使用者手开的调试地址，看板只有一个浏览器名额。Playwright 崩溃的规律是：从 agent 进程树里启动的 GUI 浏览器会崩（chan-product 的 Playwright WebKit 在 Paseo 下启动约 50ms 即中止），多个项目又共用同一份 ms-playwright 缓存。

决定（使用者 2026-11-10，按后来的决定更新）：

- **守护进程**：`sop-board serve` 负责网页、环境、浏览器代理与无头会话启动器。CLI 需要环境或浏览器时经回环 HTTP 加本机令牌调用它，它没运行时报 `daemon-not-running` 并给出启动命令。
- **可以在会话里启动**：守护进程、服务与浏览器可以按验收需要在 agent 会话中启动。Codex 沙箱里（有 `CODEX_SANDBOX`）启动的看板调用不了 ego，启动的会话也读不到客户端的登录凭据：serve 先打印提示，技能要求会话请使用者到终端启动（2026-11-13 真实会话验收发现）。
- 运行时与操作者文件始终在 `~/.sop-board`（`SOP_BOARD_HOME` 可改）。
- **adapter 可选**：保留 adapter 脚本，属于声明它的环境，由守护进程拉起，传入检出、各仓库路径与端口偏移（`slot × port_step`）；其他环境由使用者自己搭，看板只用入口地址（2026-12-01）。一台机器一套 adapter 环境，检出之间轮流用（decisions/2026-11-13-one-environment-per-machine.md）。
- **身份浏览器是 ego 的任务空间**：每个身份一份，各检出共用；看板不安装、不启动浏览器，执行者只经 `browser do` 操作（decisions/2026-11-26-ego-identity-browser.md）。

## 备选
- 环境由执行会话按手册自行启动、删除 adapter：使用者选择保留 adapter；2026-12-01 起只用于需要看板拉起的环境。

## 后果
- Codex 沙箱的判断只认 `CODEX_SANDBOX`，Linux 上可能不触发；未核实，先记下不处理（使用者 2026-11-13）。
- chan-product 的 WebKit 崩溃不在本仓范围，已单独告知使用者。

## 放弃过的做法
- 只通过 CDP 接管使用者已打开的 Chrome
  放弃原因：不能自带浏览器，单一浏览器名额阻塞执行
  来源：v9-final 的 connection.mjs、identities.py
  关键词：接管 Chrome、DevToolsActivePort、chrome://inspect
- 守护进程用自带 Playwright 运行时启动 Chrome for Testing，按 检出×身份 一份 profile，缺省无头，执行者经 CDP 连接，崩溃记受阻
  放弃原因：使用者把验收登录改到 ego，按资料保存登录态、真实站点更顺利（2026-11-26）
  重新考虑的条件：ego 不再可用
  来源：decisions/2026-11-26-ego-identity-browser.md
  关键词：Chrome for Testing、CfT、browser install、CDP、无头浏览器、browser-crashed
- 环境、端口与浏览器按检出隔离，每个检出一套环境
  放弃原因：内存撑不起（cw2 一套约 3.2 GB 另加 Kafka）；改为一套环境轮流用（2026-11-13）
  来源：decisions/2026-11-13-one-environment-per-machine.md
  关键词：按检出隔离环境、多套环境
- adapter 必填，被测对象固定为本机检出加 adapter 拉起的环境
  放弃原因：测试与生产环境验不了，本机还要复制一套已部署的环境（使用者 2026-12-01）
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：adapter 必填、只验本机、远端地址 adapter
