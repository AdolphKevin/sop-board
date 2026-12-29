"""业务 SOP 的资料：每份资料出自哪一版，规则引用的原文在资料里找不找得到，资料改了影响哪几条规则。

资料可以在两种地方，一条规则可以同时引用两边的原文：
- 资料位置（Git），在 config.yaml 的 sources 声明（可选）：资料仓库在本机的副本、分支与目录。内容读自 origin/<分支>，读之前先 fetch，
  节奏同线上口径（online.pull）；不切分支、不动工作区、不提交、不推送。
- Notion 页面，写业务 SOP 时给链接，记在这份 SOP 里，跟着分支走（见 notion_pages）。随上线登记带上线、之后没再改的规则不再和 Notion 比：
  那份文档属于已经结束的迭代（见 shipped_part）。
两样都没有时不比较、不提示。

规则里 > 开头的行是它引用的资料原文，怎么找、怎么按句比见 quotes。资料的出处与没处理完的规则写在业务 SOP 文末的确认记录里（sop submit 写）：
- 资料变了，规则还没跟上：引用的那句话改了或没了，规则和引用没有跟着换；写明从哪个提交起。
- 资料还没写上：新定或改过的规则，没有引用原文、引用的在资料里从来没有过，或规则改了而引用没换。
- 没有核对资料：没有改到的旧规则，没有引用原文或引用的找不到。其余的规则引用的都找得到，之后找不到了就提示。
status、sop prepare、run prepare 与业务 SOP 页拿它们和资料现在的一版比，两类都提示到规则跟上为止，不拦登记、准备与验收。
没有取到最新一版、没有比较时写明，不说成一致；原因里可能有远端地址，只在本机给出。
"""
from collections import Counter
from datetime import datetime
import functools
import hashlib
from itertools import takewhile
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
from typing import NamedTuple
import unicodedata

from . import gitops, notion, online, quotes, sop_rules
from .config import origin_identity
from .errors import APIError, reject
from .notion_pages import NOTION, Pages, difference, on_notion
from .store import loads
from .time_format import local_time

MOST = 32                       # 一次最多几份资料
LARGEST = 20 * 1024 * 1024      # 一份资料最大多少字节
NAMES_SHOWN = 6                 # “只在本机”合成的一行里最多列几个名字
SENTENCES_SHOWN = 3             # 一条规则最多写出几句改动前后
OTHERS_SHOWN = 8                # 没有规则引用的改动，新增与删去各最多列几处
WIDTH = 120                     # 一句话最多写出这么多字
VERSIONS = 20                   # 引用的原文找不到时，往回看一份资料的最近几版
RULE_NUMBER = r'R[0-9]+[A-Za-z]*'
GIT_ERRORS = (OSError, subprocess.SubprocessError, ValueError)      # 读资料仓库时可能出的错；都只算“没有比较”，不拦别的工作

# 确认记录里的各种行。其余的行原样保留。
HEADING = '## 确认记录'
SIGNED = re.compile(r'- 确认人：(.+)（([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}(?::[0-9.]+)?)，sop-board sop submit）')
PLACED = re.compile(r'- 资料：(.+)（(.+?) 的 (\S+) 分支 (.+)，提交 ([0-9a-f]{7,64})，sha256 ([0-9a-f]{16})）')
PAGE = re.compile(rf'- 资料：(.+)（{NOTION} (https://\S+/([0-9a-f]{{32}}))，([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}} [0-9]{{2}}:[0-9]{{2}}) 取得，sha256 ([0-9a-f]{{16}})）')
PLAIN = re.compile(r'- 资料(?: S[0-9]+)?：(.+)（(只在本机，)?sha256 ([0-9a-f]{16})）')
RULES = rf'({RULE_NUMBER}(?:[、，, ]+{RULE_NUMBER})*)'
STALE = re.compile(rf'- 资料变了，规则还没跟上：{RULES}（(.+)，从(?:提交|版本) ([0-9a-f]{{7,64}}) 起）')
BEHIND = re.compile(rf'- 资料还没写上：{RULES}')
UNCHECKED = re.compile(rf'- 没有核对资料：{RULES}（.*）')
SETTLED = re.compile(rf'- 资料(?:变了，规则)?不用改：({RULE_NUMBER})（.*）')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def basename(name):
    return name.rsplit('/', 1)[-1]


def numbers_in(text):
    return re.findall(RULE_NUMBER, text)


# ---- 确认记录 ----
# 一份资料：{name, state, sha256, origin}。state 为 placed（看板自己取得到，origin 写明出处）、local（只在本机）或
# plain（没有核对出处，只有名字与摘要）。origin 在 Git 里是仓库、分支、路径与提交；在 Notion 里 repo 是 NOTION，path 是页面编号，
# commit 是那一版文字的摘要，另有链接 url 与取得的时间 at。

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
    if on_notion(source):
        return f"- 资料：{source['name']}（{NOTION} {origin['url']}，{origin['at']} 取得，sha256 {source['sha256'][:16]}）"
    where = (f"{origin['repo']} 的 {origin['branch']} 分支 {origin['path']}，提交 {origin['commit']}，" if origin
             else '只在本机，' if source['state'] == 'local' else '')
    return f"- 资料：{source['name']}（{where}sha256 {source['sha256'][:16]}）"


def spot(source):
    """有出处的一份资料在哪个仓库的哪个路径，或是哪个 Notion 页面。"""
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
    """业务 SOP 文末的确认记录：确认人、资料、没处理完的与不用改的规则；认不出的行原样保留。
    stale 是资料变了还没跟上的规则：(规则编号, 资料的名字) → 从哪个提交（Notion 是哪一版）起；unchecked 是没有核对资料的旧规则。"""

    def __init__(self, lines=()):
        self.signers, self.sources, self.others, self.stale, self.settled, self.text = [], [], [], {}, {}, []
        self.behind, self.unchecked = [], []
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
        elif found := PAGE.fullmatch(item):
            name, url, page, at, version = found.groups()
            self.sources.append(dict(name=name, state='placed', sha256=version, line=item,
                                     origin=dict(repo=NOTION, branch='', path=page, commit=version, url=url, at=at)))
        elif found := PLAIN.fullmatch(item):
            self.sources.append(dict(name=found[1], state='local' if found[2] else 'plain', sha256=found[3], line=item, origin=None))
        elif found := STALE.fullmatch(item):
            for rule in numbers_in(found[1]):
                self.stale.setdefault((rule, found[2]), found[3])
        elif found := BEHIND.fullmatch(item):
            self.behind += [rule for rule in numbers_in(found[1]) if rule not in self.behind]
        elif found := UNCHECKED.fullmatch(item):
            self.unchecked += [rule for rule in numbers_in(found[1]) if rule not in self.unchecked]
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
        lines, since = [*self.signers, *(source['line'] for source in self.sources), *self.others], {}
        for (rule, name), commit in self.stale.items():
            since.setdefault((name, commit), []).append(rule)
        pages = {source['name'] for source in self.sources if on_notion(source)}
        lines += [f"- 资料变了，规则还没跟上：{'、'.join(rules)}（{name}，从{'版本' if name in pages else '提交'} {commit} 起）"
                  for (name, commit), rules in since.items()]
        if self.behind:
            lines.append('- 资料还没写上：' + '、'.join(self.behind))
        if self.unchecked:
            lines.append(f"- 没有核对资料：{'、'.join(self.unchecked)}（没有引用资料里的原文，或引用的找不到）")
        lines += self.settled.values()
        text = '\n'.join(self.text).strip('\n')
        return f'{HEADING}\n\n' + '\n'.join(lines) + ('\n\n' + text if text else '') + '\n'


# ---- 资料位置 ----

@functools.lru_cache(maxsize=1024)
def changes(repo, commit, path, most=1):
    """从 commit 往回，最近几次改动这个文件的提交，新的在前（删掉它的提交也算）；从来没有这个文件时就是 commit。"""
    found = gitops.text(repo, '--literal-pathspecs', 'log', f'-{most}', '--no-show-signature', '--format=%H', commit, '--', path)
    return [line[:10] for line in found.split() or [commit]]


def last_change(repo, commit, path):
    return changes(repo, commit, path)[0]


class Place:
    """资料位置这一刻读到的样子。commit 是资料分支现在的提交；读不到时为 None，problem 写明原因。

    force：立刻取最新一版（两次至少隔 online.FORCED_INTERVAL 秒）；fetch 为假时不取，只读本机已有的。"""

    def __init__(self, project, *, force=False, fetch=True):
        declared = project.sources
        self.repo, self.branch, self.directory = declared['repo'], declared['branch'], declared['path']
        self.name, self.identity, self.problem = declared['name'], declared['identity'], declared['problem']
        self.commit, self.stamp, self.contents, self.texts = None, {}, {}, {}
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

    @property
    def reason(self):
        """读不到、或没有取到最新一版的原因；都正常时为 None。里面可能有远端地址，只在本机写。"""
        return self.problem if self.commit is None else self.stamp.get('error')

    def unreadable(self, so='', *, local=True):
        return f'读不到资料位置（{self.label}）{so}' + (f'：{self.reason}' if local else '')

    def note(self, *, local=True):
        """读不到、或没有取到最新一版时的说明；都正常时为 None。原因只在本机写。"""
        if self.commit is None:
            return self.unreadable('，没有比较资料', local=local)
        if self.reason:
            at = self.stamp.get('at')
            return ('没有取到最新资料，' + (f'按 {local_time(at)} 取得的那一版比较' if at else '按本机副本里已有的那一版比较')
                    + (f'：{self.reason}' if local else ''))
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
        """一个提交（缺省资料分支现在的提交）里这些文件的 (对象编号, 内容)；没有这个文件时为 None。读过的不再读。"""
        commit = commit or self.commit
        asked = [path for path in dict.fromkeys(paths) if (commit, path) not in self.contents and '\n' not in path]
        if asked:
            raw = gitops.git(self.repo, 'cat-file', '--batch', stdin=os.fsencode(''.join(f'{commit}:{path}\n' for path in asked)))
            position = 0
            for path in asked:
                end = raw.index(b'\n', position)
                found = re.fullmatch(rb'([0-9a-f]{40,64}) ([a-z]+) ([0-9]+)', raw[position:end])
                position, self.contents[commit, path] = end + 1, None
                if found:
                    size = int(found[3])
                    if found[2] == b'blob':
                        self.contents[commit, path] = found[1].decode(), raw[position:position + size]
                    position += size + 1
        return {path: self.contents.get((commit, path)) for path in paths}

    def text(self, path, commit=None):
        """一个提交（缺省资料分支现在的提交）里这份资料的文字（quotes.Text）；没有这份文件、不是文本或太大时为 None。"""
        key = commit or self.commit, path
        if key not in self.texts:
            found = self.read([path], commit)[path]
            self.texts[key] = found and quotes.read(found[1], path)
        return self.texts[key]

    def now(self, source):
        """source 这份资料在资料位置上现在的一版；内容没有变时就是它自己，文件已经不在时为 None。"""
        path = source['origin']['path']
        found = self.read([path])[path]
        if found is None or digest(found[1])[:16] == source['sha256'][:16]:
            return found and source
        return dict(source, sha256=digest(found[1]), origin=dict(source['origin'], commit=last_change(self.repo, self.commit, path)))

    def has(self, commit):
        try:
            gitops.git(self.repo, 'cat-file', '-e', f'{commit}^{{commit}}')
        except subprocess.CalledProcessError:
            return False
        return True

    def difference(self, path, old, new):
        """查看一份资料两版差异的命令；本机副本里没有原来那个提交时，看新的一版改了什么。"""
        return shlex.join(['git', '-C', str(self.repo), *(['diff', old, new] if self.has(old) else ['log', '-p', new]), '--', path])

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
            commit = last_change(self.repo, self.commit, relative)
            notes = (['没有取到最新的一版'] if self.reason else []) + (
                ['本机副本里没有这份文件'] if mine is None else ['本机副本是旧的一版，没有用它'] if old else [])
            return dict(name=self.short(relative), state='placed', sha256=digest(latest[1]),
                        origin=dict(repo=self.name, branch=self.branch, path=relative, commit=commit),
                        where=f'取自 {self.name} 的 {self.branch} 分支 {relative}，提交 {commit}' + (f"（{'；'.join(notes)}）" if notes else ''),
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
            source['origin']['commit'] = last_change(self.repo, self.commit, path)
        return [source for source in found if source['sha256']]


class Places:
    """一份资料在哪种地方，就去哪里读。git 是资料位置（Place），notion 是 Notion 页面（Pages），没有用到时为 None。
    noted 是准备资料时没有取到资料位置最新一版的说明。"""

    def __init__(self, git=None, notion=None, noted=None):
        self.git, self.notion, self.noted = git, notion, noted

    @property
    def broken(self):
        """声明了资料位置，现在却读不到：找不到的原文可能就在那里，不下结论。"""
        return self.git is not None and self.git.commit is None

    def fail(self, error):
        self.git.fail(error)

    def holds(self, origin):
        """现在读得到这份出处的内容。"""
        if origin['repo'] == NOTION:
            return self.notion is not None and origin['path'] in self.notion.rows
        return self.git is not None and self.git.commit is not None and self.git.holds(origin)

    def away(self, origin):
        """出自别的资料位置：现在这个读得到，它不在里面。"""
        return origin['repo'] != NOTION and self.git is not None and self.git.commit is not None and not self.git.holds(origin)

    def now(self, source):
        """这份资料现在的一版；内容没有变时就是它自己，文件已经不在时为 None。"""
        return self.notion.now(source) if on_notion(source) else self.git.now(source)

    def text(self, source, commit):
        """这份资料一版的文字（quotes.Text）；读不到那一版、不是文本或太大时为 None。"""
        return (self.notion if on_notion(source) else self.git).text(source['origin']['path'], commit)

    def current(self, version, given=False):
        """拿来比的一版（now 给的，或 given 这次给出的）的文字。"""
        return self.text(version, version['origin']['commit'] if given or on_notion(version) else None)

    def has(self, source):
        """登记时的那一版还读得到。"""
        origin = source['origin']
        return self.notion.stored(origin['path'], origin['commit']) is not None if on_notion(source) else self.git.has(origin['commit'])

    def past(self, source, start=None):
        """从 start（缺省是现在的一版）往回的几版，新的在前。"""
        path = source['origin']['path']
        if on_notion(source):
            return self.notion.past(path, start or self.notion.rows[path]['version'], VERSIONS)
        return changes(self.git.repo, start or self.git.commit, path, VERSIONS)

    def partial(self, source):
        """这次没有读全，找不到的原文可能就在没读到的地方。"""
        return on_notion(source) and self.holds(source['origin']) and self.notion.partial(source)

    def wrote(self, source, quote, start=None):
        """这份资料以前写过这一处原文时，最后还有它的那一版（从 start 往回，见 past）；最近 VERSIONS 版里都没有时为 None。"""
        return next((commit for commit in self.past(source, start) if (text := self.text(source, commit)) and text.has(quote)), None)

    def gaps(self, source):
        """现在的一版里有几处没有读到。"""
        return self.notion.rows[source['origin']['path']]['missing'] if on_notion(source) and self.holds(source['origin']) else 0

    def hidden(self, source, quote):
        """现在的一版没有读全、里面没有这一处原文，读得比它全的一版里却有：可能就在没有读到的地方，说不准。"""
        if not (gaps := self.gaps(source)):
            return False
        page = source['origin']['path']
        text, last = self.text(source, self.notion.rows[page]['version']), self.wrote(source, quote)
        return not (text and text.has(quote)) and last is not None and self.notion.gaps[page, last] < gaps

    def said(self, source, commit):
        """一版怎么称呼。"""
        origin = source['origin']
        return self.notion.said(origin['path'], commit, origin['at'] if commit == origin['commit'] else None) if on_notion(source) else f'提交 {commit}'

    def fresh(self, version):
        """这一版是不是刚取到的最新一版。"""
        return self.holds(version['origin']) and version['origin']['path'] not in self.notion.errors if on_notion(version) else not self.noted

    def absent(self, source):
        """登记过的一版为什么读不到。"""
        return '记录库里没有那一版的文字' if on_notion(source) else '本机副本里读不到那个提交'

    def described(self, version):
        """名字连同出处。"""
        said = self.said(version, version['origin']['commit'])
        return f"{version['name']}（{'Notion' if on_notion(version) else f'{self.git.name} 的 {self.git.branch} 分支'}，{said}）"

    def difference(self, source, old, new):
        path = source['origin']['path']
        return difference(path, old, new) if on_notion(source) else self.git.difference(path, old, new)

    def named_in(self, texts):
        """资料位置里名字出现在这些文字里的文件。Notion 的页面只认登记过和这次给出的，不替人去找。"""
        return self.git.named_in(texts) if self.git and self.git.commit else []

    def note(self):
        """没有取到最新的资料，或没有比较时的说明，不写原因；都正常时为 None。"""
        notes = [self.git.note(local=False)] if self.git else []
        notes += [self.notion.trouble(page, self.notion.rows[page]['title'] if page in self.notion.rows else '一个页面')[0]
                  for page in self.notion.errors] if self.notion else []
        return '；'.join(note for note in notes if note) or None

    def trouble(self, source):
        """这个 Notion 页面没有取到最新的一版，或没有读全时的说明；都正常、不是 Notion 页面时为 None。"""
        return self.notion.trouble(source['origin']['path'], source['name']) if on_notion(source) and self.notion else None


class Shipped(NamedTuple):
    """随上线登记带上线、之后没再改的规则（规则编号 → 带上线的那一次），和只有它们用到的 Notion 页面：都不再和 Notion 比。"""
    rules: dict = {}
    pages: frozenset = frozenset()


def shipped_part(context, notion, name, record, rules):
    """这份 SOP 里哪些规则、哪些 Notion 页面不用再比（见 carried）。页面没有规则引用时，看它是不是上线之前登记的。"""
    from .checkouts import branch_of
    pages = {}
    for source in record.sources:
        if on_notion(source):       # 合并分支后同一个页面可能留着两行，哪一行有规则用到都算
            pages.setdefault(spot(source), []).append(source)
    if not pages:
        return Shipped()
    with context.store.records() as db:
        rows = db.all('SELECT r.rule, r.text, l.name, l.branch, l.at FROM release_rules r JOIN releases l ON l.id=r.release '
                      'WHERE l.product=? AND r.sop=? ORDER BY l.id', (context.store.product, name))
    if not rows:
        return Shipped()
    kept = carried(rules, rows, branch_of(context.project, context.checkout), lambda: shipped(context.project, name) or {})
    last, idle, every = local_time(rows[-1]['at'])[:16], set(), [source for same in pages.values() for source in same]
    for where, same in pages.items():
        texts = [text for source in same if (text := notion.text(where[1], source['origin']['commit']))]
        users = {rule['rule'] for rule in rules if any(source in same for source in cited(rule['text'], every))
                 or any(text.has(quote) for text in texts for quote in quotes.marks(rule['text']))}
        if users <= kept.keys() if users else all(source['origin']['at'] <= last for source in same):
            idle.add(where)
    return Shipped(kept, frozenset(idle))


def carried(rules, rows, branch, online):
    """随上线带上线、之后没再改的规则 {规则编号: 从哪一次上线起就是现在这样}。rows 是历次上线时各条规则的原文，旧的在前。
    只和以前某一次相同不算：改过又改回旧口径的，是这个迭代新定的。两个分支先后上线时，后上线的分支里可能还是旧的一版，
    所以最近一次、本分支最近一次、线上分支现在的一版（online 返回各条规则的 quotes.mark），和其中一个相同就算。"""
    mark, result, live = functools.cache(quotes.mark), {}, None
    for rule in rules:
        now = mark(rule['text'])
        past = [(row['name'], row['branch'], mark(row['text']) == now) for row in reversed(rows) if row['rule'] == rule['rule']]
        same = [name for name, _, alike in past if alike]
        if not same:
            continue
        for series in (past, [one for one in past if branch and one[1] == branch]):
            if unchanged := [name for name, _, _ in takewhile(lambda one: one[2], series)]:
                result[rule['rule']] = unchanged[-1]
                break
        else:
            live = online() if live is None else live
            if live.get(rule['rule']) == now:
                result[rule['rule']] = same[0]
    return result


# ---- 这次给出的资料 ----

def records_in(context):
    """当前检出里写着确认记录的业务 SOP {文件名: (正文, 确认记录)}。"""
    directory, result = context.checkout.scenarios_dir(context.project, readable=True), {}
    for name in sorted(sop_rules.sop_names(directory)):
        try:
            body, record = split((directory / name).read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError):
            continue
        if record:
            result[name] = body, record
    return result


def collect(context, values):
    """sop prepare 给出的资料：文件，和 Notion 页面的链接。每份取哪一版、出自哪里。返回 ([{name, state, sha256, origin, where, raw}],
    Places, [没有读到的], [这几页里还链接着的别的页面])；没有声明资料位置、也没有给 Notion 链接时 Places 为 None，各份只有名字与摘要。"""
    project = context.project
    links = [value for value in dict.fromkeys(values) if re.match(r'https?://', value)]
    found, git = collect_files(project, [value for value in values if value not in links], links)
    place, left, further = Places(git) if git or links else None, [], []
    if links:
        named = {source['origin']['path']: source['name'] for _, record in records_in(context).values()
                 for source in record.sources if on_notion(source)}
        place.notion = Pages(project, context.store)
        pages, left, further = place.notion.gather(links, named)
        found += pages
    if len(found) > MOST:
        reject(422, 'source-invalid', 'source', f'资料最多 {MOST} 份，连同 Notion 需求页链接的方案有 {len(found)} 份')
    return found, place, left, further


def collect_files(project, values, links):
    if not values and not links:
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


# ---- 规则引用的原文和资料比 ----

def cited(text, sources, among=None):
    """规则原文里写了名字的那几份资料。名字是在资料目录里的路径，也可以写在仓库里的路径；文件名不重复时只写文件名也行。
    among 是要一起分清的文件名计数，缺省就是这几份。名字互相包含时（需求.md 与 产品需求.md）按写得最全的算。"""
    among = among or Counter(basename(source['name']) for source in sources)
    names = {}
    for index, source in enumerate(sources):
        origin, last = source['origin'], basename(source['name'])
        for name in {source['name'], *((origin['path'], origin.get('url') or f"{origin['repo']}/{origin['path']}") if origin else ()),
                     *((last,) if among[last] == 1 else ())}:
            names.setdefault(name, set()).add(index)
    if not names:
        return []
    choice = '|'.join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    hits = {index for found in re.finditer(rf'(?<![A-Za-z0-9_./-])(?:{choice})(?![A-Za-z0-9_-])', text) for index in names[found[0]]}
    return [sources[index] for index in sorted(hits)]


class Comparison:
    """一份业务 SOP 引用的原文，和它的几份资料比：登记的那一版里有没有，latest 那一版里还在不在。

    latest 是各份资料（spot）拿来比的一版，没有变时就是登记的那一份，文件已经不在时为 None；given 是其中这次作为资料给出的几份（spot）。
    stale 是还没跟上的规则各从哪个提交起（见 Record）。back 是引用的原文找不到时，还到资料以前的各版里找的规则编号。
    kept 是随上线带上线、不再和 Notion 比的规则（见 Shipped）：引用的原文，登记的那一版或更早的一版里有就行。"""

    def __init__(self, place, sources, latest, stale, given=(), back=(), kept=()):
        self.place, self.sources, self.latest, self.stale, self.given, self.back, self.told = place, sources, latest, stale, given, back, {}
        self.kept = kept
        # 看不出内容（不是文本、太大）的为 None，文件已经不在的是空的一份。
        self.texts = {key: place.current(version, key in given) if version else quotes.Text('')
                      for key, version in latest.items()}

    def since(self, rule, source, quote):
        """规则引用的这一处从这份资料的哪个提交起比：规则还没跟上的从那时起；那一版里没有这一处，是引用已经换过，从登记的那一版起。"""
        waiting = self.stale.get((rule['rule'], source['name']))
        if waiting and ((text := self.version(source, waiting)) is None or text.has(quote)):
            return waiting
        return source['origin']['commit']

    def version(self, source, commit):
        """登记过的一版；登记之后没有变的就是现在这一版。本机副本里读不到那个提交时为 None。"""
        if self.latest[spot(source)] is source and commit == source['origin']['commit']:
            return self.texts[spot(source)]
        return self.place.text(source, commit)

    def settled(self, rule, source):
        return rule['rule'] in self.kept and on_notion(source)

    def then(self, rule, source, quote):
        return self.version(source, self.since(rule, source, quote))

    def now(self, rule, source, quote):
        if not self.settled(rule, source):
            return self.texts[spot(source)]
        # 同一个页面的别的规则改过、重新登记之后，登记的一版换新了，它引用的那句在更早的一版里。
        text = self.version(source, source['origin']['commit'])
        return text if text and text.has(quote) else self.before(rule, source, quote)

    def once(self, source, quote):
        """这份资料以前写过这一处原文时，最后还有它的那个提交（见 Places.wrote）。"""
        return self.place.wrote(source, quote, self.latest[spot(source)]['origin']['commit'] if spot(source) in self.given else None)

    def before(self, rule, source, quote):
        return (commit := self.once(source, quote)) and self.place.text(source, commit)

    def homes(self, rule, quote, version):
        """引用的这一处原文在哪几份资料里，version 是 then、now 或 before。规则写明了出自哪份、那份里也有的，只算那一份。"""
        found = [source for source in self.sources if (text := version(rule, source, quote)) and text.has(quote)]
        named = cited(rule['text'], self.sources)
        return [source for source in found if source in named] or found

    def lost(self, rule):
        """资料改了之后，这条规则引用的原文里改掉或没了的：[(资料, 从哪个提交起, [引用])]。
        还没跟上的规则，那个提交在本机副本里读不到时也列出来，引用为空：看不出改了哪几句。"""
        result = {}
        for quote in quotes.marks(rule['text']):
            told, found = set(), [(source, self.since(rule, source, quote)) for source in self.homes(rule, quote, self.then)]
            if not found and rule['rule'] in self.back and not self.homes(rule, quote, self.now):
                found = [(source, self.once(source, quote)) for source in self.homes(rule, quote, self.before)]
            for source, commit in found:
                if self.settled(rule, source):
                    continue
                text = self.texts[spot(source)]
                moved = self.latest[spot(source)] is None and self.homes(rule, quote, self.now)     # 文件没了，原文还在别的资料里
                if (spot(source) not in told and text and not moved and self.version(source, commit).lost(quote, text)
                        and not self.unsure(source, commit, quote)):
                    told.add(spot(source))      # 合并分支后同一份资料留着两行时，一处引用只算一次
                    result.setdefault((spot(source), commit), (source, commit, []))[2].append(quote)
        for source in self.sources:
            waiting = self.stale.get((rule['rule'], source['name']))
            if (waiting and not self.settled(rule, source) and self.version(source, waiting) is None
                    and all(spot(source) != where for where, _ in result)):
                result[spot(source), waiting] = source, waiting, []
        return list(result.values())

    def unsure(self, source, commit, quote):
        """没有读全的一版里找不到，也没有相近的一句：可能就在没读到的地方，不说成没了。"""
        return self.place.partial(source) and all(
            pair['after'] is None for pair in quotes.Change(self.version(source, commit), self.texts[spot(source)]).pairs([quote]))

    def change(self, source, commit):
        return quotes.Change(self.version(source, commit), self.texts[spot(source)], self.told.setdefault(spot(source), set()))

    def sentences(self, source, commit, found):
        """引用的这几处（见 lost）改动前后的句子 [{before, after}]。"""
        return self.change(source, commit).pairs(found) if found else []

    def rest(self, where, rules):
        """登记之后这份资料（where 见 spot）里没有规则引用的改动 (登记的那一行, {added, removed, more})，没有时为 None。先取完各条规则的
        sentences 再取。合并分支后同一份资料留着两行时，取改动最少的一行，也就是较新的一次。"""
        found = []
        for source in self.sources:
            registered = self.version(source, source['origin']['commit']) if spot(source) == where else None
            if registered is None or self.texts[where] is None:
                continue
            for rule in rules:      # 还没跟上的规则等着的那几句，登记时已经列在规则下面
                waiting = self.stale.get((rule['rule'], source['name']))
                if waiting and (then := self.version(source, waiting)):
                    quotes.Change(then, registered, self.told.setdefault(where, set())).pairs(quotes.marks(rule['text']))
                if self.settled(rule, source):      # 随上线带上线的规则引用的话，改了也不提
                    self.change(source, source['origin']['commit']).pairs(quotes.marks(rule['text']))
            added, removed = self.change(source, source['origin']['commit']).rest(
                [quote for rule in rules for quote in quotes.marks(rule['text']) if source in self.homes(rule, quote, self.now)])
            found.append((source, added, [] if self.place.partial(source) else removed))
        if not found:
            return None
        source, added, removed = min(found, key=lambda item: len(item[1]) + len(item[2]))
        return (source, dict(added=added[:OTHERS_SHOWN], removed=removed[:OTHERS_SHOWN],
                             more=max(0, len(added) - OTHERS_SHOWN) + max(0, len(removed) - OTHERS_SHOWN))) if added or removed else None


# ---- 登记 ----

def registrations(context, name):
    """这份 SOP 在业务记录库里的每一次登记 [(分支, 登记内容)]，登记内容见 register。"""
    with context.store.records() as db:
        rows = db.all("SELECT branch, result FROM work WHERE product=? AND kind='author'", (context.store.product,))
    return [(row['branch'], one) for row in rows for item in loads(row['result'], {}).get('files', []) if item['file'] == name
            for one in item.get('registered', ())]


def last_registered(context, name, record, marks):
    """这份 SOP 上次登记时各条规则的样子（规则编号 → quotes.mark），据此看出哪几条是新定或改过的；没有登记过时为空。marks 是现在的样子。
    第二项是没有内容可比时的说明，其余为 None。

    先按文末确认人那一行的姓名与时刻，在业务记录库里找那次登记：退回旧版、合并分支、换机器之后仍对得上。两个分支各自登记过、合并后
    两行确认人都在时，现在仍是其中一次那一版的规则算登记过，其余的取最近才改成的那一版。对不上时（别的库登记的，或登记早于这项记录）
    以线上分支那一版为底，确认记录里列着还没写上的当作引用没换，写明不用改的当作没有改过；整节确认记录被删掉时先取本分支最近一次登记。"""
    from .checkouts import branch_of
    signed = {found.groups() for line in (record.signers if record else ()) if (found := SIGNED.fullmatch(line))}
    every = registrations(context, name)
    if exact := [one['rules'] for _, one in every if (one['by'], one['stamp']) in signed]:
        rules = {}
        for number, mark in marks.items():
            found = [each[number] for each in exact if number in each]
            if found:       # 几次登记的不一样时，看哪一版是后来才有的
                rules[number] = mark if mark in found else max(found, key=lambda old: min(
                    one['at'] for _, one in every if one['rules'].get(number) == old))
        return rules, None
    branch = branch_of(context.project, context.checkout)
    here = max((one for where, one in every if where == branch), key=lambda one: one['at'], default={}).get('rules')
    if record is None:
        return here or shipped(context.project, name) or {}, None
    rules = shipped(context.project, name) or here
    note = None if rules else '没有登记过的内容可比，这次没有核对哪些规则改了口径；从这次登记起开始比较'
    rules = rules or dict(marks)
    rules.update({number: dict(marks[number], body=None) for number in record.behind if number in marks})
    rules.update({number: marks[number] for number in record.settled if number in marks})
    return rules, note


def shipped(project, name):
    """线上分支上这份 SOP 的各条规则；没有声明线上分支、读不到或线上没有这份 SOP 时为 None。"""
    if not project.scenario_repo or not project.online_branch:
        return None
    try:
        snapshot, _ = online.current(project)
    except (APIError, *GIT_ERRORS):
        return None
    return {rule['rule']: quotes.mark(rule['text']) for rule in snapshot.rules.values() if rule['sop'] == name} or None


def rewritten(place, record, rules, shipped):
    """写着出自这几份资料的规则：资料有新的一版，登记时的那一版却读不到（如仓库的历史被改写过）。看不出它们引用的改没改，都重新核对。"""
    unread = [source for source in record.sources if source['origin'] and place.holds(source['origin']) and spot(source) not in shipped.pages
              and place.now(source) is not source and not place.has(source)]
    return {rule['rule'] for rule in rules if unread and any(source in unread for source in cited(rule['text'], record.sources))}


def verify(place, record, rules, asked, base, *, given=(), source_ok=(), known=True, back=True, shipped=Shipped()):
    """拿规则引用的原文和资料核对。asked 是新定或改过的规则，base 是上次登记时各条规则的样子（见 last_registered）；
    given 是这次给出的资料，写得出出处的按给出的那一版核对，其余的按资料现在的一版。source_ok 的规则写明了不用改，不核对。
    known 为假是没有登记过的内容可比：分不出哪些改过，引用的原文都找到了的也写明。没有改到的规则，登记时对得上、现在找不到，确认记录里
    又没有缘由的（合并分支时确认记录没有合全，或改了还没登记），和改过的一样核对。back 为假时，asked 引用的原文找不到的不再到资料以前的
    各版里找：登记时已经找过。返回：
    - traced：引用的原文都找到了，各在哪几份资料里；
    - spread：找到的原文在那份资料里有不止一处，只改其中一处时看不出来；
    - changed：资料变了、还没跟上的规则，从哪个提交起、改动前后的句子；引用的原文资料以前写过、现在没有了的也算；
    - behind：资料还没写上的规则，why 写明缺什么，missing 是找不到的句子；
    - unquoted：没有改到、以后也看不出受没受影响的旧规则：没有引用原文，或引用的找不到，登记时写进确认记录；
    - accepted：资料变了、写明不用改的规则；
    - used：登记时换成（或加上）的一版 [(资料, 那一版)]：这次给出的，以及现在才有规则引用的原文的；
    - others：登记过的资料换成了新的一版，其中没有规则引用的改动，登记之后不再列出。"""
    placed = [source for source in given if source['origin']]
    recorded = [source for source in record.sources if source['origin'] and place.holds(source['origin'])]
    adrift = lost_track(place, record, recorded, rules, shipped) - asked
    looked = asked | adrift if known else {rule['rule'] for rule in rules} - shipped.rules.keys() | asked
    sources, latest, texts = list(recorded), {spot(source): source for source in placed}, [rule['text'] for rule in rules if rule['rule'] in looked]
    for source in [*placed, *(place.named_in(texts) if texts else ())]:
        if all(spot(source) != spot(other) for other in sources):
            sources.append(source)
    for source in sources:
        if spot(source) not in latest:
            latest[spot(source)] = source if spot(source) in shipped.pages else place.now(source)
    compared = Comparison(place, sources, latest, record.stale, {spot(source) for source in placed}, asked | adrift if back else adrift,
                          shipped.rules.keys() - asked)
    result, used = dict(traced=[], spread=[], changed=[], behind=[], others=[], unquoted=[], accepted=[]), {spot(source) for source in placed}

    def registered(source, quote):
        text = source in recorded and compared.version(source, source['origin']['commit'])
        return text and text.has(quote)
    for rule in rules:
        number, marked = rule['rule'], quotes.marks(rule['text'])
        head, late = dict(rule=number, title=rule['title']), [item for item in compared.lost(rule) if item[2] or number not in asked]
        if number in source_ok:
            for source, commit, found in late:
                result['accepted'].append(number)
                used.add(spot(source))
                compared.sentences(source, commit, found)       # 看过了，不再列进其余的改动
            continue
        used.update(spot(source) for source, _, _ in late if source not in recorded)       # 确认记录里没有的，登记时加上
        for source, commit, found in late:
            version = latest[spot(source)]
            result['changed'].append(dict(head, name=(version or source)['name'], since=commit, since_said=place.said(source, commit), gone=version is None,
                                          sentences=compared.sentences(source, commit, found)))
        lost = {quote for _, _, found in late for quote in found}
        homes = {quote: compared.homes(rule, quote, compared.now) for quote in marked if quote not in lost}
        used.update(spot(source) for quote, found in homes.items() for source in found
                    if (source in recorded or number in looked) and not compared.settled(rule, source) and not registered(source, quote))
        absent = [quote for quote, found in homes.items() if not found]
        if absent or not marked and not quotes.decisions(rule['text']):
            if number in asked or number in adrift and not late:
                result['behind'].append(dict(head, **lacking(rule, absent, [*record.sources, *given], compared)))
            elif not late and number not in record.settled and (number in record.unchecked or not any(
                    place.hidden(source, quote) for source in recorded for quote in absent)):
                result['unquoted'].append(number)
        elif late:
            continue        # 已经列在 changed 里
        elif (number in asked and number in base and base[number]['quotes'] == quotes.mark(rule['text'])['quotes']
              and all(compared.homes(rule, quote, compared.then) for quote in marked)):
            result['behind'].append(dict(head, why=f'规则改了，引用的原文没有换，还是{listed(marked or [v for _, v in quotes.decisions(rule["text"])])}', missing=[]))
        elif number in looked:
            versions = [latest[spot(source)] for source in sources if any(source in found for found in homes.values())]
            result['traced'].append(dict(head, sources=[dict(name=version['name'], commit=version['origin']['commit'], where=place.described(version),
                                                             latest=place.fresh(version)) for version in versions]))
        if number in looked:
            result['spread'] += [dict(rule=number, quote=quote, name=source['name'], count=count) for quote, found in homes.items() for source in found
                                 if (count := compared.now(rule, source, quote).spread(quote)) > 1]
    for where in dict.fromkeys(spot(source) for source in recorded):
        if where in used and latest[where] and (rest := compared.rest(where, rules)):
            source, changes = rest
            result['others'].append(dict(changes, name=source['name'], **versions_said(place, source, source['origin']['commit'], latest[where]['origin']['commit'])))
    result['used'] = [(source, latest[spot(source)]) for source in sources if spot(source) in used]
    return result


def versions_said(place, source, registered, current):
    """登记时与现在的两版：编号，和给人看的称呼。"""
    return dict(registered=registered, current=current, registered_said=place.said(source, registered), current_said=place.said(source, current))


def lost_track(place, record, recorded, rules, shipped):
    """引用的原文有一处在登记过的资料（recorded）现在的一版里找不到，确认记录却没有写明没核对过、或不用改的规则。
    有的资料现在读不到或没有读全，或规则写明出自的那份不是文本、登记时的那一版读不到时，看不出来，不算。
    随上线带上线的规则，Notion 的在登记的那一版或更早的一版里有就行。"""
    if not recorded or any(source['origin'] and source not in recorded for source in record.sources) or any(
            place.partial(source) for source in recorded if spot(source) not in shipped.pages):
        return set()
    latest = {spot(source): source if spot(source) in shipped.pages else place.now(source) for source in recorded}
    texts = {key: version and place.current(version) for key, version in latest.items()}
    unread = [source for source in recorded if (now := latest[spot(source)])
              and (texts[spot(source)] is None or now is not source and not place.has(source))]

    def has(rule, quote):
        for source in recorded:
            kept = on_notion(source) and rule['rule'] in shipped.rules
            text = place.text(source, source['origin']['commit']) if kept else texts[spot(source)]
            if text and text.has(quote) or (place.wrote(source, quote) if kept else place.hidden(source, quote)):
                return True
        return False
    return {rule['rule'] for rule in rules if rule['rule'] not in record.unchecked and rule['rule'] not in record.settled
            and any(not has(rule, quote) for quote in quotes.marks(rule['text']))
            and not any(source in unread for source in cited(rule['text'], recorded))}


def lacking(rule, absent, sources, compared):
    """这条规则还没写上，缺什么 {why, missing}。absent 是找不到的引用，sources 是登记过与这次给出的资料。"""
    named, texts = cited(rule['text'], sources), {source['name']: text for source in compared.sources if (text := compared.texts[spot(source)])}
    found = [(quote, quotes.missing(quote, texts)) for quote in absent]
    away = [source['name'] for source in named if not source['origin']]
    unread = [source['name'] for source in compared.sources if source in named and compared.texts[spot(source)] is None]
    short = [source['name'] for source in compared.sources if absent and compared.place.gaps(source) and (source in named or not named)]
    why = [f"出自 {'、'.join(away)}，不在资料位置里"] if away else []
    why += [f"{'、'.join(unread)} 不是能逐字找的文本"] if unread else []
    why += [f"{'、'.join(short)}有没读到的地方，可能就写在那里"] if short else []
    why += ['没有引用资料里的原文'] if not absent else []
    why += [f'“{clip(quote)}”里的几句在资料里不连着，省略的地方写“……”' for quote, sentences in found if not sentences]
    return dict(why='；'.join(why), missing=[sentence for _, sentences in found for sentence in sentences])


def prepared_places(context, name, directory, record, given, rules):
    """登记时拿来核对的资料 (Places, 这次不能核对的原因, 给会话看的说明, Shipped)。没有声明资料位置、也没有用到 Notion 页面时第一项为 None。
    资料位置的最新一版在 sop prepare 时已经取过，这里只读本机已有的提交；登记过、这次没有给出的 Notion 页面在这里取：
    规则随上线带上线之后不再去取，这次一改就要和最新的一版比。"""
    git, problem, noted = prepared_place(context.project, directory)
    pages = [source for source in [*given, *(record.sources if record else ())] if on_notion(source)]
    if git is None and not pages:
        return None, None, [], Shipped()
    place, shipped, notes = Places(git, Pages(context.project, context.store) if pages else None, noted), Shipped(), [noted] if noted else []
    if pages:
        shipped = shipped_part(context, place.notion, name, record or Record(), rules)
        ready = {spot(source) for source in given if on_notion(source)} | shipped.pages
        place.notion.load([source['origin']['path'] for source in pages if spot(source) in ready], fetch=False)
        place.notion.load([source['origin']['path'] for source in pages], force=True)
        notes += [told(*trouble) for source in {spot(source): source for source in reversed(pages)}.values()
                  if spot(source) not in shipped.pages and (trouble := place.trouble(source))]
    return place, problem, notes, shipped


def titled(name):
    """句子里的一份资料：文件名两边空一格，《标题》不空。"""
    return name if name.startswith('《') else f' {name} '


def dated(said):
    """夹在汉字中间的一版的称呼（见 Places.said）：数字、字母挨着汉字的那一边空一格。"""
    return (' ' if said[0].isascii() else '') + said + (' ' if said[-1].isascii() else '')


def told(note, reason):
    return note + (f'：{reason}' if reason else '')


def prepared_place(project, directory):
    """登记时拿来核对的资料位置 (资料位置, 这次不能核对的原因, 准备时的说明)。"""
    if not project.sources:
        return None, None, None
    place, path = Place(project, fetch=False), directory / 'place.json'
    if not path.is_file():
        return place, '准备这份资料时还没有声明资料位置', None
    prepared = json.loads(path.read_text(encoding='utf-8'))
    if prepared['commit'] is None:
        return place, prepared['note'], None
    if (prepared['identity'], prepared['branch'], prepared['path']) != (place.identity, place.branch, place.directory):
        return place, '资料位置在准备之后改过', None
    return place, None if place.commit else place.unreadable(), prepared['note']


def register(context, name, body, record, directory, *, by, at, again=False, source_ok=(), note=None):
    """登记一份业务 SOP（sop submit）：把确认人与这次用到的资料写进确认记录，其余资料保留；声明了资料位置，或用到了 Notion 页面时，核对规则引用的原文（见 verify）。
    directory 是这次编写工作的目录，again 是这次工作里已经登记过这份 SOP。返回 (确认记录, 记进业务记录库的登记内容, 给会话看的核对结果)；没有核对时最后一项为 None。"""
    rules = sop_rules.rules_in(body, name)[0]
    marks = {rule['rule']: quotes.mark(rule['text']) for rule in rules}
    unknown = [number for number in source_ok if number not in marks]
    if unknown:
        reject(422, 'sop-invalid', 'source-ok', f"{'、'.join(unknown)} 不在 {name} 的业务规则里")
    # 没有声明资料位置时准备的，每份只有名字、位置与摘要。
    given = [dict(dict(state='plain', origin=None), **source)
             for source in json.loads((directory / 'sources.json').read_text(encoding='utf-8'))]
    # 准备时的一版登记过就用完了，之后和别的登记过的资料一样按现在的一版核对：照着提示改好规则直接再登记，用的是提示里的新一版。
    already = {spot(source): source['origin']['commit'] for source in (record.sources if record else ()) if source['origin']}
    given = [source for source in given if not (source['origin'] and spot(source) in already and (again or already[spot(source)] == source['origin']['commit']))]
    place, problem, notes, shipped = prepared_places(context, name, directory, record, given, rules)
    if source_ok and place is None:
        reject(422, 'sop-invalid', 'source-ok', '项目没有声明资料位置，这份 SOP 也没有用到 Notion 页面，不比较资料，去掉 --source-ok')
    base, nothing = last_registered(context, name, record, marks)
    asked = {number for number, mark in marks.items() if base.get(number) != mark}
    record, found = record or Record(), None
    if place and not problem:
        try:
            for number in rewritten(place, record, rules, shipped) - asked:
                asked.add(number)
                base[number] = dict(marks[number], body=None)       # 分不出改没改过：没处理完时，下次登记仍要核对
            found = verify(place, record, rules, asked, base, given=given, source_ok=source_ok, known=nothing is None, shipped=shipped)
        except GIT_ERRORS as error:
            if place.git is None:
                raise
            place.fail(error)
            problem = place.git.unreadable()

    # 没有核对的资料（不在现在这个资料位置里，或这次读不到），没跟上的规则留着，规则改过或写明不用改时才去掉。
    late = {rule for rule, _ in record.stale}
    unseen = {source['name'] for source in record.sources if not (found and source['origin'] and place.holds(source['origin']))}
    record.stale = {(rule, source): commit for (rule, source), commit in record.stale.items()
                    if rule in marks and rule not in source_ok and source in unseen and not (found and rule in asked)}
    for source in given:
        # 没有核对时，登记过的那一版留着：别的规则还没和新的一版比过，换掉之后就看不出它们改没改。
        if found or not (source['origin'] and spot(source) in already):
            record.use(source)
    if found:
        late = set(found.pop('accepted'))
        record.stale.update({(item['rule'], item['name']): item['since'] for item in found['changed']})
        record.behind, record.unchecked = [item['rule'] for item in found['behind']], found['unquoted']
        for source, version in found.pop('used'):
            if version:
                record.use(version)
            elif all(name != source['name'] for _, name in record.stale):
                record.sources.remove(source)       # 文件已经不在，也没有规则等着它
        pending = {*record.behind, *(rule for rule, _ in record.stale)}
    else:
        # 改过的规则等下一次登记再核对，只收下写明了理由的几条。
        record.behind = [number for number in record.behind if number in marks and number not in source_ok]
        record.unchecked = [number for number in record.unchecked if number in marks and number not in asked]
        pending = asked.difference(source_ok) if place or any(source['origin'] for source in record.sources) else set()

    # 时刻写到分钟；这个人在这一分钟里登记过这份 SOP 时写得更细，之后才认得出确认记录说的是哪一次。
    used, moment = {one['stamp'] for _, one in registrations(context, name) if one['by'] == by}, datetime.fromisoformat(at).astimezone()
    stamp = next(text for form in ('%H:%M', '%H:%M:%S', '%H:%M:%S.%f') if (text := moment.strftime('%Y-%m-%d ' + form)) not in used)
    record.signers = [f'- 确认人：{by}（{stamp}，sop-board sop submit）']
    record.settled = {number: line for number, line in record.settled.items() if number in marks and number not in asked | pending}
    for number in source_ok:
        record.settled[number] = f"- 资料{'变了，规则' if number in late else ''}不用改：{number}（{' '.join(note.split())}；{by}，{stamp}）"
    # 没处理完的规则仍以上次登记的为底，下次登记时再核对。
    registered = dict(by=by, at=at, stamp=stamp, rules={number: mark for number in marks if (mark := base.get(number) if number in pending else marks[number])})
    accepted = [f"{'、'.join(source_ok)} 记成了不用改，理由写在确认记录里"] if source_ok else []
    if place is None:
        return record, registered, None
    if problem:
        return record, registered, dict(checked=False, note=problem, text=[f'没有核对出处：{problem}', *accepted])
    text = [*notes, *check_text(found), *accepted, *([nothing] if nothing else [])]
    return record, registered, dict(checked=True, note='；'.join(notes) or None, **found, text=text)


def written_back(context, name, head, body, record):
    """settle_doubts 写回之后，核对改过的规则引用的原文，更新确认记录里还没写上的规则；读不到资料位置时只留着原来列的。head 是写回之前的正文。
    登记过的资料不换成新的一版：别人改过的内容还没有人看过。返回 (核对用的 Places, 还没写上的规则各缺什么（逐行文字）)；没有可核对的资料时第一项为 None。"""
    base = {rule['rule']: quotes.mark(rule['text']) for rule in sop_rules.rules_in(head, name)[0]}
    rules = sop_rules.rules_in(body, name)[0]
    asked = {rule['rule'] for rule in rules if base.get(rule['rule']) != quotes.mark(rule['text'])}
    record.settled = {number: line for number, line in record.settled.items() if number not in asked}
    record.unchecked = [number for number in record.unchecked if number not in asked]
    pages, shipped = [source for source in record.sources if on_notion(source)], Shipped()
    if not context.project.sources and not pages:
        return None, []
    place = Places(Place(context.project, force=True) if context.project.sources else None, Pages(context.project, context.store) if pages else None)
    if pages:
        shipped = shipped_part(context, place.notion, name, record, rules)
        place.notion.load([page for _, page in shipped.pages], fetch=False)
        place.notion.load([source['origin']['path'] for source in pages], force=True)
    if place.broken:
        return place, []
    try:
        found = verify(place, record, rules, asked, base, shipped=shipped)
        for source, version in found['used']:
            if source not in record.sources:
                record.use(version)
        behind = {number for number in record.behind if number not in asked}
        behind |= {item['rule'] for item in [*found['behind'], *found['changed']] if item['rule'] in asked}
        record.behind = [rule['rule'] for rule in rules if rule['rule'] in behind]
        return place, [line.strip() for item in unwritten(context, place, name, body, record, shipped) for line in lacking_lines(item)]
    except GIT_ERRORS as error:
        if place.git is None:
            raise
        place.fail(error)
        return place, []


# ---- 文字 ----

def clip(text):
    text = ' '.join(text.split())
    return text if len(text) <= WIDTH else text[:WIDTH] + '…'


def listed(sentences):
    """几句原文写成一串，太多时只写前几句。"""
    return '、'.join(f'“{clip(text)}”' for text in sentences[:SENTENCES_SHOWN]) + (f' 等 {len(sentences)} 句' if len(sentences) > SENTENCES_SHOWN else '')


def settling(rules):
    """写明不用改的命令；规则不止一条时，编号由会话填。"""
    return f"用 sop submit --source-ok {rules[0] if len(rules) == 1 else '<规则编号>'} --note <理由>"


def both(rule, sentence):
    """一条规则引用的一句改动前后的两行。两句都很长时从不同的地方前面一点开始写。"""
    before, after = (' '.join((text or '').split()) for text in (sentence['before'], sentence['after']))
    start = max(0, len(os.path.commonprefix([before, after])) - WIDTH // 3) if max(len(before), len(after)) > WIDTH else 0
    before, after = (('…' if start and text else '') + clip(text[start:]) for text in (before, after))
    return [f'  {rule} 原来：{before}', f"  {rule} 现在：{after or '没有了，也没有相近的句子'}"]


def rule_lines(rule, sentences):
    result = [line for sentence in sentences[:SENTENCES_SHOWN] for line in both(rule, sentence)]
    return result + ([f'  {rule} 引用的另有 {len(sentences) - SENTENCES_SHOWN} 句也改了'] if len(sentences) > SENTENCES_SHOWN else [])


def lacking_lines(item):
    """一条还没写上的规则缺什么（见 lacking）。"""
    return ([f"  {item['rule']}：{item['why']}"] if item['why'] else []) + [
        f"  {item['rule']}：资料里找不到“{clip(sentence['quote'])}”"
        + (f"，最接近的是{titled(sentence['source'])}的“{clip(sentence['closest'])}”" if sentence['closest'] else '') for sentence in item['missing']]


def other_lines(item):
    return ([f'  新增：{clip(text)}' for text in item['added']] + [f'  删去：{clip(text)}' for text in item['removed']]
            + ([f"  另有 {item['more']} 处没有列出"] if item['more'] else []))


def check_text(found):
    """登记时核对的结果（见 verify）给会话看的文字。没有取到最新一版的资料，只说上次取到的那一版里有，不说都找到了。"""
    result, groups = [], {}
    for item in found['traced']:
        groups.setdefault(tuple((source['where'], source['latest']) for source in item['sources']), []).append(item['rule'])
    result += [f"{'、'.join(rules)} " + ('引用的原文都找到了，在' if all(latest for _, latest in used) else '引用的原文，上次取到的那一版里有：')
               + '、'.join(where if where.startswith('《') else f' {where}' for where, _ in used) for used, rules in groups.items()]
    if groups:
        result.append('找到只说明资料里有这句话：规则写的和它引用的是不是一个意思，逐条再看一遍')
    result += [f"{item['rule']} 引用的“{clip(item['quote'])}”在{titled(item['name'])}里有 {item['count']} 处，只改了其中一处时看不出来：把它前后的字多抄一点，抄到只剩一处"
               for item in found['spread']]
    if found['changed']:
        rules = list(dict.fromkeys(item['rule'] for item in found['changed']))
        result.append(f"资料变了，规则还没跟上：{'、'.join(rules)}。按改后的原文改规则和它引用的那句话，再登记；规则不用改的，" + settling(rules))
        for item in found['changed']:
            result.append(f"  {item['rule']} 引用的那句话" + (f"没有了，{titled(item['name']).lstrip()}已经不在资料位置里" if item['gone'] else f"在{titled(item['name'])}里改了")
                          + f"，规则从{dated(item['since_said'])}起没有跟上")
            result += rule_lines(item['rule'], item['sentences']) if not item['gone'] else []
    if found['behind']:
        rules = [item['rule'] for item in found['behind']]
        result.append(f"资料还没写上：{'、'.join(rules)}。先把结论写进资料（在 Git 里的要推送），再让规则引用刚写进去的原文、登记；资料本来就写着，"
                      '或口径来自别的规则的，' + settling(rules))
        result += [line for item in found['behind'] for line in lacking_lines(item)]
    for item in found['others']:
        result.append(f"资料另有改动：{titled(item['name']).lstrip()}里，下面这些没有规则引用，这次登记后不再列出；"
                      f"上次登记时是{dated(item['registered_said']).rstrip()}，现在是{dated(item['current_said']).rstrip()}")
        result += other_lines(item)
    if found['unquoted']:
        result.append(f"没有改到的 {'、'.join(found['unquoted'])} 没有引用资料里的原文，或引用的找不到；以后资料改了，看不出它们受没受影响")
    return result


# ---- 提示 ----

def prompts(context, *, place=None, force=False, fresh=False, local=True):
    """当前检出各份业务 SOP 的资料提示；没有声明资料位置、没有连接 Notion，也没有 SOP 用到 Notion 页面时返回 None。

    place 是刚读到的 Places（sop prepare 已经取过），不给时在这里取。force 立刻取最新的；fresh 只对 Notion 这样：取一页不到一秒，
    运行 status 的人等得起。tracked 是记着出处的业务 SOP；note 写资料位置没有取到最新一版或没有比较，unread 写哪几个 Notion 页面是这样。
    changed 是规则引用的那句话改了的，others 是没有规则引用的改动，各带查看差异的命令（见 compare）；behind 是资料还没写上的规则，
    各写明缺什么（见 unwritten）；shipped 是随上线带上线、不再和 Notion 比的规则。查看差异的命令与没有取到的原因只在本机给出。"""
    project, records = context.project, records_in(context)
    using = {name for name, (_, record) in records.items() if any(on_notion(source) for source in record.sources)}
    if not project.sources and not project.notion and not using:
        return None
    place = place or Places()
    if place.git is None and project.sources:
        place.git = Place(project, force=force)
    if place.git is None:
        records = {name: found for name, found in records.items() if name in using}
    shipped = {name: Shipped() for name in records}
    if using:
        place.notion = place.notion or Pages(project, context.store)
        for name in using:
            body, record = records[name]
            shipped[name] = shipped_part(context, place.notion, name, record, sop_rules.rules_in(body, name)[0])
        pages = {(name, source['origin']['path']): spot(source) in shipped[name].pages
                 for name in using for source in records[name][1].sources if on_notion(source)}
        place.notion.load([page for (_, page), idle in pages.items() if not idle], force=force or fresh)
        place.notion.load([page for (_, page), idle in pages.items() if idle], fetch=False)
    while True:
        result = dict(changed=[], others=[], elsewhere=[], behind=[])
        try:
            if place.git and not place.broken:
                place.git.read([source['origin']['path'] for _, record in records.values() for source in record.sources if source['origin']
                                and not on_notion(source) and place.holds(source['origin'])])       # 一次读完，下面逐份比时不再读
            for name, (body, record) in records.items():
                for field, items in compare(place, name, body, record, shipped[name], local=local).items():
                    result[field] += items
                if place.broken:        # 找不到的可能就在读不到的资料里：只列确认记录里写着的规则
                    rules = [dict(rule=number, why='', missing=[]) for number in record.behind]
                else:
                    rules = unwritten(context, place, name, body, record, shipped[name])
                if rules:
                    result['behind'].append(dict(sop=name, rules=rules))
            break
        except GIT_ERRORS as error:
            if place.git is None or place.broken:
                raise
            place.fail(error)
    unread, kept = [], []
    for name in sorted(using):
        body, record = records[name]
        pages, rules = [source for source in record.sources if on_notion(source)], sop_rules.rules_in(body, name)[0]
        quoted = [quote for rule in rules if rule['rule'] not in shipped[name].rules for quote in quotes.marks(rule['text'])]
        for source in pages:
            if spot(source) not in shipped[name].pages and (trouble := place.trouble(source)) and (
                    not place.fresh(source) or place.partial(source) or any(place.hidden(source, quote) for quote in quoted)):
                unread.append(dict(sop=name, name=source['name'], note=trouble[0], reason=trouble[1] if local else None))
        by_release = {}
        for rule in rules:
            if rule['rule'] in shipped[name].rules and quoting(place, rule, pages):
                by_release.setdefault(shipped[name].rules[rule['rule']], []).append(rule['rule'])
        kept += [dict(sop=name, rules=numbers, release=release) for release, numbers in by_release.items()]
    git = place.git
    result.update(place=git and git.public(local=local), notion=notion.standing(project) if project.notion else None,
                  note=git and git.note(local=False), reason=git.reason if git and local else None, unread=unread, shipped=kept,
                  local_only=[dict(sop=name, names=names) for name, (_, record) in records.items()
                              if (names := [source['name'] for source in record.sources if source['state'] == 'local'])],
                  tracked=[name for name, (_, record) in records.items() if any(source['origin'] for source in record.sources)])
    return dict(result, text=lines(result))


def quoting(place, rule, pages):
    """这条随上线带上线的规则引用了这几个 Notion 页面里的原文，登记的那一版或更早的一版里的。"""
    return any((text := place.text(source, source['origin']['commit'])) and text.has(quote) or place.wrote(source, quote)
               for quote in quotes.marks(rule['text']) for source in pages if place.holds(source['origin']))


def compare(place, name, body, record, shipped, *, local):
    """一份业务 SOP 登记过的资料和现在的内容比：
    - changed：规则引用的原文改了或没了（rules 各带改动前后的句子），或有新的一版而看不出改了哪几句（blind 写原因）；
    - others：没有规则引用的改动，或没有规则引用的文件已经不在；
    - elsewhere：不在现在这个资料位置里、没有比较的。只换了排版或先后的不列。"""
    result, held, rules = dict(changed=[], others=[], elsewhere=[]), [], sop_rules.rules_in(body, name)[0]

    def between(source, commit, current, **more):
        """一份资料从 commit 那一版到现在的改动。"""
        item = dict(sop=name, name=source['name'], path=source['origin']['path'], **versions_said(place, source, commit, current), **more)
        return dict(item, diff=place.difference(source, commit, current)) if local else item
    for source in record.sources:
        if source['origin'] and place.holds(source['origin']):
            held.append(source)
        elif source['origin'] and place.away(source['origin']):
            origin = source['origin']
            result['elsewhere'].append(dict(sop=name, name=source['name'], path=origin['path'], registered=origin['commit'],
                                            repo=origin['repo'], branch=origin['branch']))
    # 确认记录没有合全的规则，写着出自别的资料的也一起看。
    adrift = lost_track(place, record, held, rules, shipped) - set(record.behind)
    held += [source for source in (place.named_in([rule['text'] for rule in rules if rule['rule'] in adrift]) if adrift else ())
             if all(spot(source) != spot(other) for other in held)]
    latest = {spot(source): source if spot(source) in shipped.pages else place.now(source) for source in held}
    compared, late = Comparison(place, held, latest, record.stale, back=adrift, kept=shipped.rules), {}
    for rule in rules:
        for source, commit, found in compared.lost(rule):
            late.setdefault((spot(source), commit), []).append((rule['rule'], found))
    for source in held:
        version, registered = latest[spot(source)], source['origin']['commit']
        # 合并分支后同一份资料可能留着两行，已经列过的不再列。
        groups, blind = {commit: late.pop((where, commit)) for where, commit in list(late) if where == spot(source)}, None
        if version is source and not groups:
            continue
        current, gone = version['origin']['commit'] if version else place.past(source)[0], version is None
        if compared.texts[spot(source)] is None:
            blind = '它不是能逐句比较的文本'
        elif compared.version(source, registered) is None:
            blind = '登记时的那一版不是能逐句比较的文本' if place.has(source) else place.absent(source)
        if blind:
            groups.pop(registered, None)        # 下面一并列出
        for commit, found in groups.items():
            unread = place.absent(source) if compared.version(source, commit) is None else None
            result['changed'].append(between(source, commit, current, gone=gone, waiting=commit != registered, blind=unread, rules=[
                dict(rule=rule, sentences=compared.sentences(source, commit, lines)) for rule, lines in found]))
        if version is source:
            continue        # 登记之后没有变，只剩还没跟上的规则
        if blind:
            told = {number for found in groups.values() for number, _ in found}
            result['changed'].append(between(source, registered, current, gone=gone, waiting=False, blind=blind, rules=[
                dict(rule=rule['rule'], sentences=[]) for rule in rules if rule['rule'] not in told and not compared.settled(rule, source)
                and source in cited(rule['text'], held)]))
        elif gone and not groups:
            result['others'].append(between(source, registered, current, gone=True, added=[], removed=[], more=0))
        elif not gone and (rest := compared.rest(spot(source), rules)) and rest[0] is source:
            result['others'].append(between(source, registered, current, gone=False, **rest[1]))
    return result


def unwritten(context, place, name, body, record, shipped):
    """资料还没写上的规则，现在各缺什么 [{rule, why, missing}]（见 lacking）：确认记录里列着的，和登记时对得上、现在找不到而没有缘由的
    （见 verify）。列着的，登记之后资料里补上了的写明再登记一次就行；和登记过的一版相同的不列：合并分支后，另一边已经处理完了，或规则又改了回去。"""
    rules = sop_rules.rules_in(body, name)[0]
    marks = {rule['rule']: quotes.mark(rule['text']) for rule in rules}
    base = last_registered(context, name, record, marks)[0] if record.behind else {}
    listed = {number for number in record.behind if base.get(number) != marks.get(number)}
    found = verify(place, record, rules, listed, base, back=False, shipped=shipped)
    there = '引用的原文，上次取到的那一版里已经有了，再登记一次' if place.git and place.git.reason else '引用的原文现在都找得到了，再登记一次'
    lacks = {item['rule']: dict(why='引用的那句话在资料里改了', missing=[]) for item in found['changed']}
    lacks.update({item['rule']: dict(why=there, missing=[]) for item in found['traced']})
    lacks.update({item['rule']: dict(why=item['why'], missing=item['missing']) for item in found['behind']})
    listed.update(item['rule'] for item in found['behind'])
    return [dict(rule=number, **lacks.get(number, dict(why='', missing=[]))) for number in marks if number in listed]


def narrow(found, sops, *, everything=False):
    """只留这几份业务 SOP 的提示；没有可说的时返回 None。缺省给 run prepare：没有规则引用的改动、只在本机的资料与本轮场景无关，不列。"""
    if not found:
        return None
    result = dict(found, **{field: [item for item in found[field] if item['sop'] in sops]
                            for field in ('changed', 'others', 'elsewhere', 'behind', 'local_only', 'unread', 'shipped')},
                  tracked=[name for name in found['tracked'] if name in sops])
    if not everything:
        result.update(others=[], local_only=[])
    if not result['tracked']:
        result['note'] = None       # 这几份没有要比较的资料
    result['text'] = lines(result) + ([line for item in result['shipped'] for line in [
        f"{'、'.join(item['rules'])} 已随上线“{item['release']}”带上线，之后没有再改，不再和 Notion 比；规则一改就重新开始比"]] if everything else [])
    return result if result['text'] else None


def lines(found, *, local=True):
    """提示的文字：status、sop prepare、run prepare、brief 与业务 SOP 页共用；没有提示时为空。缩进的行是上一行的补充。
    local 为假时不写原因和查看差异的命令：brief 里的会转述进报告，报告在内网可看。"""
    result, commands = [], set()

    def compared(item):
        """查看差异的命令，同一份资料的同两版只写一次。"""
        command = item.get('diff')
        if not local or not command or command in commands:
            return []
        commands.add(command)
        return ['  查看差异：' + command]
    for item in found['changed']:
        rules = '、'.join(rule['rule'] for rule in item['rules'])
        versions = (f"规则从{dated(item['registered_said'])}起没有跟上" if item['waiting'] else f"登记时是{dated(item['registered_said']).rstrip()}") + f"，现在是{dated(item['current_said']).rstrip()}"
        if item['blind']:
            result.append(f"资料变了：{item['sop']} 的资料{titled(item['name'])}有新的一版，{versions}。{item['blind']}，看不出改了哪几句"
                          + (f'；用到它的规则有 {rules}' if rules else ''))
        elif item['gone']:
            result.append(f"资料变了：{item['sop']} 的 {rules} 引用的那句话没有了，{titled(item['name']).lstrip()}已经不在资料位置里，登记时是{dated(item['registered_said']).rstrip()}，"
                          f"{item['current_said']} 删掉或移走了它")
        else:
            result.append(f"资料变了：{item['sop']} 的 {rules} 引用的那句话在{titled(item['name'])}里改了，{versions}")
            result += [line for rule in item['rules'] for line in rule_lines(rule['rule'], rule['sentences'])]
        result += compared(item)
    for item in found['behind']:
        result.append(f"资料还没写上：{item['sop']} 的 {'、'.join(rule['rule'] for rule in item['rules'])}")
        result += [line for rule in item['rules'] for line in lacking_lines(rule)]
    for item in found['others']:
        what = f"资料另有改动：{item['sop']} 的资料{titled(item['name'])}"
        result.append(f"{what}已经不在资料位置里，没有规则引用它的原文；登记时是{dated(item['registered_said']).rstrip()}，{item['current_said']} 删掉或移走了它。"
                      '不再是依据的，删去确认记录里的这一行' if item['gone']
                      else f"{what}里，下面这些没有规则引用；登记时是{dated(item['registered_said']).rstrip()}，现在是{dated(item['current_said']).rstrip()}")
        result += other_lines(item) + compared(item)
    for item in found['elsewhere']:
        result.append(f"没有比较：{item['sop']} 的资料{titled(item['name'])}登记时取自 {item['repo']} 的 {item['branch']} 分支 {item['path']}，"
                      '不在现在的资料位置里')
    names = list(dict.fromkeys(name for item in found['local_only'] for name in item['names']))
    if names:
        result.append(f"{len(names)} 份资料只在本机（{'、'.join(names[:NAMES_SHOWN])}{' 等' if len(names) > NAMES_SHOWN else ''}）")
    if found['note']:
        result.append(told(found['note'], local and found['reason']))
    return result + list(dict.fromkeys(told(item['note'], local and item['reason']) for item in found['unread']))
