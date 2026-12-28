---
title: "场景只认编号、文件只是存放位置；迭代以上线登记为界，口径冲突以规则编号为锚"
scope: ["self:src/sop_board/scenarios.py", "self:src/sop_board/status.py", "self:src/sop_board/store.py", "self:src/sop_board/releases.py", "self:src/sop_board/inflight.py", "self:src/sop_board/sop_rules.py", "self:src/sop_board/runs.py", "self:src/sop_board/guards.py", "self:src/sop_board/authoring.py", "self:src/sop_board/dispositions.py", "self:src/sop_board/scene_query.py", "self:src/sop_board/reports.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/cli.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/prompts/**", "self:src/sop_board/skills/**", "self:docs/standard.md", "self:docs/sop-guide.md"]
source: ["self:docs/reference.md", "使用者决定（2026-12-04，cw2 上线后的四轮讨论：上线登记与遗留的显示、分支间告知并带内容、规则引用固定写法、场景只认编号、merge 不再新建文件、cw2 按一份 SOP 一个场景文件整理、草稿标到单条场景）", "使用者改定（2026-12-04，提交前：cw2 按业务领域整理场景文件，先由 Codex 梳理业务领域）"]
status: "accepted"
tags: ["已定决策 35", "决策 35", "迭代", "上线", "上线登记", "上线记录", "release", "已上线", "人工整体验收", "上线遗留", "本迭代", "场景编号", "场景键", "只认编号", "文件只是位置", "缺陷回归补充", "每天一个文件", "merge 新建文件", "功能区", "节点", "规则编号", "口径冲突", "分支冲突", "谁在改", "别处在改", "inflight", "交叉引用", "草稿标记", "按业务领域分文件", "业务领域", "格式 12"]
related: ["rules/scenario-identity-by-id.md", "rules/release-records-and-iteration-scope.md", "rules/rule-references-and-placement.md", "rules/inflight-changes-across-checkouts.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "decisions/2026-11-11-business-driven-acceptance-scope.md", "decisions/2026-11-18-dispositions-and-records-upgrade.md", "decisions/2026-11-12-shared-acceptance-records.md", "decisions/2026-11-10-v10-scenario-set-and-distill.md", "decisions/2026-11-12-draft-review-in-workbench.md", "decisions/2026-12-28-one-path-for-writing-scenarios.md", "decisions/2026-11-10-v10-workbench-and-human-review.md", "rules/disposition-keeps-results.md", "rules/guard-index.md", "rules/scenario-check-and-approval.md"]
---
# 场景只认编号、文件只是存放位置；迭代以上线登记为界，口径冲突以规则编号为锚

## 背景

cw2 的第一个迭代（分支 `f-blur-strands-upgrade`）在 2026-12-01～03 整体经人工验收后上线，分支随后删除。2026-12-04 核对共享库与场景目录：

- 新需求的 18 条草稿与上一个迭代没有结论的 340 条场景混在一起；旧分支上登记的 68 条处置在新分支上不生效。
- “架构升级”一个需求占 16 个文件，其中 12 个缺陷回归补充是每天 `merge` 测试同学上传的用例时新建的，文件头堆了 118 条来源与裁决说明。
- 全部场景里只有三分之一引用了 SOP 规则，SOP 之间的交叉引用是散文，看板读不出来。
- 别的成员开始写场景后，不同分支改到同一条口径要到合并时才发现。

根因：文件同时承担了记录的归属、工作台的分组、批次来源、草稿标记与迭代，每来一批东西新开文件最省事，开了以后并不回去；看板也没有“这一版内容已经上线”的事实。这组决定服务于首要价值的第二件事（业务规则跟着对话更新）。

## 决定

使用者 2026-12-04 决定，分四段落地；已落地的行为写在各条 rule 里：

1. **场景只认编号**（第一段）：编号在场景目录里唯一，记录按编号取用，文件与节点只是存放位置。见 rules/scenario-identity-by-id.md。
2. **上线登记**（第一段）：分支上线时登记一次。没有结论就上线的场景单列为“已上线，人工整体验收”，不进待验范围，不算 Agent 的通过；有上线记录后工作台缺省只看本迭代。见 rules/release-records-and-iteration-scope.md。
3. **场景归位，规则引用固定写法**（第二段）：场景进它所验证的规则所属的已有文件与功能区，裁决写进 SOP 规则；规则引用写成 `<SOP 文件>.md#R<n>`，编号不重排、不复用。见 rules/rule-references-and-placement.md。cw2 现有文件按业务领域整理：先由 Codex 梳理业务领域，再由会话一次整理，整理前后核对场景数与各状态计数（使用者 2026-12-04 改定，一份 SOP 一个文件过大）。
4. **分支之间互相告知**（第三段）：各检出进行中的改动连内容自动登记，`status`、工作台与编写材料标出别处也在改的规则与场景，合并分支前一条命令给出线上、本检出、对方三版。见 rules/inflight-changes-across-checkouts.md。
5. **草稿不再以整份文件为单位**（第四段）：新需求的场景直接写进所属业务领域的文件与功能区，文件头不再有状态。待审由看板按场景编号记录，不写进文件（使用者 2026-12-28 改定，见 decisions/2026-12-28-one-path-for-writing-scenarios.md）。

命令参数、输出结构、表结构与错误码见 docs/reference.md；reference 与 rules 只写已经落地的行为。

## 备选

- 在场景或文件上加迭代字段：一条场景只能属于一个迭代，后续迭代改口径时仍要在“留在旧迭代”和“挪到新迭代”之间二选一。
- 只拿分支当迭代：分支上线后会被删除，范围与处置随之失效。
- 上线时把没有结论的场景全部记成通过：分不出 Agent 经真实入口的通过与人工整体签收（使用者选定单列显示）。
- 保留“文件 + 编号”作场景键，另做一条带着记录搬场景的命令：别的分支还停在旧文件上时，它们的看板会丢掉这些场景的记录。
- 只告知“别处有人在改”、不存内容：要到对方分支上才看得到改成了什么（使用者选定连内容一起告知）。
- 每天的缺陷用例合并进一个固定的“缺陷回归补充”文件：缺陷场景仍与它验证的功能区分开，也挂不到规则上。

## 后果

- 业务记录库升到格式 12，只升一次；每台机器先放弃按旧场景键准备的运行与沉淀。守护索引 `regression.yaml` 的键改为场景编号（version 3），已接入的产品把索引改写一次。
- 一个产品里场景编号不能重复。
- 已接入产品的 SOP 里散文写法的规则引用，在那份 SOP 下一次 `sop submit` 前改成固定写法。只改引用写法的规则不算本迭代的改动（使用者 2026-12-07）。
- 看板在业务记录库里保存上线时的场景与规则原文，以及各检出进行中的改动内容。场景文件仍是唯一真相：这些副本不参与状态推导，也不回写文件。
- 上线之后被重新执行而失败、受阻的已上线场景不在“本迭代”范围里，在“全部”范围与各状态计数里照常出现。
- 不做：按上线记录核对部署的代码版本；上线登记时替人逐条标注。

## 放弃过的做法

- 场景键写成 `<文件>#<编号>`，结果、处置、草稿同意与守护索引都按“文件 + 编号”保存
  放弃原因：场景一挪文件就成了没有历史的新场景，cw2 的补充文件因此并不回去；分支之间也没有不随文件变化的比较对象
  来源：decisions/2026-11-10-v10-rewrite.md；本条目（2026-12-04）
  关键词：文件#编号、场景键、按文件保存、编号在文件内唯一
- 合并用例时由会话自行决定放在哪里，`metadata.sources` 记录每一批的依据与裁决
  放弃原因：一个需求下每天长出一个缺陷回归补充文件，同一功能区散在多个文件的批次节点里
  来源：v10 的 prompts/merge.md；本条目（2026-12-04）
  关键词：缺陷回归补充、每天一个文件、批次节点、metadata.sources
- 草稿与已确认以整份文件的 `metadata.status` 为准
  放弃原因：一份文件要么全是草稿、要么全已确认，新需求的草稿只能另开文件
  来源：decisions/2026-11-12-draft-review-in-workbench.md；本条目（2026-12-04）
  关键词：metadata.status、草稿文件、整份文件确认
- 草稿标记从文件头移到单条场景，由 `draft confirm` 逐条确认（本条目原定的第四段，没有落地）
  放弃原因：标记写在文件里，漏写就等于已确认；2026-12-28 有 11 条新场景并进已确认的文件后没经审阅就成了已确认
  来源：本条目（2026-12-04）；decisions/2026-12-28-one-path-for-writing-scenarios.md
  关键词：单条草稿标记、场景 status、draft confirm
- 规则按原文摘要与上线记录比较，引用改写后到下一次上线登记前显示为本迭代的改动
  放弃原因：只改写法的规则混进本迭代的改动，cw2 改写引用后进行中的规则从 26 条变成 85 条（使用者 2026-12-07）
  来源：本条目（2026-12-04）
  关键词：原文摘要、引用改写、本迭代的改动、格式改动
