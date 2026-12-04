---
title: "守护索引只记场景沉淀成了哪些测试：看板不运行测试、不删改已有条目，代码改动不改变场景状态"
scope: ["self:src/sop_board/guards.py", "self:src/sop_board/status.py", "self:src/sop_board/scene_query.py", "self:src/sop_board/reports.py", "self:src/sop_board/web.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/skills/regression-distill/**"]
source: ["使用者决定（2026-12-01，已定决策 33）", "self:docs/reference.md"]
verified: {"self": {"commit": "090bc8a6fcdcdf3f6d312d6e1bca198722c771cc", "date": "2026-12-04"}}
guards: ["self:docs/sop/guard-index.yaml#GDX-01-P01", "self:docs/sop/guard-index.yaml#GDX-01-N01", "self:docs/sop/guard-index.yaml#GDX-01-N02", "self:docs/sop/guard-index.yaml#GDX-01-P02", "self:docs/sop/guard-index.yaml#GDX-01-P03"]
tags: ["守护", "守护索引", "regression.yaml", "沉淀", "待沉淀", "已沉淀", "测试对应旧内容", "stale", "distill", "distill submit", "distill abandon", "回归", "CI", "guard_index"]
related: ["decisions/2026-12-01-fix-and-guard-reduced-to-facts.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "decisions/2026-11-12-distill-only-when-passing.md", "decisions/2026-11-11-business-driven-acceptance-scope.md", "decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "rules/scenario-identity-by-id.md"]
---
# 守护索引只记场景沉淀成了哪些测试：看板不运行测试、不删改已有条目，代码改动不改变场景状态

守护索引是产品仓库的 `<scenarios.path>/regression.yaml`，随检出与分支走，只回答“这个场景沉淀成了哪些测试”。只接受 `version: 3`：`guards` 是场景编号 → `{fingerprint, tests: [{repo, path, name}]}`，`fingerprint` 是沉淀时的场景指纹。出现格式外字段或值不合格时整份索引不合格；`regression.yaml` 是符号链接（含失效的，先判 `is_symlink()`）、目录等非普通文件也不合格，路径确实不存在才按空索引：`status --json` 的 `guard_index` 与工作台概况写明文件与问题，各场景按没有条目显示，`distill submit` 拒绝写入；不读其他格式。校验先看键的类型再排序。旧版不转换：问题文字写明怎样改写（`version: 2` 去掉键里的“<文件>#”、`version` 改为 3），由使用者改写。

测试由项目自己的 CI 运行、开发者审核。看板不运行测试、不记测试结果；代码改动不改变场景状态，没有“待复测”。

两个徽标在工作台、`status`、`scenario show` 与报告里用同一条件（`status.board`、`guards.entries_for`）：

- **待沉淀**只与通过并存：状态为通过，当前指纹参与推导的记录中有经真实入口的 Agent 独立通过（kind=agent、`independent`、`reused_from` 为空），且索引里没有当前指纹的条目。条目只对应旧内容时仍是待沉淀。
- **已沉淀**：索引里有该场景的条目，显示测试位置；条目的指纹与场景当前指纹不同时另标“测试对应旧内容”（`stale: true`）。索引引用的场景不在当前检出里时，条目留在文件里、不显示。

沉淀：`distill prepare` 缺省取全部待沉淀；指名的场景不是通过返回 `distill-not-passing`，不是待沉淀返回 `not-distillable`，都写明原因。`distill prepare` 把准备范围连同每个场景准备时的指纹记在本机沉淀记录里。`distill submit` 先找到当前检出进行中的沉淀（`--work` 须正是它，别的检出的、已结束的都返回 `work-state-invalid`；报告缺省取它目录里的 `guard.json`），再只核对：报告里的场景都在准备范围内（可以只交回一部分，范围外返回 `distill-invalid`）；场景内容与准备时相同（变了返回 `distill-changed`，索引不改，新内容等这个沉淀提交后重新准备）；场景在当前检出里且状态为通过；当前指纹有经真实入口的 Agent 独立通过；每个测试的仓库已登记、文件在当前检出该仓库里存在且是普通文件（目录、符号链接、越出仓库都不算）。任一不合格返回 `distill-invalid` 并列出全部问题，索引与测试文件都不改。全部合格后写入条目（`fingerprint` 取准备时的指纹，即当前指纹；同一场景已有的条目整条替换），这个沉淀随之结束，测试与索引留作未提交改动；不运行测试。写入在索引锁内：锁按 `regression.yaml` 的实际路径取（共用一个场景目录的几个检出用同一把锁），锁内重新找进行中的沉淀、重读索引、合并，经同目录临时文件原子替换，同时到达的提交互不覆盖，同一沉淀的第二次提交被拒。

同一检出只能有一个进行中的沉淀，它挡住新的 `distill prepare`（`distill-prepared`）。准备范围里的场景都改了、这次一条也交不了时，`distill abandon [--work N]` 放弃本检出进行中的沉淀（`--work` 规则同 submit，须为正整数），只把它标为放弃，测试文件、`regression.yaml` 与沉淀目录都不动，之后可以重新准备。放弃与提交取同一把索引锁并核对受影响行数（`guards.finish_distill`）。升级前准备的沉淀由 `database upgrade` 的本机步骤标为放弃。

场景内容改了、状态变了，看板都不删除或改写条目；只有开发者按新内容重新沉淀、`distill submit` 成功时，这个场景的条目整条替换。开发者也可以直接编辑这份文件，随提交审核。索引引用的测试文件不计入产品快照，写测试不会让本机环境重启。

## 依据

使用者决定（2026-12-01，decisions/2026-12-01-fix-and-guard-reduced-to-facts.md）：看板自己运行守护测试、判漏检，与项目自己的 CI 重复；但要能看到哪些场景已经沉淀成测试。待沉淀只与通过并存沿用用户确认（2026-11-12，decisions/2026-11-12-distill-only-when-passing.md）。

## 放弃过的做法
- 看板按 `retest` 运行有效的守护，未通过使场景转待复测，最近一次守护运行通过后的失败记漏检
  放弃原因：与项目自己的 CI 重复；使用者只关心场景是否通过、在哪个分支通过（2026-12-01，已定决策 33）
  重新考虑的条件：项目没有 CI、又要求看板替它发现代码回归
  来源：旧条目 rules/guard-validity.md（核对于 60d1c86）、decisions/2026-12-01-fix-and-guard-reduced-to-facts.md
  关键词：retest、守护运行、guard_runs、待复测、guard-failed、漏检、守护有效、本机未同步、本机无法运行、沉淀登记、distillations
- 守护有效性核对：测试文件 sha256、coverage 逐条覆盖 expected 与 forbidden_effects、检出能力证据、acceptance 结果编号
  放弃原因：索引只记对应关系，测试是否覆盖预期由开发者审核，regression-distill 技能保留逐条覆盖的写法
  重新考虑的条件：同上
  来源：旧条目 rules/guard-validity.md
  关键词：守护有效、coverage、sha256、acceptance、regression.yaml commands
- submit 不核对准备范围与指纹，直接把提交时的场景指纹写进索引；不带 `--work` 也能提交
  放弃原因：沉淀期间场景改了，旧测试会被登记成覆盖新内容；一个检出的 submit 能关闭另一个检出的沉淀；读改写之间没有锁，并发提交丢条目（Codex 审查决策 33 第一、二段，2026-12-01）
  重新考虑的条件：无
  来源：Codex 审查决策 33 第一、二段（2026-12-01）
  关键词：fingerprint 漂移、跨检出、并发 submit、符号链接、缺省报告
