"""MCP 入口：把线上口径、线上的场景与口径存疑交给团队成员的 agent（测试、产品、项目经理各自的客户端）。

看板的 /mcp 路径，内网级：与内网页面同一个端口、同一套遮蔽。只提供工具，无状态：一次 POST 一条 JSON-RPC 消息，回一个 JSON 响应，
不发事件流、不维持会话。两种协议修订都支持：2026-07-28（每个请求在 _meta 与请求头里带协议版本）与握手式的 2025-11-25 及更早（先 initialize）。
agent 能查口径与场景、提出口径存疑。存疑只由人决定，record_decision 只转达人在对话里明确说出的决定，署名写做决定的人。
已决定的存疑写回业务 SOP 后关闭：开发者的会话用 sop submit --settles，常驻 Agent 用 settle_doubts（使用者决定，2026-12-16）。
"""
import base64
import json
from urllib.parse import quote, urlsplit

from . import authoring, doubts, online
from .errors import APIError
from .server import Response, route

MODERN = ('2026-07-28',)
LEGACY = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
META = 'io.modelcontextprotocol/'
CACHE_MS = 300_000   # 2026-07-28：工具清单与 server/discover 的结果可以缓存这么久
# JSON-RPC 错误码；-320xx 三个是 2026-07-28 定的。
PARSE, INVALID_REQUEST, NOT_FOUND, INVALID_PARAMS = -32700, -32600, -32601, -32602
HEADER_MISMATCH, UNSUPPORTED_VERSION = -32020, -32022

INSTRUCTIONS = '''Flow Board 给出这个产品的线上口径：线上代码所实现的业务规则（线上分支上的业务 SOP），以及验证这些规则的场景与结论；也给出别的分支正在新增或改、还没上线的口径。

查口径：search_rules 用简短的业务词找（多个词用空格分开），get_rule 取一条规则的线上原文、变更经过、别的分支正在改成什么、验证它的场景与还没写回的口径存疑；list_rules 看目录。转述口径时带上规则引用和出处里的分支、提交时间。

search_rules 的每条结果都标出是否已上线：已上线是线上分支上的原文；未上线是某个分支正在新增或改、还没合进线上分支的版本，转述时说明是哪个分支、还没上线。核对线上产品的行为以已上线的原文为准；测的是还没上线的功能（例如测试环境上某个分支的版本）时，对照那个分支那一版。

核对疑似缺陷时，先找到相关口径，再按三种情况处理：
- 产品行为违反线上原文：是缺陷，报缺陷时写上规则引用。
- 产品行为符合线上原文，使用者的预期来自“变更经过”里改之前的口径：不是缺陷，告诉使用者这条口径哪次改的、改成了什么。
- 口径没写到这个情况、写得有歧义，或使用者认为口径应当调整：用 raise_doubt 提出口径存疑，交给人决定。

整理新需求时，把需求逐条对照相关口径，标出沿用、修改（写明规则引用与改成什么）、新增；与“别的分支正在改”的内容相撞时一并标出。

口径存疑只由人决定。只有人在对话里明确说出了决定，才用 record_decision 转达，by 写做决定的人。
已决定的存疑写回业务 SOP 后关闭：用 settle_doubts 按决定改写规则，看板校验通过后写进本机检出的 SOP 并关闭这些存疑。只写人已经决定的内容，不写自己的推断。
一条口径带“待决定”的存疑时，在人决定之前不按自己的理解实现或下结论；带“已决定，待写回”的存疑时，以决定为准。'''


def text_of(lines):
    return '\n'.join(line for line in lines if line is not None)


def source_line(source):
    line = f"出处：线上分支 {source['branch']} · 提交 {source['commit']}（{source['committed_at']}）"
    line += f" · 取得于 {source['fetched_at']}" if source['fetched_at'] else ' · 还没有成功取得过，读的是本机已有的内容'
    if source.get('fetch_error'):
        line += f"\n注意：{source['fetch_error']}"
    return line


def where_of(item):
    parts = [item.get('branch'), f"环境 {item['environment']}" if item.get('environment') else None, item.get('at')]
    return ' · '.join(part for part in parts if part)


def quoted(text):
    return '\n'.join('> ' + line if line else '>' for line in text.split('\n'))


def doubt_lines(item):
    """一条存疑：编号、状态、挂在哪条规则上、谁提的、内容；已决定的带决定原文。"""
    lines = [f"- #{item['id']} {item['label']}：{item['title']}"
             f"（{item['rule'] or '没有规则覆盖'}；{item['raised_by']} {item['raised_via']}，{item['raised_at']}）"]
    lines.append(quoted(item['text']))
    if item.get('rule_changed'):
        lines.append('  提出之后线上这条规则改过，对照现在的原文看。')
    if item['decision']:
        lines.append(f"  决定（{item['decided_by']}，{item['decided_at']}）：")
        lines.append(quoted(item['decision']))
    for past in reversed(item['earlier_decisions']):
        lines.append(f"  此前的决定，已被上面的改写（{past['by']}，{past['at']}）：")
        lines.append(quoted(past['decision']))
    if item['closed_at']:
        lines.append(f"  已写回（{item['closed_by']}，{item['closed_at']}）" + (f"：{item['closed_note']}" if item['closed_note'] else ''))
    return lines


def scenario_line(item):
    where = where_of(item)
    return f"- {item['id']} {item['title']}：{item['label']}" + (f"（{where}）" if where else '')


def unreadable_line(files):
    """线上读不了的场景文件：里面的场景没有列出，“没有场景”因此未必是真的没有。"""
    return '注意：线上有读不了的场景文件，里面的场景没有列出：' + '、'.join(f"{item['file']}（{item['problem']}）" for item in files) if files else None


# ---- 工具 ----

def list_rules(context, arguments):
    result = online.catalog(context, sop=arguments.get('sop'), local=False)
    lines = [f"线上口径目录（共 {result['total']} 条规则）", source_line(result['source'])]
    for sop in result['sops']:
        lines += ['', f"## {sop['title']}（{sop['name']}）"]
        lines += [f"- `{rule['ref']}` {rule['title']}" + (f"  [存疑 {rule['doubts']} 条未写回]" if rule['doubts'] else '') for rule in sop['rules']]
    if result['incoming']:
        lines += ['', '## 线上还没有、分支上正在新增的规则']
        lines += [f"- `{item['ref']}` {item['title']}（分支 {item['branch']}，{item['by'] or '未署名'}）" for item in result['incoming']]
    if result['doubts_without_rule']:
        lines += ['', f"另有 {result['doubts_without_rule']} 条没有规则覆盖的口径存疑还没写回（list_doubts 查看）。"]
    return text_of(lines)


def search_rules(context, arguments):
    result = online.search(context, arguments.get('query'), limit=arguments.get('limit'), local=False)
    lines = [source_line(result['source'])]
    if not result['results']:
        lines.append(f"没有找到与“{result['query']}”相关的口径，线上和别的分支上正在改的都没有。"
                     '换成更短的业务词再找一次；仍然找不到，说明很可能没有规则覆盖这个业务点。')
    else:
        head = f"找到 {result['matched']} 条相关口径，按相关程度列出前 {len(result['results'])} 条："
        if result['partial']:
            head = f"没有整体相关的口径，下面 {len(result['results'])} 条只命中了查询里的部分字眼，很可能不相关："
        lines += [head, '（已上线：线上分支上的原文；未上线：别的分支正在新增或改、还没合进线上分支的那一版，写明分支、改的人与时间）']
        for index, item in enumerate(result['results'], 1):
            who = f"，{item['by'] or '未署名'}，{item['at']}" if not item['online'] else ''
            lines.append(f"{index}. [{item['standing']}{who}] `{item['ref']}` {item['title']} —— {item['sop_title']}"
                         + (f"  [存疑 {item['doubts']} 条未写回]" if item['doubts'] else ''))
            if item['snippet']:
                lines.append('   ' + item['snippet'])
        lines.append('用 get_rule 取全文再下结论（未上线的版本在“别的分支正在改”里）；列出的都不相关时，说明很可能没有规则覆盖这个业务点。')
    if result['partial'] and result['present']:
        lines.append('口径里出现的字眼：' + '、'.join(result['present']))
    if result['missing']:
        lines.append('口径里没有出现的字眼（线上和别的分支上都没有）：' + '、'.join(result['missing']))
    return text_of(lines)


def get_rule(context, arguments):
    result = online.show(context, arguments.get('ref'), local=False)
    rule = result.get('rule')
    if rule is None:
        lines = [f"# {result['ref']}", f"线上分支 {result['source']['branch']} 上还没有这条规则，下面是分支上正在新增的内容。", source_line(result['source'])]
    else:
        lines = [f"# {result['ref']} {rule['title']}", f"所属 SOP：{rule['sop_title']}（{rule['sop']}）", source_line(result['source']),
                 '', '## 线上原文', rule['text']]
        if rule['cites']:
            lines += ['', '引用的规则：' + '、'.join(f"`{item['ref']}`" + (f" {item['title']}" if item['title'] else '（线上没有）') for item in rule['cites'])]
        if rule['cited_by']:
            lines += ['', '被这些规则引用：' + '、'.join(f"`{item['ref']}` {item['title']}" for item in rule['cited_by'])]
        lines += ['', '## 变更经过（合并进线上分支的时间，新到旧）']
        for change in result['history']:
            lines.append(f"- {change['at']} {change['label']}（提交 {change['commit']}：{change['subject']}）")
            if change['before']:
                lines += ['  改之前的原文：', quoted(change['before'])]
        if not result['history']:
            lines.append('- 没有读到提交历史')
    lines += ['', '## 别的分支正在改（还没合并进线上分支）']
    for change in result['changing']:
        lines += [f"- 分支 {change['branch']}，{change['by'] or '未署名'}（{change['machine']}），{change['at']}，改成：", quoted(change['text'])]
    if not result['changing']:
        lines.append('- 没有')
    lines += ['', '## 验证这条口径的场景（线上这一版场景内容上最新的结论）']
    lines += [scenario_line(item) for item in result['scenarios']] or ['- 没有场景引用这条规则']
    lines.append(unreadable_line(result['unreadable']))
    lines += ['', '## 还没写回的口径存疑']
    for item in result['doubts']:
        lines += doubt_lines(item)
    if not result['doubts']:
        lines.append('- 没有')
    elif any(item['state'] == 'open' for item in result['doubts']):
        lines.append('这条口径有待决定的存疑：在人决定之前，不要按自己的理解实现或下结论。已决定、还没写回的，以决定为准。')
    else:
        lines.append('已决定、还没写回的存疑，以决定为准。')
    return text_of(lines)


def search_scenarios(context, arguments):
    query, rule, state = ((arguments.get(field) or '').strip() or None for field in ('query', 'rule', 'state'))
    if not (query or rule or state):
        raise APIError(422, 'invalid-arguments', [dict(field='query', problem='query、rule、state 至少给一个')])
    result = online.scenario_search(context, query=query, rule=rule, state=state, limit=arguments.get('limit'), local=False)
    lines = [source_line(result['source']), f"线上有 {result['matched']} 条符合的场景" + (f"，列出前 {len(result['scenarios'])} 条：" if result['scenarios'] else '。')]
    lines += [scenario_line(item) for item in result['scenarios']]
    if result['scenarios']:
        lines.append('状态是线上这一版场景内容上最新的结论；用 get_scenario 取起点、步骤、预期与禁止的副作用。')
    lines.append(unreadable_line(result['unreadable']))
    return text_of(lines)


def get_scenario(context, arguments):
    result = online.scenario(context, arguments.get('id'), local=False)
    scene = result['scenario']
    where = where_of(scene)
    lines = [f"# {scene['id']} {scene['title']}", source_line(result['source']),
             f"功能区：{scene['node_title']}（{scene['file']}）· 角色：{scene['actor']} · 优先级：{scene['priority']} · 入口：{scene['verify']}",
             f"状态：{scene['label']}" + (f"（{where}）" if where else '')]
    if scene['refs']:
        lines.append('依据：' + '、'.join(scene['refs']))
    for title, field in (('起点', 'initial_state'), ('步骤', 'steps'), ('预期', 'expected'), ('禁止的副作用', 'forbidden_effects')):
        lines += ['', f'## {title}']
        lines += [f'{index}. {value}' for index, value in enumerate(scene[field], 1)] or ['（无）']
    return text_of(lines)


def doubt_url(app, number):
    base = app.addresses[0] if app.lan and app.addresses else f'http://127.0.0.1:{app.port}'
    return f'{base}/p/{quote(app.project.name)}/rules#doubt-{number}'


def list_doubts(context, arguments, app):
    state = arguments.get('state') or 'pending'
    result = doubts.listing(context, state=None if state == 'all' else state, rule=arguments.get('rule') or None)
    counts = result['counts']
    lines = [f"口径存疑：待决定 {counts['open']} 条，已决定待写回 {counts['decided']} 条，已写回 {counts['closed']} 条。"]
    for item in result['doubts']:
        item['url'] = doubt_url(app, item['id'])
        lines += doubt_lines(item)
    if not result['doubts']:
        lines.append('没有符合条件的存疑。')
    return text_of(lines), dict(doubts=result['doubts'], counts=counts)


def raise_doubt(context, arguments, app):
    result = doubts.raise_doubt(context, title=arguments.get('title'), text=arguments.get('text'), by=arguments.get('by'),
                                via='mcp', rule=arguments.get('rule'))
    text = (f"已提出口径存疑 #{result['doubt']}（{result['label']}）" + (f"，挂在 {result['rule']} 上" if result['rule'] else '，没有规则覆盖')
            + '。等人决定后可用 list_doubts 查看决定。决定之前不要按自己的理解实现这条口径或下结论。')
    return text, dict(doubt=result['doubt'], state=result['state'], rule=result['rule'], url=doubt_url(app, result['doubt']))


def record_decision(context, arguments, _app):
    result = doubts.decide(context.store, arguments['doubt'], arguments['text'], by=arguments['by'])
    text = f"已记录{result['decided_by']}对口径存疑 #{result['doubt']} 的决定。写回业务 SOP 后关闭（settle_doubts 或开发者的会话）。"
    return text, dict(doubt=result['doubt'], state=result['state'], decided_by=result['decided_by'])


def settle_doubts(context, arguments, _app):
    result = authoring.write_back(context, arguments['file'], arguments['rules'], doubt_ids=arguments['doubts'], by=arguments['by'],
                                  branch=arguments.get('branch'))
    text = (f"已把口径存疑 {'、'.join(f'#{n}' for n in arguments['doubts'])} 的决定写回 {result['file']}"
            f"（检出 {result['checkout']}，分支 {result['branch'] or '游离'}）：{'、'.join(result['rules'])}。"
            + (f"关闭了 {'、'.join(f'#{n}' for n in result['settled'])}。" if result['settled'] else '')
            + (f"{'、'.join(f'#{n}' for n in result['unchanged'])} 之前已关闭。" if result['unchanged'] else '')
            + '改动还没提交，随这个分支由开发者提交。'
            + (f"资料还没写上：{'、'.join(result['sources_behind'])}{'（' + '；'.join(result['sources_lacking']) + '）' if result['sources_lacking'] else ''}。"
               '把这几条的结论告诉维护资料的人，写进资料。' if result['sources_behind'] else '')
            + (result['sources_note'] + '。' if result['sources_note'] else ''))
    return text, {field: result[field] for field in ('file', 'checkout', 'branch', 'rules', 'settled', 'unchanged', 'sources_behind')}


def text_property(description, **extra):
    return dict(type='string', description=description, **extra)


def object_schema(properties, *, optional=None):
    return dict(type='object', properties={**properties, **(optional or {})}, required=list(properties))


STRING = dict(type='string')
NULLABLE_STRING = dict(type=['string', 'null'])
INTEGER = dict(type='integer')
DOUBT_ITEM = object_schema(dict(id=INTEGER, title=STRING, text=STRING, state=dict(type='string', enum=list(doubts.STATES)),
                                rule=NULLABLE_STRING, raised_by=STRING, decision=NULLABLE_STRING, decided_by=NULLABLE_STRING, url=STRING))


TOOLS = (
    dict(name='search_rules', title='搜索口径', handler=search_rules, read_only=True,
         description='按业务词找业务规则，按相关程度排序，给出规则引用、标题、命中处的一行，并标出是否已上线：'
                     '线上分支上的原文是已上线，别的分支正在新增或改、还没合进线上分支的版本是未上线（写明分支与改的人）。'
                     '核对一个现象是不是缺陷、整理新需求要对照已有口径时先用它。查询写简短的业务词，多个词用空格分开（如“额度 锁定”）。',
         properties=dict(query=text_property('要找的业务词'), limit=dict(type='integer', description='最多列出几条，缺省 8，最多 20', minimum=1, maximum=20)),
         required=['query']),
    dict(name='get_rule', title='取一条线上口径', handler=get_rule, read_only=True,
         description='一条规则的线上原文与出处、变更经过（哪次改的、改之前是什么）、别的分支正在改成什么、验证它的场景与结论、还没写回的口径存疑。'
                     '下结论或转述口径之前用它取全文。',
         properties=dict(ref=text_property('规则引用，写成 <SOP 文件>.md#R<n>，取自 search_rules 或 list_rules')), required=['ref']),
    dict(name='list_rules', title='线上口径目录', handler=list_rules, read_only=True,
         description='线上全部业务规则的目录：按业务 SOP 分组的规则引用与标题，标出带未写回存疑的规则，以及分支上正在新增、线上还没有的规则。'
                     '想通览一块业务有哪些口径时用它。',
         properties=dict(sop=text_property('只列这份 SOP（文件名，可不带 .md）；不给列全部')), required=[]),
    dict(name='search_scenarios', title='搜索线上的场景', handler=search_scenarios, read_only=True,
         description='按文字、规则引用或状态找线上的验收场景，给出每条在线上这一版内容上最新的结论（通过、失败、未执行等）及其分支、环境与时间。'
                     '想知道一条口径或一块功能有没有被验证过时用它。',
         properties=dict(query=text_property('在场景编号、标题、功能区与预期里找的词，多个词都要出现'),
                         rule=text_property('只列引用这条规则的场景（规则引用）'),
                         state=text_property('只列这个状态的场景', enum=['pass', 'fail', 'blocked', 'changed', 'not-run', 'skip', 'draft', 'shipped']),
                         limit=dict(type='integer', description='最多列出几条，缺省 20，最多 50', minimum=1, maximum=50)),
         required=[]),
    dict(name='get_scenario', title='取一条线上的场景', handler=get_scenario, read_only=True,
         description='一条场景的起点、步骤、预期与禁止的副作用，以及它最新的结论。',
         properties=dict(id=text_property('场景编号，取自 search_scenarios 或 get_rule')), required=['id']),
    dict(name='list_doubts', title='口径存疑清单', handler=list_doubts, read_only=True,
         description='口径存疑及人的决定。提出存疑之后用它看有没有决定；整理需求时用它看哪些口径还悬着。',
         properties=dict(state=text_property('pending（缺省：待决定与已决定待写回）、open（待决定）、decided（已决定待写回）、closed（已写回）或 all',
                                             enum=['pending', 'open', 'decided', 'closed', 'all']),
                         rule=text_property('只列挂在这条规则上的（规则引用）')),
         required=[], outputSchema=object_schema(dict(doubts=dict(type='array', items=DOUBT_ITEM)),
                                                  optional=dict(counts=object_schema(dict.fromkeys(doubts.STATES, INTEGER))))),
    dict(name='raise_doubt', title='提出口径存疑', handler=raise_doubt, read_only=False,
         description='口径没写到某个情况、写得有歧义、与看到的产品行为对不上而拿不准谁对，或使用者认为口径应当调整时，提出一条口径存疑，交给人决定。'
                     '提出之前先用 search_rules 和 get_rule 确认没有现成的答案，也没有同样的存疑。',
         properties=dict(title=text_property('一句话写明存疑的点'),
                         text=text_property('看到的现象、原来的预期，以及为什么与口径对不上或口径没写到'),
                         by=text_property('提出人的姓名：你所代表的那个人'),
                         rule=text_property('存疑的规则引用（<SOP 文件>.md#R<n>）；没有规则覆盖这个业务点时不给')),
         required=['title', 'text', 'by'],
         outputSchema=object_schema(dict(doubt=INTEGER, state=dict(type='string', enum=['open']), url=STRING), optional=dict(rule=NULLABLE_STRING))),
    dict(name='record_decision', title='转达口径存疑的决定', handler=record_decision, read_only=False,
         description='只转达人在对话里明确说出的决定。by 写做决定的人，不能写 agent 自己。决定写回业务 SOP 后关闭（settle_doubts），这里不关闭。',
         properties=dict(doubt=dict(type='integer', description='口径存疑的编号', minimum=1, maximum=2**63 - 1),
                         text=text_property('决定原文，最长 4000 字', maxLength=4000),
                         by=text_property('在对话里明确做出决定的人的姓名')),
         required=['doubt', 'text', 'by'],
         outputSchema=object_schema(dict(doubt=INTEGER, state=dict(type='string', enum=['decided'])), optional=dict(decided_by=STRING))),
    dict(name='settle_doubts', title='把决定写回业务 SOP 并关闭存疑', handler=settle_doubts, read_only=False,
         description='按人已经作出的决定改写一份业务 SOP 的规则，写进本机检出里的这份 SOP，并关闭这些口径存疑。'
                     'rules 每项是一条规则改写后的整节（以 ### R<n> 标题开头，到下一条规则之前），已有规则整节替换；'
                     '没有规则覆盖的决定新增一条，编号接着往后排。先用 get_rule 取原文（未上线的在“别的分支正在改”里），只改决定涉及的句子，来源摘录（> 开头的行）原样保留。'
                     '校验与 sop submit 相同：存疑没有人的决定、挂在别的 SOP 上，或改完不合格时什么都不改。改动不提交，随分支由开发者提交。',
         properties=dict(file=text_property('SOP 文件名，如 某业务口径.md，取自规则引用 # 前面的部分'),
                         doubts=dict(type='array', description='这次写回的口径存疑编号，都须已有人的决定、挂在这份 SOP 上或没有规则覆盖',
                                     items=dict(type='integer', minimum=1, maximum=2**63 - 1), minItems=1, maxItems=50),
                         rules=dict(type='array', description='改写或新增的规则整节',
                                    items=object_schema(dict(rule=text_property('规则编号，如 R4'),
                                                             text=text_property('这条规则的整节 Markdown，以它的标题开头', maxLength=20000))),
                                    minItems=1, maxItems=40),
                         by=text_property('写回的人：你所代表的那个人或 agent 的名字，确认人另取做决定的人'),
                         branch=text_property('这份 SOP 在本机几个检出里都有时，写回哪个分支')),
         required=['file', 'doubts', 'rules', 'by'],
         outputSchema=object_schema(dict(file=STRING, checkout=STRING, branch=NULLABLE_STRING, rules=dict(type='array', items=STRING),
                                         settled=dict(type='array', items=INTEGER), unchanged=dict(type='array', items=INTEGER)),
                                    optional=dict(sources_behind=dict(type='array', items=STRING)))),
)
BY_NAME = {tool['name']: tool for tool in TOOLS}


def definitions():
    result = []
    for tool in TOOLS:
        definition = dict(name=tool['name'], title=tool['title'], description=tool['description'],
                          inputSchema=dict(type='object', properties=tool['properties'], required=tool['required'], additionalProperties=False),
                          annotations=dict(readOnlyHint=tool['read_only'], destructiveHint=False, openWorldHint=False))
        if 'outputSchema' in tool:
            definition['outputSchema'] = tool['outputSchema']
        result.append(definition)
    return result


def server_info(app):
    from importlib import metadata
    try:
        version = metadata.version('sop-board')
    except metadata.PackageNotFoundError:
        version = '0'
    return dict(name='flow-board', title='Flow Board · ' + app.project.name, version=version)


# ---- JSON-RPC ----

def reply(payload, status=200):
    return Response(status, json.dumps(payload, ensure_ascii=False, default=str).encode(), 'application/json; charset=utf-8')


def failure(identifier, code, message, *, status=200, data=None):
    error = dict(code=code, message=message)
    if data is not None:
        error['data'] = data
    return reply(dict(jsonrpc='2.0', id=identifier, error=error), status)


def header_value(value):
    """2026-07-28 的 Mcp-Name：含非 ASCII 字符的值包成 =?base64?…?=。"""
    if value.startswith('=?base64?') and value.endswith('?='):
        try:
            return base64.b64decode(value[len('=?base64?'):-2]).decode('utf-8')
        except ValueError:
            return value
    return value


def invalid(tool, arguments):
    """参数里对不上工具声明的各项：[{field, problem}]。声明见 TOOLS 的 properties：字符串（可带 enum）或带上下限的整数。"""
    problems = [dict(field=field, problem='没有这个参数') for field in sorted(set(arguments) - set(tool['properties']))]
    problems += [dict(field=field, problem='必须给出') for field in tool['required'] if field not in arguments]
    for field, value in arguments.items():
        declared = tool['properties'].get(field)
        if declared is not None:
            problems += mismatches(field, value, declared)
    return problems


def mismatches(field, value, declared):
    """一个参数对不上声明的地方：字符串（可带 enum、maxLength）、带上下限的整数、数组（条数上下限，每项按 items 核对）、
    对象（只认声明的字段，required 的都要有）。"""
    kind = declared['type']
    if kind == 'string':
        if not isinstance(value, str):
            return [dict(field=field, problem='须为字符串')]
        if 'enum' in declared and value not in declared['enum']:
            return [dict(field=field, problem='应为 ' + '、'.join(declared['enum']))]
        if 'maxLength' in declared and len(value) > declared['maxLength']:
            return [dict(field=field, problem=f"最长 {declared['maxLength']} 字")]
        return []
    if kind == 'integer':
        if type(value) is not int or not declared['minimum'] <= value <= declared['maximum']:
            return [dict(field=field, problem=f"须为 {declared['minimum']}～{declared['maximum']} 的整数")]
        return []
    if kind == 'array':
        if not isinstance(value, list) or not declared.get('minItems', 0) <= len(value) <= declared.get('maxItems', len(value)):
            return [dict(field=field, problem=f"须为数组，{declared.get('minItems', 0)}～{declared.get('maxItems', '不限')} 项")]
        return [problem for index, item in enumerate(value) for problem in mismatches(f'{field}[{index}]', item, declared['items'])]
    if kind == 'object':
        if not isinstance(value, dict):
            return [dict(field=field, problem='须为对象')]
        found = [dict(field=f'{field}.{name}', problem='没有这个字段') for name in sorted(set(value) - set(declared['properties']))]
        found += [dict(field=f'{field}.{name}', problem='必须给出') for name in declared.get('required', []) if name not in value]
        return found + [problem for name, item in value.items() if name in declared['properties']
                        for problem in mismatches(f'{field}.{name}', item, declared['properties'][name])]
    return []


def call_tool(app, params):
    from .web import context_for
    name, arguments = params.get('name'), params.get('arguments')
    tool = BY_NAME.get(name) if isinstance(name, str) else None
    if tool is None:
        return None
    if arguments is not None and not isinstance(arguments, dict):
        return dict(content=[dict(type='text', text='没有完成（invalid-arguments）：arguments 须为对象')], isError=True)
    # 没给、给了 null 或空字符串都算没给：模型常把不用的可选参数这样传。
    arguments = {field: value for field, value in (arguments or {}).items() if value is not None and value != ''}
    try:
        problems = invalid(tool, arguments)
        if problems:
            raise APIError(422, 'invalid-arguments', problems)
        context = context_for(app, None)
        result = dict(isError=False)
        if 'outputSchema' in tool:
            text, result['structuredContent'] = tool['handler'](context, arguments, app)
        else:
            text = tool['handler'](context, arguments)
        result['content'] = [dict(type='text', text=text)]
        return result
    except APIError as error:
        # 业务上的拒绝（规则不存在、还没声明线上分支、参数不合格）是工具的执行结果，让模型看到原因后自己改正。
        problems = getattr(error, 'lan_problems', error.problems)
        detail = '；'.join(f"{item['field']}：{item['problem']}" if item.get('field') else item.get('problem', '') for item in problems)
        return dict(content=[dict(type='text', text=f'没有完成（{error.code}）：{detail}')], isError=True)


def own_origin(app, origin):
    """Origin 的主机是不是看板自己的地址。浏览器里的网页经 DNS 重绑定把别的域名指到看板时，Origin 与 Host 相同、但不是看板的地址；
    agent 客户端不带 Origin。"""
    try:
        host = urlsplit(origin).hostname
    except ValueError:
        return False
    return host in {'localhost', '127.0.0.1', '::1', *(urlsplit(address).hostname for address in app.addresses)}


@route('POST', '/mcp', 'lan', raw_body=True)
def mcp_post(app, request):
    origin = request.headers.get('Origin')
    if origin is not None and not own_origin(app, origin):
        return failure(None, INVALID_REQUEST, 'Origin 不是看板的地址', status=403)
    if request.headers.get_content_type() != 'application/json':
        return failure(None, INVALID_REQUEST, 'Content-Type 须为 application/json', status=415)
    try:
        body = json.loads(request.raw.decode('utf-8'))
    except (UnicodeError, ValueError, RecursionError):
        return failure(None, PARSE, 'Parse error：请求正文须为 UTF-8 JSON', status=400)
    if isinstance(body, dict) and 'method' not in body and ('result' in body or 'error' in body):
        return Response(202, b'', 'application/json')      # 客户端发来的响应：这里从不向客户端发请求，收下即可
    if not isinstance(body, dict) or body.get('jsonrpc') != '2.0' or not isinstance(body.get('method'), str):
        return failure(None, INVALID_REQUEST, 'Invalid Request：一次请求只带一条 JSON-RPC 2.0 消息', status=400)
    method, params = body['method'], body.get('params', {})
    if 'id' not in body:
        return Response(202, b'', 'application/json')      # 通知（如 notifications/initialized）
    identifier = body['id']
    if isinstance(identifier, bool) or not isinstance(identifier, (str, int)):
        return failure(None, INVALID_REQUEST, 'Invalid Request：id 须为字符串或整数', status=400)
    if not isinstance(params, dict):
        return failure(identifier, INVALID_PARAMS, 'params 须为对象', status=400)
    meta = params.get('_meta') if isinstance(params.get('_meta'), dict) else {}
    header, version = request.headers.get('MCP-Protocol-Version'), meta.get(META + 'protocolVersion')
    supported = dict(supported=[*MODERN, *LEGACY])
    # 2026-07-28 的请求：_meta 里带协议版本；只在请求头里写了这个版本、或调用只有它才有的 server/discover 的，也按它的规矩核对。
    modern = version is not None or header in MODERN or method == 'server/discover'
    if modern:
        if version is None:
            return failure(identifier, INVALID_PARAMS, f'_meta 缺少 {META}protocolVersion', status=400)
        if version not in MODERN:
            return failure(identifier, UNSUPPORTED_VERSION, 'Unsupported protocol version', status=400, data=dict(supported, requested=version))
        if not isinstance(meta.get(META + 'clientCapabilities'), dict):
            return failure(identifier, INVALID_PARAMS, f'_meta 缺少 {META}clientCapabilities', status=400)
        named = request.headers.get('Mcp-Name')
        if (header != version or request.headers.get('Mcp-Method') != method
                or (method == 'tools/call' and (named is None or header_value(named) != params.get('name')))):
            return failure(identifier, HEADER_MISMATCH, 'MCP-Protocol-Version、Mcp-Method（tools/call 另有 Mcp-Name）请求头必须给出，并与请求正文一致',
                           status=400)
    elif header is not None and header not in LEGACY:
        return failure(identifier, UNSUPPORTED_VERSION, 'Unsupported protocol version', status=400, data=dict(supported, requested=header))

    def done(result):
        # 2026-07-28 的结果都带 resultType 与服务端信息；握手式的客户端不认识这些字段，不带。
        if modern:
            result = dict(result, resultType='complete', _meta={**result.get('_meta', {}), META + 'serverInfo': server_info(app)})
        return reply(dict(jsonrpc='2.0', id=identifier, result=result))

    if method == 'tools/list':
        return done(dict(tools=definitions(), **(dict(ttlMs=CACHE_MS, cacheScope='public') if modern else {})))
    if method == 'tools/call':
        result = call_tool(app, params)
        if result is None:
            return failure(identifier, INVALID_PARAMS, f"Unknown tool: {params.get('name')}")
        return done(result)
    # 握手与 ping 只在握手式的修订里有，server/discover 只在 2026-07-28 里有。
    if method == 'server/discover' and modern:
        return done(dict(supportedVersions=[*MODERN, *LEGACY], capabilities=dict(tools={}), instructions=INSTRUCTIONS,
                         ttlMs=CACHE_MS, cacheScope='public'))
    if method == 'initialize' and not modern:
        requested = params.get('protocolVersion')
        return done(dict(protocolVersion=requested if requested in LEGACY else LEGACY[0], capabilities=dict(tools={}),
                         serverInfo=server_info(app), instructions=INSTRUCTIONS))
    if method == 'ping' and not modern:
        return done({})
    return failure(identifier, NOT_FOUND, f'Method not found: {method}', status=404 if modern else 200)


@route('GET', '/mcp', 'lan')
@route('DELETE', '/mcp', 'lan')
def mcp_other(app, request):
    """不提供事件流，也没有会话可结束。"""
    return Response(405, json.dumps(dict(jsonrpc='2.0', id=None, error=dict(code=INVALID_REQUEST, message='这个入口只接受 POST'))).encode(),
                    'application/json; charset=utf-8', headers=[('Allow', 'POST')])
