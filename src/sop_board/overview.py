"""首页与会话共用的本迭代汇总：要使用者定的、AI 替他定的、结果。"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
import re

from . import checkouts, choices, inflight, ledger, review, scenarios, sop_rules, status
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
    return [dict(row) for row in db.execute('SELECT id,rule,title,raised_by FROM doubts WHERE product=? '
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


def notice(found):
    """场景文件读不出来时要说的一句和去对话里说的话；都读得出来时为 None。"""
    invalid = scenarios.invalid_files(found)
    if not invalid:
        return None
    issue = review.file_notice(invalid)
    return dict(text=f"{issue['amount'][0]} 个{issue['title']}读不出来", say=issue['say'])


def running(context):
    with context.store.local() as local:
        return local.execute("SELECT 1 FROM launches WHERE checkout=? AND kind='run' AND status='running' "
                             "UNION ALL SELECT 1 FROM local_work WHERE checkout=? AND kind='run' AND status='prepared'",
                             (context.checkout.id, context.checkout.id)).fetchone()


def results(board, scenes, actions, running, *, compared=False, inherited=()):
    counts = board['counts']
    total = sum(counts[k] for k in LABELS)
    parts = [f'{counts[k]} 条{label}' for k, label in LABELS.items() if counts[k]]
    aside = '，'.join(f"{counts['disposed'][k]} 条{label}" for k, label in [('human', '由人验收'), ('shelved', '先不验')]
                     if counts['disposed'][k])
    if counts['shipped']:
        aside = '，'.join(filter(None, (aside, f"{counts['shipped']} 条上线遗留")))
    if total:
        state, headline = conclusion(counts, running)
        untouched = not running and counts['not-run'] + counts['draft'] == total
        if untouched:
            headline = f'{total} 条都还没验'
        detail = (f'共 {total} 条' if len(parts) == 1 else f'{total} 条：' + '，'.join(parts)) + (aside and '，另有 ' + aside)
        if untouched and len(parts) == 1:
            detail = '另有 ' + aside if aside else ''
    else:
        state, headline, detail = 'pending', '没有要 AI 验的' if aside else ('和线上分支比，没有新写或改过的场景' if compared else '还没有场景'), aside
    failures, groups = [], defaultdict(list)
    reasons = {key: action['title'] for action in actions for key in action['scenarios']}
    for key, info in board['items'].items():
        if info['disposition'] or info['leftover'] or info['state'] not in ('fail', 'blocked'):
            continue
        scene = scenes[key]
        row = board['book'].select((key, scene['fingerprint']))[0]
        line = dict(key=key, title=scene['title'], finding=first(row.get('finding') or info['reason']))
        if info['state'] == 'fail':
            failures.append(line)
        else:
            groups[reasons.get(key) or CAUSES.get(row['cause'], '其他原因')].append(line)
    return dict(inherited=inherited, state=state, headline=headline, detail=detail, counts=counts, total=total, failures=failures,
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


def section(context, view, db, pending, registrations, *, navigation):
    viewer = status.viewer(context)
    checkout = context.checkout
    view.check, _ = review.assess(db, viewer.product, view.scenes, view.rules, view.base, view.known)
    book = status.Book(db, viewer)
    registered, others = inflight.partition(registrations, viewer)
    mine = inflight.current(view.rules, view.scenes, view.base, viewer.branch) if view.base else (
        registered if context.project.online_branch and context.project.online_branch != viewer.branch else {})
    spread = status.iteration(context, book, view.scenes, view.base, mine, registered, inflight.live(others, view.base))
    scenes = status.narrow(book, view.scenes, status.scope_of(book, 'current'))
    data = decisions(db, viewer.product, viewer.branch, view.rules, view.base, view.texts)
    if not navigation:
        from . import source_review
        data['check'], _ = source_review.plan(view, db)
        data['say'] = choices.say(data['waiting'], data['check'])
    board = status.board(book, scenes)
    actions = personal(db, context.store, checkout.name, board['items'])
    items = data['waiting'] + data['unseen'] + data['seen'] + data['answered']
    data['doubts'] = [d for d in pending if ('rule', d['rule']) in mine]
    result = results(board, scenes, actions, running(context), inherited=spread['inherited'],
                     compared=bool(view.base and view.base['branch'] != viewer.branch))
    return dict(checkout=checkout.name, branch=status.branch_label(viewer.branch), name=name_of(view, scenes, items),
                actions=actions, notice=notice(view.found), result=result, **data)


def unreadable(context):
    return dict(checkout=context.checkout.name, branch=status.branch_label(checkouts.branch_of(context.project, context.checkout)),
                name='', notice=dict(text='场景目录读不出来', say='检查场景目录'), actions=[], waiting=[], unseen=[], seen=[], answered=[],
                check=dict(state='none', text='场景目录读不出来。', launch=None),
                behind=0, result=None, choices=dict(to_fix=[]), doubts=[], say='')


def product_data(db, product):
    return doubts(db, product), inflight.load(db, product)


def snapshot(context, shared=None):
    try:
        view = review.Review(context) if context.checkout.scenarios_dir(context.project, readable=True) else None
    except (OSError, APIError, ValueError):
        view = None
    if view:
        ledger.close_moot_holds(context.store, context.checkout.name, None if scenarios.invalid_files(view.found) else view.scenes)
        with context.store.records() as db:
            data = section(context, view, db, *(shared or product_data(db, context.store.product)), navigation=shared is not None)
    else:
        data = unreadable(context)
    count = sum(len(data[key]) for key in ('waiting', 'actions', 'doubts'))
    data.update(ok=True, configured=context.project.configured, count=count)
    return data


def home(context):
    data = snapshot(context)
    return dict(data, revision=sop_rules.digest(dumps(data)))


def iterations(contexts):
    with contexts[0].store.records() as db:
        shared = product_data(db, contexts[0].store.product)
    items = []
    for context in contexts:
        data = snapshot(context, shared)
        warning = data['notice']
        items.append(dict(checkout=data['checkout'], branch=data['branch'], name=data['name'],
                          state='warn' if warning else data['result']['state'],
                          headline=warning['text'] if warning else data['result']['headline'],
                          waiting=data['count'], unseen=len(data['unseen'])))
    return dict(ok=True, doubts=len(shared[0]), items=items)


def leading(items, limit=5):
    """同一类的事先列几件，其余收起；只多出一件时不值得收。"""
    return items if len(items) <= limit + 1 else items[:limit]


def shown(items, line):
    head = leading(items)
    return [*map(line, head), *([f'- 另有 {len(items) - len(head)} 件，看板首页都列着'] if len(head) < len(items) else [])]


def lists_unseen(section, release):
    """AI 替他定的、他没看过的，这次要不要逐件列：都通过了，或准备上线。"""
    return release or section['result'] and section['result']['state'] == 'pass'


def render(s, release=False):
    """会话原样放进答复的汇总，Markdown。"""
    parts = ['**要你定的**']
    if not s['count']:
        parts.append('现在没有要你定的。')
    parts.append(s['say'])
    lines = [f"- 要你动手：{a['text']}" + (f" 做好后说一声，我接着验 {len(a['scenarios'])} 条。" if a['scenarios'] else ' 做好后说一声。')
             for a in s['actions']]
    lines.extend(f"- {d['title']}（{d['raised_by']} 提出的口径存疑）" for d in s['doubts'])
    parts.append('\n'.join(lines))
    if items := s['unseen']:
        parts.append(choices.say(items, s['check'], release=True) if lists_unseen(s, release)
                     else f'我替你定了 {len(items)} 件，你还没看过，看板首页列着。')
    if s['behind']:
        parts.append(f"你定的 {s['behind']} 件我还没照着做。")
    parts.append('**结果**')
    lines = []
    label = f"{s['name']}（{s['branch']}）" if s['name'] else s['branch']
    if s['notice']:
        lines.append(f"- {label}：{s['notice']['text']}。")
    if (r := s['result']) and (not s['notice'] or r['total']):
        lines.append(f"- {label}：{r['headline']}" + (f"（{r['detail']}）" if r['detail'] else ''))
        lines.extend(f"- 另有 {i['count']} 条是 {i['branch']} 带来的，在那边验" for i in r['inherited'])
        lines.extend('  ' + line for line in shown(r['failures'], lambda i: f"- {i['title']}：{i['finding']}"))
        lines.extend(f"  - {g['reason']}：{g['count']} 条没验成" for g in r['blocked'])
    parts.append('\n'.join(lines))
    return '\n\n'.join(part for part in parts if part)
