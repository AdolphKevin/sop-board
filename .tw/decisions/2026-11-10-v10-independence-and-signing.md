---
title: "独立性由启动器启动的新会话证明，取代交接仪式；登记按机器的操作者自动署名"
scope: ["self:src/sop_board/launcher.py", "self:src/sop_board/runs.py", "self:src/sop_board/config.py", "self:src/sop_board/cli.py", "self:src/sop_board/skills/**", "self:src/sop_board/prompts/**"]
source: ["使用者批准（2026-11-10，v10 重写方案的独立性与署名两节）"]
status: "accepted"
tags: ["独立性", "独立验收", "交接", "handoff", "run launch", "实现者", "--implementer", "--implemented-by", "确认人", "署名", "操作者", "operator", "--as"]
related: ["decisions/2026-11-10-v10-rewrite.md", "rules/operator-signing.md"]
---
# 独立性由启动器启动的新会话证明，取代交接仪式；登记按机器的操作者自动署名

背景：v9 用两段交接、handoff 文件与替代标签证明执行者独立于实现者，步骤繁琐。署名上，每个登记命令都要人名（`--by/--author/--confirmed-by/--uploaded-by`），姓名只在一次请求内有效，询问后必须结束本轮，默认确认人要使用者另行同意才设置，会话在同一任务里反复问“确认人是谁”（v10 重写的问题 7，见 decisions/2026-11-10-v10-rewrite.md）。

决定（使用者，2026-11-10）：

- **新会话就是独立性的证据**：首选由协调会话运行 `run launch`，守护进程启动一个只拿到提示词的新无头会话；会话编号由启动器取得，启动记录就是独立执行的证据。两段交接、handoff 文件与替代标签规则删除。
- **实现者照实声明**：会话自己 `run prepare` 时，实现者用 `--implementer <会话编号>` 或 `--implemented-by <操作者>` 声明，首次 Agent 裁决后本轮固定；没声明照实记未声明。每条结果按实际会话判断独立验收、实现者自检或未声明。
- **操作者按机器设一次**：`~/.sop-board/operator`，缺省取 `git config user.name`，可用 `operator set` 修改。CLI 的所有登记自动署名，只有别人确认时才用 `--as <姓名>`。会话只问业务内容，不问“是谁”。内网表单的姓名在顶栏填一次，存在浏览器 localStorage。规则见 rules/operator-signing.md。

## 备选
- 沿用 v9 的交接文件证明独立：独立与否靠文件内容自述，步骤多；启动记录由守护进程产生，不需要执行者另做什么。
- 沿用 v9 的逐次署名：正是要去掉的摩擦。

## 后果
- 独立性只认实际参与关系：没声明实现者的结果不能当独立验收。
- 跨机器验收拿不到实现者的会话编号时用 `--implemented-by`，与本机操作者相同时拒绝（细节见 docs/reference.md §5“独立性”）。

## 放弃过的做法
- 两段交接、handoff 文件与替代标签证明独立性
  放弃原因：步骤繁琐且靠自述；启动器启动的新会话本身就是证据（使用者 2026-11-10）
  来源：tag v9-final 的会话交接规则
  关键词：交接仪式、handoff 文件、替代标签、两段交接
- 每次登记都要真人姓名，姓名只在一次请求内有效，默认确认人须使用者另行同意
  放弃原因：会话在同一任务里反复询问署名，打断工作
  重新考虑的条件：多人共用同一台机器登记且需要区分签名
  来源：v9-final 的 skills/sop-board/SKILL.md 署名规则、session.py person
  关键词：确认人、署名、--by、--author、--confirmed-by、confirmer --set
