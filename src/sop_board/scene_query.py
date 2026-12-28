"""按场景查找当前状态与历史（结论标出分支、环境与时间，可按分支、按环境筛选；列表可按范围只列本迭代或某次上线的）。"""
from . import scenarios, status
from .errors import reject


def summary(book, key, scene, info):
    rows = book.select((scene['id'], scene['fingerprint']))
    latest = next((row for row in rows if row['kind'] == 'agent'), None)
    # latest：决定当前状态的那条记录（可能是人工标注）的分支、环境与时间；latest_result 照旧是最近一条 Agent 结果。
    return dict(key=key, file=scene['file'], node=scene['node'], title=scene['title'], status=info['state'],
                latest=dict(branch=info['branch'], environment=info['environment'], at=info['at']) if info.get('at') else None,
                disposition=info['disposition'], release=release_of(info), leftover=info['leftover'], refs=scene.get('refs', []),
                inflight_elsewhere=info['inflight_elsewhere'],
                latest_result=dict(at=latest['executed_at'], independence=latest['independence'],
                                   environment=latest.get('environment')) if latest else None)


def release_of(info):
    """场景相对上线记录的位置：当前内容所在的上线（changed 为 False），或上一版所在的上线（changed 为 True，口径变更）；新增为 None。"""
    release = info['release']
    if release is None:
        return None
    item = dict(id=release['id'], name=release['name'], at=release['at'], changed=release['changed'], state=release['state'])
    if release['changed']:
        item['fingerprint'] = release['fingerprint']
    return item


def history(book, scene):
    entries = []
    for row in book.history(scene):
        kind = row['kind']
        executor = row['executor'] if kind == 'agent' else row.get('marked_by')
        item = dict(kind=kind, id=row['id'], at=row['executed_at'], status=row['status'],
                    independence=row['independence'] if kind == 'agent' else None,
                    executor=executor or None, branch=row['branch'], environment=row.get('environment'),
                    machine=book.machine_name(row['machine']),
                    fingerprint=row['fingerprint'], current=row['fingerprint'] == scene['fingerprint'],
                    finding=row.get('finding'), note=row.get('note'),
                    cause=row.get('cause') if kind == 'agent' else None,
                    suspect_defect=bool(row.get('suspect_defect')) if kind == 'agent' else False)
        entries.append((status.instant(row['executed_at']), row['seq'], item))
    entries.sort(key=lambda entry: entry[:2], reverse=True)
    return [entry[2] for entry in entries]


def show(context, key, found, derived):
    book = derived['book']
    scenarios.require_known(found, [key])
    try:
        key, = scenarios.resolve([key], found['scenarios'])
    except ValueError as error:
        reject(404, 'scenario-not-found', 'key', str(error))
    scene, info = found['scenarios'][key], derived['items'][key]
    item = summary(book, key, scene, info)
    item.update(reason=info['reason'],
                badges=dict(distill=info['distill'], review=info['review'], reservation=info['reservation']),
                guard=info['guard'],
                other_dispositions=book.other_dispositions(key),
                held=[item for item in derived['held'] if item['key'] == key])
    return dict(ok=True, online_warning=derived.get('online_warning'), checkout=context.checkout.name, branch=book.viewer.branch, filters=derived['filters'], scenario=item,
                history=history(book, scene))


def listing(context, found, derived, *, state=None, file=None, since=None, ref=None, text=None):
    book = derived['book']
    if file is not None:
        scenarios.require_files(found, {file})
    items = []
    for key, scene in sorted(found['scenarios'].items()):
        info = derived['items'][key]
        # 上线遗留单列：--status shipped 列它们，按别的状态查找时不含它们（与各状态的计数一致）。
        shown = 'shipped' if info['leftover'] and not info['disposition'] else info['state']
        if (state is not None and state != shown) or (file is not None and file != scene['file']):
            continue
        if ref is not None and ref not in scene.get('refs', []):
            continue
        if text is not None and not any(text in field.casefold() for field in
                                        (scene['title'], *scene['steps'], *scene['expected'])):
            continue
        if since is not None and not any(status.instant(row['executed_at']) >= since for row in book.history(scene)):
            continue
        items.append(summary(book, key, scene, info))
    return dict(ok=True, online_warning=derived.get('online_warning'), checkout=context.checkout.name, branch=book.viewer.branch, filters=derived['filters'],
                scope=derived['scope'], scenarios=items)
