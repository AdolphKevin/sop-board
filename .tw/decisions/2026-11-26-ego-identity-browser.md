---
title: "身份浏览器只用 ego：每个身份是 ego 资料上的任务空间，执行者只经 browser do 操作"
scope: ["self:src/sop_board/browsers.py", "self:src/sop_board/operate.py", "self:src/sop_board/assets/ego-driver.js", "self:src/sop_board/runs.py", "self:src/sop_board/guards.py", "self:src/sop_board/entries.py", "self:src/sop_board/atlas.py", "self:src/sop_board/web.py", "self:src/sop_board/skills/**", "self:src/sop_board/prompts/run.md", "self:src/sop_board/prompts/distill.md"]
source: ["使用者 blur.yin，2026-11-26，docs/design.md 已定决策 32", "self:docs/design.md", "self:docs/reference.md"]
status: "accepted"
verified: {"self": {"commit": "4e1aefdb94415649c4b78d76e1f9be8920fd1465", "date": "2026-11-26"}}
tags: ["浏览器", "ego", "ego-browser", "任务空间", "资料", "profile", "Chrome for Testing", "CfT", "Playwright", "无头", "browser do", "browser release", "browser-user-control", "本地网络访问", "浏览器权限", "换检出", "缓存", "浏览器层守护", "规范库", "spec_library", "specs check", "保真检查", "Trace Viewer", "atlas.path"]
related: ["decisions/2026-11-11-browser-handover.md", "decisions/2026-11-12-browser-port-roll-forward.md", "decisions/2026-11-13-browser-recovery.md", "decisions/2026-11-13-one-environment-per-machine.md", "decisions/2026-11-23-decision-31-stages-two-to-five.md", "lessons/2026-11-10-browser-from-board-daemon.md", "lessons/2026-11-12-spec-baseline-with-imports.md", "lessons/2026-11-13-trace-local-network-permission.md", "decisions/2026-11-26-browser-do-ego-native-script.md"]
---
# 身份浏览器只用 ego：每个身份是 ego 资料上的任务空间，执行者只经 browser do 操作

产品决定以 docs/design.md 已定决策 32 为准。背景：身份浏览器原是看板用自带 Playwright 启动的 Chrome for Testing。使用者已把验收登录改到 ego（ego lite）：ego 按资料保存登录态，真实站点更顺利。

决定（使用者 2026-11-26）：

- **完全替换**：只有 ego。删除 Playwright 运行时、`browser install`、`sop-board playwright`、playwright-acceptance 技能与 `web_evidence`。
- **身份 = 资料 + 任务空间**：身份声明 `profile`（ego 资料，由人建立，可共用）。看板按名字 `sop-board <项目> <身份>` 找回或建立任务空间，经 `ego-browser nodejs` 运行 `assets/ego-driver.js` 驱动它。
- **执行者只经 `browser do`**：运行 ego 原生脚本，见 decisions/2026-11-26-browser-do-ego-native-script.md。
- **真人**：`browser open --headed` 交给使用者并持有真人租约，`browser release` 取回控制（也用于 ego 中途自己交出）。浏览器权限脚本授予不了，由人在 ego 窗口里允许一次。真人控制时租约返回 `browser-busy`，`browser do` 返回 `browser-user-control`。
- **换检出**绕过缓存重新载入页面；看板启停不碰任务空间。
- **不可用**：`ego-missing`、`browser-unavailable`、`browser-profile-missing`；运行中的不可用登记待人处理，Web 场景记受阻。
- **守护**命令字段 `browser` 改为布尔 `environment`，守护不经身份浏览器运行。
- **删除浏览器层守护与规范库**（使用者 2026-11-26）：Playwright 不再有任何角色。理由：回归测试应用固定数据、不依赖真实第三方账号；cw2 验收按场景改账号数据，从没产出可重放的 spec，它的守护是自带固定数据的 Go、Jest 与 Python 测试。删除守护层 `browser`（`distill submit` 不再返回 `fidelity`）、`spec_library`、`specs check`、`scripts/spec-*.mjs`、Trace Viewer 支持。交互地图改由 `atlas.path`（`<仓库别名>:<仓内目录>`）指定目录。产品自己加了 Playwright 再加回该层。
- **本机库不升格式**：`browser_instances` 的 `port` 记任务空间编号。

## 备选

- 保留 CfT 作为按项目可选的第二种后端：使用者拒绝，避免双轨。
- 每个身份一份资料：使用者选择允许共用。
- 换检出时照旧清空整份资料的 HTTP 缓存：会波及所有任务空间与使用者的标签页；改为重新载入页面。
- 加 `--remote-debugging-port` 让执行者照旧经 Playwright 连接：会破坏 ego 对自动化的隐藏，没有做。

## 后果

- 没有无头运行；没有录屏与 trace，证据是截图、页面结构与操作记录，旧 trace 只能下载。
- 只能在真实浏览器里观察的预期不沉淀，留给真实入口；配置里的 `spec_library` 使入口不合格。
- 新身份要先请使用者建资料；`check` 核对资料都在。
- 共用资料的身份互相影响登录态。
- 中途交接按 ego 报错文字识别（ego-driver.js 的 `userControl`），ego 改了说法会当成普通步骤失败。
- 两个数据根目录的同名项目会找回同一个任务空间。
- 本地网络访问改由人允许（改变了 decisions/2026-11-11-declared-test-accounts.md）。

## 放弃过的做法

- 看板守护进程启动 Chrome for Testing，每个身份一份 profile，缺省无头，执行者经 CDP（`PW_CDP_ENDPOINT`）连接
  放弃原因：验收登录已改到 ego；保留两种后端是双轨
  重新考虑的条件：ego 无法使用或不再维护，且需要无头运行
  来源：已定决策 16、24、26、28 及其条目
  关键词：Chrome for Testing、CfT、无头、CDP、PW_CDP_ENDPOINT、browser install、reset-crash
- 换检出时经 CDP 的 `Network.clearBrowserCache` 清空缓存
  放弃原因：同备选中的整份清理
  重新考虑的条件：ego 提供按任务空间的缓存清理
  来源：已定决策 28、32
  关键词：清缓存、clearBrowserCache
- `browser do` 的 `grant` 步骤，由脚本预先授予本地网络访问等浏览器权限
  放弃原因：2026-11-26 实测 ego 任务空间的 `cdp` 拒绝 `Browser.*`，`Browser.setPermission` 返回成功却不生效
  重新考虑的条件：ego 提供授予权限的脚本接口
  来源：已定决策 32 的实现过程
  关键词：grant、Browser.setPermission、local-network-access、本地网络访问、权限放行
- 运行阶段写 Playwright spec、经 `playwright convert` 登记结果，首次沉淀以运行目录里的 spec 为基线
  放弃原因：已定决策 31 起运行阶段经看板操作；ego 下无法用 Playwright 连接身份浏览器
  重新考虑的条件：无
  来源：已定决策 31、32；lessons/2026-11-13-real-session-preconditions.md
  关键词：spec、playwright convert、首次沉淀基线
- 保留浏览器层守护与规范库作为暂不使用的入口（守护层 `browser`、`spec_library`、`specs check`、spec 保真检查都留着，等哪个产品要用）
  放弃原因：使用者 2026-11-26 拒绝；cw2 从没用过，留着要维护保真脚本，还让沉淀会话以为有这层可选
  重新考虑的条件：有产品在自己仓库建好带固定数据的 Playwright 测试
  来源：docs/design.md 已定决策 32
  关键词：浏览器层守护、规范库、spec_library、specs check、保真检查、fidelity、Trace Viewer、spec_library/atlas
