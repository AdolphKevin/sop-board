"""检出的验收报告：只写结论。与看板使用同一套状态推导（当前内容上最新的结论，不分分支与环境，加本检出的非结论；
可按分支、按环境筛选，可按范围只写本迭代或某次上线的场景）。

正文先写概况，再逐条列出要关注的（失败、受阻、需求变更、跳过、误判、未执行、处置），每条写明结论出处（谁得出的、分支、
环境、时间）；待人工复核与待沉淀动辄几百条，只写条数，逐条到工作台用同名筛选看。不逐条列出全部场景：场景本身在工作台看。
上线遗留取自上线记录的快照（那次上线时没有通过的场景与当时的状态），不随之后的结果更新。不写执行历史、会话编号与证据文件：
证据在工作台的场景详情里看；`--zip` 另导出结论所引证据的原文，清单（名称、sha256、取不到的写明在哪台机器上）放在 zip 里。
报告不写产品快照与提交号，不含共享库的主机、端口与库名。"""
from zipfile import ZIP_DEFLATED, ZipFile

from . import dispositions, status
from .ledger import CAUSE_KINDS
from .redaction import redact
from .store import now
from .time_format import local_time


def _cell(value):
    return str(value or '').replace('|', '\\|').replace('\n', ' ')


def _when(value):
    """报告里的时间写到分钟；时区在报告开头写一次。"""
    return local_time(value)[:16] if value else '时间未记录'


def _ratio(item):
    if not item['denominator']:
        return '—'
    return f"{item['numerator']}/{item['denominator']}（{item['value']:.0%}）"


def _undecided(counts):
    return f"；未决：阻塞 {counts.get('blocked', 0)}，需求变更 {counts.get('changed', 0)}"


def release_lines(derived):
    """报告开头的范围与上线记录：有上线记录时写范围、最近一次上线与本迭代、已上线各多少条。"""
    if not derived['releases']:
        return []
    latest, spread = derived['releases'][0], derived['iteration']
    return [f"- 范围：{derived['scope']['label']}",
            f"- 上线记录 {len(derived['releases'])} 次，最近一次 #{latest['id']} {_cell(latest['name'])}（{_when(latest['at'])}"
            + ('，人工整体验收' if latest['human_accepted'] else '') + f"）：本迭代 {spread['new'] + spread['changed']} 条"
            f"（新增 {spread['new']}、口径变更 {spread['changed']}），已上线 {spread['shipped']} 条"]


def in_workbench(count, label):
    """条数多、逐条列出没人看的一类：只写条数，逐条到工作台用同名筛选看。"""
    return f"- 共 {count} 条，逐条在工作台左栏点「{label}」筛选查看。" if count else '- 无'


def _cause(row):
    if not row or row['kind'] != 'agent' or not row.get('cause'):
        return ''
    return f"；原因类别 {CAUSE_KINDS.get(row['cause'], row['cause'])}" + ('，疑似缺陷' if row.get('suspect_defect') else '')


def left_behind_section(context, derived, file):
    """「上线遗留」：一次上线时没有通过的场景与当时的状态，取自上线记录，之后的结果与改动不改这一节。
    范围是某次上线时取那一次，其余取最近一次；本迭代的报告不写。--file 按上线时所在的文件筛选。"""
    from . import releases
    scope = derived['scope']
    if scope['kind'] == 'current' or not derived['releases']:
        return []
    release = (next(r for r in derived['releases'] if r['id'] == scope['release']) if scope['kind'] == 'release'
               else derived['releases'][0])
    with context.store.records() as db:
        rows = [row for row in releases.left_behind(db, release['id']) if file is None or row['file'] == file]
    lines = [f"## 上线遗留（{len(rows)}）：上线 #{release['id']} {_cell(release['name'])}", '',
             f"上线记录里的快照：{_when(release['at'])} 由 {release['by']} 登记，分支 {status.branch_label(release['branch'])}"
             + ('，人工整体验收' if release['human_accepted'] else '') + '。下面是那次上线时没有通过的场景与当时的状态，'
             '之后的结果与改动不改这一节；现在的状态在工作台看，补验用 `sop-board run prepare --scope shipped`。'
             + ('更早的上线见上线记录页或 `sop-board release show <编号>`。' if len(derived['releases']) > 1 else ''), '']
    if not rows:
        return lines + ['- 无', '']
    for state in status.ORDER:
        group = [row for row in rows if row['state'] == state]
        if not group:
            continue
        lines += [f"### 上线时{status.LABELS.get(state, state)}（{len(group)}）", '']
        for row in group:
            kept = row['disposition']
            lines.append(f"- **{row['scenario']}** {_cell(row['title'])}" + (
                f"（上线时{dispositions.LABELS[kept['kind']]}：{_cell(kept['reason'])}）" if kept else ''))
        lines.append('')
    return lines


def collect(context, *, file=None, active=None, scope=None):
    """报告范围内的场景与推导结果。"""
    from .cli import scene_board
    found, derived = scene_board(context, active, scope)
    if file is not None and file not in found['files']:
        raise ValueError(f'场景文件不存在：{file}')
    scenes = {k: v for k, v in found['scenarios'].items() if file is None or v['file'] == file}
    return scenes, derived


def source_row(book, scene, info):
    """状态所取的那条记录（没有结论记录时为 None）。"""
    return next((row for row in book.select((scene['id'], scene['fingerprint'])) if row['id'] == info.get('result')), None)


def concluded_by(row):
    if row is None:
        return ''
    if row['kind'] == 'manual':
        return f"人工复测 {row['marked_by'] or '未署名'}"
    return f"Agent {status.INDEPENDENCE.get(row['independence'], '独立性未声明')}"


def origin(row, info):
    """结论出处：谁得出的、分支、环境、时间。"""
    if row is None:
        return ''
    return (f"{concluded_by(row)}，分支 {status.branch_label(info['branch'])}，环境 {status.environment_label(info['environment'])}，"
            f"{_when(info['at'])}")


def render(context, scenes, derived, *, file=None, local=True):
    project, store = context.project, context.store
    book = derived['book']
    items = derived['items']
    stats = status.statistics(book)
    held = {}
    for item in derived['held']:
        held.setdefault(item['key'], []).append(item)

    def skipped_text(scene):
        item = book.not_executed(scene)
        if not item:
            return None
        cause = f"；原因类别 {CAUSE_KINDS.get(item['cause'], item['cause'])}" if item.get('cause') else ''
        return (f"最近一次未执行：{item['by'] or '未署名'}，{_when(item['at'])}，运行 #{item['run']}{cause}"
                + (f"，{_cell(item['finding'])}" if item.get('finding') else ''))

    def line(key, text=''):
        scene = scenes[key]
        return f"- **{key}** {_cell(scene['title'])}" + (f"：{text}" if text else '')

    branch = book.viewer.branch
    offset = local_time(now())[-6:]
    lines = [f"# 验收报告：{project.name} · 分支 {status.branch_label(branch)}" + (f" · 场景文件 {file}" if file else ''), '',
             f"- 导出时间：{_when(now())}（时间均为 UTC{offset}）",
             f"- 产品：{store.product_name()}" + ('（共享库）' if store.shared else '（本机）') + f"；导出机器 {store.machine['name']}",
             '- 声明的环境：' + ('、'.join(e['name'] + ('（看板拉起）' if e['local'] else '') + (f"：{e['about']}" if e['about'] else '')
                                     for e in project.public_environments()) or '无'),
             (f"- 筛选：{status.describe_filters(derived['filters'])}（状态与统计只用符合条件的结论）"
              if derived['filters'] else '- 筛选：无'),
             *release_lines(derived),
             '- 状态取场景当前内容上最新的结论（Agent 的通过与失败、人工复测），不分分支与环境；受阻与跳过只取这台机器这个分支上的。',
             '- 证据在工作台各场景的详情里查看' + ('；`sop-board report --zip` 另导出结论所引证据的原文与清单。' if local else '。'), '']
    counts = derived['counts']
    lines += ['## 概况', '', '| 状态 | 场景数 |', '| --- | --- |']
    lines += [f"| {status.LABELS[state]} | {counts[state]} |" for state in status.ORDER if counts.get(state)]
    if counts['shipped']:
        lines.append(f"| {status.SHIPPED}，上线后没有新结果（不是 Agent 的通过） | {counts['shipped']} |")
    lines += ['', f"- Agent 通过率：{_ratio(stats['agent_pass_rate'])}；一次通过率：{_ratio(stats['first_pass_rate'])}",
              f"- 处置：由人验收 {counts['disposed']['human']}；搁置 {counts['disposed']['shelved']}",
              f"- 人工复测覆盖：{_ratio(stats['manual_coverage'])}；人工复测通过率：{_ratio(stats['manual_pass_rate'])}",
              f"- Agent 独立通过的人工确认率：{_ratio(stats['agent_confirm_rate'])}；复核覆盖：{_ratio(stats['agent_review_coverage'])}"
              + _undecided(stats['review_undecided']) + "（人工复核过的经真实入口 Agent 独立通过）",
              '- 独立性（各场景最新 Agent 结果）：' + ('，'.join(f"{status.INDEPENDENCE.get(k, k)} {v}"
                                                       for k, v in sorted(stats['independence'].items())) or '—'), '']

    disposed = sorted(k for k in scenes if items[k]['disposition'])
    leftover = sorted(k for k in scenes if items[k]['leftover'] and not items[k]['disposition'])
    regular = sorted(set(scenes) - set(disposed) - set(leftover))

    for state in ('fail', 'blocked', 'changed', 'skip'):
        keys = [k for k in regular if items[k]['state'] == state]
        if not keys:
            continue
        lines += [f"## {status.LABELS[state]}（{len(keys)}）", '']
        for key in keys:
            info, row = items[key], source_row(book, scenes[key], items[key])
            text = _cell(info['reason']) or status.LABELS[state]
            extra = _cause(row) + (f"；缺陷 {_cell(row['defect'])}" if row and row['kind'] == 'manual' and row['defect'] else '')
            extra += ''.join(f"；卡住，待人处理 #{item['attention']}" for item in held.get(key, []))
            lines.append(line(key, f"{text}（{origin(row, info)}{extra}）"))
        lines.append('')

    review = sum(1 for k in scenes if items[k]['review'])
    lines += [f"## 待人工复核（{review}）", '', in_workbench(review, '待人工复核'), '']
    lines += ['## 误判明细（Agent 独立通过、人工复测不通过）', '']
    for item in stats['misjudgments'] or []:
        executor = f"，执行者 {item['executor'] if local else 'Agent 会话'}"
        run = (book.works.get(item['run']) or {}).get('local_id', '?')
        lines.append(f"- {item['scenario']}：运行 #{run} {_when(item['agent_at'])} Agent 独立通过{executor}"
                     f"（{book.machine_name(item['machine'])}，分支 {status.branch_label(item['branch'])}，"
                     f"环境 {status.environment_label(item.get('environment'))}）；"
                     f"{_when(item['marked_at'])} 人工复测不通过，复测人 {item['marked_by'] or '未署名'}"
                     + (f"，缺陷 {_cell(item['defect'])}" if item['defect'] else '')
                     + (f"，说明 {_cell(item['note'])}" if item['note'] else ''))
    if not stats['misjudgments']:
        lines.append('- 无')
    unexecuted = [k for k in regular if items[k]['state'] in ('not-run', 'draft')]
    lines += ['', f"## 未执行范围（{len(unexecuted)}）", '',
              *([line(k, items[k]['label'] + (f"；{skipped_text(scenes[k])}" if skipped_text(scenes[k]) else ''))
                 for k in unexecuted] or ['- 无']), '']
    if disposed:
        lines += [f"## 处置（{len(disposed)}）", '', '由人验收或搁置的场景不进各状态计数，状态照常推导。', '']
        for key in disposed:
            item = items[key]['disposition']
            lines.append(line(key, f"{dispositions.LABELS[item['kind']]}，{_cell(item['reason'])}；现在{items[key]['label']}；"
                                   f"登记人 {item['by']}，{_when(item['at'])}，分支 {item['branch']}"))
        lines.append('')
    lines += left_behind_section(context, derived, file)
    distill = sum(1 for k in scenes if items[k]['distill'])
    lines += [f"## 待沉淀（{distill}）", '', in_workbench(distill, '待沉淀'), '']
    guarded = sorted(k for k in scenes if items[k]['guard'])
    if guarded:
        lines += [f"## 已沉淀（{len(guarded)}）", '']
        for key in guarded:
            guard = items[key]['guard']
            lines.append(line(key, '；'.join(f"{t['repo']}:{t['path']} {_cell(t['name'])}" for t in guard['tests'])
                              + ('（测试对应旧内容）' if guard['stale'] else '')))
        lines.append('')
    lines.append('')
    return redact('\n'.join(lines).encode(), project.credential_values()).decode()


def build(context, *, file=None, local=True, active=None, scope=None):
    """报告正文（Markdown）。"""
    scenes, derived = collect(context, file=file, active=active, scope=scope)
    return render(context, scenes, derived, file=file, local=local)


def evidence(context, scenes, derived):
    """结论所引的证据：每个场景状态所取的那条 Agent 记录（人工复测取它复核的那条 Agent 记录）的证据文件。
    别人机器上的证据向产出机器的看板取回、核对 sha256；取不到的写明在哪台机器上。
    返回 (清单 Markdown, [(zip 内路径, sha256)], [(zip 内路径, sha256, 机器显示名)], {sha: 取回的内容})。"""
    from . import peers
    store, book = context.store, derived['book']
    lines = ['# 证据清单', '', 'report.md 各场景结论所引的证据。图片、视频保持原样，文本按凭据取值遮蔽。', '']
    cited, missing, fetched = [], [], {}
    with store.records() as db:
        for key in sorted(scenes):
            scene, info = scenes[key], derived['items'][key]
            row = source_row(book, scene, info)
            if row is not None and row['kind'] == 'manual':
                row = next((r for r in book.select((scene['id'], scene['fingerprint'])) if r['id'] == row['of_result']), None)
            if row is None:
                continue
            files = [dict(item) for item in db.execute(
                'SELECT name, sha256 FROM result_evidence WHERE result=? ORDER BY ordinal', (row['id'],))]
            if not files:
                continue
            run = (book.works.get(row['work']) or {}).get('local_id', '?')
            lines += [f"## {key} {_cell(scene['title'])}", '',
                      f"运行 #{run}，{status.LABELS.get(row['status'], row['status'])}，{origin(row, info)}，"
                      f"产出机器 {book.machine_name(row['machine'])}", '']
            for item in files:
                sha, path = item['sha256'], f"evidence/{item['sha256'][:12]}-{item['name']}"
                if not store.has_evidence(sha) and sha not in fetched:
                    others = [m for m in peers.producers(db, store.product, sha) if m != store.machine['id']]
                    raw = peers.fetch(db, sha, others)
                    if raw is not None:
                        fetched[sha] = raw
                if store.has_evidence(sha) or sha in fetched:
                    cited.append((path, sha))
                    lines.append(f"- [{item['name']}]({path})（sha256 {sha}）")
                else:
                    where = book.machine_name(row['machine'])
                    missing.append((path, sha, where))
                    lines.append(f"- {item['name']}（sha256 {sha}）：证据在 {where} 的机器上，未包含")
            lines.append('')
    if not cited and not missing:
        lines.append('- 报告里的结论没有引用证据文件。')
    secrets = context.project.credential_values()
    return (redact('\n'.join(lines).encode(), secrets).decode(), list(dict.fromkeys(cited)), list(dict.fromkeys(missing)), fetched)


def export(context, *, file=None, zip_evidence=False, out=None, active=None, scope=None):
    """写出 report.md；--zip 另写 evidence.zip（报告、证据清单 evidence.md 与证据原文）。缺省目录为数据目录
    reports/<检出>-<时间>/，不写进产品仓库。"""
    from datetime import datetime
    from pathlib import Path
    scenes, derived = collect(context, file=file, active=active, scope=scope)
    markdown = render(context, scenes, derived, file=file, local=True)
    directory = Path(out) if out else context.project.data / 'reports' / (
        f"{context.checkout.name}-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
    directory.mkdir(parents=True, exist_ok=True)
    report = directory / 'report.md'
    report.write_text(markdown, encoding='utf-8')
    result = dict(ok=True, checkout=context.checkout.name, report=str(report))
    if not zip_evidence:
        return result
    manifest, cited, missing, fetched = evidence(context, scenes, derived)
    result.update(evidence=len(cited), missing_evidence=len(missing),
                  missing=[dict(path=path, sha256=sha, where=f'证据在 {where} 的机器上') for path, sha, where in missing],
                  evidence_note=('没有缺少的证据' if not missing else
                                 f'缺少 {len(missing)} 份证据（在别的机器上，取不到），zip 里的 evidence.md 逐条写明“证据在 <机器> 的机器上，未包含”'))
    # 导出时也遮蔽文本中的当前密码；图片、视频的内容保持原样。
    archive_path = directory / 'evidence.zip'
    with ZipFile(archive_path, 'x', ZIP_DEFLATED) as archive:
        archive.writestr('report.md', markdown)
        archive.writestr('evidence.md', manifest)
        from .redaction import response_bytes
        from .evidence_types import content_type
        secrets = context.project.credential_values()
        for path, sha in cited:
            raw = fetched[sha] if sha in fetched else context.store.read_evidence(sha)
            # 压缩包里的名称同样遮蔽（证据名来自运行目录里的文件名）。
            name = redact(path.encode(), secrets).decode()
            archive.writestr(name, response_bytes(raw, content_type(path), sorted(context.project.credential_names()), local=True))
    result['zip'] = str(archive_path)
    return result
