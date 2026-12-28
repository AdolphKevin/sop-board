"""页面外壳：工作台与业务 SOP 由 board.js 渲染；运行记录、报告、待人处理等为服务端渲染的简单页面。

所有页面共用顶栏：项目、导航、署名（姓名填一次存浏览器 localStorage，各页共用）与访问范围。
表单里每个输入框各占一行。
"""
from html import escape
import json
import re
from urllib.parse import quote, urlencode

from .explain import UNVERIFIED
from .review import CHECKER
from .status import LABELS, ORDER, SCOPES, branch_label
from .time_format import local_time

ICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='8' fill='%234f46e5'/%3E"
        "%3Cpath d='M9 11h14M9 16h14M9 21h9' stroke='white' stroke-width='3' stroke-linecap='round'/%3E%3C/svg%3E")
NAV = (('', '工作台'), ('/review', '审阅'), ('/sop', '业务 SOP'), ('/rules', '线上口径'), ('/inbox', '收件箱与待答复'),
       ('/runs', '运行记录'), ('/attention', '待人处理'), ('/notes', '产品备注'), ('/releases', '上线记录'), ('/report', '报告'))


def layout(project, title, body, *, local, active='', page='', data=None, operator=None, wide=False, scripts=(), notice=''):
    pending = (data or {}).get('pending', 0) if page == 'review' else 0
    links = ''.join(f'<a href="/p/{quote(project)}{path}"{" class=active" if path == active else ""}>'
                    f'{escape(label)}{f" {pending}" if path == "/review" and pending else ""}</a>'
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
<main>{notice}{body}</main>
{extra}<script src="/assets/board.js"></script>
</body></html>'''


def page_head(title, lead=''):
    return f'<div class="page-head"><h1>{escape(title)}</h1>{f"<p>{lead}</p>" if lead else ""}</div>'


def missing_view_notice(branch):
    return ('<p class="notice view-notice" role="status">链接里的那个分支已不在本机看板上（可能已经移除），'
            f'下面显示的是分支 {escape(branch_label(branch))}。</p>')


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
    body = '<div id="configuration-hint" hidden></div>' + tree_page('', '搜索场景编号、标题或规则', '<p>从左侧选择一个场景</p><p class="muted">四要素、证据与复测都在这里</p>')
    return layout(project, '工作台', body, local=local, page='workbench', operator=operator, wide=True,
                  data=dict(states=list(ORDER)))


def settings(project, *, operator=None):
    body = f'''<section class="page settings-page">
  {page_head('设置', '一行一件事，改完马上生效。')}
  <div id="settings" aria-busy="true">正在读取设置…</div>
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
    <thead><tr><th>编号</th><th>状态</th><th>类型</th><th>范围</th><th>结果</th><th>开始</th><th>发起人</th></tr></thead>
    <tbody id="runs-body"></tbody></table></div>
  <div class="pad"><button type="button" id="runs-more" hidden>加载更早的 20 条</button></div></div>
</section>'''
    return layout(project, '运行记录', body, local=local, active='/runs', page='runs', operator=operator)


def report(project, checkout, markdown, keys, *, local, operator=None, file=None, active=None, branches=(), environments=(),
           scope=None, releases=(), branch=None, missing_view=False):
    """报告预览：把 Markdown 正文渲染成页面，场景编号链接回工作台的场景详情（证据在那里看）。"""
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
  {page_head('报告', f'分支 {escape(branch_label(branch))} 上要关注的结论；全部场景在工作台看。点场景编号到工作台看详情与证据。')}
  <div class="toolbar"><a class="button primary" href="?{escape(urlencode(dict(query, download=1)))}">下载 Markdown</a>{picker}{zip_hint}</div>
  <div class="markdown report-view">{html}</div>
</section>'''
    return layout(project, '报告', body, local=local, active='/report', page='report', operator=operator,
                  notice=missing_view_notice(branch) if missing_view else '')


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
    branches 是本机各检出名 → 分支，用来写别处卡住的条目卡在哪个分支（页面只写分支名）。"""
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
                where = (f'分支 {branch_label(branches.get(item["checkout"]))}' if item['here']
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


def attention(project, checkout, items, *, local, operator=None, notes=None, branch=None, branches=None, missing_view=False):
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
  <div class="card flush"><h2 class="pad">要人处理的（{len(now)}）<span class="muted small">　分支 {escape(branch_label(branch))}</span></h2>
  {attention_table(project, checkout, now, local=local, empty="没有要人处理的事")}
  {f'<div class="pad">{actions}</div>' if now or elsewhere else ''}</div>
  {folded}
</section>'''
    return layout(project, '待人处理', body, local=local, active='/attention', page='attention', operator=operator,
                  data=dict(checkout=checkout), notice=missing_view_notice(branch) if missing_view else '')


RELEASE_TODAY = {'same': '内容未变', 'changed': '之后改过', 'removed': '已不在场景目录'}
DISPOSITION_LABELS = {'human': '由人验收', 'shelved': '搁置'}


def release_card(project, checkout, item, *, local):
    """一次上线：名称、时间、登记人、分支与说明；这次带上线的场景（与上一次上线相比新增或改过的）与 SOP 规则的增改删，
    带上线的场景上线时各状态的条数与现在的差别；上线时全部场景与规则的条数只作附注；本机带删除。"""
    detail = item['detail']
    marks = [f'<span class="chip">{escape(item["at"])}</span>', f'<span class="chip">登记人 {escape(item["by"])}</span>']
    if item['branch']:
        marks.append(f'<span class="chip">分支 {escape(item["branch"])}</span>')
    if item['human_accepted']:
        marks.append('<span class="pill shipped">人工整体验收</span>')
    states = '、'.join(f'{LABELS[state]} {detail["states"][state]}' for state in ORDER if detail['states'].get(state))
    disposed = '、'.join(f'{DISPOSITION_LABELS.get(kind, kind)} {count}' for kind, count in sorted(detail['disposed'].items()))
    today = '、'.join(f'{label} {detail["today"][key]}' for key, label in RELEASE_TODAY.items() if detail['today'][key])
    rules = detail['rules']
    rule_text = '、'.join(f'{label} {rules[key]}' for key, label in (('new', '新增'), ('changed', '改过'), ('removed', '删除'))
                          if rules[key]) or '没有变化'
    without = (f'其中 {detail["without_pass"]} 条上线时不是通过：' + ('显示“已上线，人工整体验收”' if item['human_accepted']
               else '显示“已上线，上线时&lt;状态&gt;”') + '，不进待验范围，上线之后有了新结果的按新结果算。'
               if detail['without_pass'] else '上线时全部通过。' if detail['shipped'] else '')
    link = f'/p/{quote(project)}?checkout={quote(checkout)}&scope=release:{item["id"]}'
    remove = (f'<div class="release-actions"><button type="button" data-release-remove="{item["id"]}" data-name="{escape(item["name"])}" '
              f'title="登记错了才删除；场景的状态与历史不受影响">删除这条上线记录</button><span class="message" role="status"></span></div>'
              if local else '')
    note = f'<p>{escape(item["note"])}</p>' if item['note'] else ''
    return (f'<article class="note-card" id="release-{item["id"]}"><header><span class="mono">#{item["id"]}</span>'
            f'<strong>{escape(item["name"])}</strong>{"".join(marks)}</header>'
            f'{note}'
            + (f'<p>这次带上线 {detail["shipped"]} 条场景（新增 {detail["new"]}、口径变更 {detail["changed"]}；{states}）'
               if detail['shipped'] else '<p>这次没有新增或改过口径的场景')
            + f'，SOP 规则{rule_text}{f"；该分支上的处置：{disposed}" if disposed else ""}。{without}</p>'
            f'<p class="muted">上线时共 {detail["total"]} 条已确认场景、SOP 规则 {rules["total"]} 条；内容没变、沿用之前上线的场景归在当初带它上线的那一次，不计入这里。'
            + (f'带上线的场景现在：{today or "无"}。<a href="{escape(link)}">在工作台看这次带上线的场景</a>' if detail['shipped'] else '')
            + f'</p>{remove}</article>')


def releases(project, checkout, items, *, branch, local, operator=None, missing_view=False):
    lead = ('分支上线时登记一次。上线记录记下当时每条已确认场景的那一版与每条 SOP 规则的原文，不改变任何场景的状态与历史；'
            '每次上线只统计这次带上线的（与上一次上线相比新增或改过口径的）场景与规则。'
            '之后工作台缺省只显示本迭代（上线以来新增或改过口径的场景），上线时没有通过结论的场景单列为“已上线”。')
    form = ''
    if local:
        form = f'''<div class="card"><h2>登记上线</h2>
  <p class="muted">缺省登记分支 {escape(branch_label(branch))} 现在的场景；已经在下一个分支上工作时，在“读取自”填上线的那份代码（如 origin/main 或发版标签），不用切分支。待审场景不进上线记录。</p>
  <form id="release-add" class="stack" data-checkout="{escape(checkout)}">
    <label class="field"><span>名称</span><input name="name" required maxlength="80" placeholder="需求名或版本号，一个产品里不重复"></label>
    <label class="field"><span>读取自</span><input name="ref" maxlength="200" placeholder="留空读当前分支；或填 origin/main、发版标签、提交"></label>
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
    return layout(project, '上线记录', body, local=local, active='/releases', page='releases', operator=operator,
                  notice=missing_view_notice(branch) if missing_view else '')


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


def case_list(item):
    labels = {'scenario': '写入场景', 'covered': '已有覆盖', 'project-test': '项目测试', 'rejected': '未采纳'}
    return ''.join(f'<div>{escape(key)} · {labels[row["to"]]} {escape("、".join(row.get("scenarios", [])))} '
                   f'{escape(row.get("note", ""))}</div>' for key, row in item.get('cases', {}).items())


def inbox(project, items, questions, *, local, operator=None):
    rows = ''.join(f'<tr><td class="mono">#{i["id"]}</td><td>{"测试用例" if i["kind"] == "cases" else "业务 SOP"}</td>'
                   f'<td>{escape(i["filename"])}</td><td>{escape(i["uploaded_by"])}</td>'
                   f'<td><span class="chip">{STATUS.get(i["status"], i["status"])}</span>{case_list(i)}</td></tr>' for i in items)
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


# ---- 线上口径与口径存疑 ----

DOUBT_PILLS = {'open': 'warn', 'decided': 'not-run', 'closed': 'pass'}


def rule_link(project, ref, label=None):
    return f'<a href="/p/{quote(project)}/rules?rule={quote(ref, safe="")}">{escape(label or ref)}</a>'


def source_note(source):
    """出处：读的是线上分支的哪个提交、什么时候取得的。"""
    fetched = f'取得于 {escape(source["fetched_at"])}' if source['fetched_at'] else '还没有成功取得过，读的是本机已有的内容'
    note = (f'<p class="muted small">出处：线上分支 <strong>{escape(source["branch"])}</strong> · 提交 <span class="mono">{escape(source["commit"])}</span>'
            f'（{escape(source["committed_at"])}）· {fetched} · <button type="button" class="link" data-rules-refresh>重新读取</button></p>')
    if source.get('fetch_error'):
        note += f'<p class="error-bar">没有取到线上分支的最新内容，下面是上一次取到的：{escape(source["fetch_error"])}</p>'
    return note


def doubt_card(project, item, *, local):
    """一条口径存疑：状态、挂在哪条规则上、谁提的、内容与决定；没写回的带决定表单，本机另带“已写回”的关闭按钮。"""
    marks = [f'<span class="pill {DOUBT_PILLS[item["state"]]}">{escape(item["label"])}</span>',
             f'<span class="chip">{rule_link(project, item["rule"])}</span>' if item['rule'] else '<span class="chip">没有规则覆盖</span>']
    if item.get('rule_changed'):
        marks.append('<span class="chip" title="提出之后线上这条规则改过：决定与写回时对照现在的原文">提出之后线上原文改过</span>')
    decision = closed = form = ''
    if item['decision']:
        decision = (f'<p class="note-text"><strong>决定</strong>（{escape(item["decided_by"])}，{escape(item["decided_at"])}）：'
                    f'{escape(item["decision"])}</p>')
        if item['earlier_decisions']:
            past = ''.join(f'<p class="note-text muted">{escape(old["by"])}，{escape(old["at"])}：{escape(old["decision"])}</p>'
                           for old in reversed(item['earlier_decisions']))
            decision += f'<details><summary class="muted small">此前的决定（{len(item["earlier_decisions"])}，已被改写）</summary>{past}</details>'
    if item['state'] == 'closed':
        note = f'：{escape(item["closed_note"])}' if item['closed_note'] else ''
        closed = f'<p class="muted small">{escape(item["closed_by"])} 写回业务 SOP，{escape(item["closed_at"])}{note}</p>'
    else:
        fields = (f'<label class="field"><span>{"改决定" if item["decision"] else "决定"}</span><textarea name="decision" rows="3" required '
                  f'maxlength="4000" placeholder="维持现有口径并澄清，或口径改成什么">{escape(item["decision"] or "")}</textarea></label>'
                  f'{signer_line()}<div class="form-actions"><button class="primary" type="submit">提交决定</button>'
                  f'<span class="message" role="status"></span></div>')
        form = f'<form class="doubt-decide stack" data-doubt="{item["id"]}">{fields}</form>'
        if item['decision']:
            form = f'<details><summary class="muted small">改决定</summary>{form}</details>'
            if local:
                form += (f'<div class="note-actions"><button type="button" data-doubt-close="{item["id"]}" '
                         f'title="决定已经写进业务 SOP 之后关闭；写回由会话用 sop-board sop submit --settles 一并完成">已写回业务 SOP，关闭</button>'
                         f'<span class="message" role="status"></span></div>')
    return (f'<article class="note-card" id="doubt-{item["id"]}"><header><span class="mono">#{item["id"]}</span>'
            f'<strong>{escape(item["title"])}</strong>{"".join(marks)}</header>'
            f'<p class="note-text clamp">{escape(item["text"])}</p>'
            f'<p class="muted small">{escape(item["raised_by"])} {escape(item["raised_via"])}，{escape(item["raised_at"])}</p>'
            f'{decision}{closed}{form}</article>')


def doubt_form(rule=None):
    where = (f'<input type="hidden" name="rule" value="{escape(rule)}">' if rule else
             '<label class="field"><span>规则引用</span><input name="rule" maxlength="300" '
             'placeholder="&lt;SOP 文件&gt;.md#R&lt;n&gt;；没有规则覆盖这个业务点时不填"></label>')
    return f'''<form class="doubt-raise stack">
    {where}
    <label class="field"><span>一句话</span><input name="title" required maxlength="120" placeholder="存疑的点"></label>
    <label class="field"><span>说明</span><textarea name="text" rows="4" required maxlength="4000"
      placeholder="看到的现象、原来的预期，以及为什么与口径对不上或口径没写到"></textarea></label>
    {signer_line()}
    <div class="form-actions"><button class="primary" type="submit">提出口径存疑</button><span class="message" role="status"></span></div>
  </form>'''


def rule_detail(project, detail, *, local):
    """一条口径：线上原文、变更经过、别的分支正在改成什么、验证它的场景与结论、还没写回的存疑与提出表单。"""
    rule, ref = detail.get('rule'), detail['ref']
    parts = []
    if rule is None:
        parts.append(f'<h2>{escape(ref)}</h2><p class="muted">线上分支 {escape(detail["source"]["branch"])} 上还没有这条规则，下面是分支上正在新增的内容。</p>')
    else:
        cites = '、'.join(rule_link(project, item['ref'], item['ref'] + (' ' + item['title'] if item['title'] else '')) for item in rule['cites'])
        cited = '、'.join(rule_link(project, item['ref'], item['ref'] + ' ' + item['title']) for item in rule['cited_by'])
        parts.append(f'<h2>{escape(ref)}</h2><p class="muted small">所属 SOP：{escape(rule["sop_title"])}（{escape(rule["sop"])}）</p>'
                     f'<div class="markdown">{rule["html"]}</div>'
                     f'{f"<p class=small>引用的规则：{cites}</p>" if cites else ""}{f"<p class=small>被这些规则引用：{cited}</p>" if cited else ""}')
        changes = ''.join(
            f'<li>{escape(change["at"])} <strong>{escape(change["label"])}</strong> <span class="muted small">提交 {escape(change["commit"])}：'
            f'{escape(change["subject"])}</span>'
            + (f'<details><summary class="muted small">改之前的原文</summary><p class="note-text">{escape(change["before"])}</p></details>'
               if change['before'] else '') + '</li>' for change in detail['history'])
        parts.append(f'<h3>变更经过</h3><p class="muted small">合并进线上分支的时间，新到旧。</p><ul class="plain">{changes or "<li>没有读到提交历史</li>"}</ul>')
    changing = ''.join(
        f'<li>分支 <strong>{escape(change["branch"])}</strong>，{escape(change["by"] or "未署名")}（{escape(change["machine"])}），{escape(change["at"])}'
        f'<details><summary class="muted small">改成的内容</summary><p class="note-text">{escape(change["text"])}</p></details></li>'
        for change in detail['changing'])
    parts.append(f'<h3>别的分支正在改（还没合并进线上分支）</h3><ul class="plain">{changing or "<li class=muted>没有</li>"}</ul>')
    scenes = ''.join(
        f'<tr><td class="mono"><a href="/p/{quote(project)}?scope=all#{quote(item["id"], safe="")}">{escape(item["id"])}</a></td>'
        f'<td>{escape(item["title"])}</td><td>{escape(item["label"])}</td>'
        f'<td class="muted small">{escape(" · ".join(part for part in (item["branch"], item["environment"] and "环境 " + item["environment"], item["at"]) if part))}</td></tr>'
        for item in detail['scenarios'])
    parts.append('<h3>验证这条口径的场景</h3><p class="muted small">状态是线上这一版场景内容上最新的结论。</p>'
                 + (f'<div class="table-wrap inline"><table><thead><tr><th>场景</th><th>标题</th><th>状态</th><th>结论出处</th></tr></thead>'
                    f'<tbody>{scenes}</tbody></table></div>' if scenes else '<p class="muted">没有场景引用这条规则</p>'))
    if detail['unreadable']:
        files = '、'.join(f'{escape(item["file"])}（{escape(item["problem"])}）' for item in detail['unreadable'])
        parts.append(f'<p class="error-bar">线上有读不了的场景文件，里面的场景没有列出：{files}</p>')
    cards = ''.join(doubt_card(project, item, local=local) for item in detail['doubts'])
    parts.append(f'<h3>还没写回的口径存疑（{len(detail["doubts"])}）</h3><div class="note-list">{cards or "<p class=muted>没有</p>"}</div>'
                 f'<details><summary>对这条口径提出存疑</summary>{doubt_form(ref)}</details>')
    return f'<div class="card" id="rule-detail">{"".join(parts)}</div>'


def rules(project, *, catalog, results, query, detail, problem, doubts, counts, addresses, lan, local, operator=None):
    """线上口径页。目录视图：搜索与目录在前，口径存疑（待决定、待写回、已写回）在后；带 rule 时只看这一条口径和它的存疑。"""
    lead = ('线上代码所实现的业务规则，取自线上分支上的业务 SOP。核对疑似缺陷、整理新需求时以这里为准；'
            '口径没写到、有歧义或应当调整时提出口径存疑，由人决定，决定写回业务 SOP 后关闭。')
    home = f'/p/{quote(project)}/rules'
    blocks = []
    if catalog is not None:
        blocks.append(source_note(catalog['source']))
    if problem:
        blocks.append(f'<p class="error-bar">{escape(problem)}</p>')
    pending = counts['open'] + counts['decided']
    search = (f'<form class="search-row" method="get" action="{home}">'
              f'<input class="search" type="search" name="q" value="{escape(query)}" placeholder="搜索业务词，多个词用空格分开（如：额度 锁定）">'
              f'<button type="submit">搜索</button></form>')
    if detail is not None:
        # 一条口径：搜索留着，目录与全部存疑各给一个回去的链接。
        blocks.append(f'<div class="card">{search}<p class="small"><a href="{home}">← 口径目录</a>　'
                      f'<a href="{home}#doubts">全部口径存疑（{pending} 条还没写回）</a></p></div>')
        blocks.append(rule_detail(project, detail, local=local))
    else:
        if catalog is not None:
            if results is not None:
                if results['results']:
                    head = (f'没有整体相关的口径，下面 {len(results["results"])} 条只命中了部分字眼' if results['partial']
                            else f'找到 {results["matched"]} 条相关口径，按相关程度列出前 {len(results["results"])} 条')
                    head += '。已上线是线上分支上的原文，未上线是别的分支正在新增或改、还没合进线上分支的那一版'
                else:
                    head = '没有找到相关的口径，线上和别的分支上正在改的都没有：换成更短的业务词再找；仍然找不到，很可能没有规则覆盖这个业务点'
                present = f'<p class="muted small">口径里出现的字眼：{escape("、".join(results["present"]))}</p>' if results['partial'] and results['present'] else ''
                missing = f'<p class="muted small">口径里没有出现的字眼（线上和别的分支上都没有）：{escape("、".join(results["missing"]))}</p>' if results['missing'] else ''
                rows = ''.join(
                    f'<li><span class="pill {"shipped" if item["online"] else "draft"}">{escape(item["standing"])}</span> '
                    + f'{rule_link(project, item["ref"], item["title"])} <span class="muted small">{escape(item["sop_title"])}'
                    + ('' if item['online'] else f' · {escape(item["by"] or "未署名")}，{escape(item["at"])}') + '</span>'
                    + (f' <span class="pill warn">存疑 {item["doubts"]}</span>' if item['doubts'] else '')
                    + f'<p class="muted small">{escape(item["snippet"])}</p></li>' for item in results['results'])
                listing = f'<p>{head}　<a href="{home}">看目录</a></p>{present}{missing}<ul class="plain">{rows}</ul>'
            else:
                listing = ''.join(
                    f'<details{" open" if len(catalog["sops"]) == 1 else ""}><summary>{escape(sop["title"])} '
                    f'<span class="muted small">{escape(sop["name"])} · {len(sop["rules"])} 条</span></summary><ul class="plain">'
                    + ''.join(f'<li>{rule_link(project, rule["ref"], rule["title"])}'
                              + (f' <span class="pill warn">存疑 {rule["doubts"]}</span>' if rule['doubts'] else '') + '</li>' for rule in sop['rules'])
                    + '</ul></details>' for sop in catalog['sops'])
                if catalog['incoming']:
                    listing += ('<details><summary>线上还没有、分支上正在新增的规则 '
                                f'<span class="muted small">{len(catalog["incoming"])} 条</span></summary><ul class="plain">'
                                + ''.join(f'<li>{rule_link(project, item["ref"], item["title"])} <span class="muted small">'
                                          f'分支 {escape(item["branch"])}，{escape(item["by"] or "未署名")}</span></li>' for item in catalog['incoming'])
                                + '</ul></details>')
            waiting = (f'<p class="small"><a href="#doubts">口径存疑：{counts["open"]} 条等人决定，{counts["decided"]} 条已决定、等写回业务 SOP</a></p>'
                       if pending else '')
            blocks.append(f'<div class="card" id="catalog"><h2>线上口径（{catalog["total"]} 条规则）</h2>{search}{waiting}{listing}</div>')
        open_items = [item for item in doubts if item['state'] == 'open']
        decided = [item for item in doubts if item['state'] == 'decided']
        closed = [item for item in doubts if item['state'] == 'closed']
        cards = lambda items: ''.join(doubt_card(project, item, local=local) for item in items)   # noqa: E731
        how = ('决定须署名。已决定的写回业务 SOP 后关闭：开发者的会话用 sop-board sop submit --settles &lt;编号&gt;，常驻 Agent 经 MCP 的 settle_doubts 自动写回。'
               if local else '决定须署名。已决定的写回业务 SOP 后关闭：由开发者的会话或常驻 Agent 写回。')
        blocks.append(f"""<div class="card" id="doubts"><h2>口径存疑</h2>
  <p class="muted">{how}</p>
  <h3>待决定（{counts["open"]}）</h3><div class="note-list">{cards(open_items) or '<p class="muted">没有等人决定的存疑</p>'}</div>
  <h3>已决定，待写回（{counts["decided"]}）</h3><div class="note-list">{cards(decided) or '<p class="muted">没有</p>'}</div>
  {f'<details class="folded"><summary>已写回（{counts["closed"]}）</summary><div class="note-list">{cards(closed)}</div></details>' if closed else ''}
  <details{' open' if not doubts else ''}><summary>提出口径存疑</summary>{doubt_form()}</details></div>""")
        if addresses:
            listed = '、'.join(f'<span class="mono">{escape(address)}</span>' for address in addresses)
            connect = (f'把 MCP 服务地址 {listed} 加到自己的 agent 客户端，agent 就能查线上口径、提出口径存疑，并转达人在对话里明确说出的决定：</p>'
                       f'<ul class="plain small"><li>Claude Code：<span class="mono">claude mcp add --transport http flow-board {escape(addresses[0])}</span></li>'
                       f'<li>Codex：<span class="mono">codex mcp add flow-board --url {escape(addresses[0])}</span></li></ul><p class="muted small">'
                       '口径存疑只由人决定：agent 只转达人明确说出的决定，署名写做决定的人，不能替人决定。')
        else:
            connect = '看板带 --lan 启动后，团队成员的 agent 可以经 MCP 查线上口径、提出口径存疑、转达人的决定。' if not lan else ''
        if connect:
            blocks.append(f'<div class="card"><h2>给团队成员的 agent 接入</h2><p class="muted">{connect}</p></div>')
    body = f'<section class="page">{page_head("线上口径", lead)}{"".join(blocks)}</section>'
    return layout(project, '线上口径', body, local=local, active='/rules', page='rules', operator=operator)


def guide_text(text):
    from .sop_markdown import inline
    html = inline(text)[0]
    if text.startswith(('✓', '✗')):
        color = 'pass' if text[0] == '✓' else 'fail'
        return f'<b style="color:var(--{color})">{text[0]}</b>' + html[1:]
    return html


def guide_note(note, *, about=False):
    gap = note['gap'] or {}
    context = (gap.get('unit') or gap.get('clause') or '').split('\n')[0] if about else ''
    label = {'open': '还没处理', 'rejected': '没有照改：', 'adopted': '已处理：'}[note['status']]
    done = ' done' if note['status'] == 'adopted' else ''
    return (f'<div class="g-note{done}"><small>{escape(context)}</small>'
            f'{escape(note["author"])} · {escape(note["text"])}<br><span class="muted">{label}{escape(note["note"] or "")}</span></div>')


def feedback(unit, fresh=False):
    # 整份说明都没核对过时，顶部已经写明，不再逐行标。
    label = '' if fresh or unit.get('checked', True) else '<small class="g-warn">还没按现在的场景核对</small>'
    return label + ''.join(map(guide_note, unit.get('notes', [])))


def ask(at, label='有疑问'):
    return f'<button type="button" class="link" data-ask="{at}">{label}</button>'


def how(keys, at='', reason=''):
    data = escape(json.dumps(keys, ensure_ascii=False))
    label = '怎么验' if keys else '没有场景'
    return (f'<button class="link g-how" data-at="{at}" data-how="{data}" '
            f'data-reason="{escape(reason)}" aria-expanded="false">{label}</button>')


def guide_sections(doc):
    from itertools import groupby
    units = doc['units']
    fresh = not any(u['checked'] for u in units.values())
    points = ''.join(f'<li>{guide_text(p)}</li>' for p in doc['points'])
    yield (f'<section id="answer" class="g-card g-answer"><div><div class="g-lead">{guide_text(doc["lead"])}</div>'
           f'{feedback(units["0"], fresh)}</div>' + (f'<ol>{points}</ol>' if points else '') + '</section>')
    if doc['questions']:
        yield '<section id="decide" class="g-card g-decide"><header><b>?</b><h2>要你定的</h2></header><div class="g-body">'
        for q in doc['questions']:
            at = q['at']
            unit = units[at]
            yield f'<div class="g-q"><strong>{guide_text(q["title"])}</strong><p>{guide_text(q["current"])}</p>'
            if not any(n['status'] == 'open' and n['author'] != CHECKER for n in unit.get('notes', [])):
                yield '<div class="g-actions">'
                for option in q['options']:
                    text = escape(q['title'] + ' → ' + option)
                    yield f'<button data-at="{at}" data-option="{text}">{guide_text(option)}</button>'
                yield ask(at, '我来写') + '</div>'
            yield feedback(unit, fresh) + '</div>'
        yield '</div></section>'
    # 没验到的写在最后，显示在最前：不看完也要知道同意时有什么没验。
    for s in sorted(doc['sections'], key=lambda s: s['title'] != UNVERIFIED):
        at = s['at']
        if s['title'] == UNVERIFIED:
            yield (f'<section id="s{at}" class="g-card g-unverified"><header><b>!</b><h2>{UNVERIFIED}</h2>{ask(at)}</header>'
                   f'<div class="g-body">{feedback(units.get(at, s), fresh)}<ul>')
            for b in s['blocks']:
                yield (f'<li>{guide_text(b["cells"][0])}<span class="muted">{guide_text(b["reason"])}</span>'
                       f'{feedback(units[b["at"]], fresh)}</li>')
            yield '</ul></div></section>'
            continue
        yield (f'<section id="s{at}" class="g-card"><header><b>{at}</b><h2>{guide_text(s["title"])}</h2>'
               f'{ask(at)}</header><div class="g-body">{feedback(units.get(at, s), fresh)}')
        for (kind, heads), blocks in groupby(s['blocks'], lambda b: (b['kind'], b.get('headers'))):
            if heads:
                yield f'<table class="g-cols{len(heads)}"><thead><tr>'
                yield ''.join(f'<th>{guide_text(h)}</th>' for h in heads) + '<th></th></tr></thead><tbody>'
            if kind in ('bullet', 'number'):
                yield '<ol>' if kind == 'number' else '<ul>'
            for b in blocks:
                if kind == 'diagram':
                    yield f'<pre class="mermaid">{escape(b["text"])}</pre>'
                elif kind == 'intro':
                    yield f'<p>{guide_text(b["text"])}</p>'
                else:
                    action = how(b['scenes'], b['at'], b['reason'])
                    notes = feedback(units[b['at']], fresh)
                    if b['reason']:
                        notes = f'<small class="g-warn">没有场景 · {escape(b["reason"])}</small>' + notes
                    if heads:
                        cells = ''.join(f'<td data-h="{escape(h)}">{guide_text(v)}</td>' for h, v in zip(heads, b['cells']))
                        yield f'<tr>{cells}<td class="g-act">{action}</td></tr>'
                        if notes:
                            yield f'<tr class="g-extra"><td colspan="{len(heads)+1}">{notes}</td></tr>'
                    else:
                        tag = 'div' if kind == 'paragraph' else 'li'
                        yield f'<{tag}><div class="g-line"><span>{guide_text(b["text"])}</span>{action}</div>{notes}</{tag}>'
            if heads:
                yield '</tbody></table>'
            if kind in ('bullet', 'number'):
                yield '</ol>' if kind == 'number' else '</ul>'
        yield '</div></section>'


def guide_notes(title, notes):
    if notes:
        yield (f'<section class="g-card"><header><h2>{title}</h2></header><div class="g-body">'
               + ''.join(guide_note(n, about=True) for n in notes) + '</div></section>')


ICONS = {
    'check': '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    'say': '<path d="M5 5h14a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 16h-7l-4.5 3.5V16H5a1.5 1.5 0 0 1-1.5-1.5v-8A1.5 1.5 0 0 1 5 5z"/>',
    'alert': '<path d="M12 7v6M12 16.6v.4"/>',
    'go': '<path d="M9.5 6l6 6-6 6"/>',
}


def icon(name):
    return f'<svg class="r-icon" viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>'


def phrase(say):
    return (f'<div class="r-phrase"><span>{escape(say)}</span>'
            f'<button type="button" class="primary" data-copy="{escape(say)}">复制</button></div>')


def queue_row(title, text='', *, mark='', href='', end='', tag='div'):
    """一行一件事。标题里括号内的说明另起一行，免得长标题挤掉后面的内容。"""
    match = re.fullmatch(r'(.+?)（(.+)）', title)
    name, more = match.groups() if match else (title, '')
    body = ''.join(f'<small>{escape(x)}</small>' for x in (more, text) if x)
    link = f' href="{href}"' if href else ''
    return f'<{"a" if href else tag} class="r-row"{link}>{mark}<span class="r-name"><strong>{escape(name)}</strong>{body}</span>{end}</{"a" if href else tag}>'


def amount(value):
    return f'<span class="r-amount"><b>{value[0]}</b>{escape(value[1])}</span>'


def by_board(waiting):
    rest = [s for s in waiting if not s.get('say')]
    working = [s for s in rest if s['running'] or s['automatic']]
    stuck = [s for s in rest if s['status'] == 'stuck' and s not in working]
    return (('没有自动做成', stuck), ('AI 正在准备', working),
            ('还没开始', [s for s in rest if s not in working and s not in stuck]))


def review_hero(data, waiting, *, local):
    """没有说明要看时，标题写此刻最该知道的一件事，下面一句总先回答有没有要看的。"""
    stuck, working, idle = (len(items) for _, items in by_board(waiting))
    nothing = '这个分支没有要你看的'
    if len(waiting) > stuck + working + idle or data['notices']:
        kind, mark, title, text = '', icon('say'), '去对话里说一句，AI 就接着做', f'{nothing}，下面这些改好才轮到你。'
    elif stuck:
        kind, mark, title = ' bad', icon('alert'), f'有 {stuck} 份没有自动做成'
        text = f'{nothing}。' + ('看一下原因，处理好再点重试。' if local else '要在写场景的那台电脑上重试。')
    elif working:
        kind, mark, title, text = '', '<i class="r-spin"></i>', f'AI 正在准备 {working} 份说明', f'{nothing}，准备好会自己出现在这里。'
    elif idle:
        kind, mark, title = '', icon('go'), f'有 {idle} 份还没开始准备'
        text = f'{nothing}。' + ('点一下按钮，AI 就开始准备。' if local else '要在写场景的那台电脑上开始。')
    else:
        kind, mark, title, text = ' done', icon('check'), nothing, '有要看的时，「审阅」页签上会出现数字。'
    return f'<header class="r-hero"><span class="r-mark{kind}">{mark}</span><div><h1>{title}</h1><p>{text}</p></div></header>'


def queue(data, waiting, *, local, href):
    """按轮到谁分：要使用者开口的在前，看板自己在做的在后。"""
    spoken = {}
    for s in waiting:
        if s.get('say'):
            seen = s['action'] == '看说明' and s['guide']
            spoken.setdefault(s['say'], []).append(queue_row(s['title'], '点开看说明和批注' if seen else '',
                                                             href=href(s) if seen else '', end=amount(s['amount']) + (icon('go') if seen else '')))
    for n in data['notices']:
        spoken.setdefault(n['say'], []).append(queue_row(n['title'], n['text'], end=amount(n['amount'])))
    for say, rows in spoken.items():
        yield f'<section class="g-card r-say"><h2>在写场景的那个对话里说</h2>{phrase(say)}{"".join(rows)}</section>'
    for title, items in by_board(waiting):
        if not items:
            continue
        mark = {'没有自动做成': f'<span class="r-dot bad">{icon("alert")}</span>',
                'AI 正在准备': '<span class="r-dot"><i class="r-spin"></i></span>'}.get(title, '')
        yield f'<section class="g-card r-list"><h2>{title}</h2>'
        for s in items:
            end = f'<button type="button" data-check="{escape(s["sop"])}">{s["action"]}</button>' if local and s['action'] else ''
            yield queue_row(s['title'], s['status_text'], mark=mark, end=end)
        yield '</section>'


def seen_guides(done, href):
    if done:
        yield '<section class="g-card r-list"><h2>看过的</h2>'
        for s in done:
            a = s['approved']
            text = f"{a['count']} 条 · {a['by']} {local_time(a['at'])[5:16]} 同意" if a else ''
            yield queue_row(s['title'], text, href=href(s), end=icon('go'))
        yield '</section>'


def review(project, data, *, local, operator=None):
    ready = [s for s in data['sops'] if s['status'] == 'ready']
    done = [s for s in data['sops'] if s['status'] == 'approved']
    busy = any(s['running'] or s['automatic'] for s in data['sops'])
    item = next((s for s in data['sops'] if s['sop'] == data['selected'] and s['guide']
                 and (s['status'] in ('ready', 'approved') or s['action'] == '看说明')), ready[0] if ready else None)
    waiting = [s for s in data['sops'] if s['status'] not in ('ready', 'approved') and s is not item]
    # 正在看说明时不自动刷新，免得打断。
    config = dict(checkouts=data['checkouts'], checkout=data['checkout'], pending=len(ready), busy=busy and not item,
                  revision=data['revision'])
    message = '<div id="review-message" role="status"></div>'
    parts = ['<div class="review-page">']

    def href(s=None):
        return '?' + escape(urlencode(dict(**({'sop': s['sop']} if s else {}), checkout=data['checkout'])))

    rest = list(queue(data, waiting, local=local, href=href))
    seen = list(seen_guides([s for s in done if s is not item], href))
    warning = f'<p class="r-foot">{escape(data["online_warning"])}</p>' if data['online_warning'] else ''
    if not item:
        columns = ''.join(f'<div class="r-col">{"".join(x)}</div>' for x in (rest, seen) if x)
        parts.append(f'<div class="{"r-grid" if rest and seen else "r-single"}">'
                     f'{message}<div id="review-others"></div>{review_hero(data, waiting, local=local)}{columns}</div>')
        parts.append(warning)
    else:
        doc = item['guide']
        pending = item['pending']
        parts.append(message)
        config.update(sop=item['sop'], guide=doc['id'], scenes=item['scenes'], eligible=pending)
        if item not in ready:
            parts.append(f'<a class="r-back" href="{href()}">{icon("go")}返回审阅</a>')
        elif len(ready) > 1:
            parts.append('<nav class="g-tabs">' + ''.join(
                f'<a href="{href(s)}"{" aria-current=page" if s is item else ""}>{escape(s["title"])}</a>' for s in ready) + '</nav>')
        parts.append('<div class="g-wrap"><nav class="g-toc"><a href="#answer">结论</a>')
        if doc['questions']:
            parts.append('<a href="#decide">要你定的</a>')
        unverified = [s for s in doc['sections'] if s['title'] == UNVERIFIED]
        parts.extend(f'<a href="#s{s["at"]}">{UNVERIFIED}</a>' for s in unverified)
        parts.extend(f'<a href="#s{s["at"]}">{s["at"]}　{escape(s["title"])}</a>' for s in doc['sections'] if s not in unverified)
        parts.append('</nav><div class="g-main">')
        hint = (f'{len(pending)} 条新场景。看完没问题，点右下角「同意」；哪里不对，点那一节的「有疑问」。'
                if item in ready else item['status_text'])
        parts.append(f'<div><h1>{escape(item["title"])}</h1><div class="muted">{escape(hint)}</div></div>')
        if item.get('say'):
            parts.append('<section class="g-card r-say"><h2>写完批注，在写场景的那个对话里说</h2>' + phrase(item['say'])
                         + '<p>改好后，这份说明会重新出现在「审阅」里。</p></section>')
        parts.extend(guide_notes('你们提过的，已经处理', item['answered']))
        parts.extend(guide_sections(doc))
        parts.extend(guide_notes('核对的会话认为说明还漏了这些', item['omitted']))
        if rest or seen:
            parts.append(f'<details class="r-more"><summary>这个分支的其他 SOP</summary><div class="r-col">{"".join([*rest, *seen])}</div></details>')
        parts.append('<div id="review-others"></div>' + warning)
        if item in ready:
            parts.append(f'<div class="g-bar"><div>{signer_line()}'
                         f'<button class="primary" data-approve>同意这 {len(pending)} 条</button></div></div>')
        parts.append('</div></div>')
    parts.append('</div>')
    return layout(project, '审阅', ''.join(parts), local=local, operator=operator, active='/review', page='review',
                  data=config, scripts=('vendor/mermaid/mermaid.min.js',) if item else ())
