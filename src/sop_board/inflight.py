"""别处正在改：每个检出相对已上线内容改过或新增的规则与场景（连内容）登记在业务记录库，别的检出据此知道谁在改哪条口径。

- 已上线内容：任何一次上线记录里出现过的场景版本（编号 + 指纹）与规则版本（规则引用 + 原文摘要）。
  没有上线记录时没有可比的内容，不登记。
- 登记随检出的内容同步（sync，由 cli.scene_board 调用）：没提交的改动也算；内容回到已上线的样子或已随上线登记时，登记随之消失。
- 别处：别的机器，或本机别的检出。内容与本检出相同的不算别处在改（同一个分支在两处检出）。
- 规则编号是口径的锚点：别处改了规则、本检出在这条规则下新增或改过场景（或反过来），也算相交。
删掉的规则与场景不登记：从检出的内容分不出“这边删了”与“这边还没合入别人的新增”，合并分支时由 conflicts 按三版列出。
"""
from . import releases, sop_rules
from .errors import reject
from .store import dumps, loads, now

KINDS = {'rule': '规则', 'scenario': '场景'}


def current(rules, scenes, index, shipped):
    """本检出进行中的改动：{(kind, target): item}。rules 是场景目录里各份 SOP 的规则（sop_rules.scan），scenes 是全部场景，
    index 是上线记录（releases.Index），shipped 是上线过的规则版本（releases.rule_versions），规则按口径摘要比较。"""
    items = {}
    if not index.items:
        return items
    for scene in scenes.values():
        if index.shipped(scene['id'], scene['fingerprint']):
            continue
        previous = index.previous(scene['id'])
        items[('scenario', scene['id'])] = dict(
            kind='scenario', target=scene['id'], digest=scene['fingerprint'], base=previous['fingerprint'] if previous else None,
            title=scene['title'], content=dumps({field: scene[field] for field in releases.CONTENT_FIELDS if field in scene}),
            refs=sop_rules.rule_refs(scene.get('refs')), file=scene['file'])
    for sop, listed in rules.items():
        for rule in listed:
            ref = sop_rules.reference(sop, rule['rule'])
            # 口径与上线过的某一版相同（只改了引用写法）不算进行中的改动。
            if (ref, rule['meaning']) in shipped['meanings']:
                continue
            items[('rule', ref)] = dict(kind='rule', target=ref, digest=rule['digest'], base=shipped['latest'].get(ref),
                                        title=rule['title'], content=rule['text'], refs=rule['cites'], file=sop)
    return items


def load(db, viewer):
    """业务记录库里登记的改动（不带内容，内容按需另取）：(本检出的 {(kind, target): row}, 别处的 [row])。"""
    own, others = {}, []
    for row in db.all('SELECT machine, checkout, kind, target, branch, digest, base, title, refs, file, "by", at FROM inflight WHERE product=?',
                      (viewer.product,)):
        item = dict(row, refs=loads(row['refs'], []))
        if (item['machine'], item['checkout']) == (viewer.machine, viewer.checkout):
            own[(item['kind'], item['target'])] = item
        else:
            others.append(item)
    return own, others


def live(others, index, shipped):
    """别处登记的改动里还没上线的：登记之后那一版随某次上线登记了，就不再是进行中的（那个检出下次刷新时自己删掉）。"""
    return [row for row in others
            if not (index.shipped(row['target'], row['digest']) if row['kind'] == 'scenario' else (row['target'], row['digest']) in shipped['versions'])]


def stale(mine, registered, branch):
    """本检出的改动与登记的不一致（内容、位置或分支变了）。"""
    return set(mine) != set(registered) or any(
        (registered[key]['digest'], registered[key]['file'], registered[key]['branch']) != (item['digest'], item['file'], branch)
        for key, item in mine.items())


def sync(store, viewer, mine, registered, *, by):
    """把本检出的改动同步到业务记录库：删掉不再进行中的，写入新增与变了的。"""
    at = now()
    with store.records_tx() as db:
        for kind, target in set(registered) - set(mine):
            db.execute('DELETE FROM inflight WHERE product=? AND machine=? AND checkout=? AND kind=? AND target=?',
                       (viewer.product, viewer.machine, viewer.checkout, kind, target))
        for key, item in mine.items():
            old = registered.get(key)
            if old and (old['digest'], old['file'], old['branch']) == (item['digest'], item['file'], viewer.branch):
                continue
            db.execute('INSERT INTO inflight(product, machine, checkout, kind, target, branch, digest, base, title, content, refs, file, "by", at) '
                       'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(product, machine, checkout, kind, target) DO UPDATE SET '
                       'branch=excluded.branch, digest=excluded.digest, base=excluded.base, title=excluded.title, content=excluded.content, '
                       'refs=excluded.refs, file=excluded.file, "by"=excluded."by", at=excluded.at',
                       (viewer.product, viewer.machine, viewer.checkout, item['kind'], item['target'], viewer.branch, item['digest'],
                        item['base'], item['title'], item['content'], dumps(item['refs']), item['file'], by, at))


def forget(db, product, machine, checkout):
    """检出移除时删掉它登记的改动。"""
    db.execute('DELETE FROM inflight WHERE product=? AND machine=? AND checkout=?', (product, machine, checkout))


def who(row, names):
    """一条别处的改动是谁在哪里改的。"""
    return dict(machine=names.get(row['machine'], row['machine']), checkout=row['checkout'], branch=row['branch'], by=row['by'], at=row['at'],
                change='新增' if row['base'] is None else '改动')


class View:
    """本检出与别处的进行中改动，以及两边相交的地方。"""

    def __init__(self, mine, others, scenes, rules, names):
        self.mine, self.others, self.names = mine, others, names
        self.digests = {('scenario', scene['id']): scene['fingerprint'] for scene in scenes.values()}
        self.digests.update({('rule', sop_rules.reference(sop, rule['rule'])): rule['digest'] for sop, items in rules.items() for rule in items})
        # 别处在改、内容与本检出现在不同的规则与场景（本检出没有这条时是别处新增的）。
        self.differing = {}
        for row in others:
            key = (row['kind'], row['target'])
            if self.digests.get(key) != row['digest']:
                self.differing.setdefault(key, []).append(row)

    def flags(self, kind, target):
        """这条规则或场景在别处的改动（内容与本检出不同的），给页面与命令用，不带内容。"""
        return [who(row, self.names) for row in self.differing.get((kind, target), [])]

    def rows(self, kind, target):
        return self.differing.get((kind, target), [])

    def both(self):
        """两边都改了、内容不同的规则与场景：[(kind, target, 本检出的 item, [别处的 row])]。"""
        return [(kind, target, self.mine[(kind, target)], rows) for (kind, target), rows in sorted(self.differing.items())
                if (kind, target) in self.mine]

    def under_rules(self):
        """一方改了规则、另一方在这条规则下新增或改过场景：
        theirs_rule：别处改了规则，本检出进行中的场景引用它；mine_rule：本检出改了规则，别处进行中的场景引用它。"""
        theirs_rule, mine_rule = [], []
        for (kind, target), rows in sorted(self.differing.items()):
            if kind != 'rule':
                continue
            scenes = sorted(item['target'] for item in self.mine.values() if item['kind'] == 'scenario' and target in item['refs'])
            if scenes:
                theirs_rule.append(dict(rule=target, title=rows[0]['title'], others=[who(row, self.names) for row in rows], scenarios=scenes))
        for item in sorted((item for item in self.mine.values() if item['kind'] == 'rule'), key=lambda item: item['target']):
            rows = [row for row in self.others if row['kind'] == 'scenario' and item['target'] in row['refs']
                    and self.digests.get(('scenario', row['target'])) != row['digest']]
            if rows:
                mine_rule.append(dict(rule=item['target'], title=item['title'],
                                      scenarios=[dict(scenario=row['target'], title=row['title'], **who(row, self.names)) for row in rows]))
        return dict(theirs_rule=theirs_rule, mine_rule=mine_rule)

    def listing(self, *, branch=None, kind=None):
        """别处进行中的改动（内容与本检出不同的），不带内容；here 表示本检出也有这条，mine 表示本检出也在改它。"""
        return [dict(kind=row['kind'], target=row['target'], title=row['title'], file=row['file'], here=(row['kind'], row['target']) in self.digests,
                     mine=(row['kind'], row['target']) in self.mine, **who(row, self.names))
                for (_, _), rows in sorted(self.differing.items()) for row in rows
                if (branch is None or row['branch'] == branch) and (kind is None or row['kind'] == kind)]

    def summary(self):
        """status 用的概要：别处各有多少条在改，以及与本检出相交的地方。"""
        groups = {}
        for rows in self.differing.values():
            for row in rows:
                group = groups.setdefault((row['machine'], row['checkout']), dict(
                    machine=self.names.get(row['machine'], row['machine']), checkout=row['checkout'], branch=row['branch'], by=row['by'],
                    at=row['at'], rules=0, scenarios=0))
                group['rules' if row['kind'] == 'rule' else 'scenarios'] += 1
                group['at'] = max(group['at'], row['at'])
        return dict(mine=dict(rules=sum(1 for kind, _ in self.mine if kind == 'rule'),
                              scenarios=sum(1 for kind, _ in self.mine if kind == 'scenario')),
                    others=sorted(groups.values(), key=lambda group: group['at'], reverse=True),
                    both=[dict(kind=kind, target=target, title=item['title'], others=[who(row, self.names) for row in rows])
                          for kind, target, item, rows in self.both()],
                    **self.under_rules())


def content(kind, raw):
    """登记的内容：规则是原文，场景是四要素等字段。"""
    return raw if kind == 'rule' else loads(raw, {})


def versions(db, product, view, kind, target):
    """一条规则或场景的三版：已上线（最近一次上线记录里的）、本检出进行中的（没有在改时为 None）、别处的各版。"""
    shipped = releases.latest_content(db, product, kind, target)
    mine = view.mine.get((kind, target))
    contents = {(row['machine'], row['checkout']): row['content'] for row in db.all(
        'SELECT machine, checkout, content FROM inflight WHERE product=? AND kind=? AND target=?', (product, kind, target))}
    return dict(kind=kind, target=target, shipped=shipped,
                mine=dict(title=mine['title'], digest=mine['digest'], file=mine['file'], content=content(kind, mine['content'])) if mine else None,
                others=[dict(who(row, view.names), title=row['title'], digest=row['digest'], file=row['file'],
                             content=content(kind, contents.get((row['machine'], row['checkout']))))
                        for row in view.rows(kind, target)])


def export(db, product, view):
    """别处进行中的全部改动连内容，写进编写材料（写 SOP、合并用例）：让会话知道别处把哪条规则、哪条场景改成了什么，
    以及别处已经占用的新规则编号与新场景编号。"""
    contents = {(row['machine'], row['checkout'], row['kind'], row['target']): row['content'] for row in db.all(
        'SELECT machine, checkout, kind, target, content FROM inflight WHERE product=?', (product,))}
    return [dict(kind=row['kind'], target=row['target'], title=row['title'], file=row['file'], refs=row['refs'],
                 here=(row['kind'], row['target']) in view.digests, **who(row, view.names),
                 content=content(row['kind'], contents.get((row['machine'], row['checkout'], row['kind'], row['target']))))
            for (_, _), rows in sorted(view.differing.items()) for row in rows]


def conflicts(db, product, view, *, branch=None):
    """合并分支用：两边都改了的规则与场景各给三版；另列一方改规则、另一方在规则下新增或改过场景的情况。branch 只看对方这个分支。"""
    def wanted(rows):
        return [row for row in rows if branch is None or row['branch'] == branch]
    both = []
    for kind, target, _, rows in view.both():
        if wanted(rows):
            item = versions(db, product, view, kind, target)
            item['others'] = [other for other in item['others'] if branch is None or other['branch'] == branch]
            both.append(item)
    under = view.under_rules()
    if branch is not None:
        under = dict(theirs_rule=[dict(item, others=kept) for item in under['theirs_rule']
                                  if (kept := [other for other in item['others'] if other['branch'] == branch])],
                     mine_rule=[dict(item, scenarios=kept) for item in under['mine_rule']
                                if (kept := [scene for scene in item['scenarios'] if scene['branch'] == branch])])
    return dict(both=both, **under)


def target_of(value):
    """命令里写的对象 → (kind, target)：`<SOP 文件>.md#R<n>` 是规则，其余是场景编号。"""
    value = (value or '').strip()
    if sop_rules.split_reference(value):
        return 'rule', value
    if not value or '#' in value or any(char.isspace() for char in value):
        reject(422, 'inflight-target-invalid', 'target', '写场景编号（如 SOP-12-P01）或规则引用（如 refund.md#R3）')
    return 'scenario', value


def view(context):
    """当前检出的进行中改动与别处的（先把本检出的同步上去）。"""
    from .cli import scene_board
    return scene_board(context)[1]['inflight']


def listing(context, *, branch=None, kind=None):
    changes = view(context)
    return dict(ok=True, checkout=context.checkout.name, changes=changes.listing(branch=branch, kind=kind), **changes.summary())


def show(context, value):
    kind, target = target_of(value)
    changes = view(context)
    with context.store.records() as db:
        item = versions(db, context.store.product, changes, kind, target)
    if item['shipped'] is None and item['mine'] is None and not item['others'] and (kind, target) not in changes.digests:
        reject(404, 'inflight-target-not-found', 'target', f'{KINDS[kind]}不存在，别处也没有在改：{target}')
    item['here'] = (kind, target) in changes.digests
    return dict(ok=True, checkout=context.checkout.name, **item)


def conflicts_for(context, *, branch=None):
    changes = view(context)
    with context.store.records() as db:
        result = conflicts(db, context.store.product, changes, branch=branch)
    return dict(ok=True, checkout=context.checkout.name, branch=branch, **result)


def material(context):
    """编写材料里的 elsewhere 清单：别处进行中的全部改动连内容。"""
    changes = view(context)
    with context.store.records() as db:
        return export(db, context.store.product, changes)
