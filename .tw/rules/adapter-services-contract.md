---
title: "环境“本机”的 adapter.services 服务契约：状态文件由 adapter 写，请求文件由守护进程写，停启等到目标状态才返回；别的环境不能停启"
scope: ["self:src/sop_board/envs.py", "self:src/sop_board/server.py", "self:src/sop_board/config.py", "self:examples/demo-shop/data/env.py"]
source: ["使用者决定（2026-11-12，原已定决策 22）", "self:docs/reference.md", "self:docs/sop/local-environment.yaml"]
verified: {"self": {"commit": "92bca727ff1df44b5595334aa5675e5a783d5ee6", "date": "2026-12-01"}}
guards: ["self:docs/sop/local-environment.yaml#LEN-02-P01", "self:docs/sop/local-environment.yaml#LEN-02-N01", "self:docs/sop/local-environment.yaml#LEN-02-P02"]
tags: ["adapter", "本机", "env-not-local", "env-no-local", "服务", "服务契约", "services", "state", "request", "状态文件", "请求文件", "service_timeout", "service-timeout", "env stop", "env start", "未上报"]
related: ["decisions/2026-11-12-environment-by-product.md", "decisions/2026-12-01-acceptance-environments.md"]
---
# 环境“本机”的 adapter.services 服务契约：状态文件由 adapter 写，请求文件由守护进程写，停启等到目标状态才返回；别的环境不能停启

每个项目的 adapter 作者照这份契约写，改动它就是改动对外契约，须同步 docs/reference.md“服务契约”、guide.md“写适配”与演示 `env.py`。

- 声明：只有环境 `本机` 有 adapter，服务写在 `config.yaml` 的 `environments.本机.adapter.services`：服务名 → `{about: 一行业务说明（≤200 字）, stoppable: 布尔，缺省 false}`，服务名 `[a-z][a-z0-9_-]*`、最长 64；`environments.本机.adapter.service_timeout` 为 1～3600 秒，缺省 60。
- 状态：adapter 把每个声明的服务写成 `SOP_ENV_LOG_DIR/services/<名称>.state`，内容是 JSON 对象，`state` 取 `running`、`stopped`、`absent`（本机未搭建）、`crashed`（异常退出，附 `log` 日志路径，相对路径按 `SOP_ENV_LOG_DIR` 解析），状态变化时改写。没有状态文件或内容不合格显示“未上报”（`unreported`）；环境没有运行时显示“环境未运行”（`down`）。
- 请求：守护进程在同一目录写 `<名称>.request` 请求停止，删除它请求启动；只对 `stoppable` 的服务写。adapter 轮询执行，完成后改写状态文件。守护进程每 0.2 秒读一次状态，变为目标值才返回；超过 `service_timeout` 返回 `service-timeout`，停止超时时删除请求文件撤回请求。
- 清空：守护进程在启动环境前、停止环境后与自身启动时清空 `services/` 目录，旧状态与遗留请求不带进新环境。
- 意外退出的服务由 adapter 写 `crashed`、不自动重启，环境整体照常就绪；服务状态只影响用到它的场景。
- 只属于本机：`env stop|start` 只记进选了 `本机` 的运行；运行选了别的环境时返回 `env-not-local`（所选环境不能停启服务，起点要求依赖故障的场景记未执行），项目没有声明 `本机` 时返回 `env-no-local`。声明了 `本机` 时先核对运行所选的环境，再核对服务名与可停属性，外部运行停启任何服务名都得到 `env-not-local`。`env-shared` 只数这套本机环境上别的选了 `本机` 的运行；选了别的环境的运行提交或放弃时不碰本机服务。
- 错误码：`run-required`（本检出没有 prepared 运行）、`env-not-local`、`env-no-local`、`service-not-declared`、`service-unknown`（列出已声明的服务）、`service-not-stoppable`、`service-timeout`、`service-unavailable`（环境没运行或服务不在可停启的状态），都是业务失败（退出码 1）。被拒绝的请求不写请求文件、不记停启。

## 依据

decisions/2026-11-12-environment-by-product.md 的“adapter 契约”“故障模拟”两条；adapter 只属于环境“本机”、别的环境不能停启服务见 decisions/2026-12-01-acceptance-environments.md（使用者 2026-12-01）；文件格式（JSON 对象）、轮询间隔、清空时机与 `service-unavailable` 是实现时定下的细节，见 decisions/2026-11-12-environment-by-product.md。

## 放弃过的做法
- 顶层 `adapter.services`、任何运行都能停启本机服务
  放弃原因：环境由使用者声明和指定，adapter 只属于环境“本机”；在测试、生产等环境的运行里停启本机服务等于造了一个与被测环境无关的故障（使用者决定，2026-12-01，已定决策 33）
  重新考虑的条件：看板能启停本机以外的环境
  来源：本条目 2026-11-12 版本、decisions/2026-12-01-acceptance-environments.md
  关键词：adapter.services、顶层 adapter
