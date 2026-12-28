---
title: "sop prepare 时取的那一版只用来核对第一次登记，再登记按资料现在的一版"
scope: ["self:src/sop_board/sources.py", "self:src/sop_board/authoring.py"]
source: ["实现 Notion 资料时走 RUL-08-P05 的步骤（2026-12-24）：照提示改好规则直接再登记，报“资料还没写上”；同一次工作里第三次登记，确认记录倒回到最初准备的那一版"]
verified: {"self": {"commit": "68eed683b82cd524d55cba0e160bff52930453dd", "date": "2026-12-24"}}
guards: ["self:docs/sop/rules.yaml#RUL-08-P05"]
tags: ["资料", "sop prepare", "sop submit", "sources.json", "确认记录", "倒回旧版", "资料还没写上"]
related: ["rules/sop-multiple-submissions.md", "decisions/2026-12-23-sop-rules-quote-sources.md", "decisions/2026-12-24-notion-documents-as-sources.md"]
---
# sop prepare 时取的那一版只用来核对第一次登记，再登记按资料现在的一版

一次编写工作里可以登记好几次。原来每次登记都拿准备时固定的那一版来核对，又把它写回确认记录：

- 登记之后资料改了，照提示里的新一句改好规则、直接再登记，会说资料里找不到这句话。
- 确认记录已经换成新的一版，再登记一次又倒回准备时的旧版，已经处理完的提示重新出现。

准备时的一版要固定，是因为会话读的就是它：资料在准备和登记之间又改了，不能当作会话已经看过。登记过一次，这个作用就用完了，之后它和别的登记过的资料一样，按现在的一版核对（`sources.register` 的 `again`）。

## 发现方法

照“登记、资料改了、按提示改规则、不重新准备就登记”的顺序连做两轮，看确认记录里的版本有没有往回走。
