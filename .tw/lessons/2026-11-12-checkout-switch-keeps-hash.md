---
title: "页面改查询参数时整段重新赋值地址，# 片段放在查询参数之后"
scope: ["self:src/sop_board/assets/board.js"]
source: ["实现工作台左栏调宽与草稿审阅时的浏览器自检（2026-11-12）：在工作台打开草稿文件面板后用检出切换选 wt1"]
verified: {"self": {"commit": "8f4a39719c08bd37dc96ec02ed34ef34ec85e319", "date": "2026-12-07"}}
guards: ["self:docs/sop/records.yaml#REC-01-P01"]
tags: ["检出切换", "分支切换", "goWith", "地址", "location.search", "hash", "分享链接", "工作台"]
---
# 页面改查询参数时整段重新赋值地址，# 片段放在查询参数之后

现象：工作台右栏打开着某个场景（地址带 `#shop#SHOP-W1-P01`）或草稿面板（`#review:draft-b`）时，用左栏的检出切换选 wt1，页面报“检出不存在：wt1#review:draft-b”，左栏为空。

根因：检出切换写的是 `location.search = search + location.hash`。赋给 `location.search` 的 `#` 被编码成 `%23`，片段并进了 `checkout` 参数。只在地址带 `#` 时出现，从概况页切换检出（没有 `#`）一切正常，所以之前的验收没碰到。

修复与防护：用 `location.assign(location.pathname + '?' + search + location.hash)` 整段赋值，切换后仍打开原来的场景或面板。以后凡是改查询参数，都整段重新赋值地址，不往 `location.search` 里拼别的部分。

发现方法：带 `#场景键` 或 `#review:` 面板地址时切换检出，看地址里的 `checkout=` 是否带 `%23`。

适用条件：改动工作台、业务 SOP 页、运行记录页的地址，以及顶栏的分支切换、左栏的筛选与本迭代 / 全部切换时。

## 做对的例子

- 2026-12-07 左栏简化：分支切换移到顶栏，范围改成两段切换，分支、环境收进「筛选」，都经同一个 `goWith(名称, 值)` 整段赋值地址，片段放在查询参数之后。
