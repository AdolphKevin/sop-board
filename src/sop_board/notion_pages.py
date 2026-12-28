"""业务 SOP 引用的 Notion 页面：取最新的一版、存下取到过的各版，给 sources 拿来比。

Notion 的接口不给历史，所以每取到新的一版就把文字存进业务记录库（notion_pages），同一产品的各台电脑共用：别人的电脑登记的是哪一版，
这里认得出；没有连接 Notion 的电脑，按别人最近取到的一版比。节奏同 Git 资料（online）：两次取至少隔 FETCH_INTERVAL 秒，要求立刻取时隔
FORCED_INTERVAL 秒；谁取到的都算。取不到时用存着的最近一版，写明时间与原因。
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import difflib
import json
import os
import re
import shlex
import time

from . import notion, quotes
from .errors import APIError, reject
from .online import FETCH_INTERVAL, FORCED_INTERVAL
from .time_format import local_time

NOTION = 'Notion 页面'      # 出处里 repo 的取值；带空格，不会和仓库名相同
AT_ONCE = 4                 # 同时取几页
LONGEST_NAME = 60           # 名字最长多少字：也用作资料副本的文件名
PASSAGES = 5                # 要改的那段话对不上时，最多给出几处原样


def minute(value):
    """取得的时间，写到分钟。"""
    return local_time(value)[:16]


def on_notion(source):
    return bool(source['origin']) and source['origin']['repo'] == NOTION


def tidy(title):
    """页面标题 → 资料的名字 《标题》：标题常常就是规则里的一个词，带书名号才认得出说的是这份资料。也用作文件名。"""
    name = re.sub(r'[\x00-\x1f]+', ' ', title).replace('《', '').replace('》', '').replace('/', '／').replace('\\', '＼').strip().lstrip('.')
    return f"《{name[:LONGEST_NAME].strip() or '未命名'}》"


class Pages:
    """这一刻读到的几页。rows 是各页最近的一版（一次都没有取到过的不在里面），errors 是这次（或上次）没有取到的原因。"""

    def __init__(self, project, store):
        self.store, self.notion = store, notion.Notion(project)
        self.stamps, self.rows, self.errors, self.texts, self.parsed, self.gaps, self.history = project.data / 'notion-fetch.json', {}, {}, {}, {}, {}, {}

    # ---- 取 ----

    def load(self, pages, *, force=False, fetch=True):
        """读出这几页最近的一版；到了该取的时候先取。"""
        pages = [page for page in dict.fromkeys(pages) if page not in self.rows and page not in self.errors]
        if not pages:
            return
        self.latest(pages)
        if not fetch:
            return
        now, interval, tried = time.time(), FORCED_INTERVAL if force else FETCH_INTERVAL, self.attempts()
        if not self.notion.grant:       # 别的电脑刚取到过的，不用这台电脑来取
            self.errors.update({page: str(notion.NotionError('unconnected')) for page in pages if now - self.seen(page) >= FETCH_INTERVAL})
            return
        due = []
        for page in pages:
            seen, last = self.seen(page), tried.get(page, {})
            if now - max(seen, last.get('tried', 0)) >= interval:
                due.append(page)
            elif last.get('error') and last['tried'] > seen:
                self.errors[page] = last['error']       # 刚试过，没有取到，之后别的电脑也没有取到
        self.fetch(due)

    def seen(self, page):
        """这一页最近一次取到的时刻，哪台电脑取的都算；没有取到过时为 0。"""
        return datetime.fromisoformat(self.rows[page]['seen_at']).timestamp() if page in self.rows else 0

    def fetch(self, pages, given=None):
        """现在就取这几页。given 是已经读到的页面属性，不再读一遍。返回 {页面编号: 清理前的一页}，没有取到的不在里面。"""
        def one(page):
            try:
                return page, self.notion.read(page, (given or {}).get(page))
            except notion.NotionError as error:
                return page, error
        found, failed = {}, {}
        if pages:
            with ThreadPoolExecutor(AT_ONCE) as pool:
                for page, item in pool.map(one, pages):
                    if isinstance(item, notion.NotionError):
                        failed[page] = self.errors[page] = str(item)
                    else:
                        found[page] = item
                        self.errors.pop(page, None)
        self.keep(found.values())
        for page in found:
            self.history.pop(page, None)
        self.attempts({page: dict(tried=time.time(), error=failed.get(page)) for page in pages})
        self.latest(found)
        return found

    def attempts(self, new=None):
        """这台电脑上次取各页是什么时候、成没成 {页面编号: {tried, error}}；给了 new 时记进去。"""
        try:
            value = json.loads(self.stamps.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            value = {}
        if new:
            value = {**(value if isinstance(value, dict) else {}), **new}
            try:
                temporary = self.stamps.with_suffix(f'.json.{os.getpid()}.tmp')
                temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
                os.replace(temporary, self.stamps)
            except OSError:
                pass
        return value if isinstance(value, dict) else {}

    def latest(self, pages):
        if pages := list(pages):
            with self.store.records() as db:
                for row in db.all(f"SELECT * FROM notion_pages WHERE id IN (SELECT MAX(id) FROM notion_pages WHERE product=? AND page IN "
                                  f"({','.join('?' * len(pages))}) GROUP BY page)", (self.store.product, *pages)):
                    self.rows[row['page']] = dict(row)
                    self.remember(row)

    def keep(self, found):
        """存下取到的各页。和最近一版相同的只记时间；改走又改回来的另存一行，才分得清哪一版最新。"""
        found = [dict(item, text=text, version=notion.digest(text)) for item in found if (text := notion.clean(item['markdown'])) is not None]
        if not found:
            return
        at = datetime.now(timezone.utc).isoformat()
        with self.store.records_tx() as db:
            db.lock_sequence()
            for item in found:
                last = db.one('SELECT id, version, missing, edited_at FROM notion_pages WHERE product=? AND page=? ORDER BY id DESC LIMIT 1',
                              (self.store.product, item['page']))
                if last and item['edited_at'] < last['edited_at']:
                    continue        # 别的电脑刚取到更新的一版
                if last and last['version'] == item['version']:
                    db.execute('UPDATE notion_pages SET title=?, missing=?, edited_at=?, seen_at=? WHERE id=?',
                               (item['title'], item['missing'], item['edited_at'], at, last['id']))
                elif last and item['edited_at'] == last['edited_at'] and item['missing'] > last['missing']:
                    db.execute('UPDATE notion_pages SET seen_at=? WHERE id=?', (at, last['id']))       # 页面没有改，只是这次读到的少
                else:
                    db.insert('INSERT INTO notion_pages(product, page, version, title, text, missing, edited_at, fetched_at, seen_at) '
                              'VALUES (?,?,?,?,?,?,?,?,?)', (self.store.product, item['page'], item['version'], item['title'], item['text'],
                                                             item['missing'], item['edited_at'], at, at))

    # ---- 各版 ----

    def remember(self, row):
        key = row['page'], row['version']
        self.texts.setdefault(key, row['text'])
        self.gaps[key] = row['missing']

    def stored(self, page, version):
        """存着的一版清理后的原文；没有时为 None。"""
        key = page, version
        if key not in self.texts:
            with self.store.records() as db:
                row = db.one('SELECT * FROM notion_pages WHERE product=? AND page=? AND version=? ORDER BY id DESC LIMIT 1',
                             (self.store.product, page, version))
            if row:
                self.remember(row)
            else:
                self.texts[key] = None
        return self.texts[key]

    def text(self, page, version):
        """一版的文字（quotes.Text）；没有存着这一版时为 None。"""
        if (page, version) not in self.parsed:
            raw = self.stored(page, version)
            self.parsed[page, version] = raw and quotes.Text(raw)
        return self.parsed[page, version]

    def past(self, page, version, most):
        """从这一版往回的几版，新的在前。"""
        with self.store.records() as db:
            rows = db.all('SELECT version FROM notion_pages WHERE product=? AND page=? AND id <= (SELECT MAX(id) FROM notion_pages '
                          'WHERE product=? AND page=? AND version=?) ORDER BY id DESC LIMIT ?',
                          (self.store.product, page, self.store.product, page, version, most))
        return list(dict.fromkeys(row['version'] for row in rows))

    def said(self, page, version, at=None):
        """一版怎么称呼。改走又改回来的一版取到过几次，at 是要说的那一次（写到分钟）；同一分钟里还取到过别的一版时写到秒。"""
        if page not in self.history:
            with self.store.records() as db:
                self.history[page] = [(row['version'], local_time(row['fetched_at'])[:19]) for row in db.all(
                    'SELECT version, fetched_at FROM notion_pages WHERE product=? AND page=? ORDER BY id', (self.store.product, page))]
        times = [moment for one, moment in self.history[page] if one == version]
        if not times:
            return f'版本 {version}'
        moment = next((one for one in times if one[:16] == at), times[-1])
        crowded = any(one != version and other[:16] == moment[:16] for one, other in self.history[page])
        return f'{moment if crowded else moment[:16]} 取得的一版'

    def now(self, source):
        """这份资料现在的一版；内容没有变时就是它自己。"""
        origin = source['origin']
        row = self.rows[origin['path']]
        if row['version'] == origin['commit']:
            return source
        return dict(source, sha256=row['version'], origin=self.origin(row))

    def partial(self, source):
        """现在的一版比登记时的多了没有读到的地方：找不到的话可能就在那里。"""
        origin = source['origin']
        self.stored(origin['path'], origin['commit'])
        return self.rows[origin['path']]['missing'] > self.gaps.get((origin['path'], origin['commit']), 0)

    @staticmethod
    def origin(row):
        return dict(repo=NOTION, branch='', path=row['page'], commit=row['version'], url=notion.link_to(row['page']), at=minute(row['fetched_at']))

    def source(self, page, name):
        """最近的一版写成一份资料（见 sources.collect）。"""
        row = self.rows[page]
        where = f"Notion 页面 {notion.link_to(page)}，{minute(row['fetched_at'])} 取得"
        notes = [f'没有取到最新的一版：{self.errors[page]}'] if page in self.errors else []
        notes += [f"有 {row['missing']} 处没有读到"] if row['missing'] else []
        return dict(name=name, state='placed', sha256=row['version'], origin=self.origin(row), raw=row['text'].encode(),
                    where=where + (f"（{'；'.join(notes)}）" if notes else ''))

    def trouble(self, page, name):
        """这一页没有取到最新的一版，或没有读全时的说明 (内网也能看的, 只在本机写的原因)；都正常时为 None。"""
        row = self.rows.get(page)
        if row is None:
            return f'没有取到过{name}，没有比较它', self.errors.get(page)
        if page in self.errors:
            return f"没有取到{name}最新的一版，按 {minute(row['seen_at'])} 取得的那一版比较", self.errors[page]
        if row['missing']:
            return f"{name}有 {row['missing']} 处没有读到，写在那里的话看不出改没改", None
        return None

    # ---- 编写时给出的链接 ----

    def gather(self, links, named):
        """sop prepare 给出的链接：各页，和它们的 PRD 字段链接的页面，都取最新的一版。named 是这个检出的业务 SOP 登记过的名字 {页面编号: 名字}。
        返回 ([资料], [没有读到的], [这几页里还链接着的别的 Notion 页面])；给出的页面一次也没有取到过时拒绝。"""
        if not self.notion.settings:
            reject(422, 'source-invalid', 'source', '还没有连接 Notion：在本机看板“设置 → 产品资料”点“连接 Notion”，再运行一次')
        order, given, left = [], {}, []
        for link in links:
            page = notion.page_number(link)
            if page is None:
                reject(422, 'source-invalid', 'source', f'不是 Notion 页面的链接：{link}')
            order.append(page)
            try:
                given[page] = self.notion.page(page)
                linked, others = self.notion.follow(given[page])
                order += linked
                left += [f"{other}（{self.notion.settings['prd']} 字段里的链接，不是 Notion 页面）" for other in others]
            except notion.NotionError as error:
                self.errors[page] = str(error)
        order = list(dict.fromkeys(order))
        read = self.fetch([page for page in order if page not in self.errors], given)
        further = {}
        for item in read.values():
            for title, link in notion.mentioned(item['markdown']):
                if (page := notion.page_number(link)) and page not in order:
                    further.setdefault(page, title)
        self.latest([page for page in order if page not in self.rows])
        asked = {notion.page_number(link): link for link in links}
        for page in order:
            if page not in self.rows:
                if page in asked:
                    reject(422, 'source-invalid', 'source', f'{asked[page]}：{self.errors[page]}')
                left.append(f"{self.notion.settings['prd']} 字段链接的 {notion.link_to(page)}（{self.errors[page]}）")
        taken, result = set(named.values()), []
        for page in order:
            if page not in self.rows:
                continue
            name = named.get(page)
            if name is None:
                title = name = tidy(self.rows[page]['title'])
                number = 2
                while name in taken:
                    name, number = f'{title[:-1]}-{number}》', number + 1
                taken.add(name)
            result.append(self.source(page, name))
        return result, left, [f'{title}（{notion.link_to(page)}）' for page, title in further.items()]


def difference(page, old, new):
    """查看一页两版差异的命令。"""
    return shlex.join(['sop-board', 'source', 'diff', page, old, new])


# ---- 命令 ----

def asked(page):
    """命令里给的一页：链接或页面编号。"""
    number = notion.page_number(page) or (notion.plain_number(page) if re.fullmatch(r'[0-9a-fA-F-]{32,36}', page) else None)
    if number is None:
        reject(422, 'source-invalid', 'page', f'不是 Notion 页面的链接：{page}')
    return number


def compared(before, after):
    """两版文字的差异，逐行。"""
    return [line for line in difflib.unified_diff(before.split('\n'), after.split('\n'), lineterm='', n=1) if not line.startswith(('---', '+++'))]


def show_difference(context, page, old, new=None):
    """sop-board source diff：一页取到过的两版之间改了什么；new 缺省是最近取到的一版。"""
    pages, page = Pages(context.project, context.store), asked(page)
    pages.load([page], fetch=False)
    if page not in pages.rows:
        reject(404, 'source-not-found', 'page', '没有取到过这一页')
    new = new or pages.rows[page]['version']
    for version in (old, new):
        if pages.stored(page, version) is None:
            reject(404, 'source-not-found', 'version', f'记录库里没有这一版：{version}')
    return dict(ok=True, name=tidy(pages.rows[page]['title']), url=notion.link_to(page), before=pages.said(page, old), after=pages.said(page, new),
                diff=compared(pages.stored(page, old), pages.stored(page, new)))


def edit(context, page, old, new):
    """sop-board source edit：把一页里的一段原文换成使用者同意的那一段，别的不动。old 要照 Notion 给出的原样，恰好出现一次；对不上时
    不写，给出页面里相关的几处原样。写之前存一份原文，写完重新取一版，列出这次改了什么，供会话核对。"""
    pages, page = Pages(context.project, context.store), asked(page)
    try:
        before = pages.notion.read(page)
        raw = before['markdown']
        count = raw.count(old) if old.strip() else 0
        if count != 1 or old == new:
            raise APIError(422, 'source-edit-invalid', [dict(field='old', problem=
                '换之前和换之后是同一段话' if old == new and count == 1 else
                f'这段话在页面里有 {count} 处，不知道改哪一处；--old 照 passages 里的原样多带一点前后文' if count else
                '页面里找不到这段话；--old 要和页面的原样一字不差，照 passages 里的抄')], passages=passages(raw, old))
        saved = context.project.data / 'notion-edits' / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{page}.md"
        saved.parent.mkdir(exist_ok=True)
        saved.write_text(raw, encoding='utf-8')
    except notion.NotionError as error:
        reject(409, 'notion-failed', 'page', str(error))
    try:
        pages.notion.edit(page, old, new)
        found = pages.fetch([page]).get(page)
    except notion.NotionError as error:
        if error.code != 'unreachable' and (error.status or 0) < 500:
            reject(409, 'notion-failed', 'page', str(error))
        # 连接断在半路，或 Notion 出错时，可能已经写进去了：重新读一遍才知道。
        found = pages.fetch([page]).get(page)
        if found is None or found['markdown'] == raw:
            reject(409, 'notion-failed', 'page', f"{error}；{'页面还是原来的样子，没有写进去' if found else '不知道写进去没有，打开页面看一眼'}")
    result = dict(ok=True, name=tidy(before['title']), url=notion.link_to(page), saved=str(saved))
    if found is None:
        return dict(result, checked=False, note=f'写进去了，但没能重新读这一页来核对：{pages.errors[page]}')
    there = quotes.norm(quotes.plain(new)) in quotes.norm(quotes.plain(found['markdown']))
    return dict(result, checked=there, note=None if there else '写进去了，但重新读到的页面里找不到这段新的话，打开页面看一眼',
                version=pages.said(page, pages.rows[page]['version']), diff=compared(notion.clean(raw), notion.clean(found['markdown'])))


def passages(raw, wanted):
    """页面里和这段话有关的几处原样，各带前后一行：先找写着同样的字的，没有时找最像的。图片、附件的临时链接每次读都不一样，照抄也对不上，
    不列：前后的行带着它时略去，这一行自己带着时写成 …。"""
    lines, words = raw.split('\n'), quotes.norm(quotes.plain(wanted))
    plain = [quotes.norm(quotes.plain(line)) for line in lines]
    hits = [index for index, line in enumerate(plain) if words and (words in line or len(line) > 5 and line in words)]
    if not hits and words:
        near = quotes.closest(words, [(line, None, index) for index, line in enumerate(plain) if line])
        hits = [near[2]] if near else []
    return ['\n'.join(notion.TEMPORARY.sub('…', line) for near, line in enumerate(lines[max(0, index - 1):index + 2], max(0, index - 1))
                      if near == index or not notion.TEMPORARY.search(line)) for index in hits[:PASSAGES]]
