"""推导场景状态与统计；状态不存储，每次由业务记录库里的记录算出。

场景只认编号：记录按“场景编号 + 指纹”取用，场景在哪个文件里不影响状态与历史。
记录分两类，都限于场景的当前指纹：
- 结论（Agent 的通过与失败、人工标注）在产品内共享，不分分支与环境：状态取当前指纹上最新的结论，旁边标出它的分支、环境与时间。
- 非结论（Agent 的受阻与跳过）只取本机本检出产出的；别的机器与检出的显示在“其他机器上的情况”。
筛选（工作台、status、scenario 与报告）按结果上的字段匹配：分支与环境（FILTER_FIELDS）；筛选后只用符合条件的结论推导，
没有记环境的人工标注只在不按环境筛选时参与推导。
选出的记录按业务记录库分配的序号（seq）排先后，执行时间只用于显示：
- not-run 未执行：没有选出任何记录。
- pass 通过：最新记录为通过。代码改动不改变状态。
- fail 失败 / blocked 受阻 / skip 跳过：最新记录如此（人工不通过按失败，人工阻塞按受阻）。
- changed 需求变更：测试同学复测时标为需求变更；场景文件按新需求修改后指纹变化，回到未执行。
另有两个徽标，可与状态并存：
- distill 待沉淀：状态为通过，选出的记录中有经真实入口的 Agent 独立通过，守护索引里没有当前指纹的条目。
- review 待人工复核：状态为通过，且最新记录是经真实入口的 Agent 独立通过，之后还没有人工标注。
历史与状态分开选取：当前指纹上与状态同一组记录；旧内容上列出全部记录（含别的机器与检出的受阻、跳过，筛选时只列符合条件的），
每条带着当时运行的分支、环境与产出机器。
未执行记录（运行记录里的未执行清单）不参与推导，只显示在场景详情里。
草稿场景另有审阅状态（draft_review）：annotated 有批注 / approved 已同意 / pending 待审；同意按 产品 + 场景 + 指纹 记录。
上线登记（releases.py）不改变状态，只把场景分成两类：
- 已上线：当前内容（编号 + 指纹）出现在某次上线记录里，归到带它上线的那一次（与上一次上线相比新增或改过时登记的那次）。
  其中现在不是通过、上线之后也没有新结果的是“上线遗留”，
  单列为“已上线”，不进自动范围、不计入各状态的计数；上线之后有了新结果的照新结果算。
- 本迭代：其余的场景版本，新增（编号没上线过）或口径变更（编号上线过别的内容）。
范围（scope_of）决定工作台、status、scenario list 与报告列出哪些场景：current 只列本迭代，all 列全部，release:<上线编号> 列那次带上线的。
"""
from collections import namedtuple
from datetime import datetime, timezone
import json
import re

from . import dispositions, releases

LABELS = {'not-run': '未执行', 'pass': '通过', 'fail': '失败', 'blocked': '受阻', 'changed': '需求变更', 'skip': '跳过', 'draft': '草稿'}
ORDER = ('fail', 'blocked', 'changed', 'not-run', 'pass', 'skip', 'draft')
MANUAL = {'pass': '通过', 'fail': '不通过', 'blocked': '阻塞', 'changed': '需求变更'}
DRAFT_REVIEW = {'pending': '待审', 'annotated': '有批注', 'approved': '已同意'}
INDEPENDENCE = {'independent': '独立验收', 'self-check': '实现者自检', 'undeclared': '独立性未声明'}
ELSEWHERE = {'blocked': '受阻', 'skip': '跳过', 'not-executed': '未执行'}
NO_BRANCH = '（无分支）'
# 结论可以按哪些结果字段筛选；接口与页面接受同名查询参数，CLI 的参数名见 cli.FILTER_FLAGS。
FILTER_FIELDS = {'branch': '分支', 'environment': '环境'}
# 列出哪些场景：本迭代（上次上线以来新增或改过口径的）、全部，或某次上线（release:<上线编号>）。没有上线记录时本迭代与全部相同。
SCOPES = {'current': '本迭代', 'all': '全部'}
SCOPE_RELEASE = re.compile(r'release:([0-9]+)')
SHIPPED = '已上线'

# 看板的视角：哪个产品、哪台机器、哪个检出、检出的场景仓库在哪个分支上（None 表示不在任何分支上），以及本机声明的环境。
Viewer = namedtuple('Viewer', 'product machine checkout branch environments')


def viewer(context):
    from .checkouts import branch_of
    store = context.store
    return Viewer(store.product, store.machine['id'], context.checkout.name, branch_of(context.project, context.checkout),
                  tuple(context.project.public_environments()))


def filters(**values):
    """筛选条件：字段 → 值，只保留给了非空值的已知字段。"""
    unknown = set(values) - set(FILTER_FIELDS)
    if unknown:
        raise ValueError('未知的筛选条件：' + '、'.join(sorted(unknown)))
    return {field: value.strip() for field, value in values.items() if isinstance(value, str) and value.strip()}


def describe_filters(active):
    return '；'.join(f'{FILTER_FIELDS[field]} {value}' for field, value in active.items())


def instant(value):
    """带时区的 ISO 8601 → 可比较的时刻；没有时区的按 UTC。只用于执行时间的比较，状态推导比较序号。"""
    stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def manual_reason(row):
    reason = '测试同学复测' + MANUAL[row['status']]
    return reason + ('：' + row['note'] if row.get('note') else '')


def independence(executor, implementer):
    if not implementer:
        return 'undeclared'
    return 'self-check' if executor == implementer else 'independent'


def conclusion(row):
    """结论：Agent 的通过与失败、全部人工标注。Agent 的受阻与跳过是非结论。"""
    return row['kind'] == 'manual' or row['status'] in ('pass', 'fail')


def branch_label(value):
    return value or NO_BRANCH


def environment_label(value):
    return value or '未记环境'


def accepted(row):
    """经真实入口的 Agent 独立通过。带 reused_from 的是早先的保留通过（未实际执行），不算。"""
    return (row['kind'] == 'agent' and row['status'] == 'pass' and row['independence'] == 'independent'
            and not row['reused_from'])


def independent_pass(results):
    """同一指纹上经真实入口的 Agent 独立通过（新到旧的第一条）。"""
    return next((row for row in results if accepted(row)), None)


class Book:
    """一次读出产品的业务记录，供看板、命令与报告按同一套规则推导。db 是业务记录库；active 是筛选条件（见 filters）。"""

    def __init__(self, db, view, active=None):
        from . import ledger
        self.viewer = view
        self.filters = dict(active or {})
        self.dispositions = dispositions.load(db, view.product)
        self.releases = releases.load(db, view.product)
        self.holds = {}
        for item in ledger.holds(db, view.product, view.machine, view.checkout):
            self.holds.setdefault((item['key'], item['hold']['fingerprint']), []).append(item)
        self.names = {row['id']: row['name'] for row in db.execute('SELECT id, name FROM machines')}
        self.groups = {}
        for row in db.execute('SELECT * FROM results WHERE product=? ORDER BY seq DESC', (view.product,)):
            self.groups.setdefault((row['scenario'], row['fingerprint']), []).append(dict(row))
        # 业务记录里出现过的分支，供页面的筛选选项。
        self.branches = sorted({row['branch'] for rows in self.groups.values() for row in rows if row['branch']})
        # 环境选项：本机声明的环境在前，接上业务记录里出现过、本机没有声明的环境（例如别的成员声明的）。
        declared = [dict(item, declared=True) for item in view.environments]
        seen = {item['name'] for item in declared}
        recorded = sorted({row['environment'] for rows in self.groups.values() for row in rows
                           if row.get('environment') and row['environment'] not in seen})
        self.environments = declared + [dict(name=name, about=None, local=False, declared=False) for name in recorded]
        self.works, self.skipped = {}, {}
        for row in db.execute("SELECT id, machine, checkout, branch, environment, seq, local_id, launch, operator, ended_at, result FROM work "
                              "WHERE product=? AND kind='run' ORDER BY seq", (view.product,)):
            row = dict(row)
            summary = json.loads(row.pop('result') or '{}')
            row['submitted_by'] = summary.get('submitted_by') or row['operator']
            self.works[row['id']] = row
            for item in summary.get('not_executed') or []:
                self.skipped.setdefault((str(item.get('scenario', '')), item.get('fingerprint')), []).append(dict(
                    run=row['local_id'], record=row['id'], machine=row['machine'], checkout=row['checkout'],
                    branch=row['branch'], environment=row['environment'],
                    seq=item.get('seq', row['seq'] or 0), by=item.get('by', row['submitted_by']),
                    at=item.get('at', row['ended_at']), finding=item.get('finding'), cause=item.get('cause'),
                    suspect_defect=bool(item.get('suspect_defect')), source=item.get('source')))

    # ---- 选择 ----

    def own(self, row):
        return row['machine'] == self.viewer.machine and row['checkout'] == self.viewer.checkout

    def matches(self, row):
        return all(row.get(field) == value for field, value in self.filters.items())

    def select(self, key):
        """一组（场景编号 + 指纹）里参与本看板推导的记录，新到旧：符合筛选的全部结论，加上本检出的非结论。"""
        return [row for row in self.groups.get(key, [])
                if (self.matches(row) if conclusion(row) else self.own(row))]

    def history(self, scene):
        """场景的历史，新到旧。当前指纹上与状态同一组记录（见 select）；旧内容上列出全部记录，
        包括别的机器与检出的受阻、跳过（筛选时只列符合条件的），每条带着当时的分支、环境与产出机器。"""
        rows = []
        for (scenario, fingerprint), group in self.groups.items():
            if scenario != scene['id']:
                continue
            if fingerprint == scene['fingerprint']:
                rows += self.select((scenario, fingerprint))
            else:
                rows += [row for row in group if self.matches(row)]
        return sorted(rows, key=lambda r: r['seq'], reverse=True)

    def participating(self):
        """全部参与推导的结果记录（统计与人工确认率用）：各指纹上用 select 的规则，不含别的检出在旧内容上的非结论；按序号旧到新。"""
        rows = []
        for key in self.groups:
            rows += self.select(key)
        return sorted(rows, key=lambda r: r['seq'])

    def other_dispositions(self, key):
        return [item for branch, item in sorted(self.dispositions.get(key, {}).items()) if branch != self.viewer.branch]

    def hold_items(self, key, fingerprint):
        return [dict(key=key, fingerprint=fingerprint, cause=item['hold']['cause'], finding=item['text'],
                     attention=item['id'], suspect_defect=item['hold']['suspect_defect'])
                for item in self.holds.get((key, fingerprint), []) if item['resolved_at'] is None]

    def resolved_holds(self, key, fingerprint):
        """人解决的卡住项（每个类别最近一条），下一次执行带上解决说明；看板自动关闭的不算。"""
        latest = {}
        items = (item for item in self.holds.get((key, fingerprint), [])
                 if item['resolved_at'] is not None and not item['hold'].get('auto'))
        for item in sorted(items, key=lambda item: item['hold']['resolved_seq']):
            latest[item['hold']['cause']] = item
        return latest

    def not_executed(self, scene):
        """本检出在当前指纹上最近一次未执行；没有记指纹的早先条目作为后备。"""
        for key in ((scene['id'], scene['fingerprint']), (scene['id'], None)):
            mine = [item for item in self.skipped.get(key, []) if self.own(item)]
            if mine:
                return max(mine, key=lambda item: item['seq'])
        return None

    def machine_name(self, machine):
        return self.names.get(machine) or machine

    def elsewhere(self, scene):
        """其他机器（及本机其他检出）上的情况：各自最近一次的受阻、跳过与未执行（已被那里更晚的结果取代的不列）。"""
        key = (scene['id'], scene['fingerprint'])
        places = {}

        def place(row):
            return places.setdefault((row['machine'], row['checkout']), {})
        for row in self.groups.get(key, []):
            if not self.own(row):
                slot = place(row)
                if 'result' not in slot:
                    slot['result'] = row
        for item in self.skipped.get(key, []):
            if not self.own(item):
                slot = place(item)
                if 'skipped' not in slot or item['seq'] > slot['skipped']['seq']:
                    slot['skipped'] = item
        items = []
        for (machine, checkout), slot in places.items():
            result, base = slot.get('result'), slot['result']['seq'] if slot.get('result') else 0
            common = dict(machine=self.machine_name(machine), checkout=checkout)
            if result and result['kind'] == 'agent' and result['status'] in ('blocked', 'skip'):
                work = self.works.get(result['work']) or {}
                items.append(dict(common, kind=result['status'], label=ELSEWHERE[result['status']], by=work.get('submitted_by'),
                                  at=result['executed_at'], reason=result['finding'], branch=result['branch'],
                                  environment=result.get('environment'), seq=result['seq'],
                                  cause=result['cause'], suspect_defect=bool(result['suspect_defect'])))
            skipped = slot.get('skipped')
            if skipped and skipped['seq'] > base:
                items.append(dict(common, kind='not-executed', label=ELSEWHERE['not-executed'], by=skipped['by'],
                                  at=skipped['at'], reason=skipped['finding'], branch=skipped['branch'],
                                  environment=skipped.get('environment'), seq=skipped['seq'],
                                  cause=skipped['cause'], suspect_defect=skipped['suspect_defect']))
        return sorted(items, key=lambda item: item['seq'], reverse=True)


def derive(scene, records):
    """单个场景的状态。records 为当前指纹上参与推导的记录（新到旧）；带出状态所取记录的分支、环境与时间。"""
    if scene.get('status') == 'draft':
        return dict(state='draft', reason='草稿，确认后才进入执行', branch=None, environment=None, at=None)
    if not records:
        return dict(state='not-run', reason='当前内容还没有结果', branch=None, environment=None, at=None)
    latest = records[0]
    if latest['status'] == 'changed':
        reason = manual_reason(latest) + '；按新需求修改场景文件后回到未执行'
    elif latest['status'] == 'pass':
        reason = ''
    elif latest['kind'] == 'manual':
        reason = manual_reason(latest)
    else:
        reason = latest.get('finding') or ''
    return dict(state=latest['status'], reason=reason, result=latest['id'], branch=latest['branch'],
                environment=latest.get('environment'), at=latest['executed_at'])


def draft_reviews(db, product, scenes):
    """草稿场景的审阅状态：场景键 → {state, label, approvers, approvals}。

    approvals 是当前指纹上未撤销的同意（按登记先后），approvers 是其中的同意人（去重）。db 是业务记录库。
    """
    drafts = {key: scene for key, scene in scenes.items() if scene.get('status') == 'draft'}
    if not drafts:
        return {}
    # 场景的批注跟着场景编号走（target 为编号）；整份文件的批注（target 为 file）不算在单条场景上。
    annotated = {row['target'] for row in db.execute(
        "SELECT target FROM annotations WHERE product=? AND status='open' AND target<>'file'", (product,))}
    active = {}
    for row in db.execute('SELECT id, scenario, fingerprint, approved_by, approved_at FROM draft_approvals '
                          'WHERE product=? AND revoked_at IS NULL ORDER BY id', (product,)):
        active.setdefault((row['scenario'], row['fingerprint']), []).append(dict(row))
    result = {}
    for key, scene in drafts.items():
        approvals = active.get((scene['id'], scene['fingerprint']), [])
        state = 'annotated' if scene['id'] in annotated else 'approved' if approvals else 'pending'
        result[key] = dict(state=state, label=DRAFT_REVIEW[state], approvals=approvals,
                           approvers=list(dict.fromkeys(a['approved_by'] for a in approvals)))
    return result


def shipping(book, scene, info, results):
    """场景相对上线记录的位置：(release, leftover)。

    release：当前内容所在的最近一次上线（已上线），或它上一版所在的上线（口径变更，带 changed=True），或 None（新增）。
    leftover：上线遗留的说法；已上线、现在不是通过、上线之后也没有新结果时给出，否则为 None。"""
    shipped = book.releases.shipped(scene['id'], scene['fingerprint'])
    if shipped is None:
        previous = book.releases.previous(scene['id'])
        return (dict(previous, changed=True) if previous else None), None
    release = dict(shipped, changed=False)
    if info['state'] in ('pass', 'draft') or (results and results[0]['seq'] > shipped['seq']):
        return release, None
    # 人工整体验收的上线：上线时没有结论的只写整体验收；上线时有失败、受阻等结论的照实带上，不让整体验收盖住它。
    then = f"上线时{LABELS.get(shipped['state'], shipped['state'])}"
    label = f'{SHIPPED}，{then}' if not shipped['human_accepted'] else (
        f'{SHIPPED}，人工整体验收' + ('' if shipped['state'] == 'not-run' else f'（{then}）'))
    return release, dict(release=shipped['id'], name=shipped['name'], at=shipped['at'], state=shipped['state'],
                         human_accepted=shipped['human_accepted'], label=label)


def scope_of(book, value):
    """范围参数 → dict(kind, label[, release])：current（本迭代）、all（全部，不给时也是）、release:<上线编号>（某次上线）。"""
    if value in (None, '', 'all'):
        return dict(kind='all', label=SCOPES['all'])
    if value == 'current':
        return dict(kind='current', label=SCOPES['current'])
    found = SCOPE_RELEASE.fullmatch(value) if isinstance(value, str) else None
    release = book.releases.items.get(int(found[1])) if found else None
    if release is None:
        raise ValueError(f'范围应为 current（本迭代）、all（全部）或 release:<上线编号>（见 sop-board release list）：{value}')
    return dict(kind='release', release=release['id'], label=f"上线 #{release['id']} {release['name']}")


def narrow(book, scenes, scope):
    """按范围取场景：本迭代是当前内容没上线过的（新增与口径变更，含草稿）；某次上线是当前内容由那次上线带上线的。"""
    if scope['kind'] == 'all':
        return scenes
    if scope['kind'] == 'current':
        return {key: scene for key, scene in scenes.items() if book.releases.shipped(scene['id'], scene['fingerprint']) is None}
    members = book.releases.members[scope['release']]
    return {key: scene for key, scene in scenes.items() if (scene['id'], scene['fingerprint']) in members}


def iteration(book, scenes):
    """全部场景相对上线记录的分布：本迭代新增、本迭代口径变更、已上线。没有上线记录时都算新增。"""
    counts = dict(new=0, changed=0, shipped=0)
    for scene in scenes.values():
        if book.releases.shipped(scene['id'], scene['fingerprint']):
            counts['shipped'] += 1
        elif book.releases.previous(scene['id']):
            counts['changed'] += 1
        else:
            counts['new'] += 1
    return counts


def board(book, scenes, *, guards=None, guard_index=None, reviews=None):
    """全部场景的状态与计数。guards：场景键 → 守护索引条目（guards.entries_for）；guard_index：索引问题或 None。"""
    reviews = reviews or {}
    guards = guards or {}
    items, counts = {}, {state: 0 for state in ORDER}
    counts['disposed'] = dict.fromkeys(dispositions.LABELS, 0)
    counts['shipped'] = 0
    draft_counts = {state: 0 for state in DRAFT_REVIEW}
    distill = review = reserved = 0
    gaps = {}
    for scene_key, scene in scenes.items():
        results = book.select((scene['id'], scene['fingerprint']))
        info = derive(scene, results)
        disposition = book.dispositions.get(scene_key, {}).get(book.viewer.branch) if info['state'] != 'draft' else None
        info['disposition'] = disposition
        info['release'], info['leftover'] = shipping(book, scene, info, results)
        info['label'] = LABELS[info['state']]
        info['guard'] = guards.get(scene_key)
        # 沉淀的前提：状态为通过，参与推导的记录中有经真实入口的 Agent 独立通过。
        info['accepted'] = bool(info['state'] == 'pass' and independent_pass(results))
        info['distill'] = info['accepted'] and not (info['guard'] and not info['guard']['stale'])
        info['review'] = info['state'] == 'pass' and accepted(results[0])
        # 带保留的通过：最新结果通过但写了保留意见（替代入口、只核对一部分、重试后才成）。状态仍是通过，另给徽标与计数。
        info['reservation'] = (results[0].get('reservation') or None) if info['state'] == 'pass' and results else None
        if (info['state'] == 'blocked' and results and results[0].get('cause') == 'precondition' and results[0].get('gap')
                and not disposition and not info['leftover']):
            gaps.setdefault(results[0]['gap'].strip(), []).append(scene_key)
        if scene_key in reviews:
            info['draft_review'] = reviews[scene_key]
            draft_counts[reviews[scene_key]['state']] += 1
        if disposition:
            counts['disposed'][disposition['kind']] += 1
        elif info['leftover']:
            counts['shipped'] += 1
        else:
            counts[info['state']] += 1
        distill += info['distill']
        review += info['review']
        reserved += bool(info['reservation'])
        items[scene_key] = info
    # 上线遗留与受阻缺口一样不列进“卡住”：它们已不在待验范围里，等人处理的条目仍留在待人处理页。
    held = [item for key, scene in scenes.items() if not items[key]['leftover']
            for item in book.hold_items(key, scene['fingerprint'])]
    held.sort(key=lambda item: (not item['suspect_defect'], item['key'], item['attention']))
    return dict(items=items, counts=counts, distill=distill, review=review, reserved=reserved, total=len(scenes),
                draft_review=draft_counts, held=held, book=book, filters=dict(book.filters), branches=book.branches,
                environments=book.environments, releases=book.releases.listing(),
                guard_index=guard_index,
                gaps=[dict(gap=gap, scenarios=sorted(keys)) for gap, keys in sorted(gaps.items(), key=lambda item: (-len(item[1]), item[0]))])


def confirmation(rows, *, only=None):
    """Agent 独立通过的人工复核：样本 → of_result 指向它的最近一条人工通过或不通过，不比较快照。

    只有阻塞或需求变更的样本记为未决（取最近一条），不进分母。rows 按序号旧到新。only 只统计满足条件的样本。
    """
    samples = {row['id']: row for row in rows if accepted(row) and (only is None or only(row))}
    verdicts, undecided = {}, {}
    for row in rows:
        sample = samples.get(row['of_result']) if row['kind'] == 'manual' else None
        if sample is None:
            continue
        (verdicts if row['status'] in ('pass', 'fail') else undecided)[sample['id']] = row
    undecided = {k: v for k, v in undecided.items() if k not in verdicts}
    misjudgments = [dict(scenario=samples[k]['scenario'], fingerprint=samples[k]['fingerprint'],
                         result=k, run=samples[k]['work'], executor=samples[k]['executor'], agent_at=samples[k]['executed_at'],
                         machine=samples[k]['machine'], branch=samples[k]['branch'], environment=samples[k].get('environment'),
                         mark=m['id'], marked_at=m['executed_at'], marked_by=m['marked_by'], defect=m['defect'], note=m['note'])
                    for k, m in sorted(verdicts.items(), key=lambda item: item[1]['seq']) if m['status'] == 'fail']
    counts = {}
    for row in undecided.values():
        counts[row['status']] = counts.get(row['status'], 0) + 1
    return dict(samples=len(samples), reviewed=len(verdicts),
                confirmed=sum(m['status'] == 'pass' for m in verdicts.values()),
                undecided=counts, misjudgments=misjudgments)


def statistics(book):
    """Agent 通过率、一次通过率、人工复测覆盖、人工确认率与独立性计数，只用参与本看板推导的记录。

    前四项按各指纹最新结果；人工确认率按全部 Agent 独立通过样本（见 confirmation）。
    """
    rows = book.participating()
    first, latest_agent, manual = {}, {}, {}
    for row in rows:
        identity = (row['scenario'], row['fingerprint'])
        if row['kind'] == 'agent':
            first.setdefault(identity, row)
            latest_agent[identity] = row
        else:
            manual[identity] = row

    def ratio(numerator, denominator):
        return dict(numerator=numerator, denominator=denominator,
                    value=round(numerator / denominator, 4) if denominator else None)
    decided = [r for r in latest_agent.values() if r['status'] in ('pass', 'fail')]
    first_decided = [r for r in first.values() if r['status'] in ('pass', 'fail')]
    independence_counts = {}
    for row in latest_agent.values():
        independence_counts[row['independence'] or 'undeclared'] = independence_counts.get(row['independence'] or 'undeclared', 0) + 1
    review = confirmation(rows)
    with_reservation = confirmation(rows, only=lambda row: bool(row.get('reservation')))
    clean = confirmation(rows, only=lambda row: not row.get('reservation'))
    return dict(agent_pass_rate=ratio(sum(r['status'] == 'pass' for r in decided), len(decided)),
                first_pass_rate=ratio(sum(r['status'] == 'pass' for r in first_decided), len(first_decided)),
                manual_coverage=ratio(sum(1 for k in latest_agent if k in manual), len(latest_agent)),
                manual_pass_rate=ratio(sum(r['status'] == 'pass' for r in manual.values()), len(manual)),
                agent_confirm_rate=ratio(review['confirmed'], review['reviewed']),
                agent_confirm_rate_reserved=ratio(with_reservation['confirmed'], with_reservation['reviewed']),
                agent_confirm_rate_clean=ratio(clean['confirmed'], clean['reviewed']),
                agent_review_coverage=ratio(review['reviewed'], review['samples']),
                review_undecided=review['undecided'], misjudgments=review['misjudgments'],
                independence=independence_counts)
