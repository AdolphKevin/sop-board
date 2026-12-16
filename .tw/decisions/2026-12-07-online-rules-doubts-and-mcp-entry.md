---
title: "线上口径取自线上分支、搜索兼列未上线的口径，口径存疑只由人决定，团队的 agent 经看板的 MCP 查"
scope: ["self:src/sop_board/online.py", "self:src/sop_board/inflight.py", "self:src/sop_board/doubts.py", "self:src/sop_board/mcp.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/cli.py", "self:src/sop_board/authoring.py", "self:src/sop_board/config.py", "self:src/sop_board/store.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/skills/sop-board/references/rules.md", "self:src/sop_board/prompts/author-sop.md", "self:docs/reference.md", "self:docs/standard.md"]
source: ["self:docs/reference.md", "使用者决定（2026-12-07：测试不按场景描述测、产品与项目经理要对照线上口径；线上是当前代码实现的规则，不以上线登记为准；口径存疑要人澄清和决策；可以做成 MCP；cw2 的线上分支是 main，使用者的电脑作常驻的内网机器；“别的分支正在改”指线上分支以外的分支，线上分支不算在改；内网署名不是身份核验，不需要拦，也不加登录）", "使用者决定（2026-12-09，改写第 1 项，见 decisions/2026-12-09-search-lists-unreleased-rules.md）", "使用者决定（2026-12-11）：常驻 Agent 经 MCP 转达人的决定"]
status: "accepted"
tags: ["已定决策 37", "决策 37", "线上口径", "线上分支", "online_branch", "口径存疑", "doubt", "MCP", "/mcp", "测试", "产品经理", "项目经理", "业务规则", "旧口径", "疑似缺陷", "新需求", "口径冲突", "变更经过", "别的分支正在改", "比较的底", "登录", "身份核验", "rule search", "rule show", "sop submit --settles", "团队", "未上线", "已上线"]
related: ["decisions/2026-12-16-standing-agent-settles-doubts.md", "decisions/2026-12-09-search-lists-unreleased-rules.md", "rules/online-rules-from-online-branch.md", "rules/rule-doubts-decided-by-people.md", "decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "rules/inflight-changes-across-checkouts.md", "rules/rule-references-and-merge-placement.md", "decisions/2026-11-18-dispositions-and-records-upgrade.md"]
---
# 线上口径取自线上分支、搜索兼列未上线的口径，口径存疑只由人决定，团队的 agent 经看板的 MCP 查

## 背景

Flow Board 搭在开发者本机，整理出的业务规则（业务 SOP 的 `R<n>`）与场景随产品仓库的分支走。测试、产品经理、项目经理没有产品仓库的检出，他们的 agent 拿不到这些内容：内网接口读得到但不好用（cw2 的 `/api/sop` 一次约 600 KB、报告约 6.5 MB，没有规则目录与搜索）。

使用者说明了这些岗位的实际用法（2026-12-07）：

- 测试不会完全照场景描述测。测试认为的缺陷，可能是测试的口径还停在旧口径，也可能是需求变了、口径要调整。
- 产品与项目经理整理新需求时要对照线上已有的口径，免得新需求与它冲突、产品和研发反复确认同一条口径。

这组改动服务于首要价值的第二件事：业务规则跟着对话更新，并且让团队里每个人拿到的是同一份、现行的规则。

## 决定

使用者 2026-12-07 决定：

1. **线上口径是当前代码实现的业务规则，取自线上分支**：读 `scenarios.online_branch` 声明的分支（cw2 是 `main`）上、与代码同一个提交里的业务 SOP 与场景，不切分支；合并进线上分支就是线上，与上线登记无关。变更经过取自它的提交历史。搜索时一并列出别的分支正在改的版本，逐条标出是否已上线（2026-12-09 改写）。见 decisions/2026-12-09-search-lists-unreleased-rules.md、rules/online-rules-from-online-branch.md。
2. **口径存疑由人澄清和决定**：口径没写到、有歧义或应当调整时提出口径存疑，谁都可以提（看板、MCP、命令）；决定只由人署名做出，开发者的会话把决定写回业务 SOP 后关闭。取一条口径时同时给出它还没写回的存疑，agent 不拿着有歧义的口径实现。见 rules/rule-doubts-decided-by-people.md。
3. 带 `--lan` 的看板在 `/mcp` 提供 Streamable HTTP 工具，沿用内网页面的访问级别与遮蔽。团队可查口径、场景和存疑，提出存疑，并用 `record_decision` 转达人在对话里明确说出的决定，署做决定的人的姓名（2026-12-11）。cw2 看板部署在使用者常开、内网地址固定的电脑上。
4. 同一份内容另有看板“线上口径”页与命令 `rule`、`doubt`，给人和有检出的开发者会话用。
5. **“别的分支正在改”指线上分支以外的分支**（使用者同日补充）：线上分支是上线分支，合进去的都是确认过的业务，它自己不算在改；本分支与线上有冲突时，是本分支在重新校对口径。各检出进行中的改动因此以线上分支为比较的底，不再以上线登记为底。见 rules/inflight-changes-across-checkouts.md。
6. **口径存疑的决定不拦，看板不加登录**（使用者同日补充）：内网的署名不是身份核验，靠各人如实署名；决定接口与其他内网写入接口同等对待。

## 备选

- 测试、产品、项目经理各自完整接入（CLI、产品仓库检出、共享库）：他们不执行场景，也不该为查一条规则搭一套环境。使用者指出测试并不照场景描述测。
- 把 SOP 导出到文档平台（Notion、飞书）给大家看：导出的是某一刻的副本，分不清线上与分支上正在改的口径，也没有变更经过；口径的疑问仍然散落在聊天里。
- 给各岗位的 agent 发技能直接读内网现有接口：接口按页面返回整份 SOP 与报告，一次读几百 KB 才能找一条规则，也没有“线上”与“变更经过”。
- 单独部署 MCP 并配置认证会多维护一个进程。现有看板已在内网提供口径与署名登记。

## 后果

- 业务记录库升到格式 13（新增 `doubts` 表）：共用一个共享库的机器要一起换新版，升级命令运行一次。
- 线上口径依赖 fetch 线上分支：取不到时用上一次的内容并在出处写明；至多延迟 5 分钟，可要求立刻重新读取。
- 进行中的改动（“别处在改”）要声明线上分支才登记：没有声明的产品这一栏写“不知道”与填写位置。落后于线上分支的分支不再被当成在改（按分叉处分辨）。迭代范围（“本迭代”）仍以上线登记划定，没有变。
- 看板所在的机器关机或换了内网地址，团队就查不到；地址写在各人的客户端配置里。
- MCP 转达后为“已决定，待写回”，写回 SOP 后关闭（常驻 Agent 用 `settle_doubts`）。用例与 SOP 经收件箱上传，场景经会话 CLI 执行。
- “只由人决定”靠如实署名：看板没有登录，内网里能访问看板的程序也能调决定接口；改决定时此前各版留着，事后看得到谁在什么时候决定过什么。
- 未经独立验收：场景已补（`rules.yaml` RUL-05–07、`records.yaml` REC-07，2026-12-08 确认），待独立验收。

## 放弃过的做法

- 线上口径以上线登记为准：取最近一次上线记录里的规则原文（`release_rules`）作为线上口径，变更经过按各次上线记录比较
  放弃原因：使用者否决（2026-12-07）。线上是当前代码实现的业务规则；上线登记是人事后登记的事实，会漏登、晚登，登记的是当时检出里的内容而不是线上分支的内容
  重新考虑的条件：产品的线上代码不对应任何一个分支（例如按标签发布且分支上长期有未发布的口径）
  来源：本决策的讨论（2026-12-07）
  关键词：上线登记、release_rules、已上线的规则、线上口径、以上线为准
- 各检出进行中的改动以上线记录为比较的底：内容不在任何上线记录里的算进行中的改动
  放弃原因：使用者否决（2026-12-07）。线上分支才是确认过的业务；以上线登记为底时，一次上线都没登记过的产品查不到谁在改，落后的分支上停在旧版本的内容也被当成在改
  重新考虑的条件：同“线上口径以上线登记为准”
  来源：decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md 第 4 项；本决策的讨论（2026-12-07）
  关键词：inflight、别处在改、shipped、已上线的那一版、rule_versions、latest_content、changing_note
- 口径存疑的决定接口只收看板页面发来的请求（没有 `Origin` 头的返回 403 `doubt-decide-in-page`）
  放弃原因：使用者否决（2026-12-07）。内网署名本来就不是身份核验，这道拦截挡不住有意的调用；不需要拦，也不需要加登录
  重新考虑的条件：看板要对不可信的网络开放，或决定需要追责到人
  来源：本决策实现后的独立评审与使用者答复（2026-12-07）
  关键词：doubt-decide-in-page、Origin、登录、身份核验、署名
