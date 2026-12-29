---
title: "要定的事逐件登记：归谁定、现在按什么做、写没写进规则都推导出来；一份 SOP 只问一次，规则逐字引用定下的那句话"
scope: ["self:src/sop_board/choices.py", "self:src/sop_board/overview.py", "self:src/sop_board/quotes.py", "self:src/sop_board/authoring.py", "self:src/sop_board/cli.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/prompts/author-sop.md", "self:src/sop_board/skills/sop-board/references/choices.md"]
source: ["使用者决定（2026-12-29）", "self:docs/reference.md"]
verified: {"self": {"commit": "371e8b6e5c9289f2753547e525a615a5e77b3b36", "date": "2026-12-29"}}
guards: ["self:docs/sop/rules.yaml#RUL-09-P01", "self:docs/sop/rules.yaml#RUL-09-P02", "self:docs/sop/rules.yaml#RUL-09-P04", "self:docs/sop/rules.yaml#RUL-09-N01", "self:docs/sop/rules.yaml#RUL-09-N02", "self:docs/sop/records.yaml#REC-08-P01", "self:docs/sop/records.yaml#REC-08-N01"]
tags: ["要定的事", "要你定的", "AI 替你定的", "口径", "没写明", "按建议", "一次问完", "难以撤回", "irreversible", "visible", "minor", "late", "choice add", "choice answer", "choice close", "只做一次", "behind", "还没照着做", "--rest", "choices_to_write", "来源", "引用原文", "summary", "首页", "api/choice/answer"]
related: ["decisions/2026-12-29-people-decide-three-kinds-of-things.md", "rules/scenario-check-before-run.md", "rules/operator-signing.md", "rules/rule-doubts-decided-by-people.md", "decisions/2026-12-23-sop-rules-quote-sources.md"]
---
# 要定的事逐件登记：归谁定、现在按什么做、写没写进规则都推导出来；一份 SOP 只问一次，规则逐字引用定下的那句话

资料、已有规则与线上口径都没写明、又要写进规则的口径，每件登记一条，挂在分支和 SOP 上，写明现在的情况、2～4 个选项（第一项是建议）、选了会怎样、建议的理由。

**下面几样只推导，不另存**：

- **归谁定**：难以撤回的（`irreversible`）归人；会改变用户平常看到的结果的（`visible`）归人，但这个分支上这份 SOP 已经问过一批的，之后登记的归 AI，标“后来发现”；其余（`minor`）归 AI。那一批的口径都合进线上分支之后，重新算第一批。
- **现在按什么做**：有答复按答复；没有答复按建议；难以撤回的没有答复时什么都不按，也不能写进规则。
- **写进规则没有**：这份 SOP 里有规则引用它，并且引用的那句话与“现在按什么做”一字不差（比较前统一空白与标点写法）。所以改答复之后自动变回没写进，规则改好又自动消失；状态跟着 SOP 文件走，合并分支不用另外处理。
- **有没有照他定的做**（`behind`）：有答复、还没写进规则，并且规则正引用着旧的那句，或它是难以撤回的，或答复和建议不同。答复就是建议的不算：AI 本来就在照它写，刚点完“都按建议”就写“还没照着做”，使用者会以为没有生效。
- 引用它的规则已经和线上分支相同时，首页、命令与会话都不再列。

**规则里的写法**固定为两行：`来源：要定的事 #12`，下一行 `> <定下的那句话>`。登记 SOP 与写回存疑时核对：编号不存在或已关掉、难以撤回的还没有答复、引用的话和现在按什么做的不同，都拒绝并写明是哪条规则、现在应当是哪句。这类引用不到产品资料里找，只有它的规则不算“资料还没写上”。

**只做一次的难以撤回的事**（真实付款、清理数据）不写进规则：照他定的做完，用 `choice close` 写明做了什么关掉，不用再定的也这样关掉。它没有规则可引用，不关掉首页就会一直写着没照着做。

**问与答**：

- 一批归人定的 `visible` 最多 5 件，超过就整批拒绝。整批校验，有一处不合格整批不登记；同一份 SOP 不能有两件同名的。
- 问使用者的文字由一个函数生成（`choices.say`），命令、对话与 `summary` 用同样的话；首页、`summary` 与 `status --json` 的 `choices` 用同一份推导，不各算一遍。
- 先后只有一种：日常看得到的在前，预先选中建议；难以撤回的在后，标“你定了才动”，不预先选中；再后面是只有他本人能做的事和待决定的口径存疑。导航上的件数和首页用同一算法。
- 任何一件都能回答、能改，包括 AI 定的和答过的；以前的答复留着。`--rest` 只把还在等的 `visible` 记成按建议，不包括难以撤回的。
- 看板提交时逐件写明页面上显示的每一件，不发“其余按建议”。内网可以回答，须署名，规则同批注。

## 依据

使用者决定（2026-12-29，decisions/2026-12-29-people-decide-three-kinds-of-things.md）：一份需求分三次问了 15 个口径，全部建议按现状；问完就停下来等。只把提问写进随包技能的说明拦不住再问第二次、问太多和定了不写进规则，所以这三样由命令判断；哪些算“改变平常看到的结果”仍由会话判断。
