"""收件箱、提问答复、业务 SOP 编写与登记，以及编写工作的本机目录。"""
from datetime import datetime
from importlib.resources import files
import hashlib
import json
from pathlib import Path
import re
from string import Template


from . import config, scenarios, sources
from .errors import reject
from .sop_markdown import FENCE, HEADING, inline, render
from .store import dumps, now

SOP_HEADINGS = ('业务目标与范围', '角色', '业务规则', '流程图', '禁止的副作用', '未覆盖范围')


# ---- 收件箱 ----

def validate_upload(kind, filename, content):
    if kind not in ('cases', 'sop'):
        reject(422, 'upload-invalid', 'kind', '类型应为 cases 或 sop')
    if not isinstance(filename, str) or not filename.strip() or '/' in filename or '\\' in filename or '\0' in filename:
        reject(422, 'upload-invalid', 'filename', '文件名不能为空或含路径')
    if not isinstance(content, str) or not content.strip():
        reject(422, 'upload-invalid', 'content', '文件内容为空或不是 UTF-8 文本')
    if len(content.encode()) > 2 * 1024 * 1024:
        reject(413, 'upload-too-large', 'content', '文件不能超过 2 MiB')
    if kind == 'cases':
        scenarios.load_cases(content)
    else:
        missing = [h for h in SOP_HEADINGS if not re.search(rf'^#{{1,3}}\s*{re.escape(h)}\s*$', content, re.M)]
        if missing:
            reject(422, 'sop-invalid', 'content', '业务 SOP 缺少标题：' + '、'.join(missing))


def inbox_add(store, kind, filename, content, *, by):
    validate_upload(kind, filename, content)
    with store.records_tx() as db:
        number = db.insert("INSERT INTO inbox(product,kind,filename,sha256,content,uploaded_by,status,created_at) VALUES (?,?,?,?,?,?,'pending',?)",
                           (store.product, kind, filename, hashlib.sha256(content.encode()).hexdigest(), content, by, now()))
    return dict(ok=True, inbox=number, kind=kind, filename=filename, uploaded_by=by, status='待合并')


def inbox_rows(db, product, *, status=None):
    """收件箱（业务记录库，同一产品的各台机器共用一份）。"""
    query = ('SELECT i.id,i.kind,i.filename,i.uploaded_by,i.status,i.work,i.note,i.created_at,w.result '
             'FROM inbox i LEFT JOIN work w ON w.id=i.work WHERE i.product=?')
    rows = db.execute(query + (' AND i.status=?' if status else '') + ' ORDER BY i.id', (product, status) if status else (product,))
    return [with_cases(row) for row in rows]


def with_cases(row):
    result = row.pop('result')
    if row['kind'] == 'cases' and result:
        details = json.loads(result)
        row['cases'] = {key: details['cases'][key] for key in details.get('inbox_cases', {}).get(str(row['id']), [])}
    return dict(row)


def inbox_show(store, item_id):
    with store.records() as db:
        row = db.one('SELECT i.*,w.result FROM inbox i LEFT JOIN work w ON w.id=i.work WHERE i.id=? AND i.product=?',
                     (item_id, store.product))
    if row is None:
        reject(404, 'inbox-not-found', 'inbox', f'收件箱没有 #{item_id}')
    return with_cases(row)


def inbox_close(store, item_id, status, note=None):
    row = inbox_show(store, item_id)
    if row['kind'] == 'cases' and status == 'merged':
        reject(409, 'inbox-state-invalid', 'inbox', '用例须经 draft submit 逐条登记去处')
    if row['status'] != 'pending':
        reject(409, 'inbox-state-invalid', 'inbox', f"#{item_id} 已是 {row['status']}")
    with store.records_tx() as db:
        # 条件更新：别的机器同时处理同一条时只有一次生效。
        if db.execute("UPDATE inbox SET status=?, note=?, ended_at=? WHERE id=? AND status='pending'",
                      (status, note, now(), item_id)).rowcount == 0:
            reject(409, 'inbox-state-invalid', 'inbox', f'#{item_id} 已被处理')
    return dict(ok=True, inbox=item_id, status=status)


# ---- 提问与答复 ----

def ask(store, about, text, *, by, work=None):
    """向测试同学提问：挂在业务记录库，同一产品的各台机器的看板“待答复”都能看到。work 是本机的工作编号。"""
    if not re.fullmatch(r'inbox:[0-9]+|[A-Za-z0-9][A-Za-z0-9._-]*', about or ''):
        reject(422, 'question-invalid', 'about', '问题须关联 inbox:<编号>、场景编号或场景文件名；场景只写编号，不带文件名')
    if not isinstance(text, str) or not text.strip():
        reject(422, 'question-invalid', 'text', '问题不能为空')
    with store.records_tx() as db:
        number = db.insert('INSERT INTO questions(product,machine,work,about,text,asked_by,asked_at) VALUES (?,?,?,?,?,?,?)',
                           (store.product, store.machine['id'], work, about, text.strip(), by, now()))
    return dict(ok=True, question=number, about=about)


def answer(store, question_id, text, *, by):
    if not isinstance(text, str) or not text.strip():
        reject(422, 'answer-invalid', 'answer', '答复不能为空')
    if not isinstance(by, str) or not by.strip() or len(by) > 64:
        reject(422, 'answer-invalid', 'by', '请填写答复人姓名')
    with store.records_tx() as db:
        row = db.one('SELECT * FROM questions WHERE id=? AND product=?', (question_id, store.product))
        if row is None:
            reject(404, 'question-not-found', 'question', f'问题不存在：#{question_id}')
        db.execute('UPDATE questions SET answer=?, answered_by=?, answered_at=? WHERE id=?', (text.strip(), by.strip(), now(), question_id))
    return dict(ok=True, question=question_id, answered_by=by.strip())


def answers(store, *, about=None, unanswered=False):
    with store.records() as db:
        rows = [dict(r) for r in db.execute('SELECT * FROM questions WHERE product=? ORDER BY id', (store.product,))]
    return [r for r in rows if (about is None or r['about'] == about) and (not unanswered or r['answer'] is None)]


# ---- 编写材料 ----

def places(context, found):
    """合并归位用的清单：每个场景文件的功能区节点（标题、场景数、其中场景引用的规则），以及每份 SOP 的规则编号与标题。"""
    from . import sop_rules
    files = []
    for name, info in sorted(found['files'].items()):
        nodes = []
        for node in info.get('nodes', []):
            rules = {ref for sid in node['scenarios'] for ref in sop_rules.rule_refs(found['scenarios'][sid].get('refs'))}
            nodes.append(dict(id=node['id'], title=node['title'], scenarios=len(node['scenarios']), rules=sorted(rules)))
        files.append(dict(file=name, requirement=info.get('requirement'), nodes=nodes))
    rules = sop_rules.scan(context.checkout.scenarios_dir(context.project))
    return dict(files=files, rules={sop: [dict(rule=item['rule'], title=item['title']) for item in items] for sop, items in sorted(rules.items())})


def work_dir(project, kind, work_id):
    return project.data / {'author': 'authoring', 'draft': 'drafts'}[kind] / str(work_id)


def create_work(context, kind, *, session=None, scope=(), launch=None):
    """编写类工作的本机部分；提交时把业务部分登记进业务记录库。"""
    operator = config.require_operator()
    with context.store.local_tx() as db:
        cursor = db.execute("INSERT INTO local_work(kind,checkout,status,session,operator,dir,scope,created_at,launch) VALUES (?,?,'prepared',?,?,'',?,?,?)",
                            (kind, context.checkout.id, session, operator, dumps(list(scope)), now(), launch))
        work_id = cursor.lastrowid
    from . import workdirs
    directory = workdirs.create(work_dir(context.project, kind, work_id).parent, work_id)
    with context.store.local_tx() as db:
        db.execute('UPDATE local_work SET dir=? WHERE id=?', (str(directory), work_id))
    return work_id, directory, operator


def load_work(context, kind, work_id=None):
    with context.store.local() as db:
        if work_id is None:
            state = '' if kind == 'author' else " AND status='prepared'"
            row = db.execute('SELECT * FROM local_work WHERE kind=? AND checkout=?' + state + ' ORDER BY id DESC LIMIT 1',
                             (kind, context.checkout.id)).fetchone()
        else:
            row = db.execute('SELECT * FROM local_work WHERE id=? AND kind=?', (work_id, kind)).fetchone()
    if row is None:
        reject(404, 'work-not-found', 'work', '没有进行中的工作；先运行对应的 prepare')
    allowed = ('prepared', 'submitted') if kind == 'author' else ('prepared',)
    if row['status'] not in allowed:
        reject(409, 'work-state-invalid', 'work', f"#{row['id']} 的状态是 {row['status']}")
    return dict(row)


# ---- 业务 SOP ----

def sop_prepare(context, values):
    """准备一次 SOP 编写：values 是资料文件与 Notion 页面的链接。声明了资料位置时，里面的文件取资料分支上最新的一版（见 sources）。"""
    found, place, left, further = sources.collect(context, values)
    work_id, directory, operator = create_work(context, 'author', scope=[item['name'] for item in found])
    listing = []
    for index, item in enumerate(found, 1):
        target = directory / 'sources' / str(index) / (sources.basename(item['name']) + ('.md' if sources.on_notion(item) else ''))
        target.parent.mkdir(parents=True)
        target.write_bytes(item.pop('raw'))
        listing.append(dict(item, path=str(target)) if place else dict(name=item['name'], path=str(target), sha256=item['sha256']))
    (directory / 'sources.json').write_text(dumps(listing), encoding='utf-8')
    if place and place.git:
        (directory / 'place.json').write_text(dumps(place.git.mark()), encoding='utf-8')
    from . import doubts, inflight
    (directory / 'inflight.json').write_text(dumps(inflight.material(context)), encoding='utf-8')
    # 还没写回的口径存疑：已决定的按决定改 SOP，待决定的先问使用者。
    (directory / 'doubts.json').write_text(dumps(doubts.material(context)), encoding='utf-8')
    prompts = files('sop_board').joinpath('prompts')
    section = sources_section(context.project, prompts, place and place.git)
    prompt = Template(prompts.joinpath('author-sop.md').read_text(encoding='utf-8')).substitute(
        work=work_id, directory=directory, target=context.checkout.scenarios_dir(context.project), headings='、'.join(SOP_HEADINGS),
        place=f'\n{section}' if section else '')
    (directory / 'prompt.md').write_text(prompt, encoding='utf-8')
    return dict(ok=True, work=work_id, directory=str(directory), prompt=str(directory / 'prompt.md'), sources=listing,
                unread=left, linked=further, source_prompts=sources.prompts(context, place=place, force=True))


def sources_section(project, prompts, git):
    """prompt.md 的「资料位置」一节：声明了资料位置（Git）或连接了 Notion 时才有，只写用得上的那几种。"""
    parts = []
    if git:
        parts.append(('author-sop-sources-git.md', dict(label=git.label, clone=git.repo, branch=git.branch)))
    if project.notion:
        parts.append(('author-sop-sources-notion.md', dict(prd=project.notion['prd'])))
    if not parts:
        return None
    where, writing = zip(*(Template(prompts.joinpath(name).read_text(encoding='utf-8')).substitute(values).split('\n\n===\n\n')
                           for name, values in parts))
    both = '两边都写了的，两边的原文各引用一行：哪一边单独改了都指得出来。' if len(parts) > 1 else ''
    return Template(prompts.joinpath('author-sop-sources.md').read_text(encoding='utf-8')).substitute(
        places='\n'.join(where), writing='\n'.join(part.rstrip('\n') for part in writing), both=both)


def sop_check(text, name, directory):
    from . import sop_rules
    missing = [h for h in SOP_HEADINGS if not re.search(rf'^##\s*{re.escape(h)}\s*$', text, re.M)]
    problems = [f'缺少标题“{h}”' for h in missing]
    if '## 业务规则' in text and not re.search(r'^#{3,4}\s*R[0-9]+', text, re.M):
        problems.append('业务规则下没有 R 编号的规则小节')
    # 规则编号是口径的锚点：一份 SOP 里不重复；引用别的规则写成 <SOP 文件>.md#R<n>，一条规则写一个，指向场景目录里存在的规则。
    rules, duplicates = sop_rules.rules_in(text, name)
    if duplicates:
        problems.append('规则编号重复：' + '、'.join(dict.fromkeys(duplicates)) + '（新规则的编号接着往后排，已有编号不改、不复用）')
    for rule in rules:
        if rule['loose']:
            problems.append(f"{rule['rule']} 引用别的规则时写成 <SOP 文件>.md#R<n>（如 {name}#R1），一条规则写一个，不写区间与简称："
                            + '；'.join(line[:60] for line in rule['loose'][:3]))
    broken, listed = sop_rules.broken_cites(rules, name, directory)
    for item in broken:
        where = f"{item['rule']} 里的引用 {item['ref']}："
        if item['meant']:
            fixed = sop_rules.reference(item['meant'], sop_rules.split_reference(item['ref'])[1])
            problems.append(where + f"前面的“{item['file'][:-len(item['meant'])]}”被算进了文件名，引用紧跟在文字后面时用反引号括起或在前面加空格：`{fixed}`")
        elif item['number'] is None:
            problems.append(where + f"场景目录里没有 {item['file']}")
        else:
            problems.append(where + f"{item['file']} 的业务规则里没有 {item['number']}")
    for sop, items in listed.items():
        problems.append(f'{sop} 现有的规则：' + ('、'.join(title[:30] for _, title in items) if items else '没有（「业务规则」一节里没有 R<n> 小节）'))
    return problems


def sop_submit(context, file, *, by, work_id=None, settles=(), source_ok=(), note=None):
    """一次编写工作可分别提交多份 SOP（新 SOP 与随之改正的已有 SOP），结果累计为 files 清单。
    文末的确认记录由这里更新：确认人、时间与这次用到的资料，其余资料保留（见 sources.register）。
    settles 是这份 SOP 写回了决定的口径存疑编号：提交前核对它们都已有人的决定，提交成功后关闭。
    source_ok 是和资料对不上、但写明不用改的规则编号，note 是理由。"""
    work = load_work(context, 'author', work_id)
    if settles:
        from . import doubts
        doubts.require_decided(context.store, settles)
    path = Path(file).expanduser().resolve()
    target_dir = context.checkout.scenarios_dir(context.project).resolve()
    if not path.is_file() or not path.is_relative_to(target_dir) or path.suffix != '.md':
        reject(422, 'sop-invalid', 'file', f'SOP 须是场景目录 {target_dir} 下的 .md 文件')
    text, record = sources.split(path.read_text(encoding='utf-8'))
    problems = sop_check(text, path.name, target_dir)
    if problems:
        reject(422, 'sop-invalid', 'content', '；'.join(problems))
    earlier = json.loads(work['result']).get('files', []) if work['result'] else []
    submitted = [item for item in earlier if item['file'] != path.name]
    before = [one for item in earlier if item['file'] == path.name for one in item.get('registered', ())]
    confirmed_at = now()
    record, registered, check = sources.register(context, path.name, text, record, Path(work['dir']), by=by, at=confirmed_at,
                                                 again=bool(before), source_ok=source_ok, note=note)
    from . import works
    from .checkouts import branch_of
    submitted.append(dict(file=path.name, confirmed_by=by, confirmed_at=confirmed_at, registered=[*before, registered]))
    works.finish(context.store, work, checkout=context.checkout.name, branch=branch_of(context.project, context.checkout),
                 result=dict(files=submitted))
    path.write_text(text.rstrip() + '\n\n' + record.render(), encoding='utf-8')
    from . import review
    view = review.read(context)
    result = dict(ok=True, work=work['id'], file=str(path), confirmed_by=by,
                  files=[{field: item[field] for field in ('file', 'confirmed_by', 'confirmed_at')} for item in submitted],
                  source_check=check, **view.tasks([path.name]), to_check=view.select([path.name], ['unchecked']), online_warning=view.warning)
    if settles:
        from . import doubts
        result['settled'] = doubts.close(context.store, settles, by=by, note=f'随 {path.name} 写回（sop submit）')['closed']
    return result


def write_back(context, file, rules, *, doubt_ids, by, branch=None):
    """按人已作出的决定改写一份业务 SOP 的规则，并关闭这些口径存疑（MCP 的 settle_doubts，常驻 Agent 写回用）。

    rules 是改写后或新增的规则整节 [{rule, text}]：text 以这条规则的标题开头，到下一条规则之前为止；已有的规则整节替换，
    新增的编号接着往后排、放在「业务规则」一节末尾。文件取本机检出场景目录里的这份 SOP（几个检出都有时用 branch 指定）。
    校验与 sop submit 相同，存疑没有人的决定、挂在别的 SOP 上或改完不合格时，文件不动、存疑不关。
    合格时在文末的确认记录里加一行：确认人是做决定的人，写明按哪几条存疑的决定、由谁写回，原来的确认行与资料保留在后面。
    一并核对改过的规则引用的资料原文（见 sources.written_back）。"""
    from . import checkouts, doubts, sop_rules
    by = signer_name(by)
    ids = list(dict.fromkeys(doubt_ids or []))
    with context.store.records() as db:
        rows = doubts.decided_rows(db, context.store.product, ids)
    name = file.strip() if isinstance(file, str) else ''
    if not name.endswith('.md') or Path(name).name != name:
        reject(422, 'sop-invalid', 'file', '写 SOP 的文件名（如 某业务口径.md），不带目录')
    for row in rows:
        own = sop_rules.split_reference(row['rule']) if row['rule'] else None
        if row['rule'] and (own is None or own[0] != name):
            reject(422, 'doubt-invalid', 'doubts', f"#{row['id']} 挂在 {row['rule']} 上，不是 {name} 的规则；分别写回各自的 SOP")
    with context.store.local() as db:
        found = [checkout for checkout in checkouts.active(db)
                 if (directory := checkout.scenarios_dir(context.project, readable=True)) and (directory / name).is_file()]
    branches = {checkout.name: checkouts.branch_of(context.project, checkout) for checkout in found}
    if branch:
        found = [checkout for checkout in found if branches[checkout.name] == branch]
    if not found:
        reject(404, 'sop-not-found', 'file', f'本机看板的检出里没有 {name}' + (f'（分支 {branch}）' if branch else '')
               + '；这份 SOP 只在别的机器或没有登记的检出里时，在那里写回')
    if len(found) > 1:
        reject(409, 'sop-ambiguous', 'branch', f'{name} 在几个检出里都有：'
               + '、'.join(f"{checkout.name}（分支 {branches[checkout.name] or '游离'}）" for checkout in found) + '；用 branch 指定写回哪个分支')
    checkout = found[0]
    directory = checkout.scenarios_dir(context.project)
    path = directory / name
    head, record = sources.split(path.read_text(encoding='utf-8'))
    shape = sop_rules.layout(head)
    if shape is None:
        reject(422, 'sop-invalid', 'file', f'{name} 没有「业务规则」一节')
    lines, spans = shape['lines'], shape['spans']
    numbers = [int(re.match(r'R([0-9]+)', rule)[1]) for rule in spans]
    level = min((span[2] for span in spans.values()), default=3)
    replaced, added, problems = {}, [], []
    if not isinstance(rules, list) or not rules:
        reject(422, 'sop-invalid', 'rules', '至少给出一条改写或新增的规则')
    for item in rules:
        rule, text = (item.get('rule') or '').strip(), (item.get('text') or '').strip('\n')
        body = text.replace('\r\n', '\n').split('\n')
        heading = HEADING.match(body[0]) if body else None
        title = inline(re.sub(r'[ \t]+#+[ \t]*$', '', heading[2]))[1].strip() if heading else ''
        found_rule = sop_rules.RULE.match(title)
        if not re.fullmatch(r'R[0-9]+', rule) or not found_rule or found_rule[1] != rule:
            problems.append(f'{rule or "（没写编号）"} 的 text 要以这条规则的标题开头（如 ### {rule or "R1"} 标题）')
            continue
        if any((inner := HEADING.match(line)) and len(inner[1]) <= len(heading[1]) for line in body[1:]):
            problems.append(f'{rule} 的 text 只含这一条规则，不带别的同级或更高级标题')
            continue
        if rule in replaced or any(rule == other for other, _ in added):
            problems.append(f'{rule} 给了两次')
            continue
        if rule in spans:
            if len(heading[1]) != spans[rule][2]:
                problems.append(f'{rule} 的标题级别要和原来一样（{"#" * spans[rule][2]}）')
                continue
            # 来源摘录（> 开头的行）引用的是需求原文，决定改不了原文说过什么。
            kept = {line.rstrip() for line in body if line.lstrip().startswith('>')}
            changed = [line.strip() for line in lines[spans[rule][0]:spans[rule][1]]
                       if line.lstrip().startswith('>') and line.rstrip() not in kept]
            if changed:
                problems.append(f'{rule} 的来源摘录（> 开头的行）要照原文保留，这一行被改掉或删掉了：{changed[0][:80]}')
                continue
            replaced[rule] = body
        else:
            if numbers and int(rule[1:]) <= max(numbers):
                problems.append(f'{rule} 不在 {name} 的业务规则里；新增的规则编号接着往后排（现有到 R{max(numbers)}），已有编号不改、不复用')
                continue
            if len(heading[1]) != level:
                problems.append(f'新增的 {rule} 用和其他规则一样的标题级别（{"#" * level}）')
                continue
            added.append((rule, body))
    if problems:
        reject(422, 'sop-invalid', 'rules', '；'.join(problems))
    output, index = [], 0
    for rule, (start, end, _) in sorted(((rule, spans[rule]) for rule in replaced), key=lambda pair: pair[1][0]):
        output += lines[index:start] + replaced[rule] + ['']
        index = end
        while index < len(lines) and not lines[index].strip():
            index += 1
    before_end = lines[index:shape['end']] if index <= shape['end'] else []
    output += before_end
    while output and not output[-1].strip():
        output.pop()
    for rule, body in sorted(added, key=lambda pair: int(pair[0][1:])):
        output += [''] + body
    output += [''] + lines[max(index, shape['end']):]
    text = '\n'.join(output).rstrip() + '\n'
    problems = sop_check(text, name, directory)
    if problems:
        reject(422, 'sop-invalid', 'rules', '；'.join(problems))
    from .cli import Context, scene_board
    target = Context(context.project, context.store, checkout)
    deciders = list(dict.fromkeys(row['decided_by'] for row in rows))
    numbers_text = '、'.join(f'#{number}' for number in ids)
    stamp = datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')
    record = record or sources.Record()
    place, lacking = sources.written_back(target, name, head, text, record)
    record.signers.insert(0, f"- 确认人：{'、'.join(deciders)}（口径存疑 {numbers_text} 的决定，{by} 经 MCP 写回，{stamp}）")
    staged = path.with_name(path.name + '.writing')
    staged.write_text(text.rstrip() + '\n\n' + record.render(), encoding='utf-8')
    staged.replace(path)
    written = [*sorted(replaced, key=lambda rule: int(rule[1:])), *(rule for rule, _ in sorted(added, key=lambda pair: int(pair[0][1:])))]
    closed = doubts.close(context.store, ids, by=by, note=f"随 {name} 的 {'、'.join(written)} 写回（{by} 经 MCP）")
    try:
        # 改过的规则马上登记为这个检出进行中的改动，别处取口径时看到的就是写回后的一版。
        scene_board(target)
    except Exception:   # noqa: BLE001 —— 写回与关闭已经完成；登记失败时下次扫描这个检出会补上
        pass
    return dict(ok=True, file=name, checkout=checkout.name, branch=branches[checkout.name], rules=written,
                settled=closed['closed'], unchanged=closed['unchanged'],
                sources_behind=record.behind if place else [], sources_lacking=lacking, sources_note=place.note() if place else None)


def sop_files(context):
    directory = context.checkout.scenarios_dir(context.project)
    return sorted(directory.glob('*.md')) if directory and directory.is_dir() else []


def signer_name(by, field='by'):
    if not isinstance(by, str) or not by.strip() or len(by.strip()) > 64:
        reject(422, 'signer-required', field, '请先填写姓名（顶栏“署名”，最长 64 字）')
    return by.strip()


def revoke_approval(context, *, by, approval=None, scenario=None):
    """撤销自己的同意：按同意编号，或按场景编号。只能撤销自己的。"""
    by = signer_name(by)
    store = context.store
    with store.records_tx() as db:
        db.lock_sequence()
        if approval is not None:
            if type(approval) is not int:
                reject(422, 'approval-invalid', 'approval', '同意编号应为整数')
            row = db.one('SELECT * FROM approvals WHERE id=? AND product=?', (approval, store.product))
        else:
            if not isinstance(scenario, str):
                reject(422, 'approval-invalid', 'scenario', '请给出场景编号')
            row = db.one('SELECT * FROM approvals WHERE product=? AND scenario=? AND revoked_at IS NULL',
                         (store.product, scenario))
        if row is None:
            reject(404, 'approval-not-found', 'approval', '没有可撤销的同意')
        if row['approved_by'] != by:
            reject(403, 'approval-not-own', 'approval', f"只能撤销自己的同意：这条同意属于 {row['approved_by']}")
        if row['revoked_at']:
            reject(409, 'approval-revoked', 'approval', '这条同意已撤销')
        db.execute('UPDATE approvals SET revoked_at=? WHERE id=? AND revoked_at IS NULL', (now(), row['id']))
    return dict(ok=True, approval=row['id'], scenario=row['scenario'], revoked_by=by)


def rule_texts(context, refs):
    """refs 指向的 SOP 规则原文：`<SOP 文件>#R<n>` 在场景目录的 SOP 中按标题找到该规则，渲染其整节。"""
    documents = {path.name: path for path in sop_files(context)}
    result = []
    for ref in refs or []:
        name, separator, anchor = ref.partition('#')
        base = Path(name.strip()).name
        path = documents.get(base) or documents.get(base + '.md')
        if path is None or not separator or not anchor.strip():
            result.append(dict(ref=ref, problem='不是场景目录中某份 SOP 的规则'))
            continue
        try:
            raw = path.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError) as error:
            result.append(dict(ref=ref, document=path.name, problem=f'无法读取：{error}'))
            continue
        found = rule_section(raw, anchor.strip(), path.name)
        if found is None:
            result.append(dict(ref=ref, document=path.name, problem=f'{path.name} 中没有标题以 {anchor.strip()} 开头的规则'))
        else:
            result.append(dict(ref=ref, document=path.name, **found))
    return result


def rule_section(raw, anchor, name):
    """标题以 anchor 开头（其后不是字母数字）的那一节，到下一个同级或更高级标题为止。"""
    lines = raw.splitlines()
    start = level = title = None
    fence = None
    for index, line in enumerate(lines):
        opening = FENCE.match(line)
        if fence:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*', line):
                fence = None
            continue
        if opening:
            fence = opening[1]
            continue
        heading = HEADING.match(line)
        if not heading:
            continue
        if start is not None and len(heading[1]) <= level:
            return dict(title=title, html=render('\n'.join(lines[start:index]), name)[0])
        text = inline(re.sub(r'[ \t]+#+[ \t]*$', '', heading[2]))[1].strip()
        if start is None and text.startswith(anchor) and not re.match(r'[0-9A-Za-z_]', text[len(anchor):len(anchor) + 1]):
            start, level, title = index, len(heading[1]), text
    if start is None:
        return None
    return dict(title=title, html=render('\n'.join(lines[start:]), name)[0])
