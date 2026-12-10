/* مكتبة عرّبها: the page. Text only through textContent (catalog data is remote data), links only after a check. */
"use strict";

const $ = (id) => document.getElementById(id);
const STEP_AR = {download: "تنزيل", verify: "تحقق", backup: "نسخة احتياطية", install: "تثبيت"};
const STEPS = ["download", "verify", "backup", "install"];
const ICON = {
  ok: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  warn: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17.5v.01"/>',
  bad: '<circle cx="12" cy="12" r="9"/><path d="M15 9l-6 6M9 9l6 6"/>',
  idle: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
  down: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
};
/* the session token: given once in the window URL's fragment, kept for this tab only, sent on every /api/* call */
const TOKEN = (() => {
  const h = new URLSearchParams(location.hash.slice(1));
  const t = h.get("t");
  if (t) sessionStorage.setItem("arrabha-token", t);
  return t || sessionStorage.getItem("arrabha-token") || "";
})();
const DEEP = new URLSearchParams(location.hash.slice(1));     // screenshots / deep links: #t=..&confirm-remove=<id>
if (location.hash) history.replaceState(null, "", location.pathname);
addEventListener("hashchange", () => {          // the same tab given a new run's URL: take its token, start over
  const t = new URLSearchParams(location.hash.slice(1)).get("t");
  if (t) { sessionStorage.setItem("arrabha-token", t); location.replace(location.pathname); }
});
let S = null;               // the last /api/state
let guideShown = false;
let busyId = null;          // the game whose job runs ("" for an all-games job)
let qTimer = null;

function el(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids) if (c) n.append(c);
  return n;
}
function icon(name) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "ic"); s.setAttribute("aria-hidden", "true");
  s.innerHTML = ICON[name];            // fixed strings above only
  return s;
}
function mb(n) { return (n / 1048576).toFixed(n < 10485760 ? 1 : 0) + " ميغابايت"; }
function size(n) {                       // small files too: never «0.0 ميغابايت»
  if (n >= 1048576) return mb(n);
  return n >= 1024 ? Math.round(n / 1024) + " كيلوبايت" : "أقل من 1 كيلوبايت";
}
function safeHttps(u) {
  try { const x = new URL(u); return x.protocol === "https:" ? x.href : ""; } catch (e) { return ""; }
}

async function api(path, body) {
  const headers = {"X-Arrabha-Token": TOKEN};
  const opt = body === undefined ? {headers} : {method: "POST", headers: Object.assign(headers, {"Content-Type": "application/json"}), body: JSON.stringify(body)};
  let r;
  try { r = await fetch(path, opt); } catch (e) {
    return {ok: false, message_ar: "البرنامج لا يستجيب. أغلقه ثم افتحه من جديد."};
  }
  try { return await r.json(); } catch (e) { return {ok: false, message_ar: "ردّ غير متوقع من البرنامج. حاول مرة أخرى."}; }
}

/* ---------------------------------------------------------------- toasts + dialog */
/* the ONE live region for results: #toasts (top centre, never over the card buttons) */
function toast(text, bad, action) {
  placeToasts();
  const t = el("div", {class: "toast" + (bad ? " bad" : "")}, el("p", {text}));
  if (action) t.append(el("button", {type: "button", class: "toast-act", text: action.text, onclick: () => { t.remove(); action.run(); }}));
  t.append(el("button", {type: "button", class: "toast-x", "aria-label": "أغلق التنبيه", text: "×", onclick: () => t.remove()}));
  $("toasts").append(t);
  let left = action ? 10000 : 8000, timer = null;
  const arm = () => { timer = setTimeout(() => t.remove(), left); };
  t.addEventListener("mouseenter", () => clearTimeout(timer));
  t.addEventListener("focusin", () => clearTimeout(timer));
  t.addEventListener("mouseleave", arm);
  arm();
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("dlg").open && $("toasts").lastElementChild) $("toasts").lastElementChild.remove();
});

/* focus keys survive re-renders: the card id + the action (data-act) */
function focusKey(n) {
  if (!n || !n.closest) return null;
  const c = n.closest("[data-id]");
  return {id: c ? c.dataset.id : null, act: n.dataset ? n.dataset.act || null : null, elId: n.id || null};
}
function restoreFocus(k) {
  if (!k) return false;
  let n = null;
  if (k.id) {
    const cs = document.querySelectorAll(`.card[data-id="${CSS.escape(k.id)}"]`);
    for (const c of cs) { n = (k.act && c.querySelector(`[data-act="${CSS.escape(k.act)}"]:not([disabled])`)) || c.querySelector('[data-act="more"]') || c.querySelector("button:not([disabled])"); if (n) break; }
  } else if (k.elId) n = document.getElementById(k.elId);
  if (n && n.isConnected) { n.focus(); return true; }
  return false;
}

let lastFocus = null;
let dlgResolve = null;      // the promise of the dialog on screen: answered null when another dialog replaces it
function dialog(title, body, buttons, opts = {}) {
  const d = $("dlg");
  if (dlgResolve) { const r = dlgResolve; dlgResolve = null; r(null); }
  if (d.open) d.close();
  else lastFocus = focusKey(document.activeElement);
  d.classList.remove("wide");
  $("dlg-title").textContent = title;
  const b = $("dlg-body"); b.replaceChildren(...[].concat(body));
  const a = $("dlg-actions"); a.replaceChildren();
  return new Promise((resolve) => {
    let done = false;
    const answer = (v) => { if (done) return; done = true; if (dlgResolve === answer) dlgResolve = null; resolve(v); };
    dlgResolve = answer;
    for (const x of buttons) {
      a.append(el("button", {type: "button", class: x.cls || "ghost", text: x.text, onclick: () => { answer(x.value); d.close(); }}));
    }
    /* The "close" event is queued: when one dialog leads straight to the next (the guide, a confirm then a
       result), the old dialog's event arrives while the new one is already open. It must not empty or answer
       the new dialog (that left an open window with no text and no buttons, and the page frozen under it). */
    d.onclose = () => {
      if (d.open) return;
      answer(null); b.replaceChildren(); a.replaceChildren(); d.classList.remove("wide"); restoreFocus(lastFocus);
    };
    d.showModal();                 // modal: the rest of the page is inert while it is open
    b.scrollTop = 0; d.scrollTop = 0;
    const want = opts.focus === "primary" ? a.querySelector(".primary")
      : opts.focus === "first" ? b.querySelector("input, select, textarea, button, [tabindex]") : null;
    (want || a.querySelector("button"))?.focus();
  });
}
$("dlg-x").addEventListener("click", () => $("dlg").close());   // every window can be closed, always
function confirmDanger(title, lines, yes) {
  return dialog(title, lines.map((t) => el("p", {text: t})),
    [{text: "إلغاء", value: false}, {text: yes, value: true, cls: "danger primary"}]);
}

/* ---------------------------------------------------------------- state */
async function load(opts = {}) {
  const q = $("q").value.trim();
  const url = "/api/state?q=" + encodeURIComponent(q) + (opts.refresh ? "&refresh=1" : "");
  const s = await api(url);
  if (!s.games) { banners([{cls: "bad", text: s.message_ar || "تعذّر تحميل الصفحة."}]); return; }
  S = s;
  const resume = s.job && s.job.state === "running" && busyId === null;   // a job started before this page opened
  if (resume) { busyId = s.job.game || ""; lastJob = s.job; }
  const fk = document.activeElement && document.activeElement !== document.body && !$("dlg").open ? focusKey(document.activeElement) : null;
  render();
  if (!guideShown && s.settings && !s.settings.guide_done && !opts.quiet && !DEEP.get("confirm-remove")) { guideShown = true; guide(); }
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
}

function banners(list) {
  $("banners").replaceChildren(...list.map((b) => {
    const n = el("div", {class: "banner " + (b.cls || ""), role: b.cls === "bad" ? "alert" : null}, el("p", {text: b.text}));
    if (b.button) n.append(b.button);
    return n;
  }));
}

function render() {
  const s = S;
  applySettings(s.settings);
  $("ver").textContent = s.version;
  const wn = (s.whats_new || []).length;
  $("whatsnew-n").textContent = wn ? String(wn) : "";
  $("whatsnew-n").hidden = !wn;
  $("whatsnew").setAttribute("aria-label", wn ? "ما الجديد: " + wn : "ما الجديد: لا جديد الآن");
  $("request").href = safeHttps(s.request_url) || "https://fastkiwi.app/";
  const c = s.catalog;
  const offline = c.origin === "cache" || (!!c.error_ar);
  $("catdate").textContent = offline ? "بلا اتصال · آخر تحديث " + (c.updated || "غير معروف") : (c.updated ? "آخر تحديث للفهرس: " + c.updated : "");
  const bs = [];
  if (s.blocked_ar) bs.push({cls: "bad", text: s.blocked_ar,
    button: el("button", {type: "button", class: "primary", text: "فهمت", onclick: ackCorrupt})});
  if (c.error_ar) bs.push({cls: "bad", text: c.error_ar,
    button: el("button", {type: "button", class: "ghost", text: "حاول مرة أخرى", onclick: () => load({refresh: true})})});
  if (c.warning_ar) bs.push({cls: "warn", text: c.warning_ar});
  if (c.library) {
    const lib = c.library;
    bs.push({text: "الإصدار " + lib.version + " من «مكتبة عرّبها» متاح الآن." + (lib.download ? "" : " نزّله من صفحته الرسمية."),
      button: el("span", {class: "bbtns"},
        lib.download ? el("button", {type: "button", class: "primary", "data-act": "appupdate", text: "نزّل التحديث (" + size(lib.size) + ")",
          onclick: () => appUpdate(lib)}) : null,
        (lib.changes_ar || []).length ? el("button", {type: "button", class: "ghost", text: "ما الجديد فيه", onclick: () => libChanges(lib)}) : null,
        el("button", {type: "button", class: lib.download ? "ghost" : "secondary", text: "افتح صفحة التنزيل",
          onclick: () => api("/api/open-page", {url: lib.url})}),
        el("div", {class: "progress", "data-progress": APP_JOB, hidden: true}))});
  }
  for (const r of s.recovered || []) {
    bs.push({cls: r.ok ? "" : "bad", text: r.ok ? "كانت عملية سابقة قد انقطعت، فأكملناها وأرجعنا اللعبة إلى حالة سليمة. " + (r.message_ar || "") : (r.message_ar || "عملية سابقة لم تكتمل.")});
  }
  if ((s.news || []).length) {
    const ups = s.news.filter((x) => x.kind === "update").map((x) => x.name_ar);
    const undone = s.news.filter((x) => x.kind === "reverted" || x.kind === "game_updated").map((x) => x.name_ar);
    const fresh = s.news.filter((x) => x.kind === "owned_new").map((x) => x.name_ar);
    const parts = [];
    if (undone.length) parts.push("توقّف التعريب في " + undone.join("، ") + " لأن Steam حدّث اللعبة أو أرجع ملفاتها؛ تجد الحل على بطاقتها");
    if (ups.length) parts.push("تحديث لتعريب: " + ups.join("، "));
    if (fresh.length) parts.push("تعريب جديد للعبة عندك: " + fresh.join("، "));
    bs.push({cls: "news", text: parts.join(". ") + ".",
      button: el("button", {type: "button", class: "ghost", text: "حسناً", onclick: () => api("/api/news-dismiss", {}).then(() => load({quiet: true}))})});
  }
  banners(bs);

  const view = sortFilter(s.games);
  const mine = view.filter((g) => g.mine);
  const rest = view.filter((g) => !g.mine);
  $("mine").hidden = mine.length === 0;
  $("mine-grid").replaceChildren(...mine.map((g) => card(g, "m")));
  $("all-grid").replaceChildren(...rest.map((g) => card(g, "a")));
  $("all-h").textContent = mine.length ? "تعريبات أخرى" : "كل التعريبات";
  noGames(s);
  $("all").hidden = rest.length === 0 && s.games.length > 0;
  $("count").textContent = s.query ? (s.games.length ? s.games.length + " نتيجة" : "لا نتائج") : (s.games.length ? s.games.length + " تعريب" : "");
  const ready = mine.some((g) => g.status.state === "ready");
  $("installall").hidden = !!s.query;
  $("installall").disabled = busyId !== null || !ready;
  $("installall-why").hidden = !!s.query || (busyId === null && ready);
  $("installall-why").textContent = busyId !== null ? "انتظر حتى تنتهي العملية الجارية" : "لا توجد لعبة جاهزة للتثبيت الآن";
  $("restoreall").disabled = busyId !== null;
  const ups = s.games.filter((g) => g.status && g.status.update_available).length;
  $("updateall").hidden = !ups || !!s.query;
  $("updateall").textContent = "حدّث كل التعريبات (" + ups + ")";
  $("updateall").disabled = busyId !== null;

  const empty = $("empty");
  empty.hidden = s.games.length > 0;
  if (s.games.length && !view.length) {
    empty.hidden = false;
    $("all").hidden = false;
    empty.replaceChildren(el("h3", {text: "لا تعريبات تطابق هذا الاختيار"}),
      el("p", {}, el("button", {type: "button", class: "secondary", text: "اعرض الكل", onclick: () => {
        $("show").value = ""; $("scope").value = ""; render(); }})));
  }
  if (!s.games.length) {
    const link = el("button", {type: "button", class: "secondary", text: "اطلب تعريب لعبة", onclick: () => requestGame(s.query)});
    empty.replaceChildren(...(s.query
      ? [el("h3", {text: "لا توجد نتائج لـ «" + s.query + "»"}),
         el("p", {}, document.createTextNode("جرّب الاسم الإنجليزي أو جزءاً من الاسم. إن لم تكن اللعبة في الفهرس بعد، "), link, document.createTextNode("."))]
      : [el("h3", {text: c.error_ar ? "الفهرس غير متاح الآن" : "لا توجد تعريبات في الفهرس بعد"}),
         el("p", {text: c.error_ar ? "تحقق من اتصالك بالإنترنت ثم اضغط «حدّث الفهرس»." : "عد لاحقاً، أو اطلب تعريب لعبتك."})]));
  }
  if (busyId !== null) pollRender();
}

/* ---------------------------------------------------------------- sort, filter, settings */
function sourceInfo(g) {
  dialog("المصدر والبصمة: «" + g.name_ar + "»", [
    el("p", {text: "نتحقق من كل ملف ننزّله بهذه البصمة (SHA-256) قبل أن نلمس اللعبة."}),
    el("p", {class: "small", text: "رابط الملف:"}), el("pre", {class: "ltr diag", dir: "ltr", text: g.zip_url || "—"}),
    el("p", {class: "small", text: "البصمة:"}), el("pre", {class: "ltr diag", dir: "ltr", text: g.sha256})],
    [{text: "حسناً", value: true, cls: "primary"}]);
}

const INSTALLED = ["installed", "disabled", "game_updated", "reverted", "playing_english"];
function sortFilter(games) {
  const scope = $("scope").value, by = $("sort").value, show = $("show").value;
  const recent = new Date(Date.now() - 45 * 86400000).toISOString().slice(0, 10);
  const pick = {
    mine: (g) => g.mine,
    installed: (g) => INSTALLED.includes(g.status.state),
    updates: (g) => !!g.status.update_available,
    new: (g) => (g.added || g.date || "") >= recent,
  }[show] || (() => true);
  const list = games.filter((g) => (!scope || g.scope === scope) && pick(g));
  const when = (g) => g.added || g.date || "";
  if (by === "newest") list.sort((a, b) => when(b).localeCompare(when(a)));
  else if (by === "downloads") list.sort((a, b) => (b.downloads || 0) - (a.downloads || 0));
  else if (by === "az") list.sort((a, b) => a.name_ar.localeCompare(b.name_ar, "ar"));
  return list;
}
$("sort").addEventListener("change", () => { if (S) render(); });
$("scope").addEventListener("change", () => { if (S) render(); });
$("show").addEventListener("change", () => { if (S) render(); });

function applySettings(st) {
  if (!st) return;
  const r = document.documentElement;
  if (st.theme === "auto") delete r.dataset.theme; else r.dataset.theme = st.theme;
  r.dataset.font = String(st.font);
}

async function saveSetting(body) {
  const r = await api("/api/settings", body);
  if (r.settings) { S.settings = r.settings; applySettings(r.settings); }
  else okOrToast(r);
  return r;
}

function radioGroup(name, legend, options, value, onPick) {
  const fs = el("fieldset", {class: "radios"}, el("legend", {text: legend}));
  for (const [v, label] of options) {
    const id = "set-" + name + "-" + v;
    const inp = el("input", {type: "radio", name, id, value: String(v), "aria-label": legend + ": " + label});
    inp.checked = String(value) === String(v);
    inp.addEventListener("change", () => onPick(v));
    fs.append(el("label", {for: id}, inp, el("span", {text: label})));
  }
  return fs;
}

async function settingsDialog() {
  const st = S.settings;
  const folderText = el("p", {class: "small", text: st.download_dir || "مجلد التنزيلات (الافتراضي)"});
  const folderRow = el("div", {class: "setrow"}, folderText,
    el("button", {type: "button", class: "ghost", text: "اختر مجلداً", onclick: async () => {
      const r = await api("/api/settings-folder", {});
      if (r.settings) { S.settings = r.settings; folderText.textContent = r.settings.download_dir; } else okOrToast(r);
    }}),
    el("button", {type: "button", class: "ghost", text: "الافتراضي", onclick: async () => {
      const r = await saveSetting({download_dir: ""}); if (r.settings) folderText.textContent = "مجلد التنزيلات (الافتراضي)";
    }}));
  const auto = el("input", {type: "checkbox", id: "set-auto"});
  auto.checked = !!st.autostart;
  auto.addEventListener("change", async () => { const r = await saveSetting({autostart: auto.checked}); if (!r.settings) auto.checked = !auto.checked; });
  await dialog("الإعدادات", [
    radioGroup("theme", "المظهر", [["auto", "تلقائي (مثل ويندوز)"], ["light", "فاتح"], ["dark", "داكن"]], st.theme, (v) => saveSetting({theme: v})),
    radioGroup("font", "حجم الخط", [[0, "عادي"], [1, "أكبر"], [2, "كبير جداً"]], st.font, (v) => saveSetting({font: v})),
    el("fieldset", {class: "radios"}, el("legend", {text: "مجلد الملفات المنزّلة"}), folderRow),
    el("fieldset", {class: "radios"}, el("legend", {text: "التشغيل مع ويندوز"}),
      el("label", {for: "set-auto"}, auto, el("span", {text: "افحص التعريبات الجديدة مرة في اليوم عند تشغيل الحاسوب"})),
      el("p", {class: "small soft", text: "يعمل في الخلفية لحظات ثم يُغلق، ويُظهر تنبيهاً واحداً إن وجد تحديثاً لتعريباتك أو تعريباً جديداً لإحدى ألعابك. لا يغيّر شيئاً في ألعابك."}))],
    [{text: "تمّ", value: true, cls: "primary"}], {focus: "first"});
}
$("settings").addEventListener("click", settingsDialog);

/* the first-run guide: ONE short window, closed by one press (its button, Esc or the ×); never shown again */
const GUIDE = [
  ["ابحث عن لعبتك", "ألعابك التي لها تعريب تظهر أولاً في «ألعابك المتوافقة»."],
  ["اضغط «ثبّت التعريب»", "نحفظ نسخة من ملفات اللعبة الأصلية أولاً، وتزيل التعريب بضغطة متى شئت."],
  ["أغلق اللعبة قبل التثبيت", "يمكن أن يبقى Steam مفتوحاً. إن نبّهك برنامج الحماية فلا تُطفئه؛ نخبرك كيف تسترجع الملف."],
];
async function guide() {
  saveSetting({guide_done: true});           // saved first: the guide never comes back, even if the app is closed now
  const ol = el("ol", {class: "guide"});
  for (const [h, t] of GUIDE) ol.append(el("li", {}, el("strong", {text: h}), el("span", {class: "small soft", text: t})));
  await dialog("أهلاً بك في مكتبة عرّبها", [ol], [{text: "فهمت، ابدأ", value: true, cls: "primary"}], {focus: "primary"});
}

function whatsNewDialog() {
  if (!(S.whats_new || []).length) {
    dialog("ما الجديد", [el("p", {text: "لا جديد الآن. نخبرك هنا حين يُضاف تعريب جديد أو يُحدَّث تعريب."})], [{text: "حسناً", value: true, cls: "primary"}]);
    return;
  }
  const ul = el("ul", {class: "wn"});
  for (const x of S.whats_new || []) {
    ul.append(el("li", {}, el("span", {class: "badge " + (x.kind === "new" ? "compat-ok" : ""), text: x.kind === "new" ? "جديد" : "تحديث"}),
      el("span", {text: " " + x.name_ar + " "}), el("bdi", {dir: "ltr", class: "soft", text: x.version}),
      x.added ? el("span", {class: "small soft", text: " · أُضيف " + x.added}) : null));
  }
  dialog("ما الجديد منذ آخر مرة", [ul], [{text: "حسناً", value: true, cls: "primary"}]);
}
$("whatsnew").addEventListener("click", whatsNewDialog);

/* ---------------------------------------------------------------- no game of the library on this PC */
function noGames(s) {
  const box = $("nogames");
  const none = !s.query && s.games.length > 0 && !s.games.some((g) => g.mine) && !s.catalog.error_ar
    && !$("show").value && !$("scope").value;
  box.hidden = !none;
  if (!none) { box.replaceChildren(); return; }
  const gp = s.games.filter((g) => g.status && g.status.gamepass).map((g) => g.name_ar);
  const ul = el("ul", {class: "why-list"},
    el("li", {}, el("strong", {text: "اللعبة غير مثبّتة بعد: "}), document.createTextNode("ثبّتها من Steam ثم اضغط «ابحث مرة أخرى».")),
    el("li", {}, el("strong", {text: "اللعبة في مجلد آخر أو على قرص آخر: "}),
      document.createTextNode("في بطاقة اللعبة اضغط زر النقاط (⋯) ثم «حدّد مجلد اللعبة».")),
    el("li", {}, el("strong", {text: "نسخة Game Pass أو متجر مايكروسوفت: "}),
      document.createTextNode("لا يُثبَّت عليها التعريب، لأن ويندوز يحمي ملفاتها" + (gp.length ? ". وجدنا منها: " + gp.join("، ") : "") + ".")),
    el("li", {}, el("strong", {text: "لعبتك ليست في المكتبة بعد: "}), document.createTextNode("اطلب تعريبها، ونعرّب الأكثر طلباً أولاً.")));
  box.replaceChildren(
    el("h2", {id: "nogames-h", text: "لم نجد على هذا الحاسوب لعبة لها تعريب هنا"}),
    el("p", {text: "التعريبات كلها تحت. هذه أسباب شائعة لعدم ظهور لعبتك، وما تفعله في كل حالة:"}), ul,
    el("div", {class: "acts"},
      el("button", {type: "button", class: "primary", text: "ابحث مرة أخرى", onclick: () => load({refresh: true})}),
      el("button", {type: "button", class: "secondary", text: "اطلب تعريب لعبة", onclick: () => requestGame("")}),
      el("button", {type: "button", class: "ghost", text: "مساعدة", onclick: () => helpDialog("notfound")})));
}

/* ---------------------------------------------------------------- help */
const HELP = [
  ["install", "كيف أثبّت تعريباً؟", [
    "ابحث عن لعبتك، ثم اضغط «ثبّت التعريب» على بطاقتها.",
    "نفحص أولاً: هل اللعبة مغلقة؟ هل تكفي المساحة؟ ثم نحفظ نسخة من ملفات اللعبة الأصلية قبل أي تغيير.",
    "بعد التثبيت شغّل اللعبة كالعادة. إن احتاجت خطوة منك لتظهر العربية نخبرك بها."]],
  ["notfound", "لماذا لا تظهر لعبتي في «ألعابك المتوافقة»؟", [
    "اللعبة غير مثبّتة، أو مثبّتة في مجلد لا نعرفه: افتح بطاقتها، اضغط زر النقاط (⋯)، ثم «حدّد مجلد اللعبة».",
    "نسخة Game Pass أو متجر مايكروسوفت لا تُدعم (انظر السؤال التالي).",
    "إن لم تكن اللعبة في المكتبة أصلاً فاضغط «اطلب تعريب لعبة»."]],
  ["gamepass", "عندي اللعبة من Game Pass أو متجر مايكروسوفت", [
    "ويندوز يحمي ملفات هذه النسخ فلا يمكن تعديلها، وهي تختلف عن نسخة Steam التي صُنع لها التعريب.",
    "لذلك لا نثبّت التعريب عليها كي لا تتلف اللعبة. التعريب يعمل مع نسخة Steam (أو المتجر المكتوب على البطاقة)."]],
  ["reverted", "رجعت اللعبة إلى الإنجليزية (تحدّثت اللعبة أو أعاد Steam الملفات)", [
    "حين يحدّث Steam اللعبة أو تختار «التحقق من سلامة الملفات» قد يعيد ملفات اللعبة الأصلية مكان التعريب.",
    "اضغط «أعد تثبيت التعريب» على بطاقة اللعبة. إن تحدّثت اللعبة فأزل التعريب أولاً ثم ثبّته من جديد.",
    "إن فعّلت «التشغيل مع ويندوز» من الإعدادات نخبرك بتنبيه حين يحدث هذا."]],
  ["antivirus", "نبّهني برنامج الحماية أو اختفى ملف", [
    "بعض برامج الحماية تظن خطأً أن ملفات التعريب خطرة. لا تُطفئ الحماية.",
    "اضغط «افتح أمان Windows» على البطاقة، ثم استرجع الملف من «سجل الحماية»، ثم اضغط «أعد المحاولة»."]],
  ["manual", "التثبيت اليدوي (بدون البرنامج)", [
    "من زر النقاط (⋯) اختر «نزّل الملف فقط»، ثم اضغط «خطوات التثبيت اليدوي».",
    "تظهر لك أربع خطوات مع زرّين: واحد يفتح الملف المنزّل، وآخر يفتح مجلد اللعبة. انسخ محتوى الملف إلى مجلد اللعبة.",
    "التثبيت من داخل البرنامج أفضل: يحفظ نسخة احتياطية وتزيله بضغطة."]],
  ["remove", "كيف أزيل التعريب أو ألعب بالإنجليزية؟", [
    "«أزل التعريب» يرجع ملفات اللعبة الأصلية كما كانت.",
    "«عطّل التعريب» يوقفه دون حذفه، و«فعّل» يعيده. و«العب بالإنجليزية هذه المرة» يعيده وحده بعد إغلاق اللعبة."]],
  ["page", "لماذا يفتح بعض التعريبات المتصفح؟", [
    "هذه التعريبات تُثبَّت بمثبّت خاص أو إضافة داخل اللعبة، والبرنامج لا يشغّل ملفات التعريب المنزّلة أبداً حفاظاً على أمانك.",
    "لذلك نفتح صفحة التعريب وفيها الخطوات."]],
  ["storage", "كم يأخذ البرنامج من مساحة؟", [
    "النسخ الاحتياطية لملفات ألعابك الأصلية تبقى ما دام التعريب مثبّتاً، وتُحذف حين تزيله.",
    "من «مساحة التخزين» أسفل الصفحة ترى كل شيء وتنظّف ما لا يلزم بضغطة."]],
  ["stuck", "لم أجد حلاً", [
    "اضغط «أنشئ ملف تشخيص» أسفل الصفحة وأرسله لنا مع وصف المشكلة. لا يحوي اسمك ولا ملفاتك الشخصية."]],
];
async function helpDialog(open) {
  const items = HELP.map(([key, q, lines]) => {
    const d = el("details", {class: "faq", "data-key": key}, el("summary", {text: q}),
      ...lines.map((t) => el("p", {text: t})));
    if (key === open) d.open = true;
    return d;
  });
  const v = await dialog("مساعدة", [el("p", {class: "soft", text: "اضغط على سؤال لترى جوابه."}), ...items,
    el("div", {class: "acts"},
      el("button", {type: "button", class: "ghost", text: "ما الجديد في المكتبة", onclick: () => appChangesDialog()}),
      el("button", {type: "button", class: "ghost", text: "مساحة التخزين", onclick: () => storageDialog()}),
      el("button", {type: "button", class: "ghost", text: "أنشئ ملف تشخيص", onclick: () => diagnosticsFlow()}))],
    [{text: "إغلاق", value: true, cls: "primary"}]);
  $("dlg").classList.add("wide");
  if (open) { const d = $("dlg-body").querySelector(`[data-key="${CSS.escape(open)}"]`); if (d) d.scrollIntoView({block: "nearest"}); }
  return v;
}
$("help").addEventListener("click", () => helpDialog());

/* ---------------------------------------------------------------- «ما الجديد في المكتبة» (the app itself) */
function changesList(groups) {
  const out = [];
  for (const g of groups) {
    out.push(el("h3", {}, document.createTextNode("الإصدار "), el("bdi", {dir: "ltr", text: g.version})));
    const ul = el("ul", {class: "changes"});
    for (const t of g.items) ul.append(el("li", {text: t}));
    out.push(ul);
  }
  return out;
}
async function appChangesDialog() {
  const r = await api("/api/app-changes", {});
  if (!r.changes) { okOrToast(r); return; }
  dialog("ما الجديد في مكتبة عرّبها", [el("p", {class: "soft"}, document.createTextNode("إصدارك الآن: "), el("bdi", {dir: "ltr", text: r.version})),
    ...changesList(r.changes)], [{text: "حسناً", value: true, cls: "primary"}]);
}
function appNewsDialog(groups) {
  return dialog("حُدّثت مكتبة عرّبها", [el("p", {text: "هذا ما تغيّر في الإصدار الجديد:"}), ...changesList(groups)],
    [{text: "رائع", value: true, cls: "primary"}], {focus: "primary"});
}

/* ---------------------------------------------------------------- the app's own update */
const APP_JOB = "__app";
function libChanges(lib) {
  dialog("ما الجديد في الإصدار " + lib.version, changesList([{version: lib.version, items: lib.changes_ar}]),
    [{text: "حسناً", value: true, cls: "primary"}]);
}
async function appUpdate(lib) {
  const r = await runJob("/api/app-update", {id: APP_JOB, name_ar: "مكتبة عرّبها"});
  if (!r || r._bad || !r.app_update) return;
  const runs = !!r.can_run;
  const v = await dialog("التحديث جاهز", [
    el("p", {text: "نزّلنا الإصدار " + lib.version + " وتحققنا من أنه الملف الصحيح (بصمته تطابق الفهرس)."}),
    el("p", {text: runs ? "اضغط «ثبّت الآن»: نغلق المكتبة ونفتح المثبّت، فاضغط فيه «التالي» حتى ينتهي. تعريباتك المثبّتة تبقى كما هي."
      : "اضغط «افتح المجلد»، ثم أغلق المكتبة وافتح الملف المنزّل واضغط فيه «التالي» حتى ينتهي. تعريباتك المثبّتة تبقى كما هي."})],
    [{text: "لاحقاً", value: false}, {text: runs ? "ثبّت الآن" : "افتح المجلد", value: true, cls: "primary"}], {focus: "primary"});
  if (!v) return;
  const x = await api("/api/app-update-run", {});
  if (!x.ok) { okOrToast(x); return; }
  if (x.started) {
    document.body.replaceChildren(el("main", {class: "closed"}, el("h1", {class: "brand", text: "يُثبَّت التحديث الآن"}),
      el("p", {text: "أغلقنا المكتبة. أكمل خطوات المثبّت، ثم افتح مكتبة عرّبها من قائمة ابدأ."})));
    setTimeout(() => window.close(), 1200);
  } else toast("فتحنا المجلد. الملف اسمه " + x.file + ".");
}

/* ---------------------------------------------------------------- storage */
async function storageDialog() {
  const r = await api("/api/storage", {});
  if (!r.rows) { okOrToast(r); return; }
  const list = el("ul", {class: "store-list"});
  for (const row of r.rows) {
    const li = el("li", {}, el("div", {}, el("strong", {text: row.label_ar}), el("small", {class: "soft", text: row.why_ar})),
      el("bdi", {class: "size", dir: "rtl", text: size(row.bytes)}));
    if (row.clean) li.append(el("button", {type: "button", class: "ghost", text: "احذف", "aria-label": "احذف: " + row.label_ar, onclick: async (e) => {
      if (row.kind === "versions" && !await confirmDanger("حذف النسخة السابقة", [row.why_ar], "احذفها")) { storageDialog(); return; }
      e.target.disabled = true;
      const x = await api("/api/storage-clean", {kind: row.kind, id: row.id || ""});
      toast(x.message_ar || "تمّ.", !x.ok);
      storageDialog();
    }}));
    else li.append(el("span", {class: "small soft keep", text: "تبقى"}));
    list.append(li);
  }
  dialog("مساحة التخزين", [
    el("p", {}, document.createTextNode("يحفظ البرنامج على جهازك "), el("bdi", {dir: "rtl", text: size(r.total)}),
      document.createTextNode(" في مجلد بياناته. ما عليه «احذف» آمن حذفه.")),
    r.rows.length ? list : el("p", {class: "soft", text: "لا شيء محفوظ الآن."}),
    el("button", {type: "button", class: "linkish", text: "افتح مجلد بيانات البرنامج", onclick: () => api("/api/open-data-folder", {}).then(okOrToast)})],
    [{text: "إغلاق", value: true, cls: "primary"}]);
}
$("storage").addEventListener("click", storageDialog);

/* ---------------------------------------------------------------- before / after gallery */
function shotSrc(g, n, side) { return "/api/shot/" + encodeURIComponent(g.id) + "/" + n + "/" + side + "?t=" + encodeURIComponent(TOKEN); }
function gallery(g) {
  const track = el("div", {class: "gtrack", tabindex: "0", role: "group", "aria-label": "صور قبل التعريب وبعده، استعمل الأسهم للتنقل"});
  g.shots.forEach((x, n) => {
    const fig = (side, label) => {
      const ph = el("p", {class: "gload small soft", text: "تُحمَّل الصورة…"});
      const img = el("img", {src: shotSrc(g, n, side), alt: label + " — " + g.name_ar, decoding: "async"});
      img.addEventListener("load", () => ph.remove());
      img.addEventListener("error", () => { ph.textContent = "تعذّر تحميل الصورة."; img.remove(); });
      return el("figure", {}, ph, img, el("figcaption", {text: label}));
    };
    track.append(el("div", {class: "gslide", "aria-label": (n + 1) + " من " + g.shots.length},
      el("div", {class: "gpair"}, fig("before", "قبل"), fig("after", "بعد")),
      x.caption_ar ? el("p", {class: "small", text: x.caption_ar}) : null));
  });
  const go = (d) => track.scrollBy({left: (document.dir === "rtl" ? -d : d) * track.clientWidth, behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth"});
  track.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft") { e.preventDefault(); go(-1 * (document.dir === "rtl" ? -1 : 1)); }
    else if (e.key === "ArrowRight") { e.preventDefault(); go(document.dir === "rtl" ? -1 : 1); }
  });
  const one = g.shots.length < 2;
  const nav = el("div", {class: "gnav"},
    el("button", {type: "button", class: "ghost", text: "→ السابقة", disabled: one, onclick: () => go(-1)}),
    el("span", {class: "small soft", text: g.shots.length + (g.shots.length === 1 ? " صورة" : " صور")}),
    el("button", {type: "button", class: "ghost", text: "التالية ←", disabled: one, onclick: () => go(1)}));
  const hint = g.toggle_hint ? el("p", {class: "hint"}, document.createTextNode("داخل اللعبة اضغط "), el("kbd", {text: "Alt+T"}), document.createTextNode(" للتبديل بين العربية والإنجليزية.")) : null;
  dialog("قبل التعريب وبعده: «" + g.name_ar + "»", [track, nav, hint].filter(Boolean),
    [{text: "إغلاق", value: true, cls: "primary"}]);
  $("dlg").classList.add("wide");
}

/* ---------------------------------------------------------------- request a translation */
async function requestGame(prefill) {
  const inp = el("input", {type: "text", id: "req-name", maxlength: "120", value: prefill || "", autocomplete: "off"});
  const v = await dialog("اطلب تعريب لعبة", [
    el("p", {text: "اكتب اسم اللعبة التي تريد تعريبها. نجمع الطلبات ونعرّب الأكثر طلباً أولاً."}),
    el("label", {for: "req-name", text: "اسم اللعبة"}), inp,
    el("p", {class: "small soft", text: "«افتح الطلب» يفتح موقعنا (صفحة الطلبات على GitHub) والطلب مكتوب جاهزاً؛ يلزمه حساب GitHub مجاني. أو انسخ نص الطلب وأرسله لنا بأي طريقة."})],
    [{text: "إلغاء", value: null}, {text: "انسخ نص الطلب", value: "copy"}, {text: "افتح الطلب (يفتح موقعنا)", value: "open", cls: "primary"}], {focus: "first"});
  if (!v) return;
  const name = inp.value.trim();
  if (name.length < 2) { toast("اكتب اسم اللعبة أولاً.", true); return; }
  if (v === "open") { okOrToast(await api("/api/request-game", {name, open: true})); return; }
  const text = "طلب تعريب: " + name + "\nالمتجر (Steam / GOG / Epic): \nرابط صفحة اللعبة: ";
  try { await navigator.clipboard.writeText(text); toast("نسخنا نص الطلب. الصقه وأرسله لنا."); }
  catch (e) { toast("تعذّر النسخ تلقائياً.", true); }
}

/* ---------------------------------------------------------------- one card */
const PILL = {
  page: ["idle", "idle", "يُثبَّت من صفحته"],
  no_game: ["idle", "idle", "اللعبة غير مثبّتة هنا"],
  ready: ["ok", "down", "جاهز للتثبيت"],
  build_differs: ["warn", "warn", "نسخة اللعبة مختلفة"],
  installed: ["ok", "ok", "التعريب مثبّت"],
  game_updated: ["warn", "warn", "تحدّثت اللعبة"],
  reverted: ["warn", "warn", "أعاد Steam الملفات"],
  unfinished: ["bad", "bad", "عملية لم تكتمل"],
  disabled: ["idle", "idle", "التعريب معطَّل"],
  hand_installed: ["warn", "warn", "مثبّت يدوياً"],
  playing_english: ["idle", "idle", "تُلعب بالإنجليزية الآن"],
  other_mods: ["warn", "warn", "تعديلات أخرى في اللعبة"],
};

const COVERS = new Map();   // gid -> its loaded <img>, or "none" (the styled title block)
function card(g, grid) {
  const st = g.status || {state: "no_game"};
  const [cls, ic, label] = st.state === "installed" && st.update_available ? ["warn", "down", "تحديث للتعريب متاح"] : (PILL[st.state] || PILL.no_game);
  const li = el("li", {class: "card", "data-id": g.id});
  const cover = el("div", {class: "cover"});
  const typeBlock = () => el("div", {class: "type", "aria-hidden": "true", text: g.name_ar});
  const cached = COVERS.get(g.id);
  if (cached === "none" || !g.has_cover) cover.append(typeBlock());
  else if (cached) {                            // the same <img>, moved: no new request on every refresh
    if (!cached.complete) cover.classList.add("loading");
    cover.append(cached);
  } else {
    cover.classList.add("loading");
    const img = el("img", {src: "/api/cover/" + encodeURIComponent(g.id) + "?t=" + encodeURIComponent(TOKEN), alt: g.name_ar,
      decoding: "async", width: "460", height: "215"});
    COVERS.set(g.id, img);
    img.addEventListener("load", () => img.closest(".cover")?.classList.remove("loading"));
    img.addEventListener("error", () => {
      COVERS.set(g.id, "none");
      const c = img.closest(".cover");
      if (c) { c.classList.remove("loading"); img.replaceWith(typeBlock()); }
    });
    cover.append(img);
  }
  cover.append(el("span", {class: "sticker " + cls}, icon(ic), el("span", {text: label})));
  li.append(cover);

  /* under the picture: the name, one short line, and the buttons. Everything else is in «التفاصيل». */
  const body = el("div", {class: "body"});
  body.append(el("h3", {text: g.name_ar}), el("p", {class: "en ltr", lang: "en", text: g.name_en}));
  const facts = el("ul", {class: "facts"});
  if (g.scope) facts.append(el("li", {text: g.scope === "full" ? "تعريب كامل" : "القوائم فقط"}));
  if (g.size) facts.append(el("li", {dir: "rtl", text: mb(g.size)}));
  if (typeof g.downloads === "number") facts.append(el("li", {text: "نُزّل " + g.downloads.toLocaleString("en") + " مرة"}));
  if (st.state === "installed" && st.update_available) facts.append(el("li", {text: "نسخة جديدة: " + (g.version || "")}));
  if (facts.childNodes.length) body.append(facts);
  const cp = compatLine(g, st);
  if (cp) body.append(cp);
  if (g.install === "page") body.append(el("p", {class: "pagewhy small", text: "هذا التعريب يُثبَّت بطريقة خاصة (مثبّت أو إضافة داخل اللعبة)، "
    + "والبرنامج لا يشغّل ملفات التعريب المنزّلة أبداً حفاظاً على أمانك. لذلك نفتح لك صفحته في المتصفح وفيها الخطوات."}));
  if (st.message_ar) body.append(el("p", {class: "result " + (["hand_installed", "other_mods"].includes(st.state) || st.gamepass ? "warn" : "bad"), text: st.message_ar}));
  if (st.check_ar) body.append(el("p", {class: "result bad", text: st.check_ar}));
  const nt = NOTICE[g.id];
  if (nt) {
    const box = el("div", {class: "avnote"}, el("p", {text: nt.text}));
    const acts2 = el("div", {class: "avacts"},
      el("button", {type: "button", class: "secondary", "data-act": "security", text: "افتح أمان Windows", onclick: () => api("/api/open-security", {}).then(okOrToast)}));
    if (nt.retry) acts2.append(el("button", {type: "button", class: "primary", "data-act": "retry", text: "أعد المحاولة", onclick: () => { delete NOTICE[g.id]; nt.retry(); }}));
    box.append(acts2);
    body.append(box);
  }
  if (st.state === "unfinished") body.append(el("p", {class: "result bad", text: "عملية سابقة لم تكتمل. أغلق البرنامج وافتحه من جديد ليُرجع اللعبة إلى ما كانت عليه."}));

  let confirmBox = null;
  const updDiffers = st.state === "installed" && st.update_available && st.update_build_differs;
  if (st.state === "build_differs" || st.state === "game_updated" || updDiffers) {
    const id = "cf-" + grid + "-" + g.id;
    confirmBox = el("input", {type: "checkbox", id, "data-act": "confirm"});
    confirmBox.checked = CONFIRMED.has(g.id);               // kept across re-renders
    const txt = st.state === "game_updated"
      ? "إن أعدت التثبيت على نسخة اللعبة الجديدة فقد لا يعمل التعريب كما جُرّب. أفهم ذلك."
      : "لعبتك أحدث من النسخة التي جرّبنا عليها التعريب. غالباً يعمل، وتزيله بضغطة إن لم يعمل. أريد " + (updDiffers ? "التحديث." : "التثبيت.");
    body.append(el("div", {class: "confirm"}, confirmBox, el("label", {for: id, text: txt})));
  }
  body.append(el("div", {class: "progress", "data-progress": g.id, hidden: true}));
  const dn = DONE[g.id];
  if (dn) body.append(el("div", {class: "dlnote"}, el("p", {class: "small", text: "نزّلنا ملف التعريب."}),
    el("button", {type: "button", class: "secondary", "data-act": "openfolder", text: "خطوات التثبيت اليدوي", onclick: () => manualInstall(g, {path: dn})})));

  const acts = actionsFor(g, st, () => CONFIRMED.has(g.id));
  const row = el("div", {class: "actions"});
  let why = null;
  if (acts.primary) {
    const p = el("button", {type: "button", class: "primary", "data-act": acts.primary.act || acts.primary.text, text: acts.primary.text, onclick: acts.primary.run});
    row.append(p);
    if (acts.primary.needsConfirm && confirmBox) {
      const wid = "why-" + grid + "-" + g.id;
      why = el("p", {class: "why", id: wid, text: "اختر خانة الموافقة أولاً"});
      p.setAttribute("aria-describedby", wid);
      const sync = () => { p.disabled = !confirmBox.checked || busyId !== null; why.hidden = confirmBox.checked; };
      confirmBox.addEventListener("change", () => { if (confirmBox.checked) CONFIRMED.add(g.id); else CONFIRMED.delete(g.id); sync(); });
      sync();
    }
  }
  acts.more = acts.more.filter((x) => !x.hidden);
  if (g.sha256 && g.install === "copy") acts.more.push({text: "المصدر والبصمة", act: "source", run: () => sourceInfo(g)});
  row.append(el("button", {type: "button", class: "ghost", "data-act": "details", text: "التفاصيل",
    "aria-label": "حالة وتفاصيل تعريب " + g.name_ar, onclick: () => detailsDialog(g, st)}));
  if (acts.more.length) row.append(moreMenu(g, acts.more));
  body.append(row);
  if (why) body.append(why);
  li.append(body);
  if (busyId !== null) for (const b of li.querySelectorAll(".actions button")) b.disabled = true;
  return li;
}

/* the version check, in one line on the card: matches / not tested on your version / unknown */
function compatLine(g, st) {
  if (["no_game", "page", "disabled", "playing_english"].includes(st.state) || g.install !== "copy") return null;
  const tested = (g.tested_builds || []).length ? g.tested_builds.join("، ") : (g.build_id || "");
  let kind, text;
  if (st.compat === "ok") { kind = "ok"; text = "متوافق مع إصدار لعبتك"; }
  else if (st.compat === "untested" || st.state === "build_differs") {
    kind = "untested"; text = "لم يُختبر على إصدارك" + (tested ? " (اختُبر على " + tested + ")" : "");
  } else if (st.compat === "unknown" || st.build_note_ar) { kind = "unknown"; text = "إصدار اللعبة غير معروف"; }
  else return null;
  return el("p", {class: "compat compat-" + kind}, icon(kind === "ok" ? "ok" : "warn"), el("span", {text}));
}

/* «الفحص قبل التثبيت»: what we checked, before the game folder is touched */
async function precheckThenInstall(g, confirmed) {
  for (;;) {
    const r = await api("/api/precheck", {id: g.id});
    if (!r.checks) { okOrToast(r); return; }
    const ul = el("ul", {class: "checks"});
    for (const c of r.checks) {
      const k = c.ok === true ? "ok" : c.ok === false ? "bad" : "warn";
      ul.append(el("li", {class: "chk-" + k}, icon(k), el("div", {}, el("span", {text: c.text_ar}),
        c.fix_ar ? el("small", {class: "soft", text: c.fix_ar}) : null)));
    }
    const buttons = [{text: "إلغاء", value: null}, {text: "أعد الفحص", value: "again"}];
    if (r.ready) buttons.push({text: "ابدأ التثبيت", value: "go", cls: "primary"});
    const v = await dialog("فحص قبل تثبيت «" + g.name_ar + "»", [ul,
      el("p", {class: "small soft", text: r.ready ? "كل شيء جاهز. نحفظ نسخة من ملفات اللعبة الأصلية قبل أي تغيير."
        : "أصلح ما عليه علامة الخطأ ثم اضغط «أعد الفحص». لم نغيّر شيئاً في اللعبة."})], buttons, {focus: "primary"});
    if (v === "again") continue;
    if (v === "go") runJob("/api/install", g, {confirm_build: confirmed()});
    return;
  }
}

/* «حدّث»: what changed in the new version, then the update (the previous one stays kept) */
async function updateOne(g, st, confirmed) {
  const body = [el("p", {text: "من " + (st.installed_version || "؟") + " إلى " + (g.version || "؟") + "."})];
  if ((g.changes_ar || []).length) {
    const ul = el("ul", {class: "changes"});
    for (const c of g.changes_ar) ul.append(el("li", {text: c}));
    body.push(el("h3", {text: "ما الجديد في هذه النسخة"}), ul);
  } else body.push(el("p", {class: "small soft", text: "لم يذكر المعرّب ما تغيّر في هذه النسخة."}));
  body.push(el("p", {class: "small soft", text: "نحتفظ بالنسخة الحالية، فإن لم تعجبك الجديدة اختر «ارجع للنسخة السابقة». أغلق اللعبة قبل المتابعة."}));
  const ok = await dialog("تحديث تعريب «" + g.name_ar + "»", body, [{text: "لاحقاً", value: false}, {text: "حدّث الآن", value: true, cls: "primary"}]);
  if (ok) runJob("/api/update", g, {confirm_build: confirmed()});
}

/* «التفاصيل»: the game's status screen (state, version, date, update, checks, every action in one place) + notes */
function detailsDialog(g, st) {
  const out = [];
  const [cls, ic, label] = st.state === "installed" && st.update_available ? ["warn", "down", "تحديث للتعريب متاح"] : (PILL[st.state] || PILL.no_game);
  const line = el("div", {class: "stline"}, el("span", {class: "sticker " + cls}, icon(ic), el("span", {text: label})));
  const cp = compatLine(g, st);
  if (cp) line.append(cp);
  out.push(line);
  const stf = [];
  if (st.installed_version) stf.push(["النسخة المثبّتة", st.installed_version, "ltr"]);
  if (g.changed_at) stf.push(["آخر تثبيت أو تغيير", g.changed_at, "ltr"]);
  if (st.update_available) stf.push(["نسخة جديدة متاحة", g.version || "", "ltr"]);
  if (st.previous_version) stf.push(["نسخة سابقة محفوظة", st.previous_version, "ltr"]);
  if (stf.length) {
    const dl = el("dl", {class: "kv"});
    for (const [k, v, dir] of stf) dl.append(el("dt", {text: k}), el("dd", {}, el("bdi", {dir: dir || null, text: v})));
    out.push(dl);
  }
  if (st.message_ar) out.push(el("p", {class: "result " + (["hand_installed", "other_mods"].includes(st.state) || st.gamepass ? "warn" : "bad"), text: st.message_ar}));
  if (st.check_ar) out.push(el("p", {class: "result bad", text: st.check_ar}));
  if (st.gamepass) {
    out.push(el("p", {text: st.gamepass_why_ar}));
    out.push(el("dl", {class: "kv"}, el("dt", {text: "مجلد نسخة Game Pass"}), el("dd", {}, el("bdi", {dir: "ltr", text: st.gamepass_dir}))));
  }
  if (st.update_available && (g.changes_ar || []).length) {
    const ul = el("ul", {class: "changes"});
    for (const c of g.changes_ar) ul.append(el("li", {text: c}));
    out.push(el("h3", {text: "ما الجديد في النسخة " + (g.version || "")}), ul);
  }
  const acts = actionsFor(g, st, () => CONFIRMED.has(g.id));
  const all = [acts.primary, ...acts.more].filter((x) => x && !x.hidden && !x.disabled && !(x.needsConfirm && !CONFIRMED.has(g.id)));
  if (all.length && busyId === null) {
    const row = el("div", {class: "acts"});
    all.forEach((x, i) => row.append(el("button", {type: "button", class: i === 0 ? "primary" : x.danger ? "ghost danger-item" : "ghost", text: x.text,
      onclick: () => { $("dlg").close(); x.run(); }})));
    out.push(row);
  }
  out.push(el("h3", {text: "عن التعريب"}));
  const n0 = out.length;
  const facts = [];
  if (g.version) facts.push(["نسخة التعريب", g.version, "ltr"]);
  if (st.installed_version && st.installed_version !== g.version) facts.push(["المثبّت عندك", st.installed_version, "ltr"]);
  if (g.size) facts.push(["الحجم", mb(g.size)]);
  if (g.scope) facts.push(["النوع", g.scope === "full" ? "تعريب كامل" : "القوائم فقط"]);
  if (g.quality_ar) facts.push(["الجودة", g.quality_ar]);
  if (st.compat_ar) facts.push(["التوافق", st.compat_ar]);
  if (st.build_note_ar) facts.push(["نسخة اللعبة", st.build_note_ar]);
  if (g.translator) facts.push(["عرّبها", g.translator]);
  if (g.date) facts.push(["التاريخ", g.date, "ltr"]);
  if (typeof g.lines === "number") facts.push(["عدد الأسطر", g.lines.toLocaleString("en"), "ltr"]);
  if (typeof g.reviewed_pct === "number") facts.push(["رُوجع", Math.round(g.reviewed_pct) + "%", "ltr"]);
  if (facts.length) {
    const dl = el("dl", {class: "kv"});
    for (const [k, v, dir] of facts) dl.append(el("dt", {text: k}), el("dd", {}, el("bdi", {dir: dir || null, text: v})));
    out.push(dl);
  }
  if (g.enable_ar) out.push(el("div", {class: "enable"}, el("strong", {text: "لتظهر العربية داخل اللعبة"}), el("p", {text: g.enable_ar})));
  if (g.note_ar) out.push(el("p", {text: g.note_ar}));
  if (g.toggle_hint) out.push(el("p", {class: "hint"}, document.createTextNode("داخل اللعبة اضغط "), el("kbd", {text: "Alt+T"}), document.createTextNode(" للتبديل بين العربية والإنجليزية.")));
  if ((g.shots || []).length) out.push(el("button", {type: "button", class: "secondary", text: "صور قبل التعريب وبعده (" + g.shots.length + ")", onclick: () => gallery(g)}));
  if ((g.known_issues_ar || []).length) {
    const ul = el("ul");
    for (const k of g.known_issues_ar) ul.append(el("li", {text: k}));
    out.push(el("details", {class: "issues"}, el("summary", {text: "مشاكل معروفة (" + g.known_issues_ar.length + ")"}), ul));
  }
  if (g.removal && g.install === "copy") {
    const ul = el("ul", {class: "files ltr", dir: "ltr"});
    for (const f of g.removal.delete || []) ul.append(el("li", {text: f + "  (+)"}));
    for (const f of g.removal.restore || []) ul.append(el("li", {text: f + "  (↻)"}));
    const n = (g.removal.delete || []).length + (g.removal.restore || []).length;
    if (n) out.push(el("details", {class: "issues"}, el("summary", {text: "الملفات التي ستُضاف أو تُستبدل (" + n + ")"}),
      el("p", {class: "small soft", text: "(+) ملف جديد، (↻) ملف للعبة نحفظ أصله قبل استبداله."}), ul));
  }
  if (out.length === n0) out.push(el("p", {class: "soft", text: "لا تفاصيل إضافية لهذا التعريب."}));
  dialog(g.name_ar, out, [{text: "إغلاق", value: true, cls: "primary"}]);
}

function actionsFor(g, st, confirmed) {
  const more = [];
  const page = {text: g.install === "page" ? "افتح صفحة التعريب في المتصفح" : "افتح الصفحة", run: () => api("/api/open-page", {id: g.id})};
  const dl = {text: "نزّل الملف فقط", run: () => downloadOnly(g)};
  const dlTo = {text: "نزّل الملف إلى مجلد أختاره", run: () => downloadOnly(g, true)};
  if (g.install === "page") return {primary: page, more: []};
  if (g.offline) { dl.hidden = true; dlTo.hidden = true; }
  const install = {text: "ثبّت التعريب", run: () => precheckThenInstall(g, confirmed)};
  const remove = {text: "أزل التعريب", danger: true, run: () => removeOne(g)};
  const verify = {text: "افحص التعريب", run: () => verifyOne(g)};
  const report = {text: "أبلغ عن خطأ في الترجمة", run: () => reportOne(g, st)};
  const disable = {text: "عطّل التعريب", run: () => runJob("/api/disable", g)};
  const enable = {text: "فعّل", run: () => runJob("/api/enable", g)};
  const play = {text: "العب", run: () => api("/api/play", {id: g.id}).then(okOrToast)};
  const choose = {text: "حدّد مجلد اللعبة", run: () => chooseFolder(g)};
  let primary = null;
  switch (st.state) {
    case "no_game":                       // not on this PC: get the game first; «حدّد مجلد اللعبة» when it is elsewhere
      if (g.store === "steam" && /^[0-9]{1,10}$/.test(g.appid || "")) {
        primary = {text: "صفحة اللعبة في Steam", act: "store", run: () => api("/api/store-page", {id: g.id}).then(okOrToast)};
        if (st.can_choose) more.push(choose);
      } else primary = st.can_choose ? choose : null;
      more.push(dl, dlTo, page);
      break;
    case "ready":
      primary = install; more.push(dl, dlTo, page);
      if (st.source === "manual") more.push(choose);
      break;
    case "build_differs":
      primary = Object.assign({}, install, {needsConfirm: true}); more.push(dl, dlTo, page);
      break;
    case "installed":
      if (st.update_available) primary = {text: "حدّث", act: "update", needsConfirm: !!st.update_build_differs, run: () => updateOne(g, st, confirmed)};
      else primary = st.can_play ? play : verify;
      if (primary !== verify) more.push(verify);
      if (st.can_play && primary !== play) more.push(play);
      if (st.can_play) more.push({text: "العب بالإنجليزية هذه المرة", act: "english", run: () => playEnglish(g)});
      more.push(disable);
      more.push(st.previous_version
        ? {text: "ارجع للنسخة السابقة (" + st.previous_version + ")", act: "rollback", run: () => rollbackVersion(g, st)}
        : {text: "ارجع للنسخة السابقة", act: "rollback", disabled: "لا توجد نسخة سابقة محفوظة"});
      more.push(report, page, remove);
      break;
    case "disabled":
      primary = enable; more.push(page, remove);
      break;
    case "playing_english":
      primary = {text: "فعّل التعريب الآن", act: "enable", run: () => runJob("/api/enable", g)};
      more.push(page);
      break;
    case "hand_installed":
      primary = {text: "تبنَّ التعريب", run: () => adoptOne(g)};
      more.push({text: "اعرض خطوات الإزالة اليدوية", run: () => manualSteps(g)}, page);
      break;
    case "other_mods":
      primary = {text: "أعد الفحص", act: "recheck", run: () => load({refresh: true})};
      more.push(dl, dlTo, page);
      break;
    case "reverted":
      primary = {text: "أعد تثبيت التعريب", run: () => runJob("/api/reinstall", g, {confirm_build: false})};
      more.push(verify, page, remove);
      break;
    case "game_updated":
      primary = remove;
      more.push({text: "أعد تثبيت التعريب", run: () => runJob("/api/reinstall", g, {confirm_build: confirmed()})}, verify, page);
      break;
    default:
      more.push(page);
  }
  return {primary, more};
}

function moreMenu(g, items) {
  const wrap = el("div", {class: "menuwrap"});
  const btn = el("button", {type: "button", class: "ghost", "data-act": "more", "aria-haspopup": "menu", "aria-expanded": "false",
    "aria-label": "إجراءات أخرى لـ " + g.name_ar, text: "⋯"});
  const menu = el("div", {class: "menu", role: "menu", hidden: true});
  const close = (focusBtn) => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); if (focusBtn) btn.focus(); };
  for (const it of items) {
    if (it.disabled) {
      menu.append(el("button", {type: "button", role: "menuitem", "aria-disabled": "true", class: "off",
        onclick: () => { close(true); toast(it.text + ": " + it.disabled + ".", true); }},
        el("span", {text: it.text}), el("small", {text: it.disabled})));
      continue;
    }
    menu.append(el("button", {type: "button", role: "menuitem", class: it.danger ? "danger-item" : null, text: it.text,
      onclick: () => { close(true); it.run(); }}));
  }
  btn.addEventListener("click", () => {
    const open = menu.hidden;
    document.querySelectorAll(".menu").forEach((m) => { m.hidden = true; });
    menu.hidden = !open; btn.setAttribute("aria-expanded", String(open));
    if (open) menu.querySelector("button").focus();
  });
  menu.addEventListener("keydown", (e) => {
    const bs = [...menu.querySelectorAll("button")];
    const i = bs.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); close(true); }
    else if (e.key === "ArrowDown") { e.preventDefault(); bs[(i + 1) % bs.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); bs[(i - 1 + bs.length) % bs.length].focus(); }
    else if (e.key === "Tab") close(false);
  });
  wrap.append(btn, menu);
  return wrap;
}
document.addEventListener("click", (e) => {
  if (!e.target.closest(".menuwrap")) document.querySelectorAll(".menu").forEach((m) => { m.hidden = true; });
});

function okOrToast(r) { if (r && r.ok === false && r.message_ar) toast(r.message_ar, true); }
const DONE = {};            // gid -> path of its last «نزّل الملف فقط» (lasting «افتح المجلد» on the card)
const NOTICE = {};          // gid -> {text, retry}: an antivirus event stays on its card until acted on
const CONFIRMED = new Set();   // cards whose version-mismatch box is ticked
function avNotice(g, text, retry) {
  NOTICE[g.id] = {text, retry};
  render();
  toast("يبدو أن برنامج الحماية منع ملفاً. التفاصيل على بطاقة «" + g.name_ar + "».", true);
}

/* ---------------------------------------------------------------- jobs */
let lastJob = null;
async function runJob(path, g, body) {
  if (busyId !== null) return;
  const r = await api(path, Object.assign({id: g ? g.id : ""}, body || {}));
  if (!r.job) { if (r.message_ar) toast(r.message_ar, true); return r; }
  if (g) delete NOTICE[g.id];
  busyId = g ? g.id : "";
  lastJob = r.job;
  disableAll(true);
  return poll(r.job.id, g, () => runJob(path, g, body));
}

function disableAll(on) {
  document.querySelectorAll(".actions button, #installall, #updateall, #restoreall, #quit").forEach((b) => { b.disabled = on; });
}

function progressView(j) {
  const box = el("div", {class: "progress-inner"});
  const steps = el("ol", {class: "steps", "aria-label": "خطوات العملية"});
  const at = (j.kind === "repair" ? ["download", "verify", "install"] : (j.kind === "download" || j.kind === "adopt") ? ["download", "verify"] : STEPS).indexOf(j.step);
  if (["install", "update", "reinstall", "repair", "download", "adopt", "rollback-version"].includes(j.kind)) {
    const list = (j.kind === "download" || j.kind === "adopt") ? ["download", "verify"] : j.kind === "repair" ? ["download", "verify", "install"] : STEPS;
    list.forEach((s, i) => steps.append(el("li", {class: i < at ? "done" : i === at ? "now" : null,
      "aria-current": i === at ? "step" : null, text: STEP_AR[s]})));
    box.append(steps);
  }
  const pct = j.total ? Math.min(100, Math.round(j.got * 100 / j.total)) : null;
  const downloading = j.step === "download" && j.total;
  const stepText = STEP_AR[j.step] ? "جارٍ: " + STEP_AR[j.step] : "جارٍ العمل";
  const bar = el("div", {class: "bar" + (downloading ? "" : " indet"), role: "progressbar", "aria-label": "التقدّم",
    "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": downloading ? String(pct) : null,
    "aria-valuetext": downloading ? "نُزّل " + pct + " بالمئة" : stepText});
  const fill = el("span");
  if (downloading) fill.style.width = pct + "%";
  bar.append(fill);
  box.append(bar);
  const line = el("div", {class: "pline"});
  if (downloading) {
    const num = (n) => (n / 1048576).toFixed(1);
    line.append(el("span", {}, el("bdi", {dir: "ltr", class: "pct", text: pct + "%"}),
      document.createTextNode(" نُزّل " + num(j.got) + " من " + num(j.total) + " ميغابايت")));
    if (j.bps > 0) {
      const sp = j.bps >= 1048576 ? (j.bps / 1048576).toFixed(1) + " ميغابايت/ث" : Math.round(j.bps / 1024) + " كيلوبايت/ث";
      const eta = j.eta_s == null ? "" : j.eta_s < 60 ? " · باقٍ أقل من دقيقة" : " · باقٍ نحو " + Math.ceil(j.eta_s / 60) + " دقيقة";
      line.append(el("span", {class: "speed"}, el("bdi", {dir: "rtl", text: sp + eta})));
    }
  } else {
    line.append(el("span", {text: STEP_AR[j.step] ? "جارٍ: " + STEP_AR[j.step] + "…" : "جارٍ العمل…"}));
  }
  if (j.note) box.append(el("p", {class: "pnote", text: j.note}));
  else if (j.step === "download" && j.idle_s >= 8) {
    box.append(el("p", {class: "pnote", text: "الاتصال بطيء أو متوقف: لم تصل بيانات منذ " + j.idle_s + " ثانية. ننتظر ونعيد المحاولة تلقائياً، ويمكنك الإلغاء."}));
  }
  if (j.cancellable && j.step === "download") {
    line.append(el("button", {type: "button", class: "ghost", text: "ألغِ التنزيل", onclick: () => api("/api/cancel", {job: j.id})}));
  }
  box.append(line);
  return box;
}

function pollRender() {
  if (!lastJob || busyId === null) return;
  if (busyId) document.querySelectorAll(`[data-progress="${CSS.escape(busyId)}"]`).forEach((p) => {
    p.hidden = false; p.replaceChildren(progressView(lastJob));
  });
  disableAll(true);
}

async function poll(id, g, again) {
  for (;;) {
    const j = await api("/api/job/" + id);
    lastJob = j;
    pollRender();
    if (j.state === "done" || j.state === "error" || j.state === "gone") {
      busyId = null; lastJob = null;
      const r = j.result || {};
      const bad = (j.state !== "done" || r.ok === false) && r.code !== "cancelled";
      await load({quiet: true});
      const text = r.message_ar || (bad ? "لم تكتمل العملية." : "تمّ.");
      if (g && !bad && g.enable_ar && ["install", "reinstall", "update"].includes(j.kind)) {
        dialog("تمّ تثبيت تعريب «" + g.name_ar + "»", [el("p", {text: text}),
          el("div", {class: "enable"}, el("strong", {text: "خطوة أخيرة لتظهر العربية داخل اللعبة"}), el("p", {text: g.enable_ar}))],
          [{text: "فهمت", value: true, cls: "primary"}], {focus: "primary"});
      } else if (g && r.code === "antivirus") avNotice(g, text, again);
      else if (again && ["steam_running", "steam_busy", "game_running", "tasklist", "network"].includes(r.code)) {
        toast(text, true, {text: "أعد المحاولة", run: again});     // close Steam / reconnect, then one press
      } else toast(text, bad);
      return Object.assign({}, r, {_bad: bad});
    }
    await new Promise((res) => setTimeout(res, 300));
  }
}

/* ---------------------------------------------------------------- actions */
async function removeOne(g) {
  const ok = await confirmDanger("إزالة تعريب «" + g.name_ar + "»", [
    "سنحذف ملفات التعريب التي أضفناها، ونُرجع ملفات اللعبة الأصلية من النسخة الاحتياطية.",
    "إن غيّر تحديثٌ للعبة أو أنت أحد ملفاتها بعد التثبيت، نتركه كما هو ونخبرك باسمه.",
    "أغلق اللعبة قبل المتابعة."], "أزل التعريب");
  if (ok) runJob("/api/remove", g);
}

async function playEnglish(g) {
  const ok = await dialog("العب بالإنجليزية هذه المرة", [
    el("p", {text: "سنشغّل «" + g.name_ar + "» الآن بالإنجليزية. حين تغلق اللعبة يعود التعريب العربي وحده، دون أن تفعل شيئاً."}),
    el("p", {class: "small soft", text: "إن أغلقت المكتبة قبل ذلك، نعيد التفعيل عند فتحها في المرة القادمة."})],
    [{text: "إلغاء", value: false}, {text: "شغّل بالإنجليزية", value: true, cls: "primary"}]);
  if (!ok) return;
  const r = await api("/api/play-english", {id: g.id});
  toast(r.message_ar || (r.ok ? "تمّ." : "تعذّر."), !r.ok);
  load({quiet: true});
}

async function rollbackVersion(g, st) {
  const ok = await confirmDanger("الرجوع إلى نسخة التعريب " + st.previous_version, [
    "سنزيل نسخة التعريب الحالية (" + (st.installed_version || "") + ") ونثبّت النسخة السابقة المحفوظة على جهازك، دون تنزيل.",
    "إن فشل ذلك أرجعنا النسخة الحالية كما هي. أغلق اللعبة قبل المتابعة."], "ارجع للنسخة السابقة");
  if (!ok) return;
  const r = await runJob("/api/rollback-version", g);
  if (r && r.code === "build_differs") {          // the kept version was not tested on the game as it is now
    const yes = await confirmDanger("النسخة السابقة لم تُختبر على إصدار لعبتك", [r.message_ar,
      "غالباً تعمل، وإن لم تعمل ترجع للنسخة الحالية بتحديث التعريب."], "ارجع رغم ذلك");
    if (yes) runJob("/api/rollback-version", g, {confirm_build: true});
  }
}

async function adoptOne(g) {
  const ok = await dialog("تبنّي تعريب «" + g.name_ar + "»", [
    el("p", {text: "سننزّل التعريب ونتحقق منه، ثم نقارن كل ملف في مجلد اللعبة به. الملفات المطابقة يتولاها البرنامج بعدها (فحص، تعطيل، إزالة)."}),
    el("p", {text: "تنبيه: لا نملك أصل الملفات التي استبدلها التثبيت اليدوي، فالإزالة لاحقاً تحذف الملفات المضافة فقط؛ ولإرجاع الباقي استعمل في Steam «التحقق من سلامة ملفات اللعبة»."})],
    [{text: "إلغاء", value: false}, {text: "تبنَّ التعريب", value: true, cls: "primary"}]);
  if (ok) runJob("/api/adopt", g);
}

async function manualSteps(g) {
  const r = await api("/api/manual-steps", {id: g.id});
  if (!r.steps_ar) { okOrToast(r); return; }
  const ol = el("ol");
  for (const x of r.steps_ar) ol.append(el("li", {text: x}));
  dialog("خطوات الإزالة اليدوية لـ «" + g.name_ar + "»", [ol], [{text: "حسناً", value: true, cls: "primary"}]);
}

function reportText(g, st) {
  return ["بلاغ عن خطأ في تعريب لعبة «" + g.name_ar + "» (" + (g.name_en || "") + ")",
    "نسخة التعريب: " + ((st && st.installed_version) || g.version || "؟"),
    "", "أين ظهر الخطأ (القائمة أو المشهد): ", "النص كما يظهر الآن: ", "النص الصحيح في رأيي: ",
    "", "(أرسلته من «مكتبة عرّبها»)"].join("\n");
}

async function reportOne(g, st) {
  const text = reportText(g, st);
  const v = await dialog("أبلغ عن خطأ في ترجمة «" + g.name_ar + "»", [
    el("p", {text: "وجدت جملة مترجمة خطأً، أو نصاً لم يُترجم، أو حروفاً مقطّعة؟ أخبرنا لنصلحه في النسخة القادمة."}),
    el("p", {text: "1. اضغط «انسخ نص البلاغ». 2. الصقه حيث تراسلنا وأكمل الأسطر الفارغة. لا نرسل شيئاً من جهازك."}),
    el("pre", {class: "diag", tabindex: "0", text}),
    el("p", {class: "small soft", text: "إن كان لديك حساب GitHub يمكنك فتح بلاغ هناك مباشرة. ويمكنك أن ترفق ملف تشخيص تراجعه قبل حفظه."})],
    [{text: "إغلاق", value: null}, {text: "أنشئ ملف تشخيص", value: "diag"}, {text: "افتح البلاغ على GitHub", value: "open"},
     {text: "انسخ نص البلاغ", value: "copy", cls: "primary"}]);
  if (v === "copy") {
    try { await navigator.clipboard.writeText(text); toast("نسخنا نص البلاغ. الصقه وأكمل الأسطر الفارغة."); }
    catch (e) { toast("تعذّر النسخ تلقائياً. حدّد النص في نافذة البلاغ وانسخه بـ Ctrl+C.", true); }
  } else if (v === "open") okOrToast(await api("/api/report", {id: g.id}));
  else if (v === "diag") diagnosticsFlow();
}

async function diagnosticsFlow() {
  const r = await api("/api/diagnostics", {});
  if (!r.text) { okOrToast(r); return; }
  const save = await dialog("ملف التشخيص", [
    el("p", {text: "ملف نصي صغير يساعدنا على فهم مشكلتك: نسخة البرنامج وويندوز، والتعريبات المثبّتة وحالتها، وآخر سطور سجل البرنامج."}),
    el("p", {class: "small soft", text: "تراه هنا كاملاً كما سيُحفظ. أخفينا اسمك ومسارات حاسوبك برموز مثل <USER> و<GAME> و<PATH>. لا يُرسل إلى أي مكان؛ أنت من يرفقه بالبلاغ إن شئت."}),
    el("pre", {class: "ltr diag", dir: "ltr", tabindex: "0", text: r.text})],
    [{text: "إلغاء", value: false}, {text: "احفظه في التنزيلات", value: true, cls: "primary"}]);
  if (!save) return;
  const s2 = await api("/api/diagnostics-save", {token: r.token});
  if (s2.ok) toast(s2.message_ar, false, {text: "افتح المجلد", run: () => api("/api/open-diagnostics-folder", {}).then(okOrToast)});
  else toast(s2.message_ar || "تعذّر الحفظ.", true);
}

async function verifyOne(g) {
  const r = await api("/api/verify", {id: g.id});
  if (r.ok === false && !r.missing) { toast(r.message_ar, true); return; }
  if (r.antivirus) { avNotice(g, r.antivirus_ar, () => runJob("/api/repair", g)); return; }
  if (!r.ok && r.repairable) {
    const fix = await dialog("نتيجة فحص «" + g.name_ar + "»", [el("p", {text: r.message_ar}),
      el("p", {class: "small soft", text: "«أعد التثبيت» ينزّل التعريب من جديد ويتحقق منه، ثم يعيد كتابة الملفات الناقصة أو المتغيّرة فقط."})],
      [{text: "لاحقاً", value: false}, {text: "أزل التعريب", value: "remove"}, {text: "أعد التثبيت", value: true, cls: "primary"}]);
    if (fix === "remove") { removeOne(g); return; }
    if (fix) runJob("/api/repair", g);
  } else {
    toast(r.message_ar, !r.ok);
  }
}

async function downloadOnly(g, choose) {
  if (choose) toast("فتحنا نافذة ويندوز لاختيار المجلد. إن لم ترها فهي خلف هذه النافذة.");
  const r = await runJob("/api/download", g, {choose: !!choose});
  if (!r || r._bad || !r.path) return;
  DONE[g.id] = r.path;
  render();
  manualInstall(g, r);
}

/* the manual install, for anyone: four numbered steps, each with the button that does it */
function manualInstall(g, r) {
  const st = g.status || {};
  const step = (n, title, ...kids) => el("li", {class: "mstep"}, el("span", {class: "mnum", "aria-hidden": "true", text: String(n)}),
    el("div", {}, el("strong", {text: title}), ...kids));
  const btn = (text, run) => el("button", {type: "button", class: "secondary", text, onclick: run});
  const haveGame = !!st.source;
  const ol = el("ol", {class: "msteps"},
    step(1, "افتح مكان ملف التعريب",
      el("p", {class: "small soft"}, document.createTextNode("حفظناه باسم "), el("bdi", {dir: "ltr", text: r.path.split(/[\\/]/).pop()}), document.createTextNode(".")),
      btn("افتح مكان الملف", () => api("/api/open-download-folder", {id: g.id}).then(okOrToast))),
    step(2, "افتح مجلد اللعبة",
      haveGame ? btn("افتح مجلد اللعبة", () => api("/api/open-game-folder", {id: g.id}).then(okOrToast))
        : el("p", {class: "small soft", text: "في Steam: اضغط بالزر الأيمن على اللعبة ← «إدارة» ← «تصفّح الملفات المحلية»."})),
    step(3, "انسخ محتوى الملف إلى مجلد اللعبة",
      el("p", {class: "small soft", text: "انقر نقرتين على ملف التعريب ليُفتح، ثم حدّد كل ما فيه (Ctrl+A) وانسخه (Ctrl+C)، والصقه في مجلد اللعبة (Ctrl+V). إن سألك ويندوز فاختر «استبدال الملفات في الوجهة»."})),
    step(4, "شغّل اللعبة", el("p", {class: "small soft", text: "أغلق اللعبة وSteam قبل النسخ، ثم شغّلها كالمعتاد."})));
  const body = [ol];
  if (r.readme_ar) body.push(el("details", {class: "issues"}, el("summary", {text: "ملاحظات المعرّب"}), el("pre", {text: r.readme_ar})));
  body.push(el("p", {class: "small soft", text: "الأسهل والأكثر أماناً: زر «ثبّت التعريب» يفعل هذا عنك ويحفظ ملفات اللعبة الأصلية لتزيل التعريب بضغطة. أما النسخ اليدوي فلإزالته استعمل في Steam «التحقق من سلامة ملفات اللعبة»."}));
  dialog("ثبّت تعريب «" + g.name_ar + "» يدوياً", body, [{text: "تمّ", value: true, cls: "primary"}]);
}

async function chooseFolder(g) {
  disableAll(true);
  const call = api("/api/choose-folder", {id: g.id});
  const inp = el("input", {type: "text", id: "paste-path", dir: "ltr", autocomplete: "off", placeholder: "D:\\Games\\MyGame"});
  let pasted = null;
  const note = dialog("نافذة اختيار المجلد مفتوحة", [
    el("p", {text: "فتحنا نافذة ويندوز لاختيار مجلد اللعبة؛ قد تكون خلف هذه النافذة. اختر المجلد هناك."}),
    el("label", {for: "paste-path", text: "أو الصق مسار المجلد هنا:"}), inp],
    [{text: "استعمل هذا المسار", value: "paste", cls: "primary"}], {focus: "first"}).then((v) => { if (v === "paste") pasted = inp.value.trim(); });
  let r = await call;
  if ($("dlg").open && $("dlg-title").textContent === "نافذة اختيار المجلد مفتوحة") $("dlg").close();
  await note;
  if (pasted) r = await api("/api/set-folder", {id: g.id, path: pasted});
  await load({quiet: true});
  if (r.ok) toast("حفظنا مجلد اللعبة: " + r.folder);
  else if (r.message_ar) toast(r.message_ar, !r.cancelled);
}

async function ackCorrupt() {
  const r = await api("/api/ack-corrupt", {});
  if (r.ok) { toast("حفظنا السجلّ التالف جانباً. يُنصح بطلب «التحقق من سلامة ملفات اللعبة» من Steam."); load(); }
}

function resultList(r) {
  const ul = el("ul");
  for (const x of (r.results || []).concat(r.skipped || [])) ul.append(el("li", {text: x.message_ar}));
  return ul;
}

$("installall").addEventListener("click", async () => {
  const r = await runJob("/api/install-all", null, {});
  if (r && (r.results || r.skipped)) {
    dialog(r.ok ? "ثُبّتت تعريبات ألعابك" : "توقّف التثبيت عند أول مشكلة", [resultList(r)], [{text: "حسناً", value: true, cls: "primary"}]);
  }
});
$("updateall").addEventListener("click", async () => {
  const list = S.games.filter((g) => g.status && g.status.update_available);
  const ul = el("ul");
  for (const g of list) ul.append(el("li", {text: g.name_ar + " ← " + (g.version || "")}));
  const ok = await dialog("حدّث كل التعريبات", [ul,
    el("p", {class: "small soft", text: "نحدّثها واحداً بعد الآخر ونتوقف عند أول مشكلة. نحتفظ بالنسخة السابقة لكل تعريب لترجع إليها بضغطة. "
      + "التحديث الذي لم يُختبر على إصدار لعبتك نتركه لتحدّثه من بطاقته."})],
    [{text: "إلغاء", value: false}, {text: "حدّث الكل", value: true, cls: "primary"}]);
  if (!ok) return;
  const r = await runJob("/api/update-all", null, {});
  if (r && (r.results || r.skipped)) {
    dialog(r.ok ? "حُدّثت التعريبات" : "توقّف التحديث عند أول مشكلة", [resultList(r)], [{text: "حسناً", value: true, cls: "primary"}]);
  }
});
$("restoreall").addEventListener("click", async () => {
  const ok = await confirmDanger("إزالة كل التعريبات", [
    "سنزيل كل تعريب ثبّته هذا البرنامج ونُرجع ملفات كل لعبة الأصلية من نسختها الاحتياطية.",
    "إن كانت لعبة تعمل الآن نتركها ونخبرك، ونكمل مع الباقي."], "أزل كل التعريبات");
  if (!ok) return;
  const r = await runJob("/api/restore-all", null, {});
  if (r && r.results) dialog(r.ok ? "أُزيلت كل التعريبات" : "لم تُزل كل التعريبات", [resultList(r)], [{text: "حسناً", value: true, cls: "primary"}]);
});
$("request").addEventListener("click", (e) => { e.preventDefault(); requestGame(""); });
$("request-top").addEventListener("click", () => requestGame($("q").value.trim()));
/* toasts sit just under the header: never over the search box */
function placeToasts() {
  const top = document.querySelector(".top");
  document.documentElement.style.setProperty("--toast-top", Math.max(8, top.getBoundingClientRect().bottom + 8) + "px");
}
new ResizeObserver(placeToasts).observe(document.querySelector(".top"));
addEventListener("resize", placeToasts);
placeToasts();
$("refresh").addEventListener("click", async () => {
  const b = $("refresh");
  if (b.disabled) return;
  const sig = (st) => JSON.stringify((st && st.games || []).map((g) => [g.id, g.version]));
  const before = sig(S);
  b.disabled = true; b.classList.add("spin"); b.setAttribute("aria-busy", "true");
  try { await load({refresh: true, quiet: true}); } finally { b.disabled = false; b.classList.remove("spin"); b.removeAttribute("aria-busy"); }
  const t = new Date().toLocaleTimeString("ar-EG-u-nu-latn", {hour: "2-digit", minute: "2-digit"});
  if (!S || S.catalog.error_ar || S.catalog.origin === "cache") toast("تعذّر تحديث الفهرس (" + t + "). نعرض آخر نسخة محفوظة.", true);
  else toast((sig(S) === before ? "الفهرس محدَّث، لا تغيير (" : "حُدّث الفهرس (") + t + ").");
});
$("diag").addEventListener("click", diagnosticsFlow);
$("quit").addEventListener("click", async () => {
  const r = await api("/api/quit", {});
  if (r.ok) {
    document.body.replaceChildren(el("main", {class: "closed"}, el("h1", {class: "brand", text: "أُغلقت مكتبة عرّبها"}),
      el("p", {text: "يمكنك إغلاق هذه النافذة. افتح البرنامج من قائمة ابدأ متى شئت."})));
    setTimeout(() => window.close(), 400);
  } else if (r.message_ar) toast(r.message_ar, true);
});

/* ---------------------------------------------------------------- search */
const q = $("q");
q.addEventListener("input", () => {
  $("qclear").hidden = !q.value;
  clearTimeout(qTimer);
  qTimer = setTimeout(() => load(), 160);
});
q.addEventListener("keydown", (e) => { if (e.key === "Escape" && q.value) { e.preventDefault(); clearSearch(); } });
function clearSearch() { q.value = ""; $("qclear").hidden = true; load(); q.focus(); }
$("qclear").addEventListener("click", clearSearch);

/* ---------------------------------------------------------------- heartbeat: the app closes ~30 s after the page is gone */
api("/api/heartbeat", {});
setInterval(() => api("/api/heartbeat", {}), 10000);
addEventListener("pagehide", () => {
  try { fetch("/api/bye", {method: "POST", keepalive: true, headers: {"X-Arrabha-Token": TOKEN, "Content-Type": "application/json"}, body: "{}"}); } catch (e) { /* closing */ }
});

q.focus();
load();
