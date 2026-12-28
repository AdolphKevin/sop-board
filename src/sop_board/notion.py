"""Notion：用个人令牌或登录授权接上，读一页的文字、替换一页里的一句。登录的做法移植自常驻 Agent 的 Notion 接入。

两种接法选一种，写在项目 config.yaml 的 notion：
- 个人令牌：使用者在 Notion 里给自己建的，他的账号能看的页面都读得到。到期或被删之后要换一个。
- 登录：连接的 ID 与密钥，只读得到使用者登录时选中的页面。登录得到的令牌过期时自动刷新；刷新令牌用一次就换新，看板与命令会同时在用，
  所以刷新时占着文件锁，别的进程已经换新就直接用。
数据根目录的 notion-oauth.json（只有本人可读）记着登录得到的令牌，和两种接法各是哪个工作区、谁的、有没有失效，这台电脑上的项目共用。
写只有 edit：由会话在使用者同意原文之后调用（sop-board source edit），看板自己从不写 Notion。
"""
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import html
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import secrets
import socket
import threading
import time
import urllib.error
from urllib.parse import parse_qs, urlencode, urlsplit
import urllib.request

from .store import Lock

VERSION = '2026-12-01'      # Notion-Version
REDIRECT = 'http://localhost:47290/notion/callback'
PRD = 'PRD'                 # 需求页里链接方案文档的字段，缺省的名字
TIMEOUT = 20                # 一次请求最多等多少秒
TRIES = 3                   # 被限流或对方暂时出错时，一次请求最多发几遍
LONGEST_WAIT = 30           # 被限流时一次最多等多少秒
BLOCKS = 100                # 一页最多补读多少个没有一起返回的内容块
LOGIN_MINUTES = 10

WHY = {
    'unconnected': '这台电脑还没有连接 Notion，在本机设置页“产品资料”连接',
    'expired': 'Notion 的授权已失效，在本机设置页“产品资料”重新登录',
    'object_not_found': '读不到这一页：没有共享给这个连接，或已经删了。没有共享时，在设置页重新登录并选中它，或在 Notion 打开这一页，从右上角菜单的“连接”里加上',
    'trashed': '这一页已经在 Notion 的回收站里',
    'restricted_resource': '这个连接没有相应的权限，在 Notion 里给它打开读取内容（要写回时还有更新内容、插入内容）',
    'validation_error': 'Notion 不接受这个请求：链接不是一个页面，或页面刚被人改过',
    'rate_limited': 'Notion 限制了请求次数，过一会儿再试',
}
PERSONAL = {                # 用个人令牌时，这几种情况要做的事不一样
    'expired': 'Notion 的个人令牌失效了（到期、被删，或工作区不再允许使用），在本机设置页“产品资料”换一个',
    'object_not_found': '读不到这一页：建这个个人令牌的 Notion 账号打不开它，或已经删了',
    'restricted_resource': '这个个人令牌没有相应的权限：新建令牌时要勾选 Notion API；写回时，建它的账号还要能编辑这一页',
}


def api():
    """接口的地址。SOP_BOARD_NOTION_API 供自检时换成本机的模拟服务，只接受回环地址，令牌不会发到别处。"""
    address = os.environ.get('SOP_BOARD_NOTION_API', '')
    return address.rstrip('/') if re.fullmatch(r'http://127\.0\.0\.1:[0-9]+/?', address) else 'https://api.notion.com'


class NotionError(Exception):
    """读写 Notion 没有成功。code 是 Notion 的错误码或本模块的几种（见 WHY）；文字写给人看，不含密钥与令牌。"""

    def __init__(self, code, said='', status=None, personal=False):
        super().__init__(personal and PERSONAL.get(code) or WHY.get(code) or said or f'Notion 没有完成这次请求（{code}）')
        self.code, self.status = code, status

    @property
    def passing(self):
        """过一会儿、重新登录或换了令牌就可能好；不说明这一页怎么样。"""
        return self.code in ('unconnected', 'expired', 'rate_limited', 'unreachable') or (self.status or 0) >= 500


# ---- 请求 ----

class Straight(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None         # 不跟着跳转：跳转会把令牌带到别的地址


def send(method, path, authorization, body=None):
    request = urllib.request.Request(api() + path, method=method, data=None if body is None else json.dumps(body).encode(), headers={
        'Authorization': authorization, 'Notion-Version': VERSION, 'Content-Type': 'application/json', 'User-Agent': 'sop-board'})
    opener = urllib.request.build_opener(Straight)
    for attempt in range(1, TRIES + 1):
        try:
            with opener.open(request, timeout=TIMEOUT) as response:
                answer = json.loads(response.read())
            if not isinstance(answer, dict):
                raise ValueError
            return answer
        except urllib.error.HTTPError as error:
            try:
                told = json.loads(error.read())
            except (OSError, ValueError, HTTPException):
                told = {}
            code = told.get('code') or told.get('error') if isinstance(told, dict) else None
            if error.code in (429, 529) or error.code >= 500 and method == 'GET':
                if attempt < TRIES:
                    try:
                        wait = float(error.headers.get('Retry-After') or attempt)
                    except ValueError:
                        wait = attempt
                    if wait <= LONGEST_WAIT:
                        time.sleep(max(0, wait))
                        continue
                code = 'rate_limited' if error.code in (429, 529) else code
            raise NotionError('unauthorized' if error.code == 401 else code or f'HTTP {error.code}', status=error.code) from None
        except (OSError, ValueError, HTTPException) as error:
            raise NotionError('unreachable', 'Notion 返回的内容读不懂' if isinstance(error, ValueError) else
                              '和 Notion 的连接中途断了' if isinstance(error, HTTPException) else
                              f"连不上 Notion：{getattr(error, 'reason', error)}") from None


def token(settings, body):
    """换取或刷新令牌。"""
    pair = base64.b64encode(f"{settings['client_id']}:{settings['client_secret']}".encode()).decode()
    answer = send('POST', '/v1/oauth/token', 'Basic ' + pair, body)
    if not isinstance(answer.get('access_token'), str):
        raise NotionError('unreachable', 'Notion 没有返回令牌')
    return answer


# ---- 令牌 ----

def grants_path(project):
    return project.data.parent / 'notion-oauth.json'


def key(settings):
    """在 notion-oauth.json 里记在哪个名下。个人令牌用它的摘要，不在那里再存一份令牌。"""
    return 'token-' + hashlib.sha256(settings['token'].encode()).hexdigest()[:16] if 'token' in settings else settings['client_id']


def grants(path):
    """{key: {access_token, refresh_token, workspace, by, at}}，个人令牌的没有前两项；expired 为真的已经失效，要重新登录或换一个。"""
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {name: item for name, item in value.items() if isinstance(item, dict)} if isinstance(value, dict) else {}


def secrets_in(path):
    return [value for grant in grants(path).values() for value in (grant.get('access_token'), grant.get('refresh_token')) if value]


def whose(personal):
    """这个个人令牌是谁的、在哪个工作区，写法和登录得到的回答一样。Notion 不认它时报错。"""
    try:
        bot = send('GET', '/v1/users/me', 'Bearer ' + personal).get('bot')
    except NotionError as error:
        raise NotionError(error.code, str(error), error.status, personal=True) from None
    return bot if isinstance(bot, dict) else {}


class Notion:
    """一个项目的 Notion 连接。"""

    def __init__(self, project):
        self.settings, self.path = project.notion, grants_path(project)
        self.personal, self.stamps = 'token' in (self.settings or {}), project.data / 'notion-fetch.json'

    @property
    def grant(self):
        if not self.settings:
            return None
        kept = grants(self.path).get(key(self.settings), {})
        return dict(kept, access_token=self.settings['token']) if self.personal else kept if kept.get('access_token') else None

    def lock(self):
        return Lock(self.path.with_suffix('.lock'))

    def keep(self, answer, expired=False):
        """存下新的令牌（个人令牌只记它是谁的）；在锁里调用。answer 为 None 时删掉，expired 时只记下现在的已经失效。"""
        from .settings import atomic
        every, name = grants(self.path), key(self.settings)
        if expired:
            every.setdefault(name, {})['expired'] = True
        elif answer is None:
            every.pop(name, None)
        else:
            owner = answer.get('owner') or {}
            person = owner.get('user') or {} if owner.get('type') == 'user' else {}
            every[name] = dict(
                {} if self.personal else dict(access_token=answer['access_token'], refresh_token=answer.get('refresh_token')),
                workspace=answer.get('workspace_name') or answer.get('workspace_id') or '', by=person.get('name') or '',
                at=datetime.now(timezone.utc).isoformat())
        atomic(self.path, json.dumps(every, ensure_ascii=False, indent=2).encode() + b'\n')
        return every.get(name)

    def connected(self, answer):
        """接上了：记下来，之前没有取到的页面马上再取。"""
        with self.lock():
            self.keep(answer)
        self.stamps.unlink(missing_ok=True)

    def refresh(self, stale):
        with self.lock():
            grant = self.grant
            if not grant:
                raise NotionError('unconnected')
            if grant['access_token'] != stale:
                return grant        # 别的进程刚换新
            if grant.get('expired'):
                raise NotionError('expired')
            if not grant.get('refresh_token'):
                self.keep(None, expired=True)
                raise NotionError('expired')
            try:
                answer = token(self.settings, dict(grant_type='refresh_token', refresh_token=grant['refresh_token']))
            except NotionError as error:
                if error.status in (400, 401, 403):
                    self.keep(None, expired=True)
                    raise NotionError('expired') from None
                raise
            # 有的回答不带工作区与授权人，沿用原来的。
            answer.setdefault('workspace_name', grant['workspace'])
            answer.setdefault('owner', dict(type='user', user=dict(name=grant['by'])))
            return self.keep(answer)

    def call(self, method, path, body=None):
        try:
            return self.asked(method, path, body)
        except NotionError as error:
            raise NotionError(error.code, str(error), error.status, self.personal) from None

    def asked(self, method, path, body):
        grant = self.grant
        if not grant or grant.get('expired'):
            raise NotionError('expired' if grant else 'unconnected')
        try:
            return send(method, path, 'Bearer ' + grant['access_token'], body)
        except NotionError as error:
            if error.code != 'unauthorized':
                raise
        try:
            return send(method, path, 'Bearer ' + self.refresh(grant['access_token'])['access_token'], body)
        except NotionError as error:
            raise NotionError('expired') if error.code == 'unauthorized' else error from None

    # ---- 读 ----

    def page(self, number):
        page = self.call('GET', f'/v1/pages/{dashed(number)}')
        if page.get('in_trash'):
            raise NotionError('trashed')
        return page

    def markdown(self, number):
        answer = self.call('GET', f'/v1/pages/{number}/markdown?markdown_version=v2')
        if not isinstance(answer.get('markdown'), str):
            raise NotionError('unreachable', 'Notion 返回的内容里没有正文')
        return answer

    def read(self, number, page=None):
        """一页现在的样子 {page, title, edited_at, markdown, missing}。missing 是有几处没有读到；暂时取不到时报错，不给半页。"""
        page = page or self.page(number)
        answer = self.markdown(dashed(number))
        parts, waiting, seen, missing = [answer['markdown']], list(answer.get('unknown_block_ids') or ()), set(), 0
        if answer.get('truncated') and not waiting:
            missing += 1
        while waiting:
            block = waiting.pop(0)
            if block in seen:
                continue
            if len(seen) >= BLOCKS:
                missing += 1 + len(waiting)
                break
            seen.add(block)
            try:
                more = self.markdown(block)
            except NotionError as error:
                if error.passing:
                    raise
                missing += 1
                continue
            parts.append(more['markdown'])
            waiting += more.get('unknown_block_ids') or ()
            missing += bool(more.get('truncated') and not more.get('unknown_block_ids'))
        return dict(page=number, title=title_of(page), edited_at=page.get('last_edited_time') or '', markdown='\n\n'.join(parts), missing=missing)

    def follow(self, page):
        """需求页的 PRD 字段链接的页面：([页面编号], [不是 Notion 页面的链接])。没有这个字段时都为空。"""
        wanted = self.settings['prd'].strip().lower()
        field = next((item for name, item in (page.get('properties') or {}).items() if name.strip().lower() == wanted), None)
        links = self.links(page, field) if field else []
        found = {link: page_number(link) for link in links}
        return ([number for number in dict.fromkeys(found.values()) if number and number != plain_number(page['id'])],
                [link for link, number in found.items() if not number])

    def links(self, page, field):
        kind, value = field.get('type'), field.get(field.get('type'))
        if kind == 'relation':
            ids = [item['id'] for item in value or ()]
            if field.get('has_more'):
                ids, cursor = [], ''
                while True:
                    answer = self.call('GET', f"/v1/pages/{page['id']}/properties/{field['id']}?page_size=100{cursor}")
                    ids += [item['relation']['id'] for item in answer.get('results', ()) if item.get('type') == 'relation']
                    if not answer.get('has_more'):
                        break
                    cursor = '&start_cursor=' + answer['next_cursor']
            return [link_to(plain_number(number)) for number in ids]
        if kind == 'url':
            return [value] if value else []
        if kind == 'files':
            return [item['external']['url'] for item in value or () if item.get('external')]
        if kind == 'rich_text':
            result = http_links(''.join(item.get('plain_text') or '' for item in value or ()))
            for item in value or ():
                mention = item.get('mention') or {}
                if mention.get('type') == 'page':
                    result.append(link_to(plain_number(mention['page']['id'])))
                elif item.get('href'):
                    result.append(item['href'])
            return result
        return []

    # ---- 写 ----

    def edit(self, number, old, new):
        """把一页里的一段文字换成另一段，别的不动。old 照 Notion 给出的原样，在这一页里恰好出现一次。"""
        self.call('PATCH', f'/v1/pages/{dashed(number)}/markdown', dict(
            markdown_version='v2', type='update_content', update_content=dict(content_updates=[dict(old_str=old, new_str=new)])))


# ---- 链接 ----

def dashed(number):
    return re.sub(r'(.{8})(.{4})(.{4})(.{4})(.{12})', r'\1-\2-\3-\4-\5', number)


def plain_number(number):
    return number.replace('-', '').lower()


def link_to(number):
    """一页的链接。不用 Notion 给的那一个：里面有标题，标题一改就变。"""
    return f'https://www.notion.so/{number}'


def http_links(text):
    return re.findall(r'https?://[^\s<>"|`\])）】]+', text)


def page_number(link):
    """Notion 页面链接里的页面编号（32 位）；不是 Notion 页面的链接时为 None。"""
    try:
        parts = urlsplit(link)
        host = parts.hostname or ''
    except ValueError:
        return None
    if parts.scheme != 'https' or not re.search(r'(?:^|\.)notion\.(?:so|site|com)$', host):
        return None
    last = parse_qs(parts.query).get('p', [None])[0] or parts.path.rstrip('/').rsplit('/', 1)[-1]
    found = re.search(r'([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{32})$', last, re.I)
    return plain_number(found[1]) if found else None


def mentioned(markdown):
    """一页正文里链接着的 [(文字, 链接)]：子页面、提及的页面与普通链接。连接读不到的页面，Notion 不给名字，用同一行前面的话称呼。"""
    found = []
    for match in re.finditer(r'<(page|mention[a-z-]*)\b[^>]*?\burl="([^"]+)"[^>]*?(?:/>|>(.*?)</\1>)', markdown):
        before = cleaned(markdown[markdown.rfind('\n', 0, match.start()) + 1:match.start()])
        found.append((match[3] or re.sub(r'^[\s>*+-]+|[\s：:*]+$', '', before), match[2]))
    found += [(match[1], match[2]) for match in re.finditer(r'(?<!!)\[([^\]\n]+)\]\((https://[^)\s]+)\)', markdown)]
    return [(text.strip() or '未命名', html.unescape(link)) for text, link in found]


def title_of(page):
    field = next((item for item in (page.get('properties') or {}).values() if item.get('type') == 'title'), {})
    return ''.join(item.get('plain_text') or '' for item in field.get('title') or ()).strip() or '未命名'


# ---- 清理 ----

ATTRS = r'(?:\s+[\w:.-]+(?:\s*=\s*(?:"[^"]*"|\'[^\']*\'|\{\{.*?\}\}|[^\s"\'<>]+))?)*\s*'
FENCED = re.compile(r'(?ms)^[ \t]*(`{3,}|~{3,}).*?^[ \t]*\1[ \t]*$')
TABLE = re.compile(rf'<table{ATTRS}>(.*?)</table>', re.S)
ROW = re.compile(rf'<tr{ATTRS}>(.*?)</tr>', re.S)
CELL = re.compile(rf'<t[dh]{ATTRS}>(.*?)</t[dh]>|<t[dh]{ATTRS}/>', re.S)
MEDIA = re.compile(rf'<(image|video|audio|pdf|file|embed|bookmark){ATTRS}(?:/>|>(.*?)</\1>)', re.S)
PICTURE = re.compile(r'!\[((?:\\.|[^\]\\])*)\]\((?:\\.|[^)\\])*\)')
TEMPORARY = re.compile(r'https?://[^\s"\')>]*(?:X-Amz-|prod-files-secure|expirationTimestamp|file\.notion\.)[^\s"\')>]*')     # 图片、附件的临时链接
SIGNED = re.compile(r'\[((?:\\.|[^\]\\])*)\]\((?=[^)]*(?:X-Amz-|prod-files-secure|expirationTimestamp|file\.notion\.))[^)]*\)')
DATE = re.compile(rf'<((?:mention-)?date)\b({ATTRS})(?:/>|>(.*?)</\1>)', re.S)
MENTION = re.compile(rf'<(mention(?:-[a-z-]+)?){ATTRS}(?:/>|>(.*?)</\1>)', re.S)
CHILD = re.compile(rf'<(page|database|data-source|folder){ATTRS}(?:/>|>(.*?)</\1>)', re.S)
DROPPED = re.compile(rf'<(colgroup){ATTRS}>.*?</\1>|<(?:col|unknown|table_of_contents|table-of-contents|empty-block|divider){ATTRS}/?>'
                     r'|</(?:col|unknown|table_of_contents|table-of-contents|empty-block)>', re.S)
WRAPPER = re.compile(rf'</?(?:callout|toggle|details|summary|columns?|quote|tabs?|transcription|synced[-_]block(?:[-_][a-z]+)*'
                     rf'|meeting-notes(?:-[a-z-]+)?|mail|ul|ol|li|todo|h[1-6]|p|equation|external_object_instance|link-preview|custom-block){ATTRS}/?>')
BREAK = re.compile(r'<br\s*/?>')
MARKS = {'b': '**', 'strong': '**', 'i': '*', 'em': '*', 's': '~~', 'del': '~~', 'code': '`', 'u': ''}      # 行内样式换回 Markdown 的记号
STYLED = re.compile(r'</?(b|strong|i|em|s|del|code|u)>')
SPAN = re.compile(rf'</?span{ATTRS}/?>')
STYLE = re.compile(r'(?m)[ \t]*\{(?:[a-z-]+="[^"\n]*"[ \t]*)+\}[ \t]*$')


def clean(markdown):
    """Notion 给出的一页 → 用来引用和比较的文字。去掉每次取都会变的（图片与文件的地址）和只管样子的（颜色、分栏、评论标记），
    提及的人和页面留下名字，表格一行写成一行，这样一行里的几格认得出是同一行。代码块原样。"""
    result, position = [], 0
    text = markdown.replace('\r\n', '\n').replace('\0', '')
    for block in FENCED.finditer(text):
        result += [cleaned(text[position:block.start()]), block[0]]
        position = block.end()
    result.append(cleaned(text[position:]))
    lines = [line.rstrip() for line in ''.join(result).split('\n')]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip('\n') + '\n'


def cleaned(text):
    def date(found):
        given = re.findall(r'(?:start|end)="([^"]*)"', found[2])
        return found[3] or ' → '.join(item for item in given if item)

    def table(found):
        rows = [[re.sub(r'\s+', ' ', BREAK.sub(' ', cell[1] or '')).replace('|', '｜').strip() for cell in CELL.finditer(row[1])]
                for row in ROW.finditer(found[1])]
        lines = ['| ' + ' | '.join(row) + ' |' for row in rows if row]
        if lines and re.match(r'<table[^>]*header[-_]row="true"', found[0]):
            lines.insert(1, '|' + ' --- |' * len(rows[0]))
        return '\n' + '\n'.join(lines) + '\n'

    def mention(found):
        link = re.search(r'\burl="(https://[^"]+)"', found[0])
        # 连接读不到的页面只有链接、没有名字：留下链接，这一行才不会看着像没写完。
        return found[2] or (link_to(number) if link and (number := page_number(html.unescape(link[1]))) else '')

    for pattern, replacement in ((MEDIA, lambda found: found[2] or ''), (PICTURE, r'\1'), (SIGNED, r'\1'), (DATE, date),
                                 (MENTION, mention), (CHILD, lambda found: f"\n{found[2] or ''}\n"), (DROPPED, ''),
                                 (SPAN, ''), (STYLED, lambda found: MARKS[found[1]]), (TABLE, table), (WRAPPER, '\n'), (STYLE, '')):
        text = pattern.sub(replacement, text)
    # 竖线表格的一格里换行，仍是同一行。
    return '\n'.join(BREAK.sub(' ' if line.lstrip().startswith('|') else '\n', line) for line in text.split('\n'))


def digest(text):
    """一版的编号。"""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# ---- 登录 ----

class Login:
    """一次登录：在回调地址上等浏览器从 Notion 回来，最多等 LOGIN_MINUTES 分钟。error 是没有登录成的原因。"""

    def __init__(self, project):
        self.notion, self.state, self.error, self.waiting = Notion(project), secrets.token_urlsafe(24), None, True
        redirect = urlsplit(self.notion.settings['redirect_uri'])
        self.path, self.turn, self.servers = redirect.path or '/', threading.Lock(), []
        port = redirect.port or 80
        # localhost 在有的系统上先解析成 ::1，两边都听；IPv6 用不了时只听 127.0.0.1。
        hosts = {'localhost': ['127.0.0.1', '::1'], '::1': ['::1']}.get(redirect.hostname, ['127.0.0.1'])
        for host in hosts:
            try:
                self.servers.append(self.listen(host, port))
            except OSError as error:
                if host == hosts[0]:
                    raise NotionError('busy', f'{port} 端口被别的程序占着，关掉它再连接：{error.strerror or error}') from None
        for server in self.servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()
        self.timer = threading.Timer(LOGIN_MINUTES * 60, self.finish, (f'{LOGIN_MINUTES} 分钟内没有完成登录',))
        self.timer.daemon = True
        self.timer.start()

    @property
    def address(self):
        """在浏览器里打开的登录地址。"""
        return api() + '/v1/oauth/authorize?' + urlencode(dict(
            client_id=self.notion.settings['client_id'], response_type='code', owner='user',
            redirect_uri=self.notion.settings['redirect_uri'], state=self.state))

    def listen(self, host, port):
        login = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parts = urlsplit(self.path)
                if parts.path != login.path:
                    return self.send_error(404)
                said = login.back({key: values[-1] for key, values in parse_qs(parts.query).items()})
                raw = f'<!doctype html><meta charset="utf-8"><title>连接 Notion</title><p>{html.escape(said)}</p>'.encode()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *_):
                pass            # 请求行里有授权码，不写日志

        class Server(ThreadingHTTPServer):
            address_family = socket.AF_INET6 if ':' in host else socket.AF_INET
            daemon_threads = True

        return Server((host, port), Handler)

    def back(self, given):
        """浏览器带着结果回来了，返回给使用者看的话。对不上 state 的不理，继续等。"""
        if not hmac.compare_digest(given.get('state', '').encode(), self.state.encode()):
            return '这不是刚才那次登录的结果。回到设置页，重新点“连接 Notion”。'
        with self.turn:
            if self.waiting:
                try:
                    if not given.get('code'):
                        raise NotionError('denied', f"Notion 没有授权（{given.get('error') or '没有返回授权码'}）")
                    answer = token(self.notion.settings, dict(grant_type='authorization_code', code=given['code'],
                                                              redirect_uri=self.notion.settings['redirect_uri']))
                    self.notion.connected(answer)
                    self.finish()
                except NotionError as error:
                    self.finish('使用者没有同意授权' if given.get('error') == 'access_denied' else
                                '连接的 ID、密钥或回调地址和 Notion 里的不一致' if error.status in (400, 401) else str(error))
                except Exception as error:      # 令牌没有存下来之类：说清楚没有连上，不让设置页一直等
                    self.finish(f'登录的结果没有存下来（{type(error).__name__}）')
                    raise
        return f'没有连上：{self.error}。回到设置页再试。' if self.error else '已连接 Notion，可以关掉这一页，回到设置页。'

    def finish(self, error=None):
        if self.waiting:
            self.error = error
            self.timer.cancel()
            # shutdown 要等正在处理的请求，另开线程；端口随后放开，马上再登录时等它放开（见 drop）。
            self.closing = threading.Thread(target=self.close, daemon=True)
            self.closing.start()
            self.waiting = False

    def close(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()


_login, _starting = None, threading.Lock()


def cancel():
    """还没完成的登录作废。"""
    with _starting:
        drop()


def drop():
    global _login
    if _login and _login.waiting:
        _login.waiting = False
        _login.timer.cancel()
        _login.close()
        _login = None
    elif _login:
        _login.closing.join()


def begin(project):
    """开始登录，返回要在浏览器里打开的地址；上一次还没完成的登录作废。"""
    global _login
    with _starting:
        drop()
        _login = Login(project)
        return _login.address


def standing(project):
    """给设置页看的连接情况 {way, connected, expired, workspace, by, waiting, error}，不含密钥与令牌。个人令牌还没问过 Notion 是谁的时，
    connected 为真、workspace 为空。"""
    grant = Notion(project).grant or {}
    mine = _login if _login and project.notion and key(_login.notion.settings) == key(project.notion) else None
    expired = bool(grant.get('expired'))
    return dict(way=project.notion and ('token' if 'token' in project.notion else 'oauth'), connected=bool(grant) and not expired, expired=expired, workspace=grant.get('workspace') or None, by=grant.get('by') or None,
                waiting=bool(mine and mine.waiting), error=mine.error if mine else None)
