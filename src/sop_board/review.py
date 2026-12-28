"""按场景编号推导同意状态，按规则口径推导核对状态。审阅页与命令使用同一份数据。"""
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re
from urllib.parse import quote, urlencode

from . import daemon, explain, online, quotes, scenarios, sop_rules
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


CHECKER = '独立核对'
WRITER = '写说明的 AI'
ACTIONS = {'checking-scenes': '核对场景', 'writing-guide': '写说明', 'checking-guide': '核对说明'}
ANSWER, REPLACE = '处理审阅页的批注', '把放错位置或引用不到规则的场景改好'       # 使用者在对话里说的话
LIMITS = {'checking-scenes': 2, 'writing-guide': 5, 'checking-guide': 5}
FAILED = {'stopped': '被人停止了', 'failed': 'AI 会话出错退出', 'no-work': 'AI 没做完就结束了'}


def clean(text):
    return re.sub(r'TC_[A-Z0-9_]{3,}_[0-9]{3,}|inbox:\d+', '', text)


def normalized(text):
    return '\n'.join(quotes.norm(quotes.LEAD.sub('', line, count=1)) for line in text.splitlines())


def ready_count(context):
    view = read(context)
    return sum(not view.blockers(keys) for keys in view.groups().values())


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


class GuideIndex:
    def __init__(self, product, scenes, rules):
        self.product, self.scenes, self.rules = product, scenes, rules
        self.by_ref = {sop_rules.reference(sop, r['rule']): r for sop, items in self.rules.items() for r in items}
        self.under = defaultdict(list)
        for key, scene in self.scenes.items():
            for ref in refs(scene):
                self.under[ref].append(key)

    def select(self, sops=(), states=()):
        return [ref for ref, state in self.check.items()
                if (not sops or ref.split('#')[0] in sops) and (not states or state in states)]

    def pending(self, sops=()):
        return [key for key, scene in self.scenes.items() if scene['status'] == 'draft'
                and (not sops or sops_of(scene).intersection(sops))]

    def load_guides(self, db):
        self.rule_bodies = {}
        self.checked_units = {r[0] for r in db.execute(
            'SELECT DISTINCT digest FROM guide_checks WHERE product=?', (self.product,))}
        self.dropped = defaultdict(list)       # 场景缺口里决定不补的，规则改掉那句话就不再算
        for row in db.execute("SELECT target,gap,note FROM annotations WHERE product=? AND status='rejected' "
                              "AND gap IS NOT NULL ORDER BY id", (self.product,)):
            rule = self.by_ref.get(row['target'])
            gap = json.loads(row['gap']) if rule else None
            if gap and normalized(gap['clause']) in normalized(clean(rule['text'])):
                self.dropped[row['target']].append(dict(clause=gap['clause'], wrong=gap['wrong'], note=row['note']))
        self.guides = {}
        for row in db.execute('SELECT id,sop,body,scenes FROM guides WHERE product=? ORDER BY id DESC', (self.product,)):
            sop = row['sop']
            if sop in self.guides or sop not in self.rules:
                continue
            saved = json.loads(row['scenes'])
            if saved.keys().isdisjoint(self.scenes):
                continue
            errors = []
            doc = explain.parse(self, sop, row['body'], errors)
            self.guides[sop] = dict(doc, id=row['id'], saved=saved, body=row['body'], errors=errors)

    def rule_body(self, ref):
        if ref not in self.rule_bodies:
            self.rule_bodies[ref] = quotes.mark(self.by_ref[ref]['text'])['body'] if ref in self.by_ref else None
        return self.rule_bodies[ref]

    def load_results(self, db):
        self.results, self.earlier = {}, defaultdict(list)     # earlier：每条规则历次核对的结果，从新到旧
        for row in db.execute('SELECT rule,digest,result FROM rule_checks WHERE product=? ORDER BY id', (self.product,)):
            ref = row['rule']
            if ref not in self.by_ref:
                continue
            result = json.loads(row['result'])
            self.earlier[ref].insert(0, result)
            if self.rule_body(ref) == row['digest']:
                self.results[ref] = result

    def owner(self, key):
        links = refs(self.scenes[key])
        for ref in links:
            sop = ref.split('#')[0]
            if sop in self.guides and key in self.guides[sop]['saved']:
                return sop
        if links:
            return next((r for r in links if self.check.get(r) != 'online'), links[0]).split('#')[0]

    def groups(self):
        groups = defaultdict(list)
        for key in self.pending():
            sop = self.owner(key)
            if sop in self.rules:
                groups[sop].append(key)
        return groups

    def unchecked(self, sop):
        return [u for u in self.guides.get(sop, {}).get('units', {}).values() if not u['checked']]

    def open_notes(self, target):
        return [n for n in self.notes[target] if n['status'] == 'open']

    def needs_guide(self, sop, keys):
        doc = self.guides.get(sop)
        return not doc or doc['errors'] or set(keys).difference(doc['saved']) or self.open_notes(sop + '#guide')

    def tasks(self, sops=(), *, groups=None):
        if groups is None:
            groups = self.groups()
        selected = list(dict.fromkeys(sops or groups))
        write, check = [], []
        for sop in selected:
            if self.needs_guide(sop, groups[sop]):
                write.append(sop)
            if self.unchecked(sop):
                check.append(sop)
        return dict(guides_to_write=write, guides_to_check=check)


def status_tasks(db, product, scenes, rules, checks):
    view = GuideIndex(product, scenes, rules)
    view.check = checks
    view.notes = defaultdict(list)
    for row in db.execute("SELECT target,status FROM annotations WHERE product=? AND status='open'", (product,)):
        view.notes[row['target']].append(row)
    view.load_guides(db)
    return view.tasks()


class Review(GuideIndex):
    def __init__(self, context, *, strict=False, local=True):
        self.directory = context.checkout.scenarios_dir(context.project)
        if self.directory is None:
            reject(409, 'scenario-dir-missing', 'scenarios', '当前分支还没有配置场景目录')
        self.found = scenarios.scan(self.directory, set(context.project.entries))
        if strict and (problems := scenarios.invalid_files(self.found)):
            raise APIError(422, 'scenario-file-invalid', problems)
        self.texts = {}
        super().__init__(context.store.product, self.found['scenarios'], sop_rules.scan(self.directory, texts=self.texts))
        self.base, note, reason = online.baseline(context.project, context.checkout.paths[context.project.scenario_repo])
        self.warning = (reason if local and reason else note) if context.project.online_branch else None

    def load(self, db):
        product = self.product
        self.approvals = apply_approvals(db, product, self.scenes, self.base)
        self.check = checks(db, product, self.rules, self.base)
        self.notes = defaultdict(list)
        for row in db.execute('SELECT * FROM annotations WHERE product=? ORDER BY id', (product,)):
            kind = 'guide' if row['target'].endswith('#guide') else 'rule' if sop_rules.split_reference(row['target']) else 'scenario'
            self.notes[row['target']].append(dict(row, kind=kind, gap=json.loads(row['gap']) if row['gap'] else None))
        self.misplaced = placement(self.scenes)
        self.load_guides(db)
        self.load_results(db)
        return self

    def blockers(self, keys):
        return {k: reasons for k in keys if (reasons := self.reasons(k))}

    def reasons(self, key):
        reasons = self.scene_reasons(key)
        if key not in self.scenes or self.scenes[key]['status'] != 'draft':
            return reasons
        sop = self.owner(key)
        if not sop:
            return reasons
        doc = self.guides.get(sop)
        if not doc:
            reasons.append(f'{sop} 的说明还没写')
        elif key not in doc['saved']:
            reasons.append(f'{sop} 的说明还没覆盖全部待审场景')
        else:
            if doc['errors']:
                reasons.append(f'{sop} 的说明引用已失效，请修正后重新发布')
            unchecked = self.unchecked(sop)
            if any(key in u['scenes'] for u in unchecked):
                reasons.append(f'{sop} 的说明有 {len(unchecked)} 处没核对')
            if notes := self.open_notes(sop + '#guide'):
                reasons.append(f'{sop} 的说明有 {len(notes)} 处批注没处理')
        return reasons

    def scene_reasons(self, key):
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
            elif notes := self.open_notes(ref):
                count = len(notes)
                reasons.append(f'{ref} 有 {count} 处批注没处理')
        if self.open_notes(key):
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
        targets.update(s + "#guide" for s in sops)
        targets.update(k for k, scene in view.scenes.items() if sops_of(scene).intersection(sops))
    return sorted([note for target, notes in view.notes.items() if not sops or target in targets
                   for note in notes if include_resolved or note['status'] == 'open'], key=lambda n: n['id'])


def approve(context, ids, sops, *, by, via='session', fingerprints=None, guide=None, local=True):
    from .authoring import signer_name
    by = signer_name(by)
    store = context.store
    view = Review(context, local=local)
    approved, skipped, issues = [], [], []
    with store.records_tx() as db:
        db.lock_sequence()
        view.load(db)
        scenes = view.scenes
        if via == 'person' and (type(guide) is not int or not ids or any(
                key not in scenes or view.guides.get(view.owner(key), {}).get('id') != guide for key in ids)):
            reject(409, 'draft-not-ready', 'guide', '说明已更新或场景不属于这份说明，请刷新后重新审阅')
        invalid_selection = False
        for key in dict.fromkeys(ids or [k for k in view.pending() if not sops or view.owner(k) in sops]):
            reasons = view.reasons(key)
            if sops and key in scenes and view.owner(key) not in sops:
                reasons.append('不在指定的 SOP 内')
            if ids and reasons:
                invalid_selection = True
            if fingerprints is not None and key in scenes and fingerprints.get(key) != scenes[key]['fingerprint']:
                reasons.insert(0, '场景内容已变或页面没有显示这条场景，请刷新后审阅')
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
            db.execute('INSERT INTO approvals(product,scenario,fingerprint,approved_by,via,approved_at,guide) VALUES (?,?,?,?,?,?,?)',
                       (store.product, key, scenes[key]['fingerprint'], by, via, now(), view.guides[view.owner(key)]['id']))
    return dict(ok=True, approved=approved, skipped=skipped, summary=brief(issues), approved_by=by, online_warning=view.warning)


def url_for(context, sop=None):
    state = daemon.describe(context.project)
    if state['running']:
        query = dict(checkout=context.checkout.name)
        if sop:
            query['sop'] = sop
        return state['url'] + '/p/' + quote(context.project.name) + '/review?' + urlencode(query)


def describe(view, sop, pending):
    doc = view.guides.get(sop)
    rules = view.select([sop])
    keys = {k for ref in rules for k in view.under[ref]}
    linked = set(doc['saved']) if doc else set()
    units = doc['units'] if doc else {}
    seen = max((view.approvals[k]['approved_at'] for k in keys if k in view.approvals), default='')
    answered, omitted = [], []
    for note in annotations(view, [sop], include_resolved=True):
        person = note['author'] not in (CHECKER, WRITER)
        # 人写的批注处理完，处理说明就是给他的答复，他同意之后不再显示。
        if note['status'] != 'open' and (note['resolved_at'] <= seen if person else note['status'] == 'adopted'):
            continue
        gap = note['gap']
        if note['kind'] == 'guide' and gap['at'] is None:
            omitted.append(note)
            continue
        if note['kind'] == 'guide':
            matches = [u for u in units.values() if u['text'] == gap['unit']]
            if not matches and doc:
                matches = [s for s in doc['sections'] if s['at'] not in units and s['title'] == gap['unit']]
            if matches:
                unit = next((u for u in matches if u['at'] == gap['at']), matches[0])
                unit.setdefault('notes', []).append(note)
                continue
        if person and note['status'] != 'open':
            answered.append(note)
    scenes = {k: {f: view.scenes[k][f] for f in ('title', 'fingerprint', *scenarios.CONTENT_FIELDS)}
              for k in sorted(linked) if k in view.scenes}
    title = re.search(r'^#[ \t]+(.+)$', view.texts[sop], re.M)
    last = max((view.approvals[k] for k in scenes if k in view.approvals), key=lambda a: a['approved_at'], default=None)
    return dict(sop=sop, approved=dict(count=len(scenes), by=last['approved_by'], at=last['approved_at']) if last else None, title=title[1].strip() if title else sop.removesuffix('.md'), pending=pending,
                guide={k: doc[k] for k in ('id', 'lead', 'points', 'questions', 'sections', 'units', 'errors')} if doc else None,
                scenes=scenes, answered=answered, omitted=omitted)


@lru_cache(maxsize=1024)
def launch_batch(log):
    # 启动目录独占，准备信息写一次，此后只读。
    return json.loads(Path(log).with_name('review.json').read_text(encoding='utf-8'))


def preparation(context, view, groups, blockers):
    from . import launcher
    history = defaultdict(list)
    busy = None
    with context.store.local() as db:
        # 已能同意的说明只需确认有没有尚未退出的会话。
        condition = '' if blockers else " AND status='running'"
        writes = {r[0] for r in db.execute(
            "SELECT DISTINCT status FROM local_work WHERE checkout=? AND kind='draft' AND json_extract(scope,'$[0]')='write'",
            (context.checkout.id,))}
        for row in db.execute("SELECT * FROM launches WHERE checkout=? AND kind IN ('check','guide')" + condition + " ORDER BY id DESC",
                              (context.checkout.id,)):
            if row['status'] == 'running':
                busy = row['id']
            if not row['log']:
                continue
            try:
                entry = launch_batch(row['log']).copy()
            except FileNotFoundError:
                continue
            if entry['sop'] not in groups and row['status'] != 'running':
                continue
            entries = history[entry['sop']]
            if entries and entries[-1]['reset']:
                continue
            entry.update(id=row['id'], status=row['status'])
            if not any(e['digest'] == entry['digest'] for e in entries):
                entry['outcome'] = launcher.state(db, row, local=False)[0]['status']
            entries.append(entry)
    invalid = bool(scenarios.invalid_files(view.found))
    states = {sop: next_action(view, sop, keys, blockers, history[sop], writes, busy, invalid)
              for sop, keys in groups.items()}
    for sop, entries in history.items():
        if sop not in groups and entries[0]['id'] == busy:
            states[sop] = dict(status='approved', status_text='已同意', running=busy,
                               automatic=False, action=None)
    return states


def around(view, keys):
    """这批场景所引的规则，和验证这些规则的全部场景：写说明时一起读，它们的批注要先处理。"""
    rules = sorted({r for k in keys for r in refs(view.scenes[k])})
    return rules, sorted({*keys, *(k for r in rules for k in view.under.get(r, ()))})


def batch_digest(view, sop, keys):
    rules, scenes = around(view, keys)
    targets = [*rules, *scenes, sop + '#guide']
    return sop_rules.digest(json.dumps([
        sorted((k, view.scenes[k]['fingerprint']) for k in keys),
        [(r, view.rule_body(r)) for r in rules],
        sorted((n['id'], n['status']) for t in targets for n in view.notes.get(t, ()) if n['author'] != CHECKER)
    ]))


def unanswered(view, sop, targets):
    """要由写场景的会话处理的批注：人在说明上写的，或场景与规则上的。"""
    human = sum(n['author'] != CHECKER for n in view.open_notes(sop + '#guide'))
    if human:
        return dict(status_text=f'有 {human} 处批注还没处理', amount=[human, '处批注'], say=ANSWER, action='看说明')
    if notes := sum(len(view.open_notes(t)) for t in targets):
        return dict(status_text=f'场景有 {notes} 处核对意见，等写场景的对话处理', amount=[notes, '处核对意见'], say=ANSWER)


def next_action(view, sop, keys, blockers, history=(), writes=(), busy=None, invalid=False):
    active = history[0] if history and history[0]['id'] == busy else None
    result = dict(running=active['id'] if active else None, target=sop, automatic=False, action=None)

    def state(status, status_text, **extra):
        return dict(result, status=status, status_text=status_text, **{'action': None, **extra})

    if not any(k in blockers for k in keys):
        return state('ready', '等你看')
    digest = batch_digest(view, sop, keys)
    attempts = [e for e in history if e['digest'] == digest]
    latest = attempts[0] if attempts else {}
    result['digest'] = digest
    related, scenes = around(view, keys)
    unchecked = next((r for r in related if view.check.get(r) == 'unchecked'), None)
    waiting = unanswered(view, sop, [*scenes, *related])
    misplaced = sum(view.scenes[k]['file'] in view.misplaced or
                    any(r not in view.check for r in refs(view.scenes[k])) for k in keys)
    if unchecked:
        step = 'checking-scenes'
        result['target'] = unchecked.split('#')[0]
    elif waiting:
        return state('session', **waiting)
    elif misplaced:
        return state('session', f'{misplaced} 条场景放错了位置或引用不到规则，等写场景的对话处理',
                     amount=[misplaced, '条要归位'], say=REPLACE)
    elif view.needs_guide(sop, keys):
        step = 'writing-guide'
    else:
        step = 'checking-guide'
    if active:
        return state(active['step'], 'AI 正在' + ACTIONS[active['step']])
    stopped = latest.get('status') == 'stopped'
    if stopped or sum(e['step'] == step for e in attempts) >= LIMITS[step]:
        reason = FAILED.get(latest['outcome'], '试了几次，核对还是对不上')
        return state('stuck', f"{ACTIONS[step]}没有自动做成：{reason}（运行记录 #{latest['id']}）", retry=step,
                     action=None if invalid else '重试')
    if invalid:
        return state(step, '等场景文件修好后再准备')
    if step == 'checking-scenes' and 'prepared' in writes:
        return state(step, 'AI 还在写场景', action='现在就准备')
    if 'submitted' not in writes:
        return state(step, '还没有人准备', action='现在就准备')
    return state(step, 'AI 正在' + ACTIONS[step] if busy else '等待看板准备', automatic=True)


def show(context, sops=(), *, local=True):
    view = read(context, local=local)
    groups = view.groups()
    pending = [k for k in view.pending() if not sops or view.owner(k) in sops]
    blockers = view.blockers(pending)
    states = preparation(context, view, groups, blockers)
    warnings = [f"{k} {view.scenes[k]['title']}：引用不到规则，请检查场景文件" for k in pending
                if not refs(view.scenes[k]) or any(r not in view.check for r in refs(view.scenes[k]))]
    items = []
    for sop in view.rules:
        if sop not in states:
            # 没有待审场景，但还有批注等着处理：核对只看已同意的场景，或同意之后又有人写了疑问。
            rules = view.select([sop])
            waiting = unanswered(view, sop, [*rules, *{k for r in rules for k in view.under[r]}])
            if waiting:
                states[sop] = dict(dict(running=None, automatic=False, action=None, status='session'), **waiting)
        if (sops and sop not in sops) or (not sops and sop not in states and sop not in view.guides):
            continue
        item = describe(view, sop, groups.get(sop, []))
        if sop in states:
            item.update({k: v for k, v in states[sop].items() if k not in ('digest', 'target', 'retry')})
        else:
            item.update(status='approved', status_text='已同意', running=None, action=None, automatic=False)
        items.append(item)
    invalid = scenarios.invalid_files(view.found)
    notices = []
    if invalid:
        count = len({p['file'] for p in invalid})
        old = all('请删掉这一行' in p['problem'] for p in invalid)
        notices.append(dict(title='旧格式的场景文件' if old else '格式有误的场景文件', text='改好之前，看不到里面的待审内容',
                            amount=[count, '个文件'], say='整理旧格式的场景' if old else '修正场景文件格式'))
    missing = sum(view.owner(k) not in view.rules for k in pending) if warnings else 0
    if missing:
        notices.append(dict(title='不属于任何 SOP 的场景', text='放错了位置或引用不到规则，说明里写不到它们',
                            amount=[missing, '条场景'], say=REPLACE))
    revision = sop_rules.digest(json.dumps([(s['sop'], s['status'], s['status_text'], s['running'],
                                             s['pending'], s['guide'] and s['guide']['id']) for s in items] + [n['amount'] for n in notices]))
    return dict(ok=True, checkout=context.checkout.name, url=url_for(context, sops[0] if len(sops) == 1 else None) if local else None,
                sops=sorted(items, key=lambda s: -len(s['pending'])), warnings=warnings,
                blockers=blockers, summary=brief(reason for group in blockers.values() for reason in group),
                pending=pending, to_check=view.select(sops, ['unchecked']), **view.tasks(sops, groups=groups),
                revision=revision, notices=notices, online_warning=view.warning,
                invalid_files=[p['problem'] for p in scenarios.invalid_files(view.found)])
