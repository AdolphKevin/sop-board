# 守护索引与沉淀

守护索引（`<场景目录>/regression.yaml`）回答“这个场景沉淀成了哪些测试”：每条只有场景键、沉淀时的场景指纹与测试位置。测试由开发者审核、由项目自己的 CI 运行；看板不运行测试，代码改动不改变场景状态，代码回归由项目的 CI 发现。

## 查看

- `status --json` 的 `distilled` 列出已沉淀的场景与测试位置，`stale: true` 表示场景内容在沉淀之后改过、测试对应旧内容；`guard_index` 不为 null 时索引不合格，照实转告文件与问题。`scenario show <场景键>` 的 `guard` 是同一条目。
- 待沉淀的场景在 `status --json` 的 `distill_queue`：状态为通过，当前内容上有经真实入口的独立通过，索引里还没有当前内容的条目。测试对应旧内容的场景，新内容独立通过后会重新出现在这里。

## 沉淀

使用者要求沉淀（“待沉淀”“写成回归测试 / 低成本测试”）时进行；执行会话专注执行，测试由沉淀会话写。

1. 按 [regression-distill](../../regression-distill/SKILL.md) 技能执行：`sop-board distill prepare [<场景键> …]`，按 prompt.md 写测试与 guard.json，再 `sop-board distill submit`。prepare 与 submit 都核对当前状态；状态不是通过时返回 `distill-not-passing` 并写明当前状态，回到通过后再准备或登记。
2. submit 交回的是本检出进行中的那个沉淀（`--work` 须正是它）：报告里的场景只能取自准备范围，可以只交回一部分；准备之后内容变了的场景返回 `distill-changed`，从 guard.json 去掉再提交其余的，新内容等本次提交后重新准备；范围里的场景都改了、一条也交不了时，`sop-board distill abandon` 放弃这次沉淀（测试文件与 regression.yaml 不动），之后才能重新 `distill prepare`（进行中的沉淀会挡住新的准备，返回 `distill-prepared`）。submit 另核对状态、独立通过与测试文件，然后写进索引；不运行测试。测试文件与 regression.yaml 留作未提交改动，由开发者审核提交。
