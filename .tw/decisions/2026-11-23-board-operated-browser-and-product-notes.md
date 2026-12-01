---
title: "执行者经看板操作身份浏览器，起点可核对，通过可带保留"
scope: ["self:src/sop_board/operate.py", "self:src/sop_board/changes.py", "self:src/sop_board/runs.py", "self:src/sop_board/status.py", "self:src/sop_board/store.py", "self:src/sop_board/prompts/run.md"]
source: ["self:docs/reference.md", "使用者决定（2026-11-23，原已定决策 31 第二到第四段；2026-11-24 按第一次实测修订）"]
status: "accepted"
tags: ["已定决策 31", "决策 31", "browser do", "操作经看板", "操作记录", "证据", "截图", "起点", "前置缺口", "gap", "临时改动", "change add", "带保留的通过", "reservation", "--with-identity", "格式 10"]
related: ["decisions/2026-11-23-group-journey-and-stall-reminder.md", "decisions/2026-11-23-product-notes-replace-verification-skill.md", "decisions/2026-11-18-board-held-scenario-conditions.md", "decisions/2026-11-26-ego-identity-browser.md", "decisions/2026-11-26-browser-do-ego-native-script.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "lessons/2026-11-24-browser-call-outlasts-client-wait.md"]
---
# 执行者经看板操作身份浏览器，起点可核对，通过可带保留

背景与数据见 decisions/2026-11-23-group-journey-and-stall-reminder.md：cw2 一次统一重跑里，执行会话一半时间在驱动浏览器，接入与切换标签页 652 次；没有结论的执行大多是起点建不出来；三分之一以上的通过带着替代入口或只核对了一部分，看板上与其他通过一样。

决定（使用者 2026-11-23，2026-11-24 按第一次实测修订）：

- **操作经看板**：身份浏览器的连接、标签页与登录态由看板持有，执行会话不再自己接入和切换标签页。`browser do` 一次调用是一段 ego 原生脚本，可以做多件事（decisions/2026-11-26-browser-do-ego-native-script.md）；返回当前页面结构，可以按区域裁剪，不保存定位。一次调用在同一个驱动进程里完成，提示词写明在前台等它返回。每次调用由看板记进运行目录的操作记录，归到当时进行中的场景，往返次数与找路占比由此直接量出。运行阶段不写 spec。
- **证据是用户看到的**：Web 入口的证据是截图，执行者在要核对的页面上按需截图；页面结构与操作记录是找路的材料，照常用于启动统计，不对应到每条预期。
- **起点可核对**：一组场景开始前先只读核对起点，建不出就当场记受阻并写明缺什么（`gap`）；看板按缺口原文归并，团队按这份清单补数据配方。经真实入口准备起点时，对测试对象的临时改动逐项登记（`change add|restore`）；看板在结束前提醒恢复，提交时列出没恢复的并登记待人处理。哪些对象可以改由团队写在产品备注里，看板不理解对象。场景文件不加字段。
- **另取身份**：经一个入口发起、要用别的身份核对的场景，准备时用 `--with-identity` 另外取得点名的身份及其入口的材料。
- **通过可带保留**：通过可以写保留（`reservation`）：走了替代入口、只核对了一部分、重试后才成。状态与通过计数不变，另给徽标与计数；人工复核队列把它们排前，人工确认率按带不带保留分开统计。

业务记录格式升到 10，结果增加保留与缺口。细则见 docs/reference.md 的“浏览器代理”“起点、前置缺口与临时改动”。

第一次实测（2026-11-24）：首次执行有结论 68% → 85%，没有结论的执行 33% → 18%，临时改动全部恢复；每小时得出结论没有变快。据此修订：一次浏览器调用约三分之一超过执行客户端的等待时间，原来每一步、取页面结构、截图各起一个驱动进程，改为一次调用一个进程、命令只读守护进程地址；分组太碎，提示词改为同入口、同身份缺省并成一组；跨身份核对的场景拿不到另一个身份，增加 `--with-identity`。

## 备选

- 带保留的通过单列为一种状态：会改变通过计数与既有筛选，先用徽标与单独计数。
- 每一次调用都自动截图：一天几千次调用会产生大量图片；按需截图，页面结构文本每次都留。

## 后果

- 带保留的通过仍算通过，要不要复核由人在复核队列里决定。

## 放弃过的做法

- 运行阶段先写完整 spec、整条运行、再把 Playwright 报告转换成结果
  放弃原因：每条场景要多次往返才能写对 spec，定位猜错就整条重跑；浏览器层守护删除后沉淀也不写 spec
  重新考虑的条件：无
  来源：decisions/2026-11-18-board-held-scenario-conditions.md、decisions/2026-11-26-drop-browser-layer-guards.md
  关键词：spec、playwright convert、PW_CDP_ENDPOINT、global-setup、report.json
- `browser do` 在守护进程持有的 Playwright 连接上执行一组仿 playwright-cli 的步骤
  放弃原因：身份浏览器换成 ego，不开放调试端口；看板自己的步骤词表重复了 ego 的代理驱动能力
  重新考虑的条件：无
  来源：decisions/2026-11-26-browser-do-ego-native-script.md
  关键词：playwright-cli、步骤、--steps、CDP 连接
- 每条预期对应到操作记录，页面结构与操作记录可以作为证据
  放弃原因：证据回答“用户看到了什么”，供人复核 AI 的结论；页面结构与操作记录是找路的材料
  重新考虑的条件：无
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：预期对应操作记录、操作记录证据、页面结构证据、steps.jsonl
