---
title: "常驻 Agent 做成自建的应用：嵌 Codex SDK，用 OpenAI 的 API key，自己接 Slack"
scope: ["self:src/sop_board/skills/**", "self:src/sop_board/skill_install.py", "self:src/sop_board/mcp.py"]
source: ["使用者决定（2026-12-09：直接开发一个 Agent 应用，用 OpenAI 的 API key 实现常驻 Agent；就嵌 Codex SDK。改写同日先定的“Claude Code 由 paseo 托管”）", "https://developers.openai.com/codex/sdk", "https://learn.chatgpt.com/docs/non-interactive-mode", "https://learn.chatgpt.com/docs/third-party/slack", "https://code.claude.com/docs/en/channels.md", "https://code.claude.com/docs/en/legal-and-compliance.md", "https://claude.com/docs/claude-tag/concepts/how-it-works.md", "https://hermesagent.com/docs/user-guide/messaging/slack", "https://hermesagent.com/docs/user-guide/features/context-files", "https://hermesagent.com/docs/user-guide/features/memory", "https://github.com/NousResearch/hermes-agent/releases", "https://docs.openclaw.ai/channels/slack/threads-and-sessions", "https://feedly.com/cve/vendors/openclaw"]
status: "accepted"
tags: ["常驻 Agent", "选型", "Agent 应用", "Codex SDK", "Codex", "OpenAI", "API key", "Slack", "Socket Mode", "Claude Code", "paseo", "Hermes", "hermes-agent", "OpenClaw", "channels", "Claude Tag", "Agents SDK", "订阅额度", "按量计费"]
related: ["decisions/2026-12-09-standing-agent-confirmer-and-iteration-branch.md", "decisions/2026-12-09-clarify-before-development-and-assign-with-rules.md"]
---
# 常驻 Agent 做成自建的应用：嵌 Codex SDK，用 OpenAI 的 API key，自己接 Slack

## 背景

常驻 Agent 的角色见 decisions/2026-12-09-standing-agent-confirmer-and-iteration-branch.md：常开在使用者本机，读得到本机的检出和内网的记录库，用自己的机器人身份在 Slack 里按需求线程对话。它难的部分是读代码、原型和业务 SOP 找缺口，依赖随包技能 sop-board、`tw` 与 AGENTS.md，这些是按 Claude Code 和 Codex 写的。

2026-12-09 本机核对：Codex 可以用 API key 登录（`codex login --with-api-key`），官方有 TypeScript SDK（`@openai/codex-sdk`），grilling 技能已在 Codex 读的技能目录里。

## 决定

使用者 2026-12-09 决定，**没有搭建**。SDK 的开线程与按 id 续接依据文档，没有试跑。

1. **自建一个应用**，常开在使用者本机，一个进程。自己写的只有确定性的部分：以 Socket Mode 收发 Slack、记 Slack 线程与 Codex 线程的对应、产品告知新需求时开线程、定时查 Jira 的新缺陷单、权限允许清单。
2. **大脑嵌 Codex SDK**，不拿模型 API 自己写 agent 循环。读文件、搜索、执行命令、长上下文压缩、沙箱，以及加载 AGENTS.md 与技能（sop-board、grilling），都用 Codex 现成的。
3. **用 OpenAI 的 API key**，按量计费。密钥只写变量名，存放位置搭建时按安全边界定。
4. **一个需求一个线程**：一个 Slack 线程对应一个 Codex 线程，按线程 id 续接。状态在口径存疑、Notion 与 Jira 里，线程丢了可以重开。
5. **权限事先配好**。Codex 的沙箱默认只读，要放开它跑 `sop-board`、`tw`、`git pull` 与写记录；审批不转到 Slack，否则能回复的人都能批准。

## 备选

- **拿模型 API（Responses 或 Agents SDK）从零写 agent 循环**：要重做读文件、搜索、执行命令、长上下文压缩与沙箱，还要自己加载 AGENTS.md 与技能；找缺口的质量很大程度取决于这一层。
- **嵌 Claude Agent SDK，配 Anthropic 的 API key**：结构相同。使用者选了 Codex 与 OpenAI 的 API key。
- **Hermes（NousResearch/hermes-agent）**：自带 Slack 网关和定时任务，但它是另一套 agent 循环。每个会话只加载一种项目上下文文件，文档没有写明能用现有的技能。它会自己写记忆和技能，在记录之外多一个放口径的地方；可以关，关掉后只剩网关和定时。1.0.0 于 2026-12-08 发布，此前几乎每天一个预发布版。
- **OpenClaw**：Slack 一个线程一个会话，能驱动 Claude Code 与 Codex。安全记录差：一个 CVE 汇总源列了数百条，含 CVSS 9.8 的；技能市场查出过 341 个恶意技能。这台机器上有检出、记录库密码和各处的令牌。
- **官方自带的 Slack 接法**：Codex 的 Slack 集成与 Claude Tag 都跑在云端，够不到本机。Claude Code 的 channels 是研究预览，没有官方的 Slack 频道，消息也不能指定会话。

## 后果

- 按 token 付费：读大份 SOP 与三个仓库的量不小，现在没有数，试行时量。
- 应用要自己写和维护，包括线程的开启与续接、线程对应关系的存放。
- 不依赖某个人的订阅登录和一直开着的会话；换独立的电脑时搬应用与密钥。
- 常驻 Agent 在没有人守着终端的线程里用随包技能与 MCP 入口；技能里“问操作者”的步骤，在它身上是到 Slack 里问。
- 重新考虑的条件：试行里 Codex 找缺口的质量不够，或按量的费用超出预期。

## 放弃过的做法

- 用 Claude Code 当大脑，由 paseo 托管（定时用 `paseo schedule`），另写一个 Slack 桥，把线程里的回复用 `paseo send` 转进会话
  放弃原因：使用者改写（2026-12-09），改为自建应用嵌 Codex SDK。讨论里比出的差别：个人订阅替团队常驻算不算普通使用，条款没有写明，按量的 API key 没有这个问题；自建应用少一层，一个 Slack 线程直接对应一个线程；不依赖一直开着的会话
  重新考虑的条件：同“后果”里的重新考虑的条件
  来源：本决策的讨论（2026-12-09）
  关键词：Claude Code、paseo、paseo send、paseo schedule、claude -p、订阅额度、Slack 桥
