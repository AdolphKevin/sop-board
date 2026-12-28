# 演示商城真实验证手册

## 1. 准备与就绪

看板守护进程按检出运行数据目录的 `env.py`：启动 `shop/server.py`，端口 = 基础端口 + `SOP_PORT_OFFSET`，SQLite 在 `SOP_ENV_LOG_DIR/shop.sqlite3`，就绪后输出 `APP_URL` 与 `WEB_URL`。

## 2. 入口

- **api**：用 curl 调用 `APP_URL` 下的 `/api/orders`、`/api/refunds`。测试订单用数据配方 `seed-order`，或 `POST /api/orders {id, paid, delivered_days_ago, ordered_days_ago}` 准备（只准备无关前置，不准备退款本身）。配方的 days 是签收距今天数，可选的 ordered_days 是下单距今天数，对应接口的 delivered_days_ago 与 ordered_days_ago。下单 20 天后签收且已签收 2 天的订单用 22 和 2，准备后用 GET /api/orders?id=订单号 核对。
- **web**：经看板浏览器（身份 merchant 或 merchant2）打开 `WEB_URL`。合成账号 merchant 的密码在环境变量 `DEMO_MERCHANT_PASSWORD`，merchant2（同一家店的第二个商家账号）的在 `DEMO_MERCHANT2_PASSWORD`；都是声明的测试账号，执行者用本轮持有的那个身份直接登录。

商家的登录会话是用演示密钥（环境变量 `DEMO_SESSION_SECRET`，缺省为固定值）签名的 cookie，不存数据库：商城进程重启后、换到别的检出后原 cookie 继续有效。登录 cookie 不带到期时间，浏览器进程结束后失效。`POST /logout` 清除 cookie；之后访问 `/orders` 跳转 `/login`。登录次数仍由看板 `identity record` 记录，重启不另记登录。

## 3. 观察与证据

核对用户在入口上看得到的结果：接口看状态码与响应正文，页面看显示的内容。证据：接口保存 `curl -i` 的原样响应（状态行、响应头与正文），页面用看板浏览器截图。

每个请求有一个请求编号：响应头 `X-Request-Id`，接口错误响应体的 `request_id`，商家订单页页脚的“请求编号”。失败时把看到的编号写进 finding；开发拿它到商城日志里查这一次请求（每个请求一行，带同一个编号；本机环境在 `SOP_ENV_LOG_DIR/shop.log`，演示测试环境打在启动它的终端里）。

## 4. 隔离与清理

每个检出一份 SQLite；订单编号带运行编号前缀避免冲突。清理只删除本轮创建的订单与退款。
