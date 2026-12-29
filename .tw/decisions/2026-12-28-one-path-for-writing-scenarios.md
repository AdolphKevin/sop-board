---
title: "场景只有一条路：写、由没参与编写的会话按 SOP 核对、执行；没核对过的新场景由看板推导出来，不写进文件"
scope: ["self:src/sop_board/authoring.py", "self:src/sop_board/scenarios.py", "self:src/sop_board/status.py", "self:src/sop_board/store.py", "self:src/sop_board/pages.py", "self:src/sop_board/web.py", "self:src/sop_board/cli.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/prompts/draft.md", "self:src/sop_board/prompts/check.md", "self:src/sop_board/skills/sop-board/references/scenarios.md", "self:docs/sop-guide.md", "self:docs/reference.md"]
source: ["使用者决定（2026-12-28，三轮讨论：修复放在产品里；草稿标记不写进文件）", "使用者决定（2026-12-29）：不再单独请他同意场景"]
status: "accepted"
tags: ["写场景", "核对", "独立核对", "漏了什么", "待核对", "草稿", "情况 → 结果", "场景标题", "归位", "合并用例", "用例去处", "cases.json", "draft prepare", "draft submit", "draft check", "merge", "draft confirm", "metadata.status", "negative_exempt", "一正一反", "格式 15", "决策 35 第四段"]
related: ["decisions/2026-12-29-people-decide-three-kinds-of-things.md", "decisions/2026-12-28-guide-for-people-same-meaning-as-scenarios.md", "rules/scenario-check-before-run.md", "rules/rule-references-and-placement.md", "rules/online-rules-from-online-branch.md", "decisions/2026-11-12-draft-review-in-workbench.md", "decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md", "decisions/2026-12-15-scenarios-discriminate-right-from-wrong.md", "decisions/2026-12-08-user-decides-session-scope-and-onboarding.md"]
---
# 场景只有一条路：写、由没参与编写的会话按 SOP 核对、执行；没核对过的新场景由看板推导出来，不写进文件

## 背景

2026-12-28，cw2「知识库未回答问题」的场景都已通过，测试同学的用例又暴露出 10 条 P0 缺口，场景还散在 4 个按批次开的文件里。查到产品有四处没有把关：

- **没人拿 SOP 核对过漏了什么。** 场景从技术方案的清单抄来，审核时核对的也是那份清单；SOP 后来补了规则，没有人回头看场景够不够。
- **审阅和归位只能二选一。** 草稿标记写在整份文件的文件头：新场景放进原文件就跳过审阅，想审阅只能另开文件。并回主文件的 11 条因此没经审阅就成了已确认。
- **写场景有两条路。** 合并用例有材料、归位规则和提交校验；起草只有一页说明。
- **给人审阅的内容读不下去。** 场景正文每条中位数 905 字，使用者说明都是匆匆看一眼，所以“有人同意过”不等于“有人核对过”。

试验：把补缺口之前的 SOP 与场景交给不知情的会话，10 条 P0 能找到 6～7 条；一条规则一份材料、逐句写明由谁验证，比全部材料放一个文件（找到 5 条）好。归位规则拿 cw2 自 2026-12-07 起新建的 20 个文件回放，该拦的 8 个都拦下，没有误拦新 SOP 的首批文件。

## 决定（使用者，2026-12-28）

1. **由产品自己把关**，不依赖某个使用者自己装的协作技能，也不只靠说明文字。
2. **一条路**：写场景 → 核对 → 执行。按 SOP 写、合并测试用例、补缺陷场景都走 `draft prepare` 与 `draft submit`，`merge` 命令删除。
3. **核对的对象是规则**：规则新增或条文改过就是待核对，由没有参与编写的会话拿 SOP 原文对着现有的全部场景，回答“实现错成什么样，这些场景还会全部通过”。材料一条规则一份文件，结果要逐句写明规则的每一句由哪些场景验证，漏一句就不能登记；缺口登记成批注。线上分支上口径相同的规则不需要核对。
4. **给想看细节的人另写一份说明**，和场景分开，由机制保证两份是同一个意思，写没写完不影响执行，见 decisions/2026-12-28-guide-for-people-same-meaning-as-scenarios.md。场景标题写成“什么情况 → 看到什么”，供工作台、运行记录和对话认场景；标题不参与内容指纹，改写标题不影响已有结论。
5. **不请使用者同意场景**（使用者，2026-12-29，decisions/2026-12-29-people-decide-three-kinds-of-things.md）：引用的规则都核对过、批注处理完，新场景就能执行。
6. **改了已有场景的预期**，会话在报告里列出“原来 → 改成”和依据的规则，不停下来等；场景回到未执行。
7. **没核对过由看板推导，不写进文件**：不在线上分支上、没有过结果、没上线过，又没核对完的场景就是待核对，漏写标记也绕不过去。
8. **归位由命令强制**：为已有 SOP 新开场景文件时，提交时拒绝，已经写进去的场景也不能执行。确实要拆出新的领域文件，先把已有场景挪过去。
9. **预期只来自 SOP 原文与使用者答复**，测试用例、技术方案和代码只用来找遗漏（沿用 2026-11-12 的决定）。
10. **用例的去处记在收件箱条目上**，场景的 `refs` 不写用例编号。每条用例都要有去处，缺一条就不能提交。
11. 删除 `negative_exempt` 与“每个节点至少一正一反”的校验。

保持的行为写在 rules/scenario-check-before-run.md 与 rules/rule-references-and-placement.md。

## 备选

- 把核对清单写进协作技能或随包技能的说明：使用者不一定装了那个技能，说明文字也拦不住漏做（使用者否决）。
- 把审阅界面改成按规则逐条确认：盲测里起作用的是换一个没参与编写的会话，不是排列方式。
- 草稿标记从文件头移到单条场景（决策 35 第四段）：漏写标记就等于已确认。
- 按单条规则判断场景放错了文件：cw2 一个大文件 120 条会报 78 条，所以只对新文件、按 SOP 判断。

## 后果

- 核对找不全，也会列出不值得改的缺口，取舍仍要人看；测试同学的用例仍然有价值。
- 业务记录库升到格式 15，同一产品的各台机器一起升级。
- 已接入的产品要在各分支删掉场景文件里的 `status` 与 `negative_exempt`；读历史提交时忽略这两个字段。
- 已有场景的标题不批量改写，改到哪条规则就一起改。

## 放弃过的做法

- 审阅页按规则排列，左边规则正文，右边一条场景一行标题，正文默认收起
  放弃原因：使用者当天就说还是不适合人看：同一件事说两遍，没有结论和图，要人定的事埋在中间
  重新考虑的条件：无
  来源：使用者反馈（2026-12-28）；decisions/2026-12-28-guide-for-people-same-meaning-as-scenarios.md
  关键词：一行一条、场景标题清单、按规则审阅、情况 → 结果
- 在工作台里逐条读完四要素、对照五项检查清单后同意，按节点成组同意，内容一改同意就失效
  放弃原因：正文是写给执行的 AI 的，人读不下去，逐条核对没有真的发生；检查清单也不知道有没有人核对过
  重新考虑的条件：无
  来源：decisions/2026-11-12-draft-review-in-workbench.md；使用者决定（2026-12-28）
  关键词：检查清单、节点面板、文件面板、逐条同意、同意随指纹失效
- `merge prepare|submit` 与草稿起草两套入口，各有各的要求
  放弃原因：起草没有材料、没有归位和引用校验，缺口都从这条路漏进来
  重新考虑的条件：无
  来源：decisions/2026-11-10-v10-scenario-set-and-distill.md；本条目
  关键词：merge submit、合并用例、起草草稿
- 场景 `refs` 里写用例来源 `inbox:<编号> <用例编号>`
  放弃原因：场景应当只说明验证哪条规则；没采纳的用例在场景里也没有位置可写
  重新考虑的条件：无
  来源：decisions/2026-12-04-scenario-identity-release-and-rule-anchor.md 第三段；本条目
  关键词：inbox 引用、用例编号、来源引用
- 每个节点至少一条正向，并有反向或 `negative_exempt`
  放弃原因：满足它的节点照样漏掉边界、多对象与走到底的分支，只让人以为够了
  重新考虑的条件：无
  来源：decisions/2026-11-10-v10-rewrite.md；本条目
  关键词：一正一反、negative_exempt、反向场景
