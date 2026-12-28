"""审阅说明。发布和读取用同一套解析，核对、批注与页面共用单元。"""
import json
import re

from . import sop_rules
from .sop_markdown import inline

UNVERIFIED = '这次没验到的'


def diagram(source, line, error):
    flow = re.match(r'flowchart\b', source)
    if not re.match(r'(flowchart|sequenceDiagram|stateDiagram-v2)\b', source):
        error(line, '图请用 flowchart、sequenceDiagram 或 stateDiagram-v2')
    for i, raw in enumerate(source.splitlines(), line + 1):
        if re.search(r'%%\s*\{|(?<![a-z])(?:click|style|classDef|linkStyle|href)\b|\bclass\s', raw, re.I):
            error(i, '图里不能写指令、链接或样式，请用 :::good、:::bad、:::muted')
        if ':::' in raw and (not flow or re.search(r':::(?!(?:good|bad|muted)(?=\s|;|$))', raw)):
            error(i, '只有流程图能标颜色，限 :::good、:::bad、:::muted')
        labels = re.findall(r'"([^"]*)"', raw)
        if flow:
            labels.extend(re.findall(r'[\[({|]([^\[\](){}|"]+)[\])}|]', raw))
            labels.extend(re.findall(r'--\s+(.+?)\s+-->', raw))
            for token in re.split(r'--+>|==+>|-\.->|;', raw):
                name = token.split(':::')[0].strip()
                if re.fullmatch(r'[\w-]+', name):
                    labels.append(name)
        else:
            # 消息和状态转移用冒号，参与者别名用 as。冒号之后的文字可能还带时间。
            if ':' in raw:
                labels.append(raw.split(':', 1)[1].strip())
            elif ' as ' in raw:
                labels.append(raw.split(' as ', 1)[1].strip())
            elif not labels:
                labels.extend(re.split(r'\s*-->\s*|\s*->>\s*', raw.strip()))
        if any(len(x.strip().strip('"')) > 30 for x in labels):
            error(i, '图中每个框或连线的文字请缩短到 30 字以内')


def parse(view, sop, body, problems):
    lines = body.splitlines()
    sections, questions, points = [], [], []
    lead = ''
    section = question = None
    deciding = False
    decision_line = None
    codes = re.compile(r'(?<![A-Za-z0-9_-])[A-Z0-9_-]+-[PN]\d+(?![A-Za-z0-9_-])')
    known = set(view.scenes)
    unusual = [key for key in known if not re.fullmatch('[A-Za-z0-9_-]+', key)]

    def error(n, message):
        problems.append(dict(field=f'{sop}:{n}', problem=message))

    def visible(n, text, limit, label):
        plain = inline(text)[1]
        if not plain.strip() and label != '表格一格':
            error(n, label + '不能为空')
        if len(plain) > limit:
            error(n, f'{label}请缩短到 {limit} 字以内')
        if (codes.search(plain) or known.intersection(re.findall(r'[A-Za-z0-9_-]+', plain))
                or any(key in plain for key in unusual) or re.search(r'TC_|inbox:', plain)):
            error(n, '正文请去掉用例和场景编号，场景编号只写在末列或句末方括号里')
        if re.search(r'<(?:/?[a-zA-Z][^>]*|![^>]*)>', text):
            error(n, '请去掉 HTML，改用纯文字')
        return text

    def rule(n, name):
        ref = sop_rules.reference(sop, name)
        if ref not in view.by_ref:
            error(n, f'请改用本 SOP 中存在的规则，找不到 {name}')
        return ref

    def row(n, kind, cells, link, headers=None):
        keys, rules, reason = [], [], ''
        if match := re.fullmatch(r'—\s*(R\d+[a-zA-Z]*)：\s*(\S.*)', link):
            rules.append(rule(n, match[1]))
            reason = visible(n, match[2], 80 if headers else 160, '理由')
        elif not link or link.startswith('—'):
            error(n, '请写场景编号，多条用顿号隔开；无法验证时写“— R1：理由”')
        else:
            keys = list(dict.fromkeys(x.strip() for x in link.split('、')))
            for key in keys:
                if key not in view.scenes:
                    error(n, f'找不到场景“{key}”，请核对编号')
                elif any(r not in view.by_ref for r in sop_rules.rule_refs(view.scenes[key].get('refs'))):
                    error(n, f'{key} 引用的规则不存在，请先修正场景')
        if not any(cells):
            error(n, '请写明这一行验证的情况和结果')
        text = ' | '.join(cells) + (f' [{link}]' if reason else '')
        section['blocks'].append(dict(kind=kind, cells=cells, headers=headers, scenes=keys,
                                      rules=rules, reason=reason, text=text))

    i = 0
    while i < len(lines):
        raw = lines[i].strip()
        i += 1
        n = i
        if not raw:
            continue
        if lines[n - 1].startswith(('    ', '\t')):
            error(n, '请去掉代码缩进，正文直接写在行首')
        if raw.startswith('## '):
            title = raw[3:].strip()
            deciding = title == '要你定的'
            question = None
            if deciding:
                if sections or decision_line or not lead:
                    error(n, '“要你定的”只能写一次，紧跟结论和要点')
                section = None
                decision_line = n
            else:
                section = dict(title=visible(n, title, 40, '节标题'), blocks=[], line=n)
                sections.append(section)
            continue
        if deciding and raw.startswith('### '):
            match = re.fullmatch(r'###\s+(.+?)\s*[（(](R\d+[a-zA-Z]*)[）)]', raw)
            if not match:
                error(n, '问题请写成“### 问题（R1）”')
                continue
            question = dict(title=visible(n, match[1], 40, '问题'), rule=rule(n, match[2]),
                            current='', options=[], line=n)
            questions.append(question)
            continue
        if raw.startswith('```'):
            start = i
            while i < len(lines) and lines[i].strip() != '```':
                i += 1
            source = '\n'.join(lines[start:i])
            if i == len(lines):
                error(n, '请用 ``` 结束图')
            i += 1
            if not section or raw != '```mermaid' or any(b['kind'] == 'diagram' for b in section['blocks']):
                error(n, '只允许在正文节里写一个 mermaid 代码块')
                continue
            diagram(source, n, error)
            for j, part in enumerate(source.splitlines(), n + 1):
                if part.strip():
                    visible(j, part, len(part) + 1, '图')
            section['blocks'].append(dict(kind='diagram', text=source))
            continue
        if raw.startswith(('#', '>', '~~~', '* ', '+ ')) or re.fullmatch(r'[-*_]{3,}|\d+\)\s+.*', raw):
            error(n, '请改用 ## 节标题、段落、- 或 1. 列表、表格或 mermaid 图')
            continue
        if raw.startswith('|'):
            table = [raw]
            while i < len(lines) and lines[i].strip().startswith('|'):
                table.append(lines[i].strip())
                i += 1
            if not section:
                error(n, '表格请放在正文节里')
                continue
            headers, *rows = [[x.strip() for x in t.removeprefix('|').removesuffix('|').split('|')] for t in table]
            if len(headers) not in (3, 4) or headers[-1] != '场景':
                error(n, '表格要有 2～3 列文字，最后再加一列“场景”')
            for h in headers:
                visible(n, h, 80, '表头')
            if not rows or len(rows[0]) != len(headers) or not all(re.fullmatch(':?-{3,}:?', x) for x in rows[0]):
                error(n + 1, '请为每列写 --- 分隔线')
            if len(rows) < 2:
                error(n, '请在表头下写数据行')
            for j, values in enumerate(rows[1:], n + 2):
                if len(values) != len(headers):
                    error(j, f'表格列数与表头不同，应为 {len(headers)} 列')
                for value in values[:-1]:
                    visible(j, value, 80, '表格一格')
                row(j, 'table', values[:-1], values[-1], headers[:-1])
            continue
        marker = re.match(r'(-|\d+\.)\s+', raw)
        text = raw[marker.end():] if marker else raw
        if marker and marker[1] != '-' and not section:
            error(n, '要点与选项请用 - 列出')
        if deciding:
            if not question:
                error(n, '请先写 ### 问题（R1）')
            elif marker:
                question['options'].append(visible(n, text, 100, '选项'))
            elif question['current'] or question['options']:
                error(n, '请在选项前用一段话写现在怎么做')
            else:
                question['current'] = visible(n, text, 160, '现在怎么做')
        elif not section:
            if marker and lead:
                points.append(visible(n, text, 100, '要点'))
                if len(points) > 4:
                    error(n, '结论后至多写四条要点')
            elif marker or lead:
                error(n, '开头先写一段结论，随后只用 - 写要点')
            else:
                lead = visible(n, text, 150, '结论')
        elif match := re.search(r'\[([^\[\]]*)\]$', text):
            kind = ('bullet' if marker[1] == '-' else 'number') if marker else 'paragraph'
            row(n, kind, [visible(n, text[:match.start()].strip(), 160, '正文')], match[1].strip())
        else:
            if marker:
                error(n, '列表项末尾请写 [场景编号] 或 [— R1：理由]')
            section['blocks'].append(dict(kind='intro', text=visible(n, text, 160, '段落')))
    if not lead:
        error(1, '请在开头写一段结论')
    if not sections:
        error(1, '请写 1～12 节正文')
    elif len(sections) > 12:
        error(sections[12]['line'], '正文最多 12 节，请合并相近的问题')
    if decision_line and not questions:
        error(decision_line, '请在“要你定的”下写问题，或去掉这节')
    for q in questions:
        if not q['current'] or not 2 <= len(q['options']) <= 4:
            error(q['line'], '请写一段现在怎么做，再列出 2～4 个选项')
    for s in sections:
        if not s['blocks']:
            error(s['line'], '请补充这一节的正文')
        if s['title'] == UNVERIFIED:
            if s is not sections[-1]:
                error(s['line'], f'“{UNVERIFIED}”只写一次，放在最后')
            if any(b['kind'] != 'bullet' or not b['reason'] for b in s['blocks']):
                error(s['line'], f'“{UNVERIFIED}”只用 - 列出，每条末尾写 [— R1：为什么没验到]')
    doc = dict(lead=lead, points=points, questions=questions, sections=sections)
    doc['units'] = units(view, sop, doc)
    return doc


def units(view, sop, doc):
    result = {}

    def add(at, kind, title, text, keys=(), rules=(), headers=None, children=(), dropped=()):
        keys = sorted(set(keys))
        links = set(rules)
        for key in keys:
            links.update(sop_rules.rule_refs(view.scenes.get(key, {}).get('refs')))
        scenes = [(k, view.scenes.get(k, {}).get('fingerprint')) for k in keys]
        refs = [(r, view.rule_body(r)) for r in sorted(links)]
        # 节说明和结论也要与下方的行一致。行号不参与计算，插行只影响上层与新增行。
        content = [kind, title, headers, text, scenes, refs, list(children), *dropped]
        digest = sop_rules.digest(json.dumps(content, ensure_ascii=False))
        result[at] = dict(at=at, text=text, scenes=keys, rules=sorted(links), digest=digest,
                          checked=digest in view.checked_units)

    for i, q in enumerate(doc['questions'], 1):
        q['at'] = f'Q{i}'
        add(q['at'], 'question', '要你定的', '\n'.join([q['title'], q['current'], *q['options']]), rules=[q['rule']])
    all_keys = set()
    for i, s in enumerate(doc['sections'], 1):
        s['at'] = str(i)
        keys, rules, intro = set(), set(), []
        rows = []
        for b in s['blocks']:
            if 'scenes' not in b:
                intro.append(('```mermaid\n' + b['text'] + '\n```') if b['kind'] == 'diagram' else b['text'])
                continue
            keys.update(b['scenes'])
            rules.update(b['rules'])
            b['at'] = f'{i}.{len(rows) + 1}'
            add(b['at'], b['kind'], s['title'], b['text'], b['scenes'], b['rules'], b['headers'])
            rows.append(result[b['at']]['digest'])
        if intro:
            add(str(i), 'section', s['title'], '\n\n'.join(intro), keys, rules, children=rows)
        all_keys.update(keys)
    add('0', 'lead', '', '\n'.join([doc['lead'], *doc['points']]), all_keys,
        children=[u['digest'] for u in result.values()],
        # 决定不补的缺口变了，要重新判断说明有没有告诉读者。
        dropped=[[ref, *gap.values()] for ref, gaps in sorted(view.dropped.items()) if ref.split('#')[0] == sop for gap in gaps])
    return result
