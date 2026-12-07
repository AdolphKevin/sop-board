---
title: "规则引用写成固定形式；合并用例按规则归位到已有文件与功能区，不为批次开文件"
scope: ["self:src/sop_board/sop_rules.py", "self:src/sop_board/authoring.py", "self:src/sop_board/prompts/merge.md", "self:src/sop_board/prompts/author-sop.md", "self:src/sop_board/skills/sop-board/references/merge.md", "self:src/sop_board/skills/sop-board/references/draft.md", "self:docs/sop-guide.md"]
source: ["使用者决定（2026-12-04，已定决策 35）", "使用者决定（2026-12-07）", "self:docs/reference.md"]
verified: {"self": {"commit": "d0f2923d3c14a5fa0db704c1f66db1e1e8d0daf0", "date": "2026-12-07"}}
tags: ["规则引用", "规则编号", "交叉引用", "refs", "merge", "合并用例", "归位", "功能区", "节点", "缺陷回归补充", "每天一个文件", "新建文件", "places.json", "metadata.sources", "裁决", "sop submit"]
related: ["decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "rules/sop-multiple-submissions.md", "rules/inflight-changes-across-checkouts.md", "rules/scenario-identity-by-id.md"]
---
# 规则引用写成固定形式；合并用例按规则归位到已有文件与功能区，不为批次开文件
规则编号是口径的锚点。引用一条 SOP 规则一律写成 `<SOP 文件>.md#R<n>`（如 `refund.md#R3`），场景的 `refs` 与 SOP 正文相同，一条规则写一个。规则只认「业务规则」一节里标题以 `R<n>` 开头的小节；别的章节按规则编号起的小标题（如“R6 的依据”）与规则正文里同编号的小标题（如“R33 补充”）不是另一条规则。规则编号在一份 SOP 里不重复，新规则接着往后排，已有编号不改、不复用，删掉的编号作废。`sop submit` 拒绝重复的规则编号与散文写法的规则引用（“《某文件》R3”“R4～R6”“主 SOP R35”，`sop_rules.LOOSE`），返回 `sop-invalid` 并写明所在的规则与原文；也拒绝指向场景目录里不存在的 SOP 或规则编号的固定写法引用，写明哪条规则里的哪个引用，编号不存在时列出那份 SOP 现有的规则。核对只列场景目录的文件名、只读被引用的那几份 SOP，在命令里完成。引用紧跟在中文后面时前面的字会被算进文件名（“旧口径已由x.md#R2”认成文件“旧口径已由x.md”），这样的引用同样被拒绝并给出本来的写法；正文里引用用反引号括起。看板只认固定写法：上线记录按它保存规则原文，分支之间按它比较谁改了哪条口径。

合并用例（`merge`）时每条用例归位到它所验证的规则所属的功能区：

- 放进已有的场景文件与已有的节点；没有合适的节点才新建节点，只有现有文件都不覆盖这个业务领域时才新建文件。场景文件按业务领域分，一份大的 SOP 可以分在几个领域文件里（使用者 2026-12-04：一份 SOP 一个文件过大）。`merge prepare` 的 `places.json` 列出每个文件的节点（标题、场景数、其中场景引用的规则）与每份 SOP 的规则。
- 场景的 `refs` 写两种引用，各占一项：验证哪条规则；来自哪里（`inbox:<编号> <用例编号>`、缺陷链接）。批次、日期与缺陷单号只写在 `refs` 里，文件名、节点编号与 `metadata.sources` 只写业务领域与功能区。
- 合并时得到的口径裁决写进对应 SOP 的规则并重新 `sop submit`，场景只引用规则。
- `merge submit` 的差异列出 `new_files`、`new_nodes`、`moved`、`without_rule` 与 `unknown_rules`，都不阻止提交，由会话逐项转述给使用者。

## 依据

使用者决定（2026-12-04，decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md）。cw2 的 1282 条场景只有 420 条引用了规则，SOP 之间的交叉引用是散文，看板读不出来；“架构升级”一个需求占 16 个文件，其中 12 个缺陷回归补充是每天合并用例时新建的，文件头堆了 118 条来源与裁决说明。

使用者决定（2026-12-07）：`sop submit` 拒绝指向不存在的规则的引用。此前写法对就通过，紧跟中文的引用被认成另一个文件名、`#R99` 这样不存在的编号都能提交，认错的引用随规则登记进业务记录库。
