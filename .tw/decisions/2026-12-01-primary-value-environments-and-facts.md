---
title: "回到首要价值：在使用者指定的环境里像真实用户一样验收，看板只记事实"
scope: ["self:src/sop_board/status.py", "self:src/sop_board/runs.py", "self:src/sop_board/store.py", "self:src/sop_board/reports.py", "self:src/sop_board/gitops.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/skills/**", "self:README.md", "self:AGENTS.md"]
source: ["使用者决定（2026-12-01）"]
status: "accepted"
tags: ["已定决策 33", "决策 33", "首要价值", "真实用户", "环境", "分支", "只记事实", "接入", "技能触发", "project-not-found", "产品快照", "product_changed", "已并入", "本分支优先", "最新结论", "筛选"]
related: ["decisions/2026-12-01-acceptance-environments.md", "decisions/2026-12-01-fix-and-guard-reduced-to-facts.md", "decisions/2026-12-01-evidence-is-what-users-see.md", "decisions/2026-11-10-v10-rewrite.md", "decisions/2026-11-12-shared-acceptance-records.md", "decisions/2026-11-13-one-environment-per-machine.md"]
---
# 回到首要价值：在使用者指定的环境里像真实用户一样验收，看板只记事实

Flow Board 的首要价值是两件事：让 AI 像真实用户一样按业务场景验收产品；业务规则跟着对话更新。后一件靠场景随产品仓库的分支走，是对的；前一件被做窄了。被测对象默认是“本机检出加 adapter 拉起的环境”，测试环境与生产环境验不了；用只输出远端地址的 adapter 绕过去，结果记下的本机分支与代码快照又会被当成被测版本。修复、守护与证据各自长成一套开发流程，与项目自己的缺陷系统、CI 和追踪链路重复。

使用者的判断（2026-12-01）：用户只关心某个场景是否通过，在哪个分支、哪个环境通过；看板如实记下这些，要不要换一个环境重新验证由使用者决定。

决定：

- **首要价值写在最前**：README、`.tw/overview.md` 与 AGENTS.md 开头先写首要价值，并分开写两件事：工具运行在使用者本机；被测产品在哪个环境由使用者指定。原来的“运行在开发者本机的 SOP 场景验收工具”把两件事写成一件，容易被读成只在本机验。
- **只在接入的产品里出现**：仓库登记是产品的边界，Flow Board 只在登记的仓库里起作用，守护索引也靠它指到仓库里的测试。随包技能的描述常驻在本机每个项目的会话里：两个技能的描述都把“只用于已接入 Flow Board 的产品仓库”放在最前，和普通开发用语重合的触发词（修复失败场景、安排分步实现的验收时机、写成回归测试）去掉或限定为 Flow Board 的场景；sop-board 第 1 步遇到 `project-not-found` 就此停下，使用者明确要接入时才按 `sop-board guide` 登记。
- **结论只记事实**：每条结果记下场景出自哪个分支（场景文件所在仓库的当前分支）、在哪个环境执行、执行时间、执行者与实现者、是否独立；不再记产品快照与 `product_changed`。状态取场景当前内容上最新的结论（Agent 的通过与失败、人工标注），不分分支与环境，旁边标出分支、环境与时间；工作台、`status` 与报告可以按分支、按环境筛选，筛选后只用符合条件的结论推导。受阻与跳过只影响产出它的机器与检出、处置按分支登记，这两条不变。场景改过之后，旧内容上的历史全部列出，每条标出当时运行的分支与环境。升级前的结果显示“未记录环境”。
- **其余三部分**：环境与账号见 decisions/2026-12-01-acceptance-environments.md；修复与守护见 decisions/2026-12-01-fix-and-guard-reduced-to-facts.md；证据见 decisions/2026-12-01-evidence-is-what-users-see.md。

## 备选
- 按环境分开看状态：同一版本在各环境重跑全量大多是重复，业务规则不因环境而变；要不要换环境重验，由使用者看着分支、环境与时间决定。
- 记录各环境的部署版本、按部署提交取场景：这是开发视角，使用者否决。
- 代码仓库不再是接入前提：使用者否决。脱离仓库登记，没接入的项目里开发时也会触发 Flow Board。

## 后果
- 分段落地，没有兼容层：每一段直接删掉被取代的命令、表与字段，不读旧格式。各段的命令与文件契约开工时写进 `docs/reference.md`；reference 与 rules 只写已经落地的行为。分段（使用者 2026-12-01 确认）：第一段让随包技能只在接入的产品里触发，做完就验；第二段去掉修复流程与代码快照、状态取最新结论、守护只记索引；第三段环境与账号；第四段证据。第二到第四段连续开发，业务记录库只升一次格式，做完统一验收。
- 业务记录库升一次格式：结果增加环境，删除修复、守护运行、漏检与沉淀登记；升级前提交或放弃进行中的修复与 prepared 的运行。
- 被取代的旧做法记在各自条目的“放弃过的做法”里。标准、场景写法指南、验证手册、随包技能与提示词同步修改；现行场景集由审核方按仓库外报告修改。
- 不做：核对环境里部署的版本；按环境分开状态或待执行队列；在环境之间自动安排重验；读取项目 CI 的测试结果；按环境名设定的写入规则。
