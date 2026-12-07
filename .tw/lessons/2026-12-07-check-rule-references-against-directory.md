---
title: "规则引用按场景目录里实有的 SOP 与编号核对，写法对不等于指对"
scope: ["self:src/sop_board/sop_rules.py", "self:src/sop_board/authoring.py"]
source: ["使用者发现（2026-12-07）"]
tags: ["规则引用", "sop submit", "文件名", "校验"]
verified: {"self": {"commit": "d0f2923d3c14a5fa0db704c1f66db1e1e8d0daf0", "date": "2026-12-07"}}
related: ["rules/rule-references-and-merge-placement.md", "lessons/2026-12-05-check-new-validation-against-connected-product.md"]
---
# 规则引用按场景目录里实有的 SOP 与编号核对，写法对不等于指对

现象：SOP 正文写“旧口径已由品牌团队与权限关系-20261124.md#R2 取代”，看板认成文件“旧口径已由品牌团队与权限关系-20261124.md”，`sop submit` 照样通过；写一个不存在的编号（`#R99`）或不存在的文件也通过。认错的引用随规则的 `cites` 登记进业务记录库（inflight）。
根因：接入产品的 SOP 文件名是中文，`sop_rules.REF` 的文件名必须允许中文，文件名从哪里开始只能靠空白与标点分，紧跟在前面的中文一路被算进去；而 `sop_check` 只查标题、重复编号、散文写法与确认记录，从不拿解析出的引用和场景目录比对。散文写法检查先用 `REF.sub` 去掉固定写法再查，连带吞进去的前缀一起去掉，也报不出来。
修复与防护：`sop_rules.broken_cites` 列出场景目录的文件名、只读被引用的那几份 SOP，核对每个固定写法的引用指向存在的 SOP 与「业务规则」里的编号；`sop_check` 把不存在的逐条报出，前面的字被算进文件名时给出本来的写法，编号不存在时列出那份 SOP 现有的规则。写作提示要求正文里的引用用反引号括起。核对在命令里完成，不花会话的 token。
发现方法：在接入产品的一份 SOP 的规则正文里分别加入紧跟中文的引用、不存在的编号与不存在的文件，直接调用 `sop_check`，看新增的问题条数与解析出的 `cites`。
适用条件：从自由文本里按写法解析出指向别处的标识（规则引用、文件名、编号）并据此登记或比较时。
