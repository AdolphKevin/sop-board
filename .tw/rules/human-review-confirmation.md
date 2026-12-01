---
title: "待人工复核与人工确认率只认经真实入口的 Agent 独立通过，人工结论按 of_result 配对"
scope: ["self:src/sop_board/status.py", "self:src/sop_board/reports.py", "self:src/sop_board/web.py", "self:src/sop_board/assets/board.js"]
source: ["使用者决定（2026-11-10，原已定决策 13）", "self:docs/reference.md"]
verified: {"self": {"commit": "92bca727ff1df44b5595334aa5675e5a783d5ee6", "date": "2026-12-01"}}
guards: ["self:docs/sop/records.yaml#REC-02-P01", "self:docs/sop/records.yaml#REC-02-P02"]
tags: ["待人工复核", "人工复核", "复测标注", "人工确认率", "复核覆盖", "误判", "误判明细", "Agent 正确率", "mark"]
related: ["decisions/2026-11-11-business-driven-acceptance-scope.md", "decisions/2026-11-12-shared-acceptance-records.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "rules/guard-index.md"]
---
# 待人工复核与人工确认率只认经真实入口的 Agent 独立通过，人工结论按 of_result 配对

“经真实入口的 Agent 独立通过”指 kind=agent、independence 为 `independent`、`reused_from` 为空的通过（`status.accepted`）。结果上不记产品快照，执行期间有没有人改代码都不影响它。实现者自检、独立性未声明、带 `reused_from` 的早先保留通过（未实际执行）都不算。

**待人工复核**是徽标，不是状态，可与待沉淀并存。条件：场景状态为通过，且当前指纹最新一条结果是经真实入口的 Agent 独立通过。之后出现任一人工标注（通过、不通过、阻塞、需求变更），徽标就消失。代码改动不改变状态，所以不会让徽标消失；之后的 Agent 结果使状态离开通过时，徽标随之消失。人工标注不通过时，场景直接显示为失败，Agent 结果保留在历史中。

**人工确认率**的样本是参与本看板推导的记录（`Book.participating`：各指纹上的全部结论，不分分支与环境，加本检出的非结论；按分支或环境筛选时只取符合条件的结论，没有记环境的人工标注只在不按环境筛选时参与）中每一条经真实入口的 Agent 独立通过，不只取各场景最新一条，也包括旧内容上的。人工标注登记时 `of_result` 记测试同学实际复核的那条 Agent 结果：工作台提交页面上显示的那条结果的编号与场景指纹（按分支或环境筛选后即符合筛选的最新一条），服务端核对它是该场景当前指纹上的 Agent 结果、指纹与当前内容相同，否则以 `mark-stale` 拒绝、请重新查看；`mark` 命令取当前指纹上最新一条（不筛选）。标注的环境缺省取这条结果的环境，可以改选或留空；样本的人工结论取 `of_result` 指向它的最近一条人工通过或不通过。分子是人工通过，分母是人工通过加不通过。只有阻塞或需求变更的样本记为未决，单列计数，不进分母。复核覆盖 = 有人工结论的样本数 / 全部样本数。人工结论为不通过的样本列入误判明细。另按样本是否带保留意见分别给出 `agent_confirm_rate_reserved` 与 `agent_confirm_rate_clean`。执行者只在本机报告中显示，内网报告不显示。

不要用“各指纹最新人工标注”或“人工复测通过率”代替人工确认率。那两个口径不要求前面有 Agent 独立通过，还把阻塞和需求变更算进分母。

## 依据
用户确认（2026-11-10）：v10 初版丢掉了“Agent 通过、等待人工复核”的队列和误判统计，与标准第 6 节“所需人工复核已完成”的交付条件不符，因此补回。用户决定（2026-11-11）代码改动不改变场景状态，人工复核与确认率不再要求同一快照（decisions/2026-11-11-business-driven-acceptance-scope.md）；使用者决定（2026-12-01）结论不分分支、结果不再记产品快照，样本随之按最新结论的规则选取（decisions/2026-12-01-primary-value-environments-and-facts.md）。误判要在每周复盘中逐条归因（Agent 判错、场景缺漏、断言缺漏、环境、人工标注有误），见 docs/standard.md 第 9 节。

## 放弃过的做法
- 样本只取按本分支优先选出的结论，别的分支的通过在本分支有结论时不进样本
  放弃原因：结论在产品内共享、不分分支，状态取最新结论，分支只作标注与筛选条件（使用者决定，2026-12-01，已定决策 33）
  重新考虑的条件：同一产品的不同分支需要各自独立的确认率，且筛选不够用
  来源：本条目 2026-11-12 版本、decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：本分支优先、已并入、别的分支、按分支选结论
- 守护运行未通过使状态离开通过、待人工复核随之消失
  放弃原因：看板不再运行守护测试，没有待复测（decisions/2026-12-01-fix-and-guard-reduced-to-facts.md）
  来源：本条目 2026-11-12 版本
  关键词：守护运行、待复测、retest
- 页面只提交场景键，服务端取全部分支里最新的 Agent 结果作 `of_result`
  放弃原因：按分支筛选后标注会挂到测试同学没看到的那条结果上，误判明细与确认率随之错位（Codex 审查决策 33 第一、二段，2026-12-01）
  重新考虑的条件：无
  来源：Codex 审查决策 33 第一、二段（2026-12-01）
  关键词：按分支复核、of_result 配对、mark-stale
