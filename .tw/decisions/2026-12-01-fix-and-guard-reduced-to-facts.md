---
title: "修复交给项目自己的流程，守护只记场景到测试的索引"
scope: ["self:src/sop_board/fixes.py", "self:src/sop_board/guards.py", "self:src/sop_board/runs.py", "self:src/sop_board/status.py", "self:src/sop_board/store.py", "self:src/sop_board/cli.py", "self:src/sop_board/prompts/**", "self:src/sop_board/skills/**"]
source: ["使用者决定（2026-12-01）"]
status: "accepted"
tags: ["已定决策 33", "修复", "fix", "fix close", "fix-in-progress", "复验", "独立性", "待复测", "retest", "守护", "守护索引", "regression.yaml", "guard_runs", "漏检", "待沉淀", "已沉淀", "沉淀", "distill", "CI"]
related: ["decisions/2026-12-01-primary-value-environments-and-facts.md", "decisions/2026-11-10-v10-rewrite.md", "decisions/2026-11-12-distill-only-when-passing.md", "decisions/2026-11-12-acceptance-timing-by-situation.md", "decisions/2026-11-14-unattended-hardening.md", "rules/guard-validity.md"]
---
# 修复交给项目自己的流程，守护只记场景到测试的索引

背景见 decisions/2026-12-01-primary-value-environments-and-facts.md：修复关闭时核对修复文件，看板自己运行守护测试并判漏检，与项目自己的缺陷系统和 CI 重复。使用者认为修复与场景是否通过无关，但要能看到哪些场景已经沉淀成测试（2026-12-01）。

决定：

- **修复**：修好了，再执行一次场景，执行结果就是结论。缺陷从提出到关闭归项目自己的缺陷系统，失败结果与人工标注上照旧可以挂缺陷链接。删除 `fix prepare|submit|close|abandon`、`run prepare --fix`、修复记录（业务记录库 `fixes`、本机 `local_fixes`）、`fix-*` 错误码、`fix-in-progress` 与 `--allow-open-fix`、修复提示词与技能参考，以及准备时“修复复验有问题场景会被排除就拒绝”。代码改到一半时不发起新一轮，由协调会话按技能掌握。
- **复验的独立性**：修好后的复验照旧要独立，由 `run launch` 起的新会话或另一位操作者执行，实现者用 `--implementer` 或 `--implemented-by` 声明，没声明就照实记未声明。是否独立是结果上的事实，看板不另设关闭条件。
- **守护索引**：看板记守护，回答“这个场景沉淀成了哪些测试”。索引照旧是产品仓库的 `<scenarios.path>/regression.yaml`，随分支走；每条只有场景键、沉淀时的场景指纹与测试位置（仓库别名、路径、测试名）。工作台显示“已沉淀”与测试位置，指纹与场景当前内容不同时标“测试对应旧内容”。“待沉淀”指状态为通过、同一指纹上已有经真实入口的 Agent 独立通过、索引里没有当前指纹的条目。
- **测试由项目自己的 CI 运行**：删除 `retest`、守护运行（`guard_runs`）、漏检、守护有效性核对（测试文件摘要、逐条覆盖、检出能力证据、验收结果编号与产品摘要）、业务记录库里的沉淀登记与“本机未同步”、`regression.yaml` 的 `commands`，以及工作台的守护覆盖标记与“运行守护”按钮。“待复测”只有修复关闭与守护未通过两个来源，整个删除；`--scope pending` 选未执行、失败、受阻与跳过。
- **沉淀**：`distill prepare|submit` 保留。submit 只核对场景状态为通过且有独立的真实入口通过、测试文件是已登记仓库里的普通文件，再把条目写进索引，留作未提交改动供开发者审核。regression-distill 技能里选层、逐条覆盖预期与禁止副作用、证明测试能抓住问题的做法保留为写测试的方法，由开发者审核。已有的 `regression.yaml` 按新格式改写一次。
- **分步实现**：先验通过的场景到交付时仍要可信，二选一：已沉淀，且交付前由使用者确认项目自己的测试通过；或统一验收时列入范围重新执行。

## 备选
- 看板完全不记守护、regression-distill 改成不依赖接入的独立技能：使用者否决。不记索引就不知道哪些场景已沉淀；独立技能会在没接入的项目里触发。
- 修复关闭要求部署到环境里的版本含修复：开发视角，使用者否决。

## 后果
- 升级前提交或放弃进行中的修复。
- 本仓“验收通过后沉淀成 `tests/` 下的 pytest，索引写在 `docs/sop/regression.yaml`”不变。
