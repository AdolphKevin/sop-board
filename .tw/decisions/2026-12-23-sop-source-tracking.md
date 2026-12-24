---
title: "业务 SOP 的资料记下出处，资料或规则单方面改了都提示；定下的口径先写进资料，再改规则"
scope: ["self:src/sop_board/authoring.py", "self:src/sop_board/config.py", "self:src/sop_board/settings.py", "self:src/sop_board/cli.py", "self:src/sop_board/runs.py", "self:src/sop_board/sources.py", "self:src/sop_board/online.py", "self:src/sop_board/web.py", "self:src/sop_board/mcp.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/prompts/author-sop.md", "self:src/sop_board/prompts/author-sop-sources.md", "self:src/sop_board/prompts/merge.md", "self:src/sop_board/skills/sop-board/SKILL.md", "self:src/sop_board/skills/sop-board/references/rules.md", "self:src/sop_board/skills/sop-board/references/author-sop.md", "self:docs/reference.md", "self:docs/standard.md", "self:docs/sop-guide.md", "self:docs/sop/rules.yaml"]
source: ["使用者说明（2026-12-23）：原型、Flow Board、文档平台是面对不同人群的独立产品，统一成一个入口总有一方要妥协；常驻 Agent 只在特定频道里活跃，产品和研发用自己的 agent 改原型或 Flow Board 时不会通知它，靠它同步已经名存实亡；Flow Board 本身是通用产品，改造要从这点考虑", "使用者确认（2026-12-23）：按“只改资料这个概念、两个方向都比对、只提示不拦”的方向实现，本条与 docs/sop/rules.yaml 的 RUL-08 一并确认"]
status: "accepted"
tags: ["资料", "出处", "资料位置", "sources", "sop prepare", "sop submit", "确认记录", "口径同步", "口径清单", "原型", "PRD", "上游", "资料变了", "资料还没写上", "只在本机", "重新登记", "写回", "常驻 Agent", "Notion", "settle_doubts"]
related: ["decisions/2026-12-23-sop-rules-quote-sources.md", "decisions/2026-12-24-notion-documents-as-sources.md", "decisions/2026-12-09-clarify-before-development-and-assign-with-rules.md", "decisions/2026-12-09-standing-agent-confirmer-and-iteration-branch.md", "decisions/2026-12-16-standing-agent-settles-doubts.md", "decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md", "rules/sop-multiple-submissions.md", "rules/online-rules-from-online-branch.md", "rules/shared-records-without-local-paths.md"]
---
# 业务 SOP 的资料记下出处，资料或规则单方面改了都提示；定下的口径先写进资料，再改规则

## 背景

业务 SOP 写成之后，资料（PRD、原型、口径清单）和规则各自在改，对不上时没有谁会发现。2026-12-23 在 cw2 核对到：

- 规则改了，资料没改：关键指标对齐之后又定了 15 条口径，都没有回到原型。原型停在 12-16，仍写三组，R13 已经是四组。
- 资料别人打不开：业务 SOP 登记的 22 份资料里，17 份在各个仓库里都找不到。
- 资料清单会丢：改正已有 SOP 要先删确认记录再登记，清单只剩这一次的资料。线上 12 份业务 SOP 里，8 份现在只列着一份讲引用写法的说明。

原型、Flow Board 与文档平台给不同的人用，不统一成一个入口；常驻 Agent 只听得到它所在频道里的对话，也不能靠它同步（使用者 2026-12-23）。所以由看板在人和 agent 本来就会经过的地方自己去比，不靠谁来通知。

2026-12-09 没有采用“中心只做口径与上游材料的同步”，理由是上游没有变。上面的事实说明对齐之后两边都还在变，所以采用其中的记录来源、与上游比对，仍不推送变更。服务于首要价值的第二件事：业务规则跟着对话更新。

## 决定

只改 Flow Board 已有的“资料”，不让它认识原型或口径清单。

1. **资料位置（可选）**：`config.yaml` 的 `sources: {repo, branch, path}` 写明资料在哪个仓库、分支、目录，设置页也能填。`repo` 是本机副本的路径，不登记进 `repos`。单独改它不受进行中的工作限制。没有声明的项目不比较、不提示。
2. **记下出处**：确认记录写明每份资料的仓库名、分支、路径与提交，不在资料位置里的写“只在本机”。内网的业务 SOP 页会显示确认记录，所以不写远端地址和本机路径。
   - `sop prepare` 取那个分支上最新的一版，本机副本旧了不影响；本机改了还没推送的，算只在本机。
   - 规则与确认记录用名字称呼资料，不再用每次重排的 S1、S2。
   - 再次登记不用先删确认记录：命令更新确认人、时间和这次用到的资料，其余资料保留（没有声明资料位置的项目也这样）。不再是依据的，会话删掉那一行。
3. **两个方向都查**，拿规则引用的原文和资料比，怎么比见 decisions/2026-12-23-sop-rules-quote-sources.md：
   - 资料变了：规则引用的那句话在资料位置上改了或没了。
   - 资料还没写上：新定或改过口径的规则，引用的原文在资料位置里找不到，或没有跟着换。这些规则写进确认记录，`settle_doubts` 写回的也一样。
   - 是否改过口径，和登记过的内容比，只改引用写法不算。登记过的内容记在业务记录库这次工作的结果里，不升格式；没有记录时以线上分支那一版为底。
4. **什么时候比**：`sop prepare`、`run prepare` 立刻取最新一版（两次至少隔 15 秒），`status` 与看板最多每 5 分钟取一次。`run prepare` 与 brief 只列本轮场景引用到的业务 SOP，`status`、`sop prepare` 与业务 SOP 页列全部。上面两类一直提示到处理完，资料变了的附查看差异的命令；“只在本机”合成一行。取不到或读不到时写明，不说成一致，原因只在本机给出。
5. **规则跟上才算处理完**：按资料改规则或它引用的原文，再登记一次。不用改的，或口径来自别的规则的，用 `sop submit --source-ok <规则编号> --note <理由>`。
6. **先写资料，再改规则**：声明了资料位置时，会话把对话里定下的口径先写进资料，给使用者看过再推送，然后改规则、引用刚写进去的原文、登记。
7. **不做的事**：不解析资料的格式；看板不改、不推送资料仓库；不因为对不上拦登记、准备或验收。

## 备选

- 常驻 Agent 一次改三处：别人用自己的 agent 改了哪一处，它不知道。
- 搬进同一个入口，或把 Flow Board 嵌进原型：搬到哪边都有人用不了。
- 看板把规则的改动写回资料：要认识每个项目的格式，还要替人改别人的仓库。
- 对不上时拦住验收：资料里改一个错字也会让验收停下。
- 把资料仓库登记进 `repos`：会算进产品快照与 worktree，资料一改就重启本机环境。

## 后果

- 规则改了却没有重新登记的，看不出来。
- Notion 里的需求文档也能比（decisions/2026-12-24-notion-documents-as-sources.md）；别的没有进仓库的资料算只在本机，不比较。资料随功能分支走的项目不必声明。
- 声明之前登记的业务 SOP 没有出处，不提示，下次登记时补上。
- “文档落后于口径”的清单由看板列出、改规则的会话处理，不再由口径确认人清理（decisions/2026-12-09-standing-agent-confirmer-and-iteration-branch.md）。
- 实现时一并改 `docs/reference.md`、`docs/standard.md`、`docs/sop-guide.md`、随包提示词与技能、rules/sop-multiple-submissions.md，并给演示项目加资料仓库。
- cw2 把资料位置指向原型仓库的需求目录，先在还没有业务 SOP 的“AI 销售”上用。

## 放弃过的做法

- 改正已有业务 SOP 时先删掉确认记录再登记，资料清单只取这一次的资料
  放弃原因：原来的资料从清单里消失，没法再和它比较
  来源：`docs/reference.md` §9“业务 SOP”；cw2 2026-12-07 重新登记前后的确认记录
  关键词：删去确认记录、重新登记、sources.json、资料清单、资料编号、S1
- 声明了资料位置的项目，把开发者的答复存成本机文件作为资料
  放弃原因：答复只在登记它的人的电脑上，资料里仍是旧的口径
  来源：随包 `references/rules.md`“写回开发者确认的口径”
  关键词：答复原文存成文件、只在本机、product-decisions
