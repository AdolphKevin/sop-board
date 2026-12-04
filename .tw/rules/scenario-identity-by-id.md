---
title: "场景只认编号：编号在场景目录里唯一，记录按编号取用，文件与节点只是存放位置"
scope: ["self:src/sop_board/scenarios.py", "self:src/sop_board/status.py", "self:src/sop_board/store.py", "self:src/sop_board/runs.py", "self:src/sop_board/guards.py", "self:src/sop_board/authoring.py", "self:src/sop_board/dispositions.py", "self:src/sop_board/scene_query.py", "self:src/sop_board/ledger.py", "self:src/sop_board/web.py", "self:src/sop_board/assets/board.js"]
source: ["使用者决定（2026-12-04，已定决策 35）", "self:docs/reference.md"]
verified: {"self": {"commit": "a6712aacc5741228a63660c82c0a2ccb02c46e2d", "date": "2026-12-04"}}
tags: ["场景键", "场景编号", "只认编号", "文件#编号", "挪文件", "文件改名", "合并文件", "编号重复", "scenario-not-found", "格式 12", "work-in-progress", "旧场景键"]
related: ["decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "rules/disposition-keeps-results.md", "rules/draft-review-approval.md", "rules/guard-index.md"]
---
# 场景只认编号：编号在场景目录里唯一，记录按编号取用，文件与节点只是存放位置
场景键就是场景编号，在一个产品的场景目录里唯一。`scenarios.scan` 以编号为键；两份文件出现同一个编号时两份都不合格（`scenario-file-invalid`），问题写明另一份文件。文件与节点只决定场景存放在哪里、在工作台上和谁排在一起：场景挪到别的文件、文件改名或合并，状态、历史、处置与草稿同意都不变。

- 取用：结果与标注按“产品 + 场景编号 + 指纹”，处置按“产品 + 场景编号 + 分支”，草稿同意按“产品 + 场景编号 + 指纹 + 同意人”。结果上的 `file` 是登记时场景所在的文件名，只用于显示。
- 写法：命令、工作台链接、运行材料、守护索引与提问对象都只写编号。写成 `<文件>#<编号>` 时返回 `scenario-not-found`，文字提示只写编号（`scenarios.bare`）。点名的编号不在已读出的场景里、而场景目录有不合格的文件时，先报 `scenario-file-invalid`（`scenarios.require_known`）：场景可能就在那份文件里。
- 升级到格式 12（`store.scenarios_by_number`）只改写整个值就是旧场景键的文字：文件部分须是业务记录里出现过的场景文件名（结果、批注、处置、草稿同意登记过的，以及运行与沉淀范围里的），说明、发现这些带 `#` 的整段文字原样保留。同一编号在同一分支上有两条处置时留较新的，同一人在同一指纹上有两条同意时留较早的。
- 本机状态里的旧场景键由每台机器各自运行 `database upgrade` 的本机步骤改写（`store.rekey_local_state`）。按旧场景键准备、没提交也没放弃的运行与沉淀挡住升级（`work-in-progress`）：它们的运行材料对不上编号；按编号准备的不拦。

## 依据

使用者决定（2026-12-04，decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md）。原来记录挂在“文件 + 场景编号”上，场景一挪文件就成了没有历史的新场景：cw2 一个需求下每天长出一个缺陷回归补充文件（12 个、223 条），开了以后并不回去；分支之间也没有不随文件变化的比较对象。
