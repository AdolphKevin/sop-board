---
title: "浏览器操作命令要在执行客户端的等待时间内返回，否则每次操作多一次往返"
scope: ["self:src/sop_board/operate.py", "self:src/sop_board/assets/ego-driver.js", "self:src/sop_board/prompts/run.md"]
source: ["cw2 启动 313～328 的执行日志（2026-11-24 复盘）"]
related: ["decisions/2026-11-26-browser-do-ego-native-script.md"]
tags: ["browser do", "往返", "等待"]
verified: {"self": {"commit": "4e1aefdb94415649c4b78d76e1f9be8920fd1465", "date": "2026-11-26"}}
---
# 浏览器操作命令要在执行客户端的等待时间内返回，否则每次操作多一次往返

现象：`browser do` 上线后，执行会话每条场景的往返次数没有减少（36 → 47）。1,152 次浏览器操作里 32% 要在发出命令后再发一到几次“等结果”，这类往返共 628 次，占全部往返的 24%。
根因：一次调用中位 3.0 秒，而 Codex 的命令工具缺省约 1 秒就把命令转到后台。调用慢在看板这一侧：每一步、取页面结构、截图各起一个 node 进程（每个约 0.3 秒），`sop-board` 命令自身还要校验整份配置并识别检出（约 0.5 秒）。在临时浏览器上自测时只看了单次调用的总时长，没有对照执行客户端的等待时间。
修复与防护：一次调用的全部命令放进同一个驱动进程（当时是 `assets/driver-batch.cjs`；已定决策 32 起是一次 `ego-browser nodejs` 运行 `assets/ego-driver.js`，执行者把几个动作和等待写进同一段 ego 脚本，见 decisions/2026-11-26-browser-do-ego-native-script.md），`browser do` 只读守护进程地址；提示词写明一次调用通常要 1～10 秒、在前台等它返回。之后每次改动这条命令，都用真实轮次的执行日志核对“需要额外等待的操作占比”，不只看单次耗时。
发现方法：按执行会话的日志统计每次浏览器操作从发出到拿到结果的时长，以及其间的等待调用次数。
适用条件：任何由执行会话在一轮里反复调用的看板命令（`browser do`、`run begin`、`run verdict`、`change`、`note`）。
