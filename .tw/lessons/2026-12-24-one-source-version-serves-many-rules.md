---
title: "一份资料的登记版本由好几条规则共用：为一条规则换掉它之前，先想没动的规则还能不能比"
scope: ["self:src/sop_board/sources.py", "self:src/sop_board/notion_pages.py"]
source: ["独立代码审查 Notion 资料的实现（2026-12-24）：四种漏报与误报都出在这里", "self:.tw/decisions/2026-12-24-notion-documents-as-sources.md"]
verified: {"self": {"commit": "68eed683b82cd524d55cba0e160bff52930453dd", "date": "2026-12-24"}}
guards: ["self:docs/sop/rules.yaml#RUL-08-P05", "self:docs/sop/rules.yaml#RUL-08-N01"]
tags: ["资料", "确认记录", "登记的版本", "Notion", "上线后不再比", "没有读全", "没有核对出处", "合并分支", "漏报", "误报", "资料还没写上", "没有核对资料"]
related: ["decisions/2026-12-24-notion-documents-as-sources.md", "lessons/2026-12-24-prepared-version-counts-once.md", "lessons/2026-12-23-look-quotes-up-instead-of-inferring-from-record.md"]
---
# 一份资料的登记版本由好几条规则共用：为一条规则换掉它之前，先想没动的规则还能不能比

确认记录里一份资料只记一个版本，核对却是逐条规则做的。改了一条规则、重新登记，这个版本就换新，同一份资料的其余规则也跟着换了比较的底。四种情况出过错：

- 已随上线带上线、没有动过的规则，引用的话只在旧版里有，被说成“资料还没写上”。这样的规则到以前取到过的各版里找（`Places.wrote`）。
- 新的一版没有读全，没动的规则引用的话正好在没读到的地方，被记成“没有核对资料”，之后真的改了也不再指出。先看是不是以前读得更全的一版里有（`Places.hidden`）。
- 资料仓库读不到、这次没有核对，准备时的新版照样写进了确认记录，别的规则跟没跟上就看不出来了。没有核对时留着原来的版本。
- 合并分支后同一个页面留着两行，只看其中一行就认定整页不用再比，漏掉另一行里没上线的规则。同一份资料的几行合起来看（`shipped_part`）。

## 发现方法

样例里让两条规则引用同一份资料，只改其中一条、重新登记，再看另一条说了什么；然后改另一条引用的那句，看指不指得出来。只有一条规则的样例查不出这一类。
