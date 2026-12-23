"""业务 SOP 的资料：每份资料出自哪一版，资料或规则单方面改了时给出提示。

资料位置在 config.yaml 的 sources 声明（可选）：资料仓库在本机的副本、分支与目录。内容读自 origin/<分支>，读之前先 fetch，
节奏同线上口径（online.pull）；不切分支、不动工作区、不提交、不推送。没有声明时不比较、不提示。

出处写在业务 SOP 文末的确认记录里（sop submit 写），status、sop prepare、run prepare 与业务 SOP 页据此比较：
- 资料变了：资料位置上的内容和登记时不同，或文件已经不在。
- 资料还没写上：新定或改过口径的规则，没有写明出自资料位置里的哪份资料，或那份资料在上次登记之后没有新的一版。
两类都提示到重新登记为止，不拦登记、准备与验收。没有取到最新一版、没有比较时写明，不说成一致；原因里可能有远端地址，只在本机给出。
"""
from collections import Counter
from datetime import datetime
import functools
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import unicodedata

from . import gitops, online, sop_rules
from .config import origin_identity
from .errors import APIError, reject
from .store import loads
from .time_format import local_time

MOST = 32                       # 一次最多几份资料
LARGEST = 20 * 1024 * 1024      # 一份资料最大多少字节
NAMES_SHOWN = 6                 # “只在本机”合成的一行里最多列几个名字
RULE_NUMBER = r'R[0-9]+[A-Za-z]*'
GIT_ERRORS = (OSError, subprocess.SubprocessError, ValueError)      # 读资料仓库时可能出的错；都只算“没有比较”，不拦别的工作

# 确认记录里的各种行。其余的行原样保留。
HEADING = '## 确认记录'
SIGNED = re.compile(r'- 确认人：(.+)（([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2})，sop-board sop submit）')
PLACED = re.compile(r'- 资料：(.+)（(.+?) 的 (\S+) 分支 (.+)，提交 ([0-9a-f]{7,64})，sha256 ([0-9a-f]{16})）')
PLAIN = re.compile(r'- 资料(?: S[0-9]+)?：(.+)（(只在本机，)?sha256 ([0-9a-f]{16})）')
BEHIND = re.compile(rf'- 资料还没写上：({RULE_NUMBER}(?:[、，, ]+{RULE_NUMBER})*)')
SETTLED = re.compile(rf'- 资料不用改：({RULE_NUMBER})（.*）')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def basename(name):
    return name.rsplit('/', 1)[-1]


def moment(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


# ---- 确认记录 ----
# 一份资料：{name, state, sha256, origin}。state 为 placed（在资料位置里，origin 写明仓库、分支、路径与提交）、
# local（只在本机）或 plain（没有核对出处，只有名字与摘要）。

def split(raw):
    """业务 SOP 原文 → (正文, 确认记录)；没有这一节时后者为 None。写在它后面的别的章节算正文。"""
    body, lines = raw, None
    while found := re.search(rf'(?m)^{HEADING}[ \t]*$', body):
        rest = body[found.end():]
        after = re.search(r'(?m)^#{1,2}[ \t]', rest)
        lines = (lines or []) + rest[:after.start() if after else len(rest)].split('\n')
        body = body[:found.start()].rstrip() + '\n' + ('\n' + rest[after.start():] if after else '')
    return body, None if lines is None else Record(lines)


def source_line(source):
    origin = source['origin']
    where = (f"{origin['repo']} 的 {origin['branch']} 分支 {origin['path']}，提交 {origin['commit']}，" if origin
             else '只在本机，' if source['state'] == 'local' else '')
    return f"- 资料：{source['name']}（{where}sha256 {source['sha256'][:16]}）"


def spot(source):
    """有出处的一份资料在哪个仓库的哪个路径。"""
    return source['origin']['repo'], source['origin']['path']


def same_source(old, new):
    """确认记录里的一份资料（old）与这次登记的（new）是不是同一份。"""
    if old['origin'] and new['origin']:
        return spot(old) == spot(new)
    if old['origin'] and new['state'] == 'local':
        # 资料位置里的那份改了还没推送，仍是同一份；放在别处的同名文件不是。
        return new.get('inside') == old['origin']['path']
    if old['origin'] or old['state'] == 'plain':
        return basename(old['name']) == basename(new['name'])
    return old['name'] == new['name']


class Record:
    """业务 SOP 文末的确认记录：确认人、资料、还没写上与不用改的规则；认不出的行原样保留。"""

    def __init__(self, lines=()):
        self.signers, self.sources, self.others, self.behind, self.settled, self.text = [], [], [], [], {}, []
        items = []
        for line in lines:
            if line.startswith('- '):
                items.append(line.rstrip())
            elif items and line[:1] in (' ', '\t') and line.strip():
                items[-1] += '\n' + line.rstrip()       # 上一条的续行
            elif line.strip() or self.text:
                self.text.append(line.rstrip())
        for item in dict.fromkeys(items):       # 合并分支时两边相同的行可能留成两行
            self.read(item)

    def read(self, item):
        if found := PLACED.fullmatch(item):
            name, repo, branch, path, commit, sha256 = found.groups()
            self.sources.append(dict(name=name, state='placed', sha256=sha256, line=item,
                                     origin=dict(repo=repo, branch=branch, path=path, commit=commit)))
        elif found := PLAIN.fullmatch(item):
            self.sources.append(dict(name=found[1], state='local' if found[2] else 'plain', sha256=found[3], line=item, origin=None))
        elif found := BEHIND.fullmatch(item):
            self.behind += [rule for rule in re.split('[、，, ]+', found[1]) if rule not in self.behind]
        elif found := SETTLED.fullmatch(item):
            self.settled[found[1]] = item
        elif item.startswith('- 确认人：'):
            self.signers.append(item)
        else:
            self.others.append(item)

    def use(self, new):
        """登记这次用到的一份资料：记录里已有同一份时换成这一版，没有时加在后面。"""
        same = [old for old in self.sources if same_source(old, new)]
        if new['state'] == 'plain' and any(old['origin'] for old in same):
            # 这次没有核对出处：有出处的那一行留着，之后还能比较；内容不同时另记一行这次用的。
            if any(old['sha256'][:16] == new['sha256'][:16] for old in same):
                return
            same = [old for old in same if not old['origin']]
        position = next((index for index, old in enumerate(self.sources) if old in same), len(self.sources))
        self.sources = [old for old in self.sources if old not in same]
        self.sources.insert(position, dict(new, line=source_line(new)))

    def render(self):
        lines = [*self.signers, *(source['line'] for source in self.sources), *self.others]
        if self.behind:
            lines.append('- 资料还没写上：' + '、'.join(self.behind))
        lines += self.settled.values()
        text = '\n'.join(self.text).strip('\n')
        return f'{HEADING}\n\n' + '\n'.join(lines) + ('\n\n' + text if text else '') + '\n'


# ---- 资料位置 ----

@functools.lru_cache(maxsize=1024)
def last_change(repo, commit, path):
    """从 commit 往回，最后改动这个文件的提交与它的时间（删掉它的提交也算）；从来没有这个文件时返回 (None, None)。"""
    line = gitops.text(repo, '--literal-pathspecs', 'log', '-1', '--no-show-signature', '--format=%H %cI', commit, '--', path)
    return tuple(line.split(' ', 1)) if line else (None, None)


class Place:
    """资料位置这一刻读到的样子。commit 是资料分支现在的提交；读不到时为 None，problem 写明原因。

    force：立刻取最新一版（两次至少隔 online.FORCED_INTERVAL 秒）；fetch 为假时不取，只读本机已有的。"""

    def __init__(self, project, *, force=False, fetch=True):
        declared = project.sources
        self.repo, self.branch, self.directory = declared['repo'], declared['branch'], declared['path']
        self.name, self.identity, self.problem = declared['name'], declared['identity'], declared['problem']
        self.commit, self.stamp = None, {}
        if self.problem:
            return
        path = project.data / 'sources-fetch.json'
        self.stamp = (online.pull(self.repo, self.branch, path, force=force) if fetch
                      else online.read_stamp(path, self.repo, self.branch))
        self.commit = online.tip_of(self.repo, self.branch)
        if not self.commit:
            self.problem = self.stamp.get('error') or f'本机副本里没有 origin/{self.branch}'

    def fail(self, error):
        """读到一半出错（如部分克隆取不到内容、超时）：按读不到处理。"""
        lines = os.fsdecode(getattr(error, 'stderr', None) or b'').strip().splitlines()
        self.commit, self.problem = None, lines[-1][:300] if lines else str(error)

    @property
    def label(self):
        return f'{self.name} 的 {self.branch} 分支' + (f' {self.directory} 目录' if self.directory else '')

    def unreadable(self, so='', *, local=True):
        return f'读不到资料位置（{self.label}）{so}' + (f'：{self.problem}' if local else '')

    def note(self, *, local=True):
        """读不到、或没有取到最新一版时的说明；都正常时为 None。原因只在本机写。"""
        if self.commit is None:
            return self.unreadable('，没有比较资料', local=local)
        if self.stamp.get('error'):
            at = self.stamp.get('at')
            return ('没有取到最新资料，' + (f'按 {local_time(at)} 取得的那一版比较' if at else '按本机副本里已有的那一版比较')
                    + (f"：{self.stamp['error']}" if local else ''))
        return None

    def public(self, *, local=True):
        at = self.stamp.get('at')
        result = dict(repo=self.name, branch=self.branch, path=self.directory, commit=self.commit and self.commit[:10],
                      fetched_at=local_time(at) if at else None)
        return dict(result, local=str(self.repo)) if local else result

    def mark(self):
        """准备时的资料位置，写进工作目录的 place.json，登记时据此判断。"""
        return dict(identity=self.identity, branch=self.branch, path=self.directory, commit=self.commit,
                    note=self.note() if self.commit else self.unreadable())

    def covers(self, path):
        return not self.directory or PurePosixPath(path).is_relative_to(self.directory)

    def holds(self, origin):
        """确认记录里的一份出处是不是现在声明的这个资料位置。"""
        return (origin['repo'], origin['branch']) == (self.name, self.branch) and self.covers(origin['path'])

    def short(self, path):
        """一份资料的名字：在资料目录里的路径。"""
        return path[len(self.directory) + 1:] if self.directory and path != self.directory else path

    def read(self, paths, commit=None):
        """一个提交（缺省资料分支现在的提交）里这些文件的 (对象编号, 内容)；没有这个文件时为 None。"""
        result = dict.fromkeys(paths)
        asked = [path for path in result if '\n' not in path]
        if not asked:
            return result
        raw = gitops.git(self.repo, 'cat-file', '--batch', stdin=os.fsencode(''.join(f'{commit or self.commit}:{path}\n' for path in asked)))
        position = 0
        for path in asked:
            end = raw.index(b'\n', position)
            found = re.fullmatch(rb'([0-9a-f]{40,64}) ([a-z]+) ([0-9]+)', raw[position:end])
            position = end + 1
            if found:
                size = int(found[3])
                if found[2] == b'blob':
                    result[path] = (found[1].decode(), raw[position:position + size])
                position += size + 1
        return result

    def has(self, commit):
        try:
            gitops.git(self.repo, 'cat-file', '-e', f'{commit}^{{commit}}')
        except subprocess.CalledProcessError:
            return False
        return True

    def within(self, change, commit):
        """change 这个提交在不在 commit 的历史里（含它自己）。"""
        try:
            gitops.git(self.repo, 'merge-base', '--is-ancestor', change, commit)
        except subprocess.CalledProcessError as error:
            if error.returncode == 1:
                return False
            raise
        return True

    def had(self, path, number):
        """这份内容是不是资料分支上这个文件出现过的一版：本机副本旧了时是，改了还没推送时不是。"""
        raw = gitops.text(self.repo, '--literal-pathspecs', 'log', '-m', '--raw', '--no-abbrev', '--no-renames', '--format=',
                          self.commit, '--', path)
        return any(number in line.split()[2:4] for line in raw.splitlines() if line.startswith(':'))

    def locate(self, path):
        """文件在资料仓库里的位置 (所在副本的根目录, 仓内路径)。哪个副本、哪个工作树都行，看 origin；不是这个仓库时返回 None。"""
        parent = next((folder for folder in path.parents if folder.is_dir()), None)
        found = gitops.toplevel(parent) if parent else None
        if found is None:
            return None
        if found[0] != self.repo:
            try:
                if origin_identity(gitops.text(found[0], 'remote', 'get-url', 'origin')) != self.identity:
                    return None
            except (ValueError, subprocess.CalledProcessError):
                return None         # 没有 origin，或 origin 不是带仓库身份的地址
        return found[0], gitops.text(parent, 'rev-parse', '--show-prefix') + path.relative_to(parent).as_posix()

    def version_of(self, path):
        """sop prepare 给的一个文件在资料位置里的那一版：{name, state, origin, where[, raw, sha256, inside]}。

        在资料位置里的取资料分支上最新的一版，本机副本旧了或没有这份文件都不影响；不在资料位置里、或本机的内容还没推送的，
        只在本机，where 写明是哪一种。"""
        def local(reason, name=path.name, **extra):
            return dict(name=name, state='local', origin=None, where='只在本机：' + reason, **extra)
        found = self.locate(path)
        if found is None:
            return local(f'不在资料位置（{self.label}）里')
        root, inside = found
        names = list(dict.fromkeys([inside, unicodedata.normalize('NFC', inside)]))      # macOS 上文件名的写法可能和仓库里的不同
        versions = self.read(names)
        relative = next((name for name in names if versions[name]), names[-1])
        if not self.covers(relative):
            return local(f'在资料仓库里，但不在资料位置的 {self.directory} 目录下')
        latest = versions[relative]
        mine = gitops.text(root, 'hash-object', '--', inside) if path.is_file() else None
        old = mine is not None and (latest is None or mine != latest[0]) and self.had(relative, mine)
        if latest is not None and (mine in (None, latest[0]) or old):
            commit = last_change(self.repo, self.commit, relative)[0][:10]
            note = '（本机副本里没有这份文件）' if mine is None else '（本机副本是旧的一版，没有用它）' if old else ''
            return dict(name=self.short(relative), state='placed', sha256=digest(latest[1]),
                        origin=dict(repo=self.name, branch=self.branch, path=relative, commit=commit),
                        where=f'取自 {self.name} 的 {self.branch} 分支 {relative}，提交 {commit}{note}',
                        raw=path.read_bytes() if mine == latest[0] else latest[1])
        where, at = f'{self.name} 的 {self.branch} 分支', self.stamp.get('at')
        reason = (f'有没推送的改动，{where}上没有这一版' if latest is not None
                  else f'{where}上已经没有这份文件' if old else f'还没推送到 {where}')
        return local(reason + (f'（{local_time(at)} 取得的）' if at else ''), name=self.short(relative), inside=relative)

    def named_in(self, texts):
        """资料位置里名字出现在这些文字里的文件，各取现在的一版。"""
        raw = gitops.git(self.repo, '--literal-pathspecs', 'ls-tree', '-r', '-z', '--name-only', self.commit,
                         *([self.directory + '/'] if self.directory else []))
        paths = [os.fsdecode(item) for item in raw.split(b'\0') if item]
        among = Counter(basename(path) for path in paths)
        likely = [dict(name=self.short(path), state='placed', origin=dict(repo=self.name, branch=self.branch, path=path))
                  for path in paths if any(basename(path) in text for text in texts)]
        found = [source for source in likely if any(source in cited(text, likely, among) for text in texts)]
        latest = self.read([source['origin']['path'] for source in found])
        for source in found:
            path = source['origin']['path']
            source['sha256'] = digest(latest[path][1]) if latest[path] else ''
            source['origin']['commit'] = last_change(self.repo, self.commit, path)[0][:10]
        return [source for source in found if source['sha256']]

    def ahead(self, source):
        """资料分支上现在的一版和 source 记下的不同时，给出现在的一版；相同或文件已经不在时返回 None。"""
        path = source['origin']['path']
        now = self.read([path])[path]
        if now is None or digest(now[1])[:16] == source['sha256'][:16]:
            return None
        return dict(source, sha256=digest(now[1]), origin=dict(source['origin'], commit=last_change(self.repo, self.commit, path)[0][:10]))

    def newer(self, source, since):
        """这份资料在 since 之后有没有新的一版。since 是那次登记时的 {commit: 资料分支的提交, at: 时间}；为 None 时在资料位置里即可。
        没有记下提交、或这个提交已经不在时按时间比；时间也没有时算有。"""
        if since is None:
            return True
        path, commit = source['origin']['path'], source['origin']['commit']
        if not self.has(commit):
            return False
        if since['commit'] and self.has(since['commit']):
            before = self.read([path], since['commit'])[path]
            return (before is None or digest(before[1])[:16] != source['sha256'][:16]) and not self.within(commit, since['commit'])
        if not since['at']:
            return True
        changed = last_change(self.repo, commit, path)[1]
        return changed is not None and moment(changed) > moment(since['at'])


# ---- 这次给出的资料 ----

def collect(project, values):
    """sop prepare 给出的资料：每份取哪一版、出自哪里。返回 ([{name, state, sha256, origin, where, raw}], 资料位置)；
    没有声明资料位置时后者为 None，各份只有名字与摘要。"""
    if not values:
        reject(422, 'source-required', 'source', '至少给出一份资料')
    if len(values) > MOST:
        reject(422, 'source-invalid', 'source', f'资料最多 {MOST} 份')
    paths = {Path(value).expanduser().resolve(): value for value in values}
    place, versions = Place(project, force=True) if project.sources else None, {}
    if place and place.commit:
        try:
            versions = {path: place.version_of(path) for path in paths}
        except GIT_ERRORS as error:
            place.fail(error)
    found = []
    for path, value in paths.items():
        item = versions[path] if place and place.commit else dict(name=path.name, state='plain', origin=None)
        if place and not place.commit:
            item['where'] = '没有核对出处：' + place.unreadable()
        if 'raw' not in item:
            if not path.is_file() or path.stat().st_size > LARGEST:
                reject(422, 'source-invalid', 'source', f'资料不存在或超过 20 MiB：{value}')
            item['raw'] = path.read_bytes()
            item['sha256'] = digest(item['raw'])
        elif len(item['raw']) > LARGEST:
            reject(422, 'source-invalid', 'source', f'资料超过 20 MiB：{value}')
        found.append(item)
    # 规则与确认记录用名字称呼资料，一次工作里不重名；资料位置里的保留原名。
    names = {item['name'] for item in found if item['origin']}
    for item in found:
        if item['origin']:
            continue
        folder, slash, last = item['name'].rpartition('/')
        stem, dot, suffix = last.rpartition('.')
        number = 2
        while item['name'] in names:
            item['name'] = folder + slash + (f'{stem}-{number}{dot}{suffix}' if stem else f'{last}-{number}')
            number += 1
        names.add(item['name'])
    return found, place


# ---- 规则有没有写进资料 ----

def cited(text, sources, among=None):
    """规则原文里写了名字的那几份资料。名字是在资料目录里的路径，也可以写在仓库里的路径；文件名不重复时只写文件名也行。
    among 是要一起分清的文件名计数，缺省就是这几份。名字互相包含时（需求.md 与 产品需求.md）按写得最全的算。"""
    among = among or Counter(basename(source['name']) for source in sources)
    names = {}
    for index, source in enumerate(sources):
        origin, last = source['origin'], basename(source['name'])
        for name in {source['name'], *((origin['path'], f"{origin['repo']}/{origin['path']}") if origin else ()),
                     *((last,) if among[last] == 1 else ())}:
            names.setdefault(name, set()).add(index)
    if not names:
        return []
    choice = '|'.join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    hits = {index for found in re.finditer(rf'(?<![A-Za-z0-9_./-])(?:{choice})(?![A-Za-z0-9_-])', text) for index in names[found[0]]}
    return [sources[index] for index in sorted(hits)]


def trace(place, record, rules, wanted, since, caught=()):
    """核对 wanted 里的规则有没有写进资料，返回 {traced, unused, behind}，每条规则归到其中一类：
    - traced：写明了出自资料位置里的哪份资料，确认记录里的这份比上次登记时新；
    - unused：写明了出处，那份资料也有新的一版，只是确认记录里还是旧的；此时另有“资料变了”的提示，以新的一版登记时再核对；
    - behind：还没写上，why 写明缺哪一样。已经列在确认记录里的，留到以新的一版登记为止。

    since(规则编号) 是和哪次登记比（见 Place.newer）；caught 是这次才跟上新的一版的资料，不论它是什么时候改的。
    规则写明了、确认记录里还没有的资料，直接取资料位置里现在的一版，核对得上就记进确认记录。"""
    asked, result = [rule for rule in rules if rule['rule'] in wanted], dict(traced=[], unused=[], behind=[])
    if not asked:
        return result
    found = [source for source in place.named_in([rule['text'] for rule in asked])
             if not any(same_source(old, source) for old in record.sources if old['state'] != 'plain')]
    sources = [*record.sources, *found]

    def add(kind, rule, used=(), **more):
        versions = dict(sources=[dict(name=source['name'], commit=source['origin']['commit']) for source in used]) if used else {}
        result[kind].append(dict(rule=rule['rule'], title=rule['title'], **versions, **more))

    def names(items):
        return '、'.join(source['name'] for source in items)
    for rule in asked:
        number, named = rule['rule'], cited(rule['text'], sources)
        placed = [source for source in named if source['origin'] and place.holds(source['origin'])]
        used = [source for source in placed if spot(source) in caught or place.newer(source, since(number))]
        later = [] if used else [now for source in placed if (now := place.ahead(source)) and place.newer(now, since(number))]
        if used:
            add('traced', rule, used)
            for source in used:
                if source in found:
                    record.use(source)
        elif later and number not in record.behind:
            add('unused', rule, later)
        elif later:
            add('behind', rule, why=f'{names(later)} 有新的一版（提交 ' + '、'.join(source['origin']['commit'] for source in later)
                + '），还没有以它为资料登记')
        elif placed:
            add('behind', rule, why=f'{names(placed)} 在这份 SOP 上次登记之后没有新的一版')
        elif named:
            add('behind', rule, why=f'出自 {names(named)}，不在资料位置里')
        else:
            add('behind', rule, why='没有写明出自资料位置里的哪份资料')
    return result


def last_registered(context, name, record, meanings):
    """这份 SOP 上次登记的内容 {rules: 规则编号 → 口径摘要, commit, at, behind}，没有可比的时返回 None。meanings 是现在的规则编号 → 口径摘要。

    先按文末确认人那一行的姓名与时刻，在业务记录库里找那次登记：合并分支、换机器之后仍对得上。对不上时（别的库登记的，或登记早于这项记录）
    以线上分支那一版为底；整节确认记录被删掉时先取本分支最近一次登记。
    两个分支各自登记过、合并后两行确认人都在时，以最近一次为底，另一次登记过而现在仍是那一版的规则也算登记过。"""
    from .checkouts import branch_of
    store, branch = context.store, branch_of(context.project, context.checkout)
    signed = {found.groups() for line in (record.signers if record else ()) if (found := SIGNED.fullmatch(line))}
    exact, here = [], []
    with store.records() as db:
        rows = db.all("SELECT branch, result FROM work WHERE product=? AND kind='author'", (store.product,))
    for row in rows:
        for item in loads(row['result'], {}).get('files', []):
            if item['file'] == name and 'registered' in item:
                if (item['confirmed_by'], item['registered']['stamp']) in signed:
                    exact.append(item)
                elif row['branch'] == branch:
                    here.append(item)

    def latest(items):
        return max(items, key=lambda item: item['confirmed_at'])['registered'] if items else None
    if exact:
        base = latest(exact)
        rules, behind = dict(base['rules']), dict(base['behind'])
        for item in exact:
            other = item['registered']
            for number, meaning in other['rules'].items():
                if rules.get(number) != meaning == meanings.get(number):
                    rules[number] = meaning
                    behind.pop(number, None)
                    if number in other['behind']:
                        behind[number] = other['behind'][number]
        return dict(base, rules=rules, behind=behind)
    if record is None and here:
        return latest(here)
    return shipped(context.project, name, signed) or latest(here)


def shipped(project, name, signed):
    """线上分支上这份 SOP 的规则，作比较的底；没有声明线上分支、读不到或线上没有这份 SOP 时返回 None。"""
    if not project.scenario_repo or not project.online_branch:
        return None
    try:
        snapshot, _ = online.current(project)
    except (APIError, *GIT_ERRORS):
        return None
    rules = {rule['rule']: rule['meaning'] for rule in snapshot.rules.values() if rule['sop'] == name}
    if not rules:
        return None
    stamps = [datetime.strptime(stamp, '%Y-%m-%d %H:%M').astimezone().isoformat() for _, stamp in signed]
    return dict(rules=rules, commit=None, at=max(stamps, default=snapshot.committed_at), behind={})


def check_text(place, found):
    """核对结果（见 trace）给会话看的文字，按出处合并：哪几条规则出自哪份资料的哪一版。"""
    result = []
    for kind, end in (('traced', '。逐条核对资料里写着同样的结论'),
                      ('unused', '，是新的一版，这次登记没有用它。以它为资料重新登记，并逐条核对里面写着同样的结论')):
        groups = {}
        for item in found[kind]:
            groups.setdefault(tuple((source['name'], source['commit']) for source in item['sources']), []).append(item['rule'])
        result += [f"{'、'.join(rules)} 是新定或改过的口径，出自 "
                   + '、'.join(f'{name}（{place.name} 的 {place.branch} 分支，提交 {commit}）' for name, commit in used) + end
                   for used, rules in groups.items()]
    if found['behind']:
        rules = [item['rule'] for item in found['behind']]
        result.append('资料还没写上：' + '、'.join(rules) + '。先把结论写进资料并推送，再以新的一版为资料改规则、登记；'
                      f'资料本来就写着，或口径来自别的规则的，用 sop submit --source-ok {rules[0]} --note <理由>')
        result += [f"  {item['rule']}：{item['why']}" for item in found['behind']]
    return result


def register(context, name, body, record, directory, *, by, at, source_ok=(), note=None):
    """登记一份业务 SOP（sop submit）：把确认人与这次用到的资料写进确认记录，其余资料保留；声明了资料位置时逐条核对新定或改过口径的规则。
    directory 是这次编写工作的目录。返回 (确认记录, 记进业务记录库的登记内容, 给会话看的核对结果)；没有声明资料位置时最后一项为 None。"""
    project = context.project
    rules = sop_rules.rules_in(body, name)[0]
    meanings = {rule['rule']: rule['meaning'] for rule in rules}
    unknown = [number for number in source_ok if number not in meanings]
    if unknown:
        reject(422, 'sop-invalid', 'source-ok', f"{'、'.join(unknown)} 不在 {name} 的业务规则里")
    if source_ok and not project.sources:
        reject(422, 'sop-invalid', 'source-ok', '项目没有声明资料位置，不比较资料，去掉 --source-ok')
    # 没有声明资料位置时准备的，每份只有名字、位置与摘要，也没有 place.json。
    given = [dict(dict(state='plain', origin=None), **source)
             for source in json.loads((directory / 'sources.json').read_text(encoding='utf-8'))]
    mark = directory / 'place.json'
    prepared = json.loads(mark.read_text(encoding='utf-8')) if mark.is_file() else None
    base = last_registered(context, name, record, meanings)
    first = record is None and base is None
    record = record or Record()
    changed = {number for number, meaning in meanings.items() if first or (base and base['rules'].get(number) != meaning)}
    waiting = [number for number in record.behind if number in meanings]
    start = None if first else dict(commit=base['commit'], at=base['at']) if base else dict(commit=None, at=None)

    def since(number):
        return base['behind'][number] if base and number in base['behind'] else start

    seen = {}
    for source in record.sources:
        if source['origin']:
            seen.setdefault(spot(source), set()).add(source['sha256'])
    caught = {spot(source) for source in given if source['origin'] and seen.get(spot(source), set()) - {source['sha256'][:16]}}
    for source in given:
        record.use(source)

    # 出处在 sop prepare 时核对，登记时只读本机已有的提交。
    place, problem = Place(project, fetch=False) if project.sources else None, None
    if place:
        if prepared is None:
            problem = '准备这份资料时还没有声明资料位置'
        elif prepared['commit'] is None:
            problem = prepared['note']
        elif (prepared['identity'], prepared['branch'], prepared['path']) != (place.identity, place.branch, place.directory):
            problem = '资料位置在准备之后改过'
        elif place.commit is None:
            problem = place.unreadable()
    found = dict(traced=[], unused=[], behind=[])
    if place and not problem:
        try:
            found = trace(place, record, rules, changed.union(waiting).difference(source_ok), since, caught)
        except GIT_ERRORS as error:
            place.fail(error)
            problem = place.unreadable()
    left = [item['rule'] for item in found['behind']] if place and not problem else [number for number in waiting if number not in source_ok]
    unused = [item['rule'] for item in found['unused']]

    stamp = datetime.fromisoformat(at).astimezone().strftime('%Y-%m-%d %H:%M')
    record.signers = [f'- 确认人：{by}（{stamp}，sop-board sop submit）']
    outdated = changed.union(item['rule'] for item in found['traced'])
    record.settled = {number: line for number, line in record.settled.items() if number in meanings and number not in outdated}
    for number in source_ok:
        record.settled[number] = f"- 资料不用改：{number}（{' '.join(note.split())}；{by}，{stamp}）"
    record.behind = left

    if (problem or (not place and any(source['origin'] for source in record.sources))) and (base or first):
        # 没能核对（读不到资料位置，或只有别的机器声明了它）：改过的规则留到下一次登记再核对，仍以上次核对过的内容为底，
        # 只收下写明了理由的几条。
        kept = dict(base['rules'] if base else {}, **{number: meanings[number] for number in source_ok})
        registered = dict(rules=kept, commit=base['commit'] if base else None, at=base['at'] if base else None)
    else:
        # 出处有新的一版、这次没有用它的规则还没有核对完，仍以上次登记的为底，以新的一版登记时再核对。
        before = base['rules'] if base else {}
        settled = {number: before.get(number) if number in unused else meaning for number, meaning in meanings.items()}
        registered = dict(rules={number: meaning for number, meaning in settled.items() if meaning},
                          commit=prepared['commit'] if place and not problem else None, at=at)
    registered.update(stamp=stamp, behind={number: since(number) for number in [*left, *unused]})

    if place is None:
        return record, registered, None
    if problem:
        text = [f'没有核对出处：{problem}']
    else:
        text = check_text(place, found) + ([prepared['note']] if prepared['note'] else [])
        if not first and base is None:
            text.append('没有登记过的内容可比，这次没有核对哪些规则改了口径；从这次登记起开始比较')
    return record, registered, dict(checked=problem is None, note=problem or prepared['note'], **found, text=text)


def written_back(context, name, body, record, changed, place):
    """settle_doubts 写回之后，核对改过口径的规则（changed）有没有写进资料，更新确认记录；读不到资料位置时只留着原来列的。
    已经登记过的资料不换成新的一版：别人改过的内容还没有人看过。"""
    rules = sop_rules.rules_in(body, name)[0]
    known = {rule['rule']: rule['meaning'] for rule in rules}
    record.settled = {number: line for number, line in record.settled.items() if number in known and number not in changed}
    record.behind = [number for number in record.behind if number in known]
    if place is None or place.commit is None:
        return
    base = last_registered(context, name, record, known)
    start = dict(commit=base['commit'], at=base['at']) if base else dict(commit=None, at=None)
    try:
        found = trace(place, record, rules, changed.union(record.behind), lambda number: base['behind'].get(number, start) if base else start)
    except GIT_ERRORS as error:
        place.fail(error)
        return
    record.behind = [item['rule'] for item in found['behind']]


# ---- 提示 ----

def prompts(context, *, place=None, force=False, local=True):
    """当前检出各份业务 SOP 的资料提示；没有声明资料位置时返回 None。

    place 是刚读到的资料位置（sop prepare 已经取过），不给时在这里取。changed 每条带查看差异的命令，只在本机给出。
    tracked 是记着出处的业务 SOP；note 写没有取到最新一版或没有比较。"""
    project = context.project
    if not project.sources:
        return None
    place = place or Place(project, force=force)
    directory = context.checkout.scenarios_dir(project, readable=True)
    records = {}
    for name in sorted(sop_rules.sop_names(directory)):
        try:
            record = split((directory / name).read_text(encoding='utf-8'))[1]
        except (OSError, UnicodeDecodeError):
            continue
        if record:
            records[name] = record
    tracked = [(name, source) for name, record in records.items() for source in record.sources if source['origin']]
    changed, elsewhere = [], []
    if place.commit:
        try:
            changed, elsewhere = compare(place, tracked, local=local)
        except GIT_ERRORS as error:
            place.fail(error)
    result = dict(place=place.public(local=local), note=place.note(local=local), changed=changed, elsewhere=elsewhere,
                  behind=[dict(sop=name, rules=record.behind) for name, record in records.items() if record.behind],
                  local_only=[dict(sop=name, names=names) for name, record in records.items()
                              if (names := [source['name'] for source in record.sources if source['state'] == 'local'])],
                  tracked=sorted({name for name, _ in tracked}))
    return dict(result, text=lines(result))


def compare(place, tracked, *, local):
    """登记过的每份资料与资料位置上现在的内容比：(变了的, 不在现在这个资料位置里、没有比较的)。"""
    changed, elsewhere = [], []
    latest = place.read([source['origin']['path'] for _, source in tracked if place.holds(source['origin'])])
    for name, source in tracked:
        origin = source['origin']
        item = dict(sop=name, name=source['name'], path=origin['path'], registered=origin['commit'])
        if not place.holds(origin):
            elsewhere.append(dict(item, repo=origin['repo'], branch=origin['branch']))
            continue
        now = latest[origin['path']]
        if now and digest(now[1])[:16] == source['sha256']:
            continue
        commit = (last_change(place.repo, place.commit, origin['path'])[0] or place.commit)[:10]
        item.update(current=commit, gone=now is None)
        if local:
            command = ['diff', origin['commit'], commit] if place.has(origin['commit']) else ['log', '-p', commit]
            item['diff'] = shlex.join(['git', '-C', str(place.repo), *command, '--', origin['path']])
        changed.append(item)
    return changed, elsewhere


def narrow(found, sops, *, local_only=False):
    """只留这几份业务 SOP 的提示；没有可说的时返回 None。只在本机的资料没有什么要处理的，缺省不留：run prepare 不列。"""
    if not found:
        return None
    result = dict(found, **{field: [item for item in found[field] if item['sop'] in sops]
                            for field in ('changed', 'elsewhere', 'behind', 'local_only')},
                  tracked=[name for name in found['tracked'] if name in sops])
    if not local_only:
        result['local_only'] = []
    if not result['tracked']:
        result['note'] = None       # 这几份没有要比较的资料
    result['text'] = lines(result)
    return result if result['text'] else None


def lines(found):
    """提示的文字：status、sop prepare、run prepare 与 brief 共用；没有提示时为空。"""
    result = []
    for item in found['changed']:
        what = f"资料变了：{item['sop']} 的资料 {item['name']}"
        result.append(f"{what} 已经不在资料位置里，登记时是提交 {item['registered']}，{item['current']} 删掉或移走了它" if item['gone']
                      else f"{what}，登记时是提交 {item['registered']}，现在是 {item['current']}")
        if item.get('diff'):
            result.append('  查看差异：' + item['diff'])
    for item in found['behind']:
        result.append(f"资料还没写上：{item['sop']} 的 {'、'.join(item['rules'])}")
    for item in found['elsewhere']:
        result.append(f"没有比较：{item['sop']} 的资料 {item['name']} 登记时取自 {item['repo']} 的 {item['branch']} 分支 {item['path']}，"
                      '不在现在的资料位置里')
    names = list(dict.fromkeys(name for item in found['local_only'] for name in item['names']))
    if names:
        result.append(f"{len(names)} 份资料只在本机（{'、'.join(names[:NAMES_SHOWN])}{' 等' if len(names) > NAMES_SHOWN else ''}）")
    if found['note']:
        result.append(found['note'])
    return result
