"""生成演示项目：app、lib 两个 Git 仓库（各有 origin 远端地址），可选登记为 sop-board 项目。

    python3 make_demo.py <目标目录>                        # 只生成仓库
    python3 make_demo.py <目标目录> --data <数据根目录>     # 另外 init 为项目 demo，并装好数据目录模板

线上口径演示项目可加 --origin-dir <远端目录> --origin-port <端口>，生成能经回环 HTTP 拉取的 origin。
再加 --with-docs，另生成资料仓库 docs：prd/ 下有部分退款的演示 PRD、口径清单 decisions.md 与无关的 other.md。它不登记进项目，
在设置页填成资料位置后使用。

库存演示项目（--with-stock）另生成第三个仓库 stock（库存服务，商城下单依赖它），app 多出场景文件 stock、
SOP stock.md 与守护索引，配置声明 shop、stock 两个服务（adapter.services）：

    python3 make_demo.py <目标目录> --with-stock --data <数据根目录>                         # 登记 app、lib、stock
    python3 make_demo.py <目标目录> --with-stock --reuse --shop-only --data <另一个数据根目录>  # 同一份仓库只登记 app、lib（只搭商城）

双机项目（多人共享验收记录的验收）：两台机器用同一份演示仓库的两个 clone、两个数据根目录和一个共享的 PostgreSQL。
机器 A 照常生成；机器 B 用 --clone-of 从 A 的仓库 clone（origin 保持演示地址，另有远端 peer 指向 A 的仓库，用来 pull），
并用 --project 与 --ports 换项目名和端口；--shared-database 往 config.yaml 写共享库的位置（密码可经设置接口保存到本机 config.yaml，或放 PGPASSFILE / ~/.pgpass）：

    SOP_BOARD_HOME=$HA python3 make_demo.py $TA --data $HA --shared-database 127.0.0.1:55432/sopboard/sopboard
    SOP_BOARD_HOME=$HB python3 make_demo.py $TB --clone-of $TA --project shop-b --ports 28300 --data $HB \
        --shared-database 127.0.0.1:55432/sopboard/sopboard

配置声明两个环境：“本机”由看板按检出拉起（adapter），test 指向测试者在终端启动的演示测试环境（端口 28480，
库存演示项目另有库存服务 28490），看板只用它的入口地址、不启停它。演示测试环境用同一份演示仓库另起、修好预埋缺陷：

    python3 test_env.py <目标目录>        # 前台运行，Ctrl-C 停止

只要环境“本机”的项目（单环境项目、只搭商城、双机项目里还没加入产品的机器 B）加 --local-only。

生成的 lib 带一个预埋缺陷：refundlib.can_apply 多放行一天，签收第 8 天仍可申请退款（打败 SHOP-R1-N01）。
提交只用一次性的作者变量，不改动仓库或全局的 git 配置。
"""
import argparse
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
STOCK = HERE / 'with-stock'
ORIGIN = 'https://example.invalid/demo-shop/{}.git'
AUTHOR = dict(GIT_AUTHOR_NAME='demo-shop', GIT_AUTHOR_EMAIL='demo-shop@example.invalid',
              GIT_COMMITTER_NAME='demo-shop', GIT_COMMITTER_EMAIL='demo-shop@example.invalid')
IGNORE = shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store')


def git(repo, *args):
    subprocess.run(['git', '-C', str(repo), *args], check=True, stdout=subprocess.DEVNULL, env=dict(os.environ, **AUTHOR))


def make_repo(name, target, with_stock=False):
    shutil.copytree(HERE / name, target, ignore=IGNORE)
    if name == 'docs':
        shutil.copy2(HERE / 'materials' / 'prd-partial-refund.md', target / 'prd')
    if name == 'app' and with_stock:
        # 库存演示项目：场景文件 stock、SOP stock.md、守护索引 regression.yaml，手册追加下单与库存一节。
        shutil.copytree(STOCK / 'app', target, ignore=IGNORE, dirs_exist_ok=True)
        manual = target / 'docs' / 'operations' / 'verification.md'
        manual.write_text(manual.read_text(encoding='utf-8') + (STOCK / 'verification-stock.md').read_text(encoding='utf-8'),
                          encoding='utf-8')
    git(target, 'init', '-q', '-b', 'main')
    git(target, 'remote', 'add', 'origin', ORIGIN.format(name))
    git(target, 'add', '-A')
    git(target, 'commit', '-q', '-m', f'演示项目 {name} 初始版本')


def clone_repo(name, source, target):
    """双机项目的机器 B：从机器 A 的仓库 clone；origin 改回演示地址（登记时核对的仓库身份），远端 peer 指向 A 的仓库。"""
    subprocess.run(['git', 'clone', '-q', str(source), str(target)], check=True, stdout=subprocess.DEVNULL)
    git(target, 'remote', 'rename', 'origin', 'peer')
    git(target, 'remote', 'add', 'origin', ORIGIN.format(name))


def publish_origin(name, repo, origin_dir, port):
    bare = origin_dir / 'demo-shop' / f'{name}.git'
    bare.mkdir(parents=True)
    git(bare, 'init', '-q', '--bare', '-b', 'main')
    hooks = bare / 'hooks'
    hooks.mkdir(exist_ok=True)
    post_update = hooks / 'post-update'
    post_update.write_text('#!/bin/sh\nexec git update-server-info\n', encoding='utf-8')
    post_update.chmod(0o755)
    git(bare, 'config', '--local', 'core.hooksPath', 'hooks')
    git(repo, 'remote', 'set-url', 'origin', f'http://127.0.0.1:{port}/demo-shop/{name}.git')
    git(repo, 'config', '--local', 'remote.origin.pushurl', str(bare))
    git(repo, 'push', '-q', 'origin', 'main')
    git(bare, 'update-server-info')


def install_templates(data, with_stock=False, *, ports=None, shared=None, registered_only=False, local_only=False):
    """把 data/ 模板装进项目数据目录：config.yaml 保留 init 写入的 repos 与 identities，其余取模板。
    ports 改环境“本机” adapter.ports 的基础端口（双机项目两边的环境同时运行时错开）；shared 写 shared_database；
    local_only 去掉环境 test，只声明“本机”。"""
    source = HERE / 'data'
    registered = (data / 'config.yaml').read_text(encoding='utf-8')
    template = (STOCK if with_stock else source) / 'config.yaml'
    lines = [line for line in template.read_text(encoding='utf-8').splitlines() if not line.startswith('#')]
    if local_only:
        start = lines.index('  test:')
        end = next(i for i in range(start + 1, len(lines)) if not lines[i].startswith('    '))
        del lines[start:end]
    body = '\n'.join(lines)
    if ports:
        body = body.replace('ports: [28080, 28090]', f'ports: [{ports}, {ports + 10}]').replace('ports: [28080]', f'ports: [{ports}]')
    if shared:
        body += '\n' + shared_block(shared)
    if not registered_only:
        (data / 'config.yaml').write_text(registered.rstrip('\n') + '\n' + body + '\n', encoding='utf-8')
    for name in ('env.py', 'worktree.py', 'seed.py', 'probe.py', 'state.py'):
        shutil.copy2(source / name, data / name)


def shared_block(value):
    """host:port/dbname/user → config.yaml 的 shared_database（不含密码）。"""
    try:
        location, dbname, user = value.split('/')
        host, port = location.rsplit(':', 1)
        port = int(port)
    except ValueError:
        sys.exit('--shared-database 写成 主机:端口/库名/用户名')
    return f'shared_database: {{host: "{host}", port: {port}, dbname: "{dbname}", user: "{user}"}}'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('target', help='新建的目标目录（须不存在或为空；--reuse 时为已生成的目录）')
    parser.add_argument('--with-pending', action='store_true', help='本机接入后在 SHOP-R1 中加入两条待审场景')
    parser.add_argument('--data', help='同时 init：sop-board 数据根目录（项目目录为 <根目录>/demo）')
    parser.add_argument('--sop-board', default='sop-board', help='调用 sop-board 的命令（缺省为 PATH 上的 sop-board）')
    parser.add_argument('--with-stock', action='store_true', help='库存演示项目：另生成 stock 仓库，配置声明 shop、stock 两个服务')
    parser.add_argument('--shop-only', action='store_true', help='与 --with-stock、--data 同用：只登记 app、lib（只搭商城），stock 为本机未搭建')
    parser.add_argument('--registered-only', action='store_true', help='只登记仓库并复制适配脚本，保留 init 的最小配置（须带 --data）')
    parser.add_argument('--reuse', action='store_true', help='目标目录已由本脚本生成：不再生成仓库，只登记并装模板')
    parser.add_argument('--clone-of', help='双机项目的机器 B：从这个目录下已生成的仓库 clone，而不是新生成')
    parser.add_argument('--origin-dir', help='新建可经 HTTP 拉取的 origin：保存裸仓库的目录（须带 --origin-port）')
    parser.add_argument('--origin-port', type=int, help='提供 origin 的回环 HTTP 端口（须带 --origin-dir）')
    parser.add_argument('--with-docs', action='store_true', help='另生成资料仓库 docs（PRD 与口径清单），不登记进项目（须带 --origin-dir）')
    parser.add_argument('--project', default='demo', help='登记的项目名（缺省 demo；双机项目的机器 B 用 shop-b）')
    parser.add_argument('--ports', type=int, help='环境“本机” adapter.ports 的基础端口（缺省 28080；同一台机器上两个项目的环境要同时运行时错开）')
    parser.add_argument('--local-only', action='store_true', help='只声明环境“本机”，不声明演示测试环境 test')
    parser.add_argument('--shared-database', help='写进 config.yaml 的共享库：主机:端口/库名/用户名（密码另经设置页保存，或放 PGPASSFILE / ~/.pgpass）')
    args = parser.parse_args()
    if (args.origin_dir is None) != (args.origin_port is None):
        parser.error('--origin-dir 与 --origin-port 须一起使用')
    if args.origin_port is not None:
        if args.clone_of or args.reuse:
            parser.error('--origin-dir 与 --origin-port 只用于新建，不能与 --clone-of 或 --reuse 同用')
        if not 1 <= args.origin_port <= 65535:
            parser.error('--origin-port 须为 1 到 65535 之间的端口')
    elif args.with_docs:
        parser.error('--with-docs 须带 --origin-dir 与 --origin-port')
    if args.with_pending and (not args.data or args.registered_only or args.shared_database):
        parser.error('--with-pending 要用 --data 完成本机接入')
    if args.shop_only and not (args.with_stock and args.data):
        sys.exit('--shop-only 须与 --with-stock、--data 同用')
    if args.registered_only and (not args.data or args.shared_database):
        sys.exit('--registered-only 须带 --data，不能与 --shared-database 同用')
    target = Path(args.target).expanduser().resolve()
    names = ['app', 'lib'] + (['stock'] if args.with_stock else [])
    generated = names + (['docs'] if args.with_docs else [])
    origin_dir = Path(args.origin_dir).expanduser().resolve() if args.origin_dir is not None else None
    if origin_dir is not None:
        for name in generated:
            bare = origin_dir / 'demo-shop' / f'{name}.git'
            if bare.exists() or bare.is_symlink():
                parser.error(f'演示远端已存在：{bare}')
    if args.reuse:
        missing = [name for name in names if not (target / name / '.git').exists()]
        if missing:
            sys.exit(f'--reuse 须指向已生成的目录，缺少仓库：{"、".join(missing)}')
        if args.with_stock and not (target / 'app' / 'docs' / 'sop' / 'stock.yaml').is_file():
            sys.exit('--reuse --with-stock 须指向用 --with-stock 生成的目录')
    else:
        if target.exists() and any(target.iterdir()):
            sys.exit(f'目标目录不为空：{target}')
        target.mkdir(parents=True, exist_ok=True)
        for name in generated:
            if args.clone_of:
                clone_repo(name, Path(args.clone_of).expanduser().resolve() / name, target / name)
            else:
                make_repo(name, target / name, args.with_stock)
                if origin_dir is not None:
                    publish_origin(name, target / name, origin_dir, args.origin_port)
    for name in generated:
        print(f'{name}：{target / name}' + ('（资料仓库，不登记进项目）' if name == 'docs' else ''), flush=True)
    if args.data:
        registered = ['app', 'lib'] if args.shop_only else names
        command = shlex.split(args.sop_board) + ['init', args.project, *(str(target / name) for name in registered), '--data', args.data]
        subprocess.run(command, check=True)
        data = Path(args.data).expanduser().resolve() / args.project
        install_templates(data, args.with_stock, ports=args.ports, shared=args.shared_database, registered_only=args.registered_only,
                          local_only=args.local_only)
        if not args.registered_only and not args.shared_database:
            # 模板装好后立即完成本机接入，后续新写的场景从待审开始。
            subprocess.run(shlex.split(args.sop_board) + ['status', args.project, '--data', args.data],
                           check=True, stdout=subprocess.DEVNULL)
        if args.with_pending:
            shop = target / 'app/docs/sop/shop.yaml'
            original = shop.read_text(encoding='utf-8')
            extra = (HERE / 'materials/refund-extra.yaml').read_text(encoding='utf-8')
            marker = '  - id: SHOP-R1\n'
            if original.count(marker) != 1 or 'SHOP-R1-P02' in original or 'SHOP-R1-P03' in original:
                parser.error('shop.yaml 的插入位置不明确或待审编号已存在')
            start = original.index(marker) + len(marker)
            end = original.find('\n  - id:', start)
            end = len(original) if end < 0 else end + 1
            shop.write_text(original[:end] + extra.split('    scenarios:\n', 1)[1] + original[end:], encoding='utf-8')
        print(f'项目 {args.project}：{data}（登记 {"、".join(registered)}）')
        if args.shared_database:
            print(f'下一步：运行 sop-board init {args.project} --data {args.data} 列出共享库里的产品，再用 --new 或 --join <ID> 绑定')
        print(f'下一步：运行 sop-board serve {args.project} --data {args.data} --lan，再运行 sop-board check --project {args.project} --data {args.data}')
        if not args.local_only and not args.registered_only:
            print(f'演示测试环境（环境 test）：另开终端运行 python3 {HERE / "test_env.py"} {target}')
    if origin_dir is not None:
        command = ['python3', '-m', 'http.server', str(args.origin_port), '--bind', '127.0.0.1', '--directory', str(origin_dir)]
        print(f'提供 origin：另开终端运行 {shlex.join(command)}')


if __name__ == '__main__':
    main()
