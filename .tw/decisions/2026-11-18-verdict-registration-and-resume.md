---
title: "逐条裁决即登记结论，会话按新裁决与剩余场景续跑，进度对看板可见"
scope: ["self:src/sop_board/runs.py", "self:src/sop_board/launcher.py", "self:src/sop_board/progress.py", "self:src/sop_board/activity.py", "self:src/sop_board/launch_stats.py"]
source: ["self:docs/reference.md", "使用者决定（2026-11-18，原已定决策 30 第二段 B）"]
status: "accepted"
tags: ["已定决策 30", "决策 30", "逐条裁决", "run verdict", "暂记", "续跑", "接续", "进度", "活动文件", "activity", "launch stats", "效率统计", "漏检"]
related: ["decisions/2026-11-18-board-held-scenario-conditions.md", "decisions/2026-11-18-entry-probe-and-held-scenarios.md", "decisions/2026-11-23-group-journey-and-stall-reminder.md", "decisions/2026-11-14-unattended-hardening.md", "decisions/2026-12-01-primary-value-environments-and-facts.md"]
---
# 逐条裁决即登记结论，会话按新裁决与剩余场景续跑，进度对看板可见

背景见 decisions/2026-11-18-board-held-scenario-conditions.md：执行过程对看板是黑盒，长轮次的会话可能在已有结论时退出，原来没提交的结果全部丢掉。

决定（使用者 2026-11-18，与怎样驱动浏览器无关）：

- **逐条裁决即登记**：执行会话每得出一条结果就裁决这一条。通过与失败当场登记进业务记录库，本轮不能再改，要改靠之后的运行或人工标注。受阻、跳过与未执行先暂记在本机，进度里立刻可见，本轮结束前可以重做并改判；`run submit` 时才登记并按类别生成待人处理；运行被放弃时不登记。`run submit` 另外登记还没裁决的完整结果行，并结束本轮（释放身份、恢复服务、汇总）。
- **按进展续跑**：会话退出时运行里还有没裁决的场景，且这个会话至少新裁决了一条，看板在同一次启动下再起一个会话接着做，带上已登记的结果与剩余范围；一次启动最多三个会话。首个会话在取得任何裁决之前以非零退出码结束（例如模型接口被拒），也接续一次，保留对瞬时故障的保护。执行会话做不完就停下，不为“时间不够”写未执行。
- **进度**：`launch status` 与 `run wait` 给出每个运行的总数、已裁决数、各状态数、进行中的场景与最近一次活动时刻。时间上限只提醒，规则见 decisions/2026-11-23-group-journey-and-stall-reminder.md。
- **活动文件**：守护进程把各检出有哪些启动、运行与沉淀在进行写成数据目录里的一个 JSON 文件；`sop-board activity` 只读这个文件，不开数据库、不请求守护进程，在 Codex 沙箱里也能用。
- **效率统计**：`launch stats` 按启动给出执行代理、用时、每条场景用时、有结论的条数、没有结论的按类别分布与续跑次数。

细则见 docs/reference.md 的“开始与裁决”“提交规则”“执行进度”“启动统计”“launch / wait”“本机活动文件”。

## 备选

- 仍以整轮提交为登记时机：会话退出会丢掉已经得出的结论。
- 按非零退出码自动接续一次：退出码说明不了是否完成了任何场景，也说明不了是否还有工作。
- 看板中途打断执行会话：超时只提醒并计入统计，由执行会话自己停下。

## 后果

- 暂记的裁决与耗时只在本机；运行被放弃时留在运行目录，不触发待人处理，也不计入连续次数。
- 结果表不为“替换”加标记或改唯一约束。
- 进度文件以原子替换发布；进程中断后按业务登记的序号与时间核对，再发布本机进度。
- 活动文件只证明读取那一刻的快照。

## 放弃过的做法

- 没提交的结果行不登记，整轮在 `run submit` 时一次登记
  放弃原因：会话崩溃或中途停下会丢掉已得出的结论
  重新考虑的条件：无
  来源：使用者决定（2026-11-18）；旧做法见 decisions/2026-11-14-unattended-hardening.md
  关键词：整轮提交、没提交不登记、一次登记
- 通过与失败登记时在同一个事务里判定守护漏检；活动文件列出正在运行的守护（retest）
  放弃原因：看板不再运行守护，测试由项目自己的 CI 运行，守护只记沉淀索引
  重新考虑的条件：无
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：漏检、守护漏检、retest、guard_runs、活动文件 retest
