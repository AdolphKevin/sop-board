"""经看板操作身份浏览器：身份浏览器是 ego 任务空间，执行者写 ego 原生脚本。

执行会话不自己接入浏览器、不选任务空间：提交一段 ego 脚本（异步函数体，可用 page、task、board、console），
看板核对本轮运行持有该身份，在该身份的 ego 会话里运行（assets/ego-driver.js），再取当前标签页的页面结构与截图。
每次调用记进运行目录的 steps.jsonl（脚本原文脱敏），页面结构与截图存为 steps/<n>.txt、steps/<n>.png。
"""
import json
from pathlib import Path
import threading

from . import browsers, progress, redaction
from .errors import reject
from .store import now

TIMEOUT = 60
MAX_TIMEOUT = 540          # ego 会话一次脚本最长 600 秒，留出取页面结构与截图的时间
MAX_SCRIPT = 200_000
INLINE_LIMIT = 20000
RECORD = 'steps.jsonl'


def validate(script):
    if not isinstance(script, str) or not script.strip():
        reject(422, 'invalid-arguments', 'script', '须给出一段 ego 脚本（异步函数体，可用 page、task、board、console）')
    if len(script) > MAX_SCRIPT:
        reject(422, 'invalid-arguments', 'script', f'脚本超过 {MAX_SCRIPT} 个字符')


def text_of(value):
    if value is None:
        return ''
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1)


class Driver:
    def __init__(self, app):
        self.app = app
        self.guard = threading.Lock()
        self.locks = {}

    def lock(self, key):
        with self.guard:
            return self.locks.setdefault(key, threading.Lock())

    def perform(self, context, work, identity, script, *, region=None, depth=None, shot=False, snapshot=True,
                timeout=TIMEOUT):
        from . import runs
        validate(script)
        run_id, directory = work['id'], Path(work['dir'])
        holder = f'run:{run_id}'
        with context.store.local() as db:
            row = db.execute('SELECT holder FROM browser_instances WHERE identity=?', (identity,)).fetchone()
        if row is None or row['holder'] != holder:
            reject(409, 'browser-not-held', 'identity', f'运行 #{run_id} 没有持有身份 {identity} 的浏览器')
        manager = self.app.browsers
        # 页面结构、返回文字、日志、地址与标题在落盘和返回之前都按遮蔽清单（加上运行绑定的来源变量）遮蔽凭据取值。
        secrets = self.app.project.credential_values(also=runs.bound_sources(work))
        hide = lambda text: redaction.redact(text.encode(), secrets).decode()
        hide_value = lambda value: json.loads(redaction.redact(json.dumps(value, ensure_ascii=False).encode(), secrets))
        with manager.lock(identity):
            scenarios = [item['scenario'] for item in progress.in_progress(progress.read(work))]
            with self.lock(('record', run_id)):
                number = sum(1 for _ in (directory / RECORD).open(encoding='utf-8')) + 1 if (directory / RECORD).exists() else 1
            store = directory / 'steps'
            store.mkdir(exist_ok=True)
            shot_file = store / f'{number}.png'
            request = dict(op='do', script=script, current=manager.current.get(identity), timeout_ms=timeout * 1000,
                           shot=str(shot_file) if shot else None,
                           snapshot=dict(region=region, depth=depth) if snapshot else None)
            started = now()
            try:
                outcome = manager.call(identity, request, timeout=timeout + 45)
            except browsers.EgoError as error:
                if error.code == 'deadline':
                    reject(504, 'browser-script-timeout', 'script', f'一次调用超过 {browsers.MAX_CALL_SECONDS} 秒没有结束，ego 已中止；'
                           '分成几次调用，页面状态以下一次取到的页面结构为准')
                manager.unavailable(identity, hide(str(error)), checkout=context.checkout, holder=holder)
                reject(409, 'browser-unavailable', 'identity', hide(manager.problem_text(identity, error)))
            if not outcome.get('ok'):
                failure = hide(str(outcome.get('error') or ''))
                if outcome.get('user_control'):
                    reject(409, 'browser-user-control', 'identity', self.user_control_text(identity, failure))
                if outcome.get('code') in ('profile-missing', 'profile-mismatch'):
                    reject(409, 'browser-unavailable', 'identity', failure)
                manager.unavailable(identity, failure, checkout=context.checkout, holder=holder)
                reject(409, 'browser-unavailable', 'identity', f"身份 {identity} 的 ego 浏览器不可用：{failure}")
            manager.found(identity, outcome)
            run = outcome.get('run') or {}
            output = hide(text_of(run.get('value')) if run.get('ok') else run.get('error', ''))
            files, final = {}, None
            taken = outcome.get('snapshot')
            if snapshot and taken:
                if taken.get('text') is not None:
                    text = hide(taken['text'])
                    (store / f'{number}.txt').write_text(text + '\n', encoding='utf-8')
                    files['snapshot'] = f'steps/{number}.txt'
                    final = dict(text=text[:INLINE_LIMIT], file=files['snapshot'], truncated=len(text) > INLINE_LIMIT)
                else:
                    final = dict(text=None, file=None, truncated=False, error=hide(taken.get('error', ''))[:500])
            if shot and shot_file.exists():
                files['screenshot'] = f'steps/{number}.png'
            result = dict(ok=bool(run.get('ok')), output=output[:INLINE_LIMIT], logs=hide_value(run.get('logs') or []))
            if len(output) > INLINE_LIMIT:
                (store / f'{number}.out.txt').write_text(output, encoding='utf-8')
                result.update(output_file=f'steps/{number}.out.txt', truncated=True)
            if run.get('timed_out'):
                result['timed_out'] = True
            page = hide_value(outcome.get('page') or {})
            line = dict(n=number, at=started, identity=identity, command=['script', hide(script)], ok=result['ok'],
                        duration_ms=run.get('ms', 0), url=page.get('url'), scenarios=scenarios, **files)
            if not result['ok']:
                line['error'] = output[:1000]
            with self.lock(('record', run_id)), (directory / RECORD).open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(line, ensure_ascii=False) + '\n')
        response = dict(ok=True, run=run_id, identity=identity, n=number, space=outcome.get('space'),
                        current=outcome.get('current'), tabs=hide_value(outcome.get('tabs')), result=result, page=page, snapshot=final,
                        screenshot=files.get('screenshot'), in_progress=scenarios, warnings=runs.touch(context, run_id))
        if outcome.get('user_control'):
            response['user_control'] = self.user_control_text(identity, outcome['user_control'])
        if outcome.get('screenshot_error'):
            response['screenshot_error'] = hide(str(outcome['screenshot_error']))
        return response

    @staticmethod
    def user_control_text(identity, reason):
        return (f'ego 把身份 {identity} 的任务空间交给了真人（{(reason or "").strip()[:300]}）。'
                f'浏览器权限、人机验证或登录由人在 ego 窗口里处理，处理完运行 sop-board browser release --identity {identity} 交还，'
                f'之后重做被打断的操作；等人处理按待人处理登记')


def attach(app):
    app.driver = Driver(app)


def _register():
    from .server import json_response, route

    @route('POST', '/local/browser/do', 'token')
    def do(app, request):
        from . import runs
        from .cli import Context
        run, identity = request.json_field('run'), request.json_field('identity') or 'default'
        if type(run) is not int:
            reject(422, 'run-required', 'run', '请指定 --run 或载入运行目录的 run.env')
        timeout = request.json_field('timeout')
        if timeout is None:
            timeout = TIMEOUT
        depth = request.json_field('depth')
        if type(timeout) is not int or not 1 <= timeout <= MAX_TIMEOUT:
            reject(422, 'invalid-arguments', 'timeout', f'脚本超时须为 1～{MAX_TIMEOUT} 的整数秒')
        if depth is not None and (type(depth) is not int or depth < 1):
            reject(422, 'invalid-arguments', 'depth', '页面结构的层数须为正整数')
        region = request.json_field('region')
        if region is not None and (not isinstance(region, str) or not region or region.startswith('-')):
            reject(422, 'invalid-arguments', 'region', '区域须为页面结构里的引用')
        context = Context(app.project, app.store, app.checkout())
        work = runs.load_work(context, run)
        if work['status'] != 'prepared' or not work['dir']:
            reject(409, 'run-not-prepared', 'run', f'运行 #{run} 尚未准备或已经结束')
        return json_response(app.driver.perform(
            context, work, identity, request.json_field('script'), region=region, depth=depth,
            shot=bool(request.json_field('shot')), snapshot=request.json_field('snapshot') is not False, timeout=timeout))


_register()
