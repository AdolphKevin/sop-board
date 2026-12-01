---
title: "声明了 adapter 的环境按服务上报状态，部分就绪即可执行，故障场景在运行中经 env stop|start 模拟"
scope: ["self:src/sop_board/envs.py", "self:src/sop_board/runs.py", "self:src/sop_board/config.py", "self:src/sop_board/prompts/**", "self:examples/demo-shop/**"]
source: ["使用者决定（2026-11-12，原已定决策 22，同日经审查修订）", "使用者决定（2026-12-01，已定决策 33）", "self:docs/sop/local-environment.yaml", "self:docs/sop/acceptance.yaml"]
status: "accepted"
tags: ["已定决策 22", "环境", "adapter", "服务", "部分就绪", "adapter.services", "服务状态", "故障模拟", "env stop", "env start", "依赖故障", "降级", "自动恢复", "未执行", "受阻", "本机未搭建", "异常退出", "库存演示项目"]
related: ["rules/adapter-services-contract.md", "rules/not-executed-vs-blocked.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "decisions/2026-11-13-one-environment-per-machine.md"]
---
# 声明了 adapter 的环境按服务上报状态，部分就绪即可执行，故障场景在运行中经 env stop|start 模拟

背景：原来 adapter 只报告整体就绪，任何一个服务没起来，`check` 和 `run prepare` 就失败，不需要这些服务的场景也跑不了；需要某个依赖故障的场景没有正规的模拟办法，cw2 只好在本机 adapter 里自写一套暂停机制。使用者认定（2026-11-12）：仓库、服务与中间件只是各人本机搭环境的材料，不要求每次都全部活着。

本条只属于声明了 adapter 的环境。其他环境（直接写入口地址的测试、生产等环境）的启停归环境自己，看板只用它的入口地址（decisions/2026-12-01-primary-value-environments-and-facts.md）。

决定：

- adapter 可以声明服务（业务说明、是否可停），按[服务契约](../rules/adapter-services-contract.md)上报每个服务的状态、响应停启请求。没声明服务的 adapter 只有整体就绪与否。
- adapter 输出就绪即环境可用：`check` 与 `run prepare` 只列出没在运行的服务与缺失的入口地址，不算失败；运行目录写明各服务的状态与业务说明，由执行会话按场景判断。
- **故障模拟**：场景起点要求某个依赖故障时，执行会话用 `env stop|start <服务>` 停启，不直接杀进程或改动环境；起点仍用业务语言写，执行会话按服务的业务说明对应。两条命令只在运行里可用、只停声明为可停的服务，等状态到达目标值才返回。每次停启记进该运行，结果详情显示“执行时 <服务> 已停止”；提交或放弃时还停着的服务由看板自动恢复并记录。
- 只停 adapter 启动的服务。外部共享的中间件不能停，需要这类故障的场景记受阻。
- **未执行与受阻按性质划分**，不看发生在开始前还是执行中（rules/not-executed-vs-blocked.md）：服务本机未搭建或被人为停着记未执行，补齐或换一台机器就能执行，不形成结论、不改变任何人看到的状态；服务异常退出记受阻。
- **故障场景的沉淀**：测试写在不需要真实停服的层，用替身模拟依赖不可用；写不出就不沉淀，写明原因。
- 演示项目有库存服务 stock：商城下单依赖它，库存服务不可用时商城显示明确的降级提示；演示 adapter 按契约声明服务、上报状态、响应停启。

## 备选

- 各项目在自己的 adapter 里实现暂停机制（cw2 原来的做法）：停启不记进运行、提交时不恢复，结果上看不出执行时依赖是停着的。
- 全部服务就绪才算环境可用：本机暂时没搭的服务会挡住全部场景，正是要去掉的问题。

## 后果

- 服务异常退出不由看板判定场景结论：执行会话按服务状态与日志末尾记受阻，并登记待人处理。
- 延迟、错误注入等其他故障方式不做。

## 放弃过的做法

- `retest` 守护未通过时，原因写明运行开始时没在运行的服务与各仓库有无未提交改动；转待复测的场景经真实入口复测，因服务没搭或停着跑不通时保持待复测
  放弃原因：`retest`、守护运行与待复测都删除，测试由项目自己的 CI 运行
  重新考虑的条件：看板重新负责运行项目的测试
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：retest、守护未通过、待复测、未提交改动、没在运行的服务
