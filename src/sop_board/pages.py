"""页面外壳：工作台与业务 SOP 由 board.js 渲染；运行记录、报告、待人处理等为服务端渲染的简单页面。

所有页面共用顶栏：项目、导航、署名（姓名填一次存浏览器 localStorage，各页共用）与访问范围。
表单里每个输入框各占一行。
"""
from html import escape
import json
from urllib.parse import quote

from .status import LABELS, ORDER, SCOPES

ICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='8' fill='%234f46e5'/%3E"
        "%3Cpath d='M9 11h14M9 16h14M9 21h9' stroke='white' stroke-width='3' stroke-linecap='round'/%3E%3C/svg%3E")
NAV = (('', '工作台'), ('/sop', '业务 SOP'), ('/inbox', '收件箱与待答复'),
       ('/runs', '运行记录'), ('/attention', '待人处理'), ('/notes', '产品备注'), ('/releases', '上线记录'), ('/report', '报告'))


def layout(project, title, body, *, local, active='', page='', data=None, operator=None, wide=False, scripts=()):
    links = ''.join(f'<a href="/p/{quote(project)}{path}"{" class=active" if path == active else ""}>{escape(label)}</a>'
                    for path, label in NAV)
    if local:
        links += f'<a href="/p/{quote(project)}/settings"{" class=active" if active == "/settings" else ""}>设置</a>'
    config = dict(data or {}, project=project, local=local, page=page, operator=operator if local else None)
    payload = escape(json.dumps(config, ensure_ascii=False), quote=False)
    extra = ''.join(f'<script src="/assets/{name}"></script>' for name in scripts)
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} · Flow Board</title><link rel="icon" href="{ICON}"><link rel="stylesheet" href="/assets/board.css"></head>
<body class="{'wide' if wide else 'plain'}">
<header class="top">
  <a class="brand" href="/p/{quote(project)}"><span class="logo" aria-hidden="true"></span>Flow Board</a>
  <span class="project">{escape(project)}</span>
  <label id="version-switch" class="version-switch" hidden title="看哪个分支上的场景与业务 SOP"><span id="version-name" class="version-name"></span><select id="checkout" aria-label="看哪个分支"></select></label>
  <nav class="tabs">{links}</nav>
  <div class="top-right"><div id="signer" class="signer"></div><span class="scope {'local' if local else 'lan'}">{'本机' if local else '内网'}</span></div>
</header>
<script id="board-config" type="application/json">{payload}</script>
<main>{body}</main>
{extra}<script src="/assets/board.js"></script>
</body></html>'''


def page_head(title, lead=''):
    return f'<div class="page-head"><h1>{escape(title)}</h1>{f"<p>{lead}</p>" if lead else ""}</div>'


def tree_page(kind, search, empty):
    """左栏树加右栏的两栏外壳。左栏可隐藏（隐藏后左侧留一条窄栏用来恢复）、可拖右边缘的手柄调宽，树可一键全部展开或收起；
    状态由 board.js 记在 localStorage。"""
    return f'''
<section class="workbench{kind}">
  <aside id="sidebar" class="sidebar">
    <div class="sidebar-resizer" role="separator" aria-orientation="vertical" aria-controls="sidebar" tabindex="0"
         aria-label="调整左栏宽度" title="拖动调整左栏宽度，双击恢复 360px"></div>
    <div class="sidebar-head">
      <div class="sidebar-top">
        <div id="scope-field" class="segmented" role="radiogroup" aria-label="查看范围" hidden
             title="本迭代：上次上线以来新增或改过口径的场景；全部：加上已上线的"></div>
        <button type="button" class="icon-button" data-sidebar="hide" aria-controls="sidebar" title="隐藏左栏" aria-label="隐藏左栏">«</button>
      </div>
      <div class="search-row">
        <input id="search" class="search" type="search" placeholder="{search}">
        <details id="more-filters" class="more-filters" hidden>
          <summary title="只看出自某个分支或某个环境的结论">筛选</summary>
          <div class="more-filters-pop">
            <label id="branch-field" class="field compact" hidden title="筛选后状态、计数与历史只用这个分支的结论"><span>分支</span><select id="branch"></select></label>
            <label id="environment-field" class="field compact" hidden title="筛选后状态、计数与历史只用这个环境的结论"><span>环境</span><select id="environment"></select></label>
          </div>
        </details>
      </div>
      <div id="active-filters" class="active-filters" hidden></div>
      <div id="filters" class="filters"></div>
      <div class="tree-tools"><button type="button" id="tree-all" class="tree-all" aria-controls="tree" disabled>全部展开</button></div>
    </div>
    <div id="tree" class="tree" role="tree"></div>
  </aside>
  <div class="sidebar-rail"><button type="button" class="icon-button" data-sidebar="show" aria-controls="sidebar" title="显示左栏" aria-label="显示左栏">»</button></div>
  <article id="detail" class="detail"><div class="empty">{empty}</div></article>
</section>'''


def workbench(project, *, local, operator=None):
    body = '<div id="configuration-hint" hidden></div>' + tree_page('', '搜索场景编号、标题、规则或来源', '<p>从左侧选择一个场景</p><p class="muted">四要素、证据与复测都在这里</p>')
    return layout(project, '工作台', body, local=local, page='workbench', operator=operator, wide=True,
                  data=dict(states=list(ORDER)))


def settings(project, *, operator=None):
    body = f'''<section class="page settings-page">
  {page_head('设置', '每节单独保存，保存后立即生效，无需重启看板。')}
  <p class="settings-note">保存会按标准格式重写 config.yaml，原来的注释和排版不保留；上一份保存在 config.yaml.prev。</p>
  <p class="muted">数组每行一项；命令每行一个参数，不经过 shell。测试账号的凭据取值只通过环境变量传入。</p>
  <div class="toolbar"><button type="button" id="settings-reload">重新载入设置</button><span id="settings-message" role="status"></span></div>
  <div id="settings-notices"></div><div id="settings-other"></div><div id="settings-sections" aria-busy="true">正在读取设置…</div>
</section>'''
    return layout(project, '设置', body, local=True, active='/settings', page='settings', operator=operator)


def sop(project, *, local, operator=None):
    body = tree_page(' docs', '搜索标题', '<p>从左侧选择一份文档或一个问题</p>')
    return layout(project, '业务 SOP', body, local=local, active='/sop', page='sop', operator=operator, wide=True,
                  scripts=('vendor/mermaid/mermaid.min.js',))


def runs(project, *, local, operator=None):
    """运行记录：每行一次执行，新到旧每页 20 条；点开一行再读各次会话、尚未裁决的场景、日志末尾与服务停启。"""
    lead = '每行一次执行：看板启动的无头会话（连同它产生的运行），或会话自己准备的运行。点开一行看详情' + ('与会话日志。' if local else '。')
    body = f'''
<section class="page">
  {page_head('运行记录', lead)}
  <div class="card flush"><div class="table-wrap"><table class="runs-table">
    <thead><tr><th>编号</th><th>状态</th><th>类型</th><th>场景</th><th>结果</th><th>开始</th><th>发起人</th></tr></thead>
    <tbody id="runs-body"></tbody></table></div>
  <div class="pad"><button type="button" id="runs-more" hidden>加载更早的 20 条</button></div></div>
</section>'''
    return layout(project, '运行记录', body, local=local, active='/runs', page='runs', operator=operator)


def report(project, checkout, markdown, keys, *, local, operator=None, file=None, active=None, branches=(), environments=(),
           scope=None, releases=(), branch=None):
    """报告预览：把 Markdown 正文渲染成页面，场景编号链接回工作台的场景详情（证据在那里看）。"""
    import re
    from urllib.parse import urlencode
    from .sop_markdown import render
    active = dict(active or {}, **({'scope': scope} if scope else {}))
    zip_hint = '<span class="muted">证据原文用命令导出：sop-board report --zip</span>' if local else ''
    query = dict(checkout=checkout, **({'file': file} if file else {}), **active)

    def select(field, label, everything, names):
        current = active.get(field, '')
        options = ''.join(f'<option value="{escape(name)}"{" selected" if name == current else ""}>{escape(name)}</option>'
                          for name in names)
        return (f'<label>{label} <select name="{field}" onchange="this.form.submit()">'
                f'<option value="">{everything}</option>{options}</select></label>')
    hidden = ''.join(f'<input type="hidden" name="{name}" value="{escape(value)}">'
                     for name, value in dict(checkout=checkout, **({'file': file} if file else {})).items())
    # 范围：有上线记录时可只导出本迭代或某次上线的场景；不选是全部。
    scopes = ''
    if releases:
        choices = [('current', SCOPES['current'])] + [(f"release:{r['id']}", f"上线 #{r['id']} {r['name']}") for r in releases]
        options = ''.join(f'<option value="{escape(value)}"{" selected" if value == scope else ""}>{escape(label)}</option>'
                          for value, label in choices)
        scopes = (f'<label>范围 <select name="scope" onchange="this.form.submit()"><option value="">{SCOPES["all"]}</option>'
                  f'{options}</select></label> ')
    picker = (f'<form method="get" class="inline">{hidden}{scopes}{select("branch", "分支", "全部分支", branches)} '
              f'{select("environment", "环境", "全部环境", environments)}</form>')
    html, _ = render(markdown, 'report')
    board = f'/p/{quote(project)}?checkout={quote(checkout)}#'

    def link(match):
        text = match[2]
        from html import unescape
        if unescape(text) not in keys:
            return match[0]
        return f'<{match[1]}><a href="{escape(board + quote(unescape(text), safe=""))}">{text}</a></{match[1]}>'
    html = re.sub(r'<(strong)>([^<]+)</\1>', link, html)
    body = f'''
<section class="page">
  {page_head('报告', f'分支 {escape(branch or checkout)} 上要关注的结论；全部场景在工作台看。点场景编号到工作台看详情与证据。')}
  <div class="toolbar"><a class="button primary" href="?{escape(urlencode(dict(query, download=1)))}">下载 Markdown</a>{picker}{zip_hint}</div>
  <div class="markdown report-view">{html}</div>
</section>'''
    return layout(project, '报告', body, local=local, active='/report', page='report', operator=operator)


def notes_hint(project, waiting):
    """等人处理的备注：有不符报告与运行提出未经人确认的条数，链接到备注页；没有时为空。"""
    parts = []
    if waiting['disputed']:
        parts.append(f"{len(waiting['disputed'])} 条有不符报告")
    if waiting['unconfirmed']:
        expired = f"（其中 {len(waiting['expired'])} 条已停止下发）" if waiting['expired'] else ''
        parts.append(f"{len(waiting['unconfirmed'])} 条是运行提出、未经人确认的{expired}")
    if not parts:
        return ''
    return (f'<p class="notice">产品备注等人处理：{"，".join(parts)}。'
            f'<a href="/p/{quote(project)}/notes">去备注页处理</a></p>')


def attention_table(project, checkout, items, *, local, empty, branches=None):
    """待人处理表：编号、种类、内容（卡住的场景链接回详情，标出疑似缺陷）、登记人与时间；本机每行可勾选。
    branches 是本机各检出名 → 分支，用来写别处卡住的条目卡在哪个分支。"""
    board = f'/p/{quote(project)}?checkout={quote(checkout)}'
    branches = branches or {}
    rows = []
    for item in items:
        hold = item['hold']
        marks = []
        if hold:
            key = item['scenarios'][0]
            marks.append(f'<a class="mono" href="{escape(board)}#{quote(key, safe="")}">{escape(key)}</a>')
            if not item['active']:
                where = (f'分支 {branches.get(item["checkout"]) or item["checkout"]}' if item['here']
                         else f'{item["machine"]} 的机器上')
                marks.append(f'<span class="muted">卡在{escape(where)}</span>')
            if hold['suspect_defect']:
                marks.append('<span class="chip">疑似缺陷</span>')
        elif item['scenarios']:
            marks.append('<span class="mono">' + '、'.join(escape(key) for key in item['scenarios']) + '</span>')
        pick = (f'<td class="pick"><input type="checkbox" name="attention" value="{item["id"]}" data-hold="{1 if hold else 0}" '
                f'aria-label="选中 #{item["id"]}"></td>' if local else '')
        marked = f'<div class="attention-marks">{" ".join(marks)}</div>' if marks else ''
        rows.append(f'<tr id="attention-{item["id"]}">{pick}<td class="mono nowrap">#{item["id"]}</td>'
                    f'<td class="nowrap"><span class="chip">{escape(item["kind"])}</span></td>'
                    f'<td class="grow"><div class="clamp">{escape(item["text"])}</div>{marked}</td>'
                    f'<td class="nowrap muted small">{escape(item["created_by"])}<br>{escape(item["created_at"][:16])}</td></tr>')
    head = '<th class="pick"><input type="checkbox" data-pick-all aria-label="全选"></th>' if local else ''
    if not rows:
        rows.append(f'<tr><td colspan="{5 if local else 4}" class="muted center">{empty}</td></tr>')
    return (f'<div class="table-wrap"><table class="attention-table"><thead><tr>{head}<th>编号</th><th>种类</th><th>内容</th><th>登记</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def attention(project, checkout, items, *, local, operator=None, notes=None, branch=None, branches=None):
    """要人做的事在前：不绑定场景的事项与在所看分支上卡住的场景；别的分支或机器上卡住的折叠在后面。"""
    now = [item for item in items if not item['hold'] or item['active']]
    elsewhere = [item for item in items if item['hold'] and not item['active']]
    lead = ('AI 自己做不了、要人来做的事。同一原因反复受阻的场景会卡住，不再自动执行，处理后才重新进入自动执行；'
            '场景这一版后来有了通过或失败的结论、或场景内容改了，看板自动关闭对应条目。')
    if local:
        actions = '''<form id="attention-resolve" class="attention-resolve" hidden>
    <label class="field"><span>怎么处理的</span><textarea name="note" rows="2" maxlength="2000"
      placeholder="卡住的场景必填：下一次执行会带上这段说明"></textarea></label>
    <div class="form-actions"><button class="primary" type="submit">把选中的 <span data-picked>0</span> 条标为已处理</button>
    <span class="message" role="status"></span></div></form>'''
    else:
        actions = '<p class="muted">处理在本机看板或用 sop-board attention resolve &lt;编号&gt; 进行。</p>'
    folded = ''
    if elsewhere:
        folded = (f'<details class="card flush folded"><summary class="pad">别的分支或机器上卡住的场景（{len(elsewhere)}）</summary>'
                  f'{attention_table(project, checkout, elsewhere, local=local, empty="", branches=branches)}</details>')
    body = f'''
<section class="page">
  {page_head('待人处理', lead)}
  {notes_hint(project, notes) if notes else ''}
  <div class="card flush"><h2 class="pad">要人处理的（{len(now)}）<span class="muted small">　分支 {escape(branch or checkout)}</span></h2>
  {attention_table(project, checkout, now, local=local, empty="没有要人处理的事")}
  {f'<div class="pad">{actions}</div>' if now or elsewhere else ''}</div>
  {folded}
</section>'''
    return layout(project, '待人处理', body, local=local, active='/attention', page='attention', operator=operator,
                  data=dict(checkout=checkout))


RELEASE_TODAY = {'same': '内容未变', 'changed': '之后改过', 'removed': '已不在场景目录'}
DISPOSITION_LABELS = {'human': '由人验收', 'shelved': '搁置'}


def release_card(project, checkout, item, *, local):
    """一次上线：名称、时间、登记人、分支与说明；上线时各状态的条数；这些场景与现在场景的差别；本机带删除。"""
    detail = item['detail']
    marks = [f'<span class="chip">{escape(item["at"])}</span>', f'<span class="chip">登记人 {escape(item["by"])}</span>']
    if item['branch']:
        marks.append(f'<span class="chip">分支 {escape(item["branch"])}</span>')
    if item['human_accepted']:
        marks.append('<span class="pill shipped">人工整体验收</span>')
    states = '、'.join(f'{LABELS[state]} {detail["states"][state]}' for state in ORDER if detail['states'].get(state))
    disposed = '、'.join(f'{DISPOSITION_LABELS.get(kind, kind)} {count}' for kind, count in sorted(detail['disposed'].items()))
    today = '、'.join(f'{label} {detail["today"][key]}' for key, label in RELEASE_TODAY.items() if detail['today'][key])
    without = (f'其中 {detail["without_pass"]} 条上线时不是通过：' + ('显示“已上线，人工整体验收”' if item['human_accepted']
               else '显示“已上线，上线时&lt;状态&gt;”') + '，不进待验范围，上线之后有了新结果的按新结果算。'
               if detail['without_pass'] else '上线时全部通过。')
    link = f'/p/{quote(project)}?checkout={quote(checkout)}&scope=release:{item["id"]}'
    remove = (f'<div class="release-actions"><button type="button" data-release-remove="{item["id"]}" data-name="{escape(item["name"])}" '
              f'title="登记错了才删除；场景的状态与历史不受影响">删除这条上线记录</button><span class="message" role="status"></span></div>'
              if local else '')
    note = f'<p>{escape(item["note"])}</p>' if item['note'] else ''
    return (f'<article class="note-card" id="release-{item["id"]}"><header><span class="mono">#{item["id"]}</span>'
            f'<strong>{escape(item["name"])}</strong>{"".join(marks)}</header>'
            f'{note}'
            f'<p>上线时 {detail["total"]} 条已确认场景（{states or "无"}），SOP 规则 {detail["rules"]} 条'
            f'{f"；该分支上的处置：{disposed}" if disposed else ""}。{without}</p>'
            f'<p class="muted">现在的场景里：{today or "无"}。<a href="{escape(link)}">在工作台看这次上线的场景</a></p>{remove}</article>')


def releases(project, checkout, items, *, branch, local, operator=None):
    lead = ('分支上线时登记一次。上线记录记下当时每条已确认场景的那一版与每条 SOP 规则的原文，不改变任何场景的状态与历史；'
            '之后工作台缺省只显示本迭代（上线以来新增或改过口径的场景），上线时没有通过结论的场景单列为“已上线”。')
    form = ''
    if local:
        form = f'''<div class="card"><h2>登记上线</h2>
  <p class="muted">登记的是分支 {escape(branch or checkout)} 现在的场景：先切到上线的那份代码（通常是合并后的主分支）再登记。草稿不进上线记录。</p>
  <form id="release-add" class="stack" data-checkout="{escape(checkout)}">
    <label class="field"><span>名称</span><input name="name" required maxlength="80" placeholder="需求名或版本号，一个产品里不重复"></label>
    <label class="field"><span>上线的分支</span><input name="branch" maxlength="200" value="{escape(branch or '')}" placeholder="记下这个分支上的处置；分支已删除也可以填"></label>
    <label class="field"><span>说明</span><textarea name="note" rows="2" maxlength="2000"></textarea></label>
    <label class="check"><input type="checkbox" name="human_accepted"> 这次上线整体经人工验收（上线时没有通过结论的场景显示“已上线，人工整体验收”）</label>
    <div class="form-actions"><button class="primary" type="submit">登记上线</button><span class="message" role="status"></span></div>
  </form></div>'''
    else:
        form = '<p class="muted">登记与删除在本机看板或用 sop-board release add|remove 操作。</p>'
    cards = ''.join(release_card(project, checkout, item, local=local) for item in items)
    body = f'''
<section class="page">
  {page_head('上线记录', lead)}
  {form}
  <div class="card"><h2>上线记录（{len(items)}）</h2>
  <div class="note-list">{cards or '<p class="muted">还没有上线记录</p>'}</div></div>
</section>'''
    return layout(project, '上线记录', body, local=local, active='/releases', page='releases', operator=operator)


NOTE_SCOPES = {'product': '整个产品', 'entry': '入口', 'file': '场景文件'}


def note_card(item, *, local, days):
    """一条备注：挂在哪里、状态（不符报告、未经人确认、停止下发）、报告、原文、来源；本机带确认、改写、删除。"""
    from .time_format import local_date
    where = NOTE_SCOPES[item['scope']] + (f" {item['target']}" if item['target'] else '')
    marks = [f'<span class="chip">{escape(where)}</span>']
    if item['disputes']:
        marks.append('<span class="pill fail" title="执行会话照着这条备注操作时发现与真实页面不符；确认原文仍对、按实际改写，或删除">执行时发现与实际不符，请确认或改写</span>')
    if not item['confirmed_by']:
        marks.append(f'<span class="pill warn">未经人确认 · 下发到 {local_date(item["until"])}</span>' if item['delivered']
                     else f'<span class="pill not-run">未经人确认 · 超过 {days} 天，已停止下发</span>')
    def reporter(report):
        run = f"运行 #{report['run']}，" if report.get('run') is not None else ''
        return f"{run}{report['by']}，{local_date(report['at'])}"
    reports = ''.join(f'<li>报告：{escape(r["text"])} <span class="muted small">（{escape(reporter(r))}）</span></li>'
                      for r in item['disputes'])
    origin = (f'运行 #{item["run"]} 提出' + (f'（{escape(item["machine"])}）' if item.get('machine') else '')
              if item['run'] is not None else f'{escape(item["created_by"])} 写')
    source = f'{origin}，{local_date(item["created_at"])}'
    if item['confirmed_by']:
        source += f' · {escape(item["confirmed_by"])} 确认，{local_date(item["confirmed_at"])}'
    actions = ''
    if local:
        actions = (f'<div class="note-actions" data-note="{item["id"]}">'
                   f'<button type="button" data-action="confirm" title="原文成立：记下确认人与时间，清掉不符报告">确认</button>'
                   f'<button type="button" data-action="edit" title="按实际改写原文，同时算确认、清掉不符报告">改写</button>'
                   f'<button type="button" data-action="remove" title="删除后不再下发，note list --all 仍可查">删除</button>'
                   f'<span class="message" role="status"></span></div>'
                   f'<form class="note-edit stack" data-note="{item["id"]}" hidden>'
                   f'<label class="field"><span>改写为</span><textarea name="text" rows="4" required>{escape(item["text"])}</textarea></label>'
                   f'<div class="form-actions"><button class="primary" type="submit">保存改写</button>'
                   f'<button type="button" data-action="cancel">取消</button><span class="message" role="status"></span></div></form>')
    return (f'<article class="note-card" id="note-{item["id"]}"><header><span class="mono">#{item["id"]}</span>{"".join(marks)}</header>'
            f'{f"<ul class=plain>{reports}</ul>" if reports else ""}'
            f'<p class="note-text">{"原文：" if item["disputes"] else ""}{escape(item["text"])}</p>'
            f'<p class="muted small">{source}</p>{actions}</article>')


def notes(project, items, *, chars, limit, days, local, operator=None):
    # 等人处理：有不符报告的在前，其次仍在下发的未确认备注，最后已停止下发的。
    waiting = sorted((item for item in items if item['disputes'] or not item['confirmed_by']),
                     key=lambda item: (not item['disputes'], not item['delivered'], item['id']))
    rest = [item for item in items if not (item['disputes'] or not item['confirmed_by'])]
    groups = {}
    for item in rest:
        groups.setdefault((item['scope'], item['target'] or ''), []).append(item)
    order = sorted(groups, key=lambda key: (list(NOTE_SCOPES).index(key[0]), key[1]))
    blocks = ''.join(
        f'<div class="card"><h2>{escape(NOTE_SCOPES[scope] + (" " + target if target else ""))}（{len(groups[(scope, target)])}）</h2>'
        f'<div class="note-list">{"".join(note_card(item, local=local, days=days) for item in groups[(scope, target)])}</div></div>'
        for scope, target in order)
    lead = ('团队写给执行者的操作方式与已知现象，准备运行时写进 brief。测试数据现在怎样由项目声明的现状命令在准备时取得，不记在备注里。'
            f'运行提出、未经人确认的备注下发 {days} 天，之后停止下发、留在这里等人确认。')
    how = ('确认：原文成立，记下确认人并清掉不符报告；改写：按实际改写（同时算确认）；删除：不再下发。署名取本机操作者。'
           if local else '在本机看板或用 sop-board note confirm|edit|remove &lt;编号&gt; 处理。')
    body = f'''
<section class="page">
  {page_head('产品备注', lead)}
  <p class="muted">全产品备注合计 {chars} / {limit} 字（每一轮都带）。{how}</p>
  <div class="card"><h2>等人处理（{len(waiting)}）</h2>
  <div class="note-list">{"".join(note_card(item, local=local, days=days) for item in waiting) or '<p class="muted">没有不符报告或待确认的备注</p>'}</div></div>
  {blocks or '<div class="card"><p class="muted">还没有其他备注</p></div>'}
</section>'''
    return layout(project, '产品备注', body, local=local, active='/notes', page='notes', operator=operator)


def simple(project, title, active, body, *, local, operator=None):
    return layout(project, title, f'<section class="page">{page_head(title)}<div class="card">{body}</div></section>',
                  local=local, active=active, operator=operator)


STATUS = {'pending': '待合并', 'merged': '已合并', 'rejected': '已拒绝', 'open': '待处理', 'adopted': '已采纳'}


def signer_line():
    return '<p class="signed-as" data-signer></p>'


def inbox(project, items, questions, *, local, operator=None):
    rows = ''.join(f'<tr><td class="mono">#{i["id"]}</td><td>{"测试用例" if i["kind"] == "cases" else "业务 SOP"}</td>'
                   f'<td>{escape(i["filename"])}</td><td>{escape(i["uploaded_by"])}</td>'
                   f'<td><span class="chip">{STATUS.get(i["status"], i["status"])}</span></td></tr>' for i in items)
    cards = []
    answered = [q for q in questions if q['answer']]
    for q in [q for q in questions if not q['answer']]:
        if q['answer']:
            answer = (f'<div class="answer-done"><span class="pill pass">已答复</span><p>{escape(q["answer"])}</p>'
                      f'<p class="muted">答复人 {escape(q["answered_by"])}</p></div>')
        else:
            answer = (f'<form class="answer stack" data-question="{q["id"]}">'
                      f'<label class="field"><span>答复</span><textarea name="answer" rows="3" required></textarea></label>'
                      f'{signer_line()}<div class="form-actions"><button class="primary" type="submit">提交答复</button>'
                      f'<span class="message"></span></div></form>')
        pending = '' if q['answer'] else '<span class="pill warn">待答复</span>'
        cards.append(f'<article class="question"><header><span class="mono">#{q["id"]}</span>'
                     f'<span class="chip">关于 {escape(q["about"])}</span>{pending}'
                     f'<span class="muted">提问人 {escape(q["asked_by"])}</span></header>'
                     f'<p class="question-text">{escape(q["text"])}</p>{answer}</article>')
    body = f'''
<section class="page">
  {page_head('收件箱与待答复', '上传测试用例或业务 SOP，由开发者的会话合并进场景文件；会话提出的问题在这里答复。')}
  <div class="card"><h2>上传</h2>
  <form id="upload" class="stack">
    <label class="field"><span>类型</span><select name="kind"><option value="cases">测试用例（YAML）</option><option value="sop">业务 SOP（Markdown）</option></select></label>
    <label class="field"><span>文件</span><input type="file" name="file" required></label>
    {signer_line()}
    <div class="form-actions"><button class="primary" type="submit">上传</button><span class="message"></span></div>
  </form>
  <div id="upload-problems" class="problems"></div></div>
  <div class="card flush"><h2 class="pad">收件箱</h2>
  <table><thead><tr><th>编号</th><th>类型</th><th>文件</th><th>上传人</th><th>状态</th></tr></thead>
  <tbody>{rows or '<tr><td colspan=5 class="muted center">收件箱为空</td></tr>'}</tbody></table></div>
  <div class="card"><h2>待答复</h2><div class="questions">{''.join(cards) or '<p class="muted">没有待答复的问题</p>'}</div>
  {f'<p class="muted">已答复 {len(answered)} 条，由开发者的会话读取。</p>' if answered else ''}</div>
</section>'''
    return layout(project, '收件箱与待答复', body, local=local, active='/inbox', page='inbox', operator=operator)

