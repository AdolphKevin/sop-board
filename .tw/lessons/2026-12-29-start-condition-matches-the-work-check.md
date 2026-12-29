---
title: "看板自动启动一项工作的条件，要和这项工作自己开头的检查用同一个范围，否则会反复启动又被拒"
scope: ["self:src/sop_board/review.py", "self:src/sop_board/drafts.py", "self:src/sop_board/launcher.py"]
source: ["cw2 的启动记录 #581～#585（2026-12-29）：同一份说明 2 分钟内启动 5 次，次次被 draft-not-ready 拒绝"]
verified: {"self": {"commit": "cb078bf364c12cb88c182ad0cb3aeadb2a748c7d", "date": "2026-12-29"}}
guards: ["self:docs/sop/rules.yaml#RUL-02-P07"]
tags: ["自动启动", "写说明", "draft guide", "draft-not-ready", "ready", "next_action", "批注", "反复启动", "归哪份 SOP"]
related: ["rules/scenario-check-before-run.md", "decisions/2026-12-28-board-prepares-the-review.md"]
---
# 看板自动启动一项工作的条件，要和这项工作自己开头的检查用同一个范围，否则会反复启动又被拒

看板判断一份说明能不能写，看的是归这份 SOP 的场景（`review.next_action`）；会话一开始运行的 `draft guide` 看的却是引用了这份 SOP 的全部场景。一条归别的 SOP 的场景顺带引用了它的规则、自己还有批注没处理，看板就启动会话，会话被拒后退出，看板再启动，直到用完次数。

现在 `drafts.ready` 只看归这份 SOP 的场景，和看板同一个范围。用完次数的，处理完批注也不会再自动做，要使用者把说明页给的 prompt 交给自己的 AI，所以这类不一致的代价不只是几次白跑。

同一天又查出范围不一致的另一面：`groups` 只收待核对的场景和本机改过的场景，场景一核对完就不算在里面，后面该写的说明没有人写，SOP 从说明页上消失。现在核对过、还没有说明写到的新场景也收；说明写好还没核对过的一直留着。已有说明写到的不收，否则合并了别的分支之后，看板会把人家写好的说明再写一遍。

## 发现方法

拿有几份 SOP 互相引用的真实分支，对每份 SOP 同时算两边的结论：看板会自动启动的，开头的检查必须放行。只有一份 SOP 的演示项目查不出来。再让每一步都做成一次，看页面在两步之间还列不列着这份 SOP。改完用新旧两版对真实分支各算一次状态，多出来的自动启动就是范围放宽过头。
