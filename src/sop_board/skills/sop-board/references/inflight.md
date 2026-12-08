# 别处在改的规则与场景

看板把每个检出相对线上分支（config.yaml 的 `scenarios.online_branch`）进行中的改动自动登记到业务记录库：这个分支改过或新增的 SOP 规则与场景，连内容，没提交的也算；随 `status` 与工作台刷新。线上分支上的内容是确认过的业务，它自己不算在改；本检出与线上不同，是本分支在重新校对这条口径。别处指别的机器，或本机别的检出；内容与本检出相同的不算别处在改。`note` 有内容时没有可比的线上内容（没有声明线上分支，或这次读不到）：把它原样告诉使用者。

## 动笔前

写 SOP、生成草稿、合并用例之前运行 `sop-board inflight list [--branch <分支>] [--kind rule|scenario]`（`sop prepare` 与 `merge prepare` 把同样的内容连原文放进材料的 inflight.json）：

- `changes`：别处的每一处改动。`kind`（rule、scenario）、`target`（规则引用 `<SOP 文件>.md#R<n>` 或场景编号）、`change`（新增、改动）、机器、检出、分支与改的人。`here` 为 false 的是本检出还没有的编号：新规则与新场景的编号避开它们。
- `both`：两边都改了的规则与场景。
- `theirs_rule`：别处改了规则，本检出在这条规则下新增或改过场景。`mine_rule`：本检出改了规则，别处在这条规则下新增或改过场景。

要改的规则或场景在 `changes` 里时，运行 `sop-board inflight show <场景编号>` 或 `sop-board inflight show <SOP 文件>.md#R<n>`，得到 `online`（线上分支上的那一版，`source` 是分支与提交）、`mine`（本检出的改动）与 `others`（别处各版）。把对方的分支、改的人与对方那版内容告诉使用者，由使用者定口径后再改。

`status --json` 的 `inflight` 是同一份概要；`both`、`theirs_rule`、`mine_rule` 有内容时在报告状态时一并说明。

## 合并分支前

`sop-board inflight conflicts [--branch <对方分支>]`：

- `both` 的每一项给出三版：`online`、`mine`、`others`。逐项把三版的差别告诉使用者，取得决定：取哪一版，或怎样合成一版。
- `theirs_rule` 与 `mine_rule`：规则变了，列出的场景按使用者定下的规则那版逐条核对预期。

合并后，内容等于某一方那版的场景沿用那一版已有的结论；内容是新的场景显示未执行，经真实入口执行。完成的标志：`sop-board inflight conflicts` 的 `both`、`theirs_rule`、`mine_rule` 都为空，或剩下的每一项都有使用者的决定。
