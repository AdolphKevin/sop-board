---
title: "接入与点名范围由使用者确认，SOP 没写到的口径按要定的事处理，接入只写看板数据"
scope: ["self:src/sop_board/guide.md", "self:src/sop_board/skills/sop-board/**", "self:src/sop_board/prompts/**"]
source: ["使用者确认（2026-12-08，独立验收第 1–9 批返工）", "使用者决定（2026-12-29）", "self:docs/sop/onboarding.yaml", "self:docs/sop/local-environment.yaml", "self:docs/sop/rules.yaml"]
status: "accepted"
tags: ["接入", "init", "项目名", "点名场景", "场景批注", "收件箱", "先问清再动", "AGENTS.md"]
related: ["decisions/2026-12-29-people-decide-three-kinds-of-things.md", "decisions/2026-12-01-acceptance-environments.md", "decisions/2026-11-11-business-driven-acceptance-scope.md", "rules/operator-signing.md", "rules/rule-doubts-decided-by-people.md"]
---
# 接入与点名范围由使用者确认，SOP 没写到的口径按要定的事处理，接入只写看板数据

独立验收中，会话以 origin 推定项目名、把找不到的单个场景改成一组范围，并自行驳回超出 SOP 的场景批注。

使用者于 2026-12-08 确认：接入会话先取得开发者确认的项目名、全部仓库、验收环境、已部署环境的入口地址和身份账号资料，再运行 init。接入产生的配置和适配写在看板数据目录；产品仓库约定交给开发者，由开发者决定是否写进自己的 AGENTS.md。

点名的场景或规则在本检出对不上时，会话列出候选并等待使用者确认原请求的范围。批注或收件箱用例与 SOP 不一致时照 SOP；SOP 没写到的，按 decisions/2026-12-29-people-decide-three-kinds-of-things.md 登记成要定的事，会改变用户平常看到的结果的由使用者定，定下的口径写回对应 SOP 规则（2026-12-29 改定）。登记继续由命令自动署名。

## 备选

- 用 origin 或目录名推定登记项目。一个项目可以包含多个仓库，名字和验收环境都需要开发者确认。
- 遇到不明确的范围或口径时由会话选最接近的候选。这样会改动使用者要核对的范围，或把未经确认的内容写成验收依据。

## 后果

- 停下来等使用者的只有这两种情况和难以撤回的事，写在随包 sop-board 技能的「先问清再动」与「只为三类事问使用者」，搭建指引、参考和准备工作时生成的提示词在相应步骤指向它。
- 使用者问到待执行范围时逐条列编号与标题，条数多时按文件分组。
