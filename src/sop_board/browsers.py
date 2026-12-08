"""浏览器代理：身份浏览器是 ego 里的任务空间。

- 每个身份对应 ego 的一份资料（profile，配置在身份的 `profile` 字段）和一个按名字找回的任务空间
  `sop-board <项目> <身份>`；多个身份可以共用一份资料，cookie 与 HTTP 缓存随资料共享，各自有独立的任务空间。
  资料只能由人在 ego 窗口里建立。
- 看板经 `ego-browser nodejs --session <会话>` 运行 assets/ego-driver.js 操作任务空间；ego 不开调试端口，
  执行者只经 `sop-board browser do` 操作，不自己连接浏览器。
- ego 窗口总是有界面。真人登录、人机验证与浏览器权限请求时 ego 把任务空间交给使用者（`browser open --headed`
  或 ego 自己检测到）；人完成后 `browser release` 由看板取回控制，标签页与登录保留。
- 交给与上一次不同的检出时，绕过缓存重新载入该任务空间已打开的页面；不做整份资料的缓存清理（会波及共用资料的
  其他身份与使用者自己的标签页）。
- ego 不可用或任务空间在租约期间消失时记为浏览器不可用，相关 Web 场景在提交时记受阻，并登记待人处理。
"""
import base64
from datetime import datetime, timedelta, timezone
from importlib.resources import files
import json
import re
import shutil
import subprocess
import threading

from .entries import identities as entry_identities, identity_profiles
from .errors import APIError
from .store import dumps, now

DRIVER = 'ego-driver.js'
CALL_SECONDS = 60          # 生命周期操作（找回、打开、交还、关闭）的上限
MAX_CALL_SECONDS = 600     # ego 会话一次脚本的上限（--timeout-ms 最大 600000）
UNAVAILABLE_WINDOW = timedelta(minutes=30)


class EgoError(Exception):
    """ego 调用失败。code：ego-missing、ego-unavailable、profile-missing、profile-mismatch、user-control 等。"""

    def __init__(self, code, message, detail=None):
        super().__init__(message)
        self.code, self.detail = code, detail or {}


def ego_cli():
    return shutil.which('ego-browser')


def ego_info():
    """ego-browser 命令行的位置与版本；没有安装时返回 None。"""
    cli = ego_cli()
    if not cli:
        return None
    try:
        done = subprocess.run([cli, '--version'], capture_output=True, text=True, timeout=10)
        # 输出（写在标准错误）第一行是 “ego-browser 版本”，之后是 chromium 与 node 版本。
        version = ' / '.join(line.strip() for line in (done.stdout.strip() or done.stderr.strip()).splitlines() if line.strip())
    except (OSError, subprocess.SubprocessError):
        version = ''
    return dict(cli=cli, version=version or None)


def require_ego():
    cli = ego_cli()
    if not cli:
        raise APIError(409, 'ego-missing', [dict(field='browser', problem=
            '没有找到 ego-browser 命令：安装 ego lite（https://ego.app）后确认 ego-browser 在 PATH 上')])
    return cli


def identity_order(project):
    """Web 入口实际用到的身份编号（没有声明身份的入口用 default）。"""
    order = []
    for entry in project.entries.values():
        if isinstance(entry, dict) and entry.get('surface') == 'web':
            for identity in entry_identities(entry):
                if identity not in order:
                    order.append(identity)
    return order


def space_name(project, identity):
    return f'sop-board {project.name} {identity}'


def session_id(project, identity):
    """ego 会话编号：1～64 个 a-z、0-9 与 -。"""
    raw = re.sub(r'[^a-z0-9-]+', '-', f'sopb-{project.name}-{identity}'.lower()).strip('-')
    return raw[:64].rstrip('-') or 'sopb'


def profile_for(project, identity):
    profile = identity_profiles(project.entries).get(identity)
    if not profile:
        raise APIError(422, 'browser-profile-missing', [dict(field=identity, problem=
            f'身份 {identity} 没有声明 ego 资料：在 Web 入口的身份里写 profile（未声明身份的入口写在入口的 profile）')])
    return profile


def call(project, identity, request, *, timeout=CALL_SECONDS, session=None):
    """运行一次驱动脚本，返回结果对象。ego 没有安装、没有应答或脚本出错时抛 EgoError。"""
    cli = ego_cli()
    if not cli:
        raise EgoError('ego-missing', '没有找到 ego-browser 命令')
    payload = base64.b64encode(json.dumps(request, ensure_ascii=False).encode()).decode()
    script = files('sop_board').joinpath('assets', DRIVER).read_text(encoding='utf-8').replace('__REQUEST__', payload)
    seconds = max(5, min(int(timeout), MAX_CALL_SECONDS))
    argv = [cli, 'nodejs', '--session', session or session_id(project, identity), '--timeout-ms', str(seconds * 1000)]
    try:
        done = subprocess.run(argv, input=script, capture_output=True, text=True, timeout=seconds + 30)
    except subprocess.TimeoutExpired:
        raise EgoError('ego-unavailable', f'ego 在 {seconds} 秒内没有返回') from None
    except OSError as error:
        raise EgoError('ego-unavailable', f'运行 ego-browser 失败：{error}') from None
    # --session 模式把最后一个表达式的值写到标准错误；两路都找最后一行 JSON。
    for stream in (done.stdout, done.stderr):
        for line in reversed(stream.strip().splitlines()):
            line = line.strip()
            if line.startswith('{'):
                try:
                    return json.loads(line)
                except ValueError:
                    break
    tail = (done.stderr.strip() or done.stdout.strip())[-600:]
    if 'EGO_DEADLINE' in tail:
        raise EgoError('deadline', f'脚本超过 {seconds} 秒，ego 已中止')
    raise EgoError('ego-unavailable', f'ego 没有返回结果（退出码 {done.returncode}）：{tail or "无输出"}')


def checked(result):
    """把驱动脚本报告的失败转成 EgoError。"""
    if result.get('ok'):
        return result
    if result.get('user_control'):
        raise EgoError('user-control', result.get('error') or '任务空间的控制在真人那里', result)
    raise EgoError(result.get('code') or 'ego-failed', result.get('error') or 'ego 操作失败', result)


class Manager:
    """守护进程里的全部身份浏览器（ego 任务空间）。租约整机独占；同一身份的操作串行。

    browser_instances 沿用原表：port 记 ego 任务空间编号（0 表示还没有），profile 记 ego 资料编号，
    state 为 ready（任务空间在）或 exited，crashes 记租约期间的浏览器不可用。"""

    def __init__(self, project, store):
        self.project, self.store = project, store
        self.guard = threading.RLock()
        self.locks = {}
        self.current = {}   # 身份 → 当前操作的页面标签（browser do 脚本里 board.use() 改变它）

    def lock(self, identity):
        with self.guard:
            return self.locks.setdefault(identity, threading.RLock())

    def call(self, identity, request, *, timeout=CALL_SECONDS):
        profile = profile_for(self.project, identity)
        body = dict(request, space=space_name(self.project, identity), profile=profile)
        return call(self.project, identity, body, timeout=timeout)

    def row(self, identity):
        with self.store.local() as db:
            return db.execute('SELECT * FROM browser_instances WHERE identity=?', (identity,)).fetchone()

    def record(self, identity, state, **fields):
        values = dict(state=state, **fields)
        with self.store.local_tx() as db:
            db.execute('INSERT OR IGNORE INTO browser_instances(identity,port,profile,state,headed) VALUES (?,0,?,?,1)',
                       (identity, values.get('profile') or '', state))
            assignments = ', '.join(f'{name}=?' for name in values)
            db.execute(f'UPDATE browser_instances SET {assignments} WHERE identity=?', (*values.values(), identity))

    def found(self, identity, result, checkout=None):
        """驱动脚本找回或建立了任务空间：记下编号、资料与时间。"""
        fields = dict(port=result['space'], profile=result['profile'], pid=None, exited_at=None)
        if result.get('created'):
            fields['started_at'] = now()
        if checkout is not None:
            fields['last_checkout'] = checkout.id
        self.record(identity, 'ready', **fields)
        if result.get('current'):
            self.current[identity] = result['current']

    def unavailable(self, identity, text, *, checkout=None, holder=None):
        """租约期间浏览器不可用：记进 crashes（提交时相关场景记受阻），登记待人处理。
        故障文字在第一次保存之前遮蔽凭据取值与已保存的共享库密码。"""
        from .redaction import redact
        text = redact(str(text).encode(), self.project.credential_values()).decode()
        row = self.row(identity)
        crashes = json.loads(row['crashes']) if row else []
        moment = datetime.now(timezone.utc)
        crashes = [c for c in crashes if datetime.fromisoformat(c['at']) > moment - UNAVAILABLE_WINDOW]
        crashes.append(dict(at=moment.isoformat(), holder=holder or (row['holder'] if row else None), text=text))
        self.record(identity, row['state'] if row else 'exited', crashes=dumps(crashes))
        from .ledger import insert_attention
        try:
            with self.store.records_tx() as db:
                insert_attention(db, self.store, checkout.name if checkout else 'main', '浏览器不可用',
                                 f'身份 {identity} 的 ego 浏览器不可用：{text}', by='sop-board')
        except Exception as error:  # noqa: BLE001
            import sys
            print(f'浏览器不可用没能登记待人处理：{error}', file=sys.stderr)

    # ---- 租约（整机独占） ----

    def busy(self, identity, holder):
        """身份被别的持有者占用时返回说明与持有者，否则 None。"""
        row = self.row(identity)
        if row and row['holder'] and row['holder'] != holder:
            return self.occupied(identity, row['holder'])
        return None

    def occupied(self, identity, holder):
        details = dict(kind='identity', identity=identity)
        message = f'身份 {identity} 的浏览器'
        if holder == 'human':
            return (message + f'正由真人登录占用；真人完成后运行 sop-board browser release --identity {identity} 交还'
                    '（标签页保持打开，运行直接沿用）', dict(details, holder='human'))
        kind, _, number = holder.partition(':')
        if kind == 'run' and number.isdigit():
            run = int(number)
            with self.store.local() as db:
                row = db.execute('SELECT session FROM local_work WHERE id=?', (run,)).fetchone()
            session = row['session'] if row else None
            owner = f'运行 #{run}' + (f'（会话 {session}）' if session else '')
            return f'{message}正被{owner}占用', dict(details, run=run, session=session)
        return f'{message}正由 {holder} 使用', details

    def lease(self, checkout, identities, holder, *, url=None):
        """为一次运行取得身份浏览器；返回 身份 → dict(space、profile) 或 dict(problem)。

        真人租约或其他持有者占用时 browser-busy。任务空间的控制在真人那里、ego 不可用或资料不存在时返回 problem，
        不抛错。交给与上一次不同的检出时绕过缓存重新载入已打开的页面。"""
        result = {}
        with self.guard:
            for identity in identities:
                profile_for(self.project, identity)
                conflict = self.busy(identity, holder)
                if conflict:
                    problem, owner = conflict
                    raise APIError(409, 'browser-busy', [dict(field=identity, problem=problem)], holder=owner)
            taken = []
            for identity in identities:
                self.set_holder(identity, holder)
                taken.append(identity)
                with self.lock(identity):
                    try:
                        found = checked(self.call(identity, dict(op='ensure', url=url, current=self.current.get(identity))))
                        row = self.row(identity)
                        if not found.get('created') and (row is None or row['last_checkout'] != checkout.id):
                            checked(self.call(identity, dict(op='refresh')))
                        self.found(identity, found, checkout)
                        result[identity] = dict(space=found['space'], profile=found['profile_name'])
                    except EgoError as error:
                        if error.code == 'user-control':
                            # 与真人租约一样：控制在真人那里时不分配，先交还已取得的身份。
                            for name in taken:
                                with self.store.local_tx() as db:
                                    db.execute('UPDATE browser_instances SET holder=NULL WHERE identity=? AND holder=?', (name, holder))
                            raise APIError(409, 'browser-busy', [dict(field=identity, problem=self.problem_text(identity, error))]) from None
                        result[identity] = dict(problem=self.problem_text(identity, error))
        return result

    def problem_text(self, identity, error):
        if error.code == 'user-control':
            return (f'身份 {identity} 的 ego 任务空间正由真人操作（{error.detail.get("ownership") or "已交给使用者"}）；'
                    f'真人完成后运行 sop-board browser release --identity {identity} 交还')
        if error.code == 'profile-missing':
            return f'{error}；请使用者在 ego 窗口里建立这份资料'
        return f'身份 {identity} 的 ego 浏览器不可用：{error}'

    def set_holder(self, identity, holder):
        with self.store.local_tx() as db:
            db.execute("INSERT OR IGNORE INTO browser_instances(identity,port,profile,state,headed) VALUES (?,0,'','exited',1)",
                       (identity,))
            db.execute('UPDATE browser_instances SET holder=? WHERE identity=?', (holder, identity))

    def release(self, holder):
        with self.store.local_tx() as db:
            db.execute('UPDATE browser_instances SET holder=NULL WHERE holder=?', (holder,))

    def crashes_since(self, holder, since):
        """该持有者租约期间记录的浏览器不可用：身份 → [记录]。"""
        result = {}
        with self.store.local() as db:
            for row in db.execute('SELECT identity, crashes FROM browser_instances'):
                found = [c for c in json.loads(row['crashes']) if c['at'] >= since and c.get('holder') == holder]
                if found:
                    result[row['identity']] = found
        return result

    # ---- 真人操作 ----

    def check_open(self, identity):
        """browser open 能不能进行：被运行占着时抛错；返回该身份的记录。"""
        with self.guard:
            profile_for(self.project, identity)
            row = self.row(identity)
            if row and row['holder'] and row['holder'] != 'human':
                problem, owner = self.occupied(identity, row['holder'])
                raise APIError(409, 'browser-busy', [dict(field=identity, problem=problem)], holder=owner)
            return row

    def open(self, checkout, identity, *, headed, url=None):
        """找回或建立任务空间并打开地址；headed 时交给真人（ego 窗口总是有界面，headed 表示真人租约）。"""
        require_ego()
        with self.guard, self.lock(identity):
            self.check_open(identity)
            try:
                result = self.call(identity, dict(op='open', url=url, hand=headed, current=self.current.get(identity)),
                                   timeout=120)
                if result.get('user_control'):
                    if not headed:
                        raise APIError(409, 'browser-user-control', [dict(field=identity, problem=self.problem_text(
                            identity, EgoError('user-control', result.get('error', ''), result)))])
                    # 已经在真人那里：只取得真人租约。
                    self.set_holder(identity, 'human')
                    return self.status(identity)
                checked(result)
            except EgoError as error:
                raise APIError(409, 'browser-unavailable', [dict(field=identity, problem=self.problem_text(identity, error))]) from None
            self.found(identity, result, checkout)
            if headed:
                self.set_holder(identity, 'human')
            return self.status(identity)

    def release_identity(self, identity):
        with self.store.local_tx() as db:
            db.execute('UPDATE browser_instances SET holder=NULL WHERE identity=?', (identity,))

    def handover(self, identity):
        """真人交还：看板取回任务空间的控制（ego 自己交给真人的也一样），标签页与登录保留。

        真人租约随之解除；运行持有的身份（运行中途 ego 把控制交给了真人）租约不变，运行接着用。"""
        require_ego()
        with self.guard, self.lock(identity):
            profile_for(self.project, identity)
            row = self.row(identity)
            try:
                result = checked(self.call(identity, dict(op='release')))
            except EgoError as error:
                raise APIError(409, 'browser-unavailable', [dict(field=identity, problem=self.problem_text(identity, error))]) from None
            if not result.get('missing'):
                self.found(identity, result)
            if not row or row['holder'] in (None, 'human'):
                self.release_identity(identity)
            return self.status(identity)

    def close(self, identity):
        """结束任务空间（关闭看板打开的标签页）；资料里的 cookie 与登录保留，按标签页保存的登录随之结束。"""
        require_ego()
        with self.guard, self.lock(identity):
            conflict = self.busy(identity, 'human')
            if conflict:
                problem, owner = conflict
                raise APIError(409, 'browser-busy', [dict(field=identity, problem=problem)], holder=owner)
            try:
                result = checked(self.call(identity, dict(op='close')))
            except EgoError as error:
                raise APIError(409, 'browser-unavailable', [dict(field=identity, problem=self.problem_text(identity, error))]) from None
            receipt = result.get('receipt') or {}
            closed = result.get('missing') or receipt.get('closedSpace')
            self.record(identity, 'exited' if closed else 'ready', exited_at=now() if closed else None, holder=None)
            self.current.pop(identity, None)
            status = self.status(identity)
            if not closed:
                status['note'] = '任务空间里还有使用者自己打开的标签页，ego 没有关闭这个任务空间'
            return status

    def status(self, identity=None):
        with self.store.local() as db:
            names = {r['id']: r['name'] for r in db.execute('SELECT id, name FROM checkouts')}
            rows = {row['identity']: dict(row) for row in db.execute('SELECT * FROM browser_instances ORDER BY identity')}
        declared = identity_profiles(self.project.entries)
        wanted = [identity] if identity else sorted(set(declared) | set(rows))
        live, error = {}, None
        if ego_cli():
            try:
                reply = call(self.project, 'board', dict(op='status', names=[space_name(self.project, i) for i in wanted]),
                             session=session_id(self.project, 'board'))
                live = {item['name']: item for item in reply.get('spaces', [])}
            except EgoError as exc:
                error = str(exc)
        result = []
        for name in wanted:
            row = rows.get(name) or dict(identity=name, holder=None, state='exited', crashes='[]', last_checkout=None)
            item = live.get(space_name(self.project, name), {})
            result.append(dict(
                identity=name, profile=declared.get(name), space_name=space_name(self.project, name),
                space=item.get('space'), ownership=item.get('ownership'), tabs=item.get('tabs'),
                alive=bool(item) and not item.get('missing'), holder=row.get('holder'),
                last_checkout=names.get(row.get('last_checkout')), unavailable=json.loads(row.get('crashes') or '[]')))
        return dict(ego=ego_info(), ego_error=error, browsers=result)

    # ---- 守护进程启停 ----

    def recover(self, handover=None):
        """守护进程启动：任务空间在 ego 里，不随看板停止；租约清空，restart 交接下来的租约照旧有效。"""
        kept = {item['identity']: item.get('holder') for item in (handover or {}).get('browsers', [])}
        with self.store.local_tx() as db:
            db.execute('UPDATE browser_instances SET holder=NULL, pid=NULL')
            for identity, holder in kept.items():
                if holder:
                    db.execute('UPDATE browser_instances SET holder=? WHERE identity=?', (holder, identity))

    def handover_report(self, handover):
        """restart 交接下来的浏览器：任务空间在 ego 里一直保留，按记录报告。"""
        return [dict(identity=item.get('identity'), space=item.get('space'), holder=item.get('holder'), state='adopted',
                     headed=True, reason=None) for item in (handover or {}).get('browsers', [])]

    def alive_instances(self):
        """有任务空间的身份：编号、资料、租约持有者与最近一次交给的检出。ego 窗口总是有界面，停止看板时都保留。"""
        with self.store.local() as db:
            names = {r['id']: r['name'] for r in db.execute('SELECT id, name FROM checkouts')}
            rows = list(db.execute("SELECT * FROM browser_instances WHERE state='ready'"))
        return [dict(identity=r['identity'], space=r['port'], profile=r['profile'], headed=True, holder=r['holder'],
                     last_checkout=names.get(r['last_checkout'])) for r in rows]

    def shutdown(self, *, handover=False):
        """任务空间在 ego 里，看板停止或重启都不关闭；返回保留的身份。"""
        return self.alive_instances()


# ---- 守护进程挂载与本机令牌接口 ----

def attach(app):
    from . import extensions
    app.browsers = Manager(app.project, app.store)
    extensions.RECOVER.append(lambda app: app.browsers.recover(app.handed_over))
    extensions.CLOSE.append(lambda app: app.browsers.shutdown(handover=app.handover))


def _entry_url(app, addresses):
    """真人登录窗口打开的地址：第一个 Web 入口在所选环境中的地址。"""
    for entry in app.project.entries.values():
        if isinstance(entry, dict) and entry.get('surface') == 'web' and entry.get('address_env') in addresses:
            return addresses[entry['address_env']]
    return None


def _has_web_address(app, environment):
    """所选环境里有带地址的 Web 入口时，有界面窗口才有入口地址可开：本机要有 adapter.env，其他环境要声明这个地址。"""
    webs = [entry['address_env'] for entry in app.project.entries.values()
            if isinstance(entry, dict) and entry.get('surface') == 'web' and entry.get('address_env')]
    if environment['local']:
        return bool(environment['adapter'].get('env')) and bool(webs)
    return any(name in environment['addresses'] for name in webs)


def _register():
    from .server import json_response, route

    def checkout_of(app, request):
        return app.checkout(request.json_field('checkout'))

    @route('POST', '/local/browser/lease', 'token')
    def lease(app, request):
        checkout = checkout_of(app, request)
        identities = request.json_field('identities') or ['default']
        holder = request.json_field('holder')
        if not isinstance(holder, str) or not holder:
            raise ValueError('须提供租约持有者')
        return json_response(dict(ok=True, browsers=app.browsers.lease(checkout, identities, holder,
                                                                       url=request.json_field('url'))))

    @route('POST', '/local/browser/release', 'token')
    def release(app, request):
        return json_response(dict(ok=True, browser=app.browsers.handover(request.json_field('identity') or 'default')))

    @route('POST', '/local/browser/crashes', 'token')
    def crashes(app, request):
        return json_response(dict(ok=True, crashes=app.browsers.crashes_since(
            request.json_field('holder'), request.json_field('since') or '')))

    @route('POST', '/local/browser/open', 'token')
    def open_(app, request):
        checkout = checkout_of(app, request)
        identity = request.json_field('identity') or 'default'
        headed = bool(request.json_field('headed'))
        url = request.json_field('url')
        environment = None
        if headed:
            # 所有有界面的请求先选定环境（多个环境没给、名称未声明时拒绝），再决定打开什么；
            # 带 --url 时打开这个地址，不拉起任何环境。
            app.reload()
            target = app.project.choose_environment(request.json_field('environment'))
            environment = dict(name=target['name'], checkout=None, started=False)
        if headed and not url:
            if _has_web_address(app, target):
                # 先核对身份，免得白等环境。
                app.browsers.check_open(identity)
                if target['local']:
                    # 本机：环境没在运行时先拉起（使用者 2026-11-13）。
                    checkout, started = app.gate.window_checkout(checkout)
                    url = _entry_url(app, app.envs.status(checkout).get('address_env', {}))
                    environment = dict(name=target['name'], checkout=checkout.name, started=started)
                else:
                    # 别的环境看板不启停：直接打开声明的入口地址。
                    url = _entry_url(app, target['addresses'])
                    environment = dict(name=target['name'], checkout=None, started=False)
        browser = app.browsers.open(checkout, identity, headed=headed, url=url)
        return json_response(dict(ok=True, browser=browser, url=url, environment=environment))

    @route('POST', '/local/browser/close', 'token')
    def close(app, request):
        return json_response(dict(ok=True, browser=app.browsers.close(request.json_field('identity') or 'default')))

    @route('POST', '/local/browser/status', 'token')
    def status(app, request):
        return json_response(dict(ok=True, **app.browsers.status(request.json_field('identity'))))


_register()
