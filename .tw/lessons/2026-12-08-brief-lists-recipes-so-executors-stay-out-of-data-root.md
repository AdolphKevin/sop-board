---
title: "速查卡只说“用配方”不列配方，执行会话就去翻数据根目录找配方"
scope: ["self:src/sop_board/runs.py", "self:src/sop_board/prompts/run.md", "self:docs/reference.md"]
source: ["分支 docs/design-into-tw 复验第 9 批（2026-12-08）", "self:.tw/decisions/2026-11-12-shared-acceptance-records.md"]
verified: {"self": {"commit": "577632969175b5c31fbbc6424d59fc5db2523ac3", "date": "2026-12-08"}}
guards: ["self:docs/sop/guard-index.yaml#GDX-01-N01", "self:docs/sop/guard-index.yaml#GDX-01-P02"]
---
# 速查卡只说“用配方”不列配方，执行会话就去翻数据根目录找配方

复验第 9 批里，看板启动的两个执行会话要准备前置数据。brief.md 只写了“用 sop-board fixtures run <配方>”，没有列出有哪些配方、要什么参数，于是会话自己去找：一个运行了 `ls ~/.sop-board`，另一个对 `~/.sop-board` 做了 `grep -l`。那是使用者自己的数据根目录，里面是别的项目，违背了“不扫描使用者的目录”（decisions/2026-11-12-shared-acceptance-records.md）。

现在 brief.md 的「前置数据」列出本轮环境可用的配方（名称、说明、参数、产生的对象），也写明能否临时写入、能写哪些数据；run.md 写明事实取自运行材料与 sop-board 命令，不直接读数据根目录。执行会话需要的事实，看板应当直接放进运行材料，不要让会话自己去配置文件里找。
