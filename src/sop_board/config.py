"""项目：数据目录、config.yaml 校验、登记与按当前目录查找；以及本机操作者。

一个数据目录对应一个项目。旧格式的数据目录直接拒绝，不读取、不迁移。
"""
import json
import os
from pathlib import Path
import re
import subprocess
import threading
from urllib.parse import urlsplit

import yaml

from . import gitops
from .entries import argv_ok, validate_entries

FORMAT = 'sop-board-project-6'
HOME = Path(os.environ.get('SOP_BOARD_HOME', str(Path.home() / '.sop-board'))).expanduser()
TOP_FIELDS = {'repos', 'identities', 'scenarios', 'sources', 'notion', 'entries', 'environments', 'snapshot_exclude', 'fixtures', 'agents',
              'shared_database', 'scenario_timeout'}
LOCAL = '本机'   # 声明 adapter、由看板按检出拉起的环境，名称固定
ENVIRONMENT_FIELDS = {'about', 'adapter', 'addresses', 'credentials'}
# git 的分支名（git check-ref-format）：各段不以 . 开头、不以 .lock 结尾，不含 ..、@{、空白、控制字符与 ~ ^ : ? * [ \，不以 - 或 / 开头，不以 / 或 . 结尾。
BRANCH_NAME = re.compile(r'(?!-)(?!@\Z)(?!.*(?:\.\.|@\{|//|/\.|\.lock(?:/|\Z)))[^\s\x00-\x1f\x7f~^:?*\[\\/.][^\s\x00-\x1f\x7f~^:?*\[\\]*(?<![/.])')
ENVIRONMENT_NAME = re.compile(r'(?!-)[^\s/\\#?&=%"\'<>]{1,32}\Z')   # 不以 - 开头：命令行会把它当成选项
VARIABLE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*\Z')
SHARED_FIELDS = {'host', 'port', 'dbname', 'user', 'password'}
ADAPTER_FIELDS = {'env', 'worktree', 'cleanup', 'ports', 'port_step', 'ready_timeout', 'services', 'service_timeout'}
SERVICE_NAME = re.compile(r'[a-z][a-z0-9_-]{0,63}\Z')
AGENT_KINDS = ('default', 'run', 'distill', 'check')
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')


class ProjectNotFound(ValueError):
    """没有已登记的项目；调用方给出 init 指引。"""


class ProjectFormat(ValueError):
    """数据目录不是当前格式（例如 v9 工作区），不读取、不迁移。"""


def name_problem(name):
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}', name):
        return '项目名称须以字母或数字开头，只含字母、数字、点、下划线或连字符，最长 64 字符'
    return None


def origin_identity(raw):
    if '://' in raw:
        parsed = urlsplit(raw)
        if parsed.scheme not in ('https', 'http', 'ssh', 'git') or not parsed.hostname:
            raise ValueError('origin 必须是带仓库身份的远程地址')
        host, path = parsed.hostname, parsed.path.lstrip('/')
    else:
        match = re.fullmatch(r'(?:[^/@:]+@)?([^/:]+):(.+)', raw)
        if not match:
            raise ValueError('origin 必须是带仓库身份的远程地址')
        host, path = match.groups()
    path = path.rstrip('/').removesuffix('.git')
    if not path or any(part in ('', '.', '..') for part in path.split('/')):
        raise ValueError('origin 的仓库路径不合格')
    return host.lower() + '/' + path


def repository(path, data):
    """核对仓库根目录并返回规范化的 origin 身份。"""
    found = gitops.toplevel(path)
    if not found or found[0] != path:
        raise ValueError('不是 Git 工作树根目录')
    try:
        origin = gitops.text(path, 'remote', 'get-url', 'origin')
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError('没有可用的 origin') from error
    try:
        identity = origin_identity(origin)
    except ValueError as error:
        raise ValueError('origin 不能规范化：' + str(error)) from error
    if data.is_relative_to(path):
        raise ValueError('数据目录不能位于仓库内')
    return identity


def file_stamp(path):
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def repo_config_stamp(root):
    """记录 Git 本地配置的位置与版本，支持 .git 目录和指向工作树资料的 .git 文件。"""
    marker = root / '.git'
    git_dir = marker
    common = marker
    if marker.is_file():
        try:
            _, separator, pointer = marker.read_text(encoding='utf-8').strip().partition('gitdir: ')
            if separator and pointer:
                git_dir = common = root / pointer
                offset = git_dir / 'commondir'
                if offset.is_file():
                    common = git_dir / offset.read_text(encoding='utf-8').strip()
        except (OSError, UnicodeError, ValueError):
            pass
    return (git_dir, common, file_stamp(common / 'config'), file_stamp(git_dir / 'config.worktree'))


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = {}
        for key, value in node.value:
            if key.tag != 'tag:yaml.org,2002:str' or key.value in result:
                raise ValueError('配置字段须为不重复的文字')
            result[key.value] = self.construct_object(value, deep=True)
        return result


def strict_yaml(raw):
    for token in yaml.scan(raw):
        if isinstance(token, (yaml.tokens.AnchorToken, yaml.tokens.AliasToken, yaml.tokens.TagToken)):
            raise ValueError('不接受锚点、别名或显式标签')
    return yaml.load(raw, Loader=StrictLoader)


def relative_paths(value, field, repos, problem):
    """别名 → 仓内相对路径数组；返回别名 → Path 列表。"""
    result = {}
    if not isinstance(value, dict):
        problem(field, '须为仓库别名到仓内相对路径数组的对象')
        return result
    for alias, paths in value.items():
        name = f'{field}.{alias}'
        if alias not in repos:
            problem(name, '须为已声明的仓库别名')
            continue
        if not isinstance(paths, list):
            problem(name, '须为仓内相对路径数组')
            continue
        selected = []
        for item in paths:
            if (not isinstance(item, str) or not item.strip() or '\0' in item or Path(item).is_absolute()
                    or '..' in Path(item).parts or not Path(item).parts):
                problem(name, '须为非空仓内相对路径，不能含 .. 或等于仓库根目录')
            elif Path(item) not in selected:
                selected.append(Path(item))
        result[alias] = selected
    return result


def validate_sources(value, data, problem):
    """资料位置：业务 SOP 的资料放在哪个仓库、分支、目录。返回 {repo, branch, path, name, identity, problem}；写法不对时返回 None。

    repo 是资料仓库在本机的副本，不登记进 repos；name 是仓库名（取自 origin），确认记录与页面用它称呼资料仓库。
    副本现在用不了（目录不在了、不是 Git 仓库、没有 origin）写在 problem 里，不算配置不合格：资料只用来提示，不拦别的工作。"""
    if not isinstance(value, dict):
        problem('sources', '须为含 repo、branch 的对象（path 可选）；不用资料位置时删掉这一节')
        return None
    fine = True

    def wrong(field, message):
        nonlocal fine
        fine = False
        problem('sources.' + field, message)
    for field in value.keys() - {'repo', 'branch', 'path'}:
        wrong(field, '格式外字段')
    repo, branch, directory = value.get('repo'), value.get('branch'), value.get('path')
    if not isinstance(repo, str) or '\0' in repo or not (Path(repo).is_absolute() or repo.startswith('~/')):
        wrong('repo', '须为资料仓库在本机的绝对路径（可用 ~/ 开头）')
    if not isinstance(branch, str) or len(branch) > 200 or not BRANCH_NAME.fullmatch(branch):
        wrong('branch', '须为资料所在的分支名（如 main）：不含空白与 ~ ^ : ? * [ \\ 等 git 分支名不允许的写法')
    if directory is not None and (not isinstance(directory, str) or not directory.strip() or '\0' in directory
                                  or Path(directory).is_absolute() or '..' in Path(directory).parts or not Path(directory).parts):
        wrong('path', '须为不含 .. 的仓内相对目录；整个仓库都是资料时不写')
    if not fine:
        return None
    root = Path(repo).expanduser()
    place = dict(repo=root.resolve(), branch=branch, path=Path(directory).as_posix() if directory else '',
                 name=root.name, identity=None, problem=None, declared=root)
    try:
        place['identity'] = repository(place['repo'], data)
        place['name'] = place['identity'].rsplit('/', 1)[-1]
    except (OSError, ValueError) as error:
        place['problem'] = str(error)
    return place


def validate_notion(value, problem):
    """怎么连 Notion：业务 SOP 引用 Notion 需求文档时用。两种选一种，返回 {token, prd} 或 {client_id, client_secret, redirect_uri, prd}；
    写法不对时返回 None。登录得到的令牌不在这里，见 notion。"""
    from .notion import PRD, REDIRECT
    if not isinstance(value, dict):
        problem('notion', '须为含 token 的对象，或含 client_id、client_secret 的对象；不用 Notion 时删掉这一节')
        return None
    fine = True

    def wrong(field, message):
        nonlocal fine
        fine = False
        problem('notion.' + field, message)
    personal, login = 'token' in value, {'client_id', 'client_secret', 'redirect_uri'}
    for field in value.keys() - ({'token', 'prd'} if personal else {*login, 'prd'}):
        wrong(field, '个人令牌和登录只能选一种：用个人令牌时删掉这一项' if field in login else '格式外字段')
    for field, name in (('token', '你的个人令牌'),) if personal else (('client_id', '这个连接的 ID'), ('client_secret', '这个连接的密钥')):
        item = value.get(field)
        if not isinstance(item, str) or not re.fullmatch(r'[\x21-\x7e]{1,500}', item):
            wrong(field, f'填 Notion 里{name}：不含空白的一串字符')
    address = value.get('redirect_uri', REDIRECT)
    try:
        parts = urlsplit(address) if isinstance(address, str) else None
        local = parts and parts.scheme == 'http' and parts.hostname in ('localhost', '127.0.0.1', '::1') and parts.port and not parts.query and not parts.fragment
    except ValueError:
        local = False
    if not local:
        wrong('redirect_uri', f'须为这台电脑上带端口的地址，和 Notion 里登记的一字不差（缺省 {REDIRECT}）')
    prd = value.get('prd', PRD)
    if not isinstance(prd, str) or not prd.strip() or len(prd) > 100 or '\n' in prd:
        wrong('prd', '须为需求页里链接方案文档的字段名，一行文字')
    if not fine:
        return None
    return dict(token=value['token'], prd=prd.strip()) if personal else dict(
        client_id=value['client_id'], client_secret=value['client_secret'], redirect_uri=address, prd=prd.strip())


def validate_agents(value, problem):
    if not isinstance(value, dict):
        problem('agents', '须为工作类型到代理声明的对象')
        return {}
    result = {}
    for kind, item in value.items():
        field = f'agents.{kind}'
        if kind not in AGENT_KINDS:
            problem(field, '这一项已经不用，删掉它' if kind in ('merge', 'author', 'draft') else '工作类型应为 ' + '、'.join(AGENT_KINDS))
            continue
        if not isinstance(item, dict) or item.get('runner') not in ('codex', 'claude'):
            problem(field + '.runner', '应为 codex 或 claude')
            continue
        for extra in item.keys() - {'runner', 'model', 'effort', 'args'}:
            problem(f'{field}.{extra}', '格式外字段')
        if 'model' in item and (not isinstance(item['model'], str) or not item['model'].strip()):
            problem(field + '.model', '须为非空文字')
        if 'effort' in item and item['effort'] not in EFFORTS:
            problem(field + '.effort', '应为 ' + '、'.join(EFFORTS))
        if 'args' in item and (not isinstance(item['args'], list) or not all(isinstance(a, str) and a for a in item['args'])):
            problem(field + '.args', '须为非空文字数组')
        result[kind] = dict(item)
    return result


def validate_adapter(adapter, problem, prefix='environments.' + LOCAL + '.adapter'):
    if not isinstance(adapter, dict):
        problem(prefix, '须为对象')
        return {}
    for extra in adapter.keys() - ADAPTER_FIELDS:
        problem(prefix + '.' + extra, '格式外字段')
    if not argv_ok(adapter.get('env')):
        problem(prefix + '.env', '须为非空命令数组，不经过 shell')
    for field in ('worktree', 'cleanup'):
        if field in adapter and not argv_ok(adapter[field]):
            problem(prefix + '.' + field, '须为非空命令数组，不经过 shell')
    if ('worktree' in adapter) != ('cleanup' in adapter):
        problem(prefix + '.worktree', 'worktree 与 cleanup 须同时声明')
    ports = adapter.get('ports', [])
    if not isinstance(ports, list) or not all(type(x) is int and 1 <= x <= 65535 for x in ports) or len(set(ports)) != len(ports):
        problem(prefix + '.ports', '须为不重复的端口数组，端口范围 1–65535')
        ports = []
    step = adapter.get('port_step', 0)
    if type(step) is not int or step < 0 or step > 10000:
        problem(prefix + '.port_step', '须为 0～10000 的整数；0 表示各分支共用端口、轮流使用')
        step = 0
    timeout = adapter.get('ready_timeout', 180)
    if type(timeout) is not int or timeout <= 0:
        problem(prefix + '.ready_timeout', '须为正整数秒数')
        timeout = 180
    services = validate_services(adapter.get('services', {}), problem, prefix + '.services') if 'services' in adapter else {}
    service_timeout = adapter.get('service_timeout', 60)
    if type(service_timeout) is not int or not 1 <= service_timeout <= 3600:
        problem(prefix + '.service_timeout', '须为 1～3600 的整数秒数')
        service_timeout = 60
    return dict(adapter, ports=ports, port_step=step, ready_timeout=timeout, services=services, service_timeout=service_timeout)


def validate_services(value, problem, prefix):
    """adapter.services：服务名 → {about: 业务说明, stoppable: 是否可停（缺省 false）}，按声明顺序保留。"""
    if not isinstance(value, dict) or not value:
        problem(prefix, '须为服务名到 {about, stoppable} 的非空对象；没有服务时不写这一项')
        return {}
    result = {}
    for name, item in value.items():
        field = f'{prefix}.{name}'
        if not isinstance(name, str) or not SERVICE_NAME.fullmatch(name):
            problem(field, '服务名须以小写字母开头，只含小写字母、数字、下划线与连字符，最长 64')
            continue
        if not isinstance(item, dict):
            problem(field, '须为含 about 的对象')
            continue
        for extra in item.keys() - {'about', 'stoppable'}:
            problem(f'{field}.{extra}', '格式外字段')
        about = item.get('about')
        if not isinstance(about, str) or not about.strip() or '\n' in about or len(about) > 200:
            problem(field + '.about', '须为一行业务说明（最长 200 字），供执行会话把场景起点对应到服务')
            continue
        stoppable = item.get('stoppable', False)
        if type(stoppable) is not bool:
            problem(field + '.stoppable', '须为布尔值')
            continue
        result[name] = dict(about=about.strip(), stoppable=stoppable)
    return result


def credential_declarations(entries, fixtures):
    """入口、身份与前置数据声明的凭据变量名。"""
    found = set()
    for entry in (entries or {}).values():
        if not isinstance(entry, dict):
            continue
        if isinstance(entry.get('credential_env'), list):
            found.update(v for v in entry['credential_env'] if isinstance(v, str))
        for item in entry.get('identities') or [] if isinstance(entry.get('identities'), list) else []:
            if isinstance(item, dict) and isinstance(item.get('account_env'), str):
                found.add(item['account_env'])
    if isinstance(fixtures, dict) and isinstance(fixtures.get('credential_env'), list):
        found.update(v for v in fixtures['credential_env'] if isinstance(v, str))
    return found


def validate_environments(value, entries, fixtures, problem):
    """environments：环境名 → {about?, adapter?（只给“本机”）, addresses?（本机以外必填）, credentials?}。"""
    if not isinstance(value, dict) or not value:
        problem('environments', '须为环境名到环境声明的非空对象：看板拉起的本机环境写 environments.本机.adapter，'
                '已经部署好的环境写各入口地址（environments.<名称>.addresses）')
        return {}
    address_vars = {entry['address_env'] for entry in (entries or {}).values()
                    if isinstance(entry, dict) and isinstance(entry.get('address_env'), str)}
    credentials = credential_declarations(entries, fixtures)
    result = {}
    for name, item in value.items():
        field = f'environments.{name}'
        if not isinstance(name, str) or not ENVIRONMENT_NAME.fullmatch(name):
            problem(field, '环境名须为 1～32 字，不以 - 开头，不含空白、引号、尖括号与 / \\ # ? & = %')
            continue
        if not isinstance(item, dict):
            problem(field, '须为对象（about、adapter 或 addresses、credentials）')
            continue
        for extra in item.keys() - ENVIRONMENT_FIELDS:
            problem(f'{field}.{extra}', '格式外字段')
        about = item.get('about')
        if about is not None and (not isinstance(about, str) or not about.strip() or '\n' in about or len(about) > 200):
            problem(field + '.about', '须为一行业务说明（最长 200 字）')
            about = None
        declared = dict(name=name, about=about.strip() if isinstance(about, str) else None, local=name == LOCAL,
                        adapter={}, addresses={}, credentials={})
        if name == LOCAL:
            if 'adapter' not in item:
                problem(field + '.adapter', '环境“本机”由看板按分支拉起，须声明 adapter（至少 env）；已经部署好的环境换一个名称，写 addresses')
            else:
                declared['adapter'] = validate_adapter(item['adapter'], problem, field + '.adapter')
            for key in ('addresses', 'credentials'):
                if key in item:
                    problem(f'{field}.{key}', '只用于“本机”以外的环境：本机的入口地址取自 adapter 的就绪行，凭据取自启动看板的环境变量')
        else:
            if 'adapter' in item:
                problem(field + '.adapter', '只有名为“本机”的环境能声明 adapter（至多一个）；别的环境由使用者自己启停，只写入口地址 addresses')
            addresses = item.get('addresses')
            if not isinstance(addresses, dict) or not addresses:
                problem(field + '.addresses', '须为入口地址变量名到地址的非空对象；变量名取自入口的 address_env')
            else:
                for variable, address in addresses.items():
                    where = f'{field}.addresses.{variable}'
                    if not isinstance(variable, str) or variable not in address_vars:
                        problem(where, '须为某个入口的 address_env' + ('（已声明：' + '、'.join(sorted(address_vars)) + '）' if address_vars else ''))
                    elif not isinstance(address, str) or not address.strip() or '\n' in address or len(address) > 2000:
                        problem(where, '须为非空单行地址')
                    else:
                        declared['addresses'][variable] = address.strip()
            mapping = item.get('credentials', {})
            if not isinstance(mapping, dict):
                problem(field + '.credentials', '须为凭据变量名到取值所在环境变量名的对象')
            else:
                for variable, source in mapping.items():
                    where = f'{field}.credentials.{variable}'
                    if not isinstance(variable, str) or variable not in credentials:
                        problem(where, '须为入口 credential_env、身份 account_env 或 fixtures.credential_env 声明过的凭据变量名')
                    elif not isinstance(source, str) or not VARIABLE.fullmatch(source) or source.startswith('SOP_'):
                        problem(where, '须为环境变量名（不以 SOP_ 开头），取值只放在环境变量里')
                    else:
                        declared['credentials'][variable] = source
        result[name] = declared
    return result


def validate_shared(value, problem):
    """shared_database：{host, port（缺省 5432）, dbname, user}。password 可选；省略时由 libpq 使用 ~/.pgpass 或 PGPASSFILE。"""
    if not isinstance(value, dict):
        problem('shared_database', '须为含 host、port、dbname、user 的对象')
        return None
    for extra in value.keys() - SHARED_FIELDS:
        problem('shared_database.' + extra, '格式外字段')
    result = {}
    for field in ('host', 'dbname', 'user'):
        item = value.get(field)
        if not isinstance(item, str) or not item.strip() or len(item) > 255 or any(c.isspace() for c in item.strip()):
            problem('shared_database.' + field, '须为不含空白的非空文字')
        else:
            result[field] = item.strip()
    port = value.get('port', 5432)
    if type(port) is not int or not 1 <= port <= 65535:
        problem('shared_database.port', '须为 1–65535 的端口')
    else:
        result['port'] = port
    if 'password' in value:
        password = value['password']
        if not isinstance(password, str) or password == '':
            problem('shared_database.password', '须为非空文字')
            return None
        result['password'] = password
    return result if all(k in result for k in ('host', 'port', 'dbname', 'user')) and not (value.keys() - SHARED_FIELDS) else None


_machines = {}


def machine(root):
    """机器：数据根目录下的 machine.json，保存生成一次的随机标识和显示名（缺省“操作者@主机名”）。"""
    root = Path(root).expanduser().resolve()
    cached = _machines.get(root)
    if cached:
        return cached
    path = root / 'machine.json'
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        import socket
        import uuid
        host = socket.gethostname().removesuffix('.local') or 'localhost'
        value = dict(id=uuid.uuid4().hex, name=f'{operator() or os.environ.get("USER") or "unknown"}@{host}')
        root.mkdir(parents=True, exist_ok=True)
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                stream.write(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
        except FileExistsError:
            value = json.loads(path.read_text(encoding='utf-8'))
    except ValueError as error:
        raise ValueError(f'machine.json 无法解析：{path}') from error
    if not isinstance(value, dict) or not isinstance(value.get('id'), str) or not isinstance(value.get('name'), str):
        raise ValueError(f'machine.json 须含 id 与 name：{path}')
    _machines[root] = dict(id=value['id'], name=value['name'])
    return _machines[root]


def root_of(data_root=None):
    """项目数据目录的上级目录：--data 指定，缺省为 SOP_BOARD_HOME（~/.sop-board）。"""
    return Path(data_root).expanduser().resolve() if data_root else HOME.resolve()


def initialize(name, directories, data_root=None):
    """登记项目：核对全部仓库后才创建 <根目录>/<名称>，已存在的目录不覆盖。"""
    problem = name_problem(name)
    if problem:
        raise ValueError(problem)
    data = root_of(data_root) / name
    problems, repos, identities, seen = [], {}, {}, set()
    if data.exists():
        problems.append('数据目录已存在：' + str(data))
    for value in directories:
        try:
            path = Path(value).expanduser().resolve()
            identity = repository(path, data)
            if path in seen:
                raise ValueError('同一仓库不能重复声明')
            seen.add(path)
            base = re.sub('-+', '-', re.sub(r'[^a-z0-9-]+', '-', path.name.lower())).strip('-')
            if not re.match('[a-z]', base):
                base = 'r-' + base
            alias, sequence = base, 2
            while alias in repos:
                alias, sequence = f'{base}-{sequence}', sequence + 1
            repos[alias], identities[alias] = str(path), identity
        except (OSError, ValueError) as error:
            problems.append(f'{value}：{error}')
    if not repos and not problems:
        problems.append('至少声明一个仓库')
    if problems:
        raise ValueError('\n'.join(problems))
    data.mkdir(parents=True, exist_ok=False)
    (data / 'project.json').write_text(json.dumps(dict(format=FORMAT, name=name), ensure_ascii=False) + '\n', encoding='utf-8')
    (data / 'config.yaml').write_text(yaml.safe_dump(dict(repos=repos, identities=identities), allow_unicode=True, sort_keys=False),
                                      encoding='utf-8')
    return data, identities


def registered_projects(data_root=None):
    """根目录下全部当前格式的项目数据目录。"""
    result = []
    for marker in sorted(root_of(data_root).glob('*/project.json')):
        try:
            value = json.loads(marker.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(value, dict) and value.get('format') == FORMAT:
            result.append(marker.parent)
    return result


def configured_repos(data):
    """不做完整校验，只读出 repos 的绝对路径，用于按当前目录查找项目。"""
    try:
        values = strict_yaml((data / 'config.yaml').read_text(encoding='utf-8')).get('repos')
    except (OSError, ValueError, AttributeError, yaml.YAMLError, RecursionError):
        return {}
    if not isinstance(values, dict):
        return {}
    return {alias: Path(value).expanduser().resolve() for alias, value in values.items()
            if isinstance(alias, str) and isinstance(value, str) and (Path(value).is_absolute() or value.startswith('~/'))}


def locate(cwd=None, data_root=None):
    """按当前目录找到唯一项目的数据目录：位于某个项目的数据目录内（如运行目录）时用该项目，
    否则按所在仓库（含其 worktree）查找。"""
    here = Path(cwd or Path.cwd()).resolve()
    for data in registered_projects(data_root):
        if here == data.resolve() or here.is_relative_to(data.resolve()):
            return data
    found = gitops.toplevel(here)
    if not found:
        raise ProjectNotFound('当前目录不在 Git 仓库中；用 --project <名称> 或 --data <目录> 指定项目')
    top, common = found
    matches = []
    for data in registered_projects(data_root):
        for path in configured_repos(data).values():
            if path == top or gitops.common_dir(path) == common:
                matches.append(data)
                break
    if not matches:
        raise ProjectNotFound('当前仓库没有登记的项目；用 sop-board init <名称> <仓库目录>... 登记')
    if len(matches) > 1:
        raise ValueError('当前仓库属于多个项目：' + '、'.join(p.name for p in matches) + '；用项目名称指定')
    return matches[0]


def resolve_data(project=None, data_root=None, cwd=None):
    """项目数据目录：<根目录>/<名称>；未给名称时按当前目录所在仓库查找。"""
    if project:
        problem = name_problem(project)
        if problem:
            raise ValueError(problem)
        return root_of(data_root) / project
    return locate(cwd, data_root)


class Project:
    """项目配置。problems 为空表示配置合格；不合格时仍可读取已能确定的部分。"""

    def __init__(self, data, *, database_only=False):
        self.data = Path(data).expanduser().resolve()
        marker = self.data / 'project.json'
        try:
            registered = json.loads(marker.read_text(encoding='utf-8'))
        except FileNotFoundError as error:
            if (self.data / 'workspace.json').exists() or (self.data / 'workspace.sqlite3').exists():
                raise ProjectFormat('这是 v9 工作区数据目录，不读取也不迁移；用 sop-board init 新建项目') from error
            raise ProjectNotFound('项目不存在：' + str(self.data)) from error
        except ValueError as error:
            raise ProjectFormat('project.json 无法解析：' + str(marker)) from error
        if not isinstance(registered, dict) or registered.get('format') != FORMAT or name_problem(registered.get('name')):
            raise ProjectFormat('数据目录不是当前格式（' + FORMAT + '）；用 sop-board init 新建项目')
        self.name = registered['name']
        self.marker = marker
        self.config_path = self.data / 'config.yaml'
        self._publish = threading.Lock()
        if database_only:
            self.__dict__.update(self.read(database_only=True))
            self.update_saved_secrets()
        else:
            self.reload()

    def binding(self):
        """project.json 里绑定的产品 {id, name}；没有绑定时返回 None。每次现读，看板进程也能看到 init 写入的绑定。"""
        try:
            value = json.loads(self.marker.read_text(encoding='utf-8')).get('product')
        except (OSError, ValueError, AttributeError):
            return None
        if isinstance(value, dict) and isinstance(value.get('id'), str) and value['id']:
            return dict(id=value['id'], name=value.get('name') or value['id'])
        return None

    def bind(self, product):
        """把产品绑定写进本机 project.json（改绑时覆盖）；不写产品仓库。"""
        value = json.loads(self.marker.read_text(encoding='utf-8'))
        value['product'] = dict(id=product['id'], name=product['name'])
        temporary = self.marker.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        os.replace(temporary, self.marker)

    def reload(self):
        """重新读取 config.yaml：先在局部算出全部字段，再一次换上。

        守护进程的多个请求线程共用这个对象并会同时调用 reload（两个检出同时 run prepare 时各自 env up）。
        边清空边填写会让并发的另一次读取看到半成品：仓库被当成重复声明、场景仓库别名“未声明”、共享库位置暂时为空。
        """
        values = self.read()
        with self._publish:
            self.__dict__.update(values)
            self.update_saved_secrets()

    def update_saved_secrets(self):
        from .notion import grants_path
        from .redaction import saved_secrets, token_file
        saved_secrets(self.config_path, self._saved_secrets)
        token_file(grants_path(self))

    def recovery_notices(self):
        """只提示遗留文件，不自动恢复或删除；上一份副本本身是正常保存产物。"""
        result = []
        previous = self.config_path.with_name('config.yaml.prev')
        if previous.exists():
            result.append(dict(field=previous.name, problem='保留了上一份配置；这是正常保存的副本。需要恢复时先核对内容，再直接修改 config.yaml 或经设置接口保存；确认不需要后可自行删除副本'))
        paths = {self.marker.with_suffix('.json.tmp')}
        for pattern in ('.config.yaml-*', '.config.yaml.prev-*', '.project.json-*'):
            paths.update(self.data.glob(pattern))
        for path in sorted(paths):
            if path.exists():
                result.append(dict(field=path.name, problem='发现未完成替换的临时文件；核对 config.yaml、project.json 与产品绑定，使用设置接口或 init --join/--new 修正；确认后可自行删除此临时文件，不要直接覆盖现有配置'))
        return result

    def read(self, candidate=None, *, database_only=False):
        """读取并校验 config.yaml，返回全部配置字段；不修改本对象。"""
        repos, identities, entries, adapter, environments = {}, {}, {}, {}, {}
        snapshot_exclude, fixtures, agents = {}, None, {}
        shared, shared_invalid = None, False
        secrets = []
        scenario_repo, scenario_path, online_branch, sources, notion = None, None, None, None, None
        scenario_timeout = 900
        problems = []
        repo_config_stamps = {}

        def values():
            return dict(repos=repos, identities=identities, entries=entries, adapter=adapter, environments=environments,
                        snapshot_exclude=snapshot_exclude,
                        fixtures=fixtures, agents=agents, shared=shared, shared_invalid=shared_invalid, _saved_secrets=secrets,
                        scenario_repo=scenario_repo, scenario_path=scenario_path, online_branch=online_branch, sources=sources, notion=notion,
                        scenario_timeout=scenario_timeout, problems=problems, repo_config_stamps=repo_config_stamps)

        def problem(field, message):
            problems.append(dict(field=field, problem=message))
        try:
            config = strict_yaml(self.config_path.read_text(encoding='utf-8')) if candidate is None else candidate
            for section, field in (('shared_database', 'password'), ('notion', 'client_secret'), ('notion', 'token')):
                if isinstance(config, dict) and isinstance(config.get(section), dict) and field in config[section]:
                    secrets.append(config[section][field])
            if secrets and candidate is None and not database_only:
                self.config_path.chmod(0o600)
            if not isinstance(config, dict):
                raise ValueError('配置应为对象')
        except FileNotFoundError:
            problem('config.yaml', '尚未搭建：配置文件不存在')
            return values()
        except (OSError, ValueError, TypeError, yaml.YAMLError, RecursionError) as error:
            if database_only:
                shared_invalid = True
                problem('shared_database', '无法从 config.yaml 确定业务库，请先修正文件格式')
                return values()
            problem('config.yaml', '配置无法读取或格式不合格：' + str(error))
            return values()
        for field in config.keys() - TOP_FIELDS:
            problem(field, '项目验证技能已取消：删除这一行，写给执行者的内容改记为产品备注（sop-board note add）'
                    if field == 'skill' else
                    'adapter 已移进环境“本机”：把整节缩进到 environments: {本机: {adapter: …}} 下；'
                    '已经部署好的环境另起名称，写入口地址 environments.<名称>.addresses'
                    if field == 'adapter' else '格式外字段')
        if 'shared_database' in config:
            shared = validate_shared(config['shared_database'], problem)
            shared_invalid = shared is None
        if database_only:
            return values()
        if 'shared_database' not in config and self.binding():
            problem('project.product', 'project.json 有产品绑定，但 config.yaml 没有 shared_database；要继续共享请在设置接口重新接入或直接补回连接，再用 init --join/--new 选择产品；要回到本机库请用设置接口断开，或直接删除 project.json 的 product')
        declared = config.get('repos')
        if not isinstance(declared, dict) or not declared:
            problem('repos', '至少声明一个仓库')
            declared = {}
        for alias, value in declared.items():
            if not isinstance(alias, str) or not re.fullmatch('[a-z][a-z0-9-]*', alias):
                problem('repos', '仓库别名只能使用小写字母、数字与连字符，且以字母开头')
                continue
            if not isinstance(value, str) or not (Path(value).is_absolute() or value.startswith('~/')):
                problem('repos.' + alias, '仓库路径须为绝对路径（可用 ~/ 开头）')
                continue
            try:
                declared_path = Path(value).expanduser()
                repo_config_stamps[declared_path] = repo_config_stamp(declared_path)
                path = declared_path.resolve()
                identity = repository(path, self.data)
                if path in repos.values():
                    raise ValueError('同一仓库不能重复声明')
                repos[alias], identities[alias] = path, identity
            except (OSError, ValueError) as error:
                problem('repos.' + alias, str(error))
        registered = config.get('identities')
        if not isinstance(registered, dict):
            problem('identities', '须为 别名 → 登记时规范化的 origin 身份（init 写入）')
            registered = {}
        for alias in registered.keys() - declared.keys():
            problem('identities.' + str(alias), '没有对应的仓库')
        for alias, identity in identities.items():
            if alias not in registered:
                problem('identities.' + alias, '缺少登记的 origin 身份')
            elif registered[alias] != identity:
                problem('identities.' + alias, f'仓库的 origin 身份 {identity} 与登记的 {registered[alias]} 不一致')
        location = config.get('scenarios')
        if not isinstance(location, dict):
            problem('scenarios', '须为含 repo、path 的对象')
        else:
            for field in location.keys() - {'repo', 'path', 'online_branch'}:
                problem('scenarios.' + field, '格式外字段')
            # 线上分支：线上口径取自场景仓库的这个分支（与线上代码在同一个提交里的业务 SOP 与场景）；不写时没有线上口径。
            if 'online_branch' in location:
                value = location['online_branch']
                if not isinstance(value, str) or len(value) > 200 or not BRANCH_NAME.fullmatch(value):
                    problem('scenarios.online_branch', '须为场景仓库里线上代码所在的分支名（如 main）：不含空白与 ~ ^ : ? * [ \\ 等 git 分支名不允许的写法')
                else:
                    online_branch = value
            alias, relative = location.get('repo'), location.get('path')
            if not isinstance(alias, str) or alias not in repos:
                problem('scenarios.repo', '须为已声明的仓库别名')
            elif (not isinstance(relative, str) or not relative.strip() or Path(relative).is_absolute()
                    or '..' in Path(relative).parts or not Path(relative).parts):
                problem('scenarios.path', '须为不含 .. 的仓内相对目录，不能等于仓库根目录')
            else:
                scenario_repo, scenario_path = alias, Path(relative)
        if 'sources' in config:
            sources = validate_sources(config['sources'], self.data, problem)
            if sources:
                repo_config_stamps[sources['declared']] = repo_config_stamp(sources['declared'])
        if 'notion' in config:
            notion = validate_notion(config['notion'], problem)
        snapshot_exclude = relative_paths(config.get('snapshot_exclude', {}), 'snapshot_exclude', repos, problem)
        raw_entries = config.get('entries', {})
        problems.extend(validate_entries(raw_entries))
        entries = raw_entries if isinstance(raw_entries, dict) else {}
        if 'agents' in config:
            agents = validate_agents(config['agents'], problem)
        if 'fixtures' in config:
            from .ledger import validate_fixtures
            fixtures = validate_fixtures(config['fixtures'], problem, entries)
        limit = config.get('scenario_timeout', scenario_timeout)
        if type(limit) is not int or not 1 <= limit <= 86400:
            problem('scenario_timeout', '须为 1～86400 的整数秒')
        else:
            scenario_timeout = limit
        if 'environments' in config:
            environments = validate_environments(config['environments'], entries, config.get('fixtures'), problem)
        elif 'adapter' not in config:
            problem('environments', '须声明至少一个环境：看板拉起的本机环境写 environments.本机.adapter，'
                    '已经部署好的环境写各入口地址（environments.<名称>.addresses）')
        adapter = environments[LOCAL]['adapter'] if LOCAL in environments else {}
        if fixtures:
            from .ledger import validate_fixture_environments
            validate_fixture_environments(fixtures, environments, problem)
        return values()

    @property
    def configured(self):
        return not self.problems

    # ---- 环境 ----

    @property
    def local(self):
        """声明了 adapter 的环境“本机”；没有声明时为 None。"""
        return self.environments.get(LOCAL)

    def public_environments(self):
        return [dict(name=e['name'], about=e['about'], local=e['local']) for e in self.environments.values()]

    def choose_environment(self, name=None):
        """--env 的取值 → 环境声明。只声明一个环境时缺省用它；多个而没给返回 env-required；未声明返回 env-unknown。"""
        from .errors import APIError
        listed = self.public_environments()
        names = '、'.join(item['name'] for item in listed) or '（没有声明环境）'
        if name is None or (isinstance(name, str) and not name.strip()):
            if len(self.environments) == 1:
                return next(iter(self.environments.values()))
            raise APIError(422, 'env-required', [dict(field='env', problem=(
                f'项目声明了多个环境，须用 --env <名称> 指定在哪个环境验收；可选：{names}。'
                '使用者没说用哪个时，接着用这个分支上次验收的环境（status --json 的 latest），发起后告诉他；从没验过才问一次'))], environments=listed)
        if name not in self.environments:
            raise APIError(422, 'env-unknown', [dict(field='env', problem=f'环境 {name} 没有在 config.yaml 的 environments 里声明；可选：{names}')],
                           environments=listed)
        return self.environments[name]

    def require_local(self, what='env 命令'):
        from .errors import APIError
        if self.local is None:
            raise APIError(409, 'env-no-local', [dict(field='environment', problem=(
                f'项目没有声明环境“本机”（adapter）：看板不启停任何环境，{what} 不可用；其他环境的启停归环境自己'))])
        return self.local

    def address_names(self):
        """各入口的地址变量名（address_env）。"""
        return {entry['address_env'] for entry in (self.entries or {}).values()
                if isinstance(entry, dict) and isinstance(entry.get('address_env'), str)}

    def environment_inputs(self, environment, base):
        """本机以外的环境：从 base（继承的进程变量）去掉各入口的地址变量与本环境换了来源的凭据变量，
        再注入本环境的入口地址与按 credentials 换过来源的凭据（只取进程里有的值），另一个环境的地址与账号不会带进来。

        environment 是 {name, addresses, credentials}：环境声明，或运行准备时固定的绑定。"""
        dropped = self.address_names() | set(environment['addresses']) | set(environment['credentials'])
        values = {key: value for key, value in base.items() if key not in dropped}
        values.update(environment['addresses'])
        for variable, source in environment['credentials'].items():
            if os.environ.get(source):
                values[variable] = os.environ[source]
        values['SOP_ENVIRONMENT'] = environment['name']
        return values

    @staticmethod
    def missing_credentials(environment, names):
        """names 里在本环境换了来源、而来源变量没有取值的凭据变量：{变量: 来源变量}。"""
        return {name: environment['credentials'][name] for name in sorted(names)
                if name in environment['credentials'] and not os.environ.get(environment['credentials'][name])}

    def entry_credentials(self, entry):
        """一个入口要用的凭据变量：credential_env 与各身份的 account_env。"""
        names = set(entry.get('credential_env') or []) if isinstance(entry.get('credential_env'), list) else set()
        for item in entry.get('identities') or [] if isinstance(entry.get('identities'), list) else []:
            if isinstance(item, dict) and isinstance(item.get('account_env'), str):
                names.add(item['account_env'])
        return names

    def credential_names(self, also=()):
        """遮蔽清单：配置校验器认得的凭据变量名（入口 credential_env、身份 account_env、fixtures.credential_env），
        加上各环境 credentials 指向的来源变量；also 是运行准备时固定的来源变量（设置改过之后仍要遮蔽）。
        输出、日志、结果、证据与报告都按这份清单遮蔽取值。"""
        found = {name for name in credential_declarations(self.entries, self.fixtures) if VARIABLE.fullmatch(name)}
        for environment in self.environments.values():
            found.update(environment['credentials'].values())
        found.update(name for name in also if isinstance(name, str) and VARIABLE.fullmatch(name))
        return found

    def credential_values(self, extra=None, also=()):
        """遮蔽清单里各变量在本进程（与 extra，例如注入给子进程的变量）里的取值。"""
        sources = (os.environ, *((extra,) if extra else ()))
        return sorted({values[name] for name in self.credential_names(also) for values in sources if values.get(name)})

    def require(self):
        if self.problems:
            raise ValueError('项目配置不合格：' + '；'.join(f"{p['field']}：{p['problem']}" for p in self.problems))
        return self

    def exclusions(self, extra=None):
        """快照排除：声明的排除项与场景目录；extra 为额外的 别名 → 路径。"""
        result = {alias: list(paths) for alias, paths in self.snapshot_exclude.items()}
        if self.scenario_repo:
            result.setdefault(self.scenario_repo, []).append(self.scenario_path)
        for alias, paths in (extra or {}).items():
            result.setdefault(alias, []).extend(Path(p) for p in paths)
        return result

    def serve_command(self, verb='serve'):
        """启动（或 restart、stop）本项目看板的命令；数据根目录不是缺省时带 --data。"""
        command = f'sop-board {verb} {self.name}'
        if self.data.parent != HOME.resolve():
            command += f' --data {self.data.parent}'
        return command

    def public(self):
        return dict(name=self.name, configured=self.configured,
                    repositories=[dict(alias=a, identity=self.identities[a]) for a in self.repos])


def operator_path():
    return HOME / 'operator'


def operator():
    """本机操作者：设置过的姓名，其次 git config user.name。"""
    path = operator_path()
    if path.is_file():
        value = path.read_text(encoding='utf-8').strip()
        if value:
            return value
    return gitops.user_name()


def set_operator(name):
    if not isinstance(name, str) or not name.strip() or len(name) > 64 or '\n' in name:
        raise ValueError('操作者姓名须为非空单行文字，最长 64 字符')
    HOME.mkdir(parents=True, exist_ok=True)
    operator_path().write_text(name.strip() + '\n', encoding='utf-8')
    return name.strip()


def require_operator():
    name = operator()
    if not name:
        raise ValueError('本机还没有操作者姓名：运行 sop-board operator set <姓名>，或设置 git config --global user.name')
    return name
