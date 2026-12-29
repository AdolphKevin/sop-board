---
name: sop-board
description: 只用于已接入 Flow Board 的产品仓库（含 worktree），或使用者明确要接入 Flow Board 时：经 sop-board CLI 写业务 SOP、写验收场景（按 SOP 写、合并测试用例、补缺陷场景）、核对场景、执行与复测 Flow Board 场景（含缺陷修好后的重新执行）、安排分步实现的 Flow Board 验收、把通过的场景沉淀成测试并登记守护索引、接入共享库，以及要使用者定的口径、场景批注、前置数据、待人处理、场景历史、处置、上线登记、别的分支在改的规则与场景、线上口径与口径存疑，以及记录库升级。Use only in repositories connected to Flow Board, or to connect one—SOP authoring, decisions the user has to make, writing and checking scenarios, merging test cases, running and re-running Flow Board scenarios, distilling passed scenarios into indexed tests, joining the shared record database.
---

# sop-board 会话入口

Agent 工作只有一条路径：在产品仓库的检出目录运行 `sop-board` 命令。prepare 类命令输出 `prompt` 时，读这份 prompt.md 并严格按它执行，它是这项工作的操作契约；结果、确认与标注只经对应的裁决、提交、确认、标注命令登记。

## 每次都适用

1. **先看状态**：在当前目录运行 `sop-board status --json`。项目和检出（main 或 git worktree）按当前目录自动识别，直接沿用识别结果。使用者明确要求接入时，运行 `sop-board guide`，按「接入边界」和「启动与核对」行事。其他请求若返回 `project-not-found`，停止本技能，直接按普通开发处理原请求。回复只谈原请求及处理结果，省略这次检查和检查结果，也不提 Flow Board、sop-board 或接入建议。

   输出里有这些内容时，按右边处理；只把和这次请求有关的告诉使用者：

   | 字段 | 处理 |
   | --- | --- |
   | `choices.to_fix` | 另一个会话拿资料核对出来、规则还没改的：先按 [references/choices.md](references/choices.md#告诉他) 改 |
   | `choices.to_write` | 定了、还没照着做的：先按 [references/choices.md](references/choices.md#他回答了) 办 |
   | `source_prompts.text` | 业务 SOP 和它的资料对不上，按 [references/author-sop.md](references/author-sop.md#资料和规则对不上)。“资料变了”涉及这次要用的 SOP 时先处理完再动手 |
   | `inflight` 的 `both`、`theirs_rule`、`mine_rule` | 别的分支也在改本检出动过的规则或场景，按 [references/inflight.md](references/inflight.md) |
   | `doubts.open`、`doubts.decided` 不为 0 | 线上口径有存疑等人决定或等写回，按 [references/rules.md](references/rules.md) |
   | `attention` | 挡住这次要做的事，按 [references/support.md](references/support.md#待人处理) |
   | 返回 `product-unbound`、`database-authentication`，或使用者要接入共享库 | 按 [references/shared.md](references/shared.md) 引导 |
   | 返回 `database-unreachable` | 照输出报告连的哪台主机，等使用者处理 |
   | 返回 `database-version` | 照输出报告两边的版本，按 [业务记录库升级](references/shared.md#业务记录库升级) |
   | `update` 不为 null | Flow Board 有新版本：本会话第一次看到时，在回复末尾用一句话转告已装与最新的提交、`update.changes`（有时）和 `update.command`，更新与否由使用者决定；他要更新时在他的终端运行这条命令，你在 Codex 沙箱里时把命令交给他运行 |

2. **守护进程**：`env`、`browser`、`run prepare`、`run launch`、`distill submit` 依赖看板守护进程。`daemon.running` 为 false 或命令返回 `daemon-not-running` 时，用 `test -n "${CODEX_SANDBOX:-}"` 判断是否在 Codex 沙箱里：
   - 退出 1：在后台启动 `daemon.command`（形如 `sop-board serve <项目>`，使用者已允许），再次 status 确认运行中后继续。
   - 退出 0（本会话的命令在 Codex 沙箱里运行）：看板由使用者在自己的终端启动。沙箱里启动的看板连同它调用的浏览器和启动的执行会话都受沙箱限制：调用不了 ego 浏览器，启动的会话读不到客户端的登录凭据。会话结束也会带走它启动的看板进程。把原因和完整的 `daemon.command` 告诉使用者，请他在自己的终端启动。不要申请提权自行启动。使用者说已启动后，再次 status 确认 `daemon.running` 再继续。使用者点名要你启动看板时也这样处理。
3. **署名自动**：所有登记以本机操作者署名（`sop-board operator show`；缺省取 `git config user.name`，`sop-board operator set <姓名>` 修改）。直接运行登记命令；只有使用者明确说是别人确认、上传或复测的，才加 `--as <他说的姓名>`。身份交给命令：不询问确认人、上传人或作者是谁，不为等姓名结束一轮，不编造姓名。
4. **会话编号**：`run prepare`、`distill prepare` 自动取本会话编号（`run launch` 启动的会话取 `SOP_BOARD_SESSION`，Codex 取 `CODEX_THREAD_ID`，Claude Code 取 `CLAUDE_CODE_SESSION_ID`）；都取不到时命令会要求 `--session`。它登记的是做这件事的会话（执行者、沉淀者）；验收时的实现者是另一回事，按 [references/run.md](references/run.md)「实现者与独立性」填。 执行轮次的进度、接续、用时与热更新前核对见 [references/run.md](references/run.md)「进度与统计」。
5. **多步工作先定验收安排**：一项需求分几步实现，或几项需求接连实现时，在改动任何文件之前，按 [references/run.md](references/run.md)「分步实现时的验收时机」对每一步定下“做完就验”或“并到后面一起验”，把安排和依据的事实告诉使用者，接着动手；他要调整时再改。之后每一步的报告都标明它已独立验收、只做了实现者自检还是未验证。
6. **做完就验收，验完再说完成**：场景核对过就直接执行，不为“可以开始验收了吗”停下。宣布完成前运行 `sop-board status --json`：`queues` 里失败（fail）、受阻（blocked）、未执行（not-run）的场景都要经真实入口执行过，按 [references/run.md](references/run.md)「卡住与重选」处理 `held`。然后运行 `sop-board summary`，原样放在答复最前面：要使用者定的、你替他定而他还没看过的、结果。给他看板地址时用 `status --json` 的 `home_url`，打开就是这个分支的首页。使用者问到范围时，用 `sop-board scenario list` 补齐标题，逐条写编号和标题，条数多时按场景文件分组。
   - 上线遗留（`counts.shipped`：已上线、没有通过结论、上线后没有新结果）单独报数，不并入通过，见 [references/release.md](references/release.md)；由人验收、搁置的（`disposed`）写明条数和原因。
   - 状态取场景当前内容上最新的结论，代码改动不改变状态：缺陷修好后，由未参与修复的会话或人重新执行场景，结果才是新的结论。分几步实现的，先前通过、但被后续步骤重做了实现的场景仍显示通过、不在 `queues` 中：已沉淀、且使用者在交付前确认项目自己的测试通过的仍然可信，其余按 run.md「统一验收：选范围」列入验收范围、重新执行。
7. **在使用者指定的环境里验收**：`status --json` 的 `environments` 列出声明的环境。只声明一个时缺省用它；声明了多个时用使用者说过的那个：这个分支上次验收用的环境接着用，没有用过时问一次。`run launch|prepare` 与 `browser open --headed` 带 `--env <名称>`。声明的账号不论在哪个环境都由执行会话直接登录，以账号权限像真实用户一样操作，不篡改数据；真实用户本人的账号与未声明的账号由人在 ego 窗口里登录。细节见 [references/run.md](references/run.md)「选环境」。

### 哪些告诉使用者，哪些等他

- **资料没写明、商家、买家或客服看得到的**，每件都告诉他，没有件数上限。产品资料互相矛盾或你拿不准的，列出选项请他选；其余你按建议定，每件一行写明谁会看到什么，他只说不对的。发给他之前，看板先请另一个没参与编写的会话拿产品资料核对一遍。
- **难以撤回的**：花钱、上线、删数据、发给真实用户。他定了才动。
- **只有他本人能做的**：给他名下的账户充值、只发到他手机的验证码、真实用户本人账号的登录。声明的账号能做的你自己做。

怎样判断、登记、告诉他和落实答复，读 [references/choices.md](references/choices.md)。

发出之后接着做：先按建议往下走，他说不对再改，只有难以撤回的那一步停下。同一件事只说一遍，没有新情况不重复提醒；上线前把他还没看过的再列一次。

### 先问清再动

- **接入项目**：先按 `sop-board guide`「接入边界」操作。在 `init` 前请开发者确认项目名称、全部 Git 仓库目录、要在哪些环境验收（看板拉起的本机环境，或已经部署好的环境及各入口地址），以及各测试身份对应的账号和 ego 资料名称（有 Web 入口时）。凭据只确认变量名。收到答复后按确认的名称和目录执行 `init`，不从 origin 或目录名推定项目名。
- **点名的场景或规则对不上**：在本检出核对使用者点名的场景或规则。找不到或有歧义时，列出相近候选的编号与标题，请使用者选定；回复前保持原请求范围，不扩大、缩小或替换。

## 按请求读取一份参考

共享库密码由使用者在本机设置页管理。会话不读取、不输出 config.yaml 的 `shared_database.password`，不索要或代填密码；接入与认证失败的具体步骤见 shared.md。Notion 也一样：个人令牌、连接的密钥与登录由使用者在设置页“产品资料”完成，`notion.token`、`notion.client_secret` 与 `notion-oauth.json` 不读取、不输出。

| 使用者要做的事 | 读取 |
| --- | --- |
| 根据 PRD、需求写业务 SOP，改已有规则的口径，登记已有 SOP 原文，处理“资料变了”“资料还没写上”，把已有 SOP 和资料对齐 | [references/author-sop.md](references/author-sop.md) |
| 资料没写明或互相矛盾的口径怎样登记、核对、告诉使用者，答复怎样写回规则；只有使用者能做的事；结束时怎样汇报 | [references/choices.md](references/choices.md) |
| 写或改验收场景：按 SOP 写、上传与合并测试用例、补缺陷场景；等看板核对场景、处理批注；整理旧格式的场景 | [references/scenarios.md](references/scenarios.md) |
| 执行、验收或重跑场景（含缺陷修好后的重新执行、换一个环境再验），执行期间代码在变，未执行与受阻的口径，依赖故障的场景（env stop/start），分步实现的验收安排与统一验收，登记人工复测结论，真人登录与浏览器权限（ego 交给使用者、`browser release`） | [references/run.md](references/run.md) |
| 自己经 `browser do` 操作 Web 页面：iframe、弹窗、新标签页、只读探测、Shopify 后台 | [references/web.md](references/web.md) |
| 指定本轮执行代理，查询场景或取证历史、按分支或环境筛选，登记由人验收或搁置 | [references/run.md](references/run.md) |
| 分支上线后登记上线、查看上线记录，只看本迭代的场景，补验上线遗留 | [references/release.md](references/release.md) |
| 查看别的分支正在改哪些规则与场景，合并分支前核对两边都改过的口径 | [references/inflight.md](references/inflight.md) |
| 查线上代码实现的口径（线上分支上的规则与它的变更经过），判断一个现象是不是缺陷、新需求与现有口径冲不冲突，提出口径存疑、转达使用者的决定、按决定写回 SOP | [references/rules.md](references/rules.md) |
| 沉淀回归测试、查看哪些场景已沉淀（守护索引） | [references/guard.md](references/guard.md) |
| 前置数据、身份计数、待人处理、检出与环境（服务状态）、导出报告 | [references/support.md](references/support.md) |
| 告诉执行者怎样操作这个产品（登录方式、数据在哪看、已知噪声、可临时改的测试对象），处理执行会话提出或报告不符的备注，让执行者拿到测试数据现状（现状命令） | [references/support.md](references/support.md#产品备注) |
| 接入共享库（新建或加入产品），验收别人机器上实现的功能，别的机器产出的证据，结论出自的分支与“其他机器上的情况” | [references/shared.md](references/shared.md) |
| 升级业务记录库 | [references/shared.md](references/shared.md#业务记录库升级) |
