"""sop-board 命令行：所有 Agent 工作与本机操作的唯一入口。

除 status 的文字输出与 guide 外，命令都输出 JSON：成功退出 0，业务失败退出 1（ok: false），参数错误退出 2。
"""
import argparse
from dataclasses import dataclass
from datetime import datetime
from importlib import metadata
from importlib.resources import files
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from . import checkouts, config, dispositions, doubts, gitops, scenarios, sources, status
from .errors import APIError
from .store import Store


@dataclass
class Context:
    project: config.Project
    store: Store
    checkout: checkouts.Checkout


GROUPS = {
    '搭建': {'init': '登记项目与仓库', 'guide': '完整搭建指引', 'check': '校验配置、拉起环境并核对浏览器运行时',
             'operator': '查看或设置本机操作者', 'skills': '安装随包技能到 Codex 与 Claude Code',
             'serve': '在终端启动看板守护进程（网页、环境、浏览器、无头会话）',
             'stop': '停止看板守护进程（ego 里的身份任务空间保留）',
             'restart': '换一个看板守护进程，浏览器、会话与进行中的运行不受影响',
             'status': '查看场景状态与待处理事项', 'database': '升级业务记录库'},
    '检出': {'checkout': '列出、查看、建立或移除 main 与 worktree 检出'},
    '执行': {'activity': '查看本机项目是否有活动', 'env': '按检出启停产品环境，查看各服务状态，运行中停启单个服务', 'browser': '管理 ego 身份浏览器，经看板操作页面',
             'run': '准备、提交、启动执行会话', 'mark': '登记人工复测结论',
             'launch': '查看或停止本机无头会话', 'disposition': '设置、撤销或查看本分支的场景处置',
             'scenario': '按场景查询当前状态与取证历史', 'release': '登记上线，查看上线记录',
             'inflight': '查看别的分支与检出正在改的规则与场景，合并分支前列出两边都改过的',
             'rule': '查线上口径：线上分支上的业务规则、变更经过、谁正在改、验证它的场景',
             'doubt': '口径存疑：提出、查看、转达人的决定、写回后关闭'},
    '沉淀': {'distill': '把独立通过的场景沉淀为测试，登记进守护索引'},
    '编写': {'inbox': '处理测试同学上传的用例与 SOP', 'choice': '登记和答复要定的事',
             'summary': '本检出要定的事和结果', 'sop': '编写业务 SOP', 'draft': '编写、核对场景和说明'},
    '其他': {'fixtures': '前置数据配方与测试数据现状', 'identity': '身份使用计数',
             'attention': '待人处理', 'note': '产品备注', 'change': '运行中的临时改动', 'report': '导出报告与证据'},
}


def version():
    from . import updates
    try:
        distribution = metadata.distribution('sop-board')
        direct = json.loads(distribution.read_text('direct_url.json') or '{}')
        source = direct.get('url') or str(distribution.locate_file(''))
        commit = (direct.get('vcs_info') or {}).get('commit_id')
        return '\n'.join([f'sop-board {distribution.version}', f'安装来源：{source}', *([f'所装提交：{commit[:7]}'] if commit else []),
                          f'代码位置：{Path(__file__).resolve().parent}', updates.describe(config.HOME)])
    except metadata.PackageNotFoundError:
        root = Path(__file__).resolve().parents[2]
        found = re.search(r'^version = "([^"]+)"', (root / 'pyproject.toml').read_text(), re.M)
        return f'sop-board {found[1] if found else "?"}\n安装来源：源码 {root}'


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def fail(code, problems, status=1, **details):
    emit(dict(ok=False, error_code=code, problems=problems, **details))
    return status


def common(parser):
    parser.add_argument('--project', '-p', help='项目名称（缺省按当前目录所在仓库查找）')
    parser.add_argument('--data', help='项目数据目录所在的根目录（缺省 ~/.sop-board）')
    parser.add_argument('--checkout', '-c', help='检出名称（缺省按当前目录识别，main 为登记路径）')
    if not any(action.dest == 'json' for action in parser._actions):
        parser.add_argument('--json', action='store_true', help='输出 JSON（status、source diff、draft show 和 summary 用此选项查看结构化数据）')
    return parser


def project_name(args):
    return getattr(args, 'name_or_project', None) or getattr(args, 'project', None)


def load(args, *, require=True):
    data = config.resolve_data(project_name(args), getattr(args, 'data', None))
    project = config.Project(data)
    if require:
        project.require()
    store = Store(project)
    checkout = checkouts.current(store, project, name=getattr(args, 'checkout', None))
    return Context(project, store, checkout)


def scene_board(context, active=None, scope=None, *, guide_tasks=False):
    """当前检出的场景与状态（从业务记录库推导）；active 是筛选条件（status.filters），筛选后只用符合条件的结论。

    scope 是查看范围（current、all、release:<上线编号>，见 status.scope_of）：给了本迭代或某次上线时，返回的场景与状态只含范围内的；
    不给时是全部，执行、标注与处置这些按场景编号操作的命令都不给。"""
    from . import guards, inflight, online, sop_rules, review
    project, checkout = context.project, context.checkout
    directory = checkout.scenarios_dir(project, readable=True)
    found = scenarios.scan(directory, set(project.entries)) if directory else dict(files={}, scenarios={})
    # 已经不用人处理的卡住项先自动关闭（场景这一版有了结论、或本检出的场景内容改了），再推导状态。
    from . import ledger
    ledger.close_moot_holds(context.store, checkout.name,
                            found['scenarios'] if directory and not scenarios.invalid_files(found) else None)
    view = status.viewer(context)
    index, problem = guards.read(context) if directory else ({}, None)
    # 进行中的改动以线上分支为比较的底；没有声明线上分支时不登记，声明了但这次读不到时不动已登记的。
    can_compare = directory is not None and project.configured
    if can_compare:
        base, note, reason = online.baseline(project, checkout.paths[project.scenario_repo])
    else:
        base, reason = None, None
        note = '项目配置不合格，保留已登记的分支改动' if directory and project.online_branch else None
    unreadable = base is None and bool(directory and project.online_branch)
    rules = sop_rules.scan(directory)
    known = review.known_scenes(context, base) if directory else ()
    with context.store.records() as db:
        book = status.Book(db, view, active)
        checks, _ = review.assess(db, context.store.product, found['scenarios'], rules, base, known)
        tasks = {}
        if guide_tasks:
            from . import overview
            tasks = review.status_tasks(context, db, found['scenarios'], rules, checks)
            tasks['choices'] = overview.decisions(db, context.store.product, view.branch, rules, base)['choices']
        registered, others = inflight.partition(inflight.load(db, view.product), view)
    others = inflight.live(others, base)
    # 本检出进行中的改动随内容同步到业务记录库，别处据此知道谁在改哪条规则与场景；有不合格的文件时先不动已登记的。
    mine = registered if unreadable else inflight.current(rules, found['scenarios'], base, view.branch)
    if can_compare and not unreadable and not scenarios.invalid_files(found) and inflight.stale(mine, registered, view.branch):
        inflight.sync(context.store, view, mine, registered, by=config.operator())
    changes = inflight.View(mine, others, found['scenarios'], rules, book.names, base=base, note=note, reason=reason)
    selected = status.scope_of(book, scope)
    all_scenes = found['scenarios']
    spread = status.iteration(context, book, all_scenes, base, mine, registered, others)
    if selected['kind'] != 'all':
        found = dict(found, scenarios=status.narrow(book, found['scenarios'], selected))
    derived = status.board(book, found['scenarios'], guards=guards.entries_for(index, found['scenarios']),
                           guard_index=problem)
    if guide_tasks:
        full = derived if selected['kind'] == 'all' or not derived['releases'] else status.board(book, all_scenes)
        derived['shipped_queue'] = sorted(k for k, v in full['items'].items() if v['leftover'] and not v['disposition'])
        derived['counts']['shipped'] = len(derived['shipped_queue'])
    derived.update(tasks)
    derived['to_check'] = [ref for ref, state in checks.items() if state == 'unchecked']
    derived['online_warning'] = reason
    for key, info in derived['items'].items():
        info['inflight_elsewhere'] = changes.flags('scenario', key)
    derived.update(scope=selected, iteration=spread, inflight=changes)
    return found, derived


# 筛选字段在 CLI 上的参数名（与 run prepare 的 --env 一致）；缺省同字段名。
FILTER_FLAGS = {'environment': 'env'}


def filter_args(args):
    """CLI 的筛选参数（--branch、--env）→ 筛选条件。"""
    return status.filters(**{field: getattr(args, 'filter_' + field, None) for field in status.FILTER_FIELDS})


def add_scope_arg(parser):
    parser.add_argument('--scope', default='current', metavar='范围',
                        help='列出哪些场景：current（本迭代，缺省）、all（全部）、release:<上线编号>（那次上线的）')


def add_filter_args(parser):
    for field, label in status.FILTER_FIELDS.items():
        parser.add_argument('--' + FILTER_FLAGS.get(field, field), dest='filter_' + field,
                            help=f'只用这个{label}上的结论推导状态与统计')


# ---- 命令 ----

def cmd_init(args):
    """init <名称> <仓库>…：登记新项目。init <项目> [--join <ID> | --new [--product 名称]]：对已登记、写了 shared_database 的项目
    列出共享库里的产品，或加入、新建产品（绑定记在本机 project.json）。"""
    if args.join and args.new:
        return fail('invalid-arguments', [dict(field='join', problem='--join 与 --new 只能给一个：加入已有产品用 --join <ID>，新建用 --new')], 2)
    if args.product and not args.new:
        return fail('invalid-arguments', [dict(field='product', problem='--product 只配合 --new 使用')], 2)
    if args.repos:
        if args.join or args.new:
            return fail('invalid-arguments', [dict(field='repos', problem=(
                '登记新项目时不能同时绑定产品：先登记，在 config.yaml 写好 shared_database，再运行 sop-board init <项目> --join|--new'))], 2)
        data, identities = config.initialize(args.name, args.repos, args.data)
        Store(config.Project(data))
        emit(dict(ok=True, project=args.name, data=str(data), repositories=identities,
                  next=f'在 {data}/config.yaml 写好 scenarios、entries 与 environments（看板拉起的本机环境写 environments.本机.adapter，已经部署好的环境写入口地址），启动 sop-board serve 后运行 sop-board check；'
                       '多人共享验收记录时再写 shared_database 并运行 sop-board init <项目> 选择产品'))
        return 0
    from . import products
    project = config.Project(config.resolve_data(args.name, args.data))
    result, code = products.init(project, join=args.join, new=args.new, name=args.product)
    emit(result)
    return code


def cmd_guide(args):
    print(files('sop_board').joinpath('guide.md').read_text(encoding='utf-8'))
    return 0


def cmd_operator(args):
    if args.action == 'set':
        if not args.name:
            return fail('operator-name-required', [dict(field='name', problem='请写出姓名')], 2)
        emit(dict(ok=True, operator=config.set_operator(' '.join(args.name))))
        return 0
    name = config.operator()
    emit(dict(ok=True, operator=name, source='sop-board operator' if config.operator_path().is_file() else 'git config user.name',
              hint=None if name else '运行 sop-board operator set <姓名>'))
    return 0


def cmd_checkout(args):
    if args.action == 'create':
        if not args.name:
            return fail('checkout-name-required', [dict(field='name', problem='请写出检出名称')], 2)
        project = config.Project(config.resolve_data(args.project, args.data)).require()
        store = Store(project)
        log = project.data / 'checkouts' / (args.name + '.log')
        created = checkouts.build(project, store, args.name, aliases=args.repo or None, base=args.base_ref, log=log)
        emit(dict(ok=True, checkout=created.public(local=True), log=str(log)))
        return 0
    context = load(args, require=False)
    with context.store.local() as db:
        rows = checkouts.active(db)
    if args.action == 'list':
        emit(dict(ok=True, current=context.checkout.name, checkouts=[
            dict(c.public(local=True), offset=c.offset(context.project)) for c in rows]))
        return 0
    name = args.name or context.checkout.name
    target = next((c for c in rows if c.name == name), None)
    if target is None:
        return fail('checkout-not-found', [dict(field='name', problem=f'检出不存在：{name}')])
    if args.action == 'remove':
        from . import envs
        envs.require_stopped(context, target)
        log = context.project.data / 'checkouts' / (target.name + '-cleanup.log')
        checkouts.destroy(context.project, context.store, target, log=log)
        from . import inflight
        with context.store.records_tx() as db:
            inflight.forget(db, context.store.product, context.store.machine['id'], target.name)
        emit(dict(ok=True, removed=target.name, log=str(log)))
        return 0
    directory = target.scenarios_dir(context.project)
    emit(dict(ok=True, checkout=dict(target.public(local=True), offset=target.offset(context.project),
                                     scenarios=str(directory) if directory else None,
                                     branches={a: gitops.branch(p) for a, p in target.paths.items()})))
    return 0


def cmd_status(args):
    from . import daemon, updates
    context = load(args, require=False)
    project = context.project
    board = daemon.wait_restart(project)
    home_url = board['url'] + checkouts.home_path(project, context.checkout.name) if board['running'] else None
    result = dict(ok=True, project=project.name, home_url=home_url, operator=config.operator(), checkout=context.checkout.public(local=True),
                  configured=project.configured, problems=project.problems, notices=project.recovery_notices(),
                  daemon=dict(board, command=project.serve_command()), held=[],
                  # 更新建议只给 Agent 用的 JSON：会话入口顺带查，由 Agent 转告（见 updates）。
                  update=updates.notice(project.data.parent, restart=project.serve_command('restart') if board['running'] else None)
                  if args.json else None)
    try:
        with context.store.records():
            pass
    except APIError as error:
        result.update(ok=False, error_code=error.code, problems=project.problems + error.problems, **error.details)
        emit(result)
        return 1
    try:
        active = filter_args(args)
    except ValueError as error:
        return fail('invalid-arguments', [dict(field='filter', problem=str(error))], 2)
    result.update(counts=dict(disposed=dict.fromkeys(dispositions.LABELS, 0)), disposed=[])
    show_scenes = project.configured or context.checkout.scenarios_dir(project, readable=True) is not None
    if show_scenes:
        try:
            found, derived = scene_board(context, active, args.scope, guide_tasks=True)
        except ValueError as error:
            return fail('invalid-arguments', [dict(field='scope', problem=str(error))], 2)
        store = context.store
        leftover = set(derived['shipped_queue'])
        result.update(choices=derived['choices'], guides_to_write=derived['guides_to_write'], guides_to_check=derived['guides_to_check'])
        result.update(product=dict(id=store.product, name=store.product_name(), shared=bool(store.shared)),
                      scope=derived['scope'], iteration=derived['iteration'], releases=derived['releases'],
                      inflight=derived['inflight'].summary(), doubts=doubts.counts_for(store), shipped_queue=sorted(leftover),
                      machine=store.machine['name'], branch=checkouts.branch_of(project, context.checkout),
                      environments=project.public_environments(),
                      latest={k: dict(status=v['state'], branch=v['branch'], environment=v['environment'], at=v['at'])
                              for k, v in sorted(derived['items'].items()) if v.get('at')},
                      filters=derived['filters'], counts=derived['counts'], distill=derived['distill'], review=derived['review'],
                      reserved=derived['reserved'], gaps=derived['gaps'], total=derived['total'],
                      disposed=dispositions.listed(derived['items']), held=derived['held'],
                      to_check=derived['to_check'], unchecked=len(derived['to_check']),
                      queues={state: sorted(k for k, v in derived['items'].items()
                                            if v['state'] == state and not v['disposition'] and k not in leftover)
                              for state in ('fail', 'blocked', 'not-run')},
                      distill_queue=sorted(k for k, v in derived['items'].items() if v['distill']),
                      # 待人工复核里带保留的排前：它们最需要人看。
                      review_queue=sorted((k for k, v in derived['items'].items() if v['review']),
                                          key=lambda k: (not derived['items'][k]['reservation'], k)),
                      reserved_queue=sorted(k for k, v in derived['items'].items() if v['reservation']),
                      distilled={k: dict(tests=v['guard']['tests'], stale=v['guard']['stale'])
                                 for k, v in sorted(derived['items'].items()) if v['guard']},
                      guard_index=derived['guard_index'],
                      invalid_files={name: info['problems'] for name, info in found['files'].items() if info['problems']},
                      source_prompts=sources.prompts(context, fresh=True))
        from . import ledger
        with context.store.records() as db:
            from . import notes as product_notes
            size = product_notes.product_chars(db, context.store)
            waiting = product_notes.awaiting(db, context.store)
            result['product_notes'] = dict(chars=size, limit=product_notes.PRODUCT_LIMIT, **waiting)
            if size > product_notes.PRODUCT_LIMIT:
                result['notices'].append(dict(field='notes', problem=product_notes.budget(db, context.store, 'product')[0]['problem']))
            reminder = product_notes.notice(waiting)
            if reminder:
                result['notices'].append(dict(field='notes', problem=reminder))
            result['attention'] = ledger.open_attention(db, context.store, local=True, checkout=context.checkout.name,
                                                        scenes=found['scenarios'])
    if args.json:
        emit(result)
        return 0
    decisions = result.get('choices')
    if decisions and any(decisions.values()):
        print(f"要使用者定 {len(decisions['waiting'])} 件，还没看过 {len(decisions['unseen'])} 件，"
              f"要照资料改 {len(decisions['to_fix'])} 处，待写进规则 {len(decisions['to_write'])} 件")
    for item in result['notices']:
        print(f"{item['field']}：{item['problem']}")
    print(f"项目 {project.name} · 检出 {context.checkout.name} · 操作者 {result['operator'] or '未设置'}"
          + (f" · 产品 {result['product']['name']}（{result['product']['id']}，共享库）" if result.get('product', {}).get('shared') else '')
          + (f" · 分支 {result['branch']}" if result.get('branch') else '')
          + (f" · 筛选 {status.describe_filters(result['filters'])}" if result.get('filters') else ''))
    if not show_scenes:
        daemon_state = result['daemon']
        print('看板守护进程：' + (f"运行中 {home_url}" if daemon_state['running']
                               else f'未运行（启动命令 {project.serve_command()}）'))
    if not project.configured:
        print('配置不合格：')
        for item in project.problems:
            print(f"  {item['field']}：{item['problem']}")
    if not show_scenes:
        return 0
    from .time_format import local_time
    counts = result['counts']
    parts = [f"{status.LABELS[s]} {counts[s]}" for s in status.ORDER if counts[s]] + [
        *([f"{status.SHIPPED}（上线遗留）{counts['shipped']}"] if counts['shipped'] else []),
        f"由人验收 {counts['disposed']['human']}", f"搁置 {counts['disposed']['shelved']}",
        f"待沉淀 {result['distill']}", f"待人工复核 {result['review']}", f"带保留的通过 {result['reserved']}"]
    print(f"场景 {result['total']} 条" + (f"（范围：{result['scope']['label']}）" if result['scope']['kind'] != 'all' else '')
          + '：' + '；'.join(parts))
    if result['releases']:
        latest, spread = result['releases'][0], result['iteration']
        print(f"上线记录 {len(result['releases'])} 次，最近一次 #{latest['id']} {latest['name']}（{local_time(latest['at'])}）："
              f"本迭代 {spread['new'] + spread['changed']} 条（新增 {spread['new']}、口径变更 {spread['changed']}），已上线 {spread['shipped']} 条")
    for line in inflight_lines(result['inflight']):
        print(line)
    if result['doubts']['open'] or result['doubts']['decided']:
        print(f"口径存疑：{result['doubts']['open']} 条等人决定，{result['doubts']['decided']} 条已决定待写回（sop-board doubt list）")
    for line in (result['source_prompts'] or {}).get('text', []):
        print(line)
    print('环境：' + ('、'.join(e['name'] + ('（看板拉起）' if e['local'] else '') + (f"：{e['about']}" if e['about'] else '')
                              for e in result['environments']) or '没有声明'))
    taken = {}
    for item in result['latest'].values():
        label = f"环境 {item['environment']}" if item['environment'] else status.environment_label(None)
        taken[label] = taken.get(label, 0) + 1
    if taken:
        print('状态所取的结论：' + '；'.join(f'{name} {count} 条' for name, count in sorted(taken.items())))

    def origin(key):
        """状态所取结论的分支、环境与时间（同 latest）；未执行没有。"""
        item = result['latest'].get(key)
        if not item:
            return ''
        where = f"环境 {item['environment']}" if item['environment'] else status.environment_label(None)
        return f"：分支 {status.branch_label(item['branch'])} · {where} · {local_time(item['at'])}"
    for item in result['disposed']:
        print(f"  {item['key']}（{dispositions.LABELS[item['kind']]}，{status.LABELS[item['status']]}{origin(item['key'])}）"
              f"：{item['reason']}，{item['by']}，{local_time(item['at'])}")
    if result['filters']:
        # 带筛选时逐条列出符合条件的结论（含通过），每条带分支、环境与时间。
        for key, item in result['latest'].items():
            print(f"  {key}（{status.LABELS[item['status']]}{origin(key)}）")
    else:
        for state in ('fail', 'blocked'):
            for key in result['queues'][state]:
                print(f"  {key}（{status.LABELS[state]}{origin(key)}）")
    for item in result['held']:
        suspect = '，疑似缺陷' if item['suspect_defect'] else ''
        print(f"  {item['key']} 卡住（{item['cause']}{suspect}，待人处理 #{item['attention']}）：{item['finding']}")
    if result['unchecked']:
        print(f"待核对规则 {result['unchecked']} 条 " + '、'.join(result['to_check']))
    stale = [key for key, item in result['distilled'].items() if item['stale']]
    if stale:
        print('已沉淀、测试对应旧内容：' + '、'.join(stale))
    if result['guard_index']:
        print(f"守护索引不合格：{result['guard_index']['problem']}")
    for name, problems in result['invalid_files'].items():
        print(f'场景文件 {name} 不合格：' + '；'.join(p['problem'] for p in problems[:3]))
    daemon_state = result['daemon']
    print('看板守护进程：' + (f"运行中 {home_url}" if daemon_state['running'] else f'未运行（运行 {project.serve_command()}）'))
    for item in result['attention']:
        print(f"待人处理 #{item['id']} {item['kind']}：{item['text']}")
    return 0


def inflight_lines(summary):
    """status 的文字输出里“别处在改”的几行；别处没有在改时为空。没有比较的底（线上分支）时写明原因。"""
    if not summary['others']:
        return ['别处在改：不知道。' + summary['note']] if summary['note'] else []
    lines = ['别处在改：' + '；'.join(
        f"{group['machine']} · {group['checkout']}（分支 {status.branch_label(group['branch'])}"
        + (f"，{group['by']}" if group['by'] else '') + f"）规则 {group['rules']} 条、场景 {group['scenarios']} 条" for group in summary['others'])]
    for item in summary['both']:
        lines.append(f"  两边都改了{'规则' if item['kind'] == 'rule' else '场景'} {item['target']}（{item['title']}）："
                     + '分支 ' + '、'.join(dict.fromkeys(status.branch_label(other['branch']) for other in item['others'])))
    for item in summary['theirs_rule']:
        lines.append(f"  别处改了规则 {item['rule']}，本检出在这条规则下新增或改过场景："
                     + '、'.join(item['scenarios'][:8]) + (f" 等 {len(item['scenarios'])} 条" if len(item['scenarios']) > 8 else ''))
    for item in summary['mine_rule']:
        lines.append(f"  本检出改了规则 {item['rule']}，别处在这条规则下新增或改过场景："
                     + '、'.join(scene['scenario'] for scene in item['scenarios'][:8])
                     + (f" 等 {len(item['scenarios'])} 条" if len(item['scenarios']) > 8 else ''))
    if summary['both'] or summary['theirs_rule'] or summary['mine_rule']:
        lines.append('  三版内容：sop-board inflight conflicts')
    if summary['note']:
        lines.append('  ' + summary['note'])
    return lines


def cmd_inflight(args):
    from . import inflight
    context = load(args)
    if args.action == 'list':
        emit(inflight.listing(context, branch=args.branch, kind=args.kind))
    elif args.action == 'show':
        if not args.target:
            return fail('invalid-arguments', [dict(field='target', problem='show 需要场景编号或规则引用（<SOP 文件>.md#R<n>）')], 2)
        emit(inflight.show(context, args.target))
    else:
        emit(inflight.conflicts_for(context, branch=args.branch))
    return 0


def cmd_rule(args):
    """线上口径：读线上分支上的业务规则，与当前检出在哪个分支无关。"""
    from . import online
    context = load(args)
    if getattr(args, 'fetch', False):
        online.refresh(context.project, force=True)
    if args.action == 'list':
        emit(online.catalog(context, sop=getattr(args, 'sop', None)))
    elif args.action == 'search':
        emit(online.search(context, ' '.join(args.words), limit=args.limit))
    else:
        emit(online.show(context, args.ref))
    return 0


def cmd_doubt(args):
    context = load(args, require=False)
    if args.action == 'list':
        state = getattr(args, 'state', 'pending')
        emit(doubts.listing(context, state=None if state == 'all' else state, rule=getattr(args, 'rule', None)))
    elif args.action == 'show':
        emit(doubts.show(context, args.id))
    elif args.action == 'raise':
        emit(doubts.raise_doubt(context, title=args.title, text=args.text, by=signer(args), via='cli', rule=getattr(args, 'rule', None)))
    elif args.action == 'decide':
        # 决定只由人做：命令用于转达使用者在对话里说的决定，署名写做决定的人。
        emit(doubts.decide(context.store, args.id, args.text, by=signer(args)))
    else:
        emit(doubts.close(context.store, args.ids, by=signer(args), note=getattr(args, 'note', None)))
    return 0


def cmd_database(args):
    from .store import upgrade_records
    from .redaction import redact
    root = config.resolve_data(project_name(args), args.data)
    project = config.Project(root, database_only=True)
    try:
        emit(upgrade_records(project, dry_run=args.dry_run))
    except database_errors() as error:
        problem = redact(f'{type(error).__name__}: {error}'.encode(), ()).decode()
        return fail('database-error', [dict(field='database', problem=problem)])
    return 0


def cmd_disposition(args):
    context = load(args)
    if args.action == 'list':
        _, derived = scene_board(context)
        emit(dict(ok=True, branch=derived['book'].viewer.branch, dispositions=dispositions.listed(derived['items'])))
    elif args.action == 'clear':
        emit(dispositions.change(context, args.keys, clear=True))
    else:
        emit(dispositions.change(context, args.keys, kind=args.kind, reason=args.reason))
    return 0


def cmd_release(args):
    from . import releases
    context = load(args)
    if args.action == 'add':
        emit(releases.add(context, args.name, note=getattr(args, 'note', None), human_accepted=getattr(args, 'human_accepted', False),
                          branch=getattr(args, 'branch', None), ref=getattr(args, 'ref', None)))
    elif args.action == 'list':
        with context.store.records() as db:
            emit(dict(ok=True, releases=releases.load(db, context.store.product).listing()))
    elif args.action == 'show':
        emit(releases.show(context, args.release, scenario=getattr(args, 'scenario', None)))
    else:
        emit(releases.remove(context, args.release))
    return 0


def cmd_scenario(args):
    from . import scene_query
    filters = {}
    if args.action == 'list':
        for name in ('status', 'file', 'since', 'ref', 'text'):
            values = getattr(args, name)
            if values and len(values) > 1:
                return fail('invalid-arguments', [dict(field=name, problem=f'--{name} 至多给出一次')], 2)
            filters['state' if name == 'status' else name] = values[0] if values else None
        if filters['state'] is not None and filters['state'] not in (*status.LABELS, 'shipped'):
            return fail('invalid-arguments', [dict(field='status', problem='未知状态：' + filters['state'])], 2)
        if filters['since'] is not None:
            try:
                if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', filters['since']):
                    raise ValueError
                filters['since'] = datetime.strptime(filters['since'], '%Y-%m-%d').astimezone()
            except (ValueError, OverflowError, OSError):
                return fail('invalid-arguments', [dict(field='since', problem='日期须为有效的 YYYY-MM-DD')], 2)
        if filters['text'] is not None:
            if not filters['text'].strip():
                return fail('invalid-arguments', [dict(field='text', problem='搜索文字不能为空白')], 2)
            filters['text'] = filters['text'].casefold()
    try:
        active = filter_args(args)
    except ValueError as error:
        return fail('invalid-arguments', [dict(field='branch', problem=str(error))], 2)
    context = load(args)
    try:
        found, derived = scene_board(context, active, getattr(args, 'scope', None))
    except ValueError as error:
        return fail('invalid-arguments', [dict(field='scope', problem=str(error))], 2)
    if args.action == 'show':
        emit(scene_query.show(context, args.key, found, derived))
    else:
        emit(scene_query.listing(context, found, derived, **filters))
    return 0


def cmd_serve(args):
    from . import server
    project = config.Project(config.resolve_data(project_name(args), args.data))
    return server.serve(project, port=args.port, lan=args.lan, after_pid=args.after_pid)


def daemon_project(args):
    """stop 与 restart 只需要项目，不需要检出。"""
    from . import daemon
    project = config.Project(config.resolve_data(project_name(args), args.data))
    state = daemon.describe(project)
    if not state['running']:
        raise daemon.DaemonUnavailable(f'项目 {project.name} 的看板守护进程没有运行：启动用 {project.serve_command()}')
    return project, state


def cmd_stop(args):
    """正常停止看板：环境与启动的会话随之停止，ego 里的身份任务空间保留。"""
    from . import daemon
    project, state = daemon_project(args)
    result = daemon.call(project, 'POST', '/local/stop', {})
    if not daemon.wait_exit(state['pid'], 600):
        return fail('daemon-stop-timeout', [dict(field='daemon', problem=
            f"等了 600 秒，看板守护进程（pid {state['pid']}）仍未退出；查看 {project.data / 'serve.log'} 或终端输出")])
    emit(dict(ok=True, project=project.name, stopped=state['pid'], kept_browsers=result.get('kept', [])))
    return 0


def cmd_restart(args):
    """换一个守护进程而不打断进行中的工作：浏览器、租约、启动的会话与 prepared 运行都保留，环境重新拉起。"""
    import os
    import time
    from . import daemon
    if 'CODEX_SANDBOX' in os.environ:
        return fail('sandboxed', [dict(field='environment', problem=
            '在 Codex 沙箱里重启的看板调用不了 ego 浏览器，启动的会话也读不到客户端的登录凭据；请使用者在终端运行 sop-board restart')])
    project, state = daemon_project(args)
    handed = daemon.call(project, 'POST', '/local/restart', {})
    if not daemon.wait_exit(state['pid'], 600):
        return fail('daemon-stop-timeout', [dict(field='daemon', problem=
            f"等了 600 秒，原来的看板守护进程（pid {state['pid']}）仍未退出；查看 {handed.get('log')}")])
    deadline = time.monotonic() + daemon.HANDOVER_SECONDS
    report, current = None, None
    while time.monotonic() < deadline:
        current = daemon.describe(project)
        if current['running'] and current['pid'] != state['pid']:
            try:
                report = daemon.call(project, 'GET', '/local/health').get('restart') or {}
            except daemon.DaemonUnavailable:
                report = None
            # 浏览器的认回核对最多十五秒；核对完再输出，环境可以还在拉起。
            if report is not None and not any(item['state'] == 'checking' for item in report.get('browsers', [])):
                break
        time.sleep(.5)
    if not (current and current['running'] and current['pid'] != state['pid']):
        return fail('daemon-not-running', [dict(field='daemon', problem=
            f"新的看板守护进程没有在 {daemon.HANDOVER_SECONDS} 秒内就绪；查看 {handed.get('log')}")])
    store = Store(project)
    try:
        home = checkouts.home_path(project, checkouts.recent(store, project)[0].name)
    finally:
        store.close()
    emit(dict(ok=True, home_url=current['url'] + home, project=project.name, previous_pid=state['pid'], pid=current['pid'], url=current['url'],
              lan=current['lan'], log=handed.get('log'),
              kept=dict(browsers=handed.get('browsers', []), launches=handed.get('launches', []), runs=handed.get('runs', [])),
              adopted=dict(browsers=(report or {}).get('browsers', []), launches=(report or {}).get('launches', [])),
              environments=(report or {}).get('environments', [dict(checkout=name, state='starting')
                                                               for name in handed.get('environments', [])])))
    return 0


def daemon_call(context, path, body=None, timeout=900):
    from . import daemon
    return daemon.call(context.project, 'POST', path, dict(body or {}, checkout=context.checkout.name), timeout=timeout)


def run_operation(context, run, operation, *, infer_service=False):
    from . import runs
    if run is None and infer_service:
        with context.store.local() as db:
            active = db.execute("SELECT id FROM local_work WHERE checkout=? AND kind='run' AND status='prepared'",
                                (context.checkout.id,)).fetchall()
        if len(active) == 1:
            run = active[0]['id']
    try:
        result = operation()
    except daemon_module().DaemonUnavailable as error:
        raise APIError(503, 'daemon-not-running', [dict(field='daemon', problem=str(error))],
                       warnings=runs.touch(context, run)) from error
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        if run is None:
            raise
        raise APIError(422, 'invalid', [dict(field='command', problem=str(error))],
                       warnings=runs.touch(context, run)) from error
    except APIError as error:
        if run is not None:
            error.details['warnings'] = runs.touch(context, run)
        raise
    if run is not None:
        result['warnings'] = runs.touch(context, run)
    return result


def cmd_env(args):
    from . import daemon, probes, progress, runs
    context = load(args)
    run = progress.run_number(args.run)
    if args.action == 'probe':
        entries = [context.project.entries[name] for name in set(args.entries or context.project.entries)
                   if name in context.project.entries]
        operation = lambda: daemon_call(context, '/local/env/probe', dict(entries=args.entries, run=run),
                                        timeout=900 + probes.timeout(entries))
    elif args.action in ('stop', 'start'):
        if len(args.entries) != 1:
            return fail('service-required', [dict(field='service', problem=f'请写出一个服务名：sop-board env {args.action} <服务>')], 2,
                        warnings=runs.touch(context, run))
        operation = lambda: daemon_call(context, '/local/env/service', dict(
            service=args.entries[0], action=args.action, operator=config.operator() or '本机', run=run))
    elif args.entries:
        return fail('invalid', [dict(field='service', problem=f'env {args.action} 不接受服务名；停启单个服务用 env stop|start <服务>')], 2,
                    warnings=runs.touch(context, run))
    elif args.action == 'status' and args.all:
        operation = lambda: daemon.call(context.project, 'POST', '/local/env/status', {})
    elif args.action in ('up', 'down', 'restart') and run is not None:
        # 在运行里启停：守护进程先核对运行所选的环境，别的环境返回 env-not-local，本机环境不动。
        operation = lambda: daemon_call(context, '/local/env/' + args.action, dict(run=run))
    else:
        operation = lambda: daemon_call(context, '/local/env/' + args.action)
    result = run_operation(context, run, operation, infer_service=args.action in ('stop', 'start'))
    emit(result)
    return 0 if result.get('ok') else 1


def cmd_activity(args):
    from . import activity
    try:
        data = config.resolve_data(args.project, args.data)
        code, result = activity.read(data)
    except (ValueError, OSError) as error:
        code, result = activity.unknown(args.project, str(error))
    if args.json:
        emit(result)
    else:
        activity.text(result)
    return code


def cmd_check(args):
    """校验配置；守护进程在运行时拉起当前检出的环境并探测就绪；核对浏览器运行时。"""
    from . import daemon
    context = load(args, require=False)
    project = context.project
    result = dict(ok=True, project=project.name, checkout=context.checkout.name, steps=[], notices=project.recovery_notices())

    def step(name, ok, detail):
        result['steps'].append(dict(step=name, ok=ok, detail=detail))
        result['ok'] = result['ok'] and ok
    step('配置', project.configured, project.problems or '合格')
    storage_ok = True
    if project.shared or project.shared_invalid:
        try:
            context.store.product
            with context.store.records():
                pass
            step('业务记录库', True, '连接与产品绑定合格')
        except APIError as error:
            storage_ok = False
            step('业务记录库', False, error.problems)
    if project.configured:
        # 本机以外的环境看板不启停：只列出名称、业务说明、入口地址与缺失的入口地址。
        from .envs import missing_addresses
        result['environments'] = [dict(name=e['name'], about=e['about'], local=e['local'],
                                       address_env={} if e['local'] else dict(e['addresses']),
                                       missing_address_env={} if e['local'] else missing_addresses(project, e['addresses']))
                                  for e in project.environments.values()]
    if project.configured and storage_ok:
        state = daemon.wait_restart(project)
        if not state['running']:
            step('环境', False, f'看板守护进程没有运行：先运行 sop-board serve --project {project.name}')
        elif project.local is None:
            step('环境', True, dict(state='external', environments=[e['name'] for e in result['environments']],
                                    note='项目没有声明环境“本机”：看板不启停任何环境，只用声明的入口地址'))
        elif (outside := external_run(context)) is not None:
            # 在本机以外环境的运行里（SOP_BOARD_RUN）：只核对配置与存储，不拉起本机环境。
            step('环境', True, dict(state='external', run=outside[0], environment=outside[1],
                                    note=f'运行 #{outside[0]} 选的是环境 {outside[1]}：看板不启停它，check 不拉起本机环境'))
        else:
            # 环境就绪以 adapter 输出就绪为准；没在运行的服务与缺失的入口地址只列出，不算失败。
            try:
                environment = daemon_call(context, '/local/env/up')['environment']
                result['not_running'] = environment.get('not_running', [])
                result['missing_address_env'] = environment.get('missing_address_env', {})
                step('环境', environment.get('state') == 'ready', dict(
                    state=environment.get('state'), address_env=environment.get('address_env', {}),
                    services=[dict(name=s['name'], about=s['about'], state=s['state'], label=s['label'])
                              for s in environment.get('services', [])],
                    not_running=result['not_running'], missing_address_env=result['missing_address_env'],
                    log=environment.get('log')))
            except (APIError, ValueError) as error:
                step('环境', False, getattr(error, 'problems', None) or str(error))
        for extra in CHECKS:
            extra(context, step)
    if not result['ok']:
        # 业务失败按通用约定带 error_code 与 problems（每个不合格项一条）；steps 照常给出三项的完整结果。
        result['error_code'] = 'check-failed'
        result['problems'] = [problem for item in result['steps'] if not item['ok'] for problem in check_problems(item)]
    emit(result)
    return 0 if result['ok'] else 1


def external_run(context):
    """运行环境里的 SOP_BOARD_RUN 指向本机以外环境的运行时返回 (运行编号, 环境名)，否则 None。"""
    from . import progress, runs
    run = progress.run_number(None)
    if run is None:
        return None
    with context.store.local() as db:
        row = db.execute("SELECT result FROM local_work WHERE id=? AND kind='run'", (run,)).fetchone()
    name = runs.environment_of(dict(row)) if row else None
    return (run, name) if name and name != config.LOCAL else None


def check_problems(item):
    """check 不合格的一项 → [{field, problem}]：配置问题逐条列出，其余写明该项的原因。"""
    detail = item['detail']
    if isinstance(detail, list) and all(isinstance(p, dict) and 'problem' in p for p in detail):
        return [dict(field=f"{item['step']}：{p.get('field') or ''}".rstrip('：'), problem=p['problem']) for p in detail] or [
            dict(field=item['step'], problem='不合格')]
    if isinstance(detail, dict):
        state = detail.get('state')
        return [dict(field=item['step'], problem=f'环境没有就绪（{state}）' if state else '不合格')]
    return [dict(field=item['step'], problem=str(detail))]


def check_browser(context, step):
    """身份浏览器是 ego 的任务空间：ego-browser 可用，身份声明的资料都在。"""
    from . import browsers
    from .entries import identity_profiles
    info = browsers.ego_info()
    if info is None:
        step('ego 浏览器', False, '没有找到 ego-browser 命令：安装 ego lite 后确认 ego-browser 在 PATH 上')
        return
    declared = identity_profiles(context.project.entries)
    try:
        reply = browsers.call(context.project, 'board', dict(op='status', names=[]),
                              session=browsers.session_id(context.project, 'board'))
    except browsers.EgoError as error:
        step('ego 浏览器', False, f'ego 没有应答：{error}')
        return
    known = {p['id'] for p in reply.get('profiles', [])} | {p['name'] for p in reply.get('profiles', [])}
    missing = sorted({profile for profile in declared.values() if profile not in known})
    undeclared = sorted(set(browsers.identity_order(context.project)) - set(declared))
    if missing or undeclared:
        problems = ([f"ego 里没有资料 {'、'.join(missing)}（请使用者在 ego 窗口里建立）"] if missing else []) + \
                   ([f"身份 {'、'.join(undeclared)} 没有声明 ego 资料（profile）"] if undeclared else [])
        step('ego 浏览器', False, '；'.join(problems))
    else:
        step('ego 浏览器', True, dict(cli=info['cli'], version=info['version'], profiles=declared))


CHECKS = [check_browser]


def cmd_run(args):
    from . import progress, runs
    from .launcher import runner_problem
    problem = runner_problem(args.runner, args.model, args.effort, kind=args.action)
    if problem:
        return fail('invalid-arguments', [problem], 2)
    if args.note is not None and args.action != 'launch':
        return fail('invalid-arguments', [dict(field='note', problem='--note 只用于 run launch')], 2)
    if args.env is not None and args.action not in ('prepare', 'launch'):
        return fail('invalid-arguments', [dict(field='env', problem='--env 只用于 run prepare 与 run launch；运行之后的命令按运行所选的环境')], 2)
    valid = {'begin': len(args.scenario) >= 1, 'verdict': len(args.scenario) == 1}
    if not valid.get(args.action, not args.scenario):
        return fail('invalid-arguments', [dict(field='scenario', problem='begin 需要至少一个场景编号，verdict 恰好一个，其他操作不接受场景编号')], 2)
    context = load(args)
    if args.action == 'prepare':
        scope = args.scope or ['pending']
        emit(runs.prepare(context, scope, session=args.session, identities=args.identity, wait=args.wait,
                          with_identities=args.with_identity, environment=args.env))
    elif args.action in ('begin', 'verdict'):
        run = progress.run_number(args.run)
        if args.action == 'begin':
            emit(runs.begin(context, run, args.scenario, session=args.session))
        else:
            problem = implementer_problem(args)
            if problem:
                return fail('invalid-arguments', [problem], 2)
            emit(runs.verdict(context, run, args.scenario[0], implementer=args.implementer, implemented_by=args.implemented_by,
                              session=args.session))
    elif args.action == 'submit':
        problem = implementer_problem(args)
        if problem:
            return fail('invalid-arguments', [problem], 2)
        emit(runs.submit(context, args.run, implementer=args.implementer, implemented_by=args.implemented_by))
    elif args.action == 'abandon':
        emit(runs.abandon(context, args.run))
    elif args.action == 'launch':
        from . import daemon, probes
        problem = implementer_problem(args)
        if problem:
            return fail('invalid-arguments', [problem], 2)
        scope = args.scope or ['pending']
        # 先选环境：多个环境没给 --env、或名称未声明时不建启动记录、不启动会话。
        chosen = context.project.choose_environment(args.env)
        emit(daemon.call(context.project, 'POST', '/local/launch', dict(environment=chosen['name'],
            checkout=context.checkout.name, kind='run', scope=scope, implementer=args.implementer,
            implemented_by=args.implemented_by, requested_by=config.operator() or '本机', runner=args.runner,
            model=args.model.strip() if args.model is not None else None, effort=args.effort, note=args.note,
            with_identities=args.with_identity),
            timeout=900 + probes.timeout(context.project.entries.values())))
    elif args.action == 'wait':
        return wait(context, launch=args.launch, run=args.run, timeout=args.timeout)
    return 0


def implementer_problem(args):
    """--implementer 与 --implemented-by 二选一；--implemented-by 填本机操作者时要求改填会话编号（参数错误）。"""
    if args.implementer and args.implemented_by:
        return dict(field='implemented-by', problem='--implementer <会话编号> 与 --implemented-by <操作者> 只能给一个')
    if args.implemented_by is not None:
        name = args.implemented_by.strip()
        if not name:
            return dict(field='implemented-by', problem='--implemented-by 须写实现者的操作者姓名')
        if name == (config.operator() or ''):
            return dict(field='implemented-by', problem=(
                f'实现者 {name} 就是本机操作者：同一台机器上的验收须改填实现者的会话编号 --implementer <会话编号>，'
                '由会话编号判断是独立验收还是实现者自检'))
    return None


def run_wait_item(context, work):
    """run wait 里的一个运行：状态与本机摘要（含所选环境）。"""
    from . import progress
    summary = json.loads(work['result']) if work['result'] else None
    item = dict(run=work['id'], status=work['status'], result=summary)
    if work['kind'] == 'run':
        item.update(progress.view(work, data=progress.observe(context.store, work)))
    return item


def wait(context, *, launch=None, run=None, timeout=1800):
    """等待启动结束或运行提交；0 表示已结束（看输出中的状态），3 表示超时。"""
    import time
    from . import launcher
    deadline = time.monotonic() + timeout if timeout else None
    while True:
        with context.store.local() as db:
            if launch is None and run is None:
                row = db.execute("SELECT id FROM launches WHERE checkout=? AND kind IN ('run','distill') ORDER BY id DESC LIMIT 1", (context.checkout.id,)).fetchone()
                if row is None:
                    return fail('launch-not-found', [dict(field='launch', problem='这个检出还没有启动记录')])
                launch = row['id']
            if launch is not None:
                row = db.execute('SELECT * FROM launches WHERE id=?', (launch,)).fetchone()
                if row is None:
                    return fail('launch-not-found', [dict(field='launch', problem=f'启动不存在：#{launch}')], 2)
                launched, runs_ = launcher.state(db, row, local=True, store=context.store)
                done = row['status'] != 'running' and not launched.get('finishing')
                value = dict(launch=launched, results=[run_wait_item(context, r) for r in runs_])
            else:
                row = db.execute('SELECT * FROM local_work WHERE id=?', (run,)).fetchone()
                if row is None:
                    return fail('run-not-found', [dict(field='run', problem=f'运行不存在：#{run}')], 2)
                done = row['status'] != 'prepared'
                value = run_wait_item(context, dict(row))
        if done or deadline and time.monotonic() > deadline:
            from . import choices
            if items := choices.unwritten(choices.current(context)):
                value['to_write'] = items
        if done:
            code = None
            if launch is not None:
                launched = value['launch']
                if launched['status'] == 'no-work':
                    code = 'launch-no-work'
                elif launched['status'] == 'failed':
                    code = 'launch-failed'
                elif launched['status'] == 'exited' and launched.get('unsubmitted'):
                    code = 'launch-unsubmitted'
            if code:
                emit(dict(ok=False, error_code=code,
                          problems=[dict(field='launch', problem=value['launch']['problem'])], **value))
                return 1
            emit(dict(ok=True, **value))
            return 0
        if deadline and time.monotonic() > deadline:
            emit(dict(ok=True, timeout=True, **value))
            return 3
        time.sleep(max(0, min(2, deadline - time.monotonic())) if deadline else 2)


def cmd_launch(args):
    from . import daemon, launcher
    if args.action == 'stop' and len(args.launch or []) != 1:
        return fail('invalid-arguments', [dict(field='launch', problem='launch stop 须指定一个 --launch <编号>')], 2)
    if args.action == 'stats':
        from .launch_stats import date_filter, stats
        try:
            since = date_filter(args.since)
        except ValueError as error:
            return fail('invalid-arguments', [dict(field='since', problem=str(error))], 2)
        emit(stats(load(args, require=False), args.launch, since))
        return 0
    context = load(args)
    if args.action == 'stop':
        emit(daemon.call(context.project, 'POST', '/local/launch/stop', dict(launch=args.launch[0])))
        return 0
    with context.store.local() as db:
        rows = db.execute('SELECT * FROM launches WHERE checkout=? ORDER BY id DESC LIMIT 20', (context.checkout.id,)).fetchall()
        items = [launcher.state(db, row, local=True, store=context.store)[0] for row in rows]
    emit(dict(ok=True, checkout=context.checkout.name, launches=items))
    return 0


def cmd_mark(args):
    from . import runs
    context = load(args)
    by = args.as_name or config.require_operator()
    options = {} if args.env is None else dict(environment=args.env)
    emit(runs.mark(context, args.scenario, args.verdict, by=by, defect=args.defect, note=args.note, **options))
    return 0


def cmd_browser(args):
    from . import browsers, daemon
    if args.action != 'do' and (args.step or args.script):
        return fail('invalid-arguments', [dict(field='script', problem='只有 browser do 接受脚本')], 2)
    if args.action == 'do':
        # 每次操作都要走这条命令：只取守护进程的地址，不校验整份配置、不打开数据库、不识别检出。
        return browser_do(config.Project(config.resolve_data(project_name(args), getattr(args, 'data', None)), database_only=True), args)
    if args.env is not None and not (args.action == 'open' and args.headed):
        return fail('invalid-arguments', [dict(field='env', problem='--env 只与 browser open --headed 同用：选择真人窗口打开哪个环境的入口地址')], 2)
    context = load(args)
    body = dict(checkout=context.checkout.name, identity=args.identity if args.action == 'status' else (args.identity or 'default'))
    if args.action == 'status':
        result = daemon.call(context.project, 'POST', '/local/browser/status', body) if daemon.wait_restart(context.project)['running'] \
            else dict(ok=True, checkout=context.checkout.name, ego=browsers.ego_info(), browsers=[], daemon='未运行')
        emit(result)
        return 0
    if args.action == 'open':
        body.update(headed=args.headed, url=args.url)
        if args.headed:
            # 多个环境没给 --env、或名称未声明时，在取身份与拉起环境之前拒绝；带不带 --url 都一样。
            body['environment'] = context.project.choose_environment(args.env)['name']
    # 有界面的 open 可能要先拉起环境（等就绪），给足时间。
    emit(daemon.call(context.project, 'POST', f'/local/browser/{args.action}', body,
                     timeout=900 if args.action == 'open' else 120))
    return 0


def browser_do(project, args):
    """经看板操作身份浏览器：一段 ego 原生脚本（异步函数体，可用 page、task、board、console），
    写在 `--` 之后，或用 --script <文件|-> 给出。"""
    from . import daemon, progress
    inline = args.step[1:] if args.step[:1] == ['--'] else args.step
    if bool(inline) == bool(args.script):
        return fail('invalid-arguments', [dict(field='script', problem='用 --script <文件|-> 给出 ego 脚本，或把短脚本写在 `--` 之后，二者取一')], 2)
    if args.script:
        try:
            script = sys.stdin.read() if args.script == '-' else Path(args.script).read_text(encoding='utf-8')
        except OSError as error:
            return fail('invalid-arguments', [dict(field='script', problem=f'读不到脚本：{error}')], 2)
    else:
        script = ' '.join(inline)
    timeout = args.timeout or 60
    body = dict(run=progress.run_number(args.run), identity=args.identity or 'default', script=script, region=args.region,
                depth=args.depth, shot=args.shot, snapshot=not args.no_snapshot, timeout=timeout)
    emit(daemon.call(project, 'POST', '/local/browser/do', body, timeout=timeout + 120))
    return 0


def cmd_report(args):
    from . import reports
    emit(reports.export(load(args), file=args.file, zip_evidence=args.zip, out=args.out, active=filter_args(args), scope=args.scope))
    return 0


def cmd_distill(args):
    from . import daemon, guards
    context = load(args)
    if args.action == 'prepare':
        emit(guards.distill_prepare(context, args.scenario, session=args.session))
        return 0
    if args.action == 'abandon':
        # 只放弃本检出进行中的沉淀；测试文件、索引与沉淀目录都不动。
        emit(guards.distill_abandon(context, args.work))
        return 0
    # 守护进程先找到本检出进行中的沉淀（--work 须正是它），报告缺省取它目录里的 guard.json。
    emit(daemon.call(context.project, 'POST', '/local/distill/submit', dict(
        checkout=context.checkout.name, report=str(Path(args.report).resolve()) if args.report else None, work=args.work,
        operator=config.operator() or '本机')))
    return 0


def signer(args):
    return getattr(args, 'as_name', None) or config.require_operator()


def cmd_inbox(args):
    from . import authoring
    context = load(args, require=False)
    if args.action == 'add':
        if not args.file:
            return fail('file-required', [dict(field='file', problem='请给出文件路径')], 2)
        path = Path(args.file).expanduser()
        try:
            content = path.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            return fail('upload-invalid', [dict(field='content', problem='文件不是 UTF-8 文本')])
        emit(authoring.inbox_add(context.store, args.kind, path.name, content, by=signer(args)))
    elif args.action == 'list':
        with context.store.records() as db:
            emit(dict(ok=True, inbox=authoring.inbox_rows(db, context.store.product, status=None if args.all else 'pending')))
    elif args.action == 'show':
        emit(dict(ok=True, item=authoring.inbox_show(context.store, int(args.file))))
    else:
        emit(authoring.inbox_close(context.store, int(args.file), 'merged' if args.action == 'done' else 'rejected', args.note))
    return 0


def cmd_choice(args):
    from . import choices, drafts
    context = load(args)
    if args.action == 'add':
        result = choices.add(context, drafts.read_json(Path(args.file), 'choice-invalid'), signer(args))
    elif args.action == 'wait':
        result = choices.wait(context, args.timeout)
        emit(result)
        return 3 if result.get('timeout') else 0
    elif args.action == 'close':
        result = choices.close(context.store, args.id, args.note)
    elif args.action == 'list':
        result = dict(ok=True, choices=choices.current(context, sop=args.sop, include_all=args.all))
    else:
        answers = []
        for value in args.values:
            number, _, answer = value.partition('=')
            if not number.isdecimal() or not answer.strip():
                choices.invalid('answer', '请写 编号=选项序号或文字')
            answer = answer.strip()
            answers.append(dict(id=int(number), **({'option': int(answer)} if answer.isdecimal() else {'text': answer})))
        result = choices.answer(context.store, answers, signer(args), 'session', choices.current(context) if args.rest else None)
        current = choices.current(context)
        result['waiting'] = [i for i in current if i['waiting']]
        result['unseen'] = sum(i['unseen'] for i in current)
    emit(result)
    return 0


def cmd_summary(args):
    from . import overview
    context = load(args)
    result = overview.home(context)
    if args.json:
        emit(result)
    else:
        from . import choices
        text = overview.render(result, args.release)
        with context.store.records_tx() as db:
            db.lock_sequence()
            choices.mark_told(db, result['waiting'])
            if overview.lists_unseen(result, args.release):
                choices.mark_told(db, result['unseen'])
        print(text)
    return 0


def cmd_sop(args):
    from . import authoring
    context = load(args)
    if args.action == 'prepare':
        emit(authoring.sop_prepare(context, args.source or []))
    else:
        if not args.file:
            return fail('file-required', [dict(field='file', problem='请用 --file 给出 SOP 文件')], 2)
        note = (args.note or '').strip()
        if bool(args.source_ok) != bool(note):
            return fail('invalid-arguments', [dict(field='note', problem='--source-ok 与 --note 一起用：--source-ok <规则编号> --note <不用改的理由>')], 2)
        from . import daemon, source_review
        result = authoring.sop_submit(context, args.file, by=signer(args), work_id=args.work, settles=args.settles or [],
                                      source_ok=list(dict.fromkeys(args.source_ok or [])), note=note)
        try:
            daemon.call(context.project, 'POST', '/local/advance', dict(checkout=context.checkout.name))
        except (APIError, OSError, ValueError):
            pass
        result['check'] = source_review.status(context)
        result['next'] = ('看板正请另一个会话拿资料核对，运行 sop-board choice wait 等结果。'
                          if result['check']['state'] in ('queued', 'running') else '运行 sop-board choice wait 查看结果。')
        emit(result)
    return 0


def cmd_source(args):
    from . import notion_pages
    context = load(args)
    if args.action == 'diff':
        found = notion_pages.show_difference(context, args.page, args.old, args.new)
        if args.json:
            emit(found)
        else:
            print(f"{found['name']}（{found['url']}）：{found['before']} → {found['after']}")
            print('\n'.join(found['diff']) or '两版写的一样')
    else:
        emit(notion_pages.edit(context, args.page, args.old, args.new))
    return 0


def cmd_draft(args):
    from . import daemon, drafts, review
    context = load(args)
    sops = getattr(args, 'sop', [])
    if args.action == 'prepare':
        result = drafts.prepare(context, sops, args.inbox)
    elif args.action == 'guide':
        result = drafts.guide(context, sops)
    elif args.action == 'publish':
        result = drafts.publish(context, args.work)
    elif args.action == 'submit':
        result = drafts.submit(context, args.work)
    elif args.action == 'check':
        if args.here:
            if args.runner or args.model or args.effort:
                return fail('invalid-arguments', [dict(field='here', problem='当前会话核对不指定启动参数')], 2)
            result = drafts.check_here(context, sops, guide=args.guide)
        elif args.guide:
            return fail('invalid-arguments', [dict(field='guide', problem='--guide 只和 --here 一起用')], 2)
        else:
            result = daemon.call(context.project, 'POST', '/local/launch', dict(
                kind='check', checkout=context.checkout.name, scope=sops, requested_by=config.require_operator(),
                runner=args.runner, model=args.model, effort=args.effort))
    elif args.action == 'findings':
        result = drafts.findings(context, args.work)
    elif args.action == 'annotate':
        by = review.WRITER if drafts.writing_guide(context) else config.require_operator()
        result = drafts.annotate(context, args.target, args.text, by)
    elif args.action == 'annotations':
        result = dict(ok=True, annotations=review.annotations(review.read(context), sops, args.all))
    elif args.action == 'resolve':
        if args.file and (args.number or args.reject or args.note):
            return fail('invalid-arguments', [dict(field='file', problem='批量处理只给 --file')], 2)
        items = drafts.read_json(args.file, 'annotation-invalid') if args.file else [
            dict(id=args.number, adopted=not args.reject, note=args.note)]
        result = drafts.resolve(context, items)
    elif args.action in ('show', 'wait'):
        import time
        deadline = time.monotonic() + args.timeout if args.action == 'wait' and args.timeout else None
        while True:
            if args.action == 'wait' and not daemon.wait_restart(context.project)['running']:
                raise daemon.DaemonUnavailable(f'看板守护进程没有运行：请运行 {context.project.serve_command()}')
            result = review.show(context, sops)
            if args.action == 'show':
                break
            from . import choices
            for section in result['sops']:
                for field in ('guide', 'scenes', 'answered', 'omitted', 'to_fix'):
                    section.pop(field)
            if items := choices.unwritten(choices.current(context)):
                result['to_write'] = items
            if not any(s['status'] == 'checking-scenes' and (s['running'] or s['automatic']) for s in result['sops']):
                break
            if deadline and time.monotonic() >= deadline:
                emit(dict(result, timeout=True))
                return 3
            time.sleep(max(0, min(2, deadline - time.monotonic())) if deadline else 2)
        if not args.json:
            for warning in result['warnings']:
                print(warning)
            for section in result['sops']:
                print(f"\n{section['title']} · 可执行 {section['runnable']} 条 · 待核对 {len(section['blocked'])} 条 · {section['status_text']}")
                doc = section.get('guide')
                if args.action == 'wait':
                    for key, reasons in section['blocked'].items():
                        print(key, '；'.join(reasons))
                elif doc:
                    print(doc['lead'])
                    for point in doc['points']:
                        print('  - ' + point)
                    for part in doc['sections']:
                        print('  ' + part['title'])
            if result['summary']:
                print('待核对：' + result['summary'])
            for message in [*result['invalid_files'], result['online_warning'], result['url'], result['next']]:
                if message:
                    print(message)
            return 0
    if args.action in ('submit', 'resolve', 'publish', 'findings') and not os.environ.get('SOP_BOARD_LAUNCH'):
        try:
            started = daemon.call(context.project, 'POST', '/local/advance', dict(checkout=context.checkout.name))
            if 'launch' in started:
                result['launch'] = started['launch']
                if started['step'] == 'checking-scenes':
                    result['next'] = '看板正在核对场景，运行 sop-board draft wait 等它结束。'
                elif args.action == 'publish' and started['step'] == 'checking-guide':
                    result['next'] = '看板正在核对说明，不用等。'
        except APIError as error:
            if error.code == 'launch-running':
                result['next'] = '运行 sop-board draft wait 查看场景核对情况。'
        except (OSError, ValueError):
            pass
    emit(result)
    return 0


def cmd_fixtures(args):
    from . import ledger, progress, runs
    context = load(args)
    run = progress.run_number(args.run)
    if args.action == 'run' and len(args.rest) != 1:
        return fail('recipe-required', [dict(field='recipe', problem='请给出一个配方名')], 2, warnings=runs.touch(context, run))
    if args.action == 'state':
        emit(run_operation(context, run, lambda: fixture_state_now(context, run, args.rest)))
        return 0
    def operation():
        # 环境取运行所选的环境；不带运行时为“本机”。
        if run is None:
            context.project.require_local('不带 --run 的 fixtures（不带运行时环境为“本机”）')
        # 本机以外的环境用运行准备时固定的地址与凭据来源。
        environment, binding = runs.run_environment(context, run) if run is not None else (config.LOCAL, None)
        options = dict(run=run, scenario=args.scenario, by=signer(args), environment=environment, binding=binding)
        if args.action == 'run':
            options.update(recipe=args.rest[0], params=args.param or [])
        else:
            options.update(argv=args.rest, reason=args.reason)
        return ledger.fixture_run(context.project, context.store, context.checkout, **options)
    emit(run_operation(context, run, operation))
    return 0


def fixture_state_now(context, run, names):
    """fixtures state：现在重新取得测试数据现状。点名时取这几项；带运行不点名时取与本轮入口、场景文件有关的几项，
    不带运行时取全部。带运行时用运行所选的环境与准备时的绑定，并追加到运行目录的 state.jsonl。"""
    from . import fixture_state, runs
    from .errors import reject
    if context.project.fixtures is None:
        reject(409, 'fixtures-not-declared', 'fixtures', '项目没有声明 fixtures')
    if run is None:
        context.project.require_local('不带 --run 的 fixtures state（不带运行时环境为“本机”）')
        environment, binding, directory = config.LOCAL, None, None
    else:
        environment, binding = runs.run_environment(context, run)
        directory = runs.load_work(context, run)['dir'] or None
    if names:
        items = fixture_state.named(context.project, names)
    elif directory:
        items = fixture_state.relevant(context.project, *fixture_state.run_scope(directory))
    else:
        items = fixture_state.declared(context.project)
    state = fixture_state.fetch(context.project, context.checkout, items, environment=environment, binding=binding)
    if directory and state:
        fixture_state.append(directory, 'manual', environment, state)
    return dict(ok=True, run=run, environment=environment, state=state)


def cmd_identity(args):
    from . import ledger
    context = load(args)
    if args.action == 'record':
        emit(ledger.identity_record(context.project, context.store, context.checkout, args.identity, args.kind,
                                    by=signer(args), work=args.run))
    else:
        emit(dict(ok=True, identities=ledger.identity_status(context.project, context.store, context.checkout)))
    return 0


def cmd_attention(args):
    from . import ledger
    context = load(args, require=False)
    if args.action == 'list':
        directory = context.checkout.scenarios_dir(context.project, readable=True)
        found = scenarios.scan(directory, set(context.project.entries)) if directory else None
        scenes = found['scenarios'] if found else {}
        ledger.close_moot_holds(context.store, context.checkout.name,
                                scenes if found and not scenarios.invalid_files(found) else None)
        with context.store.records() as db:
            items = ledger.open_attention(db, context.store, local=True, checkout=context.checkout.name,
                                          scenes=scenes, include_resolved=args.all)
        emit(dict(ok=True, attention=items))
    elif args.action == 'add':
        emit(ledger.attention_add(context.store, context.checkout.name, args.kind, args.text, by=signer(args),
                                  scenarios=args.scenario or [], work=args.run))
    else:
        emit(ledger.attention_resolve(context.store, args.id, by=signer(args), note=args.note, checkout=context.checkout))
    return 0


def cmd_note(args):
    """产品备注：按产品共享的自由文本，挂在产品、入口或场景文件上。"""
    from . import notes, progress
    context = load(args, require=False)
    store, by = context.store, signer(args)
    needs_id = args.action in ('edit', 'confirm', 'dispute', 'remove', 'move')
    if needs_id != (args.id is not None):
        return fail('invalid-arguments', [dict(field='id', problem='edit、confirm、dispute、remove、move 需要备注编号，其他操作不接受')], 2)
    if (args.action in ('add', 'edit', 'dispute')) != (args.text is not None):
        return fail('invalid-arguments', [dict(field='text', problem='add、edit、dispute 需要 --text，其他操作不接受')], 2)

    def target():
        directory = context.checkout.scenarios_dir(context.project, readable=args.action == 'list') \
            if args.action == 'list' or context.project.configured else None
        files = scenarios.scan(directory, set(context.project.entries))['files'] if directory else {}
        return notes.target_of(args.entry, args.file, entries=context.project.entries,
                               files=set(files))

    # 执行会话在运行里提出或报告不符时带运行编号：显式 --run，其次运行环境里的 SOP_BOARD_RUN。
    run = progress.run_number(args.run) if args.action in ('add', 'dispute') else None
    if args.action == 'list':
        scope, name = target() if (args.entry or args.file) else (None, None)
        emit(dict(ok=True, notes=notes.listing(store, scope=scope, target=name, removed=args.all)))
    elif args.action == 'add':
        scope, name = target()
        emit(notes.add(store, args.text, by=by, scope=scope, target=name, run=run))
    elif args.action == 'edit':
        emit(notes.change(store, args.id, by=by, text=args.text))
    elif args.action == 'confirm':
        emit(notes.change(store, args.id, by=by))
    elif args.action == 'move':
        scope, name = target()
        emit(notes.move(store, args.id, scope, name))
    elif args.action == 'dispute':
        emit(notes.change(store, args.id, by=by, dispute=args.text, run=run))
    else:
        emit(notes.change(store, args.id, by=by, remove=True))
    return 0


def cmd_change(args):
    """运行中的临时改动：登记改了什么、怎样恢复，恢复后销账。"""
    from . import changes, progress, runs
    context = load(args)
    run = progress.run_number(args.run)
    if run is None:
        return fail('run-required', [dict(field='run', problem='请指定 --run 或载入运行目录的 run.env')], 1)
    work = runs.load_work(context, run)
    if not work['dir']:
        return fail('run-not-prepared', [dict(field='run', problem=f'运行 #{run} 尚未准备完成')], 1)
    if args.action == 'list':
        emit(dict(ok=True, run=run, changes=changes.read(work['dir']), unrestored=len(changes.pending(work['dir']))))
        return 0
    if work['status'] != 'prepared':
        return fail('run-not-prepared', [dict(field='run', problem=f"运行 #{run} 的状态是 {work['status']}")], 1)
    if args.action == 'add':
        if args.id is not None or args.text is None or args.restore is None:
            return fail('invalid-arguments', [dict(field='text', problem='add 需要 --text（改了什么）与 --restore（怎样恢复）')], 2)
        data = progress.read(work)
        item = changes.add(work, args.text, args.restore, scenarios=[entry['scenario'] for entry in progress.in_progress(data)])
    else:
        if args.id is None:
            return fail('invalid-arguments', [dict(field='id', problem='restore 需要临时改动的编号')], 2)
        item = changes.restored(work, args.id)
    emit(dict(ok=True, run=run, change=item, unrestored=len(changes.pending(work['dir'])), warnings=runs.touch(context, run)))
    return 0


def cmd_skills(args):
    from .skill_install import install
    return install()


# ---- 解析 ----

def parser():
    root = argparse.ArgumentParser(prog='sop-board', add_help=False)
    sub = root.add_subparsers(dest='command')

    p = sub.add_parser('init', help=GROUPS['搭建']['init'])
    p.add_argument('--json', action='store_true')
    p.add_argument('name')
    p.add_argument('repos', nargs='*', help='登记新项目时的仓库目录；对已登记的项目不写，列出或绑定共享库里的产品')
    p.add_argument('--data', help='项目数据目录所在的根目录（缺省 ~/.sop-board），项目建在 <根目录>/<名称>')
    p.add_argument('--join', metavar='ID', help='加入共享库里已有的产品（ID 取自 init <项目> 列出的清单）')
    p.add_argument('--new', action='store_true', help='在共享库里新建产品（空库时先建表）')
    p.add_argument('--product', metavar='名称', help='--new 时的产品名称（缺省为本机项目名）')
    p.set_defaults(handler=cmd_init)

    sub.add_parser('guide').set_defaults(handler=cmd_guide)

    p = sub.add_parser('operator')
    p.add_argument('--json', action='store_true')
    p.add_argument('action', nargs='?', choices=('show', 'set'), default='show')
    p.add_argument('name', nargs='*')
    p.set_defaults(handler=cmd_operator)

    p = common(sub.add_parser('checkout'))
    p.add_argument('action', choices=('list', 'show', 'create', 'remove'))
    p.add_argument('name', nargs='?')
    p.add_argument('--repo', action='append', help='create：只为这些仓库建立 worktree（可重复），其余回落到 main')
    p.add_argument('--from', dest='base_ref', help='create：新分支的起点（缺省为各仓 HEAD）')
    p.set_defaults(handler=cmd_checkout)

    p = common(sub.add_parser('status'))
    p.add_argument('name_or_project', nargs='?', metavar='项目')
    add_filter_args(p)
    add_scope_arg(p)
    p.set_defaults(handler=cmd_status)

    p = common(sub.add_parser('database'))
    p.add_argument('action', choices=('upgrade',))
    p.add_argument('--dry-run', action='store_true', help='只查看业务记录库版本与升级步骤')
    p.set_defaults(handler=cmd_database)

    def actions(name, handler):
        command = common(sub.add_parser(name))
        command.set_defaults(handler=handler)
        return command.add_subparsers(dest='action', required=True)

    def action(group, name, help):
        return common(group.add_parser(name, help=help, argument_default=argparse.SUPPRESS))

    disposition = actions('disposition', cmd_disposition)
    p = action(disposition, 'set', '设置由人验收或搁置')
    p.add_argument('keys', nargs='+', metavar='场景编号')
    p.add_argument('--kind', required=True, help='human 或 shelved')
    p.add_argument('--reason', required=True)
    action(disposition, 'clear', '撤销本分支处置').add_argument('keys', nargs='+', metavar='场景编号')
    action(disposition, 'list', '列出本分支处置')

    release = actions('release', cmd_release)
    p = action(release, 'add', '登记一次上线：记下每条可执行场景的那一版与每条 SOP 规则的原文（缺省取当前检出，--ref 取那个提交）')
    p.add_argument('name', metavar='名称', help='这次上线的名称，如需求名或版本号；一个产品里不重复')
    p.add_argument('--note', help='说明')
    p.add_argument('--human-accepted', dest='human_accepted', action='store_true',
                   help='这次上线整体经人工验收：上线时没有通过结论的场景显示“已上线，人工整体验收”')
    p.add_argument('--branch', help='上线的分支（缺省为当前检出所在分支，给了 --ref 时为 ref 去掉 origin/）；记下该分支上的处置')
    p.add_argument('--ref', help='从场景仓库的这个分支、标签或提交读场景与规则（如 origin/main），不切分支；缺省读当前检出的场景目录')
    action(release, 'list', '列出上线记录')
    p = action(release, 'show', '一次上线记录里的场景、当时的状态与现在的差别')
    p.add_argument('release', type=int, metavar='上线编号')
    p.add_argument('--scenario', metavar='场景编号', help='只看这条场景上线时的那一版内容')
    action(release, 'remove', '删掉登记错的上线记录；场景的状态与历史不受影响').add_argument('release', type=int, metavar='上线编号')

    scenario = actions('scenario', cmd_scenario)
    p = action(scenario, 'show', '显示场景状态与取证历史')
    p.add_argument('key', metavar='场景编号')
    add_filter_args(p)
    p = action(scenario, 'list', '按条件查找场景')
    add_filter_args(p)
    add_scope_arg(p)
    p.add_argument('--status', action='append', default=None,
                   help='场景状态：' + '、'.join(status.ORDER) + '，或 shipped（上线遗留：已上线、不是通过、上线之后没有新结果）')
    p.add_argument('--file', action='append', default=None, help='不带 .yaml 的场景文件名')
    p.add_argument('--since', action='append', default=None, metavar='YYYY-MM-DD', help='本机日期零点起有过结果或标注')
    p.add_argument('--ref', action='append', default=None, help='匹配完整引用')
    p.add_argument('--text', action='append', default=None, help='在标题、步骤或预期中查找文字')

    p = sub.add_parser('serve')
    p.add_argument('--json', action='store_true')
    p.add_argument('name_or_project', nargs='?', metavar='项目')
    p.add_argument('--project', '-p')
    p.add_argument('--data', help='项目数据目录所在的根目录（缺省 ~/.sop-board）')
    p.add_argument('--port', type=int, default=8787)
    p.add_argument('--lan', action='store_true', help='同时在内网地址上开放（内网只能查看、复测标注、答复、批注、上传、查线上口径、提出与署名决定口径存疑，并开放 MCP 入口）')
    p.add_argument('--after-pid', type=int, help=argparse.SUPPRESS)  # restart 由旧守护进程启动新进程时使用
    p.set_defaults(handler=cmd_serve)

    for name, handler in (('stop', cmd_stop), ('restart', cmd_restart)):
        p = sub.add_parser(name)
        p.add_argument('--json', action='store_true')
        p.add_argument('name_or_project', nargs='?', metavar='项目')
        p.add_argument('--project', '-p')
        p.add_argument('--data', help='项目数据目录所在的根目录（缺省 ~/.sop-board）')
        p.set_defaults(handler=handler)

    p = common(sub.add_parser('env'))
    p.add_argument('action', choices=('up', 'down', 'restart', 'status', 'stop', 'start', 'probe'),
                   help='probe：即时核对入口；stop|start：运行中停启可停的服务，提交或放弃时自动恢复')
    p.add_argument('entries', nargs='*', metavar='入口或服务', help='probe：入口名称（缺省全部）；stop|start：一个服务名')
    p.add_argument('--all', action='store_true', help='status：列出全部检出')
    p.add_argument('--run', type=int, help='关联运行编号并报告该场景的超时提醒（缺省取 SOP_BOARD_RUN）；'
                   'up|down|restart 带运行时先核对它所选的环境，不是“本机”时拒绝')
    p.set_defaults(handler=cmd_env)

    p = common(sub.add_parser('activity'))
    p.set_defaults(handler=cmd_activity)

    p = common(sub.add_parser('check'))
    p.set_defaults(handler=cmd_check)

    p = common(sub.add_parser('run'))
    p.add_argument('action', choices=('prepare', 'begin', 'verdict', 'submit', 'abandon', 'launch', 'wait'))
    p.add_argument('scenario', nargs='*', help='begin：本轮一组场景编号（一个或多个）；verdict：一个场景编号')
    p.add_argument('--scope', nargs='+', help='prepare / launch：pending（缺省，本迭代待验的场景）、shipped（只选上线遗留，用于补验）、'
                   'all，或一个到多个场景编号')
    p.add_argument('--env', metavar='环境', help='prepare / launch：在哪个声明的环境验收（只声明一个环境时缺省用它，声明了多个时必填）')
    p.add_argument('--session', help='prepare / begin / verdict：执行者会话编号（缺省取 SOP_BOARD_SESSION、CODEX_THREAD_ID 或 CLAUDE_CODE_SESSION_ID）')
    p.add_argument('--identity', action='append', metavar='身份',
                   help='prepare：只为这些身份取得浏览器（可重复）；同一环境上的多个运行按身份分开。缺省取本轮 Web 入口的全部身份')
    p.add_argument('--with-identity', action='append', metavar='身份',
                   help='prepare / launch：在本轮入口的身份之外另外取得这些身份（可重复），用于经一个入口发起、要用别的入口的身份核对的场景')
    p.add_argument('--wait', type=int, default=0, metavar='秒',
                   help='prepare：环境或身份被占着时在本机排队，最多等这么久（缺省 0：立即返回 env-busy / browser-busy）')
    p.add_argument('--run', type=int, help='begin / verdict / submit / abandon / wait：运行编号')
    p.add_argument('--implementer', help='verdict / submit / launch：实现者会话编号')
    p.add_argument('--implemented-by', dest='implemented_by', metavar='操作者',
                   help='verdict / submit / launch：实现者是别的操作者（跨机器验收），与 --implementer 二选一；记独立验收')
    p.add_argument('--launch', type=int, help='wait：启动编号（缺省为本检出最近一次启动）')
    p.add_argument('--timeout', type=int, default=1800, help='wait：最长等待秒数，0 不限时（缺省 1800）')
    p.add_argument('--runner', help='launch：本次使用 codex 或 claude')
    p.add_argument('--model', help='launch：本次使用的模型，须与 --runner 同用')
    p.add_argument('--effort', help='launch：本次使用的推理强度，须与 --runner 同用')
    p.add_argument('--note', help='launch：本轮说明，只写进这次启动的 brief（例如本轮临时挪开了哪个账号的邮箱）')
    p.set_defaults(handler=cmd_run)

    p = common(sub.add_parser('launch'))
    p.add_argument('action', choices=('status', 'stop', 'stats'))
    p.add_argument('--launch', type=int, action='append')
    p.add_argument('--since', help='stats：启动日期下限（YYYY-MM-DD）')
    p.set_defaults(handler=cmd_launch)

    p = common(sub.add_parser('mark'))
    p.add_argument('scenario', help='场景编号')
    p.add_argument('verdict', choices=('pass', 'fail', 'blocked', 'changed'),
                   help='pass 通过、fail 不通过、blocked 阻塞、changed 需求变更')
    p.add_argument('--defect', help='可选：缺陷链接或编号')
    p.add_argument('--note', help='可选：说明（阻塞原因、需求怎样变了等）')
    p.add_argument('--env', metavar='环境', help='复测所在的环境（缺省取所针对的 Agent 结果的环境；写空文字不记环境）')
    p.add_argument('--as', dest='as_name', metavar='姓名', help='别人复测时写他的姓名；缺省为本机操作者')
    p.set_defaults(handler=cmd_mark)

    p = common(sub.add_parser('browser'))
    p.add_argument('action', choices=('status', 'open', 'release', 'close', 'do'),
                   help='身份浏览器是 ego 的任务空间。open：找回或建立并打开地址；release：真人完成后由看板取回控制，'
                        '标签页保持打开、之后的运行直接沿用；close：结束任务空间；do：在本轮持有的身份浏览器上运行一段 ego 脚本，返回结果与页面结构')
    p.add_argument('--identity', help='身份编号（open/release/close 缺省 default；status 缺省列出全部）')
    p.add_argument('--headed', action='store_true', help='open：把任务空间交给真人并持有真人租约（真人登录、本人设备验证码、浏览器权限请求）')
    p.add_argument('--url', help='open：打开的地址（缺省为所选环境的 Web 入口地址）')
    p.add_argument('--env', metavar='环境', help='open --headed：打开哪个声明的环境的入口地址（只声明一个环境时缺省用它）')
    p.add_argument('--run', type=int, help='do：运行编号（缺省取 SOP_BOARD_RUN）')
    p.add_argument('--script', help='do：ego 脚本文件，- 表示标准输入。脚本是异步函数体，可用 page（当前标签页）、task（任务空间）、'
                        'board（board.use(标签或 Page) 换当前标签页）与 console；return 的值作为结果返回。ego API 见 ego-browser skill')
    p.add_argument('--region', help='do：只返回这个区域的页面结构（页面结构里的引用，例如 @12）')
    p.add_argument('--depth', type=int, help='do：页面结构只展开这么多层')
    p.add_argument('--shot', action='store_true', help='do：脚本运行后保存当前标签页的截图，供结果行引用')
    p.add_argument('--no-snapshot', action='store_true', help='do：不返回页面结构')
    p.add_argument('--timeout', type=int, help='do：脚本的超时秒数（缺省 60，最多 540）')
    p.add_argument('step', nargs='*', help='do：`--` 之后写一段短脚本（与 --script 二者取一）')
    p.set_defaults(handler=cmd_browser)

    p = common(sub.add_parser('report'))
    p.add_argument('--file', help='只导出这个场景文件')
    p.add_argument('--zip', action='store_true', help='同时打包所引证据')
    p.add_argument('--out', help='输出目录（缺省为数据目录 reports/ 下的新目录）')
    add_filter_args(p)
    add_scope_arg(p)
    p.set_defaults(handler=cmd_report)

    p = common(sub.add_parser('distill'))
    p.add_argument('action', choices=('prepare', 'submit', 'abandon'),
                   help='abandon：放弃本检出进行中的沉淀（测试文件与索引不动），之后可以重新 prepare')
    p.add_argument('scenario', nargs='*', help='prepare：要沉淀的场景（缺省为全部待沉淀）')
    p.add_argument('--session', help='prepare：沉淀会话编号')
    p.add_argument('--report', help='submit：guard.json（缺省为进行中沉淀目录里的 guard.json）')
    p.add_argument('--work', type=int, help='submit|abandon：沉淀编号（须是本检出进行中的沉淀）')
    p.set_defaults(handler=cmd_distill)

    p = common(sub.add_parser('inbox'))
    p.add_argument('action', choices=('add', 'list', 'show', 'done', 'reject'))
    p.add_argument('file', nargs='?', help='add：文件路径；show/done/reject：收件箱编号')
    p.add_argument('--kind', choices=('cases', 'sop'), default='cases')
    p.add_argument('--all', action='store_true', help='list：包含已合并与已拒绝')
    p.add_argument('--note')
    p.add_argument('--as', dest='as_name', metavar='姓名', help='别人上传时写他的姓名')
    p.set_defaults(handler=cmd_inbox)

    p = common(sub.add_parser('summary'))
    p.add_argument('--release', action='store_true', help='准备上线：把 AI 替使用者定的、他还没看过的逐件列出来')
    p.set_defaults(handler=cmd_summary)
    choice = actions('choice', cmd_choice)
    action(choice, 'add', '从文件登记要定的事').add_argument('--file', required=True)
    action(choice, 'wait', '等另一个会话拿资料核对规则').add_argument('--timeout', type=int, default=1800)
    p = action(choice, 'answer', '转达使用者的答复')
    p.add_argument('values', nargs='*', default=[])
    p.add_argument('--rest', action='store_true', default=False)
    p.add_argument('--as', dest='as_name', metavar='姓名')
    p = action(choice, 'list', '查看决定与规则引用')
    p.add_argument('--sop', default=None)
    p.add_argument('--all', action='store_true', default=False)
    p = action(choice, 'close', '关掉做完了的，或不用再定的')
    p.add_argument('id', type=int)
    p.add_argument('--note', required=True)

    p = common(sub.add_parser('sop'))
    p.add_argument('action', choices=('prepare', 'submit'))
    p.add_argument('--source', action='append', help='prepare：资料文件，或 Notion 页面的链接（可重复）；给需求页就行，它的 PRD 字段链接的方案一起读')
    p.add_argument('--file', help='submit：场景目录下的 SOP Markdown')
    p.add_argument('--work', type=int)
    p.add_argument('--as', dest='as_name', metavar='姓名', help='别人确认时写他的姓名')
    p.add_argument('--settles', type=int, action='append', metavar='存疑编号',
                   help='submit：这份 SOP 写回了这条口径存疑的决定，提交成功后关闭它（可重复）')
    p.add_argument('--source-ok', action='append', metavar='规则编号',
                   help='submit：这条规则和资料对不上但不用改（资料本来就写着、口径来自别的规则，或资料改了而规则不受影响）；要带 --note（可重复）')
    p.add_argument('--note', help='submit：不用改的理由，写进确认记录')
    p.set_defaults(handler=cmd_sop)

    source = actions('source', cmd_source)
    p = action(source, 'diff', '一个 Notion 页面取到过的两版之间改了什么（提示里的“查看差异”就是这条命令）')
    p.add_argument('page', help='页面的链接或编号')
    p.add_argument('old', help='原来那一版的编号')
    p.add_argument('new', nargs='?', default=None, help='新的一版的编号；缺省是最近取到的一版')
    p = action(source, 'edit', '把 Notion 页面里的一段原文换成使用者同意的那一段，别的不动；先给使用者看过原文、得到同意再用')
    p.add_argument('page', help='页面的链接或编号')
    p.add_argument('--old', required=True, help='要换掉的原文：照 Notion 给出的原样，在这一页里恰好出现一次')
    p.add_argument('--new', required=True, help='换成的原文，就是使用者同意的那一段')

    rule = actions('rule', cmd_rule)

    def rule_action(name, help):
        p = action(rule, name, help)
        p.add_argument('--fetch', action='store_true', help='先重新读取线上分支（缺省每 5 分钟读取一次；刚合并完想马上看到时用）')
        return p
    p = rule_action('list', '线上口径的目录：各份 SOP 的规则引用与标题')
    p.add_argument('--sop', metavar='文件', help='只列这份 SOP（文件名，可不带 .md）')
    p = rule_action('search', '按业务词找口径，按相关程度排序；线上的与别的分支正在新增或改的一起列，每条标出是否已上线')
    p.add_argument('words', nargs='+', metavar='业务词')
    p.add_argument('--limit', type=int, default=None, help='最多列出几条（缺省 8，最多 20）')
    p = rule_action('show', '一条口径：线上原文与出处、变更经过、别的分支正在改成什么、验证它的场景与结论、还没写回的存疑')
    p.add_argument('ref', metavar='规则引用', help='<SOP 文件>.md#R<n>')

    doubt = actions('doubt', cmd_doubt)
    p = action(doubt, 'list', '口径存疑（缺省列待决定与已决定待写回的）')
    p.add_argument('--state', choices=('pending', 'open', 'decided', 'closed', 'all'), default='pending')
    p.add_argument('--rule', metavar='规则引用', help='只列挂在这条规则上的')
    action(doubt, 'show', '一条口径存疑').add_argument('id', type=int, metavar='存疑编号')
    p = action(doubt, 'raise', '提出一条口径存疑，交给人决定')
    p.add_argument('--title', required=True, help='一句话写明存疑的点')
    p.add_argument('--text', required=True, help='看到的现象、原来的预期，以及为什么与口径对不上或口径没写到')
    p.add_argument('--rule', metavar='规则引用', help='<SOP 文件>.md#R<n>；没有规则覆盖这个业务点时不写')
    p.add_argument('--as', dest='as_name', metavar='姓名', help='别人提出时写他的姓名')
    p = action(doubt, 'decide', '转达人的决定（决定只由人做；署名写做决定的人）')
    p.add_argument('id', type=int, metavar='存疑编号')
    p.add_argument('--text', required=True, help='决定原文：维持现有口径并澄清，或口径改成什么')
    p.add_argument('--as', dest='as_name', metavar='姓名', help='做决定的人不是本机操作者时写他的姓名')
    p = action(doubt, 'close', '决定已写回业务 SOP 之后关闭（sop submit --settles 会一并关闭）')
    p.add_argument('ids', type=int, nargs='+', metavar='存疑编号')
    p.add_argument('--note', help='写到了哪里')
    p.add_argument('--as', dest='as_name', metavar='姓名')

    draft = actions('draft', cmd_draft)
    for name, label in [('prepare', '准备编写材料'), ('guide', '准备编写说明'), ('check', '独立核对场景或说明'), ('annotations', '列出批注'),
                        ('show', '查看说明'), ('wait', '等场景核对完')]:
        p = action(draft, name, label)
        p.add_argument('--sop', action='append', default=[], help='SOP 文件名，可重复')
        if name == 'prepare':
            p.add_argument('--inbox', type=int, action='append', default=[], help='待合并用例的收件箱编号，可重复')
        elif name == 'check':
            p.add_argument('--here', action='store_true', default=False, help='在当前会话生成核对材料')
            p.add_argument('--guide', action='store_true', default=False, help='只核对说明，与 --here 同用')
            for option in ('runner', 'model', 'effort'):
                p.add_argument('--' + option, default=None)
        elif name == 'wait':
            p.add_argument('--timeout', type=int, default=1800, help='最长等待秒数，0 不限时')
        elif name == 'annotations':
            p.add_argument('--all', action='store_true', default=False, help='包含已处理的批注')
    for name, label in [('submit', '提交场景'), ('publish', '发布说明'), ('findings', '登记核对结果')]:
        action(draft, name, label).add_argument('--work', type=int, default=None)
    p = action(draft, 'annotate', '指出场景或规则的问题')
    p.add_argument('target')
    p.add_argument('--text', required=True)
    p = action(draft, 'resolve', '处理批注')
    p.add_argument('number', nargs='?', type=int, default=None)
    p.add_argument('--file', default=None, help='批量处理结果 JSON 文件')
    p.add_argument('--reject', action='store_true', default=False, help='不采纳')
    p.add_argument('--note', default=None)

    p = common(sub.add_parser('fixtures'))
    p.add_argument('action', choices=('run', 'exec', 'state'),
                   help='run：执行数据配方；exec：临时写入；state：现在重新取得测试数据现状（只读）')
    p.add_argument('rest', nargs='*', metavar='配方、命令或现状名',
                   help='run：配方名；exec：-- 之后的命令；state：现状命令名（可多个；不写时带 --run 取与本轮有关的几项，不带取全部）')
    p.add_argument('--param', action='append', help='run：参数 名=值（可重复）')
    p.add_argument('--run', type=int, help='所属运行编号（留痕写进运行目录）')
    p.add_argument('--scenario')
    p.add_argument('--reason', help='exec：临时写入的理由')
    p.add_argument('--as', dest='as_name', metavar='姓名')
    p.set_defaults(handler=cmd_fixtures)

    p = common(sub.add_parser('identity'))
    p.add_argument('action', choices=('record', 'status'))
    p.add_argument('--identity')
    p.add_argument('--kind', choices=('login', 'code'))
    p.add_argument('--run', type=int)
    p.add_argument('--as', dest='as_name', metavar='姓名')
    p.set_defaults(handler=cmd_identity)

    p = common(sub.add_parser('inflight'))
    p.add_argument('action', choices=('list', 'show', 'conflicts'),
                   help='list：别处正在改的规则与场景；show：一条规则或场景的已上线、本检出、别处各版内容；'
                        'conflicts：两边都改过的规则与场景各给三版，另列一方改规则、另一方在规则下新增或改过场景的')
    p.add_argument('target', nargs='?', help='show：场景编号，或规则引用 <SOP 文件>.md#R<n>')
    p.add_argument('--branch', help='list / conflicts：只看别处这个分支上的改动')
    p.add_argument('--kind', choices=('rule', 'scenario'), help='list：只列规则或只列场景')
    p.set_defaults(handler=cmd_inflight)

    p = common(sub.add_parser('change'))
    p.add_argument('action', choices=('add', 'restore', 'list'),
                   help='add：登记一项临时改动；restore：恢复后销账；list：本轮的临时改动')
    p.add_argument('id', nargs='?', type=int, help='restore：临时改动编号')
    p.add_argument('--text', help='add：改了什么（哪个测试对象，从什么改成什么）')
    p.add_argument('--restore', help='add：怎样恢复')
    p.add_argument('--run', type=int, help='运行编号（缺省取 SOP_BOARD_RUN）')
    p.set_defaults(handler=cmd_change)

    p = common(sub.add_parser('note'))
    p.add_argument('action', choices=('list', 'add', 'edit', 'confirm', 'dispute', 'remove', 'move'),
                   help='add：写一条备注；edit / confirm：由人改写或确认；dispute：报告与实际不符；remove：删除；'
                        'move：改挂到 --entry、--file，都不写时挂到整个产品')
    p.add_argument('id', nargs='?', type=int, help='edit / confirm / dispute / remove：备注编号')
    p.add_argument('--text', help='add / edit：备注内容；dispute：看到的现象')
    p.add_argument('--entry', help='add / list / move：挂在这个入口上')
    p.add_argument('--file', help='add / list / move：挂在这个场景文件上')
    p.add_argument('--run', type=int, help='add / dispute：提出它的运行（缺省取 SOP_BOARD_RUN；带运行的备注标为未经人确认）')
    p.add_argument('--all', action='store_true', help='list：包括已删除的')
    p.add_argument('--as', dest='as_name', metavar='姓名')
    p.set_defaults(handler=cmd_note)

    p = common(sub.add_parser('attention'))
    p.add_argument('action', choices=('list', 'add', 'resolve'))
    p.add_argument('--all', action='store_true', help='list：包括已解决的条目')
    p.add_argument('--kind', default='其他')
    p.add_argument('--text')
    p.add_argument('--scenario', action='append')
    p.add_argument('--run', type=int)
    p.add_argument('id', nargs='?', type=int, help='resolve：待人处理编号')
    p.add_argument('--note')
    p.add_argument('--as', dest='as_name', metavar='姓名')
    p.set_defaults(handler=cmd_attention)

    p = sub.add_parser('skills')
    p.add_argument('action', choices=('install',))
    p.set_defaults(handler=cmd_skills)

    for module in EXTENSIONS:
        module.register(sub, common)
    return root


EXTENSIONS = []


def usage():
    lines = ['用法：sop-board <命令> [参数]    sop-board <命令> --help    sop-board --version',
             '项目与检出缺省按当前目录识别；可用 --project/--data 与 --checkout 指定。']
    for title, commands in GROUPS.items():
        lines.append('\n' + title)
        lines += [f'  {name:10} {text}' for name, text in commands.items()]
    return '\n'.join(lines)


def database_errors():
    import sqlite3
    try:
        import psycopg
        return (sqlite3.Error, psycopg.Error)
    except ImportError:
        return (sqlite3.Error,)


def daemon_module():
    from . import daemon
    return daemon


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv in ([], ['--help'], ['-h'], ['help']):
        print(usage())
        return 0
    if argv == ['--version']:
        print(version())
        return 0
    args = parser().parse_args(argv)
    if not getattr(args, 'handler', None):
        print(usage())
        return 2
    try:
        return args.handler(args)
    except config.ProjectNotFound as error:
        return fail('project-not-found', [dict(field='project', problem=str(error))])
    except config.ProjectFormat as error:
        return fail('project-format', [dict(field='project', problem=str(error))])
    except daemon_module().DaemonUnavailable as error:
        return fail('daemon-not-running', [dict(field='daemon', problem=str(error))])
    except APIError as error:
        return fail(error.code, error.problems, **error.details)
    except database_errors() as error:
        return fail('database-error', [dict(field='database', problem=f'{type(error).__name__}: {error}')])
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        return fail('invalid', [dict(field='command', problem=str(error))])


if __name__ == '__main__':
    sys.exit(main())
