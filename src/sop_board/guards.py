"""守护索引：产品仓库 <场景目录>/regression.yaml 记下场景沉淀成了哪些测试。

每条只有场景键、沉淀时的场景指纹与测试位置（仓库别名、路径、测试名）。测试由项目自己的 CI 运行，看板不运行测试；
场景内容或状态变化时看板不改条目；开发者重新沉淀、提交成功时整条替换。沉淀（distill prepare|submit）只核对：
报告里的场景在本检出进行中沉淀的准备范围内、内容与准备时相同、状态为通过、有独立的真实入口通过，测试文件是已登记仓库里的普通文件；
然后在索引锁内重读、合并、原子替换，留作未提交改动。
"""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import tempfile

import yaml

from .config import strict_yaml
from .scenarios import GUARD_INDEX, split_key
from .store import now

INDEX_VERSION = 2
ALIAS = re.compile(r'[a-z][a-z0-9-]*\Z')
SHA256 = re.compile(r'[0-9a-f]{64}\Z')


def index_path_for(project, checkout):
    directory = checkout.scenarios_dir(project)
    return directory / GUARD_INDEX if directory else None


def index_path(context):
    return index_path_for(context.project, context.checkout)


def _extras(mapping, allowed):
    """对象里格式外的键，按文字排序（键可能是数字等别的类型，先转成文字再排序）。"""
    return sorted(str(key) for key in mapping.keys() if key not in allowed)


def _relative(value):
    return (isinstance(value, str) and value.strip() and '\0' not in value and not Path(value).is_absolute()
            and '..' not in Path(value).parts)


def test_problems(field, tests):
    """测试位置的结构问题：非空数组，每项只有 repo、path、name。"""
    problems = []
    if not isinstance(tests, list) or not tests:
        return [dict(field=field, problem='须为非空的测试位置数组')]
    for index, test in enumerate(tests):
        where = f'{field}[{index}]'
        if not isinstance(test, dict):
            problems.append(dict(field=where, problem='须为对象：repo、path、name'))
            continue
        for extra in _extras(test, {'repo', 'path', 'name'}):
            problems.append(dict(field=f'{where}.{extra}', problem='格式外字段'))
        if not isinstance(test.get('repo'), str) or not test['repo']:
            problems.append(dict(field=where + '.repo', problem='须为仓库别名'))
        if not _relative(test.get('path')):
            problems.append(dict(field=where + '.path', problem='须为仓内相对路径'))
        if not isinstance(test.get('name'), str) or not test['name'].strip():
            problems.append(dict(field=where + '.name', problem='须为测试名'))
    return problems


def validate_index(value):
    """regression.yaml 的结构问题列表。"""
    if not isinstance(value, dict) or value.get('version') != INDEX_VERSION:
        return [dict(field='version', problem=f'须为 {INDEX_VERSION}；旧版的 version 1 按参考手册 §12 改写')]
    problems = [dict(field=extra, problem='格式外字段') for extra in _extras(value, {'version', 'guards'})]
    guards = value.get('guards', {})
    if not isinstance(guards, dict):
        return problems + [dict(field='guards', problem='须为场景键到条目的对象')]
    for name, guard in guards.items():
        field = f'guards.{name}'
        if not isinstance(name, str):
            problems.append(dict(field=field, problem='场景键须为文字（<文件>#<编号>）'))
            continue
        try:
            split_key(name)
        except ValueError as error:
            problems.append(dict(field=field, problem=str(error)))
            continue
        if not isinstance(guard, dict):
            problems.append(dict(field=field, problem='须为对象：fingerprint、tests'))
            continue
        for extra in _extras(guard, {'fingerprint', 'tests'}):
            problems.append(dict(field=f'{field}.{extra}', problem='格式外字段'))
        if not isinstance(guard.get('fingerprint'), str) or not SHA256.fullmatch(guard['fingerprint']):
            problems.append(dict(field=field + '.fingerprint', problem='须为场景指纹'))
        problems += test_problems(field + '.tests', guard.get('tests'))
    return problems


def load_index(path):
    """读取守护索引；路径确实不存在时返回空索引。符号链接（包括失效的）、目录等不合格，结构不合格也抛出 ValueError。"""
    if path is None:
        return dict(version=INDEX_VERSION, guards={})
    if path.is_symlink():
        raise ValueError(f'{GUARD_INDEX} 须为普通文件，不能是符号链接')
    if not path.exists():
        return dict(version=INDEX_VERSION, guards={})
    if not path.is_file():
        raise ValueError(f'{GUARD_INDEX} 须为普通文件')
    try:
        value = strict_yaml(path.read_text(encoding='utf-8'))
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise ValueError(f'{GUARD_INDEX} 无法读取：{error}') from error
    problems = validate_index(value)
    if problems:
        raise ValueError(f'{GUARD_INDEX} 不合格：' + '；'.join(f"{p['field']} {p['problem']}" for p in problems[:5]))
    value.setdefault('guards', {})
    return value


def read(context):
    """(索引里的条目, 问题)。索引不合格时条目为空，问题写明文件与原因。"""
    path = index_path(context)
    try:
        return load_index(path)['guards'], None
    except ValueError as error:
        return {}, dict(path=str(path), problem=str(error))


def entries_for(guards, scenes):
    """场景键 → 守护条目 {fingerprint, tests, stale}；stale 为真表示测试对应旧内容。索引里没有的场景不在结果中。"""
    return {key: dict(fingerprint=guard['fingerprint'], tests=[dict(test) for test in guard['tests']],
                      stale=guard['fingerprint'] != scenes[key]['fingerprint'])
            for key, guard in guards.items() if key in scenes}


def test_exclusions(context):
    return test_exclusions_for(context.project, context.checkout)


def test_exclusions_for(project, checkout):
    """索引引用的测试文件不计入产品快照：写测试不会让本机环境重启。"""
    try:
        index = load_index(index_path_for(project, checkout))
    except ValueError:
        return {}
    result = {}
    for guard in index['guards'].values():
        for test in guard['tests']:
            result.setdefault(test['repo'], []).append(test['path'])
    return result


# ---- 沉淀 ----

def not_ready_reason(info):
    """状态为通过、却不是待沉淀的原因。"""
    if info['guard'] and not info['guard']['stale']:
        return '守护索引里已有当前内容的条目'
    return '没有经真实入口的独立通过'


def require_passing(derived, keys):
    """沉淀只接收当前状态为通过的场景。"""
    from .errors import reject
    failed = [f"{key} 当前的状态是{derived['items'][key]['label']}"
              for key in keys if key in derived['items'] and derived['items'][key]['state'] != 'pass']
    if failed:
        reject(409, 'distill-not-passing', 'scope', '不能沉淀：' + '；'.join(failed))


def validate_distill_scope(context, scope):
    from .cli import scene_board
    from .scenarios import resolve
    from .errors import reject
    found, derived = scene_board(context)
    try:
        keys = resolve(scope, found['scenarios']) if scope else sorted(k for k, v in derived['items'].items() if v['distill'])
    except ValueError as error:
        reject(422, 'scenario-not-found', 'scope', str(error))
    require_passing(derived, keys)
    not_ready = [f"{k}：{not_ready_reason(derived['items'][k])}" for k in keys if not derived['items'][k]['distill']]
    if not_ready:
        reject(409, 'not-distillable', 'scope', '这些场景不是待沉淀：' + '；'.join(not_ready))
    if not keys:
        reject(409, 'nothing-to-distill', 'scope', '没有待沉淀的场景')
    with context.store.local() as db:
        running = db.execute("SELECT id FROM local_work WHERE checkout=? AND kind='distill' AND status='prepared'",
                             (context.checkout.id,)).fetchone()
    if running:
        reject(409, 'distill-prepared', 'work', f"检出 {context.checkout.name} 已有进行中的沉淀 #{running['id']}："
                   f"先 sop-board distill submit；交不了（例如准备范围里的场景都改了）时 sop-board distill abandon --work {running['id']}")
    return found, derived, keys


def distill_prepare(context, scope, *, session):
    from importlib.resources import files
    from string import Template
    from . import config, runs, works, workdirs
    from .errors import reject
    from .status import independent_pass
    from .store import dumps
    executor = runs.session_id(session)
    operator = config.require_operator()
    found, derived, keys = validate_distill_scope(context, scope)
    scenes = found['scenarios']
    book = derived['book']
    with context.store.records() as db:
        acceptance = {}
        for key in keys:
            scene = scenes[key]
            row = independent_pass(book.select((scene['file'], scene['id'], scene['fingerprint'])))
            acceptance[key] = dict(result=row['id'], executor=row['executor'], executed_at=row['executed_at'],
                                   machine=book.machine_name(row['machine']), branch=row['branch'],
                                   run_dir=works.local_dir(context.store, db, row['work']))
    with context.store.local_tx() as db:
        running = db.execute("SELECT id FROM local_work WHERE checkout=? AND kind='distill' AND status='prepared'",
                             (context.checkout.id,)).fetchone()
        if running:
            reject(409, 'distill-prepared', 'work', f"检出 {context.checkout.name} 已有进行中的沉淀 #{running['id']}："
                   f"先 sop-board distill submit；交不了（例如准备范围里的场景都改了）时 sop-board distill abandon --work {running['id']}")
        # 准备范围连同准备时的指纹：submit 只接收这个范围里、内容没变的场景。
        scope = [dict(scenario=k, fingerprint=scenes[k]['fingerprint']) for k in keys]
        cursor = db.execute("INSERT INTO local_work(kind,checkout,status,session,operator,dir,scope,created_at) "
                            "VALUES ('distill',?,'prepared',?,?,'',?,?)",
                            (context.checkout.id, executor, operator, dumps(scope), now()))
        work_id = cursor.lastrowid
    directory = workdirs.create(context.project.data / 'distills', work_id)
    (directory / 'scenarios.yaml').write_text(yaml.safe_dump([dict(scenes[k], key=k) for k in keys], allow_unicode=True,
                                                             sort_keys=False), encoding='utf-8')
    (directory / 'acceptance.json').write_text(dumps(acceptance), encoding='utf-8')
    (directory / 'repos.json').write_text(dumps({a: str(p) for a, p in context.checkout.paths.items()}), encoding='utf-8')
    skill = Path(__file__).parent / 'skills' / 'regression-distill' / 'SKILL.md'
    prompt = Template(files('sop_board').joinpath('prompts', 'distill.md').read_text(encoding='utf-8')).substitute(
        work=work_id, directory=directory, skill=skill, index=index_path(context), checkout=context.checkout.name)
    (directory / 'prompt.md').write_text(prompt, encoding='utf-8')
    with context.store.local_tx() as db:
        launch = os.environ.get('SOP_BOARD_LAUNCH', '')
        db.execute('UPDATE local_work SET dir=?, launch=? WHERE id=?',
                   (str(directory), int(launch) if launch.isdigit() else None, work_id))
    return dict(ok=True, work=work_id, directory=str(directory), prompt=str(directory / 'prompt.md'),
                report=str(directory / 'guard.json'), scenarios=keys, acceptance={k: v['result'] for k, v in acceptance.items()})


def distill_submit(app, checkout, report_path=None, *, operator, work_id=None):
    with app.activity.track(checkout, 'distill'):
        return _distill_submit(app, checkout, report_path, operator=operator, work_id=work_id)


def prepared_distill(store, checkout, work_id=None):
    """当前检出进行中的沉淀；给了 work_id 时须正是它（别的检出的、已结束的或不存在的都拒绝）。"""
    from .errors import reject
    if work_id is not None and (type(work_id) is not int or work_id <= 0):
        reject(422, 'invalid-arguments', 'work', '--work 须为正整数（沉淀编号）')
    with store.local() as db:
        work = db.execute("SELECT * FROM local_work WHERE checkout=? AND kind='distill' AND status='prepared' ORDER BY id DESC",
                          (checkout.id,)).fetchone()
    if work is None:
        detail = f'沉淀 #{work_id} 不是' if work_id else '没有'
        reject(409, 'work-state-invalid', 'work', f'{detail}检出 {checkout.name} 进行中的沉淀；先运行 sop-board distill prepare')
    if work_id and work['id'] != work_id:
        reject(409, 'work-state-invalid', 'work', f"沉淀 #{work_id} 不是检出 {checkout.name} 进行中的沉淀（进行中的是 #{work['id']}）")
    return dict(work)


def distill_abandon(context, work_id=None):
    """放弃当前检出进行中的沉淀，之后可以重新 distill prepare；测试文件、regression.yaml 与沉淀目录都不动。
    与 distill submit 取同一把索引锁：同一沉淀不会既放弃又提交。"""
    with index_lock(context.project, index_path(context)):
        work = prepared_distill(context.store, context.checkout, work_id)
        finish_distill(context.store, work['id'], "status='abandoned', ended_at=?", (now(),))
    return dict(ok=True, checkout=context.checkout.name, work=work['id'], status='abandoned')


def finish_distill(store, work_id, assignments, values):
    """把进行中的沉淀记为结束；它已不是进行中（被并发的提交或放弃抢先）时返回 work-state-invalid。"""
    from .errors import reject
    with store.local_tx() as db:
        changed = db.execute(f"UPDATE local_work SET {assignments} WHERE id=? AND kind='distill' AND status='prepared'",
                             (*values, work_id)).rowcount
    if changed != 1:
        reject(409, 'work-state-invalid', 'work', f'沉淀 #{work_id} 已经结束（提交或放弃过）')


@contextmanager
def index_lock(project, path):
    """同一份守护索引同时只有一个写入者：锁按索引文件的实际路径取（共用场景目录的几个检出用同一把锁），
    锁内重读、合并、原子替换；放弃沉淀也取这把锁。"""
    import hashlib
    from .store import Lock
    name = hashlib.sha256(str(Path(path).resolve() if path else '').encode()).hexdigest()[:16]
    with Lock(project.data / f'.regression-{name}.lock'):
        yield


def write_index(path, index):
    """经同目录临时文件原子替换 regression.yaml；新文件按 0644，已有文件沿用原权限。"""
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, prefix='.' + path.name + '-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(yaml.safe_dump(index, allow_unicode=True, sort_keys=False))
            stream.flush()
            os.chmod(temporary, mode)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def read_report(report_path):
    """guard.json：{guards: {场景键: {tests: [{repo, path, name}]}}}，只接受这些字段。"""
    from .errors import APIError, reject
    try:
        report = strict_yaml(Path(report_path).read_text(encoding='utf-8'))
    except (OSError, ValueError, yaml.YAMLError) as error:
        reject(422, 'report-invalid', 'report', f'沉淀报告无法读取：{error}')
    problems = []
    if not isinstance(report, dict) or not isinstance(report.get('guards'), dict) or not report['guards']:
        problems.append(dict(field='guards', problem='须含 guards：场景键 → {tests: [{repo, path, name}]}'))
    else:
        problems += [dict(field=extra, problem='格式外字段') for extra in sorted(report.keys() - {'guards'})]
        for key, guard in report['guards'].items():
            if not isinstance(guard, dict):
                problems.append(dict(field=f'guards.{key}', problem='须为对象：tests'))
                continue
            problems += [dict(field=f'guards.{key}.{extra}', problem='格式外字段') for extra in sorted(guard.keys() - {'tests'})]
            problems += test_problems(f'guards.{key}.tests', guard.get('tests'))
    if problems:
        raise APIError(422, 'report-invalid', problems)
    return report


def test_file_problem(project, checkout, test):
    """测试位置不合格的原因；合格时返回 None。只核对文件，不运行测试。"""
    if test['repo'] not in project.repos:
        return f"仓库 {test['repo']} 没有登记"
    root = checkout.paths.get(test['repo'])
    if root is None:
        return f"仓库 {test['repo']} 不在检出 {checkout.name} 中"
    path = root / test['path']
    if not path.exists() and not path.is_symlink():
        return f"测试文件不存在：{test['repo']}:{test['path']}"
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        return f"不是普通文件：{test['repo']}:{test['path']}"
    return None


def _distill_submit(app, checkout, report_path, *, operator, work_id=None):
    """核对准备范围、场景内容、状态、独立通过与测试位置，合格后把条目写进 regression.yaml（不提交，不运行测试）。"""
    from .cli import Context
    context = Context(app.project, app.store, checkout)
    with index_lock(app.project, index_path(context)):
        # 锁内重新找进行中的沉淀：同一沉淀的第二次提交、已放弃的沉淀在这里被拒，不会重复写入或重复登记。
        work = prepared_distill(app.store, checkout, work_id)
        report = read_report(report_path or str(Path(work['dir']) / 'guard.json'))
        return _write_guards(app, context, work, report)


def _write_guards(app, context, work, report):
    from .cli import scene_board
    from .errors import APIError, reject
    from . import works
    from .checkouts import branch_of
    from .store import dumps, loads
    checkout = context.checkout
    prepared = {item['scenario']: item.get('fingerprint') for item in loads(work['scope'], [])}
    outside = [key for key in report['guards'] if key not in prepared]
    if outside:
        raise APIError(422, 'distill-invalid', [dict(field=f'guards.{key}', problem=f"{key} 不在沉淀 #{work['id']} 的准备范围内")
                                                for key in outside])
    found, derived = scene_board(context)
    scenes = found['scenarios']
    missing = [key for key in report['guards'] if key not in scenes]
    if missing:
        reject(404, 'scenario-not-found', 'guards', '场景不在当前检出中：' + '、'.join(missing))
    changed = [key for key in report['guards'] if scenes[key]['fingerprint'] != prepared[key]]
    if changed:
        reject(409, 'distill-changed', 'guards', '这些场景的内容在准备之后变了，索引不改：' + '、'.join(changed)
               + '。从 guard.json 去掉它们再提交其余的；新内容等本次沉淀提交后重新 distill prepare')
    require_passing(derived, report['guards'])
    not_ready = [key for key in report['guards'] if not derived['items'][key]['accepted']]
    if not_ready:
        reject(409, 'not-distillable', 'guards', '这些场景没有经真实入口的独立通过：' + '、'.join(not_ready))
    path = index_path(context)
    try:
        index = load_index(path)
    except ValueError as error:
        reject(422, 'distill-invalid', GUARD_INDEX, str(error))
    problems, entries = [], {}
    for key, guard in report['guards'].items():
        tests = [dict(repo=t['repo'], path=t['path'], name=t['name'].strip()) for t in guard['tests']]
        for test in tests:
            problem = test_file_problem(app.project, checkout, test)
            if problem:
                problems.append(dict(field=f'guards.{key}.tests', problem=f'{key}：{problem}'))
        entries[key] = dict(fingerprint=scenes[key]['fingerprint'], tests=tests)
    if problems:
        raise APIError(422, 'distill-invalid', problems)
    write_index(path, dict(version=INDEX_VERSION, guards=dict(index['guards'], **entries)))
    branch = branch_of(app.project, checkout)
    result = dict(guards=sorted(entries))
    with app.store.records_tx() as db:
        record, _ = works.publish(db, app.store, work, checkout=checkout.name, branch=branch, result=result)
    finish_distill(app.store, work['id'], 'status=?, ended_at=?, result=?, record=?', ('submitted', now(), dumps(result), record))
    return dict(ok=True, checkout=checkout.name, work=work['id'], index=str(path), guards=sorted(entries), entries=entries,
                next='测试文件与 regression.yaml 为未提交改动，请开发者审核后提交；测试由项目自己的 CI 运行')


# ---- 守护进程接口 ----

def _register():
    from .server import json_response, route

    @route('POST', '/local/distill/submit', 'token')
    def distill_route(app, request):
        checkout = app.checkout(request.json_field('checkout'))
        return json_response(distill_submit(app, checkout, request.json_field('report') or None,
                                            operator=request.json_field('operator') or '本机', work_id=request.json_field('work')))

    @route('POST', '/api/distill', 'local')
    def distill_button(app, request):
        from . import config
        checkout = app.checkout(request.json_field('checkout'))
        key = request.json_field('scenario')
        return json_response(dict(ok=True, launch=app.launcher.start(
            checkout, 'distill', [key], requested_by=(config.operator() or '本机') + '（工作台）')))


_register()
