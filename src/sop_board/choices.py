"""资料没有写明的业务决定。建议、答复和规则引用共同决定当前状态。"""
import json
from pathlib import Path
import re

from . import checkouts, explain, online, quotes, scenarios, sop_rules
from .errors import reject
from .store import dumps, now


def invalid(field, message):
    reject(422, 'choice-invalid', field, message)


def describe(row):
    item = dict(row)
    for field in ('options', 'earlier', 'quotes'):
        item[field] = json.loads(row[field])
    hard = item['kind'] == 'irreversible'
    human = item['kind'] != 'tell'
    effective = item['answer'] or (None if hard else item['options'][0]['text'])
    return dict(item, owner='human' if human else 'ai', effective=effective,
                unseen=not human and not item['answer'] and not item['seen_at'] and not item['closed_at'],
                waiting=human and not item['answer'] and not item['closed_at'])


def validate(store, sop, text):
    with store.records() as db:
        for rule in sop_rules.rules_in(text, sop)[0]:
            for number, value in quotes.decisions(rule['text']):
                row = db.one('SELECT * FROM choices WHERE product=? AND id=? AND closed_at IS NULL', (store.product, number))
                label = f"{sop}#{rule['rule']} 引用的要定的事 #{number}"
                if not row:
                    reject(422, 'sop-invalid', sop, label + ' 不存在或已关掉，请删除引用')
                label += f"「{row['title']}」"
                expected = describe(row)['effective']
                if not expected:
                    reject(422, 'sop-invalid', sop, label + ' 还没有答复，等使用者定了才能引用')
                if quotes.norm(value) != quotes.norm(expected):
                    reject(422, 'sop-invalid', sop, label + ' 现在应当是：' + expected)


def branch(context):
    return checkouts.branch_of(context.project, context.checkout) or ''


def select(db, product, name, rules, base, sop=None, include_all=False):
    live = base['online']['rules'] if base else {}
    links = {}
    for file, entries in rules.items():
        for rule in entries:
            for number, text in quotes.decisions(rule['text']):
                ref = sop_rules.reference(file, rule['rule'])
                shipped = live.get(ref, {}).get('body') == quotes.mark(rule['text'])['body']
                links.setdefault((file, number), []).append((ref, quotes.norm(text), shipped))
    # 资料里已经写明的，等规则照资料改好就关掉，不拿去问他。
    hidden = {fix.get('choice') for fix in fixes(db, product, name)}
    result = []
    for row in db.execute('SELECT * FROM choices WHERE product=? AND branch=? ORDER BY id', (product, name)):
        if sop and row['sop'] != sop:
            continue
        item = describe(row)
        cited = links.get((row['sop'], row['id']), [])
        expected = quotes.norm(item['effective'] or '')
        written = [ref for ref, text, _ in cited if expected and text == expected]
        shipped = any(done and ref in written for ref, _, done in cited)
        # 他定的和 AI 原来的做法不同，还没跟上：规则引用着旧的那句，或难以撤回的还没做。照建议答的，AI 本来就在这么写。
        behind = bool(item['answer']) and not written and not row['closed_at'] and (
            bool(cited) or item['kind'] == 'irreversible' or expected != quotes.norm(item['options'][0]['text']))
        if include_all or not (shipped or row['closed_at'] or row['id'] in hidden):
            result.append(dict(item, written=bool(written), rules=written, online=shipped, behind=behind))
    return result


def current(context, rules=None, base=None, sop=None, include_all=False):
    if rules is None:
        rules, base = material(context)
    with context.store.records() as db:
        return select(db, context.store.product, branch(context), rules, base, sop, include_all)


def material(context):
    project = context.project
    rules = sop_rules.scan(context.checkout.scenarios_dir(project))
    return rules, online.baseline(project, context.checkout.paths[project.scenario_repo])[0]


def unwritten(items):
    """定了、还没写进规则的；难以撤回的只是做一次的事，做完用 choice close 关掉。"""
    return [dict(id=i['id'], kind=i['kind'], title=i['title'], effective=i['effective']) for i in items
            if i['effective'] and not i['written'] and not i.get('closed_at')]


def sentence(text):
    return text if text[-1] in '。！？!?…' else text + '。'


def sourced(gap):
    """拿产品资料核对出来的批注：要改的是规则。改好之前，场景照常执行，说明照常能读。"""
    return 'says' in (gap or {})


def fixes(db, product, name, rules=None):
    """另一个会话在这个分支上核对出来、规则还没照资料改的。"""
    result = []
    for row in db.execute("SELECT id,target,gap FROM annotations WHERE product=? AND status='open' AND gap IS NOT NULL ORDER BY id",
                          (product,)):
        gap = json.loads(row['gap'])
        if sourced(gap) and gap['branch'] == name and (rules is None or row['target'] in rules):
            result.append(dict(gap, id=row['id'], rule=row['target'], title=gap['fix']))
    return result


def group(sop, texts):
    """给人看的 SOP 名字：一级标题，去掉括号里的话和末尾的日期。"""
    title = re.search(r'^#[ \t]+(.+)$', texts.get(sop, ''), re.M)
    name = title[1] if title else sop.removesuffix('.md')
    return re.sub(r'[-_\s]*20\d{6}$', '', re.sub(r'（[^）]*）|\([^)]*\)', '', name).strip()) or name


def say(items, check, *, release=False, previous=()):
    lines = []
    for kind in ('ask', 'irreversible'):
        questions = [i for i in items if i['kind'] == kind]
        if questions:
            lines.append(f'**要你选 {len(questions)} 件**。没意见就全按建议，只说要改的就行。' if kind == 'ask' else '**定了我才动**')
        for item in questions:
            block = [f"**#{item['id']} {item['title']}**"]
            if item['quotes']:
                block.append('- 资料说法不一：' + '；'.join(f"{q['source']} 写“{q['quote']}”" for q in item['quotes']) + '。')
            options = item['options']
            block.extend(['- 现在：' + sentence(item['situation']),
                          f"- 建议：{options[0]['text']}。{sentence(item['reason'])}",
                          *(f"- 也可以：{o['text']}。{sentence(o['effect'])}" for o in options[1:])])
            lines.append('\n'.join(block))
    told = [i for i in items if i['kind'] == 'tell']
    if told:
        if release:
            lines.append(f'**上线前请看一眼**：我替你定了 {len(told)} 件，你还没看过，只说不对的：')
        else:
            checking = {'done': '，另一个没参与的 AI 拿产品资料核对过', 'stuck': '，还没有另一个 AI 核对过',
                        'none': ''}.get(check['state'], '，另一个 AI 正在拿产品资料核对')
            lines.append(f'**我替你定了 {len(told)} 件**，资料里没写明{checking}。扫一眼，只说不对的：')
        groups = {}
        for item in told:
            groups.setdefault(item['sop'], []).append(item)
        for rows in groups.values():
            heading = [rows[0]['group']] if len(groups) > 1 else []
            lines.append('\n'.join([*heading, *(f"- #{i['id']} {sentence(i['line'])}" for i in rows)]))
    if items and not release:
        lines.append('等你的时候我接着做别的。' if all(i['kind'] == 'irreversible' for i in items)
                     else '等你的时候我按上面的接着做，你说了不对我再改。')
        for key, action, verb in [('unseen', '说', '看过'), ('waiting', '问', '定')]:
            count = sum(bool(i[key] and i['told_at']) for i in previous)
            if count:
                lines.append(f'前面{action}过、你还没{verb}的 {count} 件不再重复，看板首页列着。')
    return '\n\n'.join(lines)


def mark_told(db, items):
    at = now()
    for item in items:
        # 汇总读取之后，核对会话可能刚把这件事改成了新问题。
        db.execute('UPDATE choices SET told_at=? WHERE id=? AND kind=? AND title=? AND quotes=?',
                   (at, item['id'], item['kind'], item['title'], dumps(item['quotes'])))


def register(context, db, name, obj, by, index, check, *, citations=(), replace=None):
    store = context.store

    def problem(key, message):
        label = f'第 {index} 件' if isinstance(index, int) else index
        invalid(f'{index}.{key}', f'{label} 的 {key}：{message}')

    def field(obj, key, limit):
        value = obj.get(key) if isinstance(obj, dict) else None
        value = value.strip() if isinstance(value, str) else ''
        if key in ('title', 'text', 'line'):        # 要放进别的句子里，末尾的句号去掉
            value = value.rstrip('。')
        if not value or len(value.splitlines()) != 1:
            problem(key, f'请写 1～{limit} 字，放在一行')
        if len(value) > limit:
            problem(key, f'现在 {len(value)} 字，请缩到 {limit} 字以内：{value[:24]}……')
        if not quotes.norm(value):
            problem(key, '请写明内容')
        for message in check(value):
            problem(key, message)
        if re.search(r'(?<![A-Za-z0-9])R[0-9]+(?![A-Za-z0-9])', value):
            problem(key, '请写规则说的是什么，去掉 R2 这样的编号')
        return value

    if not isinstance(obj, dict) or obj.get('kind') not in ('ask', 'tell', 'irreversible'):
        problem('kind', '请写 ask、tell 或 irreversible')
    sop, kind, options = obj.get('sop'), obj['kind'], obj.get('options')
    if not isinstance(sop, str) or not sop_rules.split_reference(sop + '#R1') or Path(sop).name != sop:
        problem('sop', '请写 SOP 文件名，如 refund.md')
    if not isinstance(options, list) or not 2 <= len(options) <= 4:
        problem('options', '请写 2～4 个选项')
    options = [dict(text=field(o, 'text', 60), effect=field(o, 'effect', 80)) for o in options]
    title = field(obj, 'title', 40)
    if kind != 'tell' and 'line' in obj:
        problem('line', '只有 tell 可以写 line')
    line = field(obj, 'line', 50) if kind == 'tell' else None
    duplicate = db.one('SELECT id FROM choices WHERE product=? AND branch=? AND sop=? AND title=? AND closed_at IS NULL',
                       (store.product, name, sop, title))
    if duplicate and duplicate['id'] != replace:
        problem('title', f"同名的事已经登记过了，编号 #{duplicate['id']}")
    fields = (kind, title, field(obj, 'situation', 160), dumps(options), field(obj, 'reason', 160), line, dumps(citations))
    if replace is not None:
        db.execute('UPDATE choices SET kind=?,title=?,situation=?,options=?,reason=?,line=?,quotes=?,'
                   'told_at=NULL,seen_at=NULL,seen_by=NULL WHERE id=?', (*fields, replace))
        number = replace
    else:
        number = db.insert('INSERT INTO choices(kind,title,situation,options,reason,line,quotes,product,machine,checkout,branch,sop,created_by,created_at) '
                           'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           (*fields, store.product, store.machine['id'], context.checkout.name, name, sop, by, now()))
    return dict(id=number, title=title)


def add(context, data, by):
    if not isinstance(data, list) or not data:
        invalid('file', '请给出非空数组')
    directory = context.checkout.scenarios_dir(context.project)
    check = explain.visible_check(scenarios.scan(directory, set(context.project.entries))['scenarios'])
    name = branch(context)
    asked, told = [], []
    with context.store.records_tx() as db:
        db.lock_sequence()
        for index, obj in enumerate(data, 1):
            item = register(context, db, name, obj, by, index, check)
            (told if obj['kind'] == 'tell' else asked).append(item)
    step = ('运行 sop-board choice wait，把它给出的 say 发给使用者；这一步等他定，别的照常做。'
            if all(obj['kind'] == 'irreversible' for obj in data)
            else '按建议写进规则，运行 sop-board sop submit；再运行 sop-board choice wait，把它给出的 say 发给使用者。')
    return dict(ok=True, asked=asked, told=told, next=step)


def mark_seen(db, product, ids, by):
    if not isinstance(ids, list) or not ids:
        invalid('ids', '请给出要记成看过的编号')
    at = now()
    for number in ids:
        if type(number) is not int or not db.execute(
                "UPDATE choices SET seen_at=?,seen_by=? WHERE product=? AND id=? AND kind='tell' AND closed_at IS NULL",
                (at, by, product, number)).rowcount:
            invalid('ids', f'#{number} 不存在、已关掉或不是 tell')


def seen(store, ids, by):
    from .authoring import signer_name
    with store.records_tx() as db:
        db.lock_sequence()
        mark_seen(db, store.product, ids, signer_name(by))
    return dict(ok=True, seen=ids)


def answer(store, answers, by, via, rest=None):
    from .authoring import signer_name
    by = signer_name(by)
    if not isinstance(answers, list) or not answers and rest is None:
        invalid('answers', '请给出答复')
    saved, changed = [], []
    with store.records_tx() as db:
        db.lock_sequence()
        rows = {r['id']: describe(r) for r in db.execute(
            'SELECT * FROM choices WHERE product=? AND closed_at IS NULL ORDER BY id', (store.product,))}
        seen = []
        for item in rest or ():
            row = rows.get(item['id'])
            if not row or not row['told_at'] or any(isinstance(a, dict) and a.get('id') == item['id'] for a in answers):
                continue
            if row['kind'] == 'ask' and row['waiting']:
                answers.append(dict(id=row['id'], option=1))
            elif row['unseen']:
                seen.append(row['id'])
        if seen:
            mark_seen(db, store.product, seen, by)
        for item in answers:
            number = item.get('id') if isinstance(item, dict) else None
            if type(number) is not int or number not in rows or number in saved:
                invalid('id', '编号重复、不存在或已关掉')
            row = rows[number]
            value = item.get('text')
            if 'option' in item:
                option = item['option']
                if 'text' in item or type(option) is not int or not 1 <= option <= len(row['options']):
                    invalid('option', f'#{number} 请从 1～{len(row["options"])} 中选一项')
                value = row['options'][option - 1]['text']
            if not isinstance(value, str) or not quotes.norm(value) or len(value.splitlines()) != 1:
                invalid('text', '请用一行写出答复')
            value = value.strip()
            history = row['earlier']
            if row['answer'] and value != row['answer']:
                history.append(dict(answer=row['answer'], by=row['answered_by'], via=row['answered_via'], at=row['answered_at']))
            at = now()
            db.execute('UPDATE choices SET answer=?,answered_by=?,answered_via=?,answered_at=?,seen_at=?,seen_by=?,earlier=? WHERE id=?',
                       (value, by, via, at, at, by, dumps(history), number))
            saved.append(number)
            if quotes.norm(value) != quotes.norm(row['effective'] or ''):
                changed.append(dict(id=number, title=row['title'], effective=value))
    return dict(ok=True, saved=saved, seen=seen + saved, answered_by=by, to_write=changed)


def close(store, number, note):
    if not note.strip():
        invalid('note', '请写明做完了什么，或为什么不用再定')
    with store.records_tx() as db:
        db.lock_sequence()
        if not db.execute('UPDATE choices SET closed_at=?, closed_note=? WHERE product=? AND id=? AND closed_at IS NULL',
                          (now(), note.strip(), store.product, number)).rowcount:
            invalid('id', '编号不存在或已关掉')
    return dict(ok=True, closed=number)


def wait(context, timeout):
    import time
    from . import daemon, review, source_review
    deadline = time.monotonic() + timeout if timeout else None
    while True:
        view = review.read(context)
        with context.store.records() as db:
            check, _ = source_review.plan(view, db)
        if check['state'] not in ('running', 'queued'):
            break
        if not daemon.wait_restart(context.project)['running']:
            raise daemon.DaemonUnavailable(f'看板守护进程没有运行：请运行 {context.project.serve_command()}')
        if deadline and time.monotonic() >= deadline:
            return dict(ok=False, check=check, timeout=True)
        time.sleep(max(0, min(2, deadline - time.monotonic())) if deadline else 2)
    store = context.store
    with store.records_tx() as db:
        db.lock_sequence()
        items = select(db, store.product, branch(context), view.rules, view.base)
        result = dict(ok=True, check=check, to_fix=fixes(db, store.product, branch(context), view.by_ref), to_write=unwritten(items))
        if result['to_fix']:
            return dict(result, next='先照资料改：改好规则后 sop-board sop submit，再用 sop-board draft resolve 登记，然后重新运行 sop-board choice wait。')
        fresh = [dict(i, group=group(i['sop'], view.texts)) for i in items if (i['waiting'] or i['unseen']) and not i['told_at']]
        steps = []
        if fresh:
            result['say'] = say(fresh, check, previous=items)
            mark_told(db, fresh)
            steps.append('把 say 原样发给使用者，不停下来等，接着写场景。')
        if result['to_write']:
            steps.append('把 to_write 列出的几件引用进规则，重新 sop submit。')
        return dict(result, next=''.join(steps) or '接着写场景。')
