---
title: "正在执行的轮次不因别人改代码而暂停，代码改到一半时问清能否运行再发起下一轮"
scope: ["self:src/sop_board/skills/sop-board/references/run.md", "self:src/sop_board/skills/sop-board/SKILL.md"]
source: ["用户 blur-yin，2026-11-14，对 cw2 分轮验收为修复暂停的质疑"]
verified: {"self": {"commit": "92bca727ff1df44b5595334aa5675e5a783d5ee6", "date": "2026-12-01"}}
tags: ["修复", "复验", "并行", "分轮验收", "协调会话", "launch-running", "暂停", "改代码", "改到一半", "旧记忆"]
related: ["decisions/2026-11-11-business-driven-acceptance-scope.md", "decisions/2026-11-13-one-environment-per-machine.md", "decisions/2026-11-14-unattended-hardening.md", "decisions/2026-12-01-fix-and-guard-reduced-to-facts.md"]
---
# 正在执行的轮次不因别人改代码而暂停，代码改到一半时问清能否运行再发起下一轮

现象：2026-11-13 晚 cw2 分轮验收，协调会话逐轮 `run launch`。第 2 轮进行中，使用者另开的修复会话改了 front-b 与 Core，当时 `run wait` 的输出带 `product_changed`。协调会话停下第 3 轮，后台轮询等修复会话 10 分钟无动作、代码 5 分钟无改动，并告诉使用者“修复和场景执行不并行”。之后又在复验结束、修复会话再有动作时停了一次。使用者质疑这不是 sop-board 的设计。

根因：验收范围改由业务变化决定之后（decisions/2026-11-11-business-driven-acceptance-scope.md），执行期间的代码变化不影响结果，本轮不作废；但随包技能没写协调会话见到代码在变、或别的会话正在修复时该怎么做。协调会话于是沿用 cw2 项目记忆里 v9 时期的两条旧做法：一条是“轮次进行中不改受版本管理的文件”（理由是 v9 的 fix land 要求结果对应固定版本），另一条是内存护栏“修复的构建、测试只在两轮之间做”被索引缩写成了“修复不与执行并行”。cw2 的两条旧记忆当时已改写。

修复与防护：2026-12-01 起看板不再记修复与产品快照（decisions/2026-12-01-fix-and-guard-reduced-to-facts.md），`product_changed`、`fix-in-progress`、`--allow-open-fix` 与 `run launch --fix` 都已删除，发起时机由协调会话按 sop-board 技能 references/run.md 掌握：

- 轮次已经在执行时别人可以改代码，结果照常登记，已登记的轮次保持原样；失败场景与正在改的文件相关时在转述里写明。
- 发起下一轮之前，别的会话或开发者正在改产品代码时，先问清当前代码能否运行再发起。起因是 11-14 上午新一轮按改到一半的后端重启、8 条全记受阻（decisions/2026-11-14-unattended-hardening.md）。
- 修好后的复验是一次普通执行，由 `run launch` 起的新会话执行，实现者照实声明。同一检出同时只有一个运行中的启动，遇到 `launch-running` 时等那个启动结束；它的范围正是要复验的场景时转述它的结果，不重复发起。

发现方法：协调会话因别人改代码暂停或重跑已登记的轮次、轮询等待别的会话安静，或要求使用者“两轮之间再改”时，对照本条。

适用条件：同一检出上协调会话分轮执行场景，同时有修复会话或开发者改产品代码。机器内存吃紧时，重型构建与测试不与执行叠加属于项目自己的约束，与本条无关。

## 放弃过的做法
- 发起下一轮前看 `status --json` 的 `fixes`：修复 `open` 时 `run launch` 返回 `fix-in-progress`，等 `fix submit`；`submitted` 时先 `run launch --fix` 复验再发起下一轮
  放弃原因：看板不再记录修复，缺陷从提出到关闭归项目自己的缺陷系统（使用者决定，2026-12-01，已定决策 33）
  重新考虑的条件：看板重新负责修复的生命周期
  来源：本条目 2026-11-14 版本、decisions/2026-12-01-fix-and-guard-reduced-to-facts.md
  关键词：fix-in-progress、--allow-open-fix、run launch --fix、fix submit、fixes
