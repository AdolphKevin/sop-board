---
title: "Flow Board 项目总览"
source: ["self:README.md", "self:docs/standard.md", "self:docs/reference.md"]
---
# Flow Board 项目总览

Flow Board（命令 `sop-board`）让 AI 像真实用户一样按业务场景验收产品，业务规则跟着对话更新。工具运行在使用者本机，被测产品在哪个环境由使用者指定（decisions/2026-12-01-primary-value-environments-and-facts.md，分段落地中）。场景 yaml 放在产品仓库，随分支走，是唯一真相；AI 会话经 CLI 走真实入口执行，结果按场景指纹登记，哪些场景要验收由场景内容决定、代码改动不改变状态；测试同学在看板上按场景复测和标注；通过的场景可以沉淀成产品仓库里的测试，守护索引记下对应关系。

产品决定与取舍在 decisions/，v10 的整体取舍见 decisions/2026-11-10-v10-rewrite.md（旧实现见 tag v9-final）。命令与文件契约见 docs/reference.md。

从哪里读起：验收标准 docs/standard.md，场景写法 docs/sop-guide.md，本仓验收方法 docs/verification.md。验收用的演示项目在 examples/demo-shop/（make_demo.py 一条命令生成 app、lib 两仓并登记；`--with-stock` 另生成库存服务仓库 stock，声明 shop、stock 两个服务）。代码在 src/sop_board/：cli.py 是全部命令，server.py 是守护进程，runs.py、guards.py、fixes.py、browsers.py 是主要流程；身份浏览器是 ego 浏览器里的任务空间，browsers.py 经 `ego-browser nodejs` 运行 assets/ego-driver.js 驱动它，执行者只经 `sop-board browser do`（operate.py）操作（decisions/2026-11-26-ego-identity-browser.md）。随包技能在 src/sop_board/skills/：sop-board、regression-distill。
