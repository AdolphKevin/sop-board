"""按场景编号推导同意状态，按规则口径推导核对状态。审阅页与命令使用同一份数据。"""
from collections import Counter, defaultdict
import json
import re
from urllib.parse import quote, urlencode

from . import daemon, online, quotes, releases, scenarios, sop_rules
from .errors import APIError, reject
from .store import now

WAITING = re.compile(r'有 (\d+) 处批注没处理')


def apply_approvals(db, product, scenes, base):
    approved = {r['scenario']: dict(r) for r in db.execute(
        'SELECT * FROM approvals WHERE product=? AND revoked_at IS NULL', (product,))}
    live = base['online']['scenes'] if base else {}
    for key, scene in scenes.items():
        scene['status'] = 'confirmed' if key in live or key in approved else 'draft'
    return approved


def pending_count(context):
    directory = context.checkout.scenarios_dir(context.project, readable=True)
    if directory is None:
        return 0
    scenes = scenarios.scan(directory, set(context.project.entries))['scenarios']
    base, _, _ = online.baseline(context.project, context.checkout.paths[context.project.scenario_repo], scenes_only=True)
    with context.store.records() as db:
        apply_approvals(db, context.store.product, scenes, base)
    return sum(scene['status'] == 'draft' for scene in scenes.values())


def refs(scene):
    return list(dict.fromkeys(sop_rules.rule_refs(scene.get('refs'))))


def sops_of(scene):
    return {ref.split('#')[0] for ref in refs(scene)}


def placement(scenes):
    """文件 → 归位问题。每个场景在每份 SOP 中只算一次。"""
    existing, touched, homes = set(), defaultdict(Counter), defaultdict(Counter)
    for scene in scenes.values():
        name = scene['file']
        if scene['status'] == 'confirmed':
            existing.add(name)
            for sop in sops_of(scene):
                homes[sop][name] += 1
        else:
            touched[name].update(sorted(sops_of(scene)))
    issues = {}
    for name, sops in touched.items():
        if name in existing or not sops or not all(homes[sop] for sop in sops):
            continue
        places = defaultdict(list)
        for sop, _ in sops.most_common(3):
            files = homes[sop]
            targets = '、'.join(f'{file}.yaml' for file, _ in files.most_common(3))
            if len(files) > 3:
                targets += f' 等 {len(files)} 个文件'
            places[targets].append(sop)
        if len(sops) == 1:
            issues[name] = f'{name}.yaml 应并进 ' + next(iter(places))
        else:
            groups = []
            for targets, names in places.items():
                extra = f' 等 {len(sops)} 份 SOP' if len(places) == 1 and len(sops) > 3 else ''
                groups.append('、'.join(names) + extra + ' 应并进 ' + targets)
            total = f'（涉及 {len(sops)} 份 SOP，只列前三份）' if len(places) > 1 and len(sops) > 3 else ''
            issues[name] = f'{name}.yaml 应按规则归位{total}，' + '，'.join(groups)
    return issues


def rule_range(numbers):
    parts = []
    start = end = None
    for n in sorted(numbers):
        if end is not None and n == end + 1:
            end = n
            parts[-1] = f'R{start}～R{end}'
        else:
            start = end = n
            parts.append(f'R{n}')
    return '、'.join(parts)


def brief(reasons, sop=None):
    """把逐条原因归并成给人看的一段：相同的原因写在一起，几条规则的批注写合计。"""
    groups, waiting, others = defaultdict(set), {}, {}
    for reason in reasons:
        ref, _, problem = reason.partition(' ')
        rule = sop_rules.split_reference(ref)
        if not rule or not rule[1][1:].isdigit():
            others[reason] = None
            continue
        count = WAITING.fullmatch(problem)
        if count:
            waiting[ref] = int(count[1])
        groups[rule[0], 'waiting' if count else problem].add(int(rule[1][1:]))
    by_problem = defaultdict(list)
    for (name, problem), numbers in groups.items():
        by_problem[problem].append((name + '#' if name != sop else '') + rule_range(numbers))
    total = f"{'共有' if len(waiting) > 1 else '有'} {sum(waiting.values())} 处批注没处理"
    messages = ['、'.join(labels) + ' ' + (total if problem == 'waiting' else problem) for problem, labels in by_problem.items()]
    return '；'.join([*messages, *others])


def checks(db, product, rules, base):
    live = base['online']['rules'] if base else {}
    checked = {(r['rule'], r['digest']) for r in db.execute(
        'SELECT DISTINCT rule,digest FROM rule_checks WHERE product=?', (product,))}
    opened = {r[0] for r in db.execute("SELECT DISTINCT target FROM annotations WHERE product=? AND status='open'", (product,))}
    result = {}
    for sop, items in rules.items():
        for rule in items:
            ref = sop_rules.reference(sop, rule['rule'])
            digest = quotes.mark(rule['text'])['body']
            if live.get(ref, {}).get('body') == digest:
                result[ref] = 'online'
            elif (ref, digest) not in checked:
                result[ref] = 'unchecked'
            else:
                result[ref] = 'open' if ref in opened else 'checked'
    return result


class Review:
    def __init__(self, context, *, strict=False, local=True):
        self.product = context.store.product
        self.directory = context.checkout.scenarios_dir(context.project)
        if self.directory is None:
            reject(409, 'scenario-dir-missing', 'scenarios', '当前分支还没有配置场景目录')
        self.found = scenarios.scan(self.directory, set(context.project.entries))
        if strict and (problems := scenarios.invalid_files(self.found)):
            raise APIError(422, 'scenario-file-invalid', problems)
        self.scenes = self.found['scenarios']
        self.texts = {}
        self.rules = sop_rules.scan(self.directory, texts=self.texts)
        self.base, note, reason = online.baseline(context.project, context.checkout.paths[context.project.scenario_repo])
        self.warning = (reason if local and reason else note) if context.project.online_branch else None
        self.by_ref = {sop_rules.reference(sop, r['rule']): r for sop, items in self.rules.items() for r in items}
        self.under = defaultdict(list)
        for key, scene in self.scenes.items():
            for ref in refs(scene):
                self.under[ref].append(key)

    def load(self, db):
        product = self.product
        self.approvals = apply_approvals(db, product, self.scenes, self.base)
        self.check = checks(db, product, self.rules, self.base)
        self.notes = defaultdict(list)
        for row in db.execute('SELECT * FROM annotations WHERE product=? ORDER BY id', (product,)):
            kind = 'rule' if sop_rules.split_reference(row['target']) else 'scenario'
            self.notes[row['target']].append(dict(row, kind=kind, gap=json.loads(row['gap']) if row['gap'] else None))
        self.misplaced = placement(self.scenes)
        return self

    def select(self, sops=(), states=()):
        return [ref for ref, state in self.check.items()
                if (not sops or ref.split('#')[0] in sops) and (not states or state in states)]

    def pending(self, sops=()):
        return [key for key, scene in self.scenes.items() if scene['status'] == 'draft'
                and (not sops or sops_of(scene).intersection(sops))]

    def reasons(self, key):
        scene = self.scenes.get(key)
        if scene is None:
            return [f'{key} 场景不存在']
        if scene['status'] != 'draft':
            return [f'{key} 已经同意']
        reasons = []
        if not refs(scene):
            reasons.append(f'{key} 没有引用 SOP 规则')
        for ref in refs(scene):
            state = self.check.get(ref)
            if state is None:
                reasons.append(ref + ' 不存在')
            elif state == 'unchecked':
                reasons.append(ref + ' 还没核对')
            elif state == 'open':
                count = sum(n['status'] == 'open' for n in self.notes[ref])
                reasons.append(f'{ref} 有 {count} 处批注没处理')
        if any(n['status'] == 'open' for n in self.notes[key]):
            reasons.append(f'{key} 有批注没处理')
        if scene['file'] in self.misplaced:
            reasons.append(self.misplaced[scene['file']])
        return reasons


def read(context, *, strict=False, local=True):
    view = Review(context, strict=strict, local=local)
    with context.store.records() as db:
        return view.load(db)


def annotations(view, sops=(), include_resolved=False):
    targets = set(view.select(sops))
    if sops:
        targets.update(k for k, scene in view.scenes.items() if sops_of(scene).intersection(sops))
    return sorted([note for target, notes in view.notes.items() if not sops or target in targets
                   for note in notes if include_resolved or note['status'] == 'open'], key=lambda n: n['id'])


def approve(context, ids, sops, *, by, via='session', fingerprints=None, local=True):
    from .authoring import signer_name
    by = signer_name(by)
    store = context.store
    view = Review(context, local=local)
    approved, skipped, issues = [], [], []
    with store.records_tx() as db:
        db.lock_sequence()
        view.load(db)
        scenes = view.scenes
        invalid_selection = False
        for key in dict.fromkeys(ids or view.pending(sops)):
            reasons = view.reasons(key)
            if sops and key in scenes and not sops_of(scenes[key]).intersection(sops):
                reasons.append('不在指定的 SOP 内')
            if ids and reasons:
                invalid_selection = True
            if fingerprints is not None and key in scenes and fingerprints.get(key) != scenes[key]['fingerprint']:
                reasons.append('场景内容已变或页面没有显示这条场景，请刷新后审阅')
            if reasons:
                issues.extend(reasons)
                skipped.append(dict(scenario=key, reason='；'.join(reasons),
                                    code='placement-invalid' if scenes.get(key, {}).get('file') in view.misplaced else 'draft-not-ready'))
            else:
                approved.append(key)
        if invalid_selection or not approved:
            problems = [dict(field=r['scenario'], problem=r['reason'], code=r['code']) for r in skipped]
            code = 'placement-invalid' if not ids and skipped and all(r['code'] == 'placement-invalid' for r in skipped) else 'draft-not-ready'
            raise APIError(409, code, problems or [dict(field='scenarios', problem='没有待审场景')],
                           approved=[], skipped=skipped, summary=brief(issues), approved_by=by, online_warning=view.warning)
        for key in approved:
            db.execute('INSERT INTO approvals(product,scenario,fingerprint,approved_by,via,approved_at) VALUES (?,?,?,?,?,?)',
                       (store.product, key, scenes[key]['fingerprint'], by, via, now()))
    return dict(ok=True, approved=approved, skipped=skipped, summary=brief(issues), approved_by=by, online_warning=view.warning)


def show(context, sops=(), *, local=True, details=True):
    view = read(context, local=local)
    store = context.store
    with store.records() as db:
        shipped = None if context.project.online_branch else releases.load(db, store.product)
        live = view.base['online']['scenes'] if view.base else {}
        unavailable = {}
        unspecified = {}
        for row in db.execute('SELECT rule,digest,result FROM rule_checks WHERE product=? ORDER BY id', (store.product,)):
            if row['rule'] in view.by_ref and quotes.mark(view.by_ref[row['rule']]['text'])['body'] == row['digest']:
                result = json.loads(row['result'])
                unspecified[row['rule']] = result['unspecified']
                unavailable[row['rule']] = [c for c in result['clauses'] if not c['scenarios'] and c.get('note')]
    with store.local() as db:
        running = db.execute("SELECT id,scope FROM launches WHERE checkout=? AND kind='check' AND status='running'",
                             (context.checkout.id,)).fetchone()

    def describe(key):
        scene = view.scenes[key]
        changed = (key in live and live[key] != scene['fingerprint']) if shipped is None else (
            shipped.previous(key) and not shipped.shipped(key, scene['fingerprint']))
        row = dict(id=key, title=scene['title'], status=scene['status'], changed=bool(changed))
        if details:
            row.update({k: scene[k] for k in ('fingerprint', *scenarios.CONTENT_FIELDS)})
            row['approval'] = view.approvals.get(key)
        return row

    pending = view.pending(sops)
    blockers = {key: reasons for key in pending if (reasons := view.reasons(key))}
    missing = [dict(describe(key), reasons=blockers[key], annotations=view.notes[key]) for key in pending
               if not refs(view.scenes[key]) or any(ref not in view.check for ref in refs(view.scenes[key]))]
    sections = {}
    opened = set()
    selected = view.select(sops)
    online_only = {key for key in pending if all(view.check.get(ref) == 'online' for ref in refs(view.scenes[key]))}
    for ref in selected:
        keys = view.under[ref]
        if view.check[ref] == 'online':
            keys = [k for k in keys if k in online_only or view.scenes[k]['status'] == 'confirmed']
        rows = [describe(k) for k in keys]
        new = [row['id'] for row in rows if row['status'] == 'draft']
        if not new and view.check[ref] == 'online':
            continue
        sop = ref.split('#')[0]
        section = sections.setdefault(sop, dict(sop=sop, rules=[], pending=[], blockers=[]))
        rule = view.by_ref[ref]
        notes = view.notes[ref] + [n for key in keys for n in view.notes[key]]
        opened.update(n['id'] for n in notes if n['status'] == 'open')
        item = dict(rule=ref, title=rule['title'], check=view.check[ref], scenarios=rows,
                    annotations=notes, unspecified=unspecified.get(ref, []), unavailable=unavailable.get(ref, []))
        if details:
            item['text'] = rule['text']
        section['rules'].append(item)
        section['pending'].extend(new)
    for section in sections.values():
        section['pending'] = list(dict.fromkeys(section['pending']))
        section['blockers'] = list(dict.fromkeys(reason for key in section['pending'] for reason in blockers.get(key, [])))
        section['summary'] = brief(section['blockers'], section['sop'])
    opened.update(n['id'] for scene in missing for n in scene['annotations'] if n['status'] == 'open')
    state = daemon.describe(context.project)
    url = (state['url'] + '/p/' + quote(context.project.name) + '/review?' + urlencode(dict(checkout=context.checkout.name))
           if local and state['running'] else None)
    return dict(ok=True, checkout=context.checkout.name, url=url, sops=sorted(sections.values(), key=lambda s: -len(s['pending'])),
                blockers=blockers, summary=brief(reason for group in blockers.values() for reason in group),
                pending=pending, missing=missing, to_check=view.select(sops, ['unchecked']),
                involved=sum(any(s['status'] == 'draft' for s in rule['scenarios'])
                             for section in sections.values() for rule in section['rules']),
                open_annotations=len(opened), checking=json.loads(running['scope']) if running else [],
                online_warning=view.warning, invalid_files=[p['problem'] for p in scenarios.invalid_files(view.found)])
