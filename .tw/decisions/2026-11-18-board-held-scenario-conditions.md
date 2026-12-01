---
title: "让场景得出结论的条件由看板持有：跑前核对、跑中可见"
scope: ["self:src/sop_board/probes.py", "self:src/sop_board/gate.py", "self:src/sop_board/runs.py", "self:src/sop_board/launcher.py", "self:src/sop_board/ledger.py", "self:src/sop_board/status.py", "self:src/sop_board/progress.py", "self:src/sop_board/activity.py"]
source: ["使用者决定（2026-11-18，原已定决策 30 第二段，当晚按 cw2 试跑结果修订）"]
status: "accepted"
tags: ["已定决策 30", "决策 30", "第二段", "四个条件", "空转", "黑盒", "操作经看板", "经验沉淀", "操作记录", "回放", "产品操作要点", "批次说明", "批次计划", "加验项"]
related: ["decisions/2026-11-18-entry-probe-and-held-scenarios.md", "decisions/2026-11-18-verdict-registration-and-resume.md", "decisions/2026-11-18-dispositions-and-records-upgrade.md", "decisions/2026-11-23-group-journey-and-stall-reminder.md", "decisions/2026-11-23-board-operated-browser-and-product-notes.md", "decisions/2026-11-23-product-notes-replace-verification-skill.md", "decisions/2026-11-26-browser-do-ego-native-script.md", "decisions/2026-12-01-primary-value-environments-and-facts.md"]
---
# 让场景得出结论的条件由看板持有：跑前核对、跑中可见

背景：cw2 在 2026-11-17～18 由一个协调会话连续验收，使用者的体感是太慢。用 Claude 执行时，七到八成的时间在等脚本跑完，失败的脚本运行多是定位猜错后等超时；脚本用完即弃，每一轮都从零摸界面、经界面造数据再清理。协调会话在看板之外自己维护批次计划、等待循环与进程监视脚本。换成 Codex 后每条场景快了，但登记的结果里仍有约三分之一对产品对错没有说明：前置数据造不出来、环境不稳（一次前端编译失败让整轮作废）、外部依赖没触发、场景条件本身有问题；同一条场景被反复执行，几乎每轮都卡在同一处。

根因：一条场景要得出结论，需要四个条件同时成立：环境可用、前置数据就位、会操作、预期可判定。这四个条件原来都由执行会话开跑之后每轮现碰，碰不上就产出一条没有结论的结果，下一轮 `pending` 又把它选进来再碰一次。看板只记录结果，不保存条件；执行过程对看板是黑盒，提交之前什么都不知道。于是驱动、编排与操作知识都在看板之外被重建。

决定（使用者 2026-11-18）：这些条件由看板持有。

- **跑前核对，不空转**：入口探测、受阻原因类别、卡住的场景转待人处理而不再盲选，见 decisions/2026-11-18-entry-probe-and-held-scenarios.md。
- **跑中可见**：逐条裁决即登记、按进展续跑、进度、活动文件与效率统计，见 decisions/2026-11-18-verdict-registration-and-resume.md。
- 这两部分排在操作方式之前先做（使用者确认）。“会操作”与“跑后沉淀”后来另行解决：执行者经看板运行 ego 脚本（decisions/2026-11-23-board-operated-browser-and-product-notes.md），团队把操作知识写成产品备注（decisions/2026-11-23-product-notes-replace-verification-skill.md）。原方案见下。

## 备选

- 批次的自动排队与并行调度：批次之间的先后由协调会话决定，不恢复 decisions/2026-11-10-v10-rewrite.md 删除的执行计划与连续运行。

## 后果

- 条件由看板持有之后，没有结论的结果带着类别，可以按类别统计、分派给人。

## 放弃过的做法

- 操作经看板的原方案（C 段）：守护进程用 `playwright cli` 经 CDP 持有身份浏览器的连接，执行会话逐步发命令、每步返回页面结构；计时类断言写成脚本在同一连接里运行
  放弃原因：2026-11-23 按 cw2 数据改成一次调用做多件事、不保存定位；随后身份浏览器换成 ego，`browser do` 运行执行者写的 ego 原生脚本
  重新考虑的条件：无
  来源：decisions/2026-11-23-board-operated-browser-and-product-notes.md、decisions/2026-11-26-browser-do-ego-native-script.md
  关键词：playwright cli、attach --cdp、run-code、逐步命令、C 段
- 经验沉淀（D 段）：场景通过时把操作序列与造数据步骤存为操作记录，下次照着走，交互地图由它取代；执行会话写产品操作要点；以操作记录生成浏览器层守护
  放弃原因：回放把点击路线写死，一趟体验核对多条预期就做不到，前端变化快、定位几天就过期；操作要点改为团队写的产品备注；浏览器层守护已删除
  重新考虑的条件：无
  来源：decisions/2026-11-23-group-journey-and-stall-reminder.md、decisions/2026-11-23-product-notes-replace-verification-skill.md、decisions/2026-11-26-drop-browser-layer-guards.md
  关键词：经验沉淀、操作记录、回放、产品操作要点、待续登、D 段
- 批次说明（E 段）：`run launch` 接受账号分工、前置状态、临时改动与恢复、加验项，写进提示词开头并逐项回报
  放弃原因：2026-11-23 拆开处理：临时改动用 `change add|restore`；一次启动的安排写进 `run launch --note`；长期适用的写成产品备注；账号分工与加验项不做
  重新考虑的条件：无
  来源：decisions/2026-11-23-board-operated-browser-and-product-notes.md、decisions/2026-11-23-product-notes-replace-verification-skill.md
  关键词：批次说明、批次计划、加验项、账号分工、E 段
