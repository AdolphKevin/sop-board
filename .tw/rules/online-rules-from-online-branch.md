---
title: "线上口径取自场景仓库线上分支上的业务 SOP，搜索一并列出各分支未上线的版本并逐条标明，每个回答带出处"
scope: ["self:src/sop_board/online.py", "self:src/sop_board/config.py", "self:src/sop_board/mcp.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/cli.py", "self:src/sop_board/settings.py"]
source: ["self:docs/reference.md", "使用者决定（2026-12-07，见 decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md）", "使用者决定（2026-12-09，见 decisions/2026-12-09-search-lists-unreleased-rules.md）"]
verified: {"self": {"commit": "c1baa4b0f53db774ffa20e9be25f4b298a3fffef", "date": "2026-12-09"}}
tags: ["线上口径", "线上分支", "online_branch", "origin", "git fetch", "变更经过", "出处", "source", "rule list", "rule search", "rule show", "别的分支正在改", "online-branch-required", "online-branch-not-found", "search_rules", "已上线", "未上线", "standing"]
related: ["decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md", "decisions/2026-12-09-search-lists-unreleased-rules.md", "rules/inflight-changes-across-checkouts.md", "rules/rule-references-and-merge-placement.md", "rules/release-records-and-iteration-scope.md"]
---
# 线上口径取自场景仓库线上分支上的业务 SOP，搜索一并列出各分支未上线的版本并逐条标明，每个回答带出处

线上口径是线上代码所实现的业务规则。`online.current` 读场景仓库 `origin/<scenarios.online_branch>` 那个提交里场景目录下的业务 SOP 与场景文件（`git show`，不切分支、不动工作树），规则用 `sop_rules.rules_in` 解析，与 `sop submit` 认的规则是同一套。它不读上线记录，也不读任何检出的工作树：上线登记划定的是迭代的验收范围（rules/release-records-and-iteration-scope.md），各检出的 SOP 是正在改的口径。

- **没有声明线上分支时不猜**：返回 `online-branch-required`，写明在哪里填；读不到 `origin/<分支>` 时返回 `online-branch-not-found`。线上口径页在这两种情况下写明原因，口径存疑照常可用。
- **声明线上分支不受进行中的工作限制**：设置页“仓库与场景目录”一节在有已准备未提交的工作时不能改仓库与场景目录，但只改 `scenarios.online_branch` 的保存照常通过（`settings.save_section`）。它只决定线上口径读哪个分支；在用的项目几乎总有没提交的编写工作，挡住它就没法声明。
- **取得**：`online.refresh` 距上一次 fetch 超过 `FETCH_INTERVAL`（5 分钟）才再取；有人要求立刻重新读取时只隔 `FORCED_INTERVAL`。fetch 去掉 `GIT_*` 环境变量（`GIT_SSH`、`GIT_SSH_COMMAND` 留着）、不询问凭据、有超时；失败不报错，用上一次取到的内容。fetch 期间不占着读取用的锁：别的请求照常读上一次取到的内容。
- **每个回答带出处**：`online.source` 给出分支、提交、提交时间与取得时间；没取到最新内容时带 `fetch_error`，本机写原因，内网只写没有取到（原因里可能有仓库地址）。命令、页面与 MCP 工具的文字结果都写出处。
- **变更经过取自线上分支的提交历史**（`online.history`，第一父提交链）：口径变更（`sop_rules` 的口径摘要不同）带改之前的原文；只改措辞或引用写法的另标，不算口径变更。回看有上限（`HISTORY_COMMITS`）：到了上限、读到的最早一版里已有这条规则时，最早一条标“更早已有”，不写成新增。按文件路径回看，SOP 文件改名后只看得到改名之后的变化。
- **读不了的场景文件说出来**：线上分支上不合格的场景文件略过，但查一条规则或搜场景时用 `unreadable` 列出提到它的那些文件；“没有场景”与“有文件读不了”分开说。
- **别的分支正在改**取自进行中的改动（rules/inflight-changes-across-checkouts.md），它与线上口径用同一个底：线上分支以外的分支上、口径与线上不同的才列，线上分支自己不算在改。
- **搜索一并列出未上线的版本**（`online.search`、`online.unmerged`）：别的分支正在改的各版（筛法同上一条，含线上还没有、分支正在新增的规则）与线上规则放在一起按相关程度排序，每条带 `online` 与给人看的 `standing`（`online.standing`：`已上线`，或 `未上线：分支 <分支> 正在新增|正在改`）；未上线的另带分支、改的人与登记时间。线上已有、分支在改的规则两版各算一条，同分时已上线的在前；分支那一版的摘要取与线上原文不同的行。目录（`incoming`）与单条规则（`changing`）照旧分开列。命令、页面与 MCP 都用这一份结果，文字里不出现不带标注的分支版本。
- 线上的场景状态取线上那一版内容（指纹）上最新的结论（`online.conclusions`），不取当前检出里那一版的。

## 依据

使用者决定（2026-12-07）：线上不是以上线登记为准，而是当前代码实现的业务规则。测试拿它判断一个现象是产品缺陷还是自己记的旧口径，产品与项目经理拿它对照新需求；读错了版本（某个开发分支上正在改的口径，或一次晚登的上线记录）会让他们得出相反的结论，所以来源固定为线上分支，并且每次都写明读的是哪个提交。

使用者改写（2026-12-09）：同事也要问还没上线的口径，而 agent 一般先搜索；只搜线上时，搜不到分支上已有的规则还会被告知“很可能没有规则覆盖”。所以搜索一并列出别的分支正在改的版本，命中的结果直接标出是否已上线，线上口径本身仍只取自线上分支。
