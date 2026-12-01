---
title: "环境由使用者声明与指定：只有“本机”由看板启停，其他环境只用入口地址；多个环境必须 --env，结果记环境"
scope: ["self:src/sop_board/config.py", "self:src/sop_board/gate.py", "self:src/sop_board/runs.py", "self:src/sop_board/probes.py", "self:src/sop_board/launcher.py", "self:src/sop_board/browsers.py", "self:src/sop_board/status.py", "self:src/sop_board/store.py", "self:src/sop_board/ledger.py", "self:src/sop_board/definitions.py", "self:src/sop_board/settings.py", "self:src/sop_board/server.py", "self:src/sop_board/envs.py", "self:src/sop_board/operate.py", "self:src/sop_board/relay.py"]
source: ["使用者决定（2026-12-01，已定决策 33）", "self:docs/reference.md"]
verified: {"self": {"commit": "92bca727ff1df44b5595334aa5675e5a783d5ee6", "date": "2026-12-01"}}
tags: ["环境", "--env", "本机", "env-required", "env-unknown", "env-no-local", "fixtures-env", "environments", "adapter", "格式 11", "预填", "绑定", "遮蔽", "env-not-local", "场景占用"]
related: ["decisions/2026-12-01-acceptance-environments.md", "decisions/2026-12-01-primary-value-environments-and-facts.md", "rules/adapter-services-contract.md", "rules/not-executed-vs-blocked.md"]
---
# 环境由使用者声明与指定：只有“本机”由看板启停，其他环境只用入口地址；多个环境必须 --env，结果记环境

契约在 docs/reference.md §2“环境”；改动时同步 reference、guide.md、标准、提示词与技能。

- **声明**：`config.yaml` 的 `environments` 是环境名 → 声明，至少一个。只有名为 `本机` 的环境声明 adapter（且必须声明），它由看板按检出拉起；其他环境必须写 `addresses`（入口的 `address_env` → 地址），可选 `credentials`（凭据变量 → 取值所在的环境变量）。顶层写 `adapter` 时配置不合格，问题写明移进 `environments.本机.adapter`；不读旧写法。不声明 `本机` 的项目没有 adapter，`env up|down|restart|status|stop|start` 返回 `env-no-local`。
- **选择**：`run prepare`、`run launch`（含工作台“AI 重跑”，CLI 经 `/local/launch` 把 `environment` 转给启动器）与 `browser open --headed` 用 `--env` 选环境。只声明一个时缺省用它；声明了多个而没给返回 `env-required`，名称未声明返回 `env-unknown`，两者都列出 `environments`，并在任何占用、拉起、登记、取身份或启动会话之前返回。`browser open --headed` 带不带 `--url` 都先选环境；带 `--url` 只打开这个地址，不拉起 adapter。
- **不归看板的环境**：选了 `本机` 以外环境的运行不拉起、停止、切换或重启任何环境，不比较代码快照，不占用本机环境，也不被本机环境的排队挡住，只按身份租约分开；入口探测按该环境的地址运行；`env stop|start` 先核对运行的环境再核对服务名，返回 `env-not-local`；带 `--run` 或 `SOP_BOARD_RUN` 的 `env up|down|restart` 同样返回 `env-not-local`，本机环境不动；选了 `本机` 的运行作用在运行记录里的检出上，不看请求所在的检出（没有运行上下文的手工命令照旧管理当前检出）；在外部运行里运行 `check` 不拉起本机；看板重启不给它记中断。
- **场景占用**：只在同一检出、同一环境里算（`taken_scenarios` 按运行的环境过滤）；别的环境的运行里有同一场景时照常准备，身份由整机租约裁决，`--wait` 排队。
- **注入与缺项**：非本机环境给探测、配方与会话构造变量时，先去掉继承的入口 `address_env` 与换了来源的凭据变量，再注入本环境的值（`Project.environment_inputs`）。探测缺地址或来源变量没有取值时不发请求、记不健康；配方缺凭据取值返回 `fixtures-env`。
- **运行的绑定**：一轮只有一份（入口地址与凭据来源变量名）。看板启动的在启动时固定（`attempts[0].settings`，`runs.launch_binding` 交给 `/local/run/acquire`），手动准备的由 `gate.acquire` 一次取定；探测与 `prepare.json` 用同一份，之后探测、配方、遮蔽（`runs.bound_sources`）与接续都读 `runs.binding_of`。读不出返回 `run-binding-invalid`，不退回当前配置；环境从配置里删了，已准备的运行照样接续或放弃。
- **遮蔽清单**：`Project.credential_names` 取入口 `credential_env`、身份 `account_env`、`fixtures.credential_env` 与各环境 `credentials` 的来源变量，带运行时加绑定的来源变量（`also`）；已保存的共享库密码总是遮蔽。结果文字、证据文件名与文本证据在产出机器上先遮蔽再登记；`browser do` 的输出、页面结构与故障文字、启动日志、报告与 zip 都用这份清单；转写进程读不出清单时不保存会话输出。
- **生成的命令**：准备命令用 `shlex.join`，`run.env` 的值 `shlex.quote`；环境名不以 `-` 开头（配置校验拒绝）。
- **记录**：运行所选的环境写进本机摘要（`local_work.result.environment`，准备时写入，本机状态格式不变）与业务记录 `work.environment`；Agent 结果的 `results.environment` 取运行的环境；人工标注的环境缺省取 `of_result` 的环境，可改选或留空。状态取最新结论不分环境，`environment` 是 `FILTER_FIELDS` 的一项；没有环境的标注只在不按环境筛选时参与推导。
- **配方**：`environments` 与 `fixtures.adhoc_environments` 写明可用环境，没写的只在 `本机` 可用；不可用返回 `fixtures-env`，不执行、不留痕。
- **共享**：环境名、`about` 与非本机环境的 `addresses` 发布到产品定义（`kind: environment`），入口定义带 `address_env`；加入产品时只预填本机还没有的非本机环境，地址只留补完后某个入口的 `address_env`，一个不剩的不预填。adapter、`credentials` 与本机地址不发布。
- **升级**：业务记录格式 10 → 11 给 `results`、`work` 加 `environment`，已有 Agent 结果与运行记为 `本机`；复核了 Agent 结果的人工标注随所复核的结果（同“标注缺省取所复核结果的环境”），没有关联结果的留空；不设“未记录环境”一类的特殊值。本机状态格式不变，由 `database upgrade` 的本机步骤（`store.tidy_local_state`，每台机器各运行一次，幂等）把升级前的本机运行摘要记为 `本机`；运行时不为升级前的数据留兜底。

## 依据
使用者 2026-12-01 决定（decisions/2026-12-01-acceptance-environments.md、decisions/2026-12-01-primary-value-environments-and-facts.md）；`本机` 固定名、升级时旧结果记为 `本机`、人工标注的环境与 `--env` 的拒绝规则由协调会话在决策 33 第三段开工时定下（2026-12-01）。运行的环境记在本机摘要而不是新列，是为了不提升本机状态格式（提升会让已有数据目录按 project-format 拒读、须重建）。
