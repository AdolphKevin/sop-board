---
title: "入口探测先排除不健康的入口，卡住的场景转待人处理、不再自动选取"
scope: ["self:src/sop_board/probes.py", "self:src/sop_board/gate.py", "self:src/sop_board/runs.py", "self:src/sop_board/launcher.py", "self:src/sop_board/ledger.py", "self:src/sop_board/status.py", "self:src/sop_board/store.py"]
source: ["self:docs/reference.md", "使用者决定（2026-11-18，原已定决策 30 第二段 A）"]
status: "accepted"
tags: ["已定决策 30", "决策 30", "入口探测", "probe", "entry-unhealthy", "env probe", "原因类别", "cause", "suspect_defect", "疑似缺陷", "卡住", "held", "再选", "盲选", "连续三次", "待人处理", "格式 9"]
related: ["decisions/2026-11-18-board-held-scenario-conditions.md", "decisions/2026-11-18-verdict-registration-and-resume.md", "decisions/2026-11-14-unattended-hardening.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "rules/not-executed-vs-blocked.md", "rules/held-attention-closes-when-moot.md"]
---
# 入口探测先排除不健康的入口，卡住的场景转待人处理、不再自动选取

背景见 decisions/2026-11-18-board-held-scenario-conditions.md：没有结论的结果下一轮又被 `pending` 选进来，每轮现碰同一个缺口。

决定（使用者 2026-11-18）：

- **入口探测**：入口可以声明一条只读的探测命令，由各产品自己写，退出码 0 为健康，输出末尾作为原因。准备运行时按所选环境探测本轮用到的入口：不健康入口的场景不进这一轮，登记为未执行并写明探测原因；全部不健康时拒绝准备（`entry-unhealthy`），不建运行。`run launch` 遇到环境已在运行时先探测；`env probe` 供执行中核对。没有声明探测命令的入口照旧。
- **原因类别**：受阻与未执行必须写类别：environment（环境）、precondition（前置数据）、dependency（外部依赖）、scenario（场景本身）、capability（入口或观察能力未建）、human（等人处理）。受阻与未执行的分界见 rules/not-executed-vs-blocked.md。拿不准是前置造不出还是产品坏了时，另标疑似缺陷（`suspect_defect`）。
- **卡住的场景不再盲选**：前置数据、场景本身、入口能力、等人处理四类在提交时自动生成一条待人处理，带场景键与当时的指纹，同一场景同一类别只留一条。条目解决之前，自动范围（`--scope pending|all`）不选这条场景；条目解决（写明怎么处理的）或场景内容变了才再选，解决说明进入之后同指纹的运行材料。环境与外部依赖两类会自己恢复，先自动重试，同一内容连续三次仍没有结论才转待人处理，准备时被探测排除也算一次。点名的场景键照常执行并提示。
- **卡住不改变状态与计数**：`status --json` 另列卡住的场景，疑似缺陷排最前，由使用者分拣是登记失败还是继续等前置。待人处理与结果在同一个业务事务里登记。

连续计数与条目规则见 docs/reference.md 的“准备”“待人处理”。2026-12-07 起，同一内容后来有了通过或失败的结论、或本机本检出的场景内容改了的卡住项由看板自动关闭，本机看板也能标为已处理，见 rules/held-attention-closes-when-moot.md。

## 备选

- 用独立的表保存卡住状态：待人处理已经有创建人、处理人与说明，同一个问题在现有入口查看和解决。
- 环境或外部依赖第一次出问题就暂停自动选取：这两类问题会短暂发生，连续三次再暂停，给自动重试留机会。

## 后果

- 卡住只影响这条场景当前内容的自动选取，点名仍可执行；状态与计数照旧按已登记的结果推导。
- 业务记录格式 8 → 9 只用三条 `ADD COLUMN`，经显式升级命令升级（decisions/2026-11-18-dispositions-and-records-upgrade.md）。探测记录放在运行目录。

## 放弃过的做法

- 准备修复复验时，任何入口不健康、有问题场景会被排除就拒绝准备
  放弃原因：修复流程整体删除；修好后再执行一次场景，执行结果就是结论，复验与普通运行一样按入口排除
  重新考虑的条件：无
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：修复复验、--fix、run prepare --fix、entry-unhealthy、修复复验拒绝
