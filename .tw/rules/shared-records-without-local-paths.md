---
title: "共享的业务记录不带任何一台机器的本机路径，引用证据用名称与 sha256"
scope: ["self:src/sop_board/runs.py", "self:src/sop_board/guards.py", "self:src/sop_board/ledger.py", "self:src/sop_board/browsers.py", "self:src/sop_board/redaction.py", "self:src/sop_board/launcher.py"]
source: ["统一验收 2026-11-12 FIX-03-N01：共享库 fixes.problems 保存了产出机器的 /private/tmp/…/evidence/… 路径"]
verified: {"self": {"commit": "92bca727ff1df44b5595334aa5675e5a783d5ee6", "date": "2026-12-01"}}
guards: ["self:docs/sop/records.yaml#REC-02-N01", "self:docs/sop/onboarding.yaml#ONB-03-N01"]
tags: ["共享库", "本机路径", "证据路径", "内网遮蔽", "待人处理", "日志末尾", "空格"]
related: ["decisions/2026-11-12-shared-acceptance-records.md"]
---
# 共享的业务记录不带任何一台机器的本机路径，引用证据用名称与 sha256

写进业务记录库（PostgreSQL 或本机库的业务表）的内容，别的机器也会读到：只记证据的名称与 sha256，需要本机位置时在读取的那台机器上按 sha256 现算（`store.evidence_path`），写进本机文件。

浏览器不可用时 sop-board 写的受阻说明（`results.actual/finding`，“ego 浏览器 <时间> 不可用：<原因>”）与“浏览器不可用”待人处理写 ego 返回的原因，看板不附日志路径。

内网页面照常遮蔽本机路径；路径里有空格（`Application Support/…`、`Google Chrome for Testing-….ips`）时整段遮蔽：空格之后 255 字节内经路径字符还有斜杠，或以文件扩展名结束，就算路径的一部分（`redaction.PATH_SPACE`）。

## 依据

设计“内网不显示本机路径”的方向与decisions/2026-11-12-shared-acceptance-records.md 的“证据留在产出机器，别的看板按 sha256 中转”；产出机器的路径对别的机器没有意义，还会把用户名、目录布局带到别人的页面上。

把日志摘录写进业务记录时同样适用：看板替启动收尾时登记的“环境问题”待人处理带日志末尾一行，这一行常是会话执行过的命令，里面有运行目录的绝对路径。写入前整段经 `redaction.hide_local_paths` 遮蔽，并限制长度（见 decisions/2026-11-14-unattended-hardening.md）。

## 出现记录
- 2026-11-12：统一验收 FIX-03-N01，共享库 `fixes.problems` 保存了产出机器的证据路径。
- 2026-11-14：无人值守加固的独立验收中 RUN-04-N06 失败，看板登记的待人处理原样嵌入会话日志末尾一行，带出 `/private/tmp/…/runs/2/`；实现者自检用的替身会话日志里没有路径，没发现。

## 放弃过的做法
- 浏览器崩溃的受阻说明、待人处理与守护运行原因（`guard_runs.reason`）带 chrome.log 与 DiagnosticReports 的本机路径，作为例外保留（审核方 2026-11-12 确认）
  放弃原因：身份浏览器改为 ego 的任务空间，看板不再启动浏览器、不读崩溃日志（decisions/2026-11-26-ego-identity-browser.md）；守护运行随已定决策 33 删除（decisions/2026-12-01-fix-and-guard-reduced-to-facts.md）
  重新考虑的条件：看板重新自己启动浏览器，需要把崩溃日志交给使用者
  来源：本条目 2026-11-14 版本
  关键词：chrome.log、DiagnosticReports、浏览器崩溃、guard_runs.reason、BRW-05
- 修复记录 `fixes.problems` 只记证据名称与 sha256，修复会话读的本机 `problems.json` 由 `fixes.local_problems` 补上本机路径
  放弃原因：看板不再记录修复，缺陷归项目自己的缺陷系统（已定决策 33）
  来源：本条目 2026-11-14 版本
  关键词：fixes.problems、problems.json、local_problems、修复
