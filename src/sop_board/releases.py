"""上线登记：分支上线时在本机登记一次，记下当时每条已确认场景的那一版与每条 SOP 规则的原文。

上线记录是事实，不改变任何场景的状态与历史。场景与规则缺省取当前检出的场景目录；给了 ref 时取场景仓库里那个提交上的，
不切分支、不动工作区，上线以后已经在下一个分支上工作也能登记。状态推导（status.py）用它把场景分成已上线与本迭代：
当前内容（编号 + 指纹）出现在某次上线记录里的是已上线，取最近的一次；其余是本迭代（新增或口径变更）。
记录按业务记录库分配的序号排先后，与结果、标注共用一串序号，所以能判断某条结果在上线之前还是之后。
"""
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile

from . import gitops, sop_rules
from .errors import reject
from .store import dumps, now

CONTENT_FIELDS = ('title', 'polarity', 'actor', 'priority', 'verify', 'initial_state', 'steps', 'expected', 'forbidden_effects',
                  'negative_type', 'refs', 'evidence_hints', 'tags', 'node_title')


class Index:
    """产品的全部上线记录，以及每个场景版本所在的最近一次上线。"""

    def __init__(self, releases, scenes):
        self.items = {row['id']: dict(row, human_accepted=bool(row['human_accepted'])) for row in releases}
        self.versions, self.latest, self.members = {}, {}, {row['id']: set() for row in releases}
        order = {row['id']: row['seq'] for row in releases}
        for row in sorted(scenes, key=lambda row: order[row['release']]):
            self.members[row['release']].add((row['scenario'], row['fingerprint']))
            self.versions[(row['scenario'], row['fingerprint'])] = (row['release'], row['state'])
            self.latest[row['scenario']] = (row['release'], row['state'], row['fingerprint'])

    def _entry(self, release, state):
        item = self.items[release]
        return dict(id=item['id'], name=item['name'], at=item['at'], seq=item['seq'], branch=item['branch'],
                    human_accepted=item['human_accepted'], state=state)

    def shipped(self, scenario, fingerprint):
        """这一版内容所在的最近一次上线（带上线时的状态）；没上线过返回 None。"""
        found = self.versions.get((scenario, fingerprint))
        return self._entry(*found) if found else None

    def previous(self, scenario):
        """这个编号最近一次上线的那一版（内容可能与现在不同）；编号没上线过返回 None。"""
        found = self.latest.get(scenario)
        return dict(self._entry(found[0], found[1]), fingerprint=found[2]) if found else None

    def listing(self):
        """上线记录，新到旧。"""
        return [dict(id=item['id'], name=item['name'], at=item['at'], by=item['by'], branch=item['branch'], note=item['note'],
                     human_accepted=item['human_accepted'], scenarios=len(self.members[item['id']]))
                for item in sorted(self.items.values(), key=lambda item: item['seq'], reverse=True)]


def load(db, product):
    releases = db.all('SELECT id, seq, name, branch, note, human_accepted, "by", at FROM releases WHERE product=?', (product,))
    scenes = db.all('SELECT s.release, s.scenario, s.fingerprint, s.state FROM release_scenes s '
                    'JOIN releases r ON r.id = s.release WHERE r.product=?', (product,)) if releases else []
    return Index(releases, scenes)


def _text(value, field, limit, *, required):
    if value is None and not required:
        return None
    if not isinstance(value, str) or '\x00' in value or len(value.strip()) > limit or (required and not value.strip()):
        reject(422, 'release-invalid', field, f"{'须给出' if required else '须为'}不超过 {limit} 字的文字")
    return value.strip() or None


def _at_ref(context, ref):
    """场景仓库里 ref 那个提交上的场景与 SOP 规则：(found, derived, rules, commit)。
    用 git archive 取出那个提交的场景目录来读，校验与状态推导和读检出时一样；不切分支、不动工作区。"""
    from . import scenarios, status
    project, checkout = context.project, context.checkout
    root = checkout.paths.get(project.scenario_repo)
    if root is None:
        reject(409, 'scenario-dir-missing', 'scenarios', '当前检出里没有声明的场景仓库')
    try:
        commit = gitops.text(root, 'rev-parse', '--verify', '--quiet', f'{ref}^{{commit}}')
    except (subprocess.CalledProcessError, OSError):
        commit = ''
    if not commit:
        reject(422, 'release-ref-not-found', 'ref', f'场景仓库里找不到 {ref}：远端分支写 origin/<分支>，先 git fetch')
    directory = project.scenario_path.as_posix()
    try:
        archive = gitops.git(root, 'archive', '--format=tar', commit, '--', directory)
    except (subprocess.CalledProcessError, OSError):
        reject(422, 'release-ref-not-found', 'ref', f'{ref} 上没有场景目录 {directory}')
    with tempfile.TemporaryDirectory(prefix='sop-board-release-') as temporary:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(temporary, filter='data')
        found = scenarios.scan(Path(temporary) / directory, set(project.entries))
        rules = sop_rules.scan(Path(temporary) / directory)
    with context.store.records() as db:
        book = status.Book(db, status.viewer(context))
    return found, status.board(book, found['scenarios']), rules, commit


def add(context, name, *, note=None, human_accepted=False, branch=None, ref=None):
    """登记一次上线：保存每条已确认场景的那一版、当时的状态与所取的结论、上线分支上的处置，以及每条 SOP 规则的原文。

    场景与规则缺省取当前检出的场景目录；ref 给了场景仓库里的分支、标签或提交（如 origin/main）时取那个提交上的，
    这时上线的分支缺省为 ref 去掉 origin/ 的写法，而不是当前检出所在的分支。"""
    from . import config, scenarios
    from .cli import scene_board
    from .status import branch_label
    name = _text(name, 'name', 80, required=True)
    note = _text(note, 'note', 2000, required=False)
    branch = _text(branch, 'branch', 200, required=False)
    ref = _text(ref, 'ref', 200, required=False)
    if ref:
        found, derived, rules, commit = _at_ref(context, ref)
    else:
        found, derived = scene_board(context)
        rules, commit = sop_rules.scan(context.checkout.scenarios_dir(context.project)), None
    problems = scenarios.invalid_files(found)
    if problems:
        files = {Path(p['file']).name if ref else p['file'] for p in problems}
        reject(422, 'scenario-file-invalid', 'scenarios', '场景目录里有不合格的文件，上线记录须包含全部已确认的场景；先修正：'
               + '；'.join(sorted(files)))
    book = derived['book']
    branch = branch or (ref.removeprefix('origin/') if ref else book.viewer.branch)
    scenes = {key: scene for key, scene in found['scenarios'].items() if scene['status'] != 'draft'}
    if not scenes:
        reject(409, 'release-empty', 'scenarios', f'分支 {branch_label(book.viewer.branch)} 上没有已确认的场景')
    store = context.store
    by, at = config.require_operator(), now()
    counts = {}
    with store.records_tx() as db:
        if db.one('SELECT 1 FROM releases WHERE product=? AND name=?', (store.product, name)):
            reject(409, 'release-exists', 'name', f'已有同名的上线记录：{name}')
        release = db.insert('INSERT INTO releases(product, seq, name, branch, note, human_accepted, machine, checkout, "by", at) '
                            'VALUES (?,?,?,?,?,?,?,?,?,?)',
                            (store.product, db.next_seq(), name, branch, note, int(bool(human_accepted)), store.machine['id'],
                             context.checkout.name, by, at))
        for key, scene in sorted(scenes.items()):
            info = derived['items'][key]
            counts[info['state']] = counts.get(info['state'], 0) + 1
            disposition = book.dispositions.get(key, {}).get(branch) if branch else None
            db.execute('INSERT INTO release_scenes(release, scenario, fingerprint, file, node, title, content, state, result, disposition) '
                       'VALUES (?,?,?,?,?,?,?,?,?,?)',
                       (release, scene['id'], scene['fingerprint'], scene['file'], scene['node'], scene['title'],
                        dumps({field: scene[field] for field in CONTENT_FIELDS if field in scene}), info['state'],
                        info.get('result'), dumps(disposition) if disposition else None))
        for sop, items in sorted(rules.items()):
            for rule in items:
                db.execute('INSERT INTO release_rules(release, sop, rule, title, digest, text) VALUES (?,?,?,?,?,?)',
                           (release, sop, rule['rule'], rule['title'], rule['digest'], rule['text']))
    return dict(ok=True, release=dict(id=release, name=name, branch=branch, note=note, human_accepted=bool(human_accepted), by=by, at=at),
                source=dict(ref=ref, commit=commit) if ref else None,
                scenarios=len(scenes), rules=sum(len(items) for items in rules.values()), states=counts,
                without_pass=sum(count for state, count in counts.items() if state != 'pass'),
                drafts=sorted(key for key, scene in found['scenarios'].items() if scene['status'] == 'draft'))


def left_behind(db, release):
    """一次上线时没有通过的场景：上线记录里保存的编号、所在文件、标题、当时的状态与处置，按编号排序。
    取自登记时的快照，之后的结果、改动与处置都不影响。"""
    return [dict(row, disposition=json.loads(row['disposition']) if row['disposition'] else None) for row in db.all(
        "SELECT scenario, file, title, state, disposition FROM release_scenes WHERE release=? AND state <> 'pass' ORDER BY scenario",
        (release,))]


def _require(db, product, release):
    row = db.one('SELECT * FROM releases WHERE product=? AND id=?', (product, release))
    if row is None:
        reject(404, 'release-not-found', 'release', f'没有上线记录 #{release}')
    return dict(row, human_accepted=bool(row['human_accepted']))


def remove(context, release):
    """删掉登记错的上线记录（连同当时保存的场景与规则）；场景的状态与历史不受影响。"""
    store = context.store
    with store.records_tx() as db:
        row = _require(db, store.product, release)
        db.execute('DELETE FROM release_scenes WHERE release=?', (release,))
        db.execute('DELETE FROM release_rules WHERE release=?', (release,))
        db.execute('DELETE FROM releases WHERE id=?', (release,))
    return dict(ok=True, removed=dict(id=row['id'], name=row['name']))


def show(context, release, *, scenario=None, found=None):
    """一次上线的记录：当时的每条场景（状态、处置、与现在检出的差别）；给出场景编号时另带那一版的内容。

    found 是已经读出的场景目录（scenarios.scan 的结果），不给时现读。"""
    from . import scenarios, status
    store = context.store
    if found is None:
        found = scenarios.scan(context.checkout.scenarios_dir(context.project), set(context.project.entries))
    with store.records() as db:
        row = _require(db, store.product, release)
        scenes = db.all('SELECT scenario, fingerprint, file, node, title, state, result, disposition, content FROM release_scenes '
                        'WHERE release=? ORDER BY file, node, scenario', (release,))
        rules = db.value('SELECT count(*) FROM release_rules WHERE release=?', (release,))
    items, counts, detail = [], {}, None
    for scene in scenes:
        current = found['scenarios'].get(scene['scenario'])
        today = 'removed' if current is None else 'same' if current['fingerprint'] == scene['fingerprint'] else 'changed'
        counts[scene['state']] = counts.get(scene['state'], 0) + 1
        item = dict(scenario=scene['scenario'], file=scene['file'], node=scene['node'], title=scene['title'],
                    fingerprint=scene['fingerprint'], state=scene['state'], label=status.LABELS.get(scene['state'], scene['state']),
                    result=scene['result'], disposition=json.loads(scene['disposition']) if scene['disposition'] else None,
                    today=today, today_label=TODAY[today])
        items.append(item)
        if scenario is not None and scene['scenario'] == scenario:
            detail = dict(item, content=json.loads(scene['content']))
    if scenario is not None and detail is None:
        reject(404, 'scenario-not-found', 'scenario', f'上线记录 #{release} 里没有场景 {scenario}')
    info = dict(id=row['id'], name=row['name'], branch=row['branch'], note=row['note'], human_accepted=row['human_accepted'],
                by=row['by'], at=row['at'])
    result = dict(ok=True, release=info, total=len(items), states=counts, rules=rules,
                  without_pass=sum(count for state, count in counts.items() if state != 'pass'))
    if scenario is not None:
        result['scenario'] = detail
    else:
        result['scenarios'] = items
    return result


def summary(context, release, *, found=None):
    """上线记录页用的概要：上线时各状态的条数、当时的处置条数、SOP 规则条数，以及这些场景与现在检出的差别。"""
    data = show(context, release, found=found)
    today, disposed = dict.fromkeys(TODAY, 0), {}
    for item in data['scenarios']:
        today[item['today']] += 1
        if item['disposition']:
            disposed[item['disposition']['kind']] = disposed.get(item['disposition']['kind'], 0) + 1
    return dict(total=data['total'], states=data['states'], without_pass=data['without_pass'], rules=data['rules'],
                today=today, disposed=disposed)


# 上线记录里的场景与现在检出的差别。
TODAY = {'same': '内容未变', 'changed': '之后改过', 'removed': '已不在场景目录'}
