---
title: "各检出还没上线的改动自动登记到业务记录库，别处只列内容与本检出不同的"
scope: ["self:src/sop_board/inflight.py", "self:src/sop_board/releases.py", "self:src/sop_board/sop_rules.py", "self:src/sop_board/cli.py", "self:src/sop_board/web.py", "self:src/sop_board/authoring.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/skills/sop-board/references/inflight.md"]
source: ["使用者决定（2026-12-04，已定决策 35）", "使用者决定（2026-12-07）", "self:docs/reference.md"]
verified: {"self": {"commit": "d0f2923d3c14a5fa0db704c1f66db1e1e8d0daf0", "date": "2026-12-07"}}
tags: ["别处在改", "谁在改", "分支冲突", "口径冲突", "合并分支", "进行中的改动", "inflight", "inflight conflicts", "三版", "规则编号", "告知"]
related: ["decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "rules/release-records-and-iteration-scope.md", "rules/rule-references-and-merge-placement.md", "rules/shared-records-without-local-paths.md"]
---
# 各检出还没上线的改动自动登记到业务记录库，别处只列内容与本检出不同的
每个检出里还没上线的改动由看板登记到业务记录库的 `inflight`，别的检出据此知道谁在改哪条规则与场景。

- **进行中的改动**（`inflight.current`）：场景当前内容（编号 + 指纹）不在任何上线记录里的，含草稿；SOP 规则当前口径（规则引用 + 口径摘要 `sop_rules.meaning`）与上线过的各版都不同的：口径摘要只把引用化成规则编号（固定写法、《某文件》R<n>、组织/主/本/该 SOP R<n> 与区间都化成同一串编号，去掉空白与反引号），只改引用写法的规则不算进行中的改动；代价是只换了引用指向的 SOP、编号不变时也不算（使用者 2026-12-07）。登记与别处比较仍用原文摘要。连内容登记，没提交的改动也算。没有上线记录时没有可比的内容，不登记。删掉的规则与场景不登记：从检出的内容分不出“这边删了”与“这边还没合入别人的新增”。
- **同步**在 `cli.scene_board` 里：每次读场景状态时比较本检出的改动与已登记的，不同才写（`inflight.stale`、`inflight.sync`）；场景目录有不合格的文件时不动已登记的。内容回到已上线的样子、随某次上线登记，或检出被移除（`checkout remove` 调 `inflight.forget`）之后，登记随之消失。
- **别处**是别的机器或本机别的检出。只列内容与本检出不同的：同一个分支在两处检出、内容相同的不算。对方那一版已随某次上线登记时，不等对方刷新就不再列（`inflight.live`）。
- **相交**（`inflight.View`）：两边都改了同一条规则或场景且内容不同；一方改了规则、另一方进行中的场景引用它。规则与场景的关系只认场景 `refs` 里固定写法的规则引用。
- 告知的位置：`status`（JSON 的 `inflight` 与文字行）、工作台（场景行、场景详情、概况、业务 SOP 页的规则小节，可展开对方那版与已上线的那一版）、`sop prepare` 与 `merge prepare` 材料里的 `inflight.json`、`sop-board inflight list|show|conflicts`。合并分支前用 `inflight conflicts` 取已上线、本检出、对方三版。
- 看板只比较内容，不看 git 历史：落后的分支上停在某个没上线过的旧版本的规则与场景，也会登记成进行中的改动，合入最新的主分支后消失。
- 登记的内容只用于分支之间比较：不参与状态推导，不回写场景文件。合并之后不另排重验，内容等于某一方那版的场景沿用那一版已有的结论。

## 依据

使用者决定（2026-12-04，decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md）：不同分支改到同一条口径要到合并时才发现；只告知“别处有人在改”而不存内容，要到对方分支上才看得到改成了什么，所以连内容一起登记。
