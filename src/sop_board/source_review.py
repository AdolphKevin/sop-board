"""按本检出编写时的资料，独立核对规则里新增的句子。"""
from collections import defaultdict
from importlib.resources import files
import json
from pathlib import Path
import shlex
import shutil

from . import authoring, choices, config, drafts, explain, quotes, review, sop_rules, sources
from .errors import APIError, reject
from .store import dumps, now
from .time_format import local_date

STEP = 'checking-rules'
ACTION = 'check-sources'


def materials(context):
    """本检出编写过的每份 SOP 用过的资料 {SOP: {资料: 最近给的一版}}：历次编写给出的都算，后来只带一份补充资料时，原来的还是依据。"""
    used = defaultdict(dict)
    with context.store.local() as db:
        rows = db.execute("SELECT dir,result,created_at FROM local_work WHERE checkout=? AND kind='author' AND status='submitted' ORDER BY id",
                          (context.checkout.id,)).fetchall()
    for row in rows:
        listing = Path(row['dir']) / 'sources.json'
        given = [dict(item, given=row['created_at']) for item in drafts.read_json(listing, 'work-invalid')
                 if Path(item['path']).is_file()] if listing.is_file() else []
        names = {sources.basename(item['name']) for item in given}
        for item in json.loads(row['result'])['files']:
            # 没有出处的只认得名字：后来又给了同名的，就是它的新一版。
            kept = {key: old for key, old in used[item['file']].items() if old.get('origin') or sources.basename(old['name']) not in names}
            used[item['file']] = kept | {identity(new): new for new in given}
    return {name: found for name, found in used.items() if found}


def identity(source):
    origin = source.get('origin')
    return (origin['repo'], origin['path']) if origin else (source['name'], source['sha256'])


def body(text):
    return '\n'.join(quotes.own_lines(text)[1:])


def sentences(text):
    return {review.normalized(s): s for s in drafts.sentences(body(text))}


def pending(view, db, used):
    known = defaultdict(set)
    launches = {}
    for row in db.execute('SELECT s.rule,s.sentences,s.launch,w.origin FROM source_checks s JOIN work w ON w.id=s.work '
                          'WHERE s.product=? ORDER BY s.id', (view.product,)):
        known[row['rule']].update(json.loads(row['sentences']))
        if row['origin'] == view.context.store.origin and row['launch']:
            launches[row['rule']] = row['launch']
    live = view.base['online']['rules'] if view.base else {}
    blocked = {f['rule'] for f in choices.fixes(db, view.product, choices.branch(view.context))}
    items = {r['id']: choices.describe(r) for r in db.execute(
        'SELECT * FROM choices WHERE product=? AND closed_at IS NULL', (view.product,))}
    selected, checked = {}, []
    for ref, rule in view.by_ref.items():
        if ref.split('#')[0] not in used or view.check[ref] == 'online':
            continue
        parts = sentences(rule['text'])
        if known[ref].intersection(parts):
            checked.append(launches.get(ref))
        if ref in blocked:
            continue
        covered = known[ref] | sentences(live.get(ref, {}).get('text', '')).keys()
        agreed, cited = [], []
        for number, _ in quotes.decisions(rule['text']):
            if item := items.get(number):
                cited.append({k: item[k] for k in ('id', 'kind', 'title', 'situation', 'options', 'reason', 'line', 'effective')})
                cited[-1]['answered'] = bool(item['answer'])
                if item['effective'] and (item['answer'] or item['created_by'] == review.CHECKER or item['quotes']):
                    agreed.append(review.normalized(item['effective']))
        fresh = [s for key, s in parts.items() if key not in covered and not any(key in a or a in key for a in agreed)]
        if fresh:
            selected[ref] = dict(text=rule['text'], fresh=fresh, choices=cited)
    return selected, checked


def batches(selected):
    grouped = defaultdict(dict)
    for ref, rule in selected.items():
        grouped[ref.split('#')[0]][ref] = rule
    batch = {}
    for group in grouped.values():
        if batch and len(batch) + len(group) > 40:
            yield batch
            batch = {}
        batch.update(group)
    if batch:
        yield batch


def plan(view, db, *, retry=False):
    """返回对外的核对状态和下一批启动参数。重试只重置同一批内容的次数。"""
    from . import launcher
    context = view.context
    used = materials(context)
    selected, checked = pending(view, db, used) if used else ({}, [])
    if not selected:
        launch = max(filter(None, checked), default=None) if checked else None
        return (dict(state='done' if checked else 'none', text='另一个 AI 已拿产品资料核对过规则。' if checked else '没有要拿资料核对的规则。',
                     launch=launch), None)
    prompt = files('sop_board').joinpath('prompts', 'check-sources.md')
    version = prompt.read_text(encoding='utf-8')
    history = defaultdict(list)
    with context.store.local() as local:
        for row in local.execute("SELECT * FROM launches WHERE checkout=? AND kind='check' AND log<>'' ORDER BY id DESC",
                                 (context.checkout.id,)):
            try:
                entry = review.launch_batch(row['log'])
            except FileNotFoundError:
                continue
            if entry['step'] != STEP:
                continue
            if row['status'] == 'running':
                return dict(state='running', text='另一个 AI 正在拿资料核对规则。', launch=row['id']), None
            attempts = history[entry['digest']]
            if not attempts or not attempts[-1]['reset']:
                attempts.append(dict(row, reset=entry['reset']))
        stuck = None
        for batch in batches(selected):
            digest = sop_rules.digest(version + dumps({ref: list(map(review.normalized, r['fresh'])) for ref, r in batch.items()}))
            tried = history[digest]
            if tried and not retry and (len(tried) >= review.LIMIT or tried[0]['status'] == 'stopped'):
                last = tried[0]
                reason = review.FAILED.get(launcher.state(local, last, local=False)[0]['status'], '自动做的次数用完了')
                stuck = dict(state='stuck', text=f"拿资料核对规则没有自动做成：{reason}（运行记录 #{last['id']}）", launch=last['id'])
                continue
            scope = list(dict.fromkeys(ref.split('#')[0] for ref in batch))
            return dict(state='queued', text='等待看板请另一个 AI 拿资料核对规则。', launch=None), dict(
                sop=scope[0], step=STEP, digest=digest, reset=retry, scope=scope)
        return stuck, None


def status(context):
    view = review.read(context)
    with context.store.records() as db:
        return plan(view, db)[0]


def prepare(context, view, sops, session, launch):
    used = materials(context)
    with context.store.records() as db:
        selected, _ = pending(view, db, used)
    selected = {ref: rule for ref, rule in selected.items() if not sops or ref.split('#')[0] in sops}
    if not selected:
        reject(409, 'nothing-to-check', 'sop', '没有要拿资料核对的规则')
    work, directory, _ = authoring.create_work(context, 'draft', session=session, scope=[ACTION, *selected], launch=launch)
    for name in ('sop', 'rules', 'sources'):
        (directory / name).mkdir()
    rules, scope = [], dict.fromkeys(ref.split('#')[0] for ref in selected)
    listing = listed(used[name] for name in scope)
    # 旁边的 SOP 一起给：引用到的，和用同一份资料写的。资料里的一句写在别的 SOP 里时，不会被当成漏写。
    beside = {cite.split('#')[0] for ref in selected for cite in view.by_ref[ref]['cites']}
    beside |= {name for name, found in used.items() if any(found.keys() & used[one].keys() for one in scope)}
    for ref, item in selected.items():
        parts = item['fresh']
        lines = '\n'.join('- ' + s for s in parts)
        asked = '整条' if len(parts) == len(sentences(item['text'])) else '\n' + lines
        rules.append(f"{ref} {view.by_ref[ref]['title']}：{asked}")
        text = f"{item['text']}\n\n要核对的句子：{asked}\n\n引用的要定的事：\n{dumps(item['choices'])}\n"
        rejected = [dict(finding=n['gap'], reason=n['note']) for n in view.notes[ref]
                    if n['status'] == 'rejected' and n['gap'] and 'says' in n['gap']]
        if rejected:
            text += '\n以前没有采纳的意见与理由：\n' + dumps(rejected) + '\n'
        (directory / 'rules' / (ref + '.md')).write_text(text, encoding='utf-8')
    for name in beside.union(scope) & view.texts.keys():
        (directory / 'sop' / name).write_text(sources.split(view.texts[name])[0], encoding='utf-8')
    for index, item in enumerate(listing, 1):
        original = Path(item['path'])
        target = directory / 'sources' / str(index) / original.name
        target.parent.mkdir()
        shutil.copyfile(original, target)
        item['path'] = str(target)
    (directory / 'sources.json').write_text(dumps(listing), encoding='utf-8')
    place = ''
    if context.project.sources:
        git = sources.Place(context.project, fetch=False)
        (directory / 'place.json').write_text(dumps(git.mark()), encoding='utf-8')
        command = f'git -C {shlex.quote(str(git.repo))} -c core.quotePath=false'
        place = (f"资料位置：{git.label}（本机副本 {git.repo}）。\n\n"
                 f"- 列出文件：`{command} ls-tree -r --name-only {git.commit} -- {shlex.quote(git.directory or '.')}`\n"
                 f"- 读取文件：`{command} show {git.commit}:<上面列出的路径>`" if git.commit else git.unreadable())
    (directory / 'scope.json').write_text(dumps(dict(rules=selected)), encoding='utf-8')
    guide = files('sop_board').joinpath('skills', 'sop-board', 'references', 'choices.md')
    prompt = drafts.prompt_for(ACTION, directory, work, rules='\n'.join(rules), place=place, guide=guide,
                               sources='\n'.join(f"- {i['name']}（{local_date(i['given'])} 给的）：{i['path']}" for i in listing))
    return dict(ok=True, **prompt, rules=list(selected))


def listed(found):
    """几份 SOP 用过的资料合成一份清单，有出处的取最近给的一版；名字撞上、内容不同的后面加编号。"""
    newest = {}
    for group in found:
        for key, item in group.items():
            if key not in newest or newest[key]['given'] < item['given']:
                newest[key] = item
    result, names = [], set()
    for item in sorted(newest.values(), key=lambda i: i['given']):
        name, number = item['name'], 2
        while name in names:
            stem, dot, suffix = item['name'].rpartition('.')
            name = f'{stem}-{number}{dot}{suffix}' if stem else f"{item['name']}-{number}"
            number += 1
        names.add(name)
        result.append(dict(item, name=name))
    return result


def references(project, directory):
    paths = {item['name']: Path(item['path']) for item in drafts.read_json(directory / 'sources.json', 'work-invalid')}
    git, problem, _ = sources.prepared_place(project, directory)
    commit = drafts.read_json(directory / 'place.json', 'work-invalid')['commit'] if git and not problem else None
    cache = {}

    def verify(citation, field):
        name = citation.get('source') if isinstance(citation, dict) else None
        if not drafts.nonempty(name):
            reject(422, 'findings-invalid', field, '请写明资料名 source')
        if name not in cache:
            if name in paths:
                cache[name] = quotes.read(paths[name].read_bytes(), paths[name].name)
            elif commit and '..' not in Path(name).parts and not Path(name).is_absolute():
                cache[name] = git.text(name if git.covers(name) else f'{git.directory}/{name}', commit)
            else:
                cache[name] = None
        value = citation.get('quote')
        if not cache[name]:
            reject(422, 'findings-invalid', field, f'资料清单和资料位置里没有可读的 {name}')
        if not drafts.nonempty(value) or not quotes.pieces(value) or not cache[name].has(value):
            reject(422, 'findings-invalid', field, f'{name} 里找不到 quote，请逐字引用资料原文')
        return dict(source=name, quote=value)
    return verify


def findings(context, work, session, document):
    directory = Path(work['dir'])
    scope = document.get('rules') if isinstance(document, dict) else None
    if not isinstance(scope, dict) or set(scope) != set(json.loads(work['scope'])[1:]) or not all(
            isinstance(value, dict) and isinstance(value.get('text'), str) for value in scope.values()):
        reject(422, 'work-invalid', 'rules', '核对范围与准备记录不一致')
    data = drafts.read_json(directory / 'findings.json', 'findings-invalid')
    rows = data.get('rules') if isinstance(data, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) and isinstance(r.get('rule'), str)
                                             and isinstance(r.get('found'), list) for r in rows):
        reject(422, 'findings-invalid', 'rules', '每条规则请写 rule 和 found 数组')
    refs = [r['rule'] for r in rows]
    if len(refs) != len(scope) or set(refs) != set(scope):
        reject(422, 'findings-invalid', 'rules', '以下规则须各写一次：' + '、'.join(sorted(
            set(scope).symmetric_difference(refs) | {r for r in refs if refs.count(r) > 1})))
    verify = references(context.project, directory)
    view = review.read(context)
    check = explain.visible_check(view.scenes)
    result = dict(checked=[], stale=[], annotations=[], choices=[])
    work.update(session=session, operator=config.require_operator())
    store = context.store

    def record_gap(db, branch, ref, text, gap, field, changed):
        sop = ref.split('#')[0]
        if not isinstance(gap, dict) or gap.get('says') not in ('stated', 'differs', 'conflict', 'untold'):
            reject(422, 'findings-invalid', field, '请写明 says：stated、differs、conflict 或 untold')
        says, number = gap['says'], gap.get('choice')
        if (not drafts.nonempty(gap.get('text')) or not quotes.worded(review.normalized(gap['text']))
                or review.normalized(gap['text']) not in review.normalized(body(text))):
            reject(422, 'findings-invalid', field, '规则正文里找不到 text，请写规则原句')
        if 'choice' in gap or says == 'stated':
            if (type(number) is not int or number not in {n for n, _ in quotes.decisions(text)} or number in changed or not db.one(
                    'SELECT id FROM choices WHERE product=? AND id=? AND closed_at IS NULL AND answer IS NULL',
                    (store.product, number))):
                reject(422, 'findings-invalid', field, 'choice 须是本规则引用、未关闭、未答复且本次未改过的编号')
        if says in ('stated', 'differs'):
            verify(gap, field)
            if not drafts.nonempty(gap.get('fix')):
                reject(422, 'findings-invalid', field, '请写明怎么改 fix')
            result['annotations'].append(drafts.add_note(db, store.product, sop, ref, gap['fix'], review.CHECKER,
                                                         dict(gap, branch=branch or '')))
            return
        entry = gap.get('entry')
        if not isinstance(entry, dict):
            reject(422, 'findings-invalid', field, '请写明 entry')
        entry = dict(entry, sop=sop)
        citations = []
        if says == 'conflict':
            if not isinstance(gap.get('quotes'), list) or len(gap['quotes']) < 2:
                reject(422, 'findings-invalid', field, '资料说法不一，请至少写两处引用 quotes')
            citations = [verify(q, field) for q in gap['quotes']]
            if len({(c['source'], quotes.norm(c['quote'])) for c in citations}) < 2:
                reject(422, 'findings-invalid', field, '请写两处不同的引用')
            entry['kind'] = 'ask'
        elif number is not None or entry.get('kind') not in ('ask', 'tell'):
            reject(422, 'findings-invalid', field, 'untold 请新登记一件 ask 或 tell')
        item = choices.register(context, db, branch or '', entry, review.CHECKER, field + '.entry', check,
                                citations=citations, replace=number)
        result['choices'].append(item)
        changed.add(item['id'])

    def register(db, record, branch):
        changed, problems = set(), []
        for row in rows:
            ref, found = row['rule'], row['found']
            text = scope[ref]['text']
            if ref not in view.by_ref or view.by_ref[ref]['text'] != text:
                result['stale'].append(ref)
                continue
            result['checked'].append(ref)
            for index, gap in enumerate(found, 1):
                try:
                    record_gap(db, branch, ref, text, gap, f'{ref}.found[{index}]', changed)
                except APIError as error:
                    problems += error.problems
            db.execute('INSERT INTO source_checks(product,rule,sentences,work,launch,session,machine,branch,checked_by,result,checked_at) '
                       'VALUES (?,?,?,?,?,?,?,?,?,?,?)', (store.product, ref, dumps(list(sentences(text))), record, work['launch'],
                                                         session, store.machine['id'], branch, work['operator'], dumps(found), now()))
        # 几十项里有一处不合格就整份不登记，所以一次把问题都写出来，免得改一处交一次。
        if problems:
            raise APIError(422, 'findings-invalid', problems)
        db.execute('UPDATE work SET result=? WHERE id=?', (dumps(result), record))
    drafts.finish(context, work, result, register)
    return dict(ok=True, work=work['id'], **result)


def adopt(context, db, number, ref, gap):
    product = context.store.product
    sop, rule = sop_rules.split_reference(ref)
    current = sop_rules.scan(context.checkout.scenarios_dir(context.project))
    text = next((r['text'] for r in current.get(sop, []) if r['rule'] == rule), None)
    if text:
        db.execute('INSERT INTO source_checks(product,rule,sentences,work,launch,session,machine,branch,checked_by,result,checked_at) '
                   'SELECT product,rule,?,work,launch,session,machine,branch,checked_by,?,? FROM source_checks '
                   'WHERE product=? AND rule=? ORDER BY id DESC LIMIT 1',
                   (dumps(list(sentences(text))), dumps(dict(adopted=number)), now(), product, ref))
    if gap.get('choice'):
        db.execute('UPDATE choices SET closed_at=?,closed_note=? WHERE product=? AND id=? AND closed_at IS NULL',
                   (now(), '资料写明：' + gap['quote'], product, gap['choice']))
