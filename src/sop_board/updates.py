"""更新提示：Agent 经 status 使用 Flow Board 时，顺带看安装来源上有没有新提交，有就给出更新建议，由 Agent 转告；不自动更新。

只对从 Git 安装的 sop-board 检查：所装的提交取自安装时写下的 direct_url.json，最新提交用 git ls-remote 向安装来源查同一分支
（与安装走同一套 Git 凭据和代理）。从本地目录安装、源码运行或安装时钉在某个提交上的，不检查。
查到的结果记在数据根目录的 update.json，一小时内的 status 直接用它；--version 当场查。
"""
from datetime import datetime, timezone
from importlib import metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

INTERVAL = 3600      # 一次检查的结果用多久
STATUS_TIMEOUT = 5   # status 里查的超时：连不上安装来源时不拖慢会话入口
CACHE = 'update.json'
COMMIT = re.compile(r'[0-9a-f]{7,40}')


def source():
    """所装的 Git 来源 {url, ref, commit}；不是从 Git 安装、或钉在某个提交上时为 None。"""
    try:
        direct = json.loads(metadata.distribution('sop-board').read_text('direct_url.json') or '{}')
    except (metadata.PackageNotFoundError, OSError, ValueError):
        return None
    vcs = direct.get('vcs_info') if isinstance(direct, dict) else None
    if not isinstance(vcs, dict) or vcs.get('vcs') != 'git' or not direct.get('url') or not vcs.get('commit_id'):
        return None
    ref = vcs.get('requested_revision') or 'HEAD'
    if COMMIT.fullmatch(ref):
        return None
    return dict(url=direct['url'], ref=ref, commit=vcs['commit_id'])


def latest(found, timeout):
    """安装来源上同一分支（或标签）现在的提交；查不到时抛 OSError 写明原因。"""
    try:
        done = subprocess.run(['git', 'ls-remote', '--quiet', found['url'], found['ref']], capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL, env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))
    except subprocess.TimeoutExpired as error:
        raise OSError(f'{timeout} 秒内没有连上安装来源') from error
    if done.returncode:
        raise OSError((done.stderr.strip().splitlines() or [f'git ls-remote 退出码 {done.returncode}'])[0])
    refs = {name: sha for sha, _, name in (line.partition('\t') for line in done.stdout.splitlines())}
    ref = found['ref']
    for name in (ref, f'refs/heads/{ref}', f'refs/tags/{ref}^{{}}', f'refs/tags/{ref}'):
        if name in refs:
            return refs[name]
    raise OSError(f'安装来源上没有 {ref}')


def read(root):
    try:
        value = json.loads((Path(root) / CACHE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def matches(record, found):
    """记录是不是对着现在所装的这一版查的；换装后旧记录作废。"""
    return (record.get('url'), record.get('ref'), record.get('installed')) == (found['url'], found['ref'], found['commit'])


def check(root, found, timeout):
    """向安装来源查一次，写进 update.json 并返回记录。查不到时记下原因，保留上次对同一版查到的最新提交。"""
    before = read(root)
    record = dict(url=found['url'], ref=found['ref'], installed=found['commit'],
                  checked_at=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    try:
        record['latest'] = latest(found, timeout)
    except OSError as error:
        record.update(latest=before.get('latest') if matches(before, found) else None, error=str(error))
    path = Path(root) / CACHE
    if path.parent.is_dir():
        temporary = path.with_name(f'.{CACHE}.{os.getpid()}')
        try:
            temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            temporary.replace(path)
        except OSError:
            temporary.unlink(missing_ok=True)
    return record


def changes_url(url, old, new):
    """GitHub 上两版之间的改动页；别的托管返回 None。"""
    found = re.fullmatch(r'https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?', url)
    return f'https://github.com/{found[1]}/{found[2]}/compare/{old[:12]}...{new[:12]}' if found else None


def upgrade_command(found):
    if (Path(sys.prefix) / 'uv-receipt.toml').is_file():
        return 'uv tool upgrade sop-board && sop-board skills install'
    pinned = '' if found['ref'] == 'HEAD' else '@' + found['ref']
    return f'"{sys.executable}" -m pip install --upgrade "git+{found["url"]}{pinned}" && sop-board skills install'


def advice(found, newest, checked_at, restart=None):
    """更新建议：所装与最新的提交、改动页、一行更新命令（看板在运行时连同重启）。"""
    command = upgrade_command(found) + (f' && {restart}' if restart else '')
    return dict(installed=found['commit'][:7], latest=newest[:7], checked_at=checked_at,
                changes=changes_url(found['url'], found['commit'], newest), command=command)


def notice(root, *, restart=None):
    """status 的更新建议：一小时内对现在所装的一版查过就用那次的结果，否则当场查一次。
    不是从 Git 安装、查不到或已是最新时为 None。"""
    found = source()
    if found is None:
        return None
    record = read(root)
    try:
        fresh = time.time() - datetime.fromisoformat(record['checked_at']).timestamp() < INTERVAL
    except (KeyError, TypeError, ValueError):
        fresh = False
    if not (fresh and matches(record, found)):
        record = check(root, found, STATUS_TIMEOUT)
    if not record.get('latest') or record['latest'] == found['commit']:
        return None
    return advice(found, record['latest'], record['checked_at'], restart)


def describe(root, timeout=10):
    """--version 的“更新”一行：当场向安装来源查一次。"""
    found = source()
    if found is None:
        return '更新：不是从 Git 安装（或安装时钉在某个提交上），不检查'
    record = check(root, found, timeout)
    if record.get('error') and not record.get('latest'):
        return f"更新：查不到安装来源上的最新提交（{record['error']}）"
    if record['latest'] == found['commit']:
        return '更新：已是最新' + (f"（这次没连上安装来源：{record['error']}）" if record.get('error') else '')
    item = advice(found, record['latest'], record['checked_at'])
    return (f"更新：有新版本 {item['latest']}" + (f"，改动见 {item['changes']}" if item['changes'] else '')
            + f"。想更新时运行 {item['command']}，再重启正在运行的看板（sop-board restart <项目>）；不更新也能照常使用")
