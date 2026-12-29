---
title: "Flow Board 项目总览"
source: ["self:README.md", "self:docs/standard.md", "self:docs/reference.md"]
---
# Flow Board 项目总览

Flow Board（命令 `sop-board`）让 AI 像真实用户一样按业务场景验收产品，业务规则跟着对话更新。工具运行在使用者本机，被测产品在哪个环境由使用者指定（rules/environments-declared-and-chosen.md）。

- **口径**：业务 SOP 与场景 yaml 放在产品仓库，随分支走，是唯一真相。资料没写明的登记成要定的事：会改变用户平常看到的结果的、难以撤回的由人定，其余由 AI 按建议定，规则逐字引用定下的那句话（decisions/2026-12-29-people-decide-three-kinds-of-things.md）。
- **核对与执行**：新场景由没参与编写的会话核对过就能执行。AI 会话经 CLI 走真实入口执行，结果按场景指纹登记，状态取场景当前内容上最新的结论，标出分支、环境与时间；代码改动不改变状态。
- **看板**：首页只有要人定的、AI 替人定的和结果；测试同学在工作台复测和标注。
- **沉淀**：通过的场景可以写成产品仓库里的测试，守护索引 regression.yaml 记下对应关系，由项目自己的 CI 运行。缺陷修复归项目自己的流程，修好后再执行一次场景。
- **其他岗位**：agent 经看板的 MCP 入口查线上规则，口径存疑只由人决定（decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md）。

从哪里读起：验收标准 docs/standard.md，场景写法 docs/sop-guide.md，命令与文件契约 docs/reference.md，本仓验收方法 docs/verification.md；产品决定与取舍在 decisions/，v10 的整体取舍见 decisions/2026-11-10-v10-rewrite.md。演示项目由 examples/demo-shop/make_demo.py 生成并登记。

代码在 src/sop_board/：cli.py 是全部命令，server.py 是守护进程；主要流程是 choices.py（要定的事）、review.py（场景能不能执行、说明的范围）、runs.py（运行）、status.py（状态推导）、overview.py（首页与 summary）、guards.py（守护索引与沉淀）、browsers.py（ego 浏览器里的身份，decisions/2026-11-26-ego-identity-browser.md）。随包技能在 src/sop_board/skills/。
