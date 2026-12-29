"""线上口径：线上分支上、与线上代码在同一个提交里的业务 SOP 规则，以及验证这些规则的场景。

线上分支在 config.yaml 的 scenarios.online_branch 声明。内容直接从场景仓库的 origin/<线上分支> 读取，不切分支、不动工作区；
读之前先 fetch（至多每 FETCH_INTERVAL 秒一次，取不到时用上一次取到的内容，并在出处里写明）。每次输出都带出处：
分支、提交、提交时间与取得时间，读的人据此判断新旧。口径的变更经过取自线上分支第一父提交链上改过这份 SOP 的提交。
线上分支上的内容是确认过的业务：各检出进行中的改动（inflight）以它为比较的底（baseline），它自己不算在改。
搜索口径（search）另把各分支正在新增或改、还没合进线上分支的规则版本一起排，每条标出是否已上线。
"""
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import threading
import time

from . import gitops, quotes, scenarios, sop_rules, status
from .errors import APIError, reject
from .time_format import local_time

FETCH_INTERVAL = 300     # 两次 fetch 至少相隔的秒数
FORCED_INTERVAL = 15     # 有人要求立刻重新读取时，两次 fetch 至少相隔的秒数
FETCH_TIMEOUT = 30
HISTORY_COMMITS = 60     # 变更经过最多回看改过这份 SOP 的这么多个提交
SEARCH_LIMIT = 20
SCENARIO_LIMIT = 50
QUERY_LIMIT = 200        # 查询最长这么多字：搜索的耗时随查询长度增长
INDEX_KEPT = 16          # 内容索引（见 index_of）在数据目录里留最近用过的这么多个提交
INDEX_FORMAT = 4         # 场景指纹或规则口径摘要的算法变了就加一，存着的索引随之作废
SHIPPED = 'shipped'      # 线上这一版内容没有结论、但随某次上线登记过
CHANGES = {'added': '新增', 'meaning': '口径变更', 'wording': '只改了写法', 'removed': '删除'}
SEPARATORS = re.compile(r'[\s,，、;；。.!！?？:：()（）\[\]「」《》"“”\'‘’]+')
_lock = threading.Lock()
_snapshots = {}          # (仓库, 场景目录, 提交) → Snapshot；一个进程里同一个提交只解析一次
_sandbox_failures = {}   # 仅本次进程可见，强制刷新后的再次读取也能说明失败原因。
_fetching = {}           # fetch 记录的位置 → 正在进行的那次 fetch 结束时置位的事件


def require(project):
    """(场景仓库路径, 场景目录在仓库里的相对路径, 线上分支)；没有声明时拒绝，并写明在哪里声明。"""
    if not project.scenario_repo or project.scenario_repo not in project.repos:
        reject(409, 'online-branch-required', 'scenarios', '还没有声明场景目录（config.yaml 的 scenarios）')
    if not project.online_branch:
        reject(409, 'online-branch-required', 'scenarios.online_branch',
               '还没有声明线上分支：在本机看板“设置 → 线上分支”填写线上代码所在的分支（如 main），'
               '或在 config.yaml 的 scenarios 下写 online_branch')
    return Path(project.repos[project.scenario_repo]), project.scenario_path.as_posix(), project.online_branch


# ---- 取得远端分支 ----
# 线上分支与资料分支（sources）用同一套节奏：各自的 fetch 记录是数据目录里的一个文件。

def read_stamp(path, repo, branch):
    """上一次 fetch 的记录 {repo, branch, tried, at, error}：tried 是上次尝试的时刻，at 是上次成功取得的时间；换了仓库或分支后从头算。"""
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) and (value.get('repo'), value.get('branch')) == (str(repo), branch) else {}


def fetch(repo, branch):
    """fetch 远端的一个分支；失败时返回原因，成功返回 None。去掉会把 git 指到别处的 GIT_* 环境变量，SSH 的设置留着。"""
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_') or key in ('GIT_SSH', 'GIT_SSH_COMMAND')}
    env['GIT_TERMINAL_PROMPT'] = '0'
    try:
        done = subprocess.run(['git', '-C', str(repo), 'fetch', '--quiet', '--no-tags', 'origin',
                               f'+refs/heads/{branch}:refs/remotes/origin/{branch}'], env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=FETCH_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f'git fetch 超过 {FETCH_TIMEOUT} 秒没有完成'
    except OSError as failure:
        return str(failure)
    return why(done.stderr) if done.returncode else None


def why(stderr):
    """git 报错里写明原因的那一行：空行后面是套话，“Could not read from remote repository”只说读不了，原因在它前面。"""
    said = os.fsdecode(stderr).strip().split('\n\n')[0].splitlines()
    told = [line for line in said if 'Could not read from remote repository' not in line]
    if any("couldn't find remote ref" in line for line in told):
        return '远端没有这个分支'
    return (told or said or ['git fetch 失败'])[-1].strip()[:300]


def pull(repo, branch, path, *, force=False):
    """按需 fetch 一个仓库的 origin/<分支>，返回 fetch 记录（存在 path）。失败不报错：记下原因，调用方用上一次取到的内容。
    force 是有人要求立刻重新读取（刚合并完想马上看到）：不等缺省间隔，只隔 FORCED_INTERVAL。

    fetch 期间不占着锁：别的请求照常读上一次取到的内容。要求立刻重新读取的、以及还从没取到过的，等正在进行的那次 fetch 结束。"""
    key = str(path)
    sandbox = os.getenv('CODEX_SANDBOX')
    failure_key = key, str(repo), branch

    def latest():
        stamp = read_stamp(path, repo, branch)
        failed = _sandbox_failures.get(failure_key) if sandbox else None
        return failed if failed and failed['tried'] > stamp.get('tried', 0) else stamp

    with _lock:
        stamp = latest()
        running = _fetching.get(key)
        if running is None:
            if time.time() - stamp.get('tried', 0) < (FORCED_INTERVAL if force else FETCH_INTERVAL):
                return stamp
            _fetching[key] = threading.Event()
    if running is not None:
        if force or not stamp.get('at'):
            running.wait(FETCH_TIMEOUT + 5)
            return latest()
        return stamp

    def keep(value):
        value = dict(value, repo=str(repo), branch=branch)
        try:
            temporary = path.with_suffix('.json.tmp')
            temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
            os.replace(temporary, path)
        except OSError:
            pass
        return value
    try:
        # 先记下这次尝试的时刻：同时运行的别的命令（各是一个进程）看到后不再重复 fetch。
        if not sandbox:
            keep(dict(tried=time.time(), error=stamp.get('error'), at=stamp.get('at')))
        error = fetch(repo, branch)
        if sandbox and error:
            failed = dict(stamp, tried=time.time(), error=error)
            _sandbox_failures[failure_key] = failed
            return failed
        return keep(dict(tried=time.time(), error=error,
                         at=stamp.get('at') if error else datetime.now(timezone.utc).isoformat()))
    finally:
        with _lock:
            _fetching.pop(key).set()


def tip_of(repo, branch):
    """本机这份仓库里 origin/<分支> 现在的提交；没有时返回 None。"""
    try:
        return gitops.text(repo, 'rev-parse', '--verify', '--quiet', f'refs/remotes/origin/{branch}^{{commit}}') or None
    except (subprocess.SubprocessError, OSError):
        return None


def refresh(project, *, force=False):
    """按需 fetch 线上分支，返回 fetch 记录（见 pull）。"""
    repo, _, branch = require(project)
    return pull(repo, branch, project.data / 'online-fetch.json', force=force)


def blob(repo, commit, path):
    """提交里一个文件的原文；没有这个文件或不是 UTF-8 文本时返回 None。"""
    try:
        return gitops.git(repo, 'show', f'{commit}:{path}').decode('utf-8')
    except (subprocess.CalledProcessError, UnicodeDecodeError):
        return None


def compact(text):
    return ''.join(text.casefold().split())


class Snapshot:
    """线上分支某个提交上的全部规则与场景。"""

    def __init__(self, repo, directory, commit, *, scenes_only=False):
        self.repo, self.directory, self.commit = repo, directory, commit
        self.committed_at, self.subject = gitops.text(repo, 'show', '-s', '--format=%cI%x00%s', commit).split('\0', 1)
        names = [os.fsdecode(raw).rsplit('/', 1)[-1]
                 for raw in gitops.git(repo, 'ls-tree', '-z', '--name-only', commit, directory + '/').split(b'\0') if raw]
        self.sops, self.rules, self.cited_by = [], {}, {}
        for name in sorted(name for name in names if not scenes_only and name.endswith('.md')):
            raw = blob(repo, commit, f'{directory}/{name}')
            found, _ = sop_rules.rules_in(raw, name) if raw is not None else ([], [])
            if not found:
                continue
            heading = re.search(r'^#[ \t]+(.+?)[ \t]*$', raw, re.M)
            title = heading[1] if heading else name
            self.sops.append(dict(name=name, title=title, rules=[sop_rules.reference(name, rule['rule']) for rule in found]))
            for rule in found:
                ref = sop_rules.reference(name, rule['rule'])
                self.rules[ref] = dict(rule, ref=ref, sop=name, sop_title=title, compact=compact(rule['text']),
                                       heading=compact(rule['title'] + title + name))
        for ref, rule in self.rules.items():
            for cited in rule['cites']:
                self.cited_by.setdefault(cited, []).append(ref)
        # 场景文件按需解析：目录与搜索口径用不到场景；查一条规则或一条场景时只解析原文里出现它的文件。
        self.scene_files = sorted(name for name in names if name.endswith('.yaml') and name != scenarios.GUARD_INDEX)
        self.raws, self.parsed, self.broken = None, {}, {}
        self.versions, self.histories = {}, {}
        self.loading = threading.Lock()

    def scenes(self, containing=None):
        """线上的场景（场景编号 → 场景）。containing 给了一段文字时，只读原文里出现这段文字的文件。
        同一个编号出现在两份文件里时取文件名在前的那份；不合格的文件略过，记在 broken（见 unreadable）。"""
        with self.loading:
            if self.raws is None:
                self.raws = {name: blob(self.repo, self.commit, f'{self.directory}/{name}') for name in self.scene_files}
            for name in self.scene_files:
                if name in self.parsed or (containing is not None and containing not in (self.raws[name] or '')):
                    continue
                self.parsed[name] = found = []
                try:
                    if self.raws[name] is None:
                        raise APIError(422, 'scenario-file-invalid', [dict(field='content', problem='场景文件不是 UTF-8 文本')])
                    document = scenarios.load_scenarios(self.raws[name], historical=True)
                except APIError as error:
                    self.broken[name] = error.problems[0]['problem'] if error.problems else error.code
                    continue
                for node in document['sops']:
                    for scene in node['scenarios']:
                        found.append(dict(scene, file=name[:-len('.yaml')], node=node['id'], node_title=node['title'],
                                          fingerprint=scenarios.fingerprint(scene)))
            result = {}
            for name in self.scene_files:
                for scene in self.parsed.get(name, []):
                    result.setdefault(scene['id'], scene)
            return result

    def scenes_under(self, ref):
        """引用这条规则的场景（refs 里固定写法的规则引用）。"""
        return [scene for scene in self.scenes(containing=ref).values() if ref in sop_rules.rule_refs(scene.get('refs'))]

    def unreadable(self, containing=None):
        """刚才那次 scenes(containing) 读过、但读不了的场景文件：[{file, problem}]。它们里面的场景没有列出，查的人要知道。"""
        return [dict(file=name, problem=self.broken[name]) for name in self.scene_files
                if name in self.broken and (containing is None or containing in ((self.raws or {}).get(name) or ''))]


def tip(project, *, local=True):
    """(场景仓库, 场景目录, 线上分支现在的提交, fetch 记录)。读不到时的原因只在本机写明（git 的报错里有远端地址）。"""
    repo, directory, branch = require(project)
    stamp = refresh(project)
    commit = tip_of(repo, branch)
    if not commit:
        reason = (stamp.get('error') or '核对线上分支的名称') if local else '请看板所在机器的使用者核对线上分支的名称与仓库的远端访问'
        reject(409, 'online-branch-not-found', 'scenarios.online_branch', f'场景仓库里没有 origin/{branch}：{reason}')
    return repo, directory, commit, stamp


def current(project, *, local=True):
    """(线上分支现在的内容, fetch 记录)。"""
    repo, directory, commit, stamp = tip(project, local=local)
    key = (str(repo), directory, commit)
    with _lock:
        snapshot = _snapshots.get(key)
    if snapshot is None:
        snapshot = Snapshot(repo, directory, commit)
        with _lock:
            for other in [other for other in _snapshots if other[:2] == key[:2]]:
                del _snapshots[other]
            _snapshots[key] = snapshot
    return snapshot, stamp


def source(project, snapshot, stamp, *, local=True):
    """出处：读的是哪个分支的哪个提交、什么时候取得的。fetch 的失败原因只在本机写明（里面可能有仓库地址）。"""
    info = dict(branch=project.online_branch, commit=snapshot.commit[:10], committed_at=local_time(snapshot.committed_at),
                subject=snapshot.subject, fetched_at=local_time(stamp['at']) if stamp.get('at') else None)
    if stamp.get('error'):
        info['fetch_error'] = stamp['error'] if local else '没有取到线上分支的最新内容，以下是上一次取到的'
    return info


# ---- 进行中的改动比较的底 ----

def index_of(project, repo, directory, commit, *, scenes_only=False):
    """一个提交里的规则与场景的内容索引：{committed_at, rules: {规则引用: {digest, meaning, body}}, scenes: {场景编号: 指纹}}。
    只用来比较内容。解析全部场景文件要一两秒，而每次 status 都要用它：按提交存在数据目录的 online-index/ 里，
    一个提交一个文件，命令与看板共用，留最近用过的 INDEX_KEPT 个。"""
    path = project.data / 'online-index' / f'{INDEX_FORMAT}-{hashlib.sha256(directory.encode()).hexdigest()[:8]}-{commit}.json'
    try:
        found = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        found = None
    if isinstance(found, dict):
        try:
            os.utime(path)      # 记下最近用过
        except OSError:
            pass
        return found
    with _lock:
        snapshot = _snapshots.get((str(repo), directory, commit))
    snapshot = snapshot or Snapshot(repo, directory, commit, scenes_only=scenes_only)
    if scenes_only:
        return dict(scenes=snapshot.scenes())
    found = dict(committed_at=snapshot.committed_at,
                 rules={ref: dict(text=rule['text'], digest=rule['digest'], meaning=rule['meaning'], body=quotes.mark(rule['text'])['body'])
                        for ref, rule in snapshot.rules.items()},
                 scenes={scene['id']: scene['fingerprint'] for scene in snapshot.scenes().values()})
    try:
        path.parent.mkdir(exist_ok=True)
        temporary = path.with_name(f'{path.name}.{os.getpid()}.tmp')
        temporary.write_text(json.dumps(found, ensure_ascii=False), encoding='utf-8')
        os.replace(temporary, path)
        for old in sorted(path.parent.glob('*.json'), key=lambda item: item.stat().st_mtime, reverse=True)[INDEX_KEPT:]:
            old.unlink(missing_ok=True)
    except OSError:
        pass
    return found


def scenes_at(project, root, commit='HEAD'):
    """检出里一个提交上的场景编号；还没有提交，或那个提交上没有场景目录时为空。"""
    try:
        commit = gitops.text(root, 'rev-parse', '--verify', '--quiet', commit + '^{commit}')
        return set(index_of(project, root, project.scenario_path.as_posix(), commit)['scenes'])
    except (subprocess.CalledProcessError, OSError):
        return set()


def baseline(project, root, *, scenes_only=False):
    """进行中的改动比较的底，给 inflight 用：(底, 说明, 原因)。root 是当前检出里场景仓库的根目录。

    底是 {branch, commit, committed_at, online, fork}：online 是线上分支上的内容索引；fork 是当前检出与线上分支分叉处
    （merge-base）的内容索引，用来分清“这个分支改了”与“这个分支只是还没合入线上分支后来的改动”，求不出时为 None。
    没有声明线上分支或读不到时底为 None，说明写是哪一种；读不到的原因另给，只在本机显示（git 的报错里可能有远端地址）。"""
    if not project.scenario_repo or not project.online_branch:
        return None, '还没有声明线上分支，分不清哪些规则和场景是这个分支改的：在本机看板“设置 → 线上分支”填写', None
    try:
        repo, directory, commit, _ = tip(project)
    except APIError as error:
        return None, '读不到线上分支，各分支改了什么按上一次读到的算', '；'.join(item['problem'] for item in error.problems)
    try:
        found = index_of(project, repo, directory, commit, scenes_only=scenes_only)
    except (subprocess.CalledProcessError, OSError) as error:
        return None, '读不到线上分支的内容', str(error)
    if scenes_only:
        return dict(online=found), None, None
    fork = None
    try:
        base = gitops.text(root, 'merge-base', 'HEAD', commit)
        fork = found if base == commit else index_of(project, root, directory, base) if base else None
    except (subprocess.CalledProcessError, OSError):
        pass    # 没有共同的历史，或这个检出里没有线上分支的提交：只与线上比
    return dict(branch=project.online_branch, commit=commit[:10], committed_at=local_time(found['committed_at']),
                online=found, fork=fork), None, None


def version(project, kind, target):
    """一条规则或场景在线上分支上的那一版：{title, digest, content[, file], source}；线上没有、或读不到线上分支时返回 None。"""
    if not project.scenario_repo or not project.online_branch:
        return None
    try:
        snapshot, stamp = current(project)
    except APIError:
        return None
    where = dict(branch=project.online_branch, commit=snapshot.commit[:10], committed_at=local_time(snapshot.committed_at))
    if kind == 'rule':
        rule = snapshot.rules.get(target)
        return dict(title=rule['title'], digest=rule['digest'], content=rule['text'], source=where) if rule else None
    scene = snapshot.scenes(containing=target).get(target)
    if scene is None:
        return None
    from . import releases
    return dict(title=scene['title'], digest=scene['fingerprint'], file=scene['file'], source=where,
                content={field: scene[field] for field in releases.CONTENT_FIELDS if field in scene})


# ---- 变更经过 ----

def versions_of(snapshot, sop):
    """线上分支第一父提交链上改过这份 SOP 的各个提交与当时的规则，新到旧：[(提交, 时间, 说明, {规则编号: 规则})]。
    按文件路径回看：SOP 文件改过名的，只看得到改名之后的提交。"""
    if sop not in snapshot.versions:
        path = f'{snapshot.directory}/{sop}'
        log = gitops.text(snapshot.repo, 'log', '--first-parent', f'--max-count={HISTORY_COMMITS}', '--format=%H%x00%cI%x00%s',
                          snapshot.commit, '--', path)
        found = []
        for line in log.splitlines():
            commit, at, subject = line.split('\0', 2)
            raw = blob(snapshot.repo, commit, path)
            found.append((commit, at, subject, {rule['rule']: rule for rule in (sop_rules.rules_in(raw, sop)[0] if raw is not None else [])}))
        snapshot.versions[sop] = found
    return snapshot.versions[sop]


def history(snapshot, ref):
    """一条规则在线上分支上的变更经过，新到旧：[{change, label, commit, at, subject, before}]。
    只看第一父提交链（合并进线上分支的那一次）；口径变更带改之前的原文，只改写法（引用写法、空白）的不带。"""
    if ref in snapshot.histories:
        return snapshot.histories[ref]
    sop, number = sop_rules.split_reference(ref)
    versions = versions_of(snapshot, sop)
    changes, previous = [], None
    for commit, at, subject, rules in reversed(versions):
        rule = rules.get(number)
        if rule is None and previous is None:
            continue
        if previous is None:
            change = 'added'
        elif rule is None:
            change = 'removed'
        elif rule['digest'] == previous['digest']:
            continue
        else:
            change = 'wording' if rule['meaning'] == previous['meaning'] else 'meaning'
        changes.append(dict(change=change, label=CHANGES[change], commit=commit[:10], at=local_time(at), subject=subject,
                            before=previous['text'] if change in ('meaning', 'removed') else None))
        previous = rule
    # 回看到了上限、读到的最早一版里已经有这条规则：它是更早加的，最早那一条不是新增。
    if changes and len(versions) == HISTORY_COMMITS and number in versions[-1][3]:
        changes[0].update(change='earlier', label='更早已有')
    snapshot.histories[ref] = list(reversed(changes))
    return snapshot.histories[ref]


# ---- 业务记录：正在改的、场景的结论 ----

def machine_names(db):
    return {row['id']: row['name'] for row in db.all('SELECT id, name FROM machines')}


def changing(db, product, ref, rule, online_branch):
    """别的分支正在改这条规则的各版（进行中的改动，见 inflight）。线上分支上的内容是确认过的，它自己不算在改；
    口径与线上相同的不列；同一分支上内容相同的只列一次。"""
    names, items, seen = machine_names(db), [], set()
    for row in db.all('SELECT machine, branch, "by", at, title, content FROM inflight '
                      "WHERE product=? AND kind='rule' AND target=? ORDER BY at DESC", (product, ref)):
        if row['branch'] == online_branch or (rule is not None and sop_rules.meaning(row['content']) == rule['meaning']):
            continue
        if (row['branch'], row['content']) in seen:
            continue
        seen.add((row['branch'], row['content']))
        items.append(dict(by=row['by'], machine=names.get(row['machine'], row['machine']), branch=status.branch_label(row['branch']),
                          at=local_time(row['at']), title=row['title'], text=row['content']))
    return items


def incoming(db, product, snapshot, online_branch):
    """线上还没有、各分支正在新增的规则：[{ref, title, branch, by}]。"""
    items, seen = [], set()
    for row in db.all('SELECT target, title, branch, "by" FROM inflight '
                      "WHERE product=? AND kind='rule' ORDER BY target, at DESC", (product,)):
        if row['target'] in snapshot.rules or row['branch'] == online_branch or (row['target'], row['branch']) in seen:
            continue
        seen.add((row['target'], row['branch']))
        items.append(dict(ref=row['target'], title=row['title'], branch=status.branch_label(row['branch']), by=row['by']))
    return items


def unmerged(db, product, snapshot, online_branch):
    """各分支上正在新增或改、还没合进线上分支的规则版本，给搜索用（进行中的改动，见 inflight）。
    筛法同 changing：线上分支自己不算在改，口径与线上相同的不算；同一分支上同一条规则内容相同的只取一次。"""
    titles, items, seen = {item['name']: item['title'] for item in snapshot.sops}, [], set()
    for row in db.all('SELECT target, branch, "by", at, title, content, file FROM inflight '
                      "WHERE product=? AND kind='rule' ORDER BY at DESC", (product,)):
        rule = snapshot.rules.get(row['target'])
        if row['branch'] == online_branch or (rule is not None and sop_rules.meaning(row['content']) == rule['meaning']):
            continue
        if (row['target'], row['branch'], row['content']) in seen:
            continue
        seen.add((row['target'], row['branch'], row['content']))
        sop = row['file'] or row['target'].split('#', 1)[0]
        sop_title = titles.get(sop, sop.removesuffix('.md'))
        items.append(dict(ref=row['target'], title=row['title'], text=row['content'], sop_title=sop_title, online=False,
                          branch=status.branch_label(row['branch']), by=row['by'], at=local_time(row['at']),
                          change='changed' if rule is not None else 'added',
                          compact=compact(row['content']), heading=compact(row['title'] + sop_title + sop)))
    return items


def standing(item):
    """一条搜索结果是否已上线：已上线是线上分支上的原文，未上线是别的分支正在新增或改、还没合进线上分支的那一版。"""
    if item['online']:
        return '已上线'
    return f"未上线：分支 {item['branch']} 正在{'新增' if item['change'] == 'added' else '改'}"


def conclusions(db, product, scenes):
    """线上这一版场景内容上最新的结论：[{id, title, file, node, state, label, branch, environment, at}]。
    没有结论、但这一版随某次上线登记过的，标为已上线并写明上线时的情况。"""
    from . import releases
    groups = {}
    ids = [scene['id'] for scene in scenes]
    for start in range(0, len(ids), 400):
        chunk = ids[start:start + 400]
        marks = ','.join('?' * len(chunk))
        for row in db.all(f'SELECT scenario, fingerprint, kind, status, branch, environment, executed_at FROM results '
                          f'WHERE product=? AND scenario IN ({marks}) ORDER BY seq DESC', (product, *chunk)):
            groups.setdefault((row['scenario'], row['fingerprint']), []).append(row)
    index = releases.load(db, product) if scenes else None
    items = []
    for scene in scenes:
        item = dict(id=scene['id'], title=scene['title'], file=scene['file'], node=scene['node'], node_title=scene['node_title'],
                    branch=None, environment=None, at=None)
        latest = next((row for row in groups.get((scene['id'], scene['fingerprint']), []) if status.conclusion(row)), None)
        if latest is not None:
            item.update(state=latest['status'], label=status.LABELS[latest['status']] + ('（人工标注）' if latest['kind'] == 'manual' else ''),
                        branch=status.branch_label(latest['branch']), environment=latest['environment'], at=local_time(latest['executed_at']))
        else:
            shipped = index.shipped(scene['id'], scene['fingerprint'])
            if shipped is None:
                item.update(state='not-run', label=status.LABELS['not-run'])
            else:
                how = '人工整体验收' if shipped['human_accepted'] else '上线时' + status.LABELS.get(shipped['state'], shipped['state'])
                item.update(state=SHIPPED, label=f"{status.SHIPPED}，{how}（{shipped['name']}）", at=local_time(shipped['at']))
        items.append(item)
    return items


# ---- 查询 ----

def rule_view(snapshot, rule):
    def named(refs):
        return [dict(ref=ref, title=snapshot.rules[ref]['title'] if ref in snapshot.rules else None) for ref in refs]
    return dict(sop=rule['sop'], sop_title=rule['sop_title'], number=rule['rule'], title=rule['title'], text=rule['text'],
                cites=named(rule['cites']), cited_by=named(snapshot.cited_by.get(rule['ref'], [])))


def bounded(limit, default, most):
    """最多列出几条：不给时取 default，超过 most 的按 most；不是正整数时拒绝。"""
    if limit is None:
        return default
    if type(limit) is not int or limit < 1:
        reject(422, 'invalid-arguments', 'limit', '须为正整数')
    return min(limit, most)


def catalog(context, *, sop=None, local=True):
    """线上口径的目录：每份 SOP 的规则引用与标题、还没写回的存疑条数，以及各分支正在新增、线上还没有的规则。"""
    from . import doubts
    if sop is not None and not isinstance(sop, str):
        reject(422, 'invalid-arguments', 'sop', '写 SOP 的文件名')
    snapshot, stamp = current(context.project, local=local)
    listed = snapshot.sops
    if sop is not None:
        wanted = sop.strip()
        listed = [item for item in snapshot.sops if wanted in (item['name'], item['name'][:-len('.md')])]
        if not listed:
            reject(404, 'sop-not-found', 'sop', '线上分支上没有这份 SOP：' + wanted + '。现有：' + '、'.join(item['name'] for item in snapshot.sops))
    store = context.store
    with store.records() as db:
        pending = doubts.pending_by_rule(db, store.product)
        coming = incoming(db, store.product, snapshot, context.project.online_branch)
    return dict(ok=True, source=source(context.project, snapshot, stamp, local=local), total=len(snapshot.rules),
                sops=[dict(name=item['name'], title=item['title'],
                           rules=[dict(ref=ref, title=snapshot.rules[ref]['title'], doubts=pending.get(ref, 0)) for ref in item['rules']])
                      for item in listed],
                incoming=coming, doubts_without_rule=pending.get(None, 0))


def terms_of(query):
    if not isinstance(query, str) or not query.strip():
        reject(422, 'invalid-arguments', 'query', '写要找的业务词，如“退款 库存”')
    if len(query) > QUERY_LIMIT:
        reject(422, 'invalid-arguments', 'query', f'查询最长 {QUERY_LIMIT} 字：写简短的业务词，多个词用空格分开')
    return [term for term in SEPARATORS.split(query.casefold()) if term]


def grams_of(terms):
    """查询里相邻的两个字（单个字的词就是它自己）：不分词也能在长句里找到相关的条目。"""
    return {term[index:index + 2] for term in terms for index in range(max(len(term) - 1, 1))}


def ranked(rules, terms):
    """返回排好序的规则、是否部分命中，以及口径里出现和没有出现的字眼。rules 是键 → {compact, heading}，键只用来排序与取回。

    每组相邻两字按稀有程度计权（出现在越少的规则里越重），分别算它们在标题（规则标题加所属 SOP 的标题与文件名）与正文里
    命中的权重占比；整词出现在标题或正文里另加分。常见的字眼（如“会话”）因此不会把不相干的规则顶到前面。
    整句都对不上时退一步：只按口径里出现过的字眼找，结果标为部分命中，并列出没有出现的字眼，读的人据此判断是不是没有规则覆盖。"""
    grams = grams_of(terms)
    count = len(rules) or 1
    seen = {gram: sum(1 for rule in rules.values() if gram in rule['compact'] or gram in rule['heading']) for gram in grams}
    weight = {gram: math.log(1 + count / (1 + seen[gram])) for gram in grams}

    def score(among, least):
        total = sum(weight[gram] for gram in among) or 1
        scored = []
        for ref, rule in rules.items():
            in_body = sum(weight[gram] for gram in among if gram in rule['compact']) / total
            in_title = sum(weight[gram] for gram in among if gram in rule['heading']) / total
            whole = sum(3 if term in rule['heading'] else 1.5 if term in rule['compact'] else 0 for term in terms if len(term) > 1)
            if max(in_body, in_title) >= least or whole:
                scored.append((round(6 * in_body + 6 * in_title + whole, 3), ref))
        return sorted(scored, key=lambda item: (-item[0], item[1]))

    present, missing = [], []
    for term in terms:
        absent = [False] * len(term)
        for index in range(max(len(term) - 1, 1)):
            if not seen[term[index:index + 2]]:
                absent[index:index + 2] = [True] * len(term[index:index + 2])
        start = 0
        for end in range(1, len(term) + 1):
            if end == len(term) or absent[end] != absent[start]:
                (missing if absent[start] else present).append(term[start:end])
                start = end
    found = score(grams, 0.34)
    if found or not any(seen.values()):
        return found, bool(missing), present, missing
    return score({gram for gram in grams if seen[gram]}, 0.4)[:5], True, present, missing


def snippet(text, terms, against=None):
    """命中处所在的一行（没有整词命中时取正文第一行），截到 160 字。
    给了 against（分支正在改的规则的线上原文）时只从与线上不同的行里取，读的人一眼看到这一版改了什么。"""
    lines = [line.strip() for line in text.split('\n')[1:] if line.strip()]
    if against is not None:
        kept = {line.strip() for line in against.split('\n')}
        lines = [line for line in lines if line not in kept] or lines
    line = next((line for line in lines if any(term in line.casefold() for term in terms)), lines[0] if lines else '')
    return line if len(line) <= 160 else line[:160] + '…'


def search(context, query, *, limit=None, local=True):
    """按业务词找口径，按相关程度排序：线上分支上的规则（已上线），以及各分支正在新增或改、还没合进线上分支的版本（未上线）。
    两种放在一起排，每条标出是否已上线；线上已有、分支正在改的规则，两版各算一条，相关程度相同时已上线的在前。"""
    from . import doubts
    terms = terms_of(query)
    limit = bounded(limit, 8, SEARCH_LIMIT)
    snapshot, stamp = current(context.project, local=local)
    store = context.store
    with store.records() as db:
        pending = doubts.pending_by_rule(db, store.product)
        versions = unmerged(db, store.product, snapshot, context.project.online_branch)
    # 线上的键是规则引用本身，分支版本的键是引用后接 \0 与序号：排序时同一条规则已上线的那一版在前。
    corpus = {ref: dict(rule, online=True) for ref, rule in snapshot.rules.items()}
    corpus.update((f"{item['ref']}\0{index}", item) for index, item in enumerate(versions))
    matched, partial, present, missing = ranked(corpus, terms)

    def hit(item):
        against = snapshot.rules[item['ref']]['text'] if not item['online'] and item['change'] == 'changed' else None
        found = dict(ref=item['ref'], title=item['title'], sop_title=item['sop_title'], snippet=snippet(item['text'], terms, against),
                     doubts=pending.get(item['ref'], 0), online=item['online'])
        if not item['online']:
            found.update(branch=item['branch'], by=item['by'], at=item['at'], change=item['change'])
        return dict(found, standing=standing(found))
    return dict(ok=True, source=source(context.project, snapshot, stamp, local=local), query=query.strip(), matched=len(matched),
                partial=partial, present=present, missing=missing, results=[hit(corpus[key]) for _, key in matched[:limit]])


def show(context, ref, *, local=True):
    """一条口径：线上原文与出处、变更经过、别的分支正在改成什么、验证它的场景与结论、还没写回的存疑。
    线上还没有、但有分支正在新增的规则也能查，online 为 false。"""
    from . import doubts
    ref = ref.strip() if isinstance(ref, str) else ''
    if not sop_rules.split_reference(ref):
        reject(422, 'rule-ref-invalid', 'ref', '规则引用写成 <SOP 文件>.md#R<n>（如 refund.md#R3）；不知道引用时先搜索口径')
    snapshot, stamp = current(context.project, local=local)
    rule = snapshot.rules.get(ref)
    store = context.store
    with store.records() as db:
        changes = changing(db, store.product, ref, rule, context.project.online_branch)
        if rule is None and not changes:
            sop = sop_rules.split_reference(ref)[0]
            listed = next((item for item in snapshot.sops if item['name'] == sop), None)
            hint = ('这份 SOP 线上有：' + '、'.join(snapshot.rules[other]['title'][:24] for other in listed['rules']) if listed
                    else '线上的 SOP：' + '、'.join(item['name'] for item in snapshot.sops))
            reject(404, 'rule-not-found', 'ref', f'线上分支 {context.project.online_branch} 上没有这条规则，也没有分支正在新增它：{ref}。{hint}')
        scenes = conclusions(db, store.product, snapshot.scenes_under(ref))
        pending = [doubts.view(row, snapshot.rules) for row in doubts.rows(db, store.product, state='pending', rule=ref)]
    result = dict(ok=True, source=source(context.project, snapshot, stamp, local=local), ref=ref, online=rule is not None)
    if rule is not None:
        result.update(rule=rule_view(snapshot, rule), history=history(snapshot, ref))
    result.update(changing=changes, scenarios=scenes, unreadable=snapshot.unreadable(ref), doubts=pending)
    return result


def scenario(context, key, *, local=True):
    """线上的一条场景：四要素与这一版内容上最新的结论。"""
    key = key.strip() if isinstance(key, str) else ''
    if not key:
        reject(422, 'invalid-arguments', 'scenario', '写场景编号')
    snapshot, stamp = current(context.project, local=local)
    scene = snapshot.scenes(containing=key).get(key)
    store = context.store
    with store.records() as db:
        if scene is None:
            rows = db.all("SELECT DISTINCT branch FROM inflight WHERE product=? AND kind='scenario' AND target=?", (store.product, key))
            where = '；正在新增它的分支：' + '、'.join(status.branch_label(row['branch']) for row in rows) if rows else ''
            broken = snapshot.unreadable(key)
            if broken:
                where += '；线上有读不了的场景文件提到它：' + '、'.join(item['file'] for item in broken)
            reject(404, 'scenario-not-found', 'scenario', f'线上分支 {context.project.online_branch} 上没有这条场景：{key}{where}')
        info = conclusions(db, store.product, [scene])[0]
    return dict(ok=True, source=source(context.project, snapshot, stamp, local=local),
                scenario=dict(info, actor=scene['actor'], priority=scene['priority'], verify=scene['verify'], polarity=scene['polarity'],
                              refs=scene.get('refs', []), initial_state=scene['initial_state'], steps=scene['steps'],
                              expected=scene['expected'], forbidden_effects=scene['forbidden_effects']))


def scenario_search(context, *, query=None, rule=None, state=None, limit=None, local=True):
    """按文字、规则引用或状态找线上的场景。文字在编号、标题、功能区与预期里找，各个词都要出现。"""
    states = [s for s in status.LABELS if s != 'draft'] + [SHIPPED]
    if state is not None and state not in states:
        reject(422, 'invalid-arguments', 'state', '状态应为 ' + '、'.join(states))
    terms = terms_of(query) if query is not None else []
    rule = rule.strip() if isinstance(rule, str) and rule.strip() else None
    limit = bounded(limit, 20, SCENARIO_LIMIT)
    snapshot, stamp = current(context.project, local=local)
    scenes = []
    for scene in snapshot.scenes(containing=rule).values():
        if rule is not None and rule not in sop_rules.rule_refs(scene.get('refs')):
            continue
        haystack = compact(' '.join([scene['id'], scene['title'], scene['node_title'], *scene['expected']]))
        if all(term in haystack for term in terms):
            scenes.append(scene)
    store = context.store
    with store.records() as db:
        items = conclusions(db, store.product, scenes)
    if state is not None:
        items = [item for item in items if item['state'] == state]
    return dict(ok=True, source=source(context.project, snapshot, stamp, local=local), matched=len(items), scenarios=items[:limit],
                unreadable=snapshot.unreadable(rule))
