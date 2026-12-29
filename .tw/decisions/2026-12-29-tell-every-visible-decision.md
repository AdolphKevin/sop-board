---
title: "AI 替人定的、平常看得见的每一件都告诉他，不设件数上限；另一个没参与的会话拿产品资料逐句核对规则；上线前把还没看过的再列一次"
scope: ["self:src/sop_board/choices.py", "self:src/sop_board/source_review.py", "self:src/sop_board/overview.py", "self:src/sop_board/review.py", "self:src/sop_board/launcher.py", "self:src/sop_board/store.py", "self:src/sop_board/releases.py", "self:src/sop_board/cli.py", "self:src/sop_board/web.py", "self:src/sop_board/pages.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/prompts/check-sources.md", "self:src/sop_board/prompts/author-sop.md", "self:src/sop_board/skills/sop-board/references/choices.md", "self:docs/standard.md"]
source: ["使用者（2026-12-29）：“一批最多问 5 件，超过时留下影响最大的，其余由 AI 定？我怎么知道 AI 有没有定错呢？”", "使用者决定（2026-12-29）：“可以按这 3 条改 flowboard”"]
status: "accepted"
tags: ["AI 替你定的", "定错", "告诉", "没看过", "都看过了", "上线前看一眼", "5 件", "上限", "拿不准", "资料矛盾", "拿资料核对", "有依据", "平常碰不上", "ask", "tell", "irreversible", "choice wait", "choice seen", "summary --release", "source_checks", "differs", "untold", "conflict", "stated", "格式 18"]
related: ["decisions/2026-12-29-people-decide-three-kinds-of-things.md", "decisions/2026-12-29-home-and-bar-follow-one-iteration.md", "decisions/2026-12-23-sop-rules-quote-sources.md", "decisions/2026-12-28-board-prepares-the-review.md", "rules/choices-asked-once-and-cited.md", "rules/rules-checked-against-sources.md"]
---
# AI 替人定的、平常看得见的每一件都告诉他，不设件数上限；另一个没参与的会话拿产品资料逐句核对规则；上线前把还没看过的再列一次

## 背景

2026-12-29 定下“一批最多问 5 件，其余由 AI 按建议定”之后，使用者问：我怎么知道 AI 有没有定错？查真实数据，当时的答案是不知道：

- 一份需求登记了 12 件，只有 1 件请他选，其余 11 件没有人提醒他去看。
- 还有二十多处用户看得见的做法，AI 写进规则时根本没有登记，例如买家发来的链接和他说的尺码不同时，按他说的尺码找。
- 有的规则照错了资料：产品已经定了“售后没解决由 AI 判断”，规则仍写成系统的硬性条件，出处是技术方案。

使用者不逐条读规则，他只知道 AI 告诉他的。服务于“业务规则跟着对话更新”。

## 决定（使用者，2026-12-29）

1. **看得见的都告诉他，不设上限。** AI 拿不准的、产品资料互相矛盾的，列出选项请他选（`ask`）；其余每件一行，写明谁会看到什么（`tell`），他只说不对的；难以撤回的，他定了才动（`irreversible`）。
2. **另一个没参与编写的会话拿产品资料逐句核对**新写和改过的规则：资料写明的照资料改，说法矛盾的请他选，该说没说的补上。核对完才发那条消息。
3. **上线前把他还没看过的逐件再列一次。** 没有回应不等于看过；有没看过的也不拦登记上线。

实施时定下的取舍，判断标准的唯一正文是 choices.md 的「先判断」：

- **技术方案里由人定下的算依据**（“使用者答复”“产品已定”），比 PRD 晚，和 PRD 不同时以它为准；研发自己的默认、建议、估算不算。
- **平常碰不上的不写规则、不提**：照正常的样子用两周也看不到的，例如先要出故障、先超过上限、几件事凑巧同时发生。
- **资料变了跟着改的不另外登记**，在答复里写原来怎样、现在怎样。
- **核对没做成不停下编写**，消息和首页如实写还没核对过。

## 备选

- 保留 5 件上限，请他抽查：他不知道该抽哪一件。
- 由编写的会话自己再查一遍：照错资料、漏说的，它自己看不出来。
- 每一件都做成选择题：读的量是一行的好几倍，多数他会选建议。
- 由核对的会话直接改规则：查和改分开，才留得下改了什么或为什么不采纳。

## 后果

- 使用者每份需求多读一段，一件一行；大的需求有三四十行。
- 登记规则之后看板多启动一次会话，编写的会话要等它做完才发消息。
- 业务记录库升到格式 18：`choices` 的种类改为上面三种，记下告诉过、看过；新增 `source_checks`。

## 放弃过的做法

- 一批最多问 5 件，超过时留下影响最大的，其余由 AI 定
  放弃原因：没问的那些他不知道，也就不知道 AI 有没有定错（使用者 2026-12-29）
  重新考虑的条件：无
  来源：decisions/2026-12-29-people-decide-three-kinds-of-things.md；本条目
  关键词：5 件、件数上限、影响最大的、visible、minor
- 一份 SOP 问过一批之后，新发现的归 AI，标“后来发现”
  放弃原因：后来发现的一样会改变用户看到的；同一件只说一次，已经不会反复打扰
  重新考虑的条件：无
  来源：decisions/2026-12-29-people-decide-three-kinds-of-things.md；本条目
  关键词：一次问完、第二批、后来发现、late
- 技术方案里写的一律不算依据
  放弃原因：里面记着使用者和产品答复过的事，照 PRD 改回去会推翻他定过的
  重新考虑的条件：无
  来源：空跑核对（2026-12-29）；本条目
  关键词：技术方案、使用者答复、产品已定、依据
