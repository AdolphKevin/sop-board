"""上线登记：分支上线时在本机登记一次，记下当时每条可执行场景的那一版与每条 SOP 规则的原文。

上线记录是事实，不改变任何场景的状态与历史。场景与规则缺省取当前检出的场景目录；给了 ref 时取场景仓库里那个提交上的，
不切分支、不动工作区，上线以后已经在下一个分支上工作也能登记。

每次上线保存的是当时全部可执行场景的快照；一次上线“带上线”的场景与规则是与上一次上线的快照相比新增或改过的
（第一次上线是全部）。上线时各状态的条数、上线遗留与 release:<编号> 范围都只算带上线的这些，沿用上一次上线、
内容没变的场景归到当初带它上线的那一次。状态推导（status.py）用它把场景分成已上线与本迭代：当前内容（编号 + 指纹）
在某次上线记录里的是已上线，取带它上线的那一次（同一版内容先改走又改回时取最近带上线的一次）；其余是本迭代（新增或口径变更）。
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
    """产品的全部上线记录，每次上线带上线的场景版本，以及每个场景版本由哪次上线带上线。"""

    def __init__(self, releases, scenes):
        self.items = {row['id']: dict(row, human_accepted=bool(row['human_accepted'])) for row in releases}
        self.versions, self.latest, self.members, self.totals = {}, {}, {row['id']: set() for row in releases}, {}
        snapshots = {row['id']: {} for row in releases}
        for row in scenes:
            snapshots[row['release']][row['scenario']] = (row['fingerprint'], row['state'])
        before = {}
        for item in sorted(releases, key=lambda row: row['seq']):
            release, snapshot = item['id'], snapshots[item['id']]
            self.totals[release] = len(snapshot)
            for scenario, (fingerprint, state) in snapshot.items():
                if before.get(scenario) != fingerprint:
                    self.members[release].add((scenario, fingerprint))
                    self.versions[(scenario, fingerprint)] = (release, state)
                self.latest[scenario] = (*self.versions[(scenario, fingerprint)], fingerprint)
            before = {scenario: fingerprint for scenario, (fingerprint, _) in snapshot.items()}

    def _entry(self, release, state):
        item = self.items[release]
        return dict(id=item['id'], name=item['name'], at=item['at'], seq=item['seq'], branch=item['branch'],
                    human_accepted=item['human_accepted'], state=state)

    def shipped(self, scenario, fingerprint):
        """带这一版内容上线的那次上线（带上线时的状态）；没上线过返回 None。"""
        found = self.versions.get((scenario, fingerprint))
        return self._entry(*found) if found else None

    def previous(self, scenario):
        """这个编号最近一次上线的那一版（内容可能与现在不同）及带它上线的那次上线；编号没上线过返回 None。"""
        found = self.latest.get(scenario)
        return dict(self._entry(found[0], found[1]), fingerprint=found[2]) if found else None

    def listing(self):
        """上线记录，新到旧。shipped 是这次带上线的场景条数，total 是上线时全部可执行场景的条数。"""
        return [dict(id=item['id'], name=item['name'], at=item['at'], by=item['by'], branch=item['branch'], note=item['note'],
                     human_accepted=item['human_accepted'], shipped=len(self.members[item['id']]), total=self.totals[item['id']])
                for item in sorted(self.items.values(), key=lambda item: item['seq'], reverse=True)]


def load(db, product):
    releases = db.all('SELECT id, seq, name, branch, note, human_accepted, "by", at FROM releases WHERE product=?', (product,))
    scenes = db.all('SELECT s.release, s.scenario, s.fingerprint, s.state FROM release_scenes s '
                    'JOIN releases r ON r.id = s.release WHERE r.product=?', (product,)) if releases else []
    return Index(releases, scenes)


def _before(db, product, seq=None):
    """上一次上线（seq 之前最近的一次；seq 为 None 时取最近的一次）的场景快照 {编号: 指纹} 与规则 {(SOP, 规则): 原文摘要}。
    没有上一次上线时都为空，第一次上线带上线全部场景与规则。"""
    row = db.one('SELECT id FROM releases WHERE product=?' + ('' if seq is None else ' AND seq<?') + ' ORDER BY seq DESC LIMIT 1',
                 (product,) if seq is None else (product, seq))
    if row is None:
        return {}, {}
    scenes = {item['scenario']: item['fingerprint'] for item in db.all(
        'SELECT scenario, fingerprint FROM release_scenes WHERE release=?', (row['id'],))}
    rules = {(item['sop'], item['rule']): item['digest'] for item in db.all(
        'SELECT sop, rule, digest FROM release_rules WHERE release=?', (row['id'],))}
    return scenes, rules


def _changes(before, scenes):
    """与上一次上线的快照相比每条场景的变化：new 新增、changed 口径变更；内容没变的不在结果里。"""
    return {scenario: 'new' if scenario not in before else 'changed'
            for scenario, fingerprint in scenes.items() if before.get(scenario) != fingerprint}


def _rule_changes(before, rules):
    """与上一次上线相比 SOP 规则的条数：total 上线时全部、new 新增、changed 原文改过、removed 删除。"""
    return dict(total=len(rules), new=sum(key not in before for key in rules),
                changed=sum(key in before and before[key] != digest for key, digest in rules.items()),
                removed=sum(key not in rules for key in before))


def _text(value, field, limit, *, required):
    if value is None and not required:
        return None
    if not isinstance(value, str) or '\x00' in value or len(value.strip()) > limit or (required and not value.strip()):
        reject(422, 'release-invalid', field, f"{'须给出' if required else '须为'}不超过 {limit} 字的文字")
    return value.strip() or None


def _at_ref(context, ref):
    """场景仓库里 ref 那个提交上的场景与 SOP 规则：(found, derived, rules, commit)。
    用 git archive 取出那个提交的场景目录来读，校验与状态推导和读检出时一样；不切分支、不动工作区。"""
    from . import online, review, scenarios, status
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
        found = scenarios.scan(Path(temporary) / directory, set(project.entries), historical=True)
        rules = sop_rules.scan(Path(temporary) / directory)
    base, _, reason = online.baseline(project, root)
    known = base['online']['scenes'] if base else online.scenes_at(project, root, commit)
    with context.store.records() as db:
        review.assess(db, context.store.product, found['scenarios'], rules, base, known)
        book = status.Book(db, status.viewer(context))
    return found, dict(status.board(book, found['scenarios']), online_warning=reason), rules, commit


def pending_choices(context, branch=None, rules=None):
    from . import choices
    current, base = choices.material(context)
    with context.store.records() as db:
        items = choices.select(db, context.store.product, branch or choices.branch(context), current if rules is None else rules, base)
    return {key: rows for key in ('unseen', 'waiting')
            if (rows := [dict(id=i['id'], title=i['title'], line=i['line']) for i in items if i[key]])}


def add(context, name, *, note=None, human_accepted=False, branch=None, ref=None):
    """登记一次上线：保存每条可执行场景的那一版、当时的状态与所取的结论、上线分支上的处置，以及每条 SOP 规则的原文。
    输出的条数只算这次带上线的（与上一次上线相比新增或改过的）场景与规则，另给上线时的全部条数。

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
        reject(422, 'scenario-file-invalid', 'scenarios', '场景目录里有不合格的文件，上线记录须包含全部可执行的场景；先修正：'
               + '；'.join(sorted(files)))
    book = derived['book']
    branch = branch or (ref.removeprefix('origin/') if ref else book.viewer.branch)
    scenes = {key: scene for key, scene in found['scenarios'].items() if scene['status'] != 'draft'}
    if not scenes:
        from . import review
        reason = review.instruction(found['scenarios'], found['scenarios']) if found['scenarios'] else ''
        reject(409, 'release-empty', 'scenarios', f'分支 {branch_label(book.viewer.branch)} 上没有可执行的场景。' + reason)
    store = context.store
    pending = pending_choices(context, branch, rules)
    by, at = config.require_operator(), now()
    counts = {}
    with store.records_tx() as db:
        if db.one('SELECT 1 FROM releases WHERE product=? AND name=?', (store.product, name)):
            reject(409, 'release-exists', 'name', f'已有同名的上线记录：{name}')
        before_scenes, before_rules = _before(db, store.product)
        changes = _changes(before_scenes, {scene['id']: scene['fingerprint'] for scene in scenes.values()})
        rule_counts = _rule_changes(before_rules, {(sop, rule['rule']): rule['digest'] for sop, items in rules.items() for rule in items})
        release = db.insert('INSERT INTO releases(product, seq, name, branch, note, human_accepted, machine, checkout, "by", at) '
                            'VALUES (?,?,?,?,?,?,?,?,?,?)',
                            (store.product, db.next_seq(), name, branch, note, int(bool(human_accepted)), store.machine['id'],
                             context.checkout.name, by, at))
        for key, scene in sorted(scenes.items()):
            info = derived['items'][key]
            if scene['id'] in changes:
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
    return dict(ok=True, **pending, release=dict(id=release, name=name, branch=branch, note=note, human_accepted=bool(human_accepted), by=by, at=at),
                source=dict(ref=ref, commit=commit) if ref else None, total=len(scenes), shipped=len(changes),
                new=sum(kind == 'new' for kind in changes.values()), changed=sum(kind == 'changed' for kind in changes.values()),
                states=counts, without_pass=sum(count for state, count in counts.items() if state != 'pass'), rules=rule_counts,
                online_warning=derived.get("online_warning"), drafts=sorted(key for key, scene in found['scenarios'].items() if scene['status'] == 'draft'))


def left_behind(db, release):
    """一次上线带上线、上线时没有通过的场景：上线记录里保存的编号、所在文件、标题、当时的状态与处置，按编号排序。
    取自登记时的快照，之后的结果、改动与处置都不影响；沿用上一次上线、内容没变的场景归在当初带它上线的那一次。"""
    row = db.one('SELECT product, seq FROM releases WHERE id=?', (release,))
    before, _ = _before(db, row['product'], row['seq'])
    rows = db.all("SELECT scenario, fingerprint, file, title, state, disposition FROM release_scenes WHERE release=? AND state <> 'pass' "
                  'ORDER BY scenario', (release,))
    return [dict(scenario=row['scenario'], file=row['file'], title=row['title'], state=row['state'],
                 disposition=json.loads(row['disposition']) if row['disposition'] else None)
            for row in rows if before.get(row['scenario']) != row['fingerprint']]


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
    """一次上线的记录：当时的每条场景（状态、处置、与上一次上线相比的变化、与现在检出的差别）；给出场景编号时另带那一版的内容。
    states、without_pass 与 today 的条数只算这次带上线的场景（change 为 new 或 changed 的）。

    found 是已经读出的场景目录（scenarios.scan 的结果），不给时现读。"""
    from . import scenarios, status
    store = context.store
    if found is None:
        found = scenarios.scan(context.checkout.scenarios_dir(context.project), set(context.project.entries))
    with store.records() as db:
        row = _require(db, store.product, release)
        scenes = db.all('SELECT scenario, fingerprint, file, node, title, state, result, disposition, content FROM release_scenes '
                        'WHERE release=? ORDER BY file, node, scenario', (release,))
        before_scenes, before_rules = _before(db, store.product, row['seq'])
        rule_counts = _rule_changes(before_rules, {(item['sop'], item['rule']): item['digest'] for item in db.all(
            'SELECT sop, rule, digest FROM release_rules WHERE release=?', (release,))})
    changes = _changes(before_scenes, {scene['scenario']: scene['fingerprint'] for scene in scenes})
    items, counts, detail = [], {}, None
    for scene in scenes:
        current = found['scenarios'].get(scene['scenario'])
        today = 'removed' if current is None else 'same' if current['fingerprint'] == scene['fingerprint'] else 'changed'
        change = changes.get(scene['scenario'])
        if change:
            counts[scene['state']] = counts.get(scene['state'], 0) + 1
        item = dict(scenario=scene['scenario'], file=scene['file'], node=scene['node'], title=scene['title'],
                    fingerprint=scene['fingerprint'], state=scene['state'], label=status.LABELS.get(scene['state'], scene['state']),
                    result=scene['result'], disposition=json.loads(scene['disposition']) if scene['disposition'] else None,
                    change=change, today=today, today_label=TODAY[today])
        items.append(item)
        if scenario is not None and scene['scenario'] == scenario:
            detail = dict(item, content=json.loads(scene['content']))
    if scenario is not None and detail is None:
        reject(404, 'scenario-not-found', 'scenario', f'上线记录 #{release} 里没有场景 {scenario}')
    info = dict(id=row['id'], name=row['name'], branch=row['branch'], note=row['note'], human_accepted=row['human_accepted'],
                by=row['by'], at=row['at'])
    result = dict(ok=True, release=info, total=len(items), shipped=len(changes),
                  new=sum(kind == 'new' for kind in changes.values()), changed=sum(kind == 'changed' for kind in changes.values()),
                  states=counts, without_pass=sum(count for state, count in counts.items() if state != 'pass'), rules=rule_counts)
    if scenario is not None:
        result['scenario'] = detail
    else:
        result['scenarios'] = items
    return result


def summary(context, release, *, found=None):
    """上线记录页用的概要：这次带上线的场景条数（新增、口径变更）与上线时各状态的条数、当时的处置条数、SOP 规则的增改删，
    以及带上线的场景与现在检出的差别；另给上线时全部可执行场景的条数。"""
    data = show(context, release, found=found)
    today, disposed = dict.fromkeys(TODAY, 0), {}
    for item in data['scenarios']:
        if not item['change']:
            continue
        today[item['today']] += 1
        if item['disposition']:
            disposed[item['disposition']['kind']] = disposed.get(item['disposition']['kind'], 0) + 1
    return dict(total=data['total'], shipped=data['shipped'], new=data['new'], changed=data['changed'],
                states=data['states'], without_pass=data['without_pass'], rules=data['rules'], today=today, disposed=disposed)


# 上线记录里的场景与现在检出的差别。
TODAY = {'same': '内容未变', 'changed': '之后改过', 'removed': '已不在场景目录'}
