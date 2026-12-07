---
title: "删除浏览器层守护与规范库，沉淀只在单元、接口、组件三层里选"
scope: ["self:src/sop_board/guards.py", "self:src/sop_board/entries.py", "self:src/sop_board/web.py", "self:src/sop_board/prompts/distill.md", "self:src/sop_board/skills/regression-distill/**"]
source: ["使用者决定（2026-11-26，原已定决策 32）", "self:docs/reference.md"]
status: "accepted"
tags: ["已定决策 32", "决策 32", "浏览器层守护", "规范库", "spec_library", "specs check", "保真检查", "fidelity", "Trace Viewer", "Playwright", "spec", "atlas.path", "交互地图", "沉淀层"]
related: ["decisions/2026-11-26-ego-identity-browser.md", "decisions/2026-11-23-board-operated-browser-and-product-notes.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "lessons/2026-11-13-real-session-preconditions.md"]
---
# 删除浏览器层守护与规范库，沉淀只在单元、接口、组件三层里选

背景：身份浏览器换成 ego 后（decisions/2026-11-26-ego-identity-browser.md），验收经 `browser do` 运行 ego 脚本，不再产出 Playwright spec。回归测试应使用固定数据、不依赖真实第三方账号；cw2 的验收按场景改账号数据，从没产出可重放的 spec，浏览器层守护为 0，也从没声明过规范库，它的回归测试是带固定数据的数据库与接口测试、组件测试和 Python 测试。

决定（使用者 2026-11-26）：Playwright 在 Flow Board 里不再有任何角色。

- 删除守护层 `browser` 与 spec 保真检查，沉淀只在单元、接口、组件三层里选。预期只能穿过真实浏览器与服务观察、三层都写不出时不沉淀，留给真实入口复核。
- 删除入口字段 `spec_library`、`specs check` 命令与保真分析脚本。
- 删除 Trace Viewer 支持：证据下载不再为 trace.playwright.dev 发跨域头，工作台把 `.zip` 显示为下载链接。
- 交互地图原来放在规范库目录下，改为入口 `atlas` 的必填 `path`（`<仓库别名>:<仓内目录>`，须是已登记仓库内的普通目录，不能是仓库根）。交互地图于 2026-12-07 整体删除，见 decisions/2026-12-07-board-shows-conclusions-and-human-work.md。
- 以后某个产品要浏览器级回归，由产品仓库自己加 Playwright，届时再加回这一层。

细则见 regression-distill 技能的分层说明。

## 备选

- 保留浏览器层守护与规范库作为暂不使用的入口：使用者拒绝，见“放弃过的做法”。

## 后果

- 配置里还写着 `spec_library` 的入口不合格。
- 只能在真实浏览器里观察的预期没有守护测试，靠真实入口复核。

## 放弃过的做法

- 运行阶段写 Playwright spec、经 `playwright convert` 登记结果，首次沉淀以运行目录里的 spec 为基线
  放弃原因：运行阶段改为经看板操作；ego 下无法用 Playwright 连接身份浏览器
  重新考虑的条件：无
  来源：decisions/2026-11-23-board-operated-browser-and-product-notes.md；lessons/2026-11-13-real-session-preconditions.md
  关键词：spec、playwright convert、首次沉淀基线
- 保留浏览器层守护与规范库作为暂不使用的入口（守护层 `browser`、`spec_library`、`specs check`、保真检查都留着）
  放弃原因：使用者 2026-11-26 拒绝；cw2 从没用过，留着要一直维护保真脚本与它对 `@playwright/test` 的依赖，还让沉淀会话以为有这层可选
  重新考虑的条件：有产品在自己仓库建好带固定数据的 Playwright 测试，需要沉淀到浏览器层
  来源：使用者决定（2026-11-26）
  关键词：浏览器层守护、规范库、spec_library、specs check、保真检查、fidelity、Trace Viewer
- 守护命令用 `browser` 字段与 `{playwright}` 占位符，后改为布尔的 `environment`，由看板先拉起本检出环境再运行守护
  放弃原因：看板不再运行守护，测试由项目自己的 CI 运行；守护索引不再有命令
  重新考虑的条件：无
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：environment 字段、守护命令、commands、{playwright}、retest
