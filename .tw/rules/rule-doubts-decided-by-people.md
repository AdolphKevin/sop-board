---
title: "口径存疑谁都可以提，只由人署名决定，决定写回业务 SOP 后才关闭"
scope: ["self:src/sop_board/doubts.py", "self:src/sop_board/mcp.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/cli.py", "self:src/sop_board/authoring.py", "self:src/sop_board/skills/sop-board/references/rules.md", "self:src/sop_board/prompts/author-sop.md"]
source: ["self:docs/reference.md", "使用者决定（2026-12-07，见 decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md）", "使用者决定（2026-12-11）：MCP 可转达人的决定"]
verified: {"self": {"commit": "63bd8fd1898c2518e52b55b0bfb06a2a97221675", "date": "2026-12-16"}}
tags: ["口径存疑", "doubt", "doubts", "决定", "署名", "写回", "sop submit --settles", "doubt decide", "doubt close", "raise_doubt", "record_decision", "MCP", "doubt-state-invalid", "歧义", "口径澄清"]
related: ["decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md", "rules/online-rules-from-online-branch.md", "rules/operator-signing.md", "rules/sop-multiple-submissions.md"]
---
# 口径存疑谁都可以提，只由人署名决定，决定写回业务 SOP 后才关闭

口径存疑记在业务记录库的 `doubts` 表，状态由三个时间推出：待决定 → 已决定、待写回 → 已写回（`doubts.state_of`）。

- **谁都可以提**：看板页面与 MCP 的 `raise_doubt`（内网，须带姓名）、命令 `doubt raise`（操作者署名）。挂在规则上时，规则引用须是固定写法，并且在线上、本检出或进行中的改动里找得到（`doubts.known_rule`）；没有规则覆盖时不挂。提出时记下线上原文的摘要，之后线上改过的标 `rule_changed`。
- **只由人决定**。人可以在看板页面署名提交决定。会话可用命令 `doubt decide --as` 或 MCP 工具 `record_decision` 转达人在对话里明确说出的决定，两种方式都署做决定的人的姓名。MCP 不提供单独关闭存疑的工具；写回见下一条。署名是自己填的，看板不核验身份：决定接口不另加拦截，看板也不加登录（使用者 2026-12-07）。改决定时此前各版留在 `earlier` 列，页面、命令与 MCP 都给出。
- **决定写回业务 SOP 后才关闭**：`doubts.close` 拒绝还没有人决定的存疑，一批里有一条不合格整批不关闭。`sop submit --settles` 在动 SOP 文件之前先核对（`doubts.require_decided`），提交成功后关闭。常驻 Agent 经 MCP 的 `settle_doubts`（`authoring.write_back`）写回：给出改写或新增的规则整节，看板在本机检出里替换、按 `sop_check` 校验、追加以做决定的人为确认人的确认记录后关闭，不合格时文件不动（decisions/2026-12-16-standing-agent-settles-doubts.md）；看板的关闭按钮只在本机。维持现有口径并作了澄清的决定，澄清同样写进规则。不经写回就关闭只有一种情况：决定是原文已经写明、一个字都不用改，关闭说明写原文里回答这个疑问的那句话。已写回的不能再改决定，有新的疑问另提一条。
- **取口径时带上存疑**：`online.show`、`online.search`、`online.catalog` 与 `sop prepare` 的 `doubts.json` 都给出规则上还没写回的存疑；技能与提示词要求 agent 遇到待决定的存疑先取得人的决定，已决定的以决定为准。

## 依据

使用者决定（2026-12-07）：口径存疑需要让人对口径做澄清和决策，避免后续 agent 拿着业务口径实现、结果不及预期。决定停留在看板或对话里时，下一个读 SOP 的 agent 仍然看不到它，所以关闭的条件是写回 SOP，而不是有了决定。

使用者决定（2026-12-11）允许常驻 Agent 经 MCP 转达人的决定。使用者决定（2026-12-16）让常驻 Agent 在存疑都定下后经 MCP 自动写回业务 SOP 并关闭存疑，开发者照样可以用 `sop submit --settles` 写回。
