---
title: "实现后修订现行场景时，列出比参考手册多出的要求并先实现再交验收"
scope: ["self:docs/sop/**", "self:docs/reference.md", "self:src/sop_board/**"]
source: ["使用者确认（2026-12-08，独立验收第 1–9 批返工）", "self:docs/sop/records.yaml", "self:docs/sop/rules.yaml"]
verified: {"self": {"commit": "fc6acfe35b0773f180a695438b1433a7566d40a5", "date": "2026-12-08"}}
guards: ["self:docs/sop/records.yaml#REC-02-P02", "self:docs/sop/records.yaml#REC-02-N01", "self:docs/sop/records.yaml#REC-04-N01", "self:docs/sop/rules.yaml#RUL-03-N01", "self:docs/sop/records.yaml#REC-03-P02"]
---
# 实现后修订现行场景时，列出比参考手册多出的要求并先实现再交验收

独立验收发现五类已确认的场景细节还没进入产品和参考手册：工作台的人工复核未决数、内网执行者的统称、证据不可用时的文件清单、校验问题对应的用例或文件、已解决的待人处理事项。

修订者逐条对照现行场景与参考手册，把新增的入口、显示字段、错误说明和禁止副作用列成差异。开发按已确认的差异实现并同步参考手册，自检后再交独立验收。现行场景里的新增要求仍是复验断言。
