---
title: "给已有文件加整份校验前，先用接入产品的现有文件跑一遍"
scope: ["self:src/sop_board/sop_rules.py", "self:src/sop_board/authoring.py", "self:src/sop_board/scenarios.py"]
source: ["cw2 整理场景文件时发现（2026-12-05）"]
related: ["rules/rule-references-and-merge-placement.md", "decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md"]
verified: {"self": {"commit": "db1e5bd83c749733067e2b6fd9940a9260d3827e", "date": "2026-12-05"}}
tags: ["sop submit", "规则编号重复", "校验", "自检"]
---
# 给已有文件加整份校验前，先用接入产品的现有文件跑一遍

现象：决策 35 第二段让 `sop submit` 拒绝重复的规则编号与散文写法的规则引用。装到 cw2 后拿它的 10 份 SOP 一试，3 份被报“规则编号重复”（共 75 处），其实一处真重复也没有；9 份 SOP 里另有 130 行散文写法的规则引用，每份 SOP 下一次提交前都得先改写。
根因：`sop_rules.rules_in` 把全文里标题以 `R<n>` 开头的小节都当成规则。cw2 的 SOP 在「规则来源与原文摘录」里按规则编号起小标题（“R6 的依据”），规则正文里还有同编号的补充小标题（“R33 补充”），都被算成重复。自检只用了演示项目的 SOP，它没有这两种写法，也没有散文引用；接入产品的现有文件一份都没跑过，所以改写现有 SOP 这一步也没有排进上线步骤。
修复与防护：规则只认「业务规则」一节里的 `R<n>` 小节，规则正文里同编号的小标题算这条规则的一部分。之后凡是给已有文件（场景文件、SOP、守护索引、配置）加整份校验或改格式，装之前先用接入产品检出里的现有文件只读跑一遍新校验，把要改写的文件与条数写进上线步骤。
发现方法：用装好的版本对 cw2 `docs/sop/*.md` 逐份调用 `sop_rules.rules_in`，看返回的重复编号与散文引用行数。
适用条件：新增或收紧对产品仓库里已有文件的校验，或改变这些文件的格式。
