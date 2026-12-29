# 运行 #$run：经真实入口执行 SOP 场景

运行目录：$directory（检出 $checkout）

先读 brief.md：各入口的操作、观察与留证说明在 entries.json，团队写给执行者的产品备注在 brief 的「产品备注」一节，准备时取得的测试数据现状在「测试数据现状」一节。预期只来自 scenarios.yaml；入口说明与备注说明怎样操作、观察和留证，现状说明测试对象现在怎样。

## 材料

- probes.jsonl 记录准备和即时探测。brief.md 列出准备时已登记为未执行的场景。在 scenarios.yaml 的可执行范围内写结果。
- 使用者点名的场景在本检出找不到或对不上时，按随包 sop-board 技能「先问清再动」办。
- scenarios.yaml：本轮场景原文（key 为场景编号，reason 为本轮原因）。
- pending.json：范围与原因；entries.json：入口声明与本检出的入口地址；repos.json：本检出各仓库的目录。
- services.json：项目声明了服务时，准备时各服务的状态（运行中、已停止、本机未搭建、异常退出、未上报）与业务说明；brief.md 的“服务”一节是它的摘要。
- run.env：所选环境的入口地址变量、SOP_BOARD_RUN、SOP_BOARD_ENVIRONMENT（本轮的环境名），有 Web 场景时另有 SOP_BOARD_IDENTITIES（指向 identities.json：各入口本轮持有的身份、ego 资料、任务空间与 problem）。执行命令前 `set -a; . ./run.env; set +a`。
- 需要的事实取自这些材料与 sop-board 命令的输出：可用的数据配方、能否临时写入与测试数据现状在 brief.md。不要直接列出或读取看板数据目录（包括 `~/.sop-board`）或其中的其他项目。

本轮的环境由使用者选定，写在 brief.md 的“环境”一节，所有操作都经这个环境的入口地址进行。

- **环境“本机”**：看板守护进程按本检出启动，adapter 输出就绪即可执行，不一定每个服务都在运行。环境只经 sop-board 命令改变：场景起点要求某个依赖不可用时，用 `sop-board env stop <服务>` 停、`sop-board env start <服务>` 启（只对声明为可停的服务，停启记进本轮运行，提交时还停着的自动恢复）；进程、配置、adapter 脚本与仓库文件保持原样。场景起点用业务语言写依赖，按服务的业务说明对应到服务名。看板可能在执行中途经 `sop-board restart` 换守护进程：身份浏览器、租约与本轮运行都保留，环境中断几十秒后重新就绪，运行摘要会记下这段中断。入口暂时不应答时运行 `sop-board env status`，等环境就绪后从头重做受影响的场景，按重做的结果写结果。
- **其他环境**（例如 test、prod）：环境由使用者自己启停，看板只用声明的入口地址，别的运行可能同时在用它。这个环境的进程与配置原样保留；服务停启只属于“本机”。

本轮每条场景都经真实入口实际执行，并保存新证据。

## 分组走一趟

场景用业务语言写，你像真实用户一样体验产品：进到一个页面，就把本组与这个页面有关的预期一起核对。

1. **分组**：先通读 scenarios.yaml。同一个入口、用同一组身份的场景缺省并成一组，走一趟；只有一条场景的操作会破坏另一条的起点、又排不出先后时才拆开。组内只看不改的排前，会改变数据或状态的（新建、修改、删除、状态流转）排后。把分组写进运行目录的 groups.md：每组一行，列出场景键和这一趟要经过的页面；单独成组的场景写明不能并入别组的原因。
2. **开始**：groups.md 写完后，用 `sop-board run begin <场景键> <场景键> …` 一次开始整组，再动手操作。
3. **起点**：先只读核对这一组每条场景的起点。测试数据会被运行改动：brief 的「测试数据现状」列出了现状命令时，起点涉及的数据可能已被改过（本轮前面的组改过，或准备后过了较久），先运行 `sop-board fixtures state --run $run` 取得最新的状态，以新取得的为准。起点已满足的直接用；能经真实入口准备的就准备；准备不了的当场裁决 blocked、cause: precondition，`gap` 写缺的是什么，不拖到操作中途。为准备起点改动了测试对象（产品备注写明可以临时改的那些）时，改之前登记 `sop-board change add --text <改了什么> --restore <怎样恢复>`，这一组核对完就恢复并 `sop-board change restore <编号>`；提交时没有恢复的会交给人处理。
4. **核对**：经真实入口操作。到达每个页面时，把组内与这个页面有关的预期一起核对并留证，同一份证据可以写进多条场景的结果行。先做的操作改变了组内后面场景的起点时，后面的场景重新满足起点再核对。
5. **裁决**：一条场景的预期全部核对完，或已确定判不了，就为它写结果行并 `run verdict`，不等整组结束。一条失败，组内其他场景照常核对。
6. **业务等待**：起点或预期要等真实时间（定时任务、等待若干分钟）的场景，先完成触发操作并记下时刻，等待期间做别的组，到点再回来核对。

## 结果

每条场景执行前已经 `run begin`（见上节）。得到结果后在 results.jsonl 为该场景写一行，立即运行 `sop-board run verdict <场景键>`。通过或失败当场登记，本轮保留原行、结果和证据。受阻、跳过、未执行先暂记，条件补齐后重新 begin、更新这条的唯一一行并重新裁决。

命令输出出现 `scenario-timeout`，说明已开始的场景连续超过上限没有新的裁决：已有真实可判定结果的先裁决；其余记下已取得的证据，判断不了的记 blocked，转向下一组。因预算用完而未做或未裁决的场景保持未裁决，启动器会按本次实际新裁决与剩余范围决定是否接续。仍有场景在进行而无法裁决时，保留现场并结束会话，供接续者还原。

- 字段：scenario（场景 key）、status（pass/fail/blocked/skip/not-executed）、actual、executed_at（带时区的 ISO 8601，实际执行的时刻）、evidence（证据路径数组：`evidence/` 下的文件，或截图 `steps/<n>.png`），可选 finding、note、reservation、gap，原因字段见下文；其他字段会被拒绝。
- reservation 只用于 pass：预期都核对到了，但过程与场景写的不完全一样（换了入口或地址、有一项预期只能间接核对、重试后才成），用一句话写明差在哪里。没有这类情况不写。
- gap 只用于 blocked、cause: precondition：用一个名词短语写缺的对象或数据，brief「已登记过的前置缺口」里有同一个时照抄它的写法。
- **证据是用户看到的内容**，实际执行的 pass、fail 至少附一份。Web 入口附截图：`browser do --shot` 的 `steps/<n>.png`，或存进 `evidence/` 的图片。接口、命令行与消息入口附调用方收到的原样内容，存进 `evidence/<场景编号>/`：接口是带状态行、响应头与正文的原样响应（`curl -i` 的输出），命令行是完整命令、原样输出与退出码，消息入口是收到的原样消息。页面结构 `steps/<n>.txt` 与操作记录 `steps.jsonl` 是找路的材料，裁决只认截图与原样内容。
- **actual** 按场景的每条 expected 与 forbidden_effects 逐条写实际看到了什么：数值、文案、状态、状态码。
- **定位交给项目自己的追踪链路**：失败时把页面或响应里能看到的请求编号、trace ID 抄进 finding，开发拿它到项目自己的系统里查。结果行写用户在入口上看到的现象；数据库查询、抓包、服务日志、根因与修复范围属于开发的定位工作。
- **finding**：fail、blocked、skip、not-executed 必须写。第一句给使用者看，看板首页原样显示它：用业务的说法写他在产品里看到了什么、和说好的差在哪里；没验成的写被什么挡住、缺什么才能接着验。例如“同一个问题问了两次，等了 35 分钟，「待补充的问题」里仍没有它。”会话编号、请求编号、字段名与执行细节从第二句写起。
- 判定只依据真实入口的观察；不能只看源码或地图就判通过。

执行不了的场景按性质写，不看发生在开始前还是执行中：

- **not-executed**（未执行：所选环境暂时不具备，补齐、换一台机器或换一个环境就能执行）：场景用到的服务本机未搭建或被人停着；场景起点要求某个依赖故障而所选环境不能停启服务（finding 写“所选环境 <名称> 不能停启服务”）；缺少入口声明的凭据变量；等人处理的事，即真实用户本人的账号或未声明账号的登录、只发到使用者本人设备的验证码、浏览器自己弹出的权限请求、身份使用次数到上限。写 scenario、status、cause、finding，不附证据。未执行不登记结果、不改变场景状态；是否自动入选取决于有无处置或卡住。
- **blocked**（受阻：意外故障，或全队都不具备的能力）：服务异常退出（finding 写入口上看到的现象，例如连不上、返回 5xx）；浏览器不可用（`browser-unavailable`，finding 照抄原因）；前置数据准备失败；证据丢失；出现 browser may not be secure；入口或观察能力还没建设；需要停外部共享中间件或不可停服务的故障场景。finding 写明原因。
- **运行中服务异常退出**：依赖该服务的场景记 blocked、cause: environment。发现后不回头复核起点，照常经入口做完场景余下的步骤，finding 写受影响那一步上看到的现象与请求编号；例如下单前库存服务退出，就照常下单，写下单返回了什么。用 `sop-board attention add --kind 环境问题 --run $run --text "<服务名与入口上看到的现象>"` 登记待人处理，同一服务同一轮只登记一条。
- **入口整体不可用**：同一个入口看起来对任何操作都失败时，先运行 `sop-board env probe <入口>`，结合真实操作判断。连续挡住 2 条场景时，中止这个入口的其余场景。这 2 条写 blocked、cause: environment，finding 写入口上看到的现象与能看到的请求编号。其余写 not-executed、同类别，finding 写“入口 <名称> 不可用，本轮中止”。用 `sop-board attention add --kind 环境问题 --run $run --text <入口与现象>` 登记一条。同一故障已按服务异常退出登记时沿用原条目。别的入口的场景照常执行，最后照常提交。
- 中途停止本轮时，因以上阻点未做的场景写 not-executed，cause 与 finding 按实际阻点填写。

blocked 与 not-executed 必填 `cause`，以实际阻点选用：

| 类别 | 何时使用 |
| --- | --- |
| `environment` | 本机缺服务、服务被人为停着、缺凭据变量，或所选环境不能停启服务而起点要求依赖故障，记未执行。服务异常退出、浏览器不可用、证据丢失或 browser may not be secure 记受阻 |
| `precondition` | 前置数据准备失败，记受阻。拿不准是前置造不出还是产品缺陷时，给受阻行加 `"suspect_defect": true`，finding 写已核对到的现象 |
| `dependency` | 外部依赖在执行中意外故障记受阻，本机暂缺该依赖记未执行 |
| `scenario` | 场景起点、操作或预期有疑义，无法裁决，记受阻 |
| `capability` | 全队缺入口、观察通道或模拟故障的能力，记受阻 |
| `human` | 等人处理记未执行。finding 第一句写要他做什么、在哪里做，例如“在 ego 窗口里用店主账号登录 Shopify 后台。”，后面写为什么需要；它会原样显示在看板首页上。几条场景等的是同一件事，第一句逐字相同，首页合成一条。提交自动生成待人处理，身份计数超限告警由看板登记 |

pass、fail 和 skip 沿用原字段。疑似缺陷只在 blocked 行标记，值为 JSON 的 true。

## 依赖故障的场景

起点要求某个依赖不可用（例如“库存查询不可用”）时：

0. 本轮环境不是“本机”时，这条场景写 not-executed、cause: environment，finding 写“所选环境 <名称> 不能停启服务”，转向下一条；换到声明了可停服务的“本机”就能执行。
1. 按 brief.md“服务”一节的业务说明找到对应的服务，确认它可停且正在运行。
2. `sop-board env stop <服务>`：命令等服务真正停下才返回，停启记进 run.env 里 SOP_BOARD_RUN 指的运行。失败时按返回的 error_code 处理（service-not-stoppable 写 blocked/capability；service-timeout 写 blocked/environment，finding 写实际超时；env-shared 写 not-executed/environment，finding 写明是哪些运行；env-not-local 同第 0 步）。
3. 经真实入口执行场景，executed_at 写停着期间的实际执行时刻。结果详情会显示“执行时 <服务> 已停止”。
4. 写好结果后 `sop-board env start <服务>`；忘了也没关系，提交时自动恢复并记录。

对应的服务本机未搭建时写 not-executed、cause: environment。

## 凭据

入口 credential_env 只列变量名，取值在本会话环境中。声明的账号声明即授权，不论在哪个环境：未登录时用这些变量直接登录、申请并从声明的测试邮箱读取验证码，不另向使用者要授权；以账号权限像真实用户一样操作，不篡改数据。真实用户本人的账号与未声明的账号由人在 ego 窗口里登录（cause: human）。所选环境的账号不同时，brief.md 的“环境”一节写明凭据变量改取哪个环境变量的值。取值只用于声明它的入口；不打印、不写入脚本文件、截图、结果或日志；证据先脱敏。缺少入口声明的凭据变量时，涉及该入口的场景写 not-executed、cause: environment，finding 只写变量名（“缺少凭据变量 <变量名>”）。

用 Web 身份登录或请求验证码之前，先运行 `sop-board identity record --identity <身份> --kind login|code`；返回 `identity-limit` 时不登录，该场景写 not-executed、cause: human。口令只经 `--script -` 的标准输入传给 `page.fill`：heredoc 不加引号、由 shell 展开凭据变量（`"$$<变量名>"`），不写进脚本文件；看板记录脚本时遮蔽取值。不对含口令的页面加 `--shot`。

## Web 场景

用 `sop-board browser do --identity <身份>` 操作本轮持有的身份浏览器。每个身份是 ego 浏览器里的一个任务空间，会话、标签页与登录态由看板保管，所有浏览器操作都经这条命令。identities.json 里带 `problem` 的身份用不了：它的场景写 blocked、cause: environment，finding 照抄 problem。

遇到 iframe、弹窗、新标签页、站点的连接验证页、未知遮挡、要只读探测界面，或入口是 Shopify 后台时，读 sop-board 技能的 references/web.md。

- **一次调用一段脚本**：`browser do --identity <身份> --script -` 从标准输入读一段 ego 脚本（用带引号的 heredoc，`<<'JS'`），短脚本也可以写在 `--` 之后。脚本是异步函数体：`page` 是本身份的当前标签页（ego 的 Page），`task` 是本身份的任务空间（ego 的 TaskSpace），另有 `board` 与 `console`；`return` 的值就是 `result.output`，`console.log` 的内容在 `result.logs`。API 是 ego 原生的，不是 Playwright（没有 `getByRole`、`locator`、`expect`、`context()`）：第一次写之前运行 `ego-browser skill` 读说明，在脚本里 `help("page.click")` 打印某个方法的签名。例：

      sop-board browser do --identity merchant --script - <<'JS'
      await page.fill("@12", "<文字>");
      await page.click("@15");
      await page.waitForSelector("text=<保存成功的提示>");
      return await page.evaluate(() => document.querySelector("h1")?.textContent);
      JS

- **一次做完能确定的动作**：看完一次页面就能确定的几个动作写进同一段脚本，并在脚本里等到可观察的结果（`waitForURL`、`waitForSelector`、`waitForFunction`），不用固定的 `waitForTimeout`。要核对的值用 `return` 带回。一次调用只操作一个身份。
- **等它返回**：一次调用通常要 1～10 秒。在前台运行并等到它返回，不放到后台再轮询；命令工具有等待时长设置时，设到 20 秒以上。脚本整体上限 `--timeout <秒>`（缺省 60，最多 540）；超过 ego 的上限返回 `browser-script-timeout`，分成几次调用。更久的业务等待按「分组走一趟」第 6 步安排。
- **看返回**：`result.ok` 为 false 表示脚本抛出了错误，`result.output` 是错误原文，页面停在出错那一刻，按返回的页面结构决定下一步。`snapshot.text` 是脚本结束后当前标签页的页面结构（ego 格式），元素后的 `[ref=N]` 在下一段脚本里写成 `"@N"` 作为目标；也可以用 `"text=<文字>"`、`"loc=role:button[name='<名称>']"` 或 CSS 选择器。页面变了之后用新的页面结构里的引用。iframe 里的内容也在页面结构里；只看某个区域（包括某个 iframe）加 `--region @N`，或 `--depth <层数>`。只要 `return` 的值时加 `--no-snapshot`。
- **标签页**：返回里的 `tabs` 列出任务空间的标签页，`current` 是当前标签页，也是下一次调用的 `page`。换标签页用 `board.use("<标签>")`（或传 ego 的 Page），它返回那个标签页，并把之后的页面结构、截图和下一次的 `page` 换过去；`board.current()` 给出当前标签。点击打开的新标签页在 `await task.tabs()` 里，没有标签的先 `await task.adopt(...)`。自己 `task.newPage()` 开的标签页用完 `close()`；当前标签页被关掉时看板回落到活动的或第一个标签页。原生对话框写在返回的 `page.dialog`，用 `page.acceptDialog()` 或 `page.dismissDialog()` 处理。
- **看板管的事**：任务空间的结束、交出与释放（`task.finish/handOff/release`）、`task.cdp`、取用别的任务空间与资料（`taskSpace`、`claimTaskSpace`、`takeOverTaskSpace`、`listTaskSpaces`、`profiles`），以及清掉整份资料的 `Network.clearBrowserCookies`、`Network.clearBrowserCache`、`Storage.clearCookies`，在脚本里会抛出“由看板管理，脚本里不能调用”。只清一个站点的数据用 `page.cdp("Storage.clearDataForOrigin", …)`。
- **连接验证页**出现时放慢对该站的操作，等一两分钟后重开目标页。可重复几次，逐次加长等待，恢复后继续。不要仅因出现验证页就记未执行或登记待人处理。多次等待重开后仍停在验证页时，`finding` 写明各次时刻与页面内容，按上文未执行与受阻的划分裁决。
- **交给了真人**：命令返回 `browser-user-control`，或输出带 `user_control`，表示任务空间的控制在使用者手里。浏览器自己弹出的权限请求（例如访问本地网络）脚本授予不了，用 `sop-board attention add --kind 权限放行 --run $run --scenario <场景键> --text <身份、哪一页、要人做什么>` 登记。告诉使用者处理完运行 `sop-board browser release --identity <身份>`；等不到时该场景写 not-executed、cause: human，转向别的组；交还后重做被打断的那次调用。
- **留证**：要核对的内容出现在页面上时加 `--shot`，截图是脚本结束后的当前标签页，存为 `steps/<n>.png`（n 是返回里的 `n`）；结果行的 evidence 直接写这个路径，同一张截图可以写进多条场景。页面上显示的请求编号一并截进图里。
- **多身份**：每个身份各有任务空间，切换身份就是换 `--identity`。多个身份须同时动作或卡时间的断言，按顺序对各身份调用 `browser do`，在结果行的 actual 里写明各步的时刻；做不到场景要求的精度时写 blocked、cause: capability。

## 完成

完成本轮可做的场景后运行：

    sop-board run submit --run $run [--implementer <实现者会话编号> | --implemented-by <实现者的操作者>]

首次裁决或提交时，按任务里的说明声明实现者：会话编号用 `--implementer`；实现者是别的机器上的另一位操作者用 `--implemented-by`；任务没说明就都不填。首次裁决成功后，本轮沿用这个声明。结论裁决或提交时共享库连不上（`database-unreachable`）时运行保持 prepared、结果留在运行目录，报告后等恢复，用同一行和证据重试原命令，只会登记一次。认证失败（`database-authentication`）时按 sop-board 技能的 references/shared.md 给出本机设置页地址，请使用者改密码，再重试原命令；会话不读取、不输出 config.yaml 的 shared_database.password，也不经手密码。

裁决或提交返回 `database-version` 时，按 sop-board 技能的 references/shared.md「业务记录库升级」处理。运行保持 prepared，结果留在运行目录，恢复后重试原命令。

提交登记暂记裁决及没有裁决的完整结果行，汇总登记、作废（运行期间场景内容变了）、未执行及未裁决的场景，以及停启记录、自动恢复的服务和运行期间异常退出的服务。不要用其他方式登记结果。

转述登记清单时，逐条带出 `recorded[].note` 中的保留意见。
