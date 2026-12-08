# 合并测试用例

## 上传

使用者给出用例文件时：`sop-board inbox add <文件> --kind cases`。格式不合格时把输出列出的字段与位置转告使用者。测试同学也可在看板收件箱上传。`sop-board inbox list`、`sop-board inbox show <编号>` 查看待合并条目。

## 合并

1. `sop-board merge prepare [--inbox <编号> …]`（缺省为全部待合并用例），读输出的 prompt.md 并按其执行：每条用例归位到它所验证的规则所属的文件与功能区节点，直接编辑仓库中的场景、SOP 与用例文件。
2. 按 prompt.md 的“口径”处理，SOP 有冲突或空缺时执行技能的[「停下问使用者」](../SKILL.md#停下问使用者)。测试资料需要补充时，向测试同学提的问题挂在看板“待答复”，告诉使用者本次合并停在这里；答复后 `sop-board answers [--unanswered]` 查看，再次 `merge prepare` 时材料里带有答复。
3. `sop-board merge submit`：校验全部场景文件，通过后输出差异并把收件箱条目标为已合并。不合格时按列出的文件、字段与行号修正后重交。
4. 按 prompt.md 的“提交”把差异逐项转述给使用者。改动是未提交的仓库文件，由开发者审核提交。

使用者决定不合并某条目时：`sop-board inbox reject <编号> --note <理由>`。
