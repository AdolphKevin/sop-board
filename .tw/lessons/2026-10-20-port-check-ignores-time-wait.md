---
title: "端口占用检查只看是否有进程监听，刚结束的连接留下的 TIME_WAIT 不算占用"
scope: ["self:src/sop_board/envs.py"]
source: ["SOP-BOARD-8 独立验收缺陷 D1（2026-10-20，独立验收者 A），用户决定并入后续修复"]
verified: {"self": {"commit": "6dce288763edc3c4ac5c501828d458a226883b5c", "date": "2026-11-27"}}
tags: ["端口", "TIME_WAIT", "自检", "port_owners", "lsof", "env", "端口被占用"]
related: ["decisions/2026-11-12-browser-port-roll-forward.md"]
---
# 端口占用检查只看是否有进程监听，刚结束的连接留下的 TIME_WAIT 不算占用

现象：看板或环境刚停止后约 30 秒内再次自检，端口一步报“被占用：未取得进程信息”，后续步骤全部不执行并退出 1；此时 `lsof` 看不到任何监听进程，只有上一次健康检查留下的两个 TIME_WAIT 连接，等它们消失后再跑就通过。失败记录还会成为“最近自检”，让工作区显示未通过。

根因：把“端口上还有任何套接字状态”当成被占用。刚关闭的服务会留下 TIME_WAIT，不影响新进程监听。

防护：`envs.port_owners` 对每个端口在 IPv4、IPv6 的通配与回环地址上用 `SO_REUSEADDR` 做绑定探测，TIME_WAIT 不阻止绑定；绑不上才再用 `lsof -sTCP:LISTEN` 说明占用者。改动端口检查或租约时保持这两点，浏览器端口的找空闲逻辑同理（见 decisions/2026-11-12-browser-port-roll-forward.md）。

发现方法：独立验收者连续两次运行自检并在两次之间抓取 `lsof` 与 `netstat` 输出；任何“端口被占用但查不到进程”的报错先看是否只有 TIME_WAIT。

适用条件：任何在停止环境后立即重启、或按固定端口启动演示服务的流程。
