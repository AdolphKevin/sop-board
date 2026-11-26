---
title: "身份浏览器只用 ego：每个身份是 ego 资料上的任务空间，执行者只经 browser do 操作"
scope: ["self:src/sop_board/browsers.py", "self:src/sop_board/operate.py", "self:src/sop_board/assets/ego-driver.js", "self:src/sop_board/runs.py", "self:src/sop_board/guards.py", "self:src/sop_board/entries.py", "self:src/sop_board/skills/**", "self:src/sop_board/prompts/run.md"]
source: ["使用者 blur.yin，2026-11-26，docs/design.md 已定决策 32", "self:docs/design.md", "self:docs/reference.md"]
status: "accepted"
tags: ["浏览器", "ego", "ego-browser", "任务空间", "资料", "profile", "Chrome for Testing", "CfT", "Playwright", "无头", "browser do", "browser release", "browser-user-control", "本地网络访问", "浏览器权限", "换检出", "缓存"]
related: ["decisions/2026-11-11-browser-handover.md", "decisions/2026-11-12-browser-port-roll-forward.md", "decisions/2026-11-13-browser-recovery.md", "decisions/2026-11-13-one-environment-per-machine.md", "decisions/2026-11-23-decision-31-stages-two-to-five.md", "lessons/2026-11-10-browser-from-board-daemon.md"]
---
# 身份浏览器只用 ego：每个身份是 ego 资料上的任务空间，执行者只经 browser do 操作

产品决定以 docs/design.md 已定决策 32 为准。背景：身份浏览器原是看板守护进程用自带 Playwright 运行时启动的 Chrome for Testing（每个身份一份 profile、缺省无头、执行者经 CDP 或 `browser do` 操作），围绕它有端口顺延、真人交还、重启认回、崩溃监视。使用者已把验收中的登录改到 ego 浏览器（ego lite）里做：ego 按资料保存登录态，真实站点在它里面更顺利。

决定（使用者 2026-11-26）：

- **完全替换**：只有 ego 一种身份浏览器。Playwright 运行时、`browser install`、`sop-board playwright`、playwright-acceptance 技能与入口字段 `web_evidence` 删除。
- **身份 = 资料 + 任务空间**：身份声明 `profile`（ego 资料）；资料只能由人在 ego 窗口里建立，多个身份可以共用一份（使用者选择）。看板按名字 `sop-board <项目> <身份>` 找回或建立任务空间，经 `ego-browser nodejs --session` 运行 `assets/ego-driver.js` 驱动它。
- **执行者只经 `browser do`**：ego 不开放 CDP。步骤是看板自己的一组，`run-code` 用 ego 的 Page API。
- **真人**：`browser open --headed` 交给使用者并持有真人租约，`browser release` 取回控制（也用于 ego 运行中途自己交出的情况）。浏览器权限脚本授予不了（2026-11-26 实测 `Browser.*` 方法被拒或不生效），由人在 ego 窗口里允许一次，按资料 × 来源保留。租约遇到真人控制返回 `browser-busy`，`browser do` 返回 `browser-user-control`。
- **换检出**绕过缓存重新载入已打开的页面；看板启停不碰任务空间；`browser close` 结束任务空间、保留资料 cookie。
- **不可用**：`ego-missing`、`browser-unavailable`、`browser-profile-missing`；`browser do` 期间的不可用记进 `browser_instances.crashes`、登记待人处理，提交时 Web 场景记受阻。
- **守护**用产品仓库自己的 Playwright；命令字段 `browser` 改为布尔 `environment`；保真基线只取 git HEAD。
- **本机库不升格式**：`browser_instances` 沿用，`port` 记任务空间编号、`profile` 记资料编号。

## 备选

- 保留 CfT 作为按项目可选的第二种后端：使用者拒绝，避免双轨。
- 每个身份一份资料：使用者选择允许共用；代价是共用资料的身份共享 cookie 与缓存。
- 换检出时照旧清空整份资料的 HTTP 缓存：ego 的说明要求避免整份资料的清理，会波及所有任务空间与使用者自己的标签页；改为重新载入页面。
- 用 `--remote-debugging-port` 启动 ego，让执行者照旧经 Playwright 连接：ego 不开放 CDP，加调试端口会破坏它对自动化的隐藏，没有做。

## 后果

- 没有无头运行，ego 窗口在执行时被自动操作；没有录屏与 trace，新运行的证据是截图、页面结构与操作记录。
- 新身份要先请使用者在 ego 窗口里建资料；`check` 核对资料是否都在。
- 共用资料的身份互相影响登录态：一个身份登出或换账号会影响共用它的身份。
- 运行中途的交接按 ego 报错文字识别（ego-driver.js 的 `userControl`），ego 改了说法会被当成普通的步骤失败。
- 两个数据根目录里的同名项目会找回同一个任务空间（名字只含项目与身份）。
- 本地网络访问提示不再由 AI 点允许（改变了 decisions/2026-11-11-declared-test-accounts.md 的做法），每份资料 × 来源要人允许一次。

## 放弃过的做法

- 看板守护进程启动 Chrome for Testing，每个身份一份 profile，缺省无头，执行者经 CDP（`PW_CDP_ENDPOINT`）连接
  放弃原因：使用者把验收登录改到 ego，ego 按资料保存登录态、真实站点更顺利；保留两种后端是双轨
  重新考虑的条件：ego 无法使用或不再维护，且需要无头运行
  来源：已定决策 16、24、26、28 及其条目
  关键词：Chrome for Testing、CfT、无头、headless、CDP、PW_CDP_ENDPOINT、browser install、调试端口、认回、reset-crash
- 换检出时经 CDP 的 `Network.clearBrowserCache` 清空身份浏览器的 HTTP 缓存
  放弃原因：资料可以被多个身份与使用者自己的标签页共用，整份资料的清理会波及它们
  重新考虑的条件：每个身份独占资料且 ego 提供按任务空间的缓存清理
  来源：已定决策 28、32
  关键词：清缓存、clearBrowserCache、换检出
- `browser do` 的 `grant` 步骤，由脚本预先授予本地网络访问等浏览器权限
  放弃原因：2026-11-26 实测 ego 的任务空间 `cdp` 拒绝 `Browser.*` 方法，经页面会话的 `Browser.setPermission` 返回成功却不生效
  重新考虑的条件：ego 提供授予权限的脚本接口
  来源：已定决策 32 的实现过程（未提交即删除）
  关键词：grant、Browser.setPermission、local-network-access、本地网络访问、权限放行
- 运行阶段写 Playwright spec、经 `sop-board playwright convert` 转换报告登记结果，首次沉淀以运行目录里的 spec 为保真基线
  放弃原因：已定决策 31 起运行阶段经看板操作；ego 下执行者无法运行 Playwright 连接身份浏览器
  重新考虑的条件：无
  来源：已定决策 31、32；lessons/2026-11-13-real-session-preconditions.md
  关键词：spec、playwright convert、report.json、首次沉淀基线
