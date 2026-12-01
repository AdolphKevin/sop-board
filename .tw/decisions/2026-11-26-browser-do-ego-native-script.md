---
title: "browser do 运行执行者写的 ego 原生脚本，看板不另设步骤词表"
scope: ["self:src/sop_board/operate.py", "self:src/sop_board/assets/ego-driver.js", "self:src/sop_board/cli.py", "self:src/sop_board/prompts/run.md", "self:src/sop_board/skills/sop-board/references/web.md"]
source: ["使用者决定（2026-11-26，原已定决策 32）", "self:docs/reference.md"]
status: "accepted"
related: ["decisions/2026-11-26-ego-identity-browser.md", "decisions/2026-11-23-board-operated-browser-and-product-notes.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "lessons/2026-11-24-browser-call-outlasts-client-wait.md"]
tags: ["browser do", "ego 脚本", "步骤", "--steps", "--script", "run-code", "board.use", "steps.jsonl", "browser-script-timeout", "browser-step-timeout", "playwright-cli", "已定决策 32", "决策 32", "证据", "截图"]
---
# browser do 运行执行者写的 ego 原生脚本，看板不另设步骤词表

背景：身份浏览器换成 ego 后（decisions/2026-11-26-ego-identity-browser.md），`browser do` 仍保留一组仿照 playwright-cli 的步骤（`goto`、`click`、`fill`、`wait-for`、`tab-select`、`run-code` 等，多步用 `--steps` JSON），由 `assets/ego-driver.js` 翻译成 ego 调用。

决定（使用者 2026-11-26）：ego 本身就为代理驱动而设计，看板只保留 ego 没有的部分：身份租约与独占、身份到资料与任务空间的对应、留记录并遮蔽凭据、不可用与真人控制的处理。不再转包 ego 的 API。

- `browser do --identity <身份> --script <文件|->`，或短脚本写在 `--` 之后，二者取一。脚本是异步函数体，可用 `page`（当前标签页）、`task`（任务空间）、`board`、`console`，`return` 的值是结果。API 按 `ego-browser skill`，不是 Playwright。
- `board.use(<标签或 Page>)` 换当前标签页（之后的页面结构、截图与下一次的 `page`）；当前标签页被关掉时回落到活动的或第一个标签页。
- 脚本里调用任务空间的结束、交出、释放、`task.cdp`，取用别的任务空间或资料，`page.cdp` 的整份资料清理，抛出“由看板管理”。这是约定上的提醒，不是沙箱。
- `--timeout` 是整段脚本（缺省 60，最多 540 秒）；超过 ego 上限返回 504 `browser-script-timeout`，取代 `browser-step-timeout`；`step-not-allowed` 取消。
- 输出 `result: {ok, output, logs}`，HTTP 成功而 `result.ok` 为假表示脚本抛出了错误。`steps.jsonl` 每次调用一行，`command` 为 `["script", <遮蔽凭据后的脚本>]`，页面结构与截图存为 `steps/<n>.txt`、`steps/<n>.png`。截图是 Web 入口的证据；页面结构与操作记录是执行者找路的材料，不算证据。
- 提示词与技能写明：几个动作写进一段脚本，在脚本里等到可观察的结果（`waitForURL`、`waitForSelector`、`waitForFunction`），不用固定等待；引用取自上一次的页面结构；要核对的值 `return` 带回；一次调用一个身份。口令经标准输入由 shell 展开凭据变量传入，不写进脚本文件。

## 备选

- 保留看板自己的步骤词表，再用 `run-code` 补 ego API：使用者放弃，见下文。

## 后果

- 执行者只学一套写法（ego API），但要先读 `ego-browser skill`；ego 改 API 时脚本跟着变，看板不再替它挡。
- 一次调用只留一条记录与一份页面结构，按步定位失败点要看 `result.output` 的错误原文。
- 旧运行目录里的 `steps.jsonl` 是每步一行，新的是每次调用一行；两种都只作找路参考。

## 放弃过的做法

- 看板自己的步骤词表（仿照 playwright-cli），由 `ego-driver.js` 翻译成 ego 调用，多步用 `--steps` JSON
  放弃原因：重复了 ego 已有的代理驱动能力；翻译带来缺陷，例如点击不等导航完成；执行者要学步骤词表与 `run-code` 里的 ego API 两套写法
  重新考虑的条件：ego 不再提供面向代理的脚本接口
  来源：使用者决定（2026-11-26）；旧做法见 decisions/2026-11-23-board-operated-browser-and-product-notes.md
  关键词：--steps、goto、click、fill、wait-for、tab-select、run-code、step-not-allowed、browser-step-timeout、playwright-cli
- 页面结构与操作记录算运行证据，结果行把 `steps/<n>.txt` 写作证据
  放弃原因：证据回答“用户看到了什么”，供人复核 AI 的结论；页面结构与操作记录是找路的材料
  重新考虑的条件：无
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：页面结构证据、操作记录证据、steps.jsonl、evidence
