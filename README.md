# Flow Board

**让另一个 AI 像真实用户一样，把整个产品验收一遍。**

Flow Board 的首要价值是两件事：让 AI 像真实用户一样按业务场景验收产品；业务规则跟着对话更新。

- **工具运行在你的本机**：看板、`sop-board` 命令和执行验收的 AI 会话都在开发者自己的电脑上。
- **被测产品在哪个环境由你指定**：本机、测试环境还是生产环境，验收前说一声。看板只用你声明的入口地址；只有声明了 adapter 的“本机”环境由看板启停。声明的测试账号不论在哪个环境都由 AI 直接登录，以账号权限像真实用户一样操作，不篡改数据。

AI 写代码快了以后，有两件事跟不上：

- **验收**：每改一次，都该有人像用户一样把相关流程走一遍。人手走不过来，单元测试又只覆盖改动的那几处。
- **文档**：规则口径改得勤，写好的文档很快过时；AI 照着旧文档写，写出来就是错的。

Flow Board 的做法：

- **另一个 AI 去验收**：在 Claude Code 或 Codex 里说一句“开始验收”，看板另起一个 AI 会话，用测试账号按业务场景操作真实页面和接口。每条结论附着用户看到的内容：页面截图，接口与命令的原样响应和输出，以及执行它的 AI 逐条写下的实际所见。失败时带上页面或响应里的请求编号，开发拿它到项目自己的日志与链路追踪里查。
- **验收和写代码分开，人来复核**：失败的场景修好后，换一个 AI 再验。经真实入口独立验收的通过就是场景的结论，同时列进“待人工复核”；测试同学看过截图与原样响应，标通过、不通过、阻塞或需求变更，人工标注随即成为最新结论。
- **业务规则跟着对话更新**：你在会话里说的规则，由 Agent 写进看板“业务 SOP”页，每条附上出自哪句原话；拿不准的写成问题等人答复，答复人和日期也记在页上。
- **规则变了，结论跟着变**：Agent 按新规则改验收场景，新场景先是草稿，经人同意才执行；场景内容一改，原来的通过就不再算数，回到未执行。看板上的规则和“通过”，对应的都是现在在用的那一版。
- **验过的不用再验**：通过的场景可以写成自动测试，看板记下每条场景沉淀成了哪些测试。只改了代码、规则没变时，由项目自己的 CI 跑这些测试发现回归，不需要 AI。

命令名为 `sop-board`。

## 安装

把仓库地址交给你平时用的 Agent（Claude Code 或 Codex），说一句：

> 按 https://github.com/AdolphKevin/sop-board 帮我装上 Flow Board，接入当前项目。

它会按下面的步骤安装，再按 `sop-board guide` 带你接入项目；接入时需要你提供环境和测试账号。

自己安装：

```sh
uv tool install git+https://github.com/AdolphKevin/sop-board.git   # 或本仓检出路径
sop-board skills install                    # 安装随包技能到 Codex 与 Claude Code
# 有 Web 入口时另装 ego 浏览器（ego lite），确认 ego-browser 在 PATH 上，在 ego 窗口里为各身份建好资料
sop-board init demo /path/to/app /path/to/lib
sop-board guide                             # 按指引写 config.yaml（入口与环境）、本机环境的 adapter、产品备注与测试数据现状命令
sop-board serve demo --lan                  # 看板守护进程：工作台、本机环境、浏览器、无头会话
sop-board check
```

从 Git 安装的，仓库有新提交时，会话里的 Agent 用到 Flow Board 时会转告“有新版本”，附改动页和更新命令（`uv tool upgrade sop-board && sop-board skills install`，再 `sop-board restart <项目>`）；更新与否由你决定，旧版本照常可用。`sop-board --version` 也会当场查一次。

装好以后，在产品仓库的 Codex / Claude Code 会话里直接说“开始验收”“这条规则改成……”“把通过的场景写成自动测试”“合并收件箱里的用例”“这几步改动怎么安排验收”，随包 `sop-board` 技能会调用对应命令。

## 它怎么做到的

<p align="center"><img src="docs/assets/how-it-works.svg" alt="业务规则跟着对话写进 SOP 与场景，随分支走；AI 在你指定的环境里像真实用户一样验收；看板只记事实（分支、环境、时间、谁验的、截图）；测试同学看截图与原样响应复核；通过的场景沉淀成项目自己的测试，看板只记索引" width="100%"></p>

- **业务变了才重验**：哪些场景要验收由场景内容决定，代码改动不让已有的通过失效；代码回归交给沉淀出来的测试，由项目自己的 CI 发现。
- **场景文件是唯一真相**：场景 YAML 放在产品仓库，随分支与 worktree 走；会话直接编辑，开发者审核提交。看板按场景内容指纹记录结果，结论只记分支、环境、时间、谁验的（执行者与独立性）和截图、原样响应这些事实。
- **一条路径**：所有 AI 工作都经 `sop-board` 命令完成。看板上的“AI 重跑”只是用同一份技能启动一个无头会话。
- **多 worktree**：同一项目的 main 与各个 git worktree 自动识别为不同检出，环境与端口、受阻与跳过各自隔离，结论旁标出它出自的分支。
- **环境由你声明和指定**：环境是你起的名字（本机、test、prod），写明各入口在那里的地址；只声明一个时缺省用它，声明了多个时用 `--env` 指定，没说用哪个时会话先问你。每条结论标出它在哪个环境取得，要不要换个环境重验由你决定。
- **本机环境按产品来**：“本机”由看板按检出拉起，仓库与服务只是搭环境的材料，不要求全部在运行；用不到某个服务的场景照常执行，所选环境暂时不具备条件的场景记未执行（不改变状态），意外故障才记受阻。需要依赖故障的场景在本机用 `sop-board env stop|start <服务>` 模拟，提交时自动恢复；测试、生产环境看板不启停，这类场景记未执行。
- **身份浏览器用 ego**：每个身份是 ego 浏览器里一份资料上的任务空间（各检出共用，多个身份可以共用一份资料），看板经 `sop-board browser do` 替会话操作它；真实用户本人的账号与未声明账号的登录、只发到本人设备的验证码和浏览器弹出的权限请求由人在 ego 窗口里处理后交还。
- **自动署名**：登记以本机操作者（缺省 `git config user.name`）署名，会话不再反复询问确认人；草稿的确认人是在看板上同意它的测试同学。

## 多人共享验收记录

一个研发验证过的场景，另一个研发启动同一个产品后也能看到。做法：在一台常驻机器上起 PostgreSQL（部署与备份见 [参考手册](docs/reference.md#12-多人共享共享库产品与机器)）。每台机器在本机看板“设置 → 共享库”填写连接与密码、测试连接，再选择加入或新建产品。密码保存到本机数据目录的 config.yaml（权限 600），页面只显示“已保存”；也可照旧省略密码配置，用 `~/.pgpass` 提供。会话会给出设置页链接，由使用者操作，不经手密码。已写好连接、尚未绑定的项目仍可用：

```sh
sop-board init demo                         # 列出共享库里的产品（不自动绑定）
sop-board init demo --new                   # 第一个人新建产品；其他人 sop-board init <项目> --join <产品 ID>
```

结论（Agent 通过与失败、人工标注）在产品内共享、不分分支与环境，状态取场景当前内容上最新的一条并标出分支、环境与时间，工作台、`status` 与报告可按分支、按环境筛选；环境的名称、说明与入口地址随产品共享，新成员加入时预填；受阻与跳过只影响产出它的机器和检出；证据文件留在产出机器上，别的看板经产出机器的看板（`--lan`）读取。没配共享库时一切照旧在本机 SQLite。

## 全团队查线上口径

测试核对一个现象是不是缺陷，产品与项目经理整理新需求，都要对照线上代码现在实现的业务规则。在 config.yaml 的 `scenarios.online_branch`（或本机设置页“仓库与场景目录”）写线上代码所在的分支，看板的“线上口径”页就给出这个分支上的业务规则：线上原文与出处、每条规则哪次提交改的和改之前的原文、别的分支正在改成什么、验证它的场景与状态。

口径没写到、有歧义或应当调整时提出**口径存疑**：谁都可以提，只由人署名决定，开发者的会话把决定写回业务 SOP 后关闭。取一条口径时会同时给出它还没写回的存疑，agent 不会拿着有歧义的口径去实现。

团队成员的 agent 经 MCP 接入同一份内容：找一台常开、内网地址固定的机器带 `--lan` 运行看板，成员在自己的客户端加上它的地址（页面上列出命令）：

```sh
claude mcp add --transport http flow-board http://<看板内网地址>:8787/mcp   # Claude Code
codex mcp add flow-board --url http://<看板内网地址>:8787/mcp               # Codex
```

agent 可以查口径、查场景和提出存疑。只有人在对话里明确做出决定后，agent 才能用 `record_decision` 转达，并署做决定的人的姓名。常驻 Agent 在一条需求的存疑都定下后，用 `settle_doubts` 把决定写回本机检出里的业务 SOP 并关闭存疑，校验与 `sop submit` 相同。[MCP 工具与返回字段](docs/reference.md#14-mcp-入口)

## 角色与入口

| 谁 | 在哪里 | 做什么 |
| --- | --- | --- |
| 测试同学 | 内网工作台 | 按场景查看四要素与证据，按“待人工复核”筛选复核 Agent 独立通过的场景，复测标注（通过、不通过、阻塞、需求变更）；在“草稿”筛选中对照检查清单与 SOP 规则原文审阅草稿，批注或逐条、按节点同意（草稿由会话确认，确认人是同意人）；答复问题、上传用例或 SOP |
| 测试、产品、项目经理 | 内网“线上口径”页，或自己的 agent 经 MCP | 查线上口径与变更经过，核对疑似缺陷、整理新需求，提出存疑。在页面署名决定，或在对话里明确决定，由 agent 经 MCP 转达并署做决定的人的姓名 |
| 开发者 | 本机工作台、终端 | 启动守护进程、AI 重跑、沉淀、审核并提交会话的改动，修复缺陷；让会话把口径存疑的决定写回业务 SOP |
| AI 会话 | 产品仓库中的 Codex / Claude Code | 写 SOP、合并用例、执行场景、复验、沉淀测试 |

## 常用命令

| 场景 | 命令 |
| --- | --- |
| 看状态 | `sop-board status`（`--branch <分支>` 只用该分支的结论） |
| 执行待执行场景 | `sop-board run prepare` → 按 prompt.md 执行 → `sop-board run submit --run N` |
| 让独立会话执行 | `sop-board run launch --scope <场景>…`，`sop-board run wait` |
| 把通过的场景沉淀成测试 | `sop-board distill prepare` → 写测试与 guard.json → `sop-board distill submit`（写进 regression.yaml，留作未提交改动） |
| 修好缺陷后复验 | 按项目自己的流程修好后，`sop-board run launch --scope <场景>… --implementer <修复会话>` 由新会话重新执行 |
| 查线上口径、处理口径存疑 | `sop-board rule search <业务词>`、`sop-board rule show <规则引用>`；`sop-board doubt list`，写回时 `sop-board sop submit --file <SOP> --settles <编号>` |
| worktree | `sop-board checkout list`，`sop-board checkout create <名称>` |
| 真人登录、本人设备验证码与浏览器权限 | `sop-board browser open --identity <身份> --headed` 把任务空间交给你，在 ego 窗口里完成后 `browser release` 交还（标签页不关） |
| 看各服务状态、模拟依赖故障 | `sop-board env status`；运行中 `sop-board env stop <服务>` / `env start <服务>` |
| 接入共享库 | 首选本机看板“设置 → 共享库”；已写连接时，`init <项目>` 列出产品 → 使用者选择 → `init <项目> --join <ID>` 或 `--new` |
| 验收别人实现的功能 | `sop-board run submit --run N --implemented-by <实现者的操作者>` |

## 文档

| 文档 | 内容 |
| --- | --- |
| [`sop-board guide`](src/sop_board/guide.md) | 搭建项目：config.yaml、适配契约、产品备注与测试数据现状 |
| [docs/standard.md](docs/standard.md) | 业务验收与质量改进标准（唯一正文） |
| [docs/sop-guide.md](docs/sop-guide.md) | SOP 业务场景怎样写 |
| [docs/reference.md](docs/reference.md) | 命令、文件契约、状态、错误码；Web 场景与浏览器代理见 §6 |
| [.tw/decisions/](.tw/decisions) | 产品决定与取舍，用 `tw brief` 按任务读取 |
| [docs/verification.md](docs/verification.md) | 本仓自身的验收方法 |
| [docs/sop/](docs/sop) | 本仓现行验收场景集 |
