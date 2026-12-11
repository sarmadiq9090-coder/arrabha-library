/* مكتبة عرّبها: one game card, its jobs (progress, polling) and its actions. Loaded after core.js (index.html: core, screens, cards, app). */
"use strict";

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
      decoding: "async", loading: "lazy", width: "460", height: "215"});   // only the covers near the screen
    COVERS.set(g.id, img);
    img.addEventListener("load", () => {
      img.closest(".cover")?.classList.remove("loading");
      if (img.naturalWidth && img.naturalWidth === img.naturalHeight) img.classList.add("icon");   // the game's exe icon
    });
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
  if (g.is_new) body.append(el("p", {class: "newmark"}, el("span", {class: "badge compat-ok", text: "جديد"}),
    el("span", {class: "small soft", text: " أُضيف منذ زيارتك السابقة"})));
  /* «غير موقّع»: only when the app embeds a publisher key (the catalog then says signed true / false; no key: no field) */
  if (g.signed === false) body.append(el("p", {class: "signmark"}, el("span", {class: "badge", "data-sign": "unsigned", title: UNSIGNED_WHY, text: "غير موقّع"})));
  const facts = el("ul", {class: "facts"});
  if (g.scope) facts.append(el("li", {text: g.scope === "full" ? "تعريب كامل" : "القوائم فقط"}));
  if (g.size) facts.append(el("li", {dir: "rtl", text: mb(g.size)}));
  if (typeof g.downloads === "number") facts.append(el("li", {text: "نُزّل " + g.downloads.toLocaleString("en") + " مرة"}));
  const rt = ratingFact(g);
  if (rt) facts.append(rt);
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
  const side = el("span", {class: "act2"}, el("button", {type: "button", class: "ghost", "data-act": "details", text: "التفاصيل",
    "aria-label": "حالة وتفاصيل تعريب " + g.name_ar, onclick: () => detailsDialog(g, st)}));
  if (acts.more.length) side.append(moreMenu(g, acts.more));
  row.append(side);                                  // «التفاصيل» and «⋯» wrap together, never one alone
  body.append(row);
  if (why) body.append(why);
  li.append(body);
  if (busyId !== null) for (const b of li.querySelectorAll(".actions button")) b.disabled = true;
  return li;
}

/* «★ 4.3 (12 تقييماً)»: the players' ratings from the site (data/ratings.json), only when there are enough of them */
const REASON_AR = {great: "ممتازة", errors: "أخطاء في الترجمة", font: "الخط غير واضح", clipped: "نص مقطوع أو خارج مكانه",
  english: "كلمات بقيت بالإنجليزية", update: "لا تعمل بعد تحديث اللعبة"};
function ratingCount(n) { return n + " " + (n >= 3 && n <= 10 ? "تقييمات" : "تقييماً"); }
function ratingFact(g) {
  const r = g.rating;
  if (!r || typeof r.average !== "number" || typeof r.count !== "number" || r.count < 3) return null;
  const avg = r.average.toFixed(1);
  return el("li", {class: "rating", "aria-label": "تقييم اللاعبين " + avg + " من 5، من " + ratingCount(r.count)},
    el("span", {class: "star", "aria-hidden": "true", text: "★"}), el("bdi", {dir: "ltr", "aria-hidden": "true", text: avg}),
    el("span", {"aria-hidden": "true", text: " (" + ratingCount(r.count) + ")"}));
}
function ratingBlock(g) {
  const r = g.rating;
  const box = [el("h3", {text: "تقييم اللاعبين"})];
  if (r && typeof r.average === "number" && r.count >= 3) {
    box.push(el("p", {class: "rating big", "aria-label": "المعدّل " + r.average.toFixed(1) + " من 5، من " + ratingCount(r.count)},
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
  let timer = null, seq = 0;
  const go = () => $("dlg-actions").querySelector(".primary");
  const picked = () => (document.querySelector("input[name=rl-line]:checked") || {}).value || "";
  const reason = () => (document.querySelector("input[name=rl-reason]:checked") || {}).value || "";
  const sel = {line: "", reason: ""};               // kept here: the window's body is emptied when it closes
  const ready = () => { sel.line = picked(); sel.reason = reason(); const b = go(); if (b) b.disabled = !(sel.line && sel.reason); };
  const run = async () => {
    const my = ++seq, text = q.value.trim();
    if (text.length < 2) { list.replaceChildren(); status.textContent = "اكتب كلمتين على الأقل من السطر كما ظهر في اللعبة."; ready(); return; }
    const r = await api("/api/lines", {id: g.id, q: text});
    if (my !== seq) return;
    if (!r.ok) { list.replaceChildren(); status.textContent = r.message_ar || "تعذّر البحث."; ready(); return; }
    list.replaceChildren(...r.lines.map((x, i) => el("div", {}, el("label", {},
      el("input", {type: "radio", name: "rl-line", value: x.l, id: "rl-l" + i}),
      el("bdi", {dir: "auto", class: "rl-ar", text: x.ar}),
      x.en ? el("bdi", {dir: "ltr", class: "small soft rl-en", text: x.en}) : null))));
    status.textContent = r.lines.length ? (r.more ? "أول " + r.lines.length + " سطراً. اكتب كلمات أكثر لتضييق البحث." : "اختر السطر الذي رأيته.")
      : "لم نجد سطراً بهذه الكلمات. جرّب كلمات أخرى من السطر نفسه.";
    ready();
  };
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 250); });
  list.addEventListener("change", ready);
  reasons.addEventListener("change", ready);
  const p = dialog("بلّغ عن سطر خاطئ: «" + g.name_ar + "»", [
    el("p", {id: "rl-help", text: "اكتب كلمات رأيتها في السطر الخاطئ داخل اللعبة، ثم اختر السطر والسبب."}),
    el("label", {for: "rl-q", text: "ابحث في أسطر التعريب المثبّت عندك"}), q, status, list, reasons,
    el("p", {class: "small soft", text: "البلاغ مجهول: يُرسل رقم السطر والسبب فقط، ونص السطر يبقى على جهازك. تفتح صفحة في المتصفح لتضغط فيها «أرسل البلاغ»."})],
    [{text: "إلغاء", value: null}, {text: "تابع إلى صفحة البلاغ", value: "go", cls: "primary"}], {focus: "first"});
  $("dlg").classList.add("wide");
  ready();
  if (await p !== "go") return;
  const line = sel.line, why = sel.reason;
  if (!line || !why) { toast("اختر السطر والسبب أولاً.", true); return; }
  const r = await api("/api/report_line", {id: g.id, line, reason: why});
  if (!r.ok) { okOrToast(r); return; }
  toast("فتحنا صفحة البلاغ في المتصفح. تأكّد من السبب ثم اضغط «أرسل البلاغ». البلاغ مجهول.");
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

const UNSIGNED_WHY = "لم يُوقَّع هذا التعريب بمفتاح ناشر عرّبها بعد، ويمكنك تثبيته كما من قبل.";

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
  const whatsNew = () => { const ul = el("ul", {class: "changes"}); for (const c of g.changes_ar) ul.append(el("li", {text: c})); return ul; };
  if (st.update_available && (g.changes_ar || []).length) out.push(el("h3", {text: "ما الجديد في النسخة " + (g.version || "")}), whatsNew());
  const acts = actionsFor(g, st, () => CONFIRMED.has(g.id));
  const all = [acts.primary, ...acts.more].filter((x) => x && !x.hidden && !x.disabled && !(x.needsConfirm && !CONFIRMED.has(g.id)));
  if (all.length && busyId === null) {
    const row = el("div", {class: "acts"});
    all.forEach((x, i) => row.append(el("button", {type: "button", class: i === 0 ? "primary" : x.danger ? "ghost danger-item" : "ghost", text: x.text,
      onclick: () => { $("dlg").close(); x.run(); }})));
    out.push(row);
  }
  if (g.rating || g.can_rate) out.push(...ratingBlock(g));
  if (g.can_report_line) out.push(el("div", {class: "acts"}, el("button", {type: "button", class: "ghost", "data-act": "report-line",
    text: "بلّغ عن سطر خاطئ", onclick: () => reportLine(g)})));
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
  if (g.signed === true) out.push(el("p", {class: "signline small", "data-sign": "signed", text: "موقّع من ناشر عرّبها"}));
  else if (g.signed === false) out.push(el("p", {class: "signline small soft", "data-sign": "unsigned"}, el("strong", {text: "غير موقّع: "}), document.createTextNode(UNSIGNED_WHY)));
  /* «ما الجديد» of this version (catalog changes_ar), also when no update is waiting (then it is shown above, before the buttons) */
  if (!st.update_available && (g.changes_ar || []).length) out.push(el("h3", {text: "ما الجديد في هذه النسخة"}), whatsNew());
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
  const page = safeHttps(g.page);
  if (page) out.push(el("div", {class: "acts"}, el("button", {type: "button", class: "ghost", "data-act": "share", text: "شارك هذا التعريب",
    onclick: () => share(g, page)})));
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
  const rate = {text: g.rated ? "غيّر تقييمك" : "قيّم هذا التعريب", act: "rate", hidden: !g.can_rate, run: () => rateOne(g)};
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
      more.push(rate, report, page, remove);
      break;
    case "disabled":
      primary = enable; more.push(rate, page, remove);
      break;
    case "playing_english":
      primary = {text: "فعّل التعريب الآن", act: "enable", run: () => runJob("/api/enable", g)};
      more.push(rate, page);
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
      more.push(verify, rate, page, remove);
      break;
    case "game_updated":
      primary = remove;
      more.push({text: "أعد تثبيت التعريب", run: () => runJob("/api/reinstall", g, {confirm_build: confirmed()})}, verify, rate, page);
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

function okOrToast(r) { if (r && r.ok === false && r.message_ar) toast(r.message_ar, true, helpAction(r.code)); }
/* «شارك هذا التعريب»: the translation's page on the site, copied (a page anyone can open, no app needed) */
async function share(g, page) {
  const text = "تعريب عربي للعبة " + g.name_ar + " (مكتبة عرّبها): " + page;
  try { await navigator.clipboard.writeText(text); toast("نسخنا رابط صفحة التعريب. الصقه لصديقك في أي محادثة."); }
  catch (e) { toast("تعذّر النسخ تلقائياً. الرابط: " + page, true); }
}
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
$("transfer").addEventListener("click", transferDialog);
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

