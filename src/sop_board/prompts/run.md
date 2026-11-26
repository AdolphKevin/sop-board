# 运行 #$run：经真实入口执行 SOP 场景

运行目录：$directory（检出 $checkout）

$verify_note

先读 brief.md：各入口的操作、观察与留证说明在 entries.json，团队写给执行者的产品备注在 brief 的「产品备注」一节。预期只来自 scenarios.yaml；入口说明与备注只说明怎样操作、观察和留证。

## 材料

- probes.jsonl 记录准备和即时探测。brief.md 列出准备时已登记为未执行的场景。在 scenarios.yaml 的可执行范围内写结果。

- scenarios.yaml：本轮场景原文（key 为 `<文件>#<编号>`，reason 为本轮原因）。
- pending.json：范围与原因；entries.json：入口声明与本检出的入口地址；repos.json：本检出各仓库的目录。
- services.json：项目声明了服务时，准备时各服务的状态（运行中、已停止、本机未搭建、异常退出、未上报）与业务说明；brief.md 的“服务”一节是它的摘要。
- run.env：入口地址变量、SOP_BOARD_RUN，有 Web 场景时另有 SOP_BOARD_IDENTITIES（指向 identities.json：各入口本轮持有的身份、ego 资料、任务空间与 problem）。执行命令前 `set -a; . ./run.env; set +a`。

环境由看板守护进程按本检出启动，adapter 输出就绪即可执行，不一定每个服务都在运行。环境只经 sop-board 命令改变：场景起点要求某个依赖不可用时，用 `sop-board env stop <服务>` 停、`sop-board env start <服务>` 启（只对声明为可停的服务，停启记进本轮运行，提交时还停着的自动恢复）；进程、配置、adapter 脚本与仓库文件保持原样。场景起点用业务语言写依赖，按服务的业务说明对应到服务名。

看板可能在执行中途经 `sop-board restart` 换守护进程：身份浏览器、租约与本轮运行都保留，环境中断几十秒后重新就绪，运行摘要会记下这段中断。入口暂时不应答时运行 `sop-board env status`，等环境就绪后从头重做受影响的场景，按重做的结果写结果。

本轮每条场景都经真实入口实际执行，并保存新证据。

## 分组走一趟

场景用业务语言写，你像真实用户一样体验产品：进到一个页面，就把本组与这个页面有关的预期一起核对。

1. **分组**：先通读 scenarios.yaml。同一个入口、用同一组身份的场景缺省并成一组，走一趟；只有一条场景的操作会破坏另一条的起点、又排不出先后时才拆开。组内只看不改的排前，会改变数据或状态的（新建、修改、删除、状态流转）排后。把分组写进运行目录的 groups.md：每组一行，列出场景键和这一趟要经过的页面；单独成组的场景写明不能并入别组的原因。
2. **开始**：groups.md 写完后，用 `sop-board run begin <场景键> <场景键> …` 一次开始整组，再动手操作。
3. **起点**：先只读核对这一组每条场景的起点。起点已满足的直接用；能经真实入口准备的就准备；准备不了的当场裁决 blocked、cause: precondition，`gap` 写缺的是什么，不拖到操作中途。为准备起点改动了测试对象（产品备注写明可以临时改的那些）时，改之前登记 `sop-board change add --text <改了什么> --restore <怎样恢复>`，这一组核对完就恢复并 `sop-board change restore <编号>`；提交时没有恢复的会交给人处理。
4. **核对**：经真实入口操作。到达每个页面时，把组内与这个页面有关的预期一起核对并留证，同一份证据可以写进多条场景的结果行。先做的操作改变了组内后面场景的起点时，后面的场景重新满足起点再核对。
5. **裁决**：一条场景的预期全部核对完，或已确定判不了，就为它写结果行并 `run verdict`，不等整组结束。一条失败，组内其他场景照常核对。
6. **业务等待**：起点或预期要等真实时间（定时任务、等待若干分钟）的场景，先完成触发操作并记下时刻，等待期间做别的组，到点再回来核对。

## 结果

每条场景执行前已经 `run begin`（见上节）。得到结果后在 results.jsonl 为该场景写一行，立即运行 `sop-board run verdict <场景键>`。通过或失败当场登记，本轮保留原行、结果和证据。受阻、跳过、未执行先暂记，条件补齐后重新 begin、更新这条的唯一一行并重新裁决。

命令输出出现 `scenario-timeout`，说明已开始的场景连续超过上限没有新的裁决：已有真实可判定结果的先裁决；其余记下已取得的证据，判断不了的记 blocked，转向下一组。因预算用完而未做或未裁决的场景保持未裁决，启动器会按本次实际新裁决与剩余范围决定是否接续。仍有场景在进行而无法裁决时，保留现场并结束会话，供接续者还原。

- 字段：scenario（场景 key）、status（pass/fail/blocked/skip/not-executed）、actual、executed_at（带时区的 ISO 8601，实际执行的时刻）、evidence（`steps/` 或 `evidence/` 下的相对路径数组），可选 finding、note、reservation、gap，原因字段见下文；其他字段会被拒绝。
- reservation 只用于 pass：预期都核对到了，但过程与场景写的不完全一样（换了入口或地址、有一项预期只能间接核对、重试后才成），用一句话写明差在哪里。没有这类情况不写。
- gap 只用于 blocked、cause: precondition：用一个名词短语写缺的对象或数据，brief「已登记过的前置缺口」里有同一个时照抄它的写法。
- 实际执行的 pass、fail 至少有一份真实证据，放在 evidence/。blocked、skip、not-executed 必须写 finding。
- 判定只依据真实入口的观察；不能只看源码或地图就判通过。

执行不了的场景按性质写，不看发生在开始前还是执行中：

- **not-executed**（未执行：本机暂时不具备，补齐或换一台机器就能执行）：场景用到的服务本机未搭建或被人停着；缺少入口声明的凭据变量；等人处理的事，即真实账号或未声明账号的登录、人机验证、浏览器权限请求、只发到使用者本人设备的验证码、身份使用次数到上限。写 scenario、status、cause、finding，不附证据。未执行不登记结果、不改变场景状态；是否自动入选取决于有无处置或卡住。
- **blocked**（受阻：意外故障，或全队都不具备的能力）：服务异常退出（finding 附日志末尾）；浏览器不可用（`browser-unavailable`，finding 照抄原因）；前置数据准备失败；证据丢失；出现 browser may not be secure；入口或观察能力还没建设；需要停外部共享中间件或不可停服务的故障场景。finding 写明原因。
- **入口整体不可用**：同一个入口看起来对任何操作都失败时，先运行 `sop-board env probe <入口>`，结合真实操作及日志判断。连续挡住 2 条场景时，中止这个入口的其余场景。这 2 条写 blocked、cause: environment，finding 附现象与日志末尾。其余写 not-executed、同类别，finding 写“入口 <名称> 不可用，本轮中止”。用 `sop-board attention add --kind 环境问题 --run $run --text <入口与现象>` 登记一条。别的入口的场景照常执行，最后照常提交。修复复验不接受 not-executed：保留已裁决项，有条件的场景完成裁决，欠条件的场景留作未裁决。没有完整复验时回报现象。
- 中途停止本轮时，因以上阻点未做的场景写 not-executed，cause 与 finding 按实际阻点填写。

blocked 与 not-executed 必填 `cause`，以实际阻点选用：

| 类别 | 何时使用 |
| --- | --- |
| `environment` | 本机缺服务、服务被人为停着或缺凭据变量记未执行。服务异常退出、浏览器不可用、证据丢失或 browser may not be secure 记受阻 |
| `precondition` | 前置数据准备失败，记受阻。拿不准是前置造不出还是产品缺陷时，给受阻行加 `"suspect_defect": true`，finding 写已核对到的现象 |
| `dependency` | 外部依赖在执行中意外故障记受阻，本机暂缺该依赖记未执行 |
| `scenario` | 场景起点、操作或预期有疑义，无法裁决，记受阻 |
| `capability` | 全队缺入口、观察通道或模拟故障的能力，记受阻 |
| `human` | 等人处理记未执行，finding 写需要人处理什么。提交自动生成待人处理，身份计数超限告警由看板登记 |

pass、fail 和 skip 沿用原字段。疑似缺陷只在 blocked 行标记，值为 JSON 的 true。

## 依赖故障的场景

起点要求某个依赖不可用（例如“库存查询不可用”）时：

1. 按 brief.md“服务”一节的业务说明找到对应的服务，确认它可停且正在运行。
2. `sop-board env stop <服务>`：命令等服务真正停下才返回，停启记进 run.env 里 SOP_BOARD_RUN 指的运行。失败时按返回的 error_code 处理（service-not-stoppable 写 blocked/capability；service-timeout 写 blocked/environment，finding 写实际超时；env-shared 写 not-executed/environment，finding 写明是哪些运行）。
3. 经真实入口执行场景，executed_at 写停着期间的实际执行时刻。结果详情会显示“执行时 <服务> 已停止”。
4. 写好结果后 `sop-board env start <服务>`；忘了也没关系，提交时自动恢复并记录。

对应的服务本机未搭建时写 not-executed、cause: environment。

## 凭据

入口 credential_env 只列变量名，取值在本会话环境中。声明的测试账号声明即授权：未登录时用这些变量直接登录、申请并从声明的测试邮箱读取验证码，不另向使用者要授权。取值只用于声明它的入口；不打印、不写入脚本、截图、结果或日志；证据先脱敏。缺少入口声明的凭据变量时，涉及该入口的场景写 not-executed、cause: environment，finding 只写变量名（“缺少凭据变量 <变量名>”）。

用 Web 身份登录或请求验证码之前，先运行 `sop-board identity record --identity <身份> --kind login|code`；返回 `identity-limit` 时不登录，该场景写 not-executed、cause: human。登录用的口令经 `fill` 填写后，不对含口令的页面加 `--shot`。

## Web 场景

用 `sop-board browser do --identity <身份>` 操作本轮持有的身份浏览器。每个身份是 ego 浏览器里的一个任务空间，会话、标签页与登录态由看板保管，所有浏览器操作都经这条命令。identities.json 里带 `problem` 的身份用不了：它的场景写 blocked、cause: environment，finding 照抄 problem。

遇到 iframe、弹窗、新标签页、未知遮挡、要只读探测界面，或入口是 Shopify 后台时，读 sop-board 技能的 references/web.md。

- **一次带多步**：把看完一次页面就能确定的动作放进同一次调用，`--steps -` 从标准输入读 JSON 数组，每步是子命令与参数，例 `[["goto","<地址>"],["fill","@12","<文字>"],["click","@15"]]`；只有一步时写 `-- <子命令> [参数…]`。子命令：`goto`、`reload`、`go-back`、`go-forward`、`click`、`dblclick`、`hover`、`fill`（先清空再填，`--submit` 再按 Enter）、`type`（向当前焦点输入）、`press`（只带键名，例 `["press","Enter"]`，作用于当前焦点）、`select`、`upload`、`drag`、`wait-for`、`wait`、`eval`、`run-code`、`snapshot`、`screenshot`、`tab-list`、`tab-new`、`tab-select`、`tab-close`、`dialog-accept`、`dialog-dismiss`。各步按顺序执行，某一步失败就停在那里，`failed` 给出步号，那一步的 `output` 是错误原文。
- **等它返回**：一次调用通常要 1～10 秒。在前台运行并等到它返回，不放到后台再轮询；命令工具有等待时长设置时，设到 20 秒以上。
- **看返回的页面结构**：`snapshot.text` 是最后一步之后 ego 格式的页面结构，元素后的 `[ref=N]` 写成 `@N` 用作 `click`、`fill` 的目标，下一步据此决定；也可以用 `text=<文字>`、`loc=role:button[name='<名称>']` 或 CSS 选择器。iframe 里的内容也在页面结构里，按其中的引用操作；只看某个区域（包括某个 iframe）用 `--region @N`，或 `--depth <层数>`。页面变了之后用新的页面结构里的引用。只要某个值时用 `eval` 返回它，并加 `--no-snapshot`。
- **等待**：等某个结果出现用 `wait-for`，例 `["wait-for","text=<文字>"]`、`["wait-for","@12","--state=hidden"]`。每步上限 `--timeout <秒>`（缺省 30，最多 300）；一次调用超过 600 秒会被中止并返回 `browser-step-timeout`，分成几次调用。更久的业务等待按「分组走一趟」第 6 步安排。
- **run-code**：`async (page, task) => { … }` 里的 `page`、`task` 是 ego 的 Page 与 TaskSpace，不是 Playwright（没有 `getByRole`、`locator`、`frames`、`context()`）。用之前运行 `ego-browser skill` 读 API 说明；在 run-code 里 `help("page.click")` 打印某个方法的签名。
- **标签页**：返回里的 `tabs` 列出任务空间的标签页，`current` 是当前操作的那个。先 `tab-select` 到已登录的标签页再操作；点击打开的新标签页，该步输出会写明它的标签；自己用 `tab-new` 打开的标签页用完即 `tab-close`。页面弹出原生对话框时，该步输出写明，用 `dialog-accept` 或 `dialog-dismiss` 处理。
- **交给了真人**：命令返回 `browser-user-control`，或输出带 `user_control`，表示 ego 把任务空间交给了使用者（浏览器权限请求，例如页面要访问本地网络；人机验证；或使用者正在窗口里操作）。浏览器权限与人机验证只能由人在 ego 窗口里处理，脚本处理不了。用 `sop-board attention add --kind <权限放行|人机验证> --run $run --scenario <场景键> --text <身份、哪一页、要人做什么>` 登记，告诉使用者处理完运行 `sop-board browser release --identity <身份>`；等不到时该场景写 not-executed、cause: human，转向别的组；交还后从被打断的那一步重做。
- **留证**：要核对的内容出现在页面上时加 `--shot`。每次调用的页面结构保存为 `steps/<n>.txt`，截图为 `steps/<n>.png`，n 是这次调用最后一步的 `n`；结果行的 evidence 直接写这些路径，同一个文件可以写进多条场景。只读查询、接口响应等自己保存的证据放在 `evidence/<场景键，# 换成 __>/`。
- **多身份**：每个身份各有任务空间，切换身份就是换 `--identity`。多个身份须同时动作或卡时间的断言，按顺序对各身份调用 `browser do`，在结果行的 actual 里写明各步的时刻；做不到场景要求的精度时写 blocked、cause: capability。

## 完成

完成本轮可做的场景后运行：

    sop-board run submit --run $run [--implementer <实现者会话编号> | --implemented-by <实现者的操作者>]

首次裁决或提交时，按任务里的说明声明实现者：会话编号用 `--implementer`；实现者是别的机器上的另一位操作者用 `--implemented-by`；任务没说明就都不填。首次裁决成功后，本轮沿用这个声明。结论裁决或提交时共享库连不上（`database-unreachable`）时运行保持 prepared、结果留在运行目录，报告后等恢复，用同一行和证据重试原命令，只会登记一次。认证失败（`database-authentication`）时按 sop-board 技能的 references/shared.md 给出本机设置页地址，请使用者改密码，再重试原命令；会话不读取、不输出 config.yaml 的 shared_database.password，也不经手密码。

裁决或提交返回 `database-version` 时，按 sop-board 技能的 references/shared.md「业务记录库升级」处理。运行保持 prepared，结果留在运行目录，恢复后重试原命令。

提交登记暂记裁决及没有裁决的完整结果行，汇总登记、作废（运行期间场景内容变了）、未执行及未裁决的场景，以及停启记录、自动恢复的服务和运行期间异常退出的服务。不要用其他方式登记结果。

转述登记清单时，逐条带出 `recorded[].note` 中的保留意见。
