---
title: "要定的事逐件登记：归谁定、现在按什么做、看过没有、写没写进规则都推导出来；同一件只说一次，规则逐字引用定下的那句话"
scope: ["self:src/sop_board/choices.py", "self:src/sop_board/overview.py", "self:src/sop_board/quotes.py", "self:src/sop_board/authoring.py", "self:src/sop_board/cli.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/releases.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/prompts/author-sop.md", "self:src/sop_board/skills/sop-board/references/choices.md"]
source: ["使用者决定（2026-12-29，两份决定）", "self:docs/reference.md"]
verified: {"self": {"commit": "d8a096a4b39d6eb02f10c6b584dfeabe9662ea30", "date": "2026-12-29"}}
guards: ["self:docs/sop/rules.yaml#RUL-09-P01", "self:docs/sop/rules.yaml#RUL-09-P02", "self:docs/sop/rules.yaml#RUL-09-P04", "self:docs/sop/rules.yaml#RUL-09-P06", "self:docs/sop/rules.yaml#RUL-09-N01", "self:docs/sop/rules.yaml#RUL-09-N02", "self:docs/sop/records.yaml#REC-08-P01", "self:docs/sop/records.yaml#REC-08-N01"]
tags: ["要定的事", "要你选的", "AI 替你定的", "没看过", "都看过了", "口径", "没写明", "按建议", "难以撤回", "ask", "tell", "irreversible", "line", "told_at", "seen_at", "choice add", "choice wait", "choice answer", "choice close", "只做一次", "behind", "还没照着做", "--rest", "choices_to_write", "to_write", "来源", "引用原文", "summary", "--release", "首页", "api/choice/answer", "api/choice/seen"]
related: ["decisions/2026-12-29-people-decide-three-kinds-of-things.md", "decisions/2026-12-29-tell-every-visible-decision.md", "rules/rules-checked-against-sources.md", "rules/scenario-check-before-run.md", "rules/operator-signing.md", "rules/rule-doubts-decided-by-people.md"]
---
# 要定的事逐件登记：归谁定、现在按什么做、看过没有、写没写进规则都推导出来；同一件只说一次，规则逐字引用定下的那句话

资料、已有规则与线上口径都没写明、又要写进规则的口径，每件登记一条，挂在分支和 SOP 上，写明现在的情况、2～4 个选项（第一项是建议）、选了会怎样、建议的理由。三种：`ask` 请他选（拿不准的、资料互相矛盾的，后一种带着两边的原文 `quotes`）；`tell` AI 定了、用一行 `line` 告诉他；`irreversible` 他定了才动。件数没有上限；哪些算哪一种由会话判断，标准在 choices.md 的「先判断」。

**下面几样只推导，不另存**：

- **归谁定**：`tell` 归 AI，其余归人。
- **现在按什么做**：有答复按答复；没有答复按建议；难以撤回的没有答复时什么都不按，也不能写进规则。
- **没看过**（`unseen`）：归 AI 定、没有答复、没有记成看过的。记成看过只有两种途径：他在看板点“都看过了，没问题”，或在对话里说其余没问题、会话用 `--rest` 登记；没有回应不算。改了内容的那一件重新算没看过。
- **写进规则没有**：这份 SOP 里有规则引用它，并且引用的那句话与“现在按什么做”一字不差（比较前统一空白与标点写法）。所以改答复之后自动变回没写进，规则改好又自动消失；状态跟着 SOP 文件走，合并分支不用另外处理。
- **有没有照他定的做**（`behind`）：有答复、还没写进规则，并且规则正引用着旧的那句，或它是难以撤回的，或答复和建议不同。答复就是建议的不算：AI 本来就在照它写，刚点完就写“还没照着做”，使用者会以为没有生效。
- 引用它的规则已经和线上分支相同，或资料里已经写明、等着照资料改的，首页、命令与会话都不列。

**规则里的写法**固定为两行：`来源：要定的事 #12`，下一行 `> <定下的那句话>`。登记 SOP 与写回存疑时核对：编号不存在或已关掉、难以撤回的还没有答复、引用的话和现在按什么做的不同，都拒绝并写明是哪条规则、现在应当是哪句。这类引用不到产品资料里找，只有它的规则不算“资料还没写上”。

**只做一次的难以撤回的事**（真实付款、清理数据）不写进规则：照他定的做完，用 `choice close` 写明做了什么关掉，不用再定的也这样关掉。它没有规则可引用，不关掉首页就会一直写着没照着做。

**告诉与答复**：

- 给使用者的话只由 `choice wait` 给出：等拿资料核对完（rules/rules-checked-against-sources.md），对不上的先改好，再把还没说过的写成一条消息，并记下说过。同一件不说第二遍，之前说过没看的只写件数。
- 文字由一个函数生成（`choices.say`），命令、对话与 `summary` 用同样的话；首页、`summary` 与 `status --json` 的 `choices` 用同一份推导，不各算一遍。
- 上线前再列一次：场景都通过或 `summary --release` 时把没看过的逐件列出；`release add` 的输出带着没看过的和在等他的，登记不因此拒绝。
- 整批校验，有一处不合格整批不登记；同一份 SOP 不能有两件同名的。
- 任何一件都能回答、能改，包括 AI 定的和答过的；以前的答复留着。`--rest` 只管告诉过他的：还在等的 `ask` 记成按建议，没看过的 `tell` 记成看过，不包括难以撤回的。
- 看板提交时逐件写明页面上显示的每一件，免得把打开页面之后才登记的也算进去。内网可以回答，须署名，规则同批注。

## 依据

使用者决定（2026-12-29，decisions/2026-12-29-people-decide-three-kinds-of-things.md、decisions/2026-12-29-tell-every-visible-decision.md）。一份需求分三次问了 15 个口径，问完就停下来等；改成最多问 5 件之后，没问的那些他又不知道。只把“告诉他”写进随包技能的说明拦不住漏说、重复说和定了不写进规则，所以说过没有、看过没有、写进规则没有都由命令判断。
