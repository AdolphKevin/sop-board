---
title: "新场景引用的规则都核对过、批注处理完、归位合格就能执行，不用人同意；说明和场景必须是同一个意思"
scope: ["self:src/sop_board/review.py", "self:src/sop_board/drafts.py", "self:src/sop_board/explain.py", "self:src/sop_board/choices.py", "self:src/sop_board/authoring.py", "self:src/sop_board/scenarios.py", "self:src/sop_board/status.py", "self:src/sop_board/store.py", "self:src/sop_board/launcher.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/cli.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/prompts/check.md", "self:src/sop_board/prompts/check-guide.md", "self:src/sop_board/skills/sop-board/references/scenarios.md"]
source: ["使用者决定（2026-12-28，两份决定）", "使用者决定（2026-12-29）：不再单独请他同意场景", "使用者反馈（2026-12-29）：说明里的内容审核确认过，怎么就没了呢", "self:docs/reference.md"]
verified: {"self": {"commit": "cb078bf364c12cb88c182ad0cb3aeadb2a748c7d", "date": "2026-12-29"}}
guards: ["self:docs/sop/rules.yaml#RUL-02-P01", "self:docs/sop/rules.yaml#RUL-02-P02", "self:docs/sop/rules.yaml#RUL-02-P03", "self:docs/sop/rules.yaml#RUL-02-P04", "self:docs/sop/rules.yaml#RUL-02-P05", "self:docs/sop/rules.yaml#RUL-02-P08", "self:docs/sop/rules.yaml#RUL-02-N01", "self:docs/sop/rules.yaml#RUL-02-N02", "self:docs/sop/rules.yaml#RUL-02-N03"]
tags: ["待核对", "草稿", "执行资格", "批注", "核对", "已核对", "独立核对", "说明", "阴阳合约", "怎么验", "说明不见了", "没写明", "draft check", "draft findings", "draft resolve", "check-not-independent", "draft-not-runnable", "rule_checks", "老场景", "新场景"]
related: ["decisions/2026-12-28-one-path-for-writing-scenarios.md", "decisions/2026-12-28-guide-for-people-same-meaning-as-scenarios.md", "decisions/2026-12-28-board-prepares-the-review.md", "decisions/2026-12-29-people-decide-three-kinds-of-things.md", "rules/choices-asked-once-and-cited.md", "rules/rules-checked-against-sources.md", "rules/rule-references-and-placement.md", "rules/scenario-identity-by-id.md", "rules/online-rules-from-online-branch.md"]
---
# 新场景引用的规则都核对过、批注处理完、归位合格就能执行，不用人同意；说明和场景必须是同一个意思

**场景能不能执行**由一个函数推导（`review.assess`），不写进场景文件，也不记谁同意过：

- **老场景**：编号在线上分支上，或有过结果，或进过上线记录。没有声明线上分支或读不到时，看本检出最近一次提交里有没有这个编号，在本检出用 `draft submit` 提交过的除外：提交进 Git 不等于核对过。老场景照常执行，它引用的规则改了、自己改了四要素也一样；改了四要素回到未执行。
- **新场景**：其余的。引用的规则都存在、都不是待核对的，规则与场景自己没有未处理的批注，归位合格（rules/rule-references-and-placement.md），全部满足就是未执行；差一样就是待核对（内部键 `draft`），显示还差什么。
- 待核对的场景不能执行、复测、设处置、进上线记录，拒绝时写明还差什么和要运行的命令。
- 说明写没写好、核对没核对，都不影响执行。
- 本条说的批注都不含拿资料核对规则记下的（`choices.sourced`）：那些要改的是规则，见 rules/rules-checked-against-sources.md。

**规则的核对状态**按本检出的条文推导：规则自己的话与线上分支相同的不需要核对；其余没有核对记录的是待核对；核对过但还有批注没处理的是有批注；都处理完是已核对。核对记录按规则自己的话的摘要（`quotes.mark` 的 `body`）保存，条文一改就回到待核对；只改引用别的规则的写法、增删 `>` 引用的原文与来源那一行都不算改，否则把 SOP 和资料对齐一次，几十条规则就全要重新核对。改场景不影响规则的核对状态。重新核对时只核对新写或改过的句子，以及验证它的场景少了一条的句子，其余沿用以前的逐句结果；整条重查会让每一轮都在没变的句子上再提一批，2026-12-28 有一份 SOP 查了四轮都停不下来。

- 核对、写说明由看板自己启动会话接着做，看板不接着做的给一段 prompt，由使用者自己的 AI 做；场景要改时停下来等写场景的会话（decisions/2026-12-28-board-prepares-the-review.md）。核对场景排在写说明前面，验收、核对场景、写说明三样可以同时进行。
- 核对由没有参与编写的会话做。会话在本检出做过写场景的工作，开始核对与登记时都拒绝 `check-not-independent`；取不到会话编号时照常登记。
- 核对材料由产品给出：`sop.md` 是 SOP 全文与场景引用到的别的规则；`rules/` 一条规则一份，有原文、验证它的全部场景正文、以前提过没采纳的意见与理由。材料里没有执行结论、证据、代码和用例编号。
- 核对结果逐句抄规则自己的话（`clauses`），每句写明不按它做时哪条场景会失败；写不出来的要列成缺口，或写明为什么在入口上验证不了。缺口只列开发真会犯、使用者遇到了会受影响的错，专门为躲开场景编出来的不算。漏一句、抄得不一样都拒绝登记。
- 每处缺口、每条标题与正文不一致的地方、每处规则没写明的地方各是一条批注，目标是规则或场景。规则没写明的，带着 2～4 种答案和谁会看到不同的结果，由写场景的会话登记成要定的事并写进规则（rules/choices-asked-once-and-cited.md），核对的会话不替它选。
- 处理批注时必须写明改了什么，或不采纳的理由；这些话留在记录里给后来的会话看，不上页面。不补场景的缺口写说明时变成“这次没验到的”。

**说明和场景说的必须是同一件事**：想看细节的人只看说明，AI 只照场景验收。

- 说明的每一行连着验证它的场景，或写明规则与验证不了的原因；这次新写或改过的场景每条至少出现在一行里，否则不能发布。“怎么验”显示的是场景原文，不另写。
- 说明按行核对，结论、每节的文字与图也各算一行。核对结果按摘要保存，摘要含这一行的文字、连着的场景指纹和规则口径，变了就是没核对，改回原样仍算核对过。
- 写过场景或说明的会话不能核对说明；每一行都要给出判断，漏一行拒绝登记。不一致的登记成批注，目标是这份说明；遗漏只在这次要判断的行连着的场景里找，提过的不再提，否则每次重核都会再找一轮；不采纳的理由显示在那一行下面。改过一次还对不上的，意见标在那一行下面，说明照常给人读，不再来回改。
- **核对过一版的说明一直能打开**：之后场景、规则或说明怎么改，都只在最上面写现在差什么，没核对过的行标在原处，超过一半时只写在最上面。发布过说明的分支用自己最新的一版，场景文件不合格、读不出场景时也留着；没发布过的用和它的场景最对得上的一版，取全局最新的会把别的分支正在改的说明给它看。
- 决定不补的缺口和理由算进结论那一行的摘要：变了就要重新判断说明有没有告诉读者。规则改掉那句话之后不再算。

## 依据

使用者决定（2026-12-28，decisions/2026-12-28-one-path-for-writing-scenarios.md）。原来草稿标记写在文件头，cw2 有 11 条新场景并进已确认的文件后没有任何人核对过就成了已确认。

使用者决定（2026-12-29，decisions/2026-12-29-people-decide-three-kinds-of-things.md）。原来还要使用者同意才能执行；他不逐条看，“同意”不能代表核对过，却让验收停下来等。
