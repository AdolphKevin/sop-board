"""按所选环境的入口地址运行入口声明的只读探测：“本机”用当前检出的就绪环境，其他环境用声明的地址。"""
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time

from .entries import PROBE_TIMEOUT
from .errors import APIError, reject
from .redaction import StreamRedactor, redact
from .store import dumps, now


def timeout(entries):
    return sum(entry.get('probe_timeout', PROBE_TIMEOUT) for entry in entries if 'probe' in entry)


def execute(argv, *, cwd, env, seconds, secrets):
    started = time.monotonic()
    code, reason = None, None
    tail = b''
    redactor = StreamRedactor(secrets)
    try:
        process = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    except OSError as error:
        reason = redact(f'无法启动探测：{error}'.encode(), secrets).decode()
    else:
        deadline = started + seconds
        with process.stdout, selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            try:
                while selector.select(max(0, deadline - time.monotonic())):
                    chunk = os.read(process.stdout.fileno(), 16384)
                    if not chunk:
                        code = process.wait(timeout=max(0, deadline - time.monotonic()))
                        break
                    tail = (tail + redactor.feed(chunk))[-16384:]
                    if time.monotonic() >= deadline:
                        break
                if code is None:
                    raise subprocess.TimeoutExpired(argv, seconds)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
                reason = f'探测超过 {seconds} 秒'
        tail += redactor.feed(b'', final=True)
        if code is not None and code < 0:
            reason = f'探测被信号 {-code} 结束'
    output = '\n'.join(tail.decode('utf-8', 'replace').strip().splitlines()[-10:])
    if output:
        prefix = f'{reason}：' if reason else ''
        reason = prefix + output[-(2000 - len(prefix)):]
    elif reason is None and code != 0:
        reason = f'探测退出码 {code}'
    return dict(status='healthy' if code == 0 else 'unhealthy', reason=reason[-2000:] if reason else None,
        duration_ms=int((time.monotonic() - started) * 1000), exit_code=code if code is not None and code >= 0 else None)


def external_inputs(project, checkout, environment):
    """本机以外的环境：检出与仓库变量、工作树变量，去掉继承的入口地址变量与换了来源的凭据变量后，
    注入该环境（或运行绑定）的入口地址与换过来源的凭据；没有 SOP_ENV_LOG_DIR、SOP_PORTS。"""
    env = {k: v for k, v in os.environ.items() if not k.startswith('SOP_')}
    env.update(checkout.env)
    for alias, path in checkout.paths.items():
        key = alias.upper().replace('-', '_')
        env['SOP_REPO_' + key] = str(path)
        env['SOP_BASE_' + key] = str(project.repos[alias])
    env['SOP_CHECKOUT'] = checkout.name
    return project.environment_inputs(environment, env)


def missing_inputs(project, name, entry, environment):
    """本机以外的环境里，这个入口的探测缺的地址或凭据；不缺时为 None。缺项在发请求之前报告。"""
    problems = []
    variable = entry.get('address_env')
    if variable and variable not in environment['addresses']:
        problems.append(f"环境 {environment['name']} 没有写入口 {name} 的地址 {variable}")
    for credential, source in project.missing_credentials(environment, project.entry_credentials(entry)).items():
        problems.append(f"凭据变量 {credential} 在环境 {environment['name']} 改取 {source}，{source} 没有取值")
    return '；'.join(problems) + '，没有发出探测请求' if problems else None


def command(project, args):
    argv = list(args)
    executable = project.data / argv[0]
    if executable.is_file():
        argv[0] = str(executable)
    return argv


def batch(manager, checkout, requested, *, ready_only=False, environment=None, binding=None):
    """按所选环境（缺省“本机”）运行一批。本机持有检出环境锁、按同一份就绪变量运行，启动预检可略过未就绪的环境；
    其他环境不碰任何环境，直接按地址运行：binding 是运行准备时固定的 {addresses, credentials}，没有时用当前声明。"""
    project = manager.project
    entries = project.entries
    keys = sorted(set(requested) if requested else entries)
    unknown = [name for name in keys if name not in entries]
    if unknown:
        raise APIError(422, 'entry-unknown', [dict(field='entry', problem=f'没有声明入口 {name}') for name in unknown])
    declared = any('probe' in entries[name] for name in keys)
    target = project.environments.get(environment) if environment else project.local
    if binding is not None and target is None:
        # 准备后环境从配置里删了：本轮仍按准备时的绑定探测。
        target = dict(name=environment, about=None, local=False, adapter={}, addresses={}, credentials={})
    if environment and target is None:
        raise APIError(422, 'env-unknown', [dict(field='environment', problem=f'环境 {environment} 没有声明')])
    if target is None:
        project.require_local('不带 --run 的 env probe')
    if not target['local']:
        if binding is not None:
            target = dict(target, addresses=dict(binding['addresses']), credentials=dict(binding['credentials']))
        env = external_inputs(project, checkout, target)
        secrets = set(project.credential_values(env))
        reports = []
        for name in keys:
            missing = missing_inputs(project, name, entries[name], target) if 'probe' in entries[name] else None
            reports.append(dict(entry=name, at=now(), status='unhealthy', duration_ms=None, exit_code=None, reason=missing)
                           if missing else run_one(project, name, entries[name], env, secrets))
        return reports
    with manager.lock(checkout):
        if ready_only or declared:
            state = manager.status(checkout)
            if state['state'] != 'ready':
                if ready_only:
                    return []
                reject(409, 'env-not-ready', 'environment', f'检出 {checkout.name} 的环境尚未就绪')
        env, secrets = {}, set()
        if declared:
            local = manager.environment(checkout)
            env = local.inputs(project.data / 'env' / checkout.name)
            env.update(state['variables'])
            env.update(state['address_env'])
            env['SOP_ENVIRONMENT'] = target['name']
            secrets = set(project.credential_values(env))
        return [run_one(project, name, entries[name], env, secrets) for name in keys]


def run_one(project, name, entry, env, secrets):
    at = now()
    if 'probe' in entry:
        report = execute(command(project, entry['probe']), cwd=project.data, env=env,
                         seconds=entry.get('probe_timeout', PROBE_TIMEOUT), secrets=secrets)
    else:
        report = dict(status='undeclared', duration_ms=None, exit_code=None, reason=None)
    return dict(entry=name, at=at, **report)


def unhealthy(reports, **details):
    problems = [dict(field=f"entries.{p['entry']}.probe", problem=f"{p['entry']}：{p['reason']}")
                for p in reports if p['status'] == 'unhealthy']
    return APIError(409, 'entry-unhealthy', problems, probes=reports, **details) if problems else None


def excluded(candidates, reports):
    failures = {p['entry']: p for p in reports if p['status'] == 'unhealthy'}
    skipped = [dict(scenario=item['scenario'], fingerprint=item['fingerprint'], cause='environment',
                    finding=f"入口 {item['entry']} 不可用：{failures[item['entry']]['reason']}")
               for item in candidates if item['entry'] in failures]
    if skipped and len(skipped) == len(candidates):
        raise unhealthy(reports, probe_skipped=skipped)
    return skipped


def append(directory, source, reports):
    with (Path(directory) / 'probes.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(dumps(dict(source=source, at=now(), probes=reports)) + '\n')
