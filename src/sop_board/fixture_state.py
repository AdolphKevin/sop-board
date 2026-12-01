"""测试数据现状：项目在 fixtures.state 声明的只读命令。

测试数据由验收运行自己改，现状写成文字很快过时。准备运行时，看板按本轮用到的入口与场景文件运行有关的命令，
把输出写进 brief 的「测试数据现状」并标明取得时间；执行中用 `fixtures state` 重新取得。看板不理解测试对象：
输出照录，只按凭据取值遮蔽并限长；命令失败或超时照实写出，不阻止准备。
"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import threading

from .errors import APIError, reject
from .store import dumps, now

NAME = re.compile(r'[a-z0-9][a-z0-9-]*\Z')
FIELDS = {'name', 'title', 'run', 'timeout', 'entries', 'files', 'environments'}
TIMEOUT = 30            # 缺省超时（秒）
TIMEOUT_MAX = 300
OUTPUT_LIMIT = 20000    # 每项保留的输出（字），写进 state.jsonl 与命令输出
BRIEF_LIMIT = 3000      # brief 里每项最多的字数
WORKERS = 4


def _names(value):
    return (isinstance(value, list) and bool(value) and all(isinstance(v, str) and v.strip() for v in value)
            and len(set(value)) == len(value))


def validate(items, problem, entries=()):
    """fixtures.state：[{name, title, run, timeout?, entries?, files?, environments?}]（environments 在读完环境后核对）。"""
    if not isinstance(items, list):
        problem('fixtures.state', '须为数组')
        return []
    seen = set()
    for index, item in enumerate(items):
        prefix = f'fixtures.state[{index}]'
        if not isinstance(item, dict):
            problem(prefix, '现状命令须为对象')
            continue
        for field in item.keys() - FIELDS:
            problem(f'{prefix}.{field}', '格式外字段')
        name = item.get('name')
        if not isinstance(name, str) or not NAME.fullmatch(name):
            problem(prefix + '.name', '须只含小写字母、数字与连字符，且以字母或数字开头')
        elif name in seen:
            problem(prefix + '.name', '现状命令名称不能重复')
        else:
            seen.add(name)
        if not isinstance(item.get('title'), str) or not item['title'].strip():
            problem(prefix + '.title', '须为非空文字：这条命令给出哪些测试数据的现状')
        run = item.get('run')
        if not isinstance(run, list) or not run or not all(isinstance(v, str) and v.strip() and '\0' not in v for v in run):
            problem(prefix + '.run', '须为非空命令参数数组，不经过 shell')
        if 'timeout' in item and (type(item['timeout']) is not int or not 1 <= item['timeout'] <= TIMEOUT_MAX):
            problem(prefix + '.timeout', f'须为 1～{TIMEOUT_MAX} 的整数秒，缺省 {TIMEOUT}')
        if 'entries' in item:
            if not _names(item['entries']):
                problem(prefix + '.entries', '须为已声明入口名的非空、不重复数组')
            else:
                unknown = [name for name in item['entries'] if name not in entries]
                if unknown:
                    problem(prefix + '.entries', '入口没有声明：' + '、'.join(unknown))
        if 'files' in item and not _names(_stems(item['files'])):
            problem(prefix + '.files', '须为场景文件名的非空、不重复数组（可带 .yaml，去掉后缀后不能重复）')
    return [dict(item, files=_stems(item['files'])) if isinstance(item, dict) and _names(_stems(item.get('files')))
            else item for item in items]


def _stems(value):
    """场景文件名去掉 .yaml 后缀；不是数组时原样返回，交给 _names 判为不合格。"""
    if not isinstance(value, list):
        return value
    return [v[:-5] if isinstance(v, str) and v.endswith('.yaml') else v for v in value]


def declared(project):
    return [item for item in ((project.fixtures or {}).get('state') or []) if isinstance(item, dict)]


def relevant(project, entries, files):
    """与本轮有关的现状命令：没写 entries、files 的每轮都取；写了的在本轮用到其中的入口或场景文件时取。"""
    entries, files = set(entries), set(files)
    return [item for item in declared(project)
            if not (item.get('entries') or item.get('files'))
            or entries & set(item.get('entries') or ()) or files & set(item.get('files') or ())]


def named(project, names):
    """fixtures state <名称>…：点名的现状命令；有没声明的返回 state-not-found。"""
    items = {item['name']: item for item in declared(project)}
    unknown = [name for name in names if name not in items]
    if unknown:
        reject(404, 'state-not-found', 'name', '没有现状命令 ' + '、'.join(unknown) + '；已声明：' + ('、'.join(items) or '无'))
    return [items[name] for name in dict.fromkeys(names)]


def fetch(project, checkout, items, *, environment, binding=None):
    """运行这些现状命令（最多 4 条同时），按声明顺序返回
    [{name, title, at, status: ok|failed|not-run, exit_code, duration_ms, output, truncated, reason}]。"""
    if not items:
        return []
    stop = threading.Event()

    def one(item):
        try:
            return fetch_one(project, checkout, item, environment, binding, stop)
        except Exception as error:  # noqa: BLE001 - 现状取不到照实写进 brief，不阻止准备
            return dict(name=item['name'], title=item['title'], at=now(), status='failed', exit_code=None, duration_ms=None,
                        output='', truncated=False, reason=f'看板运行现状命令出错：{error}')
    pool = ThreadPoolExecutor(max_workers=min(WORKERS, len(items)))
    try:
        return list(pool.map(one, items))
    except BaseException:
        # 准备被中断（Ctrl-C）：命令在自己的进程组里收不到信号，由这里结束正在运行的、不再启动排队的。
        stop.set()
        raise
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def fetch_one(project, checkout, item, environment, binding, stop=None):
    from . import ledger, probes
    from .config import LOCAL
    result = dict(name=item['name'], title=item['title'], at=now(), status='failed', exit_code=None, duration_ms=None,
                  output='', truncated=False, reason=None)
    allowed = ledger.fixture_environments({}, item)
    if environment not in allowed:
        written = f'写明的可用环境是 {"、".join(allowed)}' if item.get('environments') else f'没有写可用环境，只在环境“{LOCAL}”取得'
        return dict(result, status='not-run', reason=f'{written}；这次的环境是 {environment}')
    try:
        env = ledger.fixture_inputs(project, checkout, environment, binding)
    except APIError as error:
        return dict(result, reason='；'.join(p['problem'] for p in error.problems))
    sources = tuple((binding or {}).get('credentials', {}).values())
    ran = probes.run_bounded(probes.command(project, item['run']), cwd=project.data, env=env,
                             seconds=item.get('timeout', TIMEOUT), secrets=project.credential_values(env, also=sources),
                             what='现状命令', limit=OUTPUT_LIMIT * 4, stop=stop)
    text = ran['head'].decode('utf-8', 'replace').rstrip()
    result.update(exit_code=ran['code'] if ran['code'] is not None and ran['code'] >= 0 else None, duration_ms=ran['duration_ms'],
                  output=text[:OUTPUT_LIMIT], truncated=ran['size'] > len(ran['head']) or len(text) > OUTPUT_LIMIT)
    if ran['code'] == 0:
        return dict(result, status='ok')
    reason = ran['failure'] or f'退出码 {ran["code"]}'
    tail = probes.last_lines(ran['tail'])
    return dict(result, reason=(f'{reason}：{tail}' if tail else reason)[-2000:])


def append(directory, source, environment, items):
    """运行目录的 state.jsonl：每次取得追加一行 {source: prepare|manual, at, environment, state}。"""
    with (Path(directory) / 'state.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(dumps(dict(source=source, at=now(), environment=environment, state=items)) + '\n')


def run_scope(directory):
    """运行材料里本轮用到的入口与场景文件：fixtures state --run 不点名时按它选现状命令。"""
    import yaml
    directory = Path(directory)
    entries = json.loads((directory / 'entries.json').read_text(encoding='utf-8')).get('entries', {})
    scenes = yaml.safe_load((directory / 'scenarios.yaml').read_text(encoding='utf-8')) or []
    return set(entries), {scene['file'] for scene in scenes if isinstance(scene, dict) and scene.get('file')}


def brief_lines(project, items, work_id):
    """brief 的「测试数据现状」一节。"""
    from .time_format import local_time
    lines = ['', '## 测试数据现状', '']
    names = [item['name'] for item in declared(project)]
    if not names:
        lines.append('- 项目没有声明现状命令（config.yaml 的 fixtures.state）：起点涉及的测试数据经真实入口只读核对。')
        return lines
    command = f'`sop-board fixtures state [<名称>…] --run {work_id}`'
    if not items:
        lines.append(f'- 本轮用到的入口与场景文件没有对应的现状命令。需要时用 {command} 取得，已声明：{"、".join(names)}。')
        return lines
    lines += [f'准备时由项目声明的只读命令取得。测试数据在执行中会被运行改动：一组场景开始前要最新的状态时运行 {command}'
              f'（不点名时取本轮有关的几项；已声明：{"、".join(names)}）。现状只说明测试对象现在怎样，预期只来自 scenarios.yaml。', '']
    for item in items:
        at = local_time(item['at'])
        if item['status'] == 'not-run':
            lines += [f"### {item['name']}：{item['title']}", '', f"- 本轮没有取得：{item['reason']}。", '']
            continue
        if item['status'] == 'failed':
            lines += [f"### {item['name']}：{item['title']}（{at} 取得失败）", '', f"- {item['reason']}", '']
            continue
        output = item['output'] or '（没有输出）'
        shown = output[:BRIEF_LIMIT]
        # 围栏比输出里最长的一串 ~ 更长：输出里的 ~~~ 不会提前结束代码块，把其余内容当成 brief 的标题。
        fence = '~' * max(3, 1 + max((len(run) for run in re.findall(r'~+', shown)), default=0))
        lines += [f"### {item['name']}：{item['title']}（{at} 取得）", '', fence + 'text', shown, fence]
        if len(output) > BRIEF_LIMIT:
            lines.append(f'（这里只列出开头 {BRIEF_LIMIT} 字，其余见运行目录 state.jsonl）')
        if item['truncated']:
            lines.append(f'（命令输出超过 {OUTPUT_LIMIT} 字，只保留了开头）')
        lines.append('')
    return lines
