---
title: "上线记录是事实，不改变状态：已上线、本迭代与上线遗留由它推导"
scope: ["self:src/sop_board/releases.py", "self:src/sop_board/status.py", "self:src/sop_board/runs.py", "self:src/sop_board/reports.py", "self:src/sop_board/scene_query.py", "self:src/sop_board/cli.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/skills/sop-board/references/release.md"]
source: ["使用者决定（2026-12-04，已定决策 35）", "self:docs/reference.md"]
verified: {"self": {"commit": "090bc8a6fcdcdf3f6d312d6e1bca198722c771cc", "date": "2026-12-04"}}
tags: ["上线", "上线登记", "上线记录", "release", "release add", "已上线", "本迭代", "口径变更", "上线遗留", "人工整体验收", "迭代", "范围", "scope", "shipped", "counts.shipped", "human-accepted"]
related: ["decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "rules/disposition-keeps-results.md", "rules/scenario-identity-by-id.md", "rules/inflight-changes-across-checkouts.md"]
---
# 上线记录是事实，不改变状态：已上线、本迭代与上线遗留由它推导
分支上线时登记一次上线记录（`release add`，本机命令与本机看板；内网只能查看）：保存当时检出里每条已确认场景的那一版（编号、指纹、所在文件与节点、标题与内容、当时的状态与所取的结论、上线分支上的处置）与每条 SOP 规则的原文。草稿不进上线记录。登记与删除（`release remove`）都不改变任何场景的状态与历史；场景目录有不合格的文件时拒绝登记，上线记录须包含全部已确认的场景。

状态推导（`status.shipping`）用上线记录把场景分开，先后只比较统一序号：

- **已上线**：场景当前内容（编号 + 指纹）在某次上线记录里，取最近的一次。**本迭代**：其余的，分为新增（编号没上线过）与口径变更（编号上线过别的内容，标出上一版随哪次上线、当时的状态）。
- **上线遗留**：已上线、现在的状态不是通过、上线之后这一版内容上没有新的结果或标注。单列为“已上线”：带 `--human-accepted` 登记的显示“已上线，人工整体验收”，上线时已有失败、受阻等记录的后面照实写“（上线时<状态>）”，不让整体验收盖住它；否则显示“已上线，上线时<状态>”。
- 上线遗留不计入各状态的计数与 `queues`，不列进受阻缺口（`gaps`）与卡住的场景（`held`，待人处理条目仍在），单列 `counts.shipped` 与 `shipped_queue`，不进 `--scope pending`，不算 Agent 的通过；`total` 不变，各状态计数、`counts.shipped` 与 `counts.disposed` 之和等于 `total`。上线之后有了新结果的按新结果算；有本分支处置的按处置计数。
- 自动范围 `shipped` 只选上线遗留，用于补验；`all` 照旧包含它们。

查看范围 `current`（本迭代）、`all`、`release:<上线编号>`（当前内容在那次上线记录里的）用于 `status`、`scenario list`、`report` 与工作台：命令缺省全部，工作台缺省本迭代；没有上线记录时本迭代就是全部，所有输出与没有上线记录时一样。`iteration` 的三个条数按全部场景统计，不随范围变化。执行、标注、处置这些按场景编号操作的命令不受范围影响。

处置仍按分支登记，上线时记下的处置只是上线记录里的事实。

## 依据

使用者决定（2026-12-04，decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md）。cw2 第一个迭代整体经人工验收后上线、分支随后删除：256 条没有结论的场景永远留在待验里，旧分支上的 68 条处置在新分支上全部不生效，新需求的草稿与上一个迭代的遗留混在一起。上线遗留单列而不记成通过，是为了分清 Agent 经真实入口的通过与人工整体签收。
