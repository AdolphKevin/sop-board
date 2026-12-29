"""规则引用的资料原文：在资料里逐字找，按句比较资料的两版。只处理文字，不读仓库（见 sources）。

规则里 > 开头的行是它引用的原文，一行一处，省略的地方写“……”。资料可以是 Markdown、HTML 或代码，不要求固定格式：
去掉标签与划掉的文字，按行与句末标点切成句子（表格的每一格、代码里的每个字符串各自切），再拿去掉空格与排版记号的字来找、来比。
只抄了半句的，比较时看它所在的整句：原来的话还在、后面加了限制，也是改了。“……”两边原来在同一行的，只和那一行比。代码里没有规则引用的改动，只看写给人看的文字。
"""
from bisect import bisect_left, bisect_right
import difflib
from functools import cached_property
import hashlib
import html
from itertools import accumulate
from pathlib import PurePosixPath
import re
from typing import NamedTuple
import unicodedata

from . import sop_rules
from .sop_markdown import FENCE

LARGEST = 4 * 1024 * 1024       # 超过这么多字节的资料不逐句比较
ALIKE = 0.5                     # 两句至少这么像，才说“最接近的是”
PROSE = ('', '.md', '.markdown', '.mdx', '.txt', '.html', '.htm', '.rst', '.adoc', '.csv', '.tsv')      # 别的文件按代码看

# 比较时不算的字：引号、排版记号、空格与看不见的字符；破折号和连字符的各种写法、中英文句号算同一个。
IGNORED = dict.fromkeys(map(ord, '“”‘’「」『』"\'`*_\\| \t\r\n\v\f\x1c\x1d\x1e\x1f\x85\u2028\u2029\xad\u200b\u200c\u200d\u200e\u200f\u2060\ufeff'))
SAME = IGNORED | dict.fromkeys(map(ord, '‐‑‒–—―−'), '-') | {ord('。'): '.'}
EDGE = '.,;:!、()[]{}'          # 一句话首尾的这些标点不算；问号留着，陈述变成疑问是改了
ELLIPSIS = re.compile(r'…+|⋯+|\.{3,}|。{3,}')

ATTRIBUTES = r'(?:\s+[A-Za-z_:@][\w:.@-]*(?:\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s"\'<>]+))?)*\s*/?>'
BLOCK_TAG = re.compile(r'</?(?:p|div|li|ul|ol|table|thead|tbody|tr|h[1-6]|br|hr|section|article|main|header|footer|nav|blockquote|dl|dt|dd|pre|option)'
                       + ATTRIBUTES, re.I)
INLINE_TAG = re.compile(r'</?(?:a|abbr|b|big|button|cite|code|em|font|i|img|input|ins|kbd|label|mark|small|span|strong|sub|sup|td|th|u|var)'
                        + ATTRIBUTES, re.I)
STRUCK = re.compile(r'~~[^~\n]+~~|<(del|s|strike)\b[^<>]*>.*?</\1\s*>|<!--.*?-->', re.S | re.I)
SCRIPT = re.compile(r'<(script|style)\b[^<>]*>.*?</\1\s*>', re.S | re.I)
LINK = re.compile(r'!?\[([^\]\n]*)\]\((?:https?://|mailto:|\.{0,2}/|#)[^)\s]*\)')

# 行首的列表记号、编号、标题与引用记号。
LEAD = re.compile(r'\s*(?:>\s*)*(?:[-+*•]\s+(?:\[[ xX]\]\s+)?|#{1,6}\s+|[0-9]+[.)]\s+|[0-9]+、|[（(][0-9]{1,2}[)）]|[一二三四五六七八九十]{1,3}、)?')
# 句子到句末标点为止；代码里引号括起的字符串各自算。
ENDS = re.compile(r'(?<=[。！？；!?;])|(?<=[A-Za-z0-9)\]][.])\s+(?=[A-Z])'
                  r'|(?<=[\[{(,:=+])\s*(?=[\'"`])|(?<=[\'"`])\s*(?=[\]}),:;+])')
# 代码里写给人看的文字：有中日韩文字，或连着三个以上的单词。注释、取值和代码本身不算。
SPOKEN = re.compile(r'(?!\s*(?://|/\*|\*)).*?(?:[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]|[A-Za-z]{2,}(?:[ ,\'’-]+[A-Za-z0-9]+){2,})', re.S)
# 引用上面写明出自哪份资料的那一行。
LEAD_IN = re.compile(r'\W*(?:(?:来源|出处|资料|依据|原文|引自)\s*\**\s*(?:[（(][^）)]*[)）]\s*)?\**\s*(?:[：:]|S?[0-9]+(?![0-9A-Za-z]))|S[0-9]+(?![0-9A-Za-z]))')


def norm(text):
    """留下用来比较的字：不算空格、排版记号与引号样式，全角半角算同一个；数字、标点与大小写都留着。"""
    return unicodedata.normalize('NFKC', text).translate(SAME)


def plain(text):
    """去掉标签、链接地址与划掉的文字；代码字符串里写成 \\n 的换行也算换行。"""
    text = LINK.sub(r'\1', STRUCK.sub('', text.replace('\r\n', '\n').replace('\r', '\n').replace('\\n', '\n')))
    return html.unescape(INLINE_TAG.sub('', BLOCK_TAG.sub('\n', text)))


def worded(text):
    return re.search(r'[^\W_]', text) is not None


# ---- 规则这一边 ----

def citations(text):
    source = None
    for line, quoted in lined(text, include_code=False):
        if quoted:
            if source is not None or worded(line):
                yield source, line.lstrip()[1:].strip()
            source = None
        elif line.strip():
            if source is not None:
                yield source, ''
            match = re.fullmatch(r'\s*来源[：:]\s*要定的事\s*#([0-9]+)\s*', line)
            source = int(match[1]) if match else None
    if source is not None:
        yield source, ''


def marks(text):
    return [value for number, value in citations(text) if number is None]


def decisions(text):
    return [(number, value) for number, value in citations(text) if number is not None]


def lined(text, *, include_code=True):
    """[(一行, 是不是引用)]。"""
    result, fence = [], None
    for line in text.split('\n'):
        opening = FENCE.match(line)
        if fence:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*', line):
                fence = None
        elif opening:
            fence = opening[1]
        else:
            result.append((line, line.lstrip().startswith('>')))
            continue
        if include_code:
            result.append((line, False))
    return result


def pieces(quote):
    """一处引用在“……”断开的几段，各要连着找到。"""
    found = (norm(LEAD.sub('', part, count=1)).strip(EDGE) for part in ELLIPSIS.split(plain(quote)))
    return [piece for piece in found if worded(piece)]


def own_lines(text, *, include_code=True):
    """规则自己的话，去掉引用与紧邻引用的出处说明。"""
    own, above = [], None
    for line, quoted in lined(text, include_code=include_code):
        if quoted:
            if above is not None and LEAD_IN.match(own[above]):
                del own[above:]
            above = None
        else:
            own.append(line)
            above = len(own) - 1 if line.strip() else above
    return own


def mark(text):
    """一条规则的样子 {body, quotes}：自己的话与引用的原文各一份摘要，据此看出改的是哪一边。
    只改引用别的规则的写法、写明出自哪份资料的那一行或排版时不变。"""
    return dict(body=sop_rules.meaning('\n'.join(own_lines(text)))[:16],
                quotes=sorted({hashlib.sha256('…'.join(pieces(quote)).encode()).hexdigest()[:16] for quote in marks(text)}
                              | {sop_rules.digest(f"#{n}:{norm(value)}")[:16] for n, value in decisions(text)}))


# ---- 资料这一边 ----

class Sentence(NamedTuple):
    words: str      # 用来找的字
    key: str        # 用来比两版：去掉首尾标点；表格里的一格带上这一行的名字
    shown: str      # 给人看的原样
    line: int       # 在第几行
    row: str        # 所在的整行表格，不在表格里时为空
    spoken: bool    # 是不是写给人看的；只有代码里会有不是的


def split(raw, code=False):
    """资料原文 → [Sentence]。code 是整份都是代码；网页里 <script>、<style> 的内容也按代码看。"""
    if not code:
        raw = SCRIPT.sub(lambda found: '\n'.join('\0' + line for line in found[0].splitlines()), raw)
    result, order = [], 0
    for number, line in enumerate(plain(raw).split('\n')):
        coded, line = code or '\0' in line, LEAD.sub('', line.replace('\0', ''), count=1).strip()
        row = line if line.startswith('|') else ''
        order = order + 1 if row and worded(row) else 0         # 表格的第几行，从表头下面的分隔线重新数
        cells = [cell.strip() for cell in line.strip('|').split('|')] if row else [line]
        # 表格里一行的名字是第一个有文字的格子。
        head = next((index for index, cell in enumerate(cells) if re.search(r'[^\W\d_]', cell)), None) if row else None
        name = norm(cells[head]).strip(EDGE) if head is not None else ''
        first, before = len(result), ''
        for index, cell in enumerate(cells):
            for part in ENDS.split(cell):
                core = norm(part)
                if row and index == 0 and part == str(order):       # 从 1 起的序号只用来找：插进一行时后面的序号会全变
                    before = core
                    continue
                if not worded(core):        # 单独的标点归同一行的前一句，行首的归后一句
                    if len(result) > first:
                        result[-1] = result[-1]._replace(words=result[-1].words + core)
                    else:
                        before += core
                    continue
                words, before, core = before + core, '', core.strip(EDGE)
                inside = name and index != head
                shown = part.strip(' \t\'"`,') if len(core) >= 6 or row else line
                result.append(Sentence(words, f'{name}|{core}' if inside else core,
                                       f'{cells[head]}｜{shown}' if inside else shown, number, row,
                                       not coded or SPOKEN.match(part) is not None))
    return result


class Text:
    """一份资料的一版。"""

    def __init__(self, raw, code=False):
        self.sentences = split(raw, code)
        self.words = ''.join(sentence.words for sentence in self.sentences)
        self.ends = list(accumulate(len(sentence.words) for sentence in self.sentences))
        self.keys = {sentence.key for sentence in self.sentences}
        self.lines = {}
        for sentence in self.sentences:
            self.lines.setdefault(sentence.line, []).append(sentence)

    def has(self, quote):
        """引用的几段是不是都在，先后也一致。"""
        position = 0
        for piece in pieces(quote):
            found = self.words.find(piece, position)
            if found < 0:
                return False
            position = found + len(piece)
        return True

    def chains(self, parts):
        """这几段按先后都在的各处，每处给出各段的位置。前一段有几处、后一段只有一处时，只算离得最近的。"""
        result, start = [], self.words.find(parts[0])
        while start >= 0:
            found, position = [start], start + len(parts[0])
            for piece in parts[1:]:
                found.append(self.words.find(piece, position))
                if found[-1] < 0:
                    return result
                position = found[-1] + len(piece)
            if result and result[-1][-1] == found[-1]:
                result.pop()
            result.append(found)
            start = self.words.find(parts[0], start + 1)
        return result

    def around(self, position, piece):
        """这一处的这段原文所在的整句。"""
        return self.sentences[bisect_right(self.ends, position):bisect_left(self.ends, position + len(piece)) + 1]

    def together(self, parts):
        """这几段先后都在同一行（一段话、表格的一行）里的各处，各给出这几段所在的整句。"""
        result = []
        for number in dict.fromkeys(self.around(position, parts[0])[0].line for position, in self.chains(parts[:1])):
            line = self.lines[number]
            words, ends = ''.join(sentence.words for sentence in line), list(accumulate(len(sentence.words) for sentence in line))
            position, inside = 0, []
            for piece in parts:
                start = words.find(piece, position)
                if start < 0:
                    break
                position = start + len(piece)
                inside += [sentence for sentence in line[bisect_right(ends, start):bisect_left(ends, position) + 1] if sentence not in inside]
            else:
                result.append(inside)
        return result

    def spots(self, quote):
        """引用的原文出现在哪里：[[一处所在的整句]…]，每一项是要各自看还在不在的一段。“……”两边原来就在同一行的合成一项，
        只看那一行；不在同一行的，只看按先后连得起来的几处。其中一段在别处另外还有，不算还在。"""
        parts = pieces(quote)
        if len(parts) > 1 and (rows := self.together(parts)):
            return [rows]
        found = self.chains(parts)
        return [[self.around(places[index], piece) for places in found] for index, piece in enumerate(parts)]

    def lost(self, quote, later):
        """引用的原文在这一版里所在的那几句，后一版（later）里已经没有的；还在时为空。同一段出现几处的，有一处还在就算在。"""
        result = []
        for spots in self.spots(quote):
            gone = [[sentence for sentence in spot if sentence.key not in later.keys] for spot in spots]
            if gone and all(gone):
                result += [sentence for sentence in gone[0] if sentence not in result]
        return result

    def spread(self, quote):
        """引用的原文在这一版里有几处：不止一处时，只改了其中一处看不出来。"""
        return max(map(len, self.spots(quote)), default=0)

    @cached_property
    def places(self):
        """给人看的各处 [(用来比较的字, 原样, 有哪些字)]；一行表格既有整行，也有每一格。"""
        found = [(words, shown) for words, shown, _ in grouped(self.sentences)]
        found += [(norm(sentence.shown), sentence.shown) for sentence in self.sentences if sentence.row]
        return [(words, shown, frozenset(words)) for words, shown in found]

    def near(self, words):
        """可能和 words 相像的几处 [(用来比较的字, 原样)]，供 closest 逐句比。一边有、另一边没有的字必定对不上，
        先据此排除：资料有几千句，全部逐句比要几秒。"""
        letters = set(words)
        for place, shown, seen in self.places:
            common = len(letters & seen)
            alike = min(len(place) - len(seen) + common, len(words) - len(letters) + common)
            if 2.0 * alike / (len(place) + len(words)) > ALIKE:
                yield place, shown


def read(raw, name=''):
    """文件内容 → Text；不是文本或太大时返回 None。name 是文件名，据此看它是文章还是代码。"""
    if len(raw) > LARGEST or b'\0' in raw:
        return None
    try:
        return Text(raw.decode('utf-8-sig'), PurePosixPath(name).suffix.lower() not in PROSE)
    except UnicodeDecodeError:
        return None


# ---- 两版之间 ----

def grouped(sentences):
    """给人看的几处 [(用来比较的字, 原样, 句子)]：一行表格里有几格的合成整行。"""
    lines = {}
    for sentence in sentences:
        lines.setdefault(sentence.line, []).append(sentence)
    result = []
    for members in lines.values():
        if members[0].row and len(members) > 1:
            result.append((norm(members[0].row), members[0].row, members))
        else:
            result += [(norm(sentence.shown), sentence.shown, [sentence]) for sentence in members]
    return result


def closest(words, candidates):
    """candidates（见 grouped）里最像的一处；都不够像时返回 None。"""
    matcher, best, score = difflib.SequenceMatcher(autojunk=False), None, ALIKE
    matcher.set_seq2(words)
    for candidate in candidates:
        matcher.set_seq1(candidate[0])
        if matcher.real_quick_ratio() > score and matcher.quick_ratio() > score and (ratio := matcher.ratio()) > score:
            best, score = candidate, ratio
    return best


class Change:
    """资料的两版之间改了哪些句子。before、after 都是 Text；told 是已经写在某条规则下面的句子（key），同一份资料比几次时共用。"""

    def __init__(self, before, after, told=None):
        self.before, self.after, self.told = before, after, set() if told is None else told
        self.added = [sentence for sentence in after.sentences if sentence.key not in before.keys]
        self.removed = [sentence for sentence in before.sentences if sentence.key not in after.keys]

    def pairs(self, quotes):
        """引用的这几处原文里改掉的句子 [{before, after}]：after 是现在最接近的一句，没有相近的为 None。都没改时为空。"""
        lost = list(dict.fromkeys(sentence for quote in quotes for sentence in self.before.lost(quote, self.after)))
        candidates = grouped(self.added) + [(norm(sentence.shown), sentence.shown, [sentence]) for sentence in self.added]
        result = []
        for words, shown, members in grouped(lost):
            now = closest(words, candidates)
            result.append(dict(before=shown, after=now and now[1]))
            self.told.update(sentence.key for sentence in [*members, *(now[2] if now else ())])
        return result

    def rest(self, quotes):
        """没有写在规则下面的改动：(新增的几处, 删去的几处)，各是给人看的原样。quotes 是全部规则引用的原文，新增的句子已经有规则引用时不算。"""
        def cited(sentence):
            return any(len(piece) * 2 >= len(sentence.words) for piece in wanted[sentence])

        wanted = {sentence: [] for sentence in self.added}
        for piece in {piece for quote in quotes for piece in pieces(quote)}:
            for position, in self.after.chains([piece]):
                for sentence in self.after.around(position, piece):
                    if sentence in wanted:
                        wanted[sentence].append(piece)

        # 新的一句已经有规则引用时，它换掉的那一句（两边互相最接近）不另算删去的。
        fresh, gone = grouped(self.added), grouped([sentence for sentence in self.removed if sentence.key not in self.told])
        for now in fresh:
            if any(cited(sentence) for sentence in now[2]) and (was := closest(now[0], gone)) and closest(was[0], fresh) is now:
                self.told.update(sentence.key for sentence in was[2])

        def untold(sentences, known):
            rows = {sentence.line for sentence in sentences if sentence.row and known(sentence)}
            left = [sentence for sentence in sentences if sentence.spoken and sentence.line not in rows and not known(sentence)]
            return list(dict.fromkeys(shown for _, shown, _ in grouped(left)))
        return (untold(self.added, lambda sentence: sentence.key in self.told or cited(sentence)),
                untold(self.removed, lambda sentence: sentence.key in self.told))


def missing(quote, texts):
    """在这几份资料（名字 → Text）里都找不到的句子 [{quote, closest, source}]：引用由几句组成时只列找不到的那几句，closest 是资料里
    最接近的一句、source 是它所在的资料，都不够像时为 None。每一句都有、只是不连着或先后不同时返回空：中间省略的地方没有写“……”。"""
    result = []
    for piece in ELLIPSIS.split(plain(quote)):
        for part in ENDS.split(LEAD.sub('', piece, count=1)):
            words = norm(part).strip(EDGE)
            if not worded(words) or any(words in text.words for text in texts.values()):
                continue
            near = closest(words, ((place, shown, name) for name, text in texts.items() for place, shown in text.near(words)))
            result.append(dict(quote=part.strip(), closest=near and near[1], source=near and near[2]))
    return result
