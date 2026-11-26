"""经看板操作身份浏览器（已定决策 31 第二段；已定决策 32 起驱动 ego 任务空间）。

执行会话只提交步骤，不自己接入、选标签页或保管连接。一次调用可以带多步，按顺序执行，遇到失败即停；
结束时返回当前页面结构（可按区域裁剪），每一步都记进运行目录。步骤在 ego 的会话运行时里执行（assets/ego-driver.js）。
"""
import json
import os
from pathlib import Path
import threading

from datetime import datetime, timedelta

from . import browsers, progress, redaction
from .errors import reject
from .store import now

# 看板认得的步骤：子命令 → 用法。会话、任务空间生命周期与清空存储由看板管理，不在其中。
STEPS = {
    'goto': '<地址>', 'reload': '', 'go-back': '', 'go-forward': '',
    'click': '<引用或选择器> [--button=right|middle]', 'dblclick': '<引用或选择器>', 'hover': '<引用或选择器>',
    'fill': '<引用或选择器> <文字> [--submit]', 'type': '<文字> [--submit]', 'press': '<按键>',
    'select': '<引用或选择器> <值或文字>…', 'upload': '<文件输入> <文件>…', 'drag': '<起点> <终点>',
    'wait-for': '<引用、选择器或 text=…> [--state=…]', 'wait': '<毫秒>',
    'eval': '<表达式或函数>', 'run-code': '<async (page, task) => { … }>',
    'snapshot': '[引用] [--depth=N] [--viewport]', 'screenshot': '[--filename=…] [--full-page]',
    'tab-list': '', 'tab-new': '[地址]', 'tab-select': '<序号或标签>', 'tab-close': '[序号或标签]',
    'dialog-accept': '[文字]', 'dialog-dismiss': '',
}
STEP_TIMEOUT = 30
MAX_STEP_TIMEOUT = 300
MAX_STEPS = 50
INLINE_LIMIT = 20000
RECORD = 'steps.jsonl'


def usage():
    return '；'.join(f'{name} {text}'.strip() for name, text in STEPS.items())


def validate(steps):
    if not isinstance(steps, list) or not steps:
        reject(422, 'invalid-arguments', 'steps', '至少给出一步')
    if len(steps) > MAX_STEPS:
        reject(422, 'invalid-arguments', 'steps', f'一次最多 {MAX_STEPS} 步')
    for number, step in enumerate(steps, 1):
        if not isinstance(step, list) or not step or any(not isinstance(part, str) for part in step):
            reject(422, 'invalid-arguments', 'steps', f'第 {number} 步须为非空的字符串数组（子命令与参数）')
        if step[0] not in STEPS:
            reject(422, 'step-not-allowed', 'steps', f'第 {number} 步的子命令 {step[0]} 不认得；可用：{usage()}')


class Driver:
    def __init__(self, app):
        self.app = app
        self.guard = threading.Lock()
        self.locks = {}

    def lock(self, key):
        with self.guard:
            return self.locks.setdefault(key, threading.Lock())

    def perform(self, context, work, identity, steps, *, region=None, depth=None, shot=False, snapshot=True,
                timeout=STEP_TIMEOUT):
        from . import runs
        validate(steps)
        run_id, directory = work['id'], Path(work['dir'])
        holder = f'run:{run_id}'
        with context.store.local() as db:
            row = db.execute('SELECT holder FROM browser_instances WHERE identity=?', (identity,)).fetchone()
        if row is None or row['holder'] != holder:
            reject(409, 'browser-not-held', 'identity', f'运行 #{run_id} 没有持有身份 {identity} 的浏览器')
        manager = self.app.browsers
        secrets = [os.environ[name] for name in redaction.names(self.app.project.entries) if os.environ.get(name)]
        hide = lambda text: redaction.redact(text.encode(), secrets).decode()
        with manager.lock(identity):
            scenarios = [item['scenario'] for item in progress.in_progress(progress.read(work))]
            with self.lock(('record', run_id)):
                first = sum(1 for _ in (directory / RECORD).open(encoding='utf-8')) + 1 if (directory / RECORD).exists() else 1
            store = directory / 'steps'
            store.mkdir(exist_ok=True)
            # 步号在执行前不知道（失败即停），截图先存到本次调用的临时名，结束后改成最后一步的步号。
            pending_shot = store / f'.shot-{first}.png'
            request = dict(op='do', steps=steps, current=manager.current.get(identity), timeout_ms=timeout * 1000,
                           cwd=str(store), shot=str(pending_shot) if shot else None,
                           snapshot=dict(region=region, depth=depth) if snapshot else None)
            started = now()
            try:
                outcome = manager.call(identity, request, timeout=timeout * (len(steps) + 2) + 30)
            except browsers.EgoError as error:
                if error.code == 'deadline':
                    reject(504, 'browser-step-timeout', 'steps', f'一次调用超过 {browsers.MAX_CALL_SECONDS} 秒没有结束，ego 已中止；'
                           '分成几次调用，页面状态以下一次取到的页面结构为准')
                manager.unavailable(identity, str(error), checkout=context.checkout, holder=holder)
                reject(409, 'browser-unavailable', 'identity', manager.problem_text(identity, error))
            if not outcome.get('ok'):
                if outcome.get('user_control'):
                    reject(409, 'browser-user-control', 'identity', self.user_control_text(identity, outcome.get('error')))
                if outcome.get('code') in ('profile-missing', 'profile-mismatch'):
                    reject(409, 'browser-unavailable', 'identity', outcome.get('error', ''))
                manager.unavailable(identity, outcome.get('error', ''), checkout=context.checkout, holder=holder)
                reject(409, 'browser-unavailable', 'identity', f"身份 {identity} 的 ego 浏览器不可用：{outcome.get('error', '')}")
            manager.found(identity, outcome)
            clock = datetime.fromisoformat(started)
            results, failed = [], None
            for offset, (step, item) in enumerate(zip(steps, outcome.get('steps', []))):
                ok = bool(item.get('ok'))
                results.append(dict(n=first + offset, at=clock.isoformat(), command=step, ok=ok,
                                    duration_ms=item.get('ms', 0), output=item.get('text') or ''))
                clock += timedelta(milliseconds=item.get('ms', 0))
                if not ok:
                    failed = first + offset
            last = first + len(results) - 1
            page, files, final = outcome.get('page') or {}, {}, None
            taken = outcome.get('snapshot')
            if snapshot and taken:
                if taken.get('text') is not None:
                    text = taken['text']
                    (store / f'{last}.txt').write_text(text + '\n', encoding='utf-8')
                    files['snapshot'] = f'steps/{last}.txt'
                    final = dict(text=text[:INLINE_LIMIT], file=files['snapshot'], truncated=len(text) > INLINE_LIMIT)
                else:
                    final = dict(text=None, file=None, truncated=False, error=taken.get('error', '')[:500])
            if shot and pending_shot.exists():
                pending_shot.replace(store / f'{last}.png')
                files['screenshot'] = f'steps/{last}.png'
            for item in results:
                if len(item['output']) > INLINE_LIMIT:
                    (store / f"{item['n']}.out.txt").write_text(item['output'], encoding='utf-8')
                    item.update(output=item['output'][:INLINE_LIMIT], output_file=f"steps/{item['n']}.out.txt", truncated=True)
            with self.lock(('record', run_id)), (directory / RECORD).open('a', encoding='utf-8') as stream:
                for item in results:
                    line = dict(n=item['n'], at=item.pop('at'), identity=identity, command=[hide(part) for part in item['command']],
                                ok=item['ok'], duration_ms=item['duration_ms'], url=page.get('url'), scenarios=scenarios)
                    if not item['ok']:
                        line['error'] = hide(item['output'])[:1000]
                    if item['n'] == last:
                        line.update(files)
                    stream.write(json.dumps(line, ensure_ascii=False) + '\n')
        result = dict(ok=True, run=run_id, identity=identity, space=outcome.get('space'), current=outcome.get('current'),
                      tabs=outcome.get('tabs'), steps=results, failed=failed, skipped=len(steps) - len(results), page=page,
                      snapshot=final, screenshot=files.get('screenshot'), in_progress=scenarios,
                      warnings=runs.touch(context, run_id))
        if outcome.get('user_control'):
            result['user_control'] = self.user_control_text(identity, outcome['user_control'])
        if outcome.get('screenshot_error'):
            result['screenshot_error'] = outcome['screenshot_error']
        return result

    @staticmethod
    def user_control_text(identity, reason):
        return (f'ego 把身份 {identity} 的任务空间交给了真人（{(reason or "").strip()[:300]}）。'
                f'浏览器权限、人机验证或登录由人在 ego 窗口里处理，处理完运行 sop-board browser release --identity {identity} 交还，'
                f'之后重做这一步；等人处理按待人处理登记')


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
            timeout = STEP_TIMEOUT
        depth = request.json_field('depth')
        if type(timeout) is not int or not 1 <= timeout <= MAX_STEP_TIMEOUT:
            reject(422, 'invalid-arguments', 'timeout', f'每步超时须为 1～{MAX_STEP_TIMEOUT} 的整数秒')
        if depth is not None and (type(depth) is not int or depth < 1):
            reject(422, 'invalid-arguments', 'depth', '页面结构的层数须为正整数')
        region = request.json_field('region')
        if region is not None and (not isinstance(region, str) or not region or region.startswith('-')):
            reject(422, 'invalid-arguments', 'region', '区域须为页面结构里的引用')
        steps = request.json_field('steps')
        context = Context(app.project, app.store, app.checkout())
        work = runs.load_work(context, run)
        if work['status'] != 'prepared' or not work['dir']:
            reject(409, 'run-not-prepared', 'run', f'运行 #{run} 尚未准备或已经结束')
        return json_response(app.driver.perform(
            context, work, identity, steps, region=region, depth=depth,
            shot=bool(request.json_field('shot')), snapshot=request.json_field('snapshot') is not False, timeout=timeout))


_register()
