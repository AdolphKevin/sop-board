---
title: "验收证据是用户看到的内容，问题定位交给项目自己的追踪链路"
scope: ["self:src/sop_board/runs.py", "self:src/sop_board/operate.py", "self:src/sop_board/prompts/run.md", "self:src/sop_board/skills/sop-board/references/run.md", "self:src/sop_board/skills/sop-board/references/web.md", "self:docs/standard.md", "self:docs/sop-guide.md", "self:src/sop_board/authoring.py", "self:examples/demo-shop/app/shop/server.py"]
source: ["使用者决定（2026-12-01）"]
status: "accepted"
verified: {"self": {"commit": "92bca727ff1df44b5595334aa5675e5a783d5ee6", "date": "2026-12-01"}}
tags: ["已定决策 33", "证据", "截图", "原样响应", "actual", "页面结构", "操作记录", "steps.jsonl", "数据库查询", "追踪链路", "trace ID", "请求编号", "根因", "可观察"]
related: ["rules/evidence-user-visible.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "decisions/2026-11-26-ego-identity-browser.md", "decisions/2026-11-23-board-operated-browser-and-product-notes.md"]
---
# 验收证据是用户看到的内容，问题定位交给项目自己的追踪链路

背景见 decisions/2026-12-01-primary-value-environments-and-facts.md：执行者原来要保存数据库前后查询与请求响应、写根因与建议修复范围，页面结构与操作记录也算证据；这些与项目自己的追踪链路和问题定位方式重复（使用者 2026-12-01）。

决定：

- 证据回答“用户看到了什么”，供人复核 AI 的结论：Web 入口是截图；接口、命令行与消息入口是用户或调用方收到的原样响应、输出或消息；再加上执行者在 `actual` 里写的每条预期实际看到了什么。实际执行的通过与失败至少有一份这样的证据。
- 页面结构与操作记录（`steps.jsonl`、`steps/<n>.txt`）是执行者找路的材料，留在运行目录，照常用于启动统计；每条预期不再对应到操作记录。
- 问题定位用项目自己的追踪链路：执行者把页面或响应里能看到的请求编号、trace ID 写进 finding，开发拿它到项目自己的系统里查。数据库前后查询、请求响应抓包、服务日志、根因与建议修复范围都不属于验收证据，标准第 4、5 节删去对执行者的这些要求。
- 场景的预期与禁止副作用只写用户在入口上能观察到的结果；只在数据库里看得到的，归项目自己的测试（`docs/sop-guide.md` 与草稿检查清单）。

登记规则（按入口类型的最低要求、拒绝哪些路径）见 rules/evidence-user-visible.md；演示商城显示请求编号供验收核对。

## 备选
- 保留数据库查询作为证据：只有本机或测试环境有库可查，生产环境里真实用户看不到；查库是开发定位问题的手段，归项目自己的追踪链路。

## 后果
- 现行场景里只在数据库里看得到的预期，由审核方改写成用户可观察的结果，或移交项目自己的测试。
