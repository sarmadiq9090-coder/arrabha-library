/* مكتبة عرّبها: the state, the frame (side bar, pages, list header, status bar, the running job), the list of a page,
   the settings page, search, keyboard shortcuts, heartbeat; starts the page. Loaded last (index.html: core, screens,
   cards, app). */
"use strict";

/* ---------------------------------------------------------------- pages */
const PAGES = ["mine", "all", "updates", "upcoming", "arabic", "news"];
const LIST_PAGES = new Set(["mine", "all", "updates"]);
const TITLE = {mine: "ألعابي", all: "كل التعريبات", updates: "لها تحديث", upcoming: "قريباً", arabic: "حالة العربية في كل ألعابي",
  news: "ما الجديد", settings: "الإعدادات"};
let PAGE = "mine";
let VIEW = "rows";                 // rows | covers (a setting: the port changes every run, so not localStorage)
let SHOW = "";                     // the chips: "" | installed | new
const SORT = {by: "", scope: ""};
const NAVN = {};                   // the side bar's counts, kept while a search narrows the list

function goPage(p, section) {
  if (!TITLE[p]) p = "mine";
  const changed = p !== PAGE;
  PAGE = p;
  if (changed) { SHOW = ""; if (SEL) closeGame(); }
  if (!LIST_PAGES.has(p) && $("q").value) { $("q").value = ""; $("qclear").hidden = true; load({quiet: true}); }
  showPage(section);
  if (changed) $("lbody").scrollTop = 0;
  if (section) document.getElementById(section)?.scrollIntoView({block: "start"});
  if (changed && !section) $("lbody").focus({preventScroll: true});
}
function showPage(section) {
  for (const b of document.querySelectorAll("[data-page]")) {
    if (b.dataset.page === PAGE) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  }
  $("page-h").textContent = TITLE[PAGE];
  const list = LIST_PAGES.has(PAGE);
  $("lhead").hidden = !list;
  $("chips").hidden = !list || PAGE === "updates";
  $("lbody").classList.toggle("page", !list);
  if (!S) return;
  if (list) { renderList(); return; }
  $("count").textContent = "";
  $("installall").parentElement.hidden = true; $("updateall").hidden = true;
  const body = $("lbody");
  if (PAGE === "news") newsPage(body);
  else if (PAGE === "settings") settingsPage(body, section);
  else {
    if (!body.querySelector(".page-" + PAGE)) body.replaceChildren(el("div", {class: "skel page-" + PAGE, "aria-hidden": "true"}, el("i"), el("i"), el("i")),
      el("p", {class: "sr-only", role: "status", text: "نحمّل الصفحة…"}));
    (PAGE === "upcoming" ? upcomingPage : arabicPage)(body);
  }
}
for (const b of document.querySelectorAll("button[data-page]")) b.addEventListener("click", () => goPage(b.dataset.page));
/* a game from anywhere (the Arabic page, «ما الجديد», a link from the site): its list, then its details */
function openFromAnywhere(id) {
  const g = S && S.games.find((x) => x.id === id);
  if (!g) { toast("لم نجد هذه اللعبة في الفهرس. ربما أُضيفت حديثاً: اضغط «حدّث الفهرس» ثم ابحث عنها.", true); return; }
  const fits = PAGE === "all" || (PAGE === "mine" && g.mine) || (PAGE === "updates" && g.status && g.status.update_available);
  if (!fits) goPage(g.mine ? "mine" : "all");
  openGame(id, true);
  document.querySelector(`#lbody .card[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({block: "nearest"});
}

/* ---------------------------------------------------------------- state */
async function load(opts = {}) {
  const q = $("q").value.trim();
  const url = "/api/state?q=" + encodeURIComponent(q) + (opts.refresh ? "&refresh=1" : "");
  if (opts.refresh) lastFresh = Date.now();
  const s = await api(url);
  if (!s.games) {
    if (!s.offline) banners([{cls: "bad", text: s.message_ar || "تعذّر تحميل الصفحة."}]);
    if (!S) $("lbody").replaceChildren(el("div", {class: "empty"}, el("span", {class: "eic"}, icon("wifi")),
      el("h2", {text: "لم نتمكن من قراءة القائمة بعد"}), el("p", {text: s.message_ar || "نعيد المحاولة وحدنا."})));
    return;
  }
  S = s;
  const resume = s.job && s.job.state === "running" && busyId === null && !jobStarting;   // a job started before this page opened
  if (resume) { busyId = s.job.game || ""; lastJob = s.job; }
  const fk = document.activeElement && document.activeElement !== document.body && !$("dlg").open ? focusKey(document.activeElement) : null;
  render();
  if (!guideShown && s.settings && !s.settings.guide_done && !opts.quiet && !DEEP.get("confirm-remove")) { guideShown = true; guideDone = guide(); }
  else if ((s.app_news || []).length && !sessionStorage.getItem("arrabha-app-news") && !opts.quiet && !$("dlg").open) {
    sessionStorage.setItem("arrabha-app-news", "1");
    appNewsDialog(s.app_news);
  }
  if (fk && !document.activeElement.isConnected || fk && document.activeElement === document.body) restoreFocus(fk);
  if (resume) poll(s.job.id, s.games.find((g) => g.id === s.job.game) || null);
  if (s.catalog.stale && !opts.refresh) load({refresh: true});      // first paint from the cache, then the network
  if (!opts.refresh && !opts.quiet && DEEP.get("confirm-remove")) {   // screenshots / deep link
    const g = s.games.find((x) => x.id === DEEP.get("confirm-remove"));
    DEEP.delete("confirm-remove");
    if (g) removeOne(g);
  }
  if (!opts.quiet && DEEP.get("game") && (!s.catalog.stale || opts.refresh)) {   // arrabha://game/<id> from the site
    const id = DEEP.get("game");
    DEEP.delete("game");
    Promise.resolve(guideDone).then(() => openFromAnywhere(id));
  }
}

function banners(list) {
  $("banners").replaceChildren(...list.map((b) => {
    const n = el("div", {class: "banner " + (b.cls || ""), role: b.cls === "bad" ? "alert" : null}, el("p", {text: b.text}));
    if (b.button) n.append(b.button);
    return n;
  }));
}

function setN(id, n, label) {
  const b = $(id);
  b.textContent = n ? String(n) : "";
  b.hidden = !n;
  const nav = b.closest(".nav");
  if (nav && label) nav.setAttribute("aria-label", label + (n ? "، " + n : ""));
}

/* the side bar's counts */
function renderNav() {
  const s = S;
  if (!s.query) {
    NAVN.mine = s.games.filter((g) => g.mine).length;
    NAVN.all = s.games.length + teamGames("").length;
    NAVN.updates = s.games.filter((g) => g.status && g.status.update_available).length;
  }
  setN("mine-n", NAVN.mine, "ألعابي");
  setN("all-n", NAVN.all, "كل التعريبات");
  setN("updates-n", NAVN.updates, "لها تحديث");
}
function render() {
  const s = S;
  applySettings(s.settings);
  $("ver").textContent = s.version;
  renderNav();
  setN("upcoming-n", s.upcoming_n || 0, "قريباً");
  const wn = (s.whats_new || []).length;
  setN("whatsnew-n", wn, "ما الجديد");
  if (!wn) $("whatsnew").setAttribute("aria-label", "ما الجديد: لا جديد الآن");
  const c = s.catalog;
  $("settings-n").hidden = !c.library;
  if (!appChecking) $("appcheck-t").textContent = c.library ? "يوجد إصدار جديد " + c.library.version : "تحديث البرنامج";
  $("appcheck").classList.toggle("new", !!c.library);       // the start's own check: a small notice, never a popup
  $("settings").setAttribute("aria-label", c.library ? "الإعدادات، تحديث للبرنامج متاح" : "الإعدادات");
  /* the status bar */
  $("catdate").textContent = c.origin === "cache" ? "الفهرس: آخر نسخة محفوظة" + (c.updated ? " (" + c.updated + ")" : "")
    : c.error_ar ? "الفهرس: تعذّر تحميله" : (c.updated ? "الفهرس: " + c.updated : "");
  /* the banners (above the panes) */
  const bs = [];
  if (s.blocked_ar) bs.push({cls: "bad", text: s.blocked_ar,
    button: el("button", {type: "button", class: "primary", text: "فهمت", onclick: ackCorrupt})});
  if (c.error_ar) bs.push({cls: "bad", text: c.error_ar,
    button: el("button", {type: "button", class: "ghost", text: "حاول مرة أخرى", onclick: () => load({refresh: true})})});
  if (c.warning_ar) bs.push({cls: "warn", text: c.warning_ar});
  if (c.library) {
    const lib = c.library;
    bs.push({text: "الإصدار " + lib.version + " من «مكتبة عرّبها» متاح الآن." + (lib.download ? "" : " لا نستطيع تنزيله والتحقق منه من داخل البرنامج، فصفحته الرسمية تُفتح في المتصفح."),
      button: el("span", {class: "bbtns"},
        lib.download ? el("button", {type: "button", class: "primary", "data-act": "appupdate", "data-lock": "", text: "حدّث الآن (" + size(lib.size) + ")",
          onclick: () => appUpdate(lib)}) : null,
        (lib.changes_ar || []).length ? el("button", {type: "button", class: "ghost", text: "ما الجديد فيه", onclick: () => libChanges(lib)}) : null,
        el("button", {type: "button", class: lib.download ? "ghost" : "secondary", "data-act": "app-page", text: "افتح صفحة التنزيل في المتصفح",
          onclick: () => api("/api/open-page", {url: lib.url}).then(okOrToast)}),
        el("div", {class: "progress", "data-progress": APP_JOB, hidden: true}))});
  }
  for (const r of s.recovered || []) {
    bs.push({cls: r.ok ? "" : "bad", text: r.ok ? "كانت عملية سابقة قد انقطعت، فأكملناها وأرجعنا اللعبة إلى حالة سليمة. " + (r.message_ar || "") : (r.message_ar || "عملية سابقة لم تكتمل.")});
  }
  if ((s.news || []).length) {
    const ups = s.news.filter((x) => x.kind === "update").map((x) => x.name_ar);
    const undone = s.news.filter((x) => x.kind === "reverted" || x.kind === "game_updated").map((x) => x.name_ar);
    const fresh = s.news.filter((x) => x.kind === "owned_new").map((x) => x.name_ar);
    const came = s.news.filter((x) => x.kind === "followed").map((x) => x.name_ar);
    const back = s.news.filter((x) => x.kind === "reapplied").map((x) => x.name_ar);
    const autoUp = s.news.filter((x) => x.kind === "auto_updated").map((x) => x.name_ar);
    const autoBad = s.news.filter((x) => x.kind === "auto_update_failed").map((x) => x.name_ar + " (" + (x.message_ar || "") + ")");
    const parts = [];
    if (autoUp.length) parts.push("حدّثنا تلقائياً تعريب " + autoUp.join("، ") + "؛ وتستطيع الرجوع للنسخة السابقة من تفاصيله");
    if (autoBad.length) parts.push("تعذّر التحديث التلقائي لتعريب " + autoBad.join("، ") + "؛ حدّثه من تفاصيله في «ألعابي»");
    if (back.length) parts.push("أعدنا التعريب تلقائياً في " + back.join("، ") + " بعد أن أرجعه Steam");
    if (came.length) parts.push("صار معرّباً ما طلبتَ أن نخبرك به: " + came.join("، "));
    if (undone.length) parts.push("توقّف التعريب في " + undone.join("، ") + " لأن Steam حدّث اللعبة أو أرجع ملفاتها؛ تجد الحل في تفاصيلها");
    if (ups.length) parts.push("تحديث لتعريب: " + ups.join("، "));
    if (fresh.length) parts.push("تعريب جديد للعبة عندك: " + fresh.join("، "));
    bs.push({cls: "news", text: parts.join(". ") + ".",
      button: el("button", {type: "button", class: "ghost", text: "حسناً", onclick: () => api("/api/news-dismiss", {}).then(() => load({quiet: true}))})});
  }
  banners(bs);
  showPage();
  renderDetail();
  jobChrome();
  if (busyId !== null) pollRender();
}

/* ---------------------------------------------------------------- the list of a page: groups of rows or covers */
const RECENT_DAYS = 45;
function isNew(g) { return (g.added || g.date || "") >= new Date(Date.now() - RECENT_DAYS * 86400000).toISOString().slice(0, 10); }
function sortFilter(games) {
  const pick = {installed: (g) => INSTALLED.includes(g.status.state), new: isNew}[SHOW] || (() => true);
  const list = games.filter((g) => (!SORT.scope || g.scope === SORT.scope) && pick(g));
  const when = (g) => g.added || g.date || "";
  const by = SORT.by;
  if (by === "status") {               // what needs you first: an update or a translation Steam undid, then ready ones
    const rank = (g) => { const s = g.status || {};
      return s.update_available || s.state === "reverted" || s.state === "game_updated" ? 0 : s.state === "ready" ? 1
        : s.state === "build_differs" ? 2 : INSTALLED.includes(s.state) ? 3 : g.mine ? 4 : 5; };
    list.sort((a, b) => rank(a) - rank(b));
  } else if (by === "newest") list.sort((a, b) => when(b).localeCompare(when(a)));
  else if (by === "downloads") list.sort((a, b) => (b.downloads || 0) - (a.downloads || 0));
  else if (by === "az") list.sort((a, b) => a.name_ar.localeCompare(b.name_ar, "ar"));
  return list;
}
function pageGames() {
  const all = S.games;
  if (PAGE === "mine") return all.filter((g) => g.mine);
  if (PAGE === "updates") return all.filter((g) => g.status && g.status.update_available);
  return all;
}
const OTHERS = "تعريبات أخرى";
function groupsOf(list) {
  if (PAGE === "mine") {
    const need = [], ready = [], done = [], other = [];
    for (const g of list) {
      const st = (g.status || {}).state;
      if (needsYou(g)) need.push(g);
      else if (st === "ready" || st === "build_differs") ready.push(g);
      else if (INSTALLED.includes(st)) done.push(g);
      else other.push(g);
    }
    return [["w", "تحتاج انتباهك", need], ["", "جاهزة للتثبيت", ready], ["k", "مثبّتة", done], ["", "أخرى", other]];
  }
  if (PAGE === "all" && !S.query) {
    return [["", "على هذا الحاسوب", list.filter((g) => g.mine)], ["", OTHERS, list.filter((g) => !g.mine)]];
  }
  return [["", "", list]];
}
function renderChips(base) {
  const opts = [["", "الكل", base.length + (PAGE === "all" && !SORT.scope ? teamGames(S.query).length : 0)], ["installed", "المثبّتة", base.filter((g) => INSTALLED.includes(g.status.state)).length],
    ["new", "المضافة حديثاً", base.filter(isNew).length]];
  $("chips").replaceChildren(...opts.map(([k, t, n]) => el("button", {type: "button", class: "chip", "aria-pressed": String(SHOW === k), "data-show": k,
    onclick: () => { SHOW = k; renderList(); $("chips").querySelector(`[data-show="${k}"]`)?.focus(); }},
    el("span", {text: t}), el("span", {class: "cn", text: String(n)}))));
}
/* the teams' games arrived after our list was drawn: put them in beside it (drawing 1000 rows again fetches every picture) */
function addTeams() {
  const uls = [...$("lbody").querySelectorAll(".tiles, .lrows")];
  const theirs = SHOW || SORT.scope || S.query ? [] : teamGames("");
  const last = uls.find((u) => u.getAttribute("aria-label") === OTHERS), here = uls.find((u) => u !== last);
  const owned = theirs.filter((x) => x.owned), rest = theirs.filter((x) => !x.owned);
  if (!theirs.length || rest.length > teamMax || (rest.length && !last) || (owned.length && !here)) { renderList(); return; }
  for (const [ul, list] of [[here, owned], [last, rest]]) {
    if (!list.length) continue;
    ul.append(...list.map(teamCard));
    const n = ul.previousElementSibling && ul.previousElementSibling.querySelector(".ghn");
    if (n) n.textContent = String(ul.children.length);
  }
  renderChips(pageGames());
  $("count").textContent = uls.reduce((n, u) => n + u.children.length, 0) + " تعريب";
}
function renderList() {
  const s = S;
  const base = pageGames();
  const view = sortFilter(base);
  if (PAGE === "all") loadTeams();
  const theirs = PAGE === "all" && !SHOW && !SORT.scope ? teamGames(s.query) : [];
  renderChips(base);
  const body = $("lbody");
  const keep = body.querySelector(".lrows, .tiles, .empty, .nogames") ? body.scrollTop : 0;
  const out = [];
  if (busyId === "") out.push(el("div", {class: "note r"}, el("strong", {text: jobTitle()}), el("div", {class: "progress", "data-progress": APP_JOB_ALL, hidden: true})));
  const none = PAGE === "mine" && !s.query && s.games.length > 0 && base.length === 0 && !s.catalog.error_ar;
  $("lhead").hidden = none; $("chips").hidden = none || PAGE === "updates";   // nothing to search or filter: the reasons only
  if (none) out.push(noGames(s));
  else if (!view.length && !theirs.length) out.push(emptyState(base));
  else {
    const cards = (games) => games.map(VIEW === "covers" ? tile : row);
    const split = theirs.length && !s.query;
    for (const [tone, title, games] of groupsOf(view)) {
      const last = theirs.length && (!split || title === OTHERS), team = !theirs.length ? [] : split ? theirs.filter((x) => x.owned === (title !== OTHERS)) : theirs;
      if (theirs.length) {
        if (!games.length && !team.length) continue;
        const n = games.length + team.length;
        if (title) out.push(el("h2", {class: "gh " + tone}, el("span", {text: title}), el("span", {class: "ghn", text: String(n)})));
        out.push(el("ul", {class: VIEW === "covers" ? "tiles" : "lrows", "aria-label": title || TITLE[PAGE]}, ...cards(games), ...team.slice(0, last ? teamMax : undefined).map(teamCard)));
        if (last && team.length > teamMax) out.push(el("button", {type: "button", id: "team-more", text: "اعرض المزيد", onclick: () => {
          const at = games.length + teamMax; teamMax += TEAM_STEP; renderList();
          const uls = $("lbody").querySelectorAll(".tiles, .lrows"); uls[uls.length - 1].children[at]?.querySelector('[data-act="open"]').focus(); }}));
        continue;
      }
      if (!games.length) continue;
      if (title) out.push(el("h2", {class: "gh " + tone}, el("span", {text: title}), el("span", {class: "ghn", text: String(games.length)})));
      out.push(el("ul", {class: VIEW === "covers" ? "tiles" : "lrows", "aria-label": title || TITLE[PAGE]}, ...games.map(VIEW === "covers" ? tile : row)));
    }
  }
  body.replaceChildren(...out);
  body.scrollTop = keep;
  /* the page's own counts and buttons */
  const total = view.length + theirs.length;
  $("count").textContent = s.query ? (total ? total + " نتيجة" : "لا نتائج") : (total ? total + (PAGE === "updates" ? " تحديث" : " تعريب") : "");
  const ready = base.some((g) => g.status.state === "ready");
  $("installall").parentElement.hidden = PAGE !== "mine" || !!s.query || !base.length;
  $("installall").disabled = busyId !== null || !ready;
  $("installall-why").hidden = busyId === null && ready;
  $("installall-why").textContent = busyId !== null ? "انتظر حتى تنتهي العملية الجارية" : "لا توجد لعبة جاهزة للتثبيت الآن";
  const ups = s.games.filter((g) => g.status && g.status.update_available).length;
  $("updateall").hidden = !ups || !!s.query || PAGE === "all";
  $("updateall").textContent = "حدّث كل التعريبات (" + ups + ")";
  $("updateall").disabled = busyId !== null;
  $("sortbtn").classList.toggle("on", !!(SORT.by || SORT.scope));
  $("view-rows").setAttribute("aria-pressed", String(VIEW === "rows"));
  $("view-covers").setAttribute("aria-pressed", String(VIEW === "covers"));
}
function emptyState(base) {
  const s = S;
  const box = el("div", {class: "empty", id: "empty"});
  const link = el("button", {type: "button", class: "secondary", text: "اطلب تعريب لعبة", onclick: () => requestGame(s.query)});
  if (s.query) {
    box.append(el("span", {class: "eic"}, icon("search")), el("h2", {text: "لا توجد نتائج لـ «" + s.query + "»"}),
      el("p", {text: "جرّب الاسم الإنجليزي أو جزءاً من الاسم. إن لم تكن اللعبة في الفهرس بعد فاطلب تعريبها."}),
      el("div", {class: "acts"}, link, PAGE !== "all" ? el("button", {type: "button", class: "ghost", text: "ابحث في كل التعريبات",
        onclick: () => { const v = $("q").value; goPage("all"); $("q").value = v; $("qclear").hidden = !v; load(); }}) : null));
  } else if (base.length) {
    box.append(el("span", {class: "eic"}, icon("sort")), el("h2", {text: "لا تعريبات تطابق هذا الاختيار"}),
      el("div", {class: "acts"}, el("button", {type: "button", class: "secondary", text: "اعرض الكل", onclick: () => { SHOW = ""; SORT.scope = ""; buildSortMenu(); renderList(); }})));
  } else if (PAGE === "updates") {
    box.append(el("span", {class: "eic"}, icon("ok")), el("h2", {text: "كل تعريباتك محدَّثة"}),
      el("p", {text: "حين يصدر تحديث لتعريب مثبّت عندك يظهر هنا."}),
      el("div", {class: "acts"}, el("button", {type: "button", class: "ghost", text: "حدّث الفهرس الآن", onclick: refreshCatalog})));
  } else {
    box.append(el("span", {class: "eic"}, icon("shelf")), el("h2", {text: s.catalog.error_ar ? "الفهرس غير متاح الآن" : "لا توجد تعريبات في الفهرس بعد"}),
      el("p", {text: s.catalog.error_ar ? "تحقق من اتصالك بالإنترنت ثم اضغط «حدّث الفهرس»." : "عد لاحقاً، أو اطلب تعريب لعبتك."}),
      el("div", {class: "acts"}, link));
  }
  return box;
}

/* the list header: sort / filter menu, rows / covers */
const SORTS = [["", "ترتيب الفهرس"], ["status", "ما يحتاج انتباهك أولاً"], ["newest", "الأحدث"], ["downloads", "الأكثر تنزيلاً"], ["az", "الاسم (أ–ي)"]];
const SCOPES = [["", "كل الأنواع"], ["full", "تعريب كامل"], ["menus", "القوائم فقط"]];
function buildSortMenu() {
  const m = $("sort-menu");
  const item = (k, v, t) => {
    const b = menuButton({text: t, act: "sort-" + k + "-" + (v || "all"), run: () => { SORT[k] = v; buildSortMenu(); if (S) renderList(); }}, "menuitemradio");
    b.setAttribute("aria-checked", String(SORT[k] === v));
    return b;
  };
  m.replaceChildren(el("div", {class: "mh", "aria-hidden": "true", text: "رتّب حسب"}), ...SORTS.map(([v, t]) => item("by", v, t)),
    el("div", {class: "sep", role: "separator"}), el("div", {class: "mh", "aria-hidden": "true", text: "نوع التعريب"}), ...SCOPES.map(([v, t]) => item("scope", v, t)));
}
buildSortMenu();
wireMenu($("sortbtn"), $("sort-menu"));
wireMenu($("problem"), $("problem-menu"));
wireMenu($("morebtn"), $("more-menu"));
function setView(v) {
  if (VIEW === v) return;
  VIEW = v;
  if (S) { renderList(); saveSetting({list_view: v}); }
}
$("view-rows").addEventListener("click", () => setView("rows"));
$("view-covers").addEventListener("click", () => setView("covers"));
$("appchanges").addEventListener("click", () => appChangesDialog());
$("appcheck").addEventListener("click", () => appCheck());

/* ---------------------------------------------------------------- the running job: the side bar's card and the status bar */
function jobTitle() {
  if (busyId === null) return "";
  if (busyId === APP_JOB) return "تحديث مكتبة عرّبها";
  if (lastJob && lastJob.kind === "auto-update") return "تحديث تلقائي لتعريباتك";
  if (busyId === "") return "عملية على كل التعريبات";
  const g = S && S.games.find((x) => x.id === busyId);
  return g ? g.name_ar : "";
}
function jobChrome() {
  const card = $("jobcard"), sb = $("sb-job");
  if (busyId === null || !lastJob) { card.replaceChildren(); sb.replaceChildren(); return; }
  const j = lastJob;
  const pct = j.total && j.step === "download" ? Math.min(100, Math.round(j.got * 100 / j.total)) : null;
  const step = (STEP_AR[j.step] ? "جارٍ: " + STEP_AR[j.step] : "جارٍ العمل") + (pct === null ? "…" : " " + pct + "%");
  const name = jobTitle();
  let b = card.querySelector(".job");
  if (!b) {
    b = el("button", {type: "button", class: "job", "data-act": "job", onclick: () => {
      if (busyId) { if (busyId === APP_JOB) goPage("settings", "set-app"); else openFromAnywhere(busyId); }
      else if (lastJob && lastJob.kind === "auto-update") goPage("settings", "set-auto");
      else goPage("mine");
    }}, el("span", {class: "jt"}, el("i", {class: "dot", "aria-hidden": "true"}), el("span", {text: "يعمل الآن"})),
      el("span", {class: "jg"}), el("span", {class: "js"}), el("span", {class: "mini"}, el("i")), el("span", {class: "jring", "aria-hidden": "true"}, el("i")));
    card.replaceChildren(b);
  }
  b.querySelector(".jg").textContent = name;
  b.querySelector(".js").textContent = step;
  b.setAttribute("aria-label", "يعمل الآن: " + name + "، " + step);
  b.querySelector(".mini").classList.toggle("indet", pct === null);
  b.querySelector(".mini i").style.setProperty("width", pct === null ? "" : pct + "%");
  b.querySelector(".jring").style.setProperty("--p", String(pct === null ? 30 : pct));
  b.querySelector(".jring i").textContent = pct === null ? "…" : String(pct);
  sb.replaceChildren(el("i", {class: "dot", "aria-hidden": "true"}), el("span", {text: name + " · " + step}));
}

/* ---------------------------------------------------------------- settings: one page in sections */
function sourceInfo(g) {
  dialog("المصدر والبصمة: «" + g.name_ar + "»", [
    el("p", {text: "نتحقق من كل ملف ننزّله بهذه البصمة (SHA-256) قبل أن نلمس اللعبة."}),
    el("p", {class: "small", text: "رابط الملف:"}), el("pre", {class: "ltr diag", dir: "ltr", text: g.zip_url || "—"}),
    el("p", {class: "small", text: "البصمة:"}), el("pre", {class: "ltr diag", dir: "ltr", text: g.sha256})],
    [{text: "حسناً", value: true, cls: "primary"}]);
}

function applySettings(st) {
  if (!st) return;
  const r = document.documentElement;
  if (st.theme === "auto") delete r.dataset.theme; else r.dataset.theme = st.theme;
  r.dataset.font = String(st.font);
  if (st.list_view === "rows" || st.list_view === "covers") VIEW = st.list_view;
}

async function saveSetting(body) {
  const r = await api("/api/settings", body);
  if (r.settings) { S.settings = r.settings; applySettings(r.settings); }
  else okOrToast(r);
  return r;
}

function segField(name, title, help, options, value, onPick) {
  const seg = el("div", {class: "seg", role: "radiogroup", "aria-label": title});
  for (const [v, label] of options) {
    const id = "set-" + name + "-" + v;
    const inp = el("input", {type: "radio", name, id, value: String(v)});
    inp.checked = String(value) === String(v);
    inp.addEventListener("change", () => onPick(v));
    seg.append(el("label", {for: id}, inp, el("span", {text: label})));
  }
  return el("div", {class: "field"}, el("div", {}, el("b", {text: title}), help ? el("small", {text: help}) : null), seg);
}
function swField(id, title, help, on, key) {
  const inp = el("input", {type: "checkbox", class: "sw", role: "switch", id, "aria-describedby": id + "-help"});
  inp.checked = !!on;
  inp.addEventListener("change", async () => {
    const r = await saveSetting({[key]: inp.checked});
    if (!r.settings) inp.checked = !inp.checked;
    else if (PAGE === "settings") settingsPage($("lbody"));
  });
  const h = typeof help === "string" ? el("small", {id: id + "-help", text: help}) : el("div", {class: "help", id: id + "-help"}, ...help);
  return el("div", {class: "field"}, el("div", {}, el("label", {for: id}, el("b", {text: title})), h), inp);
}
function setSection(id, title, ...kids) {
  return el("section", {class: "setsec", id, "aria-labelledby": id + "-h"}, el("h2", {id: id + "-h", text: title}), ...kids);
}
function settingsPage(body, section) {
  const fk = document.activeElement && body.contains(document.activeElement) ? focusKey(document.activeElement) : null;
  const keep = body.scrollTop;
  const st = S.settings;
  const c = S.catalog;
  $("count").textContent = "";
  const secs = [];
  secs.push(setSection("set-general", "عام",
    segField("theme", "المظهر", "", [["auto", "مثل ويندوز"], ["light", "فاتح"], ["dark", "داكن"]], st.theme, (v) => saveSetting({theme: v})),
    segField("font", "حجم الخط", "يكبّر البرنامج كله، لا النص وحده.", [[0, "عادي"], [1, "أكبر"], [2, "كبير جداً"]], st.font, (v) => saveSetting({font: v})),
    segField("view", "عرض القوائم", "صفوف قصيرة، أو أغلفة كبيرة للألعاب.", [["rows", "صفوف"], ["covers", "أغلفة"]], VIEW, (v) => { VIEW = v; saveSetting({list_view: v}); })));
  secs.push(setSection("set-windows", "التشغيل مع ويندوز",
    swField("set-autostart", "افحص التعريبات الجديدة مرة في اليوم عند تشغيل الحاسوب",
      "يعمل في الخلفية لحظات ثم يُغلق، ويُظهر تنبيهاً واحداً إن وجد تحديثاً لتعريباتك أو تعريباً جديداً لإحدى ألعابك. لا يغيّر شيئاً في ألعابك.", st.autostart, "autostart"),
    swField("set-reapply", "أعد التعريب تلقائياً إن أرجع Steam ملفات اللعبة إلى الإنجليزية",
      "مع الفحص اليومي فقط، وحين يكون التعريب مجرَّباً على نسخة لعبتك واللعبة مغلقة. نخبرك بتنبيه بعدها.", st.auto_reapply, "auto_reapply")));
  /* «حدّث تعريباتي وحدك»: when it runs and on what conditions, said plainly; what failed; what runs now */
  const autoHelp = [el("span", {text: "حين يصدر تحديث لتعريب مثبّت عندك نثبّته بلا ضغطة منك."}), el("ul", {},
    el("li", {text: "متى: والبرنامج مفتوح، بعد دقيقتين من فتحه ثم مرة كل ساعة. ومع الفحص اليومي عند تشغيل الحاسوب إن كان «التشغيل مع ويندوز» مفعّلاً."}),
    el("li", {text: "بشروط: التحديث مجرَّب على نسخة لعبتك، واللعبة مغلقة، وSteam مغلق أو لا يحدّث هذه اللعبة، والمساحة تكفي، ولا عملية أخرى تجري، والفهرس جاء للتو من الإنترنت."}),
    el("li", {text: "لا نلمس تعريباً تغيّرت ملفاته، أو ثُبّت يدوياً، أو معه تعديلات أخرى: نتركه لك لتنظر فيه."}),
    el("li", {text: "محاولة واحدة لكل نسخة. إن تعذّرت تراها هنا وفي «ألعابي»، فحدّثه بنفسك بضغطة."}),
    el("li", {text: "نتحقق من الملف المنزّل قبل أي تغيير، ونحتفظ بالنسخة السابقة لترجع إليها من تفاصيل اللعبة."}))];
  const auto = [swField("set-autoupdate", "حدّث تعريباتي وحدك", autoHelp, st.auto_update, "auto_update")];
  if (st.auto_update && !st.autostart) auto.push(el("p", {class: "note", text: "«التشغيل مع ويندوز» متوقف، فنحدّث فقط والبرنامج مفتوح."}));
  if (busyId !== null && lastJob && lastJob.kind === "auto-update") {
    auto.push(el("div", {class: "note r", role: "status"}, el("strong", {text: "يعمل التحديث التلقائي الآن"}),
      el("div", {class: "progress", "data-progress": APP_JOB_ALL, hidden: true})));
  }
  const fails = S.auto_failed || [];
  if (fails.length) {
    const ul = el("ul", {class: "store-list"});
    for (const f of fails) {
      ul.append(el("li", {}, el("div", {}, el("strong", {text: f.name_ar + " ← " + f.version}), el("small", {class: "soft", text: f.message_ar || ""}),
        f.date ? el("small", {class: "soft"}, el("bdi", {dir: "ltr", text: f.date})) : null),
        el("button", {type: "button", class: "tonal", "data-act": "auto-open", text: "حدّثه الآن", "aria-label": "حدّث " + f.name_ar + " الآن",
          onclick: () => openFromAnywhere(f.id)})));
    }
    auto.push(el("div", {class: "note w"}, el("strong", {text: fails.length === 1 ? "تحديث لم يتم وحده" : "تحديثات لم تتم وحدها"}), ul));
  }
  secs.push(setSection("set-auto", "تحديث التعريبات", ...auto));
  /* the program itself */
  const app = [el("div", {class: "field"}, el("div", {}, el("b", {text: "إصدارك"}), el("small", {}, el("bdi", {dir: "ltr", text: S.version}))),
    el("button", {type: "button", class: "ghost", text: "ما الجديد في المكتبة", onclick: () => appChangesDialog()}))];
  if (c.library) {
    const lib = c.library;
    app.push(el("div", {class: "note r"}, el("strong", {text: "الإصدار " + lib.version + " متاح الآن"}),
      el("p", {text: lib.download ? "ننزّله ونتحقق منه، ثم تثبّته بضغطة. تعريباتك المثبّتة تبقى كما هي."
        : "لا نستطيع تنزيله والتحقق منه من داخل البرنامج، فصفحته الرسمية تُفتح في المتصفح."}),
      el("div", {class: "acts"},
        lib.download ? el("button", {type: "button", class: "primary", "data-act": "appupdate", "data-lock": "", text: "حدّث الآن (" + size(lib.size) + ")", onclick: () => appUpdate(lib)}) : null,
        (lib.changes_ar || []).length ? el("button", {type: "button", class: "ghost", text: "ما الجديد فيه", onclick: () => libChanges(lib)}) : null,
        el("button", {type: "button", class: "ghost", "data-act": "app-page", text: "افتح صفحة التنزيل في المتصفح",
          onclick: () => api("/api/open-page", {url: lib.url}).then(okOrToast)})),
      el("div", {class: "progress", "data-progress": APP_JOB, hidden: true})));
  } else if (c.origin !== "cache" && !c.error_ar) app.push(el("p", {class: "small soft", text: "لديك أحدث إصدار."}));
  app.push(el("div", {class: "acts"}, el("button", {type: "button", "data-act": "appcheck", text: "تحقّق الآن من وجود إصدار أحدث", onclick: () => appCheck()})));
  secs.push(setSection("set-app", "تحديث البرنامج", ...app));
  secs.push(setSection("set-lang", "حالة العربية في ألعابي",
    swField("set-langlookup", "اسأل متجر Steam هل في ألعابي عربية رسمية",
      "نرسل إلى متجر Steam رقم اللعبة فقط، لألعاب Steam التي على حاسوبك وليس لها تعريب عندنا، ونحفظ الجواب أسبوعاً. لا حساب ولا أي معلومة أخرى.",
      st.lang_lookup !== false, "lang_lookup")));
  /* files */
  const folder = el("div", {class: "field"}, el("div", {}, el("b", {text: "مجلد الملفات المنزّلة"}),
    el("span", {class: "pathline", text: st.download_dir || "مجلد التنزيلات (الافتراضي)"})),
    el("span", {class: "acts"},
      el("button", {type: "button", id: "set-folder-pick", text: "اختر مجلداً", onclick: async () => {
        const r = await api("/api/settings-folder", {});
        if (r.settings) { S.settings = r.settings; settingsPage(body); } else okOrToast(r);
      }}),
      st.download_dir ? el("button", {type: "button", class: "ghost", id: "set-folder-default", text: "الافتراضي", onclick: async () => {
        const r = await saveSetting({download_dir: ""}); if (r.settings) settingsPage(body);
      }}) : null));
  const actRow = (id, title, help, text, run, cls) => el("div", {class: "field"}, el("div", {}, el("b", {text: title}), el("small", {text: help})),
    el("button", {type: "button", id, class: cls || null, text, onclick: run}));
  secs.push(setSection("set-files", "الملفات والتخزين", folder,
    actRow("storage", "مساحة التخزين", "النسخ الاحتياطية والملفات المنزّلة، وما يمكن حذفه منها بأمان.", "اعرض المساحة", storageDialog),
    actRow("transfer", "انقل تعريباتي إلى جهاز آخر", "احفظ قائمة تعريباتك هنا وافتحها هناك.", "انقل تعريباتي", transferDialog),
    actRow("restoreall", "أزل كل التعريبات", "يُرجع ملفات كل لعبة الأصلية. نسألك قبل أن نبدأ.", "أزل كل التعريبات", restoreAll, "danger")));
  const nav = el("nav", {class: "setnav", "aria-label": "أقسام الإعدادات"}, ...secs.map((s) => el("button", {type: "button",
    text: s.querySelector("h2").textContent, onclick: () => { s.scrollIntoView({block: "start"}); s.querySelector("input, button")?.focus({preventScroll: true}); }})));
  body.replaceChildren(el("div", {class: "setwrap page-settings"}, nav, el("div", {}, ...secs)));
  if (busyId !== null) for (const b of body.querySelectorAll("#restoreall, #transfer, [data-lock]")) b.disabled = true;
  body.scrollTop = keep;
  if (section) document.getElementById(section)?.scrollIntoView({block: "start"});
  if (fk) restoreFocus(fk);
  if (busyId !== null) pollRender();
}

/* the first-run guide: ONE short window, closed by one press (its button, Esc or the ×); never shown again */
const GUIDE = [
  ["ابحث عن لعبتك", "ألعابك التي لها تعريب تظهر أولاً في «ألعابي»."],
  ["اضغط «ثبّت التعريب»", "نحفظ نسخة من ملفات اللعبة الأصلية أولاً، وتزيل التعريب بضغطة متى شئت."],
  ["أغلق اللعبة قبل التثبيت", "يمكن أن يبقى Steam مفتوحاً. إن نبّهك برنامج الحماية فلا تُطفئه؛ نخبرك كيف تسترجع الملف."],
];
async function guide() {
  saveSetting({guide_done: true});           // saved first: the guide never comes back, even if the app is closed now
  const ol = el("ol", {class: "guide"});
  for (const [h, t] of GUIDE) ol.append(el("li", {}, el("strong", {text: h}), el("span", {class: "small soft", text: t})));
  await dialog("أهلاً بك في مكتبة عرّبها", [ol], [{text: "فهمت، ابدأ", value: true, cls: "primary"}], {focus: "primary"});
}

/* ---------------------------------------------------------------- search */
const q = $("q");
q.addEventListener("input", () => {
  $("qclear").hidden = !q.value;
  clearTimeout(qTimer);
  qTimer = setTimeout(() => load(), 160);
});
q.addEventListener("keydown", (e) => { if (e.key === "Escape" && q.value) { e.preventDefault(); e.stopPropagation(); clearSearch(); } });
function clearSearch() { q.value = ""; $("qclear").hidden = true; load(); q.focus(); }
$("qclear").addEventListener("click", clearSearch);
function focusSearch() {
  if (!LIST_PAGES.has(PAGE)) goPage("all");
  if (matchMedia("(max-width:899px)").matches && SEL) closeGame();
  q.focus(); q.select();
}

/* ---------------------------------------------------------------- keyboard (e.code: the Arabic layout changes e.key) */
function focusedGame() {
  const a = document.activeElement;
  const c = a && a.closest && a.closest("#lbody .card[data-id]");
  const id = c ? c.dataset.id : (a && a.closest && a.closest("#detail") ? SEL : null);
  return id && S ? S.games.find((g) => g.id === id) || null : null;
}
function moveBy(d) {
  const cards = [...$("lbody").querySelectorAll(".card[data-id]")];
  const i = cards.indexOf(document.activeElement.closest(".card[data-id]"));
  const n = cards[Math.max(0, Math.min(cards.length - 1, i + d))];
  n?.querySelector('[data-act="open"]')?.focus();
  n?.scrollIntoView({block: "nearest"});
}
document.addEventListener("keydown", (e) => {
  if ($("dlg").open || e.defaultPrevented) return;
  const ctrl = e.ctrlKey || e.metaKey;
  const typing = editable(e.target) || (e.target && e.target.tagName === "SELECT");
  if (ctrl && !e.altKey && !e.shiftKey && (e.code === "KeyK" || e.code === "KeyF")) { e.preventDefault(); focusSearch(); return; }
  if (ctrl && !e.altKey && !e.shiftKey && /^Digit[1-6]$/.test(e.code)) { e.preventDefault(); goPage(PAGES[Number(e.code.slice(5)) - 1]); return; }
  if (ctrl && !e.altKey && e.code === "Comma") { e.preventDefault(); goPage("settings"); return; }
  if (e.code === "Escape" && !typing && !(e.target.closest && e.target.closest(".menu"))) {
    if (SEL) { e.preventDefault(); closeGame(); }
    return;
  }
  if (typing || e.altKey) return;
  if (!ctrl && e.code === "Slash") { e.preventDefault(); if (e.shiftKey) keysDialog(); else focusSearch(); return; }
  const g = focusedGame();
  if (ctrl && (e.code === "KeyP" || e.code === "KeyO")) {
    e.preventDefault();                                     // never the browser's print / open file
    if (!g) return;
    const st = g.status || {};
    if (e.code === "KeyP") {
      if (st.state === "installed" && st.can_play && busyId === null) playOne(g);
      else toast("لا يمكن تشغيل «" + g.name_ar + "» من هنا الآن: " + stateOf(g).label + ".", true);
    } else if (st.source) openFolder(g);
    else toast("لا نعرف مجلد «" + g.name_ar + "» على هذا الحاسوب.", true);
    return;
  }
  if (ctrl || !g) return;
  if (e.code === "Delete") {
    if (busyId !== null) return;
    const acts = actionsFor(g, g.status || {}, () => CONFIRMED.has(g.id));
    const rm = [acts.primary, ...acts.more].find((x) => x && x.danger);
    if (rm) { e.preventDefault(); rm.run(); }
    return;
  }
  const inList = e.target.closest && e.target.closest("#lbody .card");
  if (!inList) return;
  const covers = VIEW === "covers";
  if (e.code === "ArrowDown" || e.code === "ArrowUp") {
    e.preventDefault();
    const tiles = $("lbody").querySelector(".tiles");
    const per = covers && tiles ? Math.max(1, Math.round(tiles.clientWidth / inList.getBoundingClientRect().width)) : 1;
    moveBy((e.code === "ArrowDown" ? 1 : -1) * per);
  } else if (covers && (e.code === "ArrowLeft" || e.code === "ArrowRight")) {
    e.preventDefault(); moveBy(e.code === "ArrowLeft" ? 1 : -1);        // right to left: «next» is to the left
  } else if (e.code === "Home" || e.code === "End") {
    e.preventDefault(); moveBy(e.code === "Home" ? -1e6 : 1e6);
  }
});

/* ---------------------------------------------------------------- the catalog while the app stays open (2026-12-10)
   A translation published while the library is open shows up without a restart: a quiet refresh every 30 minutes,
   and on coming back to the window when the last one is 10+ minutes old. Never during a job, a dialog or with a
   ticked confirm box (a re-render would lose it); keyboard focus is put back by load(). */
const AUTO_REFRESH_MS = 30 * 60 * 1000;
const FOCUS_REFRESH_MS = 10 * 60 * 1000;
let lastFresh = Date.now();
function autoRefreshOk(minAge) {
  if (Date.now() - lastFresh < minAge || document.hidden || busyId !== null || $("dlg").open) return false;
  return !document.querySelector('input[data-act="confirm"]:checked');   // load() puts focus back by game + action
}
async function autoRefresh(minAge) {
  if (!autoRefreshOk(minAge)) return;
  try { await load({refresh: true, quiet: true}); } catch (e) { /* offline: the next turn */ }
}
setInterval(() => autoRefresh(AUTO_REFRESH_MS), 60 * 1000);
addEventListener("focus", () => autoRefresh(FOCUS_REFRESH_MS));
document.addEventListener("visibilitychange", () => { if (!document.hidden) autoRefresh(FOCUS_REFRESH_MS); });

/* ---------------------------------------------------------------- heartbeat: the app closes ~30 s after the page is gone.
   It also names the job that runs: one the app started by itself («حدّث تعريباتي وحدك») shows here within 10 s. */
async function beat() {
  const r = await api("/api/heartbeat", {});
  if (!S || !r || !r.job || r.job.state !== "running" || busyId !== null || jobStarting) return;
  busyId = r.job.game || "";
  lastJob = r.job;
  render();
  poll(r.job.id, S.games.find((g) => g.id === r.job.game) || null);
}
beat();
setInterval(beat, 10000);
addEventListener("pagehide", () => {
  try { fetch("/api/bye", {method: "POST", keepalive: true, headers: {"X-Arrabha-Token": TOKEN, "Content-Type": "application/json"}, body: "{}"}); } catch (e) { /* closing */ }
});

goPage("mine");
q.focus();
load();
