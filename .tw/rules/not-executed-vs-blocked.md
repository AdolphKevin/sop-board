---
title: "未执行与受阻按性质划分：所选环境暂时不具备记未执行、不改变状态，意外故障或全队都不具备的能力记受阻"
scope: ["self:src/sop_board/prompts/**", "self:src/sop_board/runs.py", "self:src/sop_board/skills/**", "self:docs/standard.md"]
source: ["使用者 blur.yin，2026-11-12（原已定决策 22）", "self:docs/standard.md", "self:docs/sop/acceptance.yaml"]
verified: {"self": {"commit": "2674fa47b4489a4ee1c60565fe51ec51d23a84d3", "date": "2026-12-19"}}
guards: ["self:docs/sop/acceptance.yaml#ACC-03-P01", "self:docs/sop/acceptance.yaml#ACC-03-N01", "self:docs/sop/acceptance.yaml#ACC-03-N02"]
tags: ["未执行", "not-executed", "受阻", "blocked", "等人处理", "缺凭据", "凭据变量", "本机未搭建", "服务异常退出", "连接验证页", "真实账号登录", "入口缺口", "所选环境不能停启服务", "env-not-local", "--env"]
related: ["decisions/2026-11-12-environment-by-product.md", "decisions/2026-11-11-declared-test-accounts.md", "decisions/2026-12-01-acceptance-environments.md", "decisions/2026-12-01-fix-and-guard-reduced-to-facts.md"]
---
# 未执行与受阻按性质划分：所选环境暂时不具备记未执行、不改变状态，意外故障或全队都不具备的能力记受阻

判断看性质，不看发生在执行开始前还是执行中：

- **未执行**（`not-executed`）：所选环境暂时不具备，补齐、换一台机器或换一个环境就能执行。场景用到的服务本机未搭建或被人停着；场景起点要求某个依赖故障而所选环境不能停启服务（看板只停启环境“本机”的服务，finding 写“所选环境 <名称> 不能停启服务”，cause: environment）；缺少入口声明的凭据变量（finding 只写变量名）；等人处理的事，即真实用户本人的账号或未声明账号的登录、只发到使用者本人设备的验证码、浏览器自己弹出的权限请求、身份使用次数到上限，同时登记待人处理。未执行不登记结果，场景状态不变，留在待执行范围；运行摘要记下谁、什么时候、缺什么，场景详情与报告显示当前指纹上最近一次，内网照常遮蔽变量名。
- **受阻**（`blocked`）：意外故障或全队都不具备的能力。服务或浏览器异常退出（附日志末尾并登记待人处理；执行中发现服务退出时，执行者不回头复核起点，照常经入口做完场景余下的步骤，finding 写受影响那一步上看到的现象，见 ACC-03-N01）；前置数据准备失败、证据丢失、运行作废；`browser may not be secure`；入口或观察能力还没建设（标准第 7 节的入口缺口）；需要停外部共享中间件或不可停服务的故障场景。
- 修好缺陷后的复验是一次普通执行，口径相同：所选环境暂时不具备时记未执行，场景照旧留在待执行范围。

这条口径写在标准第 1 节、提示词 run.md、`run prepare` 的 brief.md（不是 `本机` 的环境另有“环境”一节写明不能停启服务）与 sop-board 技能（references/run.md、references/web.md）里；改口径时一并改这几处。浏览器不可用（ego 没有应答）记受阻；ego 把任务空间交给使用者后，等待使用者处理浏览器权限请求等事项时记未执行。

遇到站点的连接验证页，按[账号决策](../decisions/2026-11-11-declared-test-accounts.md)放慢操作、等待后重开目标页，恢复后继续执行。不要仅因出现验证页就记未执行或登记待人处理。多次等待重开后仍停在验证页时，写明各次时刻与页面内容，按上面的性质划分裁决。

## 依据

使用者 2026-11-12 决定（见 decisions/2026-11-12-environment-by-product.md）：原来缺凭据变量、等人处理、环境缺失都记受阻，受阻会改变状态、进入失败与受阻队列，把“这台机器暂时没准备好”说成了产品或环境故障；本机没搭的服务也被当作入口缺口。看板不能启停的环境（测试、生产）里要求依赖故障的场景同理记未执行，换到声明了可停服务的本机环境就能执行（使用者 2026-12-01，已定决策 33）。

分支 docs/design-into-tw 复验第 8 批（2026-12-08）：库存在下单前退出，执行者回头再查库存、记了受阻就停下，没有下单；ACC-03-N01 要求 finding 写下单入口上的现象，于是在 run.md 写明照常做完余下的步骤。

## 放弃过的做法
- 修复复验（`run prepare --fix`）须完整执行，不接受未执行，准备时有问题场景会被排除就拒绝
  放弃原因：看板不再记录修复，修好后再执行一次场景，执行结果就是结论（使用者决定，2026-12-01，已定决策 33）
  重新考虑的条件：看板重新负责缺陷从提出到关闭
  来源：本条目 2026-11-26 版本、decisions/2026-12-01-fix-and-guard-reduced-to-facts.md
  关键词：--fix、修复复验、fix close、fix-*
