---
title: "看板自动启动一项工作的条件，要和这项工作自己开头的检查用同一个范围，否则会反复启动又被拒"
scope: ["self:src/sop_board/review.py", "self:src/sop_board/drafts.py", "self:src/sop_board/launcher.py"]
source: ["cw2 的启动记录 #581～#585（2026-12-29）：同一份说明 2 分钟内启动 5 次，次次被 draft-not-ready 拒绝"]
verified: {"self": {"commit": "ce104ce705d308288727b25574eae0b276930956", "date": "2026-12-29"}}
guards: ["self:docs/sop/rules.yaml#RUL-02-P07"]
tags: ["自动启动", "写说明", "draft guide", "draft-not-ready", "ready", "next_action", "批注", "反复启动", "归哪份 SOP"]
related: ["rules/scenario-check-before-run.md", "decisions/2026-12-28-board-prepares-the-review.md"]
---
# 看板自动启动一项工作的条件，要和这项工作自己开头的检查用同一个范围，否则会反复启动又被拒

看板判断一份说明能不能写，看的是归这份 SOP 的场景（`review.next_action`）；会话一开始运行的 `draft guide` 看的却是引用了这份 SOP 的全部场景。一条归别的 SOP 的场景顺带引用了它的规则、自己还有批注没处理，看板就启动会话，会话被拒后退出，看板再启动，直到用完次数。

现在 `drafts.ready` 只看归这份 SOP 的场景，和看板同一个范围。用完次数的，处理完批注也不会再自动做，要人点「重试」，所以这类不一致的代价不只是几次白跑。

## 发现方法

拿有几份 SOP 互相引用的真实分支，对每份 SOP 同时算两边的结论：看板会自动启动的，开头的检查必须放行。只有一份 SOP 的演示项目查不出来。
