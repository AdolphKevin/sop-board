---
title: "看板重启保留并认回有界面浏览器"
scope: ["self:src/sop_board/browsers.py", "self:docs/reference.md", "self:src/sop_board/skills/**"]
source: ["使用者决定（2026-11-13，原已定决策 26）", "使用者返工要求（2026-11-13）", "使用者决定（2026-11-26，原已定决策 32）"]
status: "rejected"
tags: ["已定决策 26", "浏览器", "重启", "真人登录", "认回", "未认回", "browser-unrecovered", "有界面窗口", "profile 锁", "崩溃监视"]
related: ["decisions/2026-11-26-ego-identity-browser.md", "decisions/2026-11-13-one-environment-per-machine.md", "decisions/2026-11-11-browser-handover.md"]
---
# 看板重启保留并认回有界面浏览器

> 已被取代（2026-11-26）：身份浏览器改为 ego 里的任务空间，看板停止与重启都不关闭它，之后按名字找回；没有进程认回、未认回（`browser-unrecovered`）与崩溃监视。`restart` 仍交接租约（decisions/2026-11-13-one-environment-per-machine.md）。现行做法见 decisions/2026-11-26-ego-identity-browser.md。

## 理由

看板不再启动浏览器进程，认回所需的 profile 锁、进程核对与端口核对都没有对象；登录保存在 ego 的资料与任务空间里。

## 原决定（已取代）

背景：看板停止时关闭它启动的全部浏览器，启动时还清掉遗留的浏览器进程。真人在有界面窗口里完成的登录和人机验证只在那个浏览器进程里有效，cw2 开着 6 个 Shopify 身份的窗口，试用期每修一轮就要重装、重启看板，每个身份重新登录、验证一遍。

决定（使用者 2026-11-13）：

- 正常停止时保留有界面的 Chrome for Testing 窗口并在输出里列出；无头浏览器与环境照旧停止。
- 启动时逐个 profile 核对：profile 的进程锁指向的进程还在运行、命令行的可执行文件与 `--user-data-dir` 相符、调试端口的监听进程就是它且有应答，就认回；之后租约、`browser status`、`browser open`、`release`、`close` 与崩溃规则都和看板自己启动的一样。认回不依赖本机数据库里的记录。
- 遗留的无头浏览器结束清理；进程已经不在的不认回也不报错。
- 有界面窗口不自动结束：端口核对在后台重试，最长 15 秒；一直核对不上就登记“未认回”，这个身份的租约与打开返回 `browser-unrecovered`，由人恢复窗口后重试，或 `browser close` 结束它。
- 认回的浏览器不是子进程，按进程存活监视；取不到退出信号时写“进程已退出”。
- 实现时不采用：按命令行目录前缀结束全部遗留浏览器（会丢掉窗口里仍有效的登录）；单凭调试端口应答认回（端口可能被别的进程占用，须核对监听进程）。
