---
title: "证据是用户看到的内容：Web 入口至少一张截图，其他入口至少一份原样响应、输出或消息；页面结构与操作记录写进证据即拒绝"
scope: ["self:src/sop_board/runs.py", "self:src/sop_board/web.py", "self:src/sop_board/overview.py", "self:src/sop_board/prompts/run.md", "self:src/sop_board/skills/sop-board/references/run.md", "self:src/sop_board/skills/sop-board/references/web.md", "self:docs/reference.md", "self:examples/demo-shop/app/shop/server.py"]
source: ["使用者决定（2026-12-01，已定决策 33）", "self:docs/reference.md"]
verified: {"self": {"commit": "92bca727ff1df44b5595334aa5675e5a783d5ee6", "date": "2026-12-01"}}
guards: ["self:docs/sop/acceptance.yaml#ACC-04-P01", "self:docs/sop/acceptance.yaml#ACC-04-N01"]
tags: ["证据", "截图", "原样响应", "steps.jsonl", "页面结构", "请求编号", "trace ID", "X-Request-Id", "finding", "第一句", "首页结果"]
related: ["decisions/2026-12-01-evidence-is-what-users-see.md", "decisions/2026-11-26-browser-do-ego-native-script.md"]
---
# 证据是用户看到的内容：Web 入口至少一张截图，其他入口至少一份原样响应、输出或消息；页面结构与操作记录写进证据即拒绝

结果行的 `evidence` 只接受运行目录里 `evidence/` 下的文件与 `browser do --shot` 留下的截图 `steps/<n>.png`。裁决与提交（`runs.validate_row`）按场景 `verify` 引用的入口在运行目录 `entries.json` 里的 `surface` 核对：

- Web 入口：实际执行的 pass/fail 至少一张截图（`steps/<n>.png`，或 `evidence/` 下按扩展名识别为图片的文件）。
- 其他入口：实际执行的 pass/fail 至少一份 `evidence/` 下的文件或截图，即调用方收到的原样响应（`curl -i`）、命令的原样输出与退出码、收到的原样消息。
- `steps/<n>.txt`、`steps/<n>.out.txt`、`steps/` 下其他非截图文件与 `steps.jsonl` 写进任何状态的 `evidence` 都返回 `result-invalid`，问题写明页面结构与操作记录不算证据、须附截图或原样响应、输出与消息；运行仍为 prepared，不留业务记录。它们照旧留在运行目录供执行者找路。
- 入口类型只在登记实际执行的 pass/fail 时才读（`runs.scene_surface`）：`entries.json` 读不出、没有这个入口或入口没写 `surface` 时返回 `result-invalid` 并写明场景与文件，不按非 Web 放宽；受阻、跳过与未执行不受它影响。
- `evidence/`、`steps/` 本身是符号链接时拒绝，边界按真实的运行目录核对。
- 证据下载（`/evidence/<sha256>/<名称>`）只把图片、视频与纯文本类按内联返回；HTML、SVG、XML 等一律下载（`attachment`、`application/octet-stream`），全部带 `Content-Security-Policy: sandbox`：共享库里别人的证据不能在本机看板的页面来源里运行脚本。
- 看板不按内容区分 `evidence/` 下的文件；数据库查询、抓包、服务日志、根因与修复范围不写进结果，由执行提示词（prompts/run.md「结果」）与 sop-board 技能（references/run.md「证据与问题定位」、references/web.md）约束。
- pass 以外的结果必须有 finding，空着返回 `result-invalid`。第一句写给使用者看，看板首页原样显示它：看到了什么、和说好的差在哪里；没验成的写被什么挡住、缺什么才能接着验。页面或响应里能看到的请求编号、trace ID 与执行细节写在后面。

演示商城每个请求有请求编号：每个响应（含标准库处理的错误）的响应头 `X-Request-Id`、错误响应体的 `request_id`、商家订单页页脚，商城日志每个请求一行带同一个编号（docs/verification.md「演示项目」）；ACC-04 靠它核对 finding 里的编号。改证据口径时一并改 docs/reference.md §5“证据”与 §6 的记录说明、标准第 4、5 节与 docs/sop-guide.md。

## 依据
使用者 2026-12-01 决定（decisions/2026-12-01-evidence-is-what-users-see.md）：证据回答“用户看到了什么”，供人复核 AI 的结论；问题定位交给项目自己的追踪链路。原来 `evidence/` 与 `steps/` 下任何文件都算证据，结果可以只附页面结构。

finding 第一句的要求来自 2026-12-29：cw2 换上只有三块的首页当天，失败那几条标题下面显示的是会话编号与字段名，人读不懂；此前失败可以不写 finding，那一行会空着。
