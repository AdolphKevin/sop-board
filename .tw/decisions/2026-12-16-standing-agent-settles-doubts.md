---
title: "常驻 Agent 在存疑都定下后经 MCP 把决定写回业务 SOP 并关闭存疑"
scope: ["self:src/sop_board/mcp.py", "self:src/sop_board/authoring.py", "self:src/sop_board/sop_rules.py", "self:src/sop_board/doubts.py", "self:docs/reference.md"]
source: ["使用者决定（2026-12-16）：写回要自动化，优化 Flow Board"]
status: "accepted"
tags: ["写回", "settle_doubts", "常驻 Agent", "MCP", "关闭存疑", "确认记录", "write_back", "交给开发"]
symbols: ["authoring.write_back", "mcp.settle_doubts", "mcp.mismatches", "sop_rules.layout"]
related: ["rules/rule-doubts-decided-by-people.md", "decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md", "decisions/2026-12-09-standing-agent-confirmer-and-iteration-branch.md", "decisions/2026-12-23-sop-source-tracking.md"]
---
# 常驻 Agent 在存疑都定下后经 MCP 把决定写回业务 SOP 并关闭存疑

起因（2026-12-16，ChatWILL 关键指标需求）：常驻 Agent 在 Slack 里把 11 条存疑都转达了人的决定，但 `ChatWILL关键指标口径-20261204.md` 的 R1–R13 仍是决定前的写法，11 条存疑都停在“已决定，待写回”。开发要同时对照规则原文和存疑才知道现行口径。使用者决定（2026-12-16）：写回要自动化，开发只看原型需求视图和 Flow Board 就能做方案。

- **工具**（`settle_doubts` → `authoring.write_back`）：参数是 SOP 文件名、存疑编号、改写或新增的规则整节 `[{rule, text}]`、写回人，可选分支。改写由调用方（常驻 Agent 的 Codex）完成，看板只做确定的事：找文件、替换整节、校验、记确认、关存疑。
- **找文件**：本机看板登记的检出里，场景目录有这份 SOP 的那个；几个都有时要给分支，只在别的机器上时拒绝。cw2 的 `ChatWILL关键指标口径-20261204.md` 在本机 worktree `f-blur-1204-metrics` 里（未提交）。
- **改写**（`sop_rules.layout` 定位「业务规则」一节和每条规则的行范围）：已有规则整节替换，标题级别不变，原来的来源摘录（`>` 开头的行）必须原样保留（试写时 Codex 把一句摘录的“与”改成了“、”）；新增的编号接着往后排，放在这一节末尾；text 只能含这一条规则。改完用 `sop_check` 校验，不合格时文件不动、存疑不关。
- **确认记录**：第一行加上确认人，即做这些决定的人（取自存疑的 `decided_by`），写明存疑编号和“<写回人> 经 MCP 写回”；原来的确认行与资料保留在后面。声明了资料位置的，一并记下资料还没写上的规则（decisions/2026-12-23-sop-source-tracking.md）。
- **关闭与登记**：写入后关闭存疑（`doubts.close`，说明写随哪几条规则写回），再扫描这个检出，把改动登记为进行中的改动，`get_rule` 马上看得到写回后的一版。不提交 git，随分支由开发者提交。
- **参数核对**：`mcp.mismatches` 支持数组（条数、每一项）和对象（字段、必填），工具声明的 `maxLength` 也核对。

## 备选

- 看板自己跑会话改写规则：看板要另配模型和提示词；常驻 Agent 已经在读决定和规则，由它给出改写后的整节，看板只校验。
- 给出逐句替换（旧文 → 新文）：规则正文常有表格和列表，逐句匹配容易对不上；整节替换配合标题、级别和 `sop_check` 校验更稳。
- 写回后直接提交并推送分支：分支上还有开发者没提交的改动（这份 SOP 本身就未提交），提交时机留给开发者。

## 后果

- 存疑关闭后不能再改决定；常驻 Agent 之后在 Slack 里记到的改口要另提一条存疑。
- 写回只在看板所在的机器上能做；SOP 在别人机器的检出里时，仍由那台机器上的开发者用 `sop submit --settles` 写回。
- 改写的质量取决于调用方：看板只保证结构合格、确认人是做决定的人，不核对改写是否忠于决定；开发者提交分支前看一遍差异。

## 放弃过的做法

- MCP 只转达决定，不提供写回或关闭工具，由开发者的会话写回业务 SOP 后关闭
  放弃原因：使用者决定（2026-12-16）写回要自动化；不自动写回时，规则原文停在决定前的写法，开发要同时对照存疑才知道现行口径
  重新考虑的条件：常驻 Agent 写回的规则经常需要开发者返工，或团队要求每次写回都经人审阅后才落到 SOP
  来源：提交 b0bf65d 的 `src/sop_board/mcp.py`（“决定由开发者的会话写回业务 SOP 后关闭，MCP 不提供写回或关闭工具”）
  关键词：MCP 不提供写回、开发者的会话写回、record_decision 后待写回
