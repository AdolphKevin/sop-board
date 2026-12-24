"""编写类工作：收件箱、合并、向测试同学提问、业务 SOP 编写与登记、草稿审阅（批注、同意）与确认。

场景文件与用例文件都在产品仓库中，由会话直接编辑，开发者审核提交；看板不保存场景版本，也不回写场景内容。
确认人自动取本机操作者；别人确认时用 --as，测试同学的答复以答复人为确认人。
草稿例外：确认人是在看板上同意草稿场景的人，draft confirm 没有 --as。
"""
from datetime import datetime
from importlib.resources import files
import hashlib
import json
from pathlib import Path
import re
from string import Template

import yaml

from . import config, scenarios, sources, status
from .errors import APIError, reject
from .sop_markdown import FENCE, HEADING, inline, render
from .store import dumps, now
from .time_format import local_time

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
    query = 'SELECT id, kind, filename, uploaded_by, status, work, note, created_at FROM inbox WHERE product=?'
    rows = db.execute(query + (' AND status=?' if status else '') + ' ORDER BY id', (product, status) if status else (product,))
    return [dict(row) for row in rows]


def inbox_show(store, item_id):
    with store.records() as db:
        row = db.one('SELECT * FROM inbox WHERE id=? AND product=?', (item_id, store.product))
    if row is None:
        reject(404, 'inbox-not-found', 'inbox', f'收件箱没有 #{item_id}')
    return dict(row)


def inbox_close(store, item_id, status, note=None):
    row = inbox_show(store, item_id)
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


# ---- 合并 ----

def scene_summary(found):
    return {key: dict(fingerprint=s['fingerprint'], actor=s['actor'], verify=s['verify'], polarity=s['polarity'], refs=s.get('refs', []),
                      file=s['file'], node=s['node'])
            for key, s in found['scenarios'].items()}


def places(context, found):
    """合并归位用的清单：每个场景文件的功能区节点（标题、场景数、其中场景引用的规则），以及每份 SOP 的规则编号与标题。"""
    from . import sop_rules
    files = []
    for name, info in sorted(found['files'].items()):
        nodes = []
        for node in info.get('nodes', []):
            rules = {ref for sid in node['scenarios'] for ref in sop_rules.rule_refs(found['scenarios'][sid].get('refs'))}
            nodes.append(dict(id=node['id'], title=node['title'], scenarios=len(node['scenarios']), rules=sorted(rules)))
        files.append(dict(file=name, requirement=info.get('requirement'), status=info.get('status'), nodes=nodes))
    rules = sop_rules.scan(context.checkout.scenarios_dir(context.project))
    return dict(files=files, rules={sop: [dict(rule=item['rule'], title=item['title']) for item in items] for sop, items in sorted(rules.items())})


def work_dir(project, kind, work_id):
    return project.data / {'merge': 'merges', 'author': 'authoring', 'draft': 'drafts'}[kind] / str(work_id)


def create_work(context, kind, *, session=None, scope=()):
    """编写类工作的本机部分；提交时由 works.finish 把业务部分登记进业务记录库。"""
    operator = config.require_operator()
    with context.store.local_tx() as db:
        cursor = db.execute("INSERT INTO local_work(kind,checkout,status,session,operator,dir,scope,created_at) VALUES (?,?,'prepared',?,?,'',?,?)",
                            (kind, context.checkout.id, session, operator, dumps(list(scope)), now()))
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


def merge_prepare(context, inbox_ids):
    project = context.project
    with context.store.records() as db:
        pending = inbox_rows(db, context.store.product, status='pending')
    chosen = [r for r in pending if r['kind'] == 'cases' and (not inbox_ids or r['id'] in inbox_ids)]
    missing = sorted(set(inbox_ids or []) - {r['id'] for r in chosen})
    if missing:
        reject(409, 'inbox-invalid', 'inbox', '这些收件箱条目不是待合并的用例：' + '、'.join(f'#{i}' for i in missing))
    if not chosen:
        reject(409, 'nothing-to-merge', 'inbox', '收件箱没有待合并的用例')
    found = scenarios.scan(context.checkout.scenarios_dir(project), set(project.entries))
    invalid = [info['path'].name for info in found['files'].values() if info['problems']]
    if invalid:
        reject(409, 'scenario-file-invalid', 'scenarios', '先修正不合格的场景文件：' + '、'.join(invalid))
    work_id, directory, operator = create_work(context, 'merge', scope=[f"inbox:{r['id']}" for r in chosen])
    (directory / 'inbox').mkdir()
    for row in chosen:
        item = inbox_show(context.store, row['id'])
        (directory / 'inbox' / f"{row['id']}-{row['filename']}").write_text(item['content'], encoding='utf-8')
    related = [q for q in answers(context.store) if q['about'] in {f"inbox:{r['id']}" for r in chosen} or q['about'] in found['scenarios']]
    (directory / 'answers.json').write_text(dumps(related), encoding='utf-8')
    (directory / 'before.json').write_text(dumps(scene_summary(found)), encoding='utf-8')
    (directory / 'places.json').write_text(dumps(places(context, found)), encoding='utf-8')
    from . import inflight
    (directory / 'inflight.json').write_text(dumps(inflight.material(context)), encoding='utf-8')
    prompt = Template(files('sop_board').joinpath('prompts', 'merge.md').read_text(encoding='utf-8')).substitute(
        work=work_id, directory=directory, scenarios=context.checkout.scenarios_dir(project), operator=operator,
        inbox=' '.join(f"inbox:{r['id']}" for r in chosen))
    (directory / 'prompt.md').write_text(prompt, encoding='utf-8')
    return dict(ok=True, work=work_id, directory=str(directory), prompt=str(directory / 'prompt.md'),
                inbox=[dict(id=r['id'], filename=r['filename'], uploaded_by=r['uploaded_by']) for r in chosen])


def merge_submit(context, work_id=None):
    project = context.project
    work = load_work(context, 'merge', work_id)
    found = scenarios.scan(context.checkout.scenarios_dir(project), set(project.entries))
    problems = [dict(p, file=name) for name, info in found['files'].items() for p in info['problems']]
    if problems:
        raise APIError(422, 'scenario-file-invalid', problems)
    before = json.loads((Path(work['dir']) / 'before.json').read_text(encoding='utf-8'))
    after = scene_summary(found)
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    changed = sorted(k for k in set(before) & set(after) if before[k]['fingerprint'] != after[k]['fingerprint'])
    attributes = []
    for key in sorted(set(before) & set(after)):
        for field in ('actor', 'verify', 'polarity'):
            if before[key][field] != after[key][field]:
                attributes.append(dict(scenario=key, field=field, before=before[key][field], after=after[key][field]))
    inbox_ids = [int(item.split(':', 1)[1]) for item in json.loads(work['scope'])]
    references_only = []
    cases = {item_id: {case['id'] for case in scenarios.load_cases(inbox_show(context.store, item_id)['content'])['test_cases']}
             for item_id in inbox_ids}
    for key in sorted(set(before) & set(after) - set(changed)):
        new_refs = set(after[key]['refs']) - set(before[key].get('refs', []))
        linked = sorted({case for ids in cases.values() for case in ids
                         if any(case in ref for ref in new_refs)})
        if linked:
            references_only.append(dict(scenario=key, cases=linked, label='只加了引用',
                note='细节用例应并进 expected，或向使用者说明预期为什么不用改'))
    # 归位：本次新建的文件与节点、换了文件或节点的场景；新增或改过的场景里没有引用规则的，以及引用了 SOP 里找不到的规则的。
    from . import sop_rules
    old_files = {item['file'] for item in before.values()}
    old_nodes = {(item['file'], item['node']) for item in before.values()}
    new_nodes = [dict(file=name, node=node['id'], title=node['title'], scenarios=len(node['scenarios']))
                 for name, info in sorted(found['files'].items()) for node in info.get('nodes', [])
                 if (name, node['id']) not in old_nodes]
    moved = [dict(scenario=key, before=f"{before[key]['file']} › {before[key]['node']}", after=f"{after[key]['file']} › {after[key]['node']}")
             for key in sorted(set(before) & set(after)) if (before[key]['file'], before[key]['node']) != (after[key]['file'], after[key]['node'])]
    known = {sop_rules.reference(sop, rule['rule']) for sop, items in sop_rules.scan(context.checkout.scenarios_dir(project)).items()
             for rule in items}
    touched = added + changed
    diff = dict(added=added, removed=removed, changed=changed, attribute_changes=attributes,
                references_only=references_only,
                new_files=sorted({item['file'] for item in new_nodes} - old_files), new_nodes=new_nodes, moved=moved,
                without_rule=[key for key in touched if not sop_rules.rule_refs(after[key]['refs'])],
                unknown_rules=[dict(scenario=key, refs=missing) for key in touched
                               if (missing := [ref for ref in sop_rules.rule_refs(after[key]['refs']) if ref not in known])],
                total_before=len(before), total_after=len(after))
    from . import works
    from .checkouts import branch_of
    store = context.store
    with store.records_tx() as db:
        record, _ = works.publish(db, store, work, checkout=context.checkout.name, branch=branch_of(project, context.checkout), result=diff)
        for item_id in inbox_ids:
            db.execute("UPDATE inbox SET status='merged', work=?, ended_at=? WHERE id=? AND product=? AND status='pending'",
                       (record, now(), item_id, store.product))
    with store.local_tx() as db:
        db.execute("UPDATE local_work SET status='submitted', ended_at=?, result=?, record=? WHERE id=?",
                   (now(), dumps(diff), record, work['id']))
    return dict(ok=True, work=work['id'], inbox=inbox_ids, scenario_diff=diff,
                next='场景与用例文件的改动留在仓库中，请审核后提交')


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
    result = dict(ok=True, work=work['id'], file=str(path), confirmed_by=by,
                  files=[{field: item[field] for field in ('file', 'confirmed_by', 'confirmed_at')} for item in submitted],
                  source_check=check)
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


# ---- 草稿 ----
# 测试同学在工作台对照检查清单与 SOP 规则原文审阅草稿：批注，或逐条、按节点同意。
# 审阅状态见 status.draft_reviews；同意按 场景编号 + 指纹 记在 draft_approvals，不写场景文件、不区分检出。

CHECKLIST = ('场景是否忠实于 SOP 规则，且实现不按规则做时会失败', '预期是否写用户在入口上能直接观察到的结果并带具体值', '禁止副作用是否写全、且在入口上能观察到', '起点数据是否具体',
             '是否漏了反向、边界或与已有业务交叉的场景')


def signer_name(by, field='by'):
    if not isinstance(by, str) or not by.strip() or len(by.strip()) > 64:
        reject(422, 'signer-required', field, '请先填写姓名（顶栏“署名”，最长 64 字）')
    return by.strip()


def draft_scan(context):
    return scenarios.scan(context.checkout.scenarios_dir(context.project), set(context.project.entries))


def draft_info(found, file):
    info = found['files'].get(file)
    if info is None or info.get('status') != 'draft' or info['problems']:
        reject(404, 'draft-not-found', 'file', f'{file} 不是草稿场景文件（或文件不合格）')
    return info


def review_files(context, file=None):
    """草稿文件的审阅进度：每条场景的审阅状态与同意人、未处理的批注、能否确认。"""
    found = draft_scan(context)
    names = [name for name, info in sorted(found['files'].items())
             if info.get('status') == 'draft' and not info['problems'] and file in (None, name)]
    scenes = {k: s for k, s in found['scenarios'].items() if s['file'] in names}
    with context.store.records() as db:
        reviews = status.draft_reviews(db, context.store.product, scenes)
        notes = [dict(r) for r in db.execute("SELECT * FROM annotations WHERE product=? AND status='open' ORDER BY id",
                                             (context.store.product,))]
    result = []
    for name in names:
        items = []
        for node in found['files'][name]['nodes']:
            for sid in node['scenarios']:
                review = reviews[sid]
                text = review['label'] + (f"（{'、'.join(review['approvers'])}）" if review['state'] == 'approved' else '')
                items.append(dict(scenario=sid, node=node['id'], review=review['state'], label=review['label'],
                                  approvers=review['approvers'], text=text,
                                  approvals=[dict(id=a['id'], by=a['approved_by'], at=a['approved_at']) for a in review['approvals']]))
        progress = {state: sum(i['review'] == state for i in items) for state in status.DRAFT_REVIEW}
        # 整份文件的批注按文件名取，场景的批注跟着场景编号走。
        ids = {i['scenario'] for i in items}
        open_notes = [dict(id=n['id'], target=n['target'], text=n['text'], author=n['author']) for n in notes
                      if (n['file'] == name if n['target'] == 'file' else n['target'] in ids)]
        ordered = sorted((a for i in items for a in i['approvals']), key=lambda a: a['id'])
        result.append(dict(file=name, total=len(items), progress=progress, scenarios=items, open_annotations=open_notes,
                           approvers=list(dict.fromkeys(a['by'] for a in ordered)),
                           ready=bool(items) and progress['approved'] == len(items) and not open_notes))
    return result


def approve(context, file, ids, *, by, fingerprints=None, node=None):
    """点名场景时整批校验；按节点或整份草稿同意时只登记待审场景。"""
    by = signer_name(by)
    found = draft_scan(context)
    scenarios.require_files(found, {file})
    info = draft_info(found, file)
    pending_only = node is not None or ids is None
    if node is not None:
        group = next((n for n in info['nodes'] if n['id'] == node), None)
        if group is None:
            reject(404, 'draft-node-not-found', 'node', f'{file} 中没有节点 {node}')
        ids = group['scenarios']
    else:
        ordered = [sid for group in info['nodes'] for sid in group['scenarios']]
        if ids is None:
            ids = ordered
        else:
            requested = set(ids)
            missing = requested - set(ordered)
            if missing:
                reject(404, 'scenario-not-found', 'scenario', f"{file} 中没有场景 {'、'.join(sorted(missing))}")
            ids = [sid for sid in ordered if sid in requested]
    fingerprints = fingerprints if isinstance(fingerprints, dict) else {}
    approved, skipped, already = [], [], []
    store = context.store
    with store.records_tx() as db:
        selected = {sid: found['scenarios'][sid] for sid in ids}
        reviews = status.draft_reviews(db, store.product, selected)
        for sid, scene in selected.items():
            review = reviews[sid]
            seen = fingerprints.get(sid)
            if seen is not None and seen != scene['fingerprint']:
                reason = '场景内容已变化，刷新后重新审阅'
                if not pending_only:
                    reject(409, 'draft-changed', 'fingerprint', f'{sid}：{reason}')
                skipped.append(dict(scenario=sid, reason=reason))
                continue
            if review['state'] == 'annotated':
                reason = '有未处理的批注，处理后才能同意'
                if not pending_only:
                    reject(409, 'draft-annotations-open', 'scenario', f'{sid}：{reason}')
                skipped.append(dict(scenario=sid, reason=reason))
                continue
            if pending_only and review['state'] == 'approved':
                continue
            if by in review['approvers']:
                if not pending_only:
                    already.append(sid)
                continue
            # 唯一约束兜底：别的机器上同一人同时同意同一条，只登记一次。
            if db.insert('INSERT INTO draft_approvals(product,scenario,fingerprint,approved_by,approved_at) VALUES (?,?,?,?,?) '
                         'ON CONFLICT DO NOTHING', (store.product, sid, scene['fingerprint'], by, now())) is None:
                if not pending_only:
                    already.append(sid)
                continue
            approved.append(sid)
    return dict(ok=True, file=file, node=node, approved=approved, already=already, skipped=skipped, approved_by=by)


def revoke_approval(context, *, by, approval=None, scenario=None):
    """撤销自己的同意：按同意编号，或按场景编号（当前指纹上自己的同意）。只能撤销自己的。"""
    by = signer_name(by)
    store = context.store
    with store.records_tx() as db:
        if approval is not None:
            if type(approval) is not int:
                reject(422, 'approval-invalid', 'approval', '同意编号应为整数')
            row = db.one('SELECT * FROM draft_approvals WHERE id=? AND product=?', (approval, store.product))
        else:
            found = draft_scan(context)
            scene = found['scenarios'].get(scenario) if isinstance(scenario, str) else None
            if scene is None or scene.get('status') != 'draft':
                reject(404, 'scenario-not-found', 'scenario', f'草稿场景不存在：{scenario}')
            row = db.one('SELECT * FROM draft_approvals WHERE product=? AND scenario=? AND fingerprint=? AND approved_by=? '
                         'AND revoked_at IS NULL', (store.product, scenario, scene['fingerprint'], by))
        if row is None:
            reject(404, 'approval-not-found', 'approval', '没有可撤销的同意')
        if row['approved_by'] != by:
            reject(403, 'approval-not-own', 'approval', f"只能撤销自己的同意：这条同意属于 {row['approved_by']}")
        if row['revoked_at']:
            reject(409, 'approval-revoked', 'approval', '这条同意已撤销')
        db.execute('UPDATE draft_approvals SET revoked_at=? WHERE id=? AND revoked_at IS NULL', (now(), row['id']))
    return dict(ok=True, approval=row['id'], scenario=row['scenario'], revoked_by=by)


def approval_history(store, scenario, fingerprint):
    """某场景的全部同意记录（含已撤销与旧内容上的），新到旧。"""
    with store.records() as db:
        rows = db.all('SELECT * FROM draft_approvals WHERE product=? AND scenario=? ORDER BY id DESC',
                      (store.product, scenario))
    return [dict(id=r['id'], by=r['approved_by'], at=local_time(r['approved_at']), current=r['fingerprint'] == fingerprint,
                 active=r['revoked_at'] is None and r['fingerprint'] == fingerprint,
                 revoked_at=local_time(r['revoked_at']) if r['revoked_at'] else None) for r in rows]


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


def annotate(context, file, target, text, *, by):
    found = scenarios.scan(context.checkout.scenarios_dir(context.project))
    info = found['files'].get(file)
    if info is None or info.get('status') != 'draft':
        reject(409, 'draft-not-found', 'file', f'{file} 不是草稿场景文件')
    if target != 'file' and target not in {s for n in info['nodes'] for s in n['scenarios']}:
        reject(422, 'annotation-invalid', 'target', f'{file} 中没有场景 {target}')
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        reject(422, 'annotation-invalid', 'text', '批注不能为空，最长 4000 字')
    if not isinstance(by, str) or not by.strip() or len(by) > 64:
        reject(422, 'annotation-invalid', 'by', '请填写批注人姓名')
    store = context.store
    with store.records_tx() as db:
        number = db.insert("INSERT INTO annotations(product,file,target,text,author,status,created_at) VALUES (?,?,?,?,?,'open',?)",
                           (store.product, file, target, text.strip(), by.strip(), now()))
    return dict(ok=True, annotation=number)


def annotations(store, *, file=None, scenario=None, include_resolved=False):
    """批注。file：登记在这份文件上的批注；另给 scenario 时取这条场景的批注（跟着场景编号走，场景挪了文件照样取到）与这份文件的整份批注。"""
    with store.records() as db:
        rows = [dict(r) for r in db.execute('SELECT * FROM annotations WHERE product=? ORDER BY id', (store.product,))]

    def wanted(row):
        if scenario is not None:
            return row['target'] == scenario if row['target'] != 'file' else row['file'] == file
        return file is None or row['file'] == file
    return [r for r in rows if wanted(r) and (include_resolved or r['status'] == 'open')]


def resolve_annotation(store, annotation_id, *, reject_it=False, note=None):
    with store.records_tx() as db:
        row = db.one('SELECT * FROM annotations WHERE id=? AND product=?', (annotation_id, store.product))
        if row is None:
            reject(404, 'annotation-not-found', 'annotation', f'批注不存在：#{annotation_id}')
        db.execute('UPDATE annotations SET status=?, note=?, resolved_at=? WHERE id=?',
                   ('rejected' if reject_it else 'adopted', note, now(), annotation_id))
    return dict(ok=True, annotation=annotation_id, status='rejected' if reject_it else 'adopted')


def draft_confirm(context, file):
    """每条场景在当前指纹上已同意、且文件没有未处理的批注时，把草稿改为 confirmed；确认人是同意人
    （去重，按首次同意的先后，用“、”连接）。"""
    directory = context.checkout.scenarios_dir(context.project)
    path = directory / f'{file}.yaml'
    if not path.is_file():
        reject(404, 'draft-not-found', 'file', f'场景文件不存在：{file}')
    with context.store.lock:
        return _confirm(context, file, path)


def _confirm(context, file, path):
    raw = path.read_text(encoding='utf-8')
    document = scenarios.load_scenarios(raw, set(context.project.entries))
    if document['metadata'].get('status') != 'draft':
        reject(409, 'draft-not-found', 'file', f'{file} 不是草稿')
    review = review_files(context, file)
    if not review:
        reject(409, 'draft-not-found', 'file', f'{file} 不是草稿')
    review = review[0]
    if not review['ready']:
        unapproved = [s for s in review['scenarios'] if s['review'] != 'approved']
        problems = [dict(field='scenarios', scenario=s['scenario'], problem=f"{s['scenario']} 未同意：{s['label']}")
                    for s in unapproved]
        problems += [dict(field='annotations', annotation=a['id'],
                          problem=f"批注 #{a['id']}（{'整个文件' if a['target'] == 'file' else a['target']}，{a['author']}）未处理：{a['text'][:60]}")
                     for a in review['open_annotations']]
        raise APIError(409, 'draft-not-approved' if unapproved else 'draft-annotations-open', problems)
    by = '、'.join(review['approvers'])
    lines = raw.splitlines(keepends=True)
    status_line = next((i for i, line in enumerate(lines) if re.match(r'^\s+status:\s*["\']?draft["\']?\s*(#.*)?$', line)), None)
    sources_line = next((i for i, line in enumerate(lines) if re.match(r'^\s+sources:\s*$', line)), None)
    if status_line is None or sources_line is None:
        reject(422, 'draft-format', 'file', 'metadata 中须有单独一行的 status: draft 与块格式的 sources:')
    indent = re.match(r'^(\s*)', lines[status_line])[1]
    lines[status_line] = f'{indent}status: confirmed\n'
    item_indent = indent + '  '
    stamp = datetime.now().astimezone().strftime('%Y-%m-%d')
    entry = (f'{item_indent}- ref: "sop-board draft confirm"\n{item_indent}  version: "{stamp}"\n'
             f'{item_indent}  confirmed_by: {json.dumps(by, ensure_ascii=False)}\n')
    lines.insert(sources_line + 1, entry)
    updated = ''.join(lines)
    scenarios.load_scenarios(updated, set(context.project.entries))
    path.write_text(updated, encoding='utf-8')
    return dict(ok=True, file=file, status='confirmed', confirmed_by=by, approvers=review['approvers'])
