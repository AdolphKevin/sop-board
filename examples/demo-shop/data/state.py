"""测试数据现状 orders：只读列出本检出演示 SQLite 里的订单与退款状态。

看板在数据目录运行本脚本（准备运行时，或 sop-board fixtures state），检出名在 SOP_CHECKOUT。
DEMO_SEED_TOKEN 模拟读库凭据；本脚本把它写进输出，用来核对看板写进 brief 与 state.jsonl 时会遮蔽凭据取值（真实命令不应输出凭据）。
"""
import os
from pathlib import Path
import sqlite3
import sys

path = Path.cwd() / 'env' / os.environ['SOP_CHECKOUT'] / 'shop.sqlite3'
if not path.is_file():
    sys.exit(f'演示 SQLite 不存在：{path}；先让看板为本检出拉起环境（sop-board env up）')
print(f"读库凭据 {os.environ.get('DEMO_SEED_TOKEN', '')}")
db = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
rows = db.execute('SELECT o.id, o.shop, o.paid, o.delivered_days_ago, o.ordered_days_ago, r.status FROM orders o '
                  'LEFT JOIN refunds r ON r.order_id = o.id ORDER BY o.id').fetchall()
print(f'订单 {len(rows)} 笔')
for order, shop, paid, days, ordered, refund in rows:
    placed = f'下单 {ordered} 天，' if ordered is not None else ''
    print(f'- {order}：店铺 {shop}，实付 {paid:.2f}，{placed}签收 {days} 天，{refund or "未退款"}')
