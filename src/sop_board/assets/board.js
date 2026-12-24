// Flow Board 页面脚本。
// - 顶栏署名：姓名在页面上填一次，存 localStorage，所有页面与场景共用，使用者主动修改才变。
// - 工作台：左栏 文件→节点→场景 树（展开状态按项目记在 localStorage；点击场景只切换右栏，不重建树、不动滚动位置），
//   场景只认编号：地址里的 # 后面是场景编号。有上线记录时左栏顶部出现“本迭代 / 全部”两段切换（缺省本迭代；从上线记录进入某次上线时多出“上线 #N ×”），选择放在地址的 scope 里；
//   上线遗留（已上线、现在不是通过、上线之后没有新结果）单列为“已上线”，不计入各状态。
//   右栏单栏，从上到下：标题与徽标、状态与原因、四要素、最新结果与证据、复测（通过 / 不通过 / 阻塞 / 需求变更，
//   缺陷链接与姓名都可不填）、本机按钮、历史。
// - 左栏（工作台与业务 SOP 共用）：“全部展开 / 全部收起”一键切换树中全部分组，结果同手动展开一样记住；
//   有筛选或搜索时只作用于当前显示的结果。左栏可隐藏，隐藏状态记在 localStorage，两页共用。
//   左栏右边缘的手柄可拖拽调宽（240px 到窗口宽度的 60%，双击恢复 360px），宽度记在 localStorage，两页共用、不分项目。
//   文件、节点与场景标题悬停显示全文。
// - 草稿审阅（工作台“草稿”筛选）：草稿场景详情依次为 文件 › 节点 路径、四要素、SOP 规则原文、检查清单、批注、「同意」；
//   草稿文件与节点行的「审阅」打开文件面板或节点面板。同意后自动打开同一文件中下一条待审场景。
// - 业务 SOP：左栏 文档→章节→问题 树，右栏显示所选一节；待确认问题按“答复”小节标出已答复 / 待答复。
(() => {
  const config = JSON.parse(document.getElementById('board-config').textContent);
  const NAME_KEY = 'sop-board-name';
  const TREE_KEY = `sop-board-tree:${config.project}:${config.page}`;
  const SIDEBAR_KEY = 'sop-board-sidebar-hidden';
  const WIDTH_KEY = 'sop-board-sidebar-width';
  const WIDTH_DEFAULT = 360;
  const WIDTH_MIN = 240;

  const el = (tag, attrs = {}, ...children) => {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === undefined || value === null || value === false) continue;
      if (key === 'class') node.className = value;
      else if (key === 'html') node.innerHTML = value;
      else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? '' : value);
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  };
  const $ = selector => document.querySelector(selector);

  const params = () => new URLSearchParams(location.search);
  const checkoutName = () => params().get('checkout') || '';
  const api = async (path, options = {}) => {
    const response = await fetch(path, {headers: {'Content-Type': 'application/json'}, ...options});
    const body = await response.json().catch(() => ({ok: false, problems: [{problem: `HTTP ${response.status}`}]}));
    if (!response.ok || body.ok === false) {
      const error = new Error((body.problems || []).map(p => p.problem).join('；') || `HTTP ${response.status}`);
      error.problems = body.problems || [];
      error.code = body.error_code;
      error.occupants = body.occupants || [];
      throw error;
    }
    return body;
  };
  // 问题的位置与内容：有行号写“第 N 行”，有字段写字段（如 test_cases.1.expected_results），与场景文件不合格的写法一致。
  const problemText = p => `${p.line ? '第 ' + p.line + ' 行 ' : ''}${p.field ? p.field + '：' : ''}${p.problem}`;
  // 工作台的筛选（分支、环境）与范围（scope）放在地址里，随请求一起带给接口。
  const FILTER_FIELDS = ['branch', 'environment', 'scope'];
  // 筛选说明：筛选后状态、计数与历史只用符合条件的结论。
  // 页面只用分支称呼代码版本；不在分支上时写“无分支”（与服务端 status.NO_BRANCH 一致）。
  const branchName = branch => branch || '（无分支）';
  const filterText = filters => [filters?.branch ? `分支 ${filters.branch}` : null,
    filters?.environment ? `环境 ${filters.environment}` : null].filter(Boolean).join('、');
  // 状态所取记录的分支、环境与时间。
  const whereText = item => [item.branch, item.environment ? `环境 ${item.environment}` : null, item.at || item.executed_at]
    .filter(Boolean).join(' · ');
  const query = (extra = {}) => {
    const search = new URLSearchParams({checkout: checkoutName(), ...extra});
    if (!checkoutName()) search.delete('checkout');
    for (const field of FILTER_FIELDS) if (params().get(field) && !search.has(field)) search.set(field, params().get(field));
    return search.toString();
  };
  const post = (path, body) => api(path, {method: 'POST', body: JSON.stringify(body)});

  // ---- 设置 ----
  // 一行一件事：管什么、现在是什么、改。人定的几项在这一行里改；验收入口、测试账号、造测试数据的办法与启动命令由会话维护，
  // 这里只看，给一句可以交给会话的话。保存仍按配置的一节提交：只换这一项，同一节的其他内容照原样带上；
  // 校验与占用由设置接口统一判断，这里只把结果写成人看得懂的话。

  const settings = {data: null, rows: new Map(), drawer: null, busy: false};
  const settingsPart = key => settings.data.sections[key].content;
  const homePath = path => String(path).replace(/^\/(?:Users|home)\/[^/]+(?=\/|$)/, '~');
  const lastName = path => String(path).split('/').filter(Boolean).pop() || String(path);
  const optional = value => value.trim() || undefined;
  const textInput = (value, attrs = {}) => el('input', {type: 'text', value: value ?? '', ...attrs});
  const numberInput = (value, attrs = {}) => el('input', {type: 'number', value: value ?? '', ...attrs});
  const choiceInput = (choices, value) => el('select', {}, choices.map(([v, label]) => el('option', {value: v, selected: v === (value ?? '')}, label)));
  // path 是这一格对应的配置字段：接口说哪个字段不合格，原因就写在哪一格下面。
  const settingsField = (label, input, hint, path) => el('label', {class: 'field', 'data-path': path}, el('span', {}, label), input,
    hint ? el('small', {}, hint) : null, el('small', {class: 'field-problems'}));
  const settingsFold = (title, ...children) => el('details', {class: 'settings-fold'}, el('summary', {}, title), ...children);
  const settingsFacts = pairs => el('dl', {class: 'settings-facts'}, pairs.filter(([, value]) => value).flatMap(([name, value]) => [el('dt', {}, name), el('dd', {}, value)]));
  const plainList = items => el('ul', {class: 'plain'}, items.map(item => el('li', {}, item)));

  const settingsSaid = el('p', {id: 'settings-said', role: 'status'});
  function settingsSay(text) {
    const box = settingsSaid, drawer = $('#settings-drawer');
    // 面板开着时在最上层，提示放进面板里才看得见。
    (drawer?.open ? drawer : $('#settings')).append(box);
    box.textContent = text;
    clearTimeout(settings.timer);
    settings.timer = setTimeout(() => { box.textContent = ''; }, 4000);
  }
  const copyText = (text, said = '已复制，粘贴给会话就行') => navigator.clipboard.writeText(text)
    .then(() => settingsSay(said), () => window.prompt('没能自动复制，请手动复制：', text));
  const SEND = '把这句话发给 Claude Code 或 Codex';
  const askSession = (sentence, lead = '要改就把这句话补完，发给 Claude Code 或 Codex') => el('div', {class: 'settings-ask'}, el('p', {}, el('span', {}, lead), `“${sentence}”`),
    el('button', {type: 'button', onclick: () => copyText(sentence)}, '复制这句话'));

  // 下拉挑选，最后一项可以自己填：列不出来的（如还没取到本机的分支）照样能写。
  function picker(choices, value, label, changed = () => {}) {
    const known = choices.some(([v]) => v === value);
    const list = el('select', {'aria-label': label}, choices.map(([v, text]) => el('option', {value: v, selected: v === value}, text)),
      el('option', {value: '', selected: !known}, '自己填…'));
    const own = textInput(known ? '' : value, {'aria-label': label, hidden: known});
    const typing = () => list.selectedIndex === choices.length;
    list.addEventListener('change', () => { own.hidden = !typing(); if (typing()) own.focus(); else changed(); });
    own.addEventListener('change', () => changed());
    return {host: el('div', {class: 'settings-pick'}, list, own), read: () => typing() ? own.value.trim() : list.value};
  }

  // ---- 占用：有没做完的工作或在跑的环境时，仓库和共享库改不了，点开就说清楚 ----

  const WORK_KINDS = {run: ['次验收', '做完'], distill: ['次沉淀测试', '做完'], merge: ['次合并用例', '做完'], author: ['份业务 SOP', '写完'], draft: ['份场景草稿', '写完']};
  function occupantsText(occupants) {
    const count = new Map();
    for (const item of occupants) {
      const [thing, done] = WORK_KINDS[item.work_kind] || ['项工作', '做完'], branch = `${branchName(item.branch)} 分支`;
      const said = item.kind === 'environment' ? `${branch}的环境正在运行` : item.kind === 'browser' ? `${branch}正在用账号 ${item.identity} 的浏览器`
        : item.kind === 'launch' ? `${branch}有会话正在跑` : null;
      const key = said || `${branch}|${thing}|${done}`;
      count.set(key, (count.get(key) || 0) + 1);
    }
    return [...count].map(([key, n]) => { const [branch, thing, done] = key.split('|'); return thing ? `${branch}有 ${n} ${thing}没${done}` : branch; }).join('，');
  }
  const settingsLock = (what, occupants) => el('div', {class: 'settings-lock'},
    el('p', {}, el('b', {}, `现在改不了${what}`), `${occupantsText(occupants)}。都结束后就能改。`),
    el('button', {type: 'button', onclick: () => copyText('把 Flow Board 里还没结束的工作和在跑的环境列给我看，我来挑要放弃或停掉哪些')}, '复制一句话让会话清理'));
  const lockedPart = (part, what) => {
    const occupants = settings.data.sections[part].occupants;
    return occupants.length ? settingsLock(what, occupants) : null;
  };

  // ---- 保存 ----

  // 表单：save 返回 [接口, 请求内容]，返回 null 表示没有要存的（原因已写在表单里）。
  function settingsForm(save, close, ...children) {
    const message = el('div', {class: 'settings-message', role: 'status'});
    const form = el('form', {class: 'settings-form', onsubmit: async event => {
      event.preventDefault();
      const request = save();
      if (request && await settingsSend(form, ...request)) close();
    }}, ...children, message, el('div', {class: 'form-actions'},
      // 按下时不抢走输入框的焦点：输入框失焦会让上面的内容重排，按钮从光标下移开，这一下就点空了。
      el('button', {type: 'submit', class: 'primary', onmousedown: event => event.preventDefault()}, '保存'),
      el('button', {type: 'button', onclick: () => close()}, '取消')));
    return form;
  }
  const savePart = (part, change) => {
    const content = structuredClone(settingsPart(part));
    change(content);
    return ['/api/settings/sections/' + part, {content}];
  };

  async function settingsSend(form, path, body, {quiet = false} = {}) {
    if (settings.busy) return null;
    const message = form.querySelector('.settings-message');
    form.querySelectorAll('.field-problems').forEach(node => node.replaceChildren());
    message.replaceChildren('正在处理…');
    settings.busy = true;
    const buttons = [...form.querySelectorAll('button')].filter(button => !button.disabled);
    buttons.forEach(button => { button.disabled = true; });
    try {
      const data = await post(path, {digest: settings.data.digest, ...body});
      message.replaceChildren();
      if (!quiet) { settings.data = data; settingsRefresh(); settingsSay(settingsProblems().length ? `已保存。还有 ${settingsProblems().length} 处要看，在页面最上面` : '已保存，马上生效'); }
      return data;
    } catch (error) {
      settingsFailed(form, message, error);
      return null;
    } finally {
      settings.busy = false;
      buttons.forEach(button => { button.disabled = false; });
    }
  }

  function settingsFailed(form, message, error) {
    if (error.code === 'settings-locked') return message.replaceChildren(settingsLock('', error.occupants));
    if (error.code === 'settings-stale') {
      return message.replaceChildren(el('p', {}, '这份配置刚被别处改过，这次没有保存。'),
        el('button', {type: 'button', onclick: async () => {
          try { await settingsLoad(); } catch (reason) { return message.replaceChildren(reason.message); }
          settingsRefresh();
          message.replaceChildren('已换成最新内容，你填的还在，核对后再保存。');
          settingsSay('已换成最新内容');
        }}, '载入最新内容'));
    }
    const rest = [];
    for (const problem of error.problems || []) {
      const spot = [...form.querySelectorAll('[data-path]')].filter(node => problem.field === node.dataset.path || problem.field?.startsWith(node.dataset.path + '.'))
        .sort((a, b) => b.dataset.path.length - a.dataset.path.length)[0];
      if (!spot) { rest.push(problem); continue; }
      spot.querySelector('.field-problems').append(problem.problem);
      const fold = spot.closest('.settings-fold');
      if (fold) fold.open = true;       // 问题写在收起来的格子里时看不见
    }
    const database = {'database-authentication': '用户名或密码不对。', 'database-unreachable': '连不上这个地址。'}[error.code];
    if (database) return message.replaceChildren(el('p', {class: 'field-problems'}, database), el('small', {}, rest.map(problem => problem.problem).join('；')));
    const lead = error.code === 'settings-invalid' ? '没有保存。' : '没有完成。';
    message.replaceChildren(el('p', {}, lead, rest.map(problem => `${settingsTitle(problem.field)}${problem.problem}`).join('；') || (error.problems?.length ? '' : error.message)));
  }

  // ---- 一个仓库里的分支、目录与内容 ----

  const lookAt = asked => api('/api/settings/repositories/look?' + new URLSearchParams(Object.entries(asked).filter(([, value]) => value)));
  const nearby = async () => (await api('/api/settings/repositories/nearby')).repositories.map(item => [item.path, `${item.name}（${homePath(item.path)}）`]);

  // 产品资料分两种：放在 Git 仓库里的，和写在 Notion 里的；各存各的。
  const sourcesForm = close => el('div', {class: 'settings-sources'},
    el('section', {class: 'settings-block'}, el('h3', {}, '放在 Git 仓库里的'), gitSources(close)),
    el('section', {class: 'settings-block'}, el('h3', {}, '写在 Notion 里的'), notionForm()));

  // Notion 只在这里接一次，两种接法选一种；哪条需求用哪几份文档，写业务 SOP 时把链接给会话。
  const notionWays = {
    token: ['用我的个人令牌', '你在 Notion 里能看的页面，它都能读，不用逐页共享。每个人填自己的。'],
    oauth: ['用团队的连接登录', '只能读登录时选中的页面。你对一个页面有完整权限才选得了它，只能看的选不了。']};
  function notionForm() {
    const host = el('div', {class: 'settings-block'}), away = (address, text) => el('a', {href: address, target: '_blank', rel: 'noopener'}, text);
    let way = settings.data.sections.notion.way || 'token';
    const draw = (said, tone = '') => {
      const section = settings.data.sections.notion, now = section.content.notion, defaults = section.defaults, mine = way === 'token', using = now && (section.way || way) === way;
      const at = key => 'notion.' + key, id = textInput(using ? now.client_id : '', {autocomplete: 'off'}), prd = textInput(now?.prd, {placeholder: defaults.prd}), back = textInput(using ? now.redirect_uri : '', {placeholder: defaults.redirect_uri});
      const secret = el('input', {type: 'password', autocomplete: 'new-password', placeholder: !using || !section.secret_saved ? '' : mine && section.expired ? '填新的令牌' : '已保存，不改就空着'});
      const state = el('div', {class: 'settings-found ' + (said ? tone : section.connected && section.workspace ? 'good' : section.expired ? 'bad' : ''), role: 'status'}, said || (section.connected && section.workspace
        ? [el('b', {}, `已连接工作区 ${section.workspace}`), section.by ? `，${section.way === 'token' ? '用的是' : '授权人'} ${section.by}${section.way === 'token' ? ' 的个人令牌' : ''}` : '', el('p', {}, '写业务 SOP 时把需求链接给 AI，它的 PRD 字段链接的方案会一起读。')]
        : section.expired ? section.way === 'token' ? '个人令牌失效了：到期、被删，或工作区不再允许使用。到 Notion 新建一个，填在下面。' : `工作区 ${section.workspace} 的授权已经失效，重新登录一次。`
        : section.connected ? '个人令牌已保存，还没问过 Notion 能不能用。点“保存并检查”。'
        : section.error || (now ? '还没有登录。' : '还没有连接。团队用 Notion 写需求时填，只要连接一次。')));
      const save = async login => {
        // 登录页要在点下去的这一刻打开，等接口回来再开会被浏览器拦下。
        const tab = login ? window.open('about:blank', '_blank') : null, typed = secret.value.trim();
        const got = await settingsSend(form, '/api/settings/notion', {way, login, ...(typed ? {secret: typed} : {}),
          connection: mine ? {prd: prd.value.trim()} : {client_id: id.value.trim(), prd: prd.value.trim(), redirect_uri: back.value.trim()}});
        if (!got) return tab?.close();
        if (!got.login) {
          tab?.close();
          return got.unfinished ? draw([el('b', {}, mine ? '已保存，但没能检查' : '没有连上'), el('p', {}, got.unfinished)], 'bad') : draw();
        }
        if (tab) { tab.opener = null; tab.location = got.login; }
        draw([el('b', {}, '等你在 Notion 登录'), el('p', {}, '选中需求库，再选中方案所在的页面：方案常常不在需求库里，要另外找到它选上。然后点允许。没有弹出登录页的话，', away(got.login, '打开 Notion 登录页'), '。')]);
        wait();
      };
      const steps = items => el('ol', {class: 'muted'}, items.map(item => el('li', {}, item)));
      const field = settingsField('需求页里放方案链接的字段叫什么', prd, `给 AI 一条需求，它会顺着这个字段找到方案一起读。不填就找叫 ${defaults.prd} 的字段，你们的叫别的名字才填`, at('prd'));
      const kept = '存在这台电脑的配置文件里，保存后页面不再显示';
      const source = settingsFold('令牌从哪来', steps([['打开 ', away('https://www.notion.so/developers/tokens', 'Notion 的个人令牌页'), '，点 New token'],
        '工作区选需求所在的那个，权限勾 Notion API，有效期最长 1 年', '建好马上复制，粘贴到上面。它只显示这一次']),
        el('p', {class: 'muted'}, '不让你新建时，找工作区管理员开，或改用团队的连接登录。'),
        el('p', {class: 'muted'}, '这个令牌能做你的账号能做的事，包括改页面。Flow Board 平时只读，你在对话里同意了原文，AI 才会改。不用了就到 Notion 的令牌页删掉它。'));
      source.open = !using || section.expired;
      const form = el('form', {class: 'settings-form', onsubmit: event => { event.preventDefault(); save(!mine); }}, state,
        el('div', {}, el('div', {class: 'segmented', role: 'radiogroup', 'aria-label': '怎么连接 Notion'}, Object.entries(notionWays).map(([key, [name]]) => el('button', {type: 'button', role: 'radio',
          'aria-checked': String(key === way), class: key === way ? 'active' : '', onclick: () => { if (key !== way) { way = key; draw(); } }}, name))),
          el('p', {class: 'muted'}, notionWays[way][1], now && !using ? ` 现在用的是另一种，换过来之后原来的${mine ? '连接和授权' : '令牌'}会从这台电脑上去掉。` : '')),
        ...(mine ? [el('div', {class: 'settings-grid'}, settingsField('个人令牌', secret, kept, at('token'))), source, settingsFold('一般不用填的选项', el('div', {class: 'settings-grid'}, field))]
          : [el('div', {class: 'settings-grid'}, settingsField('连接的 ID', id, null, at('client_id')), settingsField('连接的密钥', secret, kept, at('client_secret'))),
            settingsFold('ID 和密钥从哪来', el('p', {class: 'muted'}, '团队里已经有这样的连接时，找建它的人要这两样。没有就在 Notion 开发者门户建一个，普通成员就能建：'),
              steps(['登录方式选 OAuth，能装在需求所在的工作区', '内容权限开 Read、Update 和 Insert content', `重定向地址填 ${defaults.redirect_uri}`])),
            settingsFold('两个一般不用填的选项', el('div', {class: 'settings-grid'}, field,
              settingsField('登录完跳回哪个地址', back, '不填就用灰字这个。连接在 Notion 里登记的重定向地址和它不一样才填，要一字不差', at('redirect_uri'))))]),
        el('div', {class: 'settings-message', role: 'status'}),
        el('div', {class: 'form-actions'}, el('button', {type: 'submit', class: using && section.connected ? null : 'primary'}, mine ? '保存并检查' : using && (section.connected || section.expired) ? '重新登录' : '连接 Notion'),
          using && !mine ? el('button', {type: 'button', onclick: () => save(false)}, '只保存') : null,
          using ? el('button', {type: 'button', class: 'link danger', onclick: async () => {
            const left = mine ? '令牌在 Notion 那边还有效，不用了要到 Notion 的令牌页删掉。' : '';
            if (confirm('断开 Notion？引用了 Notion 文档的规则，之后只和已经取到的那一版比。' + left) && await settingsSend(form, '/api/settings/notion/disconnect', {})) draw();
          }}, '断开') : null));
      host.replaceChildren(form);
    };
    const wait = async () => {
      while (host.isConnected) {
        await new Promise(done => setTimeout(done, 1500));
        let got;
        try { got = await api('/api/settings/notion'); } catch { continue; }
        if (got.waiting) continue;
        try { await settingsLoad(); } catch { continue; }
        settingsRefresh();
        return got.error ? draw([el('b', {}, '没有连上'), el('p', {}, got.error)], 'bad') : draw();
      }
    };
    draw();
    if (settings.data.sections.notion.waiting) wait();
    return host;
  }

  function gitSources(close) {
    const now = {repo: '', branch: '', path: '', ...settingsPart('repositories').sources}, picks = {};
    const boxes = {repo: el('div', {class: 'field'}, '正在找这台电脑上的仓库…'), branch: el('div', {class: 'field'}), path: el('div', {class: 'field'})};
    const found = el('div', {class: 'settings-found', role: 'status'});
    const put = (key, label, control, hint) => {
      picks[key] = control;
      boxes[key].dataset.path = 'sources.' + key;
      boxes[key].replaceChildren(el('span', {}, label), control.host, el('small', {}, hint), el('small', {class: 'field-problems'}));
    };
    let asked = 0;
    const look = async () => {
      const turn = ++asked;
      const say = (tone, ...children) => { found.className = 'settings-found ' + tone; found.replaceChildren(...children); };
      if (!now.repo) { boxes.branch.replaceChildren(); boxes.path.replaceChildren(); return say('', '先选仓库。'); }
      say('', '正在看这个仓库…');
      let got;
      try { got = await lookAt(now); } catch (error) { if (turn === asked) say('bad', error.message); return; }
      if (turn !== asked) return;
      now.branch = got.branch;
      const branch = picker(got.branches.map(name => [name, name]), now.branch, '哪个分支', () => { now.branch = branch.read(); look(); });
      put('branch', '哪个分支', branch, '产品平时更新的那个分支');
      const path = picker([['', '整个仓库'], ...got.folders.map(folder => [folder.path, `${folder.path}（${folder.files} 个文件）`])], now.path, '哪个目录',
        () => { now.path = path.read(); look(); });
      put('path', '哪个目录', path, '选只放资料的那一层，无关的提示更少。这里列的是已经推送的目录');
      if (got.files === null) say('', now.branch ? `这台电脑上还没有 ${now.branch} 分支，保存时会去远端取一次，取不到会告诉你。` : '这个仓库还没有取到任何远端分支。');
      else if (!got.files) say('bad', now.path ? `${now.branch} 分支里没有 ${now.path} 目录，或者里面没有文件。` : '这个分支里没有文件。');
      else say('good', el('b', {}, `能读到 ${got.files} 个文件，最近更新 ${got.updated_at.slice(0, 16)}`), el('p', {}, got.names.join('、') + (got.more ? ` 等 ${got.names.length + got.more} 项` : '')));
    };
    nearby().catch(() => []).then(near => {
      const mine = Object.values(settingsPart('repositories').repos || {}).map(path => [path, `${lastName(path)}（已登记的代码仓库）`]);
      const repo = picker([...(now.repo ? [] : [['', '选一个仓库']]), ...near, ...mine], now.repo, '在哪个仓库', () => {
        // 换了仓库，原来的分支和目录都不算数；只换分支时目录留着。
        Object.assign(now, {repo: repo.read(), branch: '', path: ''});
        delete picks.branch;
        delete picks.path;
        look();
      });
      put('repo', '在哪个仓库', repo, '列出的是和代码仓库放在一起的仓库');
    });
    look();
    const form = settingsForm(() => {
      // 以格子里现在写的为准：自己填的内容还没离开输入框时，上面的 now 还是旧的。
      for (const [key, control] of Object.entries(picks)) now[key] = control.read();
      if (!now.repo) { found.className = 'settings-found bad'; found.replaceChildren('先选仓库。'); return null; }
      return savePart('repositories', content => { content.sources = {repo: now.repo, branch: now.branch, ...(now.path ? {path: now.path} : {})}; });
    }, close, el('div', {class: 'settings-grid'}, boxes.repo, boxes.branch, boxes.path), found);
    if (settingsPart('repositories').sources) {
      form.querySelector('.form-actions').append(el('button', {type: 'button', class: 'link danger', onclick: async () => {
        if (confirm('清空后，资料或规则单方面改了不再提示。继续？') && await settingsSend(form, ...savePart('repositories', content => { delete content.sources; }))) close();
      }}, '不用了，清空'));
    }
    return form;
  }

  function onlineForm(close) {
    const {repos = {}, scenarios} = settingsPart('repositories');
    const now = scenarios.online_branch || '';
    const box = el('div', {class: 'field', 'data-path': 'scenarios.online_branch'}, '正在看有哪些分支…');
    let branch = {read: () => now};
    lookAt({repo: repos[scenarios.repo]}).then(got => got.branches, () => []).then(names => {
      branch = picker([['', '不设，不看线上口径'], ...names.map(name => [name, name])], now, '哪个分支');
      box.replaceChildren(el('span', {}, '哪个分支'), branch.host, el('small', {}, '线上代码所在的分支，一般是 main'), el('small', {class: 'field-problems'}));
    });
    return settingsForm(() => savePart('repositories', content => {
      if (branch.read()) content.scenarios.online_branch = branch.read(); else delete content.scenarios.online_branch;
    }), close, el('div', {class: 'settings-grid'}, box));
  }

  function scenesForm(close) {
    const lock = lockedPart('repositories', '存放位置');
    if (lock) return lock;
    const {repos = {}, scenarios = {}} = settingsPart('repositories');
    const repo = choiceInput(Object.keys(repos).map(alias => [alias, alias]), scenarios.repo), box = el('div', {class: 'field', 'data-path': 'scenarios.path'});
    let path = {read: () => scenarios.path || 'docs/sop'};
    const list = async () => {
      const now = path.read(), folders = await lookAt({repo: repos[repo.value], worktree: 1}).then(got => got.folders, () => []);
      path = picker(folders.map(folder => [folder.path, `${folder.path}（${folder.files} 个文件）`]), now, '哪个目录');
      box.replaceChildren(el('span', {}, '哪个目录'), path.host, el('small', {}, '还没有这个目录时选“自己填”，会话写第一份业务 SOP 时建'), el('small', {class: 'field-problems'}));
    };
    repo.addEventListener('change', list);
    list();
    return settingsForm(() => savePart('repositories', content => { content.scenarios = {...content.scenarios, repo: repo.value, path: path.read()}; }), close,
      el('div', {class: 'settings-grid'}, settingsField('哪个仓库', repo, null, 'scenarios.repo'), box));
  }

  function reposView(host) {
    const lock = lockedPart('repositories', '仓库');
    const {repos = {}, identities = {}, scenarios = {}, snapshot_exclude: skipped = {}} = settingsPart('repositories');
    const message = el('div', {class: 'settings-message', role: 'status'});
    const change = apply => settingsSend(host, ...savePart('repositories', apply));
    host.append(...[lock, el('ul', {class: 'settings-list'}, Object.entries(repos).map(([alias, path]) => {
      const problems = settings.data.sections.repositories.problems.filter(p => p.field === 'repos.' + alias || p.field === 'identities.' + alias);
      return el('li', {}, el('div', {class: 'settings-main'}, el('b', {}, alias), el('small', {}, homePath(path) + (identities[alias] ? ` · ${identities[alias]}` : '')),
        problems.map(p => el('small', {class: 'field-problems'}, plainProblem(p)))),
      !lock && problems.some(p => p.field.startsWith('identities.')) ? el('button', {type: 'button', onclick: () => {
        if (confirm(`仓库 ${alias} 的远端地址变了。确认它还是同一个仓库，按现在的地址重新登记？`)) settingsSend(host, '/api/settings/repositories/reregister', {alias});
      }}, '按现在的地址重新登记') : null,
      alias === scenarios.repo ? el('span', {class: 'chip'}, '业务规则和场景存在这里，不能移除') : lock ? null : el('button', {type: 'button', class: 'link danger', onclick: () => {
        if (confirm(`从这个产品里移除仓库 ${alias}？磁盘上的代码不动。`)) change(content => { for (const part of ['repos', 'identities', 'snapshot_exclude']) delete content[part]?.[alias]; });
      }}, '移除'));
    })), message].filter(Boolean));
    const pairs = Object.entries(skipped).flatMap(([alias, paths]) => paths.map(path => [alias, path]));
    if (!lock) {
      const add = el('form', {class: 'settings-add'}, '正在找这台电脑上的仓库…');
      host.append(el('h3', {}, '添加仓库'), add);
      nearby().catch(() => []).then(near => {
        const repo = picker([['', '选一个仓库'], ...near], '', '添加哪个仓库');
        add.replaceChildren(repo.host, el('button', {type: 'submit'}, '添加'));
        add.onsubmit = event => {
          event.preventDefault();
          if (repo.read()) change(content => { content.repos = [...Object.entries(content.repos || {}).map(([alias, path]) => ({alias, path})), {path: repo.read()}]; });
        };
      });
    }
    const alias = choiceInput(Object.keys(repos).map(name => [name, name])), path = textInput('', {placeholder: 'docs/notes/', 'aria-label': '目录'});
    const editSkipped = edit => change(content => {
      const next = structuredClone(content.snapshot_exclude || {});
      edit(next);
      for (const key of Object.keys(next)) if (!next[key].length) delete next[key];
      if (Object.keys(next).length) content.snapshot_exclude = next; else delete content.snapshot_exclude;
    });
    host.append(settingsFold(`哪些目录改了不用重启环境（${pairs.length}）`, el('p', {class: 'muted'}, '代码一改，下次验收前看板会重启本机环境。只放文档、不影响运行的目录可以写在这里。'),
      el('ul', {class: 'settings-list'}, pairs.map(([name, skip]) => el('li', {}, el('div', {class: 'settings-main'}, `${name} 的 ${skip}`),
        lock ? null : el('button', {type: 'button', class: 'link danger', onclick: () => editSkipped(next => { next[name] = next[name].filter(item => item !== skip); })}, '移除')))),
      lock ? null : el('form', {class: 'settings-add', onsubmit: event => {
        event.preventDefault();
        if (path.value.trim()) editSkipped(next => { next[alias.value] = [...(next[alias.value] || []), path.value.trim()]; });
      }}, alias, path, el('button', {type: 'submit'}, '添加'))));
  }

  // ---- 验收环境：本机环境的启动命令由会话维护；已经部署好的环境在这里填地址 ----

  const addressNames = () => {
    const names = new Map();
    for (const [name, entry] of Object.entries(settingsPart('verification').entries || {})) {
      if (entry?.address_env) names.set(entry.address_env, [...(names.get(entry.address_env) || []), name]);
    }
    return names;
  };

  function environmentForm(name, close) {
    const now = settingsPart('environment').environments?.[name] || {};
    const title = textInput(name, {placeholder: '如 test', maxlength: 32}), about = textInput(now.about, {maxlength: 200});
    const at = key => name ? `environments.${name}${key}` : null;
    // 网页和接口的地址须是网址，由浏览器当场检查；命令行等入口的地址写什么由入口自己定。
    const isUrl = entries => entries.every(entry => ['web', 'http'].includes(settingsPart('verification').entries[entry].surface));
    const addresses = [...addressNames()].map(([variable, entries]) => [variable, textInput(now.addresses?.[variable], isUrl(entries) ? {type: 'url', placeholder: 'https://'} : {}), entries]);
    const credentials = [...new Set(settings.data.credentials.map(item => item.name))].map(variable => [variable, textInput(now.credentials?.[variable], {placeholder: variable})]);
    const filled = pairs => Object.fromEntries(pairs.map(([variable, input]) => [variable, input.value.trim()]).filter(([, value]) => value));
    const form = settingsForm(() => {
      const key = name || title.value.trim();
      const message = form.querySelector('.settings-message');
      if (!key) { message.replaceChildren(el('p', {}, '给环境起个名字。')); return null; }
      if (!name && settingsPart('environment').environments?.[key]) { message.replaceChildren(el('p', {}, `已经有叫“${key}”的环境了。`)); return null; }
      return savePart('environment', content => {
        const next = {...now, about: optional(about.value), addresses: filled(addresses), credentials: filled(credentials)};
        if (!next.about) delete next.about;
        if (!Object.keys(next.credentials).length) delete next.credentials;
        content.environments = {...content.environments, [key]: next};
      });
    }, close, el('div', {class: 'settings-grid'}, name ? null : settingsField('环境叫什么', title), settingsField('一句话说明', about, null, at('.about')),
      addresses.map(([variable, input, entries]) => settingsField(`${entries.join('、')} 的访问地址`, input, variable, at('.addresses.' + variable)))),
    credentials.length ? settingsFold('这个环境的账号密码和本机不一样时', el('p', {class: 'muted'}, '写这个环境的密码放在哪个环境变量里，不写就和本机用同一个。只写变量名，不写密码。'),
      el('div', {class: 'settings-grid'}, credentials.map(([variable, input]) => settingsField(variable, input, null, at('.credentials.' + variable))))) : null);
    return form;
  }

  function environmentsView(host) {
    const environments = Object.entries(settingsPart('environment').environments || {});
    const names = addressNames();
    host.append(el('div', {class: 'settings-message', role: 'status'}));
    for (const [name, environment] of environments) {
      const adapter = environment.adapter, services = Object.entries(adapter?.services || {});
      const box = el('section', {class: 'settings-block'}, el('h3', {}, name),
        el('p', {class: 'muted'}, [environment.about, adapter ? `看板启动和停止它，最多等 ${Math.ceil((adapter.ready_timeout || 180) / 60)} 分钟。` : '看板只用下面的地址，不启停它。'].filter(Boolean).join('。')));
      if (adapter) {
        box.append(...[services.length ? el('ul', {class: 'settings-list'}, services.map(([service, item]) => el('li', {}, el('div', {class: 'settings-main'}, el('b', {}, item.about), el('small', {}, service)),
          item.stoppable ? el('span', {class: 'chip'}, '验收时可以停掉') : null))) : null,
        settingsFold('启动命令和端口', settingsFacts([['启动', adapter.env?.join(' ')], ['给分支建目录', adapter.worktree?.join(' ')], ['清理分支目录', adapter.cleanup?.join(' ')],
          ['端口', adapter.ports?.join('、')], ['别的分支同时跑', adapter.port_step ? `每多一个分支，端口加 ${adapter.port_step}` : null]]), askSession(`把 Flow Board 里“${name}”环境的启动方式改成……`))].filter(Boolean));
      } else {
        const edit = el('div');
        box.append(settingsFacts([...Object.entries(environment.addresses || {}).map(([variable, address]) => [names.get(variable)?.join('、') || variable, address]),
          ...Object.entries(environment.credentials || {}).map(([variable, from]) => [variable, `取自环境变量 ${from}`])]),
        el('div', {class: 'form-actions'}, el('button', {type: 'button', onclick: () => edit.replaceChildren(environmentForm(name, () => edit.replaceChildren()))}, '改'),
          el('button', {type: 'button', class: 'link danger', onclick: () => {
            if (confirm(`删除环境“${name}”？已经登记的结果不受影响。`)) settingsSend(host, ...savePart('environment', content => { delete content.environments[name]; }));
          }}, '删除')), edit);
      }
      host.append(box);
    }
    if (!environments.length) return host.append(askSession('给这个产品的 Flow Board 配好本机环境和验收入口', SEND));
    const add = el('div');
    host.append(el('section', {class: 'settings-block'}, el('h3', {}, '再加一个环境'), el('p', {class: 'muted'}, '已经部署好的环境，比如测试环境，只要给出访问地址。'), add));
    if (names.size) add.append(el('button', {type: 'button', onclick: () => add.replaceChildren(environmentForm('', () => settingsRefresh()))}, '添加环境'));
    else add.append(el('p', {}, '现在的验收入口没有写明地址从哪取，加不了别的环境，要先让会话改。'), askSession('让 Flow Board 的验收入口按环境取访问地址，再加一个测试环境，地址是……', '把这句话补完，发给 Claude Code 或 Codex'));
  }

  // ---- 只看的几项 ----

  const SURFACES = {web: '网页', http: '接口', cli: '命令行', agent: '会话'};
  const surfaceName = entry => SURFACES[entry.surface] || entry.surface || '没写类型';
  const settingsEntries = () => Object.entries(settingsPart('verification').entries || {}).filter(([, entry]) => entry && typeof entry === 'object');
  const settingsAccounts = () => settingsEntries().flatMap(([entry, item]) => (Array.isArray(item.identities) ? item.identities : []).map(identity => ({...identity, entry})));
  const lines = value => Array.isArray(value) ? value.join('；') : value;
  // 可以展开的一行：标题、一句说明、右边的标签，点开看全部。
  const openRow = (title, note, side, ...children) => el('li', {class: 'open'}, el('details', {}, el('summary', {}, el('div', {class: 'settings-main'}, el('b', {}, title), el('small', {}, note)), ...side), ...children));

  function entriesView(host) {
    const uses = name => settings.data.references[name]?.count || 0;
    const entries = settingsEntries().sort((a, b) => uses(b[0]) - uses(a[0]));
    host.append(askSession(entries.length ? '给 Flow Board 加一个验收入口，从……进去，用来测……' : '给这个产品的 Flow Board 写好验收入口', entries.length ? '要加就把这句话补完，发给 Claude Code 或 Codex' : SEND),
      el('ul', {class: 'settings-list'}, entries.map(([name, entry]) => openRow(name, entry.operate, [el('span', {class: 'chip'}, surfaceName(entry)),
        el('span', {class: 'settings-count'}, uses(name) ? `${uses(name)} 条场景在用` : '还没有场景用')],
      settingsFacts([['怎么操作', entry.operate], ['看哪里', lines(entry.observe)], ['留什么证据', lines(entry.evidence)], ['不能影响什么', entry.isolation],
        ['地址取自', entry.address_env], ['怎么探测能不能用', entry.probe?.join(' ')], ['密码取自', entry.credential_env?.join('、')], ['浏览器资料', entry.profile]]), askSession(`把 Flow Board 的验收入口 ${name} 改成……`)))));
  }

  const CODES = {mailbox: '取自测试邮箱', backend: '取自测试后台', manual: '由人处理'};
  function accountsView(host) {
    const accounts = settingsAccounts(), list = el('ul', {class: 'settings-list'});
    const show = word => list.replaceChildren(...accounts.filter(item => !word || `${item.id} ${item.label}`.toLowerCase().includes(word)).map(item => openRow(item.id, item.label,
      [el('span', {class: 'chip' + (item.real ? ' warn' : '')}, item.real ? '你来登录' : 'AI 自己登录')],
      settingsFacts([['说明', item.label], ['从哪个入口用', item.entry], ['浏览器资料', item.profile], ['密码取自', item.account_env], ['验证码', CODES[item.code]],
        ['用多少次为止', item.limits && [['logins_per_day', '每天登录'], ['codes_per_hour', '每小时取验证码'], ['codes_per_day', '每天取验证码']]
          .filter(([key]) => item.limits[key]).map(([key, name]) => `${name} ${item.limits[key]} 次`).join('，')]]))));
    show('');
    const variables = new Map(settings.data.credentials.map(item => [item.name, item.present]));
    host.append(...[accounts.length > 8 ? el('input', {type: 'search', class: 'search', placeholder: '找账号', oninput: event => show(event.target.value.trim().toLowerCase())}) : null,
      askSession('给 Flow Board 加一个测试账号，邮箱是……，用来测……', '要加就把这句话补完，发给 Claude Code 或 Codex'), list,
      el('section', {class: 'settings-block'}, el('h3', {}, '密码变量'), el('p', {class: 'muted'}, variables.size ? '密码只放在启动看板的环境变量里，这里只看有没有，不显示内容。' : '没有声明密码变量。'),
        variables.size ? el('ul', {class: 'settings-list'}, [...variables].map(([name, present]) => el('li', {}, el('div', {class: 'settings-main mono'}, name),
          el('span', {class: 'chip' + (present ? '' : ' warn')}, present ? '已设置' : '没有设置')))) : null)].filter(Boolean));
  }

  function fixturesView(host) {
    const fixtures = settingsPart('fixtures').fixtures || {}, recipes = fixtures.recipes || [];
    const groupOf = recipe => recipe.name.split('-')[0];
    const groups = new Map();
    for (const recipe of recipes) groups.set(groupOf(recipe), (groups.get(groupOf(recipe)) || 0) + 1);
    const only = item => item.environments ? item.environments.join('、') : '本机';
    const chips = el('div', {class: 'settings-chips'}), list = el('ul', {class: 'settings-list'});
    let word = '', group = '';
    const show = () => {
      chips.replaceChildren(...[['', recipes.length], ...[...groups].sort((a, b) => b[1] - a[1])].map(([name, count]) => el('button', {type: 'button', class: name === group ? 'active' : null,
        'aria-pressed': String(name === group), onclick: () => { group = name; show(); }}, name || '全部', el('span', {class: 'count'}, count))));
      const shown = recipes.filter(recipe => (!group || groupOf(recipe) === group) && (!word || `${recipe.name} ${recipe.title}`.toLowerCase().includes(word)));
      list.replaceChildren(...(shown.length ? shown.map(recipe => openRow(recipe.title.split('（')[0], recipe.name, [],
        settingsFacts([['说明', recipe.title], ...Object.entries(recipe.params || {}), ['会建出什么', lines(recipe.creates)], ['命令', recipe.run?.join(' ')], ['核对命令', recipe.check?.join(' ')], ['能用在', only(recipe)]]),
        askSession(`把 Flow Board 造测试数据的办法 ${recipe.name} 改成……`))) : [el('li', {class: 'muted'}, '没有找到')]));
    };
    show();
    const count = items => items?.length || 0;
    host.append(...[recipes.length > 8 ? el('input', {type: 'search', class: 'search', placeholder: '搜说明或名称', oninput: event => { word = event.target.value.trim().toLowerCase(); show(); }}) : null,
      groups.size > 1 && recipes.length > 8 ? chips : null, recipes.length ? askSession('给 Flow Board 加一个造测试数据的办法，用来造……', '要加就把这句话补完，发给 Claude Code 或 Codex') : null, recipes.length ? list : askSession('给这个产品的 Flow Board 写几个造测试数据的办法', SEND),
      count(fixtures.scope) ? settingsFold(`AI 造数据时只能动这些（${count(fixtures.scope)}）`, plainList(fixtures.scope)) : null,
      count(fixtures.real_only) ? settingsFold(`必须真实产生、不能造的（${count(fixtures.real_only)}）`, plainList(fixtures.real_only)) : null,
      count(fixtures.state) ? settingsFold(`每次验收前先查一遍的数据（${count(fixtures.state)}）`, el('ul', {class: 'settings-list'}, fixtures.state.map(item => openRow(item.title, item.name, [],
        settingsFacts([['命令', item.run?.join(' ')], ['最多等', item.timeout ? `${item.timeout} 秒` : null], ['只在用到这些入口时', lines(item.entries)], ['只在用到这些场景文件时', lines(item.files)], ['能用在', only(item)]]))))) : null].filter(Boolean));
  }

  // ---- 谁来执行 ----

  const RUNNERS = {codex: 'Codex', claude: 'Claude Code'}, EFFORTS = {low: '低', medium: '中', high: '高', xhigh: '很高', max: '最高'};
  // 没有单独写的沿用 default，再没有就是 Codex（与启动器一致）。
  const agentOf = kind => { const agents = settingsPart('agents').agents || {}; return agents[kind] || agents.default || {runner: 'codex'}; };
  const agentText = agent => [RUNNERS[agent.runner] || agent.runner, agent.model, agent.effort ? `推理强度${EFFORTS[agent.effort] || agent.effort}` : null].filter(Boolean).join(' · ');

  function runnerForm(close) {
    const parts = [['run', '验收场景'], ['distill', '把通过的场景写成测试']].map(([kind, title]) => {
      const now = agentOf(kind), at = key => `agents.${kind}.${key}`;
      const runner = choiceInput(Object.entries(RUNNERS), now.runner), model = textInput(now.model, {placeholder: '不填就用它自己的默认'});
      const effort = choiceInput([['', '用它自己的默认'], ...Object.entries(EFFORTS)], now.effort);
      runner.addEventListener('change', () => { model.value = ''; effort.value = ''; });
      // 换了 AI，原来的附加参数不通用，不带过去。
      const read = () => Object.fromEntries(Object.entries({runner: runner.value, model: optional(model.value), effort: effort.value || undefined,
        args: runner.value === now.runner ? now.args : undefined}).filter(([, value]) => value !== undefined));
      const same = next => ['runner', 'model', 'effort'].every(key => next[key] === now[key]);
      return {kind, read, same, host: el('fieldset', {}, el('legend', {}, title), el('div', {class: 'settings-grid'}, settingsField('用哪个 AI', runner, null, at('runner')),
        settingsField('模型', model, null, at('model')), settingsField('推理强度', effort, null, at('effort'))), now.args?.length ? el('small', {class: 'muted'}, `附加参数：${now.args.join(' ')}`) : null)};
    });
    return settingsForm(() => savePart('agents', content => {
      for (const part of parts) { const next = part.read(); if (!part.same(next)) content.agents = {...content.agents, [part.kind]: next}; }
    }), close, ...parts.map(part => part.host));
  }

  // ---- 共享记录库 ----

  function sharedForm(close) {
    const section = settings.data.sections.shared, bound = section.product, now = section.content.shared_database;
    const lock = lockedPart('shared', '共享库');
    if (lock) return lock;
    const at = key => 'shared_database.' + key;
    const inputs = {host: textInput(now?.host), port: numberInput(now?.port, {placeholder: '5432'}), dbname: textInput(now?.dbname), user: textInput(now?.user)};
    const password = el('input', {type: 'password', autocomplete: 'new-password', placeholder: section.password_saved ? '已保存，不改就空着' : '不填就用这台电脑的密码文件'});
    const clear = el('input', {type: 'checkbox'});
    password.addEventListener('input', () => { if (password.value) clear.checked = false; });
    clear.addEventListener('change', () => { if (clear.checked) password.value = ''; });
    const candidate = () => ({connection: Object.fromEntries(Object.entries(inputs).map(([key, input]) => [key, key === 'port' ? (input.value ? Number(input.value) : undefined) : input.value.trim()])
      .filter(([, value]) => value !== undefined)), ...(password.value ? {password: password.value} : {}), ...(clear.checked ? {clear_password: true} : {})});
    const choices = el('div', {class: 'settings-products'});
    const connect = async (label, body) => {
      if (confirm(`${label}？这台电脑上已有的结果不会带进共享库。`) && await settingsSend(form, '/api/settings/shared/connect', {...candidate(), ...body})) close();
    };
    const test = async () => {
      choices.replaceChildren();
      const got = await settingsSend(form, '/api/settings/shared/test', candidate(), {quiet: true});
      if (!got) return;
      const name = textInput(config.project, {'aria-label': '新产品名称'});
      choices.replaceChildren(el('div', {}, el('h3', {}, got.products.length ? '连上了，选这个项目对应的产品' : '连上了，库里还没有产品'),
        el('ul', {class: 'settings-list'}, got.products.map(product => el('li', {}, el('div', {class: 'settings-main'}, el('b', {}, product.name),
          el('small', {}, `${product.created_by} 创建，${product.scenarios_with_results} 条场景有结果，${product.latest_write ? '最近写入 ' + product.latest_write.slice(0, 16) : '还没有写入'}`), el('small', {}, product.hint)),
        product.id === bound?.id ? el('span', {class: 'chip'}, '现在用的') : el('button', {type: 'button', onclick: () => connect('加入产品 ' + product.name, {action: 'join', product_id: product.id})}, '加入')))),
        got.notes.map(note => el('p', {class: 'muted'}, note)), got.unregistered_aliases.length ? el('p', {class: 'muted'}, '沉淀的测试用到了这台电脑没登记的仓库：' + got.unregistered_aliases.join('、')) : null,
        el('div', {class: 'settings-add'}, name, el('button', {type: 'button', onclick: () => connect('新建产品 ' + name.value.trim(), {action: 'new', name: name.value.trim()})}, '新建一个产品'))));
    };
    const form = el('form', {class: 'settings-form', onsubmit: event => { event.preventDefault(); test(); }},
      el('div', {class: 'settings-grid', oninput: () => choices.replaceChildren()}, settingsField('地址', inputs.host, null, at('host')), settingsField('端口', inputs.port, null, at('port')), settingsField('库名', inputs.dbname, null, at('dbname')),
        settingsField('用户名', inputs.user, null, at('user')), settingsField('密码', password, '存在这台电脑的配置文件里，保存后页面不再显示', at('password'))),
      section.password_saved ? el('label', {class: 'check'}, clear, '删掉已保存的密码，改用这台电脑的密码文件') : null,
      el('div', {class: 'settings-message', role: 'status'}),
      el('div', {class: 'form-actions'}, el('button', {type: 'submit', class: bound ? null : 'primary'}, '测试连接'),
        bound ? el('button', {type: 'button', class: 'primary', onclick: () => connect('保存连接', {action: 'keep'})}, '保存') : null, el('button', {type: 'button', onclick: () => close()}, '取消'),
        now || bound ? el('button', {type: 'button', class: 'link danger', onclick: async () => {
          if (confirm('断开共享库？\n共享库里的记录不删，只是这台电脑不再显示；\n接入之前留在这台电脑的结果会重新出现；\n别人的电脑读不到留在这台电脑的证据；\n之后可以重新接入。') && await settingsSend(form, '/api/settings/shared/disconnect', {})) close();
        }}, '断开') : null), choices);
    return form;
  }

  function localForm(key, label, close) {
    const input = textInput(settingsPart('local')[key], {maxlength: 64});
    return settingsForm(() => { const {operator, machine} = settingsPart('local'); return ['/api/settings/local', {operator: operator || '', machine, [key]: input.value}]; }, close,
      el('div', {class: 'settings-grid'}, settingsField(label, input, null, key)));
  }

  // ---- 每一行 ----
  // now 返回现在的内容，空值表示没有，页面写 missing；form 在这一行里改，view 打开右侧面板（edit 表示面板里能改），copy 是点一下就复制的内容；quiet 的空着也正常，不醒目提示。

  const settingsItems = {
    sources: {title: '产品资料', why: '产品的需求、原型放在哪，Git 仓库和 Notion 都行。填了之后，产品改了哪句、影响哪条规则，看板会指出来。', missing: '还没填', offer: true, form: sourcesForm,
      now: () => {
        const at = settingsPart('repositories').sources, {content, way, connected, expired, workspace} = settings.data.sections.notion;
        const all = [at && [el('b', {}, lastName(at.repo || '')), ` 的 ${at.branch} 分支，${at.path ? at.path + ' 目录' : '整个仓库'}`],
          content.notion && (connected ? workspace ? ['Notion 工作区 ', el('b', {}, workspace)] : 'Notion（个人令牌还没检查过）'
            : el('span', {class: 'settings-missing'}, expired ? `Notion 的${way === 'token' ? '个人令牌' : '授权'}已失效` : 'Notion 还没有登录'))].filter(Boolean);
        return all.length && all.flatMap((part, i) => [i ? '；' : '', part].flat());
      }},
    scenes: {title: '业务规则和场景', why: '业务 SOP 和验收场景存在哪个仓库、哪个目录。', missing: '还没填', form: scenesForm,
      now: () => { const at = settingsPart('repositories').scenarios; return at?.repo && [el('b', {}, at.repo), ` 的 ${at.path} 目录`]; }},
    online: {title: '线上分支', why: '已上线的规则以哪个分支为准，“线上口径”页看的就是它。', missing: '还没填', offer: true, form: onlineForm,
      ready: () => settingsPart('repositories').scenarios?.repo, now: () => { const branch = settingsPart('repositories').scenarios?.online_branch; return branch && el('b', {}, branch); }},
    repos: {title: '代码仓库', why: '这个产品由哪些仓库组成。启动环境、识别分支都靠它。', missing: '还没有', view: reposView, edit: true,
      now: () => { const names = Object.keys(settingsPart('repositories').repos || {}); return names.length && [el('b', {}, `${names.length} 个`), `：${names.slice(0, 3).join('、')}${names.length > 3 ? ' 等' : ''}`]; }},
    environments: {title: '验收环境', why: 'AI 在哪套环境里验收。“本机”由看板启动，别的环境只填访问地址。', missing: '还没有', view: environmentsView, edit: true,
      now: () => { const all = Object.entries(settingsPart('environment').environments || {}); return all.length && all.flatMap(([name, item], i) => [i ? '；' : '', el('b', {}, name), item?.about ? '，' + item.about : '']); }},
    runner: {title: '谁来执行', why: '在看板上点“启动”时，用哪个 AI 去验收、去沉淀测试。', form: runnerForm,
      now: () => { const [run, distill] = ['run', 'distill'].map(kind => agentText(agentOf(kind))); return run === distill ? [el('b', {}, run), '，验收和沉淀都用它'] : [el('b', {}, run), ' 验收，', el('b', {}, distill), ' 沉淀测试']; }},
    stall: {title: '多久没结果算卡住', why: 'AI 做一条场景超过这个时间还没结果，看板就提醒它。不会中断它。',
      now: () => el('b', {}, `${Math.round((settingsPart('environment').scenario_timeout || 900) / 6) / 10} 分钟`),
      form: close => { const input = numberInput(Math.round((settingsPart('environment').scenario_timeout || 900) / 6) / 10, {min: 0.1, max: 1440, step: 'any', required: true});
        return settingsForm(() => savePart('environment', content => { content.scenario_timeout = Math.round(Number(input.value) * 60); }), close, el('div', {class: 'settings-grid'}, settingsField('分钟', input, null, 'scenario_timeout'))); }},
    entries: {title: '验收入口', why: 'AI 从哪里进到产品里操作，每个入口要看什么、留什么证据。', missing: '还没有', view: entriesView,
      now: () => { const kinds = new Map(); for (const [, entry] of settingsEntries()) kinds.set(surfaceName(entry), (kinds.get(surfaceName(entry)) || 0) + 1);
        return kinds.size && [el('b', {}, `${settingsEntries().length} 个`), '：' + [...kinds].map(([kind, n]) => `${kind} ${n} 个`).join('，')]; }},
    accounts: {title: '测试账号', why: 'AI 验收时能用哪些账号登录。', missing: '没有声明账号', view: accountsView,
      now: () => { const all = settingsAccounts(), real = all.filter(item => item.real).length, absent = new Set(settings.data.credentials.filter(item => !item.present).map(item => item.name)).size;
        const parts = !all.length ? '' : !real ? '，都由 AI 自己登录' : real === all.length ? '，都要你亲自登录' : `：${real} 个要你亲自登录，${all.length - real} 个 AI 自己登录`;
        return (all.length || absent) && [el('b', {}, `${all.length} 个`), parts, absent ? el('span', {class: 'settings-missing'}, `，${absent} 个密码变量没有设置`) : null]; }},
    fixtures: {title: '造测试数据的办法', why: '有些状态很难等到，比如额度用完、试用到期，AI 用这些办法直接造出来。', missing: '还没有', view: fixturesView,
      now: () => { const fixtures = settingsPart('fixtures').fixtures; return fixtures && [el('b', {}, `${fixtures.recipes?.length || 0} 个`), fixtures.adhoc ? '，也允许 AI 临时想别的办法' : '，不允许 AI 用这些之外的办法']; }},
    shared: {title: '共享记录库', why: '接入后，验收结果和同事互相看得到。', missing: '没有接入，结果只存在这台电脑', quiet: true, form: sharedForm,
      now: () => { const {product, password_saved: saved, content} = settings.data.sections.shared; return product ? ['已接入产品 ', el('b', {}, product.name), saved ? '，密码已保存' : '，密码取自这台电脑的密码文件'] : content.shared_database && '填了连接，还没选产品'; }},
    operator: {title: '你的署名', why: '你确认规则、标注结果时写的名字。', missing: '还没填', form: close => localForm('operator', '名字', close), now: () => settingsPart('local').operator && el('b', {}, settingsPart('local').operator)},
    machine: {title: '这台电脑的名字', why: '同事在共享记录里看到的机器名。', form: close => localForm('machine', '名字', close),
      now: () => [el('b', {}, settingsPart('local').machine), settingsPart('local').machine_name_sync_pending ? '，还没同步到共享库，连上后自动同步' : null]},
    address: {title: '看板地址', why: '同一内网的同事用内网地址打开，能看、能标注，进不了设置。', missing: '只有这台电脑能打开',
      copy: () => settingsPart('local').lan_addresses[0], now: () => settingsPart('local').lan_addresses.length && [el('b', {}, settingsPart('local').lan_addresses.join('、')), ' 给同事用']},
    ego: {title: '验收用的浏览器', why: 'AI 用它打开产品页面。你要登录的账号也在这个浏览器里登。', missing: '没有找到 ego 浏览器，网页场景验收不了', now: () => settingsPart('local').ego && [el('b', {}, 'ego 浏览器'), ' 已装好']},
  };
  const settingsGroups = [['需求和规则从哪来', ['sources', 'scenes', 'online', 'repos']],
    ['AI 怎么验收', ['environments', 'runner', 'stall', 'entries', 'accounts', 'fixtures']], ['结果给谁看', ['shared', 'operator', 'machine', 'address', 'ego']]];

  // 配置字段属于哪一行。
  function settingsItemOf(field = '') {
    if (/^entries\.[^.]+\.identities/.test(field)) return 'accounts';
    if (field.startsWith('scenarios.online_branch')) return 'online';
    return {sources: 'sources', notion: 'sources', scenarios: 'scenes', repos: 'repos', identities: 'repos', snapshot_exclude: 'repos', environments: 'environments', adapter: 'environments', scenario_timeout: 'stall',
      entries: 'entries', fixtures: 'fixtures', agents: 'runner', shared_database: 'shared', project: 'shared', operator: 'operator', machine: 'machine'}[field.split(/[.[]/)[0]];
  }
  const settingsTitle = field => { const key = settingsItemOf(field); return key ? settingsItems[key].title + '：' : field ? field + '：' : ''; };

  // 仓库换了远端地址，用人话说；原文和字段名在“复制给会话”那句里。
  const plainProblem = problem => problem.field.startsWith('identities.') ? `仓库 ${problem.field.slice('identities.'.length)} 的远端地址和登记时不一样了` : problem.problem;
  // 机器名没同步到共享库会自动补上，写在它那一行，不算要改的。
  const settingsProblems = () => [...Object.values(settings.data.sections).flatMap(section => section.problems), ...settings.data.other_problems].filter(p => p.field !== 'machine');

  function settingsHead() {
    // confirm 的只请人确认一下（如还没写过业务 SOP 时没有场景目录），不说成要改。
    const {notices} = settings.data, problems = settingsProblems(), wrong = problems.filter(problem => !problem.confirm).length;
    const offers = Object.entries(settingsItems).filter(([, item]) => item.offer && !item.now() && (!item.ready || item.ready()));
    const head = [el('p', {class: 'settings-state ' + (wrong ? 'bad' : problems.length ? 'ask' : 'good')}, el('b', {}, wrong ? `有 ${wrong} 处要改` : problems.length ? `有 ${problems.length} 处要确认` : '配置没有问题'),
      !problems.length && offers.length ? ['，还可以填：', ...offers.flatMap(([key, item], i) => [i ? '、' : '', el('button', {type: 'button', class: 'link', onclick: () => openSetting(key)}, item.title)])] : null)];
    if (problems.length) {
      head.push(el('ul', {class: 'settings-problems'}, problems.map(problem => {
        const key = settingsItemOf(problem.field), item = settingsItems[key], empty = item && !item.now();
        return el('li', {}, el('div', {class: 'settings-main'}, el('b', {}, item ? item.title : '配置文件'), el('span', {}, empty ? item.missing : plainProblem(problem)), item ? null : el('small', {class: 'mono'}, problem.field)),
          item?.form || item?.edit ? el('button', {type: 'button', onclick: () => openSetting(key)}, empty ? '去填' : '去改') : null,
          el('button', {type: 'button', onclick: () => copyText(`Flow Board 的配置有问题，帮我改好。${problem.field}：${problem.problem}`)}, '复制给会话'));
      })));
    }
    // 上一份副本是正常产物，页脚已经写明；只列没写完的临时文件这类要人看的。
    head.push(...notices.filter(notice => notice.field !== 'config.yaml.prev').map(notice => el('p', {class: 'muted'}, problemText(notice))));
    $('#settings-head').replaceChildren(...head);
  }

  function settingsRow(key) {
    const item = settingsItems[key], now = el('div', {class: 'settings-now'}), edit = el('div', {class: 'settings-edit', hidden: true});
    const button = el('button', {type: 'button', onclick: () => item.copy ? copyText(item.copy(), '已复制地址') : item.view ? openDrawer(key) : row.toggle(edit.hidden)});
    const row = {
      host: el('article', {class: 'settings-row', id: 'setting-' + key}, el('div', {class: 'settings-name'}, el('h3', {}, item.title), el('p', {}, item.why)), now, button, edit),
      refresh() {
        const value = item.now(), open = !edit.hidden;
        now.replaceChildren(value ? el('span', {}, value) : el('span', {class: item.copy || item.quiet ? 'muted' : 'settings-missing'}, item.missing),
          ...(value ? settingsProblems().filter(p => settingsItemOf(p.field) === key).map(p => el('small', {class: 'field-problems'}, plainProblem(p))) : []));
        button.hidden = !(item.copy ? value : item.view || item.form) || Boolean(item.ready && !item.ready());
        button.textContent = item.copy ? '复制' : open ? '收起' : item.view && !item.edit ? '查看' : value ? '改' : '去填';
        button.className = !value && !open && item.offer ? 'primary' : '';
        if (item.form) button.setAttribute('aria-expanded', String(open));
      },
      toggle(open) {
        edit.replaceChildren(...(open ? [item.form(() => row.toggle(false))] : []));
        edit.hidden = !open;
        row.refresh();
        if (open) edit.querySelector('input, select')?.focus();
      },
    };
    return row;
  }

  // 右侧面板：看一长串内容，或在里面加仓库、加环境。
  function openDrawer(key) {
    const item = settingsItems[key], dialog = $('#settings-drawer'), body = el('div', {class: 'settings-body'});
    settings.drawer = key;
    dialog.replaceChildren(el('header', {}, el('div', {}, el('h2', {}, item.title), el('p', {}, item.why)), el('button', {type: 'button', onclick: () => dialog.close()}, '关闭')), body, settingsSaid);
    item.view(body);
    if (!dialog.open) dialog.showModal();
  }
  function openSetting(key) {
    const row = settings.rows.get(key);
    if (settingsItems[key].view) return openDrawer(key);
    if (settingsItems[key].form) row.toggle(true);
    row.host.scrollIntoView({block: 'center'});
  }
  // 保存之后：各行换成新内容，正在填的别的行不动；面板开着就按新内容重画。
  function settingsRefresh() {
    settingsHead();
    settings.rows.forEach(row => row.refresh());
    if (config.operator !== settingsPart('local').operator) { config.operator = settingsPart('local').operator; renderSigner(); }
    const drawer = $('#settings-drawer');
    if (!drawer.open) return;
    const folds = [...drawer.querySelectorAll('.settings-fold')].map(fold => fold.open), top = drawer.scrollTop;
    openDrawer(settings.drawer);
    drawer.querySelectorAll('.settings-fold').forEach((fold, i) => { fold.open = Boolean(folds[i]); });
    drawer.scrollTop = top;
  }

  const settingsLoad = async () => { settings.data = await api('/api/settings'); };

  async function startSettings() {
    const host = $('#settings');
    try { await settingsLoad(); } catch (error) {
      if (error.code !== 'settings-invalid') throw error;
      const reason = (error.problems || []).map(problemText).join('；');
      return host.replaceChildren(el('div', {class: 'settings-state bad'}, el('b', {}, '配置文件读不出来'), el('p', {}, reason)),
        el('div', {class: 'form-actions'}, el('button', {type: 'button', onclick: () => location.reload()}, '重新读取'),
          el('button', {type: 'button', onclick: () => copyText('Flow Board 的配置文件读不出来，帮我修好：' + reason, '已复制，粘贴给会话就行')}, '复制给会话')));
    }
    const {data: folder} = settingsPart('local'), file = folder + '/config.yaml';
    host.replaceChildren(el('div', {id: 'settings-head'}), ...settingsGroups.map(([title, keys]) => el('section', {class: 'settings-group'}, el('h2', {}, title), el('div', {class: 'settings-rows'}, keys.map(key => {
      settings.rows.set(key, settingsRow(key));
      return settings.rows.get(key).host;
    })))), el('p', {class: 'settings-foot'}, '这些设置存在这台电脑的 ', el('span', {class: 'mono'}, homePath(file)), '，会话也会直接改它。在这里保存会把文件重新排版，手写的注释不保留；上一份在旁边的 config.yaml.prev。',
      el('button', {type: 'button', class: 'link', onclick: () => copyText(file, '已复制路径')}, '复制路径')),
    el('dialog', {id: 'settings-drawer', class: 'settings-drawer', onclick: event => { if (event.target === event.currentTarget) event.target.close(); }}));
    host.setAttribute('aria-busy', 'false');
    settingsRefresh();
    // 会话给的链接带 #<行>：打开就是那一行。
    const openAsked = () => { const asked = location.hash.slice(1); if (Object.hasOwn(settingsItems, asked)) openSetting(asked); };
    window.addEventListener('hashchange', openAsked);
    openAsked();
    // 会话常在这一页开着的时候改配置：回到页面时，没有正在填的内容就换成最新的。
    window.addEventListener('focus', () => {
      if (settings.busy || $('#settings-drawer').open || host.querySelector('.settings-edit:not([hidden])')) return;
      settingsLoad().then(settingsRefresh, () => {});
    });
  }

  // 分支与环境筛选：分支的选项是业务记录里出现过的分支，环境的选项是声明的环境加上业务记录里出现过的环境；
  // 筛选后状态、计数与历史只用符合条件的结论推导。
  // 改地址里的一个查询参数后整段重新赋值（保留 #场景键 或面板，不能把 # 拼进 location.search）。
  const goWith = (name, value) => {
    const search = params();
    if (value) search.set(name, value); else search.delete(name);
    location.assign(location.pathname + '?' + search.toString() + location.hash);
  };

  // 收在「筛选」里：只有一个选项、又没在按它筛选时筛不出不同的结果，不显示这一项。返回这一项是否显示。
  function fillFilter(field, everything, names, active) {
    const host = $(`#${field}-field`), select = $(`#${field}`);
    if (!host || !select) return false;
    const current = active || '';
    const options = names.includes(current) || !current ? names : names.concat([current]);
    host.hidden = options.length < 2 && !current;
    select.replaceChildren(el('option', {value: '', selected: !current}, everything),
      ...options.map(name => el('option', {value: name, selected: name === current}, name)));
    select.onchange = () => goWith(field, select.value);
    return !host.hidden;
  }

  // 在用的分支、环境筛选显示成可清除的标签，「筛选」收起时也看得到。
  function fillActiveFilters(filters) {
    const host = $('#active-filters');
    if (!host) return;
    const active = [['branch', '分支'], ['environment', '环境']].filter(([name]) => filters?.[name]);
    host.hidden = !active.length;
    host.replaceChildren(...active.map(([name, label]) => el('button', {type: 'button', class: 'filter active',
      title: `清除这项筛选`, onclick: () => goWith(name, '')}, `${label}：${filters[name]}`, el('span', {'aria-hidden': 'true'}, '×'))));
  }

  // 范围：有上线记录时才出现，本迭代与全部两段切换。本迭代是上次上线以来新增或改过口径的场景，全部再加上已上线的；
  // 某次上线的场景从上线记录页进入，这时多出第三段，点它回到本迭代。
  function fillScope(data) {
    const host = $('#scope-field');
    if (!host) return;
    const releases = data.releases || [];
    host.hidden = !releases.length;
    if (!releases.length) return;
    const spread = data.iteration, current = data.scope.kind;
    const part = (value, label, count) => el('button', {type: 'button', role: 'radio', 'aria-checked': String(current === value),
      class: current === value ? 'active' : '', onclick: () => { if (current !== value) goWith('scope', value); }},
      label, el('span', {class: 'count'}, count));
    host.replaceChildren(part('current', '本迭代', spread.new + spread.changed), part('all', '全部', spread.new + spread.changed + spread.shipped),
      ...(current === 'release' ? [el('button', {type: 'button', role: 'radio', 'aria-checked': 'true', class: 'active',
        title: `${data.scope.label}；点击回到本迭代`, onclick: () => goWith('scope', 'current')},
        `上线 #${data.scope.release}`, el('span', {'aria-hidden': 'true'}, '×'))] : []));
  }

  // 顶栏的分支切换：页面不出现“检出”，选项只写分支名（不在分支上写“无分支”）；
  // 几项写法相同时依次加（2）（3）区分。只有一项时只显示分支名，不能切换。
  function fillCheckouts(checkouts, current) {
    const host = $('#version-switch'), select = $('#checkout'), name = $('#version-name');
    if (!host || !select || !name || !checkouts?.length) return;
    const seen = {};
    const labels = new Map(checkouts.map(c => {
      const text = branchName(c.branch);
      seen[text] = (seen[text] || 0) + 1;
      return [c.name, seen[text] > 1 ? `${text}（${seen[text]}）` : text];
    }));
    const label = c => labels.get(c.name);
    const only = checkouts.length < 2;
    host.hidden = false;
    select.hidden = only;
    name.hidden = !only;
    name.textContent = only ? label(checkouts[0]) : '';
    select.replaceChildren(...checkouts.map(c => el('option', {value: c.name, selected: c.name === current}, label(c))));
    select.onchange = () => goWith('checkout', select.value);
    const search = params(), requested = search.get('checkout');
    if (!requested || labels.has(requested) || !labels.has(current)) return false;
    $('main').prepend(el('p', {class: 'notice view-notice', role: 'status'},
      `链接里的那个分支已不在本机看板上（可能已经移除），下面显示的是分支 ${labels.get(current)}。`));
    search.delete('checkout');
    const remaining = search.toString();
    history.replaceState(history.state, '', location.pathname + (remaining ? '?' + remaining : '') + location.hash);
    return true;
  }

  // ---- 署名 ----

  const storedName = () => (localStorage.getItem(NAME_KEY) || '').trim();
  const displayName = () => storedName() || (config.local && config.operator ? config.operator : '');

  function renderSigner() {
    const host = $('#signer');
    if (!host) return;
    const name = displayName();
    host.replaceChildren(el('button', {class: 'signer-button', type: 'button', title: '修改署名', onclick: openSigner},
      el('span', {class: 'signer-label'}, '署名'), el('strong', {}, name || '未填写'),
      !storedName() && name ? el('span', {class: 'muted'}, '（本机操作者）') : null));
    for (const line of document.querySelectorAll('[data-signer]')) fillSignerLine(line);
  }

  function fillSignerLine(line) {
    const name = displayName();
    line.replaceChildren(...[name ? '署名 ' : '未署名', name ? el('strong', {}, name) : null,
      el('button', {type: 'button', class: 'link', onclick: openSigner}, name ? '修改' : '填写姓名')].filter(Boolean));
  }

  function openSigner() {
    const host = $('#signer');
    if (!host || host.querySelector('.signer-editor')) return;
    const input = el('input', {type: 'text', maxlength: 64, value: storedName(), placeholder: '你的姓名', 'aria-label': '署名'});
    const save = () => {
      const value = input.value.trim();
      if (value) localStorage.setItem(NAME_KEY, value); else localStorage.removeItem(NAME_KEY);
      renderSigner();
    };
    const editor = el('form', {class: 'signer-editor', onsubmit: event => { event.preventDefault(); save(); }},
      el('label', {}, '姓名填一次，所有页面与场景都沿用'), input,
      el('div', {class: 'row-actions'}, el('button', {type: 'submit', class: 'primary'}, '保存'),
        el('button', {type: 'button', onclick: renderSigner}, '取消')));
    host.append(editor);
    input.focus();
    input.select();
  }

  // ---- 通用：可折叠树的展开状态 ----

  const openState = (() => {
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(TREE_KEY) || '{}'); } catch { saved = {}; }
    return {
      get: (key, fallback) => (key in saved ? saved[key] : fallback),
      set: (key, value) => { saved[key] = value; localStorage.setItem(TREE_KEY, JSON.stringify(saved)); },
      // 打开页面时地址里的场景或章节只在它的分组没被收起过时才展开，使用者收起的状态刷新后保持。
      collapsed: keys => keys.some(key => saved[key] === false),
    };
  })();

  function group(key, fallback, filtering, summary, children, className) {
    const details = el('details', {class: className, open: filtering ? true : openState.get(key, fallback)},
      el('summary', {}, el('span', {class: 'chevron', 'aria-hidden': 'true'}), summary), children);
    details.addEventListener('toggle', () => { if (!details.dataset.filtering) openState.set(key, details.open); });
    if (filtering) details.dataset.filtering = '1';
    return details;
  }

  // ---- 左栏：隐藏与显示、拖拽调宽、全部展开或收起 ----

  // 宽度只改本浏览器的显示：记住的值按当前窗口取边界后显示，窗口变化时重新取边界，不改记住的值。
  const widthLimit = () => Math.max(WIDTH_MIN, Math.floor(window.innerWidth * 0.6));
  const clampWidth = value => Math.min(widthLimit(), Math.max(WIDTH_MIN, Math.round(value)));

  function setupResize(section) {
    const handle = section.querySelector('.sidebar-resizer');
    if (!handle) return;
    const stored = () => {
      const value = Number(localStorage.getItem(WIDTH_KEY));
      return Number.isFinite(value) && value > 0 ? value : WIDTH_DEFAULT;
    };
    let wanted = stored(), current = WIDTH_DEFAULT, drag = null;
    const apply = value => {
      current = clampWidth(value);
      section.style.setProperty('--sidebar-width', current + 'px');
      handle.setAttribute('aria-valuemin', String(WIDTH_MIN));
      handle.setAttribute('aria-valuemax', String(widthLimit()));
      handle.setAttribute('aria-valuenow', String(current));
      return current;
    };
    const save = width => {
      wanted = width;
      if (width === WIDTH_DEFAULT) localStorage.removeItem(WIDTH_KEY); else localStorage.setItem(WIDTH_KEY, String(width));
    };
    const left = () => section.getBoundingClientRect().left;
    apply(wanted);
    // 按下时记住指针在手柄中的偏移，只点不拖时宽度不变。
    handle.addEventListener('pointerdown', event => {
      if (event.button !== 0) return;
      event.preventDefault();
      handle.setPointerCapture(event.pointerId);
      drag = {pointer: event.pointerId, offset: event.clientX - left() - current};
      document.body.classList.add('resizing');
    });
    handle.addEventListener('pointermove', event => {
      if (drag && drag.pointer === event.pointerId) apply(event.clientX - left() - drag.offset);
    });
    const finish = event => {
      if (!drag || drag.pointer !== event.pointerId) return;
      drag = null;
      document.body.classList.remove('resizing');
      save(current);
    };
    handle.addEventListener('pointerup', finish);
    handle.addEventListener('pointercancel', finish);
    handle.addEventListener('dblclick', () => save(apply(WIDTH_DEFAULT)));
    handle.addEventListener('keydown', event => {
      const step = {ArrowLeft: -16, ArrowRight: 16}[event.key];
      const target = step ? current + step : event.key === 'Home' ? WIDTH_MIN : event.key === 'End' ? widthLimit() : null;
      if (target === null) return;
      event.preventDefault();
      save(apply(target));
    });
    window.addEventListener('resize', () => apply(wanted));
    window.addEventListener('storage', event => { if (event.key === WIDTH_KEY) apply(wanted = stored()); });
  }

  function setupSidebar() {
    const section = $('.workbench');
    if (!section) return;
    setupResize(section);
    const apply = hidden => {
      section.classList.toggle('sidebar-hidden', hidden);
      for (const button of section.querySelectorAll('[data-sidebar]')) button.setAttribute('aria-expanded', String(!hidden));
    };
    apply(localStorage.getItem(SIDEBAR_KEY) === '1');
    section.addEventListener('click', event => {
      const button = event.target.closest('[data-sidebar]');
      if (!button) return;
      const hidden = button.dataset.sidebar === 'hide';
      if (hidden) localStorage.setItem(SIDEBAR_KEY, '1'); else localStorage.removeItem(SIDEBAR_KEY);
      apply(hidden);
      section.querySelector(`[data-sidebar="${hidden ? 'show' : 'hide'}"]`)?.focus();
    });
    // 「筛选」弹层：点在弹层外或按 Esc 时收起。
    const menu = $('#more-filters');
    if (menu) {
      document.addEventListener('click', event => { if (menu.open && !menu.contains(event.target)) menu.open = false; });
      document.addEventListener('keydown', event => { if (event.key === 'Escape' && menu.open) { menu.open = false; menu.querySelector('summary')?.focus(); } });
    }
  }

  // 所有分组都展开时按钮为“全部收起”，否则为“全部展开”。改的是 details.open，
  // 由各分组自己的 toggle 监听记进 openState（筛选或搜索时不记），与手动展开收起一致。
  function setupTreeToggle() {
    const tree = $('#tree');
    const button = $('#tree-all');
    if (!tree || !button) return;
    const groups = () => [...tree.querySelectorAll('details')];
    const sync = () => {
      const all = groups();
      const expanded = all.length > 0 && all.every(details => details.open);
      button.textContent = expanded ? '全部收起' : '全部展开';
      button.dataset.action = expanded ? 'collapse' : 'expand';
      button.title = expanded ? '收起左栏树中的全部分组' : '展开左栏树中的全部分组';
      button.disabled = !all.length;
    };
    button.addEventListener('click', () => {
      const open = button.dataset.action !== 'collapse';
      for (const details of groups()) details.open = open;
      sync();
    });
    tree.addEventListener('toggle', sync, true);
    new MutationObserver(sync).observe(tree, {childList: true});
    sync();
  }

  function keepScroll(container, render) {
    const top = container.scrollTop;
    render();
    container.scrollTop = top;
  }

  // 折叠的 details 内容在新版 Chrome 中仍有 offsetParent，用 checkVisibility 判断是否真的可见。
  const shown = node => (node.checkVisibility ? node.checkVisibility() : node.offsetParent !== null);

  function moveSelection(tree, current, step) {
    const rows = [...tree.querySelectorAll('.selectable')].filter(shown);
    const index = rows.indexOf(current);
    const next = rows[index + step];
    if (next) { next.focus(); next.click(); next.scrollIntoView({block: 'nearest'}); }
  }

  const pill = (state, label) => el('span', {class: `pill ${state}`}, label);

  // ---- 工作台 ----

  const LABELS = {'fail': '失败', 'blocked': '受阻', 'changed': '需求变更', 'distill': '待沉淀', 'review': '待人工复核',
    'not-run': '未执行', 'pass': '通过', 'skip': '跳过', 'draft': '草稿'};
  const VERDICTS = [['pass', '通过'], ['fail', '不通过'], ['blocked', '阻塞'], ['changed', '需求变更']];
  const BADGES = ['review', 'distill'];
  const DISPOSITIONS = {human: '由人验收', shelved: '已搁置'};
  // selected：右栏打开的场景键；panel：右栏打开的草稿文件面板（node 为空）或节点面板。
  const board = {data: null, signature: '', options: '', scopes: '', filter: null, search: '', selected: null, panel: null};
  // 上线遗留：已上线、现在不是通过、上线之后没有新结果，而且本分支没有处置。单列为“已上线”，不算在各状态里。
  const leftoverOf = item => (item.leftover && !item.disposition ? item.leftover : null);

  // 读不到业务记录（例如连不上共享库）时在页面上方说明原因；恢复后自动消失。本机写明主机，内网只说明连不上。
  function boardProblem(message) {
    let banner = $('#board-problem');
    if (!message) { banner?.remove(); return; }
    if (!banner) {
      banner = el('div', {id: 'board-problem', class: 'banner blocked board-problem', role: 'alert'});
      document.querySelector('main').prepend(banner);
    }
    banner.replaceChildren(pill('blocked', '暂时无法读取验收记录'), el('span', {class: 'reason'}, message));
  }

  async function loadBoard() {
    const requested = checkoutName();
    let data;
    try { data = await api('/api/board?' + query()); }
    catch (error) {
      if (requested !== checkoutName()) return;
      boardProblem(error.message);
      throw error;
    }
    if (requested !== checkoutName()) return;
    boardProblem(null);
    const hint = $('#configuration-hint');
    if (hint) {
      hint.hidden = data.configured;
      hint.replaceChildren(...(data.configured ? [] : [el('h2', {}, '项目配置还没完成'),
        el('ul', {}, (data.problems || []).map(p => el('li', {}, problemText(p)))),
        config.local ? el('a', {href: `/p/${encodeURIComponent(config.project)}/settings`}, '去设置页补全配置') : null]));
    }
    // 筛选选项（业务记录里出现过的分支、声明与出现过的环境）可能随新结果变化：变了就重填，选择取地址里的当前筛选。
    const options = JSON.stringify([data.branches || [], (data.environments || []).map(e => e.name)]);
    if (options !== board.options) {
      board.options = options;
      const shown = [fillFilter('branch', '全部分支', data.branches || [], data.filters?.branch),
        fillFilter('environment', '全部环境', (data.environments || []).map(e => e.name), data.filters?.environment)];
      const menu = $('#more-filters');
      if (menu) menu.hidden = !shown.some(Boolean);
      fillActiveFilters(data.filters);
    }
    const scopes = JSON.stringify([data.scope, data.iteration, data.releases]);
    if (scopes !== board.scopes) {
      board.scopes = scopes;
      fillScope(data);
    }
    const signature = JSON.stringify([data.counts, data.files.map(f => [f.name, f.invalid, f.nodes]),
      Object.entries(data.items).map(([k, v]) => [k, v.state, v.distill, v.review, v.title, v.draft_review, v.disposition,
        v.leftover?.label, v.release?.id, v.release?.changed]), data.stats, scopes]);
    const first = !board.signature;
    const viewChanged = !first && data.checkout !== board.data.checkout;
    board.data = data;
    if (!viewChanged && signature === board.signature) return;
    board.signature = signature;
    if (first || viewChanged) fillCheckouts(data.checkouts, data.checkout);
    if (viewChanged) {
      board.selected = null;
      board.panel = null;
    }
    renderFilters();
    renderTree();
    if (viewChanged) {
      $('#detail').replaceChildren();
      showWorkbenchLocation();
    } else if (!first && !board.selected && !board.panel) renderOverview();
  }

  // ---- 草稿审阅：进度、「审阅」按钮与面板地址 ----

  const isDraftFile = name => board.data.files.some(f => f.name === name && f.status === 'draft' && !f.invalid);

  function draftKeys(fileName, nodeId = null) {
    const file = board.data.files.find(f => f.name === fileName);
    if (!file || file.invalid) return [];
    return file.nodes.filter(node => !nodeId || node.id === nodeId)
      .flatMap(node => node.scenarios).filter(key => board.data.items[key]);
  }

  function draftProgress(fileName, nodeId = null) {
    const keys = draftKeys(fileName, nodeId);
    const count = state => keys.filter(key => board.data.items[key].draft_review?.state === state).length;
    return {total: keys.length, pending: count('pending'), annotated: count('annotated'), approved: count('approved')};
  }

  const progressText = p => `待审 ${p.pending}、有批注 ${p.annotated}、已同意 ${p.approved}`;
  const progressTag = p => el('span', {class: 'tag progress ' + (p.total && p.approved === p.total ? 'pass' : 'draft'),
    title: progressText(p)}, `已同意 ${p.approved}/${p.total}`);

  // 「审阅」按钮在分组标题行里：阻止默认动作，点它不会展开或收起分组。
  function reviewTools(fileName, nodeId = null) {
    return [progressTag(draftProgress(fileName, nodeId)),
      el('button', {type: 'button', class: 'review-open',
        title: nodeId ? '打开节点面板：本组场景的四要素与同意' : '打开文件面板：需求说明、来源、审阅进度与文件级批注',
        onclick: event => { event.preventDefault(); event.stopPropagation(); openPanel(fileName, nodeId); }}, '审阅')];
  }

  const panelHash = (file, node) => 'review:' + file + (node ? '#' + node : '');
  const setHash = value => {
    if (decodeURIComponent(location.hash.slice(1)) !== value) history.replaceState(null, '', '#' + encodeURIComponent(value).replace(/%23/g, '#'));
  };

  function parsePanel(hash) {
    if (!hash.startsWith('review:')) return null;
    const rest = hash.slice('review:'.length);
    const index = rest.indexOf('#');
    return index < 0 ? {file: rest, node: null} : {file: rest.slice(0, index), node: rest.slice(index + 1)};
  }

  function markPanel() {
    const current = board.panel ? panelHash(board.panel.file, board.panel.node) : null;
    for (const summary of $('#tree').querySelectorAll('summary[data-panel]')) summary.classList.toggle('selected', summary.dataset.panel === current);
  }

  function openPanel(file, node = null, {notice = null} = {}) {
    $('#tree').querySelector('.scenario.selected')?.classList.remove('selected');
    board.selected = null;
    board.panel = {file, node};
    markPanel();
    setHash(panelHash(file, node));
    loadPanel({notice});
  }

  function nextPending(file, currentKey) {
    const keys = draftKeys(file);
    const index = keys.indexOf(currentKey);
    const order = keys.slice(index + 1).concat(keys.slice(0, Math.max(index, 0)));
    return order.find(key => board.data.items[key]?.draft_review?.state === 'pending') || null;
  }

  // 内网须署名；本机不填时由看板以本机操作者署名。
  function approverName(message) {
    const by = storedName() || null;
    if (!config.local && !by) { message.textContent = '请先填写姓名（右上角“署名”）再操作'; openSigner(); return undefined; }
    return by;
  }

  function matches(key, item) {
    if (BADGES.includes(board.filter)) {
      if (!item[board.filter]) return false;
    } else if (board.filter in DISPOSITIONS) {
      if (item.disposition?.kind !== board.filter) return false;
    } else if (board.filter === 'shipped') {
      if (!leftoverOf(item)) return false;
    } else if (board.filter && (item.disposition || leftoverOf(item) || item.state !== board.filter)) return false;
    // 搜索也匹配 refs：按规则（refund.md#R3）或来源（inbox:12、缺陷单号）找场景。
    const text = board.search.trim().toLowerCase();
    return !text || key.toLowerCase().includes(text) || item.title.toLowerCase().includes(text)
      || (item.refs || []).some(ref => ref.toLowerCase().includes(text));
  }

  function renderFilters() {
    const counts = board.data.counts;
    const chip = (name, label, count) => el('button', {type: 'button', class: 'filter' + (board.filter === name ? ' active' : ''),
      onclick: () => { board.filter = board.filter === name ? null : name; renderFilters(); renderTree(); }},
      name ? el('span', {class: `dot ${name}`}) : null, label, el('span', {class: 'count'}, count));
    const always = ['fail', 'review', 'not-run', 'pass'];
    $('#filters').replaceChildren(chip(null, '全部', board.data.total),
      ...config.states.concat(BADGES).filter(name => counts[name] || always.includes(name) || board.filter === name)
        .map(name => chip(name, LABELS[name] || name, counts[name] || 0)),
      ...(counts.shipped || board.filter === 'shipped' ? [chip('shipped', '已上线', counts.shipped)] : []),
      chip('human', '由人验收', counts.disposed.human), chip('shelved', '搁置', counts.disposed.shelved));
  }

  // 草稿场景的状态点按审阅状态（待审、有批注、已同意）显示；标题、编号悬停显示全文，状态点悬停显示状态与原因。
  function scenarioRow(key, item) {
    const draft = item.draft_review, leftover = leftoverOf(item);
    const dot = draft ? `draft-${draft.state}` : leftover ? 'shipped' : item.state;
    const hint = draft ? `草稿 · ${draft.label}` + (draft.approvers?.length ? `（${draft.approvers.join('、')}）` : '')
      : leftover ? `${leftover.label}（上线 #${leftover.release} ${leftover.name}，${leftover.at}）；现在的状态：${item.label}`
      : item.label + (item.reason ? '：' + item.reason : '');
    return el('div', {class: 'row scenario selectable' + (board.selected === key ? ' selected' : ''), role: 'treeitem', tabindex: 0,
      'data-key': key, onclick: () => select(key), onkeydown: event => {
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); moveSelection($('#tree'), event.currentTarget, event.key === 'ArrowDown' ? 1 : -1); }
      }},
      el('span', {class: `dot ${dot}`, title: hint}), el('span', {class: 'sid', title: key}, item.id),
      el('span', {class: 'stitle', title: item.title}, item.title),
      item.disposition ? el('span', {class: `tag ${item.disposition.kind}`, title: item.disposition.reason},
        DISPOSITIONS[item.disposition.kind]) : null,
      item.release?.changed ? el('span', {class: 'tag changed',
        title: `口径变更：上一版随上线 #${item.release.id} ${item.release.name}（${item.release.at}）上线，当时${item.release.label}`}, '改') : null,
      item.inflight_elsewhere?.length ? el('span', {class: 'tag inflight',
        title: '别处也在改这条场景：' + item.inflight_elsewhere.map(inflightWho).join('；')}, '别') : null,
      item.review ? el('span', {class: 'tag review', title: '待人工复核'}, '核') : null,
      item.reservation ? el('span', {class: 'tag review', title: '带保留的通过：' + item.reservation}, '留') : null,
      item.distill ? el('span', {class: 'tag distill', title: '待沉淀'}, '沉') : null,
      item.guard ? el('span', {class: 'tag guard' + (item.guard.stale ? ' old' : ''),
        title: (item.guard.stale ? '已沉淀，测试对应旧内容：' : '已沉淀：') + item.guard.tests.map(testLocation).join('；')}, '测') : null);
  }

  function renderTree() {
    const tree = $('#tree');
    const filtering = Boolean(board.filter || board.search.trim());
    keepScroll(tree, () => {
      const files = [];
      for (const file of board.data.files) {
        if (file.invalid) {
          if (filtering) continue;
          files.push(group('f:' + file.name, true, false,
            el('span', {class: 'group-label invalid'}, file.name, el('span', {class: 'tag fail'}, '不合格')),
            el('ul', {class: 'problems'}, (file.problems || []).map(p => el('li', {}, problemText(p)))),
            'group file'));
          continue;
        }
        let fileCount = 0;
        const draft = file.status === 'draft';
        // 场景少的文件缺省展开节点；大文件缺省只列节点，像目录一样逐个展开。
        const smallFile = file.nodes.reduce((sum, node) => sum + node.scenarios.length, 0) <= 40;
        const nodes = file.nodes.map(node => {
          const keys = node.scenarios.filter(key => board.data.items[key] && matches(key, board.data.items[key]));
          if (!keys.length) return null;
          fileCount += keys.length;
          const details = group(`n:${file.name}#${node.id}`, smallFile, filtering,
            el('span', {class: 'group-label'}, el('span', {class: 'nid', title: node.id}, node.id),
              el('span', {class: 'ntitle', title: node.title}, node.title),
              draft ? reviewTools(file.name, node.id) : el('span', {class: 'count'}, keys.length)),
            el('div', {class: 'rows'}, keys.map(key => scenarioRow(key, board.data.items[key]))), 'group node');
          if (draft) details.querySelector('summary').dataset.panel = panelHash(file.name, node.id);
          return details;
        }).filter(Boolean);
        if (!nodes.length) continue;
        const details = group('f:' + file.name, true, filtering,
          el('span', {class: 'group-label'}, el('span', {class: 'fname', title: file.name}, file.name),
            draft ? el('span', {class: 'tag draft'}, '草稿') : null,
            draft ? reviewTools(file.name) : el('span', {class: 'count'}, fileCount)),
          el('div', {class: 'nodes'}, nodes), 'group file');
        if (draft) details.querySelector('summary').dataset.panel = panelHash(file.name, null);
        files.push(details);
      }
      tree.replaceChildren(...(files.length ? files : [el('p', {class: 'muted pad'}, '没有符合条件的场景')]));
    });
    markPanel();
  }

  function reveal(key, {initial = false} = {}) {
    const item = board.data.items[key];
    if (!item) return;
    const keys = ['f:' + item.file, `n:${item.file}#${item.node}`];
    if (initial && openState.collapsed(keys)) return;
    for (const groupKey of keys) openState.set(groupKey, true);
    renderTree();
    $('#tree').querySelector(`[data-key="${CSS.escape(key)}"]`)?.scrollIntoView({block: 'center'});
  }

  function select(key, {fromHash = false, initial = false, notice = null} = {}) {
    const tree = $('#tree');
    tree.querySelector('.scenario.selected')?.classList.remove('selected');
    board.selected = key;
    board.panel = null;
    markPanel();
    const row = tree.querySelector(`[data-key="${CSS.escape(key)}"]`);
    row?.classList.add('selected');
    if (fromHash && !(row && shown(row))) reveal(key, {initial});
    setHash(key);
    loadDetail(key, {notice});
  }

  function evidenceView(item) {
    if (item.type.startsWith('image/')) return el('a', {href: item.url, target: '_blank', class: 'thumb'}, el('img', {src: item.url, alt: item.name, loading: 'lazy'}));
    if (item.type.startsWith('video/')) return el('video', {src: item.url, controls: true, preload: 'metadata'});
    // 压缩包（含早先 Chrome for Testing 时期留下的 trace）只提供下载，不当文本显示。
    if (item.name.endsWith('.zip')) return el('div', {class: 'file-evidence'}, el('a', {href: item.url, download: item.name}, '下载 ' + item.name));
    const pre = el('pre', {class: 'text-evidence'}, '…');
    fetch(item.url).then(r => r.text()).then(text => { pre.textContent = text.length > 6000 ? text.slice(0, 6000) + '\n…（已截断，下载查看全文）' : text; });
    return el('div', {class: 'file-evidence'}, el('a', {href: item.url, target: '_blank'}, '打开原文'), pre);
  }

  function gallery(items) {
    if (!items?.length) return el('p', {class: 'muted'}, '没有证据');
    const unavailable = items.filter(i => i.available === false);
    const available = items.filter(i => i.available !== false);
    const media = available.filter(i => i.type.startsWith('image/') || i.type.startsWith('video/'));
    const others = available.filter(i => !media.includes(i));
    return el('div', {class: 'evidence'},
      unavailable.length ? el('ul', {class: 'plain evidence-elsewhere'}, unavailable.map(item => el('li', {},
        item.name, ' · sha256 ', el('code', {}, item.sha256), ' · ', item.where))) : null,
      media.length ? el('div', {class: 'gallery'}, media.map(item => el('figure', {}, evidenceView(item), el('figcaption', {}, item.name)))) : null,
      others.map(item => el('details', {class: 'evidence-file'}, el('summary', {}, item.name), evidenceView(item))));
  }

  function numbered(values, kind) {
    if (!values?.length) return el('p', {class: 'muted'}, '无');
    return el('ol', {class: `numbered ${kind}`}, values.map(text => el('li', {}, el('span', {class: 'text'}, text))));
  }

  const testLocation = test => `${test.repo}:${test.path} ${test.name}`;

  // 守护索引：场景沉淀成了哪些测试。测试由项目自己的 CI 运行，看板不运行。
  function guardBlock(guard) {
    if (!guard) return null;
    return section('已沉淀', guard.stale ? el('p', {}, el('span', {class: 'tag old'}, '测试对应旧内容'),
        ' 场景内容在沉淀之后改过，这些测试按旧内容写成。') : null,
      el('ul', {class: 'links'}, guard.tests.map(test => el('li', {class: 'mono'}, testLocation(test)))),
      el('p', {class: 'muted'}, '测试由项目自己的 CI 运行，看板不运行。'));
  }

  const section = (title, ...content) => el('section', {class: 'block'}, el('h3', {}, title), ...content);

  function stateOf(entry) {
    if (entry.kind === 'manual') return {pass: 'pass', fail: 'fail', blocked: 'blocked', changed: 'changed'}[entry.status];
    return entry.status;
  }

  // 结果执行时被 env stop 停着的服务（故障模拟），例如“执行时 stock（库存查询与扣减）已停止”。
  function stoppedServices(entry) {
    if (!entry?.stopped_services?.length) return null;
    return el('p', {class: 'stopped-services'}, entry.stopped_services.map(s => s.text).join('；'));
  }

  // 最近一次未执行：不是结果，不改变状态，只说明谁、什么时候、缺什么。
  // 其他机器（及本机其他检出）上的情况：受阻、跳过与未执行，不改变本看板的状态。
  function elsewhereBlock(items) {
    if (!items?.length) return null;
    return el('section', {class: 'block elsewhere'}, el('h3', {}, '其他机器上的情况'),
      el('ul', {class: 'timeline'}, items.map(item => el('li', {class: 'event'},
        el('div', {class: 'event-head'}, pill(item.kind === 'not-executed' ? 'not-run' : item.kind, item.label),
          el('span', {class: 'muted'}, item.at || ''), el('span', {class: 'muted'}, `${item.by || '未署名'} · ${item.machine}`
            + ` · 分支 ${item.branch} · ${item.environment ? '环境 ' + item.environment : '未记环境'}`)),
        item.reason ? el('p', {class: 'finding'}, causeNote(item), item.reason) : null))),
      el('p', {class: 'muted'}, '这些情况只在产出它的地方算数，不改变这里的状态。'));
  }

  function causeNote(item) {
    if (!item.cause) return null;
    return el('span', {}, `原因类别 ${item.cause} · `,
      item.suspect_defect ? el('strong', {}, '疑似缺陷 · ') : null);
  }

  function notExecutedNote(item) {
    if (!item) return null;
    return el('p', {class: 'not-executed'}, el('strong', {}, '最近一次未执行'),
      `：${item.by || '未署名'}，${item.at}，运行 #${item.run} · `, causeNote(item),
      `${item.finding || ''}（未执行不改变状态）`);
  }

  function heldNote(data) {
    if (!data.held?.length) return null;
    const path = `/p/${encodeURIComponent(config.project)}/attention?checkout=${encodeURIComponent(data.checkout)}`;
    return el('ul', {class: 'not-executed'}, data.held.map(item => el('li', {}, el('strong', {}, '卡住 · '),
      causeNote(item), item.finding, ' · ', el('a', {href: `${path}#attention-${item.attention}`}, `待人处理 #${item.attention}`))));
  }

  // 产出机器、分支与环境：每条记录都写明。
  const origin = entry => `${entry.machine} · 分支 ${entry.branch} · ${entry.environment ? '环境 ' + entry.environment : '未记环境'}`;
  const executorLabel = entry => {
    const session = entry.executor || entry.session;
    return session ? `执行者 ${session}` : entry.executor_label;
  };

  function historyItem(entry) {
    const who = entry.kind === 'manual' ? `复测人 ${entry.marked_by}` :
      // 实现者两种声明方式：--implemented-by 的操作者（内网也显示），--implementer 的会话编号（只在本机响应里有）。
      [entry.independence, entry.implemented_by ? `实现者 ${entry.implemented_by}` : null,
        entry.implementer ? `实现者会话 ${entry.implementer}` : null,
        entry.run ? `运行 #${entry.run}` : null, entry.launch ? `启动 #${entry.launch}` : null,
        executorLabel(entry)].filter(Boolean).join(' · ');
    return el('li', {class: 'event'},
      el('div', {class: 'event-head'}, pill(stateOf(entry), entry.label), el('span', {class: 'muted'}, entry.executed_at),
        el('span', {class: 'muted'}, who), el('span', {class: 'tag branch', title: '这条记录出自的分支'}, entry.branch),
        entry.environment ? el('span', {class: 'tag environment', title: '这条记录所在的环境'}, entry.environment) : null,
        entry.current ? null : el('span', {class: 'tag old'}, '旧内容')),
      el('p', {class: 'origin muted'}, '产出：' + origin(entry)),
      entry.finding ? el('p', {class: 'finding'}, causeNote(entry), entry.finding) : null,
      stoppedServices(entry),
      entry.note ? el('p', {class: 'note'}, '说明：' + entry.note) : null,
      entry.defect ? el('p', {}, '缺陷：', /^https?:/.test(entry.defect) ? el('a', {href: entry.defect, target: '_blank', rel: 'noopener'}, entry.defect) : entry.defect) : null,
      entry.evidence?.length ? el('details', {class: 'event-evidence'}, el('summary', {}, `证据 ${entry.evidence.length} 份`), gallery(entry.evidence)) : null);
  }

  function markCard(data) {
    let verdict = null;
    const defect = el('input', {type: 'text', name: 'defect', placeholder: '缺陷链接或编号'});
    const note = el('textarea', {name: 'note', rows: 3, placeholder: '例如：阻塞原因、需求怎样变了'});
    const defectField = el('label', {class: 'field', hidden: true}, el('span', {}, '缺陷链接', el('em', {}, '可选')), defect);
    const noteField = el('label', {class: 'field'}, el('span', {}, '说明', el('em', {}, '可选')), note);
    // 复核的是“最新执行结果与证据”里显示的那条 Agent 结果（筛选后即符合筛选的最新一条）：提交它的编号与场景指纹，由服务端配对。
    // 环境：缺省为这条结果的环境，可以改选或留空（没有环境的标注只在不按环境筛选时参与推导）。
    const reviewed = data.latest;
    const latestEnvironment = reviewed?.environment || '';
    const names = (data.environments || []).map(e => e.name);
    const environment = el('select', {name: 'environment'}, el('option', {value: '', selected: !latestEnvironment}, '不记环境'),
      ...names.concat(latestEnvironment && !names.includes(latestEnvironment) ? [latestEnvironment] : [])
        .map(name => el('option', {value: name, selected: name === latestEnvironment}, name)));
    // 使用者没动环境选择时不带 environment，由服务端从所复核的结果推导；改选或选“不记环境”时照选的提交。
    let environmentChosen = false;
    environment.addEventListener('change', () => { environmentChosen = true; });
    const environmentField = el('label', {class: 'field'}, el('span', {}, '环境', el('em', {}, '可选')), environment);
    const message = el('p', {class: 'message'});
    const submit = el('button', {type: 'submit', class: 'primary block', disabled: true}, '提交复测结论');
    const choices = VERDICTS.map(([value, label]) => el('button', {type: 'button', class: `verdict ${value}`, role: 'radio', 'aria-checked': 'false',
      onclick: event => {
        verdict = value;
        for (const button of choices) button.setAttribute('aria-checked', String(button === event.currentTarget));
        defectField.hidden = !(value === 'fail' || value === 'blocked');
        submit.disabled = false;
        message.textContent = '';
      }}, label));
    const signer = el('p', {class: 'signed-as', 'data-signer': ''});
    fillSignerLine(signer);
    const form = el('form', {class: 'stack', onsubmit: async event => {
      event.preventDefault();
      if (!verdict) return;
      submit.disabled = true;
      message.textContent = '提交中…';
      try {
        await post('/api/mark', {checkout: data.checkout, scenario: data.key, verdict, by: storedName() || null,
          defect: defectField.hidden ? null : defect.value.trim() || null, note: note.value.trim() || null,
          ...(environmentChosen ? {environment: environment.value || null} : {}),
          result: reviewed?.id ?? null, fingerprint: data.scene.fingerprint});
        await loadBoard();
        await loadDetail(data.key, {keep: true});
      } catch (error) {
        // 页面停留期间场景内容变了：不登记，请测试同学看过新内容再标注。
        message.replaceChildren('提交失败：' + error.message, ...(error.code === 'mark-stale' ? [' ',
          el('button', {type: 'button', class: 'link', onclick: () => loadDetail(data.key, {keep: true})}, '重新查看')] : []));
        submit.disabled = false;
      }
    }}, el('div', {class: 'verdicts', role: 'radiogroup', 'aria-label': '复测结论'}, choices), defectField, noteField, environmentField, signer, submit, message);
    return el('div', {class: 'card mark'}, el('h3', {}, '复测'), el('p', {class: 'muted small'}, '按上面的四要素操作后登记结论；缺陷链接与姓名都可不填。'
      + (reviewed ? `复核的是上面显示的执行结果（${whereText(reviewed)}）。` : '')), form);
  }

  function dispositionCard(data) {
    const current = data.disposition;
    const editable = config.local && data.branch && !data.scene.draft;
    if (!current && !data.other_dispositions.length && !editable) return null;
    const row = (item, other = false) => el('li', {},
      pill(item.kind, (other ? `${item.branch} 上` : '') + DISPOSITIONS[item.kind]),
      el('p', {}, item.reason),
      el('p', {class: 'muted small'}, `${item.by} · ${new Date(item.at).toLocaleString()}`));
    const records = [...(current ? [row(current)] : []), ...data.other_dispositions.map(item => row(item, true))];
    const card = el('section', {class: 'card'}, el('h3', {}, '处置'), records.length ? el('ul', {class: 'todo'}, records) : null);
    if (!editable) return card;
    const kind = el('select', {name: 'kind'}, Object.entries(DISPOSITIONS)
      .map(([value, label]) => el('option', {value, selected: current?.kind === value}, label)));
    const reason = el('textarea', {name: 'reason', rows: 2, required: true}, current?.reason || '');
    const message = el('p', {class: 'message', role: 'status'});
    const submit = el('button', {type: 'submit', class: 'primary'}, current ? '替换处置' : '设置处置');
    const clear = current ? el('button', {type: 'button', onclick: () => save('clear')}, '撤销处置') : null;
    const save = async (action, fields = {}) => {
      submit.disabled = true;
      if (clear) clear.disabled = true;
      message.textContent = '提交中…';
      try {
        const search = new URLSearchParams({checkout: data.checkout});
        await post(`/api/disposition/${action}?${search}`, {keys: [data.key], ...fields});
        await loadBoard();
        await loadDetail(data.key, {keep: true});
      } catch (error) {
        message.textContent = '提交失败：' + error.message;
        submit.disabled = false;
        if (clear) clear.disabled = false;
      }
    };
    card.append(el('form', {class: 'stack', onsubmit: event => {
      event.preventDefault();
      if (!reason.value.trim()) {
        message.textContent = '请填写处置原因';
        return;
      }
      save('set', {kind: kind.value, reason: reason.value});
    }},
    el('label', {class: 'field'}, '处置种类', kind), el('label', {class: 'field'}, '处置原因', reason),
    el('div', {class: 'actions'}, submit, clear), message));
    return card;
  }

  // ---- 草稿审阅：场景详情、批注、同意 ----

  const NOTE_STATUS = {open: '待处理', adopted: '已采纳', rejected: '未采纳'};

  function noteItem(note) {
    return el('li', {}, el('div', {}, note.target === 'file' ? el('span', {class: 'chip'}, '整个文件') : null, ' ', note.text),
      el('div', {class: 'muted small'}, `#${note.id} · ${note.author} · ${note.created_at} · ${NOTE_STATUS[note.status] || note.status}` +
        (note.note ? ` · 处理说明：${note.note}` : '')));
  }

  // 批注表单：target 为场景编号或 'file'。提交后刷新左栏（审阅状态随之变化）与当前右栏。
  function annotationForm({checkout, file, target, placeholder, refresh}) {
    const text = el('textarea', {name: 'text', rows: 4, placeholder, required: true});
    const message = el('p', {class: 'message'});
    const signer = el('p', {class: 'signed-as', 'data-signer': ''});
    fillSignerLine(signer);
    return el('form', {class: 'stack', onsubmit: async event => {
      event.preventDefault();
      if (!displayName()) { message.textContent = '请先填写姓名（右上角“署名”）'; openSigner(); return; }
      if (!text.value.trim()) return;
      try {
        await post('/api/annotate', {checkout, file, target, text: text.value.trim(), by: displayName()});
        await loadBoard();
        await refresh();
      } catch (error) { message.textContent = '提交失败：' + error.message; }
    }}, el('label', {class: 'field'}, el('span', {}, '批注内容'), text), signer, el('button', {type: 'submit', class: 'primary block'}, '提交批注'), message);
  }

  function annotationCard(data) {
    const list = data.annotations?.length ? el('ul', {class: 'notes'}, data.annotations.map(noteItem))
      : el('p', {class: 'muted small'}, '还没有批注');
    return el('div', {class: 'card'}, el('h3', {}, '批注'),
      el('p', {class: 'muted small'}, '对照检查清单发现问题时写批注，开发者的会话按批注修订场景；有未处理的批注时不能同意。'), list,
      annotationForm({checkout: data.checkout, file: data.scene.file, target: data.scene.id,
        placeholder: '写明哪一条要怎样改，例如：预期缺少具体金额', refresh: () => loadDetail(data.key, {keep: true})}));
  }

  // 同意记录：只有自己的同意带“撤销”。
  function approvalList(approvals, checkout, refresh, message) {
    const me = displayName();
    if (!approvals.length) return el('p', {class: 'muted small'}, '当前内容还没有人同意');
    return el('ul', {class: 'approvals'}, approvals.map(a => el('li', {},
      el('span', {class: 'pill draft-approved'}, '同意'), el('strong', {}, a.by), el('span', {class: 'muted small'}, a.at),
      a.by === me ? el('button', {type: 'button', class: 'link', onclick: async () => {
        try { await post('/api/unapprove', {checkout, approval: a.id, by: storedName() || null}); await loadBoard(); await refresh(); }
        catch (error) { message.textContent = '撤销失败：' + error.message; }
      }}, '撤销我的同意') : null)));
  }

  function approveCard(data, notice) {
    const review = data.draft;
    const active = review.approvals.filter(a => a.active);
    const mine = active.some(a => a.by === displayName());
    const blocked = review.state === 'annotated';
    const message = el('p', {class: 'message'}, notice || '');
    const signer = el('p', {class: 'signed-as', 'data-signer': ''});
    fillSignerLine(signer);
    const refresh = () => loadDetail(data.key, {keep: true});
    const button = el('button', {type: 'button', class: 'primary block', disabled: blocked || mine, onclick: async () => {
      const by = approverName(message);
      if (by === undefined) return;
      button.disabled = true;
      message.textContent = '提交中…';
      try {
        const result = await post('/api/approve', {checkout: data.checkout, file: data.scene.file, scenario: data.scene.id,
          fingerprint: data.scene.fingerprint, by});
        await loadBoard();
        const next = nextPending(data.scene.file, data.key);
        const done = `已同意 ${data.scene.id}（${result.approved_by}）`;
        if (next) select(next, {fromHash: true, notice: `${done}，已打开 ${data.scene.file} 的下一条待审场景`});
        else await loadDetail(data.key, {keep: true, notice: `${done}；${data.scene.file} 没有待审场景`});
      } catch (error) { message.textContent = '同意失败：' + error.message; button.disabled = blocked || mine; }
    }}, mine ? '你已同意' : '同意');
    return el('div', {class: 'card approve-card'}, el('h3', {}, '同意'),
      approvalList(active, data.checkout, refresh, message),
      blocked ? el('p', {class: 'hint'}, '有未处理的批注，暂时不能同意：等开发者的会话按批注修订或说明不采纳后再审阅。') : null,
      signer, button, message);
  }

  function rulesBlock(rules) {
    const items = (rules || []).map(rule => rule.html
      ? el('details', {class: 'rule'}, el('summary', {}, `${rule.document} › ${rule.title}`), el('div', {class: 'markdown', html: rule.html}))
      : el('p', {class: 'muted small'}, `${rule.ref}：${rule.problem}`));
    return section('SOP 规则原文', items.length ? items : el('p', {class: 'muted'}, '场景没有 refs，无法对照 SOP 规则原文'));
  }

  function checklistBlock(items) {
    return section('审阅检查清单', el('ol', {class: 'checklist'}, items.map(text => el('li', {}, text))),
      el('p', {class: 'muted small'}, '逐项核对：有问题写批注；都没有问题时点「同意」。'));
  }

  function reviewHistory(data) {
    const events = data.draft.approvals.map(a => ({at: a.at, node: el('li', {class: 'event'}, el('div', {class: 'event-head'},
      pill(a.active ? 'draft-approved' : 'skip', a.active ? '同意' : a.revoked_at ? '已撤销的同意' : '旧内容上的同意（已失效）'),
      el('span', {class: 'muted'}, a.at), el('span', {class: 'muted'}, a.by)),
      a.revoked_at ? el('p', {class: 'muted small'}, `撤销于 ${a.revoked_at}`) : null)}))
      .concat(data.annotations.map(note => ({at: note.created_at, node: el('li', {class: 'event'}, el('div', {class: 'event-head'},
        pill(note.status === 'open' ? 'draft-annotated' : 'skip', note.target === 'file' ? '文件级批注' : '批注'),
        el('span', {class: 'muted'}, note.created_at), el('span', {class: 'muted'}, `${note.author} · ${NOTE_STATUS[note.status] || note.status}`)),
        el('p', {}, note.text))})))
      .sort((a, b) => (a.at < b.at ? 1 : a.at > b.at ? -1 : 0));
    return el('details', {class: 'block history'}, el('summary', {}, el('h3', {}, '审阅记录'), el('span', {class: 'muted'}, `${events.length} 条`)),
      events.length ? el('ul', {class: 'timeline'}, events.map(e => e.node)) : el('p', {class: 'muted'}, '没有记录'));
  }

  // 草稿场景详情：路径（点哪一级打开哪一级的面板）、四要素、SOP 规则原文、检查清单、批注、同意、审阅记录；没有复测表单。
  function draftDetail(data, notice) {
    const scene = data.scene, review = data.draft;
    const reason = review.state === 'approved' ? `同意人：${review.approvers.join('、')}`
      : review.state === 'annotated' ? '有未处理的批注' : '当前内容还没有人同意';
    return el('div', {class: 'detail-grid single'}, el('div', {class: 'main'},
      el('nav', {class: 'crumbs', 'aria-label': '草稿路径'},
        el('button', {type: 'button', class: 'crumb', title: '打开文件面板', onclick: () => openPanel(scene.file)}, scene.file),
        el('span', {}, '›'),
        el('button', {type: 'button', class: 'crumb', title: '打开节点面板', onclick: () => openPanel(scene.file, scene.node)},
          `${scene.node} ${scene.node_title || ''}`)),
      el('h1', {}, scene.title),
      el('div', {class: 'meta'}, el('span', {class: 'sid big'}, data.key),
        el('span', {class: 'chip'}, scene.priority), el('span', {class: 'chip'}, '入口 ' + scene.verify),
        el('span', {class: 'chip'}, scene.polarity === 'positive' ? '正向' : '反向' + (scene.negative_type ? ' · ' + scene.negative_type : '')),
        el('span', {class: 'chip'}, '角色 ' + scene.actor), pill('draft', '草稿')),
      el('div', {class: `banner draft-${review.state}`}, pill(`draft-${review.state}`, review.label), el('span', {class: 'reason'}, reason),
        el('span', {class: 'muted small'}, '草稿确认后才进入执行')),
      inflightBlock(data.inflight_elsewhere, data.key),
      ...contentSections(scene),
      rulesBlock(data.rules),
      checklistBlock(data.checklist),
      annotationCard(data),
      approveCard(data, notice),
      reviewHistory(data)));
  }

  function contentSections(scene) {
    return [section('起点', scene.initial_state?.length ? el('ul', {class: 'plain'}, scene.initial_state.map(t => el('li', {}, t))) : el('p', {class: 'muted'}, '无')),
      section('步骤', numbered(scene.steps, 'steps')),
      section('预期', numbered(scene.expected, 'expected')),
      section('禁止', numbered(scene.forbidden_effects, 'forbidden'))];
  }

  // ---- 草稿审阅：文件面板与节点面板 ----

  async function loadPanel({keep = false, notice = null} = {}) {
    const panel = board.panel;
    if (!panel) return;
    const pane = $('#detail');
    let data;
    try { data = await api('/api/draft?' + query({file: panel.file})); }
    catch (error) {
      if (board.panel === panel) pane.replaceChildren(el('div', {class: 'empty'}, el('p', {class: 'finding'}, error.message)));
      return;
    }
    if (board.panel !== panel || data.checkout !== board.data.checkout) return;
    const top = pane.scrollTop;
    pane.replaceChildren(el('div', {class: 'detail-grid single'}, el('div', {class: 'main'},
      panel.node ? nodePanel(data, panel.node, notice) : filePanel(data, notice))));
    pane.scrollTop = keep ? top : 0;
  }

  const countOf = (rows, state) => rows.filter(row => row.review === state).length;
  const rowsProgress = rows => ({total: rows.length, pending: countOf(rows, 'pending'), annotated: countOf(rows, 'annotated'), approved: countOf(rows, 'approved')});

  function filePanel(data, notice) {
    const p = data.progress;
    const fileOpen = data.open_annotations.filter(a => a.target === 'file').length;
    const blockers = [p.pending ? `待审 ${p.pending} 条` : null, p.annotated ? `有批注 ${p.annotated} 条` : null,
      fileOpen ? `文件级批注未处理 ${fileOpen} 条` : null].filter(Boolean);
    const refresh = () => loadPanel({keep: true});
    return [
      el('div', {class: 'crumbs'}, el('span', {}, data.file)),
      el('h1', {}, data.file, ' ', pill('draft', '草稿')),
      notice ? el('p', {class: 'notice'}, notice) : null,
      section('需求说明', el('p', {}, data.requirement || '—'), el('p', {class: 'muted small'}, `版本 ${data.version ?? '—'}`)),
      section('来源', data.sources?.length ? el('ul', {class: 'plain'}, data.sources.map(s =>
        el('li', {}, `${s.ref}（版本 ${s.version}，确认人 ${s.confirmed_by}）`))) : el('p', {class: 'muted'}, '无')),
      section('审阅进度', el('p', {class: 'progress-line'}, `${progressText(p)}（共 ${data.total} 条）`),
        el('ul', {class: 'node-list'}, data.nodes.map(node => el('li', {},
          el('button', {type: 'button', class: 'link-row', onclick: () => openPanel(data.file, node.id)},
            el('span', {class: 'nid'}, node.id), el('span', {class: 'ntitle'}, node.title), progressTag(rowsProgress(node.scenarios))))))),
      data.ready
        ? el('div', {class: 'banner draft-approved'}, pill('draft-approved', '可以确认'),
          el('span', {class: 'reason'}, '全部场景已同意，没有未处理的批注；由开发者的会话运行确认命令。'),
          config.local && data.command ? el('code', {class: 'command'}, data.command) : null)
        : el('div', {class: 'banner draft'}, pill('draft', '还不能确认'), el('span', {class: 'reason'}, blockers.join('；'))),
      el('div', {class: 'card'}, el('h3', {}, '文件级批注'),
        el('p', {class: 'muted small'}, '针对整个文件的意见（例如漏掉的场景）。文件级批注不影响单条场景的同意，但处理完之前不能确认。'),
        data.annotations.length ? el('ul', {class: 'notes'}, data.annotations.map(noteItem)) : el('p', {class: 'muted small'}, '还没有文件级批注'),
        annotationForm({checkout: data.checkout, file: data.file, target: 'file', placeholder: '写明整个文件缺什么或要怎样改', refresh})),
    ];
  }

  function nodePanel(data, nodeId, notice) {
    const node = data.nodes.find(n => n.id === nodeId);
    if (!node) return [el('p', {class: 'finding'}, `${data.file} 中没有节点 ${nodeId}`)];
    const pending = node.scenarios.filter(s => s.review === 'pending');
    const annotated = node.scenarios.filter(s => s.review === 'annotated');
    const message = el('p', {class: 'message'}, notice || '');
    const signer = el('p', {class: 'signed-as', 'data-signer': ''});
    fillSignerLine(signer);
    const refresh = () => loadPanel({keep: true});
    const button = el('button', {type: 'button', class: 'primary block', disabled: !pending.length, onclick: async () => {
      const by = approverName(message);
      if (by === undefined) return;
      button.disabled = true;
      message.textContent = '提交中…';
      try {
        const result = await post('/api/approve', {checkout: data.checkout, file: data.file, node: node.id, by,
          fingerprints: Object.fromEntries(node.scenarios.map(s => [s.id, s.fingerprint]))});
        const text = [result.approved.length ? `已同意 ${result.approved.join('、')}（${result.approved_by}）` : '没有新同意的场景',
          ...result.skipped.map(s => `跳过 ${s.scenario}：${s.reason}`)].join('；');
        await loadBoard();
        await loadPanel({keep: true, notice: text});
      } catch (error) { message.textContent = '同意失败：' + error.message; button.disabled = false; }
    }}, pending.length ? `同意本组 ${pending.length} 条待审场景` : '本组没有待审场景');
    return [
      el('nav', {class: 'crumbs', 'aria-label': '草稿路径'},
        el('button', {type: 'button', class: 'crumb', title: '打开文件面板', onclick: () => openPanel(data.file)}, data.file),
        el('span', {}, '›'), el('span', {}, node.id)),
      el('h1', {}, `${node.id} ${node.title}`),
      el('div', {class: 'meta'}, el('span', {class: 'chip'}, '角色 ' + node.actor), el('span', {class: 'chip'}, '入口 ' + node.entry),
        progressTag(rowsProgress(node.scenarios))),
      el('div', {class: 'card approve-card'}, el('h3', {}, '同意本组'),
        el('p', {class: 'muted small'}, '逐条读完下面每条场景的四要素后再同意；同意逐条记录，可以逐条撤销自己的同意。'),
        annotated.length ? el('ul', {class: 'skip-list'}, annotated.map(s => el('li', {}, `将跳过 ${s.id}：有未处理的批注`))) : null,
        signer, button, message),
      ...node.scenarios.map(scene => el('article', {class: 'scenario-card'},
        el('div', {class: 'event-head'}, pill(`draft-${scene.review}`, scene.label),
          el('button', {type: 'button', class: 'crumb', title: '打开场景详情（批注、规则原文与检查清单）', onclick: () => select(scene.key, {fromHash: true})}, scene.id),
          el('strong', {}, scene.title)),
        approvalList(scene.approvals, data.checkout, refresh, message),
        ...contentSections(scene))),
    ];
  }

  function localCard(data) {
    if (!config.local) return null;
    const message = el('p', {class: 'message'});
    const call = (path, body, done) => async event => {
      const button = event.currentTarget;
      button.disabled = true;
      message.textContent = '已提交…';
      try { message.textContent = done(await post(path, body)); }
      catch (error) { message.textContent = '失败：' + error.message; }
      finally { button.disabled = false; }
    };
    const action = (label, hint, handler, disabled) => el('button', {type: 'button', class: 'action', disabled, onclick: handler},
      el('strong', {}, label), el('span', {}, hint));
    // 声明了多个环境时先选在哪个环境重跑；只声明一个时缺省用它。
    const declared = (data.environments || []).filter(e => e.declared !== false);
    const environment = declared.length > 1 ? el('select', {'aria-label': '重跑的环境'}, el('option', {value: ''}, '选择环境'),
      ...declared.map(e => el('option', {value: e.name}, e.name + (e.about ? `（${e.about}）` : '')))) : null;
    const rerun = event => {
      if (environment && !environment.value) { message.textContent = '先选择在哪个环境重跑'; return; }
      return call('/api/launch', {checkout: data.checkout, scenario: data.key, environment: environment ? environment.value : null},
        r => `已在环境 ${r.launch.environment} 启动无头会话 #${r.launch.id}，结果会回到这里；进度见运行记录`)(event);
    };
    return el('div', {class: 'card'}, el('h3', {}, '本机操作'),
      environment ? el('label', {class: 'field'}, el('span', {}, 'AI 重跑的环境'), environment) : null,
      el('div', {class: 'actions'},
        action('AI 重跑此场景', '启动无头会话经真实入口执行', rerun),
        action('沉淀', data.state.distill ? '启动沉淀会话写测试并登记进守护索引' : '需要当前状态为通过且满足待沉淀条件', call('/api/distill', {checkout: data.checkout, scenario: data.key},
          r => `已启动沉淀会话 #${r.launch.id}`), !data.state.distill)),
      message);
  }

  // ---- 别处在改：别的机器或检出里相对线上分支进行中的改动，内容与这里不同 ----

  const inflightWho = item => `${item.by || '未署名'} · ${item.machine} · 分支 ${item.branch}（${item.change}，${item.at}）`;

  // 一版内容：规则是原文，场景是标题与四要素。
  function inflightContent(kind, version) {
    if (kind === 'rule') return el('pre', {class: 'rule-text'}, version.content || '');
    return el('div', {class: 'version'}, el('p', {}, el('strong', {}, version.title || '')), ...contentSections(version.content || {}));
  }

  // 别处也在改这条规则或场景：先列出谁在哪里改的，再取各版内容（线上的那一版、别处的各版），收起显示。
  // 对方各版与线上的那一版：读 /api/inflight，每版一个可展开的小节。
  function inflightVersions(target) {
    const versions = el('div', {class: 'versions'}, el('p', {class: 'muted'}, '正在读取对方的内容…'));
    api('/api/inflight?' + query({target})).then(data => {
      const version = (label, item) => el('details', {}, el('summary', {}, label), inflightContent(data.kind, item));
      versions.replaceChildren(
        ...data.others.map(other => version(inflightWho(other), other)),
        ...(data.online ? [version(`线上的那一版（分支 ${data.online.source.branch} · 提交 ${data.online.source.commit}，${data.online.source.committed_at}）`, data.online)] : []));
    }).catch(error => versions.replaceChildren(el('p', {class: 'finding'}, error.message)));
    return versions;
  }

  function inflightBlock(people, target) {
    if (!people?.length) return null;
    return el('section', {class: 'block inflight'}, el('h3', {}, '别处也在改'),
      el('p', {}, '下面这些分支上的内容与这里不同，还没有合并进线上分支；合并分支前由人决定取哪一版。'), inflightVersions(target));
  }

  // 概况里两边都改了的规则：点开时才读对方那版与线上的那一版。
  function inflightRuleDetails(rule) {
    const details = el('details', {}, el('summary', {}, '展开对方那版与线上的那一版'));
    details.addEventListener('toggle', () => {
      if (details.open && details.children.length === 1) details.append(inflightVersions(rule));
    });
    return details;
  }

  // 工作台概况里的口径存疑：还有几条等人决定、几条已决定等写回业务 SOP。
  function doubtsOverview(counts) {
    if (!counts || !(counts.open || counts.decided)) return null;
    return el('section', {class: 'block'}, el('h3', {}, '口径存疑'),
      el('p', {}, `${counts.open || 0} 条等人决定，${counts.decided || 0} 条已决定、等写回业务 SOP。`,
        el('a', {href: `/p/${encodeURIComponent(board.data.project)}/rules#doubts`}, '到“线上口径”页处理')));
  }

  // 工作台概况里的“别处在改”：别的分支在改多少，以及与这里相交的地方。
  function inflightOverview(data) {
    // 没有比较的底（没有声明线上分支，或读不到）时写明不知道的原因。
    if (!data?.others?.length) return data?.note ? el('section', {class: 'block inflight'}, el('h3', {}, '别处在改'), el('p', {class: 'muted'}, '不知道。' + data.note)) : null;
    const scene = key => board.data.items[key]
      ? el('a', {href: '#' + encodeURIComponent(key), onclick: event => { event.preventDefault(); select(key, {fromHash: true}); }}, key) : key;
    const list = values => values.flatMap((value, index) => index ? ['、', value] : [value]);
    const branches = people => [...new Set(people.map(p => p.branch))].join('、');
    const crossing = [
      ...data.both.map(item => el('li', {}, `两边都改了${item.kind === 'rule' ? '规则' : '场景'} `,
        item.kind === 'rule' ? item.target : scene(item.target), `（${item.title}）：分支 ${branches(item.others)}`,
        item.kind === 'rule' ? inflightRuleDetails(item.target) : null)),
      ...data.theirs_rule.map(item => el('li', {}, `分支 ${branches(item.others)} 改了规则 ${item.rule}，这里在这条规则下新增或改过场景：`,
        ...list(item.scenarios.map(scene)))),
      ...data.mine_rule.map(item => el('li', {}, `这里改了规则 ${item.rule}，分支 ${branches(item.scenarios)} 在这条规则下新增或改过场景：`,
        item.scenarios.map(s => s.scenario).join('、')))];
    return el('section', {class: 'block inflight'}, el('h3', {}, '别处在改'),
      el('ul', {class: 'plain'}, data.others.map(group => el('li', {},
        `${group.by || '未署名'} · ${group.machine} · 分支 ${group.branch}：规则 ${group.rules} 条、场景 ${group.scenarios} 条（${group.at}）`))),
      crossing.length ? [el('p', {}, '与这里的改动相交：'), el('ul', {class: 'plain'}, crossing),
        el('p', {class: 'muted'}, '两边都改了的规则在这里或“业务 SOP”页展开对方那版，场景在各自的详情里展开；合并分支前运行 sop-board inflight conflicts。')]
        : el('p', {class: 'muted'}, '与这里的改动没有相交。'));
  }

  // 场景相对上线记录的位置：上线遗留、已上线（有通过或上线后有新结果）、口径变更（上一版上线过）；新增的不显示。
  function releaseNote(data) {
    const release = data.state.release, leftover = data.disposition ? null : data.state.leftover;
    if (!release) return null;
    const link = el('a', {href: `/p/${encodeURIComponent(config.project)}/releases#release-${release.id}`}, `上线 #${release.id} ${release.name}`);
    if (leftover) return el('div', {class: 'banner shipped'}, pill('shipped', leftover.label), el('span', {class: 'reason'},
      '随 ', link, `（${release.at}）上线，上线之后没有新的结果。不在待验范围里，也不算 Agent 的通过；补验用 --scope shipped，或在下面执行、标注。`));
    if (release.changed) return el('p', {class: 'muted'}, '口径变更：上一版随 ', link, `（${release.at}）上线，当时${release.label}；现在的内容还没有上线。`);
    return el('p', {class: 'muted'}, '已上线：现在的内容随 ', link, `（${release.at}）上线，当时${release.label}。`);
  }

  async function loadDetail(key, {keep = false, notice = null} = {}) {
    const pane = $('#detail');
    const checkout = board.data.checkout;
    let data;
    try { data = await api('/api/scenario?' + query({key})); }
    catch (error) {
      if (board.selected === key && board.data.checkout === checkout) {
        pane.replaceChildren(el('div', {class: 'empty'}, el('p', {class: 'finding'}, error.message)));
      }
      return;
    }
    if (board.selected !== key || board.data.checkout !== checkout || data.checkout !== checkout) return;
    const scene = data.scene;
    const latest = data.latest;
    const current = data.history.filter(h => h.current);
    const top = pane.scrollTop;
    if (scene.draft) {
      pane.replaceChildren(draftDetail(data, notice));
      const disposition = dispositionCard(data);
      if (disposition) pane.append(disposition);
      pane.scrollTop = keep ? top : 0;
      return;
    }
    const main = el('div', {class: 'main'},
      el('div', {class: 'crumbs'}, scene.file, el('span', {}, '›'), `${scene.node} ${scene.node_title || ''}`),
      el('h1', {}, scene.title),
      el('div', {class: 'meta'}, el('span', {class: 'sid big'}, data.key),
        el('span', {class: 'chip'}, scene.priority), el('span', {class: 'chip'}, '入口 ' + scene.verify),
        el('span', {class: 'chip'}, scene.polarity === 'positive' ? '正向' : '反向' + (scene.negative_type ? ' · ' + scene.negative_type : '')),
        el('span', {class: 'chip'}, '角色 ' + scene.actor)),
      el('div', {class: `banner ${data.state.state}`}, pill(data.state.state, data.state.label),
        data.state.at ? el('span', {class: 'tag branch', title: '状态所取记录的分支、环境与时间'}, whereText(data.state)) : null,
        el('span', {class: 'reason'}, data.state.reason || ''), data.state.review ? el('span', {class: 'tag review'}, '待人工复核') : null,
        data.disposition ? pill(data.disposition.kind, DISPOSITIONS[data.disposition.kind]) : null,
        data.state.distill ? el('span', {class: 'tag distill'}, '待沉淀') : null,
        data.state.guard ? el('span', {class: 'tag guard'}, '已沉淀') : null,
        data.state.guard?.stale ? el('span', {class: 'tag old'}, '测试对应旧内容') : null),
      releaseNote(data),
      filterText(data.filters) ? el('p', {class: 'muted'}, `筛选：${filterText(data.filters)}（状态与历史只用符合条件的结论）`) : null,
      heldNote(data),
      notExecutedNote(data.not_executed),
      dispositionCard(data),
      elsewhereBlock(data.elsewhere),
      inflightBlock(data.inflight_elsewhere, data.key),
      ...contentSections(scene),
      guardBlock(data.state.guard),
      section('最新执行结果与证据', latest ? el('div', {},
        el('div', {class: 'event-head'}, pill(stateOf(latest), latest.label), el('span', {class: 'muted'}, latest.executed_at),
          executorLabel(latest) ? el('span', {class: 'muted'}, executorLabel(latest)) : null,
          el('span', {class: 'tag branch'}, latest.branch),
          latest.environment ? el('span', {class: 'tag environment'}, latest.environment) : null),
        el('p', {class: 'origin muted'}, '产出：' + origin(latest)),
        latest.actual ? el('p', {}, latest.actual) : null,
        latest.finding ? el('p', {class: 'finding'}, causeNote(latest), latest.finding) : null,
        stoppedServices(latest),
        gallery(latest.evidence)) : el('p', {class: 'muted'}, '当前内容还没有执行结果')),
      markCard(data),
      localCard(data),
      el('details', {class: 'block history'}, el('summary', {}, el('h3', {}, '历史'), el('span', {class: 'muted'}, `${data.history.length} 条，当前内容 ${current.length} 条`)),
        data.history.length ? el('ul', {class: 'timeline'}, data.history.map(historyItem)) : el('p', {class: 'muted'}, '没有记录')));
    // 单栏：从上到下依次是 标题与徽标、状态与原因、四要素、最新结果与证据、复测标注、本机按钮、历史（设计“看板”一节的 1→7）。
    pane.replaceChildren(el('div', {class: 'detail-grid single'}, main));
    pane.scrollTop = keep ? top : 0;
  }

  // 百分比与报告一致：恰为 .5 时取偶数（同 Python 的 {:.0%}）。
  const percent = value => { const x = value * 100, r = Math.round(x); return r - x === 0.5 && r % 2 ? r - 1 : r; };
  const ratio = item => item.denominator ? `${item.numerator}/${item.denominator}（${percent(item.value)}%）` : '—';

  // 声明的环境：名称、业务说明与是否由看板启停；业务记录里出现过、本机没有声明的环境另外标出。
  function environmentsBlock(environments) {
    if (!environments?.length) return null;
    return el('p', {class: 'muted environments'}, '环境：', environments.map((e, i) => el('span', {},
      i ? '、' : '', el('strong', {}, e.name),
      e.local ? '（看板拉起）' : e.declared === false ? '（本机没有声明，出现在业务记录里）' : '（看板不启停）',
      e.about ? `：${e.about}` : '')));
  }

  // 当前分支的本机环境里各服务的状态与业务说明，只在本机页面显示（内网接口不返回 environment）。
  function servicesBlock(environment) {
    if (!config.local || !environment?.services?.length) return null;
    const ENV = {ready: '就绪', starting: '启动中', failed: '启动失败', stopped: '未运行'};
    const tone = {running: 'pass', stopped: 'skip', absent: 'not-run', crashed: 'fail', unreported: 'blocked', down: 'skip'};
    return el('section', {class: 'block services'}, el('h3', {}, `分支 ${branchName(board.data.branch)} 的服务（环境“${environment.name || '本机'}”${ENV[environment.state] || environment.state}）`),
      el('ul', {class: 'service-list'}, environment.services.map(s => el('li', {},
        pill(tone[s.state] || 'skip', s.label), el('span', {class: 'mono'}, ' ' + s.name), el('span', {class: 'muted'}, `（${s.about}）`),
        s.stoppable ? el('span', {class: 'tag'}, '可停') : null))));
  }

  // 环境当前由哪个分支上的哪些运行与身份在用、排队的会话，只在本机页面显示。
  function occupancyBlock(environment) {
    if (!config.local || !environment?.holder) return null;
    const {holder, waiting = []} = environment;
    const runs = holder.runs || [];
    const owner = runs.length
      ? el('p', {}, `环境正由分支 ${holder.branches.join('、')} 使用：` + runs.map(r => `运行 #${r.run}` + (r.identities.length ? `（${r.identities.join('、')}）` : '')).join('；'))
      : el('p', {class: 'muted'}, '环境空闲：没有运行在用。');
    const queue = waiting.length
      ? el('ol', {class: 'queue-list'}, waiting.map(w => el('li', {},
          `分支 ${w.branch} · 会话 ${w.session}` + (w.identities.length ? ` · 身份 ${w.identities.join('、')}` : '')
          + ` · 已等 ${w.waited} 秒` + (w.waiting ? '' : '（暂时断开，保留位置）'))))
      : el('p', {class: 'muted'}, '没有排队的会话。');
    return el('section', {class: 'block occupancy'}, el('h3', {}, `环境“${environment.name || '本机'}”的占用与排队`), owner, queue);
  }

  // 等人处理的产品备注：有不符报告或运行提出、未经人确认时提示去备注页。
  function notesHint(notes) {
    if (!notes || !(notes.disputed || notes.unconfirmed)) return null;
    const parts = [notes.disputed ? `${notes.disputed} 条有不符报告` : null,
      notes.unconfirmed ? `${notes.unconfirmed} 条是运行提出、未经人确认的` + (notes.expired ? `（其中 ${notes.expired} 条已停止下发）` : '') : null];
    return el('p', {class: 'notice'}, `产品备注等人处理：${parts.filter(Boolean).join('，')}。`,
      el('a', {href: `/p/${encodeURIComponent(config.project)}/notes`}, '去备注页处理'));
  }

  function renderOverview() {
    const pane = $('#detail');
    const {counts, total, items} = board.data;
    const tile = (state, label) => el('button', {type: 'button', class: `tile ${state}`,
      onclick: () => { board.filter = state; renderFilters(); renderTree(); }},
      el('strong', {}, counts.disposed[state] ?? counts[state] ?? 0), el('span', {}, label));
    const urgent = Object.entries(items).filter(([, item]) => !item.disposition && !item.leftover && ['fail', 'blocked', 'changed'].includes(item.state));
    const releases = board.data.releases || [], spread = board.data.iteration;
    const {agent_confirm_rate, agent_review_coverage, review_undecided} = board.data.stats;
    pane.replaceChildren(el('div', {class: 'overview'},
      el('div', {}, el('h1', {}, `${branchName(board.data.branch)} · ${releases.length ? board.data.scope.label + ' ' : ''}${total} 条场景`),
        el('p', {class: 'muted'}, `产品 ${board.data.product.name}` + (board.data.product.shared ? '（共享库' + (board.data.product.database ? ' ' + board.data.product.database : '') + '）' : '（本机）')
          + ` · 本机 ${board.data.machine}`),
        filterText(board.data.filters) ? el('p', {}, `筛选：${filterText(board.data.filters)}，状态、计数与统计只用符合条件的结论。`) : null,
        releases.length ? el('p', {}, `最近一次上线 #${releases[0].id} ${releases[0].name}（${releases[0].at}）。`
          + `本迭代 ${spread.new + spread.changed} 条（新增 ${spread.new}、口径变更 ${spread.changed}），已上线 ${spread.shipped} 条；左栏“本迭代 / 全部”可切换。`,
          el('a', {href: `/p/${encodeURIComponent(config.project)}/releases`}, '上线记录')) : null,
        environmentsBlock(board.data.environments),
        board.data.guard_index ? el('p', {class: 'finding'}, '守护索引不合格：' + board.data.guard_index.problem) : null,
        notesHint(board.data.notes),
        el('p', {class: 'muted'}, '从左侧选择场景查看四要素、证据并复测。状态取场景当前内容上最新的结论，旁边标出分支、环境与时间；代码改动不改变场景状态。')),
      el('div', {class: 'tiles'}, [['fail', '失败'], ['blocked', '受阻'], ['changed', '需求变更'],
        ['not-run', '未执行'], ['pass', '通过'], ...(counts.shipped ? [['shipped', '已上线']] : []), ['review', '待人工复核'], ['distill', '待沉淀'],
        ['human', '由人验收'], ['shelved', '搁置']].map(([s, l]) => tile(s, l))),
      el('p', {class: 'muted metrics'}, `Agent 独立通过的人工确认率 ${ratio(agent_confirm_rate)} · 复核覆盖 ${ratio(agent_review_coverage)}`
        + ` · 未决：阻塞 ${review_undecided.blocked}，需求变更 ${review_undecided.changed}`),
      servicesBlock(board.data.environment),
      occupancyBlock(board.data.environment),
      inflightOverview(board.data.inflight),
      doubtsOverview(board.data.doubts),
      el('section', {class: 'block'}, el('h3', {}, `需要处理（${urgent.length}）`),
        urgent.length ? el('ul', {class: 'todo'}, urgent.map(([key, item]) => el('li', {},
          el('div', {class: 'row selectable', onclick: () => select(key, {fromHash: true})},
            el('span', {class: `dot ${item.state}`}), el('span', {class: 'sid'}, key), el('span', {class: 'stitle'}, item.title),
            el('span', {class: 'reason'}, item.label + (item.reason ? '：' + item.reason : ''))))))
          : el('p', {class: 'muted'}, '没有失败、受阻或需求变更的场景'))));
  }

  function showWorkbenchLocation({restoreScroll = false} = {}) {
    const key = decodeURIComponent(location.hash.slice(1));
    const panel = parsePanel(key);
    if (panel && isDraftFile(panel.file)) openPanel(panel.file, panel.node);
    else if (key && board.data.items[key]) select(key, {fromHash: !restoreScroll, initial: true});
    else renderOverview();
  }

  async function startWorkbench() {
    $('#search').addEventListener('input', event => { board.search = event.target.value; renderTree(); });
    // 首次读取失败（例如连不上共享库）时每 15 秒重试，恢复后照常显示。
    while (true) {
      try { await loadBoard(); break; }
      catch (error) { await new Promise(resolve => setTimeout(resolve, 15000)); }
    }
    const tree = $('#tree');
    const scrollKey = () => `sop-board:tree-scroll:${config.project}:${board.data.checkout}`;
    const saved = sessionStorage.getItem(scrollKey());
    const reloading = performance.getEntriesByType('navigation')[0]?.type === 'reload';
    const restoreScroll = saved !== null && (reloading || !location.hash);
    showWorkbenchLocation({restoreScroll});
    if (restoreScroll) tree.scrollTop = Number(saved);
    const saveScroll = () => sessionStorage.setItem(scrollKey(), String(tree.scrollTop));
    tree.addEventListener('scroll', saveScroll, {passive: true});
    window.addEventListener('pagehide', saveScroll);
    window.addEventListener('hashchange', () => {
      const next = decodeURIComponent(location.hash.slice(1));
      const target = parsePanel(next);
      if (target) {
        if (isDraftFile(target.file) && !(board.panel && board.panel.file === target.file && board.panel.node === target.node)) openPanel(target.file, target.node);
      } else if (next && next !== board.selected && board.data.items[next]) select(next, {fromHash: true});
    });
    setInterval(() => loadBoard().catch(() => {}), 15000);
  }

  // ---- 业务 SOP ----

  const docs = {data: null, filter: null, search: '', selected: null};
  const ANSWER = {answered: ['pass', '已答复'], open: ['warn', '待答复']};

  function docOutline(doc) {
    // 把节组织成：概览（0、1 级）+ 2 级分组（含其下 3 级）+ 无上级的 3 级。
    const overview = [], items = [];
    let parent = null;
    doc.sections.forEach((section, index) => {
      if (section.level <= 1) { overview.push(index); parent = null; return; }
      if (section.level === 2) { parent = {index, children: []}; items.push(parent); return; }
      if (parent) parent.children.push(index); else items.push({index, children: []});
    });
    return {overview, items};
  }

  const sectionKey = (doc, index) => `${doc.name}::${doc.sections[index].anchor}`;
  const shortTitle = title => title.replace(/^标题[:：]\s*/, '');

  function docMatches(doc, index) {
    const section = doc.sections[index];
    if (docs.filter && section.answer !== docs.filter) return false;
    const text = docs.search.trim().toLowerCase();
    return !text || section.title.toLowerCase().includes(text);
  }

  function docRow(doc, index, label) {
    const section = doc.sections[index];
    const key = sectionKey(doc, index);
    const answer = ANSWER[section.answer];
    return el('div', {class: 'row selectable' + (docs.selected === key ? ' selected' : ''), role: 'treeitem', tabindex: 0, 'data-key': key,
      onclick: () => selectSection(key), onkeydown: event => {
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); moveSelection($('#tree'), event.currentTarget, event.key === 'ArrowDown' ? 1 : -1); }
      }},
      answer ? el('span', {class: `dot ${answer[0]}`, title: answer[1]}) : el('span', {class: 'dot hollow'}),
      el('span', {class: 'stitle', title: label || shortTitle(section.title)}, label || shortTitle(section.title)),
      section.inflight_elsewhere?.length ? el('span', {class: 'tag inflight',
        title: '别处也在改这条规则：' + section.inflight_elsewhere.map(inflightWho).join('；')}, '别') : null,
      section.doubts ? el('span', {class: 'tag doubt', title: `这条规则有 ${section.doubts} 条口径存疑还没写回，改它之前先到“线上口径”页看人的决定`}, '疑') : null,
      section.source_note ? el('span', {class: 'tag source', title: section.source_note}, '资') : null);
  }

  // 这份业务 SOP 的资料提示；缩进的行是上一行的补充：改动前后的句子，本机另有看差异的命令。
  function sourcesBlock(doc) {
    if (!doc.source_prompts?.length) return null;
    return el('section', {class: 'block source'}, el('h3', {}, '资料'),
      doc.source_prompts.map(line => el('p', {class: line.startsWith(' ') ? 'more small' + (/ git -C | source diff /.test(line) ? ' mono' : '') : ''}, line.trim())));
  }

  function renderDocFilters() {
    const all = docs.data.documents.flatMap(doc => doc.sections.filter(s => s.answer));
    const host = $('#filters');
    if (!all.length) { host.replaceChildren(); return; }
    const count = state => all.filter(s => s.answer === state).length;
    const chip = (state, label, n) => el('button', {type: 'button', class: 'filter' + (docs.filter === state ? ' active' : ''),
      onclick: () => { docs.filter = docs.filter === state ? null : state; renderDocFilters(); renderDocTree(); }},
      state ? el('span', {class: `dot ${ANSWER[state][0]}`}) : null, label, el('span', {class: 'count'}, n));
    host.replaceChildren(chip(null, '全部问题', all.length), chip('open', '待答复', count('open')), chip('answered', '已答复', count('answered')));
  }

  function renderDocTree() {
    const tree = $('#tree');
    const filtering = Boolean(docs.filter || docs.search.trim());
    keepScroll(tree, () => {
      const groups = [];
      for (const doc of docs.data.documents) {
        const {overview, items} = docOutline(doc);
        const rows = [];
        if (overview.length && !filtering) rows.push(docRow(doc, overview[0], '概览'));
        for (const item of items) {
          const children = item.children.filter(index => docMatches(doc, index));
          if (!item.children.length) {
            if (docMatches(doc, item.index)) rows.push(docRow(doc, item.index));
            continue;
          }
          if (!children.length && !(docMatches(doc, item.index) && !docs.filter)) continue;
          const section = doc.sections[item.index];
          const head = el('span', {class: 'group-label'}, el('span', {class: 'ntitle', title: shortTitle(section.title)}, shortTitle(section.title)),
            el('span', {class: 'count'}, children.length));
          const node = group(`s:${doc.name}::${section.anchor}`, false, filtering, head,
            el('div', {class: 'rows'}, children.map(index => docRow(doc, index))), 'group node');
          const summary = node.querySelector('summary');
          summary.classList.add('selectable');
          summary.dataset.key = sectionKey(doc, item.index);
          if (docs.selected === summary.dataset.key) summary.classList.add('selected');
          head.addEventListener('click', event => { event.preventDefault(); node.open = true; selectSection(summary.dataset.key); });
          rows.push(node);
        }
        if (!rows.length) continue;
        const questions = doc.sections.filter(s => s.answer);
        const open = questions.filter(s => s.answer === 'open').length;
        groups.push(group('d:' + doc.name, false, filtering,
          el('span', {class: 'group-label'}, el('span', {class: 'fname', title: doc.name}, doc.name.replace(/\.md$/, '')),
            questions.length ? el('span', {class: 'tag ' + (open ? 'warn' : 'pass')}, open ? `待答复 ${open}` : `已答复 ${questions.length}`) : null,
            doc.source_alert ? el('span', {class: 'tag source', title: doc.source_prompts.filter(line => !line.startsWith(' ')).join('；')}, '资料') : null),
          el('div', {class: 'nodes'}, doc.problem ? el('p', {class: 'finding'}, doc.problem) : rows), 'group file'));
      }
      tree.replaceChildren(...(groups.length ? groups : [el('p', {class: 'muted pad'}, docs.data.documents.length ? '没有符合条件的章节' : '场景目录下没有业务 SOP（.md）')]));
    });
  }

  function findSection(key) {
    for (const doc of docs.data.documents) {
      const index = doc.sections.findIndex(s => `${doc.name}::${s.anchor}` === key);
      if (index >= 0) return {doc, index};
    }
    return null;
  }

  function sectionRange(doc, index) {
    const level = doc.sections[index].level;
    let end = index + 1;
    if (level <= 1) {
      while (end < doc.sections.length && doc.sections[end].level <= 1) end++;
    } else {
      while (end < doc.sections.length && doc.sections[end].level > level) end++;
    }
    return doc.sections.slice(index, end);
  }

  async function renderMermaid(container) {
    if (!window.mermaid) return;
    if (!renderMermaid.ready) {
      // 禁止图源改变安全设置、注入主题 CSS 或启用 HTML 标签。
      window.mermaid.initialize({startOnLoad: false, securityLevel: 'strict', suppressErrorRendering: true, flowchart: {htmlLabels: false},
        secure: ['secure', 'securityLevel', 'startOnLoad', 'suppressErrorRendering', 'flowchart', 'themeCSS', 'themeVariables', 'fontFamily']});
      renderMermaid.ready = true;
    }
    for (const node of container.querySelectorAll('pre.mermaid:not([data-processed])')) {
      const original = node.textContent;
      try { await window.mermaid.run({nodes: [node]}); }
      catch {
        node.textContent = original;
        node.after(el('p', {class: 'muted'}, '图示无法渲染，请核对 Mermaid 原文。'));
      }
    }
  }

  function selectSection(key, {fromHash = false, initial = false, updateHash = true} = {}) {
    const found = findSection(key);
    if (!found) return;
    const tree = $('#tree');
    tree.querySelectorAll('.selectable.selected').forEach(node => node.classList.remove('selected'));
    docs.selected = key;
    let row = tree.querySelector(`[data-key="${CSS.escape(key)}"]`);
    if (fromHash && !(row && shown(row))) {
      const parent = docOutline(found.doc).items.find(item => item.children.includes(found.index));
      const keys = ['d:' + found.doc.name].concat(parent ? [`s:${found.doc.name}::${found.doc.sections[parent.index].anchor}`] : []);
      if (!(initial && openState.collapsed(keys))) {
        for (const groupKey of keys) openState.set(groupKey, true);
        renderDocTree();
        row = tree.querySelector(`[data-key="${CSS.escape(key)}"]`);
        row?.scrollIntoView({block: 'center'});
      }
    }
    row?.classList.add('selected');
    if (updateHash && decodeURIComponent(location.hash.slice(1)) !== key) history.replaceState(null, '', '#' + encodeURIComponent(key));
    const {doc, index} = found;
    const sections = sectionRange(doc, index);
    const head = doc.sections[index];
    const parent = docOutline(doc).items.find(item => item.children.includes(index));
    // 翻页按树中的顺序走全部章节（含收起的分组与隐藏的左栏），筛选或搜索时只走当前结果。
    const rows = [...tree.querySelectorAll('.selectable')];
    const position = rows.findIndex(node => node.dataset.key === key);
    const nav = (step, label) => {
      const target = position < 0 ? null : rows[position + step];
      return el('button', {type: 'button', disabled: !target, onclick: () => {
        selectSection(target.dataset.key);
        if (shown(target)) target.scrollIntoView({block: 'nearest'});
      }}, label);
    };
    const answer = ANSWER[head.answer];
    const pane = $('#detail');
    const body = el('div', {class: 'markdown'});
    body.innerHTML = sections.map(s => s.html).join('\n');
    pane.replaceChildren(el('div', {class: 'doc-view'},
      el('div', {class: 'crumbs'}, doc.name, parent ? [el('span', {}, '›'), shortTitle(doc.sections[parent.index].title)] : null),
      answer ? el('div', {class: `banner ${answer[0]}`}, pill(answer[0], answer[1])) : null,
      sourcesBlock(doc),
      body,
      ...sections.filter(s => s.inflight_elsewhere?.length).map(s => inflightBlock(s.inflight_elsewhere, s.rule)),
      ...sections.filter(s => s.doubts).map(s => el('section', {class: 'block doubt'}, el('h3', {}, '口径存疑'),
        el('p', {}, `${s.rule} 有 ${s.doubts} 条口径存疑还没写回。改这条规则之前先看人的决定：`,
          el('a', {href: `${location.pathname.replace(/\/sop$/, '/rules')}?rule=${encodeURIComponent(s.rule)}`}, '到“线上口径”页查看')))),
      el('div', {class: 'pager'}, nav(-1, '← 上一节'), nav(1, '下一节 →'))));
    pane.scrollTop = 0;
    renderMermaid(body);
  }

  async function startSop() {
    docs.data = await api('/api/sop?' + query());
    const missingView = fillCheckouts(docs.data.checkouts, docs.data.checkout);
    $('#search').addEventListener('input', event => { docs.search = event.target.value; renderDocTree(); });
    renderDocFilters();
    renderDocTree();
    const key = decodeURIComponent(location.hash.slice(1));
    if (key && findSection(key)) selectSection(key, {fromHash: true, initial: true});
    else if (docs.data.documents[0]?.sections.length) {
      const first = docs.data.documents[0];
      selectSection(`${first.name}::${first.sections[0].anchor}`, {fromHash: true, initial: true, updateHash: !missingView});
    }
    window.addEventListener('hashchange', () => {
      const next = decodeURIComponent(location.hash.slice(1));
      if (next && next !== docs.selected) selectSection(next, {fromHash: true});
    });
  }

  // ---- 运行记录 ----

  const SERVICE_ACTIONS = {stop: '停止', start: '启动', restore: '自动恢复'};
  const LAUNCH_STATE = {running: ['warn', '运行中'], exited: ['pass', '已结束'], 'no-work': ['fail', '未产生运行'], failed: ['fail', '失败'],
    stopped: ['skip', '已停止']};
  const RUN_STATE = {prepared: ['warn', '进行中'], submitted: ['pass', '已提交'], abandoned: ['skip', '已放弃']};
  const RESULT_ORDER = [['pass', '通过'], ['fail', '失败'], ['blocked', '受阻'], ['skip', '跳过'], ['not-executed', '未执行'], ['voided', '作废']];
  const minute = value => value ? value.slice(0, 16) : '';

  // 一行的状态：启动看启动状态（正常退出但有工作没提交时写明），会话自己准备的运行看运行状态。
  function runState(item) {
    if (item.type === 'run') return RUN_STATE[item.status] || ['skip', item.status];
    if (item.status === 'exited' && item.unsubmitted) return ['fail', '有工作未提交'];
    return LAUNCH_STATE[item.status] || ['skip', item.status];
  }

  // 一行写得下的结果：各裁决的条数，进行中与尚未裁决的条数。
  function runResult(item) {
    const parts = RESULT_ORDER.filter(([key]) => item.counts?.[key]).map(([key, label]) => `${label} ${item.counts[key]}`);
    const running = item.type === 'run' ? item.status === 'prepared' : item.status === 'running';
    if (item.in_progress) parts.push(`进行中 ${item.in_progress}`);
    if (item.unadjudicated) parts.push(`${running ? '待裁决' : '未裁决'} ${item.unadjudicated}`);
    if (item.kind === 'distill' && !parts.length) return item.status === 'submitted' ? '已登记守护索引' : '';
    return parts.join(' · ') || (item.total ? `已裁决 0/${item.total}` : '');
  }

  // 运行的详情：范围、进度、登记与未执行；本机另有会话与服务停启。
  function runBlock(run) {
    const p = run.progress;
    const executor = executorLabel(run);
    const [cls, label] = RUN_STATE[run.status] || ['skip', run.status];
    return el('div', {class: 'run-block'},
      el('div', {}, el('strong', {}, `${run.kind === 'run' ? '运行' : '沉淀'} #${run.id}`), ' ', pill(cls, label),
        run.environment ? el('span', {class: 'muted'}, ` 环境 ${run.environment}`) : null,
        el('span', {class: 'muted'}, ` ${minute(run.started_at)}${run.ended_at ? ' ～ ' + minute(run.ended_at) : ''}`),
        executor ? el('span', {class: 'muted mono'}, ' ', executor) : null),
      el('div', {class: 'mono small'}, `场景（${run.scope.length}）：` + run.scope.join('、')),
      p ? el('div', {}, `已裁决 ${p.adjudicated}/${p.total} · 已登记 ${p.registered} · 本机暂记 ${p.local}`) : null,
      p?.in_progress?.length ? el('div', {}, '进行中：' + p.in_progress.map(x => `${x.scenario}（${minute(x.started_at)} 开始）`).join('；')) : null,
      run.unadjudicated?.length ? el('div', {}, '尚未裁决：' + run.unadjudicated.join('、')) : null,
      el('div', {}, `登记 ${run.recorded}` + (run.voided.length ? `；内容变化未登记 ${run.voided.join('、')}` : '')
        + (run.not_executed.length ? `；未执行 ${run.not_executed.join('、')}` : '')),
      run.service_events?.length ? el('ul', {class: 'service-events'}, run.service_events.map(e => el('li', {class: 'muted'},
        `${minute(e.at)} ${e.operator} ${SERVICE_ACTIONS[e.action] || e.action} ${e.service}` + (e.ok ? '' : '（未完成）')
        + (e.scenarios?.length ? `；停着期间执行 ${e.scenarios.join('、')}` : '') + (e.note ? `；${e.note}` : '')))) : null);
  }

  // 一行点开后的详情：启动的各次会话、问题与日志末尾，以及它产生的每个运行。
  function runDetail(type, item) {
    if (type === 'run') return runBlock(item);
    return el('div', {class: 'run-detail'},
      item.problem ? el('p', {class: 'finding'}, item.problem) : null,
      item.attempts?.length ? el('ul', {class: 'plain'}, item.attempts.map(a => el('li', {},
        `第 ${a.attempt} 次会话 · ${minute(a.started_at)}${a.ended_at ? ' ～ ' + minute(a.ended_at) : ''}`
        + (typeof a.new_verdicts === 'number' ? ` · 新裁决 ${a.new_verdicts}` : '')
        + (a.exit_code !== undefined && a.exit_code !== null ? ` · 退出码 ${a.exit_code}` : '')
        + (a.retry_at && item.status === 'running' && item.attempts.at(-1) === a ? ` · 计划续跑 ${minute(a.retry_at)}` : '')
        + (config.local && a.session ? ` · 会话 ${a.session}` : '')))) : null,
      config.local ? el('div', {}, el('a', {href: `/api/launches/${item.id}/log`, target: '_blank'}, '查看会话日志')) : null,
      item.log_tail ? el('pre', {class: 'log-tail'}, item.log_tail) : null,
      item.runs?.length ? item.runs.map(runBlock) : el('p', {class: 'muted'}, '这次启动没有产生运行'));
  }

  async function startRuns() {
    const body = $('#runs-body'), more = $('#runs-more');
    let next = null, checkout = null;
    const load = async () => {
      more.disabled = true;
      let data = await api('/api/runs?' + query(next ? {before: next} : {}));
      if (data.checkout !== checkout) {
        const missingView = fillCheckouts(data.checkouts, data.checkout);
        if (next && missingView) {
          next = null;
          body.replaceChildren();
          data = await api('/api/runs?' + query());
        }
      }
      checkout = data.checkout;
      next = data.next;
      if (!body.children.length && !data.items.length) body.append(el('tr', {}, el('td', {colspan: 7, class: 'muted center'}, '没有运行记录')));
      for (const item of data.items) {
        const [cls, label] = runState(item);
        const detail = el('tr', {class: 'run-detail-row', hidden: true}, el('td', {colspan: 7}));
        let loaded = false;
        const toggle = async () => {
          detail.hidden = !detail.hidden;
          row.classList.toggle('open', !detail.hidden);
          if (detail.hidden || loaded) return;
          loaded = true;
          detail.firstChild.replaceChildren(el('span', {class: 'muted'}, '正在读取…'));
          try {
            const got = await api(`/api/runs/detail?type=${item.type}&id=${item.id}`);
            detail.firstChild.replaceChildren(runDetail(got.type, got.item));
          } catch (error) { loaded = false; detail.firstChild.replaceChildren(el('span', {class: 'finding'}, '没有读到：' + error.message)); }
        };
        const row = el('tr', {class: 'run-row', tabindex: 0, title: '点开看详情', onclick: toggle,
            onkeydown: event => { if (event.key === 'Enter') toggle(); }},
          el('td', {class: 'mono nowrap'}, (item.type === 'launch' ? '启动 #' : (item.kind === 'run' ? '运行 #' : '沉淀 #')) + item.id),
          el('td', {class: 'nowrap'}, pill(cls, label + (item.type === 'launch' && item.exit_code !== null && item.exit_code !== undefined && item.status !== 'exited' ? `（退出码 ${item.exit_code}）` : ''))),
          el('td', {class: 'nowrap'}, item.kind === 'run' ? '场景执行' : '回归沉淀',
            item.agent ? el('span', {class: 'muted'}, ' · ' + item.agent) : null,
            item.environment ? el('div', {class: 'muted small'}, '环境 ' + item.environment) : null),
          el('td', {class: 'nowrap'}, `${item.scenarios} 条`),
          el('td', {class: 'grow'}, runResult(item),
            item.problem ? el('div', {class: 'finding small clamp'}, item.problem) : null),
          el('td', {class: 'nowrap'}, minute(item.started_at)),
          el('td', {class: 'nowrap'}, item.requested_by || ''));
        body.append(row, detail);
      }
      more.hidden = !next;
      more.disabled = false;
      setupClamp();
    };
    more.addEventListener('click', () => load().catch(error => { more.disabled = false; $('main').prepend(el('p', {class: 'error-bar'}, error.message)); }));
    await load();
  }

  // ---- 收件箱与待答复 ----

  function requireName(message) {
    const name = displayName();
    if (!name) { message.textContent = '请先填写姓名（右上角“署名”）'; openSigner(); }
    return name;
  }

  async function startInbox() {
    const form = $('#upload');
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const message = form.querySelector('.message');
      const problems = $('#upload-problems');
      problems.replaceChildren();
      const file = form.querySelector('input[type=file]').files[0];
      const by = requireName(message);
      if (!file || !by) return;
      try {
        const content = await file.text();
        await post('/api/inbox', {kind: form.elements.namedItem('kind').value, filename: file.name, content, by});
        location.reload();
      } catch (error) {
        message.textContent = '上传被拒绝';
        const items = error.problems?.length ? error.problems.map(problemText) : error.message.split('；');
        problems.replaceChildren(el('ul', {}, items.map(text => el('li', {}, text))));
      }
    });
    for (const answerForm of document.querySelectorAll('form.answer')) {
      answerForm.addEventListener('submit', async event => {
        event.preventDefault();
        const message = answerForm.querySelector('.message');
        const by = requireName(message);
        if (!by) return;
        try {
          await post('/api/answer', {question: Number(answerForm.dataset.question), answer: answerForm.elements.namedItem('answer').value.trim(), by});
          location.reload();
        } catch (error) { message.textContent = '提交失败：' + error.message; }
      });
    }
  }

  // 产品备注页（只在本机有按钮）：确认、改写、删除一条备注，成功后重新载入页面。
  async function startNotes() {
    const send = async (path, body, message) => {
      message.textContent = '正在保存…';
      try {
        await post(path, body);
        location.reload();
      } catch (error) { message.textContent = '没有保存：' + error.message; }
    };
    for (const bar of document.querySelectorAll('.note-actions')) {
      const id = Number(bar.dataset.note);
      const form = document.querySelector(`form.note-edit[data-note="${id}"]`);
      const message = bar.querySelector('.message');
      bar.addEventListener('click', event => {
        const action = event.target.closest('button')?.dataset.action;
        if (action === 'confirm') send('/api/note/confirm', {id}, message);
        else if (action === 'remove' && window.confirm(`删除备注 #${id}？删除后不再写进 brief。`)) send('/api/note/remove', {id}, message);
        else if (action === 'edit') { form.hidden = false; bar.hidden = true; form.elements.namedItem('text').focus(); }
      });
      form.addEventListener('click', event => {
        if (event.target.closest('button')?.dataset.action === 'cancel') { form.hidden = true; bar.hidden = false; }
      });
      form.addEventListener('submit', event => {
        event.preventDefault();
        send('/api/note/edit', {id, text: form.elements.namedItem('text').value}, form.querySelector('.message'));
      });
    }
  }

  // 上线记录页（只在本机有表单与按钮）：登记一次上线、删除登记错的记录，成功后重新载入页面。
  async function startReleases() {
    const form = $('#release-add');
    form?.addEventListener('submit', async event => {
      event.preventDefault();
      const message = form.querySelector('.message'), field = name => form.elements.namedItem(name);
      message.textContent = '正在登记…';
      // 填了“读取自”而上线的分支还是预填的当前分支时不传分支，由服务端按 ref 推定，免得记成正在开发的分支。
      const ref = field('ref').value.trim(), branchField = field('branch');
      const branch = ref && branchField.value === branchField.defaultValue ? '' : branchField.value;
      try {
        const result = await post('/api/release/add', {checkout: form.dataset.checkout, name: field('name').value, note: field('note').value,
          branch, ref, human_accepted: field('human_accepted').checked});
        message.textContent = `已登记：${result.scenarios} 条场景、${result.rules} 条规则`;
        location.reload();
      } catch (error) { message.textContent = '没有登记：' + error.message; }
    });
    for (const button of document.querySelectorAll('[data-release-remove]')) {
      button.addEventListener('click', async () => {
        const id = Number(button.dataset.releaseRemove), message = button.parentElement.querySelector('.message');
        if (!window.confirm(`删除上线记录 #${id} ${button.dataset.name}？场景的状态与历史不受影响，这次上线的场景会回到本迭代。`)) return;
        try { await post('/api/release/remove', {checkout: form.dataset.checkout, id}); location.reload(); }
        catch (error) { message.textContent = '没有删除：' + error.message; }
      });
    }
  }

  // 待人处理页（只在本机有勾选与表单）：勾选一条或多条，写明怎么处理的，标为已处理。
  async function startAttention() {
    const form = $('#attention-resolve');
    if (!form) return;
    const boxes = () => [...document.querySelectorAll('input[name=attention]')];
    const picked = () => boxes().filter(box => box.checked);
    const refresh = () => {
      const count = picked().length;
      form.hidden = count === 0;
      form.querySelector('[data-picked]').textContent = count;
    };
    for (const all of document.querySelectorAll('[data-pick-all]')) {
      all.addEventListener('change', () => {
        for (const box of all.closest('table').querySelectorAll('input[name=attention]')) box.checked = all.checked;
        refresh();
      });
    }
    for (const box of boxes()) box.addEventListener('change', refresh);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const message = form.querySelector('.message'), note = form.elements.namedItem('note').value.trim();
      const chosen = picked();
      if (!note && chosen.some(box => box.dataset.hold === '1')) {
        message.textContent = '选中的有卡住的场景：写明怎么处理的，下一次执行会带上这段说明';
        return;
      }
      message.textContent = '正在保存…';
      try {
        await post('/api/attention/resolve', {checkout: config.checkout, ids: chosen.map(box => Number(box.value)), note});
        location.reload();
      } catch (error) { message.textContent = '没有保存：' + error.message; }
    });
  }

  // 线上口径页：提出口径存疑、署名决定；本机另可在决定写回业务 SOP 之后关闭。成功后重新载入页面。
  async function startRules() {
    // 缺省每 5 分钟读取一次线上分支；刚合并完想马上看到时点“重新读取”。
    for (const button of document.querySelectorAll('[data-rules-refresh]')) {
      button.addEventListener('click', async () => {
        button.disabled = true;
        button.textContent = '正在读取…';
        try { await post('/api/rules/refresh', {}); location.reload(); }
        catch (error) { button.disabled = false; button.textContent = '没有读到：' + error.message; }
      });
    }
    const field = (form, name) => form.elements.namedItem(name)?.value.trim() || '';
    for (const form of document.querySelectorAll('form.doubt-raise')) {
      form.addEventListener('submit', async event => {
        event.preventDefault();
        const message = form.querySelector('.message');
        const by = requireName(message);
        if (!by) return;
        message.textContent = '正在提交…';
        try {
          const result = await post('/api/doubt', {rule: field(form, 'rule') || null, title: field(form, 'title'), text: field(form, 'text'), by});
          location.hash = 'doubt-' + result.doubt;
          location.reload();
        } catch (error) { message.textContent = '没有提交：' + error.message; }
      });
    }
    for (const form of document.querySelectorAll('form.doubt-decide')) {
      form.addEventListener('submit', async event => {
        event.preventDefault();
        const message = form.querySelector('.message');
        const by = requireName(message);
        if (!by) return;
        message.textContent = '正在保存…';
        try {
          await post('/api/doubt/decide', {id: Number(form.dataset.doubt), decision: field(form, 'decision'), by});
          location.reload();
        } catch (error) { message.textContent = '没有保存：' + error.message; }
      });
    }
    for (const button of document.querySelectorAll('[data-doubt-close]')) {
      button.addEventListener('click', async () => {
        const id = Number(button.dataset.doubtClose), message = button.parentElement.querySelector('.message');
        const note = window.prompt(`口径存疑 #${id} 的决定已经写进业务 SOP？可以写一句写到了哪里（可不填）：`, '');
        if (note === null) return;
        try { await post('/api/doubt/close', {ids: [id], note}); location.reload(); }
        catch (error) { message.textContent = '没有关闭：' + error.message; }
      });
    }
  }

  // 长文字缺省只显示几行，点一下展开或收起（只在确实被截断时）。
  function setupClamp() {
    for (const block of document.querySelectorAll('.clamp:not(.clamped)')) {
      if (block.scrollHeight <= block.clientHeight + 1) continue;
      block.classList.add('clamped');
      block.title = '点击展开';
      block.addEventListener('click', () => {
        const open = block.classList.toggle('open');
        block.title = open ? '点击收起' : '点击展开';
      });
    }
    // 折叠区里的文字展开时才量得出高度。
    for (const fold of document.querySelectorAll('details:not([data-clamp])')) {
      fold.dataset.clamp = '1';
      fold.addEventListener('toggle', setupClamp);
    }
  }

  renderSigner();
  setupSidebar();
  setupTreeToggle();
  setupClamp();
  const start = {workbench: startWorkbench, sop: startSop, runs: startRuns, inbox: startInbox, settings: startSettings,
    notes: startNotes, releases: startReleases, attention: startAttention, rules: startRules}[config.page];
  if (start) start().catch(error => $('main').prepend(el('p', {class: 'error-bar'}, error.message)));
})();
