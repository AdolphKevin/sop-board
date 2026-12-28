"""SOP 规则：从场景目录的业务 SOP（.md）取出每条规则的编号、标题、原文与它引用的规则。

规则是「业务规则」一节里标题以 R<n> 开头的小节，到下一个同级或更高级的标题为止。规则编号是口径的锚点：
引用一律写成 `<SOP 文件>.md#R<n>`（场景的 refs 与 SOP 正文相同），上线记录保存规则原文，分支之间据此比较谁改了哪条口径。
"""
import hashlib
import re

from .sop_markdown import FENCE, HEADING, inline

SECTION = '业务规则'
RULE = re.compile(r'(R[0-9]+[A-Za-z]*)(?![0-9A-Za-z_])')
# 固定写法的规则引用：<SOP 文件>.md#R<n>。文件名不含空白、# 与成对的括号、书名号、引号。
REF = re.compile(r'([^\s#《》「」“”"\'`()（）\[\]<>，。；、：]+\.md)#(R[0-9]+[A-Za-z]*)(?![0-9A-Za-z_])')
# 散文写法的规则引用：《某文件》R3、R4～R6、主 SOP R35、本 SOP R6。合并与写 SOP 时提示改成固定写法。
LOOSE = re.compile(r'(?:》|SOP)\s*R[0-9]+|R[0-9]+\s*[-–—~～至到]\s*R?[0-9]+')


def reference(sop, rule):
    return f'{sop}#{rule}'


def split_reference(value):
    """`<SOP 文件>.md#R<n>` → (文件名, 规则编号)；不是这种写法时返回 None。"""
    found = REF.fullmatch(value.strip()) if isinstance(value, str) else None
    return (found[1], found[2]) if found else None


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


RANGE = re.compile(r'R([0-9]+)\s*[-–—~～至到]\s*R?([0-9]+)')


def meaning(text):
    """规则原文的口径摘要：只改引用写法（散文写法改成固定写法、区间展开、加反引号或空格）时不变。
    引用只留规则编号：固定写法、《某文件》R<n>、组织/主/本/该 SOP R<n> 化成同一串编号，不比较引用指向哪份 SOP。"""
    text = REF.sub(lambda m: m[2], text).replace('`', '')
    text = re.sub(r'《[^》\n]*》(?=\s*R[0-9])', '', text)
    text = re.sub(r'(?:组织|主|本|该)\s*SOP\s*(?=[RQ][0-9])', '', text)
    text = RANGE.sub(lambda m: '、'.join(f'R{n}' for n in range(int(m[1]), int(m[2]) + 1)) if 0 < int(m[2]) - int(m[1]) <= 100 else m[0], text)
    return digest(re.sub(r'\s', '', text))


def normalize(lines):
    text = '\n'.join(line.rstrip() for line in lines)
    return text.strip('\n')


def rules_in(raw, name):
    """一份 SOP 里的规则，按出现顺序：{rule, title, text, digest, meaning, cites, loose}。digest 是原文摘要，meaning 是口径摘要（见 meaning）。

    cites 是正文里固定写法引用的其他规则（去重，不含自己）；loose 是正文里散文写法的规则引用所在的行。
    同一编号在「业务规则」里出现多次时只取第一处，其余记在返回的第二项 duplicates。"""
    lines = raw.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    headings, fence = [], None
    for index, line in enumerate(lines):
        opening = FENCE.match(line)
        if fence:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*', line):
                fence = None
            continue
        if opening:
            fence = opening[1]
            continue
        heading = HEADING.match(line)
        if heading:
            text = inline(re.sub(r'[ \t]+#+[ \t]*$', '', heading[2]))[1].strip()
            headings.append((index, len(heading[1]), text))
    # 规则只在「业务规则」一节里：别的章节按规则编号起的小标题（如「R6 的依据」）不是规则。
    section = next((position for position, (_, level, text) in enumerate(headings) if level == 2 and text == SECTION), None)
    if section is None:
        return [], []
    closing = next((position for position, (_, level, _) in enumerate(headings) if position > section and level <= 2), len(headings))
    rules, spans, duplicates = [], {}, []
    for position in range(section + 1, closing):
        index, level, text = headings[position]
        found = RULE.match(text)
        if not found:
            continue
        end = next((later for later, other, _ in headings[position + 1:] if other <= level), len(lines))
        if found[1] in spans:
            # 规则自己正文里再起的同编号小标题（如「R33 补充」）是这条规则的一部分，不算重复。
            if not spans[found[1]][0] < index < spans[found[1]][1]:
                duplicates.append(found[1])
            continue
        spans[found[1]] = (index, end)
        body = normalize(lines[index:end])
        own = reference(name, found[1])
        cites = list(dict.fromkeys(reference(m[1], m[2]) for m in REF.finditer(body) if reference(m[1], m[2]) != own))
        loose = [line.strip() for line in body.split('\n')[1:] if LOOSE.search(REF.sub('', line))]
        rules.append(dict(rule=found[1], title=text, text=body, digest=digest(body), meaning=meaning(body), cites=cites, loose=loose))
    return rules, duplicates


def layout(raw):
    """「业务规则」一节的位置：{lines, spans: 规则编号 → (起始行, 结束行, 标题级别), end: 这一节结束的行}；没有这一节时返回 None。
    行号对应 lines（统一换行后按行切开），结束行不含在内。同编号再出现（规则正文里的同编号小标题或重复的规则）只取第一处。"""
    lines = raw.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    headings, fence = [], None
    for index, line in enumerate(lines):
        opening = FENCE.match(line)
        if fence:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*', line):
                fence = None
            continue
        if opening:
            fence = opening[1]
            continue
        heading = HEADING.match(line)
        if heading:
            headings.append((index, len(heading[1]), inline(re.sub(r'[ \t]+#+[ \t]*$', '', heading[2]))[1].strip()))
    section = next((position for position, (_, level, text) in enumerate(headings) if level == 2 and text == SECTION), None)
    if section is None:
        return None
    closing = next((position for position, (_, level, _) in enumerate(headings) if position > section and level <= 2), len(headings))
    end = headings[closing][0] if closing < len(headings) else len(lines)
    spans = {}
    for position in range(section + 1, closing):
        index, level, text = headings[position]
        found = RULE.match(text)
        if found and found[1] not in spans:
            spans[found[1]] = (index, next((later for later, other, _ in headings[position + 1:closing] if other <= level), end), level)
    return dict(lines=lines, spans=spans, end=end)


def sop_names(directory):
    """场景目录里的 SOP 文件名（只列名字，不读内容）。"""
    if directory is None or not directory.is_dir():
        return set()
    return {path.name for path in directory.glob('*.md') if not path.is_symlink() and path.is_file()}


def scan(directory, *, texts=None):
    """场景目录里每份 SOP 的规则：{文件名: [规则]}；读不了的文件略过。"""
    result = {}
    for name in sorted(sop_names(directory)):
        try:
            raw = (directory / name).read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            continue
        rules, _ = rules_in(raw, name)
        if texts is not None:
            texts[name] = raw
        if rules:
            result[name] = rules
    return result


def broken_cites(rules, name, directory):
    """name 这份 SOP（规则取自 rules_in）里固定写法的引用中，指向场景目录里不存在的 SOP 或规则编号的。
    只读被引用的那几份 SOP。返回 ([{rule, ref, file, number, meant}], {缺编号的文件: [(编号, 标题)]})：
    number 为 None 表示没有这份 SOP；meant 是引用紧跟在文字后面、前面的字被算进文件名时本来的文件名。"""
    names = sop_names(directory) | {name}
    known = {name: [(rule['rule'], rule['title']) for rule in rules]}
    broken = []
    for rule in rules:
        for ref in rule['cites']:
            sop, number = split_reference(ref)
            if sop not in names:
                meant = max((other for other in names if sop.endswith(other) and sop != other), key=len, default=None)
                broken.append(dict(rule=rule['rule'], ref=ref, file=sop, number=None, meant=meant))
                continue
            if sop not in known:
                cited, _ = rules_in((directory / sop).read_text(encoding='utf-8'), sop)
                known[sop] = [(item['rule'], item['title']) for item in cited]
            if number not in {rule_number for rule_number, _ in known[sop]}:
                broken.append(dict(rule=rule['rule'], ref=ref, file=sop, number=number, meant=None))
    return broken, {item['file']: known[item['file']] for item in broken if item['number']}


def rule_refs(refs):
    """场景 refs 里固定写法的规则引用，按原顺序。"""
    return [value.strip() for value in refs or [] if split_reference(value)]
