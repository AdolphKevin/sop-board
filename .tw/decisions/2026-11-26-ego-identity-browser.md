---
title: "身份浏览器只用 ego：每个身份是 ego 资料上的任务空间，执行者只经 browser do 操作"
scope: ["self:src/sop_board/browsers.py", "self:src/sop_board/operate.py", "self:src/sop_board/assets/ego-driver.js", "self:src/sop_board/runs.py", "self:src/sop_board/entries.py", "self:src/sop_board/web.py", "self:src/sop_board/skills/**", "self:src/sop_board/prompts/run.md"]
source: ["使用者决定（2026-11-26，原已定决策 32）", "self:docs/reference.md"]
status: "accepted"
verified: {"self": {"commit": "2674fa47b4489a4ee1c60565fe51ec51d23a84d3", "date": "2026-12-19"}}
tags: ["已定决策 32", "决策 32", "浏览器", "ego", "ego-browser", "任务空间", "资料", "profile", "Chrome for Testing", "CfT", "Playwright", "无头", "browser do", "browser open", "browser release", "browser-user-control", "本地网络访问", "浏览器权限", "换检出", "缓存", "证据", "截图"]
related: ["decisions/2026-11-26-browser-do-ego-native-script.md", "decisions/2026-11-26-drop-browser-layer-guards.md", "decisions/2026-11-11-browser-handover.md", "decisions/2026-11-12-browser-port-roll-forward.md", "decisions/2026-11-13-browser-recovery.md", "decisions/2026-11-13-one-environment-per-machine.md", "decisions/2026-11-23-board-operated-browser-and-product-notes.md", "decisions/2026-12-01-primary-value-environments-and-facts.md"]
---
# 身份浏览器只用 ego：每个身份是 ego 资料上的任务空间，执行者只经 browser do 操作

背景：身份浏览器原是看板用自带 Playwright 启动的 Chrome for Testing，每个身份一份 profile、缺省无头，执行者经 CDP 连接。使用者已把验收登录改到 ego 浏览器（ego lite）：ego 按资料保存登录态，真实站点在它里面更顺利，它本身也为代理驱动而设计。

决定（使用者 2026-11-26）：

- **完全替换，不留双轨**：身份浏览器只有 ego。Playwright 运行时、`browser install`、`sop-board playwright`、playwright-acceptance 技能与 `web_evidence` 删除。
- **身份是资料上的任务空间**：Web 身份声明 ego 资料（`profile`）。资料只能由人在 ego 窗口里建立，脚本操作不了。多个身份可以共用一份资料（使用者选择），cookie 与缓存随资料共享，任务空间各自独立。看板按名字 `sop-board <项目> <身份>` 为每个身份找回或建立任务空间，各检出共用，经 `ego-browser nodejs` 运行随包的 `assets/ego-driver.js` 操作它。`check` 核对 ego 在、有应答、资料都存在。
- **执行者只经 `browser do`**：ego 不开放调试端口，执行者不连接浏览器，只用 `browser do` 运行 ego 原生脚本（decisions/2026-11-26-browser-do-ego-native-script.md）。
- **交给真人与取回**：ego 窗口总是有界面。`browser open --headed` 把任务空间交给使用者并持有真人租约，`browser release` 取回控制，标签页与登录保留。ego 中途把任务空间交给使用者时（例如浏览器弹出权限请求），同样由人处理再取回。浏览器权限脚本授予不了，由人在 ego 窗口里允许一次，之后按资料 × 来源保留。
- **结束与启停**：`browser close` 结束任务空间，资料里的 cookie 保留；看板停止与重启都不关闭任务空间，之后按名字找回。
- **换检出**：绕过缓存重新载入该身份已打开的页面，不清整份资料的缓存。
- **不可用**：运行中 ego 没有应答时登记待人处理，提交时受影响身份的 Web 场景记受阻、类别为环境。
- **证据是用户看到的**：Web 入口的证据是截图；页面结构与操作记录留在运行目录，是执行者找路的材料。没有录屏与 trace。
- **本机库不升格式**：`browser_instances` 沿用原表，`port` 记任务空间编号。

错误码、运行材料与记录字段见 docs/reference.md 的“浏览器代理”。

## 备选

- 保留 Chrome for Testing 作为可选的第二种后端：使用者拒绝，避免双轨。
- 每个身份一份资料：使用者选择允许共用；代价是共用资料的身份共享登录态，换检出只能重新载入页面。
- 用 `--remote-debugging-port` 启动 ego，让执行者照旧经 Playwright 连接：会破坏 ego 对自动化的隐藏，真实站点上的优势随之失去。

## 后果

- 没有无头运行；早先的 trace 只能下载。新身份要先请使用者建资料。
- 中途交接按 ego 的报错文字识别，ego 改了说法会当成普通脚本失败。
- 两个数据根目录的同名项目会找回同一个任务空间。

## 放弃过的做法

- 看板启动 Chrome for Testing，每个身份一份 profile，缺省无头，执行者经 CDP 连接；按身份监视进程与 `--reset-crash`
  放弃原因：验收登录已改到 ego；两种后端是双轨
  重新考虑的条件：ego 无法使用或不再维护，且需要无头运行
  来源：使用者决定（2026-11-26）；旧做法见 decisions/2026-11-13-browser-recovery.md
  关键词：Chrome for Testing、CfT、无头、CDP、PW_CDP_ENDPOINT、browser install、reset-crash
- 换检出时 `Network.clearBrowserCache` 清空整份资料的缓存
  放弃原因：会波及共用资料的任务空间与使用者自己的标签页
  重新考虑的条件：ego 提供按任务空间的缓存清理
  来源：使用者决定（2026-11-26）
  关键词：清缓存、clearBrowserCache
- `browser do` 的 `grant` 步骤，由脚本预先授予本地网络访问等权限
  放弃原因：2026-11-26 实测 ego 任务空间拒绝 `Browser.*`，`Browser.setPermission` 返回成功却不生效
  重新考虑的条件：ego 提供授予权限的脚本接口
  来源：使用者决定（2026-11-26）
  关键词：grant、Browser.setPermission、本地网络访问、权限放行
- 页面结构与操作记录算运行证据
  放弃原因：证据回答“用户看到了什么”；页面结构与操作记录是找路的材料
  重新考虑的条件：无
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：页面结构证据、操作记录证据、steps.jsonl、evidence
