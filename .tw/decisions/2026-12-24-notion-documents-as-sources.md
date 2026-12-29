---
title: "业务 SOP 可以引用 Notion 里的需求文档：文档跟着迭代走，看板自己去取文字来比，上线后不再比"
scope: ["self:src/sop_board/notion.py", "self:src/sop_board/notion_pages.py", "self:src/sop_board/sources.py", "self:src/sop_board/quotes.py", "self:src/sop_board/authoring.py", "self:src/sop_board/cli.py", "self:src/sop_board/config.py", "self:src/sop_board/settings.py", "self:src/sop_board/store.py", "self:src/sop_board/redaction.py", "self:src/sop_board/assets/board.js", "self:src/sop_board/prompts/author-sop-sources.md", "self:src/sop_board/prompts/author-sop-sources-notion.md", "self:src/sop_board/skills/sop-board/references/author-sop.md", "self:docs/reference.md", "self:docs/sop/rules.yaml"]
source: ["使用者（2026-12-24）：“产品资料 为什么设计的只关联产品原型仓库？像一些团队可能使用 Figma 原型图+ Notion 记录 PRD 需求这种方式，flowboard 是不是就没办法支持？”", "使用者（2026-12-24）：“一个迭代可能对应多个 Notion 需求文档或者 PRD 文档；这些文档是跟着迭代走的”", "使用者（2026-12-24）：Notion 的接入直接复用 standing-agent 的接入方式，这是经过验证的", "使用者确认（2026-12-24）：按这个方向实现，本条与 docs/sop/rules.yaml 版本 6 的 RUL-08 一并确认", "使用者（2026-12-24）：“我觉得可以让 flowboard 保留当前的鉴权方式，加上一个 Notion 的个人令牌的方式。”"]
status: "accepted"
tags: ["资料", "Notion", "PRD", "需求文档", "OAuth", "令牌", "个人令牌", "只读权限", "迭代", "分支", "上线记录", "source diff", "source edit", "notion_pages", "确认记录", "引用原文", "Figma", "sources"]
related: ["decisions/2026-12-23-sop-source-tracking.md", "decisions/2026-12-23-sop-rules-quote-sources.md", "decisions/2026-12-09-standing-agent-confirmer-and-iteration-branch.md", "decisions/2026-11-12-shared-acceptance-records.md", "rules/sop-multiple-submissions.md", "lessons/2026-12-24-quoted-words-elsewhere-hide-a-change.md", "lessons/2026-12-24-prepared-version-counts-once.md", "lessons/2026-12-24-one-source-version-serves-many-rules.md"]
---
# 业务 SOP 可以引用 Notion 里的需求文档：文档跟着迭代走，看板自己去取文字来比，上线后不再比

## 背景

decisions/2026-12-23-sop-source-tracking.md 只支持放在一个 Git 仓库里的资料，因为第一个用它的项目这样放，git 又现成地给出每一版的文字。需求写在 Notion、原型画在 Figma 的团队用不了：没有进仓库的资料只算“只在本机”，不比较。

Notion 和那个仓库有两点不同。一个迭代对应一份或几份文档，不是整个项目共用一处；Notion 的接口只给现在的文字，不给历史。

服务于首要价值的第二件事：业务规则跟着对话更新。

## 决定

1. **连接只做一次，文档跟着业务 SOP 走**：设置页“产品资料”只管连接。用哪几份文档，编写时给出需求页的链接，它的 PRD 字段链接的方案一起读，写进这份 SOP 的确认记录。分支各用各的 SOP，也就各用各的文档，不另设迭代和文档的对应表。
2. **看板自己取文字**，不经会话：文字经过模型不能保证一字不差，没有会话时也没法比。取回来先清理再比，图片的临时链接、颜色、折叠这些每次会变或不影响意思的去掉。
3. **取到的各版存进业务记录库**（`notion_pages`，格式 14），按清理后文字的摘要编号。用共享库的团队，别人的电脑登记的是哪一版，这台也认得出；没有连接 Notion 的电脑也能照着比。
4. **怎么比、怎么提示和 Git 一样**（decisions/2026-12-23-sop-rules-quote-sources.md）。一条规则可以同时引用两边，哪一边单独改了都指出来，定了新口径两边一起写。
5. **上线后不再比**：随上线带上线、之后没再改的规则不再和 Notion 比，业务 SOP 页写明随哪次上线。规则一改，重新和最新的一版比。改过又改回以前上线过的说法，也是改了，照样比。Git 里的资料不受影响，它一直代表现在的产品。
6. **两种接法，每台电脑选一种**：
   - 个人令牌：使用者给自己建的，他能看的页面都读得到。研发对产品写的方案往往只有查看权限，用登录读不到，所以设置页先列这一种。到期（最长 1 年）或被删后换一个。
   - 登录，照 standing-agent：OAuth，普通成员就能建连接。它是一个机器人身份，只读得到登录时选中的页面，而选一个页面要有它的完整权限。看板和命令会同时跑，刷新令牌时用文件锁，拿到锁先看别的进程换过没有。

   个人令牌和连接的密钥在 config.yaml，登录得到的令牌在数据根目录的 notion-oauth.json，权限都是 600。个人令牌能做这个人能做的事，Notion 没有只读的选项，靠第 7 条管住写。
7. **看板自己从不写 Notion**。写进去的那句话须是使用者看过的：他回答要定的事时选的那句（decisions/2026-12-29-people-decide-three-kinds-of-things.md），或会话先给他看、他同意的那句；会话用 `sop-board source edit` 换那一段：原文要在页面里恰好出现一次，写之前存一份原文，写完重新读一次核对。
8. **取不到时照实说**：没有共享或账号打不开、在回收站、授权或令牌失效、没有读全，分别写明，按哪个时间取得的一版比；不说成规则引用的话没有了，也不说成没有变。原因只在本机给出。

确认记录里写 Notion 页面的链接，是“不写远端地址”的例外：打开要登录 Notion，同事也需要点得开。

## 备选

- 由会话的 Notion 连接取文字，再交给看板：见第 2 条。
- 用内部连接的令牌：要工作区所有者来建，页面仍要逐个共享给它。
- 按 Sprint、分支这些字段自动收文档：各团队的字段不同；decisions/2026-12-09-standing-agent-confirmer-and-iteration-branch.md 定过不自动去 Notion 发现新需求。
- 取到的文字存进本机 git，或放进代码仓库：前者同事的电脑认不出登记的是哪一版；后者多出一份 PRD 副本，会被当成正本去改，两个分支还会冲突。
- 上线后一直比：下个迭代的文档推翻了旧文档，旧文档没有人再改，提示只会越积越多。

## 后果

- 管不到的：图片里的字、评论里的结论、是谁改了哪一句、接入之前的旧版本。评论定下的口径要写进正文才算数。
- 用共享库的团队要一起升级到格式 14，先更新各台电脑上的 sop-board。
- 命令行的 `status` 取 Notion 的间隔是 15 秒，业务 SOP 页仍是 5 分钟：取一页不到一秒，运行 `status` 的人在等结果。Git 资料两处都仍是 5 分钟。
- 登录的回调只在看板所在的这台电脑上收，没有另做“粘贴回调地址”：设置页本来就只能在这台电脑上打开。
- 有的工作区只让所有者建个人令牌（Notion 的 Free 与 Business 缺省如此），那里的普通成员要找管理员开，或用登录。
- Figma 没有做：原型里没有可以逐字引用的口径时，记下链接和版本就够；要支持时另议。

## 放弃过的做法

- 只能用登录连接 Notion，不收个人令牌，理由是个人令牌限制不了权限
  放弃原因：真实需求的方案由产品写在单独的页面，研发只有查看权限，选不进连接，看板只读得到需求页。看板本来就不自己写 Notion，写进去的都是使用者看过的话，权限大不是不收的理由；使用者确认加上（2026-12-24）
  来源：本条第 6 点
  关键词：OAuth、共享给连接、完整权限、404

- 规则的原文和任何一次上线记录里的一样，就算带上线了
  放弃原因：改过又改回旧说法的规则是这个迭代新定的，这样判断会漏掉它。改为和最近一次上线、本分支最近一次上线或线上分支比（独立代码审查，2026-12-24）
  来源：本条第 5 点
  关键词：上线记录、改回旧口径、漏报
- 没有进仓库的资料（如文档平台）只算“只在本机”，不比较
  放弃原因：需求写在 Notion 的团队等于用不了；使用者提出（2026-12-24）
  来源：decisions/2026-12-23-sop-source-tracking.md 的“后果”
  关键词：文档平台、只在本机、Notion
