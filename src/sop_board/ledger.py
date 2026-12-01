"""待人处理、身份使用计数与前置数据配方。"""
import json
from pathlib import Path
import re

from .entries import ENV_NAME

RECIPE_NAME = re.compile(r'[a-z0-9][a-z0-9-]*\Z')


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and '\0' not in value


def _texts(value, *, empty=False):
    return isinstance(value, list) and (empty or bool(value)) and all(_text(v) for v in value)


def validate_fixtures(value, problem, entries=()):
    """fixtures：{environment, scope, credential_env?, adhoc?, adhoc_environments?, recipes?, real_only?, state?}。

    配方、现状命令的 environments 与 adhoc_environments 写明可用的环境；没写的只在“本机”可用（环境名在读完 environments 后核对）。
    entries 是已声明的入口名，现状命令的 entries 须在其中。"""
    if not isinstance(value, dict):
        problem('fixtures', '须为含 environment、scope 的对象')
        return None
    for field in value.keys() - {'environment', 'scope', 'credential_env', 'adhoc', 'adhoc_environments', 'recipes', 'real_only',
                                 'state'}:
        problem('fixtures.' + field, '格式外字段')
    if not _text(value.get('environment')):
        problem('fixtures.environment', '须为非空文字')
    if not _texts(value.get('scope')):
        problem('fixtures.scope', '须为非空文字数组')
    credentials = value.get('credential_env', [])
    if (not isinstance(credentials, list) or not all(isinstance(v, str) and ENV_NAME.fullmatch(v) for v in credentials)
            or len(set(credentials)) != len(credentials)):
        problem('fixtures.credential_env', '须为不重复的环境变量名数组')
        credentials = []
    if type(value.get('adhoc', False)) is not bool:
        problem('fixtures.adhoc', '须为布尔值')
    if 'adhoc_environments' in value and value.get('adhoc') is not True:
        problem('fixtures.adhoc_environments', '只与 adhoc: true 同用')
    real_only = value.get('real_only', [])
    if not _texts(real_only, empty=True):
        problem('fixtures.real_only', '须为文字数组')
        real_only = []
    recipes, seen = value.get('recipes', []), set()
    if not isinstance(recipes, list):
        problem('fixtures.recipes', '须为数组')
        recipes = []
    for index, recipe in enumerate(recipes):
        prefix = f'fixtures.recipes[{index}]'
        if not isinstance(recipe, dict):
            problem(prefix, '配方须为对象')
            continue
        for field in recipe.keys() - {'name', 'title', 'params', 'creates', 'run', 'check', 'environments'}:
            problem(f'{prefix}.{field}', '格式外字段')
        name = recipe.get('name')
        if not isinstance(name, str) or not RECIPE_NAME.fullmatch(name):
            problem(prefix + '.name', '须只含小写字母、数字与连字符，且以字母或数字开头')
        elif name in seen:
            problem(prefix + '.name', '配方名称不能重复')
        seen.add(name)
        if not _text(recipe.get('title')):
            problem(prefix + '.title', '须为非空文字')
        if not _texts(recipe.get('creates', []), empty=True):
            problem(prefix + '.creates', '须为文字数组')
        params = recipe.get('params', {})
        if (not isinstance(params, dict) or not all(ENV_NAME.fullmatch(k) and _text(v) for k, v in params.items())
                or len({k.upper() for k in params}) != len(params)):
            problem(prefix + '.params', '须为参数名到非空说明的对象；参数名须能转为互不重复的环境变量名')
        for field in ('run', 'check'):
            if (field == 'run' or field in recipe) and not _texts(recipe.get(field)):
                problem(f'{prefix}.{field}', '须为非空命令参数数组，不经过 shell')
    from .fixture_state import validate as validate_state
    state = validate_state(value.get('state', []), problem, entries)
    return dict(value, credential_env=credentials, adhoc=value.get('adhoc', False), recipes=recipes, real_only=real_only,
                state=state)


def validate_fixture_environments(fixtures, environments, problem):
    """配方、现状命令的 environments 与 adhoc_environments 须为已声明环境名的非空、不重复数组。"""
    def check(field, names):
        if (not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names)
                or len(set(names)) != len(names)):
            problem(field, '须为已声明环境名的非空、不重复数组；不写时只在环境“本机”可用')
            return
        unknown = [n for n in names if n not in environments]
        if unknown:
            problem(field, '环境没有声明：' + '、'.join(unknown) + '（已声明：' + ('、'.join(environments) or '无') + '）')
    if 'adhoc_environments' in fixtures:
        check('fixtures.adhoc_environments', fixtures['adhoc_environments'])
    for kind in ('recipes', 'state'):
        for index, item in enumerate(fixtures.get(kind) or []):
            if isinstance(item, dict) and 'environments' in item:
                check(f'fixtures.{kind}[{index}].environments', item['environments'])


def fixture_environments(declared, recipe=None):
    """配方、现状命令或临时写入可用的环境；没写时只有“本机”。"""
    from .config import LOCAL
    names = recipe.get('environments') if recipe is not None else declared.get('adhoc_environments')
    return list(names) if names else [LOCAL]


def fixture_inputs(project, checkout, environment, binding=None, params=None):
    """配方与现状命令的环境变量：继承的进程变量（去掉 SOP_ 开头的）、参数、SOP_CHECKOUT、SOP_ENVIRONMENT 与 SOP_REPO_<别名>；
    本机以外的环境按 §2“注入”换上它的入口地址与凭据来源（有 binding 时用准备时固定的那一份）。
    环境没有声明，或 fixtures.credential_env 的凭据在这个环境里没有取值时拒绝，不执行命令。"""
    import os
    from .errors import reject
    target = project.environments.get(environment)
    if target is None and binding is not None:
        # 准备后环境从配置里删了：本轮仍按准备时的绑定。
        target = dict(name=environment, local=False, addresses={}, credentials={})
    if target is None:
        reject(409, 'env-unknown', 'environment', f'环境 {environment} 没有声明')
    if binding is not None and not target['local']:
        target = dict(target, addresses=dict(binding['addresses']), credentials=dict(binding['credentials']))
    env = {k: v for k, v in os.environ.items() if not k.startswith('SOP_')}
    env.update(params or {})
    env.update(SOP_CHECKOUT=checkout.name, SOP_ENVIRONMENT=environment,
               **{'SOP_REPO_' + a.upper().replace('-', '_'): str(p) for a, p in checkout.paths.items()})
    if not target['local']:
        # 已经部署好的环境：去掉继承的入口地址与换了来源的凭据，再注入它的入口地址与换过来源的凭据。
        env = project.environment_inputs(target, env)
    # 要用的凭据缺取值时在执行命令之前报告缺项。
    missing = [(name, target['credentials'].get(name)) for name in (project.fixtures or {}).get('credential_env', [])
               if not env.get(name)]
    if missing:
        reject(409, 'fixtures-env', 'credential_env', '这次的环境 ' + environment + ' 里缺凭据取值：' + '、'.join(
            f'{name}（在这个环境改取 {source}，{source} 没有取值）' if source else name for name, source in missing)
            + '；补上环境变量后重新启动看板或会话，不执行')
    return env


ATTENTION_KINDS = ('人机验证', 'OAuth 授权', '账号登录', '第三方后台设置', '权限放行', '邮箱验证',
                   '环境问题', '前置数据', '浏览器崩溃', '浏览器不可用', '外部依赖', '场景本身', '入口能力', '等人处理', '其他')
CAUSE_KINDS = dict(environment='环境问题', precondition='前置数据', dependency='外部依赖',
                   scenario='场景本身', capability='入口能力', human='等人处理')


def open_attention(db, store, *, local, checkout=None, scenes=None):
    """产品内未解决的待人处理，附产出检出与场景适用性。"""
    from .store import loads
    names = machine_names(db)
    rows = db.execute('SELECT * FROM attention WHERE product=? AND resolved_at IS NULL ORDER BY id', (store.product,))
    result = []
    for row in rows:
        item = dict(id=row['id'], kind=row['kind'], text=row['text'], scenarios=json.loads(row['scenarios']),
                    created_by=row['created_by'], created_at=row['created_at'],
                    machine=names.get(row['machine'], row['machine']), checkout=row['checkout'],
                    here=row['machine'] == store.machine['id'], hold=loads(row['hold']), active=None)
        if item['hold']:
            scene = (scenes or {}).get(item['scenarios'][0])
            item['active'] = bool(item['here'] and checkout == row['checkout'] and scene
                                  and scene['fingerprint'] == item['hold']['fingerprint'])
        if local:
            item['work'] = row['work']
        result.append(item)
    return sorted(result, key=lambda item: (not (item['hold'] or {}).get('suspect_defect'), item['id']))


def machine_names(db):
    """机器标识 → 显示名。"""
    return {row['id']: row['name'] for row in db.execute('SELECT id, name FROM machines')}


def insert_attention(db, store, checkout_name, kind, text, *, by, scenarios=(), work=None, hold=None):
    from .store import dumps, now
    return db.insert('INSERT INTO attention(product,machine,checkout,kind,text,scenarios,work,created_by,created_at,hold) '
                     'VALUES (?,?,?,?,?,?,?,?,?,?)',
                     (store.product, store.machine['id'], checkout_name, kind, text, dumps(list(scenarios)), work, by, now(),
                      dumps(hold) if hold else None))


def holds(db, product, machine, checkout, *, key=None):
    from .store import dumps, loads
    sql = ('SELECT id, text, scenarios, hold, note, resolved_at, resolved_by FROM attention '
           'WHERE product=? AND machine=? AND checkout=? AND hold IS NOT NULL')
    params = (product, machine, checkout)
    if key is not None:
        sql += ' AND scenarios=?'
        params += (dumps([key]),)
    return [dict(row, hold=loads(row['hold']), key=loads(row['scenarios'])[0]) for row in db.execute(
        sql, params)]


def consecutive(db, location, key, fingerprint, cause, *, after_seq, before_seq):
    """两条最近的历史 Agent 结果与未执行合并，按业务序号判断是否接续。"""
    from .store import loads
    file, _, scenario = key.partition('#')
    history = [(r['seq'], r['work'], r['cause']) for r in db.execute(
        "SELECT seq, work, cause FROM results WHERE product=? AND machine=? AND checkout=? "
        "AND file=? AND scenario=? AND fingerprint=? AND kind='agent' AND seq<? "
        "ORDER BY seq DESC LIMIT 2", (*location, file, scenario, fingerprint, before_seq))]
    for work in db.execute("SELECT id, seq, result FROM work WHERE product=? AND machine=? AND checkout=? "
                           "AND kind='run' AND result IS NOT NULL AND seq<?", (*location, before_seq)):
        for item in loads(work['result'], {}).get('not_executed', []):
            if item['scenario'] == key and item.get('fingerprint') == fingerprint:
                history.append((item.get('seq', work['seq']), work['id'], item.get('cause')))
    seen = set()
    for number, work_id, category in sorted(history, key=lambda item: item[0], reverse=True):
        if number >= before_seq:
            continue
        if number <= after_seq or category != cause:
            break
        seen.add(work_id if work_id is not None else ('result', number))
        if len(seen) == 2:
            return True
    return False


def register_hold(db, store, checkout, work, item, seq, *, by):
    """与结果或未执行清单在同一事务内调用，调用方已取得序号锁。"""
    from .redaction import business_text
    from .store import dumps
    location = (store.product, store.machine['id'], checkout.name)
    key, fingerprint, cause = (item[k] for k in ('scenario', 'fingerprint', 'cause'))
    existing = [row for row in holds(db, *location, key=key)
                if row['hold']['fingerprint'] == fingerprint and row['hold']['cause'] == cause]
    active = next((row for row in existing if row['resolved_at'] is None), None)
    if active is None and cause in ('environment', 'dependency'):
        last = max((row['hold']['resolved_seq'] for row in existing), default=0)
        if not consecutive(db, location, key, fingerprint, cause, after_seq=last, before_seq=seq):
            return
    suspect = bool(item.get('suspect_defect'))
    text = business_text(store.project, checkout, item['finding'].strip())
    if cause == 'human':
        warnings = [f"#{r['id']}" for r in db.execute(
            "SELECT id, text FROM attention WHERE product=? AND machine=? AND checkout=? AND work=? AND hold IS NULL "
            "AND kind IN ('账号登录','邮箱验证') ORDER BY id", (*location, work))
                    if r['text'].startswith('身份 ') and '次数已达上限' in r['text']]
        if warnings:
            text += '（身份使用次数告警 ' + '、'.join(warnings) + '）'
    if active:
        db.execute('UPDATE attention SET text=?, hold=? WHERE id=?',
                   (text, dumps(dict(active['hold'], suspect_defect=suspect)), active['id']))
    else:
        hold = dict(fingerprint=fingerprint, cause=cause, suspect_defect=suspect, trigger_seq=seq, resolved_seq=None)
        insert_attention(db, store, checkout.name, CAUSE_KINDS[cause], text, by=by, scenarios=[key], work=work, hold=hold)


# ---- 待人处理 ----

def attention_add(store, checkout_name, kind, text, *, by, scenarios=(), work=None):
    from .errors import reject
    if kind not in ATTENTION_KINDS:
        reject(422, 'attention-invalid', 'kind', '种类应为 ' + '、'.join(ATTENTION_KINDS))
    if not isinstance(text, str) or not text.strip():
        reject(422, 'attention-invalid', 'text', '内容不能为空')
    with store.records_tx() as db:
        number = insert_attention(db, store, checkout_name, kind, text.strip(), by=by, scenarios=scenarios, work=work)
    return dict(ok=True, attention=number)


def attention_resolve(store, item_id, *, by, note=None, checkout=None):
    from .errors import reject
    from .redaction import business_text
    from .store import dumps, loads, now
    with store.records_tx() as db:
        db.lock_sequence()
        row = db.one('SELECT * FROM attention WHERE id=? AND product=?', (item_id, store.product))
        if row is None:
            reject(404, 'attention-not-found', 'attention', f'待人处理不存在：#{item_id}')
        hold = loads(row['hold'])
        if hold and not _text(note):
            reject(422, 'attention-invalid', 'note', '解决场景绑定的待人处理须填写非空说明（--note）')
        if row['resolved_at'] is not None:
            return dict(ok=True, attention=item_id, duplicate=True)
        if hold:
            hold['resolved_seq'] = db.next_seq()
            note = business_text(store.project, checkout, note.strip())
        db.execute('UPDATE attention SET resolved_by=?, resolved_at=?, note=?, hold=? WHERE id=?',
                   (by, now(), note, dumps(hold) if hold else None, item_id))
    return dict(ok=True, attention=item_id, resolved_by=by)


# ---- 身份使用计数 ----

def identity_spec(project, identity):
    for name, entry in project.entries.items():
        if isinstance(entry, dict) and entry.get('surface') == 'web':
            for item in entry.get('identities') or []:
                if item['id'] == identity:
                    return name, item
            if identity == 'default' and not entry.get('identities'):
                # 没声明身份的 Web 入口用 default 身份，没有使用上限。
                return name, dict(id='default', label='default')
    from .errors import reject
    reject(404, 'identity-not-found', 'identity', f'没有声明身份 {identity}')


def identity_counts(db, checkout_id, identity):
    from datetime import datetime, timedelta, timezone
    current = datetime.now(timezone.utc)
    day, hour = (current - timedelta(days=1)).isoformat(), (current - timedelta(hours=1)).isoformat()
    def count(kind, since):
        return db.execute('SELECT COUNT(*) FROM identity_events WHERE checkout=? AND identity=? AND kind=? AND recorded_at>=?',
                          (checkout_id, identity, kind, since)).fetchone()[0]
    return dict(logins_per_day=count('login', day), codes_per_hour=count('code', hour), codes_per_day=count('code', day))


def identity_record(project, store, checkout, identity, kind, *, by, work=None):
    """真实登录或请求验证码之前记一次；达到上限时拒绝并登记待人处理。"""
    from .errors import reject
    from .store import now
    if kind not in ('login', 'code'):
        reject(422, 'identity-invalid', 'kind', '应为 login 或 code')
    entry, spec = identity_spec(project, identity)
    limits = spec.get('limits', {})
    # 使用次数是本机状态（不跨机器合并）；到上限时登记的待人处理在业务记录库。
    with store.local_tx() as db:
        counts = identity_counts(db, checkout.id, identity)
        keys = ('logins_per_day',) if kind == 'login' else ('codes_per_hour', 'codes_per_day')
        over = [key for key in keys if key in limits and counts[key] >= limits[key]]
        if not over:
            db.execute('INSERT INTO identity_events(checkout,entry,identity,kind,work,recorded_at) VALUES (?,?,?,?,?,?)',
                       (checkout.id, entry, identity, kind, work, now()))
    if over:
        label = {'logins_per_day': '每天登录', 'codes_per_hour': '每小时验证码', 'codes_per_day': '每天验证码'}
        text = f"身份 {identity} 的{'、'.join(label[k] for k in over)}次数已达上限（" + \
               '、'.join(f'{counts[k]}/{limits[k]}' for k in over) + '），需要人处理后再继续'
        with store.records_tx() as db:
            insert_attention(db, store, checkout.name, '账号登录' if kind == 'login' else '邮箱验证', text, by=by, work=work)
        reject(409, 'identity-limit', 'identity', text)
    with store.local() as db:
        return dict(ok=True, identity=identity, kind=kind, counts=identity_counts(db, checkout.id, identity), limits=limits)


def identity_status(project, store, checkout):
    result = []
    with store.local() as db:
        for name, entry in project.entries.items():
            if isinstance(entry, dict) and entry.get('surface') == 'web':
                for item in entry.get('identities') or []:
                    result.append(dict(entry=name, identity=item['id'], label=item['label'], real=item.get('real', False),
                                       counts=identity_counts(db, checkout.id, item['id']), limits=item.get('limits', {})))
    return result


# ---- 前置数据 ----

def fixture_run(project, store, checkout, *, recipe=None, argv=None, reason=None, params=(), run=None, scenario=None, by,
                environment=None, binding=None):
    """执行配方（或在 adhoc 允许时执行临时命令），留痕写进 fixture_runs 与运行目录；凭据取值遮蔽。

    environment 是运行所选的环境名（不带运行时为“本机”）：配方或临时写入没写明这个环境可用时返回 fixtures-env，不执行。
    binding 是运行准备时固定的 {addresses, credentials}：本机以外的环境按它注入，准备后改了配置也不换地址与账号。
    fixtures.credential_env 的凭据在这个环境里没有取值时同样返回 fixtures-env，不执行。"""
    import subprocess
    from .errors import reject
    from .redaction import redact
    from .store import dumps, now
    declared = project.fixtures
    if declared is None:
        reject(409, 'fixtures-not-declared', 'fixtures', '项目没有声明 fixtures')
    values = {}
    for item in params:
        name, separator, value = item.partition('=')
        if not separator or not name:
            reject(422, 'fixture-invalid', 'param', '参数写成 名=值')
        values[name] = value
    if recipe:
        found = next((r for r in declared['recipes'] if r['name'] == recipe), None)
        if found is None:
            reject(404, 'recipe-not-found', 'recipe', f'没有配方 {recipe}')
        unknown = set(values) - set(found.get('params', {}))
        if unknown:
            reject(422, 'fixture-invalid', 'param', '配方没有这些参数：' + '、'.join(sorted(unknown)))
        command, kind, name = list(found['run']), 'recipe', recipe
    else:
        if not declared.get('adhoc'):
            reject(409, 'adhoc-not-allowed', 'fixtures', '项目没有允许临时写入（fixtures.adhoc），只能使用配方')
        if not argv or not reason:
            reject(422, 'fixture-invalid', 'command', '临时写入须写明 --reason 并在 -- 之后给出命令')
        command, kind, name = list(argv), 'adhoc', None
    from .config import LOCAL
    environment = environment or LOCAL
    allowed = fixture_environments(declared, found if kind == 'recipe' else None)
    if environment not in allowed:
        what = f'配方 {recipe}' if kind == 'recipe' else '临时写入（fixtures exec）'
        written = (found.get('environments') if kind == 'recipe' else declared.get('adhoc_environments'))
        reason_text = (f'写明的可用环境是 {"、".join(allowed)}' if written else
                       f'没有写可用环境，只能在有 adapter 的环境“{LOCAL}”使用')
        reject(409, 'fixtures-env', 'environment', f'{what}：{reason_text}；这次的环境是 {environment}，不执行。'
               f'要在 {environment} 使用，由使用者在 config.yaml 里写明可用环境')
    from .probes import command as resolved
    command = resolved(project, command)
    env = fixture_inputs(project, checkout, environment, binding, {key.upper(): value for key, value in values.items()})
    secrets = project.credential_values(env)
    started = now()
    result = subprocess.run(command, cwd=project.data, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
    output = redact(result.stdout + result.stderr, secrets).decode('utf-8', errors='replace')[-20000:]
    check_output = None
    if kind == 'recipe' and found.get('check') and result.returncode == 0:
        check = subprocess.run(list(found['check']), cwd=project.data, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        check_output = redact(check.stdout + check.stderr, secrets).decode('utf-8', errors='replace')[-8000:]
    record = dict(kind=kind, name=name, reason=reason, scenario=scenario, params=values, command=command, exit_code=result.returncode,
                  output=output, check=check_output, operator=by, started_at=started, finished_at=now())
    shown = json.loads(redact(json.dumps(record, ensure_ascii=False).encode(), secrets))
    with store.local_tx() as db:
        cursor = db.execute('INSERT INTO fixture_runs(work,kind,name,scenario,params,command,exit_code,output,operator,started_at,finished_at) '
                            'VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                            (run, kind, name, scenario, dumps(shown['params']), dumps(shown['command']), result.returncode,
                             shown['output'], by, started, shown['finished_at']))
        number = cursor.lastrowid
        if run:
            row = db.execute('SELECT dir FROM local_work WHERE id=?', (run,)).fetchone()
            if row and row['dir']:
                directory = Path(row['dir']) / 'fixtures'
                directory.mkdir(exist_ok=True)
                (directory / f'{number}.json').write_text(json.dumps(shown, ensure_ascii=False, indent=2), encoding='utf-8')
    if result.returncode:
        reject(422, 'fixture-failed', 'command', f'配方执行失败（退出码 {result.returncode}）：{shown["output"][-300:]}')
    return dict(ok=True, fixture_run=number, **{k: shown[k] for k in ('kind', 'name', 'exit_code', 'check')})
