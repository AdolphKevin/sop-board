# 沉淀 #$work：把独立通过的场景写成守护测试

工作目录：$directory（检出 $checkout）

按 regression-distill 技能执行：$skill。材料：

- scenarios.yaml：要沉淀的场景原文。测试断言只取自这里的 expected 与 forbidden_effects。
- acceptance.json：每个场景独立真实入口通过的结果编号与运行目录。Web 场景的运行目录里有经看板操作的记录：steps.jsonl（每一步的命令、地址与所属场景）与 steps/ 下的页面结构（.txt）和截图，可作为写浏览器层测试时的操作参考。
- repos.json：本检出各仓库的目录。测试写在这些仓库里，留作未提交改动，由开发者审核提交。
- 守护索引：$index（只读，submit 负责合并）。

## 要求

1. 每条 expected 与 forbidden_effects 都要有测试覆盖，选能观察到该结果的最低成本层（unit / api / component / browser）。只覆盖部分预期的场景不要写进 guard.json。起点要求某个依赖不可用的场景，测试写在单元、接口或组件层，用替身模拟依赖不可用，不停真实服务、不运行 `sop-board env stop`；写不出这样的测试时不写进 guard.json，在交回时写明原因。
2. 只改测试、夹具与测试启动脚本，不改产品代码与场景文件。测试运行时的输出（报告、截图、缓存）写到仓库外或已被忽略的目录：retest 要求运行前后产品快照不变。
3. 本机实际运行，确认声明的测试名出现在执行清单中且通过。再做一次检出能力核对：在独立临时副本里受控改错，或复现已知缺陷，确认失败的是对应业务断言。把改错的差异、命令与失败输出存进一个文件，作为 detection 证据。
4. 在工作目录写 guard.json：

```json
{
  "commands": {"unit": {"repo": "app", "cwd": ".", "argv": ["uv", "run", "pytest", "-q", "--junitxml={junit}"], "timeout": 900}},
  "guards": {
    "<文件>#<场景编号>": {
      "acceptance": {"result": <acceptance.json 中的结果编号>},
      "tests": [{"id": "t1", "repo": "app", "path": "tests/test_x.py", "name": "tests/test_x.py::test_y", "layer": "unit", "command": "unit"}],
      "coverage": {"expected": [{"index": 0, "text": "<原文>", "tests": ["t1"]}], "forbidden_effects": [{"index": 0, "text": "<原文>", "tests": ["t1"]}]},
      "detection": {"method": "mutation", "assertion": "<改错后失败的断言>", "evidence": "detection-<场景>.txt"}
    }
  }
}
```

- 命令只用 argv，不经 shell；`{junit}` 由运行器替换为 junit 输出路径。命令必须输出 junit。命令（`cwd`、`argv`、`env`）与测试文件随仓库提交，路径都写仓库内相对路径，不写本机绝对路径。
- 浏览器层测试用产品仓库自己的 Playwright（或已有的浏览器测试工具）启动自己的浏览器，不用看板的身份浏览器；命令写 `"environment": true`，运行前看板确保本检出的环境在运行并注入入口地址变量。登录用入口声明的测试账号凭据变量，由测试自己完成；只有真人才能登录的账号，这一层写不了守护。spec 放在仓库 spec 库的子目录，只经同目录的 `./fixtures.mjs`、`./library.mjs` 导入；验收不产出 spec，首次沉淀没有保真基线，按场景原文写断言。改写已在 git HEAD 中的 spec 的断言时，在该守护的 ledger 里逐条写 `{"assertion_id", "kind": "rewrite", "reason"}`（见技能 references/report.md 的 commands）。

5. 运行 `sop-board distill submit`。当前状态须为通过；状态不是通过时返回 `distill-not-passing` 并写明当前状态，回到通过后再登记。它会核对 acceptance、覆盖与检出能力证据，实际运行一次命令，全部合格后才写进守护索引。被拒时按输出修正后再提交。不要提交 git。
