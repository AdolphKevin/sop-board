"""写场景与核对共用工作目录，按检出与任务分别取最近一份未提交的材料。"""
from collections import defaultdict
from importlib.resources import files
import json
import os
from pathlib import Path
import re
import shlex
from string import Template

from . import authoring, checkouts, choices, config, explain, inflight, quotes, review, runs, scenarios, sop_rules, sources, works
from .errors import APIError, reject
from .review import clean, normalized
from .store import dumps, now


def work_for(context, action, number):
    sql = "SELECT * FROM local_work WHERE checkout=? AND kind='draft' AND status='prepared'"
    args = [context.checkout.id]
    if number is not None:
        sql += ' AND id=?'
        args.append(number)
    with context.store.local() as db:
        for row in db.execute(sql + ' ORDER BY id DESC', args):
            if json.loads(row['scope'])[0] in (('check', 'check-guide', 'check-sources') if action == 'check' else (action,)):
                return dict(row)
    command = {'write': 'prepare', 'guide': 'guide'}.get(action, 'check --here')
    reject(404, 'work-not-found', 'work', f'本检出没有对应的待提交工作，请核对编号或运行 draft {command}')


def finish(context, work, result, register):
    store = context.store
    branch = checkouts.branch_of(context.project, context.checkout)
    with store.records_tx() as db:
        db.lock_sequence()
        record, created = works.publish(db, store, work, checkout=context.checkout.name, branch=branch, result=result)
        if not created:
            reject(409, 'work-state-invalid', 'work', '工作已登记')
        register(db, record, branch)
    if json.loads(work['scope'])[0] in ('write', 'guide'):
        result = dict(result, submitted_session=runs.session_id(None, required=False))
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
    rules = []
    for ref in selected:
        rule = view.by_ref[ref]
        rows = [{k: view.scenes[key][k] for k in ('id', 'title', 'file', 'node', 'status')} for key in view.under[ref]]
        rules.append(dict(rule=ref, title=rule['title'], text=rule['text'], check=view.check[ref], scenarios=rows))
    for name, value in dict(before=summary(view), places=authoring.places(context, view.found),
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
    # 编写期间合并线上分支带进来的场景已经在线上，不算这次写的
    live = view.base['online']['scenes'] if view.base else {}
    added = sorted(after.keys() - before.keys() - live.keys())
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
    problems.extend(dict(field=file, problem=text + '。确实要拆分领域时，先把已有的场景挪进去。', code='placement-invalid') for file, text in view.misplaced.items())
    ids = [int(i.split(':')[1]) for i in json.loads(work['scope']) if i.startswith('inbox:')]
    cases, groups = destinations(context, work, ids, after, problems)
    if problems:
        raise APIError(422, 'placement-invalid' if view.misplaced else 'draft-invalid', problems)
    new_files = {item['file'] for item in mine} - {item['file'] for item in before.values()}
    placed = {(item['file'], item['node']) for item in mine} - {(item['file'], item['node']) for item in before.values()}
    new_nodes = [dict(file=name, node=node['id'], title=node['title'], scenarios=len(node['scenarios']))
                 for name, info in view.found['files'].items() for node in info['nodes'] if (name, node['id']) in placed]
    unchecked = view.select(states=['unchecked'])
    view.written.update(added)
    view.written.update(item['scenario'] for item in changed)
    result = dict(added=[dict(scenario=k, title=after[k]['title']) for k in added], removed=removed,
                  changed=changed, attribute_changes=attributes, new_files=sorted(new_files),
                  new_nodes=new_nodes, moved=moved, total_before=len(before), total_after=len(after),
                  inbox=ids, pending=view.pending(), to_check=unchecked,
                  **view.tasks(), next=review.next_step(view))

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
        selected = view.tasks(sops)['guides_to_check']
    if not selected:
        reject(409, 'nothing-to-check', 'sop', '没有待核对的规则或说明')
    return selected


def scene_lines(view, key):
    lines = []
    scene = view.scenes[key]
    state = '待核对' if scene['status'] == 'draft' else '可执行'
    lines.extend([f"### {key} {scene['title']}（{state}）", f"角色：{scene['actor']}　入口：{scene['verify']}",
                  '规则：' + '、'.join(review.refs(scene))])
    for label, field in zip(('起点', '步骤', '预期', '禁止的副作用'), scenarios.CONTENT_FIELDS):
        lines.append(label + '\n' + ('\n'.join('- ' + value for value in scene[field]) or '无'))
    return lines


def material(view, selected, directory, *, sections=False, sops=None, extra=()):
    sops = sops or list(dict.fromkeys(ref.split('#')[0] for ref in selected))
    lines = []
    for sop in sops:
        raw = sources.split(view.texts[sop])[0].rstrip()
        lines.extend(['# ' + sop, raw])
    keys = {key for ref in selected for key in view.under[ref]} | set(extra)
    other = {ref for key in keys for ref in review.refs(view.scenes[key])
             if ref in view.by_ref and ref.split('#')[0] not in sops}
    for ref in sorted(other):
        lines.extend(['# ' + ref, view.by_ref[ref]['text']])
    (directory / 'sop.md').write_text(clean('\n\n'.join(lines)) + '\n', encoding='utf-8')
    if sections:
        return
    folder = directory / 'rules'
    folder.mkdir()
    for index, ref in enumerate(selected, 1):
        sop, number = ref.split('#')
        lines = [view.by_ref[ref]['text'], '## 验证场景']
        if not view.under[ref]:
            lines.append('还没有场景验证这条规则')
        for key in view.under[ref]:
            lines.extend(scene_lines(view, key))
        for target in (ref, *view.under[ref]):
            for note in view.notes.get(target, ()):
                if note['status'] == 'rejected':
                    gap = note['gap']
                    if gap and 'says' in gap:
                        about = f"原句：{gap['text']}\n资料：{gap['source']} 写“{gap['quote']}”\n"
                    elif gap and 'unspecified' in gap:
                        about = f"可选答复：{'；'.join(gap['answers'])}\n影响：{gap['who']}\n"
                    else:
                        about = f"原句：{gap['clause']}\n原因：{gap['why']}\n建议：{gap['fix']}\n" if gap else ''
                    lines.append(f"## 提过、没采纳的意见（{target}）\n{note['text']}\n{about}未采纳理由：{note['note']}")
        path = folder / f"{index:02d}-{sop.removesuffix('.md')}-{number}.md"
        path.write_text(clean('\n\n'.join(lines)) + '\n', encoding='utf-8')
    return [key for key in view.pending() if key in keys]


def independent_session(context):
    session = runs.session_id(None, required=False)
    if session:
        with context.store.local() as db:
            rows = db.execute("SELECT kind,scope,session,result FROM local_work WHERE checkout=? AND kind IN ('draft','author') "
                              "AND status IN ('prepared','submitted')", (context.checkout.id,))
            if any((row['kind'] == 'author' or json.loads(row['scope'])[0] in ('write', 'guide')) and
                   session in (row['session'], json.loads(row['result'] or '{}').get('submitted_session'),
                               *json.loads(row['result'] or '{}').get('submitted_sessions', [])) for row in rows):
                reject(409, 'check-not-independent', 'session', '本会话在这个检出编写过 SOP、场景或说明，不能自己核对：请另开一个新对话核对，或用 draft check 让看板启动会话核对')
    return session


def cover(body, clauses):
    """正文里被这些原句盖住的字。"""
    covered = bytearray(len(body))
    for words in clauses:
        start = body.find(words)
        while start >= 0:
            covered[start:start + len(words)] = b'\1' * len(words)
            start = body.find(words, start + 1)
    return covered


def sentences(text):
    return [part.strip() for line in text.splitlines()
            for part in ([line] if line.lstrip().startswith('|') else quotes.ENDS.split(line)) if quotes.worded(normalized(part))]


def carried(view, ref, body):
    """以前核对过、这次一字没改的句子：(沿用的逐句结果, 要核对的句子)。
    没核对过时要核对的句子为 None。验证过它的场景少了一条，这一句重新核对。"""
    checks = view.earlier.get(ref)
    if not checks:
        return [], None
    whole, kept, seen = normalized(body), {}, set()
    for check in checks:        # 从新到旧，同一句以最近一次为准
        for clause in check['clauses']:
            for part in sentences(clause['clause']):
                words = normalized(part)
                if words not in seen and words in whole and all(key in view.scenes for key in clause['scenarios']):
                    kept[words] = dict(clause, clause=part)
                seen.add(words)
    while True:
        covered, changed, start = cover(whole, kept), [], 0
        for part in sentences(body):
            words = normalized(part)
            at = whole.find(words, start)
            start = max(start, at + len(words))
            if at < 0 or any(not covered[i] and quotes.worded(whole[i]) for i in range(at, at + len(words))):
                changed.append(part)
        # 这几句由核对的会话重新给出逐句结果，旧的不再沿用；它们若还盖着别处，别处也重新核对。
        again = [normalized(part) for part in changed]
        drop = [words for words in kept if any(words in a or a in words for a in again)]
        if not drop:
            return list(kept.values()), changed
        for words in drop:
            del kept[words]


def launch_number():
    value = os.environ.get('SOP_BOARD_LAUNCH', '')
    return int(value) if value.isdigit() else None


def writing_guide(context):
    """本会话是不是正在写说明：看板启动的，或使用者自己的 AI 领了还没发布的。"""
    if launch_number():
        return True
    session = runs.session_id(None, required=False)
    with context.store.local() as db:
        return bool(session and db.execute("SELECT 1 FROM local_work WHERE checkout=? AND kind='draft' AND status='prepared' AND session=? "
                                           "AND json_extract(scope,'$[0]')='guide'", (context.checkout.id, session)).fetchone())


def check_here(context, sops, *, guide=False):
    session = independent_session(context)
    launch = launch_number()
    if os.environ.get('SOP_BOARD_CHECK_STEP') == 'checking-rules':
        from . import source_review
        return source_review.prepare(context, review.read(context), sops, session, launch)
    view = review.read(context, strict=True)
    if guide:
        selected = view.tasks(sops)['guides_to_check']
        if not selected:
            reject(409, 'nothing-to-check', 'sop', '没有待核对的说明')
    else:
        selected = check_scope(view, sops)
    if selected[0] not in view.check:
        return check_guides(context, view, selected, session, launch)
    work, directory, _ = authoring.create_work(context, 'draft', session=session,
                                                scope=['check', *selected], launch=launch)
    # 保存准备时的正文，核对期间 SOP 可能又改过。
    texts = {ref: view.by_ref[ref]['text'] for ref in selected}
    bodies = {ref: '\n'.join(quotes.own_lines(clean(text), include_code=False)[1:]) for ref, text in texts.items()}
    earlier = {ref: carried(view, ref, body) for ref, body in bodies.items()}
    pending = material(view, selected, directory)
    scope = dict(rules={ref: quotes.mark(text)['body'] for ref, text in texts.items()}, pending=pending, bodies=bodies,
                 carried={ref: item[0] for ref, item in earlier.items()})
    (directory / 'scope.json').write_text(dumps(scope), encoding='utf-8')
    lines = []
    for ref, (_, changed) in earlier.items():
        if changed is None:
            lines.append(ref + '：整条')
        else:
            lines.extend([ref + ('：只核对这几句' if changed else '：句子只有删减，只看场景与规则有没有矛盾'), *('  - ' + quotes.LEAD.sub('', part, count=1) for part in changed)])
    prompt = prompt_for('check', directory, work, rules='\n'.join(lines), pending='\n'.join(pending) or '（没有）')
    return dict(ok=True, **prompt, rules=selected, online_warning=view.warning)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate_findings(data, required, bodies, scenes, kept):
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
        covered = cover(body, [normalized(c['clause']) for c in kept[ref]])
        gap_words, clause_words = [], []
        for kind in ('gaps', 'clauses'):
            for where, entry in objects(item.get(kind), path + '.' + kind):
                clause = entry.get('clause')
                words = normalized(clause) if nonempty(clause) else ''
                if not quotes.worded(words) or words not in body:
                    issue(where, f'{ref} 的正文里找不到原句“{clause or ""}”')
                elif kind == 'gaps':
                    gap_words.append(words)
                else:
                    clause_words.append(words)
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
        covered = bytes(a | b for a, b in zip(covered, cover(body, clause_words)))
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
        answers = item.get('answers')
        if not nonempty(item.get('who')) or not isinstance(answers, list) or not 2 <= len(answers) <= 4 or not all(map(nonempty, answers)):
            issue(path, '请写 2～4 种答复和受影响的人及结果')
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
    if json.loads(work['scope'])[0] == 'check-sources':
        from . import source_review
        return source_review.findings(context, work, session, document)
    if json.loads(work['scope'])[0] == 'check-guide':
        return guide_findings(context, work, session, document)
    scope = document.get('rules') if isinstance(document, dict) else None
    if (not isinstance(scope, dict) or set(scope) != set(json.loads(work['scope'])[1:])
            or not all(isinstance(digest, str) for digest in scope.values())):
        reject(422, 'work-invalid', 'scope', '核对范围与准备记录不一致，请重新准备')
    data = read_json(directory / 'findings.json', 'findings-invalid')
    view = review.read(context)
    bodies = document.get('bodies')
    if not isinstance(bodies, dict) or bodies.keys() != scope.keys() or not all(isinstance(v, str) for v in bodies.values()):
        reject(422, 'work-invalid', 'scope', '缺少准备时的规则正文，请重新准备')
    kept = document.get('carried')
    if not isinstance(kept, dict) or kept.keys() != scope.keys():
        reject(422, 'work-invalid', 'scope', '缺少以前的逐句核对结果，请重新准备')
    validate_findings(data, scope, bodies, view.scenes, kept)
    stale = [ref for ref, digest in scope.items() if ref not in view.by_ref or quotes.mark(view.by_ref[ref]['text'])['body'] != digest]
    result = dict(checked=[ref for ref in scope if ref not in stale], stale=stale,
                  gaps=sum(len(item['gaps']) for item in data['rules']), titles=len(data['titles']),
                  unspecified=len(data['unspecified']))
    work.update(session=session, operator=config.require_operator())

    def register(db, record, branch):
        at = now()
        for item in data['rules']:
            ref = item['rule']
            fresh = {normalized(c['clause']) for c in item['clauses']}
            clauses = item['clauses'] + [c for c in kept[ref] if normalized(c['clause']) not in fresh]
            details = dict(clauses=clauses, gaps=item['gaps'])
            db.execute('INSERT INTO rule_checks(product,rule,digest,work,launch,session,machine,branch,checked_by,result,checked_at) '
                       'VALUES (?,?,?,?,?,?,?,?,?,?,?)', (store.product, ref, scope[ref], record, work['launch'], session,
                                                         store.machine['id'], branch, work['operator'], dumps(details), at))
            for gap in item['gaps']:
                add_note(db, store.product, ref.split('#')[0], ref, gap['wrong'], review.CHECKER, gap)
        for item in data['unspecified']:
            ref = item['rule']
            gap = dict(unspecified=item['text'], answers=item['answers'], who=item['who'])
            add_note(db, store.product, ref.split('#')[0], ref, item['text'], review.CHECKER, gap)
        for item in data['titles']:
            key = item['scenario']
            add_note(db, store.product, view.scenes[key]['file'], key, item['problem'], review.CHECKER)
    finish(context, work, result, register)
    return dict(ok=True, work=work['id'], **result, **progress(context))


def annotate(context, target, text, by, *, at=None, guide=None):
    by = authoring.signer_name(by)
    view = review.Review(context)
    with context.store.records_tx() as db:
        db.lock_sequence()
        view.load(db)
        gap = None
        if nonempty(target) and target.endswith('.md#guide'):
            file = target.removesuffix('#guide')
            doc = view.guides.get(file)
            if not doc or type(guide) is not int or doc['id'] != guide or not isinstance(at, str):
                reject(409, 'annotation-invalid', 'guide', '说明已更新，请刷新')
            unit = doc['units'].get(at)
            if not unit:
                unit = next((dict(text=s['title']) for s in doc['sections'] if s['at'] == at), None)
            if not unit:
                reject(422, 'annotation-invalid', 'at', '请指定说明中的一行')
            gap = dict(at=at, unit=unit['text'], scenario=None)
        elif not nonempty(target) or (target not in view.check and target not in view.scenes):
            reject(422, 'annotation-invalid', 'target', '请指定存在的规则引用或场景编号')
        if not nonempty(text) or len(text) > 4000:
            reject(422, 'annotation-invalid', 'text', '批注不能为空，最长 4000 字')
        if not gap:
            file = target.split('#')[0] if target in view.check else view.scenes[target]['file']
        number = add_note(db, context.store.product, file, target, text.strip(), by, gap)
    return dict(ok=True, annotation=number)


def resolve(context, items):
    from . import source_review
    store = context.store
    if not isinstance(items, list) or not items:
        reject(422, 'annotation-invalid', 'file', '请提供非空的处理结果数组')
    resolved, problems, source_notes = {}, [], {}
    with store.records_tx() as db:
        db.lock_sequence()
        for index, item in enumerate(items):
            if (not isinstance(item, dict) or type(item.get('id')) is not int or type(item.get('adopted')) is not bool
                    or not nonempty(item.get('note'))):
                problems.append(dict(field=str(index), problem='请写明批注编号、是否采纳和处理说明 note'))
                continue
            key = item['id']
            row = db.one("SELECT target,gap FROM annotations WHERE product=? AND id=? AND status='open'", (store.product, key))
            if key in resolved or not row:
                problems.append(dict(field=str(key), problem=f'批注 #{key} 不存在、重复或已经处理'))
                continue
            resolved[key] = 'adopted' if item['adopted'] else 'rejected'
            gap = json.loads(row['gap'] or '{}')
            if choices.sourced(gap):
                source_notes[key] = (row['target'], gap)
        if problems:
            raise APIError(422, 'annotation-invalid', problems)
        for item in items:
            if item['adopted'] and item['id'] in source_notes:
                source_review.adopt(context, db, item['id'], *source_notes[item['id']])
            db.execute('UPDATE annotations SET status=?, note=?, resolved_at=? WHERE id=? AND product=?',
                       (resolved[item['id']], item['note'].strip(), now(), item['id'], store.product))
    result = dict(ok=True, resolved=[dict(id=k, status=v) for k, v in resolved.items()], **progress(context))
    if source_notes:
        result['next'] = '重新运行 sop-board choice wait 查看核对结果。'
    return result


def progress(context):
    view = review.read(context)
    return dict(next=review.next_step(view), **view.tasks())


def guide_material(view, names, directory, *, checking=False):
    selected = [r for r in view.select(names) if view.under[r] or view.check[r] != 'online']
    extra = {k for name in names for k in view.guides.get(name, {}).get('saved', {}) if k in view.scenes}
    material(view, selected, directory, sections=checking, sops=names, extra=extra)
    lines = []
    for ref in view.select(names):
        clauses = defaultdict(list)
        for gap in view.dropped[ref]:
            clauses[gap['clause']].append(f"- {gap['wrong']}（没补场景：{gap['note']}）")
        for clause in view.results.get(ref, {}).get('clauses', ()):
            # 表头不是口径，不算没验到。
            if not clause['scenarios'] and clause.get('note') and not re.search(r'\|\s*:?-{3,}', clause['clause']):
                clauses[clause['clause']].append(f"- 没有场景：{clause['note']}")
        lines.extend('\n'.join([f'## {ref}', '原句：' + clause, *notes]) for clause, notes in clauses.items())
    (directory / 'unverified.md').write_text(clean('\n\n'.join(lines) or '无') + '\n', encoding='utf-8')


def ready(view, names):
    # 和看板自动准备同一个范围：只看这些 SOP 名下的场景。别的 SOP 的场景顺带引用了它的规则、自己还有批注，不挡这份说明。
    groups = view.groups()
    for name in names:
        if name not in view.rules:
            reject(422, 'sop-invalid', 'sop', f'找不到有业务规则的 SOP：{name}')
    reasons = [r for name in names for k in groups.get(name, ()) for r in view.scenes[k]['reasons']]
    if reasons:
        reject(409, 'draft-not-ready', 'sop', review.brief(reasons) + '。请先运行 draft check 核对场景，处理完批注再写说明。')


def guide(context, sops):
    view = review.read(context, strict=True)
    names = list(dict.fromkeys(sops or view.tasks()['guides_to_write']))
    if not names:
        reject(409, 'nothing-to-draft', 'sop', '没有待写的说明，可用 --sop 指定')
    ready(view, names)
    work, directory, _ = authoring.create_work(context, 'draft', session=runs.session_id(None, required=False),
                                                scope=['guide', *names], launch=launch_number())
    guide_material(view, names, directory)
    notes = [f"## {name} · #{n['id']} · {n['author']}\n"
             f"{n['gap']['unit'] or n['gap'].get('scenario') or '遗漏'}\n{n['text']}"
             for name in names for n in view.open_notes(name + '#guide')]
    (directory / 'notes.md').write_text(clean('\n\n'.join(notes) or '无') + '\n', encoding='utf-8')
    folder = directory / 'guide'
    folder.mkdir()
    pending = []
    groups = view.groups()
    for name in names:
        if name in view.guides:
            (folder / name).write_text(view.guides[name]['body'], encoding='utf-8')
        pending.append('## ' + name)
        pending.extend(f"{k} {view.scenes[k]['title']}" for k in groups[name])
    return dict(ok=True, **prompt_for('guide', directory, work, sops='、'.join(names), pending=clean('\n'.join(pending))))


def publish(context, number):
    work = work_for(context, 'guide', number)
    names = json.loads(work['scope'])[1:]
    folder = Path(work['dir']) / 'guide'
    view = review.Review(context, strict=True)
    result = dict(guides=[])
    work['operator'] = config.require_operator()

    def register(db, record, branch):
        view.load(db)
        ready(view, names)
        proposed, errors = {}, []
        for name in names:
            try:
                body = (folder / name).read_text(encoding='utf-8')
            except (OSError, UnicodeError):
                errors.append(dict(field=name + ':1', problem='请在 guide/ 下提供同名的 UTF-8 说明'))
                continue
            doc = explain.parse(view, name, body, errors)
            proposed[name] = dict(doc, body=body)
        combined = {**view.guides, **proposed}
        for key in (k for group in view.groups().values() for k in group):
            name = view.owner(key)
            covered = any(key in combined[s]['units']['0']['scenes']
                          for s in review.sops_of(view.scenes[key]) if s in combined)
            if name in names and not covered:
                errors.append(dict(field=name + ':1', problem=f'请在说明的一行里写到这次编写的场景 {key}'))
        if errors:
            raise APIError(422, 'guide-invalid', errors)
        for name, doc in proposed.items():
            units = doc['units']
            saved = {key: view.scenes[key]['fingerprint'] for key in units['0']['scenes']}
            current = view.guides.get(name)
            if current and current['body'] == doc['body'] and current['saved'] == saved:
                number = current['id']
            else:
                number = db.insert('INSERT INTO guides(product,sop,body,scenes,work,branch,published_by,published_at) '
                                   'VALUES (?,?,?,?,?,?,?,?)',
                                   (view.product, name, doc['body'], dumps(saved), record, branch, work['operator'], now()))
            result['guides'].append(dict(sop=name, guide=number, units=len(units),
                                         to_check=sum(not u['checked'] for u in units.values())))
        db.execute('UPDATE work SET result=? WHERE id=?', (dumps(result), record))

    finish(context, work, result, register)
    following = progress(context)
    if any(item['to_check'] for item in result['guides']) and not launch_number():
        command = shlex.join(['sop-board', 'draft', 'check', *('--sop=' + s for s in names)])
        following['next'] = f'说明要由没写过它的对话核对：在说明页点“复制 prompt”，粘贴到另一个新对话；或运行 {command}，让看板启动会话核对。'
    return dict(ok=True, work=work['id'], **result, url=review.url_for(context, names[0]), **following)


def section_material(view, doc):
    units = doc['units']

    def marked(at, text=None):
        u = units[at]
        return f"[{at}] " + ('已核对 ' if u['checked'] else '') + (text or u['text'])

    def attached(ats):
        lines = []
        for key in sorted({k for a in ats for k in units[a]['scenes']}):
            lines.extend(scene_lines(view, key))
        for ref in sorted({r for a in ats for r in units[a]['rules']}):
            lines.extend([ref, view.by_ref[ref]['text']])
        return lines

    for section in doc['sections']:
        at = section['at']
        lines = ['## ' + section['title']]
        ats = []
        if at in units:
            ats.append(at)
        headers = None
        for block in section['blocks']:
            if 'at' not in block:
                text = block['text']
                if block['kind'] == 'diagram':
                    text = '```mermaid\n' + text + '\n```'
                lines.append(marked(at, text))
                continue
            a = block['at']
            ats.append(a)
            if block['headers'] and headers != block['headers']:
                lines.append(' | '.join(block['headers']))
            headers = block['headers']
            lines.append((marked(a) + ' ' + '、'.join(block['scenes'])).rstrip())
        yield at + '-' + section['title'], lines + attached(ats)
    yield '0-结论', [marked('0'), *(marked(a) for a in units if a != '0'),
                    *(k + ' ' + view.scenes[k]['title'] for k in units['0']['scenes'])]


def check_guides(context, view, names, session, launch):
    errors = [e for name in names for e in view.guides[name]['errors']]
    if errors:
        raise APIError(409, 'guide-invalid', errors)
    work, directory, _ = authoring.create_work(context, 'draft', session=session, scope=['check-guide', *names],
                                                launch=launch)
    guide_material(view, names, directory, checking=True)
    folder = directory / 'sections'
    folder.mkdir()
    items = []
    for name in names:
        doc = view.guides[name]
        for title, lines in section_material(view, doc):
            prefix = name.removesuffix('.md') + '-' if len(names) > 1 else ''
            path = folder / (prefix + title.replace('/', '／') + '.md')
            path.write_text(clean('\n\n'.join(lines)) + '\n', encoding='utf-8')
        for u in doc['units'].values():
            items.append(dict(sop=name, at=u['at'], digest=u['digest'], text=u['text'], guide=doc['id'], checked=u['checked']))
    items.sort(key=lambda u: u['at'] == '0')
    snapshot = dumps(dict(units=items))
    (directory / 'scope.json').write_text(snapshot, encoding='utf-8')
    with context.store.local_tx() as db:
        db.execute('UPDATE local_work SET result=? WHERE id=?', (dumps(dict(snapshot=sop_rules.digest(snapshot))), work))
    pending = [u for u in items if not u['checked']]
    lines = [f"{u['sop']} {u['at']} " + ' '.join(u['text'].splitlines()) for u in pending]
    # 遗漏只在这次要判断的行连着的场景里找，提过的随材料给出，否则每次重新核对都会把整份说明再找一遍。
    keys = sorted({k for u in pending if '.' in u['at'] for k in view.guides[u['sop']]['units'][u['at']]['scenes']})
    raised = ['- ' + (f"针对「{' '.join(n['gap']['unit'].splitlines())}」：" if n['gap'] and n['gap']['unit'] else '')
              + n['text'] + (f"（没有照改：{n['note']}）" if n['note'] else '') for name in names
              for n in view.notes[name + '#guide'] if n['author'] == review.CHECKER and n['status'] != 'adopted']
    (directory / 'raised.md').write_text(clean('\n'.join(raised) or '无') + '\n', encoding='utf-8')
    return dict(ok=True, **prompt_for('check-guide', directory, work, units=clean('\n'.join(lines)),
                                      scenes=clean('\n'.join(f"{k} {view.scenes[k]['title']}" for k in keys) or '（没有，跳过这一步）')),
                units=len(lines))


def guide_findings(context, work, session, document):
    names = json.loads(work['scope'])[1:]
    if sop_rules.digest(dumps(document)) != json.loads(work['result'] or '{}').get('snapshot'):
        reject(422, 'work-invalid', 'scope', '核对范围与准备记录不一致，请重新准备')
    required = {(u['sop'], u['at']): u for u in document['units'] if not u['checked']}
    data = read_json(Path(work['dir']) / 'findings.json', 'findings-invalid')
    if not isinstance(data, dict) or any(not isinstance(data.get(k), list) for k in ('units', 'missing')):
        reject(422, 'findings-invalid', 'findings', '请给出 units 和 missing 两个数组')
    view = review.read(context)
    errors, notes, seen = [], [], set()
    for index, item in enumerate(data['units']):
        key = (item.get('sop'), item.get('at')) if isinstance(item, dict) else ()
        if (not key or not all(map(nonempty, key)) or key not in required or key in seen
                or type(item.get('same')) is not bool or not item['same'] and not nonempty(item.get('problem'))):
            errors.append(dict(field=f'units[{index}]', problem='每个待核对单元只写一次，same 写布尔值，不一致时写明 problem'))
            continue
        seen.add(key)
        if not item['same']:
            notes.append((key[0], item['problem'], dict(at=key[1], unit=required[key]['text'], scenario=None)))
    for sop, at in required.keys() - seen:
        errors.append(dict(field='units', problem=f'漏判了 {sop} {at}'))
    problems = len(notes)
    for index, item in enumerate(data['missing']):
        if (not isinstance(item, dict) or item.get('sop') not in names or not nonempty(item.get('problem'))
                or 'scenario' in item and (not nonempty(item['scenario']) or item['scenario'] not in view.scenes)):
            errors.append(dict(field=f'missing[{index}]', problem='请写范围内的 SOP、遗漏的问题和存在的场景编号（可省略）'))
            continue
        notes.append((item['sop'], item['problem'], dict(at=None, unit='', scenario=item.get('scenario'))))
    if errors:
        raise APIError(422, 'findings-invalid', errors)
    work.update(session=session, operator=config.require_operator())
    result = dict(checked=len(required), problems=problems, missing=len(data['missing']))

    def register(db, record, branch):
        for u in required.values():
            db.execute('INSERT INTO guide_checks(product,sop,digest,work,launch,session,machine,branch,checked_by,checked_at) '
                       'VALUES (?,?,?,?,?,?,?,?,?,?)', (view.product, u['sop'], u['digest'], record, work['launch'],
                                                        session, context.store.machine['id'], branch, work['operator'], now()))
        for name, text, gap in notes:
            add_note(db, view.product, name, name + '#guide', text, review.CHECKER, gap)

    finish(context, work, result, register)
    return dict(ok=True, work=work['id'], **result, **progress(context))
