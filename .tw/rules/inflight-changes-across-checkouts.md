---
title: "各检出相对线上分支进行中的改动自动登记到业务记录库，别处只列内容与本检出不同的"
scope: ["self:src/sop_board/inflight.py", "self:src/sop_board/status.py", "self:src/sop_board/store.py", "self:src/sop_board/online.py", "self:src/sop_board/sop_rules.py", "self:src/sop_board/cli.py", "self:src/sop_board/web.py", "self:src/sop_board/authoring.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/skills/sop-board/references/inflight.md"]
source: ["使用者决定（2026-12-04，已定决策 35）", "使用者决定（2026-12-07）", "使用者决定（2026-12-07，比较的底改为线上分支，见 decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md）", "self:docs/reference.md"]
verified: {"self": {"commit": "d8a096a4b39d6eb02f10c6b584dfeabe9662ea30", "date": "2026-12-29"}}
tags: ["别处在改", "谁在改", "分支冲突", "口径冲突", "合并分支", "进行中的改动", "inflight", "inflight conflicts", "三版", "规则编号", "告知", "线上分支", "比较的底", "baseline", "merge-base", "分叉处", "online-index", "inflight_origins", "第一个写出"]
related: ["decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md", "rules/online-rules-from-online-branch.md", "rules/release-records-and-iteration-scope.md", "rules/rule-references-and-placement.md", "rules/shared-records-without-local-paths.md"]
---
# 各检出相对线上分支进行中的改动自动登记到业务记录库，别处只列内容与本检出不同的
每个检出相对线上分支进行中的改动由看板登记到业务记录库的 `inflight`，别的检出据此知道谁在改哪条规则与场景。

- **比较的底是线上分支**（`online.baseline`，`scenarios.online_branch`）：线上分支上的内容是确认过的业务，它自己不算在改。停在线上分支上的检出不登记（`inflight.current`），别处登记在线上分支上的行不列（`inflight.live`、`online.changing`、`online.incoming`）。本检出与线上分支不同，是本分支在重新校对这条口径。上线记录不参与：它和进行中的改动一起划定迭代的验收范围（rules/release-records-and-iteration-scope.md）。
- **进行中的改动**（`inflight.current`）：场景当前内容（编号 + 指纹，含待核对的）、SOP 规则当前口径（规则引用 + 口径摘要 `sop_rules.meaning`）与线上分支上的不同，并且与分叉处（本检出 HEAD 与线上分支的 merge-base）的也不同。与分叉处相同的是这个分支没动过、线上分支后来改了的，合入之后就一样，不算这个分支在改。求不出分叉处时只与线上比。口径摘要只把引用化成规则编号（固定写法、《某文件》R<n>、组织/主/本/该 SOP R<n> 与区间都化成同一串编号，去掉空白与反引号），只改引用写法的规则不算进行中的改动；代价是只换了引用指向的 SOP、编号不变时也不算（使用者 2026-12-07）。登记与别处比较仍用原文摘要。连内容登记，没提交的改动也算。删掉的规则与场景不登记：从检出的内容分不出“这边删了”与“这边还没合入别人的新增”。
- **没有比较的底时说出来**：没有声明线上分支时不登记，已登记的随之删除；声明了但这次读不到时不动已登记的，本检出的改动照登记的列。两种情况 `View.note` 都写明是哪一种，`status`、工作台与 `inflight list` 给出；读不到的原因只在本机给出（git 的报错里可能有远端地址）。
- **内容索引**（`online.index_of`）：线上分支与分叉处各一份 `{规则引用: 摘要, 场景编号: 指纹}`，按提交存在 `<数据目录>/online-index/`，一个提交一个文件，留最近用过的 `INDEX_KEPT` 个。每次读场景状态都要比较，解析全部场景文件要一两秒，所以不在每次读取时解析；摘要算法变了就加 `INDEX_FORMAT`。
- **同步**在 `cli.scene_board` 里：配置合格且场景目录可读时，比较本检出的改动与已登记的，不同才写（`inflight.stale`、`inflight.sync`）。场景文件不合格时保留已有登记；项目配置不合格时也保留已有登记，并暂停读取远端。内容与线上分支相同（合并进了线上分支，或改了回去），或检出被移除（`checkout remove` 调 `inflight.forget`）之后，登记随之消失。内容没变时保留原来的登记人与时间，别的字段照样更新。
- **谁第一个写出**（`inflight_origins`）：每一版内容第一次登记时记下分支，之后不改也不删，检出换分支或移除也留着。本迭代据此分清哪些场景是别的分支带来的。
- **别处**是别的机器或本机别的检出。只列内容与本检出不同的：同一个分支在两处检出、内容相同的不算。对方那一版已经与线上分支相同时，不等对方刷新就不再列（`inflight.live`）。
- **相交**（`inflight.View`）：两边都改了同一条规则或场景且内容不同；一方改了规则、另一方进行中的场景引用它。规则与场景的关系只认场景 `refs` 里固定写法的规则引用。
- 告知的位置：`status`（JSON 的 `inflight` 与文字行）、工作台（场景行、场景详情，没选场景时的“要注意的”只列两边相交的）、业务 SOP 页的规则小节（可展开对方那版与线上的那一版）、`sop prepare` 与 `draft prepare` 材料里的 `inflight.json`、`sop-board inflight list|show|conflicts`、线上口径的“别的分支正在改”。合并分支前用 `inflight conflicts` 取线上、本检出、对方三版（线上那一版取自 `online.version`，带分支与提交）。
- 登记的内容只用于分支之间比较和划定本迭代：不改变场景的状态，不回写场景文件。合并之后不另排重验，内容等于某一方那版的场景沿用那一版已有的结论。

## 依据

使用者决定（2026-12-04，decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md）：不同分支改到同一条口径要到合并时才发现；只告知“别处有人在改”而不存内容，要到对方分支上才看得到改成了什么，所以连内容一起登记。

使用者决定（2026-12-07）：“别的分支正在改”指线上分支以外的分支正在改。线上分支是上线分支，改好合进去的都是确认过的业务；本分支与它有冲突时，不是线上分支正在改，而是本分支正在重新校对口径。所以比较的底是线上分支，不是上线登记。
