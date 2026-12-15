# 上线登记与迭代范围

上线记录是事实：分支上线时登记一次，记下当时每条已确认场景的那一版与每条 SOP 规则的原文。一次上线“带上线”的是与上一次上线相比新增或改过的场景与规则（第一次上线是全部），上线时的状态条数、上线遗留与 `release:<上线编号>` 都只算这些。它不改变任何场景的状态与历史，只把场景分成两类：

- 已上线：场景现在的内容在某次上线记录里，归到带它上线的那一次。
- 本迭代：其余的场景，新增（编号没上线过）或口径变更（编号上线过别的内容）。

## 登记上线

使用者说某个分支已经上线时：

1. 定下读哪份场景：当前检出就是上线的那份代码时直接登记；已经在别的分支上工作时用 `--ref <上线的那个提交>`（如 `origin/main` 或发版标签，先 `git fetch`），不要切分支，也不要在带着未上线场景的分支上不带 `--ref` 登记，否则那些场景会被记成已上线。不带 `--ref` 时运行 `sop-board status --json`，`invalid_files` 为空才能登记；`counts.draft` 的草稿不进上线记录，告诉使用者有几条。
2. 问清两件事（使用者已经说了的不问）：这次上线的名称；是否整体经人工验收。
3. `sop-board release add <名称> [--ref <上线的那个提交>] [--human-accepted] [--branch <上线的分支>] [--note <说明>]`。上线的分支已合并或删除时用 `--branch` 写它的名字，记下那条分支上登记的处置；给了 `--ref` 而不写 `--branch` 时分支取 ref 去掉 `origin/`。
4. 转述输出：`shipped`（这次带上线的场景条数，其中 `new` 新增、`changed` 口径变更）、`states`（这些场景上线时各状态的条数）、`without_pass`（其中不是通过的条数）与 `rules`（SOP 规则的 `new`、`changed`、`removed`）。`total` 与 `rules.total` 是上线时全部的条数，只作附注，不要把它们当作这次上线的状态转述。

登记错了用 `sop-board release remove <上线编号>`，场景的状态与历史不受影响。`release list` 列出上线记录；`release show <上线编号> [--scenario <场景编号>]` 给出当时的场景与状态、与现在的差别（内容未变、之后改过、已不在场景目录），以及某条场景上线时的那一版内容。

## 上线遗留

已上线、现在的状态不是通过、上线之后也没有新结果的场景是上线遗留：`status --json` 的 `counts.shipped` 与 `shipped_queue`，工作台显示“已上线”。它们不计入 `counts` 的失败、受阻与未执行，不在 `queues` 里，`--scope pending` 也不选它们。报告时单独说“已上线 N 条（上线遗留）”，与 Agent 的通过分开报。

- 使用者要补验：`sop-board run launch --env <环境> --scope shipped`，或按场景编号点名。
- 上线之后有了新结果（执行或人工标注）的场景按新结果算，回到各状态的计数里。

## 只看本迭代

`sop-board status --scope current`、`scenario list --scope current`、`report --scope current` 只列本迭代的场景；`--scope release:<上线编号>` 列现在的内容由那次上线带上线的场景；不写是全部。`status --json` 的 `iteration` 给出本迭代新增、口径变更与已上线各多少条。工作台有上线记录时缺省显示本迭代，左栏“本迭代 / 全部”可切换。
