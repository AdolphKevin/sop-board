---
title: "引用用“……”省略了中间时，只看原来那一处还在不在；同样的字别处还有，不能当作没改"
scope: ["self:src/sop_board/quotes.py", "self:src/sop_board/sources.py"]
source: ["实现 Notion 资料时用演示文档核对（2026-12-24）：表格里“退款金额”改了上限，规则没有被点名", "self:.tw/decisions/2026-12-23-sop-rules-quote-sources.md"]
verified: {"self": {"commit": "68eed683b82cd524d55cba0e160bff52930453dd", "date": "2026-12-24"}}
guards: ["self:docs/sop/rules.yaml#RUL-08-P05"]
tags: ["资料", "引用原文", "省略号", "表格", "资料变了", "漏报", "spread", "together", "sop submit"]
related: ["decisions/2026-12-23-sop-rules-quote-sources.md", "decisions/2026-12-24-notion-documents-as-sources.md", "lessons/2026-12-23-look-quotes-up-instead-of-inferring-from-record.md"]
---
# 引用用“……”省略了中间时，只看原来那一处还在不在；同样的字别处还有，不能当作没改

规则引用“退款金额……不超过实付金额”，文档把这一行改成了“不超过实付金额的 50%”。文档另一处还写着“换货补差价不超过实付金额”，逐段去找时两段都还在，于是没有点名这条规则，只列进“资料另有改动”。Git 资料同样漏。

现在省略号两边原来在同一行（一段话、表格的一行）里的，合起来只看那一行（`quotes.Text.together`）；不在同一行的，只看按先后连得起来的那几处（`chains`）。引用的话本身就在几处出现的（一字不差的也算几处），看不出改的是哪一处，登记时提醒把前后的字多抄一点（`source_check.spread`）。

## 发现方法

核对“改了会不会点名”时，让同样的字在文档别处也出现一次。只有一处的样例查不出这类漏报。
