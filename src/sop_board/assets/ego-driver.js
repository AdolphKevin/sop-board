// 看板操作 ego 身份浏览器的脚本（已定决策 32）。
// 守护进程把请求以 base64 JSON 填进 __REQUEST__，经 `ego-browser nodejs --session <会话>` 运行；
// 会话会保留顶层声明，所以全部代码包在一个异步函数里。结果是最后一个表达式的值：一行 JSON 字符串。
//
// 请求：{op, space, profile, create, url, current, steps, snapshot, shot, timeout_ms, cwd, names}
//   op：ensure（找到或建立身份的任务空间）、open（ensure 后可打开地址，hand 为真时交给真人）、
//       release（真人交还：取回控制）、close（结束任务空间）、refresh（换检出：绕过缓存重新载入已开的页面）、
//       status（names 列出的任务空间的情况）、do（依次执行步骤，失败即停，最后取页面结构与截图）。
await (async () => {
  const request = JSON.parse(Buffer.from("__REQUEST__", "base64").toString("utf8"));
  const coded = (code, message) => Object.assign(new Error(message), { sopCode: code });
  const text = (error) => String((error && error.message) || error);
  const userControl = (error) =>
    /user now controls|controls this task space|takeOverTaskSpace|EGO_USER_CONTROL|EGO_TASK_SPACE_(?:DELEGATED|NOT_AGENT)/i.test(
      `${(error && error.code) || ""} ${text(error)}`);

  async function profileOf(name) {
    const all = await profiles();
    const found = all.find((p) => p.id === name) || all.find((p) => p.name === name);
    if (!found) {
      throw coded("profile-missing", `ego 里没有资料 ${name}；现有资料：${all.map((p) => `${p.name}（${p.id}）`).join("、")}`);
    }
    return found;
  }

  async function adoptAll(task) {
    for (const tab of await task.tabs()) if (!tab.label) await task.adopt(tab.page);
  }

  // 找到身份的任务空间。mode：lease（控制在真人那里时返回 user）、take（真人交还：取回控制）。
  async function locate({ create = false, mode = "lease" } = {}) {
    const profile = await profileOf(request.profile);
    const entry = (await listTaskSpaces()).find((s) => s.name === request.space);
    if (!entry) {
      if (!create) return { missing: true, profile };
      const task = await taskSpace(request.space, { profileId: profile.id });
      return { task, profile, created: true };
    }
    if (mode !== "take" && entry.profileId && entry.profileId !== profile.id) {
      throw coded("profile-mismatch", `任务空间 ${request.space} 建在资料 ${entry.profileName || entry.profileId} 上，` +
        `配置要求 ${profile.name}；先用 sop-board browser close 结束它`);
    }
    if (entry.ownership !== "agent") {
      if (mode !== "take") return { user: true, ownership: entry.ownership, space: entry.id, profile };
      const task = entry.ownership === "user" ? await claimTaskSpace(entry.id) : await takeOverTaskSpace(entry.id);
      await adoptAll(task);
      return { task, profile, taken: entry.ownership };
    }
    return { task: await taskSpace(entry.id), profile };
  }

  async function tabsOf(task, current) {
    return (await task.tabs()).map((t, index) => ({
      index, label: t.label || null, title: t.title, url: t.url, current: !!t.label && t.label === current,
    }));
  }

  function currentOf(pages, tabs, wanted) {
    if (wanted && pages.some((p) => p.label === wanted)) return wanted;
    const active = tabs.find((t) => t.active && t.label);
    return active ? active.label : pages[0] && pages[0].label;
  }

  const describe = (found) => ({
    space: found.task.spaceId, profile: found.profile.id, profile_name: found.profile.name,
    created: !!found.created, taken: found.taken || null,
  });

  try {
    if (request.op === "status") {
      const spaces = await listTaskSpaces();
      return JSON.stringify({ ok: true, spaces: request.names.map((name) => {
        const s = spaces.find((item) => item.name === name);
        return s ? { name, space: s.id, ownership: s.ownership, profile: s.profileId, profile_name: s.profileName,
          tabs: (s.recentTabTitles || []).length } : { name, missing: true };
      }), profiles: await profiles() });
    }

    if (request.op === "close") {
      const found = await locate({ mode: "take" });
      if (found.missing) return JSON.stringify({ ok: true, missing: true });
      const receipt = await found.task.finish({ keep: [] });
      return JSON.stringify({ ok: true, receipt });
    }

    if (request.op === "release") {
      const found = await locate({ mode: "take" });
      if (found.missing) return JSON.stringify({ ok: true, missing: true });
      return JSON.stringify({ ok: true, ...describe(found) });
    }

    // do 不重建任务空间：租约期间消失要报告出来（看板记为浏览器不可用），不悄悄换一个新的。
    const found = await locate({ create: request.op !== "do" && request.create !== false, mode: "lease" });
    if (found.missing) {
      if (request.op === "do") return JSON.stringify({ ok: false, code: "space-missing", error: `任务空间 ${request.space} 不在了（ego 重启或被关闭）` });
      return JSON.stringify({ ok: true, missing: true });
    }
    if (found.user) {
      return JSON.stringify({ ok: false, user_control: true, ownership: found.ownership, space: found.space,
        error: `任务空间 ${request.space} 的控制在真人那里（${found.ownership}）` });
    }
    const task = found.task;
    let pages = await task.pages();
    if (!pages.length) { await adoptAll(task); pages = await task.pages(); }
    if (!pages.length) pages = [await task.newPage()];

    if (request.op === "ensure" || request.op === "open") {
      let current = currentOf(pages, await task.tabs(), request.current);
      if (request.url && (found.created || request.op === "open")) {
        await task.page(current).goto(request.url, { timeout: request.timeout_ms || 60000 });
      }
      const result = { ok: true, ...describe(found), current, tabs: await tabsOf(task, current) };
      if (request.op === "open" && request.hand) await task.handOff();
      return JSON.stringify(result);
    }

    if (request.op === "refresh") {
      const reloaded = [];
      for (const page of pages) {
        const url = await page.url();
        if (/^https?:/.test(url)) {
          await page.cdp("Page.reload", { ignoreCache: true });
          reloaded.push(page.label);
        }
      }
      return JSON.stringify({ ok: true, ...describe(found), reloaded });
    }

    if (request.op !== "do") throw coded("bad-request", `未知操作 ${request.op}`);

    // ---- 步骤 ----
    const fs = await import("node:fs/promises");
    const path = await import("node:path");
    let current = currentOf(pages, await task.tabs(), request.current);
    const page = () => task.page(current);
    const limit = request.timeout_ms;
    const ref = (value) => {
      const m = /^(?:e|@|ref=)?(\d+)$/.exec(String(value));
      return m ? `@${m[1]}` : value;
    };
    const flags = (args) => {
      const options = {}, rest = [];
      for (const a of args) {
        const m = /^--([a-z-]+)(?:=(.*))?$/.exec(a);
        if (m) options[m[1]] = m[2] === undefined ? true : m[2]; else rest.push(a);
      }
      return { options, rest };
    };
    const need = (rest, count, usage) => { if (rest.length < count) throw coded("usage", `用法：${usage}`); };
    const absolute = (file) => (path.isAbsolute(file) ? file : path.join(request.cwd, file));
    const receiptText = (receipt) => {
      const parts = [];
      if (receipt && receipt.popups && receipt.popups.length) parts.push(`新开标签页 ${receipt.popups.map((p) => p.label).join("、")}`);
      if (receipt && receipt.dialog) parts.push(`出现对话框：${JSON.stringify(receipt.dialog)}（用 dialog-accept 或 dialog-dismiss 处理）`);
      return parts.join("；");
    };
    const pick = async (which) => {
      const tabs = await task.tabs();
      let tab = /^\d+$/.test(String(which)) ? tabs[Number(which)] : tabs.find((t) => t.label === which);
      if (!tab) throw coded("usage", `没有标签页 ${which}；现有：${tabs.map((t, i) => `${i}:${t.label || "未接管"}`).join(" ")}`);
      if (!tab.label) { const adopted = await task.adopt(tab.page); return adopted.label; }
      return tab.label;
    };
    // 点击、提交可能引起导航：等它载入完再进行下一步，免得下一步打断还在进行的导航（表单提交、跳转）。
    // 导航在点击之后才开始：先让它有机会开始，再等新文档载入完。
    const settle = async () => {
      await page().waitForTimeout(300);
      await page().waitForLoadState("load", { timeout: Math.min(limit, 15000) }).catch(() => {});
    };
    const tabList = async () => (await tabsOf(task, current))
      .map((t) => `${t.current ? "*" : " "} ${t.index} ${t.label || "-"} ${t.title} — ${t.url}`).join("\n");
    const snapshotText = async (args) => {
      const { options, rest } = flags(args);
      let snap;
      if (rest[0]) {
        const root = ref(rest[0]);
        if (!/^@\d+$/.test(root)) throw coded("usage", "区域须为页面结构里的引用（例如 @12）");
        snap = await page().snapshot({ scope: "subtree", root });
      } else {
        snap = await page().snapshot({ scope: options.viewport ? "only_within_viewport" : "full_page" });
      }
      const depth = Number(options.depth || request.snapshot_depth || 0);
      if (depth > 0) {
        const lines = snap.split("\n");
        snap = lines.filter((line, i) => i === 0 || (line.length - line.trimStart().length) / 2 <= depth).join("\n");
      }
      return snap;
    };

    const commands = {
      async goto([url]) { need([url].filter(Boolean), 1, "goto <地址>"); await page().goto(url, { timeout: limit }); return `已打开 ${await page().url()}`; },
      async reload() { await page().reload({ timeout: limit }); return `已重新载入 ${await page().url()}`; },
      async "go-back"() { await page().cdp("Page.navigateToHistoryEntry", await (async () => { const h = await page().cdp("Page.getNavigationHistory"); if (h.currentIndex < 1) throw coded("usage", "没有上一页"); return { entryId: h.entries[h.currentIndex - 1].id }; })()); await page().waitForLoadState("load", { timeout: limit }).catch(() => {}); return `当前 ${await page().url()}`; },
      async "go-forward"() { await page().cdp("Page.navigateToHistoryEntry", await (async () => { const h = await page().cdp("Page.getNavigationHistory"); if (h.currentIndex >= h.entries.length - 1) throw coded("usage", "没有下一页"); return { entryId: h.entries[h.currentIndex + 1].id }; })()); await page().waitForLoadState("load", { timeout: limit }).catch(() => {}); return `当前 ${await page().url()}`; },
      async click(args) { const { options, rest } = flags(args); need(rest, 1, "click <引用或选择器> [--button=right|middle]"); const r = await page().click(ref(rest[0]), { button: options.button, timeout: limit }); await settle(); return receiptText(r) || `已点击，当前 ${await page().url()}`; },
      async dblclick(args) { const { rest } = flags(args); need(rest, 1, "dblclick <引用或选择器>"); const r = await page().dblclick(ref(rest[0]), { timeout: limit }); await settle(); return receiptText(r) || `已双击，当前 ${await page().url()}`; },
      async hover(args) { need(args, 1, "hover <引用或选择器>"); await page().hover(ref(args[0]), { timeout: limit }); return "已悬停"; },
      async fill(args) { const { options, rest } = flags(args); need(rest, 2, "fill <引用或选择器> <文字> [--submit]"); await page().fill(ref(rest[0]), rest.slice(1).join(" "), { clearFirst: true, timeout: limit }); if (options.submit) { await page().press(ref(rest[0]), "Enter", { timeout: limit }); await settle(); return `已填写并提交，当前 ${await page().url()}`; } return "已填写"; },
      async type(args) { const { options, rest } = flags(args); need(rest, 1, "type <文字> [--submit]"); await page().keyboard.type(rest.join(" ")); if (options.submit) { await page().keyboard.press("Enter"); await settle(); } return "已输入"; },
      async press([key]) { need([key].filter(Boolean), 1, "press <按键>"); await page().keyboard.press(key); await settle(); return `已按 ${key}`; },
      async select(args) { need(args, 2, "select <引用或选择器> <值或文字>…"); const values = args.slice(1); await page().selectOption(ref(args[0]), values.length > 1 ? values : values[0], { timeout: limit }); return "已选择"; },
      async upload(args) { need(args, 2, "upload <文件输入的引用或选择器> <文件>…"); await page().setInputFiles(ref(args[0]), args.slice(1).map(absolute)); return "已选择文件"; },
      async drag(args) { need(args, 2, "drag <起点> <终点>"); await page().dragAndDrop(ref(args[0]), ref(args[1]), { timeout: limit }); return "已拖放"; },
      async "wait-for"(args) { const { options, rest } = flags(args); need(rest, 1, "wait-for <引用、选择器或 text=…> [--state=visible|hidden|attached|detached]"); await page().waitForSelector(ref(rest[0]), { state: options.state || "visible", timeout: limit }); return "已出现"; },
      async wait([ms]) { await page().waitForTimeout(Math.min(Number(ms) || 1000, limit)); return `等待 ${ms} 毫秒`; },
      async eval(args) { need(args, 1, "eval <表达式或函数>"); const source = args.join(" "); const fn = /^\s*(async\s+)?(function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)/.test(source) ? `(${source})()` : source; const value = await page().evaluate(fn); return value === undefined ? "undefined" : JSON.stringify(value, null, 1); },
      async "run-code"(args) {
        need(args, 1, "run-code <async (page, task) => { … }>");
        const fn = (0, eval)(`(${args.join(" ")})`);
        if (typeof fn !== "function") throw coded("usage", "run-code 须为函数：async (page, task) => { … }");
        const value = await fn(page(), task);
        return value === undefined ? "完成" : typeof value === "string" ? value : JSON.stringify(value, null, 1);
      },
      async snapshot(args) { return snapshotText(args); },
      async screenshot(args) { const { options } = flags(args); const file = absolute(options.filename || `screenshot-${Date.now()}.png`); await fs.mkdir(path.dirname(file), { recursive: true }); await page().screenshot({ path: file, fullPage: !!options["full-page"] }); return `截图 ${file}`; },
      async "tab-list"() { return tabList(); },
      async "tab-new"([url]) { const p = await task.newPage(); current = p.label; if (url) await p.goto(url, { timeout: limit }); return `新标签页 ${p.label}\n${await tabList()}`; },
      async "tab-select"([which]) { need([which].filter((x) => x !== undefined), 1, "tab-select <序号或标签>"); current = await pick(which); return `当前标签页 ${current}\n${await tabList()}`; },
      async "tab-close"([which]) {
        const label = which === undefined ? current : await pick(which);
        await task.page(label).close();
        const left = await task.pages();
        if (label === current) current = left.length ? left[left.length - 1].label : (await task.newPage()).label;
        return `已关闭 ${label}\n${await tabList()}`;
      },
      async "dialog-accept"(args) { const done = await page().acceptDialog(args.length ? args.join(" ") : undefined); return done ? "已接受对话框" : "没有对话框"; },
      async "dialog-dismiss"() { const done = await page().dismissDialog(); return done ? "已关闭对话框" : "没有对话框"; },
    };

    const results = [];
    let control = null;
    for (const step of request.steps) {
      const [name, ...args] = step;
      const started = Date.now();
      let timer;
      try {
        const handler = commands[name];
        if (!handler) throw coded("unknown-step", `不认识的步骤 ${name}`);
        const value = await Promise.race([
          handler(args),
          new Promise((_, reject) => { timer = setTimeout(() => reject(coded("timeout", `这一步超过 ${limit / 1000} 秒没有结束，已中止`)), limit + 2000); }),
        ]);
        results.push({ ok: true, text: String(value), ms: Date.now() - started });
      } catch (error) {
        const user = userControl(error);
        if (user) control = text(error);
        results.push({ ok: false, text: text(error).slice(0, 4000), ms: Date.now() - started,
          timed_out: error && error.sopCode === "timeout", user_control: user });
        break;
      } finally {
        clearTimeout(timer);
      }
    }

    const result = { ok: true, ...describe(found), current, steps: results, user_control: control };
    if (control) return JSON.stringify(result);
    try {
      result.page = { url: await page().url(), title: await page().title() };
      const info = await page().info().catch(() => null);
      if (info && info.dialog) result.page.dialog = info.dialog;
    } catch (error) {
      result.page = { error: text(error).slice(0, 500) };
      if (userControl(error)) { result.user_control = text(error); return JSON.stringify(result); }
    }
    if (request.snapshot) {
      try { result.snapshot = { text: await snapshotText([...(request.snapshot.region ? [request.snapshot.region] : []), ...(request.snapshot.depth ? [`--depth=${request.snapshot.depth}`] : [])]) }; }
      catch (error) { result.snapshot = { error: text(error).slice(0, 500) }; if (userControl(error)) result.user_control = text(error); }
    }
    if (request.shot && !result.user_control) {
      try { await page().screenshot({ path: request.shot }); result.screenshot = true; }
      catch (error) { result.screenshot_error = text(error).slice(0, 500); }
    }
    result.tabs = await tabsOf(task, current).catch(() => []);
    return JSON.stringify(result);
  } catch (error) {
    return JSON.stringify({ ok: false, error: text(error).slice(0, 4000), code: (error && (error.sopCode || error.code)) || null,
      user_control: userControl(error) });
  }
})()
