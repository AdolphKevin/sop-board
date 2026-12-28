"""仅本机的设置接口；候选校验与磁盘读取共用 Project.read。"""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import yaml

from . import config, gitops, notion, online, products, peers, scenarios, browsers, sources
from .entries import identities
from .errors import APIError, reject
from .redaction import names, ENV_NAME
from .server import route, json_response
from .store import DB, VERSION, version_error
from .time_format import local_time

SECTIONS = {
    'repositories': ('repos', 'identities', 'scenarios', 'sources', 'snapshot_exclude'),
    'verification': ('entries',), 'environment': ('environments', 'scenario_timeout'),
    'fixtures': ('fixtures',), 'agents': ('agents',), 'notion': ('notion',),
    'shared': ('shared_database',), 'local': (),
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def load(project):
    raw = project.config_path.read_bytes()
    try:
        value = config.strict_yaml(raw.decode())
    except (ValueError, yaml.YAMLError, UnicodeError) as error:
        reject(422, 'settings-invalid', 'config.yaml', '配置无法解析：' + str(error))
    if not isinstance(value, dict):
        reject(422, 'settings-invalid', 'config.yaml', '配置须为对象；请先修正文件格式')
    return raw, value


def invalid(problems):
    raise APIError(422, 'settings-invalid', problems)


# 只用于显示问题的字段：顶层 adapter 已移进环境“本机”，它的问题显示在环境一节（保存这一节不改顶层字段）。
SHOWN_IN = {'environment': ('adapter',)}


def section_problems(values, section):
    fields = SECTIONS[section] + SHOWN_IN.get(section, ())
    problems = [p for p in values['problems'] if any(p['field'] == f or p['field'].startswith(f + '.') for f in fields)]
    # 资料仓库的副本用不了不算配置不合格（见 config.validate_sources），但在这一节照样标出来，也不能这样保存。
    if section == 'repositories' and values['sources'] and values['sources']['problem']:
        problems.append(dict(field='sources.repo', problem=values['sources']['problem']))
    return problems


def occupants(app):
    """各节正被谁占用；设置页只写分支名，不写检出（检出移除后分支不明，写“无分支”）。"""
    from .checkouts import branch_of
    from .status import branch_label
    branches = {c.id: branch_label(branch_of(app.project, c)) for c in app.checkouts()}
    where = lambda checkout_id: branches.get(checkout_id, branch_label(None))
    result = {key: [] for key in SECTIONS}
    with app.store.local() as db:
        for row in db.execute("SELECT e.checkout,e.state FROM environments e WHERE e.state IN ('starting','ready')"):
            item = dict(kind='environment', branch=where(row['checkout']), state=row['state'])
            for key in ('environment', 'repositories'):
                result[key].append(item)
        for table, condition, kind in (('local_work', "status='prepared'", 'work'), ('launches', "status='running'", 'launch')):
            for row in db.execute(f'SELECT w.id,w.kind,w.checkout FROM {table} w WHERE w.{condition}'):
                item = dict(kind=kind, id=row['id'], work_kind=row['kind'], branch=where(row['checkout']))
                for key in ('repositories', 'shared'):
                    result[key].append(item)
        # ego 任务空间在运行之间一直保留；只有被运行或真人持有时才算占用。
        for row in db.execute("SELECT identity,last_checkout FROM browser_instances WHERE holder IS NOT NULL"):
            result['verification'].append(dict(kind='browser', identity=row['identity'], branch=where(row['last_checkout'])))
    return result


def locked(items):
    if items:
        def describe(item):
            branch = f"分支 {item['branch']}"
            if item['kind'] == 'environment':
                return branch + ' 的环境正在运行'
            if item['kind'] == 'browser':
                return branch + f" 的身份 {item['identity']} 的浏览器正在使用"
            if item['kind'] == 'launch':
                return f"启动 #{item['id']}（{item['work_kind']}）正在运行（{branch}）"
            label = {'run': '运行', 'distill': '沉淀', 'author': '编写业务 SOP', 'draft': '场景编写或核对', 'check': '核对', 'guide': '写说明'}.get(item['work_kind'], '工作')
            return f"{label} #{item['id']}（{item['work_kind']}）已准备，还没提交或放弃（{branch}）"
        raise APIError(409, 'settings-locked', [dict(field='occupants', problem=describe(item)) for item in items], occupants=items)


def credential_declarations(value):
    """同名变量保留每个声明来源，身份的 account_env 也一并展示。"""
    result = []
    def add(name, source):
        if isinstance(name, str) and ENV_NAME.fullmatch(name):
            result.append(dict(name=name, present=bool(os.environ.get(name)), source=source))
    entries = value.get('entries', {})
    for entry, declaration in entries.items() if isinstance(entries, dict) else ():
        if not isinstance(declaration, dict):
            continue
        for name in names({entry: declaration}):
            add(name, dict(kind='entry', entry=entry, field=f'entries.{entry}.credential_env'))
        for index, identity in enumerate(declaration.get('identities', []) if isinstance(declaration.get('identities', []), list) else []):
            if isinstance(identity, dict):
                add(identity.get('account_env'), dict(kind='identity', entry=entry, identity=identity.get('id'),
                                                      field=f'entries.{entry}.identities[{index}].account_env'))
    fixtures = value.get('fixtures', {})
    if isinstance(fixtures, dict):
        for name in names({'fixtures': fixtures}):
            add(name, dict(kind='fixtures', field='fixtures.credential_env',
                           recipes=[r['name'] for r in fixtures.get('recipes', []) if isinstance(r, dict) and isinstance(r.get('name'), str)]
                           if isinstance(fixtures.get('recipes', []), list) else []))
    return result


def references(app):
    found = {}
    for checkout in app.checkouts():
        project = app.project
        if not project.scenario_repo or project.scenario_repo not in checkout.paths:
            continue
        scanned = scenarios.scan(checkout.paths[project.scenario_repo] / project.scenario_path, set(project.entries))
        for key, scene in scanned['scenarios'].items():
            for entry in scene['verify'] if isinstance(scene['verify'], list) else [scene['verify']]:
                found.setdefault(entry, set()).add(key)
    return {key: dict(count=len(items), scenarios=sorted(items)[:5]) for key, items in found.items()}


def read(app):
    app.reload()
    raw, value = load(app.project)
    values = app.project.read(value)
    notices = app.project.recovery_notices()
    use = occupants(app)
    sections = {key: dict(content={f: value[f] for f in fields if f in value},
                          problems=section_problems(values, key), occupants=use[key]) for key, fields in SECTIONS.items()}
    if app.project.sources and not app.project.sources['problem']:
        # 资料的分支读不到不挡保存，在分支一栏写明；这里只看上一次取到的，打开设置页不用等远端。
        place = sources.Place(app.project, fetch=False)
        if place.commit is None:
            sections['repositories']['problems'].append(dict(field='sources.branch', problem=place.unreadable()))
        elif place.directory and not has_folder(place.repo, place.commit, place.directory):
            sections['repositories']['problems'].append(dict(field='sources.path', problem=f'{place.name} 的 {place.branch} 分支里没有 {place.directory} 目录，读不到资料'))
    if app.project.scenario_repo in app.project.repos and not any(c.scenarios_dir(app.project, readable=True) for c in app.checkouts()):
        # 新产品还没写第一份业务 SOP 时本来就没有这个目录，分不出是不是填错：只请人确认，不算配置问题。
        sections['repositories']['problems'].append(dict(field='scenarios.path', confirm=True,
            problem=f'{app.project.scenario_repo} 里没有 {app.project.scenario_path.as_posix()} 目录，现在读不到任何场景。填错了就改；还没写过业务 SOP 的不用管，写第一份时会建'))
    if app.project.online_branch and app.project.scenario_repo in app.project.repos:
        # 线上分支同样：读不到不挡保存，写在这一栏，不让页面说成配置没有问题。
        repo, _, branch = online.require(app.project)
        if online.tip_of(repo, branch) is None:
            reason = online.read_stamp(app.project.data / 'online-fetch.json', repo, branch).get('error') or '这台电脑上还没取到'
            sections['repositories']['problems'].append(dict(field='scenarios.online_branch', problem=f'读不到 {repo.name} 的 {branch} 分支：{reason}'))
    shared = sections['shared']['content'].get('shared_database', {})
    if isinstance(shared, dict):
        saved = 'password' in shared
        shared.pop('password', None)
    else:
        saved = False
    sections['shared'].update(password_saved=saved, product=app.project.binding())
    connection = sections['notion']['content'].get('notion', {})
    hidden = [connection.pop(name, None) for name in ('client_secret', 'token')] if isinstance(connection, dict) else []
    sections['notion'].update(secret_saved=any(item is not None for item in hidden),
                              **notion.standing(app.project), defaults=dict(redirect_uri=notion.REDIRECT, prd=notion.PRD))
    sections['local']['content'] = dict(operator=config.operator(),
        operator_source='operator' if config.operator_path().is_file() else 'git config user.name',
        machine=app.store.machine['name'], ego=browsers.ego_info(),
        local_address=f'http://127.0.0.1:{app.port}', lan_addresses=app.addresses, data=str(app.project.data))
    pending = getattr(app, 'machine_name_sync_pending', False) or bool(app.project.shared and not app.registered)
    sections['local']['content']['machine_name_sync_pending'] = pending
    if pending:
        sections['local']['problems'].append(dict(field='machine', problem='业务库中的机器名尚未同步；下次工作台请求或看板重启后成功连库时同步'))
    return dict(ok=True, digest=digest(raw), sections=sections, references=references(app),
                other_problems=[p for p in values['problems'] if not any(p in section['problems'] for section in sections.values())],
                notices=notices, credentials=credential_declarations(value))


def atomic(path, raw):
    """临时文件始终 600，避免含密码的旧内容在替换前短暂暴露。"""
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def write(app, old, candidate, marker=None):
    project = app.project
    # 所有可能失败的解析与校验先完成，发布时不再做文件或 Git 读取。
    values = project.read(candidate)
    previous = project.config_path.with_name('config.yaml.prev')
    prior = previous.read_bytes() if previous.exists() else None
    original_marker = project.marker.read_bytes()
    try:
        atomic(previous, old)
        atomic(project.config_path, yaml.safe_dump(candidate, allow_unicode=True, sort_keys=False).encode())
        if marker is not None:
            atomic(project.marker, json.dumps(marker, ensure_ascii=False, indent=2).encode() + b'\n')
    except BaseException:
        atomic(project.config_path, old)
        atomic(project.marker, original_marker)
        if prior is None:
            previous.unlink(missing_ok=True)
        else:
            atomic(previous, prior)
        raise
    with project._publish:
        project.__dict__.update(values)
        project.update_saved_secrets()
    app.config_stamp = project.config_path.stat().st_mtime_ns


def current(app, request):
    raw, value = load(app.project)
    if request.json_field('digest') != digest(raw):
        reject(409, 'settings-stale', 'digest', '配置已被别处修改，请重新载入')
    return raw, value


def validate(app, before, candidate, section):
    old = app.project.read(before)
    after = app.project.read(candidate)
    original = {(p['field'], p['problem']) for p in old['problems']}
    problems = section_problems(after, section)
    problems += [p for p in after['problems'] if (p['field'], p['problem']) not in original and p not in problems]
    if problems:
        invalid(problems)


def repositories(app, before, content, refresh=None):
    repos = content.get('repos')
    if not isinstance(repos, (list, dict)):
        invalid([dict(field='repos', problem='须为仓库列表或别名到路径的对象')])
    registered = before.get('repos', {})
    result, origins = {}, {}
    rows = [dict(alias=a, path=p) for a, p in repos.items()] if isinstance(repos, dict) else repos
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('path'), str):
            invalid([dict(field='repos', problem='每个仓库须含 path，可选 alias')])
        path = Path(row['path']).expanduser().resolve()
        existing = next((a for a, p in registered.items() if Path(p).expanduser().resolve() == path), None)
        alias = row.get('alias') or existing
        if not alias:
            base = re.sub('-+', '-', re.sub('[^a-z0-9-]+', '-', path.name.lower())).strip('-')
            if not re.match('[a-z]', base):
                base = 'r-' + base
            alias, n = base, 2
            while alias in result:
                alias, n = f'{base}-{n}', n + 1
        if existing and existing != alias:
            invalid([dict(field='repos.' + existing, problem='已登记仓库的别名不能改')])
        if alias in result:
            invalid([dict(field='repos', problem='仓库别名重复')])
        result[alias] = str(path)
        origins[alias] = (before.get('identities', {}).get(alias) if alias in registered and refresh != alias
                          else repository(path, app.project.data, alias))
    return dict(content, repos=result, identities=origins)


def repository(path, data, alias):
    try:
        return config.repository(path, data)
    except (ValueError, OSError) as error:
        invalid([dict(field=f'repos.{alias}', problem=str(error))])


@route('GET', '/api/settings', 'local')
def get_settings(app, request):
    with app.store.lock:
        return json_response(read(app))


# 选仓库时最多列多少个分支、目录与资料名：够挑就行，列不出来的可以自己填。
LISTED_BRANCHES, LISTED_FOLDERS, LISTED_NAMES = 200, 300, 12


@route('GET', '/api/settings/repositories/nearby', 'local')
def nearby_repositories(app, request):
    """和已登记仓库放在一起、还没登记的 Git 仓库，给设置页挑选，不用手写路径。

    只看已登记仓库的上一层和上两层目录；使用者主目录及以上不看，那里和产品无关，读它还会触发系统的隐私授权。"""
    app.reload()
    registered = {Path(path).expanduser().resolve() for path in app.project.repos.values()}
    home, found = Path.home().resolve(), set()
    for folder in {parent for path in registered for parent in list(path.parents)[:2]}:
        if home.is_relative_to(folder):
            continue
        try:
            # 工作树的 .git 是文件，不列：它和登记的仓库是同一个。
            found.update(item.resolve() for item in folder.iterdir() if (item / '.git').is_dir())
        except OSError:
            continue
    return json_response(dict(ok=True, repositories=[dict(path=str(path), name=path.name) for path in
                                                     sorted(found - registered, key=lambda path: (len(path.parts), path.name))]))


@route('GET', '/api/settings/repositories/look', 'local')
def look_repository(app, request):
    """一个本机仓库里有哪些分支；给了分支时，再给出目录和这个目录里有什么。只读本机已取到的 origin/<分支>，不取远端。

    worktree=1 时改为只给工作目录里现有的目录，含没提交、没推送的：业务规则和场景就从工作目录读。"""
    path = Path(request.query.get('repo', '')).expanduser()
    if not path.is_absolute():
        reject(422, 'settings-invalid', 'sources.repo', '写仓库在这台电脑上的完整路径')
    try:
        config.repository(path.resolve(), app.project.data)
        if request.query.get('worktree'):
            names = os.fsdecode(gitops.git(path.resolve(), 'ls-files', '-z', '--cached', '--others', '--exclude-standard')).split('\0')[:-1]
            return json_response(dict(ok=True, folders=folders_of(names)))
        return json_response(dict(ok=True, **look(path.resolve(), request.query.get('branch', ''), request.query.get('path', ''))))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        reject(422, 'settings-invalid', 'sources.repo', str(error) if isinstance(error, ValueError) else '读不了这个仓库')


def has_folder(repo, commit, folder):
    try:
        return bool(gitops.text(repo, 'ls-tree', '--name-only', commit, '--', folder.strip('/') + '/'))
    except (OSError, subprocess.SubprocessError):
        return True     # 看不了就不下结论


def folders_of(names):
    """文件清单里的目录与各自的文件数，最多三层，不含点开头的。目录太多时先留浅的几层。"""
    count = {}
    for name in names:
        parts = name.split('/')[:-1][:3]
        for depth, part in enumerate(parts, 1):
            if part.startswith('.'):
                break
            key = '/'.join(parts[:depth])
            count[key] = count.get(key, 0) + 1
    return [dict(path=key, files=count[key]) for key in sorted(sorted(count, key=lambda key: (key.count('/'), key))[:LISTED_FOLDERS])]


def look(repo, branch, folder):
    refs = gitops.text(repo, 'for-each-ref', '--sort=-committerdate', '--format=%(refname:lstrip=3)', 'refs/remotes/origin').split('\n')
    branches = [name for name in refs if name and name != 'HEAD']
    result = dict(branches=branches[:LISTED_BRANCHES], branch=branch or next(
        (name for name in (gitops.branch(repo), 'main', 'master') if name in branches), branches[0] if branches else ''),
        folders=[], files=None, names=[], updated_at=None)
    commit = online.tip_of(repo, result['branch']) if result['branch'] else None
    if not commit:
        return result
    folder = folder.strip().strip('/')
    names = os.fsdecode(gitops.git(repo, 'ls-tree', '-r', '-z', '--name-only', commit)).split('\0')[:-1]
    inside = [name[len(folder) + 1 if folder else 0:] for name in names if not folder or name.startswith(folder + '/')]
    tops = sorted({name.split('/')[0] for name in inside if not name.startswith('.')})
    return dict(result, folders=folders_of(names), files=len(inside),
                names=tops[:LISTED_NAMES], more=max(0, len(tops) - LISTED_NAMES),
                updated_at=local_time(gitops.text(repo, 'log', '-1', '--no-show-signature', '--format=%cI', commit)))


@route('POST', r'/api/settings/sections/(?P<section>repositories|verification|environment|fixtures|agents)', 'local')
def save_section(app, request):
    section = request.match.group('section')
    with app.store.lock:
        raw, before = current(app, request)
        app.reload()
        content = request.json_field('content')
        if not isinstance(content, dict) or content.keys() - set(SECTIONS[section]):
            reject(422, 'settings-invalid', 'content', '须为这一节的配置对象，只能包含本节字段')
        owners = occupants(app)[section]
        if section == 'environment':
            # 本机环境在运行时只挡改动“本机”声明的保存；别的环境的地址、凭据来源与说明照常改，
            # 已准备的运行仍用准备时固定的绑定。
            def local_of(value):
                environments = value.get('environments') if isinstance(value.get('environments'), dict) else {}
                return environments.get(config.LOCAL)
            if local_of(before) != local_of(content):
                locked(owners)
        elif section == 'repositories':
            pass    # 整理成登记的写法之后再看改了什么，见下
        elif section != 'verification':
            locked(owners)
        else:
            if not isinstance(content.get('entries', {}), dict):
                reject(422, 'settings-invalid', 'entries', '须为入口名到配置的对象')
            remaining = {i for entry in content.get('entries', {}).values() if isinstance(entry, dict) for i in identities(entry)}
            locked([o for o in owners if o['identity'] not in remaining])
            removed = set(before.get('entries', {})) - set(content.get('entries', {}))
            refs = references(app)
            problems = [dict(field='entries.' + key, problem=f"有 {refs[key]['count']} 条场景引用：" + '、'.join(refs[key]['scenarios']))
                        for key in removed if key in refs]
            if problems:
                invalid(problems)
        if section == 'repositories':
            content = repositories(app, before, content)
        candidate = {key: value for key, value in before.items() if key not in SECTIONS[section]}
        candidate.update(content)
        if section == 'repositories':
            # 线上分支只决定线上口径读哪个分支，资料位置只决定业务 SOP 的资料和哪里比，都不动仓库、身份与场景目录：
            # 只改这两样的保存，进行中的工作与环境不挡。
            def placement(value):
                where = value.get('scenarios')
                where = {key: item for key, item in where.items() if key != 'online_branch'} if isinstance(where, dict) else where
                return {key: value.get(key) for key in SECTIONS[section] if key not in ('scenarios', 'sources')}, where
            if placement(before) != placement(candidate):
                locked(owners)
        validate(app, before, candidate, section)
        write(app, raw, candidate)
    if section == 'repositories' and app.project.online_branch and app.project.scenario_repo in app.project.repos \
            and before.get('scenarios') != content.get('scenarios'):
        online.refresh(app.project)
    if section == 'repositories' and app.project.sources and before.get('sources') != content.get('sources'):
        sources.Place(app.project)      # 换了资料位置马上取一次，读不到时这次保存的回答里就写明
    if section in ('verification', 'environment', 'fixtures') and app.project.shared and app.project.binding():
        from . import definitions
        try:
            definitions.publish(app.store, app.project, by=config.operator() or '本机')
        except Exception as error:  # noqa: BLE001 - 配置已保存；共享副本下次准备运行时再发布
            print(f'产品定义发布失败：{error}', flush=True)
    return json_response(read(app))


@route('POST', '/api/settings/repositories/reregister', 'local')
def reregister(app, request):
    with app.store.lock:
        raw, before = current(app, request)
        locked(occupants(app)['repositories'])
        alias = request.json_field('alias')
        if alias not in before.get('repos', {}):
            reject(422, 'settings-invalid', 'alias', '仓库未登记')
        candidate = copy.deepcopy(before)
        candidate['identities'][alias] = repository(Path(candidate['repos'][alias]).expanduser().resolve(), app.project.data, alias)
        validate(app, before, candidate, 'repositories')
        write(app, raw, candidate)
        return json_response(read(app))


@route('POST', '/api/settings/notion', 'local')
def save_notion(app, request):
    """存下怎么连 Notion，两种选一种，换一种时原来那种的内容去掉。密钥与令牌用 secret 给，省略时保留原来的。
    way 为 token：secret 是使用者的个人令牌，存之前先问 Notion 是谁的，Notion 不认就不存。
    way 为 oauth：secret 是连接的密钥；login 为真时接着开始登录，回答里的 login 是要在浏览器里打开的地址。
    已经存下、但没能连上 Notion 或没能开始登录时，unfinished 写原因。"""
    way, wanted, secret = request.json_field('way'), request.json_field('connection'), request.json_field('secret')
    name = {'token': 'token', 'oauth': 'client_secret'}.get(way) if isinstance(way, str) else None
    if not name or not isinstance(wanted, dict) or wanted.keys() & {'token', 'client_secret'}:
        reject(422, 'settings-invalid', 'notion', 'way 须为 token 或 oauth，connection 须为对象；令牌与密钥用单独的 secret 字段')
    owner = address = failed = None
    if way == 'token':
        secret = secret or (app.project.notion or {}).get('token')
        if not isinstance(secret, str) or not secret:
            reject(422, 'settings-invalid', 'notion.token', '填你在 Notion 里建的个人令牌')
        try:
            owner = notion.whose(secret)        # 不占着锁等网络
        except notion.NotionError as error:
            if not error.passing:
                reject(422, 'settings-invalid', 'notion.token', 'Notion 不认这个令牌：没有复制完整，或已经到期、被删' if error.status == 401 else str(error))
            failed = str(error)
    with app.store.lock:
        raw, before = current(app, request)
        app.reload()
        kept, used = before.get('notion') if isinstance(before.get('notion'), dict) else {}, notion.Notion(app.project)
        secret = secret or kept.get(name)
        candidate = dict(before, notion={**{key: value for key, value in wanted.items() if value}, **({name: secret} if secret else {})})
        validate(app, before, candidate, 'notion')
        write(app, raw, candidate)
        forget(app, used)
        if owner is not None:
            notion.Notion(app.project).connected(owner)
    if way == 'oauth' and request.json_field('login'):
        try:
            address = notion.begin(app.project)
        except notion.NotionError as error:
            failed = str(error)
    return json_response(dict(read(app), login=address, unfinished=failed))


def forget(app, used):
    """配置里已经不用的那个连接 used：作废还没完成的登录，删掉它的记录。这台电脑上别的项目还在用时留着。"""
    if not used.settings or app.project.notion and notion.key(app.project.notion) == notion.key(used.settings):
        return
    notion.cancel()
    for path in app.project.data.parent.glob('*/config.yaml'):
        try:
            if notion.key(config.strict_yaml(path.read_text(encoding='utf-8'))['notion']) == notion.key(used.settings):
                return
        except (OSError, ValueError, KeyError, TypeError, AttributeError, yaml.YAMLError):
            continue
    with used.lock():
        used.keep(None)


@route('GET', '/api/settings/notion', 'local')
def notion_standing(app, request):
    """登录进行得怎么样了，设置页等浏览器回来时每隔一两秒看一次。"""
    return json_response(dict(ok=True, **notion.standing(app.project)))


@route('POST', '/api/settings/notion/disconnect', 'local')
def disconnect_notion(app, request):
    """去掉这个项目的 Notion 连接。"""
    with app.store.lock:
        raw, before = current(app, request)
        app.reload()
        used = notion.Notion(app.project)
        write(app, raw, {key: value for key, value in before.items() if key != 'notion'})
        forget(app, used)
    return json_response(read(app))


@route('POST', '/api/settings/local', 'local')
def save_local(app, request):
    name, operator = request.json_field('machine'), request.json_field('operator')
    for key, value in (('machine', name), ('operator', operator)):
        if not isinstance(value, str) or not value.strip() or len(value) > 64 or '\n' in value or '\r' in value:
            reject(422, 'settings-invalid', key, '须为非空单行文字，最长 64 字')
    with app.store.lock:
        load(app.project)
        app.reload()
        machine = app.store.machine
        changed = name.strip() != machine['name']
        config.set_operator(operator)
        atomic(app.project.data.parent / 'machine.json', json.dumps(dict(machine, name=name.strip()), ensure_ascii=False).encode())
        machine['name'] = name.strip()
        if changed:
            app.registered = False
            app.machine_name_sync_pending = True
    if changed:
        peers.ensure_registered(app)
    return json_response(read(app))


def connection(app, request):
    value = request.json_field('connection')
    if not isinstance(value, dict) or 'password' in value:
        reject(422, 'settings-invalid', 'connection', '须为 host、port、dbname、user 对象；密码用单独的 password 字段')
    if type(request.json_field('clear_password', False)) is not bool:
        reject(422, 'settings-invalid', 'clear_password', '须为布尔值')
    shared = dict(value)
    password = request.json_field('password')
    if password == '':
        reject(422, 'settings-invalid', 'password', '密码须为非空文字；不修改时省略 password，改用密码文件请使用 clear_password')
    if password is not None:
        shared['password'] = password
    elif not request.json_field('clear_password') and app.project.shared and 'password' in app.project.shared:
        shared['password'] = app.project.shared['password']
    problems = []
    result = config.validate_shared(shared, lambda field, problem: problems.append(dict(field=field, problem=problem)))
    if problems:
        invalid(problems)
    return result


@route('POST', '/api/settings/shared/test', 'local')
def test_shared(app, request):
    app.reload()
    shared = connection(app, request)
    conn, version = products.connect(shared)
    try:
        check_target_version(app.project, shared, version)
        items = products.listing(DB(conn, 'postgres', shared), products.local_scenes(app.project)) if version is not None else []
        for item in items:
            for field in ('created_at', 'latest_write'):
                if item[field]:
                    item[field] = local_time(item[field])
        return json_response(dict(ok=True, version=version, expected_version=VERSION, empty=not items,
                                  products=items, **products.bind_notes(app.project, app.store)))
    finally:
        conn.close()


def check_target_version(project, shared, version):
    if version is None or version == VERSION:
        return
    current = project.shared or {}
    # 未保存的候选连接可能指向另一座库。升级命令必须由选中了目标库的项目发起。
    matches = all(current.get(field) == shared[field] for field in ('host', 'port', 'dbname'))
    raise version_error(version, project if matches else None, shared=True)


@route('POST', '/api/settings/shared/connect', 'local')
def connect_shared(app, request):
    app.reload()
    # 连接建立可能耗时数秒；在锁外完成，随后持锁重新核对摘要和占用。
    with app.store.lock:
        current(app, request)
        app.reload()
        locked(occupants(app)['shared'])
        shared = connection(app, request)
    prepared = products.connect(shared)
    try:
        check_target_version(app.project, shared, prepared[1])
        with app.store.lock:
            raw, before = current(app, request)
            app.reload()
            locked(occupants(app)['shared'])
            # 省略密码表示保留当前值；这次读出的摘要已重新核对。
            shared = connection(app, request)
            name = request.json_field('name')
            if name is not None and (not isinstance(name, str) or not name.strip() or len(name) > 64 or '\n' in name or '\r' in name):
                reject(422, 'settings-invalid', 'name', '产品名称须为非空单行文字，最长 64 字')
            action = request.json_field('action')
            if action not in ('join', 'new', 'keep'):
                reject(422, 'settings-invalid', 'action', '须选 join、new 或 keep')
            join = request.json_field('product_id')
            if action == 'keep':
                bound = app.project.binding()
                if not bound:
                    reject(409, 'product-unbound', 'product', '尚未绑定产品，请使用加入或新建')
                join = bound['id']
            if action != 'new' and (not isinstance(join, str) or not join):
                reject(422, 'settings-invalid', 'product_id', '加入时须指定产品 ID')
            candidate = dict(before, shared_database=shared)
            validate(app, before, candidate, 'shared')
            temporary = copy.copy(app.project)
            temporary.__dict__.update(temporary.read(candidate))
            original_marker = app.project.marker.read_bytes()
            prev = app.project.config_path.with_name('config.yaml.prev')
            original_prev = prev.read_bytes() if prev.exists() else None
            def persist(product):
                marker = json.loads(original_marker)
                marker['product'] = product
                filled = candidate
                if action != 'new':
                    # 加入已有产品：用产品的共享定义补上本机还没有的入口。
                    from . import definitions, store as records
                    filled, _, _ = definitions.prefill(candidate, definitions.shared(
                        records.DB(prepared[0], 'postgres', shared), product['id']))
                write(app, raw, filled, marker)
            try:
                result, code = products.init(temporary, join=join if action != 'new' else None,
                                             new=action == 'new', name=name, persist=persist, prepared=prepared)
                if code:
                    if action == 'keep':
                        reject(409, 'product-not-found', 'product', f'目标库没有已绑定产品 {join}；要换产品请用加入或新建')
                    raise APIError(409, result['error_code'], result['problems'])
            except BaseException:
                atomic(app.project.config_path, raw)
                atomic(app.project.marker, original_marker)
                if original_prev is None:
                    prev.unlink(missing_ok=True)
                else:
                    atomic(prev, original_prev)
                app.project.reload()
                raise
            if app.store.pool:
                app.store.pool.close()
                app.store.pool, app.store.pool_key = None, None
            app.registered = False
    finally:
        prepared[0].close()
    peers.ensure_registered(app)
    return json_response(read(app))


@route('POST', '/api/settings/shared/disconnect', 'local')
def disconnect_shared(app, request):
    with app.store.lock:
        raw, before = current(app, request)
        app.reload()
        locked(occupants(app)['shared'])
        peers.withdraw(app)
        marker = json.loads(app.project.marker.read_bytes())
        marker.pop('product', None)
        candidate = dict(before)
        candidate.pop('shared_database', None)
        write(app, raw, candidate, marker)
        if app.store.pool:
            app.store.pool.close()
            app.store.pool, app.store.pool_key = None, None
        app.registered = False
        peers.ensure_registered(app)
        return json_response(read(app))
