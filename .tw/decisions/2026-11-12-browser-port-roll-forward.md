---
title: "浏览器调试端口被占用时顺延到下一个空闲端口，就绪以 chrome.log 里本次的监听地址为准"
scope: ["self:src/sop_board/browsers.py", "self:src/sop_board/runs.py", "self:src/sop_board/guards.py"]
source: ["使用者同意（2026-11-12，原已定决策 24）", "使用者决定（2026-11-26，原已定决策 32）", "self:docs/sop/browser.yaml"]
status: "rejected"
tags: ["已定决策 24", "浏览器", "调试端口", "端口占用", "顺延", "9401", "多个看板", "cw2", "browser status", "run.env", "PW_CDP_ENDPOINT", "PW_IDENTITIES", "default_port", "守护命令 browser"]
related: ["decisions/2026-11-26-ego-identity-browser.md", "decisions/2026-11-11-browser-handover.md", "decisions/2026-11-13-one-environment-per-machine.md"]
---
# 浏览器调试端口被占用时顺延到下一个空闲端口，就绪以 chrome.log 里本次的监听地址为准

> 已被取代（2026-11-26）：身份浏览器改为 ego 的任务空间，看板不开调试端口，执行者不连接浏览器，`PW_CDP_ENDPOINT`、`PW_IDENTITIES` 与守护命令的 `browser:` 都已取消。现行做法见 decisions/2026-11-26-ego-identity-browser.md。

## 理由

ego 不开放调试端口，看板经 `ego-browser nodejs` 驱动任务空间，没有端口可以冲突。

## 原决定（已取代）

背景：身份浏览器（Chrome for Testing）的调试端口按 `9400 + 槽位×20 + 身份序号` 计算（2026-11-13 起改为 `9400 + 身份序号`，每个身份一个浏览器、各检出共用），不分项目和数据根目录，被占用时直接报错。使用者运行着 cw2 时，别的项目 main 检出上的 Web 场景都无法执行（9401 被 cw2 的浏览器占着），验收只能挪到 worktree 检出里做替代。

决定（2026-11-12 实现）：

- 缺省端口仍按原公式计算。从缺省端口找起，第一个空闲的端口就用：127.0.0.1 上没有进程监听，且本机地址绑定得上（TIME_WAIT 不算占用）。到 65535 都找不到才报错。对占用者只做端口探测，不结束、不干扰它。
- 实际端口记在浏览器实例里，`browser status` 显示 `port` 与 `default_port`。租约给出的连接地址用实际端口，`run.env` 与守护命令都取自租约，执行者不需要知道公式。
- 浏览器运行期间端口不变；下一次启动重新从缺省端口找起。
- **就绪须确认是自己的浏览器**：Chrome for Testing 在 127.0.0.1 上绑定失败时不退出，而是改在 `[::1]` 上监听，这时 127.0.0.1 上应答的是别人的浏览器。所以就绪要求 chrome.log 里本次启动的监听行是 `127.0.0.1:<端口>` 且浏览器标识一致，或者还没有监听行时 lsof 显示在该端口监听的正是本进程；监听在别的地址上就结束这次启动，从下一个端口再找（最多 5 次）。

## 备选

- `--remote-debugging-port=0` 让浏览器自选端口：要求先用缺省端口；显式端口时也不写 `DevToolsActivePort`，无从核对。
- 只靠启动前的端口探测：探测与绑定之间被别的看板抢先时，会把别人的浏览器当成自己的。
- 每个项目或数据根目录换一段端口：仍会与别的程序冲突。

## 后果

- 同一台机器上的多个看板不再因调试端口互相阻挡；实际端口每次启动可能不同，排查时看 `browser status` 或 `run.env`。
