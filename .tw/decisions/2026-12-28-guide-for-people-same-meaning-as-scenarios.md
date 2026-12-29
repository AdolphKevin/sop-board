---
title: "给想看细节的人另写一份图文说明，场景只写给 AI；每行连着场景，由另一个会话逐行核对是同一个意思，任何一样变了就重新核对"
scope: ["self:src/sop_board/explain.py", "self:src/sop_board/review.py", "self:src/sop_board/drafts.py", "self:src/sop_board/pages.py", "self:src/sop_board/web.py", "self:src/sop_board/store.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/assets/board.css", "self:src/sop_board/assets/vendor/archify/**", "self:src/sop_board/prompts/guide.md", "self:src/sop_board/prompts/check-guide.md", "self:src/sop_board/prompts/draft.md", "self:src/sop_board/skills/sop-board/references/scenarios.md", "self:docs/reference.md", "self:docs/sop-guide.md"]
source: ["使用者要求（2026-12-28）：当前的审阅还是不适合人看，借鉴 archify 图文说明的表达方式", "使用者决定（2026-12-28）：不依赖 archify，把图文说明的写法集成进来；说明单独给人看，给 Agent 看的内容另外设计，两份的含义必须一样，不能做阴阳合约；原来的页面直接换掉", "使用者决定（2026-12-29）：不再单独请他同意场景"]
status: "accepted"
tags: ["说明页", "图文说明", "说明", "给人看", "给 Agent 看", "阴阳合约", "同一个意思", "核对说明", "怎么验", "archify", "explainer", "mermaid", "draft guide", "draft publish", "draft check", "guides", "guide_checks", "格式 16"]
related: ["decisions/2026-12-29-people-decide-three-kinds-of-things.md", "decisions/2026-12-28-one-path-for-writing-scenarios.md", "rules/scenario-check-before-run.md", "decisions/2026-12-15-scenarios-discriminate-right-from-wrong.md"]
---
# 给想看细节的人另写一份图文说明，场景只写给 AI；每行连着场景，由另一个会话逐行核对是同一个意思，任何一样变了就重新核对

## 背景

场景正文写给执行的 AI，人读不下去；改成按规则列场景标题之后，使用者看了仍说不适合人看。同一份内容要同时让 AI 照着执行、让人两三分钟看懂，做不到，只能写两份。写两份就有新的风险：人看的是说明，AI 验收的是场景，说明写得比场景好听时，人就误会了产品验过什么。使用者把它叫作“阴阳合约”。

## 决定（使用者，2026-12-28）

1. **两份内容，各写各的。** 说明写结论、要点、图和“什么情况得到什么结果”的表；场景写到 AI 照着做不会做错、判错为止，不再顾及人好不好读。
2. **说明不能单独存在。** 每一行写明由哪几条场景验证，或属于哪条规则、为什么验证不了。“怎么验”打开的就是场景原文。这次新写或改过的场景缺一条就不能发布。
3. **由没参与编写的会话逐行核对**，问的是“人读完以为的，和 AI 实际验证的，是不是同一件事”：说多了、说少了、说岔了都登记成批注。规则写着、又有场景走到过的，就是有依据；少说了的，写得出读者会因此做错什么才算（2026-12-29）。
4. **核对跟着内容走。** 核对结果绑定这一行的文字、连着的场景指纹和规则条文，任何一样变了就回到没核对。
5. **不采纳要当面写出来。** 编写的会话不改核对指出的不一致时，理由直接显示在那一行下面，不收进折叠区。
6. **没验到的要当面写出来**（使用者，2026-12-28）。规则明写的一件事、没有一条场景走到过的，写进说明的「这次没验到的」，一件事一条，由另一个会话核对有没有漏写。已经走到过、只是没试某种错法的不写，否则它会变成又一份没人看的清单。
7. **页面不放核对记录**（使用者，2026-12-28）。它给看板和 AI 用：判断还差哪一步、只重查改过的句子、不重复提没采纳的意见。人要看的只有自己写过的批注处理得怎样。
8. **说明只供阅读，不挡执行**（使用者，2026-12-29）：不请人看说明、点同意；要使用者定的事不写在说明里，动手前就问，见 decisions/2026-12-29-people-decide-three-kinds-of-things.md。
9. **先核对完场景再写说明**，说明只写一次。
10. **说明存在业务记录库**，每次发布新存一版。它不是产品规则；规则的唯一正文仍是业务 SOP。
11. **按规则列场景标题的旧审阅页直接换掉**，不并存。

写法改编自 Archify 的图文说明（Apache-2.0），许可证随包。保持的行为写在 rules/scenario-check-before-run.md。

## 备选

- 带入 archify 的渲染器：一页要加载 105 个模块，要求使用者另装 Node，产出独立的 1.4 MB 网页，放不进批注、“怎么验”和核对状态。看板已经带着 mermaid。
- 由程序从场景自动生成说明：意思一定相同，但仍是把场景逐条列一遍，没有结论，也不会把几条场景归成一个问题。
- 说明放进产品仓库，和 SOP 并排：它会成为第二份口径，没人维护时和 SOP 矛盾。
- 说明的核对和场景的核对合成一次：核对几乎每次都会补场景，说明要跟着重写，核对也要重来。

## 后果

- 每一轮多启动一次核对会话；写说明和核对说明由看板自动启动，见 decisions/2026-12-28-board-prepares-the-review.md。
- 核对的会话也会看漏，“怎么验”让使用者随时能自己对照。
- 业务记录库升到格式 16，同一产品的各台机器一起升级。
