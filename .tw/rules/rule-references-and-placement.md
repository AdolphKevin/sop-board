---
title: "规则引用写成固定形式；场景按规则归位到已有文件与功能区，不为需求、批次或缺陷开文件"
scope: ["self:src/sop_board/sop_rules.py", "self:src/sop_board/authoring.py", "self:src/sop_board/prompts/draft.md", "self:src/sop_board/prompts/author-sop.md", "self:src/sop_board/skills/sop-board/references/scenarios.md", "self:docs/sop-guide.md"]
source: ["使用者决定（2026-12-04，已定决策 35）", "使用者决定（2026-12-07）", "使用者决定（2026-12-28）", "self:docs/reference.md"]
verified: {"self": {"commit": "d6640284d6fe964a9c2c75318fd79ff9679da2a4", "date": "2026-12-28"}}
tags: ["规则引用", "规则编号", "交叉引用", "refs", "合并用例", "用例去处", "cases.json", "归位", "功能区", "节点", "缺陷回归补充", "每天一个文件", "新建文件", "placement-invalid", "places.json", "metadata.sources", "裁决", "sop submit", "draft submit"]
related: ["decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "decisions/2026-12-28-one-path-for-writing-scenarios.md", "rules/scenario-check-before-run.md", "rules/sop-multiple-submissions.md", "rules/inflight-changes-across-checkouts.md", "rules/scenario-identity-by-id.md"]
---
# 规则引用写成固定形式；场景按规则归位到已有文件与功能区，不为需求、批次或缺陷开文件

规则编号是口径的锚点。引用一条 SOP 规则一律写成 `<SOP 文件>.md#R<n>`（如 `refund.md#R3`），场景的 `refs` 与 SOP 正文相同，一条规则写一个。规则只认「业务规则」一节里标题以 `R<n>` 开头的小节；别的章节按规则编号起的小标题（如“R6 的依据”）与规则正文里同编号的小标题（如“R33 补充”）不是另一条规则。规则编号在一份 SOP 里不重复，新规则接着往后排，已有编号不改、不复用，删掉的编号作废。`sop submit` 拒绝重复的规则编号与散文写法的规则引用（“《某文件》R3”“R4～R6”“主 SOP R35”，`sop_rules.LOOSE`），返回 `sop-invalid` 并写明所在的规则与原文；也拒绝指向场景目录里不存在的 SOP 或规则编号的固定写法引用，写明哪条规则里的哪个引用，编号不存在时列出那份 SOP 现有的规则。核对只列场景目录的文件名、只读被引用的那几份 SOP，在命令里完成。引用紧跟在中文后面时前面的字会被算进文件名（“旧口径已由x.md#R2”认成文件“旧口径已由x.md”），这样的引用同样被拒绝并给出本来的写法；正文里引用用反引号括起。看板只认固定写法：上线记录按它保存规则原文，分支之间按它比较谁改了哪条口径。

写场景时（按 SOP 写、合并用例、补缺陷场景都一样）每条场景归位到它所验证的规则所属的功能区：

- 放进已有的场景文件与已有的节点；没有合适的节点才新建节点，只有现有文件都不覆盖这个业务领域时才新建文件。场景文件按业务领域分，一份大的 SOP 可以分在几个领域文件里（使用者 2026-12-04：一份 SOP 一个文件过大）。`draft prepare` 的 `places.json` 列出每个文件的节点（标题、场景数、其中场景引用的规则）与每份 SOP 的规则。
- 文件里没有任何老场景（rules/scenario-check-before-run.md）就是新文件。新文件引用的 SOP 都已有老场景在别的文件里时，`draft submit` 拒绝（`placement-invalid`），写明应放进哪些文件；绕过命令写进去的场景停在待核对，不能执行。确实要拆出新的领域文件，先把已有场景挪过去。已有文件之间放得对不对不判断，`draft submit` 列出 `new_nodes` 与 `moved` 由会话转述。
- 新场景的 `refs` 至少引用一条存在的规则，可以另写缺陷链接，不写用例编号。批次、日期与缺陷单号不进文件名、节点编号与 `metadata.sources`。
- 合并用例时每条用例的去处写进工作目录的 `cases.json`：写进或改了哪条场景、已有哪条覆盖、归项目自己的测试、不采纳；后三种写明说明。缺一条就不能提交，提交后显示在收件箱条目上。
- 写场景时得到的口径裁决写进对应 SOP 的规则并重新 `sop submit`，场景只引用规则。

## 依据

使用者决定（2026-12-04，decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md）。cw2 的 1282 条场景只有 420 条引用了规则，SOP 之间的交叉引用是散文，看板读不出来；“架构升级”一个需求占 16 个文件，其中 12 个缺陷回归补充是每天合并用例时新建的，文件头堆了 118 条来源与裁决说明。

使用者决定（2026-12-07）：`sop submit` 拒绝指向不存在的规则的引用。此前写法对就通过，紧跟中文的引用被认成另一个文件名、`#R99` 这样不存在的编号都能提交，认错的引用随规则登记进业务记录库。

使用者决定（2026-12-28，decisions/2026-12-28-one-path-for-writing-scenarios.md）：归位从提交后列出差异改为命令拒绝。只列出不阻止时，cw2 一个需求又拆出 4 个分批文件。按单条规则判断会误报已有的大文件，所以只对新文件、按 SOP 判断。
