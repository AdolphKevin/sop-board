"""写场景与核对共用工作目录，按检出与任务分别取最近一份未提交的材料。"""
from importlib.resources import files
import json
import os
from pathlib import Path
import re
from string import Template

from . import authoring, checkouts, config, inflight, quotes, review, runs, scenarios, sources, works
from .errors import APIError, reject
from .store import dumps, now


def work_for(context, action, number):
    sql = "SELECT * FROM local_work WHERE checkout=? AND kind='draft' AND status='prepared'"
    args = [context.checkout.id]
    if number is not None:
        sql += ' AND id=?'
        args.append(number)
    with context.store.local() as db:
        for row in db.execute(sql + ' ORDER BY id DESC', args):
            if json.loads(row['scope'])[:1] == [action]:
                return dict(row)
    command = 'prepare' if action == 'write' else 'check --here'
    reject(404, 'work-not-found', 'work', f'本检出没有对应的待提交工作，请核对编号或运行 draft {command}')


def finish(context, work, result, register):
    store = context.store
    branch = checkouts.branch_of(context.project, context.checkout)
    with store.records_tx() as db:
        record, created = works.publish(db, store, work, checkout=context.checkout.name, branch=branch, result=result)
        if not created:
            reject(409, 'work-state-invalid', 'work', '工作已登记')
        register(db, record, branch)
    with store.local_tx() as db:
        db.execute("UPDATE local_work SET status='submitted', ended_at=?, result=?, record=? WHERE id=?",
                   (now(), dumps(result), record, work['id']))


def read_json(path, code):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('重复的字段或编号：' + key)
            result[key] = value
        return result

    try:
        return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique)
    except (ValueError, OSError) as error:
        reject(422, code, str(path), f'请提供有效的 JSON 文件：{error}')


def prompt_for(name, directory, work, **values):
    text = files('sop_board').joinpath('prompts', name + '.md').read_text(encoding='utf-8')
    path = directory / 'prompt.md'
    path.write_text(Template(text).substitute(directory=directory, work=work, **values), encoding='utf-8')
    return dict(work=work, directory=str(directory), prompt=str(path))


def summary(view):
    return {key: dict({k: scene[k] for k in ('title', 'file', 'node', 'actor', 'verify', 'polarity', 'fingerprint',
                                                *scenarios.CONTENT_FIELDS)}, refs=scene.get('refs', []))
            for key, scene in view.scenes.items()}


def rule_summary(selected):
    groups = {}
    for ref in selected:
        sop, number = ref.split('#')
        groups.setdefault(sop, []).append(number)
    parts = []
    for sop, numbers in groups.items():
        label = '、'.join(numbers)
        if len(numbers) > 1 and all(n[1:].isdigit() for n in numbers):
            start = int(numbers[0][1:])
            if all(int(n[1:]) == start + i for i, n in enumerate(numbers)):
                label = numbers[0] + '～' + numbers[-1]
        parts.append(f'{sop}#{label}（{len(numbers)} 条）')
    return '、'.join(parts) or '（没有）'


def prepare(context, sops, inbox_ids):
    view = review.read(context, strict=True)
    selected = view.select(sops, [] if sops else ['unchecked', 'open'])
    chosen = [authoring.inbox_show(context.store, i) for i in dict.fromkeys(inbox_ids)]
    for row in chosen:
        if row['kind'] != 'cases' or row['status'] != 'pending':
            reject(409, 'inbox-invalid', 'inbox', f"#{row['id']} 不是待合并的用例")
    if not selected and not chosen:
        reject(409, 'nothing-to-draft', 'scope', '没有待写的规则或用例，用 --sop 或 --inbox 指定范围')
    inbox = [f"inbox:{r['id']}" for r in chosen]
    work, directory, operator = authoring.create_work(context, 'draft', session=runs.session_id(None, required=False),
                                                      scope=['write', *selected, *inbox])
    (directory / 'inbox').mkdir()
    for row in chosen:
        (directory / 'inbox' / f"{row['id']}-{row['filename']}").write_text(row['content'], encoding='utf-8')
    related = [q for q in authoring.answers(context.store) if q['about'] in inbox or q['about'] in view.scenes] if inbox else []
    rules = []
    for ref in selected:
        rule = view.by_ref[ref]
        rows = [{k: view.scenes[key][k] for k in ('id', 'title', 'file', 'node', 'status')} for key in view.under[ref]]
        rules.append(dict(rule=ref, title=rule['title'], text=rule['text'], check=view.check[ref], scenarios=rows))
    for name, value in dict(answers=related, before=summary(view), places=authoring.places(context, view.found),
                            inflight=inflight.material(context), rules=rules).items():
        (directory / (name + '.json')).write_text(dumps(value), encoding='utf-8')
    prompt = prompt_for('draft', directory, work, scenarios=view.directory, operator=operator,
                        inbox=' '.join(inbox) or '（没有）', rules=rule_summary(selected))
    return dict(ok=True, **prompt, online_warning=view.warning,
                rules=[dict(rule=r['rule'], check=r['check'], scenarios=len(r['scenarios'])) for r in rules],
                inbox=[dict(id=r['id'], filename=r['filename'], uploaded_by=r['uploaded_by']) for r in chosen])


def destinations(context, work, ids, scenes, problems):
    groups = {str(i): [case['id'] for case in scenarios.load_cases(authoring.inbox_show(context.store, i)['content'])['test_cases']]
              for i in ids}
    cases = read_json(Path(work['dir']) / 'cases.json', 'cases-invalid') if ids else {}
    if not isinstance(cases, dict):
        reject(422, 'cases-invalid', 'cases', 'cases.json 应为用例编号对应的对象')
    required = {key for group in groups.values() for key in group}
    for key in sorted(required | cases.keys()):
        item = cases.get(key)
        if key not in required:
            problems.append(dict(field=key, problem='多出的用例编号'))
        elif not isinstance(item, dict) or item.get('to') not in ('scenario', 'covered', 'project-test', 'rejected'):
            problems.append(dict(field=key, problem='缺少去处或去处不合格'))
        else:
            keys = item.get('scenarios', [])
            if (not isinstance(keys, list) or any(not isinstance(k, str) or k not in scenes for k in keys)
                    or (item['to'] in ('scenario', 'covered') and not keys)):
                problems.append(dict(field=key, problem='scenarios 须列出存在的场景编号'))
            if not isinstance(item.get('note', ''), str) or (item['to'] != 'scenario' and not item.get('note', '').strip()):
                problems.append(dict(field=key, problem='请在 note 写明理由'))
    return cases, groups


def submit(context, number):
    work = work_for(context, 'write', number)
    view = review.read(context, strict=True)
    before = read_json(Path(work['dir']) / 'before.json', 'work-invalid')
    after = summary(view)
    # 编写期间合并线上分支带进来的场景已是已同意，不算这次写的
    added = sorted(k for k in after.keys() - before.keys() if view.scenes[k]['status'] == 'draft')
    mine = [after[k] for k in after if k in before or k in added]
    removed = sorted(before.keys() - after.keys())
    changed, attributes, moved = [], [], []
    for key in sorted(before.keys() & after.keys()):
        a, b = before[key], after[key]
        if a['fingerprint'] != b['fingerprint']:
            fields = {k: dict(before=a[k], after=b[k]) for k in scenarios.CONTENT_FIELDS if a[k] != b[k]}
            changed.append(dict(scenario=key, title=b['title'], status=view.scenes[key]['status'], fields=fields))
        for field in ('actor', 'verify', 'polarity', 'title', 'refs'):
            if a[field] != b[field]:
                attributes.append(dict(scenario=key, field=field, before=a[field], after=b[field]))
        if (a['file'], a['node']) != (b['file'], b['node']):
            moved.append(dict(scenario=key, before=f"{a['file']} › {a['node']}", after=f"{b['file']} › {b['node']}"))
    problems = []
    for key in added:
        item = after[key]
        left, _, right = item['title'].partition('→')
        if not left.strip() or not right.strip() or len(item['title']) > 100:
            problems.append(dict(field=key, problem='标题须写成“什么情况 → 看到什么”，全长不超过 100 字'))
        if not review.refs(item):
            problems.append(dict(field=key, problem='refs 至少引用一条规则，如 refund.md#R1'))
        if any('inbox:' in ref for ref in item['refs']):
            problems.append(dict(field=key, problem='refs 不能写 inbox:，用例去处写入 cases.json'))
    for key in added + [item['scenario'] for item in changed]:
        for ref in review.refs(after[key]):
            if ref not in view.check:
                problems.append(dict(field=key, problem=f'规则不存在：{ref}'))
    problems.extend(dict(field=file, problem=text + '。确实要拆分领域时，先把已同意的场景挪进去。', code='placement-invalid') for file, text in view.misplaced.items())
    ids = [int(i.split(':')[1]) for i in json.loads(work['scope']) if i.startswith('inbox:')]
    cases, groups = destinations(context, work, ids, after, problems)
    if problems:
        raise APIError(422, 'placement-invalid' if view.misplaced else 'draft-invalid', problems)
    new_files = {item['file'] for item in mine} - {item['file'] for item in before.values()}
    placed = {(item['file'], item['node']) for item in mine} - {(item['file'], item['node']) for item in before.values()}
    new_nodes = [dict(file=name, node=node['id'], title=node['title'], scenarios=len(node['scenarios']))
                 for name, info in view.found['files'].items() for node in info['nodes'] if (name, node['id']) in placed]
    unchecked = view.select(states=['unchecked'])
    result = dict(added=[dict(scenario=k, title=after[k]['title']) for k in added], removed=removed,
                  changed=changed, attribute_changes=attributes, new_files=sorted(new_files),
                  new_nodes=new_nodes, moved=moved, total_before=len(before), total_after=len(after),
                  inbox=ids, pending=view.pending(), to_check=unchecked,
                  next='运行 sop-board draft check 核对规则。' if unchecked else '请审阅场景，同意后运行 sop-board draft approve。')

    def register(db, record, branch):
        for i in ids:
            if not db.execute("UPDATE inbox SET status='merged', work=?, ended_at=? WHERE id=? AND product=? AND status='pending'",
                              (record, now(), i, context.store.product)).rowcount:
                reject(409, 'inbox-state-invalid', 'inbox', f'#{i} 已被处理')
    finish(context, work, dict(result, cases=cases, inbox_cases=groups), register)
    return dict(ok=True, work=work['id'], online_warning=view.warning, **result)


def check_scope(view, sops):
    selected = view.select(sops, ['unchecked'])
    if not selected:
        reject(409, 'nothing-to-check', 'sop', '没有待核对的规则')
    return selected


def clean(text):
    return re.sub(r'TC_[A-Z0-9_]{3,}_[0-9]{3,}|inbox:\d+', '', text)


def material(view, selected, directory):
    sops = list(dict.fromkeys(ref.split('#')[0] for ref in selected))
    lines = []
    for sop in sops:
        raw = sources.split(view.texts[sop])[0].rstrip()
        lines.extend(['# ' + sop, raw])
    keys = {key for ref in selected for key in view.under[ref]}
    other = {ref for key in keys for ref in review.refs(view.scenes[key])
             if ref in view.by_ref and ref.split('#')[0] not in sops}
    for ref in sorted(other):
        lines.extend(['# ' + ref, view.by_ref[ref]['text']])
    (directory / 'sop.md').write_text(clean('\n\n'.join(lines)) + '\n', encoding='utf-8')
    folder = directory / 'rules'
    folder.mkdir()
    for index, ref in enumerate(selected, 1):
        sop, number = ref.split('#')
        lines = [view.by_ref[ref]['text'], '## 验证场景']
        if not view.under[ref]:
            lines.append('还没有场景验证这条规则')
        for key in view.under[ref]:
            scene = view.scenes[key]
            state = '待审' if scene['status'] == 'draft' else '已同意'
            lines.extend([f"### {key} {scene['title']}（{state}）", f"角色：{scene['actor']}　入口：{scene['verify']}",
                          '规则：' + '、'.join(review.refs(scene))])
            for label, field in zip(('起点', '步骤', '预期', '禁止的副作用'), scenarios.CONTENT_FIELDS):
                lines.append(label + '\n' + ('\n'.join('- ' + value for value in scene[field]) or '无'))
        for note in view.notes[ref]:
            if note['status'] == 'rejected' and note['gap']:
                gap = note['gap']
                lines.append(f"## 没采纳的缺口\n{gap['wrong']}\n原句：{gap['clause']}\n"
                             f"原因：{gap['why']}\n建议：{gap['fix']}\n未采纳理由：{note['note']}")
        path = folder / f"{index:02d}-{sop.removesuffix('.md')}-{number}.md"
        path.write_text(clean('\n\n'.join(lines)) + '\n', encoding='utf-8')
    return [key for key in view.pending() if key in keys]


def independent_session(context):
    session = runs.session_id(None, required=False)
    if session:
        with context.store.local() as db:
            rows = db.execute("SELECT scope FROM local_work WHERE checkout=? AND kind='draft' AND session=? "
                              "AND status IN ('prepared','submitted')", (context.checkout.id, session))
            if any(json.loads(row['scope'])[:1] == ['write'] for row in rows):
                reject(409, 'check-not-independent', 'session', '本会话在这个检出编写过场景，请用 draft check 启动独立核对')
    return session


def normalized(text):
    return '\n'.join(quotes.norm(quotes.LEAD.sub('', line, count=1)) for line in text.splitlines())


def check_here(context, sops):
    session = independent_session(context)
    view = review.read(context, strict=True)
    selected = check_scope(view, sops)
    launch = os.environ.get('SOP_BOARD_LAUNCH', '')
    work, directory, _ = authoring.create_work(context, 'draft', session=session,
                                                scope=['check', *selected], launch=int(launch) if launch.isdigit() else None)
    pending = material(view, selected, directory)
    # 保存准备时的正文，核对期间 SOP 可能又改过。
    texts = {ref: view.by_ref[ref]['text'] for ref in selected}
    bodies = {ref: '\n'.join(quotes.own_lines(clean(text), include_code=False)[1:]) for ref, text in texts.items()}
    scope = dict(rules={ref: quotes.mark(text)['body'] for ref, text in texts.items()}, pending=pending, bodies=bodies)
    (directory / 'scope.json').write_text(dumps(scope), encoding='utf-8')
    prompt = prompt_for('check', directory, work, rules='\n'.join(selected), pending='\n'.join(pending) or '（没有）')
    return dict(ok=True, **prompt, rules=selected, online_warning=view.warning)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate_findings(data, required, bodies, scenes):
    problems, seen = [], set()

    def issue(field, message):
        problems.append(dict(field=field, problem=message))

    def objects(value, field):
        if not isinstance(value, list):
            issue(field, '应为数组')
            return
        for index, item in enumerate(value):
            path = f'{field}[{index}]'
            if isinstance(item, dict):
                yield path, item
            else:
                issue(path, '应为对象')

    if not isinstance(data, dict):
        reject(422, 'findings-invalid', 'findings', 'findings.json 应为对象')
    for path, item in objects(data.get('rules'), 'rules'):
        ref = item.get('rule')
        if not nonempty(ref) or ref not in required or ref in seen:
            issue(path, f'规则重复或不在核对范围内：{ref}')
            continue
        seen.add(ref)
        body = normalized(bodies[ref])
        covered = bytearray(len(body))
        gap_words = []
        for kind in ('gaps', 'clauses'):
            for where, entry in objects(item.get(kind), path + '.' + kind):
                clause = entry.get('clause')
                words = normalized(clause) if nonempty(clause) else ''
                if not quotes.worded(words) or words not in body:
                    issue(where, f'{ref} 的正文里找不到原句“{clause or ""}”')
                elif kind == 'gaps':
                    gap_words.append(words)
                else:
                    start = body.find(words)
                    while start >= 0:
                        covered[start:start + len(words)] = b'\1' * len(words)
                        start = body.find(words, start + 1)
                if kind == 'gaps':
                    for field in ('wrong', 'why', 'fix'):
                        if not nonempty(entry.get(field)):
                            issue(where + '.' + field, '请写明内容')
                keys = entry.get('scenarios')
                if not isinstance(keys, list):
                    issue(where + '.scenarios', '应为场景编号数组')
                    continue
                for key in keys:
                    if not nonempty(key) or key not in scenes:
                        issue(where, f'场景不存在：{key}')
                if kind == 'clauses':
                    if 'note' in entry and not isinstance(entry['note'], str):
                        issue(where + '.note', '说明应为文字')
                    if not keys and not nonempty(entry.get('note')) and not any(words in g or g in words for g in gap_words):
                        issue(where, f'{ref} “{clause}”没有验证场景，请列出对应缺口或用 note 说明理由')
        for missing in re.finditer(b'\0+', covered):
            fragment = body[missing.start():missing.end()].strip()
            if quotes.worded(fragment):
                shown = next((line.strip() for line in bodies[ref].splitlines() if normalized(line) == fragment), fragment)
                issue(path + '.clauses', f'{ref} 漏掉了“{shown}”')
    for ref in sorted(required.keys() - seen):
        issue('rules', f'缺少规则：{ref}')
    for path, item in objects(data.get('titles'), 'titles'):
        if not nonempty(item.get('scenario')) or item['scenario'] not in scenes or not nonempty(item.get('problem')):
            issue(path, '请给出存在的场景编号和标题问题')
    for path, item in objects(data.get('unspecified'), 'unspecified'):
        if not nonempty(item.get('rule')) or item['rule'] not in required or not nonempty(item.get('text')):
            issue(path, '请给出范围内的规则引用和未写明的内容')
    if problems:
        raise APIError(422, 'findings-invalid', problems)


def add_note(db, product, file, target, text, by, gap=None):
    return db.insert("INSERT INTO annotations(product,file,target,text,author,status,created_at,gap) VALUES (?,?,?,?,?,'open',?,?)",
                     (product, file, target, text, by, now(), dumps(gap) if gap else None))


def findings(context, number):
    work = work_for(context, 'check', number)
    store = context.store
    session = independent_session(context)
    directory = Path(work['dir'])
    document = read_json(directory / 'scope.json', 'work-invalid')
    scope = document.get('rules') if isinstance(document, dict) else None
    if (not isinstance(scope, dict) or set(scope) != set(json.loads(work['scope'])[1:])
            or not all(isinstance(digest, str) for digest in scope.values())):
        reject(422, 'work-invalid', 'scope', '核对范围与准备记录不一致，请重新准备')
    data = read_json(directory / 'findings.json', 'findings-invalid')
    view = review.read(context)
    bodies = document.get('bodies')
    if not isinstance(bodies, dict) or bodies.keys() != scope.keys() or not all(isinstance(v, str) for v in bodies.values()):
        reject(422, 'work-invalid', 'scope', '缺少准备时的规则正文，请重新准备')
    validate_findings(data, scope, bodies, view.scenes)
    stale = [ref for ref, digest in scope.items() if ref not in view.by_ref or quotes.mark(view.by_ref[ref]['text'])['body'] != digest]
    result = dict(checked=[ref for ref in scope if ref not in stale], stale=stale,
                  gaps=sum(len(item['gaps']) for item in data['rules']), titles=len(data['titles']),
                  unspecified=len(data['unspecified']))
    work.update(session=session, operator=config.require_operator())

    def register(db, record, branch):
        at = now()
        for item in data['rules']:
            ref = item['rule']
            details = dict(clauses=item['clauses'], gaps=item['gaps'], unspecified=[i['text'] for i in data['unspecified'] if i['rule'] == ref])
            db.execute('INSERT INTO rule_checks(product,rule,digest,work,launch,session,machine,branch,checked_by,result,checked_at) '
                       'VALUES (?,?,?,?,?,?,?,?,?,?,?)', (store.product, ref, scope[ref], record, work['launch'], session,
                                                         store.machine['id'], branch, work['operator'], dumps(details), at))
            for gap in item['gaps']:
                add_note(db, store.product, ref.split('#')[0], ref, gap['wrong'], '独立核对', gap)
        for item in data['titles']:
            key = item['scenario']
            add_note(db, store.product, view.scenes[key]['file'], key, item['problem'], '独立核对')
    finish(context, work, result, register)
    return dict(ok=True, work=work['id'], **result)


def annotate(context, target, text, by):
    by = authoring.signer_name(by)
    view = review.read(context)
    if not nonempty(target) or (target not in view.check and target not in view.scenes):
        reject(422, 'annotation-invalid', 'target', '请指定存在的规则引用或场景编号')
    if not nonempty(text) or len(text) > 4000:
        reject(422, 'annotation-invalid', 'text', '批注不能为空，最长 4000 字')
    file = target.split('#')[0] if target in view.check else view.scenes[target]['file']
    with context.store.records_tx() as db:
        db.lock_sequence()
        number = add_note(db, context.store.product, file, target, text.strip(), by)
    return dict(ok=True, annotation=number)


def resolve(store, items):
    if not isinstance(items, list) or not items:
        reject(422, 'annotation-invalid', 'file', '请提供非空的处理结果数组')
    resolved, problems = {}, []
    with store.records_tx() as db:
        db.lock_sequence()
        for index, item in enumerate(items):
            if (not isinstance(item, dict) or type(item.get('id')) is not int or type(item.get('adopted')) is not bool
                    or not nonempty(item.get('note'))):
                problems.append(dict(field=str(index), problem='请写明批注编号、是否采纳和处理说明 note'))
                continue
            key = item['id']
            if key in resolved or db.value('SELECT status FROM annotations WHERE product=? AND id=?', (store.product, key)) != 'open':
                problems.append(dict(field=str(key), problem=f'批注 #{key} 不存在、重复或已经处理'))
                continue
            resolved[key] = 'adopted' if item['adopted'] else 'rejected'
        if problems:
            raise APIError(422, 'annotation-invalid', problems)
        for item in items:
            db.execute('UPDATE annotations SET status=?, note=?, resolved_at=? WHERE id=? AND product=?',
                       (resolved[item['id']], item['note'].strip(), now(), item['id'], store.product))
    return dict(ok=True, resolved=[dict(id=k, status=v) for k, v in resolved.items()])
