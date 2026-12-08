"""口径存疑：对一条业务规则（或还没有规则覆盖的业务点）提出的疑问，由人澄清并决定，决定写回业务 SOP 后关闭。

谁都可以提：看板页面、MCP 入口与命令。决定只由人做：在看板页面署名，或由会话转达使用者在对话里说的决定；
改决定时此前各版留着。署名是自己填的，看板不核验身份。
取一条口径时同时给出它未决的存疑与已决定、还没写回的决定原文，agent 据此不按有歧义的口径实现。
"""
from . import sop_rules
from .errors import reject
from .store import dumps, loads, now
from .time_format import local_time

STATES = {'open': '待决定', 'decided': '已决定，待写回', 'closed': '已写回'}
VIA = {'board': '经看板提出', 'mcp': '经 MCP 入口提出', 'cli': '经命令提出'}
PENDING = ('open', 'decided')
COLUMNS = ('id, rule, title, text, digest, raised_by, raised_via, machine, raised_at, decision, decided_by, decided_at, earlier, '
           'closed_by, closed_at, closed_note')


def state_of(row):
    return 'closed' if row['closed_at'] else 'decided' if row['decided_at'] else 'open'


def view(row, online=None):
    """一条存疑给页面、命令与 MCP 的写法；online 是线上规则（规则引用 → 规则），给了就标出提出之后线上原文是否改过。"""
    state = state_of(row)
    item = dict(id=row['id'], rule=row['rule'], title=row['title'], text=row['text'], state=state, label=STATES[state],
                raised_by=row['raised_by'], raised_via=VIA.get(row['raised_via'], row['raised_via']), raised_at=local_time(row['raised_at']),
                decision=row['decision'], decided_by=row['decided_by'],
                decided_at=local_time(row['decided_at']) if row['decided_at'] else None,
                # 被改写过的决定：此前各版照样留着，谁在什么时候决定过什么都看得到。
                earlier_decisions=[dict(past, at=local_time(past['at'])) for past in loads(row['earlier'], [])],
                closed_by=row['closed_by'], closed_at=local_time(row['closed_at']) if row['closed_at'] else None,
                closed_note=row['closed_note'])
    if online is not None and row['rule'] and row['digest']:
        rule = online.get(row['rule'])
        # 提出之后线上这条规则改过（或已不在线上）：决定与写回时对照现在的原文。
        item['rule_changed'] = rule is None or rule['digest'] != row['digest']
    return item


def _name(value, field='by'):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 64 or '\n' in value.strip():
        reject(422, 'doubt-invalid', field, '请填写姓名（单行，最长 64）')
    return value.strip()


def _text(value, field, limit, problem):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        reject(422, 'doubt-invalid', field, f'{problem}（最长 {limit} 字）')
    return value.strip()


def _row(db, product, doubt_id):
    row = db.one(f'SELECT {COLUMNS} FROM doubts WHERE id=? AND product=?', (doubt_id, product))
    if row is None:
        reject(404, 'doubt-not-found', 'doubt', f'口径存疑不存在：#{doubt_id}')
    return row


def known_rule(context, ref):
    """规则引用指向的规则：(线上原文摘要, 是否找得到)。线上有取线上的；线上还没有的，本检出的场景目录或别处进行中的改动里有也算。"""
    project = context.project
    # 线上分支读不到时不拦着提存疑：退到本检出与进行中的改动里找。
    rule = (online_rules(project) or {}).get(ref)
    if rule is not None:
        return rule['digest'], True
    sop, number = sop_rules.split_reference(ref)
    directory = context.checkout.scenarios_dir(project)
    if directory and any(rule['rule'] == number for rule in sop_rules.scan(directory).get(sop, [])):
        return None, True
    with context.store.records() as db:
        found = db.one("SELECT 1 AS found FROM inflight WHERE product=? AND kind='rule' AND target=?", (context.store.product, ref))
    return None, found is not None


def raise_doubt(context, *, title, text, by, via, rule=None):
    """提出一条口径存疑。rule 是规则引用；没有规则覆盖这个业务点时不给。"""
    if via not in VIA:
        raise ValueError('未知的提出途径：' + str(via))
    by = _name(by)
    title = _text(title, 'title', 120, '用一句话写明存疑的点')
    text = _text(text, 'text', 4000, '写明看到的现象、原来的预期，以及为什么与口径对不上或口径没写到')
    if '\n' in title:
        reject(422, 'doubt-invalid', 'title', '标题写成一行')
    if rule is not None and not isinstance(rule, str):
        reject(422, 'doubt-invalid', 'rule', '规则引用写成 <SOP 文件>.md#R<n>；没有规则覆盖这个业务点时不填')
    rule = rule.strip() if rule and rule.strip() else None
    digest = None
    if rule is not None:
        if not sop_rules.split_reference(rule):
            reject(422, 'doubt-invalid', 'rule', '规则引用写成 <SOP 文件>.md#R<n>；没有规则覆盖这个业务点时不填')
        digest, found = known_rule(context, rule)
        if not found:
            reject(404, 'rule-not-found', 'rule', f'没有这条规则：{rule}。先搜索口径找到规则引用；没有规则覆盖这个业务点时不填')
    store = context.store
    with store.records_tx() as db:
        number = db.insert('INSERT INTO doubts(product, rule, title, text, digest, raised_by, raised_via, machine, raised_at) '
                           'VALUES (?,?,?,?,?,?,?,?,?)',
                           (store.product, rule, title, text, digest, by, via, store.machine['id'], now()))
    return dict(ok=True, doubt=number, rule=rule, state='open', label=STATES['open'],
                next='等人在看板的“线上口径”页决定；决定之前不要按自己的理解实现这条口径')


def decide(store, doubt_id, text, *, by):
    """记下人的决定。写回之前可以改决定（以最后一次为准，此前各版留在 earlier）；已写回的不能再改，有新的疑问另提一条。"""
    by = _name(by)
    text = _text(text, 'decision', 4000, '写明决定：维持现有口径并澄清，或口径改成什么')
    with store.records_tx() as db:
        row = _row(db, store.product, doubt_id)
        if row['closed_at']:
            reject(409, 'doubt-state-invalid', 'doubt', f'#{doubt_id} 已写回，不能再改决定；有新的疑问另提一条')
        earlier = loads(row['earlier'], [])
        if row['decided_at']:
            earlier.append(dict(decision=row['decision'], by=row['decided_by'], at=row['decided_at']))
        db.execute('UPDATE doubts SET decision=?, decided_by=?, decided_at=?, earlier=? WHERE id=?',
                   (text, by, now(), dumps(earlier) if earlier else None, doubt_id))
    return dict(ok=True, doubt=doubt_id, state='decided', label=STATES['decided'], decided_by=by)


def decided_rows(db, product, ids):
    """要关闭的存疑：都存在、都已有人的决定，否则整批拒绝。"""
    if not ids:
        reject(422, 'doubt-invalid', 'doubt', '至少给出一个存疑编号')
    rows = [_row(db, product, doubt_id) for doubt_id in ids]
    undecided = [row['id'] for row in rows if not row['decided_at']]
    if undecided:
        reject(409, 'doubt-state-invalid', 'doubt',
               '还没有人决定，不能关闭：' + '、'.join(f'#{number}' for number in undecided) + '。先由人在看板的“线上口径”页决定')
    return rows


def require_decided(store, ids):
    """写回之前核对：sop submit --settles 在给 SOP 追加确认记录之前调用，存疑不合格时 SOP 不动。"""
    with store.records() as db:
        decided_rows(db, store.product, list(dict.fromkeys(ids)))


def close(store, ids, *, by, note=None):
    """决定写回业务 SOP 之后关闭。还没有人决定的不能关闭；任一条不合格时都不关闭。"""
    by = _name(by)
    note = note.strip() if isinstance(note, str) and note.strip() else None
    if note is not None and len(note) > 2000:
        reject(422, 'doubt-invalid', 'note', '说明最长 2000 字')
    ids = list(dict.fromkeys(ids))
    closed, unchanged = [], []
    with store.records_tx() as db:
        rows = decided_rows(db, store.product, ids)
        stamp = now()
        for row in rows:
            if row['closed_at']:
                unchanged.append(row['id'])
                continue
            db.execute('UPDATE doubts SET closed_by=?, closed_at=?, closed_note=? WHERE id=?', (by, stamp, note, row['id']))
            closed.append(row['id'])
    return dict(ok=True, closed=closed, unchanged=unchanged)


def rows(db, product, *, state=None, rule=None):
    """存疑，新到旧。state 取 open、decided、closed、pending（待决定与待写回）或 None（全部）；rule 只列挂在这条规则上的。"""
    if state is not None and state not in (*STATES, 'pending'):
        reject(422, 'doubt-invalid', 'state', '状态应为 open、decided、closed、pending 或 all')
    found = db.all(f'SELECT {COLUMNS} FROM doubts WHERE product=? ORDER BY id DESC', (product,))
    wanted = PENDING if state == 'pending' else (state,) if state else tuple(STATES)
    return [row for row in found if state_of(row) in wanted and (rule is None or row['rule'] == rule)]


def counts(db, product):
    found = dict.fromkeys(STATES, 0)
    for row in db.all('SELECT decided_at, closed_at FROM doubts WHERE product=?', (product,)):
        found[state_of(row)] += 1
    return found


def counts_for(store):
    """口径存疑各状态的条数，给 status 与工作台概况提示还有几条等人决定、几条等写回。"""
    with store.records() as db:
        return counts(db, store.product)


def pending_by_rule(db, product):
    """每条规则上还没写回的存疑条数（规则引用 → 条数；没有规则覆盖的记在 None 上）。"""
    found = {}
    for row in db.all('SELECT rule FROM doubts WHERE product=? AND closed_at IS NULL', (product,)):
        found[row['rule']] = found.get(row['rule'], 0) + 1
    return found


def online_rules(project):
    """线上规则（规则引用 → 规则），用来标出存疑提出之后原文是否改过；没有声明线上分支或读不到时返回 None。"""
    from . import online
    from .errors import APIError
    if not project.online_branch:
        return None
    try:
        return online.current(project)[0].rules
    except APIError:
        return None


def listing(context, *, state=None, rule=None):
    store = context.store
    online = online_rules(context.project)
    with store.records() as db:
        found = rows(db, store.product, state=state, rule=rule)
        total = counts(db, store.product)
    return dict(ok=True, counts=total, doubts=[view(row, online) for row in found])


def show(context, doubt_id):
    store = context.store
    with store.records() as db:
        row = _row(db, store.product, doubt_id)
    return dict(ok=True, doubt=view(row, online_rules(context.project)))


def material(context):
    """编写材料里的口径存疑：还没写回的全部存疑。已决定的按决定改 SOP；待决定的先问使用者，不自行决定。"""
    store = context.store
    with store.records() as db:
        found = rows(db, store.product, state='pending')
    return [view(row) for row in found]
