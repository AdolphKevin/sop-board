---
title: "缺陷链接按提交原文保存，不校验、不加前缀、不绑定缺陷平台"
scope: ["self:src/sop_board/defect_links.py", "self:src/sop_board/runs.py"]
source: ["用户确认（2026-10-20），SOP-BOARD-8 独立验收缺陷 D1", "self:src/sop_board/defect_links.py", "使用者决定（2026-12-01，已定决策 33）"]
status: "accepted"
related: ["decisions/2026-11-10-v10-rewrite.md", "decisions/2026-12-01-primary-value-environments-and-facts.md"]
tags: ["缺陷链接", "defect", "标注", "不通过", "Jira", "前缀", "origin", "mark"]
---
# 缺陷链接按提交原文保存，不校验、不加前缀、不绑定缺陷平台

背景：SOP-BOARD-8 独立验收（2026-10-20）发现，仓库 origin 不是 GitHub 又没配置 Jira 地址时，测试同事在页面标“不通过”会被拒（422），因为旧实现按仓库 origin 或配置推导链接前缀，页面和文档里都没有设置前缀的入口。验收手册要求演示仓库使用虚构 origin，所以按手册搭建必然遇到。

决定（用户确认，2026-10-20）：缺陷链接填什么存什么，不校验、不补前缀、不从 origin 推导，页面与报告原样显示。当前 v10 沿用：`mark` 的 `--defect` 可选，`defect_links.normalize` 只要求文字、去掉首尾空白、长度有上限；结论为通过时不保存缺陷链接。只有 http、https 链接渲染成可点击链接，其余转义为纯文本。

## 备选
- 沿用按 origin 推导前缀，另给“设置前缀”的入口：需要每个工作区维护一份前缀，换缺陷平台就失效，用户选择不校验。
- 只识别 `*.atlassian.net/browse/<单号>` 的链接并读取单据、合入后回写评论与流转（当时的 D41）：v10 整体删除 Jira 联动（见 decisions/2026-11-10-v10-rewrite.md），不再读取单据。

## 后果
- 缺陷从提出到关闭归项目自己的缺陷系统；测试同学的人工标注上照旧可以挂链接。链接没有内容约束，读它的开发或会话从原文自行判断缺陷出处，不能假定它可解析或可访问。
- 填写缺陷链接没有门槛，不通过的标注不会因缺链接被拒。

## 放弃过的做法
- 缺陷链接按工作区前缀校验，前缀取自 origin 或配置的 Jira 地址，裸单号拼成完整链接
  放弃原因：origin 不是 GitHub 又没配 Jira 地址时测试同事无法标不通过，且页面无处设置前缀（SOP-BOARD-8 验收缺陷 D1）
  重新考虑的条件：重新接入某个固定缺陷平台，并要求链接可点击跳转
  来源：用户确认（2026-10-20）；SOP-BOARD-8 独立验收 B 的报告
  关键词：defect_prefix、缺陷链接前缀、JIRA_URL、defect-link-invalid、origin 推导
- 不通过时缺陷链接必填（只去空白后非空）
  放弃原因：v10 标注表单中缺陷链接、说明与姓名都不必填，问题即失败场景加可选链接
  重新考虑的条件：交付流程要求每个失败必须关联缺陷单
  来源：2026-10-20 方案 SOP-BOARD-9 的 D40；decisions/2026-11-10-v10-rewrite.md
  关键词：defect-link-required、不通过必填、标不通过
- 按链接识别 Jira（https、`.atlassian.net` 主机、`/browse/单号`）并带凭据读取单据、合入后回写
  放弃原因：v10 删除 Jira 联动（用户确认，2026-11-10）
  重新考虑的条件：用户提出明确的缺陷平台联动需求
  来源：2026-10-20 方案 SOP-BOARD-9 的 D41；decisions/2026-11-10-v10-rewrite.md
  关键词：Jira、atlassian、JIRA_API_TOKEN、JIRA_FIXED_STATUS、单据读取、回写评论
