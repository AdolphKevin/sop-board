---
title: "人只定三类事，其余由 AI 按建议定并随时能改；等他的时候继续做；不再请人同意场景；看板首页只有要你选的、AI 替你定的、结果"
scope: ["self:src/sop_board/choices.py", "self:src/sop_board/overview.py", "self:src/sop_board/review.py", "self:src/sop_board/drafts.py", "self:src/sop_board/quotes.py", "self:src/sop_board/authoring.py", "self:src/sop_board/store.py", "self:src/sop_board/cli.py", "self:src/sop_board/pages.py", "self:src/sop_board/web.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/assets/board.css", "self:src/sop_board/prompts/**", "self:src/sop_board/skills/sop-board/**", "self:docs/standard.md", "self:docs/sop-guide.md", "self:docs/reference.md"]
source: ["使用者（2026-12-29）：“用户使用 flowboard，还有一个核心要素是降低决策的成本”", "使用者决定（2026-12-29）：同意五条改法，包括取消“你同意后才能验收”"]
status: "accepted"
tags: ["决策成本", "要定的事", "要你定的", "AI 替你定的", "按建议", "三类事", "难以撤回", "首页", "同意场景", "取消同意", "待核对", "choice add", "choice answer", "summary", "choices", "approvals", "questions", "ask", "格式 17", "OpenRouter"]
related: ["decisions/2026-12-29-tell-every-visible-decision.md", "decisions/2026-12-29-home-and-bar-follow-one-iteration.md", "rules/choices-asked-once-and-cited.md", "rules/scenario-check-before-run.md", "decisions/2026-12-28-one-path-for-writing-scenarios.md", "decisions/2026-12-28-guide-for-people-same-meaning-as-scenarios.md", "decisions/2026-12-28-board-prepares-the-review.md", "decisions/2026-12-07-board-shows-conclusions-and-human-work.md", "decisions/2026-12-07-online-rules-doubts-and-mcp-entry.md", "decisions/2026-12-24-notion-documents-as-sources.md", "decisions/2026-12-08-user-decides-session-scope-and-onboarding.md"]
---
# 人只定三类事，其余由 AI 按建议定并随时能改；等他的时候继续做；不再请人同意场景；看板首页只有要你选的、AI 替你定的、结果

## 背景

使用者指出：用 Flow Board 的一个核心要素是降低决策的成本。查 cw2「知识库未回答问题」这份需求在 2026-12-28 晚上到 29 日早上的过程：

- **问得太多。** 分三次问了 15 个口径，全部写着“建议按现在的做法定”。会话自己只提醒了 3 条值得看，最后 2 条自己写着“几乎不会发生”。例子有“人数、次数、最近提问时间都相同，谁在前”。
- **一件小事让全部工作停下。** 夜里又问了 3 件事，会话已经写明 15 条场景不受这 3 件事影响，仍然等到早上有了答复才开始验收，隔了 5 个半小时。
- **同一件要动手的事反复提醒。** 重新连接店铺提醒了 4 次。“待人处理”没关的 148 条多数是机器故障；13 条受阻其实是一个原因（开发环境的模型账户没有余额），每条却写了不同的说法。
- **同意场景是走过场。** 使用者多次说过不会逐条看场景，但不点同意就不能执行。
- **看板按工具内部的对象分页。** 十一个页签都在说“这里存着什么”，没有一处回答“要我定什么、结果怎么样”。

人在对话里定得很快，常说“都按建议，只说例外”。费时间的是问得不分轻重、分几次问、问了就停。

服务于首要价值的两件事：要定的事让业务规则跟着对话更新，取消同意让 AI 验收不再等一个不起作用的步骤。

## 决定（使用者，2026-12-29）

1. **只请他定三类事**：AI 拿不准的和资料互相矛盾的口径；花钱、上线、删数据这类难以撤回的；只有他本人能做的。其余由 AI 按建议定，每件一行告诉他，随时能改（decisions/2026-12-29-tell-every-visible-decision.md）。
2. **集中说，同一件只说一次**：写完规则、核对完再发一条消息。之后新发现的先按建议做；难以撤回的仍然等他定。
3. **等他的时候继续做**：不受影响的工作照常进行，答复和建议不同时再改。
4. **没意见就全按建议**：每件写明建议、理由、选另一种会怎样；他只说要改的那条，在对话里或看板上回答都算数。
5. **不再单独请他同意场景**：该定的定完，AI 就开始验收。
6. **看板打开只有三块**：要你选的、AI 替你定的、结果，只讲当前迭代（decisions/2026-12-29-home-and-bar-follow-one-iteration.md）。

怎样登记、引用和推导见 rules/choices-asked-once-and-cited.md，场景什么时候能执行见 rules/scenario-check-before-run.md。

实施时定下的取舍：

- **口径存疑仍只由人决定**：靠这条规则的部分等他决定，其余接着做。
- **使用者定下的口径写进产品资料**：回答要定的事时，他选的那句就是写进去的原文，不再请他看一遍；他主动改口径或决定口径存疑时，写之前仍给他看原文。AI 替他定的不写进资料，看板也不核对这类规则有没有写进资料。
- **资料变了时跟着资料改**，在答复里写原来怎样、现在怎样。
- **验收环境不每次都问**：用他说过的；没说就接着用这个分支上次验收的环境，发起后告诉他；从没验过才问一次。
- **别的分支也在改同一条规则时**照自己的资料写，告诉他，合并时由他定取哪一版。
- **看板提交时逐件写明页面上显示的每一件**，免得把打开页面之后才登记的也算成按建议。
- **只做一次的难以撤回的事做完就关掉**，不写进规则；其余定下的都写进规则，场景的预期才有出处。
- **只在他定的和 AI 原来的做法不同时提示“还没照着做”**；照建议答的不提示。
- **场景文件读不出来的分支**只写在对话里说哪句话；它名下要人动手的事等读得出来再列，先做了也接不下去。

## 备选

- 只把页面重新排版、把说明写得更好看：人要做的决定一件没少，使用者当场否决。
- 问题分“重要”“一般”两档都拿来问，由人自己跳过一般的：分档也要读，成本没有降下来。
- 设一个时限，到时间没有答复就按建议：没有答复时工作本来就按建议在做，不需要时限。
- 保留同意，改成“验收通过后一次同意”：同意仍然不代表看过；他真正要看的是定了哪些口径和结果。
- 由程序判断该不该问：会不会改变用户平常看到的结果，只有懂业务的会话能判断；程序只管告诉过没有、答复写进规则没有。

## 后果

- 业务记录库升到格式 17：新增 `choices`，删除 `approvals` 与 `questions`。同一产品的各台机器一起升级；旧的同意记录只留在升级前的备份里。
- 老场景（已上线、有过结果或上线过）不受影响；还没核对过的新场景显示“待核对”，核对过就能执行。
- 首页的结论只到本迭代；历史、证据和单条场景仍在工作台。

## 放弃过的做法

- 新场景要使用者在审阅页或对话里同意后才能执行，同意记录按场景编号保存，可以撤销
  放弃原因：使用者不逐条看，同意不代表看过，却让验收停下来等；漏没漏由没参与编写的会话核对（使用者 2026-12-29）
  重新考虑的条件：无
  来源：decisions/2026-12-28-one-path-for-writing-scenarios.md；本条目
  关键词：同意场景、整批同意、draft approve、撤销同意、待审、approvals、审阅
- 说明里单列“要你定的”，由使用者看说明时回答
  放弃原因：要等场景写完、核对完、说明写好才看得到，问得太晚；一份说明最多见过十几条，不分轻重
  重新考虑的条件：无
  来源：decisions/2026-12-28-guide-for-people-same-meaning-as-scenarios.md；本条目
  关键词：说明里的问题、有疑问、unspecified.md
- 会话用 `ask` 把问题挂到看板，测试同学在“收件箱与待答复”里答复，会话用 `answers` 取
  放弃原因：没有人用过（cw2 记录库里 0 条）；它不带建议、不说不回答会怎样，也不知道答复写没写进规则
  重新考虑的条件：无
  来源：decisions/2026-11-10-v10-workbench-and-human-review.md；本条目
  关键词：向测试同学提问、待答复、questions、api/answer
- 顶栏平铺工作台、审阅、业务 SOP、线上口径等十一个页签，打开看板停在工作台
  放弃原因：按工具内部的对象分，人找不到要自己做的事；切换页签还要重新选分支
  重新考虑的条件：无
  来源：使用者反馈（2026-12-28、2026-12-29）；本条目
  关键词：页签、导航、顶栏、工作台首页
