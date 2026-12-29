# 前置数据、身份、待人处理、检出与报告

## 前置数据

运行中准备数据以运行目录的 brief.md 为准。命令：

- 配方：`sop-board fixtures run <配方> [--param 名=值 …] [--run <运行编号> --scenario <场景键>]`。
- 没有合适配方且项目允许临时写入时：`sop-board fixtures exec --reason <理由> [--run <运行编号> --scenario <场景键>] -- <命令>`。返回 `adhoc-not-allowed` 时只能用配方，缺配方就记受阻并转告使用者。
- 配方与临时写入只在写明可用的环境里执行（没写的只在 `本机`），环境取运行所选的环境；返回 `fixtures-env` 时不换环境、不绕过，经真实入口准备不了就记受阻（cause: precondition），转告使用者是否在 config.yaml 里写明可用环境。

## 身份计数

`sop-board identity status` 查看各身份的登录与验证码次数。真实登录或请求验证码之前记一次：`sop-board identity record --identity <身份> --kind login|code [--run <运行编号>]`。返回 `identity-limit` 时停止该身份的操作，已自动登记待人处理，转告使用者。

## 待人处理

- 查看：`sop-board attention list`。
- 登记：`sop-board attention add --kind <种类> --text <需要人做什么> [--scenario <场景键> …] [--run <运行编号>]`。要使用者本人动手的事怎样写、什么时候算，见 [choices.md](choices.md#只有他本人能做的)：人机验证、OAuth 授权、账号登录、第三方后台设置、权限放行、邮箱验证、等人处理这几种会出现在看板首页「要你定的」，其余种类只在「待人处理」页。种类取 OAuth 授权、账号登录、第三方后台设置、权限放行、邮箱验证、环境问题、前置数据、外部依赖、场景本身、入口能力、等人处理、其他。看板在 ego 不可用时自动登记“浏览器不可用”。
- 使用者说已处理：`sop-board attention resolve <编号> --note <处理结果>`。使用者也可以在本机看板「待人处理」页勾选后标为已处理。
- 卡住的场景这一版后来有了通过或失败的结论，或场景内容改了、删了，看板自动关闭对应条目（解决人 `sop-board`），不用再解决，也不会作为人的处理说明带进下一次执行。

## 检出与环境

- `sop-board checkout list|show` 查看检出；使用者要新建 worktree 检出时 `sop-board checkout create <名称> [--from <ref>] [--repo <别名> …]`，移除用 `sop-board checkout remove <名称>`（先停该检出的环境）。
- 环境是使用者在 `config.yaml` 的 `environments` 里声明的名字（`status` 列出）。只有 `本机` 由看板按检出拉起；测试、生产等环境看板只用入口地址，不启停、不改它们。项目没有声明 `本机` 时 `env` 命令返回 `env-no-local`。
- `sop-board env status|up|down|restart` 查看、启停当前检出的本机环境（`env status --all` 列出全部检出）；选了 `本机` 的 `run prepare` 会自己拉起环境。adapter 输出就绪即环境可用，`env status` 的 `services` 列出各服务的状态（运行中、已停止、本机未搭建、异常退出、未上报）与业务说明，异常退出附日志末尾。停止其他检出的环境须经使用者同意。
- `sop-board env stop|start <服务>` 只在本检出有选了 `本机` 的 prepared 运行时用来模拟依赖故障（见 [run.md](run.md)「依赖故障的场景」；别的环境的运行返回 `env-not-local`）；运行之外要恢复环境，用 `sop-board env restart`；在别的环境的运行里（命令带 `--run`，或 shell 里载入了那个运行的 `SOP_BOARD_RUN`）`env up|down|restart` 也返回 `env-not-local`，本机环境不动，要管理本机环境就在运行之外运行。
- 停止看板：`sop-board stop`，环境与启动的会话随之停止，ego 的任务空间保留。重启看板（例如升级 sop-board 之后）：`sop-board restart`，任务空间、租约、启动的会话与 prepared 运行都保留，环境几十秒内重新拉起；在 Codex 沙箱里请使用者在终端运行。
- 身份浏览器：`sop-board browser status` 看 ego 是否可用、各身份的资料、任务空间、控制在谁手里与持有者；`sop-board check` 核对 ego-browser 与声明的资料。资料只能由使用者在 ego 窗口里建立，名称写进身份的 `profile`（多个身份可以共用一份）。真人操作见 [run.md](run.md)「账号与真人操作」。

## 报告

`sop-board report [--file <场景文件>] [--zip] [--out <目录>] [--branch <分支>] [--env <环境>] [--scope <范围>]` 导出当前检出的 Markdown 报告。报告只写结论：概况、要关注的条目（失败、受阻、需求变更、跳过、误判、未执行等；待人工复核与待沉淀只写条数，逐条在工作台用同名筛选看），每条写明结论出处（谁得出的、分支、环境、时间）；上线遗留是最近一次上线时没有通过的场景（上线记录的快照，不随之后的结果更新）；不逐条列出全部场景，不写执行历史与证据文件。使用者要证据原文时加 `--zip`：zip 里有报告、证据清单 evidence.md 与证据文件（文本按凭据取值遮蔽），取不到的证据清单里写明在哪台机器上。`--branch`、`--env` 只用这个分支、这个环境的结论推导状态与统计，可以同时给。缺省只列本迭代的场景，`--scope all` 列全部，`--scope release:<上线编号>` 只列那次上线的，见 [release.md](release.md#本迭代与全部)。向使用者转述报告时，每条结论都说出它是在哪个环境、哪个分支上得出的，例如“SHOP-R1-N01 通过（环境 test，分支 main，12-01 10:20）”。

## 产品备注

执行会话只读看板给的材料。使用者说到“以后验收要知道……”“这个现象不用管”“这个账号可以临时改”这类该告诉执行者的事实时，记成产品备注；备注按产品共享，同一产品的其他成员不用另装任何东西。

备注写不随运行变化的事：怎样操作与观察、已知现象、测试对象的名字和用途（“组织 A 是验收专用组织，可以临时改”）。测试数据现在怎样（哪家店连在哪个品牌、某账号属于哪些组织、当前编号）会被验收运行自己改掉，交给现状命令：

- **现状命令**：在 `config.yaml` 的 `fixtures.state` 声明只读命令（`name`、`title`、`run`，可选 `timeout`、`entries`、`files`、`environments`，写法见 `sop-board guide` 与参考手册 §9“测试数据现状”）。准备运行时看板按本轮用到的入口与场景文件运行它们，输出写进 brief 的「测试数据现状」并标明取得时间；执行者在一组开始前用 `fixtures state --run N` 重新取得。使用者要把描述现状的备注换掉时，先写好现状命令，在本机用 `sop-board fixtures state <名称>` 核对输出，再把备注改写成只有名字和用途，或删除。
- `sop-board note add --text <一条事实> [--entry <入口> | --file <场景文件>]`：一条写一件事。只写事实，不写点击路线和元素定位。挂得越窄越好：只和某个入口有关的挂入口，只和某个场景文件有关的挂文件；全产品备注每一轮都带，合计超过 3000 字时命令会提醒，用 `note move <编号> --entry|--file` 改挂。只对某一次启动有效的安排不写备注，用 `run launch --note`。
- **等人处理的备注**：`status --json` 的 `product_notes` 列出 `disputed`（有人报告与实际不符）、`unconfirmed`（执行会话在运行里提出、未经人确认）与 `expired`（其中提出满 7 天、已停止下发的），`notices` 里有一句提醒；看板的「产品备注」页把它们排在最前。和这次请求有关的，一次报给使用者，按他的决定 `note confirm <编号>`、`note edit <编号> --text <改后的事实>` 或 `note remove <编号>`，也可以由使用者在本机看板的备注页点确认、改写、删除；不替使用者确认。报告的是测试数据现状时，建议改用现状命令，不把新状态改写进备注。

## 前置缺口与临时改动

- `status --json` 的 `gaps` 按缺的对象归并了因前置数据受阻的场景。能用声明的账号经真实入口造出来的，或补一个数据配方就行的，你自己做，再重跑这些场景；要改动别人在用的数据，或只有使用者能准备的，登记一条要他做的事，写明缺什么、挡住几条。
- `run wait` 与 `run submit` 输出的 `unrestored_changes` 是执行会话改了测试对象却没恢复的项：逐条转述改了什么和恢复办法，它们已登记为待人处理。

