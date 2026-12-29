---
title: "登记由本机操作者自动署名，会话不询问确认人"
scope: ["self:src/sop_board/config.py", "self:src/sop_board/cli.py", "self:src/sop_board/authoring.py", "self:src/sop_board/skills/sop-board/**", "self:src/sop_board/prompts/**"]
source: ["使用者决定（2026-11-10，v10 重写）", "self:docs/reference.md"]
verified: {"self": {"commit": "f7420ec3882ef66314604ddd87ffa03eb0ad182b", "date": "2026-12-29"}}
guards: ["self:docs/sop/rules.yaml#RUL-09-P02", "self:docs/sop/records.yaml#REC-02-P02", "self:docs/sop/records.yaml#REC-08-N01"]
tags: ["确认人", "署名", "操作者", "operator", "--as", "choice answer"]
related: ["rules/choices-asked-once-and-cited.md"]
---
# 登记由本机操作者自动署名，会话不询问确认人

CLI 的所有登记（上传、确认、标注、要定的事、配方、待人处理等）都以本机操作者署名：`~/.sop-board/operator` 中设置的姓名，缺省取 `git config user.name`。只有使用者明确说明是别人确认、上传或复测时，才用 `--as <姓名>`，且只影响这一次登记。不存在 --by、--author、--confirmed-by、--uploaded-by 参数。

使用者在对话里答复要定的事时，会话用 `choice answer` 代为登记，以操作者署名并记下是会话代办；看板上的答复记点选的那个人（见 rules/choices-asked-once-and-cited.md）。

随包技能与提示词让会话只问业务内容（口径、预期、范围），不询问确认人、上传人或作者是谁，也不为等姓名结束一轮。内网表单的姓名由测试同学在顶栏填一次，存在浏览器 localStorage，各页面与场景共用；复测标注不填姓名也能提交，记为未署名。

## 依据
用户在 cw2 使用中反复被会话追问“确认人是谁”（v9 规则：姓名只在一次请求内有效，默认确认人须另行同意才设置）。v10 设计“署名”一节改为按机器设定一次、自动署名。用户决定（2026-12-29，见 decisions/2026-12-29-people-decide-three-kinds-of-things.md）：在对话里或看板上回答都算数，记录里分得清是本人点的还是会话代办的。
