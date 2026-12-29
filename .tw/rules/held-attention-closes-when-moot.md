---
title: "卡住项由人写明处理办法后解决，不再需要人处理时看板自动关闭"
scope: ["self:src/sop_board/ledger.py", "self:src/sop_board/status.py", "self:src/sop_board/cli.py", "self:src/sop_board/overview.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/assets/board.js"]
source: ["self:docs/reference.md", "使用者决定（2026-12-07，见 decisions/2026-12-07-board-shows-conclusions-and-human-work.md）"]
verified: {"self": {"commit": "8f4a39719c08bd37dc96ec02ed34ef34ec85e319", "date": "2026-12-07"}}
tags: ["待人处理", "卡住", "held", "hold", "自动关闭", "close_moot_holds", "resolved_holds", "attention resolve", "标为已处理", "处理说明"]
related: ["decisions/2026-11-18-entry-probe-and-held-scenarios.md", "decisions/2026-12-07-board-shows-conclusions-and-human-work.md", "rules/not-executed-vs-blocked.md"]
---
# 卡住项由人写明处理办法后解决，不再需要人处理时看板自动关闭

卡住项（带 `hold` 的待人处理）由人解决时必须写明怎么处理的：`attention resolve --note`，或本机看板「待人处理」页勾选后写说明；一次解决多条时有一条不合格整批不解决。这段说明随下一次同指纹的运行材料带给执行会话。内网页面只读。

看板推导场景状态时（`cli.scene_board`、首页与各迭代概要的 `overview.snapshot`，以及待人处理页）调用 `ledger.close_moot_holds`，关闭 `ledger.moot_holds` 找出的已经不用人处理的卡住项：

- 同一场景同一指纹在最近一次卡住之后有了通过或失败的结论，Agent 或人工复测都算，不分机器与分支。最近一次卡住取 `trigger_seq`（`register_hold` 每次登记或更新都改写）与这条所在机器、检出上同一类别最近一条受阻记录的较晚者：结论之后又受阻的仍然卡住；
- 本机本检出产生的条目，场景已不在场景目录或指纹变了。场景目录有不合格文件时不按这一条关闭。

自动关闭的解决人记 `sop-board`，说明写明原因，`hold.auto` 为真；`Book.resolved_holds` 跳过这些条目，不把它们当作人的处理说明带进运行材料。受阻、跳过、未执行不是结论，不触发关闭；普通条目（`hold` 为空）不自动关闭。关闭在 `records_tx` 里加序号锁，`UPDATE … WHERE resolved_at IS NULL` 防止与人的解决重复。

## 依据

使用者决定（2026-12-07）。cw2 积了 204 条未解决的卡住项，其中 89 条同一内容后来已有通过或失败的结论，86 条场景内容已改；页面只读、只能按编号逐条用命令解决，人分不出哪些还要处理。

另有 5 条在结论之后又以同一类别受阻，而更新条目时没有改写 `trigger_seq`；只比较 `trigger_seq` 会把它们误关，所以登记时改写、比较时也看受阻记录。
