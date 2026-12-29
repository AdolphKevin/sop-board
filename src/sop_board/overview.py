"""首页与会话共用的本迭代汇总：要使用者定的、AI 替他定的、结果。"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
import re

from . import checkouts, choices, ledger, review, scenarios, sop_rules, status
from .errors import APIError
from .store import dumps

PERSONAL = {'人机验证', 'OAuth 授权', '账号登录', '第三方后台设置', '权限放行', '邮箱验证', '等人处理'}
CAUSES = dict(precondition='测试数据没准备好', environment='测试环境出了问题', dependency='外部服务出了问题',
              scenario='场景写得有问题', capability='现在还没有办法验', human='等你处理')
LABELS = {'pass': '通过', 'fail': '和说好的不一样', 'blocked': '没验成', 'changed': '要按新需求改',
          'not-run': '还没验', 'skip': '跳过', 'draft': '待核对'}


def decisions(db, product, branch, rules, base, texts=None):
    items = choices.select(db, product, branch or '', rules, base)
    public = ('id', 'sop', 'kind', 'line', 'quotes', 'unseen', 'title', 'situation', 'options', 'reason', 'answer', 'answered_by', 'effective',
              'waiting', 'owner', 'written', 'rules', 'behind')
    items = [dict({field: item[field] for field in public}, group=choices.group(item['sop'], texts or {})) for item in items]
    waiting = [i for i in items if i['waiting']]
    unseen = [i for i in items if i['unseen']]
    seen = [i for i in items if i['kind'] == 'tell' and not i['unseen'] and not i['answer']]
    answered = [i for i in items if i['answer']]
    groups = dict(waiting=waiting, unseen=unseen, to_write=choices.unwritten(items))
    short = {key: [dict(id=i['id'], title=i['title']) for i in values] for key, values in groups.items()}
    refs = {sop_rules.reference(file, rule['rule']) for file, entries in rules.items() for rule in entries}
    short['to_fix'] = [dict(id=i['id'], title=i['title'], rule=i['rule']) for i in choices.fixes(db, product, branch or '', refs)]
    return dict(choices=short, waiting=waiting, unseen=unseen, seen=seen, answered=answered,
                behind=sum(i['behind'] for i in answered))


def first(text):
    return re.split(r'(?<=[。！？!?])|(?<=\.)\s+|\n', text.strip(), 1)[0]


def personal(db, store, checkout, items):
    """只有使用者本人能做的事：本机这个检出里、还有场景没通过的。没有关联场景的只留最近 7 天。"""
    since = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    groups = {}
    for row in db.execute('SELECT * FROM attention WHERE product=? AND machine=? AND checkout=? AND resolved_at IS NULL ORDER BY id',
                          (store.product, store.machine['id'], checkout)):
        keys = json.loads(row['scenarios'])
        included = [k for k in keys if k in items and items[k]['state'] != 'pass']
        if row['kind'] not in PERSONAL or not included and (keys or row['created_at'] < since):
            continue
        text = row['text'].strip()
        title = first(text)
        group = groups.setdefault(text, dict(title=title.rstrip('。'), detail=text[len(title):].strip(), text=text, ids=[], scenarios=[]))
        group['ids'].append(row['id'])
        group['scenarios'] = list(dict.fromkeys(group['scenarios'] + included))
    return list(groups.values())


def doubts(db, product):
    return [dict(row) for row in db.execute('SELECT id,title,raised_by FROM doubts WHERE product=? '
                                           'AND decided_at IS NULL AND closed_at IS NULL ORDER BY id', (product,))]


def conclusion(counts, running):
    remaining = counts['not-run'] + counts['draft'] + counts['skip']
    for state in ('fail', 'changed'):
        if counts[state]:
            return state, f'{counts[state]} 条{LABELS[state]}'
    if running:
        return 'running', f"正在验收，还剩 {remaining + counts['blocked']} 条"
    if counts['blocked']:
        return 'blocked', f"{counts['blocked']} 条没验成"
    if remaining:
        return 'pending', f'还有 {remaining} 条没验'
    return 'pass', '都通过了'


def results(board, scenes, actions, running):
    counts = board['counts']
    total = sum(counts[k] for k in LABELS)
    parts = [f'{counts[k]} 条{label}' for k, label in LABELS.items() if counts[k]]
    aside = '，'.join(f"{counts['disposed'][k]} 条{label}" for k, label in [('human', '由人验收'), ('shelved', '先不验')]
                     if counts['disposed'][k])
    if total:
        state, headline = conclusion(counts, running)
        detail = (f'共 {total} 条' if len(parts) == 1 else f'{total} 条：' + '，'.join(parts)) + (aside and '，另有 ' + aside)
    else:
        state, headline, detail = 'pending', '没有要 AI 验的' if aside else '还没有场景', aside
    failures, groups = [], defaultdict(list)
    reasons = {key: action['title'] for action in actions for key in action['scenarios']}
    for key, info in board['items'].items():
        if info['disposition'] or info['state'] not in ('fail', 'blocked'):
            continue
        scene = scenes[key]
        row = board['book'].select((key, scene['fingerprint']))[0]
        line = dict(key=key, title=scene['title'], finding=first(row.get('finding') or info['reason']))
        if info['state'] == 'fail':
            failures.append(line)
        else:
            groups[reasons.get(key) or CAUSES.get(row['cause'], '其他原因')].append(line)
    return dict(state=state, headline=headline, detail=detail, counts=counts, total=total, failures=failures,
                blocked=[dict(reason=reason, count=len(rows), scenes=rows) for reason, rows in groups.items()])


def name_of(view, scenes, items):
    """这个分支在做什么：场景最多的两份业务 SOP 的标题。"""
    counts = Counter(sop for scene in scenes.values() for sop in sorted(review.sops_of(scene)))
    if not counts and items:
        counts[items[0]['sop']] = 1
    names = []
    for sop, _ in counts.most_common(2):
        names.append(choices.group(sop, view.texts))
    return '、'.join(names) + (f'等 {len(counts)} 份' if len(counts) > 2 else '')


def section(context, view, db):
    viewer = status.viewer(context)
    checkout = context.checkout
    view.load(db)
    book = status.Book(db, viewer)
    scenes = status.narrow(book, view.scenes, status.scope_of(book, 'current'))
    from . import source_review
    data = decisions(db, viewer.product, viewer.branch, view.rules, view.base, view.texts)
    data['check'], _ = source_review.plan(view, db)
    data['say'] = choices.say(data['waiting'], data['check'])
    board = status.board(book, scenes)
    actions = personal(db, context.store, checkout.name, board['items'])
    items = data['waiting'] + data['unseen'] + data['seen'] + data['answered']
    invalid = scenarios.invalid_files(view.found)
    if not scenes and not items and not actions and not invalid and data['check']['state'] == 'none':
        return
    with context.store.local() as local:
        running = local.execute("SELECT 1 FROM launches WHERE checkout=? AND kind='run' AND status='running' "
                                "UNION ALL SELECT 1 FROM local_work WHERE checkout=? AND kind='run' AND status='prepared'",
                                (checkout.id, checkout.id)).fetchone()
    groups = view.groups()
    ready = any(review.next_action(view, sop, groups[sop])['status'] == 'ready' for sop in view.guides)
    notice = None
    if invalid:
        issue = review.file_notice(invalid)
        notice = dict(text=f"{issue['amount'][0]} 个{issue['title']}读不出来", say=issue['say'])
    result = results(board, scenes, actions, running)
    if result['state'] == 'pass' and data['unseen']:
        result['headline'] += f"，还有 {len(data['unseen'])} 件你没看过"
    return dict(checkout=checkout.name, branch=status.branch_label(viewer.branch), name=name_of(view, scenes, items),
                actions=actions, notice=notice, guides=ready, result=result, **data)


def unreadable(context):
    return dict(checkout=context.checkout.name, branch=status.branch_label(checkouts.branch_of(context.project, context.checkout)),
                name='', notice=dict(text='场景目录读不出来', say='检查场景目录'), actions=[], waiting=[], unseen=[], seen=[], answered=[],
                check=dict(state='none', text='场景目录读不出来。', launch=None),
                behind=0, result=None, guides=False, say='')


def home(contexts):
    project, store = contexts[0].project, contexts[0].store
    views, sections = [], []
    for context in contexts:
        if context.checkout.scenarios_dir(project, readable=True) is None:
            continue
        try:
            view = review.Review(context)
            # 场景已经有了新结论、或内容改过的卡住项先关掉，免得还请人去做。
            ledger.close_moot_holds(store, context.checkout.name, None if scenarios.invalid_files(view.found) else view.scenes)
        except (OSError, APIError, ValueError):
            view = None
        views.append((context, view))
    with store.records() as db:
        open_doubts = doubts(db, store.product)
        for context, view in views:
            item = section(context, view, db) if view else unreadable(context)
            if item:
                sections.append(item)
    count = len(open_doubts) + sum(len(s['waiting']) + len(s['actions']) for s in sections)
    data = dict(ok=True, configured=project.configured, count=count, doubts=open_doubts,
                sections=sorted(sections, key=lambda s: bool(s['notice'])))
    return dict(data, revision=sop_rules.digest(dumps(data)))


def leading(items, limit=5):
    """同一类的事先列几件，其余收起；只多出一件时不值得收。"""
    return items if len(items) <= limit + 1 else items[:limit]


def shown(items, line):
    head = leading(items)
    return [*map(line, head), *([f'- 另有 {len(items) - len(head)} 件，看板首页都列着'] if len(head) < len(items) else [])]


def lists_unseen(section, release):
    """AI 替他定的、他没看过的，这次要不要逐件列：都通过了，或准备上线。"""
    return release or section['result'] and section['result']['state'] == 'pass'


def render(data, release=False):
    """会话原样放进答复的汇总，Markdown。"""
    parts = ['**要你定的**']
    if not data['count']:
        parts.append('现在没有要你定的。')
    parts.extend(s['say'] for s in data['sections'] if s['say'])
    lines = [f"- 要你动手：{a['text']}" + (f" 做好后说一声，我接着验 {len(a['scenarios'])} 条。" if a['scenarios'] else ' 做好后说一声。')
             for s in data['sections'] for a in s['actions']]
    lines.extend(f"- {d['title']}（{d['raised_by']} 提出的口径存疑）" for d in data['doubts'])
    parts.append('\n'.join(lines))
    for s in data['sections']:
        if items := s['unseen']:
            if lists_unseen(s, release):
                parts.append(choices.say(items, s['check'], release=True))
            else:
                parts.append(f'我替你定了 {len(items)} 件，你还没看过，看板首页列着。')
        if s['behind']:
            parts.append(f"你定的 {s['behind']} 件我还没照着做。")
    parts.append('**结果**')
    lines = []
    for s in data['sections']:
        label = f"{s['name']}（{s['branch']}）" if s['name'] else s['branch']
        if s['notice']:
            lines.append(f"- {label}：{s['notice']['text']}。")
        if (r := s['result']) and (not s['notice'] or r['total']):
            lines.append(f"- {label}：{r['headline']}" + (f"（{r['detail']}）" if r['detail'] else ''))
            lines.extend('  ' + line for line in shown(r['failures'], lambda i: f"- {i['title']}：{i['finding']}"))
            lines.extend(f"  - {g['reason']}：{g['count']} 条没验成" for g in r['blocked'])
    parts.append('\n'.join(lines) or '还没有场景。')
    return '\n\n'.join(part for part in parts if part)
