---
title: "上线记录是事实，不改变状态：已上线与上线遗留由它推导；本迭代只算这个分支自己写的和改的场景"
scope: ["self:src/sop_board/releases.py", "self:src/sop_board/status.py", "self:src/sop_board/inflight.py", "self:src/sop_board/overview.py", "self:src/sop_board/runs.py", "self:src/sop_board/reports.py", "self:src/sop_board/scene_query.py", "self:src/sop_board/cli.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/skills/sop-board/references/release.md"]
source: ["使用者决定（2026-12-04，已定决策 35）", "使用者反馈（2026-12-29）：看不到当前在哪个迭代", "self:docs/reference.md"]
verified: {"self": {"commit": "d8a096a4b39d6eb02f10c6b584dfeabe9662ea30", "date": "2026-12-29"}}
tags: ["上线", "上线登记", "上线记录", "release", "release add", "已上线", "本迭代", "口径变更", "上线遗留", "人工整体验收", "迭代", "范围", "scope", "shipped", "counts.shipped", "human-accepted", "别的分支带来的", "inherited", "inflight_origins", "归属"]
guards: ["self:docs/sop/records.yaml#REC-10-P01"]
related: ["decisions/2026-12-29-home-and-bar-follow-one-iteration.md", "decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "rules/disposition-keeps-results.md", "rules/scenario-identity-by-id.md", "rules/inflight-changes-across-checkouts.md"]
---
# 上线记录是事实，不改变状态：已上线与上线遗留由它推导；本迭代只算这个分支自己写的和改的场景
分支上线时登记一次上线记录（`release add`，本机命令与本机看板；内网只能查看）：保存当时检出里每条能执行的场景的那一版（编号、指纹、所在文件与节点、标题与内容、当时的状态与所取的结论、上线分支上的处置）与每条 SOP 规则的原文。待核对的场景不进上线记录。登记与删除（`release remove`）都不改变任何场景的状态与历史；场景目录有不合格的文件时拒绝登记，上线记录须包含全部能执行的场景。

状态推导（`status.shipping`）用上线记录把场景分开，先后只比较统一序号：

- **已上线**：场景当前内容（编号 + 指纹）在某次上线记录里，归到带它上线的那一次：一次上线带上线的是与上一次上线的快照相比新增或改过的场景版本（第一次上线是全部），内容没变、沿用下来的场景仍归在当初带它上线的那一次（同一版内容改走又改回时取最近带上线的一次）。上线时的状态、人工整体验收与上线遗留都取那一次。
- **上线遗留**：已上线、现在的状态不是通过、上线之后这一版内容上没有新的结果或标注。单列为“已上线”：带 `--human-accepted` 登记的显示“已上线，人工整体验收”，上线时已有失败、受阻等记录的后面照实写“（上线时<状态>）”，不让整体验收盖住它；否则显示“已上线，上线时<状态>”。
- 上线遗留不计入各状态的计数与 `queues`，不列进受阻缺口（`gaps`）与卡住的场景（`held`，待人处理条目仍在），单列 `counts.shipped` 与 `shipped_queue`，不进 `--scope pending`，不算 Agent 的通过；`total` 不变，各状态计数、`counts.shipped` 与 `counts.disposed` 之和等于 `total`。上线之后有了新结果的按新结果算；有本分支处置的按处置计数。
- 自动范围 `shipped` 只选上线遗留，用于补验；`all` 照旧包含它们。

**本迭代**（`status.iteration`，命令、报告、首页、工作台与自动选场景共用这一份）：

- 检出不在线上分支上时，是这个分支进行中的改动（rules/inflight-changes-across-checkouts.md）里的场景，减去内容已经在某次上线记录里的，再减去别的分支带来的。读不到线上分支时用本检出已经登记的那些。
- **别的分支带来的**：同一版内容（编号 + 指纹）归第一个登记它的分支（`inflight_origins`），那个分支现在还在改这条场景时，在那边验，这里单独写条数；它后来又改过、这里还留着旧版的也算它的。那个分支合并了或不在了，就算本分支的，免得没有人验。归属只看谁先写出这一版，不比较登记时刻：切换分支、换一台机器检出都会重新登记，时刻会变。
- 停在线上分支上、没有声明线上分支，或从没登记过改动时，是内容没上线过的全部场景。
- 分为新增（线上分支与上线记录里都没有这个编号）与口径变更（有别的内容；上线过的标出上一版随哪次上线、当时的状态）。

查看范围 `current`（本迭代）、`all`、`release:<上线编号>`（当前内容由那次上线带上线的）用于 `status`、`scenario list`、`report` 与工作台，都缺省本迭代。`run launch`、`run prepare` 不写范围和 `--scope pending` 只选本迭代的。`iteration` 的四个条数（新增、口径变更、已上线、别的分支带来的）按全部场景统计，上线遗留也按全部场景单独报，都不随范围变化。执行、标注、处置这些按场景编号操作的命令不受范围影响。

处置仍按分支登记，上线时记下的处置只是上线记录里的事实。

上线记录保存当时全部能执行的场景与规则的快照，但一次上线的统计（`release add` 的输出、`release show`、上线记录页、报告的「上线遗留」）只算这次带上线的场景与规则：场景给带上线的条数（新增、口径变更）与它们上线时各状态的条数，规则给与上一次上线相比新增、改过与删除的条数；上线时全部的条数只作附注。

## 依据

2026-12-29 使用者看着看板问当前在哪个迭代。查真实数据，从 kb 分支分出来的 ai-sales 分支，本迭代里有 120 多条是 kb 的，还有 18 条早在线上分支上、只是没登记过上线：本迭代原来按“内容没上线过”算，发起验收会连别的需求一起跑。

2026-12-15 使用者指出：第四次上线（f-blur-1214-language）的登记把全部 1294 条场景的状态（失败 20、受阻 59、未执行 257……）都算成这次上线的，迭代发布看起来像有问题；上线记录应记录本分支迭代的情况。曾经的做法是统计整份快照、已上线取最近一次上线，第二次上线起就把之前所有迭代的遗留都算到最新一次头上（人工整体验收的标记也随之丢失），已放弃。

使用者决定（2026-12-04，decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md）。cw2 第一个迭代整体经人工验收后上线、分支随后删除：256 条没有结论的场景永远留在待验里，旧分支上的 68 条处置在新分支上全部不生效，新需求的草稿与上一个迭代的遗留混在一起。上线遗留单列而不记成通过，是为了分清 Agent 经真实入口的通过与人工整体签收。
