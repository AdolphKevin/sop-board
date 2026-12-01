---
title: "验收记录按产品共享在一个 PostgreSQL 里；状态取当前内容上最新的结论，非结论只影响产出它的检出"
scope: ["self:src/sop_board/store.py", "self:src/sop_board/status.py", "self:src/sop_board/runs.py", "self:src/sop_board/products.py", "self:src/sop_board/peers.py", "self:src/sop_board/works.py", "self:src/sop_board/reports.py", "self:src/sop_board/web.py"]
source: ["使用者决定（2026-11-12，原已定决策 21，同日经审查修订）", "使用者决定（2026-12-01，已定决策 33）", "协调会话转达的实现约束（2026-11-12，决策 21 的实现任务）"]
status: "accepted"
tags: ["已定决策 21", "共享库", "PostgreSQL", "产品", "加入", "机器", "machine.json", "统一序号", "非结论", "其他机器上的情况", "run submit", "可重试", "证据", "对等读取", "implemented-by", "按分支筛选", "按环境筛选", "database-unreachable", "database-version", "product-unbound", "product-choice-required"]
related: ["decisions/2026-12-01-primary-value-environments-and-facts.md", "decisions/2026-11-13-settings-config-password.md", "decisions/2026-11-18-dispositions-and-records-upgrade.md", "rules/human-review-confirmation.md", "rules/shared-records-without-local-paths.md"]
---
# 验收记录按产品共享在一个 PostgreSQL 里；状态取当前内容上最新的结论，非结论只影响产出它的检出

背景：原来全部状态都在运行看板那台机器的数据目录里，一个研发验证过的场景，另一个研发启动同一个产品后看不到。共享的单位是产品（cw2 是一个产品，不是 13 个服务）；仓库、服务与中间件是各人在本机搭环境的材料。协作只经 Agent 对话和看板：不往产品仓库写东西，不扫描使用者的目录，不比对 origin，“是不是同一个产品”由 Agent 问使用者。

决定：

- **两组表**：业务记录（产品、机器、运行记录的业务部分、结果与标注、证据索引、处置、收件箱、问答、批注、同意、待人处理、产品定义与备注）在业务记录库：配了 `shared_database` 时是各机器直连的同一个 PostgreSQL，没配时是本机 `board.sqlite3`（产品 `local`）。两种库一套 SQL、一套规则，只有连接、事务与加锁分开写。检出、环境、浏览器、租约、启动、身份计数、配方留痕与运行目录是本机状态，始终在本机。
- **连接**：密码写在本机 config.yaml 或 `~/.pgpass`（decisions/2026-11-13-settings-config-password.md）；主机、端口、库名只出现在本机输出。连不上时读写业务记录的命令与页面返回 `database-unreachable`，不做离线队列与本地缓存。表结构版本不符时两个方向都返回 `database-version`，升级见 decisions/2026-11-18-dispositions-and-records-upgrade.md。
- **机器**：数据根目录的 `machine.json` 存一次生成的随机标识与显示名，“产出机器”都指它。
- **先后只比序号**：结果、标注与运行记录共用一串递增序号；执行时间只用于显示。
- **登记可重试**：证据先进本机证据目录，再用一个事务登记结果、证据索引与运行记录（以 机器 + 本机库标识 + 本机运行编号 唯一），最后做本机收尾。事务失败时运行保持 prepared，原样重试。
- **证据留在产出机器**：别人查看时，本机看板凭对等令牌从产出机器的看板取回、核对 sha256 后转给页面，不保存，内网页面不出现别的机器的地址；取不到写“证据在 <机器> 的机器上”。`report --zip` 同样处理。
- **产品与加入**：`init <项目>` 只列出产品，以 `product-choice-required` 结束；使用者选定后 `--join` 或 `--new` 绑定，写在本机 `project.json`。本机已有的结果不带入共享库。
- **状态**：每条结果与标注记下场景出自的分支、执行的环境、时间与产出机器。状态取场景当前内容上最新的结论（Agent 的通过与失败、人工标注），不分分支与环境，状态旁标出分支、环境与时间；工作台、`status` 与报告可按分支、环境筛选，筛选后只用符合条件的结论推导。受阻与跳过是非结论，只影响产出它的机器与检出，别人的显示在场景详情里。
- **独立性**：实现者写会话（`--implementer`）或操作者（`--implemented-by`）；填本机操作者以参数错误拒绝。

## 备选
- 浏览器直接从产出机器加载证据：内网页面要暴露别的机器地址，sha256 也没人核对。
- PostgreSQL 序列做统一序号：并发提交时序号与提交顺序可能相反，SQLite 也没有；改为计数行加行锁。

## 后果
- 同一台机器上绑定同一产品、检出名相同的两个项目被当成同一个检出。
- 不做：测试账号使用次数跨机器合并、多人共用账号与外部数据时的互相干扰、重复执行的去重、主动通知。

## 放弃过的做法
- 本分支优先：当前指纹在本分支上有结论时只用本分支的，没有时用全部分支的并标来源分支；结果记准备时的产品快照与 `product_changed`
  放弃原因：被测的是使用者指定的环境，快照会被当成被测版本；要不要换分支或环境重验由使用者看着分支、环境与时间决定
  重新考虑的条件：同一场景内容在不同分支上需要各自的结论
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：本分支优先、来源分支、source_branch、产品快照、product_changed
- 修复记录共享，修复关闭是结论；修复操作只在产出机器上（`fix-not-local`）
  放弃原因：修复流程删除，修好后再执行一次场景，结果就是结论
  重新考虑的条件：看板重新管理修复
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：fix-not-local、修复关闭、共享修复记录
- 守护运行、漏检与沉淀登记存业务记录库，守护有效性查库；显示“已由 <沉淀人> 沉淀，本机未同步”
  放弃原因：守护只记索引，测试由项目自己的 CI 运行
  重新考虑的条件：看板重新运行项目测试
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：沉淀登记、guard_runs、漏检、本机未同步
- 业务记录格式不符时只提供换版或移走旧本机库重建
  放弃原因：在用项目升级时须原样保留业务记录
  重新考虑的条件：业务记录库不再保存在用的真实记录
  来源：使用者决定（2026-11-18）；decisions/2026-11-18-dispositions-and-records-upgrade.md
  关键词：升级业务库、移库重建
- 场景改过之后，旧内容上的历史只列本分支的结论与本检出的非结论，不回落到全部分支
  放弃原因：状态与历史不再按分支取舍；旧内容上的历史全部列出，每条标出当时运行的分支与环境（使用者 2026-12-01）
  重新考虑的条件：无
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：旧内容、旧指纹、历史、本分支、回落
