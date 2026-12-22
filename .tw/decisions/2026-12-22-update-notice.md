---
title: "Agent 用到 Flow Board 时顺带查安装来源的新提交并转告更新建议，看板不主动提醒"
scope: ["self:src/sop_board/updates.py", "self:src/sop_board/cli.py", "self:src/sop_board/skills/sop-board/SKILL.md", "self:docs/reference.md", "self:README.md"]
source: ["使用者要求（2026-12-22）：别人装了 Flow Board 之后，我推送了更新，正在使用的人能收到更新建议，不强制更新", "使用者决定（2026-12-22）：不要看板运行时监听提醒，在 Agent 里触发使用 Flow Board 时提醒，不是 Flow Board 主动推"]
status: "accepted"
tags: ["更新提示", "有新版本", "版本", "升级", "uv tool upgrade", "git ls-remote", "update.json", "--version", "status --json"]
symbols: ["updates.source", "updates.check", "updates.notice", "updates.describe", "cli.cmd_status", "cli.version"]
related: ["decisions/2026-11-10-v10-daemon-environment-browser.md"]
---
# Agent 用到 Flow Board 时顺带查安装来源的新提交并转告更新建议，看板不主动提醒

起因（2026-12-22）：同事按 README 用 `uv tool install git+https://github.com/AdolphKevin/sop-board.git` 安装，之后仓库的推送他们无从知道；`pyproject.toml` 的版本一直是 0.1.0，`--version` 也看不出装的是哪一版。修好的问题（如 12-19 的连接验证页）只到了重装过的人手里。它服务于两件事的前提：使用者手里的 Flow Board 是修好问题的那一版。

- **什么算有更新**：安装来源上、安装时那个分支（缺省 HEAD，即 main）的提交与所装的提交不同。推送到 main 就是发布，不另立版本号或发布流程。所装的提交取自安装时写下的 `direct_url.json`，最新提交用 `git ls-remote` 查，走与安装同一套 Git 凭据和代理；不调 GitHub API。从本地目录安装、源码运行、钉在某个提交上的不检查（维护者本机从检出安装，没有提示）。
- **什么时候查**：Agent 用到 Flow Board 时。会话入口每次先跑 `status --json`，它顺带查（5 秒超时），结果记在数据根目录的 `update.json`，一小时内的 `status` 直接用；换装后记录作废、下次重查。文字版 `status` 不查。`--version` 当场查，是人主动问的。
- **谁来提醒**：`status --json` 的 `update` 给出已装与最新的提交、改动页与一行更新命令（看板在运行时连同 `sop-board restart <项目>`）；随包技能让 Agent 在本会话第一次看到时转告一句，更新与否由使用者决定，要更新时在他的终端运行。
- **更新命令**：uv 安装为 `uv tool upgrade sop-board && sop-board skills install`。uv 0.9.28 的 `uv tool upgrade` 对 git 安装会拉到分支上的最新提交（2026-12-22 用临时裸仓库核实）。

## 备选

- 看板守护进程每小时检查，本机页面顶栏显示“有新版本”与“重启后用新版本”：使用者决定（2026-12-22）不要看板运行时监听、由 Flow Board 主动推，提醒放在 Agent 用到 Flow Board 的时候。
- 每次发布手动改 `pyproject.toml` 的版本，比较远端的版本号：能控制“哪些推送值得提示”，但要维护者每次记得改，漏改就收不到；现在 main 的每次推送都是可用的一版。
- 调 GitHub API 取提交列表和数量：受未认证限流、换托管就失效；改动页链接已足够让人看清改了什么。

## 后果

- 只在会话里用 Flow Board 的人能收到；只看看板页面、不经 Agent 的人收不到，想知道时运行 `sop-board --version`。
- 安装来源连不上时，每小时第一次 `status --json` 最多多等 5 秒。
- 装了新版本而看板还在跑旧进程时不单独提示；更新命令里已带 `sop-board restart <项目>`。
- 共享库的业务记录格式升级仍按 `database-version` 的流程走：更新提示不判断新版本是否要升级记录库。
