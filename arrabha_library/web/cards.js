/* مكتبة عرّبها: a game in the list (a short row or a large cover: picture, name, ONE state, ONE button), the chosen
   game's details panel (everything else about it), its jobs (progress, polling) and its actions, and the program's own
   right-click menu. Loaded after core.js and screens.js (index.html: core, screens, cards, app). */
"use strict";

/* ---------------------------------------------------------------- the one state of a game */
const PILL = {
  page: ["idle", "idle", "لا يُثبَّت من المكتبة بعد"],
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
  first_run: ["warn", "warn", "شغّل اللعبة مرة أولاً"],
  elsewhere: ["warn", "warn", "مثبّت بطريقة أخرى"],
  wrong_build: ["warn", "warn", "نسخة اللعبة لا تناسبه"],
};
const TONE = {ok: "k", warn: "w", bad: "b", idle: "i"};
const INSTALLED = ["installed", "disabled", "game_updated", "reverted", "playing_english"];
let SEL = null;               // the game whose details panel is open
function autoFailed(g) { return (S && S.auto_failed || []).find((x) => x.id === g.id) || null; }
function stateOf(g) {
  const st = g.status || {state: "no_game"};
  if (busyId === g.id && lastJob) {
    const pct = lastJob.total && lastJob.step === "download" ? " " + Math.min(100, Math.round(lastJob.got * 100 / lastJob.total)) + "%" : "";
    return {tone: "r", icon: "down", label: (STEP_AR[lastJob.step] ? "جارٍ: " + STEP_AR[lastJob.step] : "جارٍ العمل") + pct};
  }
  if (st.state === "installed" && st.update_available && autoFailed(g)) return {tone: "w", icon: "warn", label: "تعذّر التحديث التلقائي"};
  if (st.state === "installed" && st.update_available && st.check_ar) return {tone: "w", icon: "warn", label: "تغيّرت ملفاته: انظر قبل التحديث"};
  if (st.state === "installed" && st.update_available) return {tone: "w", icon: "down", label: "تحديث للتعريب متاح"};
  if (st.state === "installed" && st.check_ar) return {tone: "w", icon: "warn", label: "تغيّرت ملفات التعريب"};
  if (st.gamepass) return {tone: "i", icon: "idle", label: "نسخة Game Pass: لا يُثبَّت عليها"};
  const [cls, ic, label] = PILL[st.state] || PILL.no_game;
  return {tone: TONE[cls], icon: ic, label};
}
/* «تحتاج انتباهك»: something to do or to look at before playing in Arabic */
function needsYou(g) {
  const st = g.status || {};
  return !!st.update_available || !!st.check_ar || ["reverted", "game_updated", "unfinished", "other_mods", "hand_installed",
    "first_run", "elsewhere"].includes(st.state);
}

/* ---------------------------------------------------------------- pictures: every game shows one */
const NOPIC = new Set();      // picture keys that answered 404: the title tile at once next time
function coverUrl(key) { return "/api/cover/" + encodeURIComponent(key) + "?t=" + encodeURIComponent(TOKEN); }
function art(key, name, cls, want) {
  const box = el("span", {class: "art " + cls, "aria-hidden": "true"});
  const tile = () => el("span", {class: "titletile", text: name});
  if (!want || NOPIC.has(key)) { box.append(tile()); return box; }
  box.classList.add("loading");
  const img = el("img", {class: "pic", src: coverUrl(key), alt: "", decoding: "async", loading: "lazy"});
  img.addEventListener("load", () => {
    box.classList.remove("loading");
    if (img.naturalWidth && img.naturalWidth === img.naturalHeight) {      // the game's own exe icon: shown on purpose
      box.classList.add("is-icon");
      if (cls !== "thumb") box.prepend(el("img", {class: "amb", src: img.src, alt: ""}));
    }
  });
  img.addEventListener("error", () => { NOPIC.add(key); box.classList.remove("loading"); img.replaceWith(tile()); });
  box.append(img);
  return box;
}

/* ---------------------------------------------------------------- the ONE button of a row / a cover */
function mainAction(g) {
  const st = g.status || {state: "no_game"};
  const open = (text, tone) => ({text, act: "open", tone: tone || "i", run: () => openGame(g.id, true)});
  if (busyId === g.id) return open("اعرض التقدّم", "r");
  if (g.install === "page") return open("التفاصيل");        // no install route in the app: its details, in the app (never the site)
  if (st.state === "installed" && st.can_play && !st.update_available) return {text: "العب", act: "play", tone: "k", icon: "play", run: () => playOne(g)};
  const acts = actionsFor(g, st, () => CONFIRMED.has(g.id));
  const p = acts.primary;
  if (!p) return open("التفاصيل");
  if (p.needsConfirm) return open(st.update_available ? "راجع ثم حدّث" : "راجع ثم ثبّت", "w");
  if (p.act === "store") return open("التفاصيل");
  const tone = needsYou(g) ? "w" : "";
  return {text: p.text, act: p.act || p.text, tone, run: p.run};
}
async function playOne(g) {
  const r = await api("/api/play", {id: g.id});
  okOrToast(r);
  if (r && r.ask_rate) rateAsk = {g, t: Date.now()};
  return r;
}
/* «قيّم هذا التعريب» once per game (1.3.3): after the first «العب» that follows an install, shown when the player is back
   in the window (the game took the screen). A toast: it blocks nothing and sends nothing; its button is the usual step
   (rateOne: the browser notice first). Marked as shown on this PC, so it never comes back for that game. */
let rateAsk = null;
const RATE_ASK_AFTER_MS = 30 * 1000;      // Steam itself may take the focus for a moment right after the press
function showRateAsk() {
  if (!rateAsk || document.hidden || $("dlg").open || Date.now() - rateAsk.t < RATE_ASK_AFTER_MS) return;   // a dialog would hide it
  const g = rateAsk.g;
  rateAsk = null;
  api("/api/rate_asked", {id: g.id});
  toast("هل أعجبك تعريب «" + g.name_ar + "»؟ قيّمه ليعرف غيرك.", false, {text: "قيّم هذا التعريب", run: () => rateOne(g)});
}
addEventListener("focus", showRateAsk);
document.addEventListener("visibilitychange", showRateAsk);

/* the translator's honesty note on the card itself (owner 2026-12-12): two lines at most, the whole text in the details */
function noteLine(g, cls) {
  return el("span", {class: cls || "rnote"}, el("strong", {text: "ملاحظة المعرّب: "}), document.createTextNode(g.note_ar));
}

/* a short row: picture, name, one state, one button */
function row(g) {
  const s = stateOf(g), m = mainAction(g);
  const li = el("li", {class: "card lrow" + (SEL === g.id ? " sel" : ""), "data-id": g.id});
  const sub = el("span", {class: "sub"}, el("span", {class: "st " + s.tone, text: s.label}));
  if (g.name_en) sub.append(el("span", {class: "sep", "aria-hidden": "true", text: "·"}), el("bdi", {class: "en", dir: "ltr", lang: "en", text: g.name_en}));
  const txt = el("span", {class: "rtxt"}, el("span", {class: "nm", text: g.name_ar}), sub);
  if (g.note_ar) txt.append(noteLine(g));
  if (busyId === g.id) txt.append(el("span", {class: "mini" + (lastJob && lastJob.total && lastJob.step === "download" ? "" : " indet"), "data-mini": g.id}, el("i")));
  li.append(el("button", {type: "button", class: "rowlink", "data-act": "open", "aria-current": SEL === g.id ? "true" : null,
    /* a row with a note is named by its own content (name, state, note): an aria-label beside the visible note failed
       axe's label-content-name-mismatch twice in CI, and the content says the same thing */
    "aria-label": g.note_ar ? null : g.name_ar + "، " + s.label + (g.name_en ? "، " + g.name_en : ""), onclick: () => openGame(g.id)},
    art(g.id, g.name_ar, "thumb", g.has_cover), txt));
  li.append(el("button", {type: "button", class: "go " + m.tone, "data-act": m.act, "aria-label": m.text + ": " + g.name_ar, title: m.text,
    onclick: m.run}, m.icon ? icon(m.icon) : null, document.createTextNode(m.text)));
  return li;
}
/* a large cover: the picture with its one button along its foot, the name under it */
function tile(g) {
  const s = stateOf(g), m = mainAction(g);
  const li = el("li", {class: "card tile" + (SEL === g.id ? " sel" : ""), "data-id": g.id});
  const pic = art(g.id, g.name_ar, "tart", g.has_cover);
  const band = el("button", {type: "button", class: "tband " + (m.tone || ""), "data-act": m.act, "aria-label": m.text + ": " + g.name_ar,
    onclick: m.run}, m.icon ? icon(m.icon) : null, document.createTextNode(m.text));
  if (busyId === g.id) band.append(el("span", {class: "mini", "data-mini": g.id}, el("i")));
  pic.append(band);
  pic.removeAttribute("aria-hidden");
  li.append(pic, el("button", {type: "button", class: "tilelink", "data-act": "open", "aria-current": SEL === g.id ? "true" : null,
    "aria-label": g.name_ar + "، " + s.label, onclick: () => openGame(g.id)}, document.createTextNode(g.name_ar)),
    el("span", {class: "tsub"}, el("span", {class: "st " + s.tone, text: s.label})));
  if (g.note_ar) li.append(noteLine(g, "tnote"));
  return li;
}

/* ---------------------------------------------------------------- the program's own right-click menu on a game */
let ctxReturn = null;
function ctxItems(g) {
  const st = g.status || {state: "no_game"};
  const acts = actionsFor(g, st, () => CONFIRMED.has(g.id));
  const items = [{text: "افتح التفاصيل", icon: "info", kbd: "Enter", act: "open", run: () => openGame(g.id, true)}];
  const canPlay = INSTALLED.includes(st.state) && st.can_play && st.state !== "disabled";
  if (canPlay) items.push({text: "العب", icon: "play", kbd: "Ctrl+P", keys: "Control+P", act: "play", run: () => playOne(g)});
  const p = acts.primary;
  if (p && p.run && !["play", "remove", "store"].includes(p.act) && p !== acts.more.find((x) => x.danger)) {
    items.push(p.needsConfirm ? {text: p.text + "…", icon: "down", act: "open", run: () => openGame(g.id, true)}
      : {text: p.text, icon: p.act === "update" ? "up" : "down", act: p.act, run: p.run});
  }
  if (st.source) items.push({text: "افتح مجلد اللعبة", icon: "folder", kbd: "Ctrl+O", keys: "Control+O", act: "folder", run: () => openFolder(g)});
  const rm = [acts.primary, ...acts.more].find((x) => x && x.danger);
  if (rm) items.push({sep: true}, {text: "أزل التعريب…", icon: "trash", kbd: "Delete", keys: "Delete", act: "remove", danger: true, run: rm.run});
  return items;
}
function openFolder(g) { return api("/api/open-game-folder", {id: g.id}).then(okOrToast); }
function openCtx(g, x, y, from) {
  closeMenus();
  const m = $("ctx");
  m.replaceChildren(...ctxItems(g).map((it) => it.sep ? el("div", {class: "sep", role: "separator"}) : menuButton(it)));
  for (const b of m.querySelectorAll("button")) if (busyId !== null && b.dataset.act !== "open" && b.dataset.act !== "folder") b.disabled = true;
  m.hidden = false;
  ctxReturn = from;
  menuOpener = from;
  const r = m.getBoundingClientRect();
  m.style.setProperty("left", Math.max(4, Math.min(x - r.width, innerWidth - r.width - 4)) + "px");   // opens toward the start side
  m.style.setProperty("top", Math.max(4, Math.min(y, innerHeight - r.height - 4)) + "px");
  m.querySelector("button:not([disabled])")?.focus();
}
document.addEventListener("contextmenu", (e) => {
  const c = e.target.closest && e.target.closest("#lbody .card[data-id]");
  if (!c || !S) return;
  const g = S.games.find((x) => x.id === c.dataset.id);
  if (!g) return;
  e.preventDefault();
  const from = c.querySelector('[data-act="open"]');
  if (e.button === -1 || (e.clientX === 0 && e.clientY === 0)) {          // the menu key / Shift+F10: under the game
    const r = (document.activeElement && c.contains(document.activeElement) ? document.activeElement : from).getBoundingClientRect();
    openCtx(g, r.right, r.bottom, document.activeElement && c.contains(document.activeElement) ? document.activeElement : from);
  } else openCtx(g, e.clientX, e.clientY, from);
});

/* ---------------------------------------------------------------- selection: the details panel */
function openGame(id, focusPanel) {
  SEL = id;
  document.body.classList.add("has-detail");
  $("detail").hidden = false;
  for (const c of document.querySelectorAll("#lbody .card[data-id]")) {
    const on = c.dataset.id === id;
    c.classList.toggle("sel", on);
    const l = c.querySelector('[data-act="open"]');
    if (l) { if (on) l.setAttribute("aria-current", "true"); else l.removeAttribute("aria-current"); }
  }
  renderDetail();
  $("dbody").scrollTop = 0;
  if (focusPanel || matchMedia("(max-width:899px)").matches) $("dbody").focus();
}
function closeGame() {
  const id = SEL;
  SEL = null;
  document.body.classList.remove("has-detail");
  $("detail").hidden = true;
  $("dbody").replaceChildren();
  for (const c of document.querySelectorAll("#lbody .card.sel")) { c.classList.remove("sel"); c.querySelector('[data-act="open"]')?.removeAttribute("aria-current"); }
  const back = id && document.querySelector(`#lbody .card[data-id="${CSS.escape(id)}"] [data-act="open"]`);
  (back || $("q")).focus();
}
$("dclose").addEventListener("click", closeGame);
$("backlist").addEventListener("click", closeGame);

/* «★ 4.3 (12 تقييماً)»: the players' ratings from the site (data/ratings.json), only when there are enough of them */
const REASON_AR = {great: "ممتازة", errors: "أخطاء في الترجمة", font: "الخط غير واضح", clipped: "نص مقطوع أو خارج مكانه",
  english: "كلمات بقيت بالإنجليزية", update: "لا تعمل بعد تحديث اللعبة"};
function ratingCount(n) { return n + " " + (n >= 3 && n <= 10 ? "تقييمات" : "تقييماً"); }
function ratingFact(g) {
  const r = g.rating;
  if (!r || typeof r.average !== "number" || typeof r.count !== "number" || r.count < 3) return null;
  const avg = r.average.toFixed(1);
  return el("span", {class: "rating", role: "img", "aria-label": "تقييم اللاعبين " + avg + " من 5، من " + ratingCount(r.count)},
    el("span", {class: "star", "aria-hidden": "true", text: "★"}), el("bdi", {dir: "ltr", "aria-hidden": "true", text: avg}),
    el("span", {"aria-hidden": "true", text: " (" + ratingCount(r.count) + ")"}));
}
function ratingBlock(g) {
  const r = g.rating;
  const box = [el("h3", {text: "تقييم اللاعبين"})];
  if (r && typeof r.average === "number" && r.count >= 3) {
    box.push(el("p", {class: "rating big", role: "img", "aria-label": "المعدّل " + r.average.toFixed(1) + " من 5، من " + ratingCount(r.count)},
      el("span", {class: "star", "aria-hidden": "true", text: "★"}), el("bdi", {dir: "ltr", "aria-hidden": "true", text: r.average.toFixed(1)}),
      el("span", {"aria-hidden": "true", text: " من 5 · " + ratingCount(r.count)})));
    const rs = Object.entries(r.reasons || {}).filter(([c, n]) => REASON_AR[c] && n > 0).sort((a, b) => b[1] - a[1]);
    if (rs.length) {
      const ul = el("ul", {class: "reasons"});
      for (const [c, n] of rs) ul.append(el("li", {text: REASON_AR[c] + ": " + n}));
      box.push(ul);
    }
  } else box.push(el("p", {class: "small soft", text: "لا تقييمات كافية بعد. تظهر الأرقام حين يقيّم التعريبَ ثلاثة لاعبين على الأقل."}));
  box.push(el("p", {class: "small soft", text: "التقييمات مجهولة وتقريبية: لا نعرف من قيّم، وقد يقيّم الشخص نفسه أكثر من مرة."}));
  return box;
}
async function rateOne(g) {
  if (!await browserStep("قيّم «" + g.name_ar + "»", ["تفتح صفحة التقييم في المتصفح: تختار النجوم والسبب ثم تضغط «أرسل التقييم». التقييم مجهول وتقريبي.",
    "لماذا المتصفح؟ لأن التقييمات تُجمع في موقعنا، ولا خادم للبرنامج يستقبلها. البرنامج نفسه لا يرسل شيئاً."])) return;
  const r = await api("/api/rate", {id: g.id});
  if (!r.ok) { okOrToast(r); return; }
  toast("فتحنا صفحة التقييم في المتصفح. اختر النجوم والسبب ثم اضغط «أرسل التقييم». التقييم مجهول وتقريبي.");
  load({quiet: true});
}

/* «بلّغ عن سطر خاطئ»: search the lines of the INSTALLED translation (its own index file, read on this PC), pick one and a
   reason; the site's page opens with only the ids and the reason code (the line's text never leaves this PC) */
const LINE_REASONS = [["wrong", "ترجمة خاطئة"], ["english", "كلمة بقيت بالإنجليزية"], ["clipped", "نص مقطوع أو خارج مكانه"],
  ["broken", "حروف مقلوبة أو متقطعة"], ["names", "اسم أو مصطلح غير موحّد"], ["spelling", "خطأ إملائي"]];
async function reportLine(g) {
  const q = el("input", {type: "search", id: "rl-q", maxlength: "200", autocomplete: "off", "aria-describedby": "rl-help"});
  const list = el("div", {class: "rl-list", id: "rl-list", role: "radiogroup", "aria-label": "الأسطر التي وجدناها"});
  const status = el("p", {class: "small soft", id: "rl-status", role: "status", "aria-live": "polite",
    text: "اكتب كلمتين على الأقل من السطر كما ظهر في اللعبة."});
  const reasons = el("fieldset", {class: "rl-reasons"}, el("legend", {text: "ما المشكلة في السطر؟"}),
    ...LINE_REASONS.map(([c, t]) => el("label", {}, el("input", {type: "radio", name: "rl-reason", value: c}), document.createTextNode(" " + t))));
  let timer = null, seq = 0, lastLines = [];
  const go = () => $("dlg-actions").querySelector(".primary");
  const picked = () => (document.querySelector("input[name=rl-line]:checked") || {}).value || "";
  const reason = () => (document.querySelector("input[name=rl-reason]:checked") || {}).value || "";
  const sel = {line: "", reason: "", pick: null};    // kept here: the window's body is emptied when it closes
  const ready = () => { sel.line = picked(); sel.reason = reason(); const b = go(); if (b) b.disabled = !(sel.line && sel.reason); };
  const run = async () => {
    const my = ++seq, text = q.value.trim();
    if (text.length < 2) { list.replaceChildren(); status.textContent = "اكتب كلمتين على الأقل من السطر كما ظهر في اللعبة."; ready(); return; }
    const r = await api("/api/lines", {id: g.id, q: text});
    if (my !== seq) return;
    if (!r.ok) { list.replaceChildren(); status.textContent = r.message_ar || "تعذّر البحث."; ready(); return; }
    lastLines = r.lines;
    list.replaceChildren(...r.lines.map((x, i) => el("div", {}, el("label", {},
      el("input", {type: "radio", name: "rl-line", value: x.l, id: "rl-l" + i, "data-i": String(i)}),
      arLine(x.ar, "rl-ar"),                         // suggest.js: tags and placeholders isolated
      x.en ? el("bdi", {dir: "ltr", class: "small soft rl-en", text: x.en}) : null))));
    status.textContent = r.lines.length ? (r.more ? "أول " + r.lines.length + " سطراً. اكتب كلمات أكثر لتضييق البحث." : "اختر السطر الذي رأيته.")
      : "لم نجد سطراً بهذه الكلمات. جرّب كلمات أخرى من السطر نفسه.";
    ready();
  };
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 250); });
  list.addEventListener("change", ready);
  reasons.addEventListener("change", ready);
  /* «اقترح النص الصحيح أيضاً» (only when the site takes suggestions): the picked line's Arabic to edit; checked and
     shown before anything is sent (suggest.js) */
  let sgBox = null, sgText = null, sgFrom = "";
  if (g.can_suggest) {
    sgText = el("textarea", {id: "rl-sg", dir: "rtl", lang: "ar", rows: "2", maxlength: "1200", spellcheck: "false", "aria-describedby": "rl-sg-help"});
    sgBox = el("details", {class: "rl-sg"}, el("summary", {text: "اقترح النص الصحيح أيضاً (اختياري)"}),
      el("label", {for: "rl-sg", text: "تصحيحك للسطر الذي اخترته"}), sgText,
      el("p", {class: "small soft", id: "rl-sg-help", text: "نفحصه ونريك ما يُرسل قبل الإرسال. " + SUGGEST_PUBLIC}));
    list.addEventListener("change", () => {           // the picked line's Arabic, unless he already wrote his own
      const x = (lastLines || [])[+((document.querySelector("input[name=rl-line]:checked") || {}).dataset || {}).i];
      if (x && (!sgText.value || sgText.value === sgFrom)) { sgText.value = x.ar; sgFrom = x.ar; }
      sel.pick = x || null;
    });
  }
  const p = dialog("بلّغ عن سطر خاطئ: «" + g.name_ar + "»", [
    el("p", {id: "rl-help", text: "اكتب كلمات رأيتها في السطر الخاطئ داخل اللعبة، ثم اختر السطر والسبب."}),
    el("label", {for: "rl-q", text: "ابحث في أسطر التعريب المثبّت عندك"}), q, status, list, reasons, sgBox,
    el("p", {class: "small soft", text: "البلاغ مجهول: يُرسل رقم السطر والسبب فقط، ونص السطر يبقى على جهازك."}),
    el("p", {class: "small", "data-note": "browser", text: "تابع يفتح المتصفح على صفحة البلاغ لتضغط فيها «أرسل البلاغ». لماذا المتصفح؟ لأن البلاغات تصل موقعنا من هناك، ولا خادم للبرنامج يستقبلها."})],
    [{text: "إلغاء", value: null}, {text: "تابع إلى صفحة البلاغ في المتصفح", value: "go", cls: "primary"}], {focus: "first"});
  $("dlg").classList.add("wide");
  ready();
  if (await p !== "go") return;
  const sgVal = sgText ? sgText.value : "";      // a detached box keeps its value
  const line = sel.line, why = sel.reason;
  if (!line || !why) { toast("اختر السطر والسبب أولاً.", true); return; }
  if (sel.pick && sgVal.trim() && sgVal !== sel.pick.ar) {     // with a suggestion: its own check and preview
    suggestFlow(g, {mode: "line", line, base: sel.pick.b, cur: sel.pick.ar, text: sgVal, reason: why});
    return;
  }
  const r = await api("/api/report_line", {id: g.id, line, reason: why});
  if (!r.ok) { okOrToast(r); return; }
  toast("فتحنا صفحة البلاغ في المتصفح. تأكّد من السبب ثم اضغط «أرسل البلاغ». البلاغ مجهول.");
}

/* the version check, in one line in the details panel: matches / not tested on your version / unknown */
function compatLine(g, st) {
  if (["no_game", "page", "disabled", "playing_english"].includes(st.state) || g.install !== "copy") return null;
  const tested = (g.tested_builds || []).length ? g.tested_builds.join("، ") : (g.build_id || "");
  let kind, text;
  if (st.compat === "ok") { kind = "ok"; text = "متوافق مع إصدار لعبتك"; }
  else if (st.compat === "untested" || st.state === "build_differs") {
    kind = "untested"; text = "لم يُختبر على إصدارك" + (tested ? " (اختُبر على " + tested + ")" : "");
  } else if (st.compat === "unknown" || st.build_note_ar) { kind = "unknown"; text = "إصدار اللعبة غير معروف"; }
  else return null;
  return el("span", {class: "compat compat-" + kind}, icon(kind === "ok" ? "ok" : "warn"), el("span", {text}));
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
      el("p", {class: "small soft", text: r.ready ? (g.oneclick === "mod" ? "كل شيء جاهز. لا نغيّر شيئاً في مجلد اللعبة نفسه، وتزيل الإضافة بضغطة متى شئت."
        : "كل شيء جاهز. نحفظ نسخة من ملفات اللعبة الأصلية قبل أي تغيير.")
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
  body.push(el("p", {class: "small soft", text: g.oneclick ? "نزيل النسخة الحالية ثم نثبّت الجديدة، وإن تعذّر ذلك نُرجعها كما كانت. أغلق اللعبة قبل المتابعة."
    : "نحتفظ بالنسخة الحالية، فإن لم تعجبك الجديدة اختر «ارجع للنسخة السابقة». أغلق اللعبة قبل المتابعة."}));
  const ok = await dialog("تحديث تعريب «" + g.name_ar + "»", body, [{text: "لاحقاً", value: false}, {text: "حدّث الآن", value: true, cls: "primary"}]);
  if (ok) runJob("/api/update", g, {confirm_build: confirmed()});
}

const UNSIGNED_WHY = "لم يُوقَّع هذا التعريب بمفتاح ناشر عرّبها بعد، ويمكنك تثبيته كما من قبل.";

/* ---------------------------------------------------------------- the details panel: everything about one game */
function renderDetail() {
  if (!SEL || !S) return;
  const their = SEL.startsWith(TEAM) && TEAMS && TEAMS.games.find((x) => TEAM + x.id === SEL);
  const g = their ? null : S.games.find((x) => x.id === SEL);
  if (!g && !their) { closeGame(); return; }
  const fk = document.activeElement && $("detail").contains(document.activeElement) ? focusKey(document.activeElement) : null;
  const keepScroll = $("dbody").scrollTop;
  const also = g && TEAMS && TEAMS.games.find((x) => sameGame(x, g));
  $("dbody").replaceChildren(...(their ? teamPanel(their) : detailPanel(g, g.status || {state: "no_game"})), ...(also ? [teamOffers(also, "تعريبات أخرى لهذه اللعبة")] : []));
  $("dbody").scrollTop = keepScroll;
  if (fk) restoreFocus(Object.assign(fk, {panel: true}));
  if (g && busyId === g.id) pollRender();
}

function detailPanel(g, st) {
  const out = [];
  const s = stateOf(g);
  /* the head: the picture over its own blurred colours, the name, the one state */
  const hero = el("div", {class: "hero", "data-id": g.id});
  if (g.has_cover && !NOPIC.has(g.id)) hero.append(el("img", {class: "bgi", src: coverUrl(g.id), alt: "", "aria-hidden": "true"}));
  const badges = el("span", {class: "acts"}, el("span", {class: "pill " + s.tone}, icon(s.icon), el("span", {text: s.label})));
  if (g.is_new) badges.append(el("span", {class: "badge new newmark", text: "جديد", title: "أُضيف منذ زيارتك السابقة"}));
  if (g.signed === false) badges.append(el("span", {class: "badge", "data-sign": "unsigned", title: UNSIGNED_WHY, text: "غير موقّع"}));
  hero.append(el("div", {class: "hin"}, art(g.id, g.name_ar, "", g.has_cover),
    el("div", {class: "htxt"}, el("h2", {id: "d-title", text: g.name_ar}), g.name_en ? el("span", {class: "en", lang: "en", text: g.name_en}) : null, badges)));
  out.push(hero);

  const main = el("div", {class: "dsec", "data-id": g.id});
  out.push(main);
  /* what needs the player's eye first */
  const af = autoFailed(g);
  if (af && st.update_available) main.append(el("div", {class: "note w"}, el("strong", {text: "تعذّر التحديث التلقائي إلى النسخة " + af.version}),
    el("p", {text: (af.message_ar || "") + " حدّثه بنفسك من هنا؛ النسخة المثبّتة باقية كما هي."})));
  if (st.message_ar) main.append(el("div", {class: "note " + (["hand_installed", "other_mods", "first_run", "elsewhere", "wrong_build"].includes(st.state) || st.gamepass ? "w" : "b")}, el("p", {text: st.message_ar})));
  if (st.check_ar) main.append(el("div", {class: "note b"}, el("p", {text: st.check_ar}),
    st.update_available && S.settings && S.settings.auto_update
      ? el("p", {text: "لذلك لم نحدّثه تلقائياً: افحصه أولاً، أو حدّثه بنفسك إن كنت تعرف ما تغيّر."}) : null));
  if (st.gamepass) main.append(el("div", {class: "note w"}, el("p", {text: st.gamepass_why_ar}),
    el("dl", {class: "kv"}, el("dt", {text: "مجلد نسخة Game Pass"}), el("dd", {}, el("bdi", {dir: "ltr", text: st.gamepass_dir})))));
  if (st.state === "unfinished") main.append(el("div", {class: "note b"}, el("p", {text: "عملية سابقة لم تكتمل. أغلق البرنامج وافتحه من جديد ليُرجع اللعبة إلى ما كانت عليه."})));
  if (g.note_ar) main.append(el("div", {class: "note gnote", "data-note": "translator"}, el("strong", {text: "ملاحظة المعرّب"}), el("p", {text: g.note_ar})));
  if (g.install === "page") {
    main.append(el("div", {class: "note w pagewhy", "data-note": "no-install"}, el("strong", {text: "لا يمكن تثبيت هذا التعريب من المكتبة بعد"}),
      el("p", {text: "السبب: يُثبَّت بمثبّت خاص أو بإضافة داخل اللعبة، والمكتبة لا تشغّل أي برنامج منزَّل حفاظاً على أمانك. "
        + "كل ما نعرفه عنه معروض هنا في التفاصيل."}),
      safeHttps(g.page) ? el("p", {class: "small", text: "لتأخذ رابط صفحته إلى جهاز أو صديق: من زر «الإجراءات» اختر «شارك هذا التعريب». ننسخ الرابط ولا نفتح المتصفح."}) : null));
  }
  const nt = NOTICE[g.id];
  if (nt) {
    const acts2 = el("div", {class: "acts"},
      el("button", {type: "button", "data-act": "security", text: "افتح أمان Windows", onclick: () => api("/api/open-security", {}).then(okOrToast)}));
    if (nt.retry) acts2.append(el("button", {type: "button", class: "primary", "data-act": "retry", text: "أعد المحاولة", onclick: () => { delete NOTICE[g.id]; nt.retry(); }}));
    main.append(el("div", {class: "note b avnote"}, el("p", {text: nt.text}), acts2));
  }
  const dn = DONE[g.id];
  if (dn) main.append(el("div", {class: "note k dlnote"}, el("p", {text: "نزّلنا ملف التعريب."}),
    el("div", {class: "acts"}, el("button", {type: "button", "data-act": "openfolder", text: "خطوات التثبيت اليدوي", onclick: () => manualInstall(g, {path: dn})}))));

  /* the next step. After the install the green «العب» comes first; the rest is under «المزيد» */
  const acts = actionsFor(g, st, () => CONFIRMED.has(g.id));
  const canPlay = st.state === "installed" && st.can_play;
  const play = {text: "العب", act: "play", run: () => playOne(g)};
  const first = canPlay ? play : acts.primary;
  const updDiffers = st.state === "installed" && st.update_available && st.update_build_differs;
  let confirmBox = null;
  const consent = (txt) => {
    const id = "cf-" + g.id;
    confirmBox = el("input", {type: "checkbox", id, "data-act": "confirm"});
    confirmBox.checked = CONFIRMED.has(g.id);               // kept across re-renders
    return el("div", {class: "confirm"}, confirmBox, el("label", {for: id, text: txt}));
  };
  const differsText = "لعبتك أحدث من النسخة التي جرّبنا عليها التعريب. غالباً يعمل، وتزيله بضغطة إن لم يعمل. أريد " + (updDiffers ? "التحديث." : "التثبيت.");
  const wire = (btn, needs) => {
    if (!needs || !confirmBox) return null;
    const why = el("p", {class: "why", id: "why-" + g.id, text: "اختر خانة الموافقة أولاً"});
    btn.setAttribute("aria-describedby", why.id);
    const sync = () => { btn.disabled = !confirmBox.checked || busyId !== null; why.hidden = confirmBox.checked; };
    confirmBox.addEventListener("change", () => { if (confirmBox.checked) CONFIRMED.add(g.id); else CONFIRMED.delete(g.id); sync(); });
    sync();
    return why;
  };
  if (canPlay && st.update_available) {                  // a waiting update: its own box under «العب»
    const box = el("div", {class: "note r"}, el("strong", {text: "نسخة جديدة من التعريب: " + (st.installed_version || "؟") + " ← " + (g.version || "؟")}));
    if ((g.changes_ar || []).length) box.append(el("ul", {class: "changes"}, ...g.changes_ar.map((c) => el("li", {text: c}))));
    const upd = {text: "حدّث", act: "update", run: () => updateOne(g, st, () => CONFIRMED.has(g.id))};
    if (updDiffers) box.append(consent(differsText));
    const ub = el("button", {type: "button", class: "tonal", "data-act": "update", "data-lock": "", text: "حدّث التعريب", onclick: upd.run});
    box.append(el("div", {class: "acts"}, ub));
    const why = wire(ub, updDiffers);
    if (why) box.append(why);
    main.append(box);
  } else if (first && first.needsConfirm) {
    main.append(consent(st.state === "game_updated" ? "إن أعدت التثبيت على نسخة اللعبة الجديدة فقد لا يعمل التعريب كما جُرّب. أفهم ذلك." : differsText));
  }
  const row2 = el("div", {class: "dacts"});
  let why = null;
  if (first) {
    const b = el("button", {type: "button", class: "primary big" + (first === play ? " play" : first.danger ? " danger" : ""), "data-act": first.act || first.text,
      "data-lock": "", onclick: first.run}, first === play ? icon("play") : null, document.createTextNode(first === play ? "العب الآن" : first.text));
    row2.append(b);
    why = wire(b, first.needsConfirm);
  }
  const more = acts.more.filter((x) => !x.hidden && x !== first && !(canPlay && x.act === "play"));
  if (canPlay && acts.primary && acts.primary !== first && acts.primary.act !== "update") more.unshift(acts.primary);
  if (st.source) more.push({text: "افتح مجلد اللعبة", act: "folder", run: () => openFolder(g)});
  if (g.sha256 && g.install === "copy") more.push({text: "المصدر والبصمة", act: "source", run: () => sourceInfo(g)});
  if (g.can_report_line) more.push({text: "بلّغ عن سطر خاطئ", act: "report-line", run: () => reportLine(g)});
  if (g.can_suggest || g.can_suggest_free) more.push({text: "اقترح تصحيحاً لسطر", act: "suggest", run: () => suggestFlow(g)});
  if (g.suggestions_n) more.push({text: "اقتراحاتي لهذه اللعبة", act: "my-suggestions", run: () => mySuggestions(g.id)});
  const page = safeHttps(g.page);
  if (page) more.push({text: "شارك هذا التعريب", act: "share", run: () => share(g, page)});
  if (more.length) row2.append(moreMenu(g, more, !first));
  main.append(row2);
  if (why) main.append(why);
  if (first && first.act === "store") main.append(el("p", {class: "small soft", "data-note": "store-browser",
    text: "هذا الزر يفتح برنامج Steam على صفحة اللعبة. إن لم يكن Steam مثبّتاً على هذا الحاسوب يفتح متجر Steam في المتصفح بدلاً منه."}));
  main.append(el("div", {class: "progress", "data-progress": g.id, hidden: true}));

  /* before / after */
  if ((g.shots || []).length) {
    const sec = el("div", {class: "dsec"});
    sec.append(compare(g, 0));
    out.push(sec);
  }

  /* the facts */
  const sec = el("div", {class: "dsec"});
  out.push(sec);
  const facts = [];
  const cp = compatLine(g, st);
  if (cp) facts.push(["إصدار لعبتك", cp]);
  if (st.installed_version) facts.push(["النسخة المثبّتة", st.installed_version, "ltr"]);
  if (st.update_available) facts.push(["نسخة جديدة متاحة", g.version || "", "ltr"]);
  if (st.previous_version) facts.push(["نسخة سابقة محفوظة", st.previous_version, "ltr"]);
  if (g.changed_at) facts.push(["آخر تثبيت أو تغيير", g.changed_at, "ltr"]);
  if (g.version && !st.installed_version) facts.push(["نسخة التعريب", g.version, "ltr"]);
  if (g.size) facts.push(["الحجم", mb(g.size)]);
  if (g.scope) facts.push(["النوع", g.scope === "full" ? "تعريب كامل" : "القوائم فقط"]);
  if (g.quality_ar) facts.push(["الجودة", g.quality_ar]);
  if (st.compat_ar) facts.push(["التوافق", st.compat_ar]);
  if (st.build_note_ar) facts.push(["نسخة اللعبة", st.build_note_ar]);
  if (g.translator) facts.push(["عرّبها", g.translator]);
  if (g.date) facts.push(["التاريخ", g.date, "ltr"]);
  if (typeof g.lines === "number") facts.push(["عدد الأسطر", g.lines.toLocaleString("en"), "ltr"]);
  if (typeof g.reviewed_pct === "number") facts.push(["رُوجع", Math.round(g.reviewed_pct) + "%", "ltr"]);
  if (typeof g.downloads === "number") facts.push(["التنزيلات", "نُزّل " + g.downloads.toLocaleString("en") + " مرة"]);
  const rt = ratingFact(g);
  if (rt) facts.push(["تقييم اللاعبين", rt]);
  if (facts.length) {
    const dl = el("dl", {class: "kv facts"});
    for (const [k, v, dir] of facts) dl.append(el("dt", {text: k}), el("dd", {}, typeof v === "string" ? el("bdi", {dir: dir || null, text: v}) : v));
    sec.append(dl);
  }
  if (g.signed === true) sec.append(el("p", {class: "signline soft", "data-sign": "signed", text: "موقّع من ناشر عرّبها"}));
  else if (g.signed === false) sec.append(el("p", {class: "signline soft", "data-sign": "unsigned"}, el("strong", {text: "غير موقّع: "}), document.createTextNode(UNSIGNED_WHY)));
  if (g.enable_ar) sec.append(el("div", {class: "enable"}, el("strong", {text: "لتظهر العربية داخل اللعبة"}), el("p", {text: g.enable_ar})));
  if (g.toggle_hint) sec.append(el("p", {class: "hint"}, document.createTextNode("داخل اللعبة اضغط "), el("kbd", {text: "Alt+T"}), document.createTextNode(" للتبديل بين العربية والإنجليزية.")));
  /* «ما الجديد» of this version (also when no update is waiting; a waiting update shows it in its own box above) */
  if (!(canPlay && st.update_available) && (g.changes_ar || []).length) {
    sec.append(el("h3", {text: st.update_available ? "ما الجديد في النسخة " + (g.version || "") : "ما الجديد في هذه النسخة"}),
      el("ul", {class: "changes"}, ...g.changes_ar.map((c) => el("li", {text: c}))));
  }
  if ((g.known_issues_ar || []).length) {
    sec.append(el("details", {class: "issues"}, el("summary", {text: "مشاكل معروفة (" + g.known_issues_ar.length + ")"}),
      el("ul", {}, ...g.known_issues_ar.map((k) => el("li", {text: k})))));
  }
  if (g.removal && g.install === "copy") {
    const ul = el("ul", {class: "files ltr", dir: "ltr"});
    for (const f of g.removal.delete || []) ul.append(el("li", {text: f + "  (+)"}));
    for (const f of g.removal.restore || []) ul.append(el("li", {text: f + "  (↻)"}));
    const n = (g.removal.delete || []).length + (g.removal.restore || []).length;
    if (n) sec.append(el("details", {class: "issues"}, el("summary", {text: "الملفات التي ستُضاف أو تُستبدل (" + n + ")"}),
      el("p", {class: "small soft", text: "(+) ملف جديد، (↻) ملف للعبة نحفظ أصله قبل استبداله."}), ul));
  }
  if (g.rating || g.can_rate) {
    const rs = el("div", {class: "dsec"});
    rs.append(...ratingBlock(g));
    const ra = el("div", {class: "acts"});
    if (g.can_rate) ra.append(el("button", {type: "button", "data-act": "rate", text: g.rated ? "غيّر تقييمك" : "قيّم هذا التعريب", onclick: () => rateOne(g)}));
    if (g.can_report_line) ra.append(el("button", {type: "button", "data-act": "report-line", text: "بلّغ عن سطر خاطئ", onclick: () => reportLine(g)}));
    if (g.can_suggest || g.can_suggest_free) ra.append(el("button", {type: "button", "data-act": "suggest", text: "اقترح تصحيحاً لسطر", onclick: () => suggestFlow(g)}));
    if (ra.childNodes.length) rs.append(ra);
    if (g.suggestions_n) rs.append(el("p", {class: "small"}, el("button", {type: "button", class: "linkish", "data-act": "my-suggestions",
      text: "اقتراحاتي لهذه اللعبة (" + g.suggestions_n + ")", onclick: () => mySuggestions(g.id)})));
    out.push(rs);
  }
  if (!facts.length && !g.note_ar && !g.enable_ar) sec.append(el("p", {class: "soft", text: "لا تفاصيل إضافية لهذا التعريب."}));
  if (busyId !== null) for (const b of out.flatMap((n) => [...n.querySelectorAll("[data-lock]")])) b.disabled = true;
  return out;
}

/* «المزيد» in the panel: every other action of this game */
function moreMenu(g, items, alone) {
  const id = "more-" + g.id;
  const wrap = el("div", {class: "menuwrap"});
  const btn = el("button", {type: "button", class: alone ? "primary big" : "big", "data-act": "more", "aria-haspopup": "menu", "aria-expanded": "false",
    "aria-controls": id, "aria-label": (alone ? "الإجراءات لـ " : "المزيد: إجراءات أخرى لـ ") + g.name_ar, title: alone ? "الإجراءات" : "المزيد"}, icon("dots"), alone ? document.createTextNode("الإجراءات") : null);
  const menu = el("div", {class: "menu", id, role: "menu", "aria-label": "إجراءات أخرى", hidden: true},
    ...items.map((it) => menuButton(it)));
  wireMenu(btn, menu);
  wrap.append(btn, menu);
  return wrap;
}

/* ---------------------------------------------------------------- before / after, with a divider to drag
   The pictures keep their own geometry (left to right); «قبل» is on the right (where an Arabic reader starts) and «بعد»
   on the left. The divider is a slider: its value is how much of the «قبل» picture shows, so (as in any right-to-left
   slider) the value grows toward the left; the arrows move it the way they point, Home / End go to the ends. */
function shotSrc(g, n, side) { return "/api/shot/" + encodeURIComponent(g.id) + "/" + n + "/" + side + "?t=" + encodeURIComponent(TOKEN); }
function compare(g, n) {
  let pos = 50;                                           // the divider, % from the left: «بعد» shows left of it
  const view = el("div", {class: "cview"});
  const before = el("img", {src: shotSrc(g, n, "before"), alt: "قبل التعريب: " + g.name_ar, decoding: "async", loading: "lazy"});
  const after = el("img", {class: "ca", src: shotSrc(g, n, "after"), alt: "بعد التعريب: " + g.name_ar, decoding: "async", loading: "lazy"});
  const knob = el("span", {class: "knob", role: "slider", tabindex: "0", "aria-label": "اسحب لتقارن قبل التعريب وبعده",
    "aria-valuemin": "0", "aria-valuemax": "100", "aria-orientation": "horizontal"}, icon("compare"));
  const set = (p) => {
    pos = Math.max(0, Math.min(100, Math.round(p)));
    view.style.setProperty("--pos", pos + "%");
    knob.setAttribute("aria-valuenow", String(100 - pos));
    knob.setAttribute("aria-valuetext", "قبل التعريب " + (100 - pos) + "%، وبعده " + pos + "%");
  };
  set(50);
  view.append(before, after, el("span", {class: "cbar", "aria-hidden": "true"}), knob,
    el("span", {class: "ctag ta", "aria-hidden": "true", text: "بعد"}), el("span", {class: "ctag tb", "aria-hidden": "true", text: "قبل"}));
  const at = (e) => { const r = view.getBoundingClientRect(); set((e.clientX - r.left) * 100 / r.width); };
  view.addEventListener("pointerdown", (e) => { view.setPointerCapture(e.pointerId); at(e); knob.focus({preventScroll: true}); });
  view.addEventListener("pointermove", (e) => { if (view.hasPointerCapture(e.pointerId)) at(e); });
  knob.addEventListener("keydown", (e) => {
    const step = e.shiftKey || e.key === "PageUp" || e.key === "PageDown" ? 10 : 2;
    if (e.key === "ArrowLeft" || e.key === "PageUp") set(pos - step);         // the divider goes the way the arrow points
    else if (e.key === "ArrowRight" || e.key === "PageDown") set(pos + step);
    else if (e.key === "ArrowUp") set(pos - step);                          // up = more «قبل» (the value grows)
    else if (e.key === "ArrowDown") set(pos + step);
    else if (e.key === "Home") set(100);                                    // the value's minimum: «بعد» only
    else if (e.key === "End") set(0);
    else return;
    e.preventDefault();
  });
  const cap = el("figcaption", {}, el("span", {text: (g.shots[n] && g.shots[n].caption_ar) || "اسحب الخط لترى الفرق"}));
  cap.append(el("button", {type: "button", class: "ghost", "data-act": "gallery", text: g.shots.length > 1 ? "كل الصور (" + g.shots.length + ")" : "اعرضها أكبر",
    onclick: () => gallery(g)}));
  return el("figure", {class: "cmp"}, view, cap);
}

function actionsFor(g, st, confirmed) {
  const more = [];
  const dl = {text: "نزّل الملف فقط", act: "download", run: () => downloadOnly(g)};
  const dlTo = {text: "نزّل الملف إلى مجلد أختاره", act: "download-to", run: () => downloadOnly(g, true)};
  if (g.install === "page") return {primary: null, more: []};      // details only, see the note in detailPanel
  const one = !!g.oneclick;            // a mod / a file built from the player's copy: install, check, update, remove only
  if (g.offline || one) { dl.hidden = true; dlTo.hidden = true; }
  const install = {text: "ثبّت التعريب", act: "install", run: () => precheckThenInstall(g, confirmed)};
  const remove = {text: "أزل التعريب", act: "remove", danger: true, run: () => removeOne(g)};
  const verify = {text: "افحص التعريب", act: "verify", run: () => verifyOne(g)};
  const report = {text: "أبلغ عن خطأ في الترجمة", act: "report", run: () => reportOne(g, st)};
  const disable = {text: "عطّل التعريب", act: "disable", run: () => runJob("/api/disable", g)};
  const enable = {text: "فعّل", act: "enable", run: () => runJob("/api/enable", g)};
  const play = {text: "العب", act: "play", run: () => playOne(g)};
  const choose = {text: "حدّد مجلد اللعبة", act: "choose", run: () => chooseFolder(g)};
  const rate = {text: g.rated ? "غيّر تقييمك" : "قيّم هذا التعريب", act: "rate", hidden: !g.can_rate, run: () => rateOne(g)};
  let primary = null;
  switch (st.state) {
    case "no_game":                       // not on this PC: get the game first; «حدّد مجلد اللعبة» when it is elsewhere
      if (g.store === "steam" && /^[0-9]{1,10}$/.test(g.appid || "")) {
        primary = {text: "صفحة اللعبة في Steam", act: "store", run: () => api("/api/store-page", {id: g.id}).then(okOrToast)};
        if (st.can_choose) more.push(choose);
      } else primary = st.can_choose ? choose : null;
      more.push(dl, dlTo);
      break;
    case "ready":
      primary = install; more.push(dl, dlTo);
      if (st.source === "manual") more.push(choose);
      break;
    case "build_differs":
      primary = Object.assign({}, install, {needsConfirm: true}); more.push(dl, dlTo);
      break;
    case "installed":
      if (st.update_available) primary = {text: "حدّث", act: "update", needsConfirm: !!st.update_build_differs, run: () => updateOne(g, st, confirmed)};
      else primary = st.can_play ? play : verify;
      if (primary !== verify) more.push(verify);
      if (st.can_play && primary !== play) more.push(play);
      if (one) { more.push(rate, report, remove); break; }
      if (st.can_play) more.push({text: "العب بالإنجليزية هذه المرة", act: "english", run: () => playEnglish(g)});
      more.push(disable);
      more.push(st.previous_version
        ? {text: "ارجع للنسخة السابقة (" + st.previous_version + ")", act: "rollback", run: () => rollbackVersion(g, st)}
        : {text: "ارجع للنسخة السابقة", act: "rollback", disabled: "لا توجد نسخة سابقة محفوظة"});
      more.push(rate, report, remove);
      break;
    case "first_run":                     // the game's settings folder (where its mods folder lives) is not made yet
      primary = {text: "أعد الفحص", act: "recheck", run: () => load({refresh: true})};
      break;
    case "elsewhere":                     // already there, put by its own installer or by hand: never written over
    case "wrong_build":                   // not the game file the patch is for: nothing is changed
      break;
    case "disabled":
      primary = enable; more.push(rate, remove);
      break;
    case "playing_english":
      primary = {text: "فعّل التعريب الآن", act: "enable", run: () => runJob("/api/enable", g)};
      more.push(rate);
      break;
    case "hand_installed":
      primary = {text: "تبنَّ التعريب", act: "adopt", run: () => adoptOne(g)};
      more.push({text: "اعرض خطوات الإزالة اليدوية", act: "manual-steps", run: () => manualSteps(g)});
      break;
    case "other_mods":
      primary = {text: "أعد الفحص", act: "recheck", run: () => load({refresh: true})};
      more.push(dl, dlTo);
      break;
    case "reverted":
      primary = {text: "أعد تثبيت التعريب", act: "reinstall", run: () => runJob("/api/reinstall", g, {confirm_build: false})};
      more.push(verify, rate, remove);
      break;
    case "game_updated":
      primary = remove;
      more.push({text: "أعد تثبيت التعريب", act: "reinstall", run: () => runJob("/api/reinstall", g, {confirm_build: confirmed()})}, verify, rate);
      break;
    default:
      break;
  }
  return {primary, more};
}


function okOrToast(r) { if (r && r.ok === false && r.message_ar) toast(r.message_ar, true, helpAction(r.code)); }
/* «شارك هذا التعريب»: the translation's page on the site, copied (a page anyone can open, no app needed) */
async function share(g, page) {
  const text = "تعريب عربي للعبة " + g.name_ar + " (مكتبة عرّبها): " + page;
  try { await navigator.clipboard.writeText(text); toast("نسخنا رابط صفحة التعريب. الصقه لصديقك في أي محادثة."); }
  catch (e) { toast("تعذّر النسخ تلقائياً. الرابط: " + page, true); }
}
const DONE = {};            // gid -> path of its last «نزّل الملف فقط» (lasting «خطوات التثبيت اليدوي» in its panel)
const NOTICE = {};          // gid -> {text, retry}: an antivirus event stays in its panel until acted on
const CONFIRMED = new Set();   // games whose version-mismatch box is ticked
function avNotice(g, text, retry) {
  NOTICE[g.id] = {text, retry};
  openGame(g.id);
  render();
  toast("يبدو أن برنامج الحماية منع ملفاً. التفاصيل في لوحة «" + g.name_ar + "».", true);
}

/* ---------------------------------------------------------------- jobs */
let lastJob = null;
const APP_JOB_ALL = "__all";      // the progress box of a job over all games (update-all, install-all, the automatic update)
let jobStarting = false;         // between the request and its answer: the heartbeat must not take the job as a stranger's
async function runJob(path, g, body) {
  if (busyId !== null || jobStarting) return;
  jobStarting = true;
  let r;
  try { r = await api(path, Object.assign({id: g ? g.id : ""}, body || {})); } finally { jobStarting = false; }
  if (!r.job) { if (r.message_ar) toast(r.message_ar, true); return r; }
  if (g) delete NOTICE[g.id];
  busyId = g ? g.id : "";
  lastJob = r.job;
  disableAll(true);
  return poll(r.job.id, g, () => runJob(path, g, body));
}

/* while a job runs, every other button that changes a game waits (opening a game and reading stay possible) */
function disableAll(on) {
  document.querySelectorAll("[data-lock], .go:not([data-act=open]):not([data-act=page]), .tband:not([data-act=open]):not([data-act=page]), "
    + "#installall, #updateall, #restoreall, #transfer, #quit").forEach((b) => { b.disabled = on; });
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
  if (typeof jobChrome === "function") jobChrome();          // the side bar's job card and the status bar
  if (!lastJob || busyId === null) return;
  const key = busyId || APP_JOB_ALL;
  document.querySelectorAll(`[data-progress="${CSS.escape(key)}"]`).forEach((p) => {
    p.hidden = false; p.replaceChildren(progressView(lastJob));
  });
  const pct = lastJob.total && lastJob.step === "download" ? Math.min(100, Math.round(lastJob.got * 100 / lastJob.total)) : null;
  const g = busyId && S && S.games.find((x) => x.id === busyId);
  if (g) document.querySelectorAll(`#lbody .card[data-id="${CSS.escape(busyId)}"]`).forEach((c) => {   // its row says so too
    const s = stateOf(g), st = c.querySelector(".st");
    if (st && st.textContent !== s.label) { st.textContent = s.label; st.className = "st " + s.tone; }
    const at = c.querySelector(".rtxt, .tband");
    if (at && !c.querySelector("[data-mini]")) at.append(el("span", {class: "mini indet", "data-mini": busyId}, el("i")));
  });
  if (busyId) document.querySelectorAll(`[data-mini="${CSS.escape(busyId)}"]`).forEach((m) => {
    m.classList.toggle("indet", pct === null);
    m.firstElementChild.style.setProperty("width", pct === null ? "" : pct + "%");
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
      if (document.hidden && j.state !== "gone") api("/api/notify-done", {job: id});   // the window is minimised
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
      } else toast(text, bad, bad ? helpAction(r.code) : undefined);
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
    el("p", {class: "small soft", text: "ويمكنك أن ترفق ملف تشخيص تراجعه قبل حفظه."}),
    el("p", {class: "small", "data-note": "browser", text: "«افتح البلاغ على GitHub» يفتح المتصفح، لأن البلاغ هناك يُكتب بحساب GitHub الخاص بك ولا خادم للبرنامج يستقبله. إن لم يكن لديك حساب فانسخ النص."})],
    [{text: "إغلاق", value: null}, {text: "أنشئ ملف تشخيص", value: "diag"}, {text: "افتح البلاغ على GitHub في المتصفح", value: "open"},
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

async function installAll() {
  const r = await runJob("/api/install-all", null, {});
  if (r && (r.results || r.skipped)) {
    dialog(r.ok ? "ثُبّتت تعريبات ألعابك" : "توقّف التثبيت عند أول مشكلة", [resultList(r)], [{text: "حسناً", value: true, cls: "primary"}]);
  }
}
$("installall").addEventListener("click", installAll);
/* «انقل تعريباتي إلى جهاز آخر»: save the list here, open it there; installing is «ثبّت كل تعريبات ألعابي» for those */
async function transferDialog() {
  const pick = el("input", {type: "file", accept: ".json,application/json", hidden: true, "aria-hidden": "true", tabindex: "-1"});
  pick.addEventListener("change", async () => {
    const f = pick.files && pick.files[0];
    if (!f) return;
    if (f.size > 65536) { toast("هذا ليس ملف قائمة تعريبات من مكتبة عرّبها.", true); return; }
    importPlan(await f.text());
  });
  document.body.append(pick);
  const v = await dialog("انقل تعريباتي إلى جهاز آخر", [
    el("ol", {},
      el("li", {text: "على هذا الجهاز: اضغط «احفظ قائمة تعريباتي». نحفظ ملفاً صغيراً في مجلد التنزيلات فيه أسماء التعريبات فقط."}),
      el("li", {text: "انقل الملف إلى الجهاز الآخر (بفلاشة أو بالبريد)."}),
      el("li", {text: "هناك: ثبّت المكتبة وألعابك، ثم اضغط «افتح قائمة محفوظة» واختر الملف."}))],
    [{text: "إغلاق", value: false}, {text: "افتح قائمة محفوظة", value: "open"}, {text: "احفظ قائمة تعريباتي", value: "save", cls: "primary"}]);
  if (v === "open") pick.click();
  else pick.remove();
  if (v === "save") {
    const r = await api("/api/export", {});
    if (r.ok) toast("حفظنا قائمة فيها " + r.count + " تعريب وفتحنا مجلدها. انقل الملف إلى الجهاز الآخر.");
    else okOrToast(r);
  }
}
async function importPlan(text) {
  const r = await api("/api/import", {text});
  if (!r.ok) { okOrToast(r); return; }
  const body = [];
  const list = (rows, f) => el("ul", {}, ...rows.map((x) => el("li", {text: f(x)})));
  if (r.ready.length) body.push(el("p", {text: "جاهزة للتثبيت على هذا الجهاز:"}), list(r.ready, (x) => x.name_ar));
  if (r.installed.length) body.push(el("p", {class: "soft", text: "مثبّتة هنا من قبل:"}), list(r.installed, (x) => x.name_ar));
  if (r.other.length) body.push(el("p", {class: "soft", text: "تحتاج خطوة منك:"}), list(r.other, (x) => x.name_ar + ": " + x.why_ar));
  if (r.unknown) body.push(el("p", {class: "small soft", text: r.unknown + " من القائمة لم تعد في الفهرس."}));
  const ok = await dialog("قائمة تعريباتك", body, r.ready.length
    ? [{text: "إلغاء", value: false}, {text: "ثبّت " + r.ready.length + " تعريب", value: true, cls: "primary"}]
    : [{text: "حسناً", value: false, cls: "primary"}]);
  if (!ok) return;
  const res = await runJob("/api/install-all", null, {ids: r.ready.map((x) => x.id)});
  if (res && (res.results || res.skipped)) {
    dialog(res.ok ? "ثُبّتت تعريباتك" : "توقّف التثبيت عند أول مشكلة", [resultList(res)], [{text: "حسناً", value: true, cls: "primary"}]);
  }
}
async function updateAll() {
  const list = S.games.filter((g) => g.status && g.status.update_available);
  const ul = el("ul");
  for (const g of list) ul.append(el("li", {text: g.name_ar + " ← " + (g.version || "")}));
  const ok = await dialog("حدّث كل التعريبات", [ul,
    el("p", {class: "small soft", text: "نحدّثها واحداً بعد الآخر ونتوقف عند أول مشكلة. نحتفظ بالنسخة السابقة لكل تعريب لترجع إليها بضغطة. "
      + "التحديث الذي لم يُختبر على إصدار لعبتك نتركه لتحدّثه من لوحة تفاصيله."})],
    [{text: "إلغاء", value: false}, {text: "حدّث الكل", value: true, cls: "primary"}]);
  if (!ok) return;
  const r = await runJob("/api/update-all", null, {});
  if (r && (r.results || r.skipped)) {
    dialog(r.ok ? "حُدّثت التعريبات" : "توقّف التحديث عند أول مشكلة", [resultList(r)], [{text: "حسناً", value: true, cls: "primary"}]);
  }
}
$("updateall").addEventListener("click", updateAll);
async function restoreAll() {
  const ok = await confirmDanger("إزالة كل التعريبات", [
    "سنزيل كل تعريب ثبّته هذا البرنامج ونُرجع ملفات كل لعبة الأصلية من نسختها الاحتياطية.",
    "إن كانت لعبة تعمل الآن نتركها ونخبرك، ونكمل مع الباقي."], "أزل كل التعريبات");
  if (!ok) return;
  const r = await runJob("/api/restore-all", null, {});
  if (r && r.results) dialog(r.ok ? "أُزيلت كل التعريبات" : "لم تُزل كل التعريبات", [resultList(r)], [{text: "حسناً", value: true, cls: "primary"}]);
}
$("request-top").addEventListener("click", () => requestGame($("q").value.trim()));
/* «حدّث الفهرس» (the status bar, F5, Ctrl+R): the catalog and the games' states again, never the page itself */
async function refreshCatalog() {
  const b = $("refresh");
  if (b.disabled) return;
  const sig = (st) => JSON.stringify((st && st.games || []).map((g) => [g.id, g.version]));
  const before = sig(S);
  b.disabled = true; b.classList.add("spin"); b.setAttribute("aria-busy", "true");
  try { await load({refresh: true, quiet: true}); } finally { b.disabled = false; b.classList.remove("spin"); b.removeAttribute("aria-busy"); }
  const t = new Date().toLocaleTimeString("ar-EG-u-nu-latn", {hour: "2-digit", minute: "2-digit"});
  if (!S || S.catalog.error_ar || S.catalog.origin === "cache") toast("تعذّر تحديث الفهرس (" + t + "). نعرض آخر نسخة محفوظة.", true);
  else toast((sig(S) === before ? "الفهرس محدَّث، لا تغيير (" : "حُدّث الفهرس (") + t + ").");
}
$("refresh").addEventListener("click", refreshCatalog);
$("diag").addEventListener("click", diagnosticsFlow);
$("quit").addEventListener("click", async () => {
  const r = await api("/api/quit", {});
  if (r.ok) {
    document.body.replaceChildren(el("main", {class: "closed"}, el("h1", {class: "brand", text: "أُغلقت مكتبة عرّبها"}),
      el("p", {text: "يمكنك إغلاق هذه النافذة. افتح البرنامج من قائمة ابدأ متى شئت."})));
    setTimeout(() => window.close(), 400);
  } else if (r.message_ar) toast(r.message_ar, true);
});
