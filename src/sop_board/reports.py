"""检出的验收报告：Markdown 正文与所引证据的 zip。与看板使用同一套状态推导（当前内容上最新的结论，不分分支与环境，加本检出的非结论；
可按分支、按环境筛选，可按范围只写本迭代或某次上线的场景）；上线遗留（已上线、现在不是通过、上线之后没有新结果）单列一节；逐条写明结果的分支、环境、执行时间、产出机器、执行者与独立性，不写产品快照与提交号。别人机器上的证据：产出机器的看板可达时取回、核对 sha256 后放入 zip，
不可达时逐条写“证据在 <机器显示名> 的机器上，未包含”。报告不含共享库的主机、端口与库名。"""
from zipfile import ZIP_DEFLATED, ZipFile

from . import dispositions, status
from .redaction import redact
from .store import now
from .time_format import local_time


def _cell(value):
    return str(value or '').replace('|', '\\|').replace('\n', ' ')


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
            f"- 上线记录 {len(derived['releases'])} 次，最近一次 #{latest['id']} {_cell(latest['name'])}（{local_time(latest['at'])}"
            + ('，人工整体验收' if latest['human_accepted'] else '') + f"）：本迭代 {spread['new'] + spread['changed']} 条"
            f"（新增 {spread['new']}、口径变更 {spread['changed']}），已上线 {spread['shipped']} 条"]


def _cause(item):
    if not item.get('cause'):
        return ''
    return f"，原因类别 {item['cause']}" + ('，疑似缺陷' if item.get('suspect_defect') else '')


def build(context, *, file=None, local=True, fetch=False, active=None, scope=None):
    """返回 (markdown, 证据列表[(zip 内路径, sha256, 产出机器)], 缺少的证据[(zip 内路径, sha256, 机器显示名)], 取回的证据{sha: bytes})。

    fetch=True 时向产出机器的看板取回本机没有的证据（report --zip 用）；看板页面只列出位置。"""
    from .cli import scene_board
    from . import peers
    project, checkout, store = context.project, context.checkout, context.store
    found, derived = scene_board(context, active, scope)
    book = derived['book']
    scenes = {k: v for k, v in found['scenarios'].items() if file is None or v['file'] == file}
    if file is not None and file not in found['files']:
        raise ValueError(f'场景文件不存在：{file}')
    evidence, missing, fetched, lines = [], [], {}, []
    stats = status.statistics(book)
    from .envs import stopped_during, stopped_labels
    with store.records() as db:
        files_of = {}
        histories = {key: book.select((s['id'], s['fingerprint'])) for key, s in scenes.items()}
        for rows in histories.values():
            for result in rows:
                files_of[result['id']] = [dict(item) for item in db.execute(
                    'SELECT name, sha256 FROM result_evidence WHERE result=? ORDER BY ordinal', (result['id'],))]
        stopped = stopped_during(db, [r['work'] for rows in histories.values() for r in rows])
        available = set()
        for rows in histories.values():
            for result in rows[:5]:
                for item in files_of.get(result['id'], []):
                    sha = item['sha256']
                    if store.has_evidence(sha) or sha in available:
                        available.add(sha)
                        continue
                    others = [m for m in peers.producers(db, store.product, sha) if m != store.machine['id']]
                    if fetch:
                        raw = peers.fetch(db, sha, others)
                        if raw is not None:
                            fetched[sha] = raw
                            available.add(sha)
                    elif any(peers.reachable(db, m) for m in others):
                        available.add(sha)

    def skipped_text(scene):
        item = book.not_executed(scene)
        if not item:
            return None
        return (f"最近一次未执行：操作者 {item['by'] or '未署名'}，{local_time(item['at'])}，运行 #{item['run']}"
                + _cause(item) + (f"，{_cell(item['finding'])}" if item.get('finding') else '') + '（未执行不改变状态）')
    branch = book.viewer.branch
    title = f"# 验收报告：{project.name} · 检出 {checkout.name}" + (f" · 场景文件 {file}" if file else '')
    lines += [title, '', f"- 导出时间：{local_time(now())}",
              f"- 产品：{store.product_name()}" + ('（共享库）' if store.shared else '（本机）')
              + f"；导出机器 {store.machine['name']}；检出所在分支 {status.branch_label(branch)}",
              '- 声明的环境：' + ('、'.join(e['name'] + ('（看板拉起）' if e['local'] else '') + (f"：{e['about']}" if e['about'] else '')
                                       for e in project.public_environments()) or '无'),
              (f"- 筛选：{status.describe_filters(derived['filters'])}（状态与统计只用符合条件的结论）"
               if derived['filters'] else '- 筛选：无'),
              *release_lines(derived),
              '- 状态推导：取场景当前内容上最新的结论（Agent 的通过与失败、人工标注），不分分支与环境，状态旁标出分支、环境与时间；'
              '受阻与跳过只取本检出的。',
              '__EVIDENCE_LINE__', '']
    counts = derived['counts']
    lines += ['## 概况', '', '| 状态 | 场景数 |', '| --- | --- |']
    lines += [f"| {status.LABELS[state]} | {counts[state]} |" for state in status.ORDER if counts.get(state)]
    if counts['shipped']:
        lines.append(f"| {status.SHIPPED}（上线遗留，不是 Agent 的通过） | {counts['shipped']} |")
    lines += ['', f"- Agent 通过率：{_ratio(stats['agent_pass_rate'])}；一次通过率：{_ratio(stats['first_pass_rate'])}",
              f"- 处置：由人验收 {counts['disposed']['human']}；搁置 {counts['disposed']['shelved']}",
              f"- 人工复测覆盖：{_ratio(stats['manual_coverage'])}；人工复测通过率：{_ratio(stats['manual_pass_rate'])}",
              f"- Agent 独立通过的人工确认率：{_ratio(stats['agent_confirm_rate'])}；复核覆盖：{_ratio(stats['agent_review_coverage'])}"
              + _undecided(stats['review_undecided']) + "（人工复核过的经真实入口 Agent 独立通过）",
              '- 独立性（各场景最新 Agent 结果）：' + ('，'.join(f"{status.INDEPENDENCE.get(k, k)} {v}"
                                                       for k, v in sorted(stats['independence'].items())) or '—'), '']
    def origin(result):
        return (f"分支 {status.branch_label(result['branch'])}，环境 {status.environment_label(result.get('environment'))}，"
                f"产出机器 {book.machine_name(result['machine'])}")
    def describe_scene(key):
        scene, info = scenes[key], derived['items'][key]
        history = histories[key]
        lines.extend([f"### {key} {scene['title']}", '',
                      f"- 状态：**{info['label']}**" + (f"（{info['reason']}）" if info['reason'] else '')
                      + (f"；分支 {status.branch_label(info['branch'])}，环境 {status.environment_label(info['environment'])}，"
                         f"{local_time(info['at'])}" if info.get('at') else ''),
                      f"- 入口 {scene['verify']} · {scene['priority']} · {'正向' if scene['polarity'] == 'positive' else '反向'}"])
        if item := info['disposition']:
            lines.append(f"- **{dispositions.LABELS[item['kind']]}**：{_cell(item['reason'])}；"
                         f"登记人 {item['by']}，{local_time(item['at'])}，分支 {item['branch']}")
        if item := info['leftover']:
            lines.append(f"- **{item['label']}**：随上线 #{item['release']} {_cell(item['name'])}（{local_time(item['at'])}）上线，"
                         '上线之后没有新的结果')
        elif (item := info['release']) and item['changed']:
            lines.append(f"- 口径变更：上一版随上线 #{item['id']} {_cell(item['name'])}（{local_time(item['at'])}）上线，"
                         f"当时{status.LABELS.get(item['state'], item['state'])}")
        for item in held_by_key.get(key, []):
            lines.append(f"- **卡住**（待人处理 #{item['attention']}）{_cause(item)}。{_cell(item['finding'])}")
        if skipped_text(scene):
            lines.append('- ' + skipped_text(scene))
        if info['guard']:
            lines.append('- 已沉淀：' + '；'.join(f"{t['repo']}:{t['path']} {_cell(t['name'])}" for t in info['guard']['tests'])
                         + ('（测试对应旧内容）' if info['guard']['stale'] else ''))
        for item in book.elsewhere(scene):
            lines.append(f"- 其他机器上的情况：{item['machine']}（检出 {item['checkout']}，分支 {status.branch_label(item['branch'])}，"
                         + (f"环境 {item['environment']}" if item.get('environment') else status.environment_label(None))
                         + f"）{item['label']}，{item['by'] or '未署名'}，"
                         f"{local_time(item['at']) if item['at'] else '时间未记录'}" + _cause(item)
                         + (f"，{_cell(item['reason'])}" if item['reason'] else '')
                         + '（不改变本检出的状态）')
        for result in history[:5]:
            if result['kind'] == 'manual':
                lines.append(f"- 人工复测 {local_time(result['executed_at'])}：{status.MANUAL[result['status']]}，"
                             f"复测人 {result['marked_by'] or '未署名'}" + (f"，缺陷 {result['defect']}" if result['defect'] else '')
                             + (f"，说明 {result['note']}" if result['note'] else '') + f"；{origin(result)}")
                continue
            label = {'pass': '通过', 'fail': '失败', 'blocked': '受阻', 'skip': '跳过'}[result['status']]
            if result['reused_from']:
                label += '（沿用早先结果的证据，未实际执行）'
            executor = result['executor'] if local else 'Agent 会话'
            down = stopped.get(result['work'], {}).get(key, [])
            work = book.works.get(result['work']) or {}
            implementer = f"，实现者 {result['implemented_by']}（操作者）" if result['implemented_by'] else ''
            lines.append(f"- 运行 #{work.get('local_id', '?')} {local_time(result['executed_at'])}：{label}，"
                         f"执行者 {executor}{implementer}，{status.INDEPENDENCE.get(result['independence'], '独立性未声明')}，"
                         f"{origin(result)}"
                         + (f"；{'；'.join(s['text'] for s in stopped_labels(project, down))}" if down else '')
                         + _cause(result) + (f"；{_cell(result['finding'])}" if result['finding'] else ''))
            for item in files_of.get(result['id'], []):
                path = f"evidence/{item['sha256'][:12]}-{item['name']}"
                if item['sha256'] in available:
                    evidence.append((path, item['sha256']))
                    lines.append(f"  - 证据 [{item['name']}]({path})（sha256 {item['sha256']}）")
                else:
                    where = book.machine_name(result['machine'])
                    missing.append((path, item['sha256'], where))
                    lines.append(f"  - 证据 {item['name']}（sha256 {item['sha256']}）：证据在 {where} 的机器上，未包含")
        lines.append('')

    disposed = sorted(k for k in scenes if derived['items'][k]['disposition'])
    leftover = sorted(k for k in scenes if derived['items'][k]['leftover'] and not derived['items'][k]['disposition'])
    regular = sorted(set(scenes) - set(disposed) - set(leftover))
    held_by_key = {}
    for item in derived['held']:
        if item['key'] in scenes:
            held_by_key.setdefault(item['key'], []).append(item)
    for heading, keys in [('场景', regular), ('上线遗留', leftover), ('处置', disposed)]:
        if heading == '上线遗留' and not keys:
            continue
        lines.extend([f'## {heading}', ''])
        if heading == '上线遗留':
            lines.extend(['已上线、现在的状态不是通过、上线之后也没有新结果的场景。它们不在待验范围里，也不算 Agent 的通过；'
                          '补验用 `sop-board run prepare --scope shipped`。', ''])
        for key in keys:
            describe_scene(key)
        if not keys:
            lines.extend(['- 无', ''])
    lines += ['## 误判明细（Agent 独立通过、人工复测不通过）', '']
    for item in stats['misjudgments'] or []:
        executor = f"，执行者 {item['executor']}" if local else ''
        run = (book.works.get(item['run']) or {}).get('local_id', '?')
        lines.append(f"- {item['scenario']}：运行 #{run} {local_time(item['agent_at'])} Agent 独立通过{executor}"
                     f"（{book.machine_name(item['machine'])}，分支 {status.branch_label(item['branch'])}，"
                     f"环境 {status.environment_label(item.get('environment'))}）；"
                     f"{local_time(item['marked_at'])} 人工复测不通过，复测人 {item['marked_by'] or '未署名'}"
                     + (f"，缺陷 {_cell(item['defect'])}" if item['defect'] else '')
                     + (f"，说明 {_cell(item['note'])}" if item['note'] else ''))
    if not stats['misjudgments']:
        lines.append('- 无')
    distill = sorted(k for k in scenes if derived['items'][k]['distill'])
    lines += ['', '## 待沉淀', '', *([f"- {k} {scenes[k]['title']}" for k in distill] or ['- 无']), '']
    review = sorted(k for k in scenes if derived['items'][k]['review'])
    lines += ['', '## 待人工复核', '', *([f"- {k} {scenes[k]['title']}" for k in review] or ['- 无']), '']
    unexecuted = [k for k in regular if derived['items'][k]['state'] in ('not-run', 'draft')]
    lines += ['## 未执行范围', '', *([f"- {k}：{derived['items'][k]['label']}"
                                     + (f"；{skipped_text(scenes[k])}" if skipped_text(scenes[k]) else '')
                                     for k in unexecuted] or ['- 无']), '']
    missing_count = len(dict.fromkeys(missing))
    lines[lines.index('__EVIDENCE_LINE__')] = (f"- 证据：本报告引用 {len(dict.fromkeys(evidence)) + missing_count} 份，其中 {missing_count} 份在别的机器上、"
                                              '产出机器的看板此刻读不到（逐条写明在哪台机器上）' if missing_count else
                                              f"- 证据：本报告引用 {len(dict.fromkeys(evidence))} 份，都取得到")
    secrets = project.credential_values()
    markdown = redact('\n'.join(lines).encode(), secrets).decode()
    return markdown, list(dict.fromkeys(evidence)), list(dict.fromkeys(missing)), fetched


def export(context, *, file=None, zip_evidence=False, out=None, active=None, scope=None):
    """写出 report.md（及 evidence.zip）。缺省目录为数据目录 reports/<检出>-<时间>/，不写进产品仓库。"""
    from datetime import datetime
    from pathlib import Path
    markdown, evidence, missing, fetched = build(context, file=file, fetch=zip_evidence, active=active, scope=scope)
    directory = Path(out) if out else context.project.data / 'reports' / (
        f"{context.checkout.name}-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
    directory.mkdir(parents=True, exist_ok=True)
    report = directory / 'report.md'
    report.write_text(markdown, encoding='utf-8')
    result = dict(ok=True, checkout=context.checkout.name, report=str(report), evidence=len(evidence),
                  missing_evidence=len(missing),
                  missing=[dict(path=path, sha256=sha, where=f'证据在 {where} 的机器上') for path, sha, where in missing])
    result['evidence_note'] = ('没有缺少的证据' if not missing
                               else f'缺少 {len(missing)} 份证据（在别的机器上，取不到），报告里逐条写明“证据在 <机器> 的机器上，未包含”')
    if zip_evidence:
        # 导出时也遮蔽文本中的当前密码；图片、视频的内容保持原样。
        archive_path = directory / 'evidence.zip'
        with ZipFile(archive_path, 'x', ZIP_DEFLATED) as archive:
            archive.writestr('report.md', markdown)
            from .redaction import redact, response_bytes
            from .evidence_types import content_type
            secrets = context.project.credential_values()
            for path, sha in evidence:
                raw = fetched[sha] if sha in fetched else context.store.read_evidence(sha)
                # 压缩包里的名称同样遮蔽（证据名来自运行目录里的文件名）。
                name = redact(path.encode(), secrets).decode()
                archive.writestr(name, response_bytes(raw, content_type(path), sorted(context.project.credential_names()), local=True))
        result['zip'] = str(archive_path)
    return result
