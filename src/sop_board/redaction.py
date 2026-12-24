"""凭据只保留进程内取值；输出与日志脱敏，内网响应再遮蔽变量名与本机路径。"""
from datetime import datetime, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import threading
from zipfile import ZIP_DEFLATED, ZipFile


ENV_NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*\Z')


def names(entries):
    return sorted({name for entry in entries.values() if isinstance(entry, dict)
                   for name in (entry.get('credential_env') if isinstance(entry.get('credential_env'), list) else [])
                   if isinstance(name, str) and ENV_NAME.fullmatch(name)})


def declared_in(value):
    """收集历史任务声明，用于配置更新或重启后的内网遮蔽。"""
    found = set()
    if isinstance(value, dict):
        if isinstance(value.get('credential_env'), list):
            found.update(names({'entry': value}))
        for child in value.values():
            found.update(declared_in(child))
    elif isinstance(value, list):
        for child in value:
            found.update(declared_in(child))
    return found


def statuses(entries):
    return [dict(entry=entry, name=name, status='已设置' if os.environ.get(name) else '未设置')
            for entry, value in entries.items() for name in names({entry: value})]


_saved_secrets, _token_files = {}, {}


def saved_secrets(path, values):
    """config.yaml 里存的密码与密钥。只由已发布的磁盘配置更新；候选校验与测试连接没有副作用。"""
    _saved_secrets[str(path)] = [value for value in values if isinstance(value, str) and value]


def token_file(path):
    """登记存 Notion 令牌的文件：令牌会自己换新，别的进程也会换，用到时看文件变没变。"""
    _token_files.setdefault(path, (None, frozenset()))


def saved():
    """存在本机文件里的全部密码、密钥与令牌；换下来的令牌也仍然遮蔽。"""
    for path, (stamp, values) in list(_token_files.items()):
        try:
            now = path.stat().st_mtime_ns
        except OSError:
            now = None
        if now != stamp:
            from .notion import secrets_in
            _token_files[path] = now, values | frozenset(secrets_in(path))
    return [value for values in (*_saved_secrets.values(), *(values for _, values in _token_files.values())) for value in values]


class AgentEnvironment(dict):
    """附带日志脱敏信息，不把它编码为环境变量或任务配置。"""
    def __init__(self, values, credential_names):
        super().__init__(values)
        self.credential_names = tuple(credential_names)
        self.secrets = tuple(values[name] for name in credential_names if values.get(name))


def shell_options(environment):
    # Codex 的命令环境还会再次过滤继承变量；这里只继承看板已筛选的进程环境。
    # 用户显式配置的过滤规则继续生效，取值始终不放进命令参数。
    if getattr(environment, 'credential_names', ()):
        return ['-c', 'shell_environment_policy.inherit="all"',
                '-c', 'shell_environment_policy.ignore_default_excludes=true']
    return []


def patterns(secrets):
    variants = set()
    for value in (*secrets, *saved()):
        if value:
            escaped = {value}
            for _ in range(2):
                escaped |= {json.dumps(item, ensure_ascii=ascii_only)[1:-1] for item in escaped for ascii_only in (True, False)}
            variants.update(item.encode() for item in escaped)
    return sorted(variants, key=len, reverse=True)


def redact(raw, secrets):
    """遮蔽原值及 JSON 转义形式；凭据不进入看板收集的输出。"""
    for pattern in patterns(secrets):
        raw = raw.replace(pattern, b'[credential]')
    return raw


class StreamRedactor:
    """保留可能跨读块的凭据前缀，完整取值在写入日志前替换。"""
    def __init__(self, secrets):
        self.secrets = tuple(secrets)
        self.pending = b''

    def feed(self, raw, *, final=False):
        self.values = patterns(self.secrets)
        self.expression = re.compile(b'|'.join(re.escape(v) for v in self.values)) if self.values else None
        if self.expression is None:
            result, self.pending = self.pending + raw, b''
            return result
        self.pending += raw
        output = []
        while (match := self.expression.search(self.pending)) is not None:
            output.append(self.pending[:match.start()] + b'[credential]')
            self.pending = self.pending[match.end():]
        keep = 0
        if not final:
            for value in self.values:
                position = self.pending.find(value[:1], max(0, len(self.pending) - len(value) + 1))
                while position != -1:
                    if value.startswith(self.pending[position:]):
                        keep = max(keep, len(self.pending) - position)
                        break
                    position = self.pending.find(value[:1], position + 1)
        count = len(self.pending) - keep
        output.append(self.pending[:count])
        self.pending = self.pending[count:]
        return b''.join(output)


def name_pattern(name):
    """已声明变量名的常见编码：每个字符可为原文或任意层转义的 \\u 写法（十六进制大小写均可）。"""
    parts = []
    for c in name:
        code = f'{ord(c):04x}'.encode()
        parts.append(rb'(?:' + re.escape(c.encode()) + rb'|\\+u' + code + rb')')
    return re.compile(b''.join(parts), re.IGNORECASE)


def hide_names(raw, credential_names):
    # 变量名出现即遮蔽，不依赖前后字符（转义的中文、终端控制符之后同样遮蔽）。
    for name in sorted(credential_names, key=len, reverse=True):
        raw = name_pattern(name).sub(b'[credential variable]', raw)
    return raw


# 本机路径的常见编码：任意层数的反斜杠转义斜杠、URL 编码的斜杠，大小写不敏感（macOS 默认不区分大小写）。
SLASH = rb'(?:\\*/|%2[fF])'
PATH_WORD = rb'(?:[A-Za-z0-9._~+@-]|%(?![0-9a-fA-F]{2}))'
# 路径中的空格（原样或 %20）：后面（255 字节以内、只经路径字符与空格）还有斜杠，或以文件扩展名结束时，空格属于路径，
# 例如 “Application Support/…”“Google Chrome for Testing-….ips”；否则路径在空格处结束，后面的文字照常显示。
PATH_SPACE = (rb'(?: |%20)(?=(?:' + PATH_WORD + rb'| |%20){0,255}?(?:' + SLASH
              + rb'|\.[A-Za-z0-9]{1,10}(?![A-Za-z0-9._~+@-])))')
PATH_TAIL = rb'(?:' + PATH_WORD + rb'|' + SLASH + rb'|' + PATH_SPACE + rb')*'
COMMON_ROOTS = ('/Users/', '/home/', '/private/', '/tmp/', '/var/folders/', '/Volumes/')


def path_pattern(root):
    # 根目录须是完整的目录段（/home 不匹配 /homebrew）；匹配从第一个反斜杠开始，保持 JSON 转义完整。
    parts = [SLASH if c == '/' else re.escape(c.encode()) for c in root.rstrip('/')]
    return rb'(?<!\\)' + b''.join(parts) + rb'(?![A-Za-z0-9._~+@-])' + PATH_TAIL


# URL（file: 除外）只由 URL 允许的 ASCII 字符组成，遇到中文、|、括号、引号、逗号、分号或 JSON 转义（\\n 等）即结束；
# 其中的通用根目录段（/home/、/tmp/ 等）保持原样，已知的具体本机目录在 URL 内同样遮蔽。
URL = re.compile(rb"(?<![A-Za-z0-9+.-])(?!file:)[A-Za-z][A-Za-z0-9+.-]*:(?:\\*/){2}(?:[A-Za-z0-9._~:/?#\[\]@!$&*+=%-]|\\+/)*", re.IGNORECASE)


LOCAL_PATH = re.compile(b'|'.join(rb'(?:' + path_pattern(r) + rb')' for r in COMMON_ROOTS), re.IGNORECASE)


def hide_local_paths(raw, local_roots=()):
    """内网响应遮蔽已知本机目录（看板数据目录、仓库目录、用户目录、临时目录）与常见用户及临时路径，连同其后的路径整段替换；URL 中只保留通用根目录段。"""
    import tempfile
    placeholder = '<本机路径>'.encode()
    roots = set()
    for root in (*local_roots, Path.home(), tempfile.gettempdir()):
        if not root:
            continue
        # 同一目录的常见写法：原样、解析后（/private/tmp/...）、去掉 macOS /private 前缀（/tmp/...）。
        for form in (str(root), str(Path(root).resolve())):
            roots.add(form)
            if form.startswith('/private/'):
                roots.add(form[len('/private'):])
    patterns = [re.compile(path_pattern(root), re.IGNORECASE) for root in sorted(roots, key=len, reverse=True)]

    def mask_known(segment):
        for pattern in patterns:
            segment = pattern.sub(placeholder, segment)
        return segment

    def mask_url(url):
        # 服务器上的路径段保持原样；指向本机文件的链接（主机为 file 或为空，如 vscode://file/...、note:///...）与查询参数、锚点中的路径照常遮蔽。
        authority = re.match(rb'[^:]+:(?:\\*/){2}([^/\\?#]*)', url)
        if authority and authority.group(1).lower() in (b'file', b''):
            return url[:authority.end(1)] + LOCAL_PATH.sub(placeholder, url[authority.end(1):])
        split = re.search(rb'[?#]', url)
        return url if not split else url[:split.start()] + LOCAL_PATH.sub(placeholder, url[split.start():])

    raw = mask_known(raw)
    pieces, last = [], 0
    for match in URL.finditer(raw):
        pieces += [LOCAL_PATH.sub(placeholder, raw[last:match.start()]), mask_url(match.group())]
        last = match.end()
    pieces.append(LOCAL_PATH.sub(placeholder, raw[last:]))
    return b''.join(pieces)


def looks_like_text(raw, content_type):
    """类型未知（application/octet-stream）的内容按 UTF-8 文本判断：无 NUL 字节且能解码。"""
    if (content_type or '').split(';')[0].strip() not in ('', 'application/octet-stream'):
        return False
    try:
        return b'\0' not in raw[:8192] and bool(raw.decode('utf-8') or True)
    except UnicodeDecodeError:
        return False


def response_bytes(raw, content_type, credential_names, *, local, local_roots=()):
    secrets = [os.environ[name] for name in credential_names if os.environ.get(name)]
    def clean(value, text=True):
        if not text:
            return value
        value = redact(value, secrets)
        if local:
            return value
        return hide_local_paths(hide_names(value, credential_names), local_roots)
    if content_type == 'application/zip' and (credential_names or not local or saved()):
        output = BytesIO()
        with ZipFile(BytesIO(raw)) as source, ZipFile(output, 'w', ZIP_DEFLATED) as target:
            for entry in source.infolist():
                from .evidence_types import content_type as guess, is_text
                content = source.read(entry.filename)
                kind = guess(entry.filename)
                text = is_text(kind) or looks_like_text(content, kind)
                target.writestr(clean(entry.filename.encode()).decode(), clean(content, text))
            target.comment = clean(source.comment)
        return output.getvalue()
    from .evidence_types import is_text
    return clean(raw, is_text(content_type or '') or looks_like_text(raw, content_type))


def business_text(project, checkout, text):
    credential_names = project.credential_names()
    roots = (project.data.parent, *project.repos.values(), *(checkout.paths.values() if checkout else ()))
    return response_bytes(text.encode(), 'text/plain', credential_names, local=False, local_roots=roots).decode()


def clean_task_output(directory, secrets):
    """只处理任务目录的文本材料，不进入工作树或符号链接。"""
    extensions = {'.json', '.jsonl', '.txt', '.log', '.md', '.yaml', '.yml', '.html', '.xml', '.csv', '.py', '.js', '.mjs', '.sh'}
    for root, folders, files in os.walk(directory, followlinks=False):
        current = Path(root)
        if (current / '.git').exists():
            folders.clear()
            continue
        folders[:] = [name for name in folders if name not in ('repos', 'worktrees') and not (current / name).is_symlink()]
        for name in files:
            path = current / name
            if path.is_symlink() or not path.is_file() or path.suffix not in extensions:
                continue
            raw = path.read_bytes()
            safe = redact(raw, secrets)
            if safe != raw:
                path.write_bytes(safe)


class RedactedProcess:
    """管道先脱敏再落日志；最终答复从同一 JSON 事件中取得。"""
    def __init__(self, process, directory, secrets):
        self.process, self.directory, self.secrets = process, directory, secrets
        self.final = None
        self.errors = []
        self.finished = False
        self.lock = threading.Lock()
        self.readers = []
        for pipe, name in ((process.stdout, 'events.jsonl'), (process.stderr, 'stderr.txt')):
            reader = threading.Thread(target=self._read, args=(pipe, name), daemon=True)
            reader.start()
            self.readers.append(reader)

    def __getattr__(self, name):
        return getattr(self.process, name)

    def _read(self, pipe, name):
        redactor = StreamRedactor(self.secrets)
        lines = b''
        try:
            with (self.directory / name).open('wb') as output:
                def emit(raw):
                    nonlocal lines
                    output.write(raw)
                    output.flush()
                    if name == 'events.jsonl':
                        lines += raw
                        while b'\n' in lines:
                            line, lines = lines.split(b'\n', 1)
                            self._event(line)
                while True:
                    chunk = pipe.read1(65536)
                    emit(redactor.feed(chunk, final=not chunk))
                    if not chunk:
                        if lines:
                            self._event(lines)
                        break
        except (OSError, ValueError) as error:
            self.errors.append(type(error).__name__)
        finally:
            pipe.close()

    def _event(self, line):
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            return
        item = event.get('item') if isinstance(event, dict) else None
        if isinstance(event, dict) and event.get('type') == 'item.completed' and isinstance(item, dict) and item.get('type') == 'agent_message' and isinstance(item.get('text'), str):
            self.final = item['text']

    def _finish(self):
        with self.lock:
            if self.finished:
                return
            for reader in self.readers:
                reader.join(timeout=5)
                if reader.is_alive():
                    raise OSError('会话输出未关闭，无法完成日志收集')
            if self.errors:
                raise OSError('会话日志无法安全保存：' + '、'.join(self.errors))
            if self.final is not None:
                (self.directory / 'final.json').write_text(self.final, encoding='utf-8')
            clean_task_output(self.directory, self.secrets)
            self.finished = True

    def wait(self, timeout=None):
        result = self.process.wait(timeout=timeout)
        self._finish()
        return result

    def poll(self):
        result = self.process.poll()
        if result is not None:
            self._finish()
        return result


def launch(argv, directory, environment, work_directory):
    secrets = tuple(getattr(environment, 'secrets', ()))
    if secrets or saved():
        # -o 会让子进程直接写未经脱敏的最终答复；改从 stdout 的最终消息落盘。
        position = argv.index('-o')
        argv = argv[:position] + argv[position + 2:]
        process = subprocess.Popen(argv, cwd=work_directory, env=environment, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        return RedactedProcess(process, directory, secrets)
    with (directory / 'events.jsonl').open('wb') as events, (directory / 'stderr.txt').open('wb') as stderr:
        return subprocess.Popen(argv, cwd=work_directory, env=environment, stdin=subprocess.DEVNULL,
                                stdout=events, stderr=stderr, start_new_session=True)
