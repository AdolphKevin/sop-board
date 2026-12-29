"""工作台接口：场景树与状态、场景详情（四要素、证据、历史）、证据下载、复测标注、规则与场景的批注、本机 AI 重跑、
上线记录（内网只能查看，登记与删除只在本机）。

内网响应只含业务字段：不返回会话编号、本机路径、命令与凭据变量名（server 另做遮蔽）。
"""
import json
from http.cookies import SimpleCookie, CookieError
from urllib.parse import quote, unquote, urlencode

from . import checkouts as checkout_store, dispositions, doubts, scenarios, sources, status
from .cli import Context, scene_board
from .errors import reject
from .evidence_types import content_type, video_response
from .server import Response, html_response, json_response, route
from .time_format import local_time

INDEPENDENCE = status.INDEPENDENCE


def operator_for(request):
    """本机页面以本机操作者为缺省署名；内网页面不透露它。"""
    from . import config
    return config.operator() if request.local else None


def context_for(app, name):
    app.reload()
    with app.store.local_tx() as db:
        main = checkout_store.ensure_main(db, app.project)
        checkout = checkout_store.find_by_name(db, name) if name else main
        if checkout is None:
            reject(404, 'view-not-found', 'checkout', '这个分支已不在本机看板上（可能已经移除）；刷新页面后再操作。')
    return Context(app.project, app.store, checkout)


def active_filters(request):
    """查询参数里的筛选条件（branch=…、environment=…）。"""
    return status.filters(**{field: request.query.get(field) for field in status.FILTER_FIELDS})


def release_view(info):
    """场景相对上线记录的位置，给页面用：(release, leftover)，时间按本机时区。"""
    release, leftover = info['release'], info['leftover']
    if release is not None:
        release = dict(id=release['id'], name=release['name'], at=local_time(release['at']), changed=release['changed'],
                       state=release['state'], label=status.LABELS.get(release['state'], release['state']),
                       human_accepted=release['human_accepted'])
    if leftover is not None:
        leftover = dict(release=leftover['release'], name=leftover['name'], at=local_time(leftover['at']), label=leftover['label'])
    return release, leftover


def inflight_people(items):
    """别处在改的人与位置，给页面用：时间按本机时区，分支按显示写法。"""
    return [dict(item, at=local_time(item['at']), branch=status.branch_label(item['branch'])) for item in items]


def inflight_view(summary):
    """别处在改的概要，给工作台“要注意的”用。"""
    return dict(baseline=summary['baseline'], note=summary['note'], mine=summary['mine'], others=inflight_people(summary['others']),
                both=[dict(item, others=inflight_people(item['others'])) for item in summary['both']],
                theirs_rule=[dict(item, others=inflight_people(item['others'])) for item in summary['theirs_rule']],
                mine_rule=[dict(item, scenarios=inflight_people(item['scenarios'])) for item in summary['mine_rule']])


def board(app, request):
    from . import peers
    peers.ensure_registered(app)
    context = read_context(app, request)
    from . import overview, pages
    found, derived = scene_board(context, active_filters(request), request.query.get('scope') or 'current')
    files = []
    for name, info in sorted(found['files'].items()):
        item = dict(name=name, requirement=info.get('requirement'),
                    invalid=bool(info['problems']), nodes=info.get('nodes', []))
        if info['problems']:
            item['problems'] = [dict(field=p['field'], problem=p['problem'], line=p.get('line')) for p in info['problems'][:20]]
        files.append(item)
    items = {}
    for key, scene in found['scenarios'].items():
        info = derived['items'][key]
        items[key] = dict(state=info['state'], label=info['label'], reason=info['reason'], distill=info['distill'],
                          review=info['review'], reservation=info['reservation'], disposition=info['disposition'],
                          id=scene['id'], file=scene['file'], node=scene['node'], title=scene['title'], refs=scene.get('refs', []),
                          priority=scene['priority'], verify=scene['verify'], polarity=scene['polarity'], actor=scene['actor'],
                          branch=status.branch_label(info['branch']) if info.get('at') else None,
                          environment=info['environment'] if info.get('at') else None,
                          at=local_time(info['at']) if info.get('at') else None, guard=info['guard'])
        items[key]['release'], items[key]['leftover'] = release_view(info)
        if info['inflight_elsewhere']:
            items[key]['inflight_elsewhere'] = inflight_people(info['inflight_elsewhere'])
    counts = dict(derived['counts'])
    counts['distill'] = derived['distill']
    counts['review'] = derived['review']
    stats = status.statistics(derived['book'])
    store = context.store
    from .entries import public_problems
    result = dict(ok=True, project=app.project.name, local=request.local, checkout=context.checkout.name,
                  branch=derived['book'].viewer.branch, machine=store.machine['name'],
                  filters=derived['filters'], branches=derived['branches'], environments=derived['environments'],
                  scope=derived['scope'], iteration=derived['iteration'],
                  releases=[dict(item, at=local_time(item['at'])) for item in derived['releases']],
                  inflight=inflight_view(derived['inflight'].summary(local=request.local)),
                  guard_index=guard_index_view(derived['guard_index'], local=request.local),
                  product=dict(name=store.product_name(), shared=bool(store.shared)),
                  labels=status.LABELS, counts=counts, total=derived['total'], files=files, items=items, held=derived['held'],
                  stats=dict(agent_confirm_rate=stats['agent_confirm_rate'], agent_review_coverage=stats['agent_review_coverage'],
                             review_undecided={state: stats['review_undecided'].get(state, 0) for state in ('blocked', 'changed')}),
                  configured=app.project.configured, problems=public_problems(app.project.problems, local=request.local))
    from . import notes
    with store.records() as db:
        actions = overview.personal(db, store, context.checkout.name, derived['items'])
        # 等人处理的备注条数，工作台据此提示去备注页。
        result['notes'] = {key: len(ids) for key, ids in notes.awaiting(db, store).items()}
    current = derived['scope']['kind'] == 'current'
    baseline = derived['inflight'].baseline
    result['result'] = overview.results(derived, found['scenarios'], actions, overview.running(context),
                                          compared=current and baseline and baseline['branch'] != result['branch'],
                                          inherited=derived['iteration']['inherited'] if current else [])
    result['notice'] = overview.notice(found)
    # 场景文件都读不出来时没有结果可说，只说读不出来。
    unread = result['notice'] and not result['result']['total']
    result['result_html'] = '' if unread else pages.result_card(app.project.name, context.checkout.name, result['result'], request.query)
    if request.local:
        # 本检出的本机环境与各服务状态只在本机页面显示，内网不返回；共享库的位置也只在本机页面显示。
        # 没有声明环境“本机”的项目看板不启停任何环境，没有这一项。
        result['environment'] = None
        if app.project.local is not None:
            environment = app.envs.status(context.checkout)
            result['environment'] = dict(name=environment['name'], state=environment['state'], services=[
                dict(name=s['name'], about=s['about'], state=s['state'], label=s['label'], stoppable=s['stoppable'])
                for s in environment['services']])
            if environment['services']:
                with store.local() as db:
                    result['environment']['events'] = [dict(service=e['service'], action=e['action'], ok=bool(e['ok']),
                                                              at=local_time(e['at']), operator=e['operator'])
                                                       for e in db.execute('SELECT * FROM service_events WHERE checkout=? ORDER BY id DESC LIMIT 10',
                                                                           (context.checkout.id,))]
            # 环境当前由哪个分支上的哪些运行与身份在用、谁在等（页面只写分支名）。
            if hasattr(app, 'gate'):
                result['environment'].update(app.gate.snapshot())
        if store.shared:
            result['product']['database'] = f"{store.shared['host']}:{store.shared['port']}/{store.shared['dbname']}"
    return result


def guard_index_view(problem, *, local):
    """守护索引不合格时的说明；内网不带本机路径。"""
    if problem is None:
        return None
    return dict(problem=problem['problem'], path=problem['path'] if local else None)


def evidence_items(db, store, result_id, machine, names, availability):
    """结果的证据：本机有文件的直接读取；在别的机器上的，从产出机器的看板读取，读不到写明在哪台机器上。"""
    from . import peers
    items = []
    for row in db.execute('SELECT name, sha256 FROM result_evidence WHERE result=? ORDER BY ordinal', (result_id,)):
        item = dict(name=row['name'], sha256=row['sha256'], type=content_type(row['name']),
                    url=f"/evidence/{row['sha256']}/{quote(row['name'])}")
        if not store.has_evidence(row['sha256']):
            if machine not in availability:
                availability[machine] = bool(peers.reachable(db, machine))
            item['machine'] = names.get(machine, machine)
            item['remote'] = True
            if not availability[machine]:
                item['available'] = False
                item['where'] = f"证据在 {item['machine']} 的机器上"
        items.append(item)
    return items


def history_entry(db, store, book, row, *, local, stopped=None, project=None, availability=None):
    availability = {} if availability is None else availability
    viewer = book.viewer
    item = dict(id=row['id'], kind=row['kind'], status=row['status'], executed_at=local_time(row['executed_at']),
                actual=row['actual'], finding=row['finding'], note=row['note'], defect=row['defect'],
                cause=row['cause'] if row['kind'] == 'agent' else None,
                suspect_defect=row['kind'] == 'agent' and bool(row['suspect_defect']),
                machine=book.machine_name(row['machine']), branch=status.branch_label(row['branch']), checkout=row['checkout'],
                environment=row.get('environment'), here=row['machine'] == viewer.machine)
    if row['kind'] == 'manual':
        item.update(label='人工复测' + status.MANUAL[row['status']], marked_by=row['marked_by'] or '未署名')
    else:
        label = status.LABELS.get(row['status'], row['status'])
        if row['reused_from']:
            label += '（沿用早先结果的证据，未实际执行）'
        work = book.works.get(row['work']) or {}
        item.update(label=label, independence=INDEPENDENCE.get(row['independence'], '独立性未声明'), run=work.get('local_id'),
                    submitted_by=work.get('submitted_by'), implemented_by=row['implemented_by'])
        names_ = ((stopped or {}).get(row['work']) or {}).get(row['scenario'], [])
        if names_ and project is not None:
            from .envs import stopped_labels
            item['stopped_services'] = stopped_labels(project, names_)
        item['launch'] = work.get('launch') if item['here'] else None
        if local:
            item.update(executor=row['executor'], implementer=row['implementer'])
        else:
            item['executor_label'] = 'Agent 会话'
    item['evidence'] = evidence_items(db, store, row['id'], row['machine'], book.names, availability)
    return item


def detail(app, request):
    context = read_context(app, request)
    key = request.query.get('key', '')
    found, derived = scene_board(context, active_filters(request))
    if key not in found['scenarios']:
        reject(404, 'scenario-not-found', 'key', f'场景不存在：{key}')
    scene, info = found['scenarios'][key], derived['items'][key]
    book = derived['book']
    from .envs import stopped_during
    rows = book.history(scene)
    availability = {}
    with app.store.records() as db:
        stopped = stopped_during(db, [row['work'] for row in rows])
        history = [dict(history_entry(db, app.store, book, row, local=request.local, stopped=stopped, project=app.project,
                                      availability=availability),
                        current=row['fingerprint'] == scene['fingerprint'])
                   for row in rows]
    skipped = book.not_executed(scene)
    elsewhere = [dict(item, at=local_time(item['at']) if item['at'] else None, branch=status.branch_label(item['branch']))
                 for item in book.elsewhere(scene)]
    latest = next((h for h in history if h['current'] and h['kind'] == 'agent'), None)
    fields = {name: scene.get(name, []) for name in (*scenarios.CONTENT_FIELDS, 'refs', 'evidence_hints')}
    release, leftover = release_view(info)
    result = dict(ok=True, key=key, local=request.local, checkout=context.checkout.name, branch=book.viewer.branch,
                  filters=derived['filters'], branches=derived['branches'], environments=derived['environments'],
                  disposition=info['disposition'], other_dispositions=book.other_dispositions(key),
                  held=[item for item in derived['held'] if item['key'] == key],
                  scene=dict(id=scene['id'], file=scene['file'], node=scene['node'], node_title=scene['node_title'],
                             title=scene['title'], actor=scene['actor'], priority=scene['priority'], verify=scene['verify'],
                             polarity=scene['polarity'], negative_type=scene.get('negative_type'), draft=scene.get('status') == 'draft',
                             fingerprint=scene['fingerprint'], **fields),
                  state=dict(state=info['state'], label=info['label'], reason=info['reason'], distill=info['distill'],
                             review=info['review'], guard=info['guard'], release=release, leftover=leftover,
                             branch=status.branch_label(info['branch']) if info.get('at') else None,
                             environment=info['environment'] if info.get('at') else None,
                             at=local_time(info['at']) if info.get('at') else None),
                  latest=latest, history=history, annotations=[],
                  # 最近一次未执行（谁、什么时候、缺什么）：不是结果，不改变状态，也不进历史。
                  not_executed=dict(skipped, at=local_time(skipped['at'])) if skipped else None,
                  # 其他机器（及本机其他检出）上的情况：受阻、跳过与未执行，不改变本看板的状态。
                  elsewhere=elsewhere,
                  # 别处（别的机器或检出）也在改这条场景、内容与这里不同：谁在哪个分支改的；各版内容由 /api/inflight 给出。
                  inflight_elsewhere=inflight_people(info['inflight_elsewhere']))
    if scene.get('status') == 'draft':
        from . import authoring, review
        targets = {key, *review.refs(scene)}
        with app.store.records() as db:
            result['annotations'] = [note_entry(row) for row in db.execute(
                'SELECT * FROM annotations WHERE product=? ORDER BY id', (app.store.product,)) if row['target'] in targets]
        result['rules'] = authoring.rule_texts(context, review.refs(scene))
    return result


def note_entry(note):
    return dict(id=note['id'], target=note['target'], text=note['text'], author=note['author'], status=note['status'],
                note=note['note'], created_at=local_time(note['created_at']),
                resolved_at=local_time(note['resolved_at']) if note['resolved_at'] else None)


def recent(app):
    app.reload()
    return checkout_store.recent(app.store, app.project)


def read_context(app, request):
    if hasattr(request, 'context'):
        return request.context
    checkouts = recent(app)
    _, name, _ = selected(app, request, checkouts)
    return Context(app.project, app.store, next(c for c in checkouts if c.name == name))


def selected(app, request, checkouts):
    cookie = SimpleCookie()
    try:
        cookie.load(request.headers.get('Cookie', ''))
    except CookieError:
        pass
    key = 'iteration-' + app.project.name.encode().hex()
    names = {c.name for c in checkouts}
    requested = request.query.get('checkout')
    last = unquote(cookie[key].value) if key in cookie else None
    current = next(name for name in (requested, last, checkouts[0].name) if name in names)
    return key, current, bool(requested and requested not in names)


def board_page(path, access='lan'):
    from . import pages

    def decorate(handler):
        @route('GET', r'/p/([^/]+)' + path, access)
        def show(app, request):
            if request.arg(1) != app.project.name:
                reject(404, 'project-not-found', 'project', '项目不存在')
            checkouts = recent(app)
            key, current, missing = selected(app, request, checkouts)
            redirect = path in pages.ITERATION and not request.query.get('checkout')
            request.query['checkout'] = current
            if redirect:
                response = Response(302, b'', 'text/plain', [('Location', request.path + '?' + urlencode(request.query))])
            else:
                request.context = Context(app.project, app.store, next(c for c in checkouts if c.name == current))
                request.frame = dict(current=current, missing=missing, cached=app.iterations, query=request.query,
                                     branches={c.name: status.branch_label(checkout_store.branch_of(app.project, c)) for c in checkouts})
                response = handler(app, request)
            response.headers.append(('Set-Cookie', f'{key}={quote(current, safe="")}; Path=/; SameSite=Lax; Max-Age=31536000'))
            return response
        return show
    return decorate


@route('GET', '/', 'lan')
def home(app, request):
    query = urlencode(request.query)
    location = '/p/' + quote(app.project.name) + ('?' + query if query else '')
    return Response(302, b'', 'text/plain', [('Location', location)])


@board_page('')
def home_page(app, request):
    from . import pages, overview
    data = overview.home(request.context)
    return html_response(pages.home(app.project.name, data, local=request.local, frame=request.frame, operator=operator_for(request)))


@route('GET', '/api/home', 'lan')
def home_api(app, request):
    from . import overview
    return json_response(overview.home(read_context(app, request)))


@route('GET', '/api/iterations', 'lan')
def iterations_api(app, request):
    from . import overview
    data = overview.iterations([Context(app.project, app.store, c) for c in recent(app)])
    app.iterations = data
    return json_response(data)


@route('POST', '/api/choice/seen', 'lan')
def choice_seen(app, request):
    from . import choices
    return json_response(choices.seen(app.store, request.json_field('ids'), signer_for(request)))


@route('POST', '/api/choice/check', 'local')
def choice_check(app, request):
    context = context_for(app, request.json_field('checkout'))
    return json_response(dict(ok=True, **app.launcher.advance(context.checkout, retry_rules=True)))


@route('POST', '/api/choice/answer', 'lan')
def choice_answer(app, request):
    from . import choices
    return json_response(choices.answer(app.store, request.json_field('answers'), signer_for(request), 'board'))


@board_page('/scenes')
def workbench(app, request):
    from .pages import workbench as page
    return html_response(page(app.project.name, local=request.local, frame=request.frame, operator=operator_for(request)))


@board_page('/settings', 'local')
def settings_page(app, request):
    from .pages import settings as page
    return html_response(page(app.project.name, frame=request.frame, operator=operator_for(request)))


@route('GET', '/api/board', 'lan')
def board_api(app, request):
    return json_response(board(app, request))


@route('GET', '/api/scenario', 'lan')
def scenario_api(app, request):
    return json_response(detail(app, request))


INLINE_EVIDENCE = {'image/png', 'image/jpeg', 'image/gif', 'image/webp', 'text/plain', 'text/markdown', 'text/csv',
                   'application/json', 'application/x-ndjson', 'application/yaml'}


@route('GET', r'/evidence/([0-9a-f]{64})/([^/]+)', 'lan')
def evidence(app, request):
    """证据：本机有文件时直接读取；在别的机器上的，从产出机器的看板读取并核对 sha256（不在本机保存）。"""
    from . import peers
    sha, name = request.arg(1), request.arg(2)
    store = app.store
    with store.records() as db:
        machines = peers.producers(db, store.product, sha)
        if not machines:
            reject(404, 'evidence-not-found', 'evidence', '证据不存在')
        if store.has_evidence(sha):
            raw = store.read_evidence(sha)
        else:
            raw = peers.fetch(db, sha, [m for m in machines if m != store.machine['id']])
            if raw is None:
                names = {row['id']: row['name'] for row in db.execute('SELECT id, name FROM machines')}
                where = '、'.join(names.get(m, m) for m in machines)
                reject(404, 'evidence-elsewhere', 'evidence', f'证据在 {where} 的机器上（那台看板没开、没加 --lan 或地址已失效）')
    kind = content_type(name)
    # 只有图片、视频与不会执行的文本在页面里直接打开；HTML、SVG、XML 等可能带脚本的一律下载，
    # 所有证据响应都在沙箱里：别人的证据不能以看板页面的权限运行脚本。
    inline = kind in INLINE_EVIDENCE or kind.startswith('video/')
    if not inline:
        kind = 'application/octet-stream'
    headers = [('Content-Disposition', ('inline' if inline else 'attachment') + "; filename*=UTF-8''" + quote(name)),
               ('Content-Security-Policy', 'sandbox; default-src \'none\'; img-src \'self\'; media-src \'self\'')]
    if kind.startswith('video/'):
        code, body, extra = video_response(raw, request.headers.get('Range'))
        return Response(code, body, kind, headers + extra)
    return Response(200, raw, kind, headers)


@route('POST', '/api/mark', 'lan')
def mark_api(app, request):
    from . import config, runs
    context = context_for(app, request.json_field('checkout'))
    by = request.json_field('by')
    if request.local and not (isinstance(by, str) and by.strip()):
        by = config.operator()
    # 复核的是页面上看到的那条 Agent 结果：页面带上它的编号（没有 Agent 结果时为 null）与场景指纹，服务端核对后配对。
    body = request.body if isinstance(request.body, dict) else {}
    fingerprint, result = body.get('fingerprint'), body.get('result')
    if not isinstance(fingerprint, str) or not fingerprint:
        reject(422, 'mark-invalid', 'fingerprint', '须带页面上的场景指纹')
    if 'result' not in body or not (result is None or (isinstance(result, int) and not isinstance(result, bool))):
        reject(422, 'mark-invalid', 'result', '须带复核的 Agent 结果编号，页面上没有 Agent 结果时为 null')
    # 环境：不给时取所复核的 Agent 结果的环境；给 null 或空文字时不记环境；给名称时须是可选的环境之一。
    options = dict(environment=body['environment']) if 'environment' in body else {}
    return json_response(runs.mark(context, request.json_field('scenario') or '', request.json_field('verdict'),
                                   by=by, defect=request.json_field('defect'), note=request.json_field('note'),
                                   reviewed=(fingerprint, result), **options))


@route('POST', '/api/launch', 'local')
def launch_api(app, request):
    context = context_for(app, request.json_field('checkout'))
    key = request.json_field('scenario')
    if not isinstance(key, str) or not key:
        reject(422, 'scenario-required', 'scenario', '须给出场景')
    from . import config
    return json_response(dict(ok=True, launch=app.launcher.start(
        context.checkout, 'run', [key], requested_by=(config.operator() or '本机') + '（工作台）',
        environment=request.json_field('environment'))))


@route('POST', '/api/disposition/set', 'local')
def disposition_set_api(app, request):
    context = context_for(app, request.query.get('checkout'))
    return json_response(dispositions.change(context, request.json_field('keys'), kind=request.json_field('kind'),
                                             reason=request.json_field('reason')))


@route('POST', '/api/disposition/clear', 'local')
def disposition_clear_api(app, request):
    context = context_for(app, request.query.get('checkout'))
    return json_response(dispositions.change(context, request.json_field('keys'), clear=True))


RUNS_PAGE = 20


def run_detail(app, db, row, *, local):
    """一次运行或沉淀的详情：范围、进度（已裁决、进行中、尚未裁决）、登记与未执行；本机另有会话、操作者与服务停启。"""
    from . import progress
    item = dict(id=row['id'], kind=row['kind'], status=row['status'], launch=row['launch'],
                started_at=local_time(row['created_at']), ended_at=local_time(row['ended_at']) if row['ended_at'] else None,
                scope=json.loads(row['scope'])[1:] if row['kind'] == 'draft' else [s['scenario'] for s in json.loads(row['scope'])])
    summary = json.loads(row['result']) if row['result'] else {}
    if row['kind'] == 'draft' and json.loads(row['scope'])[0] == 'guide':
        item['kind'] = 'guide'
    if row['kind'] == 'draft' and json.loads(row['scope'])[0] == 'check-guide':
        item['guide_check'] = True
        if 'problems' in summary:
            item['findings'] = {k: summary[k] for k in ('checked', 'problems', 'missing')}
    if row['kind'] == 'draft' and json.loads(row['scope'])[0] == 'check-sources':
        item['step'] = 'checking-rules'
        if 'checked' in summary:
            item['findings'] = {k: len(summary[k]) for k in ('checked', 'annotations', 'choices', 'stale')}
    if row['kind'] == 'draft' and 'gaps' in summary:
        item['findings'] = {k: summary[k] for k in ('gaps', 'titles', 'unspecified')}
    if row['kind'] == 'run':
        item['environment'] = summary.get('environment')
        work = dict(row)
        data = progress.observe(app.store, work)
        item.update(progress.view(work, local=local, data=data), unadjudicated=progress.unadjudicated(work, data))
        for entry in item['progress']['in_progress']:
            entry['started_at'] = local_time(entry['started_at'])
    item['recorded'] = len(summary.get('recorded', []))
    item['voided'] = summary.get('voided', [])
    item['not_executed'] = [n['scenario'] for n in summary.get('not_executed', [])]
    if local:
        item.update(session=row['session'], operator=row['operator'])
        item['service_events'] = [dict(service=e['service'], action=e['action'], ok=bool(e['ok']), operator=e['operator'],
                                       at=local_time(e['at']), note=e['note'], scenarios=json.loads(e['scenarios']))
                                  for e in db.execute('SELECT * FROM service_events WHERE work=? ORDER BY id', (row['id'],))]
    else:
        item['executor_label'] = 'Agent 会话'
    return item


def launch_detail(app, db, row, *, local):
    """一次无头会话启动的详情：启动状态、各次会话（时间按本机时区）、问题与日志末尾，加上它产生的每个运行的详情。"""
    from .launcher import state
    item, runs = state(db, row, local=local, store=app.store)
    for key in ('started_at', 'ended_at'):
        if item.get(key):
            item[key] = local_time(item[key])
    for attempt in item.get('attempts', []):
        for key in ('started_at', 'ended_at', 'retry_at'):
            if attempt.get(key):
                attempt[key] = local_time(attempt[key])
    item['runs'] = [run_detail(app, db, run, local=local) for run in runs]
    return item


def run_counts(runs):
    """各运行的裁决计数之和，列表上一行写得下的结果。"""
    total = dict(adjudicated=0, total=0, in_progress=0, unadjudicated=0, recorded=0, not_executed=0, voided=0)
    counts = {}
    for run in runs:
        for state, number in (run.get('progress') or {}).get('counts', {}).items():
            counts[state] = counts.get(state, 0) + number
        total['adjudicated'] += (run.get('progress') or {}).get('adjudicated', 0)
        total['total'] += (run.get('progress') or {}).get('total', 0)
        total['in_progress'] += len((run.get('progress') or {}).get('in_progress', []))
        total['unadjudicated'] += len(run.get('unadjudicated') or [])
        total['recorded'] += run['recorded']
        total['not_executed'] += len(run['not_executed'])
        total['voided'] += len(run['voided'])
    return dict(total, counts=counts)


# 会话直接准备的核对也进运行记录，编写工作不在这里显示。
VISIBLE_WORK = "(kind IN ('run', 'distill') OR (kind='draft' AND json_extract(scope,'$[0]') IN ('check','check-guide','check-sources','guide')))"


@route('GET', '/api/runs', 'lan')
def runs_api(app, request):
    """运行记录：每行一次执行（一次无头会话启动连同它产生的运行，或会话自己准备的一次运行），新到旧每页 20 条。
    before 是上一页最后一行的开始时间；还有更早的记录时返回 next。各次会话、日志、尚未裁决的场景与服务停启经 /api/runs/detail 取。"""
    context = read_context(app, request)
    before = request.query.get('before') or None
    clause = ' AND {column} < ?' if before else ''
    sql = ("SELECT 'launch' AS type, id, started_at AS at FROM launches WHERE checkout=?" + clause.format(column='started_at')
           + " UNION ALL SELECT 'run' AS type, id, created_at AS at FROM local_work WHERE checkout=? AND " + VISIBLE_WORK
           + " AND launch IS NULL" + clause.format(column='created_at') + ' ORDER BY at DESC, id DESC LIMIT ?')
    params = (context.checkout.id, *([before] if before else []), context.checkout.id, *([before] if before else []), RUNS_PAGE + 1)
    items = []
    with app.store.local() as db:
        rows = [dict(row) for row in db.execute(sql, params)]
        for entry in rows[:RUNS_PAGE]:
            if entry['type'] == 'launch':
                row = db.execute('SELECT * FROM launches WHERE id=?', (entry['id'],)).fetchone()
                detail = launch_detail(app, db, row, local=request.local)
                item = dict(type='launch', id=detail['id'], kind=detail['kind'], agent=detail['agent'], environment=detail.get('environment'),
                            status=detail['status'], exit_code=detail.get('exit_code'), unsubmitted=bool(detail.get('unsubmitted')),
                            problem=detail.get('problem'), started_at=detail['started_at'], ended_at=detail.get('ended_at'),
                            requested_by=detail['requested_by'], scenarios=len(detail['scope']),
                            sessions=len(detail.get('attempts') or []), runs=[dict(id=r['id'], status=r['status']) for r in detail['runs']],
                            **run_counts(detail['runs']))
                if item['kind'] == 'check' or detail.get('guide_check'):
                    item['sops'] = item.pop('scenarios')
                    item['rules'] = len({ref for run in detail['runs'] for ref in run['scope']})
                    results = [run['findings'] for run in detail['runs'] if 'findings' in run]
                    item['guide_check'] = detail['guide_check']
                    item['step'] = detail.get('step')
                    if results:
                        item['findings'] = {k: sum(result.get(k, 0) for result in results) for k in results[-1]}
            else:
                row = db.execute('SELECT * FROM local_work WHERE id=?', (entry['id'],)).fetchone()
                detail = run_detail(app, db, dict(row), local=request.local)
                item = dict(type='run', id=detail['id'], kind=detail['kind'], environment=detail.get('environment'), status=detail['status'],
                            started_at=detail['started_at'], ended_at=detail['ended_at'], scenarios=len(detail['scope']),
                            requested_by=detail.get('operator'), **run_counts([detail]))
                if detail['kind'] == 'draft':
                    item.update(kind='check', step=detail.get('step'), guide_check=detail.get('guide_check'), findings=detail.get('findings'),
                                sops=len({r.split('#')[0] for r in detail['scope']}), rules=len(detail['scope']))
            item['at'] = entry['at']
            items.append(item)
    return json_response(dict(ok=True, local=request.local, checkout=context.checkout.name,
                              items=items, next=rows[RUNS_PAGE - 1]['at'] if len(rows) > RUNS_PAGE else None))


@route('GET', '/api/runs/detail', 'lan')
def runs_detail_api(app, request):
    """运行记录一行点开时的详情：type=launch 是一次无头会话启动（连同它的运行），type=run 是会话自己准备的运行。"""
    number = request.query.get('id', '')
    kind = request.query.get('type')
    if not number.isdigit() or kind not in ('launch', 'run'):
        reject(422, 'invalid-arguments', 'id', '须给出 type=launch|run 与编号')
    with app.store.local() as db:
        if kind == 'launch':
            row = db.execute('SELECT * FROM launches WHERE id=?', (int(number),)).fetchone()
            if row is None:
                reject(404, 'launch-not-found', 'launch', '启动不存在')
            return json_response(dict(ok=True, type=kind, item=launch_detail(app, db, row, local=request.local)))
        row = db.execute("SELECT * FROM local_work WHERE id=? AND " + VISIBLE_WORK, (int(number),)).fetchone()
        if row is None:
            reject(404, 'run-not-found', 'run', f'运行不存在：#{number}')
        return json_response(dict(ok=True, type=kind, item=run_detail(app, db, dict(row), local=request.local)))


@route('GET', r'/api/launches/([0-9]+)/log', 'local')
def launch_log(app, request):
    with app.store.local() as db:
        row = db.execute('SELECT log FROM launches WHERE id=?', (int(request.arg(1)),)).fetchone()
    if row is None or not row['log']:
        reject(404, 'launch-not-found', 'launch', '启动不存在')
    from pathlib import Path
    path = Path(row['log'])
    raw = path.read_bytes()[-512 * 1024:] if path.is_file() else b''
    return Response(200, raw, 'text/plain; charset=utf-8')


@board_page('/runs')
def runs_page(app, request):
    from .pages import runs as page
    return html_response(page(app.project.name, local=request.local, frame=request.frame, operator=operator_for(request)))


@board_page('/report')
def report_page(app, request):
    from . import reports
    from .pages import report as page
    context = request.context
    active = active_filters(request)
    file = request.query.get('file') or None
    scope = request.query.get('scope') or 'current'
    try:
        scenes, derived = reports.collect(context, file=file, active=active, scope=scope)
    except ValueError as error:
        reject(404, 'scenario-file-not-found', 'file', str(error))
    markdown = reports.render(context, scenes, derived, file=file, local=request.local)
    branch = checkout_store.branch_of(app.project, context.checkout)
    if request.query.get('download'):
        # 下载的文件名也只用分支名。
        report_name = (branch or '无分支').replace('/', '-')
        return Response(200, markdown.encode(), 'text/markdown; charset=utf-8',
                        [('Content-Disposition', f"attachment; filename*=UTF-8''{quote(report_name)}-report.md")])
    with app.store.records() as db:
        branches = sorted(row['branch'] for row in db.execute(
            'SELECT DISTINCT branch FROM results WHERE product=? AND branch IS NOT NULL', (app.store.product,)))
        recorded = sorted(row['environment'] for row in db.execute(
            'SELECT DISTINCT environment FROM results WHERE product=? AND environment IS NOT NULL', (app.store.product,)))
        from . import releases
        shipped = releases.load(db, app.store.product).listing()
    environments = list(app.project.environments) + [name for name in recorded if name not in app.project.environments]
    return html_response(page(app.project.name, context.checkout.name, markdown, set(scenes), local=request.local,
                              branch=branch,
                              frame=request.frame, operator=operator_for(request), file=file, active=active, branches=branches,
                              environments=environments, scope=scope, releases=shipped))


@board_page('/releases')
def releases_page(app, request):
    """上线记录：每次上线的名称、时间、分支、场景数，上线时各状态的条数与现在的差别。内网只能查看，登记与删除只在本机。"""
    from . import releases
    from .pages import releases as page
    context = request.context
    with app.store.records() as db:
        listing = releases.load(db, app.store.product).listing()
    directory = context.checkout.scenarios_dir(app.project, readable=True)
    found = scenarios.scan(directory, set(app.project.entries)) if directory else dict(files={}, scenarios={})
    items = [dict(item, at=local_time(item['at']), detail=releases.summary(context, item['id'], found=found)) for item in listing]
    pending = releases.pending_choices(context) if request.local else {}
    return html_response(page(app.project.name, context.checkout.name, items, pending=pending, local=request.local,
                              frame=request.frame, operator=operator_for(request),
                              branch=checkout_store.branch_of(app.project, context.checkout)))


@route('GET', '/api/release/pending', 'local')
def release_pending(app, request):
    from . import releases
    context = context_for(app, request.query.get('checkout'))
    ref = request.query.get('ref')
    rules = releases._at_ref(context, ref)[2] if ref else None
    return json_response(dict(ok=True, pending=releases.pending_choices(context, request.query.get('branch'), rules)))


@route('GET', '/api/release', 'lan')
def release_api(app, request):
    """一次上线的记录；给 scenario 时带那条场景上线时的那一版内容。"""
    from . import releases
    context = read_context(app, request)
    number = request.query.get('id', '')
    if not number.isdigit():
        reject(422, 'release-invalid', 'id', '须给出上线编号')
    return json_response(releases.show(context, int(number), scenario=request.query.get('scenario') or None))


@route('POST', '/api/release/add', 'local')
def release_add_api(app, request):
    from . import releases
    context = context_for(app, request.json_field('checkout'))
    return json_response(releases.add(context, request.json_field('name'), note=request.json_field('note') or None,
                                      human_accepted=request.json_field('human_accepted') is True,
                                      branch=request.json_field('branch') or None, ref=request.json_field('ref') or None))


@route('POST', '/api/release/remove', 'local')
def release_remove_api(app, request):
    from . import releases
    context = context_for(app, request.json_field('checkout'))
    release = request.json_field('id')
    if type(release) is not int:
        reject(422, 'release-invalid', 'id', '须给出上线编号')
    return json_response(releases.remove(context, release))


@board_page('/attention')
def attention_page(app, request):
    from . import ledger
    from .pages import attention as page
    context = request.context
    directory = context.checkout.scenarios_dir(app.project, readable=True)
    found = scenarios.scan(directory, set(app.project.entries)) if directory else dict(files={}, scenarios={})
    scenes = found['scenarios']
    ledger.close_moot_holds(app.store, context.checkout.name, scenes if directory and not scenarios.invalid_files(found) else None)
    from . import notes
    with app.store.records() as db:
        items = ledger.open_attention(db, app.store, local=request.local, checkout=context.checkout.name, scenes=scenes)
        waiting = notes.awaiting(db, app.store)
    items = [dict(item, created_at=local_time(item['created_at'])) for item in items]
    return html_response(page(app.project.name, context.checkout.name, items, local=request.local, frame=request.frame, operator=operator_for(request),
                              notes=waiting, branch=checkout_store.branch_of(app.project, context.checkout)))


@route('POST', '/api/attention/resolve', 'local')
def attention_resolve_api(app, request):
    """本机看板勾选一条或多条待人处理标为已处理；卡住的场景须写明怎么处理的。"""
    from . import config, ledger
    context = context_for(app, request.json_field('checkout'))
    ids = request.json_field('ids')
    if not isinstance(ids, list):
        reject(422, 'attention-invalid', 'ids', '须给出待人处理编号')
    note = request.json_field('note')
    return json_response(ledger.attention_resolve_many(app.store, ids, by=config.require_operator(),
                                                       note=note if isinstance(note, str) else None, checkout=context.checkout))


@board_page('/notes')
def notes_page(app, request):
    """产品备注：等人处理的（不符报告、运行提出未经人确认）排在前面；本机可以确认、改写、删除，内网只读。"""
    from . import notes
    from .pages import notes as page
    app.reload()
    items = notes.listing(app.store)
    with app.store.records() as db:
        chars = notes.product_chars(db, app.store)
    return html_response(page(app.project.name, items, chars=chars, limit=notes.PRODUCT_LIMIT, days=notes.PROPOSAL_DAYS,
                              local=request.local, frame=request.frame, operator=operator_for(request)))


def note_change(app, request, **options):
    from . import config, notes
    note_id = request.json_field('id')
    if not isinstance(note_id, int) or isinstance(note_id, bool):
        reject(422, 'invalid-arguments', 'id', '须给出备注编号')
    return json_response(notes.change(app.store, note_id, by=config.require_operator(), **options))


@route('POST', '/api/note/confirm', 'local')
def note_confirm_api(app, request):
    return note_change(app, request)


@route('POST', '/api/note/edit', 'local')
def note_edit_api(app, request):
    text = request.json_field('text')
    if not isinstance(text, str):
        reject(422, 'invalid-arguments', 'text', '须给出改写后的备注')
    return note_change(app, request, text=text)


@route('POST', '/api/note/remove', 'local')
def note_remove_api(app, request):
    return note_change(app, request, remove=True)


def attach(app):
    pass


# ---- 收件箱、答复、场景批注、SOP 原文 ----

@board_page('/inbox')
def inbox_page(app, request):
    from . import authoring
    from .pages import inbox as page
    with app.store.records() as db:
        # 收件箱列出全部条目（待合并在前），同一产品各台机器看到的是同一份。
        items = authoring.inbox_rows(db, app.store.product)
    items = [i for i in items if i['status'] == 'pending'] + [i for i in reversed(items) if i['status'] != 'pending'][:20]
    return html_response(page(app.project.name, items, local=request.local, frame=request.frame, operator=operator_for(request)))


@route('POST', '/api/inbox', 'lan')
def inbox_api(app, request):
    from . import authoring
    by = request.json_field('by')
    if not isinstance(by, str) or not by.strip() or len(by) > 64:
        reject(422, 'uploader-required', 'by', '请填写上传人姓名')
    return json_response(authoring.inbox_add(app.store, request.json_field('kind') or 'cases', request.json_field('filename'),
                                             request.json_field('content'), by=by.strip()))


@route('POST', '/api/annotate', 'lan')
def annotate_api(app, request):
    from . import drafts
    context = context_for(app, request.json_field('checkout'))
    return json_response(drafts.annotate(context, request.json_field('target'), request.json_field('text'), signer_for(request),
                                         at=request.json_field('at'), guide=request.json_field('guide')))


@route('GET', '/api/annotations', 'lan')
def annotations_api(app, request):
    from . import review
    context = context_for(app, request.query.get('checkout'))
    items = review.annotations(review.read(context), include_resolved=True)
    target = request.query.get('target')
    return json_response(dict(ok=True, annotations=[a for a in items if target is None or a['target'] == target]))


def signer_for(request):
    """内网须署名；本机不填时以本机操作者署名。"""
    from . import config
    by = request.json_field('by')
    if request.local and not (isinstance(by, str) and by.strip()):
        by = config.operator()
    return by


def guide_data(app, request):
    from . import review
    context = read_context(app, request)
    result = review.show(context, local=request.local)
    result['selected'] = request.query.get('sop')
    return result


@board_page('/guides')
def guides_page(app, request):
    from . import pages
    return html_response(pages.guides(app.project.name, guide_data(app, request), local=request.local, frame=request.frame, operator=operator_for(request)))


@route('GET', '/api/guides', 'lan')
def guides_api(app, request):
    return json_response(guide_data(app, request))


@route('POST', '/api/check', 'local')
def check_api(app, request):
    context = context_for(app, request.json_field('checkout'))
    sop = request.json_field('sop')
    if not isinstance(sop, str) or not sop:
        reject(422, 'sop-invalid', 'sop', '请指定 SOP 文件')
    return json_response(dict(ok=True, **app.launcher.advance(context.checkout, sop)))


@board_page('/sop')
def sop_page(app, request):
    from .pages import sop as page
    return html_response(page(app.project.name, local=request.local, frame=request.frame, operator=operator_for(request)))


@route('GET', '/api/sop', 'lan')
def sop_api(app, request):
    """场景目录下的 Markdown（业务 SOP 与待确认问题），按 1～3 级标题分节渲染，供左树右文展示。"""
    from . import authoring
    from .sop_markdown import sections
    from . import sop_rules
    context = read_context(app, request)
    directory = context.checkout.scenarios_dir(app.project, readable=True)
    changes = scene_board(context)[1]['inflight'] if directory else None
    with context.store.records() as db:
        doubted = doubts.pending_by_rule(db, context.store.product)
    prompts = sources.prompts(context, local=request.local)
    documents = []
    for path in authoring.sop_files(context):
        try:
            raw = path.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError) as error:
            documents.append(dict(name=path.name, problem=f'无法读取：{error}', sections=[]))
            continue
        parts = sections(raw, path.name)
        # 这份 SOP 的资料提示：资料变了、资料还没写上、另有改动、只在本机，以及没有取到最新一版或没有比较；涉及的规则各写一句。
        mine, about = sources.narrow(prompts, {path.name}, everything=True), {}
        for item in mine['behind'] if mine else []:
            for rule in item['rules']:
                about.setdefault(rule['rule'], []).append('资料里找不到它引用的原文' if rule['missing'] else '这条规则改了口径，资料还没写上')
        for item in mine['changed'] if mine else []:
            for rule in item['rules']:
                about.setdefault(rule['rule'], []).append('它用到的资料有新的一版' if item['blind'] else '它引用的资料原文改了')
        inside = False
        for part in parts:
            # 规则小节只在「业务规则」一节里（同 sop_rules.rules_in）：别的章节按规则编号起的小标题不是规则。
            if part['level'] <= 2:
                inside = part['level'] == 2 and part['title'] == sop_rules.SECTION
            # 规则小节：别处也在改这条规则、内容与这里不同时标出来。
            rule = sop_rules.RULE.match(part['title']) if inside and part['level'] == 3 else None
            people = changes.flags('rule', sop_rules.reference(path.name, rule[1])) if rule and changes else []
            if people:
                part.update(rule=sop_rules.reference(path.name, rule[1]), inflight_elsewhere=inflight_people(people))
            # 规则小节：这条规则上还有没写回的口径存疑时标出来，改它之前先看人的决定。
            if rule and doubted.get(sop_rules.reference(path.name, rule[1])):
                part.update(rule=sop_rules.reference(path.name, rule[1]), doubts=doubted[sop_rules.reference(path.name, rule[1])])
            if rule and rule[1] in about:
                part.update(source_note='；'.join(dict.fromkeys(about[rule[1]])))
        # 只写了哪几份只在本机的，没有要处理的，左树不标。
        documents.append(dict(name=path.name, sections=parts, source_prompts=mine['text'] if mine else [], source_alert=bool(
            mine and any(mine[field] for field in ('changed', 'behind', 'others', 'elsewhere', 'note', 'unread')))))
    return json_response(dict(ok=True, checkout=context.checkout.name, documents=documents))


@route('GET', '/api/inflight', 'lan')
def inflight_api(app, request):
    """一条规则或场景的线上、本检出、别处各版内容；别处也在改时工作台与 SOP 页据此展开对方那版。"""
    from . import inflight
    context = read_context(app, request)
    result = inflight.show(context, request.query.get('target', ''))
    result['others'] = inflight_people(result['others'])
    return json_response(result)


# ---- 线上口径与口径存疑 ----
# 线上口径取自线上分支上的业务 SOP（online）；口径存疑谁都可以提，决定在看板页面上署名（内网可用），写回后的关闭只在本机。

def mcp_addresses(app, request):
    """团队成员的 agent 接入用的 MCP 地址：内网访问时就是正在用的这个地址；本机访问时列出看板登记的内网地址。"""
    if not request.local:
        return ['http://' + request.headers.get('Host', '') + '/mcp'] if request.headers.get('Host') else []
    return [address + '/mcp' for address in app.addresses]


@board_page('/rules')
def rules_page(app, request):
    from . import online
    from .errors import APIError
    from .pages import rules as page
    from .sop_markdown import render
    context = context_for(app, None)
    query, ref = (request.query.get('q') or '').strip(), (request.query.get('rule') or '').strip()
    catalog = results = detail = problem = None
    try:
        catalog = online.catalog(context, local=request.local)
        if query:
            results = online.search(context, query, limit=20, local=request.local)
        if ref:
            detail = online.show(context, ref, local=request.local)
            if detail.get('rule'):
                detail['rule']['html'] = render(detail['rule']['text'], ref)[0]
    except APIError as error:
        # 没有声明线上分支、读不到线上分支或规则不存在：页面写明原因，口径存疑照常可以看和处理。
        problem = '；'.join(item['problem'] for item in error.problems)
    listed = doubts.listing(context)
    return html_response(page(app.project.name, catalog=catalog, results=results, query=query, detail=detail, problem=problem,
                              doubts=listed['doubts'], counts=listed['counts'], addresses=mcp_addresses(app, request), lan=app.lan,
                              local=request.local, frame=request.frame, operator=operator_for(request)))


@route('GET', '/api/rules', 'lan')
def rules_api(app, request):
    """线上口径的目录；带 q 时按业务词搜索。"""
    from . import online
    context = context_for(app, None)
    if (request.query.get('q') or '').strip():
        limit = request.query.get('limit')
        if limit is not None and not (limit.isascii() and limit.isdigit() and len(limit) < 10):
            reject(422, 'invalid-arguments', 'limit', '须为正整数')
        return json_response(online.search(context, request.query['q'], limit=int(limit) if limit else None, local=request.local))
    return json_response(online.catalog(context, sop=request.query.get('sop'), local=request.local))


@route('POST', '/api/rules/refresh', 'lan')
def rules_refresh(app, request):
    """立刻重新读取线上分支（缺省每 5 分钟读取一次）；返回现在读到的出处。"""
    from . import online
    project = context_for(app, None).project
    online.refresh(project, force=True)
    snapshot, stamp = online.current(project, local=request.local)
    return json_response(dict(ok=True, source=online.source(project, snapshot, stamp, local=request.local)))


@route('GET', '/api/rule', 'lan')
def rule_api(app, request):
    """一条口径：线上原文与出处、变更经过、别的分支正在改成什么、验证它的场景与结论、还没写回的存疑。"""
    from . import online
    return json_response(online.show(context_for(app, None), request.query.get('ref', ''), local=request.local))


@route('GET', '/api/doubts', 'lan')
def doubts_api(app, request):
    """口径存疑；不带 state 时列还没写回的（同 doubt list）。"""
    state = request.query.get('state') or 'pending'
    return json_response(doubts.listing(context_for(app, None), state=None if state == 'all' else state, rule=request.query.get('rule') or None))


@route('POST', '/api/doubt', 'lan')
def doubt_raise_api(app, request):
    return json_response(doubts.raise_doubt(context_for(app, None), title=request.json_field('title'), text=request.json_field('text'),
                                            by=signer_for(request), via='board', rule=request.json_field('rule')))


@route('POST', '/api/doubt/decide', 'lan')
def doubt_decide_api(app, request):
    """人的决定，须署名（内网必填，本机缺省为操作者）。署名是自己填的，看板不核验身份。"""
    doubt = request.json_field('id')
    if type(doubt) is not int:
        reject(422, 'doubt-invalid', 'id', '须给出存疑编号')
    return json_response(doubts.decide(app.store, doubt, request.json_field('decision'), by=signer_for(request)))


@route('POST', '/api/doubt/close', 'local')
def doubt_close_api(app, request):
    """决定写回业务 SOP 之后在本机关闭；署名取本机操作者。"""
    from . import config
    ids = request.json_field('ids')
    if not isinstance(ids, list) or not all(type(item) is int for item in ids):
        reject(422, 'doubt-invalid', 'ids', '须给出存疑编号')
    note = request.json_field('note')
    return json_response(doubts.close(app.store, ids, by=config.require_operator(), note=note if isinstance(note, str) else None))
