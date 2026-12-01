---
title: "无人值守：重复准备返回原运行，启动结束时看板收尾，入口整体不可用时中止本轮"
scope: ["self:src/sop_board/runs.py", "self:src/sop_board/launcher.py", "self:src/sop_board/gate.py", "self:src/sop_board/prompts/**", "self:src/sop_board/skills/sop-board/**"]
source: ["使用者决定（2026-11-14，原已定决策 29，看过 cw2 分轮验收后）", "使用者决定（2026-12-01，已定决策 33）"]
status: "accepted"
tags: ["已定决策 29", "无人值守", "重复准备", "resumed", "scenario-in-run", "接续", "异常退出", "自动放弃", "收尾", "待人处理", "launch-failed", "launch-unsubmitted", "入口不可用", "中止本轮", "白跑", "协调会话"]
related: ["decisions/2026-11-18-board-held-scenario-conditions.md", "decisions/2026-11-18-verdict-registration-and-resume.md", "decisions/2026-11-18-entry-probe-and-held-scenarios.md", "decisions/2026-11-23-board-operated-browser-and-product-notes.md", "decisions/2026-11-13-one-environment-per-machine.md", "lessons/2026-11-13-real-session-preconditions.md", "lessons/2026-11-14-fix-parallel-with-rounds.md", "rules/not-executed-vs-blocked.md", "rules/shared-records-without-local-paths.md"]
---
# 无人值守：重复准备返回原运行，启动结束时看板收尾，入口整体不可用时中止本轮

背景：cw2 在 2026-11-13 晚到 11-14 上午由协调会话分轮验收，五分之一的启动白跑。执行会话为了重看被截断的输出又运行一遍 `run prepare`，得到 `scenario-in-run` 后一条没执行就退出。会话访问模型接口被拒中途退出，运行停在 prepared、占着 6 个身份 7.5 小时，做到一半的场景留下没还原的测试数据，没人被通知。修复会话把后端改到一半时准备了新一轮，环境按半成品代码重启，整轮全部受阻。

决定（使用者 2026-11-14）：

- **重复准备返回同一个运行**：同一会话（会话编号相同，或属于同一次启动）再次 `run prepare`、范围是它已准备的运行的子集时，返回那个运行（`resumed: true`），不新建、不重新取身份、不重启环境；按同一次启动取回时，执行者改记为接续的会话。范围超出时仍返回 `scenario-in-run`，写明是不是本会话自己的运行，并给出两条出路：继续执行并提交，或放弃后重新准备。
- **接续**：会话退出后是否在同一次启动下再起一个会话，按进展判断，见 decisions/2026-11-18-verdict-registration-and-resume.md。接续会话按入口的隔离说明与产品备注核对并还原上一个会话做到一半的场景留下的数据，再执行其余场景。
- **启动结束时收尾**：启动最终失败，或会话正常退出却留下 prepared 的运行时，看板放弃这些运行：释放身份、恢复停着的服务，运行目录、已登记的结论与证据都保留。随后登记一条“环境问题”待人处理，写明启动、运行、涉及的场景与日志末尾一行，不带本机路径；登记失败不影响放弃。看板不替会话提交，本机暂记与未裁决的行留在运行目录。被 `launch stop` 停止的启动不收尾，由使用者决定。
- **入口整体不可用时中止本轮**（执行提示词）：同一入口对任何操作都失败、连续挡住 2 条场景时，执行会话中止这个入口的其余场景：前 2 条记受阻，其余记未执行并写“入口 <名称> 不可用，本轮中止”，再登记一条环境问题；别的入口照常。未执行与受阻的口径不变（rules/not-executed-vs-blocked.md）。
- **协调会话的做法**（sop-board 技能）：启动最终失败时读日志末尾决定何时重发，不等使用者处理那个运行；需要使用者裁决业务口径时登记待人处理、在答复末尾提出，接着发起不依赖它的轮次；代码改到一半时不发起新一轮；会热更新的被测服务（例如前端开发服务）的改动留到没有运行在执行时再做。
- **数据**：尝试记录在启动目录的 `attempts.json`，首次准备的输出存为运行目录的 `prepare.json`；表结构不变。

## 备选
- 接续时放弃旧运行、重新准备：已执行的场景要重做，做到一半的是哪条也看不到。
- 把入口不可用的场景全记未执行：要改“意外故障记受阻”的口径。只加“连续 2 条后中止”。

## 后果
- 接续只救得了暂时的故障；持续几小时的网络或额度问题靠待人处理和协调会话稍后重发。
- 环境起得来而产品不可用时，靠入口探测（decisions/2026-11-18-entry-probe-and-held-scenarios.md）或执行会话试过 2 条后中止。
- 收尾的进度记在 `attempts.json`，中途看板重启会接着做。

## 放弃过的做法
- 非零退出自动接续一次，正常退出与未知退出码只收尾
  放弃原因：退出码说明不了场景是否取得进展，改按已裁决的数量与剩余范围判断
  重新考虑的条件：业务验收不用逐条裁决也能准确反映进展
  来源：使用者决定（2026-11-14）；decisions/2026-11-18-verdict-registration-and-resume.md
  关键词：异常退出接续一次、正常退出、未知退出码
- 启动留下未提交的运行时看板不自动放弃，由使用者决定继续还是放弃
  放弃原因：死掉的会话留下的运行一直占着身份和场景，后面的轮次全部排不上；放弃只释放资源，材料都在
  重新考虑的条件：需要靠继续执行被放弃的运行挽回大量已执行结果
  来源：使用者决定（2026-11-13）；lessons/2026-11-13-real-session-preconditions.md
  关键词：不自动放弃、运行停在 prepared、由使用者决定放弃
- 修复中途不开始新的一轮：另一会话的 open 修复已改动产品文件、而这次准备要启动或重启环境时返回 `fix-in-progress`，`--allow-open-fix` 越过；修复复验不接受未执行
  放弃原因：修复流程删除；代码改到一半时不发起新一轮，由协调会话按技能掌握
  重新考虑的条件：协调会话仍在代码改到一半时发起轮次、造成整轮受阻
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：fix-in-progress、--allow-open-fix、修复中途、半成品代码、修复复验
