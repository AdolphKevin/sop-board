"""运行准备的排队与资源分配。

一台机器一套本机环境（环境“本机”，adapter 拉起），多个运行轮流用、并行用：
- 环境由检出的 prepared 运行占住；port_step 为 0 时只有一套环境，别的检出等它空闲，空闲时直接换过去。
- 身份租约整机独占：同一个身份同一时刻只给一个运行或一位真人。
- 有服务被某个运行停着，或代码变了要重启环境而还有别的运行在用时，新运行等着。
选了别的环境的运行不占用、不等本机环境（看板不启停那个环境），只按身份租约排队。

run prepare 先在本机库登记运行（占住范围内的场景），再调 /local/run/acquire 一次取得环境与身份。
条件满足、前面也没有冲突的等待者就分配；否则不带 --wait 立即返回 env-busy / browser-busy，带 --wait 时排队。
队列只在守护进程内存里，按到达先后；等待者按会话编号识别，请求结束后 GRACE 秒内同一会话再来保留原位置。
"""
from datetime import datetime, timezone
import threading
import time

from . import probes, workdirs
from .errors import APIError

GRACE = 60


class Waiter:
    def __init__(self, session, checkout, run, identities, pid, local=True):
        self.session, self.checkout, self.run, self.pid, self.local = session, checkout, run, pid, local
        self.identities = set(identities)
        self.since = datetime.now(timezone.utc)
        self.active, self.ended = True, None

    def public(self, position):
        return dict(position=position, checkout=self.checkout.name, run=self.run, session=self.session,
                    identities=sorted(self.identities), waited=int((datetime.now(timezone.utc) - self.since).total_seconds()),
                    waiting=self.active)


class Gate:
    def __init__(self, app):
        self.app = app
        self.cond = threading.Condition()
        self.queue = []
        self.granted = {}   # 已分配、运行目录还没写好的运行 → 检出 id

    # ---- 现状 ----

    def shared_environment(self):
        return not self.app.project.adapter.get('port_step', 0)

    def holders(self, exclude=None):
        """占用本机环境的运行 → 检出 id：选了“本机”、已准备好的 prepared 运行，加上刚分配、运行目录还没写好的。"""
        from .envs import local_runs
        with self.app.store.local() as db:
            rows = local_runs(db)
        prepared = {r['id']: r['checkout'] for r in rows}
        result = {r['id']: r['checkout'] for r in rows if r['dir']}
        for run, checkout in list(self.granted.items()):
            if run in prepared:
                result[run] = checkout
            else:
                self.granted.pop(run, None)
        result.pop(exclude, None)
        return result

    def stopped_services(self, exclude=None):
        """被 prepared 运行停着的服务：[(服务, 运行, 检出 id)]。"""
        with self.app.store.local() as db:
            rows = db.execute("SELECT e.work, e.service, e.action, e.checkout FROM service_events e "
                              "JOIN local_work w ON w.id=e.work WHERE w.status='prepared' ORDER BY e.id").fetchall()
        last = {}
        for row in rows:
            last[row['work'], row['service']] = (row['action'], row['checkout'])
        return [(service, work, checkout) for (work, service), (action, checkout) in last.items()
                if action == 'stop' and work != exclude]

    def names(self):
        with self.app.store.local() as db:
            return {r['id']: r['name'] for r in db.execute('SELECT id, name FROM checkouts')}

    def snapshot(self):
        """给工作台“验收环境和统计”：本机环境当前由哪个分支上的哪些运行与身份在用、谁在等（选了别的环境的运行不占用本机环境，不列在这里）。
        页面只写分支名，不写检出。"""
        from .checkouts import branch_of
        from .status import branch_label
        branches = {c.id: branch_label(branch_of(self.app.project, c)) for c in self.app.checkouts()}
        where = lambda checkout_id: branches.get(checkout_id, branch_label(None))
        with self.cond:
            self.expire()
            holders = self.holders()
            with self.app.store.local() as db:
                leases = {r['identity']: r['holder'] for r in db.execute('SELECT identity, holder FROM browser_instances WHERE holder IS NOT NULL')}
            runs = [dict(run=run, branch=where(checkout), identities=sorted(i for i, h in leases.items() if h == f'run:{run}'))
                    for run, checkout in sorted(holders.items())]
            waiting = [dict(w.public(i + 1), branch=where(w.checkout.id)) for i, w in enumerate(self.queue)]
            for item in waiting:
                del item['checkout']
            return dict(holder=dict(branches=sorted({item['branch'] for item in runs}), runs=runs), waiting=waiting)

    # ---- 排队 ----

    def expire(self):
        moment = time.monotonic()
        self.queue = [w for w in self.queue if w.active or moment - w.ended < GRACE]

    def check(self, checkout, run, identities, digest, waiter, *, reserved=False, local=True):
        """能分配就返回 None；否则返回 (错误码, 说明, 占用者)。调用方持有 self.cond。

        local 为假（运行选了本机以外的环境）时只核对身份与排在前面的身份等待者。"""
        holders, names = self.holders(exclude=run), self.names()
        shared = self.shared_environment() and local
        if not local:
            holders = {}
        if shared:
            others = sorted(r for r, c in holders.items() if c != checkout.id)
            if others:
                owner = names.get(holders[others[0]])
                return ('env-busy', f"环境正由检出 {owner} 的运行 {'、'.join(f'#{r}' for r in others)} 使用",
                        dict(kind='environment', checkout=owner, runs=others))
        for service, work, owner in (self.stopped_services(exclude=run) if local else []):
            if shared or owner == checkout.id:
                return ('env-busy', f'服务 {service} 正被运行 #{work} 停着，它提交、放弃或启动服务之后才能在这套环境上准备新的运行',
                        dict(kind='service', service=service, run=work))
        same = sorted(r for r, c in holders.items() if shared or c == checkout.id)
        environment = self.app.envs.environment(checkout) if local else None
        if same and digest and environment.alive() and environment.digest and environment.digest != digest:
            return ('env-busy', f"本检出的代码变了，环境要重启，而运行 {'、'.join(f'#{r}' for r in same)} 还在用它",
                    dict(kind='restart', runs=same))
        for identity in sorted(identities):
            conflict = self.app.browsers.busy(identity, f'run:{run}')
            if conflict:
                problem, holder = conflict
                return ('browser-busy', problem, holder)
        ahead = self.queue if waiter is None else self.queue[:self.queue.index(waiter)]
        for other in ahead:
            if other.session == (waiter.session if waiter else None):
                continue
            if shared and other.local and other.checkout.id != checkout.id:
                if reserved:
                    continue  # 别的检出要等本轮释放环境，不能在此反过来让它先拿身份。
                return ('env-busy', f'前面有检出 {other.checkout.name} 的会话 {other.session} 在等环境',
                        dict(kind='queue', checkout=other.checkout.name, session=other.session))
            common = other.identities & set(identities)
            if common:
                return ('browser-busy', f"前面有会话 {other.session} 在等身份 {'、'.join(sorted(common))}",
                        dict(kind='queue', checkout=other.checkout.name, session=other.session, identities=sorted(common)))
        return None

    def busy_error(self, verdict, waiter):
        code, problem, holder = verdict
        queue = [w.public(i + 1) for i, w in enumerate(self.queue)]
        position = self.queue.index(waiter) + 1 if waiter in self.queue else None
        return APIError(409, code, [dict(field='environment' if code == 'env-busy' else 'identity', problem=problem)],
                        holder=holder, queue=queue, position=position)

    def wait_for(self, checkout, run, identities, *, session, pid, wait, deadline, digest, reserved=False, local=True):
        from .daemon import alive
        with self.cond:
            self.expire()
            waiter = next((w for w in self.queue if w.session == session), None)
            while True:
                verdict = self.check(checkout, run, identities, digest, waiter, reserved=reserved, local=local)
                if verdict is None:
                    if waiter in self.queue:
                        self.queue.remove(waiter)
                    if local:
                        self.granted[run] = checkout.id
                    return
                if wait > 0 and waiter is None:
                    waiter = Waiter(session, checkout, run, identities, pid, local)
                    self.queue.append(waiter)
                if waiter is not None:
                    waiter.active, waiter.ended = True, None
                    waiter.run, waiter.identities = run, set(identities)
                remaining = deadline - time.monotonic()
                if wait <= 0 and waiter is not None:
                    # 不带 --wait 再来：这个会话不再排队，放弃保留的位置。
                    self.queue.remove(waiter)
                    waiter = None
                if wait <= 0 or remaining <= 0 or (pid and not alive(pid)):
                    if waiter is not None:
                        waiter.active, waiter.ended = False, time.monotonic()
                    raise self.busy_error(verdict, waiter)
                self.cond.wait(timeout=min(1.0, remaining))

    def acquire(self, checkout, run, identities, *, session, pid, wait, digest, candidates, url=None, extra=(), environment=None,
                binding=None):
        """先取得环境，再按探测后留下的入口分配浏览器身份。

        environment 是运行所选的环境名：“本机”照旧排队、切换与拉起；其他环境不碰任何环境，只按身份排队。
        本机以外的环境在这里一次取定本轮的绑定（入口地址与凭据来源）：由看板启动的运行带来启动时固定的 binding，
        手动准备的取当前声明；之后的探测与写进 prepare.json 的都是这一份，等待期间改设置不影响本轮。"""
        from . import runs
        from .envs import missing_addresses
        project = self.app.project
        project.reload()
        target = project.choose_environment(environment)
        local = target['local']
        if not local and binding is not None:
            target = dict(target, addresses=dict(binding['addresses']), credentials=dict(binding['credentials']))
        entries = {item['entry']: project.entries[item['entry']] for item in candidates}
        has_probes = any('probe' in entry for entry in entries.values())
        deadline = time.monotonic() + max(0, wait)
        options = dict(session=session, pid=pid, wait=wait, deadline=deadline, digest=digest, local=local)
        self.wait_for(checkout, run, [] if has_probes else identities, **options)
        try:
            switched = None
            if local:
                switched = self.switch_to(checkout)
                with self.app.envs.lock(checkout):
                    state = self.app.envs.up(checkout)
                    reports = probes.batch(self.app.envs, checkout, entries, environment=target['name'])
            else:
                state = dict(state='external', address_env=dict(target['addresses']), variables=dict(target['addresses']),
                             services=[], not_running=[], missing_address_env=missing_addresses(project, target['addresses']))
                reports = probes.batch(self.app.envs, checkout, entries, environment=target['name'], binding=target)
            environment = dict(state, name=target['name'], about=target['about'], local=local,
                               credentials=dict(target['credentials']))
            skipped = probes.excluded(candidates, reports)
            if has_probes:
                failed = {p['entry'] for p in reports if p['status'] == 'unhealthy'}
                # 点名另外取得的身份（--with-identity）不属于本轮入口，入口探测不通过也照常分配。
                remaining = runs.web_identities(entry for name, entry in entries.items() if name not in failed) | set(extra)
                identities = set(identities) & remaining
                if identities:
                    self.wait_for(checkout, run, identities, reserved=True, **options)
            browsers = self.app.browsers.lease(checkout, sorted(identities), f'run:{run}', url=url) if identities else {}
            directory = workdirs.create(self.app.project.data / 'runs', run)
            probes.append(directory, 'prepare', reports)
        except BaseException:
            with self.cond:
                self.granted.pop(run, None)
                self.cond.notify_all()
            raise
        return dict(environment=environment, browsers=browsers, directory=str(directory),
                    switched_from=switched,
                    probes=reports, probe_skipped=skipped)

    def switch_to(self, checkout):
        """port_step 为 0 时：别的检出的环境没有运行在用，就停掉它，把环境换给 checkout。返回原来的检出名。"""
        if not self.shared_environment():
            return None
        switched = None
        for name in self.app.envs.running():
            if name != checkout.name:
                self.app.envs.down(self.app.checkout(name))
                switched = name
        return switched

    def window_checkout(self, checkout):
        """有界面窗口要打开入口地址：返回 (提供入口地址的检出, 是否刚为它拉起环境)。

        本检出的环境在运行就用它。各检出共用端口时，别的检出的环境在运行，入口地址相同，直接用它、不切换；
        没有环境在运行而别的检出有 prepared 运行时不拉起本检出的环境（会把它们的代码换掉），返回 env-busy。
        其余情况拉起本检出的环境并等就绪（同 env up）。"""
        envs = self.app.envs
        self.app.project.require_local('为真人窗口拉起本机环境')
        if envs.environment(checkout).alive():
            return checkout, False
        if self.shared_environment():
            running = envs.running()
            if running:
                return self.app.checkout(running[0]), False
            with self.cond:
                holders = self.holders()
            others = sorted(r for r, c in holders.items() if c != checkout.id)
            if others:
                owner = self.names().get(holders[others[0]])
                raise APIError(409, 'env-busy', [dict(field='environment', problem=
                    f"环境没在运行，检出 {owner} 的运行 {'、'.join(f'#{r}' for r in others)} 还要用它，"
                    f"不为本检出拉起；等它们提交或放弃后再开，或带 --url 只打开窗口")],
                    holder=dict(kind='environment', checkout=owner, runs=others))
        envs.up(checkout)
        return checkout, True

    def wake(self):
        with self.cond:
            self.cond.notify_all()

    def recover(self):
        """守护进程启动时：清掉没写好运行目录、又已过了两分钟的 prepared 运行（准备它的命令已经不在了），释放它们的租约。"""
        cutoff = datetime.now(timezone.utc).timestamp() - 120
        with self.app.store.local_tx() as db:
            for row in db.execute("SELECT id, created_at FROM local_work WHERE kind='run' AND status='prepared' AND dir=''").fetchall():
                try:
                    created = datetime.fromisoformat(row['created_at']).timestamp()
                except ValueError:
                    created = 0
                if created < cutoff:
                    db.execute('UPDATE browser_instances SET holder=NULL WHERE holder=?', (f"run:{row['id']}",))
                    db.execute('DELETE FROM local_work WHERE id=?', (row['id'],))


def attach(app):
    from . import extensions
    app.gate = Gate(app)
    extensions.RECOVER.append(lambda app: app.gate.recover())


def _register():
    from .server import json_response, route

    @route('POST', '/local/run/acquire', 'token')
    def acquire(app, request):
        checkout = app.checkout(request.json_field('checkout'))
        run = request.json_field('run')
        if type(run) is not int:
            raise ValueError('须给出运行编号')
        identities = request.json_field('identities') or []
        result = app.gate.acquire(checkout, run, identities, session=request.json_field('session') or f'run:{run}',
                                  pid=request.json_field('pid'), wait=int(request.json_field('wait') or 0),
                                  digest=request.json_field('digest'), url=request.json_field('url'),
                                  candidates=request.json_field('candidates') or [],
                                  extra=request.json_field('extra') or [], environment=request.json_field('environment'),
                                  binding=request.json_field('binding'))
        return json_response(dict(ok=True, **result))


_register()
