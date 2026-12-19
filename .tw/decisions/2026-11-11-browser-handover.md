---
title: "真人完成后用 browser release 交还身份浏览器，标签页与登录保留；browser close 只在要结束时用"
scope: ["self:src/sop_board/browsers.py", "self:src/sop_board/assets/ego-driver.js", "self:src/sop_board/skills/**"]
source: ["使用者需求（2026-11-11，cw2 实际使用复盘，原已定决策 16）", "使用者决定（2026-11-26，原已定决策 32）"]
status: "accepted"
tags: ["已定决策 16", "浏览器", "身份浏览器", "真人登录", "本人设备验证码", "浏览器权限", "交还", "browser open --headed", "browser release", "browser close", "browser-busy", "browser-user-control", "任务空间"]
verified: {"self": {"commit": "2674fa47b4489a4ee1c60565fe51ec51d23a84d3", "date": "2026-12-19"}}
related: ["decisions/2026-11-26-ego-identity-browser.md", "decisions/2026-11-13-browser-recovery.md", "decisions/2026-11-11-declared-test-accounts.md"]
---
# 真人完成后用 browser release 交还身份浏览器，标签页与登录保留；browser close 只在要结束时用

背景：原流程要求真人在 `browser open --headed` 的窗口里登录后运行 `browser close`，它结束浏览器；下一次运行再拉起一个新的无头浏览器。2026-11-10 cw2 的会话照做，使用者问“你关了那我不白登录了？”。之后连续几轮：Cloudflare 对新浏览器再次要求人机验证，窗口里允许过的本地网络访问与证书例外也随之消失；会话只好绕过 CLI 直接调用本机接口解除真人占用。另外，不带 `--headed` 的 `browser open` 会把运行中的有界面窗口重启成无头，会话用它“核对登录态”时又关掉了使用者刚登录好的窗口。

决定（使用者，2026-11-11；2026-11-26 身份浏览器改为 ego 后照旧）：

- **交还不关**：真人在交给他的身份浏览器里登录、输入只发到本人设备的验证码或允许浏览器权限后，运行 `browser release` 交还。它只解除真人占用，标签页与登录保留，之后取得租约的运行直接沿用。现在身份浏览器是 ego 的任务空间：`browser open --headed` 把任务空间交给使用者（ego 的 handOff）并持有真人租约，`browser release` 由看板取回控制（takeOver 或 claim）。
- **运行中途交给人也一样**：ego 在运行中途把任务空间交给使用者时（例如浏览器弹出权限请求），`browser do` 返回 `browser-user-control` 或输出带 `user_control`；人处理后同样 `browser release`，运行的租约不变。
- **核对登录态不打断人**：不带 `--headed` 的 `browser open` 只找回或建立任务空间并打开地址，不交给真人、不取得租约。
- **`browser close` 只在要结束时用**：它结束任务空间，资料里的 cookie 保留，只存在标签页里的登录随之结束。`browser-busy` 的提示、技能与文档都写“完成后 `browser release`”。
- 真人占用时，运行取得该身份返回 `browser-busy`；人可能还在窗口里输入，运行不接管。

命令输出与错误码见 docs/reference.md §6。

## 备选
- 运行取得租约时直接接管真人占用的窗口：人可能还在窗口里输入，真人占用时返回 `browser-busy` 要保留。
- 记住身份上次的窗口模式，浏览器重启后也开有界面窗口：当时只靠不关窗口就能解决，没有采用；改用 ego 后没有无头与有界面之分。
- 给浏览器加 `--allow-insecure-localhost` 等启动参数省掉证书提示：窗口不关，例外本来就保留，不为此改启动参数；改用 ego 后看板也不再决定启动参数。

## 后果
- 真人处理过的身份，之后的运行在同一个窗口里自动操作；运行持有时使用者不要点它。
- 浏览器权限脚本授予不了，由人在 ego 窗口里允许一次，按资料 × 来源保留（见 decisions/2026-11-26-ego-identity-browser.md）。
- 看板停止与重启都不关闭任务空间，登录与浏览器权限随之保留（见 decisions/2026-11-13-browser-recovery.md）。

## 放弃过的做法
- 真人登录后 `browser close` 结束浏览器，下一次运行再拉起无头浏览器
  放弃原因：人机验证结果、浏览器权限与证书例外随进程消失，使用者要重复登录、验证（2026-11-11 cw2 复盘）
  重新考虑的条件：无
  来源：v10 初版浏览器代理；使用者需求（2026-11-11）
  关键词：browser close 后重登、关窗口、无头重启、/local/browser/release 绕过
- 交还后沿用同一个 Chrome for Testing 进程：不带 `--headed` 的 `browser open` 沿用运行中的有界面窗口，只有要窗口而现有进程是无头时才重启
  放弃原因：身份浏览器改为 ego 的任务空间，没有浏览器进程、无头与有界面之分，交还改为 ego 的控制权转移（使用者 2026-11-26）
  重新考虑的条件：身份浏览器重新由看板启动进程
  来源：decisions/2026-11-26-ego-identity-browser.md
  关键词：有界面窗口、无头重启、CfT 进程沿用、human 租约解除
