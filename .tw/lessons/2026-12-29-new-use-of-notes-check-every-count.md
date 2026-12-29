---
title: "给批注加一种新用途时，先找出每一处数“没处理的批注”的代码，逐处定它算不算，再看登记之后的真实页面"
scope: ["self:src/sop_board/review.py", "self:src/sop_board/choices.py", "self:src/sop_board/source_review.py", "self:src/sop_board/drafts.py", "self:src/sop_board/pages.py"]
source: ["使用者反馈（2026-12-29）：说明里的内容审核确认过，怎么就没了呢", "cw2 启动记录 #633（2026-12-29）：登记 21 处资料意见，两份说明不再显示，23 条新场景退回待核对"]
verified: {"self": {"commit": "40fcb2de02da934b3024cca0f3d6270b685d5a1d", "date": "2026-12-29"}}
guards: ["self:docs/sop/rules.yaml#RUL-02-P08"]
tags: ["批注", "没处理的批注", "说明不见了", "待核对", "拿资料核对", "annotations", "sourced", "open_notes", "assess", "数字变了", "上线前看页面"]
related: ["rules/scenario-check-before-run.md", "rules/rules-checked-against-sources.md", "decisions/2026-12-28-guide-for-people-same-meaning-as-scenarios.md"]
---
# 给批注加一种新用途时，先找出每一处数“没处理的批注”的代码，逐处定它算不算，再看登记之后的真实页面

拿资料核对规则把意见存成规则上的批注。它的决定写着不挡编写和验收，但执行条件、说明页和 `draft wait` 早就把任何没处理的批注当成要先处理的事。装上当天第一次运行，使用者看过的两份说明从页面上消失，23 条新场景不能执行，页面还让他去说一句和这件事无关的话。

根因是只写了新批注怎么登记、怎么改，没有逐处看旧代码怎样数批注。现在 `choices.sourced` 一处判断是不是这一类，`review.waiting` 和 `GuideIndex.open_notes` 两处计数都排除它。

装之前看过核对前和核对中的页面，没有看登记了意见之后的。装完看到待核对的条数从 0 变成 23，以为是写场景的会话在改，没有查。

## 发现方法

- 搜 `status='open'` 和 `open_notes`，列出每一处用它决定什么。
- 用真实分支的数据各算一次登记前后的 `review.show`，对比能打开的说明、可执行数和待核对数。
- 装完之后数字变了，又说不出是谁改的，先查清再报告完成。
