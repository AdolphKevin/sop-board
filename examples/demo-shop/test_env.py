"""演示测试环境：用已生成的演示仓库另起一份修好预埋缺陷的商城，由测试者在终端前台运行，不归看板启停。

    python3 test_env.py <make_demo.py 生成的目录>            # 商城在 28480
    python3 test_env.py <库存演示项目的目录>                  # 另起库存服务在 28490，商城经它下单

做法：把 <目录>/app、lib（库存演示项目另有 stock）的当前内容复制到 <目录>-test-env/，在副本里修好预埋缺陷
（lib 的 refundlib.can_apply 改为 <= APPLY_DAYS），然后在前台启动商城（与库存服务），商城的请求日志直接打在终端里。
Ctrl-C 停止。演示仓库本身不改；副本目录每次启动时重建，数据库也随之清空。同一副本目录同时只运行一个。

测试环境的商城用自己的会话签名密钥（每次启动随机生成）：本机商城的登录在这里不认，两个环境各登录一次。

动手之前先核对，任何一项不合格都只报告、不删除任何文件：副本目录与演示目录不能相同或互相包含；端口能绑定（没有任何服务占着）；
副本目录已存在时，须是本脚本建的副本（目录里有归属标记 .sop-board-test-env.json，记着演示目录）、归属与这次的演示目录一致，
且标记里记的进程都已退出（实例不在用）。脚本建副本时写这个标记，运行中把进程号写进去。

演示项目的 config.yaml 声明的环境 test 指向这里的地址（APP_URL、WEB_URL 为 http://127.0.0.1:28480）。
启动前在终端设置 DEMO_MERCHANT_PASSWORD、DEMO_MERCHANT2_PASSWORD，取值自定，与启动看板时一致。
商城继承这两个变量。缺少某个变量时商城照常启动，对应账号无法登录。
"""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

IGNORE = shutil.ignore_patterns('.git', '__pycache__', '*.pyc', '.DS_Store')
MARKER = '.sop-board-test-env.json'


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def overlapping(a, b):
    return a == b or a in b.parents or b in a.parents


def reusable(target, source):
    """副本目录可以重建时返回 None，否则返回拒绝的原因。只重建本脚本建的、归属这次演示目录、已经停止的副本。"""
    if not target.exists():
        return None
    if target.is_symlink() or not target.is_dir():
        return f'{target} 已存在且不是目录'
    try:
        marker = json.loads((target / MARKER).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return f'{target} 已存在，但不是 test_env.py 建的副本（没有归属标记 {MARKER}）'
    if not isinstance(marker, dict) or marker.get('source') != str(source):
        owner = marker.get('source') if isinstance(marker, dict) else None
        return f'{target} 是演示目录 {owner} 的副本，不是 {source} 的'
    running = [pid for pid in marker.get('pids') or [] if isinstance(pid, int) and alive(pid)]
    if running:
        return f'{target} 的演示测试环境还在运行（进程 ' + '、'.join(map(str, running)) + '）；先在它的终端 Ctrl-C 停止'
    return None


def write_marker(target, source, pids):
    (target / MARKER).write_text(json.dumps(dict(source=str(source), pids=pids), ensure_ascii=False) + '\n', encoding='utf-8')


def port_free(port):
    """端口能在 127.0.0.1 上绑定（没有任何服务占着，不论它应答什么）。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(('127.0.0.1', port))
        except OSError:
            return False
    return True


def answering(port):
    try:
        with urlopen(f'http://127.0.0.1:{port}/', timeout=1) as response:
            return response.status == 200
    except OSError:
        return False


def fix_defect(lib):
    """预埋缺陷是 can_apply 多放行一天；测试环境部署的是修好的版本。"""
    path = lib / 'refundlib' / '__init__.py'
    text = path.read_text(encoding='utf-8')
    fixed = re.sub(r'return days_since_delivery <= APPLY_DAYS \+ 1', 'return days_since_delivery <= APPLY_DAYS', text)
    if fixed == text and 'return days_since_delivery <= APPLY_DAYS\n' not in text:
        sys.exit(f'没有在 {path} 找到预埋缺陷的写法，无法生成修好的副本')
    path.write_text(fixed, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('source', help='make_demo.py 生成的目录（含 app、lib，库存演示项目另有 stock）')
    parser.add_argument('--port', type=int, default=28480, help='商城端口（缺省 28480）')
    parser.add_argument('--stock-port', type=int, default=28490, help='库存服务端口（缺省 28490，只用于库存演示项目）')
    parser.add_argument('--dir', help='副本目录（缺省 <目录>-test-env）')
    args = parser.parse_args()
    source = Path(args.source).expanduser().resolve()
    if not (source / 'app' / 'shop' / 'server.py').is_file() or not (source / 'lib' / 'refundlib').is_dir():
        sys.exit(f'{source} 不是 make_demo.py 生成的目录（缺少 app 或 lib）')
    target = Path(args.dir).expanduser().resolve() if args.dir else source.with_name(source.name + '-test-env')
    names = ['app', 'lib'] + (['stock'] if (source / 'stock' / 'stocksvc').is_dir() else [])
    # 先核对，再动文件：目录不重叠、端口没人用、已有副本归属匹配且已停止。
    if overlapping(target, source):
        sys.exit(f'副本目录 {target} 与演示目录 {source} 相同或互相包含；用 --dir 指定别的目录')
    for port in [args.port] + ([args.stock_port] if 'stock' in names else []):
        if not port_free(port):
            sys.exit(f'端口 {port} 已被占用；先停掉占用它的服务，或用 --port / --stock-port 换端口；没有删除任何文件')
    refused = reusable(target, source)
    if refused:
        sys.exit(refused + '；没有删除任何文件')
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    write_marker(target, source, [])
    for name in names:
        shutil.copytree(source / name, target / name, ignore=IGNORE)
    fix_defect(target / 'lib')
    children = []

    def stop(*_, code=0):
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
        sys.exit(code)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    shop = [sys.executable, str(target / 'app' / 'shop' / 'server.py'), '--port', str(args.port),
            '--db', str(target / 'shop.sqlite3'), '--lib', str(target / 'lib')]
    if 'stock' in names:
        children.append(subprocess.Popen([sys.executable, str(target / 'stock' / 'stocksvc' / 'server.py'),
                                          '--port', str(args.stock_port), '--db', str(target / 'stock.sqlite3')]))
        shop += ['--stock-url', f'http://127.0.0.1:{args.stock_port}']
    # 自己的会话签名密钥：本机商城签发的登录 cookie（同一主机、不同端口时浏览器会一并带来）在这里验不过。
    children.append(subprocess.Popen(shop, env=dict(os.environ, DEMO_SESSION_SECRET=secrets.token_hex(16))))
    write_marker(target, source, [os.getpid()] + [child.pid for child in children])
    deadline = time.time() + 20
    while not answering(args.port):
        if any(child.poll() is not None for child in children) or time.time() > deadline:
            print('演示测试环境没有启动起来', file=sys.stderr)
            stop(code=1)
        time.sleep(0.2)
    print(f'演示测试环境就绪：商城 http://127.0.0.1:{args.port}'
          + (f'，库存服务 http://127.0.0.1:{args.stock_port}' if 'stock' in names else '')
          + f'；副本 {target}（已修好预埋缺陷）；进程号 ' + '、'.join(str(c.pid) for c in children) + '。Ctrl-C 停止', flush=True)
    while all(child.poll() is None for child in children):
        time.sleep(0.5)
    print('演示测试环境有进程退出了，停止其余进程', file=sys.stderr)
    stop(code=1)


if __name__ == '__main__':
    main()
