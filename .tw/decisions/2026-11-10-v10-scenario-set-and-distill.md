---
title: "一份现行场景集只写端到端业务流程，独立通过后再沉淀成项目自己的测试；编写类能力保留，台账类能力删除"
scope: ["self:docs/sop/**", "self:src/sop_board/guards.py", "self:src/sop_board/authoring.py", "self:src/sop_board/skills/**", "self:src/sop_board/prompts/**", "self:AGENTS.md"]
source: ["使用者批准（2026-11-10，原已定决策 2、7、8、9、11、12）", "使用者决定（2026-12-01，原已定决策 33）"]
status: "accepted"
tags: ["已定决策 2", "已定决策 7", "已定决策 8", "已定决策 9", "已定决策 11", "已定决策 12", "现行场景集", "场景冗余", "沉淀", "待沉淀", "守护", "regression.yaml", "retest", "修复", "fix close", "spec 库", "inbox add", "问题台账", "Jira", "巡检"]
related: ["decisions/2026-11-10-v10-rewrite.md", "decisions/2026-11-12-distill-only-when-passing.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "decisions/2026-11-26-ego-identity-browser.md"]
---
# 一份现行场景集只写端到端业务流程，独立通过后再沉淀成项目自己的测试；编写类能力保留，台账类能力删除

背景：v9 每个需求新开一个场景 yaml、只增不并，本仓攒到 700 多条，近一半是反向拒绝分支；v9 不许写测试，确定性规则只能写成场景，产品一变就整条重跑。沉淀要另行授权、只能手动发起，复测从不运行关联测试（v10 重写的问题 1 与问题 4，见 decisions/2026-11-10-v10-rewrite.md）。

决定（使用者，2026-11-10，按 2026-12-01 的决定更新）：

- **现行场景集**：`docs/sop/` 按能力分文件，只写端到端业务流程，正反向都有，目标约 60 条。新需求直接改受影响的现行文件，被取代的场景直接删除，历史在 Git。
- **本仓先验收再写测试**：开发期间不写测试；现行场景集经独立真实入口验收通过后，按 regression-distill 沉淀为根目录 `tests/` 下的 pytest，索引写在 `docs/sop/regression.yaml`。演示项目 `examples/demo-shop/` 入仓，验收前一条命令生成。
- **沉淀时机**：状态为通过、已有经真实入口的 Agent 独立通过、索引里没有当前指纹条目的场景显示“待沉淀”，由人在会话里或点看板“沉淀”按钮触发。沉淀出的是项目自己的测试，由项目 CI 运行；看板只在 `regression.yaml` 里记索引（decisions/2026-11-12-distill-only-when-passing.md）。
- **保留**：用例上传与合并（会话直接编辑仓库里的场景文件；2026-12-28 起与从 SOP 写场景是同一条路，见 decisions/2026-12-28-one-path-for-writing-scenarios.md；疑问在对话里问或用 `ask` 挂到看板）、SOP 编写与草稿、交互地图（入口 `atlas.path` 指定的目录；2026-12-07 删除，见 decisions/2026-12-07-board-shows-conclusions-and-human-work.md）、数据配方与身份。会话可用 `inbox add` 上传用例或 SOP。
- **删除**：问题台账与决定记录（问题即失败场景加缺陷链接，决定写进仓库知识或场景来源）、旧方案与设计文档、执行计划与连续运行、只读巡检 patrol、Jira 联动。

## 备选
- 开发期间随代码写 pytest：使用者选择先验收再沉淀，验收目标在动手前定下，不按实现结果反推。

## 后果
- 实现与返工会话只读现行场景集；与设计不一致时写进仓库外报告，由审核方修改。

## 放弃过的做法
- 每个需求新开一个场景文件、只增不并；本仓不写测试，回归关联不改变结论
  放弃原因：没有“产品现在应该怎样”的场景集，确定性规则全写成场景，难以维护
  来源：v9-final 的 docs/sop/sop-board*.yaml；v9 修订 2（2026-10-20）
  关键词：sop-board-N.yaml、按需求拆文件、只认场景、regression_links
- 问题台账、决定记录、执行计划与连续运行、只读巡检、Jira 联动
  放弃原因：问题即失败场景加缺陷链接，决定写进仓库知识（使用者 2026-11-10）
  重新考虑的条件：使用者提出明确需求
  来源：使用者确认（2026-11-10）
  关键词：issue、decision add、plans、连续运行、patrol、Jira
- `retest` 由守护进程运行守护，未通过转待复测；守护有效核对与漏检
  放弃原因：与项目自己的 CI 重复（使用者 2026-12-01）
  重新考虑的条件：项目没有 CI、又需要看板替它运行测试
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：retest、守护运行、guard_runs、守护有效、漏检、待复测
- 修复流程：`fix prepare/submit`、`run prepare --fix` 独立复验、`fix close`（须复验通过且修复文件已提交并与复验时一致）
  放弃原因：修好后再执行一次场景就是结论，缺陷归项目自己的缺陷系统（使用者 2026-12-01）
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：fix close、run prepare --fix、修复记录、修复复验
- spec 库并入守护的浏览器层，`specs check` 做保真检查
  放弃原因：Playwright 不再有任何角色，cw2 从没产出可重放的 spec（使用者 2026-11-26）
  来源：decisions/2026-11-26-ego-identity-browser.md
  关键词：spec 库、spec_library、specs check、浏览器层守护
