---
title: "启动会话前与 run prepare 共用范围检查，启动结果以关联的工作为准"
scope: ["self:src/sop_board/launcher.py", "self:src/sop_board/runs.py", "self:src/sop_board/cli.py"]
source: ["用户确认的 2026-11-13 真实会话独立验收问题修复要求", "用户 2026-11-13 返工 1 的五项审核意见"]
verified: {"self": {"commit": "f7420ec3882ef66314604ddd87ffa03eb0ad182b", "date": "2026-12-29"}}
guards: ["self:docs/sop/acceptance.yaml#ACC-05-N01", "self:docs/sop/acceptance.yaml#ACC-01-N01"]
tags: ["启动范围", "launch-no-work", "launch-failed", "launch-unsubmitted", "nothing-to-run", "独立验收"]
---
# 启动会话前与 run prepare 共用范围检查，启动结果以关联的工作为准

启动器与 run prepare 共用范围检查，先拒绝不存在、待核对、指名场景所在文件不合格及已有 prepared 运行，再创建启动记录。pending/all 只选择合格文件的场景；输出与运行说明列出未纳入的不合格文件，空范围仍为 nothing-to-run 并附文件问题。进程以零退出不代表做了验收：公开启动结果还要检查关联的运行或沉淀，只有正常退出且无关联工作的启动显示未产生运行，wait 返回 launch-no-work；失败启动保持 failed、附本机日志末尾，wait 返回 launch-failed。正常退出但有关联 prepared 或 abandoned 工作时，列出未提交或已放弃的工作、附本机日志末尾，wait 返回 launch-unsubmitted；失败启动仍优先返回 launch-failed。上述失败 wait 均以退出码 1 返回，不自动提交工作。无人值守加固（2026-11-14）之后，run 类型的启动在取得任何裁决之前异常退出时接续一次，有新裁决而还没做完时最多启动 3 次；最终失败或正常退出却留下 prepared 的运行时，看板放弃该运行并登记待人处理（见 decisions/2026-11-14-unattended-hardening.md）；沉淀启动与被 launch stop 停止的启动照旧不自动放弃。沉淀准备须保留启动关联。

## 放弃过的做法
- 首次沉淀按场景标签找验收时的 spec 作基线，比较同类代码；看板运行时提供只读浏览器与 Node 依赖；监视身份浏览器进程退出
  放弃原因：验收不再产出 spec，浏览器层守护与 spec 保真检查已删除；身份浏览器改用 ego 的任务空间，看板不再启动或监视浏览器进程
  重新考虑的条件：有产品在自己仓库里建好带固定数据的 Playwright 测试，需要沉淀到浏览器层
  来源：decisions/2026-11-26-ego-identity-browser.md；本条 2026-11-13 返工 2、返工 3 的原文见 git 历史
  关键词：首次沉淀、验收基线、spec 基线、场景标签、no_baseline、浏览器退出监视、运行时目录
