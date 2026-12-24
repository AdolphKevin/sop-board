# 多人共享验收记录

配了 `shared_database` 的项目，结果、标注、处置、运行记录、收件箱、问答、批注、同意、待人处理与产品备注都在团队的共享库里，按**产品**归属；证据文件留在产出它的机器上。是不是同一个产品由使用者决定。

## 接入共享库

先用 `sop-board status --json` 判断：`product.shared` 为 false 表示还没有连接；`product-unbound` 表示已写连接、尚未绑定产品。配置不完整、status 尚无 product 时，先按主技能启动看板，从回环地址的 `/api/settings` 读取无密码状态，用 sections.shared.content 是否有 shared_database 判断。会话不读取、不输出 config.yaml 的 `shared_database.password`。接入全程不读取仓库 origin，不查看目录或别的仓库；同一个产品由使用者选择。

### 还没有连接

1. 按主技能的“守护进程”步骤确认看板在运行。从 status 的 `daemon.url` 取得回环地址，给使用者完整的 `<daemon.url>/p/<项目>/settings#shared` 链接（打开就是“共享记录库”这一行；项目名按 URL 编码；不要给内网地址）。
2. 请使用者在设置页“共享记录库”填写连接与密码、测试连接，并选择加入或新建产品。会话不引导手写配置或密码文件，不索要、读取或代填密码，不自行写入连接或绑定产品。
3. 使用者说已接入后，再运行 `sop-board status --json` 核对产品名称与共享状态，转告结果；仍未接入就报告实际状态。

### 已有连接、尚未绑定，或明确要求换产品

1. `sop-board init <项目> --json` 输出 `product-choice-required` 和 `products`。把名称、创建人、有结果的场景数、最近写入时间与 `hint` 告诉使用者，问加入哪个产品，还是新建（名称缺省为项目名）。等明确答复。
2. 按答复运行 `sop-board init <项目> --join <ID>` 或 `--new [--product <名称>]`，再 `sop-board status --json` 确认。
3. 转告绑定输出的 `notes`：本机已有结果不带入共享库；`unregistered_aliases` 是守护索引引用、本机没有登记的仓库别名，本机看不到那些测试文件。

### 连接错误

`database-authentication`：给出上述本机设置页链接，请使用者核对连接并改密码；使用者处理后用 status 重试。`database-unreachable`：照错误输出报告连接位置，等使用者处理，沿用原有规则。

返回 `database-version` 时，报告 `current_version` 和 `expected_version`，按下节处理。

## 业务记录库升级

1. 库比程序新时，先更新 sop-board 并重启旧版看板。库比程序旧时，用报错里的 `upgrade_command` 加 `--dry-run` 查看计划，核对目标库、版本与 `local`（本机步骤要整理的运行与沉淀）。升级到格式 12 会把记录里的场景键从 `<文件>#<编号>` 改成场景编号，并新增上线记录与别处在改的表。升级前提交或放弃这台机器上 prepared 的运行与沉淀：还有升级前准备的，升级返回 `work-in-progress` 并列出编号，用 `sop-board run abandon --run <编号>`、`sop-board distill abandon` 放弃后重试（已登记的结论保留）。
2. 配了共享库时，请维护者逐台核对正在运行的看板和未提交的运行，安排后由维护者用新版执行一次升级；其余机器更新 sop-board 后各自运行一次 `sop-board database upgrade`（库已是新格式，只整理本机状态），再重启看板。单机项目在使用者要求升级时直接执行 `sop-board database upgrade`。每个项目各运行一次。切回本机库后若仍是旧格式，单独升级该项目的本机业务库。
3. 把输出里 `local.notes` 转告使用者：升级前准备的沉淀已放弃，测试文件与 guard.json 原样保留，重新 `sop-board distill prepare` 后提交。
4. `config.yaml` 顶层还有 `adapter` 时（配置不合格），把整节移到 `environments.本机.adapter` 下。
5. `status --json` 的 `guard_index` 写着 version 须为 3 时，产品仓库的 `regression.yaml` 还是旧格式：把 `guards` 下每个键里的 `<文件>#` 去掉、只留场景编号，`version` 改为 3，作为未提交改动交开发者审核。格式见 [参考手册](https://github.com/AdolphKevin/sop-board/blob/main/docs/reference.md) §7。
6. 升级成功后用 `sop-board status --json` 核对记录可读，再用原命令继续。提交曾被拒绝时，从原运行目录重新提交。

## 跨机器验收

在这台机器上验收别人实现的功能时，实现者是别的操作者：`sop-board run submit --run <编号> --implemented-by <实现者的操作者>`（`run launch` 同名参数），记为独立验收。实现者由使用者在任务里说明；使用者说的是本机会话实现的，改用 `--implementer <会话编号>`；没说明就两个都不填，报告为独立性未声明。

## 状态怎么读

- 结论（Agent 的通过与失败、人工标注）各机器共用，不分分支与环境：状态取场景当前内容上最新的结论，看板与 `scenario show` 标出它的分支、环境与时间。报告时照实说明结论出自哪个分支、哪个环境；使用者只关心某个分支或环境时，用 `--branch <分支>`、`--env <环境>` 筛选（看板左栏「筛选」里的分支、环境同理）。
- 加入已有产品时，产品里有、本机还没有的入口与 `本机` 以外的环境（名称、说明、入口地址）预填进本机 config.yaml，`init --join` 输出 `prefilled_environments`；`本机` 的 adapter 由本机自己写。
- 受阻、跳过与未执行只影响产出它的机器和检出。别的机器上的，看板场景详情的“其他机器上的情况”里能看到，本机状态不变。

## 证据在别的机器上

看板与 `report --zip` 从产出机器的看板（需以 `--lan` 运行）读取证据。读不到时显示“证据在 <机器> 的机器上”，`report --zip` 的 `missing_evidence` 是缺少的条数：照实报告，请那台机器的使用者以 `--lan` 启动看板后再导出。
