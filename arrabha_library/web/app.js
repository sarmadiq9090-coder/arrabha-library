/* مكتبة عرّبها: the state, the page render, sort / filter / settings, search, heartbeat; starts the page. Loaded after core.js (index.html: core, screens, cards, app). */
"use strict";

/* ---------------------------------------------------------------- state */
async function load(opts = {}) {
  const q = $("q").value.trim();
  const url = "/api/state?q=" + encodeURIComponent(q) + (opts.refresh ? "&refresh=1" : "");
  if (opts.refresh) lastFresh = Date.now();
  const s = await api(url);
  if (!s.games) { banners([{cls: "bad", text: s.message_ar || "تعذّر تحميل الصفحة."}]); return; }
  S = s;
  const resume = s.job && s.job.state === "running" && busyId === null;   // a job started before this page opened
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
    const g = s.games.find((x) => x.id === id);
    Promise.resolve(guideDone).then(() => {
      if (g) detailsDialog(g, g.status);
      else toast("لم نجد هذه اللعبة في الفهرس. ربما أُضيفت حديثاً: اضغط «حدّث القائمة» ثم ابحث عنها.", true);
    });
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
    const came = s.news.filter((x) => x.kind === "followed").map((x) => x.name_ar);
    const back = s.news.filter((x) => x.kind === "reapplied").map((x) => x.name_ar);
    const autoUp = s.news.filter((x) => x.kind === "auto_updated").map((x) => x.name_ar);
    const autoBad = s.news.filter((x) => x.kind === "auto_update_failed").map((x) => x.name_ar + " (" + (x.message_ar || "") + ")");
    const parts = [];
    if (autoUp.length) parts.push("حدّثنا تلقائياً تعريب " + autoUp.join("، ") + "؛ وتستطيع الرجوع للنسخة السابقة من بطاقته");
    if (autoBad.length) parts.push("تعذّر التحديث التلقائي لتعريب " + autoBad.join("، ") + "؛ حدّثه من بطاقته");
    if (back.length) parts.push("أعدنا التعريب تلقائياً في " + back.join("، ") + " بعد أن أرجعه Steam");
    if (came.length) parts.push("صار معرّباً ما طلبتَ أن نخبرك به: " + came.join("، "));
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
  const au = el("input", {type: "checkbox", id: "set-autoupdate"});
  au.checked = !!st.auto_update;
  au.addEventListener("change", async () => { const r = await saveSetting({auto_update: au.checked}); if (!r.settings) au.checked = !au.checked; });
  const ll = el("input", {type: "checkbox", id: "set-langlookup"});
  ll.checked = st.lang_lookup !== false;
  ll.addEventListener("change", async () => { const r = await saveSetting({lang_lookup: ll.checked}); if (!r.settings) ll.checked = !ll.checked; });
  const re = el("input", {type: "checkbox", id: "set-reapply"});
  re.checked = !!st.auto_reapply;
  re.addEventListener("change", async () => { const r = await saveSetting({auto_reapply: re.checked}); if (!r.settings) re.checked = !re.checked; });
  await dialog("الإعدادات", [
    radioGroup("theme", "المظهر", [["auto", "تلقائي (مثل ويندوز)"], ["light", "فاتح"], ["dark", "داكن"]], st.theme, (v) => saveSetting({theme: v})),
    radioGroup("font", "حجم الخط", [[0, "عادي"], [1, "أكبر"], [2, "كبير جداً"]], st.font, (v) => saveSetting({font: v})),
    el("fieldset", {class: "radios"}, el("legend", {text: "مجلد الملفات المنزّلة"}), folderRow),
    el("fieldset", {class: "radios"}, el("legend", {text: "التشغيل مع ويندوز"}),
      el("label", {for: "set-auto"}, auto, el("span", {text: "افحص التعريبات الجديدة مرة في اليوم عند تشغيل الحاسوب"})),
      el("p", {class: "small soft", text: "يعمل في الخلفية لحظات ثم يُغلق، ويُظهر تنبيهاً واحداً إن وجد تحديثاً لتعريباتك أو تعريباً جديداً لإحدى ألعابك. لا يغيّر شيئاً في ألعابك."}),
      el("label", {for: "set-reapply"}, re, el("span", {text: "أعد التعريب تلقائياً إن أرجع Steam ملفات اللعبة إلى الإنجليزية"})),
      el("p", {class: "small soft", text: "مع الفحص اليومي فقط، وحين يكون التعريب مجرَّباً على نسخة لعبتك واللعبة مغلقة. نخبرك بتنبيه بعدها."})),
    el("fieldset", {class: "radios"}, el("legend", {text: "تحديث التعريبات"}),
      el("label", {for: "set-autoupdate"}, au, el("span", {text: "حدّث تعريباتي وحدك"})),
      el("p", {class: "small soft", text: "حين يصدر تحديث لتعريب مثبّت نثبّته بلا ضغطة: مع الفحص اليومي وحين يكون البرنامج مفتوحاً بلا عمل، وفقط إن كان مجرَّباً على نسخة لعبتك واللعبة مغلقة. محاولة واحدة لكل نسخة، ونخبرك بتنبيه، وتبقى «ارجع للنسخة السابقة» متاحة."})),
    el("fieldset", {class: "radios"}, el("legend", {text: "حالة العربية في ألعابي"}),
      el("label", {for: "set-langlookup"}, ll, el("span", {text: "اسأل متجر Steam هل في ألعابي عربية رسمية"})),
      el("p", {class: "small soft", text: "نرسل إلى متجر Steam رقم اللعبة فقط، لألعاب Steam التي على حاسوبك وليس لها تعريب عندنا، ونحفظ الجواب أسبوعاً. لا حساب ولا أي معلومة أخرى."}))],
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

/* ---------------------------------------------------------------- the catalog while the app stays open (2026-12-10)
   A translation published while the library is open shows up without a restart: a quiet refresh every 30 minutes,
   and on coming back to the window when the last one is 10+ minutes old. Never during a job, a dialog or with a
   ticked confirm box (a re-render would lose it); keyboard focus is put back by load(). */
const AUTO_REFRESH_MS = 30 * 60 * 1000;
const FOCUS_REFRESH_MS = 10 * 60 * 1000;
let lastFresh = Date.now();
function autoRefreshOk(minAge) {
  if (Date.now() - lastFresh < minAge || document.hidden || busyId !== null || $("dlg").open) return false;
  return !document.querySelector('input[data-act="confirm"]:checked');   // load() puts focus back by card + action
}
async function autoRefresh(minAge) {
  if (!autoRefreshOk(minAge)) return;
  try { await load({refresh: true, quiet: true}); } catch (e) { /* offline: the next turn */ }
}
setInterval(() => autoRefresh(AUTO_REFRESH_MS), 60 * 1000);
addEventListener("focus", () => autoRefresh(FOCUS_REFRESH_MS));
document.addEventListener("visibilitychange", () => { if (!document.hidden) autoRefresh(FOCUS_REFRESH_MS); });

/* ---------------------------------------------------------------- heartbeat: the app closes ~30 s after the page is gone */
api("/api/heartbeat", {});
setInterval(() => api("/api/heartbeat", {}), 10000);
addEventListener("pagehide", () => {
  try { fetch("/api/bye", {method: "POST", keepalive: true, headers: {"X-Arrabha-Token": TOKEN, "Content-Type": "application/json"}, body: "{}"}); } catch (e) { /* closing */ }
});

q.focus();
load();
