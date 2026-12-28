---
title: "待审由看板按场景编号记录；规则和说明都核对过、批注处理完、归位合格才能同意，改内容不用重新同意"
scope: ["self:src/sop_board/authoring.py", "self:src/sop_board/scenarios.py", "self:src/sop_board/status.py", "self:src/sop_board/store.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/cli.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/prompts/check.md", "self:src/sop_board/skills/sop-board/references/scenarios.md"]
source: ["使用者决定（2026-12-28，两份决定）", "self:docs/reference.md"]
verified: {"self": {"commit": "8480a6658ff9308557ea4facd6c2bb174991c284", "date": "2026-12-28"}}
guards: ["self:docs/sop/rules.yaml#RUL-02-P01", "self:docs/sop/rules.yaml#RUL-02-P04", "self:docs/sop/rules.yaml#RUL-02-N03", "self:docs/sop/rules.yaml#RUL-02-N01", "self:docs/sop/rules.yaml#RUL-02-N02", "self:docs/sop/rules.yaml#RUL-02-P05", "self:docs/sop/rules.yaml#RUL-02-N05", "self:docs/sop/rules.yaml#RUL-02-P07"]
tags: ["待审", "草稿", "同意", "撤销同意", "批注", "核对", "待核对", "已核对", "独立核对", "审阅页", "说明", "阴阳合约", "怎么验", "draft check", "draft findings", "draft resolve", "draft approve", "draft-not-ready", "check-not-independent", "approvals", "rule_checks"]
related: ["decisions/2026-12-28-one-path-for-writing-scenarios.md", "decisions/2026-12-28-guide-for-people-same-meaning-as-scenarios.md", "decisions/2026-12-28-board-prepares-the-review.md", "rules/rule-references-and-placement.md", "rules/scenario-identity-by-id.md", "rules/operator-signing.md", "rules/online-rules-from-online-branch.md"]
---
# 待审由看板按场景编号记录；规则和说明都核对过、批注处理完、归位合格才能同意，改内容不用重新同意

**场景的状态**由一个函数推导，不写进场景文件：编号在线上分支上，或有未撤销的同意，为已同意；否则为待审（内部键 `draft`）。待审场景不能执行、复测、设处置、进上线记录。改了四要素仍是已同意，回到未执行。没有声明线上分支或读不到时只看同意记录，并带出读不到的原因。

**规则的核对状态**按本检出的条文推导：规则自己的话与线上分支相同的不需要核对；其余没有核对记录的是待核对；核对过但还有批注没处理的是有批注；都处理完是已核对。核对记录按规则自己的话的摘要（`quotes.mark` 的 `body`）保存，条文一改就回到待核对；只改引用别的规则的写法、增删 `>` 引用的资料原文与来源那一行都不算改，否则把 SOP 和资料对齐一次，几十条规则就全要重新核对。改场景不影响规则的核对状态。重新核对时只核对新写或改过的句子，以及验证它的场景少了一条的句子，其余沿用以前的逐句结果；整条重查会让每一轮都在没变的句子上再提一批，2026-12-28 有一份 SOP 查了四轮都停不下来。

- 核对、写说明由看板自己启动会话接着做，做到使用者可以看为止；场景要改时停下来等写场景的会话（decisions/2026-12-28-board-prepares-the-review.md）。
- 核对由没有参与编写的会话做。会话在本检出做过写场景的工作，开始核对与登记时都拒绝 `check-not-independent`；取不到会话编号时照常登记。
- 核对材料由产品给出：`sop.md` 是 SOP 全文与场景引用到的别的规则；`rules/` 一条规则一份，有原文、验证它的全部场景正文、以前提过没采纳的意见与理由。材料里没有执行结论、证据、代码和用例编号。
- 核对结果逐句抄规则自己的话（`clauses`），每句写明不按它做时哪条场景会失败；写不出来的要列成缺口，或写明为什么在入口上验证不了。缺口只列开发真会犯、使用者遇到了会受影响的错，专门为躲开场景编出来的不算。漏一句、抄得不一样都拒绝登记。
- 每处缺口、每条标题与正文不一致的地方各是一条批注，目标是规则或场景。处理时必须写明改了什么，或不采纳的理由；这些话留在记录里给后来的会话看，不上页面。SOP 没写明的单列，写说明时变成“要你定的”；不补场景的缺口写说明时变成“这次没验到的”。

**说明和场景说的必须是同一件事**，人只看说明就同意，AI 只照场景验收。

- 说明的每一行连着验证它的场景，或写明规则与验证不了的原因；每条待审场景至少出现在一行里，否则不能发布。“怎么验”显示的是场景原文，不另写。
- 说明按行核对，结论、每节的文字与图、要使用者定的问题也各算一行。核对结果按摘要保存，摘要含这一行的文字、连着的场景指纹和规则口径，变了就是没核对，改回原样仍算核对过。
- 写过场景或说明的会话不能核对说明；每一行都要给出判断，漏一行拒绝登记。不一致的登记成批注，目标是这份说明；遗漏只在这次要判断的行连着的场景里找，提过的不再提，否则每次重核都会再找一轮；不采纳的理由显示在那一行下面。
- 决定不补的缺口和理由算进结论那一行的摘要：变了就要重新判断说明有没有告诉读者。规则改掉那句话之后不再算。

**同意的条件**，看板与命令相同：场景引用了存在的规则；这些规则没有待核对的、也没有未处理的批注；现行说明写到了这条场景，写到它的行、所在那一节的文字和结论都核对过，说明没有未处理的批注；场景自己没有未处理的批注；归位合格（rules/rule-references-and-placement.md）。命令点名场景时有一条不满足就整批不登记；不点名时登记满足的，其余写明原因。

- 同意按场景编号记一条，写明同意人与来源：`person` 是本人在看板上点的，`session` 是会话按使用者在对话里的答复代办（以操作者署名），`earlier` 是接入或升级时已有的。
- 看板上的同意带着页面上看到的说明编号和场景内容指纹：说明换过就拒绝，内容与现在不同的场景跳过并写明。同意记录写明看的是哪一版说明。
- 只能撤销自己的同意，撤销后回到待审；编号在线上分支上的不受影响。内网可以批注、同意、撤销自己的同意，须署名。

## 依据

使用者决定（2026-12-28，decisions/2026-12-28-one-path-for-writing-scenarios.md）。原来草稿标记写在文件头，cw2 有 11 条新场景并进已确认的文件后没经审阅就成了已确认；原来的审阅要求逐条读完四要素，使用者说明实际做不到，“同意”因此不能代表核对过。
