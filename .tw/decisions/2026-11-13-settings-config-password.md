---
title: "看板设置页分节编辑唯一的 config.yaml，只在本机可用"
scope: ["self:src/sop_board/settings.py", "self:src/sop_board/config.py", "self:src/sop_board/pages.py", "self:src/sop_board/web.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/skills/sop-board/"]
source: ["使用者决定（2026-11-13，原已定决策 27）", "使用者返工要求（2026-11-13）", "使用者决定（2026-12-01，已定决策 33）"]
status: "accepted"
tags: ["已定决策 27", "设置页", "设置", "settings", "config.yaml", "config.yaml.prev", "分节保存", "settings-locked", "settings-stale", "settings-invalid", "local-only", "解析错误", "新项目上手", "环境"]
related: ["decisions/2026-11-13-shared-database-password-and-connect.md", "decisions/2026-11-12-shared-acceptance-records.md", "decisions/2026-12-01-primary-value-environments-and-facts.md"]
---
# 看板设置页分节编辑唯一的 config.yaml，只在本机可用

背景：新同事上手要手写约 40 行嵌套的 config.yaml，接入共享库还要手写 `~/.pgpass` 再跑 `init`；密码不能经会话，会话引导到一半只能停下来等人。

决定（使用者 2026-11-13）：

- **只在本机**：顶栏“设置”与设置接口只接受实际回环连接，内网不显示入口，访问返回 `local-only`。
- **唯一配置**：config.yaml 仍是唯一的配置文件，会话和使用者照旧可以直接编辑；设置页是它的另一个编辑入口，不另存一份。保存按标准格式重写（手写注释与排版不保留，页面写明），先写临时文件再换名，上一份留在 `config.yaml.prev`；看板随即重读，不用重启。
- **七节**：本机（操作者姓名、机器显示名、ego 版本、看板地址）、仓库与场景目录、验证入口、环境、前置数据、无头会话、共享库（decisions/2026-11-13-shared-database-password-and-connect.md）；每节标出问题数。添加仓库只填路径，origin 身份由看板读取后登记。验证入口一节列出声明的凭据变量名，只显示启动看板的环境里有没有它；凭据取值仍只经环境变量，设置页不保存。
- **逐节保存**：本节有问题就不写入，问题标在字段旁；别的节原有的问题不妨碍本节保存（新项目逐节填写），但保存不能让别的节出现新问题，例如删掉被引用的仓库（`settings-invalid`）。被场景 `verify` 引用的入口不能删除或改名：先加新入口，改好场景，再删旧的。
- **占用中不能改**（`settings-locked`，列出占用者）：本机 adapter 环境在运行时不能改“环境”和“仓库与场景目录”；有 prepared 的工作或运行中的启动时不能改“仓库与场景目录”和“共享库”；身份被运行或真人持有时不能删除它。其余随时可改，下一次准备运行或启动会话时生效。
- **不覆盖别处的修改**：载入时记下 config.yaml 的摘要，保存时文件已被会话或手工改过就返回 `settings-stale`，重新载入后再改。
- **本机快速定位**：config.yaml 无法解析时，本机设置页、`status` 与 `check` 给出解析器的原始错误（行、列与出错内容），内网只给问题类别。不做崩溃恢复，掉电造成的不一致由 `status`、`check` 指出并给出修法（使用者：本机工具以快速定位问题为先，不必严防死守）。
- **配置有问题时仍可查场景状态**（使用者确认，2026-12-08）：只要场景目录可读，`status` 就沿用工作台的状态推导，同时列出配置问题。准备运行仍须通过配置检查。
- **新项目**：`init <项目> <仓库…>` 之后就能 `serve`；配置不完整时本机工作台显示问题清单并链接设置页。会话仍可按 `guide` 直接写 config.yaml。
- 不做：在页面里编辑 adapter 脚本与场景文件、登记新项目。

## 备选
- 另存一份设置文件：会有两个配置来源。

## 后果
- 掉电后的连接与绑定不一致、残留临时文件由 `status`、`check` 指出，人工用设置页、`init` 或直接改配置修复；`config.yaml.prev` 是正常副本，不自动恢复或删除。

## 放弃过的做法
- open 的修复占用“仓库与场景目录”和“共享库”两节；共享库连不上时先按 unknown 占用，后改为只提示“无法确认修复 #N 是否结束”
  放弃原因：修复流程删除；离线时锁住会挡住正需要的连接与密码修改
  重新考虑的条件：看板重新管理修复
  来源：使用者确认（2026-11-13）；decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：修复占用、unknown、无法确认修复是否结束
- “环境适配”一节只编辑必填的 `adapter`
  放弃原因：环境由使用者声明，adapter 改为可选、属于声明它的环境；这一节改为“环境”
  重新考虑的条件：环境重新只有本机 adapter 一种
  来源：decisions/2026-12-01-primary-value-environments-and-facts.md
  关键词：环境适配、adapter 必填
- 验证入口一节选择项目验证技能（`skill`），本机一节显示浏览器运行时与安装命令，入口带录制开关与 spec 库
  放弃原因：项目验证技能删除，执行知识改为产品备注；身份浏览器换成 ego，Playwright 与规范库删除
  重新考虑的条件：重新依赖项目验证技能或 Playwright 浏览器
  来源：decisions/2026-11-23-board-operated-browser-and-product-notes.md；decisions/2026-11-26-ego-identity-browser.md
  关键词：skill 字段、项目验证技能、浏览器运行时、录制开关、spec 库
- 配置解析失败只返回异常类型
  放弃原因：本机工具要能快速定位错误；解析细节只留在本机
  重新考虑的条件：设置页开放给内网
  来源：使用者确认（2026-11-13）
  关键词：解析错误、行号、列号
