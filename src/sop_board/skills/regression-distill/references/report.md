# guard.json 契约

UTF-8 JSON（或 YAML），放在 `sop-board distill prepare` 给出的工作目录。`sop-board distill submit` 读取、核对后，把条目写进产品仓库 `<场景目录>/regression.yaml`，留作未提交改动；不运行测试。

```json
{
  "guards": {
    "refund#R2-P01": {
      "tests": [
        {"repo": "app", "path": "tests/test_refund.py", "name": "tests/test_refund.py::test_refund_paid_amount"},
        {"repo": "app", "path": "tests/test_refund.py", "name": "tests/test_refund.py::test_refund_not_over_paid"}
      ]
    }
  }
}
```

- 只接受 `guards` → 场景键 → `tests`；每个测试只有 `repo`、`path`、`name`。多写字段返回 `report-invalid`。
- 键是场景键 `<文件>#<场景编号>`。一个场景只在全部 expected 与 forbidden_effects 都有测试覆盖、并证明测试能抓住问题后才写进来。
- `repo`：已登记的仓库别名（`sop-board checkout show` 的 `branches` 列出本检出的别名）。`path`：仓库内相对路径，指向本检出里的普通文件。`name`：项目测试运行器里的测试名（pytest 可写 `文件::函数`，unittest 写 `模块.类.方法`）。
- submit 核对：场景在这次沉淀的准备范围内（否则 `distill-invalid`，写明“不在沉淀 #N 的准备范围内”；可以只交回范围的一部分）；场景内容与准备时相同（否则 `distill-changed`，从报告里去掉这些场景再提交其余的）；场景当前状态为通过（否则 `distill-not-passing`）；当前内容上有经真实入口的独立通过（否则 `not-distillable`）；每个测试的仓库已登记、文件存在且是普通文件（否则 `distill-invalid`，逐条写明“仓库没有登记”“测试文件不存在”“不是普通文件”）。任何一条被拒，regression.yaml 与测试文件都不改。
- 写入的条目是 `{fingerprint: <准备时的场景指纹，即当前指纹>, tests: [...]}`；同一场景已有的条目整条替换，这次沉淀随之结束。看板之后显示“已沉淀”与测试位置；场景内容再改，条目照旧留着并标“测试对应旧内容”。
