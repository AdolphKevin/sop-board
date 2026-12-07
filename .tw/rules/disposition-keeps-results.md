---
title: "处置控制自动验收范围，场景结论照常推导"
scope: ["self:src/sop_board/dispositions.py", "self:src/sop_board/status.py", "self:src/sop_board/runs.py", "self:src/sop_board/launcher.py", "self:src/sop_board/reports.py", "self:src/sop_board/web.py", "self:src/sop_board/assets/board.js"]
source: ["使用者决定（2026-11-18，原已定决策 30 第一段）", "self:docs/reference.md"]
verified: {"self": {"commit": "8f4a39719c08bd37dc96ec02ed34ef34ec85e319", "date": "2026-12-07"}}
guards: ["self:docs/sop/records.yaml#REC-03-P01", "self:docs/sop/records.yaml#REC-05-P01"]
tags: ["处置", "由人验收", "搁置", "执行范围", "pending", "all", "disposed"]
related: ["decisions/2026-11-18-dispositions-and-records-upgrade.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "rules/scenario-identity-by-id.md", "rules/release-records-and-iteration-scope.md"]
---
# 处置控制自动验收范围，场景结论照常推导

按产品、场景编号、分支登记由人验收或搁置（场景挪到别的文件，处置跟着编号走），只在分支名相同的检出上生效。处置不改变状态：场景结论不分分支，状态照常取当前内容上最新的结论。场景四要素变化后，处置沿用，结论按当前内容推导。人工标注和点名执行照常登记。命令行和本机看板可以设置或撤销，内网页面可以查看。

自动范围 `pending`（未执行、失败、受阻、跳过）、`shipped`（上线遗留，见 rules/release-records-and-iteration-scope.md）与 `all` 跳过本分支有处置的场景，点名时显示处置并继续执行。状态计数、普通队列和报告把本分支的处置场景单列。报告在处置章节写原因与现在的状态，处置场景所引的证据随 `report --zip` 导出。

## 依据

用户决定（2026-11-18）。项目需要明确由谁验收、哪些场景本迭代暂缓，并保留场景当时的验收状态。
