---
title: "Flow Board 项目总览"
source: ["self:README.md", "self:docs/standard.md", "self:docs/reference.md"]
---
# Flow Board 项目总览

Flow Board（命令 `sop-board`）让 AI 像真实用户一样按业务场景验收产品，业务规则跟着对话更新。工具运行在使用者本机，被测产品在哪个环境由使用者指定：环境在 config.yaml 的 environments 声明，只有“本机”由看板按检出拉起，其他环境看板只用入口地址（rules/environments-declared-and-chosen.md）。场景 yaml 放在产品仓库，随分支走，是唯一真相；AI 会话经 CLI 走真实入口执行，结果按场景指纹登记，状态取场景当前内容上最新的结论（不分分支与环境，旁边标出分支、环境与时间，可按分支、按环境筛选），哪些场景要验收由场景内容决定、代码改动不改变状态；测试同学在看板上按场景复测和标注；通过的场景可以沉淀成产品仓库里的测试，守护索引（regression.yaml）记下对应关系，测试由项目自己的 CI 运行。缺陷修复归项目自己的流程，修好后再执行一次场景。其他岗位的 agent 经看板的 MCP 入口查线上分支上的规则，口径存疑只由人决定（decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md）。

产品决定与取舍在 decisions/，v10 的整体取舍见 decisions/2026-11-10-v10-rewrite.md（旧实现见 tag v9-final）。命令与文件契约见 docs/reference.md。

从哪里读起：验收标准 docs/standard.md，场景写法 docs/sop-guide.md，本仓验收方法 docs/verification.md。验收用的演示项目在 examples/demo-shop/（make_demo.py 一条命令生成 app、lib 两仓并登记；`--with-stock` 另生成库存服务仓库 stock，声明 shop、stock 两个服务）。代码在 src/sop_board/：cli.py 是全部命令，server.py 是守护进程，runs.py（运行）、status.py（状态推导）、guards.py（守护索引与沉淀）、browsers.py 是主要流程；身份浏览器是 ego 浏览器里的任务空间，browsers.py 经 `ego-browser nodejs` 运行 assets/ego-driver.js 驱动它，执行者只经 `sop-board browser do`（operate.py）操作（decisions/2026-11-26-ego-identity-browser.md）。随包技能在 src/sop_board/skills/：sop-board、regression-distill。
