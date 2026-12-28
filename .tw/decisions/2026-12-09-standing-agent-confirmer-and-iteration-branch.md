---
title: "常驻 Agent 在 Flow Board 之外、经 Slack 与人对话；口径确认人是告知口径的人，一个分支装一个迭代"
scope: ["self:src/sop_board/doubts.py", "self:src/sop_board/mcp.py", "self:src/sop_board/authoring.py", "self:src/sop_board/inflight.py", "self:src/sop_board/prompts/author-sop.md", "self:src/sop_board/skills/sop-board/references/rules.md", "self:src/sop_board/skills/sop-board/references/author-sop.md"]
source: ["使用者决定（2026-12-09：常驻 Agent 先放使用者本机，有必要再换独立的电脑，接入 Slack，线下裁定与对它判断的纠正都在 Slack 里回复；交付人取 Notion 需求的“交付Owner”；产品主动告知常驻 Agent 有新需求时开始澄清（同日改写，原先是产品创建 Notion 需求时），给需求建了代码分支就算开始开发；口径确认人按把口径告知常驻 Agent 的人算；一个分支装一个迭代；未决定的推断可以先照着实现；口径确认人得有人；产品在 Slack 里回答存疑；产品不在原型批注和 PRD 里带规则编号，“文档落后于口径”的清单由口径确认人清理）", "使用者决定（2026-12-11）：常驻 Agent 经 MCP 转达人的决定"]
status: "accepted"
tags: ["常驻 Agent", "中心化 Agent", "Slack", "口径确认人", "交付Owner", "交付人", "迭代分支", "开始开发", "Notion", "分支字段", "口径存疑", "决定卡片", "确认状态", "推断", "待确认", "规则编号", "原型批注", "PRD", "Claude Tag", "Socket Mode"]
related: ["decisions/2026-12-09-clarify-before-development-and-assign-with-rules.md", "decisions/2026-12-09-standing-agent-app-embeds-codex-sdk.md", "decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md", "rules/rule-doubts-decided-by-people.md", "rules/inflight-changes-across-checkouts.md", "rules/online-rules-from-online-branch.md"]
---
# 常驻 Agent 在 Flow Board 之外、经 Slack 与人对话；口径确认人是告知口径的人，一个分支装一个迭代

## 背景

decisions/2026-12-09-clarify-before-development-and-assign-with-rules.md 定了从需求到上线的六环，由常驻 Agent 接起来。这里记它是谁、怎么与人对话、几条界线怎么划，以及实现时 Flow Board 要改什么。

cw2 团队的现状（使用者 2026-12-09）：任务按需求交付人全权负责，前后端没有固定的负责范围；另一位开发装了 Flow Board，测试和产品不装，Flow Board 对他们太偏技术。2026-12-09 核对：Notion 需求库没有分支字段；cw2 后端 15 个远端分支都不带 Jira 单号，一个分支装一整个迭代。

## 决定

使用者 2026-12-09 确认，**没有实现**。

角色与界线：

- **常驻 Agent 是 Flow Board 之外的角色**：一个常开的自建应用，内嵌 agent，使用 Flow Board 的命令与 MCP 入口、Notion、Jira 和 Slack。先放在使用者本机，有必要再换独立的电脑。看板不为它加调度或后台任务。用什么跑见 decisions/2026-12-09-standing-agent-app-embeds-codex-sdk.md。
- **与人对话都在 Slack**：提问、线下裁定的补记、对它判断的纠正，都是在 Slack 里直接回复它。产品在 Slack 里回答口径存疑；产品的 agent 经看板的 MCP 入口查口径、提存疑。
- **口径确认人是把口径告知常驻 Agent 的人**。需求正文写明的以文档为依据；有人告知的，告知的人是确认人；都没有的是推断。待定事项在该需求的 Slack 线程里问，提到需求的创建人与交付Owner，谁回答谁就是确认人。新需求的第一件事是确认它有人。
- **交付人取 Notion 需求的“交付Owner”字段**。
- **“开始澄清”是产品主动告知常驻 Agent 有新需求**：在 Slack 里告诉它，给出 Notion 上的需求。常驻 Agent 不自己去查有没有新需求。
- **“开始开发”是需求填了分支、并且分支已经建出来**。一个分支装一个迭代，需求上填的是迭代分支，一个分支同时做多个需求；并行分支最后也合进迭代分支。分支建出来之前，澄清结果记在挂在需求上的记录里，之后写进该分支的业务 SOP。
- **口径与上游材料的对应只记在规则一侧**。“文档落后于口径”的清单由看板列出（decisions/2026-12-23-sop-source-tracking.md）。

问人的方式：

- 每条规则有确认状态（文档写明、有人确认、推断），由口径存疑推出，不另设确认流程。
- 整理口径时的缺口走口径存疑，不由 agent 补上后当成定论。
- 问题写成决定卡片：一句话的问题、一个带数字的例子、各选项在产品上的差别、建议。
- 推断可以在决定前先照着实现；这样得出的结果要标明，上线登记时列出。
- 人的回答记成决定时写两部分：回答人的原话，和标明为“常驻 Agent 的理解”的转述，署名是回答人。它在线程里确认时带上这句理解，理解有误由回答人在线程里改口。回答对不上卡片上的选项时不记，先问清。
- 不回答不算同意。常驻 Agent 的发现以意见和建议给出，人可以纠正。已有的业务 SOP 不回头逐条审计。

## 备选

- **用 Claude Tag（Slack 里的 Claude）当常驻 Agent**：它跑在云端沙箱里，够不到本机的检出和内网的记录库。
- **用 Slack 连接器**：以登录用户本人的身份发言，只能轮询。常驻 Agent 要有自己的机器人身份，所以用独立的 Slack 应用，以 Socket Mode 连接，不需要公网入口。

## 后果

- 现行规则在实现前不变：rules/rule-doubts-decided-by-people.md 仍要求遇到待决定的存疑先取得人的决定，整理 SOP 的提示词仍要求去掉“待确认”并在对话里问操作者。
- 实现时 Flow Board 要改：规则的确认状态；整理时的缺口改走口径存疑；“先取得决定”改为可以照推断先做并标明；挂在需求上的澄清记录；每个需求一页的进展。前三项会改写上面那条规则与提示词。
- 使用者决定（2026-12-11）让常驻 Agent 只经规则源的 MCP 查存疑、提出存疑和转达决定。人在 Slack 对话里明确做出决定后，常驻 Agent 用 `record_decision` 转达，`by` 写做决定的人。写回业务 SOP 和关闭存疑由开发者的会话完成；2026-12-16 改为常驻 Agent 在存疑都定下后经 `settle_doubts` 自动写回（decisions/2026-12-16-standing-agent-settles-doubts.md）。
- Flow Board 之外要准备：Slack 应用（令牌只写变量名，存放位置实现时按安全边界定）；Notion 需求库加“分支”字段，可由常驻 Agent 在迭代分支创建时按 Sprint 填。
- 常驻 Agent 在使用者本机时，这台机器关机或离线，澄清、建单和通知都停。

## 放弃过的做法

- MCP 只查和提出存疑，人在对话里做的决定只能经命令转达
  放弃原因：常驻 Agent 只经 MCP 接入规则源，需要用同一入口把已经明确的决定记在做决定的人名下
  来源：使用者决定（2026-12-11）
  关键词：record_decision、转达决定、规则源 MCP
- 口径确认人取 Notion 需求的创建人（Creator）
  放弃原因：使用者否决（2026-12-09）。确认人按把口径告知常驻 Agent 的人算
  来源：本决策的讨论（2026-12-09）
  关键词：口径确认人、Creator、创建人、Notion 字段
- 一个需求一个分支，分支名带 Jira 单号
  放弃原因：使用者否决（2026-12-09）。每个迭代做哪些需求事先已经定好，一个分支装一个迭代；并行分支最后也合进迭代分支
  来源：本决策的讨论（2026-12-09）
  关键词：一个需求一个分支、分支名带 Jira 单号、需求分支
- 让产品在原型批注和 PRD 里带规则编号，把上游材料和规则对上
  放弃原因：使用者说明（2026-12-09）。产品不愿意带规则编号
  来源：本决策的讨论（2026-12-09）
  关键词：规则编号、原型批注、PRD、R 编号、上游对应
- 决定只记回答人的原话
  放弃原因：使用者否决（2026-12-09）。回答是“都按你的建议”时，存疑里的决定只有这六个字，不在线程里的人看不出定了什么
  来源：常驻 Agent 第 1 期的控制台试跑（2026-12-09）
  关键词：原话、都按你的建议、决定内容、转述、理解
