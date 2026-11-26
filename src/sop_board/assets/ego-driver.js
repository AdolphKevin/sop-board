// 看板操作 ego 身份浏览器的脚本（已定决策 32）。
// 守护进程把请求以 base64 JSON 填进 __REQUEST__，经 `ego-browser nodejs --session <会话>` 运行；
// 会话会保留顶层声明，所以全部代码包在一个异步函数里。结果是最后一个表达式的值：一行 JSON 字符串。
//
// 请求：{op, space, profile, create, url, current, script, snapshot, shot, timeout_ms, names}
//   op：ensure（找到或建立身份的任务空间）、open（ensure 后可打开地址，hand 为真时交给真人）、
//       release（真人交还：取回控制）、close（结束任务空间）、refresh（换检出：绕过缓存重新载入已开的页面）、
//       status（names 列出的任务空间的情况）、do（运行执行者的 ego 原生脚本，再取页面结构与截图）。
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

    // ---- 执行者的 ego 原生脚本（已定决策 32）----
    // 脚本是异步函数体，可用 page（本身份当前标签页）、task（本身份的任务空间）、board（看板的小工具）与 console。
    // 任务空间的生命周期与真人交接由看板管理：脚本里结束、交出、释放任务空间，取用别的任务空间，
    // 以及会清掉整份资料的命令，一律拒绝。
    let current = currentOf(pages, await task.tabs(), request.current);
    const page = () => task.page(current);
    const PROFILE_WIDE = new Set(["Network.clearBrowserCookies", "Network.clearBrowserCache", "Storage.clearCookies"]);
    const refuse = (what) => () => { throw coded("not-allowed", `${what} 由看板管理，脚本里不能调用`); };
    const guardPage = (target) => (target && typeof target === "object" ? new Proxy(target, {
      get(object, key) {
        if (key === "cdp") {
          return (method, ...rest) => {
            if (PROFILE_WIDE.has(method)) throw coded("not-allowed", `${method} 会清掉整份资料，脚本里不能调用；只清一个站点用 Storage.clearDataForOrigin`);
            return object.cdp(method, ...rest);
          };
        }
        if (key === "close" && object.label === current) {
          return async (...args) => { const r = await object.close(...args); current = null; return r; };
        }
        const value = Reflect.get(object, key, object);
        return typeof value === "function" ? value.bind(object) : value;
      },
    }) : target);
    const guardedTask = new Proxy(task, {
      get(object, key) {
        if (["finish", "handOff", "release"].includes(key)) return refuse(`task.${String(key)}()`);
        if (key === "cdp") return refuse("task.cdp()");
        const value = Reflect.get(object, key, object);
        if (typeof value !== "function") return value;
        if (key === "page" || key === "newPage" || key === "adopt") return async (...args) => guardPage(await value.apply(object, args));
        if (key === "pages") return async (...args) => (await value.apply(object, args)).map(guardPage);
        return value.bind(object);
      },
    });
    const logs = [];
    const record = (level) => (...parts) => {
      if (logs.length < 200) logs.push((level === "log" ? "" : `[${level}] `) + parts.map((x) => (typeof x === "string" ? x : JSON.stringify(x))).join(" "));
    };
    const scriptConsole = { log: record("log"), info: record("info"), warn: record("warn"), error: record("error") };
    const board = {
      // 把之后的页面结构、截图与下一次调用的 page 换成这个标签页（标签或 Page）。
      use(target) {
        const label = typeof target === "string" ? target : target && target.label;
        if (!label) throw coded("usage", "board.use() 要标签（如 \"p2\"）或 Page");
        current = label;
        return guardPage(task.page(label));
      },
      current: () => current,
    };
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    const started = Date.now();
    let run;
    let timer;
    try {
      const fn = new AsyncFunction("page", "task", "board", "console", "taskSpace", "claimTaskSpace", "takeOverTaskSpace",
        "listTaskSpaces", "profiles", request.script);
      const value = await Promise.race([
        fn(guardPage(page()), guardedTask, board, scriptConsole, refuse("taskSpace()"), refuse("claimTaskSpace()"),
          refuse("takeOverTaskSpace()"), refuse("listTaskSpaces()"), refuse("profiles()")),
        new Promise((_, reject) => { timer = setTimeout(() => reject(coded("timeout", `脚本超过 ${request.timeout_ms / 1000} 秒没有结束，已中止等待（页面上的动作可能还在进行）`)), request.timeout_ms); }),
      ]);
      run = { ok: true, value: value === undefined ? null : value, ms: Date.now() - started };
    } catch (error) {
      run = { ok: false, error: text(error).slice(0, 4000), ms: Date.now() - started,
        timed_out: !!(error && error.sopCode === "timeout"), user_control: userControl(error) };
    } finally {
      clearTimeout(timer);
    }
    run.logs = logs;
    try { JSON.stringify(run.value); } catch { run.value = String(run.value); }

    const remaining = await task.pages().catch(() => []);
    if (!current || !remaining.some((p) => p.label === current)) current = currentOf(remaining, await task.tabs().catch(() => []), null);
    const result = { ok: true, ...describe(found), current, run, user_control: run.user_control ? run.error : null };
    if (result.user_control || !current) { result.tabs = await tabsOf(task, current).catch(() => []); return JSON.stringify(result); }
    try {
      result.page = { url: await page().url(), title: await page().title() };
      const info = await page().info().catch(() => null);
      if (info && info.dialog) result.page.dialog = info.dialog;
    } catch (error) {
      result.page = { error: text(error).slice(0, 500) };
      if (userControl(error)) { result.user_control = text(error); return JSON.stringify(result); }
    }
    if (request.snapshot) {
      try {
        const region = request.snapshot.region;
        let snap;
        if (region) {
          const m = /^(?:@|ref=|e)?(\d+)$/.exec(String(region));
          if (!m) throw coded("usage", "区域须为页面结构里的引用（例如 @12）");
          snap = await page().snapshot({ scope: "subtree", root: `@${m[1]}` });
        } else {
          snap = await page().snapshot({ scope: "full_page" });
        }
        const depth = Number(request.snapshot.depth || 0);
        if (depth > 0) snap = snap.split("\n").filter((line, i) => i === 0 || (line.length - line.trimStart().length) / 2 <= depth).join("\n");
        result.snapshot = { text: snap };
      } catch (error) {
        result.snapshot = { error: text(error).slice(0, 500) };
        if (userControl(error)) result.user_control = text(error);
      }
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
