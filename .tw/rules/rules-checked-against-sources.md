---
title: "新写和改过的规则由没参与编写的会话拿产品资料逐句核对，结果只有四种；核对没做成、意见没改完都写明，不拦编写、验收和上线"
scope: ["self:src/sop_board/source_review.py", "self:src/sop_board/choices.py", "self:src/sop_board/review.py", "self:src/sop_board/drafts.py", "self:src/sop_board/launcher.py", "self:src/sop_board/web.py", "self:src/sop_board/cli.py", "self:src/sop_board/prompts/check-sources.md", "self:src/sop_board/skills/sop-board/references/choices.md"]
source: ["使用者决定（2026-12-29）", "self:docs/reference.md"]
verified: {"self": {"commit": "40fcb2de02da934b3024cca0f3d6270b685d5a1d", "date": "2026-12-29"}}
guards: ["self:docs/sop/rules.yaml#RUL-09-P05", "self:docs/sop/rules.yaml#RUL-09-N03", "self:docs/sop/rules.yaml#RUL-02-P08"]
tags: ["拿资料核对", "核对规则", "产品资料", "照错资料", "没告诉", "资料矛盾", "source_checks", "checking-rules", "check-sources", "stated", "differs", "conflict", "untold", "draft findings", "draft resolve", "重新核对", "api/choice/check", "to_fix"]
related: ["decisions/2026-12-29-tell-every-visible-decision.md", "decisions/2026-12-28-board-prepares-the-review.md", "decisions/2026-12-23-sop-rules-quote-sources.md", "rules/choices-asked-once-and-cited.md", "rules/scenario-check-before-run.md"]
---
# 新写和改过的规则由没参与编写的会话拿产品资料逐句核对，结果只有四种；核对没做成、意见没改完都写明，不拦编写、验收和上线

规则里的引用由程序逐字核对过（decisions/2026-12-23-sop-rules-quote-sources.md），但引用对得上不代表规则照着它写：漏了条件、只照了矛盾资料的一边、自己定了没说，程序都看不出来。所以另由一个会话读资料核对。

- **核对哪些句子**（`source_review.pending`）：带着资料编写过的 SOP 里，和线上分支不同的规则，其中没核对过的句子。核对记录（`source_checks`）按句子的摘要保存，改一句只重查那一句。使用者答复过的、核对会话自己登记的那句不再查。
- **由看板自动启动**，排在核对场景和写说明前面，一次最多 40 条规则，同一份 SOP 的放在一起。同一批内容最多自动做两次；还做不成就不再试，后面的核对照常进行，首页和 `choice wait` 写明还没核对过及原因，本机可以点“重新核对”。写场景、验收与登记上线不等它，只有给使用者的那条消息等它做完。
- **给它的材料**：规则原文、所在的和引用到的 SOP、用同一份资料写的别的 SOP、历次编写用过的资料、资料位置在同一个提交上的列文件与读文件命令、以前没有采纳的意见与理由。别的 SOP 一起给，是因为资料里的一句可能写在另一份里，不给就会当成漏写。
- **结果只有四种**：

  | `says` | 说明 | 去向 |
  | --- | --- | --- |
  | `stated` | 资料写明了，规则却当成 AI 定的 | 批注，编写的会话换成引用资料；照做之后那件要定的事自动关掉 |
  | `differs` | 规则和资料说的不一样，或漏了条件 | 批注，编写的会话照资料改，或写明不采纳的理由 |
  | `conflict` | 两份产品资料说法矛盾 | 登记成 `ask`，带两边原文；原来是 `tell` 的改成 `ask` |
  | `untold` | AI 定了、用户看得见、没有告诉他 | 登记成 `tell` 或 `ask` |

- 每一项都逐字抄规则原句；说资料写着的还要逐字引用资料原文，程序核对得上才收。整份一起登记，一次写出全部不合格的地方。
- 核对的会话不改规则、场景和资料，也不能是在本检出写过规则或场景的会话。
- **意见没改完时**，只有规则要改：新场景照常能执行，看过的说明照常能打开，并在最后逐条列出资料原文与出处；首页和说明页给使用者的是同一句话“照资料改规则”。这类批注由 `choices.sourced` 一处判断，数没处理的批注时都要排除它。
- 照意见改好的那一句由 `draft resolve` 登记成已核对，不再为它启动一次。
- 批注记着核对出来的分支，只在那个分支上提示要改。

## 依据

使用者决定（2026-12-29，decisions/2026-12-29-tell-every-visible-decision.md）：“我怎么知道 AI 有没有定错呢？”拿真实的一份需求试跑，27 条规则里有 11 处和资料对不上、22 件该告诉他却没登记，引用原文的核对全部是通过的。
