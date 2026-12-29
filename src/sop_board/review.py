"""从线上、验收、核对记录和本检出编写记录推导可执行范围与说明范围。"""
from datetime import datetime, timedelta, timezone
from collections import Counter, defaultdict
from functools import lru_cache
from importlib.resources import files
import json
from pathlib import Path
import re
import shlex
from string import Template
from urllib.parse import quote, urlencode

from . import choices, config, daemon, explain, online, quotes, scenarios, sop_rules
from .errors import APIError, reject

WAITING = re.compile(r'有 (\d+) 处批注没处理')


CHECKER = '独立核对'
WRITER = '写说明的 AI'
ACTIONS = {'checking-rules': '拿资料核对规则', 'checking-scenes': '核对场景', 'writing-guide': '写说明', 'checking-guide': '核对说明'}
# 使用者在对话里说的话
ANSWER, RECHECK, REPLACE = '处理说明页的批注', '处理场景的核对意见', '把放错位置或引用不到规则的场景改好'
LIMIT = 2   # 同样的内容，每一步最多自动做几次
# 提示词也算“同样的内容”：换了新版，旧版没做成的重新做。
PROMPTS = sop_rules.digest(''.join(files('sop_board').joinpath('prompts', name + '.md').read_text(encoding='utf-8')
                                   for name in ('check', 'guide', 'check-guide')))
FAILED = {'stopped': '被人停止了', 'failed': 'AI 会话出错退出', 'no-work': 'AI 没做完就结束了'}


def clean(text):
    return re.sub(r'TC_[A-Z0-9_]{3,}_[0-9]{3,}|inbox:\d+', '', text)


def normalized(text):
    return '\n'.join(quotes.norm(quotes.LEAD.sub('', line, count=1)) for line in text.splitlines())


def refs(scene):
    return list(dict.fromkeys(sop_rules.rule_refs(scene.get('refs'))))


def sops_of(scene):
    return {ref.split('#')[0] for ref in refs(scene)}


def placement(scenes):
    """文件 → 归位问题。每个场景在每份 SOP 中只算一次。"""
    existing, touched, homes = set(), defaultdict(Counter), defaultdict(Counter)
    for scene in scenes.values():
        name = scene['file']
        if scene['old']:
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


def waiting(db, product):
    """没处理的批注，按目标计数，不含要照资料改的（choices.sourced）。"""
    return Counter(row['target'] for row in db.execute("SELECT target,gap FROM annotations WHERE product=? AND status='open'", (product,))
                   if not choices.sourced(json.loads(row['gap'] or '{}')))


def checks(db, product, rules, base, opened):
    live = base['online']['rules'] if base else {}
    checked = {(r['rule'], r['digest']) for r in db.execute(
        'SELECT DISTINCT rule,digest FROM rule_checks WHERE product=?', (product,))}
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

    def load_notes(self, db, where=''):
        self.notes = defaultdict(list)
        for row in db.execute(f'SELECT * FROM annotations WHERE product=?{where} ORDER BY id', (self.product,)):
            kind = 'guide' if row['target'].endswith('#guide') else 'rule' if sop_rules.split_reference(row['target']) else 'scenario'
            self.notes[row['target']].append(dict(row, kind=kind, gap=json.loads(row['gap']) if row['gap'] else None))

    def load_guides(self, db, branch):
        self.rule_bodies = {}
        checked = db.execute('SELECT DISTINCT digest,sop,branch FROM guide_checks WHERE product=?', (self.product,)).fetchall()
        self.checked_units = {r['digest'] for r in checked}
        checked = {(r['sop'], r['branch']) for r in checked}
        self.dropped = defaultdict(list)       # 场景缺口里决定不补的，规则改掉那句话就不再算
        for row in db.execute("SELECT target,gap,note FROM annotations WHERE product=? AND status='rejected' "
                              "AND gap IS NOT NULL ORDER BY id", (self.product,)):
            rule = self.by_ref.get(row['target'])
            gap = json.loads(row['gap']) if rule else None
            if gap and 'clause' in gap and normalized(gap['clause']) in normalized(clean(rule['text'])):
                self.dropped[row['target']].append(dict(clause=gap['clause'], wrong=gap['wrong'], note=row['note']))
        here = {sop: {} for sop in self.rules}
        for key, scene in self.scenes.items():
            for sop in sops_of(scene).intersection(here):
                here[sop][key] = scene['fingerprint']
        versions = []
        for row in db.execute('SELECT id,sop,body,scenes,branch FROM guides WHERE product=? ORDER BY id DESC', (self.product,)):
            if row['sop'] not in here:
                continue
            saved = json.loads(row['scenes'])
            if (row['branch'] or '') == branch:
                versions.append((0, row, saved))
            elif not saved.keys().isdisjoint(self.scenes):
                versions.append((1 + len(saved.items() ^ here[row['sop']].items()), row, saved))
        # 这个分支写过的，用自己最新的一版，场景文件改到一半读不出来时也留着；没写过的，用和这里的场景最对得上的一版。
        self.guides = {}
        for _, row, saved in sorted(versions, key=lambda version: version[0]):
            sop = row['sop']
            if sop in self.guides and self.guides[sop]['shown']:
                continue
            if sop not in self.guides:
                errors = []
                doc = explain.parse(self, sop, row['body'], errors)
                self.guides[sop] = dict(doc, id=row['id'], saved=saved, body=row['body'], errors=errors,
                                        here=(row['branch'] or '') == branch)
            # 有一版核对过，就给人看过了：之后场景、规则或说明怎么改，都一直能打开。
            self.guides[sop]['shown'] = (sop, row['branch']) in checked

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
        # 说明写到了、也核对过的场景；别的分支写的说明由那边核对。
        done = {sop: doc['saved'] for sop, doc in self.guides.items() if doc['shown'] or not doc['here']}
        for key, scene in self.scenes.items():
            sop = self.owner(key)
            # 新场景核对完、说明还没做好的也算，否则做到一半这份 SOP 会从页面上消失。
            pending = scene['status'] == 'draft' or not scene['old'] and key not in done.get(sop, ())
            if sop in self.rules and (key in self.written or pending):
                groups[sop].append(key)
        # 这个分支写好、还没核对过的说明，场景执行过以后也留着等核对。
        for sop, doc in self.guides.items():
            if doc['here'] and not doc['shown'] and sop not in groups:
                groups[sop] = [key for key in doc['saved'] if key in self.scenes]
        return groups

    def unchecked(self, sop):
        return [u for u in self.guides.get(sop, {}).get('units', {}).values() if not u['checked']]

    def open_notes(self, target):
        return [n for n in self.notes[target] if n['status'] == 'open' and not choices.sourced(n['gap'])]

    def lacks_guide(self, sop, keys):
        doc = self.guides.get(sop)
        return not doc or doc['errors'] or set(keys).difference(doc['saved'])

    def tasks(self, sops=(), *, groups=None):
        if groups is None:
            groups = self.groups()
        selected = list(dict.fromkeys(sops or groups))
        write, check = [], []
        for sop in selected:
            if self.lacks_guide(sop, groups[sop]) or self.open_notes(sop + '#guide'):
                write.append(sop)
            if self.unchecked(sop):
                check.append(sop)
        return dict(guides_to_write=write, guides_to_check=check)


def submissions(context):
    """本检出登记过的写场景工作各自的结果。"""
    with context.store.local() as local:
        return [json.loads(row[0]) for row in local.execute(
            "SELECT result FROM local_work WHERE checkout=? AND kind='draft' AND status='submitted' "
            "AND json_extract(scope,'$[0]')='write'", (context.checkout.id,))]


def known_scenes(context, base):
    """已有场景的编号：线上分支上的。没有声明线上分支或读不到时，取本检出最近一次提交里的，在这里新写的不算。"""
    if base:
        return set(base['online']['scenes'])
    root = context.checkout.paths.get(context.project.scenario_repo)
    if not root:
        return set()
    return online.scenes_at(context.project, root) - {i['scenario'] for r in submissions(context) for i in r['added']}


def assess(db, product, scenes, rules, base, known):
    """逐条判断能不能执行。known 是已有场景的编号（见 known_scenes），它们和有过结果、上过线的一样照常执行。"""
    old = set(known)
    old.update(r[0] for r in db.execute(
        'SELECT DISTINCT scenario FROM results WHERE product=? UNION SELECT scenario FROM release_scenes s '
        'JOIN releases r ON s.release=r.id WHERE r.product=?', (product, product)))
    for key, scene in scenes.items():
        scene['old'] = key in old
    misplaced = placement(scenes)
    opened = waiting(db, product)
    check = checks(db, product, rules, base, opened)
    for key, scene in scenes.items():
        reasons = []
        if not scene['old']:
            links = refs(scene)
            if not links:
                reasons.append('没有引用 SOP 规则')
            for ref in links:
                if ref not in check:
                    reasons.append(ref + ' 不存在')
                elif check[ref] == 'unchecked':
                    reasons.append(ref + ' 还没核对')
                if opened[ref]:
                    reasons.append(f'{ref} 有 {opened[ref]} 处批注没处理')
            if opened[key]:
                reasons.append(f'场景有 {opened[key]} 处批注没处理')
            if scene['file'] in misplaced:
                reasons.append(misplaced[scene['file']])
        scene['reasons'] = reasons
        scene['status'] = 'draft' if reasons else 'confirmed'
    return check, misplaced


def instruction(scenes, keys):
    problems = brief(r for k in keys for r in scenes[k]['reasons'])
    sop = next((ref.split('#')[0] for k in keys for ref in refs(scenes[k])), '<文件>')
    return f'{problems}。请运行 sop-board draft check --sop {sop} 和 sop-board draft annotations 查看并处理。'


def written(context, db, scenes):
    keys = {item['scenario'] for result in submissions(context) for field in ('added', 'changed') for item in result[field]}
    shipped = {(r[0], r[1]) for r in db.execute('SELECT scenario,fingerprint FROM release_scenes s '
                                               'JOIN releases r ON s.release=r.id WHERE r.product=?', (context.store.product,))}
    return {k for k in keys.intersection(scenes) if (k, scenes[k]['fingerprint']) not in shipped}


def status_tasks(context, db, scenes, rules, checks):
    view = GuideIndex(context.store.product, scenes, rules)
    view.check = checks
    view.written = written(context, db, scenes)
    view.load_notes(db, " AND status='open'")
    view.load_guides(db, choices.branch(context))
    return view.tasks()


class Review(GuideIndex):
    def __init__(self, context, *, strict=False, local=True):
        self.context = context
        self.directory = context.checkout.scenarios_dir(context.project)
        if self.directory is None:
            reject(409, 'scenario-dir-missing', 'scenarios', '当前分支还没有配置场景目录')
        self.found = scenarios.scan(self.directory, set(context.project.entries))
        if strict and (problems := scenarios.invalid_files(self.found)):
            raise APIError(422, 'scenario-file-invalid', problems)
        self.texts = {}
        super().__init__(context.store.product, self.found['scenarios'], sop_rules.scan(self.directory, texts=self.texts))
        self.base, note, reason = online.baseline(context.project, context.checkout.paths[context.project.scenario_repo])
        self.known = known_scenes(context, self.base)
        self.warning = (reason if local and reason else note) if context.project.online_branch else None

    def load(self, db):
        product = self.product
        self.check, self.misplaced = assess(db, product, self.scenes, self.rules, self.base, self.known)
        self.written = written(self.context, db, self.scenes)
        branch = choices.branch(self.context)
        self.fixes = choices.fixes(db, product, branch, self.by_ref)
        self.load_notes(db)
        self.load_guides(db, branch)
        self.load_results(db)
        return self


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


def url_for(context, sop=None):
    state = daemon.describe(context.project)
    if state['running']:
        query = dict(checkout=context.checkout.name)
        if sop:
            query['sop'] = sop
        return state['url'] + '/p/' + quote(context.project.name) + '/guides?' + urlencode(query)


def describe(view, sop, pending):
    doc = view.guides.get(sop)
    linked = set(doc['saved']) if doc else set()
    units = doc['units'] if doc else {}
    since = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    answered, omitted = [], []
    for note in annotations(view, [sop], include_resolved=True):
        person = note['author'] not in (CHECKER, WRITER)
        if note['status'] != 'open' and (note['resolved_at'] < since if person else note['status'] == 'adopted'):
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
    return dict(sop=sop, title=title[1].strip() if title else sop.removesuffix('.md'), pending=pending,
                guide={k: doc[k] for k in ('id', 'lead', 'points', 'sections', 'units', 'errors')} if doc else None,
                scenes=scenes, answered=answered, omitted=omitted)


@lru_cache(maxsize=1024)
def launch_batch(log):
    # 启动目录独占，准备信息写一次，此后只读。
    return json.loads(Path(log).with_name('review.json').read_text(encoding='utf-8'))


def preparation(context, view, groups):
    from . import launcher
    history = defaultdict(list)
    busy = set()
    with context.store.local() as db:
        writes = {r[0] for r in db.execute(
            "SELECT DISTINCT status FROM local_work WHERE checkout=? AND kind='draft' AND json_extract(scope,'$[0]')='write'",
            (context.checkout.id,))}
        for row in db.execute("SELECT * FROM launches WHERE checkout=? AND kind IN ('check','guide') ORDER BY id DESC",
                              (context.checkout.id,)):
            if row['status'] == 'running':
                busy.add(row['id'])
            if not row['log']:
                continue
            try:
                entry = launch_batch(row['log']).copy()
            except FileNotFoundError:
                continue
            if entry['step'] == 'checking-rules':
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
    states = {sop: next_action(view, sop, keys, history[sop], writes, busy, invalid)
              for sop, keys in groups.items()}
    for sop, entries in history.items():
        if sop not in groups and entries[0]['id'] in busy:
            step = entries[0]['step']
            states[sop] = dict(status=step, status_text='AI 正在' + ACTIONS[step], running=entries[0]['id'],
                               automatic=False, own=False)
    return states


def own_prompt(context, title, sop, state):
    """交给使用者自己的 AI 的一段话，不限客户端：从现在差的那一步做起，做到要换一个对话为止。"""
    home = context.project.data.parent
    option = [] if home == config.HOME.resolve() else ['--data', str(home)]

    def command(action, sops, *flags):
        return shlex.join(['sop-board', 'draft', action, *flags, *option, *('--sop=' + s for s in sops)])

    values = dict(directory=context.checkout.paths[context.project.scenario_repo], title=title, url=url_for(context, sop) or '看板的「说明」页')
    if state['step'] == 'checking-guide':
        name, values['check'] = 'own-check-guide', command('check', [sop], '--here', '--guide')
    else:
        steps = [f"核对场景：`{command('check', state['targets'], '--here')}`"] if state['step'] == 'checking-scenes' else []
        steps.append(f"写说明：`{command('guide', [sop])}`")
        name, values['steps'] = 'own-guide', '\n'.join(f'{i}. {step}' for i, step in enumerate(steps, 1))
    text = Template(files('sop_board').joinpath('prompts', name + '.md').read_text(encoding='utf-8')).substitute(values)
    if option:
        text += f"\n`prompt.md` 里的 `sop-board` 命令都加上 `{shlex.join(option)}`。\n"
    return text


def around(view, keys):
    """这批场景所引的规则，和验证这些规则的全部场景：写说明时一起读，它们的批注要先处理。"""
    rules = sorted({r for k in keys for r in refs(view.scenes[k])})
    return rules, sorted({*keys, *(k for r in rules for k in view.under.get(r, ()))})


def batch_digest(view, sop, keys):
    rules, scenes = around(view, keys)
    targets = [*rules, *scenes, sop + '#guide']
    return sop_rules.digest(json.dumps([
        PROMPTS, sorted((k, view.scenes[k]['fingerprint']) for k in keys),
        [(r, view.rule_body(r)) for r in rules],
        sorted((n['id'], n['status']) for t in targets for n in view.notes.get(t, ()) if n['author'] != CHECKER)
    ]))


def next_step(view, sops=()):
    """写场景的会话接着做什么：先照资料改规则，再处理批注、核对，都做完了就执行。"""
    groups = {sop: keys for sop, keys in view.groups().items() if not sops or sop in sops}
    rules, scenes = around(view, [k for keys in groups.values() for k in keys])
    notes = sum(len(view.open_notes(t)) for t in [*rules, *scenes])
    notes += sum(n['author'] != CHECKER for sop in groups for n in view.open_notes(sop + '#guide'))
    if scenarios.invalid_files(view.found):
        return '有场景文件不合格，先按列出的问题改好。'
    if fixes := [f for f in view.fixes if not sops or f['rule'].split('#')[0] in sops]:
        return f'规则有 {len(fixes)} 处要照产品资料改：运行 sop-board choice wait 查看，先改好规则。场景不受影响，照常能执行。'
    if notes:
        return f'有 {notes} 处批注没处理：运行 sop-board draft annotations 查看，改好后用 sop-board draft resolve 登记。'
    if any(view.check.get(r) == 'unchecked' for r in rules):
        return '规则还没核对：运行 sop-board draft check 核对场景。'
    if view.pending(sops):
        return '还有场景不能执行：运行 sop-board draft show 查看原因。'
    return '场景都核对过了：运行 sop-board run launch 执行。'


def unanswered(view, sop, targets):
    """要由写场景的会话处理的批注：人在说明上写的，或场景与规则上的。"""
    human = sum(n['author'] != CHECKER for n in view.open_notes(sop + '#guide'))
    if human:
        return dict(status_text=f'有 {human} 处批注还没处理', amount=[human, '处批注'], say=ANSWER)
    if notes := sum(len(view.open_notes(t)) for t in targets):
        return dict(status_text=f'场景有 {notes} 处核对意见，等写场景的对话处理', amount=[notes, '处核对意见'], say=RECHECK)


def next_action(view, sop, keys, history=(), writes=(), busy=(), invalid=False):
    active = next((entry for entry in history if entry['id'] in busy), None)
    result = dict(running=active['id'] if active else None, target=sop, automatic=False, own=False)

    def state(status, status_text, **extra):
        return dict(result, status=status, status_text=status_text, **extra)

    digest = batch_digest(view, sop, keys)
    attempts = [e for e in history if e['digest'] == digest]
    latest = attempts[0] if attempts else {}
    tried = Counter(e['step'] for e in attempts)
    objections = view.open_notes(sop + '#guide')
    result['digest'] = digest
    related, scenes = around(view, keys)
    unchecked = list(dict.fromkeys(r.split('#')[0] for r in related if view.check.get(r) == 'unchecked'))
    waiting = unanswered(view, sop, [*scenes, *related])
    misplaced = sum(view.scenes[k]['file'] in view.misplaced or
                    any(r not in view.check for r in refs(view.scenes[k])) for k in keys)
    if unchecked:
        step = 'checking-scenes'
        result['target'] = unchecked[0]
    elif waiting:
        return state('session', **waiting)
    elif misplaced:
        return state('session', f'{misplaced} 条场景放错了位置或引用不到规则，等写场景的对话处理',
                     amount=[misplaced, '条要归位'], say=REPLACE)
    elif view.lacks_guide(sop, keys) or objections and max(tried['writing-guide'], tried['checking-guide']) < LIMIT:
        step = 'writing-guide'
    elif view.unchecked(sop):
        step = 'checking-guide'
    elif objections:
        # 说明只供阅读：改过一次还对不上的标在原处给读的人看，不再来回改。
        return state('ready', f'写好了，有 {len(objections)} 处和场景没对上，标在原处')
    else:
        return state('ready', '写好了')
    if active and (step != 'checking-scenes' or active['step'] == step):
        return state(active['step'], 'AI 正在' + ACTIONS[active['step']])
    result['running'] = None
    if invalid:
        return state(step, '等场景文件修好后再准备')
    # 看板不接着做的，页面给一段话，交给使用者自己的 AI。
    hand = dict(own=True, step=step, targets=unchecked)
    failed = latest.get('outcome') in FAILED
    # 停掉过，或者连着没做成：后面几步看板也不再插手，免得和使用者自己的 AI 做重了。
    given_up = failed and (latest['status'] == 'stopped' or tried[latest['step']] >= LIMIT)
    automatic = 'submitted' in writes and not given_up
    if tried[step] >= LIMIT or failed and not automatic and latest['step'] == step:
        reason = FAILED.get(latest['outcome'], '自动做的次数用完了')
        return state('stuck', f"{ACTIONS[step]}没有自动做成：{reason}（运行记录 #{latest['id']}）", **hand)
    if step == 'checking-scenes' and 'prepared' in writes:
        return state(step, 'AI 还在写场景', **hand)
    if automatic:
        return state(step, '等待看板准备', automatic=True)
    return state(step, {'checking-scenes': '场景还没核对，说明还没写', 'checking-guide': '说明写好了，要由另一个对话核对'}.get(
        step, '说明要跟着场景改' if sop in view.guides else '说明还没写'), **hand)


def file_notice(invalid):
    count = len({p['file'] for p in invalid})
    old = all('请删掉这一行' in p['problem'] for p in invalid)
    return dict(title='旧格式的场景文件' if old else '格式有误的场景文件', text='改好之前，看不到里面的场景',
                amount=[count, '个文件'], say='整理旧格式的场景' if old else '修正场景文件格式')


def show(context, sops=(), *, local=True):
    view = read(context, local=local)
    groups = view.groups()
    pending = [k for k in view.pending() if not sops or sops_of(view.scenes[k]).intersection(sops)]
    blockers = {k: view.scenes[k]['reasons'] for k in pending}
    states = preparation(context, view, groups)
    warnings = [f"{k} {view.scenes[k]['title']}：引用不到规则，请检查场景文件" for k in pending
                if not refs(view.scenes[k]) or any(r not in view.check for r in refs(view.scenes[k]))]
    linked = defaultdict(set)
    for key, scene in view.scenes.items():
        for name in sops_of(scene):
            linked[name].add(key)
    items = []
    for sop in view.rules:
        if sop not in states:
            rules = view.select([sop])
            waiting = unanswered(view, sop, [*rules, *{k for r in rules for k in view.under[r]}])
            if waiting:
                states[sop] = dict(dict(running=None, automatic=False, own=False, status='session'), **waiting)
        if sops and sop not in sops:
            continue
        item = describe(view, sop, groups.get(sop, []))
        # 说明核对过一版就一直给人看；readable 之外的几项说它现在还差什么。
        readable = view.guides.get(sop, {}).get('shown', False)
        item.update(readable=readable, outdated=bool(readable and (view.lacks_guide(sop, groups.get(sop, ())) or view.unchecked(sop))),
                    objections=sum(n['author'] == CHECKER for n in view.open_notes(sop + '#guide')),
                    to_fix=[f for f in view.fixes if f['rule'].split('#')[0] == sop])
        if sop in states:
            item.update({k: v for k, v in states[sop].items() if k not in ('digest', 'target', 'step', 'targets')})
            # 这段话带着本机路径，只给本机。
            if local and item['own']:
                item['prompt'] = own_prompt(context, item['title'], sop, states[sop])
        else:
            item.update(status='ready' if readable else 'absent', status_text='写好了' if readable else '暂无说明',
                        running=None, own=False, automatic=False)
        keys = linked[sop]
        item['blocked'] = {k: blockers[k] for k in sorted(keys.intersection(blockers))}
        item['runnable'] = len(keys) - len(item['blocked'])
        item['draft'] = len(item['blocked'])
        items.append(item)
    invalid = scenarios.invalid_files(view.found)
    notices = []
    if invalid:
        notices.append(file_notice(invalid))
    missing = sum(view.owner(k) not in view.rules for k in pending) if warnings else 0
    if missing:
        notices.append(dict(title='不属于任何 SOP 的场景', text='放错了位置或引用不到规则，说明里写不到它们',
                            amount=[missing, '条场景'], say=REPLACE))
    revision = sop_rules.digest(json.dumps([(s['sop'], s['status'], s['status_text'], s['running'], s['pending'], s['outdated'],
                                             s['objections'], len(s['to_fix']), s['guide'] and s['guide']['id']) for s in items] + [n['amount'] for n in notices]))
    return dict(ok=True, checkout=context.checkout.name, url=url_for(context, sops[0] if len(sops) == 1 else None) if local else None,
                sops=sorted(items, key=lambda s: -len(s['pending'])), warnings=warnings,
                blockers=blockers, summary=brief(reason for group in blockers.values() for reason in group),
                pending=pending, to_check=view.select(sops, ['unchecked']), **view.tasks(sops, groups=groups),
                revision=revision, notices=notices, online_warning=view.warning, next=next_step(view, sops),
                invalid_files=[p['problem'] for p in scenarios.invalid_files(view.found)])
