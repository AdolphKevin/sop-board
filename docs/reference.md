# Flow Board 参考手册

Flow Board（命令 `sop-board`）让 AI 像真实用户一样按业务场景验收产品。工具运行在使用者本机；被测产品在哪个环境由使用者指定：`config.yaml` 声明的环境写明各入口在那里的地址，看板只用这些地址，只有声明了 adapter 的环境“本机”由看板按检出启停。场景写在产品仓库的 YAML 文件里，Agent 会话经 CLI 在所选环境里准备、执行、逐条裁决并提交；看板守护进程负责网页、本机环境、ego 浏览器代理和本机无头会话。本手册只描述现行行为。验收口径以 [业务验收与质量改进标准](standard.md) 为准，搭建步骤见 `sop-board guide`，Web 操作见 §6。

## 1. 概念

| 概念 | 含义 | 存放 |
| --- | --- | --- |
| 项目 | 名称 + 若干 Git 仓库，是一台机器上对一个产品的搭建。仓库身份是规范化后的 origin（`host/path`，去掉 `.git`） | `~/.sop-board/<名称>/`（`project.json`、`config.yaml`、`board.sqlite3`） |
| 产品 | 共享的单位：多人协作时各机器的项目绑定到共享库里的同一个产品（ID + 名称）；没配共享库时项目自己就是产品（ID `local`） | 共享库 `products`；绑定在本机 `project.json` 的 `product` |
| 机器 | 一个数据根目录：生成一次的随机标识与显示名（缺省“操作者@主机名”）；记录里的“产出机器”都指它 | `<数据根目录>/machine.json` |
| 业务记录库 | 结果、标注、运行记录的业务部分、证据索引、收件箱、要定的事、批注、规则核对、处置、待人处理、产品备注与定义、上线记录与各检出进行中的改动：配了 `shared_database` 时是共享的 PostgreSQL，否则是本机 `board.sqlite3`，两者同一套表与 SQL | 见“数据库表” |
| 检出 | 项目各仓库的一套工作副本。`main` 是 config.yaml 登记的路径，槽位固定为 0；worktree 检出各有槽位 ≥1 | `checkouts` 表 |
| 场景文件 | 产品仓库 `scenarios.path` 下的 `*.yaml`，是场景的唯一真相。看板从检出目录现读（按 mtime 与大小缓存），从不回写。文件与节点是场景的存放位置和工作台的分组，不参与场景的身份 | 产品仓库 |
| 场景键 | 场景编号。编号在整个场景目录里唯一：两份文件出现同一个编号时两份都不合格（`scenario-file-invalid`，写明另一份文件）。命令、工作台链接、运行材料、守护索引都只写编号；写成 `<文件>#<编号>` 时返回 `scenario-not-found` 并提示只写编号。结果与标注另看指纹，处置另看分支，场景挪到别的文件、文件改名或合并，状态与历史不变；结果上保留登记时所在的文件名，只用于显示 | 场景文件 |
| 指纹 | `initial_state`、`steps`、`expected`、`forbidden_effects` 四要素的 sha256（换行统一为 `\n`）。改标题、优先级等不改变指纹 | 计算得出 |
| 产品快照 | 检出各仓库当前内容（含未提交、未跟踪文件）的摘要，只用于本机 adapter 环境：准备时与环境启动时的快照不同就重启环境。不记在运行、结果与标注上，不参与状态判定。场景目录、`snapshot_exclude`、`regression.yaml` 引用的测试文件不计入 | 计算得出，环境启动时的摘要记在本机 `environments` |
| 环境 | 使用者声明的被测环境（例如本机、test、prod），写明各入口在这个环境里的地址。只有名为“本机”的环境声明 adapter，由看板按检出拉起；其他环境的启停归环境自己，看板只用入口地址。见 §2“环境” | `config.yaml` 的 `environments`；名称、业务说明与非本机环境的入口地址随产品定义共享 |
| 运行 | 一次场景执行或复验，绑定检出、分支、环境、执行者与实现者；逐条登记通过与失败，受阻、跳过和未执行暂记本机，提交时登记并汇总服务停启。运行编号由本机分配 | 本机 `local_work.dir` 指向的目录（缺省 `runs/<编号>/`，占用时顺延后缀）；首次登记时写进业务记录库 `work`（机器标识 + 本机库标识 + 本机编号唯一），停启随之写进 `work.services` |
| 未执行 | 某次运行里某场景因本机暂时不具备条件没有执行：谁、什么时候、缺什么及原因类别。不参与状态推导，场景详情显示最近一次，报告在未执行范围里写出 | 运行摘要（`work.result.not_executed`） |
| 卡住 | 当前场景指纹有适用的未解决待人处理，自动运行暂时略过；显示状态仍按原规则推导 | 业务记录库 `attention`，见 §9 |
| 结果 | 运行中某场景的结论与证据，绑定指纹，记下产出机器、检出、分支（场景文件所在仓库的当前分支）、环境（运行所选的环境）、执行时间、执行者、实现者与独立性。通过与失败是结论，受阻与跳过是非结论。证据文件按 sha256 存在产出机器上 | `results`（kind=agent）；证据文件在数据根目录 `evidence/`，索引在 `evidence` 表 |
| 标注 | 人工复测结论（通过 / 不通过 / 阻塞 / 需求变更，可附缺陷链接、说明、复测人），都是结论，记下标注时看板的机器、检出与分支，以及所复核的 Agent 结果（`of_result`：工作台提交页面上看到的那一条，`mark` 命令取当前指纹上最新的一条）。环境可选：缺省取 `of_result` 那条结果的环境，可以改选或留空 | `results`（kind=manual） |
| 处置 | 当前分支的验收安排：由 Agent 验（缺省）、由人验收（`human`）、搁置（`shelved`）。由人验收或搁置须登记原因与署名；可以撤销 | 业务记录库 `dispositions`，按产品、场景编号及分支保存 |
| 守护索引 | 场景沉淀成了哪些测试：每条只有场景键、沉淀时的场景指纹与测试位置（仓库别名、路径、测试名）。随分支走；测试由项目自己的 CI 运行，看板不运行 | 产品仓库 `<scenarios.path>/regression.yaml` |
| 上线记录 | 分支上线时登记一次的事实：名称、时间、操作者、分支、说明、是否整体经人工验收，以及当时每条可执行场景的那一版（编号、指纹、所在文件与节点、标题与内容、当时的状态与所取的结论、上线分支上的处置）与每条 SOP 规则的原文。不改变任何场景的状态与历史，见“上线记录与迭代范围” | 业务记录库 `releases`、`release_scenes`、`release_rules` |
| 进行中的改动 | 每个检出相对线上分支进行中的改动：这个分支改过或新增的 SOP 规则与场景，连内容，没提交的也算。别的检出据此知道谁在改哪条规则与场景，见“别处在改” | 业务记录库 `inflight` |
| 线上口径 | 线上代码所实现的业务规则：场景仓库线上分支（`scenarios.online_branch`）上、与代码同一个提交里的业务 SOP 规则。与上线登记无关，合并进线上分支就是线上；见“线上口径与口径存疑” | 场景仓库的 `origin/<线上分支>`，按需 fetch 后只读，不切分支 |
| 口径存疑 | 对一条规则（或还没有规则覆盖的业务点）提出的疑问：口径没写到、有歧义，或有人认为应当调整。谁都可以提，只由人决定，决定写回业务 SOP 后关闭 | 业务记录库 `doubts` |

### 场景状态

状态不存储，每次从业务记录推导，只看当前指纹的记录。哪些场景需要执行由场景内容（指纹）决定，代码改动不改变状态。参与推导的记录：

- **结论**（Agent 的通过与失败、人工标注）在产品内共享，不分分支与环境：状态取当前指纹上最新的结论，状态旁标出它的分支（`branch`，不在任何分支上为 null）、环境（`environment`，没有记环境的人工标注为 null）与时间（`at`，执行或标注时间）。要不要换一个环境重新验证由使用者看着分支、环境与时间决定。
- **非结论**（Agent 的受阻与跳过）只取本机本检出产出的；别的机器与检出的显示在场景详情的“其他机器上的情况”（各处最近一次的受阻、跳过与未执行，每条写明产出机器、检出、分支、环境、时间与原因），不改变本机状态；报告不列。
- 先后只比较业务记录库分配的统一序号（结果、标注与运行记录共用一串），执行时间只用于显示。
- **筛选**：工作台、`status`、`scenario show|list` 与报告可以按分支、按环境筛选（CLI `--branch <分支>`、`--env <环境>`，接口与页面查询参数 `branch`、`environment`），两项可以同时给。筛选后状态、徽标、计数、历史与统计只用符合条件的结论推导；没有记环境的人工标注只在不按环境筛选时参与推导；非结论、处置与卡住的规则不变。筛选条件按结果上的字段（`branch`、`environment`）匹配，输出的 `filters` 写明生效的条件（没有筛选时为 `{}`）。
- **历史**与状态分开选取，新到旧，每条写明产出机器、分支、环境与时间，`current` 表示指纹与当前一致。当前内容上列出参与推导的记录：全部结论（筛选时只列符合条件的）与本检出的非结论，与状态同一组。旧内容上列出全部记录，包括别的机器与检出的受阻和跳过（筛选时只列符合条件的），标为旧内容：场景改过之后，旧内容上的历史不论出自哪个分支、环境与机器都列出，每条标出当时运行的分支与环境。通过率与人工确认率只用参与推导的记录（各指纹上的结论加本检出的非结论）。没配共享库的单机项目用同一规则。

| 状态 | 键 | 条件 |
| --- | --- | --- |
| 待核对 | `draft` | 新场景的规则、批注或归位还不合格。不能执行、复测、设置处置或进入上线记录 |
| 未执行 | `not-run` | 当前指纹没有参与推导的记录 |
| 通过 | `pass` | 最新记录为通过 |
| 失败 / 受阻 / 跳过 | `fail` / `blocked` / `skip` | 最新记录如此；人工标注不通过按失败、阻塞按受阻显示 |
| 需求变更 | `changed` | 最新记录是人工标注的需求变更；场景文件按新需求修改后指纹变化，回到未执行 |

**经真实入口的 Agent 独立通过**指 kind=agent、`independent`、`reused_from` 为空的通过。

**待沉淀**是徽标，只与通过并存：状态为通过，参与推导的记录中有经真实入口的 Agent 独立通过，且守护索引里没有该场景当前指纹的条目。**已沉淀**：守护索引里有该场景的条目，工作台与 `scenario show` 显示测试位置；条目的指纹与场景当前指纹不同时另标“测试对应旧内容”（`stale: true`）。已写进索引的条目不因状态或内容变化而删除，见 §7。

**待人工复核**也是徽标，可与待沉淀并存：状态为通过，且当前指纹最新一条记录是经真实入口的 Agent 独立通过。之后有任一人工标注即消失。

**带保留的通过**也是徽标：状态为通过，且最新一条结果写了 `reservation`。状态与通过计数不变；`status --json` 另给顶层 `reserved`（条数）与 `reserved_queue`（场景键），`review_queue` 把带保留的排在前面，其余按场景键。`scenario show` 的 `badges.reservation` 与工作台场景项的 `reservation` 给出保留意见原文，没有时为 null。人工确认率在 `agent_confirm_rate` 之外分别给出 `agent_confirm_rate_reserved`（样本带保留）与 `agent_confirm_rate_clean`（样本不带保留），口径同 §10。

老场景指编号在线上分支、在本产品有过结果或进过上线记录的场景。改规则不影响其执行资格。其余是新场景，须引用至少一条规则，引用的规则都存在、都已核对或与线上口径相同，规则和场景都没有未处理的批注（拿资料核对规则记下的不算），归位合格。满足条件即可执行（`confirmed`），否则为 `draft`，原因见 `reason`。没有声明线上分支或读不到时，本检出最近一次提交里已经有的也算老场景，在本检出用 `draft submit` 提交的除外。说明进度不影响执行。登记上线用 `--ref` 时，以指定提交上的规则和场景判断，没有声明线上分支时那个提交上的都算老场景。

### 处置

处置适用于可以执行的场景，与结论、场景指纹分开。分支指场景文件所在仓库的当前分支。只在分支名相同的检出上生效（共享库中同一产品的其他机器也看到）；其他分支的处置只在详情中提示，合并提交不会把处置带到目标分支。四要素变化后按新指纹推导状态，处置继续生效。人工验收用工作台的复测标注或 `mark` 登记结论；标注后处置仍保留。已有结果、徽标和守护索引继续按原有规则处理。

- `disposition set <场景键…> --kind human|shelved --reason <原因>`：至少一个键（场景编号）。原因去除首尾空白后须为非空文字。署名取操作者，没有 `--as`。对已有处置重新设置，直接替换种类、原因、署名与登记时间；即使种类和原因相同也重新登记。返回 `{ok, branch, dispositions}`。
- `disposition clear <场景键…>`：撤销本分支指定场景的处置，有权在本机操作的人都可撤销。返回 `{ok, branch, cleared, unchanged}`，两数组为撤销成功和原本没有处置的场景键。允许撤销已回到待核对的场景原有的处置。
- `disposition list`：无位置参数；返回 `{ok, branch, dispositions}`。只列当前检出扫描到的可执行场景在本分支的处置。场景回到待核对或移出检出时记录仍在，符合条件后再次可见。游离 HEAD 的 `branch` 为 null、列表为空，此时设与撤销返回 `disposition-branch-required`。
- 设与撤销先解析所有键并去重，再在一次业务记录事务中写入；键不存在或写成 `<文件>#<编号>` 时返回 `scenario-not-found`，对待核对设置处置返回 `draft-not-runnable`。任一项失败时整次请求无写入。键不在已读出的场景里、而场景目录有不合格的文件时返回 `scenario-file-invalid`，写明文件、字段与行号（场景可能就在那份文件里）。
- 单条处置对象为 `{kind, reason, by, at, branch}`（`at` 为带时区的 ISO 8601 时间）。`dispositions` 与 `status --json` 的 `disposed` 共用同一结构：按场景键排序的 `[{key, status, kind, reason, by, at, branch}]`，`status` 是当前场景状态；无记录时为 `[]`。设、撤销的输出数组也按场景键排序。
- `status --json` 的顶层 `total` 是所选范围内的合格场景数；`counts` 中各状态和 `queues` 只含没有本分支处置、也不是上线遗留的场景。始终返回 `counts.disposed: {human, shelved}` 与 `counts.shipped`（上线遗留，见“上线记录与迭代范围”）。看全部场景（`--scope all`）时，这三项加各状态计数等于 `total`；只看本迭代时 `counts.shipped` 仍是全部上线遗留，不算在 `total` 里。文字版显示“由人验收 N；搁置 M”，另列每条处置的键、状态、原因、署名和时间；状态旁标出它所取结论的分支、环境与时间（同 `latest`，未执行时不标）。待沉淀与待人工复核仍按各自规则计数。

卡住独立于处置与状态。`status --json` 顶层始终返回 `held`（无记录为 `[]`），每项为 `{key, fingerprint, cause, finding, attention, suspect_defect}`，每个适用条目一项，疑似缺陷优先，其余按场景键、待人处理编号升序。文字版列出同样的类别、缘由与编号。卡住本身不影响 `total`、`counts`、`queues` 与徽标；同时有处置的场景仍按处置规则计数，也可出现在 `held`。

### 上线记录与迭代范围

分支上线时在本机登记一次上线记录。登记只记事实，场景状态和历史保持原样。即使还没有上线记录，也可以按线上分支划分本迭代。

- **已上线**：场景当前内容（编号 + 指纹）在某次上线记录里，归到带它上线的那一次：一次上线带上线的是与上一次上线的快照相比新增或改过的场景版本（第一次上线是全部），内容没变、沿用下来的场景仍归在当初带它上线的那一次（同一版内容改走又改回时取最近带上线的一次）。上线时的状态、人工整体验收与上线遗留都取那一次。
- **本迭代**取这个分支自己新增或改过的场景，含待核对的。检出位于开发分支且能读到线上分支时，先取内容与线上和分叉处都不同的场景，再排除任何一次上线记录已经包含的版本、别的分支带来的版本。读不到线上分支时，改用本检出已经登记的进行中改动。此时若没有登记，或项目没有声明线上分支、当前就在该分支上，只按上线记录排除已上线版本。
- **别的分支带来的场景**：从还没上线的分支上开出新分支时，那边写的场景也在这个检出里。每一版内容（编号 + 指纹）第一次登记时的分支记进 `inflight_origins`，之后不改也不删。这一版由别的分支先写出，并且那个分支现在还在改这条场景，就算它带来的，包括那边已经又改过、这里还是旧的一版。那个分支合并进线上分支之后，一样的版本算已经在线上；它的检出被移除之后，归回本分支。内容在这里改过的算本分支的。归属只看谁先写出，检出切到别的分支再切回来、换一台机器检出同一个分支都不影响。
- **上线遗留**：已上线、现在的状态不是通过，而且上线之后（比较统一序号）这一版内容上没有新的结果或标注。上线遗留单列为“已上线”：登记时带 `--human-accepted` 的显示“已上线，人工整体验收”（上线时已有失败、受阻等记录的后面另写“（上线时<状态>）”），否则显示“已上线，上线时<状态>”。它们不计入各状态的计数与 `queues`，不列进受阻缺口与卡住的场景（待人处理条目本身仍在待人处理页），单列在 `counts.shipped` 与 `shipped_queue`（场景键），不进 `--scope pending`，不算 Agent 的通过；`total` 不变。上线之后有了新结果的按新结果算；有本分支处置的按处置计数。

命令（登记与删除只在本机，内网页面只能查看）：

- 登记页提供未看与待答清单。命令和 `POST /api/release/add` 登记成功后附上非空的 `unseen`、`waiting`，每项含 `id,title,line`，有未看或待答事项也能登记。
- `release add <名称> [--note <说明>] [--human-accepted] [--branch <上线的分支>] [--ref <分支、标签或提交>]`：保存每条可执行场景的那一版与场景目录里每条 SOP 规则的原文，缺省取当前检出的场景目录；`--ref` 改为取场景仓库里那个提交上的场景目录（如 `origin/main` 或发版标签），用 `git archive` 读出，不切分支、不动工作区，文件头与节点忽略格式外字段，其余校验和执行资格判断与工作区相同，上线以后已经在下一个分支上工作也能登记；找不到这个提交或它上面没有场景目录返回 `release-ref-not-found`。名称不超过 80 字、在产品内唯一（重名返回 `release-exists`），说明不超过 2000 字（不合格返回 `release-invalid`）；`--branch` 缺省取当前分支（给了 `--ref` 时取 ref 去掉 `origin/` 的写法），上线的分支已合并或删除时写它的名字，记下那条分支上登记的处置；`--human-accepted` 表示这次上线整体经人工验收。场景目录有不合格的文件返回 `scenario-file-invalid`，没有已确认的场景返回 `release-empty`。署名取操作者。输出 `{ok, release: {id, name, branch, note, human_accepted, by, at}, source, total, shipped, new, changed, states, without_pass, rules, drafts}`（`source` 为 `{ref, commit}`，没给 `--ref` 时为 null）。一次上线**带上线**的场景是与上一次上线的快照相比新增（`new`，编号不在上一次上线里）或口径变更（`changed`，指纹不同）的，第一次上线是全部：`shipped` 是带上线的条数，`states` 是这些场景上线时各状态的条数，`without_pass` 是其中不是通过的条数；内容没变、沿用之前上线的场景归在当初带它上线的那一次，不计入。`total` 是上线时全部可执行场景的条数（快照仍保存全部）。`rules` 为 `{total, new, changed, removed}`：上线时 SOP 规则的条数，与上一次上线相比新增、原文改过与删除的条数。`drafts` 是没进上线记录的待核对场景键。
- `release list`：`{ok, releases: [{id, name, at, by, branch, note, human_accepted, shipped, total}]}`，新到旧；`shipped` 是带上线的场景条数，`total` 是上线时全部可执行场景的条数。
- `release show <上线编号> [--scenario <场景编号>]`：`{ok, release, total, shipped, new, changed, states, without_pass, rules, scenarios}`，条数含义同 `release add`；`scenarios` 列出快照里的全部场景，每条为 `{scenario, file, node, title, fingerprint, state, label, result, disposition, change, today, today_label}`，`change` 是与上一次上线相比的变化：`new`、`changed`，沿用的为 null；`today` 是它与当前检出的差别：`same` 内容未变、`changed` 之后改过、`removed` 已不在场景目录。带 `--scenario` 时改为单条 `scenario`，另带那一版的 `content`。编号不存在返回 `release-not-found`，场景不在这次上线记录里返回 `scenario-not-found`。
- `release remove <上线编号>`：删掉登记错的上线记录连同当时保存的场景与规则，场景的状态与历史不受影响。输出 `{ok, removed: {id, name}}`。

**查看范围**适用于 `status`、`scenario list`、`report`、工作台和报告页。命令用 `--scope`，页面用 `scope`。缺省 `current` 只看本迭代，`all` 看全部，`release:<上线编号>` 看当前内容由那次上线带上线的场景。范围或编号无效时命令退出码为 2。输出 `scope` 含 `kind`、`label`，指定上线记录时另含 `release`。场景、各状态计数、队列和最新结果（`latest`）跟随范围。`status --json` 单列的 `counts.shipped` 和 `shipped_queue` 始终统计全部上线遗留。

`iteration` 按全部场景统计。选入本迭代的场景中，编号在线上分支或上线记录已有其他内容的计入 `changed`，其余计入 `new`。`inherited` 按来源分支列出 `{branch, checkout, count}`，本机没有该分支时 `checkout` 为 null。`shipped` 统计按线上基准或上线记录排除的场景，含本分支在分叉后没动过的旧版本。四类条数合计等于全部场景数。`releases` 同 `release list`。

场景项（`scenario list|show`、工作台）带 `release` 与 `leftover`：`release` 为 `{id, name, at, changed, state}`，`changed` 为 false 时是当前内容所在的上线，为 true 时是上一版所在的上线（另带那一版的 `fingerprint`），新增的场景为 null；`leftover` 为上线遗留的 `{release, name, at, state, human_accepted, label}`，不是上线遗留时为 null。`scenario list --status shipped` 列出上线遗留，按别的状态查找时不含它们。

### 别处在改

每个检出相对线上分支进行中的改动由看板登记到业务记录库，别的检出据此知道谁在改哪条规则与场景：

- **比较的底是线上分支**：`scenarios.online_branch`（见“线上口径与口径存疑”）上的内容是确认过的业务，线上分支自己不算在改，停在线上分支上的检出不登记。本检出与线上分支不同，是本分支在重新校对这条口径。没有声明线上分支时没有可比的内容，不登记，`note` 写明在哪里填；声明了但这次读不到时保持上一次登记的样子，`note` 写明读不到（原因只在本机给出）。线上分支与分叉处的规则、场景摘要按提交存在 `<数据目录>/online-index/`（一个提交一个文件，留最近用过的 16 个）。
- **进行中的改动**：场景当前内容（编号 + 指纹，含待核对）、SOP 规则当前口径（规则引用 `<SOP 文件>.md#R<n>` + 口径摘要）与线上分支上的不同，并且是这个分支自己改出来的：内容与分叉处（本检出与线上分支的 merge-base）相同的，只是还没合入线上分支后来的改动，不算。口径摘要把引用只留规则编号、去掉空白与反引号，只改引用写法（散文改成固定写法、区间展开、加反引号或空格）的规则不算。每项记下种类、对象、标题、内容（规则是原文，场景是标题、四要素与其余内容字段）、相关的规则引用（场景 `refs` 里固定写法的规则引用，或规则原文里引用的其他规则）、所在文件、机器、检出、分支、操作者与时间。没提交的改动也算；删掉的规则与场景不登记。
- **同步**：在 Codex 沙箱（`CODEX_SANDBOX` 非空）里取远端失败时，仅在该进程里报告原因，不更新 `online-fetch.json` 或 `sources-fetch.json`。读场景状态的命令与页面（`status`、`scenario`、`inflight`、工作台、业务 SOP 页等）每次读取时把本检出的改动与已登记的比较，不同才写入；场景目录有不合格的文件时保留已有登记。项目配置不合格时，场景状态查询保留已有登记，并暂停读取远端和同步。内容与线上分支相同（合并进了线上分支，或改了回去），或检出被移除（`checkout remove`）之后，登记随之消失。
- **别处**：别的机器，或本机别的检出。只列内容与本检出不同的（同一个分支在两处检出、内容相同的不算）；对方那一版已经与线上分支相同的不列。
- **相交**：`both` 是两边都改了、内容不同的规则与场景；`theirs_rule` 是别处改了规则、本检出进行中的场景引用它；`mine_rule` 是本检出改了规则、别处进行中的场景引用它。

每处改动的出处写成 `{machine, checkout, branch, by, at, change}`（下称出处；`change` 为“新增”或“改动”：线上分支上没有这个对象是新增）。

- `status --json` 的 `inflight`：`{baseline, note, mine: {rules, scenarios}, others, both, theirs_rule, mine_rule}`。`baseline` 是比较的底 `{branch, commit, committed_at}`；没有时为 null，`note` 写原因（有比较的底时 `note` 为 null）。`others` 按检出汇总：`[{machine, checkout, branch, by, at, rules, scenarios}]`；`both` 每项 `{kind, target, title, others: [出处]}`（`kind` 取 `rule`、`scenario`）；`theirs_rule` 每项 `{rule, title, others: [出处], scenarios: [场景键]}`；`mine_rule` 每项 `{rule, title, scenarios: [{scenario, title, …出处}]}`。文字输出在别处有改动时写一行“别处在改”，相交的逐条列出；没有比较的底时写“别处在改：不知道”与原因。
- `inflight list [--branch <分支>] [--kind rule|scenario]`：`{ok, checkout, changes, baseline, note, mine, others, both, theirs_rule, mine_rule}`，`changes` 每项 `{kind, target, title, file, here, mine, …出处}`：`here` 表示本检出也有这个编号，`mine` 表示本检出也在改它。
- `inflight show <场景编号 | <SOP 文件>.md#R<n>>`：一条规则或场景的各版内容 `{ok, checkout, kind, target, here, online, mine, others}`。`online` 是线上分支上的那一版 `{title, digest, content, source: {branch, commit, committed_at}}`（场景另带 `file`；线上没有、没有声明或读不到线上分支时为 null），`mine` 是本检出进行中的那一版 `{title, digest, file, content}`（本检出没在改为 null），`others` 是别处各版 `[{…出处, title, digest, file, content}]`。规则的 `content` 是原文，场景的是内容字段的对象。写法不对返回 `inflight-target-invalid`，对象不存在、别处也没有在改返回 `inflight-target-not-found`。
- `inflight conflicts [--branch <对方分支>]`：合并分支前用，`{ok, checkout, branch, both, theirs_rule, mine_rule}`；`both` 的每一项是 `inflight show` 的各版内容，`--branch` 只看别处这个分支上的改动。
- 场景项（`scenario list|show`、工作台）带 `inflight_elsewhere`：别处也在改这条场景的出处数组，没有为 `[]`（工作台的场景项没有时不带这个字段）。
- `sop prepare` 与 `draft prepare` 把别处进行中的全部改动连内容写进工作目录的 `inflight.json`：`[{kind, target, title, file, refs, here, …出处, content}]`。

合并分支之后不另排重验：内容等于某一方那版的场景沿用那一版已有的结论，内容是新的场景显示未执行。

### 线上口径与口径存疑

给不跟着场景执行的人与他们的 agent 用：测试核对疑似缺陷是产品不符合口径还是自己记的是旧口径，产品与项目经理整理新需求时对照现有口径。命令、看板页面（`/p/<项目>/rules`）与 MCP 入口（§14）读的是同一份内容。

- **线上口径取自线上分支**：`scenarios.online_branch` 声明场景仓库里线上代码所在的分支（如 `main`）。看板读 `origin/<线上分支>` 上场景目录里的业务 SOP 与场景文件，规则只认「业务规则」一节的 `R<n>` 小节（同 §9“业务 SOP”）。读取不切分支、不动工作树，与各检出当前在哪个分支无关。没有声明时返回 409 `online-branch-required`；本机没有 `origin/<线上分支>` 且取不到时返回 409 `online-branch-not-found`。
- **取得**：每次读取时距上一次 `git fetch origin <线上分支>` 超过 5 分钟就再取一次（超时 30 秒，不询问凭据）；`rule … --fetch`、页面的「重新读取」与 `POST /api/rules/refresh` 立刻再取，两次之间至少隔 15 秒。取不到时用上一次取到的内容，出处里写明没有取到（`fetch_error`：本机写原因，内网只写没有取到）。fetch 进行期间别的读取不等它，照常用上一次取到的内容；要求立刻重新读取的与还从没取到过的等它结束。记录在 `<数据目录>/online-fetch.json`。
- **出处**：每个回答都带 `source: {branch, commit, committed_at, subject, fetched_at[, fetch_error]}`，转述口径时带上分支与提交时间。
- **变更经过**：一条规则在线上分支第一父提交链上的各次变化（最近 60 个改过这份 SOP 的提交）：`added` 新增、`meaning` 口径变更（带改之前的原文 `before`）、`wording` 只改了措辞或引用写法、`removed` 删除；回看到了上限、读到的最早一版里已经有这条规则时，最早一条标“更早已有”。时间是合并进线上分支的时间。变更经过按文件路径回看：SOP 文件改名之后，只看得到改名那次提交起的变化（那一次记为新增），规则引用也随文件名变了，挂在旧引用上的口径存疑要对照新引用处理。
- **别的分支正在改**：取自进行中的改动（“别处在改”）里这条规则的各版：线上分支以外的分支上、口径与线上不同的，同一分支上内容相同的只列一次。线上分支自己不算在改。
- **搜索兼查未上线的口径**：搜索把线上分支上的规则与别的分支正在改的各版（同上一条的筛法，含线上还没有、分支正在新增的规则）放在一起按相关程度排序，每条标出是否已上线：已上线是线上分支上的原文，未上线是还没合进线上分支的那一版，带分支、改的人与登记时间。线上已有、分支正在改的规则，两版各算一条，相关程度相同时已上线的在前；分支那一版的摘要取与线上不同的行。分支上的内容来自各检出登记的进行中的改动：没有检出在哪台接入同一业务记录库的看板上读过状态的分支，搜不到。
- **验证它的场景**：线上分支上 `refs` 引用这条规则的场景都是老场景，状态取线上这一版场景内容（指纹）上最新的结论；没有结论、但这一版随某次上线登记过的写“已上线”（`shipped`）。线上有读不了的场景文件提到这条规则时，`unreadable: [{file, problem}]` 列出它们：里面的场景没有列出，“没有场景”因此未必是真的没有。
- **口径存疑**：`rule` 是规则引用（线上、本检出或进行中的改动里存在即可，否则 404 `rule-not-found`），没有规则覆盖时为 null；另有标题（一行，≤120）、说明（≤4000）、提出人、途径（看板、MCP 入口、命令）、提出时线上原文的摘要。状态 `open` 待决定 → `decided` 已决定、待写回 → `closed` 已写回。**决定只由人做**。人可以在看板页面署名提交，也可以在对话里明确做出决定，由会话用 `doubt decide --as <做决定的人>` 或 MCP 工具 `record_decision` 转达。两者都署做决定的人的姓名。署名是自己填的，看板不核验身份，也没有登录：内网上靠的是各人如实署名，谁在什么时候决定过什么都留着。写回之前可以改决定（以最后一次为准，此前各版留在 `earlier_decisions`）；没有人决定的不能关闭，已写回的不能再改决定（409 `doubt-state-invalid`）。提出之后线上这条规则改过的，带 `rule_changed: true`。
- **写回**：开发者的会话按决定改业务 SOP（维持现有口径并作了澄清的，澄清同样写进规则），`sop submit --settles <存疑编号>…` 在校验通过、更新确认记录之后关闭这些存疑（提交前先核对它们都已有人的决定，不合格时 SOP 不动）。常驻 Agent 经 MCP 的 `settle_doubts` 写回，校验与确认记录相同（§14）。本机看板的「已写回业务 SOP，关闭」与 `doubt close` 用于决定已经另行写进 SOP，或决定是原文已经写明、一个字都不用改的（`--note` 写明原文里回答这个疑问的那句话）。`sop prepare` 把还没写回的存疑写进工作目录的 `doubts.json`。
- 取一条口径时同时给出它还没写回的存疑：带“待决定”的，在人决定之前不按自己的理解实现；带“已决定，待写回”的，以决定为准。

命令：

- `rule list [--sop <文件>] [--fetch]`：目录 `{ok, source, total, sops: [{name, title, rules: [{ref, title, doubts}]}], incoming, doubts_without_rule}`。`doubts` 是这条规则上还没写回的存疑条数；`incoming` 是线上还没有、分支上正在新增的规则 `[{ref, title, branch, by}]`；`doubts_without_rule` 是没有规则覆盖、还没写回的存疑条数。`--sop` 给的文件不在线上返回 404 `sop-not-found`。
- `rule search <业务词…> [--limit 8] [--fetch]`：`{ok, source, query, matched, partial, present, missing, results: [{ref, title, sop_title, snippet, doubts, online, standing[, branch, by, at, change]}]}`，线上与别的分支正在改的口径一起按相关程度排序（见上文“搜索兼查未上线的口径”；`--limit` 须为正整数，超过 20 的按 20；查询最长 200 字，否则 422 `invalid-arguments`）。`online` 为 true 是已上线；为 false 时另带 `branch`、`by`、`at` 与 `change`（`added` 分支正在新增、`changed` 分支正在改线上已有的规则）。`standing` 是给人看的标注：`已上线`，或 `未上线：分支 <分支> 正在新增|正在改`。分支上新增、线上没有的 SOP，`sop_title` 是文件名。整句对不上时退一步只按出现过的字眼找。有字眼在口径里（线上与别的分支正在改的）未出现，或使用了部分匹配时，`partial` 为 true。`present`、`missing` 分别列出口径里出现、未出现的字眼。结果都不相关时，很可能没有规则覆盖这个业务点。
- `rule show <规则引用> [--fetch]`：`{ok, source, ref, online, rule: {sop, sop_title, number, title, text, cites, cited_by}, history: [{change, label, commit, at, subject, before}], changing: [{by, machine, branch, at, title, text}], scenarios: [{id, title, file, node, node_title, state, label, branch, environment, at}], unreadable, doubts}`。线上还没有、但有分支正在新增的规则也能查：`online` 为 false，没有 `rule` 与 `history`。写法不对返回 422 `rule-ref-invalid`，查不到返回 404 `rule-not-found`（写明那份 SOP 线上有哪些规则）。
- `doubt list [--state pending|open|decided|closed|all] [--rule <规则引用>]`：`{ok, counts: {open, decided, closed}, doubts}`，缺省列还没写回的（`pending`）。每条 `{id, rule, title, text, state, label, raised_by, raised_via, raised_at, decision, decided_by, decided_at, earlier_decisions: [{decision, by, at}], closed_by, closed_at, closed_note[, rule_changed]}`；`earlier_decisions` 是被改写掉的各版决定，旧到新。
- `doubt show <编号>`、`doubt raise --title … --text … [--rule <规则引用>] [--as 姓名]`、`doubt decide <编号> --text <决定原文> [--as 做决定的人]`、`doubt close <编号…> [--note 写到了哪里] [--as 姓名]`。输入不合格返回 422 `doubt-invalid`，编号不存在返回 404 `doubt-not-found`。
- `status --json` 带 `doubts: {open, decided, closed}`；文字输出在有还没写回的存疑时写一行“口径存疑：N 条等人决定，M 条已决定待写回”。

### 按场景查询

两个命令按当前项目和检出读仓库场景及业务记录，无需启动看板，输出本机 JSON。都接受 `--branch <分支>` 与 `--env <环境>`，按上文的筛选推导；查询使用同一套状态推导和历史规则，有处置的场景仍可用其当前状态查到。

- `scenario show <场景键>` 返回 `{ok, checkout, branch, filters, scenario, history}`。找不到或写成 `<文件>#<编号>` 返回 `scenario-not-found`；键不在已读出的场景里、而场景目录有不合格的文件时返回 `scenario-file-invalid`。单条 `scenario` 含下文清单项的全部字段，并加 `reason`（状态原因）、`latest: {branch, environment, at}`（状态所取那条记录的分支、环境与时间，未执行时为 null）、`badges: {distill, review}`（两个布尔值）、`guard`（守护索引里该场景的条目 `{fingerprint, tests: [{repo, path, name}], stale}`，没有时为 null）、`other_dispositions`（其他分支的处置对象数组，按分支排序）、`held`（该场景当前适用的待人处理，见 §1）。
- `history` 列出 Agent 结果（`kind: agent`）与人工标注（`manual`），按上文的历史规则选取，依 `at` 表示的时间倒序，同一时间按业务记录序号倒序。每条含 `kind, id, at, status, independence, executor, branch, environment, machine, fingerprint, current, finding, note, cause, suspect_defect`；只有已登记的 Agent 结果可能有原因类别和疑似缺陷。`at` 取实际执行或标注时间；`current` 表示指纹与当前一致。Agent 的 `executor` 为会话，人工为标注人，未署名为 null。`machine` 为产出机器显示名，无显示名用机器标识；`branch` 无分支为 null；`environment` 是结果所在的环境，没有记环境的人工标注为 null。独立性沿用 §5，仅适用于 Agent；人工的 `independence` 为 null。结果与标注不记产品快照与提交号。
- `scenario list [--status 状态] [--file 文件] [--since YYYY-MM-DD] [--ref 引用] [--text 文字] [--branch 分支] [--env 环境] [--scope 范围]` 返回 `{ok, checkout, branch, filters, scope, scenarios}`，按场景键排序。每个选项至多指定一个值，多个条件须同时满足。缺省列本迭代的合格场景（含待核对）；不合格文件排除，显式指定该文件时返回 `scenario-file-invalid`；给出不存在的文件或没有匹配项时返回空数组。每条为 `{key, file, node, title, status, latest, latest_result, disposition, release, leftover, refs, inflight_elsewhere}`（`release`、`leftover` 与 `inflight_elsewhere` 见上两节）。`latest` 同 `scenario show`：决定当前状态的那条记录（可能是人工标注）的 `{branch, environment, at}`，未执行时为 null。`latest_result` 为当前指纹可见的最近一条 Agent 结果（按业务序号）的 `{at, independence, environment}`，没有时为 null；`disposition` 为当前分支处置对象或 null；`refs` 无引用时为 `[]`。
- `--status` 取本节状态键或 `shipped`（上线遗留），`--file` 取不带 `.yaml` 的文件名，`--ref` 按完整引用匹配，`--text` 按大小写不敏感的字面子串匹配标题或任一条步骤、预期；空白文字、无效状态或无效日期为参数错误（退出码 2）。`--since` 从所给日期在本机时区的零点起（含零点，与页面显示时间用同一时区），要求可见历史里至少有一条 Agent 结果或人工标注达到该时间，含旧指纹；未执行记录不算。

## 2. 安装与搭建

```sh
uv tool install <sop-board 检出或包地址>
sop-board skills install          # 把 sop-board、regression-distill 链接到 ~/.agents/skills 与 ~/.claude/skills
sop-board init <名称> <仓库目录>...
# 多人共享时：config.yaml 写 shared_database，密码写在本机 config.yaml 的 password 或由 ~/.pgpass 提供，然后
sop-board init <名称>             # 列出共享库里的产品，以 product-choice-required 结束
sop-board init <名称> --join <ID> # 或 --new [--product <产品名称>]
sop-board serve <名称>            # 另开终端或在会话中启动守护进程
sop-board check
```

- 有 Web 入口时先安装 ego 浏览器（ego lite），确认 `ego-browser` 在 PATH 上，并由人在 ego 窗口里为各身份建好资料（§6）。
- `skills install` 只更新本安装器拥有的链接（记录在各目录 `.sop-board-links.json`），其他来源的同名目录列出并跳过；它建立过的、已不随包的 playwright-acceptance 链接一并移除。
- `init`：每个目录须是 Git 工作树根目录、有可规范化的 origin、不能重复；数据目录 `<根目录>/<名称>` 不能已存在，也不能位于仓库内。名称以字母或数字开头，只含字母、数字、`.`、`_`、`-`，最长 64。别名取目录名小写化（不以字母开头时加 `r-`，重复时加 `-2`…）。写出 `project.json`（`{"format": "sop-board-project-6", "name": …}`，绑定产品后另有 `product: {id, name}`）与只含 `repos`、`identities` 的 `config.yaml`。对已登记的项目不写仓库目录时，`init <项目> [--join <ID> | --new [--product 名称]]` 列出或绑定共享库里的产品，见 §12。
- 运行时根目录是 `SOP_BOARD_HOME`（缺省 `~/.sop-board`）；`--data` 指定项目所在的根目录。本机操作者文件 `~/.sop-board/operator` 也在这里。
- 旧格式数据目录（含 `workspace.json` / `workspace.sqlite3`、`project.json` 格式不符、本机状态 `user_version` 不是 8）一律返回 `project-format`。只有本机状态格式过旧时才适用重建做法：移走 `board.sqlite3`（连同 `-wal`、`-shm`）后重新启动看板，留在旧文件里的本机业务记录不会带入新库。本机状态格式为 8、业务记录还在格式 7 的项目用 `database upgrade` 原地升级，见 §12。
- 数据根目录（`SOP_BOARD_HOME` 或 `--data`）下另有 `machine.json`（本机标识与显示名，第一次需要时生成一次）、`evidence/`（本机产出的证据文件，按 sha256 存放，不随项目数据目录重建而丢失）、`notion-oauth.json`（登录 Notion 得到的令牌，和用个人令牌时它是谁的、有没有失效；个人令牌本身不在里面。权限 600，用同一个连接或令牌的项目共用）与 `update.json`（更新检查的记录，见下）。共享库的搭建、产品的新建与加入见 §12。

### 更新提示

从 Git 安装（`uv tool install git+<地址>`）的 sop-board，Agent 经会话入口使用 Flow Board 时顺带检查安装来源上同一分支有没有新提交，有就由 Agent 转告更新建议；看板不定时检查，也不在页面上提示。不自动更新，旧版本照常可用。

- **`status --json`** 顶层始终带 `update`：有更新时为 `{installed, latest, checked_at, changes, command}`（提交写前 7 位；`changes` 是 GitHub 上两版之间的改动页，别的托管为 null；`command` 是一行更新命令：uv 安装为 `uv tool upgrade sop-board && sop-board skills install`，看板在运行时末尾加 `&& sop-board restart <项目>`），否则为 null。文字输出不检查、不显示。
- **检查**：所装的提交取自安装时写下的 `direct_url.json`；最新提交用 `git ls-remote <安装地址> <安装时的分支或标签，缺省 HEAD>` 查（与安装走同一套 Git 凭据和代理，不弹出凭据提示，5 秒超时）。从本地目录安装、源码运行、安装时钉在某个提交上的不检查。结果写进数据根目录的 `update.json`：`{url, ref, installed, checked_at, latest, error?}`，一小时内对现在所装的一版查过的 `status` 直接用它。查不到时记下 `error`，保留上次对同一版查到的 `latest`；`installed` 与现在所装的提交不同的记录作废。
- **`sop-board --version`** 另写所装提交，并当场查一次（10 秒超时）后写一行“更新：”：已是最新、有新版本（附改动页与命令）、查不到（原因）或不检查。

### 项目与检出的识别

- 项目：显式 `--project/-p` 或位置参数优先；否则当前目录在某个项目数据目录内（例如运行目录）时用该项目；再否则按当前仓库根目录或 git common dir 匹配已登记仓库。匹配多个项目时报错，要求写名称。
- 检出：`--checkout/-c` 优先；否则对当前目录运行 `git rev-parse`，若是已登记仓库的 worktree，则该仓库取当前路径；同一父目录下的兄弟目录若是其他已登记仓库的 worktree（共用 common dir），一并归入；其余仓库回落到 main。第一次见到时登记，名称取父目录名（有兄弟仓库时）或仓库目录名，清理成 `[A-Za-z0-9._-]`、最长 48，重名加 `-2`…；槽位取最小空闲正整数。不在项目仓库内时为 main。

### config.yaml

严格 YAML：不接受锚点、别名、显式标签和重复键；出现格式外字段即不合格。配置不合格时，`status` 的文字与 JSON 输出都列出配置问题，场景目录可读时照常输出场景状态。需要完整配置的命令仍报错。

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `repos` | 是 | 别名 → 绝对路径（可 `~/`）。别名 `[a-z][a-z0-9-]*`；路径须是 Git 根目录、有 origin，数据目录不能在其中 |
| `identities` | 是 | 别名 → 登记时规范化的 origin 身份（`init` 写入）。仓库的 origin 与登记不一致时配置不合格，防止路径指向了别的仓库 |
| `scenarios` | 是 | `{repo: <别名>, path: <仓内相对目录>[, online_branch: <分支>]}`，`path` 不含 `..`，不能是仓库根。`online_branch` 是场景仓库里线上代码所在的分支名（如 `main`，不含空白），线上口径取自它（§1“线上口径与口径存疑”）；不写时没有线上口径，其余功能不受影响 |
| `sources` | 否 | 资料位置：写业务 SOP 用的资料（PRD、原型说明、口径清单）放在哪里，`{repo, branch[, path]}`。`repo` 是资料仓库在本机的副本（绝对路径，可 `~/`），不登记进 `repos`，不计入产品快照；`branch` 是资料所在的分支；`path` 是仓内相对目录，不写时整个仓库都是资料。声明后业务 SOP 记下资料的出处，并与资料比较（§9“业务 SOP”）；不写时不比较、不提示。副本用不了（目录不在、不是 Git 根目录、没有 origin）不算配置不合格，提示里写明读不到。各台机器各写自己的副本 |
| `notion` | 否 | 怎么连 Notion：业务 SOP 引用 Notion 里的需求文档时用。两种选一种，两种的字段不能都写：个人令牌 `{token[, prd]}`，或登录 `{client_id, client_secret[, redirect_uri, prd]}`。`token` 是使用者在 Notion 里给自己建的个人令牌，他的账号能看的页面都读得到，到期或被删后换一个；登录只读得到登录时选中的页面。`client_id`、`client_secret` 是 Notion 开发者门户里一个 OAuth 连接的 ID 与密钥；`redirect_uri` 缺省 `http://localhost:47290/notion/callback`，要和 Notion 里登记的一字不差，只能是本机地址；`prd` 是需求页里链接方案文档的字段名，缺省 `PRD`。由使用者在设置页填写（§13）；登录得到的令牌存在 `notion-oauth.json`。这里只写怎么连接，哪份 SOP 用哪几个页面写在它自己的确认记录里（§9“业务 SOP”） |
| `entries` | 是 | 入口名 → 入口声明，至少一个（见下表） |
| `environments` | 是 | 环境名 → 环境声明，至少一个；见下文“环境”。顶层不再有 `adapter`：写在顶层时配置不合格，问题写明把它移进 `environments.本机.adapter` |
| `scenario_timeout` | 否 | 1～86400 的整数秒，缺省 900，见 §5“执行进度” |
| `snapshot_exclude` | 否 | 别名 → 仓内相对路径数组，不计入产品快照（只用于环境“本机”判断要不要重启） |
| `fixtures` | 否 | 前置数据配方与测试数据现状命令（见 §9） |
| `shared_database` | 否 | 多人共享验收记录时的共享库 `{host, port（缺省 5432）, dbname, user, password（可选）}`；password 须为非空单行文字，省略时由 libpq 使用 `~/.pgpass` 或 `PGPASSFILE`。含密码的配置及上一份副本权限为 600。不写时业务记录在本机 `board.sqlite3`，见 §12 |
| `agents` | 否 | 工作类型 → `{runner: codex\|claude, model?, effort?, args?}`。类型：`default`、`run`、`distill`、`check`；`effort` 取 `low/medium/high/xhigh/max`。启动器使用 `run`、`distill`、`check`，缺省回落 `default`，再回落 codex |

入口字段：

| 字段 | 说明 |
| --- | --- |
| `surface`、`operate`、`isolation` | 必填，非空文字。`surface: web` 走浏览器代理（§6） |
| `observe`、`evidence` | 必填，非空文字数组 |
| `address_env` | 入口地址的环境变量名。环境“本机”里取值来自 adapter 的 ready 行，其他环境取自 `environments.<名称>.addresses` |
| `credential_env` | 凭据变量名数组。只写名称，取值从守护进程/会话环境读，输出与日志按取值脱敏；某个环境的账号不同时，在该环境的 `credentials` 写明取哪个环境变量的值 |
| `probe` | 可选的非空 argv 数组，每个元素为非空字符串；相对数据目录执行，见下文 |
| `probe_timeout` | 可选，须同时声明 `probe`；1～3600 的整数秒，缺省 10 |
| `identities` | 仅 Web，身份数组：`id`（小写编号，不能是 `default`）、`label`（对应场景 actor）、`profile?`（ego 资料的名称或编号，可与别的身份共用）、`account_env?`、`code?`（`mailbox/backend/manual`，缺省 manual）、`limits?`（`logins_per_day`、`codes_per_hour`、`codes_per_day` 正整数）、`real?`（真实账号，只由人登录）。未声明时只有 `default` |
| `profile` | 仅用于没有声明 `identities` 的 Web 入口：`default` 身份的 ego 资料（名称或编号）。同一个身份在不同入口声明了不同资料时配置不合格；没有声明资料的身份不能取得浏览器（`browser-profile-missing`） |

### 环境

环境是使用者声明的名字，写明各入口在这个环境里的地址；环境怎样搭起来由使用者负责。`environments` 是环境名 → 声明：

```yaml
environments:
  本机:
    about: 看板在本机启动的演示商城
    adapter: {env: [python3, env.py], ports: [28080], port_step: 100}
  test:
    about: 演示测试环境，测试者在终端启动
    addresses: {APP_URL: "http://127.0.0.1:28480", WEB_URL: "http://127.0.0.1:28480"}
    credentials: {DEMO_MERCHANT_PASSWORD: TEST_MERCHANT_PASSWORD}
```

| 字段 | 说明 |
| --- | --- |
| 名称 | 1～32 字，不以 `-` 开头（命令行会把它当成选项），不含空白、引号、尖括号与 `/ \ # ? & = %`。名称 `本机` 固定留给声明 adapter 的环境 |
| `about` | 可选，一行业务说明（≤200 字） |
| `adapter` | 只用于环境 `本机`，且 `本机` 必须声明；契约见下文“adapter 契约”。至多一个环境声明 adapter，其他名称写了 adapter 时配置不合格 |
| `addresses` | 只用于 `本机` 以外的环境，且必填：入口地址变量名 → 取值（非空单行文字）。变量名须是某个入口的 `address_env`；入口的变量没写时，该入口在这个环境里按缺失的入口地址处理（`missing_address_env`），不算配置不合格 |
| `credentials` | 可选，只用于 `本机` 以外的环境：凭据变量名 → 取值所在的环境变量名。键须是入口的 `credential_env`、身份的 `account_env` 或 `fixtures.credential_env` 声明过的名称。在这个环境里，凭据变量的取值改从右边的环境变量读；取值仍只在环境变量里，两边的取值都参与遮蔽 |

- **遮蔽清单**：输出、日志、结果、证据与报告按同一份凭据变量清单遮蔽取值：入口的 `credential_env`、身份的 `account_env`、`fixtures.credential_env`，加上各环境 `credentials` 指向的来源变量。
- **注入**（`本机` 以外的环境，用于入口探测、数据配方与启动的会话）：先从继承的进程变量里去掉全部入口的地址变量（各入口的 `address_env`）与这个环境在 `credentials` 里换了来源的凭据变量，再注入这个环境的 `addresses` 与按 `credentials` 换过来源的凭据，另一个环境的地址与账号不会带进来。本次操作要用的地址或换了来源的凭据没有取值时，在发请求、执行命令之前报告缺项（见入口探测与 §9“前置数据”）。
- **运行的绑定**：运行准备时固定本轮的环境：入口地址与凭据来源变量名写进 `prepare.json` 的 `environment`（`addresses`、`credentials`，只有变量名，没有凭据取值）。之后这个运行的入口探测（`env probe --run`）、数据配方（`fixtures --run`）、浏览器记录与结果的遮蔽和接续都用这份绑定；准备之后在 `config.yaml` 或设置页改了这个环境的地址或凭据来源，只影响之后准备的运行，环境从配置里删掉后这个运行照样能接续或放弃。由看板启动（`run launch`）的运行在启动时就固定绑定：注入会话的账号、会话里的 `run prepare` 与接续都用启动时的这一份，启动之后改设置不影响这一轮；手动准备的在准备时固定，探测与写进 `prepare.json` 的是同一份。`prepare.json` 读不出绑定时返回 `run-binding-invalid`（放弃这轮后重新准备），不退回当前配置。
- 环境声明了什么就能用什么，看板不按环境名另定规则。环境 `本机` 由看板按检出拉起：排队、轮流、按代码变化重启、服务状态与停启都只属于它（§5、§4 的 `env`）。其他环境看板不启停，入口地址取自声明，多个运行可以同时用，只按身份租约分开，不占用、不排队。
- 没有声明 `本机` 的项目没有 adapter，看板不启停任何环境；`env up|down|restart|status|stop|start` 返回 `env-no-local`。
- 运行、真人窗口用哪个环境由使用者指定（`run prepare|launch --env`、`browser open --headed --env`）：只声明一个环境时缺省用它；声明了多个而没给时返回 `env-required`，名称未声明时返回 `env-unknown`，两者都列出可选环境（`environments`），不准备运行、不启动会话、不拉起环境、不取身份。
- 数据配方与临时写入写明可用的环境（§9“前置数据”），没写的只在 `本机` 可用。
- 环境的名称、业务说明与非本机环境的入口地址随产品定义共享，新成员加入产品时预填（§9“产品定义的共享副本”）；adapter 与本机地址只在本机。

### adapter 契约（环境“本机”）

| 字段 | 说明 |
| --- | --- |
| `env` | 必填（`environments.本机.adapter.env`），argv 数组，不经 shell。`argv[0]` 若是数据目录下的文件则按该路径执行；工作目录为数据目录 |
| `worktree`、`cleanup` | 可选，须同时声明；用于 `checkout create/remove` |
| `ports` | 基础端口数组（1–65535，不重复） |
| `port_step` | 0～10000，缺省 0。实际端口 = `ports[i] + slot × port_step`；为 0 时各检出共用端口、轮流使用 |
| `ready_timeout` | 正整数秒，缺省 180；也是 worktree/cleanup 的超时 |
| `services` | 可选，服务名 → `{about: 一行业务说明（≤200 字）, stoppable: 布尔，缺省 false}`，按声明顺序列出。服务名 `[a-z][a-z0-9_-]*`，最长 64。声明后 adapter 按下文“服务契约”上报状态、响应停启 |
| `service_timeout` | 1～3600 秒，缺省 60：`env stop|start` 与自动恢复等服务状态变为目标值的最长时间 |

**adapter.env**：前台运行，就绪时输出一行 `sop-board: ready`，可在同一行后附 JSON 对象给出变量，例如 `sop-board: ready {"APP_URL": "http://127.0.0.1:8100"}`（变量名须合法且不以 `SOP_` 开头）。输出就绪即环境可用，不要求每个服务都在运行。输入变量：

| 变量 | 值 |
| --- | --- |
| `SOP_CHECKOUT` | 检出名称 |
| `SOP_REPO_<别名>` | 本检出该仓库路径（别名大写，`-` 换 `_`） |
| `SOP_BASE_<别名>` | 登记（main）仓库路径 |
| `SOP_PORT_OFFSET` | `slot × port_step` |
| `SOP_PORTS` | 实际端口 JSON 数组 |
| `SOP_ENV_LOG_DIR` | `<数据目录>/env/<检出>/`，输出写入其中 `<序号>.log`（按凭据取值脱敏） |

另外注入 `adapter.worktree` 为该检出返回的 `env`，以及守护进程环境中的凭据变量；继承环境里其他 `SOP_*` 变量被去掉。

**入口探测**：每个入口自行提供只读探测命令，按所选环境的地址运行。启动方式同 `adapter.env`（数据目录的工作目录及可执行文件解析、不经 shell），另注入 `SOP_ENVIRONMENT`（环境名）。环境 `本机` 使用相同的检出变量、凭据与工作树变量，再注入本次环境 ready 行合法的变量，同名地址以就绪环境决定的入口地址为准；其他环境注入 `SOP_CHECKOUT`、`SOP_REPO_<别名>`、`SOP_BASE_<别名>`、工作树变量、该环境 `addresses` 的变量与按 `credentials` 换过来源的凭据（按上文“注入”，带运行时用运行的绑定），没有 `SOP_ENV_LOG_DIR`、`SOP_PORTS`；入口的地址变量在这个环境里没写，或入口（含其身份）的凭据变量换了来源而来源变量没有取值时，不运行这个入口的探测，直接记不健康，原因写明缺的地址变量或来源变量。守护进程按入口名排序逐个运行，对每次探测独立计时。退出码 0 为健康；非零、信号结束、无法启动或超时为不健康，超时后结束这次探测的进程组。报告取合并输出的末尾最多 10 行、合计最多 2000 字，按凭据取值遮蔽；没有输出时给出退出码、信号、启动失败或超时原因。共享记录和内网输出另遮蔽本机路径与凭据变量名。

`sop-board env probe [入口…] [--run N]` 即时执行：带运行时按该运行所选的环境，不带时用当前检出已就绪的环境“本机”（项目没有声明 `本机` 时返回 `env-no-local`，写明带 `--run`）；缺省核对全部入口，重复入口只执行一次。先核对所有入参，再运行；未知入口返回 `entry-unknown`。带 `--run` 时取该运行的检出并在返回前追加一批结果到运行目录；未给参数时取 `SOP_BOARD_RUN`，没有则不关联运行，无需先准备运行。只准关联 prepared 的运行。用显式 `--run` 可跨检出查看，当次探测的入口可超出当前运行范围。该命令不启动或切换环境、不取身份；在 `本机` 探测而有探测命令、环境未就绪时返回 `env-not-ready`，不执行命令。无声明的入口直接列为 `undeclared`，也不要求环境就绪。输出 `{ok, checkout, run, probes}`（无运行时 `run: null`）；每项 `{entry, status, at, duration_ms, exit_code, reason}`，`status` 为 `healthy|unhealthy|undeclared`，未执行命令的时间长度和退出码为 null，未正常退出的退出码为 null，健康或无声明的原因可为 null。任一项不健康时带 `entry-unhealthy` 和逐入口 `problems`，退出 1；其余成功退出 0。即时探测本身不登记场景结果。

**服务契约**（声明了 `services` 时；没声明的 adapter 只有整体就绪与否，`services` 为空）：

| 文件 | 写入方 | 内容与含义 |
| --- | --- | --- |
| `SOP_ENV_LOG_DIR/services/<名称>.state` | adapter | UTF-8 JSON 对象：`{"state": "running"}`、`{"state": "stopped"}`、`{"state": "absent"}` 或 `{"state": "crashed", "log": "<日志路径>"}`。依次为运行中、已停止、本机未搭建、异常退出；`log` 可选（相对路径按 `SOP_ENV_LOG_DIR` 解析），异常退出时应给出。状态变化时改写，建议先写临时文件再换名。其他字段忽略 |
| `SOP_ENV_LOG_DIR/services/<名称>.request` | 守护进程 | 存在表示请求停止该服务，删除表示请求启动。内容是 `{"action": "stop", "run", "by", "at"}`，只供排查，adapter 只看文件是否存在。只对 `stoppable: true` 的服务写 |

- adapter 轮询请求文件（建议 0.2～1 秒）并执行，完成后改写状态文件。守护进程等状态变为 `stopped`（停）或 `running`（启）才返回，超过 `service_timeout` 返回 `service-timeout`；停止超时时删除请求文件，撤回请求。
- 声明了但没有状态文件（或内容不合格）的服务显示为“未上报”（`unreported`，不合格时附 `problem`）；环境没有运行时各服务显示“环境未运行”（`down`）。异常退出的服务另给 `log_tail`（日志末尾 20 行，按凭据取值脱敏）。
- 服务意外退出时 adapter 写 `crashed`，不自动重启，环境整体照常就绪。
- 守护进程在启动环境前、停止环境后与自身启动时清空 `services/` 目录，旧状态与遗留的停止请求不会带进新环境。

**adapter.worktree**：输入 `SOP_TASK_DIR`（`<数据目录>/checkouts/<名称>`）、`SOP_FIX_BRANCH`（`sop-board/<名称>`）、`SOP_REPOS`（逗号分隔别名）、`SOP_BASE_<别名>`、有 `--from` 时 `SOP_BASE_COMMITS`（别名 → ref 的 JSON）。stdout 最后一行须为 `{"repos": {别名: 路径}, "env": {变量: 文字}}`，覆盖全部请求的仓库，env 不能用 `SOP_` 前缀。每个返回路径须通过三项核对：是工作树根目录且与登记仓库共用 common dir、检出了 `sop-board/<名称>` 分支、出现在 `git worktree list` 中。没有声明 worktree 时直接 `git worktree add -b sop-board/<名称> <数据目录>/checkouts/<名称>/<别名> <from 或 HEAD>`。

**adapter.cleanup**：输入同上，另有 `SOP_WORKTREES`（别名 → 路径 JSON，只含本检出自有的 worktree）。没有声明时逐个 `git worktree remove`。清理后目录仍存在则报错并保留检出记录。

### check

`sop-board check` 输出 `steps`，三项全部合格才退出 0：

1. **配置**：config.yaml、技能与入口校验。
2. **环境**：守护进程须在运行；声明了 `本机` 时在当前检出拉起 adapter.env 并等就绪。就绪以 adapter 输出就绪为准：没在运行的服务（`not_running`）与 ready 变量里缺失的入口地址（`missing_address_env`，入口名 → 变量名）只列出，不算失败，同时写在输出顶层。其他环境不启停，只在 `environments` 里逐个列出名称、业务说明、入口地址与缺失的入口地址。在选了 `本机` 以外环境的运行里（`SOP_BOARD_RUN`）运行 `check` 时，这一项不拉起本机环境，记为合格并写明运行所选的环境（`state: external`、`run`、`environment`）。
3. **ego 浏览器**：`ego-browser` 在 PATH 上且 ego 有应答；各 Web 身份都声明了资料，声明的资料在 ego 里都存在（缺的资料请使用者在 ego 窗口里建立）。合格时给出 `cli`、`version` 与身份 → 资料。

有一项不合格时以业务失败退出（退出码 1），按通用约定另给 `error_code: check-failed` 与 `problems`（每个不合格项一条：配置问题逐条列出，环境写明没有就绪，ego 写明缺少命令、没有应答、缺的资料或没有声明资料的身份）；`steps` 照常给出三项的完整结果。

## 3. 守护进程与访问范围

`sop-board serve [项目] [--port 8787] [--lan]` 在前台运行一个项目的守护进程，可在终端或 agent 会话中启动；在 Codex 沙箱里（有 `CODEX_SANDBOX`）启动时先打印提示：沙箱里的看板调用不了 ego 浏览器，启动的会话读不到客户端的登录凭据，请在终端启动。它负责网页、各检出的本机环境（环境“本机”的 adapter）、浏览器代理与无头会话启动器。启动时写 `<数据目录>/daemon.json`（pid、端口、URL、内网地址）与 `daemon.token`（权限 0600），清理上次遗留的环境进程组，清空浏览器租约（`restart` 交接下来的除外）、清空各检出的服务状态目录、认回或收尾遗留的启动；收到 SIGINT/SIGTERM 时停掉全部环境和会话启动，输出保留的任务空间后删除状态文件。ego 的任务空间不随看板停止，之后按名字找回。同一项目已在运行时拒绝再启动。

停止与重启用命令：

- `sop-board stop [项目]`：让守护进程按上面的规则正常停止，等它退出后输出保留的任务空间（身份、任务空间编号、资料、持有者、最近一次交给的检出）。
- `sop-board restart [项目]`：换一个守护进程，不打断进行中的工作。旧进程停掉全部环境后退出，不结束启动的会话，任务空间、浏览器租约与 prepared 的运行保持原样。新进程沿用原来的端口与 `--lan`，在后台运行，输出追加到 `<数据目录>/serve.log`；启动时接回交接下来的租约与会话，并重新拉起原来在运行的环境。命令等新进程就绪后返回，输出列出保留的任务空间、认回的会话，以及正在重新拉起的环境。
- 重启期间 `daemon.json` 标明正在重启，CLI 等新进程就绪（最多 120 秒），不返回 `daemon-not-running`。环境重新就绪之前，每个选了环境“本机”、它的检出环境原来在运行的 prepared 运行记一条“环境随看板重启中断”（起止时间），提交时写进运行摘要的 `interruptions`；其他环境不受看板重启影响，不记。
- 两条命令在守护进程没运行时都返回 `daemon-not-running`。`restart` 在 Codex 沙箱里（有 `CODEX_SANDBOX`）拒绝执行，提示在终端运行。

看板在收到请求时检查 config.yaml 和已声明仓库的 Git 本地配置文件是否变动。配置文件变动时重新校验；例如改动 origin 后刷新工作台即可看到配置问题，本机清单链接到设置页，改回后清单消失。

CLI 需要环境、浏览器、沉淀登记或启动时，以本机令牌经回环 HTTP 调用守护进程；守护进程没运行时返回 `daemon-not-running`，并给出 `sop-board serve <名称>` 命令。`status` 也显示守护进程是否运行。

| 访问级别 | 谁可以调用 | 用于 |
| --- | --- | --- |
| `lan` | 任何连接（`--lan` 时监听 0.0.0.0） | 查看工作台与页面、人工复测标注、答复要定的事、批注规则、场景或说明、上传用例或 SOP、查线上口径、提出口径存疑与署名决定、MCP 入口（§14） |
| `local` | 只接受实际回环连接 | 工作台的“AI 重跑”“沉淀”按钮、设置和撤销处置、启动日志、把口径存疑标为已写回 |
| `token` | 回环连接 + `Authorization: Bearer <daemon.token>` | `/local/*`：CLI 调用的环境、浏览器、distill submit、launch |

写入（POST/PUT/DELETE）有 `Origin` 头时须与 Host 同源；有正文时须为 `application/json`，正文上限 64 MiB。非回环访问返回 `403 local-only`。

**内网遮蔽**：对非回环连接，除 `/assets/` 外的所有响应（含 zip 证据内的文本文件与响应头）都把凭据取值替换掉、隐藏凭据变量名，并把数据目录、登记仓库与各检出路径替换为 `<本机路径>`。接口仅对回环连接返回执行者与实现者的会话编号、运行目录、启动日志与命令。内网的工作台、运行详情和报告误判明细用“Agent 会话”指代执行者，复测仍显示复测人；未预期错误只返回异常类型。

### 本机活动文件

守护进程在本项目数据目录原子替换 `activity.json`（UTF-8、权限 0600），进入可服务状态后发布，活动状态变化时刷新，且至多每隔 2 秒写一次心跳。内容为 `{version: 1, project, pid, updated_at, checkouts}`；每个未移除的检出有一项 `{checkout, launches, runs, distill}`，按检出名排序。`launches` 为仍在启动、执行、接续等待或收尾的启动编号；`runs` 为 `[{run, progress}]`（已准备运行，进度同 §5）；`distill` 为当前经守护进程执行的沉淀登记的活动编号数组，活动编号由该进程自 1 递增分配，仅与其 PID 合用。各数组按对应编号升序，无活动为 `[]`。只准备但尚未提交的沉淀不算正在执行。文件只含上述本机信息，不含地址、命令行、凭据与证据内容。启动或重启时先认回进行中的工作，完成前不发布可判空闲的快照；正常停止移除自己的文件。

`sop-board activity [--json]` 按通用规则识别项目，读该文件并核对其格式、项目名、更新时间及进程号是否存活，不读状态库或业务记录库，不请求守护进程。JSON 为 `{ok, project, state, reason, snapshot}`；格式正确时 `snapshot` 带文件原文，可供查看最近一次活动，缺失或无效时为 null。`ok` 在 idle 与 busy 时为 true，`reason` 为 null；unknown 时 `ok: false` 并给出原因。文字版写明状态、原因、快照时间与活动编号。更新时间超过 10 秒或比本机时间快 10 秒以上视为过期。退出码供脚本使用：

| 退出码 | `state` | 含义 |
| --- | --- | --- |
| 0 | `idle` | 文件新鲜、守护进程存活，整个项目所有检出活动数组均为空 |
| 1 | `busy` | 文件新鲜、守护进程存活，至少一项活动仍在进行 |
| 2 | `unknown` | 无法识别项目，或文件缺失、无法读取、格式不支持、已过期或守护进程已退出；`reason` 写明原因 |

文件只反映读取时可见的快照，不为调用方预留空闲时间；安排修改热更新代码前用退出码 0 核对，并协调在这段时间内别开始新运行。

## 4. 命令一览

通用约定：

- `status`、`source diff`、`draft show`、`draft wait`、`summary` 缺省输出文字，带 `--json` 输出 JSON。`guide` 输出说明。其余业务命令默认输出 JSON。
- 退出码：0 成功；1 业务失败（`{"ok": false, "error_code", "problems": [{field, problem}]}`）；2 参数错误；`run wait` 超时为 3。
- 大多数命令接受 `--project/-p`、`--data`、`--checkout/-c`。
- 署名：登记自动用本机操作者（`~/.sop-board/operator`，否则 `git config user.name`）；支持 `--as <姓名>` 的命令可据实代署。没有操作者时要求先 `operator set`。处置登记只接受操作者本人署名，不接受 `--as`。

| 分组 | 命令 | 要点 |
| --- | --- | --- |
| 搭建 | `init <名称> <仓库>... [--data]` | 见 §2 |
| | `guide` | 打印完整搭建指引 |
| | `operator [show\|set <姓名>]` | 查看来源或设置本机操作者（单行，最长 64） |
| | `skills install` | 安装随包技能链接 |
| | `serve [项目] [--port] [--lan]` | 见 §3 |
| | `stop [项目]` / `restart [项目]` | 停止看板 / 换守护进程而不打断进行中的工作；见 §3 |
| | `status [项目] [--json] [--branch 分支] [--env 环境] [--scope 范围]` | 检出、分支、操作者、声明的环境（`environments`：`[{name, about, local}]`，`local` 表示由看板拉起的 `本机`）、筛选（`filters`，见 §1）、各场景状态所取结论的出处（`latest`：场景键 → `{status, branch, environment, at}`，只列有结论的场景）、查看范围与上线记录（`scope`、`iteration`、`releases`、`counts.shipped`、`shipped_queue`，见 §1“上线记录与迭代范围”）、别处在改的规则与场景（`inflight`，见 §1“别处在改”）、各状态计数、待沉淀数（顶层 `distill`）、待人工复核数（顶层 `review`）、待核对场景数（`counts.draft`）、待核对规则数（`unchecked`）与规则引用清单（`to_check`）、待写与待核对说明的 SOP（`guides_to_write`、`guides_to_check`）、`queues`（fail/blocked/not-run）、本分支处置（`disposed`，见 §1）、`distill_queue`、`review_queue`、`distilled`（已沉淀的场景键 → `{tests, stale}`）、守护索引问题（`guard_index`）、不合格场景文件、守护进程、待人处理；文字输出的场景行末尾总是列出“待沉淀 N；待人工复核 N”，待核对为零时省略待核对计数，有待核对的规则时另列条数与规则引用；另起一行列出声明的环境，以及状态所取的结论按环境的条数；文字输出逐条列出处置的场景与失败、受阻的场景；带筛选条件时改为逐条列出符合条件的每条结论（含通过）；出现的每条场景状态都带上它所取记录的分支、环境与时间。配置不合格时文字输出写明看板守护进程是否在运行 |
| | `check` | 见 §2 |
| | `database upgrade [--dry-run]` | 明确升级所选项目使用的业务记录库，无需运行看板；见 §12 |
| 检出 | `checkout list` | 全部检出及槽位、偏移、路径 |
| | `checkout show [名称]` | 含场景目录与各仓分支 |
| | `checkout create <名称> [--repo 别名]... [--from ref]` | 名称规则同检出名、不能是 main；`--repo` 只为这些仓库建 worktree；日志 `<数据目录>/checkouts/<名称>.log` |
| | `checkout remove <名称>` | 环境须先停；main 不能移除；记录标为已移除，槽位释放；它登记的进行中的改动（§1“别处在改”）随之删除 |
| 环境 | `env up\|down\|restart\|status [--all] [--run N]` | 只属于环境“本机”（项目没有声明时返回 `env-no-local`）：经守护进程启停或重启当前检出的本机环境；`status --all` 列出全部检出。在运行里调用时（`--run`，其次 `SOP_BOARD_RUN`），`up`、`down`、`restart` 的检出与环境都取自这个运行的记录：所选环境不是 `本机` 时返回 `env-not-local`，本机环境不动；是 `本机` 时作用在运行所属的检出上（不看命令所在的检出）；运行不存在返回 `run-not-found`。没有运行上下文的手工命令照旧管理当前检出的本机环境。输出 `state`、`address_env`、`variables`（ready 行的全部变量）、`services`（名称、业务说明、可停、状态、`stop_requested`，异常退出附 `log` 与 `log_tail`）、`not_running`、`missing_address_env` |
| | `env probe [入口…] [--run N]` | 即时核对入口（带运行时按它所选的环境）并按指定运行留痕；见 §2 |
| | `env stop\|start <服务> [--run N]` | 运行取 `--run`，其次 `SOP_BOARD_RUN`；本检出有多个 prepared 运行又没指明时返回 `run-ambiguous`。只在本检出有 prepared 运行时可用（`run-required`）；运行选的不是环境“本机”时返回 `env-not-local`，写明所选环境不能停启服务（项目声明了 `本机` 时先核对运行所选的环境，再核对服务名与可停属性）；这套本机环境上只有这一个 prepared 运行（`env-shared`，列出其他选了本机的运行）；有服务被停着时别的运行要用这套环境就排队。只对 `stoppable` 的服务；等状态变为已停止或运行中才返回（`service-timeout`），停启记进该运行（`service_events`），提交或放弃时自动恢复。已在目标状态时返回 `changed: false`，不记录。运行之外恢复环境用 `env restart` |
| 备注 | `note add\|list\|edit\|confirm\|dispute\|remove` | 产品备注，见 §9 |
| 临时改动 | `change add\|restore\|list [--run N]` | 运行中对测试对象的临时改动与恢复，见 §5 |
| 浏览器 | `browser status [--identity]` | `ego`（`cli`、`version`）、`ego_error` 与各身份：`profile`（声明的资料）、`space_name`、`space`（任务空间编号）、`ownership`（`agent` 或交给了真人）、`tabs`、`alive`、持有者、最近一次交给的检出（`last_checkout`）与不可用记录（`unavailable`）；守护进程未运行时只给 `ego` |
| | `browser open [--identity] [--headed [--env 环境]] [--url]` | 缺省身份 `default`；找回或建立任务空间并打开地址，`--headed` 交给真人并持有真人租约，先按 `--env` 选定环境，不带 `--url` 时打开所选环境的 Web 入口地址，带 `--url` 时打开这个地址；见 §6 |
| | `browser release [--identity]` | 真人完成后由看板取回控制：标签页与登录保留，真人租约解除，之后的运行沿用；见 §6 |
| | `browser close [--identity]` | 结束任务空间并释放真人租约；资料里的 cookie 保留 |
| | `browser do --identity <身份> (--script <文件\|-> \| -- <脚本>) [--region R] [--depth N] [--shot] [--no-snapshot] [--timeout 秒]` | 在运行持有的身份浏览器上运行一段 ego 原生脚本，返回结果与页面结构并留记录；见 §6 |
| 执行 | `run prepare [--env 环境] [--scope pending\|shipped\|all\|键…] [--session S] [--identity I…] [--with-identity I…] [--wait 秒]` | 见 §5 |
| | `run begin <键>… [--run N]` / `run verdict <键> [--run N] [--implementer X \| --implemented-by 操作者]` | 开始一组场景的计时 / 逐条裁决；见 §5 |
| | `run submit --run N [--implementer X \| --implemented-by 操作者]` | 见 §5 |
| | `run abandon --run N` | 放弃并释放浏览器租约，自动恢复本轮停着的服务（输出 `restored`、`service_events`）；已登记的结论保留；暂记裁决、结果行与证据留在运行目录，见 §5 |
| | `run launch [--env 环境] [--scope …] [--implementer X \| --implemented-by 操作者] [--runner codex\|claude [--model 模型] [--effort 强度]] [--note 文字]` | 由守护进程启动无头执行会话；启动前共用范围核对；代理参数只影响此次启动及其接续（§5） |
| | `run wait [--launch N \| --run N] [--timeout 1800]` | 等启动结束或运行离开 prepared；缺省为本检出最近一次验收或沉淀启动；`0` 不限时 |
| | `mark <键> pass\|fail\|blocked\|changed [--defect 链接] [--note 说明] [--env 环境] [--as 姓名]` | 人工复测：通过、不通过、阻塞、需求变更；缺陷链接与说明可选；复核的是当前指纹上最新一条 Agent 结果（不筛选），环境缺省取这条结果的环境，`--env` 改选，`--env ''` 不记环境，名称须已声明或在业务记录里出现过（`mark-invalid`）；待核对拒绝 |
| | `launch status` / `launch stop --launch N` | 最近 20 次启动，各带 `attempts` 与关联运行进度；停止发 SIGTERM 给进程组，被停止的启动不接续、不收尾 |
| | `launch stats [--launch N]… [--since YYYY-MM-DD]` | 本机启动与逐场景耗时及结果统计；见 §5 |
| | `activity [--json]` | 只读本项目活动文件，供查看看板是否空闲；见 §3 |
| 场景 | `scenario show <键> [--branch] [--env]` / `scenario list [--status] [--file] [--since] [--ref] [--text] [--branch] [--env] [--scope]` | 查询当前状态、处置和历史，见 §1 |
| | `disposition set <键…> --kind human\|shelved --reason 原因` / `disposition clear <键…>` / `disposition list` | 设置、撤销、查询当前分支处置，见 §1 |
| | `release add <名称> [--note 说明] [--human-accepted] [--branch 分支] [--ref 提交]` / `release list` / `release show <上线编号> [--scenario 键]` / `release remove <上线编号>` | 登记上线、查看与删除上线记录，见 §1“上线记录与迭代范围” |
| | `inflight list [--branch 分支] [--kind rule\|scenario]` / `inflight show <键\|规则引用>` / `inflight conflicts [--branch 分支]` | 别的分支与检出正在改的规则与场景、各版内容、合并分支前两边都改过的清单，见 §1“别处在改” |
| 口径 | `rule list [--sop 文件] [--fetch]` / `rule search <业务词…> [--limit N] [--fetch]` / `rule show <规则引用> [--fetch]` | 线上口径：线上分支上的业务规则、变更经过、别的分支正在改成什么、验证它的场景；搜索同时找别的分支正在改的，逐条标出是否已上线；见 §1“线上口径与口径存疑” |
| | `doubt list [--state] [--rule]` / `doubt show <编号>` / `doubt raise --title … --text … [--rule] [--as]` / `doubt decide <编号> --text … [--as]` / `doubt close <编号…> [--note] [--as]` | 口径存疑：提出、查看、转达人的决定、写回后关闭；见同一节 |
| 沉淀 | `distill prepare [键…] [--session]`、`distill submit [--report guard.json] [--work N]`、`distill abandon [--work N]` | 见 §8 |
| 编写 | `inbox add <文件> [--kind cases\|sop] [--as]`、`inbox list [--all]`、`inbox show\|done\|reject <编号> [--note]` | 见 §9 |
| | `draft prepare [--sop 文件]… [--inbox N]…`、`draft submit [--work N]` | 写场景与登记用例去处 |
| | `choice add --file 文件`、`choice wait [--timeout 秒]`、`choice answer [编号=答复…] [--rest] [--as 姓名]`、`choice list [--sop 文件] [--all]`、`choice close 编号 --note 说明` | 登记、转达答复、查询、关掉，见 §9 |
| | `summary [--release] [--json]` | 当前检出的要你定的、AI 替你定的和本迭代结果。`--release` 准备上线时用，没看过的逐件列出 |
| | `sop prepare --source <文件或 Notion 页面链接>...`、`sop submit --file <md> [--work] [--as] [--settles 存疑编号]... [--source-ok 规则编号... --note 理由]` | `--settles` 关闭这份 SOP 写回了决定的口径存疑；`--source-ok` 写明这几条规则和资料对不上但不用改，见 §9“业务 SOP” |
| | `source diff <页面> <旧版> [<新版>]`、`source edit <页面> --old <原文> --new <换成的原文>` | Notion 页面取到过的两版之间改了什么；把页面里的一段话换成使用者同意的那一段。见 §9“业务 SOP” |
| | `draft guide [--sop 文件]…`、`draft publish [--work N]` | 准备和发布说明 |
| | `draft check [--sop 文件]… [--runner …] [--model …] [--effort …]`、`draft check --here [--guide] [--sop 文件]…`、`draft findings [--work N]` | 独立核对与登记 |
| | `draft annotations [--sop 文件]… [--all]`、`draft resolve <编号> [--reject] --note 说明`、`draft resolve --file 文件` | 处理批注 |
| | `draft wait [--sop 文件]… [--timeout 1800]` | 等看板准备完，超时退出 3，0 不限时 |
| | `draft annotate 目标 --text 说明` | 给场景编号或规则引用加批注 |
| | `draft show [--sop 文件]…`、`draft wait [--sop 文件]… [--timeout 秒]` | 查看说明、等待场景核对 |
| 其他 | `fixtures run <配方> [--param 名=值]... [--run N] [--scenario]`、`fixtures exec --reason … [--run] -- <命令>` | 环境取运行所选的环境，不带运行时为 `本机`；配方或临时写入在该环境不可用，或要用的凭据缺取值时返回 `fixtures-env`，见 §9 |
| | `fixtures state [<名称>…] [--run N]` | 现在重新取得测试数据现状（只读）：点名时取这几项，带运行不点名时取与本轮入口、场景文件有关的几项，不带运行时取全部；见 §9“测试数据现状” |
| | `identity status`、`identity record --identity I --kind login\|code [--run N]` | |
| | `attention list [--all]`、`attention add --kind K --text … [--scenario]... [--run]`、`attention resolve <编号> [--note]` | |
| | `report [--file 文件] [--zip] [--out 目录] [--branch 分支] [--env 环境] [--scope 范围]` | 见 §10 |

## 5. 运行

### 准备

`run prepare` 的执行者取 `--session`，其次 `SOP_BOARD_SESSION`（启动器注入），再次 `CODEX_THREAD_ID` 或 `CLAUDE_CODE_SESSION_ID`；都取不到返回 `session-required`。

**环境**：`--env <名称>` 选这次运行的环境，规则见 §2“环境”（`env-required`、`env-unknown` 在任何占用、拉起或登记之前返回）。场景取自发起运行的检出，用哪个分支的场景验哪个环境由使用者决定。运行记下所选环境，之后登记的每条结果都带这个环境；本机运行摘要与业务记录库的 `work.environment` 也记它。范围与原因：

| `--scope` | 包含 | 原因 |
| --- | --- | --- |
| `pending`（缺省） | 本迭代中未执行、失败、受阻、跳过且本分支无处置、当前未卡住、不是上线遗留的可执行场景 | 未执行 `new`；失败/受阻/跳过 `failed` |
| `shipped` | 上线遗留（§1）中本分支无处置、当前未卡住的场景，用于上线之后补验 | 同 pending 的映射 |
| `all` | 本分支无处置、当前未卡住的全部可执行场景 | `rerun` |
| 场景键 | 指定场景；含待核对则 `draft-not-runnable` | 同 pending 的映射，其余 `rerun` |

点名场景和工作台「AI 重跑此场景」视为明确指定，照常执行，仍须满足原有资格与占用检查。新准备的输出与 `run launch` 的 `launch` 对象都含 `dispositions`，结构同 §1 的处置列表，只列本次已选中且本分支有处置的场景（自动范围因此为 `[]`）；`brief.md` 按条写明种类与原因。准备与启动的范围输出另带 `held`（同 §1，只列这次点名命中的条目），`brief.md` 提示原因、待处理编号及疑似缺陷。自动过滤后为空返回 `nothing-to-run`，带 `held` 列出被剔除的卡住项。启动展开时冻结候选场景，准备成功时冻结可执行范围；后续处置与待人处理变动不取消已选的场景，重复准备仍返回原输出。

同一检出可以有多个 prepared 的运行，按身份分开：`--identity`（可重复）只为这些身份取得浏览器租约，不写时取本轮 Web 入口的全部身份；身份租约整机独占。`--with-identity <身份>`（可重复）在此之外另外取得点名的身份，用于经一个入口发起、要用别的入口的身份核对的场景：身份须由项目里某个 Web 入口声明，否则返回 `invalid`；声明它的入口连同地址、身份与入口说明一并写进运行材料，brief 带上该入口的产品备注；这些入口不参加本轮的入口探测，点名的身份不因探测排除。本轮没有 Web 场景时同样写出 `identities.json`。场景占用只在同一检出、同一环境里算：`--scope pending` 展开时跳过本检出选了同一环境的其他 prepared 运行里的场景；明确指定的场景已在这样的运行里时返回 `scenario-in-run`，写明是哪个运行。别的环境的运行里有同一场景时照常准备，两个运行的身份由整机身份租约裁决（`--wait` 时排队等身份释放）。

**重复准备**：同一会话对同一检出、同一环境再次 `run prepare`，范围是它已准备的某个运行的候选范围（可执行范围加上探测排除项）的子集时（`pending` 只接续候选场景全部属于本迭代的运行；有多个时取包含全部指定场景的那个，`pending`、`all` 取最近准备的那个），返回那个运行：输出取自运行目录的 `prepare.json`，与首次相同并带 `resumed: true`。不新建运行，不重新取身份，不重启环境，`--identity` 与 `--wait` 不再生效。“同一会话”指执行者会话编号相同，或 `SOP_BOARD_LAUNCH` 相同；按后者返回时，运行的执行者改记为这次调用的会话，提交输出的 `sessions` 列出先后执行过的会话。范围超出自己已准备的运行时返回 `scenario-in-run`：每条 problem 写明运行编号、准备它的会话与时间；是本会话自己的运行时写“本会话自己准备的运行”，并给出两条出路（继续执行并 `run submit`，或 `run abandon --run N` 后重新准备）。

所选环境是 `本机` 时，准备时经守护进程拉起本检出环境：快照与环境启动时不同则重启，这套环境上还有别的选了本机的 prepared 运行时等它们结束。`port_step: 0` 时环境由当前检出选了本机的 prepared 运行占住；没有 prepared 运行就是空闲，守护进程停掉它、为本检出拉起，输出 `switched_from`；被别的检出占着时返回 `env-busy`。有别的检出在等环境时，占用环境的检出不能开始新的运行，同样返回 `env-busy`。身份被别的运行或真人占着时返回 `browser-busy`；这套环境上有服务被别的运行停着时返回 `env-busy`。

所选环境不是 `本机` 时，看板不拉起、停止或重启任何环境，也不比较代码快照：入口地址取自该环境的 `addresses`，环境不被运行占住，多个运行（不论检出）可以同时用它，只按身份租约分开；本检出的本机环境照旧，不因此停下或切换。准备输出的 `environment.state` 为 `external`，`services` 与 `not_running` 为空，`missing_address_env` 列出该环境没写地址的入口；`environment.addresses` 与 `environment.credentials`（凭据变量 → 来源变量名）是本轮的绑定，见 §2“环境”。

**排队**：带 `--wait <秒>` 时，上面这些情况在本机排队（不是 `本机` 的环境只为身份排队），最多等这么久，轮到了照常准备，超时返回原来的错误码；不带时立即返回。两种情况的错误输出都带 `holder`（占用的检出、运行与身份）与 `queue`（排第几，前面每个等待者的检出、运行、会话与已等秒数）。队列只在守护进程内存里，按到达先后；等待者按会话编号识别，请求结束后 60 秒内同一会话再来，保留原来的位置；看板重启后清空。

**准备时入口探测**：取本轮候选场景的入口，按所选环境的入口地址探测（§2）：`本机` 在本检出环境就绪后、分配身份前，其他环境直接探测。已准备的同一运行直接复用首次探测结果。按环境排队及切换的规则保留这套环境，保证直到完成准备前入口地址不会换给别的检出；准备失败清掉本次临时占用。未声明探测等同可进入范围。单个入口不健康时，先去掉它的候选场景，再按剩余 Web 入口确定租约；显式身份若原先只属于被去掉的入口，则一并去掉。`scope`、`pending.json`、`scenarios.yaml` 和 Web scope 只含其余场景。prepare 成功输出首次 `progress`（见本节“执行进度”）、`probes` 与 `probe_skipped`；后者是 `[{scenario, fingerprint, cause: "environment", finding}]`。在返回成功前，将每条排除项登记为当轮未执行（来源 `probe`，操作者取准备人，时间取探测时刻），照常计入卡住规则。如果所有候选场景的入口都不健康，返回 `entry-unhealthy`，包含 `probes` 与 `probe_skipped`，无运行目录、业务登记或身份租约，环境保持正常就绪。适用的环境准入规则仍先于探测执行。

然后为本运行的身份取得浏览器租约，再创建运行目录，缺省 `<数据目录>/runs/<编号>/`；已存在时使用 `<编号>-2`、`<编号>-3` 等未占用目录，原目录和文件原样保留。实际目录写入 `local_work.dir`，以 prepare 返回的 `directory` 为准，提交、放弃及报告通过记录定位，不按编号推算。准备失败时只清理本次确实新建的目录。沉淀、SOP 编写、场景编写与核对、启动记录也使用未占用目录。环境只要 adapter 输出就绪就可以准备，不要求每个服务都在运行；输出另有 `environment`（`{name, state, address_env, addresses, credentials}`，`name` 为所选环境；`addresses`、`credentials` 是本轮绑定的入口地址与凭据来源变量名，`本机` 为 `{}`）、`services`、`not_running`、`missing_address_env` 与 `source_prompts`（本轮场景引用的业务 SOP 的资料提示，没有时为 null，见 §9“业务 SOP”）。

| 文件 | 内容 |
| --- | --- |
| `prompt.md` | 执行提示词（随包 `run.md`） |
| `probes.jsonl` | 守护进程按次追加的探测记录，每行 `{source: "prepare"|"manual", at, probes}`；`probes` 同 §2。没有探测命令也可记 `undeclared` |
| `progress.json` | 计时记录与本机裁决摘要，见本节“执行进度” |
| `prepare.json` | 首次准备的输出原文，重复准备时原样返回（另加 `resumed: true`） |
| `brief.md` | 速查卡：所选环境（名称、业务说明、是否由看板启停；不是 `本机` 时写明不能停启服务、凭据变量在该环境改取哪个环境变量的值）、范围计数、入口证据、缺失的入口地址、各服务的状态与业务说明及按服务判定未执行与受阻的规则、浏览器问题、前置数据（本轮环境可用的配方：名称、说明、参数与产生的对象；能否临时写入及可写的数据范围；real_only 规则）、时间上限、排除的入口、点名命中的卡住项及相关的已解决说明、产品备注、测试数据现状（§9）与已登记过的前置缺口；本轮场景引用的业务 SOP 和它的资料对不上时，另有「业务规则的资料」一节（§9“业务 SOP”），执行会话只转述，不改 SOP 与资料 |
| `services.json` | 准备时的环境名与状态、各服务（名称、业务说明、可停、状态，异常退出附日志与末尾）、`not_running`、`missing_address_env` |
| `scenarios.yaml`、`pending.json` | 本轮场景（带 key、reason）与范围 |
| `entries.json`、`repos.json` | 用到的入口与地址；检出仓库路径 |
| `run.env` | 所选环境的入口地址变量、`SOP_BOARD_RUN`、`SOP_BOARD_CHECKOUT`、`SOP_BOARD_ENVIRONMENT`；有 Web 场景或 `--with-identity` 时另有 `SOP_BOARD_IDENTITIES`（指向 `identities.json`）。每行 `名=值`，值按 POSIX shell 单引号规则引用，`set -a; . ./run.env; set +a` 照原文取回 |
| `identities.json` | 仅 Web：`{entries: {<入口>: [{id, label, profile, space, problem, …身份声明的其余字段}]}}`，只列本运行持有的身份（没有声明身份的入口是 `default`）。`profile` 为 ego 资料名称，`space` 为任务空间编号；取得不了时 `problem` 写明原因（ego 不可用、资料不存在），这些身份的场景记受阻 |
| `evidence/` | 执行者保存的证据：截图、调用方收到的原样响应、命令的原样输出、收到的原样消息（见“results.jsonl”的“证据”） |
| `steps.jsonl`、`steps/` | 经看板操作身份浏览器的记录、页面结构与截图（§6）；只有截图 `steps/<n>.png` 可以作证据 |
| `fixtures/` | `fixtures run/exec --run N` 的留痕 |
| `state.jsonl` | 测试数据现状：准备时与每次 `fixtures state --run N` 各追加一行 `{source: "prepare"\|"manual", at, environment, state}`，`state` 同 §9“测试数据现状”的输出项；本轮没有与之有关的现状命令时不建 |

会话按起点、身份与页面把场景分组，一组开始前用一次 `run begin` 开始组内全部场景；每条得到结果时写入 `results.jsonl` 并立即运行 `run verdict`，最后用 `run submit` 结束本轮。

### results.jsonl

每个可执行场景至多一行，`scenario` 写场景键（场景编号）。UTF-8 JSON Lines，空行忽略，字段不能重复，不接受 NaN/Infinity 或表外字段。重做暂记的场景时，更新该场景的一行，保留其他行，再运行 `run verdict`。已登记通过或失败的场景保留原行。

| 字段 | 规则 |
| --- | --- |
| `scenario` | 必填 |
| `status` | `pass`、`fail`、`blocked`、`skip`、`not-executed` |
| `actual` | 非空文字，`not-executed` 可省略 |
| `executed_at` | 带时区的 ISO 8601，不能晚于现在 5 分钟，`not-executed` 可省略，缺省为登记时间 |
| `evidence` | 相对运行目录的路径数组，只接受 `evidence/` 下的文件与 `browser do --shot` 留下的截图 `steps/<n>.png`；普通文件，单个不超过 64 MiB；同一个文件可以写进多条场景；实际执行的 pass/fail 按入口类型至少一份，见下文“证据”；未执行只能省略或为空 |
| `finding` | pass 以外必填，去掉首尾空白后非空。第一句用业务的说法写用户看到了什么、和说好的差在哪里，没验成的写被什么挡住、缺什么才能接着验；看板首页原样显示这一句，编号与执行细节写在后面。fail 时写明页面或响应里能看到的请求编号、trace ID（入口显示了时） |
| `cause` | blocked、not-executed 必填，见下表；其他状态不接受此字段 |
| `suspect_defect` | 仅 blocked 可写，只接受 JSON 的 `true`；拿不准是前置条件还是产品缺陷时使用 |
| `note` | 可选文字或 null |
| `reservation` | 仅 pass 可写，不超过 300 字的非空文字：预期都核对到了，但过程与场景写的不完全一样（换了入口或地址、有一项只能间接核对、重试后才成）。登记到 `results.reservation`，场景状态仍为通过 |
| `gap` | 仅 blocked 且 `cause: precondition` 可写，不超过 300 字的非空文字：缺的对象或数据，用名词短语。登记到 `results.gap`，看板按原文归并 |
| `executor`、`session` | 执行者信息，只作留痕；登记以当前负责执行的会话为准 |

**证据**是用户看到的内容，供人复核 AI 的结论；`actual` 按场景的每条预期写实际看到了什么。裁决与提交按场景 `verify` 引用的入口（运行目录 `entries.json`）的 `surface` 核对：

- Web 入口（`surface: web`）：实际执行的 pass/fail 至少附一张截图，即 `steps/<n>.png` 或 `evidence/` 下的图片（按扩展名识别为 `image/*`）。
- 其他入口（接口、命令行、消息等）：实际执行的 pass/fail 至少附一份 `evidence/` 下的文件或一张截图。文件是调用方收到的原样响应（状态行、响应头与正文，例如 `curl -i` 的输出）、命令的原样输出与退出码，或收到的原样消息。
- 页面结构（`steps/<n>.txt`、`steps/<n>.out.txt`）与操作记录（`steps.jsonl`）是执行者找路的材料，留在运行目录。写进任何状态的 `evidence` 都返回 `result-invalid`，问题写明页面结构与操作记录不算证据、须附截图或原样响应、输出与消息；`steps/` 下截图以外的文件、运行目录里其他位置的文件同样拒绝。`evidence/` 或 `steps/` 本身是符号链接时拒绝，证据的边界按真实的运行目录核对。
- 入口类型只在登记实际执行的通过与失败时读取（运行目录 `entries.json` 里场景 `verify` 所引入口的 `surface`）；读不出、没有这个入口或入口没写类型时返回 `result-invalid`，写明场景与文件，受阻、跳过与未执行照常登记。
- 数据库查询、请求响应抓包、服务日志、根因与建议修复范围不是验收证据。问题定位用项目自己的追踪链路：失败时 `finding` 写页面或响应里能看到的请求编号、trace ID，开发拿它到项目自己的系统里查。看板不按内容区分 `evidence/` 下的文件，这一条由执行提示词约束。

按 `.tw/rules/not-executed-vs-blocked.md` 的性质区分状态，再选类别。同一类别可能对应两种状态。历史未分类记录与人工标注不要求类别。

| `cause` | 含义与选用例 |
| --- | --- |
| `environment` | 本机缺服务、服务被人为停着、缺凭据变量、准备时探测未通过，或场景起点要求某个依赖故障而所选环境不能停启服务（原因写“所选环境 <名称> 不能停启服务”）记未执行；服务异常退出、浏览器不可用、证据丢失、`browser may not be secure` 记受阻 |
| `precondition` | 前置数据准备失败记受阻 |
| `dependency` | 实际执行遇到意外的外部依赖故障记受阻；只在本机暂缺该依赖记未执行 |
| `scenario` | 场景起点、操作或预期有疑义，因而无法裁决时记受阻 |
| `capability` | 全队尚未具备入口、观察或模拟故障的能力（例如无权停外部共享中间件）记受阻 |
| `human` | 真实用户本人的账号或未声明账号的登录、只发到使用者本人设备的验证码、浏览器自己弹出的权限请求、身份使用次数到上限，等人处理期间记未执行 |

同一个入口对任何操作都失败、连续挡住 2 条场景时，执行会话中止该入口：前 2 条裁决为 `blocked`、`cause: environment`，附现象及日志末尾；其余裁决为 `not-executed`、同类别，finding 写“入口 <名称> 不可用，本轮中止”；另登记一条入口级环境问题。其他入口照常执行。遇到只够做一部分的时间限制，未做的留作未裁决。

### 开始与裁决

`run begin <键>… [--run N] [--session S]` 与 `run verdict <键> [--run N] [--session S] [--implementer X | --implemented-by 操作者]` 的会话编号与准备命令同一取法（`--session` 优先，其次环境变量），准备时显式给了会话编号的执行者在这两条命令上也要给。运行编号先取显式 `--run`，其次取 `SOP_BOARD_RUN`；两者都没有返回 `run-required`。项目仍按通用参数识别，检出取运行登记的检出。运行须为 prepared；键只限本轮可执行范围，允许本轮唯一的裸编号。会话身份同准备命令的环境变量取法，未提供时以运行当前登记的会话为准；实际提供的会话须是该运行当前的执行者（接续先重复 prepare 接手）。两个命令都可在看板停止时本机执行。首次登记通过与失败需要业务记录库；受阻、跳过和未执行在本机完成。

- **开始**：`run begin` 接受一个或多个场景键，返回 `{ok, run, begun, progress, warnings}`，`begun` 按参数顺序列出 `{scenario, started_at, duplicate}`（重复的键只列一次）。先核对全部键：任何一条不在可执行范围，或本轮已有通过或失败（`scenario-concluded`）时，整条命令拒绝，不开始任何一条。同时进行的场景数不限，每条各记开始时刻。同一会话对进行中的场景重复开始保留原时刻，`duplicate: true`；下一会话接手尚未完成的场景时重新计时。本机已有暂记裁决的场景可以重新开始，原暂记保留至下一次成功裁决。裁决未开始的场景可以成功，耗时为 null，不使用其他场景的起点；裁决一条只结束这一条的计时。
- **裁决**：取该场景在 `results.jsonl` 的唯一完整行。单条裁决检查目标行的格式、重复及范围；其他场景的行留待各自裁决或提交核对。已有通过或失败时，先按下文的重复裁决规则处理。其余场景若在准备后被删除或指纹改变，标记为 `voided`、结束该条计时，暂记裁决随之作废。其余结果核对字段与证据。目标行缺失且文件内有无法读取场景键的坏行时，另外给出这些行的行号。校验错误返回 `result-invalid`，`problems` 附文件、场景键、行号（缺行时为 null）、字段和问题。
- **浏览器不可用**：租约期间 `browser do` 遇到 ego 没有应答或脚本失败（§6）时，该身份已写行且状态非 pass 的场景按 `blocked`、`cause: environment` 暂记，finding 写“ego 浏览器 <时间> 不可用：<原因>”；共享与内网显示遵循 §10 的脱敏。先核对提交行与证据。已登记的结论保留，“浏览器不可用”待人处理照常登记。
- **遮蔽**：裁决时在产出机器上按 §2 的遮蔽清单，把结果行 `actual`、`note`、`reservation`、`gap`、`finding` 与文本证据里的凭据取值替换为 `[credential]`，再暂记或写进业务记录库与证据目录；证据索引的 sha256 与大小对应遮蔽后保存的字节。暂记时核对的证据摘要仍按运行目录里的原文件计算。
- **通过与失败**：证据按内容摘要入本机证据目录，运行记录、结果与证据索引在同一业务事务内登记。结论从此在本轮固定。对同一规范化结果行重试返回成功、`duplicate: true` 与原结果编号，即使后来场景指纹或原证据文件发生变化；对同一场景提交不同内容的裁决返回 `scenario-concluded`，提示用之后的运行或人工标注登记新结论。数据库连接、认证、版本或事务失败时，原有记录及当前计时保留，使用原结果与证据重试。数据库已登记但本机摘要未写完时，以数据库登记为准，补齐本机摘要。
- **受阻、跳过和未执行**：把校验后的裁决、结果行及执行者记到 `progress.json`，进度立即可读。业务记录库、场景状态、待人处理和连续次数都等到 `run submit` 时更新。运行仍为 prepared 时可重新开始并裁决；新的非结论覆盖原暂记，新的通过或失败按上条登记。同一会话在同一次计时内重复提交同一暂记行且校验后的裁决相同时返回 `duplicate: true`。准备时因入口探测排除的场景仍按“准备”一节直接登记未执行。
- **停服记录**：业务运行按机器标识、本机库标识、本机运行编号唯一。根据实际执行时间与停启区间判断执行时哪些服务已停；登记结论时把已发生的事件一并写入 `work.services`，提交时汇总全部事件。
- **响应**：`{ok, run, scenario, adjudication, duplicate, progress, warnings}`。`adjudication` 为 `{scenario, fingerprint, status, cause, suspect_defect, finding, at, session, result, registration, note?}`。`status` 同结果行并可为 `voided`；`registration` 取 `registered`（已登记）、`local`（本机暂记）、`voided`（作废）。无结果编号、类别、原因或会话时对应字段为 null，未标疑似缺陷为 false。登记的未执行存入 `work.result.not_executed`（另含 `by, source`，来源为 `probe|verdict|submit`）；未执行无 `results` 行，场景状态不变。`voided` 计作本轮已处理，无业务结论。

### 起点、前置缺口与临时改动

执行会话在一组场景开始后先只读核对起点，准备不了的当场裁决 blocked、`cause: precondition` 并写 `gap`。`brief.md` 的「已登记过的前置缺口」列出本产品最近登记过的 20 种 `gap` 原文，同一缺口照抄。`status --json` 的 `gaps` 为 `[{gap, scenarios}]`：当前状态为受阻、最新结果是带 `gap` 的前置数据受阻且本分支没有处置的场景，按 `gap` 原文归并，场景多的在前；团队照这份清单补数据配方。

为准备起点经真实入口改动测试对象时，改之前登记，核对完恢复。哪些对象可以临时改由团队写在产品备注里（§9），看板不理解对象，只保管清单：

- `change add --text <改了什么> --restore <怎样恢复> [--run N]`：各不超过 500 字。返回 `{ok, run, change, unrestored, warnings}`，`change` 为 `{id, text, restore, at, scenarios, restored_at}`，`id` 在本运行内从 1 递增，`scenarios` 是登记时进行中的场景。运行须为 prepared。
- `change restore <编号> [--run N]`：记下恢复时刻；重复调用保留首次时刻；编号不存在返回 `change-not-found`。
- `change list [--run N]`：`{ok, run, changes, unrestored}`，已结束的运行也可查看。
- 清单存在运行目录 `changes.json`。`run submit` 的输出与运行摘要带 `changes` 与 `unrestored_changes`；有没恢复的改动时，在同一个业务事务里登记一条类别为“前置数据”的待人处理（`unrestored_attention` 为它的编号），写明每项改了什么与恢复办法。`run abandon` 的输出同样带这两个字段，不登记待人处理。

### 提交规则

`run submit --run N [--implementer X | --implemented-by 操作者]` 可在任意目录执行，按登记的检出定位 prepared 运行。

1. 核对文件中完整行的 JSON 结构、范围与重复项；文件缺失允许按没有结果行处理。末尾无换行且不能解析的那一行视为中断残行，列入 `ignored_partial_line`（从 1 起的行号，未发生时为 null），原文件保留。已登记的结论沿用原记录，本机暂记沿用已校验的内容和执行者；仅编辑 JSONL 不改变这些裁决。逐条重查拟登记的暂记裁决的指纹及证据（文件仍存在且内容与裁决时一致），并按裁决规则核对尚未裁决的完整行。任何校验失败，保持 prepared，现有结论和本机暂记保留，本次补登整批均不写入。
2. 一次业务事务登记仍待提交的裁决及尚未裁决的完整行，汇总已登记的结论和本次新增项。受阻、跳过写入 `results`，未执行写入运行摘要，自动待人处理和连续次数按 §9 更新。没有裁决也无完整行的可执行场景列入 `unadjudicated`；准备后被删除或修改且尚未登记的场景列入 `voided`。两个字段都是按场景键排序的数组。已登记的结论保留原指纹。
3. 更新本机状态、释放浏览器租约、恢复尚停着的服务并记 `restore`（守护进程未运行时只撤回停止请求）。输出与运行摘要含 `recorded, voided, not_executed, unadjudicated, browser_crashes`（租约期间浏览器不可用的身份）`, independence, submitted_by, sessions, progress`。原有 `restored, crashed_services, service_events, services_problem, interruptions` 按实际情况输出：服务事件含服务、操作、成否、操作者、时间、说明及事件期间执行的场景；`during_run` 表明准备时服务还未异常退出。
4. 业务事务失败时保持 prepared，结论可查、暂记仍在本机；恢复后原样重试。若业务结束已提交、本机收尾未完成，重试只补做本机收尾（`resubmitted: true`）。

`recorded` 每项 `{scenario, status, result, cause, suspect_defect, finding?, note?, reservation?, gap?}`：`cause` 只有受阻有值，其余为 null；`suspect_defect` 为布尔；有原因时带 `finding`；非空 note 原文随清单返回。 `run wait --run N` 的 `result.recorded` 与 `run wait --launch N` 的 `results[].result.recorded` 返回同一清单（含放弃前已登记的项）。

`run abandon --run N` 或启动收尾放弃运行时，保留已登记的结论、准备时的探测登记、运行目录和证据。运行状态变为 abandoned，释放身份并恢复服务。本机暂记裁决留在运行目录，场景状态和自动选取资格继续按已有业务记录推导，暂记裁决不触发待人处理或计入连续次数。本机运行摘要与等待输出的 `result.unregistered` 列出这些暂记裁决（按场景键排序，各项为 `{scenario, status, cause, finding, suspect_defect}`），`result.unadjudicated` 另列尚未裁决的场景。共享库暂不可用时照常放弃本机运行；库可用时把结束标记写到已有业务运行，已有结论始终保留。

### 独立性

实现者只来自首次 Agent 裁决或提交时显式给出的 `--implementer <会话编号>` 或 `--implemented-by <操作者>`（互斥），其次 `SOP_BOARD_IMPLEMENTER` / `SOP_BOARD_IMPLEMENTED_BY`（启动时注入）。修好缺陷后的复验同样如此：由 `run launch` 起的新会话或另一位操作者执行，实现者照实声明。准备时由探测自动登记的未执行不锁定实现者；首次 Agent 裁决成功时锁定本轮实现者声明（可为无；暂存结果及探测记录不锁定），后续参数可省略或重复相同值；试图变更返回 `run-implementer-conflict`。没有实现者记 `undeclared`；执行者就是实现者会话记 `self-check`；否则记 `independent`。`--implemented-by` 填本机操作者时以参数错误（退出 2）拒绝。每条裁决按当次实际会话判断；运行级汇总在全部相同时给该值，不同则在摘要和命令输出中给 `mixed`，无 Agent 裁决时为 null；库的 `work.independence` 在这些没有统一值的情况下为 null。是否独立是结果上的事实，看板不另设关闭条件。只有真实入口的独立通过能作为沉淀的依据。

### 执行进度

运行目录 `progress.json` 为原子更新的 UTF-8 JSON 对象，`{version: 1, limit_seconds, last_activity_at, active, adjudications}`。`active` 为按场景键索引的对象，值为 `{scenario, started_at, session}`，没有进行中的场景时为 `{}`；运行结束时清空，仍在进行的场景移入 `unfinished`（`[{scenario, started_at, session, timed_out}]`，按开始时刻排序）。`adjudications` 按场景键索引，值为裁决对象加 `started_at, duration_ms, timed_out, source`；未开始时耗时为 null。本机暂记项另存校验后的 `row`、各证据路径的 `evidence_sha256` 和 `independence` 供提交。相同运行的开始、裁决、提交与收尾串行。暂记写入本机文件即生效；登记结论或提交时，业务事务成功后发布本机摘要。若进程在业务提交后中断，恢复时先依据业务记录更新本机摘要，再处理重试或判定是否续跑；无法核实时暂缓登记相关的操作并在启动输出标出错误。共享库故障期间仍可读取已写入的本机暂记。

`launch status` 的 `launches[].runs[]`、`run wait --launch N` 的 `results[]`、`run wait --run N` 顶层均带 `progress: {total, adjudicated, registered, local, counts, in_progress, last_activity_at}`。`counts` 含 `pass, fail, blocked, skip, not-executed, voided`（缺类为 0）。`registered` 为已写业务记录库的条数（含准备时已登记的探测排除项），`local` 为仅暂记的非结论条数；两者之和加 `counts.voided` 等于 `adjudicated`，也等于各状态数之和。上述 CLI 输出中与 `progress` 同级的 `local_verdicts` 列出本机暂记项，结构同 `result.unregistered`，无暂记时为 `[]`。提交成功后仍适用的暂记项转为已登记，放弃后 `local` 保留为诊断计数。`total` 为可执行范围加准备时排除的场景数，后者直接计入未执行。`in_progress` 为进行中的场景 `[{scenario, started_at}]`，按开始时刻、再按场景键排序，没有或运行已结束时为 `[]`；结束时未裁决的起点留在 `unfinished` 供本机统计。接续时保留待还原的场景和起点，接手重做它时以接续会话的首次 `begin` 重新计时。最近活动取最后一次准备、开始、裁决、带编号的环境或配方操作、结束的时间；只读轮询不更新。时间均为带时区的 ISO 8601。升级前的运行可按现有范围与提交摘要显示，无法恢复的时间为 null。

`config.yaml` 顶层 `scenario_timeout` 为 1～86400 的整数秒，缺省 900，准备时固定在运行目录和 brief。它是停滞上限：有场景在进行，且从“本轮最近一次 `run verdict` 的时刻”与“进行中场景最早的开始时刻”两者中较晚的那个起超过该值时，`run begin`、`run verdict`、带运行编号的 `env`（全部子命令）及 `fixtures run|exec` 输出 `warnings: [{code: "scenario-timeout", scenarios, since, limit_seconds, elapsed_seconds}]`；`scenarios` 为进行中的场景键（按开始时刻），`since` 为起算时刻；没有提醒时为空数组。检查在操作返回时进行。裁决成功的响应给出裁决前的提醒，裁决时提醒正在生效的，这条记为超时（`timed_out: true`）；每次裁决都使起算时刻后移。失败响应在能定位 prepared 运行时也附该字段。超时写进本机耗时统计，不中断会话。环境与配方命令取显式 `--run`，其次 `SOP_BOARD_RUN`，已有的服务停启缺省关联与独占规则继续适用。

### 启动统计

`launch stats [--launch N]… [--since YYYY-MM-DD]` 返回本项目当前检出的本机执行启动。缺省取所有执行启动，不受最近 20 条限制；重复 `--launch` 去重，显式编号可选本项目别的检出，未知编号或沉淀启动返回 `launch-not-found`。日期从本机零点算起，按启动时间筛选，与编号条件取交集。日期格式错误退出 2，没有匹配时成功返回空数组及零合计。

输出 `{ok, launches, totals}`，各启动按编号升序，含 `launch, checkout, runner, model, started_at, ended_at, duration_ms, sessions, continuations, total, adjudicated, pass, fail, inconclusive, skip, voided, unadjudicated, pending_registration, unregistered, timed_out, scenarios`。代理与模型取首个尝试的实际设置（旧记录缺失时模型为 null）。启动耗时从首次尝试开始到最后一次尝试结束，含接续等待；进行中 `ended_at` 为 null，耗时算到读取时。`sessions` 数已启动的执行会话（含首个），`continuations` 为其余会话数。`pass`、`fail`、`skip` 和 `inconclusive` 只统计最终登记的裁决；`inconclusive` 按六类及 `unclassified` 统计受阻与未执行，旧记录缺类别归入 `unclassified`。prepared 运行的暂记项计入 `pending_registration`，放弃运行留下的暂记项计入 `unregistered`，两项均为场景数，与作废、未裁决各自分开。`adjudicated` 为已登记、暂记及作废条数之和。各场景项为 `{run, scenario, status, cause, registration, started_at, adjudicated_at, duration_ms, timed_out}`，`registration` 同裁决对象，无裁决时为 null，同时 `status: "unadjudicated"`、`adjudicated_at: null`。耗时从该条最终登记所对应的开始算到裁决，缺任一时间为 null；本机暂记项可单独查其耗时，所用状态与原因仅作诊断。当一次启动尚无运行时，以启动范围列未裁决项。`timed_out` 计已登记的超时裁决，以及停滞提醒正在生效时仍在进行的场景；运行结束时仍在进行的场景按 `unfinished` 在对应条目中给出开始时刻与是否超时。同一趟开始的场景，`duration_ms` 各自从开始算到裁决，彼此重叠。`totals` 含启动数 `launches` 与上述数值和分类合计（`duration_ms` 为各启动耗时之和）。

### launch / wait

`run launch` 与工作台“AI 重跑”“沉淀”按钮都由守护进程启动无头会话：

- 同一检出可同时启动三类工作，每类最多一次。验收和沉淀共用一处，核对场景独占一处，写说明和核对说明共用一处。冲突返回 `launch-running`。停止按启动编号操作，重启时分别认回。
- **环境**：`run launch --env <名称>` 与工作台“AI 重跑”请求的 `environment` 按 §2“环境”的规则选定，`env-required`、`env-unknown` 在建启动记录之前返回。执行提示词的准备命令带 `--env <名称>`（命令的每个参数按 shell 规则引用），接续沿用；启动输出、`launch status` 与 `run wait` 的启动对象带 `environment`。所选环境不是 `本机` 时按 §2“注入”构造会话的环境变量：去掉继承的各入口地址变量与换了来源的凭据变量，注入按 `credentials` 换过来源的凭据（地址由会话从 `run.env` 取）；凭据来源在启动时固定，接续沿用。沉淀启动不选环境。
- `run launch --with-identity <身份>`（可重复）：校验同上，写进启动会话的准备命令；只用于执行启动。
- **本轮说明**：`run launch --note <文字>` 只用于执行启动，去掉首尾空白后非空、不超过 4000 字，否则 `invalid-arguments`；其他命令带 `--note` 同样拒绝（退出 2）。说明存在启动目录的 `note.md`，这次启动准备的运行在 `brief.md` 的「本轮说明（启动 #N）」一节列出，写明只对本轮有效、与产品备注冲突时以它为准。接续的会话取回同一个运行，沿用这份 brief。只对某一次启动有效的安排（例如本轮临时挪开了哪个账号的邮箱）写在这里，不写成产品备注。类型 `run` 或 `distill`，须有具体场景。`run launch` 缺省范围为 `pending`。
- `run launch` 的 `--runner` 只接受小写 `codex`、`claude`；`--model` 须是去掉首尾空白后非空的单行文字，`--effort` 取配置允许的 `low|medium|high|xhigh|max`。两项都只可与 `--runner` 同用。参数不合格以 `invalid-arguments`、退出码 2 返回，不启动会话。模型名及该客户端支持的强度由被启动的客户端核对；启动后的错误走现有启动失败路径。
- 启动配置先整段取 `agents.run`，没有再取 `agents.default`，仍无配置则用 Codex。省略新参数时沿用该配置；显式代理相同则继承该段省略的模型、强度及原有附加参数；切换代理时只用所选代理的内置缺省及本次明确给出的值，旧代理的模型、强度和附加参数不带过去。明确给出的模型、强度优先于配置并实际传给所选客户端，包括优先于附加参数里的同一选项。`attempts.json` 的每次新尝试及本机 `launch status`、`run wait` 的 `attempts[]` 均给出 `runner, model, effort`（未传给客户端的模型和强度为 null；旧尝试可缺字段）；同一次启动接续沿用首次生效的设置，即使配置已改。只影响本次 `run launch`，不写回 `agents`。
- 工作目录是该检出的场景仓库；提示词 `<数据目录>/launches/<编号>/output.prompt.md`（目录被占用时顺延后缀）。执行提示词先运行 `run prepare`，逐条开始、裁决，再提交；所需真人操作以类别 `human` 的裁决交回。沉淀提示词使用 `distill prepare` 及其后续流程。日志为同目录 `output.jsonl`（实际位置取启动记录的 `log`）。
- 注入 `SOP_BOARD_LAUNCH`、`SOP_BOARD_CHECKOUT`、`SOP_BOARD_IMPLEMENTER?`。Claude：启动器生成 UUID 作为 `--session-id` 并注入 `SOP_BOARD_SESSION`，缺省参数 `--permission-mode acceptEdits --allowedTools Bash Read Write Edit Glob Grep`。Codex：`codex exec --json -s workspace-write -c sandbox_workspace_write.network_access=true --skip-git-repo-check -C <目录>`，会话编号取日志中的 `thread.started`。两者都 `--add-dir` 项目数据目录与数据根目录下的 `evidence` 目录，路径先解析为真实路径。
- 状态 `running` → `exited`（退出码 0）/`failed`/`stopped`。启动记录与其会话编号就是独立执行的证据；运行通过 `SOP_BOARD_LAUNCH` 关联启动。
- **启动预检**：完成范围与启动占用检查后，按所选环境对冻结候选范围的入口探测一次（`本机` 只在当前检出环境已经就绪时），不拉起或切换环境。全部不健康时返回 `entry-unhealthy`，不建启动记录、不起会话；部分不健康时在启动输出的 `launch.probes`、`launch.probe_skipped` 与提示词列出预检情况，保留原候选范围交给 prepare，后者以新探测结果决定排除与登记。选了 `本机` 而当前环境未就绪时跳过启动预检（两数组为空），等待 prepare 按常规拉起后探测。启动目录的 `preflight.json` 保存这两数组。
- **续跑**（仅 `run`）：一个会话结束后，只要它在同一次启动关联的 prepared 运行中新裁决了至少一条，且仍有未裁决的可执行场景，守护进程就在同次启动下续跑。退出码为 0、非零或重启后无法取得均使用这项判定。新登记的结论和新写入的本机暂记都算进展；同一会话对同一场景至多计一次。重复提交同一裁决、只改写结果行、准备时探测自动排除及仅作废场景均不算进展。按实际进行新裁决的会话归属。另有一种情况也接续：首个会话以非零退出码结束、没有任何新裁决，且这次启动没有已提交的运行（例如模型接口被拒、会话刚起来就中断）时，接续一次；接续的会话再次运行准备命令，已有 prepared 运行时取回它，没有时准备新的运行。第二个会话起仍只按有无进展判断。
- 一次启动最多三个成功起动的会话。续跑间隔为 60 秒，测试可在启动守护进程前用环境变量 `SOP_BOARD_RETRY_DELAY`（非负整数秒）缩短。启动编号、检出、代理有效配置及实现者参数保持，换新的会话编号；第 2、3 个会话在同目录使用 `output.<序号>.prompt.md` 与 `output.<序号>.jsonl`，启动的 `log, session, pid` 指向最近尝试。`attempts.json` 继续以数组保存每次尝试的公开字段 `{attempt, session, pid, log, started_at, ended_at, exit_code, runner, model, effort}`，首项仍留生效设置供接续，最后一项可含未完成的收尾记录，结束后加 `new_verdicts`（非负整数），计划续跑的尝试加 `retry_at`。有待续跑时启动保持 running；`restart` 或守护进程异常退出后按最后一项的 `retry_at` 恢复等待，逾时则发起一次。确认旧会话退出且它进程组的残留已结束后，才开始新会话。收到 `launch stop --launch N` 时取消等待的续跑；如已有会话则向进程组发 SIGTERM。缺少 `--launch` 时返回 `invalid-arguments`、退出码 2，问题指向该参数。
- **续跑提示**写明上个会话结束时间、退出码（未知时注明）、日志，以及每个 prepared 运行的编号、目录、已登记的结论、本机暂记的场景与阻点、尚未裁决的场景及开始但未完成的操作。再次准备得到同一个运行（`resumed: true`）。已登记结论的场景保留原执行者与证据。接续会话按入口的隔离说明与产品备注核对并还原未完成场景留下的数据，再执行尚未裁决的场景；也可以重新开始并裁决已暂记的场景。交接前将尚未裁决的完整行及末尾残行留档并从活动结果文件移走，保留已经成功裁决的行和暂记记录。不能完成还原时记录阻点并停止本会话。
- **收尾**：没有进展、该启动的所有关联运行都已裁决完却仍有未提交、续跑用满或发起失败时，采用现行结束分类（正常退出为 `exited`，非零或发起失败为 `failed`）。有关联 prepared 运行则按放弃处理：释放身份、恢复服务，保留已登记结论和准备时的探测登记；暂记裁决及其证据保留在运行目录，见“提交规则”。本机 `local_work.result` 记 `abandoned_by: "sop-board"`、`launch`。为失败的启动或有未提交运行的正常退出按启动登记一条环境问题，署名 `sop-board`；`work` 取第一条关联运行编号，文字列出启动号、结束原因、各次退出码、全部相关运行与涉及场景、日志末尾一行（最多 300 字）；对本机暂记项逐条列场景键、裁决状态、类别（跳过时为空）与原因。没有运行时写明。遮蔽本机路径与凭据，完整日志经产出机器的 `launch status` 查看。已提交或由别人放弃的运行不参与收尾。先写退出信息与本机放弃，再登记待人处理；业务库失败不妨碍释放资源，失败原因写入看板日志与启动 problem，下次启动补做尚未完成的收尾。同一启动的收尾可重试，已成功的待人处理不重复登记。收尾进行中 `launch status` 带 `finishing: true`，`run wait` 等本次收尾尝试完成再返回。被 `launch stop` 停止的启动不自动放弃，运行仍由操作者决定如何收尾。
- 会话输出由随会话存活的转写进程遮蔽后写进日志，不经守护进程：写入前流式遮蔽 §2 遮蔽清单里各变量的取值（来自转写进程与会话共用的环境变量），以及已保存的共享库密码、Notion 的密钥与令牌。读不出遮蔽清单时不保存会话输出，日志只有一行“遮蔽清单读取失败，未保存会话输出”。看板 `restart` 时会话继续运行，新守护进程按进程号与命令行认回，用零信号检查存活；取不到退出码时仍判定有无进展；不续跑时，产出了运行或沉淀记 `exited`，否则按 `no-work` 处理。`stop` 与 SIGTERM 照旧结束会话。
- 会话准备运行时按提示词带 `--wait`，环境或身份被占着时排队（§5）。
- `run launch` 在启动前与 `run prepare` 共用范围检查；范围不合格不产生启动记录。指定文件不合格时返回 `scenario-file-invalid`，附文件、字段及行号。`pending`/`all` 只从合格文件选场景，不因其他文件不合格拒绝；prepare 输出及 launch 输出的 `launch` 对象附 `invalid_files`（文件、字段、行号），brief.md 的“未纳入的不合格文件”要求执行会话转述。选出范围为空仍返回 `nothing-to-run`，problems 同时列出不合格文件。交给客户端的目录解析为真实路径。
- `run wait` 每 2 秒轮询，结束时输出启动状态及其运行结果。各运行的 `result` 按现行字段从本机运行摘要整理：本机库不随业务记录库升级，升级前的运行摘要里留下的 `product_changed`、`allowed_open_fix` 不返回；升级前的运行摘要里没有 `environment` 时，取它关联的业务运行记录的环境（升级时记为 `本机`），工作台运行页同样如此。会话正常退出（`exited`）却没有产生运行、沉淀、说明或核对结果时，启动公开状态为 `no-work`（未产生运行），本机输出附 `log_tail`；wait 返回 `launch-no-work`、退出码 1。失败的启动保持 `failed`，本机同样附 `log_tail`，wait 返回 `launch-failed`、退出码 1。`exited` 关联工作中存在 `prepared` 或 `abandoned` 时，输出 `unsubmitted` 列出工作编号、类型、状态，problem 写明未提交或已放弃，本机附日志末尾；wait 返回 `launch-unsubmitted`、退出码 1。`failed` 有这些工作时同样列明，错误码仍为 `launch-failed`。`run` 类型的启动按上面的“收尾”自动放弃 prepared 的运行，`unsubmitted` 中这些运行的状态为 `abandoned`，problem 写明“已由看板放弃”和待人处理编号（登记出错则给出原因）；已登记的裁决在各运行的 `result` 内照常返回。沉淀启动照旧不自动放弃或提交。其余已结束情况返回成功。

## 6. 浏览器代理

身份浏览器是 ego 浏览器（ego lite）里的任务空间。看板不安装、不启动浏览器，不开调试端口；执行者只经 `browser do` 操作，不连接浏览器。

- **ego**：需要 `ego-browser` 命令在 PATH 上，否则返回 `ego-missing`。ego 窗口总是有界面，没有无头模式。
- **资料与任务空间**：身份的 `profile`（没有声明身份的 Web 入口写在入口上，供 `default`）是 ego 资料的名称或编号。资料只能由人在 ego 窗口里建立：资料选择器的“添加”打开的是浏览器自己的对话框，脚本操作不了。多个身份可以共用一份资料，cookie 与 HTTP 缓存随资料共享，任务空间各自独立。看板按名字 `sop-board <项目> <身份>` 为每个身份找回或建立一个任务空间，建在声明的资料上，各检出共用。身份没有声明资料返回 `browser-profile-missing`（HTTP 422）；声明的资料在 ego 里不存在时，错误列出现有资料，请使用者在 ego 窗口里建立；同名任务空间建在别的资料上时，先 `browser close` 结束它。
- **驱动**：每次操作经 `ego-browser nodejs --session <会话> --timeout-ms <毫秒>` 运行随包的 `assets/ego-driver.js`：请求以 base64 JSON 填进脚本，结果是脚本最后一个表达式的一行 JSON。会话按项目与身份命名（`sopb-<项目>-<身份>`），每个身份一个；同一身份的操作在守护进程里串行。找回、交还、关闭一次上限 60 秒，打开 120 秒，脚本一次最长 600 秒。ego 没有在时限内返回或没有返回结果时，按浏览器不可用处理。
- **记录**（`browser_instances`，表结构沿用）：`port` 记任务空间编号（0 表示还没有），`profile` 记 ego 资料编号，`state` 为 `ready`（找回或建立过）或 `exited`（`browser close` 结束了它），`last_checkout` 为最近一次交给的检出，`crashes` 为 30 分钟内的不可用记录（时间、持有者、原因）。
- **租约**（`browser_instances.holder`）：持有者 `run:<编号>` 或 `human`。身份租约整机独占，同一身份同一时刻只有一个持有者。别的持有者占用，或任务空间的控制在真人那里（ego 已交给使用者）时返回 `browser-busy`（`run prepare` 带 `--wait` 时排队，§5），本次已取得的身份一并交还。别的运行占用时，本机诊断及 `holder` 写明 `run` 与 `session`（会话编号），内网无法调用有关操作。取得租约时找回或建立任务空间，新建时打开该检出第一个 Web 入口的地址；交给与上一次不同检出的持有者时，绕过缓存重新载入任务空间里已打开的 http(s) 页面，不清整份资料的缓存（会波及共用资料的其他身份与使用者自己的标签页）。ego 不可用、资料不存在时不拒绝准备，问题写进 `identities.json` 的 `problem` 与 brief.md 的“浏览器问题”，这些身份的场景记受阻。运行提交或放弃时释放。
- **真人登录与交还**：`browser open --identity X --headed [--env 环境]` 找回或建立任务空间、打开地址（缺省为所选环境里第一个 Web 入口的地址），把任务空间交给使用者（ego 的 handOff）并持有 `human` 租约；任务空间已在真人手里时只取得租约。`--headed` 先按 §2“环境”的规则选环境（`env-required`、`env-unknown`，带不带 `--url` 都一样），再决定打开什么：带 `--url` 时打开这个地址，不碰任何环境；不带时打开所选环境的 Web 入口地址。选的不是 `本机` 时直接打开该环境 `addresses` 里的地址，不碰任何环境。选的是 `本机` 时先确保有环境提供这个地址：该检出的环境没在运行就先拉起并等就绪（同 `env up`）；各检出共用端口（`port_step` 为 0）而环境正由别的检出运行时直接用它的地址、不切换，记在那个检出名下；共用端口、没有环境在运行、别的检出有 prepared 运行时返回 `env-busy`。先核对身份，被运行持有时 `browser-busy` 在拉起环境之前返回；拉起失败返回环境的错误，不打开。输出另有 `url`（打开的地址）与 `environment`（`name` 所选环境，`checkout`、`started` 是否刚拉起；不是 `本机`、带 `--url`，或所选环境里没有带地址的 Web 入口时不碰环境，`checkout` 为 null、`started` 为 false）；不带 `--headed` 时不选环境，`environment` 为 null。`--env` 只与 `--headed` 同用，否则为参数错误（退出 2）。不带 `--headed` 的 `browser open` 只找回或建立任务空间并打开地址，不交给真人、不取得租约。用户在 ego 窗口里登录、输入只发到本人设备的验证码或允许浏览器权限后，`browser release --identity X` 由看板取回控制（ego 的 takeOver 或 claim）：标签页与登录保留，真人租约解除，下一次取得租约的运行直接沿用。ego 在运行中途把任务空间交给使用者时（例如浏览器弹出权限请求），处理后同样 `browser release`；身份被运行持有时运行的租约不变，运行接着用。`browser close` 结束任务空间：看板打开的标签页关闭，资料里的 cookie 保留，只存在标签页里的登录随之结束；被运行持有时返回 `browser-busy`；任务空间里还有使用者自己的标签页时 ego 不关闭它，输出 `note` 写明。出现 “browser may not be secure” 时停止，该身份的场景记受阻；不回退到日常 Chrome，不改 UA 或参数绕过。
- **浏览器权限**：脚本不能预先授予浏览器权限。页面请求本地网络访问（例如 Shopify 后台的内嵌应用加载 `https://localhost` 上的前端）等权限时，ego 把任务空间交给使用者；人在 ego 窗口里允许一次，权限按资料 × 来源保留，之后 `browser release`。
- **看板停止与重启**：任务空间在 ego 里，看板停止与重启都不关闭它，之后按名字找回；启动时清空租约，`restart` 交接下来的租约照旧有效。
- **不可用**：`browser do` 时 ego 没有应答或看板的驱动脚本失败（执行者脚本自己抛出的错误不算，见下文 `result.ok`），返回 `browser-unavailable`，在 `crashes` 记一条（持有者为该运行）并登记待人处理“浏览器不可用”；提交时该身份的 Web 场景记受阻（§5）。`browser open`、`release`、`close` 遇到同样情况也返回 `browser-unavailable`。
- **经看板操作**：`browser do --identity <身份> [--run N] (--script <文件|-> | -- <脚本>) [--region <引用>] [--depth N] [--shot] [--no-snapshot] [--timeout 秒]` 在运行持有的身份浏览器上运行一段 ego 原生脚本。运行编号取 `--run`，其次 `SOP_BOARD_RUN`；运行须为 prepared 且持有该身份的租约，否则返回 `browser-not-held`（HTTP 409）。看板只做 ego 没有的部分：身份租约与独占、身份到资料与任务空间的对应、留记录并遮蔽凭据、不可用与真人控制的处理；不另包一套步骤。
  - 脚本：`--script` 给文件，`-` 读标准输入；或把短脚本写在 `--` 之后（各参数以空格连接），二者取一，否则 `invalid-arguments`；至多 200000 字符。脚本是异步函数体，可用 `page`（本身份的当前标签页，ego 的 Page）、`task`（本身份的任务空间，ego 的 TaskSpace）、`board` 与 `console`；`return` 的值是结果。API 是 ego 原生的（`ego-browser skill` 输出说明，脚本里 `help("page.click")` 打印签名），不是 Playwright。目标写法按 ego：页面结构里的引用 `@N`、`text=…`、`loc=role:…`、CSS 选择器。
  - `board.use(<标签或 Page>)` 把当前标签页换成它并返回它：脚本结束后的页面结构、截图，以及下一次调用的 `page` 都用它；`board.current()` 返回当前标签。当前标签页被关掉时，看板回落到活动的或第一个标签页。
  - 由看板管理、脚本里调用即抛出“由看板管理，脚本里不能调用”：`task.finish`、`handOff`、`release`、`task.cdp`，全局的 `taskSpace`、`claimTaskSpace`、`takeOverTaskSpace`、`listTaskSpaces`、`profiles`，以及 `page.cdp` 的整份资料清理 `Network.clearBrowserCookies`、`Network.clearBrowserCache`、`Storage.clearCookies`（只清一个站点用 `Storage.clearDataForOrigin`）。这些拦截是约定上的提醒，不是沙箱。
  - 超时：`--timeout` 是整段脚本的秒数，缺省 60、上限 540；到时 `result.timed_out` 为真（页面上的动作可能还在进行）。超过 ego 一次 600 秒的上限时 ego 中止脚本，返回 `browser-script-timeout`（HTTP 504），页面状态以下一次取到的页面结构为准。
  - 真人控制：调用开始时任务空间在真人手里，返回 `browser-user-control`（HTTP 409），提示由人在 ego 窗口里处理、`browser release` 交还后重做这次调用，等人期间按待人处理登记。脚本运行中或结束后取页面时 ego 把任务空间交给了真人，调用照常返回（脚本出错时 `result.ok` 为假），输出另有 `user_control` 写明同样的处理。
  - 输出：`{ok, run, identity, n, space, current, tabs, result, page, snapshot, screenshot, in_progress, warnings}`，按情况另有 `user_control`、`screenshot_error`。`n` 是本次调用的编号，在本运行内从 1 递增。`result` 为 `{ok, output, logs}`，按情况另有 `timed_out`、`output_file`、`truncated`：HTTP 成功而 `result.ok` 为假表示脚本抛出了错误，`output` 是错误原文；成功时 `output` 是 `return` 的值（文字原样，其他转成 JSON），超过 20000 字符时截断并另存 `steps/<n>.out.txt`；`logs` 是脚本里 `console` 输出的行（至多 200 行）。`current` 是当前标签页的标签，`tabs` 列出任务空间里的标签页（序号、标签、标题、地址；没有标签的是还没接管的页面，用 `task.adopt` 接管）。脚本结束后取当前标签页的页面结构：`snapshot` 为 `{text, file, truncated}`（ego 的文本格式，整页），可用 `--region`（页面结构里的引用）、`--depth` 裁剪，`--no-snapshot` 时为 null；`page` 含 `url`、`title`，有未处理的对话框时含 `dialog`。`--shot` 另存当前标签页的截图。`in_progress` 是调用时进行中的场景，`warnings` 同 §5 的停滞提醒。
  - 记录：每次调用在运行目录 `steps.jsonl` 追加一行：`{n, at, identity, command: ["script", <脚本原文>], ok, duration_ms, url, scenarios, snapshot, screenshot}`，失败时带 `error`；页面结构与截图存为 `steps/<n>.txt`、`steps/<n>.png`；结果行的 evidence 只引用截图，页面结构与 `steps.jsonl` 不算证据（§5“证据”）。脚本、错误文字、`result` 的 `output` 与 `logs`、页面结构（含另存的 `steps/<n>.txt`、`steps/<n>.out.txt`）与页面的地址和标题，在落盘与返回之前都按 §2 的遮蔽清单遮蔽凭据取值。
  - 运行阶段不生成 spec，不录屏、不录 trace；Web 入口的证据是截图。
- **身份计数**：真实登录或请求验证码前，执行者运行 `identity record --identity X --kind login|code`；没有声明身份的 Web 入口用 `default` 身份，可以登记、没有上限；达到 `limits` 上限时拒绝（`identity-limit`）并登记待人处理。

## 7. 守护索引

守护索引回答“这个场景沉淀成了哪些测试”。测试由项目自己的 CI 运行，由开发者审核；看板不运行测试，不记测试结果，代码改动不改变场景状态。

### regression.yaml

位于 `<scenarios.path>/regression.yaml`（不被当作场景文件），随检出与分支走，严格 YAML。只接受下面的格式，不读其他格式：

```yaml
version: 3
guards:
  "SOP-12-P01":
    fingerprint: <沉淀时的场景指纹>
    tests:
      - {repo: app, path: tests/test_orders.py, name: "test_orders::test_rename"}
```

- 顶层只有 `version`（须为 3）与 `guards`；`guards` 是场景键（场景编号）→ 条目。条目只有 `fingerprint`（64 位小写十六进制）与 `tests`（非空数组）；每个测试只有 `repo`（仓库别名）、`path`（仓内相对路径，不含 `..`）与 `name`（非空测试名）。出现格式外字段或值不合格时整份索引不合格：`status --json` 的 `guard_index` 与工作台“要注意的”写明文件与问题，各场景按没有条目显示，`distill submit` 拒绝写入。`regression.yaml` 是符号链接（包括指向不存在目标的）、目录或其他非普通文件时同样不合格；只有路径确实不存在时按空索引。
- 显示：索引里有该场景的条目即“已沉淀”，列出测试位置；条目的指纹与场景当前指纹不同时标“测试对应旧内容”。“待沉淀”见 §1。索引里引用的场景不存在时条目照旧留在文件里，不显示。
- 条目只由 `distill submit` 写入。场景内容改了、状态变了，看板都不删除或改写条目；开发者按新内容重新沉淀、`distill submit` 成功时，这个场景的条目整条替换为新的指纹与测试位置。开发者也可以直接编辑这份文件，改动随提交审核。
- 运行准备比较产品快照时不计入索引引用的测试文件，写测试不会让环境重启。

## 8. 沉淀

- `distill prepare [键…] [--session]`：缺省为全部待沉淀场景；准备范围连同每个场景准备时的指纹记在本机沉淀记录里；指名状态不是通过的场景时返回 `distill-not-passing`，写明当前状态；其余指定的场景须为待沉淀，否则返回 `not-distillable`，逐条写明原因（没有经真实入口的独立通过，或索引里已有当前内容的条目）；一条都没有时返回 `nothing-to-distill`。同一检出只能有一个进行中的沉淀（`distill-prepared`；交不了的用 `distill abandon` 放弃）。工作目录 `<数据目录>/distills/<编号>/` 含 `prompt.md`、`scenarios.yaml`、`acceptance.json`（独立通过的结果编号、执行者、执行时间、产出机器、分支、运行目录）、`repos.json`。会话按随包 regression-distill 技能在当前检出写测试（不提交），自己运行一遍，再写出 `guard.json`。
- `guard.json`（YAML 或 JSON）：`{"guards": {<场景键>: {"tests": [{"repo": <别名>, "path": <仓内相对路径>, "name": <测试名>}]}}}`，只接受这些字段。`distill submit [--report 文件] [--work N]` 先找到当前检出进行中的沉淀：给了 `--work` 时须是当前检出进行中的那个沉淀，不是（别的检出的、已提交的或不存在的）返回 `work-state-invalid`；当前检出没有进行中的沉淀同样返回 `work-state-invalid`，提示先 `distill prepare`。报告缺省取这个沉淀目录里的 `guard.json`，`--report` 指定别的文件，两种调用都一样。文件读不了或结构不对返回 `report-invalid`。
- `distill submit` 经守护进程登记，逐条核对：报告里的场景都在这个沉淀的准备范围内（可以只交回范围的一部分；范围外的返回 `distill-invalid`，写明“不在沉淀 #N 的准备范围内”）；场景内容与准备时相同（指纹变了返回 `distill-changed`，写明这些场景，索引不改：从报告里去掉它们再提交其余的，新内容等本次沉淀提交后重新 `distill prepare`）；场景在当前检出存在且状态为通过（否则 `distill-not-passing`，写明当前状态）；当前指纹上有经真实入口的 Agent 独立通过（否则 `not-distillable`）；每个测试的仓库是已登记的仓库（“仓库 <别名> 没有登记”）、文件在当前检出该仓库里存在（“测试文件不存在”）且是普通文件（目录、符号链接或越出仓库都写“不是普通文件”）。任一条不合格返回 `distill-invalid` 并列出全部问题，索引与测试文件都不改。全部合格后把条目写进 `regression.yaml`（`fingerprint` 取准备时的场景指纹，即场景当前指纹；同一场景已有的条目整条替换），这个沉淀随之结束；测试与索引留作未提交改动供开发者审核；不运行测试。写入时对这份索引加锁（按索引文件的实际路径），锁内重读、合并后经同目录临时文件原子替换，同时进行的提交互不覆盖条目。输出 `{ok, checkout, work, index, guards, entries, next}`，`work` 为结束的沉淀编号，`entries` 为写入的条目。
- `distill abandon [--work N]`：放弃当前检出进行中的沉淀（例如准备范围里的场景都改了、这次交不了），之后可以重新 `distill prepare`。给了 `--work` 时须是当前检出进行中的那个沉淀，否则返回 `work-state-invalid`；当前检出没有进行中的沉淀同样返回 `work-state-invalid`。只把这个沉淀标为放弃（abandoned），测试文件、`regression.yaml` 与沉淀目录都不动。输出 `{ok, checkout, work, status: "abandoned"}`。
- `--work` 须为正整数，否则返回 `invalid-arguments`。`distill submit` 与 `distill abandon` 取同一把锁：锁按 `regression.yaml` 的实际路径取，共用一个场景目录的几个检出同时提交时依次写入、条目都保留；同一沉淀不会既放弃又提交，后到的返回 `work-state-invalid`。
- 工作台“沉淀”按钮仅本机可用，作用是启动一个无头沉淀会话。

## 9. 编写

所有编写都直接改产品仓库里的文件，开发者审核提交；看板不存场景版本，也不回写场景内容。

### 场景文件格式

```yaml
metadata:
  requirement: …
  version: 3            # 文字或数字
  owner: …
  sources: [{ref: …, version: …, confirmed_by: …}]   # 非空
  tags: [..]            # 可选
sops:
  - id: N1
    title: …
    actor: …
    entry: …
    must: [..]               # 可选
    scenarios:
      - id: P01
        polarity: negative
        negative_type: stale-input
        title: 签收第 8 天申请退款 → 提示已超过申请期限
        actor: 买家
        priority: P1
        verify: api
        refs: ["refund.md#R1"]
        initial_state: ["订单已签收 8 天"]
        steps: ["申请退款"]
        expected: ["提示已超过申请期限"]
        forbidden_effects: ["生成退款记录"]
        # 可选字段有 evidence_hints、tags，反向场景必填 negative_type
```

只接受 JSON 数据类型的 YAML（无锚点、别名、标签、重复键，数字有限）。节点编号在文件内唯一；场景编号在整个场景目录里唯一、不含 `#`，两份文件出现同一个编号时两份都不合格，问题写明另一份文件；`initial_state`、`steps`、`expected` 非空。每个节点有一个或多个场景，`polarity` 可为 `positive` 或 `negative`。工作区的 `metadata.status` 和节点的 `negative_exempt` 都是不合格字段，须删掉该行。读 Git 提交时只取文件头与节点的格式内字段，包括线上口径、内容索引和上线登记。反向场景的 `negative_type` 取：`empty-input`、`over-length`、`not-found`、`permission`、`cross-tenant`、`duplicate`、`concurrency`、`disconnect`、`timeout`、`archived`、`invalid-input`、`incomplete-input`、`interrupted`、`stale-input`、`tampered-input`、`other`。`verify` 须为已声明的入口。问题文字写明场景文件名（含 .yaml），并附字段与可定位的行号（`scenario-file-invalid`）。

### 收件箱与合并

- **上传**：内网页面或 `inbox add` 上传 UTF-8 文本（≤2 MiB）。`cases` 按用例格式校验：`metadata{module, feature, owner, last_reviewed: YYYY-MM-DD, tags?}`，`test_cases[]{id, title, priority: P0\|P1\|P2, type: functional\|ui\|security\|performance\|accessibility, steps, expected_results, tags, description?, preconditions?, auto?}`。编号须匹配 `^TC_[A-Z0-9_]{3,}_[0-9]{3,}$`，末段至少三位 ASCII 数字，`TC_CACB_1266` 合格；同一文件不得重号，不合格仍返回 `cases-invalid`。问题文字写出用例编号（含不合格的编号），缺少编号时用条目位置定位。编号原样进入收件箱与后续合并。`sop` 须含六个标题（见下）。状态从 pending 变为 merged 或 rejected。用 `inbox reject` 拒绝条目，`inbox done` 只用于 SOP。用例经 `draft submit` 登记为已合并，收件箱页与 `inbox show` 的 `item.cases` 列出该条目下每条用例的去处、关联场景和说明。

### 要定的事

`choice add --file 文件` 读取非空 JSON 数组。每项含 `sop`（如 refund.md）、`kind`、`title`（40 字）、`situation`（160 字）、`options`（2～4 项，每项含 `text` 60 字和 `effect` 80 字）、`reason`（160 字）。括号内是上限，文字必填，不能有用例、场景和规则编号与 HTML，`title`、`text` 与 `line` 末尾的句号自动去掉。第一项是建议。同产品、同分支、同 SOP 的有效标题不能重复。整批登记，件数不限。有一处不合格就整批拒绝，指出第几件的哪一项。

- `ask` 用于拿不准或资料互相矛盾的事，请人选，没答复时先按建议。资料里没写明、用户看得见而 AI 能定的用 `tell`，另写 `line`，一行 50 字以内说明谁会看到什么，文字限制同上。其余种类不许带 `line`。难以撤回的用 `irreversible`，没答复不能做。只有本人能动手的事登记到待人处理。
- 返回 `asked`、`told` 两组编号与标题，以及 `next`。先按建议写规则，运行 `sop submit`，再运行 `choice wait`。只有难以撤回的事时直接运行 `choice wait`。
- `choice wait [--timeout 秒]` 等看板拿资料核对本检出的规则。默认等 1800 秒，0 不限时。看板重启时接着等，有任务但看板未运行时报错。返回 `check: {state,text,launch}`，状态为 `done`（核对过）、`none`（没有待核对内容或本机没有资料）、`stuck`（没做成）。超时退出码 3，状态为 `running` 或 `queued`。
- `to_fix` 列本分支核对出来的批注：编号、规则、规则原句、资料名与原文、改法和关联的决定编号。先照资料改规则、提交并用 `draft resolve` 登记，再等一次。`to_write` 列定了还没引用正确的事。`next` 说明下一步。
- 没有待改批注且有新的事时才返回 `say`。原样转告使用者，先列请他选的，再列定了才能动的，最后逐件告知 AI 定的，多份 SOP 按一级标题分组。全程使用记录编号如 #12。只对本次逐件列出的记录更新 `told_at`，先前说过、仍未答复或没看过的只报件数。
- `choice answer 12=2 13=按自然日计算 --rest --as 姓名` 转达答复。纯数字是从 1 起的选项序号，其他为答复原话。可改任何没关掉的决定，保留此前答复，答复也算看过。`--rest` 可单用，只处理本分支已告知的其余事项。未答的 `ask` 按建议登记，未看的 `tell` 只记看过，难以撤回的保留。返回 `saved`（答复编号）、`seen`（这次记成看过的编号）、`unseen`（剩余未看件数）、`answered_by`、`to_write` 和 `waiting`。
- `choice list [--sop 文件] [--all]` 返回 `choices`，缺省列本分支没关掉且还没上线的事，含 `owner`（human 或 ai）、`effective`（答复优先，否则取建议，难以撤回的未答时为空）、`waiting`（等人答复）、`unseen`（未答复、未看且未关闭的告知项）、`written`、`rules`（引用正确的规则）、`behind`（答复和原来的做法不同、还没跟上：规则引用着旧的那句，或难以撤回的还没做）、`reason` 和 `online`。加 `--all` 包含已上线和关掉的记录。`choice close 12 --note 说明` 关掉做完了的或不用再定的，返回 `closed`。难以撤回的只是做一次的事（真实付款、清理数据）不写进规则，做完就这样关掉。
- 在业务规则内写两行，第二行照抄现行做法。按 `quotes.norm` 比较。引用正确且规则自己的口径与线上一致即不再列出。引用不去产品资料中查，也计入原文是否已经更换的判断。

```markdown
来源：要定的事 #12
> 收，按自然日算满 7 天
```

`sop submit` 和口径存疑写回都核对引用。编号不属于本产品、已关掉、需要明确答复却未答或引文不符，返回 `sop-invalid`。提交成功时 `choices_to_write` 列出本分支该 SOP 尚未引用正确的 `{id,kind,title,effective}`。`status --json` 的 `choices` 含 `waiting`、`unseen`、`to_write`、`to_fix` 四组编号和标题，最后一组另有规则引用 `rule`。`run wait` 与 `draft wait` 的 JSON 在有待写内容时附 `to_write`。`summary --json` 与首页使用同一结构，只汇总本检出及全产品的待决定存疑。

### 拿资料核对规则

`sop submit` 返回 `check` 与 `next`，请看板优先启动 `checking-rules`，和核对场景共用 `check`。本检出提交过 SOP 就能自动开始，看板启动时继续。编写过 SOP、场景或说明的会话不能核对。同批未核对句子和同版提示词自动最多启动两次，失败后显示原因和运行编号，可在本机重试。

仅核对与线上口径不同、在本检出编写过而且资料还在、本分支没有待处理资料批注的规则。历次编写给出的资料都算：有出处的同一份取最近给的一版，没有出处的后来又给了同名文件时换成新的。正文去掉引用与来源行后分句，跳过线上同一条规则和历次资料核对中已有的句子。引用的决定有答复、由独立核对登记或带冲突原文时，与现行做法互相包含的句子也跳过。超过 40 条按 SOP 分批，一份不拆。

启动会话在 `SOP_BOARD_CHECK_STEP=checking-rules` 下运行 `draft check --here`。工作目录有 `rules/`（全文、待核对句子、引用的决定）、`sop/`（范围内的、规则引用到的、用同一份资料写的 SOP，去掉确认记录）、`sources/`、`sources.json`（名字、位置和给出的时间，不同的资料同名时后面加编号）和 `prompt.md`。声明了 Git 资料位置时还给出列文件和读文件的命令。

`draft findings --work 编号` 读取 `findings.json`，形如 `{"rules":[{"rule":"refund.md#R2","found":[]}]}`。每条范围内规则恰好一次，没有发现留空数组。每项发现给出 `says` 和规则正文原句 `text`。引用须在清单对应资料或 Git 资料位置内的文件中找到，后者写仓库内路径，或从资料目录写起的路径。给出 `choice` 时须是该规则引用且未关闭、未答复的编号。有一处不合格就整份不登记，一次列出全部不合格处；核对期间已改的规则列入 `stale`，不登记。

| says | 另外给出的内容与处理 |
| --- | --- |
| stated | AI 定的事其实有明确依据。给 `choice,source,quote,fix`，记规则批注，处理前暂不向人列出这件事 |
| differs | 规则与资料不符或缺条件。给 `source,quote,fix`，记规则批注。带 `choice` 时那件事同样暂不列出 |
| conflict | 给至少两处 `quotes: [{source,quote}]` 和 `entry`。有 `choice` 就改为提问，清空告知行和已告知、已看记录，否则新增提问 |
| untold | 给 `entry`，补登记遗漏的 `ask` 或 `tell` |

`entry` 复用登记校验，SOP 取自规则。冲突固定为 `ask`，遗漏项的 `kind` 和告知用的 `line` 都放在 `entry` 内。每条有效规则记录核对时的规范化句子。采纳批注后用 `draft resolve 编号 --note 说明` 记录改后的各句，关闭关联决定并写明资料原文。不采纳加 `--reject` 并写明理由，关联决定恢复显示。

`stated`、`differs` 的批注要改的是规则。改好之前，新场景照常能执行，规则的核对状态不变，`draft wait` 不因它停下，说明照常能读，并在最后逐条列出资料原文与出处。

### 首页与结果

首页与 `summary` 共用当前检出的数据。首页先写业务名和需要做的事，有待选项时优先报第一张卡片的总件数。只剩没看过的决定时，全部通过就提醒上线前看一眼。两类都没有、只有要到对话里说的话时，标题写去对话里说一声。什么都没有时才打勾，副题链接到待处理件数最多的其他迭代。提醒列在卡片前：项目配置没完成、核对受阻、场景文件读不出来各一条，未落实的答复与资料不符合成一条，给一句话复制到对话里。本机可重试资料核对。

- **要你选的**先列 `ask`，预选建议，再列 `irreversible`，标“你定了才动”，未选不提交。资料有冲突时在问题下列原文。只有本人能做的事取自本机当前检出，关联场景须在本迭代且还没通过，无关联场景的只留最近 7 天，内容相同的合并。口径存疑只列所指规则正在本检出改动的。
- **AI 替你定的，你还没看过**按业务 SOP 分组列全。展开可以改，标出目前采用的选项。“都看过了，没问题”只提交本页列出的编号。资料核对完成或进行中时在列表上方说明。
- **结果**直接展开。结论依次看失败、需求变更、正在验收、受阻、还没验、都通过了。由人验收、先不验另列。失败显示标题和第一句发现，受阻按原因折叠，其他分支带来的场景按来源列条数，本机有该分支时链接到它的首页。
- **定过的**折叠显示看过或已答复的事项，写明依据或答复人，可以改。

每 20 秒比较 `revision`，编辑中暂停刷新，刷新后恢复展开内容。

`summary` 输出 Markdown，平时报没看过的件数，全部通过或带 `--release` 时逐件列出。文字汇总更新逐件列出事项的 `told_at`，`summary --json` 只读。

### 业务 SOP

- `sop prepare --source <资料>...`（文件或 Notion 页面的链接，最多 32 份、每份 ≤20 MiB）把资料复制到 `<数据目录>/authoring/<编号>/sources/<n>/`，写 `sources.json`（每份的 `name`、`path`、`sha256`；声明了资料位置时另有出处，见下）、`inflight.json`（别处正在改的规则与场景，见 §1）、`doubts.json`（还没写回的口径存疑，结构同 `doubt list` 的每条，见 §1“线上口径与口径存疑”）与 `prompt.md`。
- 会话先逐份核对场景目录中已有的 SOP，找出业务交叉（见[标准](standard.md)第 5 节）；新规则改变已有规则口径的，同时改正已有 SOP（同样 `sop submit`）；资料没说已有规则跟不跟着变的，登记成[要定的事](#要定的事)。然后在场景目录写 SOP Markdown，二级标题须有：业务目标与范围、角色、业务规则（其下 `###`/`####` 的 `R<n>` 规则小节）、流程图、禁止的副作用、未覆盖范围。规则编号是口径的锚点：一份 SOP 里不重复，新规则接着往后排，已有编号不改、不复用，删掉的编号作废。规则只认「业务规则」一节里的 `R<n>` 小节：别的章节按规则编号起的小标题（如“R6 的依据”）与规则正文里同编号的小标题（如“R33 补充”）不算重复。SOP 里引用别的规则一律写成 `<SOP 文件>.md#R<n>`，一条规则写一个，不写区间与简称；引用紧跟在文字后面时用反引号括起或在前面加空格，否则前面的字会被算进文件名。
- `sop submit --file <场景目录下的 .md>` 校验六个标题、规则编号不重复、规则引用是固定写法（散文写法如“《某文件》R3”“R4～R6”返回 `sop-invalid`，写明所在的规则与原文）、每个固定写法的引用指向场景目录里存在的 SOP 与它「业务规则」里的编号（不存在的返回 `sop-invalid`，写明哪条规则里的哪个引用；前面的字被算进文件名时给出本来的写法；编号不存在时列出那份 SOP 现有的规则）后更新文末的 `## 确认记录`，没有这一节时新建：确认人与时间换成这一次的；这次用到的资料换成这一版；之前登记的其余资料与别的行保留，不再是依据的由会话删掉那一行。带 `--settles <存疑编号>`（可重复）时，先核对这些口径存疑都已有人的决定（否则 409 `doubt-state-invalid`，SOP 不动），提交成功后把它们关闭，输出另带 `settled`（这次关闭的编号）。
- 一次 `sop prepare` 后，新 SOP 与随之改正的已有 SOP 分别 `sop submit`，每份各自校验、更新确认记录，都记下这次工作 `sources.json` 里的资料。首次提交把工作标为 submitted，后续仍可继续提交；本机与业务记录库的同一条工作结果累计列出各文件的文件名、确认人和时间，业务记录库另按次记下登记时各条规则自己的话与引用原文的摘要（`registered`），之后据此判断哪些规则改过；文件退回较早登记的一版时，和那一次比。同一个人在同一分钟里再次登记同一份 SOP 时，确认人那一行的时刻写到秒，同一秒里再登记时写到微秒，分得清是哪一次。
- 不带 `--work` 时取本检出最近一次 SOP 编写工作；带 `--work <编号>` 时使用指定工作。prepared 和 submitted 都可提交，abandoned 返回 `work-state-invalid`，从未准备过则返回 `work-not-found`。有新资料时重新 `sop prepare`，之后不带编号的提交归入新工作。

**资料的出处与变化**（项目声明了资料位置 `sources`，或业务 SOP 用到了 Notion 页面时，§2）：业务 SOP 记下每份资料出自哪一版；规则里 `>` 开头的行是它引用的资料原文，看板拿原文和资料现在的一版比，之后资料或规则单方面改了，都指出是哪条规则、哪句话。只提示，不拦登记、准备与验收。不要求资料有固定格式，也不判断意思。资料有两种，同一条规则可以两种都引用：

- **资料位置里的文件**（Git）：整个项目一处，版本就是 git 提交。看板只读资料仓库的 `origin/<分支>`，不切分支、不动工作区、不提交、不推送。
- **Notion 页面**：跟着这份业务 SOP 走，编写时给出链接，写进它的确认记录，所以两个分支各用各的文档。和文件不同的地方见下面“Notion 页面”一条，其余规则两种一样。

- **取得**（Git）：`sop prepare`、`run prepare` 与 `settle_doubts` 立刻 `git fetch` 一次（两次至少隔 15 秒），`status` 与业务 SOP 页距上一次超过 5 分钟才取；超时 30 秒，不询问凭据。记录在 `<数据目录>/sources-fetch.json`。取不到时按上一次取得的那一版比较，读不到资料位置时不比较，两种都在提示里写明；原因只在本机给出。
- **`sop prepare` 取哪一版**（Git）：给的文件属于资料仓库（哪个副本、哪个工作树都行，按 origin 认）并在资料目录下时，取资料分支上最新的一版，本机副本旧了、没有这份文件都不影响。不在资料位置里的、改了还没推送的，用本机的内容，算只在本机。输出与 `sources.json` 的每份资料另有 `state`、`origin`、`where`：`state` 为 `placed`（在资料位置里，`origin` 为 `{repo, branch, path, commit}`）、`local`（只在本机）或 `plain`（读不到资料位置，没有核对出处），后两种 `origin` 为 null；`where` 写明取自哪里或为什么只在本机。`name` 是在资料目录里的路径，规则与确认记录用它称呼这份资料。准备时的资料位置记在工作目录的 `place.json`，`prompt.md` 多一节「资料位置」。准备时取的一版只用来核对这份 SOP 在这次工作里的第一次登记；之后再登记，和别的登记过的资料一样按现在的一版核对。
- **Notion 页面**：
  - 取哪几页：给出的页面，和它们的 PRD 字段（`notion.prd`，关联、网址、文字里的链接都行）链接的页面。`unread` 列出链接着、却没有读到的（写明原因）和不是 Notion 页面的链接，`linked` 列出这几页正文里还链接着的别的页面，读不读由使用者定。给出的页面一次也没有取到过时返回 `source-invalid`。
  - 名字写成 `《标题》`；登记之后标题改了仍用登记的名字，重名的加 `-2`。`origin` 为 `{repo: "Notion 页面", branch: "", path: <页面编号>, commit: <版本>, url, at}`，版本是清理后文字的 sha256 前 16 位。确认记录写 `- 资料：《标题》（Notion 页面 <链接>，<时间> 取得，sha256 <版本>）`。
  - 比的是清理后的文字：表格写成一行一行，`@` 某人、某页写成名字，图片、附件只留说明，颜色与折叠等样式去掉。所以只加粗、换图片不算改。
  - 取得：`sop prepare` 立刻取；`run prepare`、`sop submit`、`settle_doubts` 与命令行的 `status` 距上一次满 15 秒就取，业务 SOP 页满 5 分钟才取。取到的新一版存进业务记录库的 `notion_pages`，用共享库时同一产品的各台机器共用：没有连接 Notion 的机器，按别的机器最近取到的一版比。上一次取没取到记在 `<数据目录>/notion-fetch.json`。
  - 取不到（没有共享给这个连接或这个账号打不开、在回收站里、授权或个人令牌失效、连不上）时按最近取到的一版比，写明是哪个时间取得的；一次都没有取到过的写明没有比较。页面有几处没有读到时也写明：引用的话以前读得更全的一版里有、现在找不到，又没有相近的句子时，不说成没了，也不记成“没有核对资料”；新定的规则找不到引用的话时，写明可能在没读到的地方。原因只在本机给出。
  - 上线后不再比：规则随上线带上线、之后没有再改（§1“上线记录与迭代范围”），它引用的 Notion 文字就不再比；一个页面用到它的规则都是这样时，页面也不再去取。规则一改，下次登记就和最新的一版比。上线过、现在的原文又和这几处之一相同的算没有再改：最近一次上线、本分支最近一次上线、线上分支现在的一版；只和更早的某一次相同，是改过又改回来，照样比。业务 SOP 页写明哪几条从哪次上线起不再比。没有上线记录的项目一直比。资料位置里的文件不受上线影响。
  - `source diff <页面> <旧版> [<新版>]`：两版清理后文字的差异，提示里“查看差异”给的就是它。`source edit <页面> --old <原文> --new <换成的原文>`：`--old` 要和 Notion 给出的原样一字不差、恰好出现一次，对不上返回 `source-edit-invalid`，`passages` 给出相关几处的原样。写之前的原文存在 `<数据目录>/notion-edits/`；写完重新读一次，输出 `{name, url, saved, checked, version, diff}`；写的时候连接断了也重新读，没有写进去或看不出来时返回 `notion-failed` 并写明。只有这条命令会改 Notion，会话先把要改的那句给使用者看过、同意了才运行。
- **确认记录**：在资料位置里的写 `- 资料：<名字>（<仓库名> 的 <分支> 分支 <仓内路径>，提交 <提交>，sha256 <摘要>）`，只在本机的写 `- 资料：<名字>（只在本机，sha256 <摘要>）`，没有核对出处的只写名字与摘要（已有同一份资料的出处时留着出处那一行）。不写远端地址与本机路径。没处理完的规则另写成 `- 资料变了，规则还没跟上：R1、R3（<名字>，从提交 <提交> 起）` 与 `- 资料还没写上：R1、R2`；没有核对过的旧规则写成 `- 没有核对资料：R4（没有引用资料里的原文，或引用的找不到）`。
- **怎样算找到**：一行 `>` 是一处引用，省略的地方写“……”，各段按先后都要在同一份资料里。空格、排版记号、引号样式与全角半角不同不算；数字、标点与大小写不同算；划掉的文字与注释当作没有。资料是 UTF-8 文本就行（Markdown、HTML、代码，不超过 4 MiB），Word 与图片找不了。规则写明了出自哪份资料（写它的名字、仓内路径，或不重名的文件名）而那份里有的，只算那一份；写明了而这次没有给出的，直接读资料位置里现在的一版，找到就记进确认记录。
- **资料还没写上**：和上次登记比，新定或改过的规则（只改来源那一行、引用别的规则的写法或排版不算）没有引用原文、有一处在资料里找不到（以前写过又改掉的不算，见下一条），或自己的话改了而引用没换。写进确认记录，留到补上为止；登记的输出和各处的提示都写明缺什么：找不到的那一句和资料位置里最接近的一句，或没有跟着换、还引用着的那一句。原文后来写进了资料的，提示再登记一次。`settle_doubts` 写回的规则也这样核对（§14）。没有改到的旧规则，没有引用资料原文、或引用的找不到的，不列进来，写进确认记录的“没有核对资料”，登记的输出也列出编号：以后资料改了，看不出它们受没受影响。其余的规则，引用的原文每次都到资料现在的一版里找，找不到了而确认记录没有写缘由的（合并分支时确认记录没有合全，或改了还没登记），也列在这里。
- **资料变了**：规则引用的那句话在登记时的一版里有，在现在的一版里改了或没了。只抄了半句的看它所在的整句，后面接了别的字也算改了；表格按格比，带上这一行的名字；只换排版或先后不算。提示写明规则与改动前后两句，没有相近的句子时写明没有了；文件已经不在、原文在别的资料里还有的不算。引用的原文登记时的一版里没有、现在也找不到的，往回看这份资料最近 20 版：以前写过、后来改掉或删掉的也算资料变了，从最后还有它的那个提交比起；合并分支时确认记录没有合全、规则引用了资料以前的说法时会这样。规则和引用没有跟着换就重新登记的，提示仍在，仍从原来那个提交比起。
- **资料另有改动**：登记过的资料里新增或删去的句子，没有规则引用。新增与删去各最多写出 8 处；代码文件与网页里的脚本、样式只列写给人看的文字（有中日韩文字，或连着三个以上的单词），注释、取值和代码本身不列。新的一句已经有规则引用时，它换掉的那一句不另列。以新的一版登记时，输出里最后列一次，之后不再列出。没有规则引用的文件已经不在时也写在这里，不再是依据的由会话删去确认记录里那一行。`run prepare` 与 brief 不列这一类。
- **登记过的内容**按确认记录里的确认人与时刻在业务记录库里找。两个分支各自登记过、合并后有两行确认人的，每条规则和它最近改成的那一版比；合并时两边的确认记录都留下，下次登记时合成一份。对不上时（登记早于这项记录，或在别的库里登记）以线上分支那一版为底；都没有时写明这次没有核对哪些规则改了口径，从这次登记起开始比较，引用的原文照样去找。读不到资料位置、或这台机器没有声明时照常登记，改过的规则留到下一次能核对时再核对，登记过的资料也留着原来那一版。登记时的那个提交读不到（资料仓库改写过历史），或资料不是能逐句比较的文本时，提示写明有新的一版、看不出改了哪几句，并列出写明用到它的规则，这些规则不再另列成资料还没写上。
- **去掉提示**：规则和引用跟上之后重新登记。不用改的用 `--source-ok <规则编号>`（可重复）带 `--note <理由>`：资料本来就写着、口径来自别的规则、资料的改动不影响这条规则，或资料找不了文字。确认记录写 `- 资料不用改：R2（<理由>；<登记人>，<时间>）`，资料变了的写 `- 资料变了，规则不用改：R1（…）`；这条规则再改、或引用的原文又变了时作废。两个选项缺一个返回 `invalid-arguments`（退出码 2）；规则编号不在这份 SOP 里，或项目没有声明资料位置、这份 SOP 也没有用到 Notion 页面，返回 `sop-invalid`。
- **`sop submit` 输出的 `source_check`**：`{checked, note, traced, spread, changed, behind, others, unquoted, text}`，没有声明资料位置、也没有用到 Notion 页面时为 null；没能核对时只有 `checked`（false）、`note`（原因）与 `text`。`traced` 是引用的原文都找到了的规则 `[{rule, title, sources: [{name, commit, where, latest}]}]`，`latest` 为 false 是没有取到最新一版，`text` 只说上次取到的那一版里有；`spread` 是引用的话在那份资料里不止一处的 `[{rule, quote, name, count}]`（几处一字不差也算），只改了其中一处时看不出来，要把前后的字多抄一点；`changed` 是资料变了、还没跟上的 `[{rule, title, name, since, since_said, gone, sentences: [{before, after}]}]`；`behind` 是资料还没写上的 `[{rule, title, why, missing: [{quote, closest, source}]}]`；`others` 是登记过的资料换成新的一版时，其中没有规则引用的改动 `[{name, registered, current, registered_said, current_said, added, removed, more}]`；`…_said` 是这一版给人看的写法（`提交 <提交>` 或 `<时间> 取得的一版`）；`unquoted` 是没有改到、以后看不出受没受影响的规则编号。规则写的和引用的是不是一个意思，由会话照 `text` 逐条看。
- **`source_prompts`**：`status --json`、`sop prepare` 与 `run prepare` 都带；没有声明资料位置、没有连接 Notion，也没有业务 SOP 用到 Notion 页面时为 null。`{place: {repo, branch, path, commit, fetched_at, local}, notion: {way, connected, expired, workspace, by, waiting, error}, note, reason, unread: [{sop, name, note, reason}], shipped: [{sop, rules, release}], changed, others, elsewhere, behind: [{sop, rules: [{rule, why, missing}]}], local_only: [{sop, names}], tracked, text}`：`place` 与 `notion` 没有声明时为 null；`note` 写资料位置没有取到最新一版或没有比较，`reason` 是原因，只在本机给出；`unread` 是没有取到、没有读全的 Notion 页面，`shipped` 是随上线不再和 Notion 比的规则，按从哪次上线起分开列；`changed` 是 `[{sop, name, path, registered, current, registered_said, current_said, gone, waiting, blind, rules: [{rule, sentences: [{before, after}]}], diff}]`，`waiting` 为 true 是重新登记过、规则还没跟上，`blind` 是看不出改了哪几句的原因；`others` 是资料另有改动 `[{sop, name, path, registered, current, registered_said, current_said, gone, added, removed, more, diff}]`，`more` 是没有写出的处数；`diff` 是查看差异的命令，只在本机给出；`behind` 的 `why` 与 `missing` 同 `source_check`，没有比较时为空；`elsewhere` 是登记时的出处不在现在的资料位置里、没有比较的资料；`tracked` 是记着出处的业务 SOP；`text` 是逐行的提示，缩进的行是上一行的补充，`status` 的文字输出照它写，“只在本机”合成一行。`status` 与 `sop prepare` 列出全部业务 SOP；`run prepare` 与 brief 只留本轮场景的 `refs` 指到的那几份业务 SOP，每份的规则都列，不列资料另有改动和只在本机的，没有可说的为 null。brief 里的要转述进报告，不写原因与查看差异的命令。
- 看不出来的：规则写的和引用的不是一个意思，或资料别处写着相反的结论；规则改了却没有重新登记；规则被删掉而资料里还写着。引用的话在 Notion 页面里同一行还有一处一样的。声明之前登记的业务 SOP 没有出处，不提示，下次以资料位置里的资料登记时补上。

### 写场景、核对与执行

`sop submit` 返回的 `to_check` 只列这份 SOP 中待核对的规则。一个检出内的规则按 `文件名.md#R编号` 识别，核对状态依次判断如下。

| 值 | 条件 |
| --- | --- |
| `online` | 与线上分支同一规则的口径摘要相同，不需核对 |
| `unchecked` | 当前口径没有核对记录 |
| `open` | 已核对，规则仍有未处理批注（拿资料核对规则记下的不算） |
| `checked` | 已核对，规则批注已处理完 |

规则核对用 `quotes.mark(text)["body"]` 比较规则自己的话。只改引用其他规则的写法、空白、反引号、资料原文（`>` 引用行）或紧挨引用的出处说明，不会触发核对。线上内容索引格式为 4，每条规则另存这份摘要与规则全文，供逐句核对，其他分支改动的比较仍用 `sop_rules.meaning`。改场景不影响核对状态。工作目录在 `<数据目录>/drafts/<工作编号>/`，以命令返回的 `directory` 为准。编写与核对都属于 `draft` 工作，范围第一项为 `write`（写场景）、`check-sources`（拿资料核对规则）、`check`（核对场景）、`guide`（写说明）或 `check-guide`（核对说明）。省略 `--work` 时各取当前检出同类工作中最新的未提交项。

#### 写场景

按 SOP 写、补缺陷场景与合并测试用例都从 `draft prepare` 开始。多次给 `--sop` 取点名文件的全部规则，省略时取本检出全部 `unchecked` 与 `open` 规则。只有点名的 `--inbox` 待合并用例进入范围。没有规则也没有用例时返回 `nothing-to-draft`。准备与提交都要求场景文件合格。

- 输出 `{ok, work, directory, prompt, rules: [{rule, check, scenarios}], inbox}`，其中 `scenarios` 是条数。读 `prompt.md` 后编辑产品仓库的场景文件。
- `rules.json` 逐条给出规则引用、标题、正文、核对状态与验证它的场景（编号、标题、文件、节点、执行资格）。`places.json` 列出现有文件、节点、场景数、验证的规则和各 SOP 的规则目录。`before.json` 按场景编号记录标题、四要素、指纹、角色、入口、正反向、引用、文件与节点。`inflight.json` 列出别处正在改的内容。`inbox/` 放用例原文，没选用例时为空。
- 新增场景的标题写成“什么情况 → 看到什么”，两边都有文字，全长至多 100 字。`refs` 至少引用一条规则，不写 `inbox:`。新增或四要素改过的场景引用的规则都须存在。用例与 SOP 冲突时按 SOP；SOP 没写到的先按[要定的事](#要定的事)定下、写回 SOP，再提交场景。
- 提交与判断执行资格都检查归位。文件中没有老场景，且它涉及的每份 SOP 都有老场景放在别处时，返回 `placement-invalid`，按新文件中引用各份 SOP 的场景数从多到少列出前三份 SOP，每份再按老场景数列出前三个去处，超出时写明总数。确实需要拆分业务领域时先移入老场景。已有文件之间不做判断。

处理用例时在工作目录写 `cases.json`，用例编号恰好覆盖所选条目的全部用例。每项的 `to` 取下列四种去处之一。写入场景和已有覆盖须给出存在的场景编号，已有覆盖、项目测试和不采纳须写说明。

```json
{
  "TC_REFUND_001": {"to":"scenario","scenarios":["S1"],"note":""},
  "TC_REFUND_002": {"to":"covered","scenarios":["S2"],"note":"已检查退款金额的两位小数"},
  "TC_REFUND_003": {"to":"project-test","scenarios":[],"note":"需要检查数据库行数"},
  "TC_REFUND_004": {"to":"rejected","scenarios":[],"note":"已确认只按实付金额退款"}
}
```

`draft submit` 校验失败时退出 1，逐项列出问题，场景文件和收件箱保持原样。成功时返回新增 `added: [{scenario, title}]`（编写期间从线上分支合进来的场景不算，也不查它们的标题；`new_files`、`new_nodes` 同样不算）、移除的编号 `removed`、四要素差异 `changed: [{scenario, title, status, fields: {字段: {before, after}}}]`（`status` 为 `confirmed` 或 `draft`），以及 `attribute_changes`、`new_files`、`new_nodes`、`moved`、`total_before`、`total_after`。另列待核对的规则引用 `to_check`、待核对场景编号 `pending` 与下一步 `next`。工作结果连同 `cases` 写入业务库，与用例条目标为已合并在同一事务完成。

#### 独立核对场景

`draft check` 经守护进程启动类型为 `check` 的新会话，一次启动只做一份 SOP，优先选有待核对规则的第一份，重复给 `--sop` 可限定选择范围。代理参数与 `run launch` 相同。用 `launch status`、`run wait --launch N`、`launch stop --launch N` 查看、等待或停止，正常退出却没有登记核对结果时为 `no-work`。

核对会话运行 `draft check --here` 生成材料，输出 `{ok, work, directory, prompt, rules}`。准备和登记时都会查本检出的编写记录。本会话在本检出准备或提交过 SOP、场景或说明编写，都会收到 `check-not-independent`，应另开一个新对话运行，或用 `draft check` 让看板另起会话。取不到会话编号时照常办理。

- `sop.md` 包含范围内各份业务 SOP 的全文（去掉确认记录），以及这些场景引用到的其他 SOP 的规则原文。
- `rules/01-refund-R1.md` 等文件按输出的规则顺序编号，每条规则一份。先是规则原文，再是验证它的所有场景（编号、标题、是否待核对、角色、入口、规则引用与四要素），最后列出以前没有采纳的缺口与理由。没有场景时明确标出。材料不带用例编号和收件箱标记。
- `scope.json` 的 `rules` 保存规则引用到准备时正文摘要的映射，`bodies` 保存准备时用于逐句核对的文字，`pending` 列待核对编号。读 `prompt.md` 后逐条核对，在工作目录写 `findings.json`。以下假设范围只有一条规则，正文共三句。

```json
{
  "rules": [{
    "rule": "refund.md#R1",
    "clauses": [
      {"clause":"第七天仍能申请。","scenarios":[]},
      {"clause":"超期申请被拒。","scenarios":["S1"]},
      {"clause":"退款流水保留七年。","scenarios":[],"note":"入口不能查看历史存储期限"}
    ],
    "gaps": [{"clause":"第七天仍能申请。","wrong":"第七天拒绝","scenarios":["S1"],"why":"只试了第八天","fix":"补上第七天"}]
  }],
  "titles": [{"scenario":"S1","problem":"标题写七天，实际用了八天"}],
  "unspecified": [{"rule":"refund.md#R1","text":"按自然日还是 168 小时计算","answers":["按自然日，最后一天晚上还能申请","满 168 小时就拒绝"],"who":"最后一天晚上申请的买家会看到不同结果"}]
}
```

`draft findings` 要求范围内每条规则恰好一次，必填 `clauses` 和 `gaps`，无缺口写空数组。规则以前核对过的，只核对这次新写或改过的句子，以及验证它的场景少了一条的句子。`draft check --here` 逐句比对后在提示词里列出，其余句子的逐句结果从以前的核对中沿用（写在 `scope.json` 的 `carried`），登记时并入新结果。每句原文和缺口引用都必须出自本条规则自己的话，场景编号必须存在。逐句比对跳过标题行、资料引用、出处说明和代码块。每行去掉开头的列表标记或编号，用 `quotes.norm` 统一排版和字符宽度，再用换行连接。逐句标记全部匹配位置，剩余含文字或数字的片段逐一报出。没有验证场景时，应写明入口上无法验证的理由，或对应一处缺口（处理后的原句一方包含另一方）。

每条规则按准备时的摘要保存核对结果。输出 `checked`、准备后改过的 `stale` 以及 `gaps`、`titles`、`unspecified` 条数。每处缺口和每条标题问题分别产生署名“独立核对”的规则或场景批注。每处未写明的口径也生成一条规则批注，四项必填，answers 为 2～4 个非空答复，gap 保存 unspecified、answers 和 who，交由写场景的会话登记决定、写入规则或说明不采纳理由。运行记录页按 SOP 和规则计数，并显示缺口、标题问题、未写明事项各有多少。

#### 写说明与核对说明

`draft guide [--sop 文件]…` 为每份业务 SOP 准备一份说明。范围包括本检出提交的写场景工作中新增或改过、仍存在且当前内容未上线过的场景，以及没通过核对的新场景。缺省取涉及这些场景，且说明未写、覆盖不全、有批注待处理或说明引用失效的 SOP。这份 SOP 名下的场景所引规则还没核对、场景或规则批注没处理时，返回 `draft-not-ready`；别的 SOP 名下的场景顺带引用了它的规则，不影响它。工作目录有 `prompt.md`、`sop.md`、`rules/`、`notes.md`、`unverified.md`（决定不补场景的缺口与没有场景的原句，各带理由；缺口的原句已从规则中去掉的不列）。有现行说明时还提供 `guide/<SOP 文件名>`。

说明写在 `guide/` 下与 SOP 同名的 Markdown 文件中，只用以下格式。

- 开头一段结论（150 字内），随后可写至多四条 `-` 要点，每条 100 字内。页面取 SOP 标题，不写一级标题。
- 正文一至十二节，`##` 标题最多 40 字。段落最多 160 字，列表用 `-` 或 `1.`。列表项末尾必须、段落末尾可以写 `[编号、编号]`。表格用两至三列正文（每格最多 80 字），另加一列“场景”，填 `编号、编号`。没有场景的改填 `— R1：理由`，段落和列表仍加方括号。编号只在这两处出现，正文里不写用例编号或收件箱引用。
- 可选的 `## 这次没验到的` 放在最后一节，只用 `-` 列出规则明写、却没有一条场景走到过的事，每条末尾写 `[— R1：理由]`。页面把它显示在结论之后、其他各节之前。
- 每节至多一个 mermaid 图，只用 `flowchart`、`sequenceDiagram` 或 `stateDiagram-v2`，框与连线文字各最多 30 字。流程图颜色只用 `:::good`、`:::bad`、`:::muted`。不写指令、样式、链接、HTML 或其他代码块。

`draft publish [--work N]` 一次校验范围内全部文件和引用，`guide-invalid` 按文件和行号列出问题。本次编写的场景在所引任一 SOP 的现行说明中出现即算覆盖，否则归第一条非 `online` 规则的 SOP，全为 `online` 时归第一条规则的 SOP。每条都要落在一行里。成功返回 `guides: [{sop, guide, units, to_check}]`、`url` 和 `next`，其中 `units` 与 `to_check` 是总数和待核对数。说明只存在业务记录库，每次发布新增一版，原文和场景指纹均相同时复用现行版本。现行版本取本产品本 SOP 中，至少一个场景编号仍在本检出的最新一版。

`draft check` 在范围内没有待核对规则时核对说明，缺省只看说明范围内的 SOP，点名 `--sop` 可核对指定的说明。两者都没有时返回 `nothing-to-check`。`--here --guide` 只核对说明，范围内还有待核对规则时也一样。`--here` 生成 `sections/` 每节一份的说明、关联场景与规则原文，另有 `sop.md`、`unverified.md`、`raised.md`（以前核对说明时提过、还没处理或没有照改的问题与理由）和 `scope.json`。先逐行判断，再看 `0-结论.md`。已核对的内容供对照，不再交判断。遗漏只在待核对的行连着的场景里找，`raised.md` 里已有的不再列。

- `at` 为 `0` 时指结论与要点，`1` 等指该节无编号段落与图，`1.1` 等按顺序指表格行、列表项、带编号段落。核对结果跟随内容，每个单元的摘要包括种类、节标题、表头、文字、关联场景编号与指纹、规则引用和规则自身口径。节说明和结论还关联下方内容，结论另外关联本 SOP 决定不补场景的缺口与理由，它们变了要重新判断说明有没有告诉读者。行号不计入摘要，插入一行不影响后续各行，改回原样可复用核对结果。
- `findings.json` 写成 `{"units":[{"sop":"refund.md","at":"1.1","same":false,"problem":"场景只核对金额，没有核对到账账户"}],"missing":[]}`。每个待核对单元恰好一次，`same` 为布尔值，不一致必须写 `problem`。遗漏项写 `sop`、`problem`，可带存在的 `scenario`。`draft findings` 按准备时的摘要登记，返回判断数 `checked`、不一致数 `problems` 和遗漏数 `missing`，每处问题各生成一条批注。
- `draft submit`、`draft publish`、`draft findings` 和 `draft resolve` 给出 `next`。`status --json` 的 `to_check` 仍只列待核对规则，`guides_to_write` 和 `guides_to_check` 分别列需要编写或核对说明的 SOP。


#### 看板自动准备说明

- `draft submit`、`draft resolve`、`draft publish`、`draft findings` 成功后，未带 `SOP_BOARD_LAUNCH` 的会话请求守护进程推进一次。启动成功时返回编号 `launch`，启动场景核对时 `next` 提示用 `draft wait` 等待。看板没运行或请求失败不影响原命令。守护进程认回会话后逐个检出推进，核对或写说明结束后再推进。读取页面不会启动会话。
- 先检查全部 SOP 的场景核对需求，再准备说明。只在本检出提交过写场景工作的机器自动准备，范围是在这里提交过的场景、待核对的场景，和核对过、说明还没做好的新场景（别的分支写的说明已经写到的不算），仍有未提交的写场景工作时暂不自动核对场景。有不合格场景文件时停止准备。核对与写说明共用 `agents.check`，缺省依次取 `agents.default`、Codex。
- 说明写好并核对过时为 `ready`。引用规则尚未核对时为 `checking-scenes`。所引规则、验证这些规则的场景有批注（拿资料核对规则记下的不算），说明有人提出疑问、归位或引用有问题时为 `session`，交给编写会话。说明缺失、有错、没覆盖本次编写的场景，或有独立核对的意见还没改过时为 `writing-guide`。说明还要核对时为 `checking-guide`，也用启动类型 `guide`。启动类型 `guide` 在新会话用 `draft guide` 取材料，`notes.md` 列出未处理的说明批注，用 `draft publish` 发布、`draft resolve` 登记处理。正常退出却没有提交说明工作时为 `no-work`。
- 启动目录的 `review.json` 记录 SOP、步骤、是否重新计数和内容摘要。摘要取说明范围内的场景编号与指纹、所引规则口径、人写的批注编号与状态，以及这三步的提示词：升级换了提示词就重新计数。同样内容核对场景、写说明、核对说明各最多 2 次。没做成而到上限，或被停止，为 `stuck`，同样内容的后面几步看板也不再启动；说明写成了、改过一次仍有核对意见的为 `ready`，`objections` 写明还有几处，页面标在那一行下面。显式启动 `draft check` 重新计数。
- 看板不接着做的（这个检出没有提交过写场景的工作、没有自动做成、有写到一半的场景），`own` 为 true，本机另给 `prompt`：一段交给使用者自己的 AI 的话，写明目录、从现在差的那一步起要运行的命令、什么时候停下和该告诉使用者什么，不限客户端。核对场景与写说明在一段里，核对说明另给一段，因为写说明的对话不能核对它。说明页的“复制 prompt”复制的就是它，看板不启动会话。做完或停下时由使用者的 AI 在浏览器里打开说明页，页面不定时检查这类工作的进度。`prompt` 带着本机路径，内网不给。
- `draft wait` 只等所选范围的场景核对。需要处理批注、归位或重试时返回原因，不等说明。每份 SOP 给出可执行数 `runnable`、待核对数 `draft` 及原因 `blocked`、说明状态 `status`、`status_text` 与启动编号 `running`。`next` 写明接着做什么：先改不合格的文件，再照资料改规则，再处理批注，再核对，都做完了运行 `sop-board run launch`。看板未运行时报错。超时输出带 `timeout: true` 的 JSON，退出 3。

#### 说明与批注

- `draft annotations [--sop 文件]… [--all]` 列出未处理的批注，`kind` 为 `rule`、`scenario` 或 `guide`。说明批注以 `文件名.md#guide` 为目标，`gap` 记录 `at`、原文 `unit` 和可空的 `scenario`。规则缺口的 `gap` 对象保留原句、错误实现、相关场景、抓不到的原因及建议改法。加 `--all` 包含已处理的。`draft resolve 12 --note "已把第三天换成第七天"` 登记采纳，未采纳加 `--reject` 并写明理由。批量用 `draft resolve --file 文件`，内容为 `[{"id":12,"adopted":true,"note":"已把第三天换成第七天"}]`。说明必填，整批校验通过才写入。
- `draft show [--sop 文件]…` 与说明页共用数据。按说明涉及的场景数降序列出各 SOP 的标题、进度、结论、要点与节标题。运行看板时提供 `url`。`--json` 保留逐条原因 `blockers`、各份说明 `guide` 和可展开的场景 `scenes`。
- 说明有一版核对过，就一直列在说明页、能打开（`readable`），之后场景、规则或说明怎么改都不收走。这个分支发布过说明的，显示自己最新的一版，场景文件不合格、读不出场景时也一样。没发布过的，显示与这个分支的场景最对得上的一版，一条场景都不在这个分支时没有说明。
- 说明最上面写现状。`outdated` 为 true 是说明引用的场景或规则失效、没写到本次编写的场景，或有行没核对过，写明看板正在更新、没有自动做成还是还没跟着改，后两种本机带“复制 prompt”。`objections` 是独立核对的意见还有几处没改。`to_fix` 是这份 SOP 要照资料改的规则，说明最后逐条列出资料原文与出处。没核对过的行标在原处，超过一半时只在最上面写。更新期间打开的页面不自己刷新，做完了提示“看新的”。
- 页面给出要在对话里说的话：`处理说明页的批注`（人在说明上写的）、`处理场景的核对意见`（场景和规则上的）、`照资料改规则`（`to_fix`）、`把放错位置或引用不到规则的场景改好`、`修正场景文件格式`、`整理旧格式的场景`。
- “怎么验”展开场景的四要素。写疑问会产生说明批注。人写的批注处理后，处理说明显示 7 天，原文已移除的显示在说明最上面。

### 前置数据

```yaml
fixtures:
  environment: 测试环境说明
  scope: [可写入的数据范围]
  credential_env: [DB_URL]
  adhoc: false
  adhoc_environments: [本机]          # 可选，须与 adhoc: true 同用
  real_only: [被验收流程应产生的对象]
  recipes:
    - {name: seed-order, title: …, params: {ORDER_STATE: 说明}, creates: [..], run: [./fixtures/seed.py], check: [./fixtures/check.py],
       environments: [本机, test]}   # 可选
  state:                              # 可选：测试数据现状，见下文
    - {name: org-a, title: 组织 A 的品牌与店铺, run: [./fixtures/state.py, org-a], timeout: 30,
       entries: [merchant-app], files: [组织-品牌-店铺], environments: [本机, test]}   # timeout、entries、files、environments 可选
```

数据配方与临时写入写明可用的环境：配方的 `environments`、临时写入的 `adhoc_environments` 是已声明的环境名数组（非空、不重复）；没写的只在 `本机` 可用，看板不按环境名另定规则。环境取运行所选的环境（`--run`，其次 `SOP_BOARD_RUN`），不带运行时为 `本机`。所选环境不在可用环境里时返回 `fixtures-env`，写明配方或临时写入可用的环境与这次的环境（没写时写明“没有写可用环境，只能在有 adapter 的环境“本机”使用”），不执行命令、不留痕。`fixtures.credential_env` 里的凭据变量在这次的环境里没有取值（不是 `本机` 的环境换了来源时看来源变量）时同样返回 `fixtures-env`，写明缺的变量，不执行命令、不留痕。

`fixtures run <配方> --param 名=值` 以数据目录为工作目录执行 `run`（参数名转大写注入环境，另注入 `SOP_CHECKOUT`、`SOP_REPO_<别名>`、`SOP_ENVIRONMENT`；不是 `本机` 的环境按 §2“注入”去掉继承的入口地址变量与换了来源的凭据变量，再注入它 `addresses` 的变量与按 `credentials` 换过来源的凭据，带运行时用运行的绑定；超时 600 秒），成功后执行 `check`。`fixtures exec --reason … -- <命令>` 只在 `adhoc: true` 时可用。输出按凭据取值脱敏，留痕写 `fixture_runs`，带 `--run` 时同时写 `runs/<编号>/fixtures/<n>.json`；非零退出返回 `fixture-failed`。`real_only` 对象不得写库代替。

### 测试数据现状

测试数据由验收运行自己改（归档、断开重连、移出成员），写成文字的现状一轮之后就会过时。现状由项目声明的只读命令给出，准备时取得；看板不理解测试对象，输出照录。备注只写测试对象的名字和用途（§9“产品备注”）。

- 声明：`fixtures.state` 是数组，每项 `name`（小写字母、数字与连字符，不重复）、`title`（给出哪些测试数据的现状）、`run`（非空 argv，不经过 shell）必填；`timeout` 为 1～300 的整数秒，缺省 30；`entries`（已声明的入口名）与 `files`（场景文件名，可带 `.yaml`，按去掉后缀的名字比较）为非空、不重复数组；`environments` 同配方，没写的只在 `本机` 取得。不合格时配置不合格，问题指向 `fixtures.state[i].<字段>`。
- 选取：准备运行时，`entries` 与 `files` 都没写的每轮都取；写了的在本轮用到其中某个入口（含 `--with-identity` 带来的入口）或某个场景文件时取。
- 运行：以数据目录为工作目录，环境变量同 `fixtures run`（没有参数；不是 `本机` 的环境用运行的绑定），标准输入为空，标准输出与错误合在一起，超过 `timeout` 结束整个进程组；至多 4 条同时运行，准备被中断时结束正在运行的、不再启动排队的。输出按 §2 的遮蔽清单遮蔽凭据取值，保留开头至多 20000 字。所选环境不在可用环境里时不运行（`not-run`）；`fixtures.credential_env` 的凭据在这个环境里没有取值时不运行，记为失败。
- 写进 brief：`brief.md` 在「产品备注」之后写「测试数据现状」，逐项写名称、说明、取得时间与输出（放在比输出里最长的一串 `~` 更长的围栏里；每项至多 3000 字，超出时写明其余见 `state.jsonl`；命令输出超过 20000 字时写明只保留了开头）；失败写原因（超时、退出码与输出末尾 10 行），不运行写明可用的环境。命令失败不阻止准备。项目没有声明现状命令、或本轮没有有关的现状命令时，这一节写明这一点。全部记录追加到运行目录的 `state.jsonl`（§5）。
- `fixtures state [<名称>…] [--run N]`：现在重新取得。运行取 `--run`，其次 `SOP_BOARD_RUN`；带运行时环境与绑定取自运行，不点名时取与运行材料（`entries.json`、`scenarios.yaml`）里的入口与场景文件有关的几项，结果追加到该运行的 `state.jsonl`（来源 `manual`）；不带运行时环境为 `本机`（项目没有声明 `本机` 时返回 `env-no-local`），不点名时取全部。输出 `{ok, run, environment, state: [{name, title, at, status: ok|failed|not-run, exit_code, duration_ms, output, truncated, reason}]}`，带运行时另有 `warnings`（停滞提醒）。点名的不存在返回 `state-not-found`，项目没有声明 `fixtures` 返回 `fixtures-not-declared`。

### 产品备注

团队写给执行会话的事放在产品备注里：怎样登录、数据在哪里看、哪些现象是已知噪声、哪些测试对象可以临时改。测试数据现在怎样由现状命令给出（§9“测试数据现状”），备注里只写测试对象的名字和用途。备注是自由文本，按产品存在业务记录库，同一产品的各台机器共用；看板不预设类别。项目验证技能已取消，`config.yaml` 出现 `skill` 时配置不合格，问题写明改记为备注。

- 挂在哪里：整个产品（缺省）、一个入口（`--entry <入口>`，须已声明，否则 `entry-not-found`）或一个场景文件（`--file <文件>`，须在当前检出，否则 `scenario-file-not-found`），二者只写一个。
- `note add --text T [--entry E | --file F] [--run N]`：一条不超过 2000 字。运行编号取 `--run`，其次环境变量 `SOP_BOARD_RUN`：没有运行编号时是人写的，署名取操作者，当即算已确认；带运行编号时记为该运行提出、未经人确认，当即生效，从提出起下发 7 天（`until`），到期后不再写进 brief，留在 `note list` 与看板备注页等人确认；确认或改写后不再有期限。
- `note list [--entry E | --file F] [--all]`：不带范围列出全部，`--all` 含已删除的。每项 `{id, scope, target, text, created_by, created_at, run, machine, confirmed_by, confirmed_at, disputes, until, delivered}`；`scope` 取 `product|entry|file`，`run`、`machine` 只有运行提出的才有值，`disputes` 为 `[{by, at, text, run, machine}]`；`until` 是运行提出、未经人确认的备注下发到的时刻（其余为 null），`delivered` 表示准备运行时是否写进 brief（过期或已删除为 false）。`note add`、`edit`、`confirm`、`move`、`dispute` 输出的 `note` 同此结构。
- `note move <编号> [--entry E | --file F]`：改挂到入口、场景文件，都不写时挂到整个产品；内容、来源与确认不变。
- `note edit <编号> --text T`、`note confirm <编号>`：由人改写或确认，记确认人与时间，并清掉不符报告。`note dispute <编号> --text T [--run N]`：报告与实际不符，追加一条不符报告，备注原文不变。`note remove <编号>`：删除。编号不存在或已删除返回 `note-not-found`。署名规则同其他登记（`--as` 只在使用者明确说是别人时用）。
- 全产品备注每一轮都带给执行会话，合计以 3000 字为上限：`note add`、`note edit`、`note move` 涉及全产品备注且合计超过上限时，输出 `warnings: [{code: "product-notes-large", total_chars, limit, problem}]`，提示把只和部分场景有关的改挂、把只对某次启动有效的安排改用本轮说明；`status --json` 带 `product_notes: {chars, limit, disputed, unconfirmed, expired}`，超过时 `notices` 有一条同样的提醒。不超过时 `warnings` 为 `[]`。超过上限不拒绝写入。
- 准备运行时，`brief.md` 的「产品备注」列出仍在下发的整个产品的备注，加上本轮用到的入口与场景文件的备注，逐条带编号与来源（确认人与日期，或“运行 #N 提出，未经人确认，下发到 <日期>”）。有不符报告的排在最前，先写各条报告，原文标为“已报告不符，待人更新”。这一节末尾写明：测试数据现状看「测试数据现状」一节或用 `fixtures state` 取得，起点不符照常写 `gap` 或登记待人处理；只对本轮有意义的观察写进结果行的 `note`；以后每轮都用得上的操作方式与已知现象才提成备注，并给出提出与报告不符的命令。备注只说明怎样操作与观察，不提供预期。
- **等人处理的备注**：`status --json` 的 `product_notes` 列出 `disputed`（有不符报告的编号）、`unconfirmed`（运行提出、未经人确认的编号）与 `expired`（其中已过期、停止下发的编号），有任何一项时 `notices` 有一条提醒，写明编号与处理办法。看板的「产品备注」页（§10）把这些排在最前；待人处理页与工作台“要注意的”写明条数并链接到备注页。确认、改写或删除后不再列出。

### 产品定义的共享副本

本机配置中产品级的部分随产品存在业务记录库的 `definitions`，供同一产品的新成员预填本机配置；运行只读本机 `config.yaml`。

- 内容：入口（`kind: entry`）取 `surface, operate, observe, evidence, isolation, address_env, credential_env`（地址变量名，不带地址值）与身份的 `id, label, real`；服务（`service`）取 `environments.本机.adapter.services` 的 `about, stoppable`；数据配方（`recipe`）取 `title, params, creates, environments`；环境（`environment`）取名称与 `about`，`本机` 以外的环境另取 `addresses`。adapter、本机地址、命令、端口、探测、凭据取值、`credentials` 与身份的使用上限不发布。
- 发布：`run prepare` 在写运行材料时、经设置接口保存 verification、environment、fixtures 三节后（已绑定共享库时），把本机的这些定义写入共享副本；内容相同的不改，不同的整条覆盖并记 `updated_by, updated_at, machine`。发布失败不影响准备或保存，下次再发布。本机已删除的入口与环境不从共享副本删除。
- 预填：`init <项目> --join <ID>` 成功后，把共享副本里本机 `config.yaml` 还没有的入口与 `本机` 以外的环境（名称、`about`、`addresses`）写入配置（原文件留在 `config.yaml.prev`），输出 `prefilled_entries`、`prefilled_environments` 为补上的入口名与环境名，`definitions` 列出服务、配方与环境的说明供编写适配与配方时照抄。设置页加入已有产品时同样补上缺的入口与环境。已有的入口与环境（含本机的 `本机`）不覆盖；`本机` 不预填，adapter 由本机自己写。预填后核对环境对入口的引用：预填环境的 `addresses` 只留补完后的配置里某个入口的 `address_env`，其余变量不写入；一个地址都不剩的环境不预填。

### 待人处理

`attention add --kind K --text …` 的种类包括 OAuth 授权、账号登录、第三方后台设置、权限放行、邮箱验证、环境问题、前置数据、浏览器崩溃、外部依赖、场景本身、入口能力、等人处理、其他。`attention list` 缺省只列未解决条目，`--all` 同时列已解决条目，附 `resolved_by`、`resolved_at`、`note`。运行中服务异常退出时，执行会话把依赖它的场景记受阻，并按服务与运行各登记一条环境问题，写服务名和入口现象。解决用 `attention resolve <编号> [--note 说明]`，或在本机看板的“待人处理”页勾选一条或多条、写一份说明后标为已处理（§10）；内网页面只读。普通条目以及浏览器不可用（看板自动登记的种类为“浏览器不可用”）、身份计数超限等运维条目照常登记，本身不拦场景选择。

- **与场景绑定的条目**：在提交时登记 `precondition`、`scenario`、`capability` 或 `human` 的受阻或未执行，自动生成待人处理，种类分别为前置数据、场景本身、入口能力、等人处理。执行会话遇到 `human` 只裁决，同一运行已登记身份计数超限的普通条目时保留运维告警，并把其编号附在场景条目的缘由中。执行会话不再手工另提。环境和外部依赖分别用环境问题和外部依赖，至少同一内容连续第三次以同类别受阻或未执行才生成。按同一产品、产出机器、检出、场景键、指纹、类别保留至多一条未解决的自动条目。
- **连续计数**：只看本机本检出同一键和指纹已登记的 Agent 裁决，按业务序号递增，一次运行对该场景最多计一次。准备时探测排除也算一次。其他类别、通过、失败、跳过或无类别的旧记录打断连续；暂记到本机的裁决、人工标注、作废、未裁决、纯即时探测、全部入口不健康导致的准备拒绝均不计。条目解决后该类别从解决之后的登记重新计数。已有未解决条目时更新最近缘由并保留编号及创建信息，疑似缺陷按最近一次登记显示。一次点名的通过、失败或人工标注均不会替人解决条目。
- **生效与解决**：当前检出只按自己的机器与检出产生的条目自动排除，其他机器仍可查看记录。当前场景键与指纹都一致且未解决才算卡住。普通条目照旧可省略 `--note`；场景绑定条目解决时需要非空说明，一次解决多条时有一条不合格整批不解决。解决时写入统一业务序号供重试计数使用。下一次及后续同指纹准备到这条场景时，`brief.md` 按类别给出最近一次由人解决的编号、说明、处理人和时间；过期指纹的条目与看板自动关闭的条目不带入。
- **自动关闭**：看板推导场景状态时（`status`、工作台、报告、准备运行）关闭已经不用人处理的场景绑定条目，解决人记 `sop-board`，`hold` 另带 `auto: true`，说明写明原因：同一场景同一指纹在最近一次卡住之后（业务序号大于 `trigger_seq`，也大于这条所在机器与检出上同一类别最近一条受阻记录）有了通过或失败的结论（Agent 或人工复测，任何机器与分支），写“场景这一版后来有了结论（<谁的什么结论>，<时间>），看板自动关闭”；本机本检出产生的条目，场景已不在场景目录或指纹变了，分别写“场景已不在场景目录”“场景内容改过了，改过的场景重新进入自动选取”。场景目录有不合格文件时只按结论关闭。普通条目不自动关闭。
- **字段与原子性**：沿用 `attention.scenarios` 的场景键数组与 `work` 的本机运行编号。新增可空 `hold` 列，UTF-8 JSON 对象 `{fingerprint, cause, suspect_defect, trigger_seq, resolved_seq}`（`trigger_seq` 是最近一次登记或更新这条的业务序号；尚未解决时 `resolved_seq: null`；看板自动关闭的另有 `auto: true`），同一事务内登记裁决与自动条目；并行登记与解决须保证同一适用键的未解决条目唯一。普通条目列值为 SQL NULL。`attention list` 与待人处理页面为自动条目另带 `hold` 和是否在所看检出当前指纹生效的 `active`，普通条目为 null。

## 10. 报告与看板页面

只登记仓库后即可启动看板。配置不完整时，本机工作台显示“项目配置还没完成”、逐项问题与设置页链接；内网只显示问题类别，不带字段细节或设置入口。`/api/board` 的 configured 与 problems 对应此提示，problems 在内网按类别返回。

`status --json` 在配置不完整或共享库连接报错时也返回 daemon（运行状态、已启动看板的回环地址与启动命令），供会话给出本机设置页链接。

`report` 导出当前检出的 `report.md`（缺省目录 `<数据目录>/reports/<检出>-<时间>/`，不写进产品仓库），只写结论，给人看结果：标题写项目与分支（不写检出名）；开头写导出时间（时间写到分钟，注明时区）、产品与导出机器、声明的环境、生效的筛选、范围与上线记录、状态取哪些结论，并提示证据在工作台场景详情里看，本机可另导出原文。「概况」是各状态计数（有上线遗留时另列“已上线，上线后没有新结果”的现有条数）、Agent 通过率与一次通过率、处置条数、人工复测覆盖与通过率、Agent 独立通过的人工确认率与复核覆盖、独立性计数。然后逐条列出要关注的，没有条目的状态不写：失败、受阻、需求变更、跳过各一节，每条一行：场景键、标题、原因与结论出处（人工复测谁，或 Agent 及独立性；分支、环境、时间），附原因类别与疑似缺陷、人工复测记下的缺陷、卡住时的待人处理编号；「待人工复核」只写条数，逐条到工作台用同名筛选看；「误判明细」「未执行范围」（未执行、待核对，每条附当前指纹上最近一次未执行：谁、时间、运行、原因类别与说明），有条目时另有「处置」；有上线记录时另有「上线遗留」；「待沉淀」同样只写条数；有守护测试时「已沉淀」（测试位置，内容改过时注明测试对应旧内容）。报告不逐条列出全部场景，场景本身在工作台看。

「上线遗留」是上线记录里的快照，不随之后的结果、改动与处置更新：写明那次上线的编号、名称、时间、登记人、分支与是否人工整体验收，按上线时的状态分组列出那次带上线、那时没有通过的场景（编号与上线时的标题，上线时有处置的注明种类与原因），附补验命令 `sop-board run prepare --scope shipped`。缺省取最近一次上线，`--scope release:<上线编号>` 取那一次，`--scope current` 不写这一节；`--file` 按上线时所在的文件筛选。现在的状态在工作台与 `status` 里看。

报告不写执行历史、会话编号、证据文件名与 sha256、产品快照与提交号，也不列别的机器与检出上的非结论。

`--branch <分支>`、`--env <环境>` 按 §1 的筛选只用符合条件的结论推导状态与统计。`--scope <范围>` 按 §1 的查看范围只列范围内的场景。`--zip` 另写 `evidence.zip`：`report.md`、证据清单 `evidence.md` 与结论所引证据的原文（`evidence/<sha256 前 12 位>-<名称>`）。所引证据是每个场景状态所取那条记录的证据文件，人工复测取它复核的那条 Agent 结果；清单按场景列出运行、结论、出处、产出机器与每份证据的名称和 sha256，别的机器上的证据向产出机器的看板取回并核对，取不到的写“证据在 <机器> 的机器上，未包含”。输出 `{ok, checkout, report}`，带 `--zip` 时另有 `evidence`（包含的份数）、`missing_evidence`、`missing`（`[{path, sha256, where}]`）、`evidence_note` 与 `zip`。正文与 zip 里的文本证据都按 §2 的遮蔽清单遮蔽凭据取值；图片、视频保持原字节。

报告在当前状态计数外单列「处置」，写出场景键、种类、原因、现在的状态、登记人、时间和分支。有本分支处置的场景从一般状态计数、普通场景章节和未执行范围移到这一节，实际通过也不进入当前场景的通过计数。其他分支的处置不影响本检出报告。`--file` 同样筛选该节；概况仍按整个检出。报告页、下载与 CLI 导出使用同一规则，处置场景所引的证据也进入 zip。

历史结果指标取当前检出参与统计的结果记录，不限当前场景文件。处置的登记与撤销从不产生历史结果；真实执行与人工标注过的历史仍按下表计算：

| 指标 | 分子 / 分母 |
| --- | --- |
| Agent 通过率 | 各指纹最新 Agent 结果中的通过 / 其中通过与失败 |
| 一次通过率 | 各指纹首条 Agent 结果中的通过 / 其中通过与失败 |
| 人工复测覆盖 | 有 Agent 结果且有人工标注的指纹 / 有 Agent 结果的指纹 |
| 人工复测通过率 | 各指纹最新人工标注中的通过 / 全部最新人工标注 |
| Agent 独立通过的人工确认率 | 样本中人工结论为通过的 / 有人工结论的样本 |
| 复核覆盖 | 有人工结论的样本 / 全部样本 |

样本是每一条经真实入口的 Agent 独立通过（§1）。人工标注登记时，`of_result` 记所复核的那条 Agent 结果：工作台提交页面上显示的那一条（按分支或环境筛选时即符合筛选的最新一条），`mark` 命令取当前指纹上最新的一条（不论其间是否已有别的人工标注）。样本的人工结论取 `of_result` 指向它的最近一条人工“通过”或“不通过”；只有阻塞或需求变更的样本不计入分子分母，按最近一条的结论计入“未决”，报告和工作台的“验收环境和统计”（含内网）总是写出“未决：阻塞 N，需求变更 M”。`/api/board` 返回 `stats.review_undecided.{blocked, changed}`，没有对应样本时返回 0。分母为 0 的比率显示为“—”。`report --file` 只筛选场景各节、待沉淀、待人工复核与未执行范围，报告里「概况」的统计与误判明细仍按整个检出；`--branch`、`--env` 同时作用于统计。人工结论为不通过的样本列为误判明细：场景键、运行编号、环境、Agent 执行时间、复测时间、复测人、缺陷链接、说明；内网报告称执行者为“Agent 会话”。

所有页面由服务端画出两行顶栏。产品一行是线上口径、上线记录、收件箱、产品备注、设置（仅本机），右侧显示署名和访问范围。迭代一行显示分支名、首页、说明、工作台、业务 SOP、运行记录、待人处理和报告。当前页高亮。选择器列出所有迭代，最近活动的在前，只有一个时只显示分支名。选中后留在同一迭代页面，在产品页面选中则去该迭代首页。选择器数字合计其他迭代待处理件数，首页数字只算当前迭代，线上口径数字统计全产品待决定的口径存疑。零不显示。

服务端依次取本机仍在的 `checkout` 查询参数、按项目保存的 Cookie（`SameSite=Lax`）、最近开始运行或准备工作的检出（`launches.started_at` 与 `local_work.created_at`）、`main`。选中后写回 Cookie。迭代页面的链接都带 `checkout`，未写时以 302 补齐并保留其余参数。名称已移除时按后面三项回退，页面顶部提示原分支已不在本机及实际显示的分支。页面脚本用服务端选中的检出。给人打开首页用 `status --json` 的 `home_url`，看板未运行时为 null。`daemon.url` 仍是回环根地址。`serve` 输出本机和内网首页地址，`restart` 另给 `home_url`，均取最近活动的检出。

按 `checkout` 选视图的页面写入在该名称已不在本机时返回 HTTP 404 `view-not-found`，提示“这个分支已不在本机看板上（可能已经移除）；刷新页面后再操作。”
处置写入从查询参数取 `checkout`，其他按分支视图写入的页面接口从 JSON 正文取。命令行与会话接口仍报“检出不存在”。

| 路由 | 级别 | 内容 |
| --- | --- | --- |
| `GET /` | lan | 跳转到 `/p/<项目>` |
| `GET /p/<项目>/settings` | local | 一页清单，一行一件事：管什么、现在是什么、在这一行里改；验收入口、测试账号与造测试数据的办法只看。页首写明配置有没有问题与怎么改。保存后立即生效，无需重启。各行与接口见 §13。顶栏“设置”只在本机显示，内网直访返回 403 local-only，不带配置内容 |
| `GET /p/<项目>/scenes?checkout=<名称>#<场景键>` | lan | 场景工作台。左栏依次是：查看范围（`scope` 查询参数，条数不同时显示“本迭代 n / 全部 n”两段切换，缺省本迭代；从上线记录进入 `release:<编号>` 时另显示“上线 #编号 ×”，点它回到本迭代；见 §1）；搜索（场景编号、标题与 `refs` 里的规则）与旁边的「筛选」菜单，里面是分支（`branch` 查询参数，选项为业务记录里出现过的分支）与环境（`environment` 查询参数，选项为声明的环境加上业务记录里出现过的环境），只有一个选项可选且未筛选的那一项不显示，两项都不显示时没有「筛选」；生效的筛选在搜索下方显示为“分支：X ×”“环境：Y ×”，点 × 清除；筛选后状态、徽标、计数与历史只用符合条件的结论推导，选项随工作台轮询更新，保留当前选择；状态筛选（含待沉淀、待人工复核与计数；有上线遗留时另有“已上线”；失败、待人工复核、未执行、通过、待核对在计数为 0 时也显示）与 文件→节点→场景 树；不带 `#场景键` 时右栏先显示当前范围和筛选下的结果，与首页共用结果卡片。场景文件读不出来、守护索引不合格、没有可比的线上内容、两边都改了或一边改规则一边改场景、产品备注待处理时，另在“要注意的”里列出，没有时不显示这一块。“验收环境和统计”折叠显示声明的环境、本机服务与最近 10 次停启、占用与排队、最近上线、人工确认率、复核覆盖、未决、库与机器。选中场景后显示右侧标题与徽标、状态与原因（旁边标出状态所取记录的分支、环境与时间）、场景相对上线记录的位置（上线遗留、已上线或口径变更）、别处也在改这条场景时对方的出处与可展开的各版内容、四要素、已沉淀的测试位置（内容改过时标“测试对应旧内容”）、最新结果与证据（截图、视频、文本，压缩包只提供下载；别的机器上的证据取不到时逐份写明名称、sha256 与产出机器）、复测标注（复核的是“最新结果与证据”里显示的那条 Agent 结果，提交时带上它的编号与场景指纹；环境缺省为这条结果的环境，可以改选或留空，使用者没动环境选择时页面不带 `environment`，由服务端从这条结果推导；页面停留期间场景内容变了，提交被拒并提示刷新后重新查看）、本机按钮（声明了多个环境时“AI 重跑”先选环境）、历史（每条标出分支、环境与时间；内网用“Agent 会话”指代执行者，人工复测仍写复测人。Agent 结果写明实现者：内网只显示 `--implemented-by` 声明的操作者，本机页面另显示 `--implementer` 声明的会话编号）。待核对场景详情显示四要素、规则原文、批注及说明页链接 |
| （左栏，工作台与业务 SOP 页共用） | | 缺省展开：工作台展开全部文件，场景不超过 40 条的文件连节点一起展开；业务 SOP 页只展开当前打开的文档。点名称与点箭头都是展开或收起。工作台在每个标签页、每个分支视图记住滚动位置，刷新后恢复；轮询与点击树中的场景保留树的展开状态与滚动位置。树中分组都已展开时按钮显示「全部收起」，否则显示「全部展开」；有筛选或搜索时只作用于当前显示的结果，不改记住的状态，清除后按记住的状态显示。「全部展开 / 全部收起」切换与手动展开收起一样按项目与页面记在浏览器 localStorage；「隐藏左栏」后右栏占满，左侧窄栏里的「显示左栏」恢复，隐藏状态两页共用。左栏右边缘的手柄拖拽调宽，范围 240px 到窗口宽度的 60%，双击恢复 360px；宽度记在 localStorage（`sop-board-sidebar-width`），两页共用、不分项目，刷新、轮询、隐藏再显示后保持，窗口变窄时按新边界显示。文件、节点与场景标题悬停显示全文。这些都只改本浏览器，不向看板写入 |
| `GET /p/<项目>/runs[?checkout=]` | lan | 运行记录：一张表，每行一次执行（一次无头会话启动连同它产生的运行，或会话自己准备的一次运行或沉淀），新到旧先显示 20 条，「加载更早的 20 条」往后翻；点一行才取它的详情 |
| `GET /p/<项目>/report[?checkout=&file=&branch=&environment=&scope=&download=1]` | lan | 报告预览（Markdown 渲染成标题、表格与列表，场景编号链接到工作台的场景详情）与 Markdown 下载；场景文件不存在为 404 `scenario-file-not-found` |
| `GET /p/<项目>/releases[?checkout=]` | lan | 上线记录：每次上线的名称、时间、操作者、分支、说明、是否整体经人工验收，这次带上线的场景条数（新增、口径变更）与它们上线时各状态的条数、处置条数、SOP 规则的增改删，带上线的场景与当前检出的差别，以及上线时全部场景与规则的条数；本机页面另有登记表单与每条记录的删除，内网只读。表单分列没看过和待选的决定，可展开，不拦登记 |
| `GET /api/release/pending?checkout=&branch=&ref=` | local | 变更上线分支或读取来源后更新表单，返回 `pending`，其中 `waiting`、`unseen` 没有条目时省略 |
| `GET /api/release?id=<上线编号>[&scenario=<场景键>][&checkout=]` | lan | 同 `release show` |
| `POST /api/release/add`、`/api/release/remove` | local | 登记（`{checkout, name, note, human_accepted, branch, ref}`）与删除（`{checkout, id}`），行为与输出同 `release add\|remove`；内网请求为 403 `local-only` |
| `GET /api/inflight?target=<场景键\|规则引用>[&checkout=]` | lan | 同 `inflight show`：一条规则或场景的线上、本检出、别处各版内容，时间按本机时区 |
| `GET /p/<项目>/rules[?q=<业务词>][?rule=<规则引用>]` | lan | 线上口径。页首写出处（线上分支、提交与提交时间、取得时间）与「重新读取」。目录视图：搜索框与按 SOP 列出的规则目录（规则上有还没写回的存疑时标“存疑 N”，线上还没有、分支上正在新增的规则另列），其后是口径存疑：待决定（每条带决定表单）、已决定待写回（可改决定；本机另有「已写回业务 SOP，关闭」）、已写回（折叠）与提出表单，最后是团队成员的 agent 接入 MCP 的地址与命令。带 `q` 时目录换成搜索结果，每条标出已上线，或未上线与分支、改的人、时间；带 `rule` 时只看这一条口径：线上原文、变更经过、别的分支正在改成什么、验证它的场景与状态、还没写回的存疑与对这条口径提出存疑的表单。没有声明线上分支或读不到时页面写明原因，口径存疑照常可以看和处理。提出与决定须署名（顶栏署名，同答复与批注） |
| `GET /api/rules[?q=&limit=&sop=]`、`GET /api/rule?ref=<规则引用>`、`POST /api/rules/refresh` | lan | 同 `rule list`（带 `q` 时同 `rule search`）、`rule show`、立刻重新读取线上分支（返回 `{ok, source}`） |
| `GET /api/doubts[?state=&rule=]`、`POST /api/doubt`、`POST /api/doubt/decide` | lan | 同 `doubt list`（不带 `state` 时列还没写回的）；提出 `{title, text, rule?, by}`、决定 `{id, decision, by}`，`by` 内网必填，本机缺省为操作者 |
| `POST /api/doubt/close` | local | 把已决定的存疑标为已写回：`{ids: [编号…], note?}`，署名取本机操作者；内网请求为 403 `local-only` |
| `POST /mcp`（`GET`、`DELETE` 返回 405） | lan | MCP 入口，见 §14 |
| `GET /p/<项目>/attention[?checkout=]` | lan | 待人处理。只列本机当前检出未解决的事项，其余机器的同产品事项折叠在“其他机器上的 N 条”。打开页面不关闭或删除记录。每条写编号、种类、内容（过长时收起，点开看全文）、卡住的场景与疑似缺陷、登记人与时间（写到分钟）。本机每条前有勾选框，勾选后出现说明框与「把选中的 N 条标为已处理」，选中项含卡住的场景时说明必填；内网只读，提示在本机看板处理。有等人处理的产品备注时，页首写明有不符报告与未经人确认（其中已停止下发）的条数，链接到备注页 |
| `POST /api/attention/resolve` | local | 本机待人处理页的标为已处理：`{checkout, ids: [编号…], note}`，署名取本机操作者；规则同 `attention resolve`（§9），一次多条时有一条不合格整批不解决，输出 `{ok, resolved, duplicate, resolved_by}`；内网请求为 403 `local-only` |
| `GET /p/<项目>/notes` | lan | 产品备注：页首写全产品备注合计字数与上限；「等人处理」列出有不符报告的（先列报告，原文标“原文”）、运行提出未经人确认的（写明下发到哪天，或已超过 7 天、停止下发），其余按整个产品、入口、场景文件分组。每条写挂在哪里、来源与确认。本机每条有「确认」「改写」「删除」（删除前要求确认），署名取本机操作者；内网只读 |
| `GET /p/<项目>/inbox` | lan | 上传用例/SOP |
| `GET /api/board[?checkout=]`、`/api/scenario?key=[&checkout=]`、`/api/annotations` | lan | 工作台数据。`/api/board` 的 `result` 为当前范围与筛选下的结果，`result_html` 是与首页共用的卡片。`notice` 在场景文件读不出来时为 `{text, say}`，否则为 null；场景都读不出来时 `result_html` 为空。`/api/board` 与 `/api/scenario` 接受 `branch`、`environment` 查询参数（§1 的筛选），`/api/board` 另接受 `scope`（§1 的查看范围，缺省 `current`）并带 `scope`、`iteration`、`releases` 与 `inflight`（结构同 `status --json`），场景项带 `refs`、`release`、`leftover`，别处也在改时另带 `inflight_elsewhere`，`counts` 含 `shipped`；`/api/scenario` 的 `state` 带 `release`、`leftover`，顶层带 `inflight_elsewhere`。响应带 `filters`、`branches`（业务记录里出现过的分支）与 `environments`（声明的环境 `[{name, about, local}]` 之后接上业务记录里出现过、本机没有声明的环境 `{name, about: null, local: false, declared: false}`）；`/api/board` 另带 `notes: {disputed, unconfirmed, expired}`（等人处理的产品备注条数，工作台“要注意的”据此提示去备注页）；每个场景带 `distill`、`review` 徽标、`branch`、`environment` 与 `at`（状态所取记录的分支、环境与时间）和 `guard`（守护索引条目或 null），`counts` 含 `distill`、`review`，顶层 `guard_index` 为索引问题（没有时为 null），`stats` 含 `agent_confirm_rate`、`agent_review_coverage`（numerator、denominator、value）；只在本机响应中另有 `environment`（本检出的本机环境：状态与各服务的名称、业务说明、状态、可停，项目没有声明 `本机` 时为 null；`holder` 为在用环境的分支 `branches` 及在用的运行 `runs`（运行、分支与身份），`waiting` 为排队的等待者：分支、运行、会话与已等秒数；分支按显示写法，不在分支上为“（无分支）”），工作台“验收环境和统计”据此显示“分支 X 的服务”和环境的占用与排队。`/api/scenario` 另有 `not_executed`（当前指纹上最近一次未执行：`run`、`by`、`at`、`finding`，没有为 null），历史每条带 `environment`，Agent 结果带 `stopped_services`（`[{name, about, text: "执行时 stock（库存查询与扣减）已停止"}]`），内网同样返回，变量名照常遮蔽 |
| `GET /api/runs[?checkout=&before=]` | lan | 运行记录一页：`{ok, local, checkout, items, next}`。`items` 新到旧至多 20 行，每行 `type` 为 `launch`（一次无头会话启动：类型、执行代理、环境、状态、退出码、是否有未提交、问题、会话次数与它产生的运行的编号和状态）或 `run`（会话自己准备的运行、沉淀、写说明或核对：类型、环境、状态、发起人），都带 `id`、开始与结束时间（本机时区）、场景数，以及合计的进度：`adjudicated`、`total`、`counts`（各裁决的条数）、`in_progress`、`unadjudicated`、`recorded`、`not_executed`、`voided`。说明核对带 `guide_check: true`，`findings` 列出判断行数 `checked`、不一致数 `problems` 和遗漏数 `missing`。`next` 为还有更早记录时下一页的 `before`，没有时为 null。`checkouts` 为本机各检出的名称、种类与分支，供页面切换分支 |
| `GET /api/runs/detail?type=launch\|run&id=<编号>` | lan | 运行记录一行的详情 `{ok, type, item}`：启动另带各次会话（开始、结束、重试时间按本机时区）与它产生的每个运行；运行带范围、§5 的 `progress`（进行中的场景、已裁决与暂记）、尚未裁决的场景、已登记条数、未执行与作废的场景。会话编号、操作者、日志与服务停启只在本机返回。内网运行详情用 `executor_label: "Agent 会话"` 指代执行者，场景详情亦同。编号不合格为 422 `invalid-arguments`，不存在为 404 `launch-not-found` / `run-not-found` |
| `GET /evidence/<sha256>/<文件名>` | lan | 证据下载；视频支持 Range；压缩包（含早先的 trace）在工作台只给下载链接。只有图片（png、jpeg、gif、webp）、视频与纯文本类（文本、Markdown、CSV、JSON、NDJSON、YAML）在页面里直接打开；HTML、SVG、XML 等其他类型一律按下载返回（`application/octet-stream`、`attachment`）；所有证据响应都带 `Content-Security-Policy: sandbox`，证据里的脚本不能以看板页面的权限运行 |
| `POST /api/mark` | lan | 复测标注：`checkout` 取页面所看的视图，`verdict` 取 pass/fail/blocked/changed，`defect`、`note`、`by` 都可不填（本机缺省为操作者，内网不填记为未署名）；`fingerprint`（页面上的场景指纹）与 `result`（复核的那条 Agent 结果的编号，页面上没有 Agent 结果时为 null）必填，缺少或类型不对为 422 `mark-invalid`；指纹与场景当前内容不同，或 `result` 不是该场景当前指纹上的 Agent 结果时为 409 `mark-stale`，不登记。`of_result` 记 `result`；`environment` 不给时取这条结果的环境，给 null 或空文字时不记环境，给名称时须是 `environments` 里的一个（否则 422 `mark-invalid`） |
| `POST /api/note/confirm`、`/api/note/edit`、`/api/note/remove` | local | 备注页的确认、改写、删除：`{id}`，改写另带 `text`；行为与输出同 `note confirm\|edit\|remove`，署名取本机操作者。缺编号或改写没有文字为 422 `invalid-arguments`，编号不存在或已删除为 404 `note-not-found`；内网请求为 403 `local-only` |
| `POST /api/disposition/set`、`/api/disposition/clear` | local | 本机设置（`{keys: [场景键…], kind, reason}`）、撤销（`{keys: [场景键…]}`）。用 `checkout` 查询参数选视图。署名取操作者，请求无 `by`。校验与成功响应同 CLI；键不存在或视图已失效为 404，待核对禁止设置或当前代码未在分支上为 409，种类及原因不合格为 422；内网请求为 403 `local-only` |
| `POST /api/inbox`、`/api/annotate` | lan | 上传、批注。批注用 `{checkout, target, text, by}`，目标是规则引用、场景编号或 `文件名.md#guide`（另带说明编号 `guide` 和单元 `at`），正文最多 4000 字；须有姓名（顶栏署名填一次，浏览器 localStorage 记住，各页面共用；批注在本机不填时为操作者） |
| `GET /p/<项目>/guides[?checkout=&sop=]`、`GET /api/guides[?checkout=&sop=]` | lan | 说明与准备情况。只有一份能看时直接打开，多份时按标题选择 |
| `GET /p/<项目>?checkout=`、`GET /api/home?checkout=` | lan | 当前迭代的首页和数据。顶层含 `ok, configured, checkout, branch, name, count, waiting, actions, doubts, choices, unseen, seen, answered, check, behind, say, notice, result, revision`。决定带 `line, quotes, sop, group`。`count` 是待选、待本人处理、相关口径存疑三项之和 |
| `GET /api/iterations` | lan | `{ok, doubts, items: [{checkout, branch, name, state, headline, waiting, unseen}]}`。返回产品存疑数和按活动时间排序的分支概要，`waiting` 和 `unseen` 是件数。当前页读完自身内容后才请求，服务端把上一次结果保存在内存中供下次画顶栏使用 |
| `POST /api/choice/seen` | lan | `{ids,by}` 记为看过，署名同答复。含不存在、已关闭或非告知项时整批拒绝 |
| `POST /api/choice/check` | local | `{checkout}` 重试拿资料核对规则，返回启动编号和步骤 |
| `POST /api/choice/answer` | lan | `{answers:[{id,option} 或 {id,text}],by}`。署名同批注。只提交明确列出的编号，返回 `saved`、`seen`、`answered_by` 和 `to_write` |
| `GET /p/<项目>/sop[?checkout=]`、`GET /api/sop[?checkout=]` | lan | 业务 SOP：场景目录下的 Markdown 按 1～3 级标题分节，左树右文；含“答复”小节的节标出已答复 / 待答复；别处也在改、内容与这里不同的规则小节带 `rule`（规则引用）与 `inflight_elsewhere`（出处），页面标出并可展开对方那版与线上的那一版；规则上有还没写回的口径存疑时带 `rule` 与 `doubts`（条数），页面标“疑”并链接到线上口径页的这条规则；文档带 `source_prompts`（这份业务 SOP 的资料提示，逐行文字；没有时为 `[]`，内网不带原因与本机命令，§9；`source_alert` 写有没有要处理的，只在本机的不算），资料还没写上、引用的原文改了或用到的资料有新的一版的规则小节带 `source_note`（一句说明），页面在文档上标“资料”、在规则上标“资”，打开后列出提示 |
| `POST /api/launch`、`/api/distill` | local | AI 重跑此场景（`environment` 选环境，规则同 `run launch --env`）、沉淀。`checkout` 取页面所看的视图 |
| `GET /api/launches/<编号>/log` | local | 启动日志末尾 512 KiB |
| `/local/health`（restart 交接后另带 `restart`：认回的浏览器与会话、重新拉起的环境）、`/local/stop`、`/local/restart`、`/local/run/acquire`（run prepare 取得环境与身份，带排队）、`/local/env/{up,down,restart,status,service,restore}`、`/local/browser/{lease,release,crashes,open,close,status}`、`/local/distill/submit`、`/local/launch`、`/local/launch/stop` | token | CLI 调用 |

工作台给本分支有处置的场景显示「由人验收」或「已搁置」徽标及原因、署名与时间，当前场景状态继续显示。详情另列「<分支> 上由人验收 / 已搁置」及原因，其他分支的记录只供查看。「由人验收」「搁置」筛选在本机与内网均常显（含零），计数来自 `counts.disposed`；常规状态筛选排除本分支有处置的场景，「全部」、搜索和原有独立徽标筛选仍可找到它们。本机的可执行场景详情可选种类、填原因并设置或替换处置，有本分支处置时可撤销；游离 HEAD 时不提供操作。内网不显示处置写入入口，人工复测表单照常可用。`/api/board` 的场景项带 `disposition`（当前分支处置或 null），`counts.disposed` 与 `total` 同 CLI；`/api/scenario` 顶层另带 `disposition`、`other_dispositions`。对象结构见 §1。

工作台场景详情在状态与处置旁显示本检出的卡住标记、类别、缘由及待人处理编号；疑似缺陷独立标出。历史结果与最近一次未执行显示原因类别（旧记录无类别时保持原说明）。待人处理页的卡住条目标出疑似缺陷与卡在哪个分支或机器，链接回场景详情；场景状态点和状态筛选计数照常计算。`/api/board` 与 `/api/scenario` 以 `held` 给出 §1 的结构，详情仅含当前场景；Agent 历史条目与最近一次未执行另带 `cause`、`suspect_defect`（旧记录和人工标注分别为 null、false）。报告在失败、受阻等条目与未执行范围里附原因类别、疑似缺陷标记与卡住的待人处理编号，保留各自原有状态；旧记录类别留空。`--file` 对这些明细使用相同的文件筛选。内网和导出继续遮蔽凭据，内网及共享业务记录里的探测输出、自动待人处理说明不含本机路径和凭据变量名。

运行页一行写编号、状态、类型、场景数、结果（各裁决的条数、进行中的条数与尚未裁决的条数，尚未裁决的在运行中写“待裁决”、结束后写“未裁决”）、开始时间与发起人；点开一行显示启动的各次会话、问题与日志入口（本机），以及每个运行的进度、进行中的场景、尚未裁决的场景、已登记和暂记的条数。已登记的结果随场景详情可查。设置页「验收入口」点开一个入口，显示它的操作、观察、留证、隔离说明与探测命令，只看不改（§13）。

## 11. 错误码

| 错误码 | 含义 / 处理 |
| --- | --- |
| `project-not-found` | 找不到项目或当前仓库未登记；`init` 或写 `--project` |
| `project-format` | 旧格式数据目录或数据库（本机库格式不是 8）；移走旧的 `board.sqlite3` 后重新启动看板，或用 `init` 新建项目；不迁移 |
| `product-unbound` | config.yaml 写了 `shared_database`，项目还没绑定产品；`init <项目>` 列出产品，问使用者后 `--join` 或 `--new` |
| `product-choice-required` | `init <项目>` 只列出产品（名称、创建人、有结果的场景数、最近写入时间、本机场景的重合条数），不自动绑定 |
| `product-not-found` | `--join` 的 ID 在共享库里不存在（输出列出已有产品），或绑定的产品已不在共享库 |
| `shared-database-required` / `shared-database-invalid` | 对没写 `shared_database` 的项目选择产品 / `shared_database` 不合格（例如端口不合格） |
| `database-authentication` | 共享库认证失败；设置接口与命令行都会返回，本机写明连接位置，内网只显示认证失败（HTTP 503） |
| `settings-invalid` | 设置不合格、破坏引用或引入其他节的问题；problems 标明字段（HTTP 422） |
| `settings-locked` | 配置正被使用；problems 给出可读说明，occupants 单列结构化占用者（HTTP 409） |
| `settings-stale` | config.yaml 已被别处修改；重新读取后再保存（HTTP 409） |
| `database-unreachable` | 连不上共享库：本机输出写明主机、端口、库名、用户及驱动原因的第一行（只遮蔽当前已保存的密码），内网只说明连不上；没有离线队列与本地缓存，恢复后重新运行（HTTP 503） |
| `database-version` | 业务记录库的格式与本机 sop-board 不一致（或缺少可升级的版本）；退出码 1，HTTP 409。给出库版本、本机支持的版本及 `sop-board database upgrade`；库比本机新时须先更新 sop-board |
| `evidence-elsewhere` | 证据在别的机器上，产出机器的看板没开、没加 `--lan` 或地址已失效 |
| `invalid-arguments` | 参数或组合不合格（如 `launch stop` 缺少 `--launch`、执行代理参数组合无效、`--join` 与 `--new` 同用、`--implementer` 与 `--implemented-by` 同用、`--implemented-by` 是本机操作者），退出码 2 |
| `database-error` | 数据库返回了未预期的错误，见 problems |
| `daemon-not-running` | 守护进程没运行或连不上；运行输出中的 `sop-board serve …`。`restart` 期间 CLI 先等新进程就绪（最多 120 秒），超时才返回 |
| `daemon-stop-timeout` | `stop` 或 `restart` 等了 600 秒，原来的守护进程仍未退出；查看 `serve.log` 或启动它的终端 |
| `restarting` | 看板已在重启，又收到一次 `restart` |
| `sandboxed` | 在 Codex 沙箱里运行 `restart`（有 `CODEX_SANDBOX`）；请使用者在终端运行 |
| `invalid` | 其他参数或配置问题（含配置不合格、检出不存在等），见 problems |
| `check-failed` | `check` 有不合格项：`problems` 逐项列出，`steps` 是三项的完整结果 |
| `env-required` | 项目声明了多个环境，`run prepare`、`run launch`、`browser open --headed`（或工作台“AI 重跑”）没有指定环境；输出 `environments` 列出可选环境（名称与业务说明），不准备运行、不启动会话、不拉起环境、不取身份 |
| `env-unknown` | 指定的环境没有在 `environments` 里声明；输出同上，写明未声明的名称 |
| `run-binding-invalid` | 本机以外环境的运行，`prepare.json` 里准备时固定的环境绑定读不出来（文件缺失或损坏）：不退回当前配置；放弃这轮（`run abandon`）后重新准备 |
| `env-not-local` | 在选了 `本机` 以外环境的运行里 `env stop\|start` 或 `env up\|down\|restart`（`--run` 或 `SOP_BOARD_RUN`）：所选环境不能停启，只有环境“本机”能停启，本机环境不动；场景起点要求依赖故障时记未执行，原因写同样的话 |
| `env-no-local` | 项目没有声明环境“本机”（adapter）：看板不启停任何环境，`env up\|down\|restart\|status\|stop\|start` 与不带 `--run` 的 `env probe` 都不可用 |
| `env-busy` | 环境“本机”被别的检出的 prepared 运行占着、有别的检出在等环境、环境要重启而还有别的运行在用，或这套环境上有服务被别的运行停着（输出 `holder` 与 `queue`；`run prepare` 带 `--wait` 时先排队，超时才返回）；`browser open --headed` 要为本检出拉起环境，而各检出共用端口、别的检出有 prepared 运行时也返回；或端口被其他项目的环境租用、已被其他进程监听（附 lsof 信息） |
| `browser-busy` | 该身份浏览器被真人登录或其他运行占用（身份租约整机独占）；`run prepare` 输出 `holder` 与 `queue`，身份被另一运行占用时 `holder` 包含身份、运行与会话编号；带 `--wait` 时先排队；真人占用时，真人完成后 `browser release` 交还 |
| `ego-missing` | 没有找到 `ego-browser` 命令：安装 ego lite，确认 `ego-browser` 在 PATH 上（HTTP 409） |
| `browser-profile-missing` | 身份没有声明 ego 资料：在 Web 入口的身份里写 `profile`，没有声明身份的入口写在入口上（HTTP 422） |
| `browser-unavailable` | ego 没有应答、脚本失败，或资料不存在、任务空间建在别的资料上；`browser do` 时另在本机记录并登记待人处理“浏览器不可用”，提交时相关场景记受阻（HTTP 409） |
| `session-required` | 取不到执行者会话编号；加 `--session` |
| `browser-not-held` | `browser do` 的运行没有持有该身份的浏览器租约（HTTP 409） |
| `browser-user-control` | `browser do` 时任务空间的控制在真人那里（例如浏览器权限请求或 `browser open --headed`）：人在 ego 窗口里处理，`browser release` 交还后重做这次调用；等人期间登记待人处理（HTTP 409） |
| `browser-script-timeout` | `browser do` 一次调用超过 ego 的 600 秒上限，ego 已中止脚本；分成几次调用（HTTP 504）。取代 `browser-step-timeout` |
| `change-not-found` | 运行里没有这个编号的临时改动 |
| `note-not-found` | 备注编号不存在或已删除 |
| `entry-not-found` | 备注要挂的入口没有声明 |
| `scenario-file-not-found` | 备注要挂的场景文件不在当前检出；报告页的 `file` 不是当前检出的场景文件（HTTP 404） |
| `run-required` | `run begin/verdict` 未指出运行，或 `env stop\|start` 时本检出没有 prepared 的运行 |
| `entry-unknown` | `env probe` 的指定入口不在配置中（HTTP 422） |
| `env-not-ready` | 即时探测需要当前检出 ready 的环境（HTTP 409） |
| `entry-unhealthy` | 准备或启动预检无法留下可执行场景，或即时探测有不健康入口；附探测报告，退出 1（HTTP 409） |
| `scenario-not-in-run` | 键在本轮可执行范围之外（HTTP 422） |
| `run-session-mismatch` | 指定的执行会话与运行登记的当前执行会话不同（HTTP 409） |
| `run-implementer-conflict` | 试图改写已锁定的实现者声明（HTTP 409） |
| `mark-invalid` | 复测标注的结论、复测人、说明、环境或请求字段（`fingerprint`、`result`）不合格（HTTP 422） |
| `mark-stale` | 复测标注提交时场景内容已经变了（页面上的指纹与当前不同），或提交的结果不是该场景当前内容上的 Agent 结果；刷新后重新查看再标注（HTTP 409） |
| `scenario-concluded` | 场景在本轮已有通过或失败结论，拒绝再次开始或登记不同的裁决；可在后续运行或经人工标注登记新结论（HTTP 409，退出码 1） |
| `result-invalid` | 结果文件、行或字段（含原因类别及证据）不合格，列出文件、场景、行号与字段（HTTP 422），退出 1 |
| `attention-invalid` | 待人处理种类、内容或解决说明不合格（HTTP 422） |
| `run-ambiguous` | 本检出有多个 prepared 运行，命令没有用 `--run` 或 `SOP_BOARD_RUN` 指明是哪个；输出列出各运行 |
| `env-shared` | `env stop\|start` 时这套环境上还有别的 prepared 运行；输出列出它们，等它们提交或放弃后再停启 |
| `service-not-declared` | 环境“本机”没有声明 `adapter.services`，不能停启单个服务 |
| `service-unknown` | 服务名不在环境“本机”的 `adapter.services` 中；输出列出已声明的服务 |
| `service-not-stoppable` | 服务没有声明 `stoppable: true` |
| `service-timeout` | adapter 没在 `service_timeout` 秒内把状态改成目标值；停止请求已撤回 |
| `service-unavailable` | 环境没有运行，或服务当前不是可停启的状态（本机未搭建、异常退出、未上报，或要启动的服务不是由 `env stop` 停下的） |
| `run-not-prepared` / `run-not-found` | 运行不是 prepared / 不存在 |
| `nothing-to-run` | 范围为空（自动范围过滤处置、卡住和占用后为空也是） |
| `scenario-in-run` | 指定的场景已在本检出另一个 prepared 运行里；输出写明运行编号、准备它的会话与时间，是本会话自己的运行时给出继续提交或放弃两条出路。同一会话重复准备同一范围不报这个错，返回原运行（`resumed: true`） |
| `scenario-not-found` | 场景键（场景编号）不存在，或写成了 `<文件>#<编号>`（提示只写编号） |
| `draft-not-runnable` | 待核对场景不能执行或复测 |
| `disposition-invalid` | 处置请求缺场景键、种类无效或原因只有空白；业务失败（HTTP 422）。缺少必填 CLI 参数为参数错误 |
| `disposition-branch-required` | 当前检出未在分支上，不能设置或撤销处置；业务失败（HTTP 409） |
| `launch-running` | 本检出已有运行中的启动；等待或 `launch stop` |
| `launch-not-found` | 启动不存在 |
| `distill-not-passing` | 场景当前状态不是通过，prepare 与 submit 拒绝并写明当前状态 |
| `not-distillable` / `nothing-to-distill` / `distill-prepared` | 场景不是待沉淀（没有经真实入口的独立通过，或索引已有当前内容的条目；submit 只核对前者）/ 没有待沉淀 / 已有进行中的沉淀（先 `distill submit`，交不了时 `distill abandon`） |
| `report-invalid` | guard.json 无法读取或结构不对（只接受 `guards` → 场景键 → `tests: [{repo, path, name}]`） |
| `distill-invalid` | 报告里的场景不在这个沉淀的准备范围内、测试位置不合格（仓库没有登记、测试文件不存在、不是普通文件、缺测试名），或已有的 regression.yaml 不合格（含符号链接） |
| `distill-changed` | 场景内容在 `distill prepare` 之后变了，submit 不写这些场景、索引不改；从报告里去掉它们再提交其余的，新内容在本次沉淀提交后重新准备 |
| `launch-unsubmitted` | 启动正常退出但有关联工作未提交或已放弃，列出工作及本机日志末尾；`run` 类型的 prepared 运行已由看板放弃并登记待人处理；run wait 退出码 1 |
| `launch-failed` | 启动失败（`run` 类型按进展与续跑上限决定是否续跑）；本机附日志末尾与 `attempts`，关联的 prepared 运行已由看板放弃并登记待人处理；run wait 退出码 1 |
| `launch-no-work` | 启动的会话退出但没有产生运行、沉淀或核对结果；附启动日志末尾 |
| `scenario-file-invalid` | 场景文件不合格（带行号） |
| `cases-invalid` / `sop-invalid` / `upload-invalid` / `upload-too-large` | 上传或提交内容不合格 |
| `source-invalid` / `source-not-found` | 给出的资料读不了，或不是 Notion 页面的链接 / 这个 Notion 页面或这一版没有取到过 |
| `source-edit-invalid` | `source edit --old` 在页面里找不到，或不止一处；照 `passages` 里的原样重抄 |
| `notion-failed` | `source edit` 没有读到或写进 Notion，problems 写明原因与怎么办 |
| `inbox-invalid` / `inbox-state-invalid` | 合并范围不对 |
| `work-not-found` / `work-state-invalid` | 没有对应的场景编写、核对或 SOP 工作；`distill submit\|abandon` 时当前检出没有进行中的沉淀，或 `--work` 不是当前检出进行中的沉淀 |
| `nothing-to-draft` / `nothing-to-check` | 没有场景或说明可写 / 没有待核对规则或说明 |
| `draft-invalid` / `cases-invalid` | 标题、引用、用例去处不合格 / 用例文件或 JSON 不合格 |
| `placement-invalid` | 为已有场景的 SOP 另开文件，在逐条原因中给出 |
| `guide-invalid` | 说明格式、引用或覆盖有误，问题按 SOP 文件名和行号列出 |
| `check-not-independent` / `findings-invalid` | 编写会话尝试准备或登记核对 / 单元遗漏、重复、判断不完整、规则不全、漏句、错抄、场景不存在或空场景无理由也无对应缺口 |
| `annotation-invalid` / `work-invalid` | 批注目标、内容或处理结果不合格 / 工作材料无法读取 |
| `draft-not-ready` / `choice-invalid` | 场景尚不能用于说明 / 决定或答复不合格 |
| `signer-required` | 内网批注或答复没有署名（先在顶栏填写姓名） |
| `fixtures-not-declared` / `recipe-not-found` / `adhoc-not-allowed` / `fixture-failed` | 前置数据问题 |
| `fixtures-env` | 配方或临时写入在所选环境不可用（没写可用环境的只能在 `本机` 用），或 `fixtures.credential_env` 的凭据在这个环境里没有取值；写明可用的环境与这次的环境或缺的变量，不执行 |
| `state-not-found` | `fixtures state` 点名的现状命令没有声明；写明已声明的名称 |
| `identity-not-found` / `identity-limit` | 身份未声明 / 计数达上限（已登记待人处理） |
| `release-invalid` / `release-exists` / `release-empty` / `release-not-found` | 上线登记的名称、说明或分支不合格 / 已有同名的上线记录 / 当前检出没有可以执行的场景 / 没有这个编号的上线记录 |
| `inflight-target-invalid` / `inflight-target-not-found` | `inflight show` 的对象不是场景编号或 `<SOP 文件>.md#R<n>` / 对象不存在，别处也没有在改 |
| `online-branch-required` / `online-branch-not-found` | 还没有声明线上分支：在设置页“线上分支”或 config.yaml 的 `scenarios.online_branch` 写线上代码所在的分支 / 场景仓库里没有 `origin/<线上分支>`，也没取到：核对分支名与仓库的远端访问（HTTP 409） |
| `rule-ref-invalid` / `rule-not-found` / `sop-not-found` | 规则引用不是 `<SOP 文件>.md#R<n>`（422）/ 线上分支上没有这条规则，也没有分支正在新增它，提出存疑时本检出里也没有（404）/ `rule list --sop` 的文件不在线上（404） |
| `doubt-invalid` / `doubt-not-found` / `doubt-state-invalid` | 口径存疑的姓名、标题、说明、决定、规则引用或状态参数不合格（422）/ 编号不存在（404）/ 关闭还没有人决定的存疑，或改已写回的存疑的决定（409） |
| `work-in-progress` | `database upgrade` 时这台机器上还有按旧场景键（`<文件>#<编号>`）准备、没提交也没放弃的运行或沉淀；先放弃，升级后重新准备（HTTP 409，`pending` 列出编号与种类） |
| `view-not-found` | 页面写入请求指定的视图已不在本机（HTTP 404），刷新页面后再操作 |
| `local-only` / `token-required` / `cross-origin` / `json-required` | 访问级别或请求格式不符 |
| `internal-error` | 守护进程未预期错误（HTTP 500） |

### 数据库表

两组表。业务记录在业务记录库：配了 `shared_database` 时是共享的 PostgreSQL，否则在本机 `board.sqlite3`；两种库同一套表与 SQL（`?` 占位、`RETURNING id`、`ON CONFLICT DO NOTHING`），只有自增主键的写法、连接、事务与加锁按库分开（SQLite 用本机文件锁串行，PostgreSQL 靠事务、唯一约束与序号行锁）。本机状态始终在 `board.sqlite3`，本机状态格式仍为 `PRAGMA user_version=8`，不符返回 `project-format`。业务记录格式为 18，两种库均用 `meta` 的 `key='format'` 记录，版本不符返回 `database-version`。

**业务记录**（每条带产品 `product`）：

| 表 | 内容 |
| --- | --- |
| `meta`、`counters` | 表结构版本；统一序号（`seq`） |
| `products` | 产品：ID、名称、创建人、创建机器 |
| `machines` | 机器标识、显示名、带 `--lan` 的看板登记的内网地址与对等令牌（别的看板凭它读取本机证据） |
| `work` | 运行记录的业务部分：kind run/distill/author/draft（场景与说明的编写和核对均为 draft，work 和 local_work 允许导入历史 merge 与 atlas 记录）、机器标识 + 本机库标识 + 本机编号（唯一）、序号、检出名与分支、环境（格式 11，只有运行有值）、会话、操作者、实现者（会话或操作者）、独立性、启动、范围、运行摘要（已登记的裁决、未执行类别与原因、未裁决、提交人）、服务停启记录。运行期间首次登记时 `ended_at` 为 null，运行提交或放弃时填写，`ended_at` 不为 null 即运行已结束；业务事务已完成而本机状态还没更新的（进程中途退出），再次提交或放弃时按业务记录收尾，不重新裁决 |
| `results` | agent 与 manual 结果：序号、运行、产出机器、检出名与分支、文件、场景、指纹、状态、actual/finding/defect/note、reused_from、of_result、执行者、实现者、独立性、复测人；格式 9 新增 `cause TEXT`（可空）、`suspect_defect INTEGER NOT NULL DEFAULT 0`（0 或 1）；格式 10 新增可空的 `reservation TEXT`、`gap TEXT`（§5）；格式 11 新增可空的 `environment TEXT`（Agent 结果取运行所选的环境，人工标注可为空）。同一运行 + 文件 + 场景唯一，即 `UNIQUE(work, file, scenario)`；`file` 是登记时场景所在的文件名，只用于显示，查找按 `(product, scenario, fingerprint)`（格式 12） |
| `evidence`、`result_evidence` | 证据索引（sha256、大小、名称、产出机器）与结果引用；文件在产出机器的 `<数据根目录>/evidence/<前两位>/<sha256>` |
| `inbox`、`annotations` | 上传与关联工作、批注。批注的 target 是规则引用、场景编号或 `文件名.md#guide`，file 为 SOP 文件名或批注时所在场景文件名，gap 为可空的结构化缺口 JSON |
| `choices` | id、product、machine、checkout、branch、sop、kind（ask、tell、irreversible）、line、quotes（JSON 原文数组）、told_at、seen_at、seen_by、title、situation、options（JSON）、reason、created_by、created_at、answer、answered_by、answered_via（board 或 session）、answered_at、earlier（JSON）、closed_at、closed_note。没关掉的记录按产品、分支、SOP 和标题唯一 |
| `guides` | 只追加。id、product、sop、body、scenes（场景编号到发布时指纹的 JSON 映射）、work、branch、published_by、published_at。索引 (product, sop) |
| `guide_checks` | id、product、sop、digest、work、launch、session、machine、branch、checked_by、checked_at。索引 (product, digest) |
| `source_checks` | id、product、rule、sentences（JSON 规范化句子数组）、work、launch、session、machine、branch、checked_by、result（JSON）、checked_at |
| `rule_checks` | id、product、rule、digest（口径摘要）、work（业务工作编号）、launch、session、machine、branch、checked_by、result（JSON 文本，含 clauses 与 gaps）、checked_at |
| `attention` | 待人处理（附产出机器与检出名）；新增可空的 `hold TEXT`，见 §9 |
| `definitions` | 产品定义的共享副本（格式 10；格式 11 起 `kind` 另可取 environment）：主键 `(product, kind, name)`，`kind` 取 entry/service/recipe/environment，`body` 为 JSON 文字，另有 `machine, updated_by, updated_at`；见 §9 |
| `notes` | 产品备注（格式 10）：自增编号、`product`、`scope`（product/entry/file）、`target`、`text`、提出它的 `machine` 与 `run`（人写的为空）、`created_by`、`created_at`、`confirmed_by`、`confirmed_at`、`disputes`（JSON 数组）、`removed_by`、`removed_at`；见 §9 |
| `dispositions` | 主键 `(product, scenario, branch)`（格式 12 起不含文件名），`product` 引用 `products.id`。各列均为非空文字；其余字段为 `kind`（仅 human/shelved）、`reason`、`by`、`at`（带时区的 ISO 8601 时间）。替换更新同一行，撤销删除该行 |
| `releases`、`release_scenes`、`release_rules` | 上线记录（格式 12）。`releases`：自增编号、`product`、统一序号 `seq`、`name`（产品内唯一）、`branch`、`note`、`human_accepted`、登记的 `machine` 与 `checkout`、`by`、`at`。`release_scenes`：主键 `(release, scenario)`，`fingerprint`、`file`、`node`、`title`、`content`（JSON：标题、四要素与其余内容字段）、`state`（上线时的状态）、`result`（状态所取的那条记录，可空）、`disposition`（上线分支上的处置，JSON，可空）。`release_rules`：主键 `(release, sop, rule)`，`title`、`digest`（原文的 sha256）、`text`（原文） |
| `doubts` | 口径存疑（格式 13）：自增编号、`product`、`rule`（规则引用，可空）、`title`、`text`、`digest`（提出时线上原文的摘要，可空）、`raised_by`、`raised_via`（board/mcp/cli）、`machine`、`raised_at`、`decision`、`decided_by`、`decided_at`、`earlier`（被改写掉的各版决定，JSON `[{decision, by, at}]`，没有时为空）、`closed_by`、`closed_at`、`closed_note`；见 §1“线上口径与口径存疑” |
| `notion_pages` | 业务 SOP 用到的 Notion 页面取到过的各版（格式 14）：自增编号、`product`、`page`（页面编号）、`version`、`title`、`text`（清理后的文字）、`missing`（没有读到的有几处）、`edited_at`（Notion 写的最后编辑时间）、`fetched_at`（第一次取到这一版）、`seen_at`（最近一次取到时还是这一版）；改走又改回来的另存一行。见 §9“业务 SOP” |
| `inflight_origins` | 每一版内容最早由哪个分支写出（格式 18）：主键 `(product, kind, target, digest)`，另有 `branch`、`at`。只追加，不改不删；见 §1“上线记录与迭代范围” |
| `inflight` | 各检出进行中的改动（格式 12）：主键 `(product, machine, checkout, kind, target)`，`kind` 取 rule/scenario，`target` 为规则引用或场景编号，另有 `branch`、`digest`（场景指纹或规则原文摘要）、`base`（线上分支上那一版的摘要，线上没有为空）、`title`、`content`、`refs`（JSON 数组）、`file`、`by`、`at`；见 §1“别处在改” |

`work.result.adjudications` 按场景键索引，只存已经登记的裁决。每项含 §5 的 `adjudication`、`source`（`probe|verdict|submit`）、登记时分配的 `seq`、原始行的 `row_sha256`（解析 JSON 后按键排序、紧凑 UTF-8 序列化取摘要，探测为 null）与 `independence`；未执行记录另带 `by`。开始时刻、耗时、进行中的场景、暂记裁决和活动时刻只留本机目录。登记时串行读取运行和卡住计数，避免丢更新。绑定或切换业务记录库的现有配置锁须覆盖仍为 prepared 的运行。

**本机状态**（只在 `board.sqlite3`）：

| 表 | 内容 |
| --- | --- |
| `meta` | 本机库标识（`instance`，运行在业务记录库里的唯一性用它区分同一机器上重建过的项目）；本机状态格式由 SQLite 的 `user_version` 记录 |
| `checkouts` | 名称、槽位（均唯一）、kind main/worktree、路径、adapter 返回的变量、移除时间 |
| `local_work` | 运行与编写工作的本机部分：检出、会话、操作者、实现者、启动、目录、范围、分支、状态 prepared/submitted/abandoned、对应的业务记录编号、本机摘要（运行的 `result.environment` 是所选环境，准备时写入）；同一检出的 distill 只能有一个 prepared，run 可以有多个、按身份分开 |
| `launches` | 无头启动：类型（run、distill、check、guide）、runner、范围、会话、pid、日志、状态。同一检出验收与沉淀合计最多一个 running，核对场景最多一个 running，写说明和核对说明合计最多一个 running |
| `environments` | 各检出的本机环境（环境“本机”的 adapter）：状态、pid、端口、ready 变量、启动时的产品快照摘要、日志 |
| `browser_instances` | 身份浏览器（各检出共用，记下最近一次交给的检出），表结构沿用：`port` 为 ego 任务空间编号（0 表示还没有）、`profile` 为 ego 资料编号、`state`（ready/exited）、租约持有者、`crashes`（30 分钟内的不可用记录）；pid、有无界面、退出码/信号、日志与崩溃报告各列不再使用（§6） |
| `service_events` | 运行中服务的停启与自动恢复；提交时随运行记录写进 `work.services` |
| `identity_events`、`fixture_runs` | 身份登录与验证码计数（不跨机器合并）、前置数据留痕 |

端口租约不在数据库中：守护进程用 `/tmp/sop-board-port-<uid>-<端口>.lock` 文件锁跨项目、跨检出租用端口，并在锁文件里记录占用的项目与检出。

## 12. 多人共享：共享库、产品与机器

**搭建共享库**：内网没有现成的 PostgreSQL 时，在一台常驻机器上用 docker 起一个，数据放在具名卷里；sop-board 自己不做备份，由维护的人按需要做每日 `pg_dump`：

```sh
docker volume create sopboard-pgdata
docker run -d --name sopboard-pg --restart unless-stopped -p 5432:5432 \
  -e POSTGRES_USER=sopboard -e POSTGRES_DB=sopboard -e POSTGRES_PASSWORD="$SOPBOARD_PG_PASSWORD" \
  -v sopboard-pgdata:/var/lib/postgresql/data postgres:16
# 每日备份（crontab 示例，凌晨 3 点；密码由 ~/.pgpass 提供）
0 3 * * * pg_dump -h <主机> -U sopboard -d sopboard -Fc -f ~/sopboard-backups/sopboard-$(date +\%F).dump
```

**每台机器**：`config.yaml` 写 `shared_database: {host: <主机>, port: 5432, dbname: sopboard, user: sopboard}`，可加 `password` 保存密码（文件权限 600），也可省略、由 libpq 使用 `~/.pgpass`（`<主机>:5432:sopboard:sopboard:<密码>`，权限 600；也可用 `PGPASSFILE` 指向别的文件）。主机、端口、库名只出现在本机命令输出与本机页面，不进报告、证据和内网页面。驱动 `psycopg[binary]` 随包安装。

**接入场景**　已有场景与新写场景都按 §1 推导是否可以执行。

**新建与加入产品**：写了 `shared_database` 而没绑定产品时，业务命令返回 `product-unbound`。`init <项目>` 列出共享库里的产品（名称、创建人、有结果的场景数、最近写入时间）和“本机 N 条场景中，有 M 条在该产品里已有结果（内容一致）”，以 `product-choice-required` 结束；由会话问使用者后，用 `init <项目> --join <ID>` 加入或 `init <项目> --new [--product <名称>]` 新建（名称缺省为本机项目名；空库时按当前版本建表）。`--join` 的 ID 不存在返回 `product-not-found`。绑定写在本机 `project.json`。绑定时另外提示两件事：本机已有的结果不带入共享库；`regression.yaml` 引用、但本机没有登记的仓库别名。改绑重新运行 `--join` 或 `--new`，已写入原产品的记录留在原产品。新建、加入和共享都不读取、不比对仓库的 origin，不扫描目录，不往产品仓库写东西。

**连不上与版本**：连不上共享库时，读写业务记录的命令与看板页面返回 `database-unreachable`（本机写明主机），只用本机状态的命令（`env`、`browser`、`checkout`、`check` 的环境与运行时两项）照常工作；不做离线队列与本地缓存。业务库的版本不符时两种库都拒绝普通业务读写，不自动改表。错误带 `current_version`（无版本为 null）、`expected_version`、`upgrade_command`（本机为含项目和必要的数据根目录的 `sop-board database upgrade` 命令；内网只显示版本与提示联系维护者）。

### 业务记录库升级

`sop-board database upgrade [--dry-run]` 按通用参数选项目；不依赖看板、检出、完整的验收配置或产品绑定。配置共享库时升级该 PostgreSQL（其中全部产品共用格式），未配置时升级本项目 `board.sqlite3` 内的业务表；随后执行**本机步骤**，整理执行命令的这台机器上本项目的本机状态（见下文）。本机状态格式不变。断开共享库后如果切回的本机业务库仍为旧格式，对该本机库另运行一次升级命令。

本机 JSON 返回 `{ok, database, current_version, target_version, dry_run, steps, local, work_in_progress}`，`database` 为 `postgresql` 或 `sqlite`，`steps` 为 `[{from_version, to_version, description}]`，`local` 为本机步骤的结果（预演时为计划；配置共享库而本机还没有 `board.sqlite3` 时为 null），`work_in_progress` 为这台机器上按旧场景键准备、还没结束的运行与沉淀（`[{id, kind}]`；预演时列出，实际升级时有就以 `work-in-progress` 拒绝）。`current_version` 为操作前读到的版本，`target_version` 为成功后达到或预演将达到的版本。格式 7 → 8 创建空 `dispositions` 表并将 `meta.format` 更新为 8。格式 8 → 9 在 PostgreSQL 与 SQLite 上执行相同的三条 `ALTER TABLE … ADD COLUMN`，再将 `meta.format` 更新为 9：

```sql
ALTER TABLE results ADD COLUMN cause TEXT;
ALTER TABLE results ADD COLUMN suspect_defect INTEGER NOT NULL DEFAULT 0;
ALTER TABLE attention ADD COLUMN hold TEXT;
```

格式 9 → 10 创建空的 `notes` 与 `definitions` 表，并给 `results` 增加两个可空的文字列 `reservation`、`gap`，再将 `meta.format` 更新为 10。格式 10 → 11 删除修复、守护运行、漏检与沉淀登记，以及结果与运行上不再使用的快照列；给结果与运行加上环境，已有的 Agent 结果与运行记为环境“本机”（决策 33 之前只有 adapter 拉起的本机环境）；复核了 Agent 结果的人工标注随所复核的那条结果（与现行“标注缺省取所复核结果的环境”同一条规则），没有关联结果的人工标注不记环境；产品定义另可记环境（SQLite 不能改 CHECK 约束，两种库都用同一组语句重建 `definitions`，PostgreSQL 上再把重建时带 `_11` 的约束名改回新建库的名字）；再将 `meta.format` 更新为 11：

```sql
DROP TABLE guard_misses;
DROP TABLE guard_runs;
DROP TABLE distillations;
DROP TABLE fixes;
ALTER TABLE results DROP COLUMN product_digest;
ALTER TABLE results DROP COLUMN product_changed;
ALTER TABLE work DROP COLUMN snapshot;
ALTER TABLE work DROP COLUMN product_digest;
ALTER TABLE work DROP COLUMN fix;
ALTER TABLE results ADD COLUMN environment TEXT;
ALTER TABLE work ADD COLUMN environment TEXT;
UPDATE results SET environment = '本机' WHERE kind = 'agent';
UPDATE work SET environment = '本机' WHERE kind = 'run';
UPDATE results SET environment = (SELECT reviewed.environment FROM results reviewed WHERE reviewed.id = results.of_result)
  WHERE kind = 'manual' AND of_result IS NOT NULL;
CREATE TABLE definitions_11(… 同格式 10，kind 的 CHECK 另含 'environment' …);
INSERT INTO definitions_11(product, kind, name, body, machine, updated_by, updated_at)
  SELECT product, kind, name, body, machine, updated_by, updated_at FROM definitions;
DROP TABLE definitions;
ALTER TABLE definitions_11 RENAME TO definitions;
-- 只在 PostgreSQL：definitions_11_pkey、definitions_11_kind_check、definitions_11_product_fkey 改名为 definitions_…
```

最后一步不是 SQL：逐条读运行记录的业务摘要（`work.result`），去掉不再使用的字段 `product_changed` 与 `allowed_open_fix` 后写回，其余字段原样保留。`work.kind` 的 CHECK 在升级来的库里仍允许 `fix`（没有代码写入），不为它重建 `work` 表。

格式 11 → 12（场景只认编号，见 §1“场景键”）：

- `dispositions` 按 `(product, scenario, branch)` 重建，去掉文件名；同一场景编号在同一分支上原来有两条（分属两份文件）时留登记时间较新的一条。
- `results` 的查找索引改为 `(product, scenario, fingerprint)`，记录本身不改（`file` 列保留，只用于显示）。
- 运行记录（`work.scope`、`work.result`、`work.services`）、待人处理（`attention.scenarios`、`attention.hold`）里的旧场景键 `<文件>#<编号>` 改成编号。只改整个值就是场景键的文字：文件部分须是业务记录里出现过的场景文件名（结果、批注、处置、场景同意登记过的，以及运行与沉淀范围里出现过的），说明、发现这些带 `#` 的整段文字原样保留。
- 创建空的 `releases`、`release_scenes`、`release_rules` 与 `inflight` 表，再将 `meta.format` 更新为 12。

格式 12 → 13 创建空的 `doubts` 表，再将 `meta.format` 更新为 13；没有别的改动，没有升级前提。

格式 13 → 14 创建空的 `notion_pages` 表，再将 `meta.format` 更新为 14；没有别的改动，没有升级前提。

格式 17 → 18 在一个事务里重建 `choices`，新建 `source_checks` 与 `inflight_origins`。`inflight_origins` 的初始内容取升级时还在进行的登记，每一版归登记最早的分支。升级前被改掉的旧版没有留下记录，别的分支还留着那一版时，会记成留着它的分支写出的。首批可见事项转为提问，随后交给 AI 的和其余 AI 决定转为告知，告知行由标题、箭头和建议组成。难以撤回的保持原样。保留编号和答复，已有答复沿用答复时刻记录告知与看过，答复人记作看过的人。各机同步更新，显式升级后旧版连接返回 `database-version`。

格式 16 → 17 创建 `choices` 和唯一索引，删除旧场景同意表与旧提问表。升级前先备份。

格式 15 → 16 创建 `guides`、`guide_checks` 与索引，记录说明版本。

升级经过格式 14 → 15 时创建规则核对记录、移除旧的场景同意表，给 `annotations` 增加可空的 `gap TEXT` 列。升级不改工作区文件，请删掉场景文件中的 `metadata.status` 与节点的 `negative_exempt` 行。

格式 11 → 12 的升级前提：一个产品里场景编号不重复（重复的两份文件升级后都不合格，先在产品仓库里改掉其中一个编号）；每台机器上按旧场景键准备、没提交也没放弃的运行与沉淀先放弃（`work-in-progress`），已登记的结论保留。

**本机步骤**（每次运行升级命令都执行，幂等；业务库已是当前格式时也执行，所以共用一个共享库的每台机器装上新版后各运行一次）：整理这台机器上本项目的本机状态。
- 本机运行摘要（`local_work.result`）里没有环境的，是升级前准备的运行，记为“本机”，并去掉 `product_changed`、`allowed_open_fix`。之后它与新准备的“本机”运行一样接续、裁决、提交或放弃。
- 准备范围里没有指纹的进行中沉淀（升级前准备的）标为放弃，`local.notes` 逐条写明；测试文件与 `guard.json` 原样保留，重新 `distill prepare` 后提交。
- 删掉不再使用的 `local_fixes` 表，以及 `local_work` 上的 `fix`、`snapshot`、`product_digest` 列。
- 本机运行与编写工作（`local_work.scope`、`local_work.result`）、启动（`launches.scope`）、服务停启（`service_events.scenarios`）与配方留痕（`fixture_runs.scenario`）里的旧场景键改成编号，规则同上。

`local` 为 `{runs, abandoned_distills, dropped_tables, dropped_columns, rekeyed, notes}`：补了环境的运行编号、放弃的沉淀编号、删掉的表与列、各表里改了场景键的行数（表名 → 行数）、给使用者的说明。

**升级前**先用旧版 sop-board 收尾（建议）：等无头会话结束，提交或放弃 prepared 的运行与进行中的修复（`fix close` 或 `fix abandon`），能提交的沉淀先提交，再换成新版本升级。漏了的运行与沉淀由本机步骤整理；旧修复在新版本里不显示（修复记录随表删除），修复留在工作区里的代码改动由使用者自己用 git 处理。删除的表与列里的记录不保留，场景状态只取结论，不受影响。已有的通过照旧是通过，按环境“本机”筛选时照常出现，复核过这些结果的人工标注同样出现；没有“未记录环境”一类的特殊值。

**产品仓库里的守护索引**：升级不改产品仓库。`regression.yaml` 的 `version` 不是 3 时判为不合格（`guard_index` 写明怎样改写），各场景按没有条目显示。在产品仓库里改写一次，走正常审核提交。`version: 2` 的索引（键为 `<文件>#<编号>`）：把每个键里的“<文件>#”去掉、只留场景编号，再把 `version` 改为 3。更早的 `version: 1`：另删掉顶层 `commands`，`guards` 下每个场景只保留 `fingerprint` 与 `tests`，每个测试只保留 `repo`、`path`、`name`。看板不读旧格式，也不提供转换命令。

**配置**：顶层 `adapter` 整节移到 `environments.本机.adapter` 下（配置校验与设置页的“验收环境”写明这一条）。

旧记录的 `cause`、`hold`、`reservation`、`gap` 为 NULL，`suspect_defect` 为 0，没有关联结果的人工标注与运行以外工作的 `environment` 为 NULL。除上面删除的表与列外，原有表、唯一约束、索引、外键及业务记录保持原样。本机配置原样保留。实际升级在一个事务中依次执行全部步骤，提交前不对其他连接可见；失败回滚全部步骤。本机步骤在本机库的一个事务里执行（单机库与业务升级同一个事务）。两个升级命令撞在一起时按库串行，后到者在取得锁后重读版本。预演只读版本与升级计划，不执行步骤或改写数据；已是当前版本时两种调用均退出 0，前后版本相等、`steps: []`。

库比本机新、空库、版本记录缺失或没有完整升级路径时，以 `database-version` 拒绝（退出码 1），空共享库用 `init --new` 建表。凭据不符返回 `database-authentication`，连不上返回 `database-unreachable`，共享库配置不合格返回 `shared-database-invalid`，升级 SQL 出错返回 `database-error`，均退出 1。未成功升级时没有任何已完成的步骤。旧本机状态格式仍按 §2 拒绝。所有输出沿用共享库连接信息与凭据的遮蔽规则。

共享库由维护者统一核对各机器正在运行的看板和未提交运行，等运行提交或明确安排后，使用新版命令升级一次，其余机器换上同一版本的 sop-board。升级事务提交前，当前版本的看板读取到更旧格式的库时显示 `database-version`；提交后，新版看板下次业务请求可用，仍运行旧版的看板下一次核对库版本时显示 `database-version`，须换新版重启进程。页面没有半升级的数据；业务请求失败不产生离线记录，已准备但无法裁决或提交的运行保留本机材料。升级命令本身不停止看板、不放弃运行。

**证据在别的机器上**：证据文件只在产出它的机器上。带 `--lan` 启动的看板把机器标识、显示名、内网地址与对等令牌登记到 `machines`（不带 `--lan` 或退出时撤下本端口的登记）。别的看板的证据地址仍是本看板的 `/evidence/<sha256>/<名称>`：本机没有文件时，看板凭登记的令牌从产出机器看板的 `/peer/evidence/<sha256>` 读取，核对 sha256 后转给页面，不在本机保存；读不到时，本机和内网的场景详情逐份列出证据名称、sha256，并写“证据在 <机器显示名> 的机器上”。`report --zip` 同样取回并核对；取不到的逐条写“证据在 <机器显示名> 的机器上，未包含”，输出 `missing_evidence` 为缺少的条数。

**机器与检出**：非结论按“机器标识 + 检出名”归属。同一个数据根目录（同一台机器）上绑定同一产品的两个项目，若检出名相同，会被当成同一个检出。

## 13. 设置接口

设置页一行一件事，写明它管什么、现在是什么，要改就在这一行里展开；代码仓库、验收环境和只看的三行内容多，在右侧面板里打开。保存只换这一项（接口仍按下表的一节提交，同一节的其他内容照原样带上）。地址带 `#<行>` 时打开那一行，如 `/p/<项目>/settings#shared`。各行与配置的对应：

| 行（`#` 后的名字） | 配置 | 在页面上 |
| --- | --- | --- |
| 产品资料 `sources`、线上分支 `online`、业务规则和场景 `scenes` | `sources` 与 `notion`、`scenarios.online_branch`、`scenarios.repo` 与 `path` | 改。分支与目录从本机仓库里挑，也可以自己填；产品资料写明读到了什么。产品资料另有“写在 Notion 里的”一块：选用个人令牌还是登录，填令牌并检查，或填连接的 ID 与密钥、在浏览器里登录；断开 |
| 代码仓库 `repos` | `repos`、`identities`、`snapshot_exclude` | 加、移除、按现在的 origin 重新登记、改快照排除 |
| 验收环境 `environments` | `environments` | `本机` 的启停声明只看；别的环境可加、改、删 |
| 谁来执行 `runner` | `agents.run`、`agents.distill`、`agents.check` | 分别设置验收场景、把通过的场景写成测试、核对场景与编写和核对说明。现状列出三项生效的 AI，一致时合并显示。未单独配置的沿用 `agents.default`，再缺省为 Codex。配置里有 `author`、`draft` 或 `merge` 时，按提示删掉相应项 |
| 多久没结果算卡住 `stall` | `scenario_timeout` | 改，按分钟填 |
| 验收入口 `entries`、测试账号 `accounts`、造测试数据的办法 `fixtures` | `entries`、各入口的 `identities` 与凭据变量名、`fixtures` | 只看，另给一句可以复制给会话的话 |
| 共享记录库 `shared` | `shared_database` 与产品绑定 | 测试连接、加入或新建产品、改密码、断开 |
| 你的署名 `operator`、这台电脑的名字 `machine` | 本机的 `operator`、`machine.json` | 改 |
| 看板地址 `address`、验收用的浏览器 `ego` | 无 | 复制内网地址；只看 |

页首写明配置有没有问题：有问题时逐条列出，能在页面改的给“去改”，都给一句可以复制给会话的话；没有问题而产品资料、线上分支还空着时提示可以填。仓库、业务规则和场景、共享记录库被占用时，点开写明被什么占着。

全部路径仅允许实际回环连接，内网返回 403 `local-only`。写入使用 JSON，沿用同源校验（403 `cross-origin`）。不返回密码、密钥、令牌及凭据取值。
每节 content 使用 config.yaml 原字段名：repositories 为 repos、scenarios、sources、snapshot_exclude（identities 由服务登记）；verification 为 entries；environment 为 environments、可选 scenario_timeout；fixtures 为 fixtures（含数据配方与测试数据现状命令 `state`；现状命令的入口与场景文件清空即不限）；agents 为 agents。verification 的 entries 对象原样含 probe 与 probe_timeout，字段问题沿用 entries 路径。保存只改请求里的这一节，其他节原样保留。本机环境在运行时，只有改动 `本机` 的声明才被占用挡住（`settings-locked`）；改别的环境的地址、凭据来源或业务说明、增删别的环境照常保存，已准备的运行仍用准备时的绑定（§2）。repositories 在有已准备未提交的工作、运行中的启动或环境时不能改仓库、场景目录与快照排除（`settings-locked`）；只改线上分支（`scenarios.online_branch`）或资料位置（`sources`）的保存不受这些占用限制，它们只决定线上口径读哪个分支、业务 SOP 的资料和哪里比。资料仓库的副本用不了时，这一节列出 `sources.repo` 的问题，也不能这样保存；资料的分支或线上分支读不到时照样保存，在 `sources.branch`、`scenarios.online_branch` 写明原因（换了资料位置或线上分支，保存时马上取一次）；资料的分支里没有所填目录写在 `sources.path`。所有检出都没有场景目录时写在 `scenarios.path`，带 `confirm: true`：新产品还没写第一份业务 SOP 时本来如此，页面写成“要确认”，不算要改。省略字段表示删除该字段。

| 方法与路径 | 请求 | 成功响应 |
| --- | --- | --- |
| GET `/api/settings` | 无 | ok、digest（config.yaml 字节的 SHA-256）、sections、other_problems、notices、references、credentials |
| GET `/api/settings/repositories/nearby` | 无 | ok、repositories（`{path, name}` 列表：和已登记仓库同在上一层或上两层目录、还没登记的 Git 仓库；使用者主目录及以上不看） |
| GET `/api/settings/repositories/look` | 查询参数 repo（本机仓库的完整路径）、可选 branch、path | ok、branches（本机已取到的 origin 分支，最近提交的在前）、branch（没给时取当前分支、main 或 master）、folders（`{path, files}` 列表，最多三层）、files（path 下的文件数；本机没有这个分支时为 null）、names 与 more（path 下的头几项与其余项数）、updated_at。只读本机已取到的内容，不取远端。带 `worktree=1` 时只返回 ok 与 folders，取自工作目录（含没提交、没推送的），选场景目录用；仓库用不了为 422，field 为 `sources.repo` |
| POST `/api/settings/sections/{section}` | digest、content（上述五节之一） | 与读取相同的新状态 |
| POST `/api/settings/repositories/reregister` | digest、alias | 按当前 origin 登记身份，返回新状态 |
| POST `/api/settings/local` | operator、machine（均为非空单行文字，最长 64 字） | 新状态 |
| POST `/api/settings/notion` | digest、way（`token` 或 `oauth`）、connection（可选 prd；登录另有 client_id、可选 redirect_uri）、可选 secret（个人令牌或连接的密钥）、可选 login | 存下来，返回新状态、login 与 unfinished。个人令牌先拿去问 Notion 是谁的，Notion 不认时返回 422、不存。way 为 oauth 且请求的 login 为真时，login 是要在浏览器里打开的登录地址。unfinished 是已经存下、但没能检查令牌或没能开始登录的原因（如连不上 Notion、回调端口被占着）。没有时两个都为 null。secret 省略时保留原来的；换一种时，原来那种的内容和授权去掉 |
| GET `/api/settings/notion` | 无 | ok、way、connected、expired、workspace、by、waiting、error；页面等人登录时每隔一两秒看一次。个人令牌存下时没能检查的，connected 为 true、workspace 为 null |
| POST `/api/settings/notion/disconnect` | digest | 新状态，去掉连接，还没完成的登录作废；登录得到的令牌还有别的项目在用时留着。个人令牌在 Notion 那边仍然有效，要由使用者去删 |
| POST `/api/settings/shared/test` | connection、可选 password、clear_password | ok、version（空库 null）、expected_version、empty、products、local_results、unregistered_aliases、notes |
| POST `/api/settings/shared/connect` | digest、connection、可选 password、clear_password、action（join/new/keep）、product_id（join 必填）、name（new 可选） | 新状态 |
| POST `/api/settings/shared/disconnect` | digest | 新状态，回到本机业务库 |

connection 为 host、port、dbname、user 对象。password 省略表示保留当前保存的密码；页面的新密码框留空时省略 password，填入内容时使用新值。显式传空字符串返回 422 settings-invalid，field 为 password。只有 clear_password 为 true 时清除已保存密码、改用密码文件（同时提供非空 password 则使用新值）。两者都没有保存值时由 libpq 使用密码文件。测试连接只读，不保存。
登录 Notion 时看板在 redirect_uri 的端口上临时监听本机回环地址，等浏览器带着授权回来，10 分钟没有等到就停；state 对不上的请求不理会。端口被占着时写明。同一个连接在这台机器上只要登录一次，令牌到期时自动续；续不上时状态的 expired 为 true，要重新登录。个人令牌不能续，Notion 不再认它时 expired 为 true，要换一个。
repositories.content.repos 可为别名到路径的对象，也可为 `{path, alias?}` 列表；缺省别名按 init 规则生成。服务读取 origin，已登记仓库不能改名。重新登记身份也受仓库占用限制。

sections 每节含 content、problems（field、problem）、occupants（占用者列表）。local 的 content 含 operator、operator_source、machine、ego（`cli`、`version`，没有 ego-browser 命令时为 null）、local_address、lan_addresses、data、machine_name_sync_pending（业务库中的机器名尚未同步）。shared 的 content 只含无密码连接，另含 password_saved 和 product。notion 的 content 不含密钥与个人令牌，另含 secret_saved、defaults（redirect_uri 与 prd 的缺省值）和登录情况（同 GET `/api/settings/notion`）。
references 为入口名到 `{count, scenarios}` 的对象（列前五条场景，遍历本机所有检出、按场景键去重）。credentials 每条为 `{name, present, source}`，同名变量按声明来源分别列出，仅表示启动看板的环境里是否有非空值。source 含 kind、field；入口声明的 kind 为 entry，另含 entry；身份声明的 kind 为 identity，另含 entry、identity（account_env）；前置数据声明的 kind 为 fixtures，另含 recipes（使用这组凭据的配方名称列表，凭据统一声明在 fixtures.credential_env）。不返回取值。
other_problems 为无法归入八节的 `{field, problem}` 列表，包括顶层格式外字段和只有产品绑定却没有连接的问题。notices 列出 config.yaml.prev 与残留临时文件的说明及人工修法；上一份副本本身是正常产物，不计为配置不合格。
occupants 含 kind、branch（占用者所在检出的分支，按显示写法；不在分支上或检出已移除为“（无分支）”，设置页不写检出名）；kind 为 environment、work、launch、browser。工作与启动另含 id、work_kind；环境含 state；浏览器含 identity，只在身份被运行或真人持有时出现（任务空间在运行之间一直保留，不算占用），仅禁止删除这个身份。prepared 的运行、沉淀、SOP 编写、场景编写与核对，以及运行中的启动，均占用仓库与共享库。
products 的字段与 CLI init 的清单相同：id、name、created_by、created_at、scenarios_with_results、latest_write、local_overlap、hint。设置接口的 created_at、latest_write 使用与看板其他页面相同的本机时间格式 YYYY-MM-DD HH:mm:ss ±HH:mm（latest_write 没有记录时为 null），CLI init 的原始时间格式不变。页面将 ID 等于已绑定产品 ID 的条目标为“现在用的”，不提供加入按钮；其他产品仍可加入以切换产品。

| 错误码 | HTTP 与含义 |
| --- | --- |
| settings-stale | 409，磁盘摘要变化，须重新读取 |
| settings-locked | 409，problems 逐条用可读文字说明原因，错误体单列 occupants（格式同读取），保持现有工作与环境 |
| settings-invalid | 422，本节不合格、其他节新增问题或入口仍被引用；problems 含字段和说明 |
| database-authentication | 503，认证失败，本机说明主机、端口、库名与用户 |
| database-unreachable | 503，连不上共享库 |
| database-version | 409，表结构版本不符 |
| product-not-found / product-unbound | 409，目标产品不存在 / keep 时未绑定；须明确加入或新建 |

保存重写标准 YAML，原注释和排版不保留；上一份留为 config.yaml.prev。临时文件以 600 创建后替换。
接入按明确选择加入、新建或保持产品；发生错误恢复两个本机文件。共享库记录不迁移；断开尽力撤下当前看板的机器地址，即使共享库不可达也可断开。

本机姓名与机器名先保存在 operator 和 machine.json。只改操作者姓名或机器名未变时不访问业务库；机器名变更后尽力同步，失败仍保存成功，machine_name_sync_pending 为 true。下一次工作台请求触发机器登记，或看板重启并成功连接业务库时同步；带不带 --lan 都更新机器名。机器名未同步时不影响本机保存。

config.yaml 解析失败时，设置读取与保存返回 settings-invalid，保留解析器原始错误（含行号、列号和出错内容）。status/check 同样保留细节；内网只显示问题类别。测试连接不持跨进程文件锁；接入先在锁外建立连接，持锁再次核对摘要与占用，产品事务和文件写入仍持锁。

保存、接入、换产品、断开不提供崩溃恢复或跨文件、跨库原子性。status/check 指出有连接却未绑定、有绑定却没有连接、目标库无绑定产品等情况并给出设置接口、init --join/--new 或直接编辑配置的修法；不自动恢复副本或清理临时文件。普通步骤异常仍恢复原文件。命令行 init 只在数据库提交成功后写产品绑定。

本机响应与命令输出不包含 password 与 Notion 的 client_secret、token 配置项，也不包含登录得到的令牌，不对全文做密码取值替换。只有当前保存在 config.yaml 的密码与密钥、notion-oauth.json 里的令牌参与内网文本、报告、文本证据及会话材料的遮蔽；测试连接与未保存的接入候选值不登记，密码与密钥替换或清除后移除旧值；登录 Notion 得到的令牌会自己换新，换下来的在看板重启之前仍然遮蔽。静态资源、verbatim 对等响应、Range 片段及图片、视频等二进制内容保持原字节。密码须为非空文字，不设长度或单行限制，不裁剪空白。

## 14. MCP 入口

团队里不跟着场景执行的人（测试、产品、项目经理）把看板的 MCP 入口加到自己的 agent 客户端，agent 就能查线上口径、看验证它的场景、提出存疑和转达人在对话里明确说出的决定（§1“线上口径与口径存疑”）。入口就是带 `--lan` 启动的看板：地址 `http://<看板内网地址>:<端口>/mcp`，线上口径页列出这个地址与接入命令（Claude Code：`claude mcp add --transport http flow-board <地址>`；Codex：`codex mcp add flow-board --url <地址>`）。访问级别 `lan`，没有另外的认证，响应同样经过内网遮蔽（§3）。看板所在的机器要一直开着、内网地址固定，团队才能随时查到。

- **传输**：Streamable HTTP，一个 `POST /mcp` 带一条 JSON-RPC 2.0 消息，响应是 `application/json`（不用 SSE，没有会话）；通知与客户端的响应返回 202；`GET`、`DELETE` 返回 405；不接受批量。带 `Origin` 头的请求（浏览器里的网页才带，agent 客户端不带）须与 Host 同源，并且 `Origin` 的主机是看板自己的地址（localhost、127.0.0.1、::1 或启动时登记的内网地址），否则 403：别的域名经 DNS 重绑定指到看板时过不了这一条。正文不是 UTF-8 JSON 返回 400 `-32700`；`id` 须为字符串或整数，否则 400 `-32600`。
- **协议版本**：握手式修订 `2025-11-25`、`2025-06-18`、`2025-03-26`、`2024-11-05`（`initialize` → `notifications/initialized`，协商到客户端请求的版本，不认识时回 `2025-11-25`）与无状态修订 `2026-07-28`。`2026-07-28` 的每个请求在 `params._meta` 带 `io.modelcontextprotocol/protocolVersion` 与 `io.modelcontextprotocol/clientCapabilities`（缺任一项返回 400 `-32602`；只在请求头里写了这个版本、或调用 `server/discover` 而没带的也一样），请求头 `MCP-Protocol-Version`、`Mcp-Method`（`tools/call` 另有 `Mcp-Name`）必须给出并与正文一致，否则 400 `-32020`；实现 `server/discover`，结果带 `resultType: "complete"` 与 `_meta` 里的 `io.modelcontextprotocol/serverInfo`，`tools/list` 与 discover 带 `ttlMs`、`cacheScope`；未知方法（含这个修订里已经没有的 `initialize`、`ping`）返回 404 `-32601`。握手式修订里未知方法返回 200 `-32601`。两种修订里，`_meta` 或请求头给出不支持的版本都返回 400 `-32022` 并列出支持的版本。
- **能力**：只有 tools。工具的参数按声明核对（字符串、枚举取值、长度上限、整数范围、数组条数与每一项、对象字段、必填、没有声明的参数；null 与空字符串算没给），不合格与执行出错（规则不存在、还没声明线上分支等）一样返回 `isError: true` 的文字结果，写明错误码与原因；未知工具返回 200 `-32602`。所有工具都返回可读的文字。查询线上规则或场景时，文字带出处（线上分支、提交、提交时间、取得时间）。
- **工具**（前六个只读）：`search_rules(query, limit?)` 按业务词找口径，线上与别的分支正在改的一起排，每条标出已上线或未上线（未上线的写明分支、改的人与时间）；`get_rule(ref)` 一条规则的线上原文、变更经过、别的分支正在改成什么、验证它的场景与结论、还没写回的口径存疑；`list_rules(sop?)` 口径目录；`search_scenarios(query?, rule?, state?, limit?)` 找线上的场景与状态；`get_scenario(id)` 一条场景的起点、步骤、预期、禁止的副作用与状态；`list_doubts` 查存疑与决定。三个可写工具是 `raise_doubt`、`record_decision` 和 `settle_doubts`，参数见下表。
- `initialize` 与 `server/discover` 的 `instructions` 告诉 agent 怎样用：核对疑似缺陷时先找口径，再分“产品违反线上原文（缺陷）”“产品符合线上原文、预期来自改之前的口径（不是缺陷）”“口径没写到、有歧义或应当调整（提出口径存疑）”三种情况；整理新需求时逐条对照口径并标出与别的分支正在改的内容相撞的地方；核对线上产品的行为以已上线的原文为准，测还没上线的功能时对照那个分支那一版；带“待决定”存疑的口径在人决定之前不下结论。

### 口径存疑工具契约 v1

使用者决定（2026-12-11）将以下三个工具作为常驻 Agent 接入规则源的固定契约。工具清单用 `outputSchema` 声明成功结果的结构。成功时同时返回文字 `content` 和对象 `structuredContent`。失败时返回 `isError: true` 和说明原因的文字，省略 `structuredContent`。

| 工具与参数 | 成功时的 `structuredContent` |
| --- | --- |
| `raise_doubt(title, text, by, rule?)` 提出存疑，`by` 是提出人 | `doubt` 为整数编号，`state` 为 `open`，`url` 指向看板上的这条存疑。可另带规则引用 `rule`（字符串或 null） |
| `list_doubts(state?, rule?)` 按状态和规则引用筛选。状态可取 `open`、`decided`、`closed`、`pending`（默认，待决定与待写回）或 `all` | `doubts` 是数组，无匹配时为空。每条都有整数 `id`、`title`、`text`（提出时的说明，只去掉首尾空白）、`state`（`open`、`decided` 或 `closed`）、`rule`、`raised_by`、`decision`、`decided_by` 和 `url`。没有规则或尚未决定时，对应字段为 null。可另带各状态的条数 `counts` |
| `record_decision(doubt, text, by)` 转达决定。`doubt` 是正整数编号，`text` 是决定原文（最多 4000 字），`by` 是在对话里明确做出决定的人 | `doubt` 为整数编号，`state` 为 `decided`。可另带做决定的人的姓名 `decided_by` |

`raise_doubt` 和 `list_doubts` 返回的链接形如 `<看板基地址>/p/<编码后的项目名>/rules#doubt-<编号>`。带 `--lan` 启动且有内网地址时用第一个地址，其余情况用 `http://127.0.0.1:<实际端口>`。

`record_decision` 只转达人明确说出的决定，agent 不能替人决定或署自己的名字。转达后，已决定的存疑写回业务 SOP 并关闭：开发者的会话用 `sop submit --settles`，常驻 Agent 用 `settle_doubts`（使用者决定，2026-12-16）。MCP 不提供单独关闭存疑、上传或执行的工具。用例与 SOP 经收件箱页面上传，场景执行经会话 CLI。

| 工具与参数 | 成功时的 `structuredContent` |
| --- | --- |
| `settle_doubts(file, doubts, rules, by, branch?)` 按决定改写一份 SOP 的规则并关闭存疑。`file` 是 SOP 文件名；`doubts` 是这次写回的存疑编号（1–50 条），都须已有人的决定，挂在这份 SOP 的规则上或没有规则覆盖；`rules` 是改写或新增的规则整节 `[{rule, text}]`（1–40 条，`text` 以这条规则的 `R<n>` 标题开头、最长 20000 字，只含这一条规则）；`by` 是写回的人或 agent；本机几个检出都有这份 SOP 时用 `branch` 指定 | `file`、写进的检出 `checkout` 与分支 `branch`、改写或新增的规则编号 `rules`、这次关闭的 `settled` 与之前已关闭的 `unchanged`。可另带 `sources_behind`：这份 SOP 里资料还没写上、或引用的原文没有跟着换的规则编号（§9“业务 SOP”） |

`settle_doubts` 在本机看板登记的检出里找这份 SOP（只在别的机器上时拒绝，404 `sop-not-found`；几个检出都有又没给 `branch` 时 409 `sop-ambiguous`）。已有的规则整节替换，标题级别不变，原来的来源摘录（`>` 开头的行）都要保留，改掉或删掉时拒绝；新增的规则编号接着往后排，放在「业务规则」一节末尾。改完按 `sop submit` 的校验核对（六个标题、编号不重复、引用固定写法且指向存在的规则），不合格返回 422 `sop-invalid`；存疑还没有人的决定返回 409 `doubt-state-invalid`，挂在别的 SOP 上返回 422 `doubt-invalid`；这些情况下文件不动、存疑不关。合格时更新文末的「确认记录」：第一行的确认人是做这些决定的人，写明存疑编号、写回的人与时间，原来的确认行与资料依次保留；项目声明了资料位置时，改过的规则引用的原文没有跟着换、或在资料里找不到的，一并记成资料还没写上，文字结果里列出全部还没写上的规则，各写明缺什么。随后关闭这些存疑（关闭说明写明随哪份 SOP 的哪几条规则写回），并把这个检出的改动登记为进行中的改动，`get_rule` 的“别的分支正在改”随即是写回后的一版。改动不提交，随分支由开发者提交。
