# Web 场景的操作细则

执行会话经 `sop-board browser do` 操作身份浏览器：每个身份是 ego 浏览器里一份资料上的任务空间，每次调用运行一段 ego 原生脚本（`page`、`task`、`board`、`console`），命令与输出见运行目录 prompt.md 的「Web 场景」，API 用 `ego-browser skill` 查。这里是遇到具体界面时的做法。

## 账号、真人与浏览器权限

- **声明的测试账号**（凭据在入口 `credential_env` 的变量里，含为验收注册的第三方账号与测试邮箱）：声明即授权。未登录时用凭据变量经 `page.fill` 登录（口令按 prompt.md「凭据」经标准输入传入），需要验证码时从声明的测试邮箱读取；每次登录或请求验证码之前先 `sop-board identity record --identity <身份> --kind login|code`，返回 `identity-limit` 时该身份的场景写 not-executed、cause: human。含口令的页面不加 `--shot`。
- **真人做的部分**：真实账号与未声明账号的登录、人机验证、只发到使用者本人设备的验证码，以及浏览器自己弹出的权限请求（本地网络访问、摄像头、通知等）。ego 遇到权限请求或人机验证时会把任务空间交给使用者，`browser do` 返回 `browser-user-control` 或输出带 `user_control`。登记待人处理（`attention add --kind 人机验证|账号登录|权限放行 …`），写明哪个身份、哪一页、要人做什么；等不到人时场景写 not-executed、cause: human。人在 ego 窗口里完成后运行 `sop-board browser release --identity <身份>`，看板取回控制，标签页与登录保留；重做被打断的那次调用。
- **权限按资料保存**：浏览器权限按 ego 资料 × 来源保存。同一份资料上允许过一次，之后用这份资料的身份（多个身份可以共用一份资料）都不再询问。
- **页面里的提示**：测试环境页面自己显示的提示（例如 localhost 自签名证书警告页上的“继续前往”）由执行者在页面上处理；ego 把它当作浏览器提示交给使用者时，按真人处理。
- 出现 “browser may not be secure” 立即停止，场景写 blocked、cause: environment，finding 照录原文。
- `browser close` 会结束只存在标签页里的登录，只在使用者要求时用。

## 界面层次

先确定目标在哪一层，再选目标写法。

| 类型 | 识别 | 处理 |
| --- | --- | --- |
| 页面内的 iframe | 页面结构里的 `iframe` 行，其下是 iframe 里的内容 | 直接按其中的引用操作；只看这个 iframe 用 `--region @<iframe 行的引用>`（或在脚本里 `page.snapshot({scope: "subtree", root: "@N"})`）。选择器先在顶层文档找可操作的匹配，顶层没有才找 iframe，所以多处都匹配时用引用 |
| 操作后出现的 iframe 弹窗 | 新出现的 `iframe` 行；可能同时有一个 0×0 的预加载副本 | 取新的页面结构，按可见、`src` 指向业务路径的那个操作；拿不准时用 `page.evaluate` 列出 iframe 的 `name`、`src` 与尺寸（见下文 Shopify） |
| 同一文档内的对话框 | 页面结构里的 `dialog` | 普通元素 |
| 新标签页 | 返回的 `tabs`，或脚本里 `await task.tabs()` | `board.use("<标签>")` 后操作（没有标签的先 `task.adopt`）；自己 `task.newPage()` 开的用完 `close()` |
| 浏览器原生对话框 | 返回的 `page.dialog` 写明对话框 | `page.acceptDialog([文字])` 或 `page.dismissDialog()` |
| 已知且与业务无关的遮挡（引导、Cookie 提示） | 产品备注写明 | 按备注关掉 |
| 人机验证、真人登录过期、权限请求 | 页面文字，或 `browser-user-control` | 按上节真人处理 |
| 未知遮挡 | 页面文字 | 停止动作，场景写 blocked，保留截图与页面结构 |

## 当前状态与必要导航

每次导航前，先看返回的页面结构与 `page.url`：

- 目标已就绪：复用现有页面、对话框、iframe 或标签页，不再点外层入口。
- 目标未就绪且状态已知：只做必要的导航，在同一段脚本里 `waitForSelector` 等到目标内容。
- 当前层次不明、定位多义或出现未知遮挡：停止动作，取页面结构与截图，按下文只读探测；不按旧引用连续点击，不擅自关闭弹窗来跑通。

地址与 iframe 的 `src` 只用于辅助识别，单页应用里它们可能滞后；以可见的业务内容为准。场景明确要求刷新、关闭重开或再次进入时照做，不为复用页面跳过受验证的步骤。

## 只读探测

没有产品源码、产品备注又没写到时，从真实页面取界面结构：

- 返回的 `tabs` 看标签页，`snapshot.text` 看完整页面结构（含 iframe），`--region @N` 看某个区域，`page.evaluate` 读页面上的事实并 `return`（例如列出 iframe：`return await page.evaluate(() => [...document.querySelectorAll('iframe')].map(f => ({name: f.name, src: f.src, w: f.offsetWidth, h: f.offsetHeight})))`，加 `--no-snapshot`）。
- 按钮、标题、占位文字的准确文案从页面结构里抄。
- 需要看到下一层界面时，只做场景已经写明且没有副作用的步骤（进入页面、打开列表或弹窗、选中查看）；发送、保存、接管、删除、支付这类控件与设置都不碰。
- 顺便记下加载态文字（如 “… is loading”）和出现时长，作为等待的依据。

探测得到的、以后每轮都用得上的事实（例如哪个页面在 iframe 里、哪个身份用哪个标签页），在一轮结束时提成产品备注，写明观察日期。

## 定位

- 用上一次调用返回的页面结构里的引用（`"@N"`）。页面变了之后取新的页面结构，旧引用不再用。
- 没有引用、或要在多次调用间稳定指向同一元素时，用 `"loc=role:<角色>[name='<名称>']"`、`"text=<文字>"`，再其次是测试标识或稳定的 CSS 选择器。文案与场景、测试账号的界面语言一致。
- 同一文字出现多处时用引用或限定区域，不靠“第一个”掩盖歧义，除非场景写的就是第一项。

## 步骤与断言

- 只断言用户看得见的结果：文字、状态、列表项、提示。地址变化不能代替页面内容，也不读前端状态或本地存储代替界面。
- `forbidden_effects` 逐项核对：没发生的事也要有页面结构、截图或只读查询作证据。
- 在脚本里等可观察的条件：`waitForURL`（导航）、`waitForSelector`（元素出现或消失、文字出现，`{state: "hidden"}` 等消失）、`waitForFunction`（应用状态）；`waitForTimeout` 只在场景要求停留时用。
- 保存、提交类动作之后，在同一段脚本里先等到成功提示、状态或列表变化，再按场景要求刷新或重新进入核对。点击返回、按钮恢复可点、HTTP 2xx 都不等于业务成功。
- 完成信号超时或结果不明确时保留现场并停止；不立刻刷新中止未完成的提交，也不再点一次碰运气。
- 很快消失的提示（toast）放在动作的同一段脚本里等到它，`return` 它的文字并加 `--shot`，或改为核对持久的结果（列表项、状态标签）。

## 副作用与重试

发送、保存、接管、支付这类动作只做一次。失败后不重试，按结果裁决或记受阻，由人决定恢复数据后重跑还是记失败。上一次运行的残留（草稿、已接管的状态）会改变起点，重跑前先核对起点。

## 禁止副作用的观察

按入口的业务语义核对禁止副作用，用入口声明的只读查询或接口观察；不能用“所有 POST 都是写入”或“所有 GET 都没有副作用”代替核对。

## Shopify

Shopify 项目常有多个入口（后台内嵌应用、店面主题扩展、结账扩展、合作伙伴后台），各自在配置的 `entries` 里声明，场景用 `verify` 引用。

- **后台内嵌应用**：应用内容在 `admin.shopify.com/store/<店铺>/apps/<应用>/…` 页面的 `iframe[name="app-iframe"]` 里。直接打开应用自己的域名会被重定向回后台，经后台进入。后台导航与应用路由不同步：App Bridge modal 关闭后 `app-iframe` 的路由可能仍停在上一页，地址栏也可能滞后，判断当前页面只看内容。后台外层界面由 Shopify 维护、会不经通知改版，定位尽量在应用 iframe 内进行。
- **App Bridge modal**：`shopify.modal.show(id)` 打开的全屏弹窗是独立的 iframe，不在 `app-iframe` 内，名称形如 `frame://<应用句柄>/modal/<uuid>`，`src` 是应用页面地址。页面上常同时有一个 0×0 的预加载副本：用上文的 `page.evaluate` 列出 iframe，按 `src` 路径与尺寸认出目标，再用 `--region` 取它的页面结构。
- **新标签页**：“查看店铺”、主题编辑器、`activateAppId` 深链会在新标签页打开，按返回的 `tabs` 用 `board.use("<标签>")` 换过去再核对。
- **本地网络访问**：后台内嵌应用加载本机前端（例如 `https://localhost:3000`）时，浏览器询问 admin.shopify.com 能否访问本地网络。ego 会把任务空间交给使用者，由人在 ego 窗口里允许一次（按资料保存），`browser release` 后重做。自签名的 localhost 证书：先用 `const p = await task.newPage(); await p.goto("https://localhost:<端口>")` 打开，页面上有“继续前往”时由执行者点击，再回到后台。
- **人机验证**：短时间内反复打开主题编辑器等页面会出现 “Your connection needs to be verified before you can proceed”。按真人处理（not-executed、cause: human，登记人机验证），不重试、不绕过。
- **账号**：项目声明的 Shopify 测试员工账号与测试邮箱由执行者用凭据变量登录、读验证码；真实账号（商家、合作伙伴、Google 登录）与只发到使用者本人设备的验证码由人在 ego 窗口里完成。
- **数据与副作用**：只在开发店铺操作；开测前核对页面地址里的店铺句柄与场景起点一致，不一致即受阻。订单、客户、metafield、webhook 这类副作用在界面上看不全，用入口声明的 Admin API 只读查询核对，凭证走环境变量。客户在线与离线、会话由 AI 还是人工处理，会改变同一按钮的文字与行为（例如 “Send” 与 “Send email”）：场景写明了哪一支就只走哪一支，遇到另一支即受阻。测试店铺里填了真实邮箱的客户，发消息会真的发邮件，按 `forbidden_effects` 核对对外发送。
- **回归限制**：守护只有单元、接口、组件三层，不经 ego 里由人登录的后台会话；依赖已登录 Shopify 后台的预期，守护写在接口或组件层，写不出时留给真实入口复核。
